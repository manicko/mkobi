# Product Owner capacity and benchmark environment decision

**Task 519 · Batch 505 · PERF-03 · OBJ-032**  
**Authority:** Product Owner · **Decision date:** 2026-12-20  
**Research verdict:** `go` · **Current 10×/30 s capacity:** unverified

The Product Owner retained the **200 ms p95 filter target** and the **10× full-dashboard read within 30 s** requirement. The PO authorized a **60–90 minute first stage** on a standard GitHub-hosted Actions runner, subject to a short suitability check and manual dispatch by the PO. The full campaign remains deferred. Task 362 remains blocked, and the historical OBJ-007/C6 reference to task 365 is retained. [Task 519](../tasks/todo/519-obtain-po-capacity-and-benchmark-environment-decision.yaml) · [Plan 111](../plans/111-architecture-production-readiness.md)

## Product Owner decision record

The Tech Lead asked about the target and operating envelope (Q1), workload matrix and resource bounds (Q2), runner class and authorization for 510 (Q3), task 362 and the historical proof reference (Q4), Actions trigger and run ownership (Q5), and the confirmed-attempt APPEND date-statement repeat (Q6). The questions are summarized here. The Product Owner’s answers are recorded verbatim below.

- Q1 selected: "Keep 10x/30 s; run campaign"
- Q2 typed answer (verbatim, original language):

```text
"Вариант 2 1. Целевые показатели. Пока сохранить 200 мс p95 для фильтров и исходное требование 10×/30 с. Пересмотреть цели после получения достоверных измерений, а не заранее.
2. Объём тестирования. Утвердить ограниченный первый этап с бюджетом 60–90 минут. Измерить 1×, чтение при 3×, FRESH, APPEND и один сценарий конкурентной нагрузки. Не перемножать все параметры матрицы между собой. Тяжёлые операции повторять только при необходимости подтверждения результата.
3. Окружение. Использовать стандартный GitHub-hosted Actions runner после короткой проверки его пригодности. Не приобретать выделенный runner заранее. Ограничения на диск определить по фактически доступному пространству.
4. Задача 362. Оставить заблокированной до получения результатов и отдельного решения PO.
5. Запуск Actions. Предусмотреть управляемый PO запуск нагрузочного workflow. Агенты читают результаты через GH_READ_TOKEN.
6. Повторные запросы APPEND. Пока оставить. Оптимизировать только при доказанном существенном влиянии на производительность, не рискуя корректностью подтверждения.
7. Rebuild options. Сохранить принятую ограниченную отсрочку.
Главный принцип
Не нужно создавать монструозную систему тестирования, обслуживание которой станет отдельной проблемой проекта.

Нам нужны три уровня проверок:
- Каждый PR: быстрые архитектурные и регрессионные проверки.
- Значимые архитектурные изменения: сравнительные benchmarks.
- Перед релизом или при расширении эксплуатационной нагрузки: полномасштабное нагрузочное тестирование.
Предложенные 4 часа — это верхний лимит разовой кампании, а не предполагаемая продолжительность каждого CI. Но даже такой бюджет я бы пока не утверждал без результатов ограниченного первого этапа."
```

- Q3 selected: "GitHub Actions hosted (adjust disk bound)"
- Q4 selected: "Keep 362 blocked; keep proof ref"
- Q5 selected: "Manual workflow_dispatch by PO"
- Q6 selected: "Accept current bounded repeat"

### English translation of Q2

**Option 2**

1. **Targets.** Keep 200 ms p95 for filters and the original 10×/30 s requirement for now. Revisit the targets only after obtaining reliable measurements.
2. **Test scope.** Approve a limited first stage with a budget of 60–90 minutes. Measure 1×, reads at 3×, FRESH, APPEND, and one concurrent-load scenario. Avoid taking the Cartesian product of the matrix parameters. Repeat heavy operations only when needed to confirm a result.
3. **Environment.** Use a standard GitHub-hosted Actions runner after a short suitability check. Do not procure a dedicated runner in advance. Set disk limits according to the space actually available.
4. **Task 362.** Keep it blocked until results are available and the PO makes a separate decision.
5. **Actions trigger.** Provide a PO-controlled way to start the load workflow. Agents read the results through `GH_READ_TOKEN`.
6. **Repeated APPEND queries.** Keep them for now. Optimize only if a material performance impact is demonstrated and confirmation correctness can be preserved.
7. **Rebuild options.** Retain the agreed bounded deferral.

**Main principle.** Avoid building a monstrous testing system whose maintenance becomes a separate problem for the project. Use three levels of checks:

- Every PR gets fast architecture and regression checks.
- Significant architectural changes get comparative benchmarks.
- Before a release or an increase in operational load, run full-scale load testing.

The proposed four hours are an upper limit for a one-off campaign. They do not set the expected duration of each CI run. Even that budget remains unapproved until the limited first stage produces results.

## Approved scope and deferred decisions

- **Targets.** Keep 200 ms p95 for filters, OBJ-011/C1 at 10×/30 s, and OBJ-011/C2’s truthful cardinality refusal with exact counters. Revisit targets only after reliable measurements. Retain the historical task 365 proof reference in OBJ-007/C6. [Objective registry](../objectives.yaml)
- **First stage.** Q2 bounds the campaign selected in Q1 to **60–90 minutes** covering **1×, read at 3×, FRESH, APPEND, and one concurrent-load scenario**. Avoid a Cartesian matrix. Repeat heavy operations only to confirm a result.
- **Runner and authority.** Use a standard GitHub-hosted Actions runner after a short suitability check. Set disk limits from measured usable space. The PO owns the required push, any branch-protection approval, and manual `workflow_dispatch`. Agents read evidence through read-only `GH_READ_TOKEN`. Agents have no authority to push, dispatch, or rerun hosted jobs.
- **APPEND and rebuild.** Accept the existing bounded confirmed-attempt date-query repeat. Reconsider optimization only after evidence shows material cost and confirmation correctness can be preserved. Retain `rebuild_options` and its `dashboard_filter_values` write while the mandatory `max_filter_dim_values` refusal and legacy effective-filter readers still depend on that behavior. [509 handoff](../tasks/done/509-resolve-remaining-confirmed-architecture-and-code-waste_DONE.yaml) · [Plan 111 dispositions](../plans/111-architecture-production-readiness.md)
- **Outside this approval.** The full four-hour matrix, its proposed 10 GiB temporary storage and 20 GiB free-disk bounds, and the proposed five-minute sustained cell lack authorization. The PO also withheld approval for dedicated or self-hosted runner procurement, hosted runs without PO action, changes to OBJ-011/C1 or OBJ-007/C6, release of task 362, and a TRR-R15 optimization follow-up now. Local and bounded diagnostic results confer no capacity qualification.

## Diagnostic evidence and remaining costs

| Evidence | Observed result and limitation |
|---|---|
| **507 · Options** | On a uniform **269,892-row** fixture, warm in-process p95 was **491.0 ms** versus **200 ms**, with a **393.4 ms** median across 15 samples after three warmups. Three vocabulary statements consumed **287.0 ms of 334.2 ms** in the instrumented request. Bounds took **1.2 ms**. Category and audience vocabulary used sequential scans. Brand/year used an audience-index bitmap heap scan with a category filter. The category and brand/year paths lack matching expression indexes. Access-path selection remains with **382/504, DAI-01**. [507 baseline](507-capacity-baseline.md) |
| **507 · Charts** | On **23,040 stored rows**, the warm full-dashboard median was **169.912 ms** across 11 charts, with **22 aggregate reads**, **197 returned rows**, and **62,776 bytes**. Aggregate statements totaled **74.006 ms** in the instrumented request. Single-chart medians were **50.9–75.0 ms**, with an estimated **45–50 ms** request overhead floor from auth, lookups, session setup, and application processing on this fixture. [507 baseline](507-capacity-baseline.md) |
| **508 · Read corrections** | G03 complete and refusal each went **4→3 aggregate reads** by folding census into totals. G05 complete went **6→4** by deriving census and missing facts from profile scope. Its refusal stayed at **3**. Full-dashboard aggregate reads went **22→19** and total SQL statements **26→23**. All **19** canonical response hashes matched. The paired full-dashboard aggregate statement sum moved **72.960→72.639 ms**. The options rerun still missed at **495.5 ms p95**, with the same four aggregate reads. These observations establish statement removal and result parity on bounded fixtures. [508 closure](../tasks/done/508-remediate-measured-managed-read-path-waste_DONE.yaml) · [Statement comparison](../tmp/508/compare-summary.json) · [Options rerun](../tmp/508/options-benchmark.log) |
| **506/509/523/524 · APPEND** | 523 removed the retired segment-key probe surface, which had **zero production callers**. The confirmed attempt still executes `stored_period_bounds` and, on intersecting bounds, `represented_dates_in_range` before revision/digest checks. Its cost at scale is unmeasured. In 524’s four-row, two-match witness, coverage parses went **12→6**, validation calls **8→6**, dimension renders **18→10**, and row copies **4→2**, with the same graph select, probe, UPSERT, and stored-state digests. A separate four-match witness gave store medians **16.666→15.891 ms** and merge-span medians **3.088→2.984 ms**. Both deltas were smaller than the observed spreads. [506 census](506-architecture-census.md) · [509 handoff](../tasks/done/509-resolve-remaining-confirmed-architecture-and-code-waste_DONE.yaml) · [523 closure](../tasks/done/523-remove-dead-segment-key-overlap-probe-surface_DONE.yaml) · [524 closure](../tasks/done/524-deduplicate-additive-merge-write-path-python-work_DONE.yaml) |

The remaining read costs are vocabulary scans, fixed request overhead on small reads, and live chart reductions and coverage reads. After 508, G03 retains bounds, totals with census, and observed range. G05 retains entity ranking, profile reduction, duration totals, and observed range. Populated APPEND still pays for the date checks, stored-row probes, per-key merge, UPSERT, and options rebuild. The current production-scale shares of these costs are unknown. [506 census](506-architecture-census.md) · [507 baseline](507-capacity-baseline.md) · [508 closure](../tasks/done/508-remediate-measured-managed-read-path-waste_DONE.yaml) · [509 handoff](../tasks/done/509-resolve-remaining-confirmed-architecture-and-code-waste_DONE.yaml)

**Historical measurements.** Task 365 recorded **70.36 s best / 90.76 s median** for the full 10× dashboard with an extended deadline, and **3/3 HTTP 503s** under the shipped 30 s ceiling. Its best run attributed **22.17 s** to channel reduction, **11.05 s** to position reduction, and **6.81 s** to prior-week reduction. The separate historical task 390 **publication** profile recorded **292.271 s FRESH / 956.107 s APPEND** for **677,349 stored rows**. Its **192.437 s** APPEND overlap cost came from the retired segment-key probe. Local-host probes observed **26.80% and 32.96%** burst loss and **9.25%** disagreement between bracket means. Current 10×/30 s performance and the final operating envelope remain unknown. [365 read profile](365-managed-read-path-capacity.md) · [390 publication profile](390-publication-reference-profile.md)

The first stage can establish runner feasibility and comparable evidence for its five authorized workloads. A later full campaign would buy a reproducible 10× pass or miss, an independently measured cardinality/refusal envelope, and evidence about throughput, queues, and resource headroom under sustained load. Its costs include harness adaptation, fixture setup, isolated runs, analysis, and independent repetition. Four of `load_profile.py`’s five request shapes target retired routes. Reuse its sanitized metric definitions and exercise the live Managed paths for qualification. Independent dimension and period growth, cold-cache coverage, broader concurrency and soak, repeated APPEND, and browser Apply/render/export remain unqualified. [507 baseline and matrix](507-capacity-baseline.md)

## Runner qualification

| Runner | Parity, isolation, repeatability, and cost |
|---|---|
| **Standard GitHub-hosted Actions · selected** | A fresh standard Ubuntu VM isolates the job from local development and is disposed of afterward. Runner image, host scheduling, image pulls, and cache state can vary. GitHub lists **14 GB SSD** for standard Ubuntu and **2 vCPU / 8 GB RAM** for the standard private-repository Ubuntu class. The **20 GiB free-space** proposal is infeasible on the published specification. Measure usable disk after checkout and image pulls, plus scratch high-water and CPU headroom. Set a viable disk floor and temporary-storage budget from those observations. If the agreed cells cannot fit, report the blocker to the PO. Use synthetic data, disposable service credentials, read-only workflow permissions, and sanitized artifacts. At **$0.006 per billable Linux x64 minute**, 60–90 billable minutes would cost **$0.36–$0.54** in compute, and 240 minutes would cost **$1.44**, excluding allowances, storage, and additional jobs. These are illustrations. Actual repository usage and billing remain to be checked. [Runner specifications](https://docs.github.com/en/actions/reference/runners/github-hosted-runners) · [Runner pricing](https://docs.github.com/en/billing/reference/actions-runner-pricing) |
| **Dedicated or self-hosted** | An exclusive allocation can pin CPU, disk, host image, and Compose limits closely. Repeatability depends on controlled cache resets and storage headroom. Procurement or rental, maintenance, scoped credentials, and verified cleanup of persistent state become operator responsibilities. This option has no procurement approval. [507 runner assessment](507-capacity-baseline.md) |
| **Exclusive controlled local** | Existing hardware keeps marginal compute cost low and can match production containers. It requires a reserved quiet window, competing work stopped, Host and Docker disk headroom checked, cache state controlled, and run-owned resources cleaned up. Credentials stay local. Historical burst loss and drift limit the use of earlier local absolute timings. [507 runner assessment](507-capacity-baseline.md) · [390 host probes](390-publication-reference-profile.md) |

Use production PostgreSQL **18** on a disk-backed database and pin the production container limits: database **1 CPU / 1 GiB**, app **1 CPU / 1 GiB**, worker **0.5 CPU / 512 MiB**, Redis **0.5 CPU / 256 MiB**. The diagnostic stack used PostgreSQL **19.0**, a **1.5 GiB app without a CPU cap**, and a different Redis major. Record actual runner resources and any parity gap. Match sequential base and candidate arms on the same runner with identical pinned fixtures, declared cache state, exact result and refusal oracles, and isolated databases, queues, and staging. The prior brief’s **proposed** noise rule rejects comparisons when an A/A median or host probe drifts by more than **5%**. Improvements within observed A/A variation are inconclusive. Record rejected runs and count any confirmation runs against the approved budget. [507 protocol](507-capacity-baseline.md) · [Prior brief](../tmp/519-codex-brief.md) · [Production Compose](../../docker/docker-compose.yml)

The PO owns making the workflow available on the default branch, any required branch-protection approval, and dispatch on the intended ref. The decision supplies no broader ref or trigger authorization. `GH_READ_TOKEN` is solely for evidence retrieval. [Manual dispatch requirements](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/manually-run-a-workflow) · [Task 521](../tasks/todo/521-enable-agent-read-only-actions-evidence.yaml)

## Ordered continuation

1. **520 · DeepSeek implementor; Product Owner for GitHub actions.** Implement the approved bounded qualification lane. Execute only a bounded synthetic suitability smoke after the PO’s required push and manual dispatch. Record the exact SHA, run and attempt, actual resource headroom, exit status, sanitized artifacts, and cleanup. A missing or unsuitable smoke blocks progression. [Task 520](../tasks/todo/520-prepare-approved-actions-benchmark-workflow.yaml)
2. **521 · DeepSeek operational.** After a completed PO-triggered run, validate `GH_READ_TOKEN` using read-only requests. Document exact evidence retrieval by repository, workflow, event, SHA, run, attempt, job, conclusion, and sanitized log or artifact hash. Missing, stale, or inaccessible evidence leaves the gate open. [Task 521](../tasks/todo/521-enable-agent-read-only-actions-evidence.yaml)
3. **510 · DeepSeek implementor; Product Owner for dispatch.** After 520 and 521, execute only the approved **60–90 minute first stage**. Publish the pinned fixture recipe, result oracles, timings, noise, resource bounds, and measured and unmeasured axes. Full-matrix and 10× claims remain unavailable. [Task 510](../tasks/todo/510-publish-qualified-reproducible-readiness-reference.yaml)
4. **519 continuation · Product Owner decides; Codex records.** Return with first-stage results for decisions on further scale, targets, campaign budget, and task 362. Review the bounded deferrals by **2027-01-15**. A later requirement or proof-reference amendment requires an attributed PO decision and the repository’s REPLAN procedure. [Plan 111](../plans/111-architecture-production-readiness.md)
5. **511 · Independent Codex validator.** After 510, verify the integrated evidence on one pinned revision against batch 505 AC1–AC4, including artifacts, correctness, reproducibility, and outstanding axes. Report 10×/30 s as unverified unless separately authorized and measured. Integrated acceptance of **505** requires independent evidence. [Task 511](../tasks/todo/511-independently-qualify-production-readiness.yaml) · [Batch 505](../tasks/todo/505-architecture-and-production-readiness.yaml)
6. **362 · Codex verification owner; Product Owner decision owner.** Remains blocked pending independently accepted integrated 505 evidence **and** a separate PO continuation decision after results. The historical OBJ-007/C6 reference remains in place. [Task 362](../tasks/todo/362-verify-chart-completeness-and-volume-limits.yaml)
7. **512 · DeepSeek Tech Lead.** Remains blocked until independent integrated acceptance of **505**. Completing an individual member does not release it. [Task 512](../tasks/todo/512-continuous-architecture-performance-assurance.yaml)

## Finding dispositions for task 519 closure

Task IDs in the dispositions refer to existing owners and deliverables. [Closure vocabulary](../../docs/00-overview/development-process.md#closure)

```yaml
residual_items:
  - id: A-365-10X-CAPACITY
    disposition: bounded_deferred
    owner: Product Owner
    detail: "Retain OBJ-011/C1 at 10×/30 s. Re-enter full 10× qualification and any target revision through 519 after reliable first-stage results. Review by 2027-01-15."
  - id: OI-3
    disposition: new task
    owner: DeepSeek implementor
    detail: "Existing task 510 carries the approved first-stage qualification after 520 and 521. Full capacity remains open under A-365-10X-CAPACITY."
  - id: V-9
    disposition: verified_no_change
    owner: Codex
    detail: "507 at ce798106 documents fixed, uniform dimension cardinality and a bounded chart fixture. Keep row-volume and dimension/period growth evidence distinct."
  - id: A-506-OVERLAP-REPEAT
    disposition: accepted_as_bound
    owner: Product Owner
    detail: 'Exact accepted wording: "Accept current bounded repeat". Q2 item 6 in .ai/research/519-po-capacity-decision.md supplies the condition for reconsideration.'
  - id: TRR-R15
    disposition: accepted_as_bound
    owner: Product Owner
    detail: 'Exact accepted wording: "Accept current bounded repeat". See Q6 and Q2 item 6 in .ai/research/519-po-capacity-decision.md. Preserve confirmation correctness.'
  - id: A-506-REBUILD-OPTIONS
    disposition: bounded_deferred
    owner: tech-lead
    detail: "Retain rebuild_options and dashboard_filter_values for the mandatory cardinality refusal and legacy effective-filter readers. Re-enter when that read path retires. Review by 2027-01-15."
  - id: A-507-RUNNER-DECISION
    disposition: new task
    owner: DeepSeek implementor
    detail: "Existing task 520 qualifies standard GitHub-hosted Actions with measured disk bounds and manual PO dispatch. Task 521 verifies read-only evidence before 510."
  - id: A-507-UNMEASURED-AXES
    disposition: bounded_deferred
    owner: Product Owner
    detail: "Defer the full matrix, four-hour budget, and any target revision. Re-enter through 519 after reliable limited first-stage results. Review by 2027-01-15."
  - id: A-507-OPTIONS-P95-MISS
    disposition: pending_decision
    owner: tech-lead
    detail: "Decide the options access path or a bounded deferral through existing 382/504 DAI-01. The decision unblocks a scoped change and remeasurement against 200 ms p95."
  - id: A-507-CHART-DUPLICATE-COSTS
    disposition: verified_no_change
    owner: Codex
    detail: "508 implementation e607fafd and closure 4d143fc4 verify G03 4→3, G05 6→4, full 22→19, and 19 matching canonical response hashes. No further duplicate-cost correction is called for by this finding."
  - id: A-507-CONFIG-PARITY
    disposition: reopen 510
    owner: DeepSeek implementor
    detail: "Existing 510 parity obligation. Pin production PostgreSQL 18 and resource limits and report any measured gaps. Carry forward 520 suitability evidence."
  - id: A-507-LOAD-PROFILE-LEGACY-ROUTES
    disposition: reopen 510
    owner: DeepSeek implementor
    detail: "Existing 510 harness obligation. Use live Managed routes and response parsing, preserving sanitized metrics and explicit unavailable values."
  - id: '362-continuation'
    disposition: pending_decision
    owner: Product Owner
    detail: "After first-stage results, decide explicitly whether 362 may continue. This can release Codex verification only after independent integrated 505 acceptance."
  - id: 'OBJ-007/C6-proof-reference'
    disposition: pending_decision
    owner: Product Owner
    detail: "Retain the task 365 reference now. After first-stage results, decide separately whether later independently verified evidence warrants an attributed proof-reference amendment."
```

## Verdict and signature

**`research_verdict: go`.** The decision was prepared and recorded. No requirement text or dependent task was amended. The full campaign remains unauthorized and task 362 remains blocked. No answer was invented and no self-approval occurred.

**Signed:** Codex, independent of DeepSeek · **2026-12-20**  
**Observed HEAD:** `b0e9bf128feaef47c118c98268b5c79199956c33`

Evidence reviewed with `Get-Content`, `rg`, and `rg --files` included task 519, plan 111, the prior brief, 506/507 reports, 508/509/523/524 closure evidence, 508 diagnostic output, 365/390 historical profiles, the objective registry, and the downstream task records. `git rev-parse HEAD` and `git --no-optional-locks status --short -- .ai/research/519-po-capacity-decision.md` were read-only checks. The benchmark and test commands cited in the evidence were read from existing records. No tests, services, or workloads were launched. This report is the sole deliverable. No production code, tests, task records, plan, roadmap, or Git state was changed.