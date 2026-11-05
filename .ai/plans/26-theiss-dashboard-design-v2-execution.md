---
id: theiss-dashboard-design-v2-execution
domain: planning
tags: [theiss, dashboard, design-v2, agent-first]
related:
  - 23-theiss-dashboard-implementation-execution.md
  - design/MKOBI_REQUIREMENTS_V2.md
---

# Theiss dashboard design v2 execution

## Purpose

Reconcile the supplied design with the managed dashboard already in the repository. This is the design delta to [plan 23](23-theiss-dashboard-implementation-execution.md). The [primary Markdown requirements](design/MKOBI_REQUIREMENTS_V2.md) govern the delta. The prototype and screenshots establish appearance. Their numbers are illustrative. The original PDF establishes the chart families.

**Status.** Independent preflight approved the dormant DV2-1A implementation on 2026-11-05. The V1 coverage baseline passed. [Product decisions](../problems/02_theiss_dashboard_design_v2_spec.md), [backend review](_code-context/design-v2-backend-review-2026-11-04.md) and [frontend review](_code-context/design-v2-frontend-review-2026-11-04.md).

## Current baseline

| Area | Verified baseline | Design v2 delta |
| --- | --- | --- |
| Producer | Package provisioning, batch admission, preparation and publication are implemented. The isolated public API published 227 synthetic rows and returned eleven chart results for each of four measures at publication revision 1 and reset epoch 0. | Retain the producer, access checks, reset fencing and existing upload work. Check retained-base compatibility during contract freeze. |
| Query | The closed managed query uses brand grouping, scalar category, generation checks and bounded options/results. Explicit brands determine the named groups and the rest can be pooled. | Add mode-specific entity discovery and grouping, category union, shared ranking scopes and typed identities. Keep one backend calculation path. |
| Market charts | Four chart families render with server values, shares and prior-week metadata. G03 groups annual values by brand and year. | G03 reads calendar Jan 1 through the latest comparable year's cutoff for each eligible comparison year. G01/G02/G04 share one global rank. Preserve the accepted ISO prior baseline for G04. |
| Structure charts | Six profile families share a year control. G11 independently compares clock-driven ISO current and prior periods. | Seven charts share the chosen calendar year intersected with the global period. G11 shows one year's real entities and server-supplied axis centres. |
| Presentation | Eleven chart cards, no duplicate duration chart, accessible controls, responsive wrappers, and readable categorical totals and scatter notes. | Six reordered analytical controls, palette A–E with D default, context strip, two sections, specified legends, axis and label rules, and three designated paired rows. |
| Export | Per-chart Plotly PNG is available. | Keep per-chart PNG and add full-dashboard PDF with a consistent filter and generation snapshot and the selected palette. |
| Verification | The two-worker full frontend run passed 449 of 455 tests. The six cases passed in isolation. The full one-worker coverage run passed all 455 tests in 44 files. Prior desktop and narrow screenshots cover earlier repairs. | Verify the new design in the live app at 1920×1080 and 1366×768 with a narrow regression check. Carry forward applicable old acceptance criteria. |

## Confirmed product rules

| ID | Decision | Implementation consequence |
| --- | --- | --- |
| P1 | Entity selection keeps the full filtered market. Explicitly unselected entities contribute to Others. | Apply audience, categories, dates and other real market constraints before the display fold. Preserve market denominators and distinct real/synthetic identities. |
| P2 | With no grouping, show every eligible competitor, ranked by volume. There is no product visibility cap. | An empty selection shows all named competitors. An explicit selection displays the chosen names and a pool when there is a remainder. Keep existing API workload and output safety bounds with explicit refusals. |
| P3 | Scatter centres use all eligible real entities. An observed airing week counts even when the chosen rating is zero. | Count distinct ISO weeks within the selected calendar-year interval. Compute centres before the display fold, show the applicable named points and omit a synthetic pool point. Retire the old year pair, arrows and threshold UI for v2. |
| P4 | Preserve source `N/A` as Unknown. | Keep the existing ingestion interpretation and show Unknown as a separate segment when present. |
| P5 | Deliver PNG per chart and PDF for the full dashboard. | The full PDF uses all eleven chart results, their current context and palette. PPTX is outside this scope. |

## Recommended Others design

Keep grouping in the existing managed query. Retain real entity names on daily rows. Apply the display fold in the same server snapshot that computes totals and shares. Build G11 centres from real entity-week facts before grouping. This supports changing the selection without a reupload and keeps both brand and advertiser views available.

| Placement | Consequence |
| --- | --- |
| Query, option 1 | A user can choose a new named comparison at any time. The existing server fold is sufficient in principle. Extend its mode and empty-selection semantics. |
| Before upload, option 2 | Permanently pooling the source reduces row counts but discards the names and distinct entity-week contributions. It requires a fixed reporting population and shifts classification responsibility to the file producer. |
| During upload, option 3 | Pooling permanently has the same information loss and adds a grouping policy to batch preparation. Retaining the real facts plus materialized pools adds storage, invalidation and policy-version work. |

For example, if two excluded brands aired in the same week, a pooled row has one distinct week. The scatter denominator needs two entity-weeks. Raw entity identities also keep a literal source name `OTHERS` separate from the generated pool. With an open catalogue and ten fixed colour slots, reuse semantic colours deterministically and use names and markers to preserve identity. A decision to move pooling into ingestion would need a different product contract for these behaviours.

The numbered layout in sections 3 and 10 and both supplied mockups specify pairs `[1,2]`, `[5,6]`, and `[7,8]`. Use those explicit pairs when interpreting the incidental references to two pairs. Preserve the existing eleven distinct chart families. The revised G03 and G11 calculations are explicit requirements.

## Execution sequence

| Step | Depends on | Affected components and outcome | Required verification |
| --- | --- | --- | --- |
| DV2-0 · Freeze the contract | Confirmed product rules and source review | Define selection, ranked group membership, tie breaking, date scopes, missing states, typed entity identity and rollout in the existing managed package/query contract. Keep the retained grain, IDs, chart storage order and measures where possible so definition activation can preserve the data fingerprint. Record API request/result examples and integration edges to plan 23. | Independent preimplementation review. Old and revised requests have explicit compatibility outcomes. Verify saved V1 snapshots, compatible activation, reset, stale generation, authorization, cache and data retention contracts. |
| DV2-1A · Entity scope and discovery | DV2-0 | Implement the closed additive scope, mode-aware query-time fold and contextual options on the existing route. Exercise the capability with trusted test definitions while the distributed definition remains V1. | Browser-free API tests for both modes, category OR, typed identities, selection and denominators, search and paging, explicit zero, limits and generation conflicts. |
| DV2-1B · Market rank | DV2-1A | Rank named groups for G01/G02/G04 from one complete market scope in the authorized snapshot. Preserve the existing G04 prior comparison and reuse the group order in the server response. | Literal totals and rank, ties, Others placement, equivalent chart subsets, no duplicate contributions, complete bounded results and V1 regressions. |
| DV2-1-VERIFY · Accept the scope and rank | DV2-1A and DV2-1B | Independently verify the additive API and frozen V1 behaviour before proceeding to the remaining calculators. | Confirm exact generation and ownership checks, totals, bounds, V1 no-op compatibility and shared TypeScript mirrors. |
| DV2-2 · Chart calculations | DV2-1-VERIFY | Add separate G03 YTD window selection, one calendar-year structure scope, shared structure rank, channel layer rank and one-year G11 points and centres. Preserve G04 ISO prior comparison and duration Av semantics. | Literal cross-year and leap-day windows, partial/no-data coverage, prior week 53, unequal-weight scatter example, zero weeks, group pooling, two audiences and four measures. Assert the exact values sent to the UI. |
| DV2-3 · Managed presentation | DV2-2 | Update managed controls, host/query keys, layout, cards, chart conversion and renderer using resource capabilities. Apply the specified order and labels, stable palette identities, legend positioning and real scatter axes. Use an atomic civil-date range and an independently scoped structure year. | Headless control/HTTP tests and callable palette/figure tests. Section-year changes query only G05–G11. Palette changes trigger no data request. Actual Plotly checks cover the axis intersection, long legends, colour identity, supported interactions and target viewports. |
| DV2-4 · Dashboard export | DV2-3 | Keep per-chart PNG. Capture a complete consistent set of eleven figures, active filters, scope and palette for a full PDF. Expose a callable export seam shared by UI commands. Keep page composition separate from query calculations. | Headless tests for snapshot integrity, generation changes, order and palette. Render and inspect PNG and PDF for legibility, pagination and preserved values. |
| DV2-5 · Integrate and accept | DV2-3 and DV2-4 | Reconcile the B05 verifier, B06 host/cache work and B07 real-data acceptance with the revised query contract. Update capability inventory/playbook only for changed public contracts. | Current full frontend coverage, backend contract/integration and static checks, synthetic live API and browser verification, then the original real-data acceptance under plan 23. |

## DV2-0 · Contract freeze and compatibility gate

Independent preflight approved this contract for DV2-1A after adding repository protocol ownership, refusing unfinished marked chart requests, and preserving exact V1 fingerprints and byte bounds. The approval covers dormant implementation and its checks. The earlier backend and frontend reviews provide the architecture and design evidence.

Use the existing `POST /api/v1/dashboards/{dashboard_id}/package-query`. Add one optional closed `entity_scope` object to `DashboardPackageQueryRequest`. Common query fields such as `date_interval`, `profile_year`, `audience`, `measure`, `options`, `chart_ids` and `expected_generation` keep their existing meaning. The example discovers options in advertiser mode with two categories and is valid in the interim contract.

```json
{
  "chart_ids": [],
  "audience": "A1",
  "options": [{"control_id": "entity_ids", "offset": 0, "limit": 100}],
  "entity_scope": {
    "dimension_mode": "advertiser",
    "category_ids": ["C1", "C2"],
    "entity_ids": ["Shared name"]
  }
}
```

- `dimension_mode` is a `DashboardQueryDimensionMode` `StrEnum` with `brand` and `advertiser`. The two lists are set-like, use exact stored canonical values, and obey existing selection, string and normalized byte limits. Their names do not imply new database IDs. An entity input is identified by the pair of mode and value. Response group IDs use `brand:<value>`, `advertiser:<value>` or `others`, with group kind and value supplied separately. The pool is absent from discovery, and a real name `OTHERS` remains selectable.
- Choose the query contract from the frozen trusted definition. Recognize only `DashboardPackageCapability.ENTITY_SCOPE_V2` (`entity_scope_v2`) for this branch. Keep `DashboardPackageManifest.required_capabilities` as `list[LocalId]` and retain its existing acceptance rules for other capability tokens. A V1 definition keeps the V1 payload and current output, including its empty-brand behaviour, and refuses an explicit V2 scope. An opted-in definition requires the V2 scope for both chart and options requests and refuses explicit `category`, `advertisers`, `display_brands` and `active_week_threshold`, including empty or null values. Enforce the mismatch with the existing RFC 7807 `VALIDATION_ERROR` after access and expected-generation checks. A stale expected generation continues to yield the existing 409. Discover the capability from the current binding before selecting the request shape.
- Declare `dimension_mode` and `entity_ids` parameter controls in the trusted resource. The mode control supplies a valid default for the first options request. Theiss uses `brand` to match the current initial mode. Bind category to the existing category field with multiple selection and empty meaning all. `DashboardPackageDefinition.validate_references` checks these declarations when the marker is present. The service selects the allowed canonical `brand` or `advertiser` field by mode. Keep the field-backed legacy filter projection and V1 bindings unchanged. Existing `OptionPage` values and validity use exact strings in the requested mode. The client clears prior-mode selections and discards old-mode responses.
- Options-only calls keep `chart_ids: []` and may omit audience. Brand/advertiser candidates derive from the market context and are unaffected by the display fold or structure year. Category alternatives omit the full category predicate. The mode list comes from the supported mode enum and is available before audience selection. For the V2 category/entity selectors, add bounded optional `QueryOptionControl.search` with literal case-insensitive substring semantics, and keep existing deterministic page order. Reject a supplied search term for V1 or other controls. Count candidates using the same search and exclusion predicates as the page. Validate selected values against the complete contextual relation, independently of search, exclusions and page bounds.
- During DV2-1, a marker-enabled definition can serve options and the completed market chart capabilities. Recognize calendar-year stacked absolute volume, calendar-year eligible-year share and ISO-week bar with prior-year line from the declared kind, period and calculation fields. Resolve the full requested set and validate its capability coverage before calculating any chart or option page. Reject the entire marked request with `VALIDATION_ERROR` if its set includes an unfinished family. This includes an omitted or null `chart_ids` that resolves to all charts, and explicit mixed requests. Keep V1 chart resolution and execution unchanged. Extend the supported V2 set only when the corresponding DV2-2 calculations pass their checks.
- In V2, category values form a bound OR predicate. Entity selection only changes display grouping. An empty selection emits every observed real group in the applicable scope. A nonempty selection emits observed selected groups and the pooled remainder when present. Unobserved labels generate no rows. Market totals, share denominators and prior baselines use the entire eligible relation. Scope resolution, rank, options and chart rows use the same owned repeatable-read snapshot and existing deadline and output budgets.
- Echo normalized V2 `entity_scope` once on `DashboardPackageQueryResponse`. Use the same values for execution and response. The echo describes the normalized request selection. Contextual option self-exclusions and per-chart date/year scopes remain separate. Keep the V1 response key absent with field-local serialization. Independent review accepted this bounded addition.
- Preserve the exact V1 UTF-8 byte boundary produced by the original `DashboardPackageQueryRequest.model_dump_json()`. Before model edits, capture independent V1 serialization evidence for one accepted request with a normalized size of exactly `MAX_REQUEST_BYTES` and one request whose original normalized size is one byte larger and is refused. Include option objects without search. Preserve serialization of existing defaults and omit only absent additive `entity_scope` and nested `search` defaults for a legacy-shaped request. Compare against the captured V1 bytes or their fixed lengths in tests. Avoid blanket `exclude_unset` or `exclude_none` because they change the original boundary. Apply the existing limit to the complete normalized V2 payload.
- Preserve schema version 1, processor identity and version, processing definition, stored measure definitions and order, and chart IDs, order, dimensions and measure IDs. Keep saved V1 definition and queued batch snapshots readable. If later additive resource fields introduce defaults, verify their serialization preserves the original V1 definition fingerprint and no-op apply. Capture the V1 hash from an independent existing snapshot before editing its models. Prove the final V2 definition hash changes while its retained-data hash stays equal. A storage hash mismatch stops compatible activation for review.

Capture the two literal V1 hashes from the repository root before model edits. This uses the current trusted resource loader and fingerprint function, with no database access.

```powershell
uv run --frozen --no-sync python -B -c 'import sys; from mkobi.dashboard_packages.registry import load_dashboard_package; from mkobi.models.dashboard_package import definition_fingerprints; definition, data = definition_fingerprints(load_dashboard_package("theiss")); sys.stdout.write(f"definition_fingerprint={definition}\ndata_contract_fingerprint={data}\n")'
```

The Validator checks the proposed wire examples, the V1 and V2 compatibility matrix, scope and option predicates, typed identity, and unchanged ownership and safety bounds. V2 calculator and presentation contracts are refined at their own preimplementation gates before resource activation.

Parent capture on 2026-11-05 at `9a10e409` yielded definition fingerprint `dfb63bdcd02df5679d1fcb4e1d38862e6f5b0539238739cb9eb89cc9d5158b57` and retained-data fingerprint `51c1ae87e03e8287333a5f2fa207be5e59016e8b50737c9a68d1e5347b4e52c0` from the unchanged Theiss resource. The values match the earlier synthetic API fixture.

Independent V1 boundary capture before model edits accepted exactly 1,048,576 bytes with SHA-256 `150d5058748333b22d1cfba473eff1dceb9c2e69cfcdcc95869390b7aac7dafd`. It refused 1,048,577 bytes with SHA-256 `991d53bae94a54c604e3f9f96f4343e8884f0f88b4d2dad1b30b150b1ce3b72b`. The fixture includes the original defaults, a nested option and multibyte strings.

## DV2-1 · Implementation tasks

These task records live in this plan. Run the slices sequentially with one implementor and keep each slice independently reviewable. Use the repository Docker test workflow and scoped Ruff and mypy checks for changed Python. Run the focused Vitest enum mirror check and frontend typecheck when changing shared wire types.

```yaml
id: DV2-1A
title: Add capability-gated entity scope and discovery
status: in_progress
priority: high
depends_on: [DV2-0]
source_reference: .ai/plans/26-theiss-dashboard-design-v2-execution.md
source_section: DV2-0 · Contract freeze and compatibility gate
description: Extend the existing managed read path while the distributed Theiss definition remains V1.
goals: [typed entity identity, complete market denominator, contextual discovery, saved V1 compatibility]
files:
  - path: src/mkobi/models/dashboard_query.py
    targets: [QueryEntityScope, DashboardPackageQueryRequest, DashboardPackageQueryResponse, QueryOptionControl, GroupIdentity]
  - path: src/mkobi/models/enums.py
    targets: [DashboardQueryGroupKind, DashboardQueryDimensionMode, DashboardPackageCapability]
  - path: src/mkobi/dashboard_packages/models.py
    targets: [DashboardPackageDefinition.validate_references]
  - path: src/mkobi/services/dashboard_query_service.py
    targets: [DashboardQueryService._query_in_snapshot, DashboardQueryService._base_scope, DashboardQueryService._chart_scope, DashboardQueryService._option_pages, DashboardQueryService._option_page, DashboardQueryService._option_context, DashboardQueryService._group_id, DashboardQueryService._finalize]
  - path: src/mkobi/db/repositories/dashboard_query_repo.py
    targets: [RowScope, DashboardQueryRepository.row_conditions, DashboardQueryRepository._group_kind_column, DashboardQueryRepository._group_value_column, DashboardQueryRepository.weekly_prior, DashboardQueryRepository.option_page]
  - path: src/mkobi/interfaces/repository_interfaces.py
    targets: [IDashboardQueryRepository.option_page]
  - path: frontend/src/shared/types/managedDashboard.types.ts
    targets: [QueryEntityScope, DashboardPackageQueryRequest, DashboardPackageQueryResponse, QueryOptionControl, GroupIdentity]
  - path: frontend/src/shared/types/enums.ts
    targets: [DashboardQueryGroupKind, DashboardQueryDimensionMode, DashboardPackageCapability]
  - path: frontend/src/shared/types/__tests__/enums.test.ts
    targets: [backend/frontend enum parity]
  - path: tests/dashboard_packages/test_dashboard_query_entity_scope.py
    targets: [new capability-marked HTTP and compatibility fixtures]
changes:
  - Add the closed scope and authoritative capability match with V1 fallback for V1 definitions.
  - Pass the normalized mode and category set through existing market and option scopes and bind all values in SQL. Keep the current audience-wide coverage metadata semantics. Preserve the category set in the prior-week lookup while clearing the current date bounds.
  - Extend the existing group fold and response identity for the two modes without filtering the market denominator.
  - Add scoped mode and entity discovery and complete independent validity. Add optional keyword-only search to the repository protocol and concrete option_page implementation. Keep existing callers and any affected test doubles aligned with the protocol.
  - Prevalidate the complete marked chart set before any reduction or options read. Use trusted test definitions for V2 API checks. Ship the existing Theiss resource unchanged in this slice.
acceptance_criteria:
  - Existing V1 snapshot, wire results, original normalized byte boundary, fingerprint and no-op preview remain compatible.
  - V2 test definitions exercise options and G01/G02/G04 through the existing HTTP path with no audience requirement for options alone.
  - Include a marked fixture that still declares unfinished chart families. Its explicit unfinished-only, explicit mixed and omitted or null all-chart requests fail before any chart, rank or option reduction. Cover a request that also includes options and preserve the corresponding successful V1 cases.
  - Literal multi-category union, two entity modes with equal labels, real OTHERS, unselected pool, empty selection, all-selected and zero cases yield exact full-market totals.
  - Search and page results remain bounded and selected validity covers off-page values. Percent, underscore and backslash in search have literal meaning. Unsupported or mixed scopes and stale generation keep their typed refusal paths.
tests_to_run:
  - tests/dashboard_packages/test_resource_contracts.py and test_package_lifecycle.py for saved snapshot and no-op evidence
  - tests/dashboard_packages/test_dashboard_query_entity_scope.py, test_dashboard_query_api.py, test_dashboard_query_options.py and test_dashboard_query_calculations.py for real API and calculation fixtures
  - tests/dashboard_packages/test_dashboard_query_snapshot.py and test_dashboard_query_deadline.py for shared scope safety
  - frontend/src/shared/types/__tests__/enums.test.ts and frontend typecheck
```

```yaml
id: DV2-1B
title: Return one bounded server market rank
status: pending
priority: high
depends_on: [DV2-1A]
source_reference: .ai/plans/26-theiss-dashboard-design-v2-execution.md
source_section: DV2-1 · Implementation tasks
description: Expose authoritative ordering for the market stack families from the complete retained scope.
goals: [shared market rank, stable ties, bounded rank transfer]
files:
  - path: src/mkobi/services/dashboard_query_service.py
    targets: [DashboardQueryService._query_in_snapshot, DashboardQueryService._annual_chart, DashboardQueryService._weekly_chart, DashboardQueryService._finalize]
  - path: src/mkobi/db/repositories/dashboard_query_repo.py
    targets: [DashboardQueryRepository._filtered_relation, DashboardQueryRepository._count_and_fetch, DashboardQueryRepository.market_entity_rank]
  - path: src/mkobi/interfaces/repository_interfaces.py
    targets: [IDashboardQueryRepository.market_entity_rank]
  - path: tests/dashboard_packages/test_dashboard_query_entity_scope.py
    targets: [shared market rank and subset cases]
changes:
  - Compute named volume rank once from one verified common retained graph within the current request snapshot. Use the complete filtered period and selected measure and sort by descending volume then stable entity ID ascending.
  - Define market_entity_rank on the query repository protocol and implementation with graph ID, dashboard ID, RowScope, budget and session arguments. Return the exact named-group count and the ordered named IDs within budget, or the count and an empty result on overflow. Keep any affected test doubles aligned.
  - Select the affected market families through their declared annual-total, annual-share and weekly comparison capabilities. Project the same rank onto the groups observed for each result. Append the synthetic pool and keep the prior line separate.
  - Bound rank transfer and retain the existing OUTPUT_LIMIT behaviour. Reuse the rank across results and preserve the V1 ordering branch. Leave comparable YTD and structure-specific ranks to DV2-2.
acceptance_criteria:
  - Combined and separate G01/G02/G04 requests produce the same named order for one generation and scope, with deterministic ties and Others last in the bottom-to-top group list.
  - Literal amounts and denominators survive ordering. Missing groups have no fabricated rows. G04 retains its full-market prior comparison.
  - Rank is computed before transfer limits, and an overflow never produces a partial order or false totals. Work stays inside the existing snapshot and deadline.
tests_to_run:
  - tests/dashboard_packages/test_dashboard_query_calculations.py for rank and bound fixtures
  - tests/dashboard_packages/test_dashboard_query_api.py and test_dashboard_query_snapshot.py for subset, generation and ownership proofs
```

```yaml
id: DV2-1-VERIFY
title: Verify additive entity scope and market rank
type: verification
status: pending
depends_on: [DV2-1A, DV2-1B]
verifies: [DV2-1A, DV2-1B]
verification_steps:
  - review: Check exact scope and rank against the confirmed rules and the approved wire examples.
  - tests: Run the listed Docker backend suites and frontend mirror/type checks. Record focused results with the frozen V1 and capability-marked fixtures identified separately.
  - compatibility: Verify a literal saved V1 snapshot, original fingerprint, no-op preview/apply and V1 request/response. Confirm the distributed resource still declares V1.
pass_criteria:
  - Both slices pass their acceptance criteria with unchanged service access, expected generation, graph ownership, deadline and complete-result bounds.
  - Validator confirms that the proposed later activation fence is still viable and no dormant resource is exposed as the distributed dashboard.
failure_action: Return the failing slice to the implementor before starting DV2-2.
```

## Release and activation

1. Validate DV2-1A and DV2-1B with capability-marked test definitions and the existing distributed V1 resources. The one-worker full coverage baseline passed 455 tests in 44 files, with 75.88% statements, 71.1% branches, 69.03% functions and 76.52% lines. Preserve the separate two-worker failure record.
2. Complete DV2-2 through DV2-4 before shipping a V2 Theiss definition. Prepare its manifest version, capabilities, chart semantics, controls and layout together. Use the same backend, worker and frontend release for activation. Verify a saved V1 binding and queued snapshot using the new code before applying any new definition.
3. Exercise the existing package preview/apply and query APIs in an isolated fixture. Preview must show compatible data. Apply must preserve dashboard and chart IDs, access, stored rows, publication revision and reset epoch while advancing definition revision and fingerprint. Verify old expected generation refusal and refresh of options, query keys and persisted selections. A prepared old batch cannot publish against the new binding even with the same retained-data hash. Keep existing batch and reset checks as the authority.
4. Schedule existing-dashboard activation through the authorized apply operation after compatible preview and a check for active admissions or publishers. Stop on a data compatibility change. A release rollback before activation can keep serving the V1 binding. After activation, first serve the trusted prior V1 resource with code that can still read the activated V2 binding and its queued snapshots. Preview and apply that prior resource through the existing authorized package workflow, then refresh the client generation. The API loads the currently served trusted resource by package key and offers no revision selector. Verify the sequence in the isolated lifecycle fixture before rollout.

## Integration boundaries

- Plan 23 owns ingestion, data clear, publication, the B06 workflow and real-data acceptance. This plan owns the changed dashboard query and presentation. Update the affected active tasks after the decisions and review. Do not finish the superseded G11 visual matrix as a prerequisite for its replacement.
- Keep the useful B05 proofs for access, query bounds, paging, user recovery, responsive geometry and unrelated dashboard behaviour. Preserve the real HTTP test boundary and assertions from the one-worker passing baseline.
- Rebase B06 on the revised host and query keys before approval. The auth review also requires anonymous `POST /client-errors` to remain callable after logout without refreshing credentials or restoring authority.
- UI actions use the same API or callable functions as headless clients. Filtering, sorting, search, pagination and calculations are verified without a browser. Browser tests verify interaction and appearance with real API results.

## Definition of ready

Product decisions are recorded, implementation slices have exact semantic owners and tests, and an independent Validator approves the frozen contract and compatibility plan. Accepted original work stays in its existing records. The design packet remains the source input.
