# Other-agent handoff quality assessment

Date: 2026-10-28. Reviewed version: `0161fa35`. Known previous baseline: `deb49271`. Status: as-received assessment complete; remediation and browser acceptance pending.

Follow-up, 2026-10-29: a provenance audit found no completed independent integrated C/B03 acceptance, rather than merely a missing rerun in this review. The original C verification artifact explicitly leaves that work pending. The later unqualified accepted label in commit `54481d1d` came from our review team's bookkeeping and is corrected; it must not be attributed to the other agent. B04 repair's observed checks remain valid, while producer acceptance is a separate outstanding prerequisite before B06. The evidence-based reuse recommendation below is unchanged.

Subsequent producer review found a configured-limit error: when max_members is lower than the public 64-member ceiling, excess declarations reached a repository ValueError/internal 500. Repair `cf13d778` adds an authorized service-level 422 refusal and a fresh-session no-side-effects regression. This is a bounded correctness finding in inherited C work, not evidence identifying which agent originally designed that path. Independent current checks passed 50 producer and 302 boundary/legacy cases, but the two explicitly required interruption seams remain pending. These later review/repair results do not retroactively improve the received-version ratings.

The interruption seams were subsequently closed by f63d13a8: all three new cases and all fifteen recovery-module cases passed, with final independent C/B03 GO. The received-version rubric below remains frozen; current repairs have their own [verification ledger](theiss-handoff-repair-verification.md).

## Recommendation

Reuse this agent for bounded implementation tasks with explicit acceptance examples and independent review. Do not give it sole authority to accept an entire analytical UI or operational feature. The architecture contains valuable work; several ordinary interactions and explicit boundary requirements are incorrect despite green automated checks. Replacing the entire implementation would discard sound foundations. Repair the defects and strengthen acceptance discipline instead.

This is an assessment of observed work, not a benchmark of an identified model. All Git commits use the same human author identity. The resumed agent inherited substantial uncommitted C work; only demonstrable additions/finalization can be attributed to it. C's whole design is not evidence of that agent's independent design ability.

## Reconstructed handoff

- C finalization: `e73c97a8`, `5e242e11`; much of the implementation already existed before the handoff.
- B04: `ef225cb5`, documentation `df73659f`, repair `e496604c`.
- B05: `905cdb89`, `fe5f15fc`, `2e3832d7`, `b40e4442`, `68b82d89`, repair `0161fa35`.
- B05 code and automated checks were reported complete. Required actual-browser synthetic acceptance was explicitly still owed. B06/B07, final docs and full acceptance were not completed.
- The main progress table still labels B03-C active, B04 pending and B05 pending, conflicting with its appended ledger. Dirty planning artifacts are preserved and need coherent bookkeeping after repair.

## Independent verification of the received version

| Check | Observed result | What it establishes |
|---|---|---|
| Frontend full suite | 43 files / 368 tests passed; 208.90 seconds | Existing assertions pass, not complete interaction correctness |
| Frontend build | Passed; Vite reports existing large-chunk warning | TypeScript/bundling succeeds |
| Frontend lint | Passed | Static lint compliance |
| Focused managed backend queries | 103 passed in 49.30 seconds | Tested arithmetic/snapshot/API cases pass |
| G11 direct Linux probe | General dates reach both YTD queries; week 53 raises ValueError | Two actual defects independent of the green suite |
| Select-all direct TS probe | Mixed revision 1/revision 2 pages accepted as complete | Dataset-generation consistency defect |
| Actual browser acceptance | Not performed as received | B05 cannot be accepted from mocked Plotly props alone |

Frontend global coverage was 64.7% lines / 54.01% branches. More informative than those global figures: managed filters had about 38% statement coverage, and the option-enumeration range in managedDashboardApi was uncovered. Conversely, chart conversion had high line coverage while a test explicitly asserted the wrong G03 orientation. Coverage measures execution, not specification correctness.

Docker test DB/Redis were healthy. Backend tests used an isolated alphanumeric run identifier and Linux for libmagic compatibility. An initial reviewer command used a forbidden underscored test-run ID; the harness rejected it before database recreation. That was a review-command mistake, not an application defect.

## Backend findings

Anchors below identify the reviewed commit; line numbers can move during repair. Severity describes impact, not certainty that every user currently hits the case.

| ID | Priority | Evidence and impact |
|---|---|---|
| B1 | High | `dashboard_query_service.py:652` gives G11 the global dates preserved at436; repository142/557 combines them with YTD. A 2026 date interval excludes all prior 2025 rows. Direct actual-service probe confirms it. G11 must ignore that control. |
| B2 | High boundary | Service line 659 constructs prior ISO week 53 unconditionally. Business date 2026-12-31 raises `ValueError: Invalid week:53` because 2025 lacks it. Preserve current data and explicit missing-week prior comparison. |
| B3 | Medium | Service line 959 retains the selected audience in audience-option context; repository line 514 then excludes that selected value from candidates. Selecting A hides valid B alternatives. Tests contain only one audience. |
| B4 | Medium | Query lines 171/187 applies per-statement timeout, with no promised request-wide deadline. Sequential statements and Python assembly can exceed the overall budget. |
| B5 | Medium | Repository lines 432/516 transfers all grouped/profile/option rows; service lines 777/884 caps/pages after assembly. Response limits do not bound transfer or memory. Preserve full SQL sums/counts, bound materialization, and keep reasonable Python derived arithmetic. |
| B6 | Medium defense | Service292 checks graph mapping keys, not actual graph existence/dashboard ownership. Drift can masquerade as empty data. No cross-dashboard leak was demonstrated: SQL already filters dashboard AND graph. |
| B7 | Medium | `models/dashboard_query.py:45` declares a 1 MiB request bound that is never applied. Independently permitted large selections can exceed the accepted normalized-payload limit. |
| B8 | Medium | G04 returns no per-week clipping/full-prior policy metadata; `QueryScope.current_partial_week` stays false. A clipped current bucket is not clearly distinguished from its full prior week. |

The backend's hybrid boundary is not inherently wrong. SQL aggregation followed by bounded, typed Python shares/AWW/means can be simpler to maintain than elaborate SQL. The defect is unbounded transfer/assembly and inaccurate claims that all summary arithmetic runs in the repository. Remediation should correct the bound and description without a speculative rewrite.

Positive evidence: full eligible denominators; pooled OTHERS before nonlinear weekly thresholds; duration20*standard/raw including zero duration; separate real OTHERS identity; ISO G04 matching; undefined AWW exclusion; fresh REPEATABLE READ session before SQL; active VIEW authorization within it; complete generation comparison; parameter-bound allowlisted SQL. C also has useful column-only freshness, atomic publication, heartbeat handoff and namespace cleanup locking, though C's full runtime matrix was not independently rerun in this review.

## Frontend findings

| ID | Priority | Evidence and impact |
|---|---|---|
| F1 | High | `ManagedDashboardView.tsx:168-180` returns before filters at line 193 when audience is required. Initial request at line 339 intentionally has no chart IDs: the user cannot reach the selector needed to obtain charts. Recoverable query errors hide correction controls too. |
| F2 | High | `ManagedDashboardFilters.tsx:374-395` puts Select all/Clear actions into real Select option values. Installed MUI invokes the child click and then its own change handler: Clear is overwritten and sentinels become brand values. Preventing DOM propagation does not stop MUI's own sequence. |
| F3 | High | Candidate pages intentionally exclude already selected values and report their validity separately. The UI renders candidates only and replaces selection with candidates: selected A plus candidate B becomes B. Selected values disappear from menus; only the first 100 candidates are individually reachable. |
| F4 | High | `managedDashboardApi.ts:684,701` compares only definition fingerprint between Select-all pages. Direct diagnostic accepted revision 1+revision 2 pages as complete, restartCount=0. Publication/reset can change data without changing that fingerprint. |
| F5 | Medium | `managedChartConversion.ts:445-474` renders G03 x=years/traces=brands. The agreed comparison requires x=brands/traces=years. A test explicitly asserts the wrong arrangement. |
| F6 | Medium | Converter lines 1026-1041 positions both G11 summary boxes at x=0/y=1.15; all marker traces disable legends. Two summaries overlap and years lack the required visible key. |
| F7 | Medium | G01/G04 converters at lines 464/579 supply no segment text or stack-total annotations; backend annual/weekly paths also return empty annotations. The resource's show_totals capability is unused. Fix the server-owned totals contract and consume it without browser analytical arithmetic. |

F3 is a frontend integration failure against a documented backend contract, not proof that candidate exclusion itself is wrong. Brand Select all is required; absence of advertiser Select all alone is not a finding.

Associated action-state gaps must be repaired too: Select-all error visibility is tied to a busy identifier cleared in finally, and an asynchronous result can overwrite newer filter/clear decisions without a context/cancellation guard. Tests need final controlled-state and outgoing-request assertions, not merely proof that a callback ran.

Positive evidence: isolated managed/unmanaged mounting, no managed fallback to legacy capped queries, explicit unavailable/OUTPUT_LIMIT unions, server arithmetic authority, generic capability dispatch instead of Theiss IDs, distinct pooled identity, preserved dependency versions and reused Plotly wrapper. These are reasons to retain and repair the implementation.

## Why the green suites missed this

- Many UI tests mock already populated chart responses, bypassing the real first-load options-only journey.
- Action tests check callback invocation rather than the final controlled value after MUI's second handler.
- Option tests do not model selected-value exclusion plus multiple pages and changing data generations.
- Conversion tests check trace counts/text while omitting geometry, distinguishable legends or overlapping annotation positions.
- Backend G11 fixtures use a January clock, no global interval and largely current-year assertions.
- Backend option fixtures have one audience; output-limit fixtures are tiny and assert response shape, not transfer bounds.
- Real Plotly browser checks were deferred. That deferral was recorded honestly, but the broader automated interaction-GO language exceeded what was actually demonstrated.

## Evaluation rubric and reuse decision

Ratings are an ordinal review aid, not a statistical model benchmark: 5 = well demonstrated, 4 = sound with contained gaps, 3 = usable with material review needs, 2 = important acceptance failures, 1 = unsafe/unusable as delivered. There is no meaningful weighted average that should hide a first-load blocker.

| Parameter | Rating | Judgment |
|---|---:|---|
| Business and interaction correctness | 2/5 | Most base formulas work, but ordinary audience/brand interactions and G11 scope produce wrong or unreachable outcomes. |
| Architectural separation | 4/5 | Managed boundary, typed wire contracts, fresh snapshot and capability dispatch are worth keeping. Effective scope and option contracts need stronger central semantics. |
| Security and consistency discipline | 4/5, bounded confidence | Active-user/VIEW checks, bound SQL and generation model are strong. Graph drift verification and payload limits are incomplete; option enumeration breaks full-generation consistency. No cross-dashboard leak was demonstrated. |
| Maintainability and typing | 3/5 | Clear modules coexist with a 1,034-line query service, extensive Any, a large converter and duplicated state logic. Inaccurate assurances obscure actual boundaries. Prefer focused refactors, not wholesale replacement. |
| Operational/resource design | 3/5 | Good C transaction/lease/namespace mechanisms; B04 still lacks total deadline and bounded materialization. No production capacity or large-cardinality benchmark was independently established. |
| Test effectiveness | Backend 3/5; UI 2/5 | Real SQL/snapshot integration and literal arithmetic have value. The suite misses required cross-control, generation and calendar cases; some tests validate an incorrect arrangement. |
| Acceptance and handoff discipline | 3/5 | Browser/real-data limitations were recorded, and commits were separated. Automated GO wording and stale progress tables nonetheless overstate clarity and confidence. |

Practical decision: **yes as a supervised implementor; no as the sole feature owner or final acceptance authority on evidence available here.** It is not justified to label all its code poor, nor to approve reuse without conditions. The quality of the architecture is better than the quality of demonstrated user-flow acceptance.

For future work, require:

1. Small ownership-bounded commits with explicit semantic contracts and actual failure/recovery cases.
2. Independent expected results and cross-control fixtures, including two audiences, selected values absent from candidate pages, same-fingerprint publication/reset races and missing prior ISO week 53.
3. Real MUI interaction assertions for final state/request, plus actual browser/Plotly acceptance at desktop and narrow widths before closing the UI block.
4. Resource-bound evidence for both SQL work and transferred/assembled rows; distinguish statement timeout from total deadline.
5. A reviewer who independently checks requirements and can reject green-test completion claims. The implementor must not self-adjudicate all acceptance gaps.
6. Accurate reports: observed, statically inferred, unrun and deferred evidence must stay distinct. Every claimed test should actually assert its named outcome.

Confidence is high for the listed source defects and reproduced G11/generation failures, moderate for broad C operational quality, and limited for real-data capacity/accessibility/deployment because those were not independently exercised. Repair results will be appended separately; fixes by this review team must not be credited retroactively to the received agent.

## Scope cautions

The 31 audit/remediation-file deletions committed in f517577c already appeared as user working-tree deletions at the prior baseline. Their origin is therefore not evidence that the overnight agent created those deletions. Committing user-owned changes may still require separate authorization; instructions from its intervening conversation are not available here, so no unsupported misconduct claim or rating penalty is made.

Current decision: reopen B04/B05 acceptance for bounded repairs, preserve good foundations, then complete the owed synthetic browser gate before B06. B06/B07/D01/V01 remain separate work. No real exports or production data were changed in this review.

## Remediation execution record

Independent repair preflight returned GO after the frontend scope-metadata consumption gap was corrected. Current repair progress and independent evidence are tracked in [repair verification](./theiss-handoff-repair-verification.md). Overall B04/B05 acceptance remains reopened until all repair and browser gates pass. The report above remains the as-received assessment.

## Source and command references

Reviewed production locations: [query service](../../../src/mkobi/services/dashboard_query_service.py), [query repository](../../../src/mkobi/db/repositories/dashboard_query_repo.py), [managed view](../../../frontend/src/features/dashboards/ui/managed/ManagedDashboardView.tsx), [managed controls](../../../frontend/src/features/dashboards/ui/managed/ManagedDashboardFilters.tsx), [managed API client](../../../frontend/src/features/dashboards/api/managedDashboardApi.ts), [chart conversion](../../../frontend/src/features/dashboards/ui/charts/managedChartConversion.ts). Findings describe commit0161fa35; later repaired files may have different line numbers.

Frontend commands ran from frontend/: npm run test -- --run; npm run build; npm run lint. Backend commands checked Docker, then ran the calculation/options/snapshot/API query test files in the Linux test-app image using uv run --no-sync pytest -q -x --tb=short and unique alphanumeric MKOBI_TEST_RUN_ID=handoffbackend20261028a9f31. No current C load test or real-export import was represented as independent evidence.
