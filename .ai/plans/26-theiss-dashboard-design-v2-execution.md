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

**Status on 2026-11-08.** The project has accepted 9 of 16 roadmap milestones (**56.25%**), including figure conversion and palettes at the source milestone. The batch delivered 28 of 29 coding items. The PDF writer and empty wheel block release. The live probe and screen typography need repair before presentation acceptance. No target activation or real-data acceptance has been recorded. [Product decisions](../problems/02_theiss_dashboard_design_v2_spec.md), [implementation ledger](27-theiss-dv2-task-batch-roadmap.md) and [independent audit](_code-context/theiss-post-implementation-audit-2026-11-08.md).

## Project roadmap

Each row counts equally once accepted. The percentage measures milestone acceptance across Plans 23 and 26. **Blocked** means a named gate currently prevents the work from starting or being accepted.

| Milestone | Status | Dependencies and remaining work or evidence |
| --- | --- | --- |
| B01–B04 · Resource, provisioning, ingestion and V1 query | Complete | Producer and query contracts independently accepted. [Plan 23](23-theiss-dashboard-implementation-execution.md) |
| DV2-0 · Confirmed design | Complete | Baseline and user decisions. [Confirmed spec](../problems/02_theiss_dashboard_design_v2_spec.md) |
| DV2-1 · Entity scope and market rank | Complete | DV2-0. Accepted at `d0f63624` and `22ec1aef`. |
| DV2-2 · Eleven V2 calculators | Complete | DV2-1. Comparable YTD, structure and scatter accepted. Full package suite 498 passed. |
| DV2-3A · Callable frontend commands | Complete | DV2-2. Accepted at `5f0d3b65`. |
| B06-A0 · Shared session safety | Complete | A0 preflight. Accepted at `83ba630e`, with 507 frontend tests and real cookie ordering. [Browser evidence](_code-context/theiss-b06-a0-browser-verification-2026-11-06.md) |
| DV2-3B · Scoped host and controls | Complete | DV2-3A and A0. Accepted at `a7fafc50`, with 161 focused checks. |
| DV2-3C · Trusted layout and context | Complete | DV2-3B. Accepted at `8ca501ea`, with 76 backend and 115 frontend checks and the Docker frontend build. |
| DV2-3D · Figures and palettes | Complete | Source converter, palette and axes landed in `7096e46f` and `3de7bac1`. Focused frontend rerun passed. Live typography regression from the later PDF change belongs to `038` and the presentation gate. |
| DV2-3-VERIFY · Live V2 browser acceptance | Blocked | `033`, `034`, `038`, `040`, `041` and owned isolated targets. Run public API probe and Plotly matrix. |
| B05 · V1 and shared browser regression | Pending | Accepted B04 and B05 repairs. Recheck the preserved browser behaviors in an owned isolated environment. |
| DV2-4 · PNG and full PDF | Blocked | 004–011 delivered. Fix the PDF writer, measured page geometry and typography in `031`, `032`, `038`. Accept real PNG/PDF artifacts after presentation acceptance. |
| B06 · Batch and reset UI | Blocked | 012–024 delivered. Accept real upload/reset, overlap, authority and cache fencing after B05 and DV2-3-VERIFY. |
| DV2-5 · Integration and activation | Blocked | 025 packaged the V2 resource. Accept the same-build candidate, compatibility and rollback after DV2-4 and B06. |
| B07 · Deployment and real-data acceptance | Blocked | DV2-5, installed evidence `045`–`046`, worker sizing `042`–`044` and `047`, then Codex approval and `028`. Run representative and full 35-member UI import and independent data checks. [Sizing plan](29-theiss-b07-sizing-gate.md) |
| D01/V01 · Documentation and final acceptance | Blocked | Batch documentation landed. Complete release evidence, B07 and D01 before V01. |

**ETA.** The next checkpoints are a nonempty wheel, a real PDF and a corrected live fixture probe. A calendar delivery date requires measured artifact and 35-file verification, an owned environment and an authorized deployment window. No calendar ETA is supported yet.

### Agent ownership

| Agents | Contribution and remaining ownership |
| --- | --- |
| Codex `/root` | Architect and reviewer. Owns the audit, YAML contracts, gate decisions, isolated runtime and browser verification, sizing approval and roadmap updates. |
| `active_task_reconciliation` | Reconciled the active queue and archived superseded contracts. |
| `b03_config_limit_impl`, `b03_crash_window_tests`, `b03_integrated_validation` | Producer limits, interrupted-publication tests and independent B03 acceptance. |
| `b04_api_docs` | Accepted query contract and API documentation. |
| `b05_browser_clock_ops`, `b05_browser_controls_fix`, `b05_browser_environment` | Earlier browser fixtures, time/controls repairs and isolated environment design for A0 and the V2 live gate. |
| `design_v2_contract_plan`, `design_v2_contract_validator` | Sequencing and task contracts, and independent readiness/source acceptance. Independent validation continues at the remaining gates. |
| `design_v2_entity_scope_worker`, `dv2_scatter_acceptance` | Implemented entity scope through the V2 host and A0, and independently accepted scatter, respectively. |
| `design_v2_presentation_research`, `b06_a0_cookie_research`, `dv2_export_research` | Frontend and figures, auth transport, and export technical handoffs. |
| `dv2_layout_worker` | Completed the trusted layout and handed off figure conversion. |
| DeepSeek V4.1 Flash and the batch Validator | Implementor delivered 001–027 and 029. Validator recorded the batch test evidence and follow-ups. The current audit revises the acceptance scope. |
| DeepSeek V4.1 Flash, planned | Implements one YAML repair per coding session. Reports exact paths and artifact/test results for Codex review. |
| Independent Validator and docs-specialist, planned | V01 reviews final candidate evidence. D01 updates release documentation after B07. |

Earlier records also describe Auditor, Researcher, Planner, Implementor and Validator work by role. Individual agent IDs are unavailable for some of that history. The [handoff assessment](_code-context/theiss-handoff-quality-review-2026-10-28.md) records the evidence and reuse decision.

Update this roadmap at each acceptance or blocker change. Record the commit and observed evidence, refresh dependencies and ownership, and recalculate the percentage before starting the next milestone. Refresh the delivery forecast when the remaining work has measured evidence.

## Numbered implementation queue

DeepSeek V4.1 Flash implements one numbered task per session and reports changed paths and verification. Codex owns architecture, audit, independent acceptance, browser and deployment gates, and roadmap status. Tasks marked Pending have no outstanding queue prerequisite. Blocked tasks wait for every ID listed. A task becomes Complete only after Codex accepts the evidence. Tasks that share source files run in sequence even if their prerequisites permit parallel work. Reuse existing layers, callable operations and public APIs. Check AGENTS.md and run tests from the repository root unless a command names another directory. If a requirement conflicts with the supplied contract or a test exposes work outside the task, return the precise finding to Codex.

Tasks 045–047 are bounded verification assignments. The implementor can execute them after Codex authorizes the candidate, environment, inputs and resource envelope. Codex independently accepts the reports, approves values and updates the gates. [B07 sizing handoff](29-theiss-b07-sizing-gate.md).

The [closed implementation ledger](27-theiss-dv2-task-batch-roadmap.md#2-ordering-table-exact-execution-order) records 001–027 and 029 as delivered. The Markdown files in [the archive](../tasks/done/) retain their original dispatch frontmatter. Use this queue and the audit for current status. The archived 003, 010 and 026 have follow-up repairs before their corresponding gates can pass.

| Task | Implementation | Status | Prerequisites |
| --- | --- | --- | --- |
| [028](../tasks/todo/028-apply-approved-import-bounds.yaml) | Apply measured B07 bounds | Blocked | `027`, `G-SIZING` |
| [030](../tasks/done/030-fix-wheel-package-discovery_DONE.yaml) | Restore wheel modules and resources | Delivered | `026` delivered |
| [031](../tasks/todo/031-fix-pdfmake-page-node.yaml) | Repair PDF encoding and test the real writer | Pending | `010` delivered |
| [032](../tasks/todo/032-align-pdf-layout-with-plan.yaml) | Align measured and rendered PDF layout | Blocked | `031` |
| [033](../tasks/todo/033-fix-probe-target-and-publication.yaml) | Bind the live probe to the owned target and publication | Pending | `003` delivered |
| [034](../tasks/todo/034-bind-probe-to-low-budget-api.yaml) | Verify independent request budgets | Blocked | `033` |
| [035](../tasks/done/035-make-installed-release-check-offline_DONE.yaml) | Provide the offline installed verifier | Delivered | `030` |
| [036](../tasks/todo/036-extract-batch-observation-policy.yaml) | Extract pure batch observation policy | Pending | `024` delivered |
| [037](../tasks/todo/037-align-managed-api-error-docs.yaml) | Align managed API error documentation | Pending | None |
| [038](../tasks/todo/038-separate-screen-and-pdf-typography.yaml) | Restore screen typography and preserve the PDF font floor | Blocked | `032` |
| [039](../tasks/done/039-add-api-worker-artifact-parity-check_DONE.yaml) | Provide the API and worker role verifier | Delivered | `035` |
| [040](../tasks/todo/040-validate-probe-option-pages.yaml) | Verify live options pagination and search | Blocked | `034` |
| [041](../tasks/todo/041-normalize-live-probe-transport-failures.yaml) | Bound and sanitize HTTPX probe failures | Blocked | `040` |
| [042](../tasks/todo/042-isolate-sizing-workspace.yaml) | Fix scratch workspace ownership | Pending | `027` delivered |
| [043](../tasks/todo/043-measure-worker-batch-preparation.yaml) | Measure exact worker preparation and merge | Blocked | `042` |
| [044](../tasks/todo/044-add-bounded-sizing-command.yaml) | Add the isolated sizing command and run recipe | Blocked | `043` |
| [045](../tasks/todo/045-verify-candidate-offline-wheel.yaml) | Run the offline installed-wheel gate check | Blocked | `030`, `035`, `G-B07` |
| [046](../tasks/todo/046-verify-b07-api-worker-parity.yaml) | Compare the pinned API and worker with the wheel | Blocked | `039`, `045` |
| [047](../tasks/todo/047-measure-theiss-sizing-inventory.yaml) | Run and reconcile the authorized 35-file measurement | Blocked | `044`, `G-INSTALLED` |

### Codex gate register

| Gate | Status | Prerequisites and acceptance evidence |
| --- | --- | --- |
| `G-PRESENTATION` | Blocked | 033, 034, 038, 040 and 041. Run the DV2-3-VERIFY matrix on the actual marked API and Plotly at 1920×1080, 1366×768 and a narrow viewport. Verify real axes, hover, palettes, accessibility and current authority. |
| `G-B05` | Pending | Accepted B04 and B05 repairs plus isolated V1 evidence. Verify existing browser interactions and managed/unmanaged routing on the same candidate. Use the repaired probe for V1 API parity. |
| `G-EXPORT` | Blocked | `G-PRESENTATION`, 031, 032 and 038. Verify PNG/PDF in Vite dev and production, exact metadata and fonts with independent decoders, actual geometry, runtime bounds and no download after authority changes. Review current dependency findings before release. |
| `G-BATCH` | Blocked | Implementation 012–024 landed. Reconcile public signatures, configured limits, status transitions and permission/refusal evidence with the accepted B03 producer, A0, `G-PRESENTATION` and `G-B05` before final batch acceptance. |
| `G-BATCH-ACCEPT` | Blocked | `G-BATCH` and 024. Verify two-member transfer and authoritative completion, warning Load/Cancel, failures and unknown writes, logout, permissions, reset and stale-read suppression using real API and isolated browser. |
| `G-CANDIDATE` | Blocked | `G-EXPORT` and `G-BATCH-ACCEPT`. Rehearse same-build integration, preview/apply, old-binding and queued-snapshot compatibility, retention, rollback and stale-generation refusal on the packaged candidate. |
| `G-DV2-5` | Blocked | 025 and `G-CANDIDATE`. Verify packaged identity, retained-data compatibility and the recorded activation and rollback procedure. Keep target activation under the applicable release authorization. |
| `G-B07` | Blocked | `G-DV2-5`, accepted B05/B06. Freeze exact artifact IDs, Compose project, owned DB/Redis/staging, authorized target, actual source inventory and finite runtime stop limits. |
| `G-INSTALLED` | Blocked | `G-B07`, 045 and 046. Wheel discovery and the verification tools have been delivered. Collect passing isolated-wheel and matching API/worker results from the pinned candidate before measuring real inputs. |
| `G-SIZING` | Blocked | `G-INSTALLED`, 042–044 and 047. The candidate 35-file inventory has been located. Require a complete bounded run through production preparation and merge. Codex approves exact finite settings, measured headroom and the owned Compose override before 028. [Sizing plan](29-theiss-b07-sizing-gate.md) |
| `G-REAL-DATA` | Blocked | 028, 029 and `G-INSTALLED`. In the authorized environment, check one representative import and then one 35-member logical batch through the real UI. Record input/result reconciliation, query values and all chart/controls evidence. |
| `G-DOCS` | Blocked | `G-REAL-DATA`. D01 records only accepted behavior in the owning API, upload, query and deployment pages and refreshes the capability inventory and verification playbook. |
| `G-FINAL` | Blocked | `G-DOCS`. V01 independently traces the final candidate and evidence to both accepted specs. A failed check returns a scoped coding task to the queue. |

Historical YAML contracts can be read with `git show 3429f433:.ai/tasks/<filename>` for provenance. The numbered specifications and gates above control new dispatch.

### Shared export contract

- Use a discriminated result with an artifact containing bytes, MIME type and suggested filename, or a typed refusal without bytes. Emit a UTF-8 JSON snapshot containing version, mode, exact category and entity IDs, dates, audience, rating, server-resolved year, palette, full display labels and generation provenance. Chart PNG includes chart ID. Keep authority and cache keys internal.
- Initial engineering bounds are one active job, 15 seconds per Plotly image, 30 seconds for PDF encoding and 120 seconds overall. Cap logical width at 1920 px and height at 2400 px, render at scale 2, cap actual decoded pixels at 16,777,216 per image and 48,000,000 per job, and cap metadata at 256 KiB. Limit encoded PNG to 12 MiB each and 48 MiB total, final PDF to 64 MiB and pages to 24. Before allocating, estimate working buffers as decoded RGBA, retained image bytes, one encoded data URL, output and metadata, capped at 384 MiB. Verify actual output limits as well. These are admission bounds, and browser memory and wall time must be measured at `G-EXPORT`. Excess returns a typed refusal. Codex owns any revision based on actual evidence.
- Use A3 landscape with 24pt margins, 12pt gaps and a 9pt floor for chart text after image placement. Split pairs in order when necessary. Refuse if an intact chart still cannot fit. Hold the render slot until work settles and cleans up, including after cancellation.
- Use the exact browser `pdfmake@0.3.13` pin with bundled Roboto, no external URLs, and a small local type boundary. Verify production-only lazy chunks and actual glyphs before accepting export. [Pinned manifest](https://raw.githubusercontent.com/bpampuch/pdfmake/0.3.13/package.json) and [browser documentation](https://pdfmake.github.io/docs/0.3/getting-started/client-side/).

### Shared batch timing contract

- Use 10-second status and metadata reads, 15-second create/finalize/Load/Cancel/clear writes and 30-second member PUTs clipped to the 110-second local admission deadline. Consume AbortSignal and disable automatic retry, auth refresh and transport replay.
- Poll every two seconds after a settled healthy foreground read, at most 300 reads or 15 minutes. Back off transient reads at 2, 5 and 10 seconds then pause. Accept finite Retry-After up to 30 seconds. Coalesce foreground reopen/focus to one read. Uncertain dispatched writes get at most three reads in 45 seconds, with no inferred replay.
- Use one current actor/dashboard/session controller. Validate exact inventory, generation and authority before publishing. Keep all commands callable outside React, use the same operations for UI and API clients, and preserve V1/unmanaged routes and behavior.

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
| DV2-2A · Comparable YTD | DV2-1-VERIFY | Add G03's observed cutoff, bounded comparable windows and latest-year rank. | Literal leap-day, omitted-year, observed-zero and limit cases. |
| DV2-2B1 · Structure year and channels | DV2-2A | Share calendar scope and named rank across G05–G10. Add G10 channel order. | Exact scopes, ratios and channel order, plus duration and Unknown regressions. |
| DV2-2B2 · Observed-week scatter | DV2-2B1 | Reuse structure scope and return bounded G11 points with full-market centres. | Literal weighted-centre, zero-week and ISO-year boundary cases. |
| DV2-2-VERIFY · Accept calculators | DV2-2B2 | Independently check all marked families, existing V1 compatibility and dormant release safety. | Headless full-set, focused regressions and literal fingerprint checks. |
| DV2-3A · Scoped commands | DV2-2-VERIFY | Add callable V2 selection transitions, request construction and cache keys. | Exact body and key identity, declaration-based scopes and civil dates. |
| DV2-3B · Host and controls | DV2-3A and accepted THEISS-B06-A0 | Wire market, structure and option requests with authority and generation fences, and expose the controls. | HTTP request counts, same-actor revision isolation, single metadata refresh, keyboard and option parity. |
| DV2-3C · Trusted layout | DV2-3B | Render the declared headings, controls, rows, context and chart cards. | V1 frozen hashes and layout plus exact marked order and section association. |
| DV2-3D · Figures and palette | DV2-3C | Convert sparse results into pure figures with stable palettes and native scatter axes. | Literal API-shaped results, exact trace/legend/axis semantics and zero requests on palette change. |
| DV2-3-VERIFY · Accept presentation | DV2-3D | Independently verify real requests, Plotly layout and the B06 integration contract. | Frontend suite, headless API parity and actual browser geometry at the target sizes. |
| DV2-4A · Snapshot and commands | Accepted THEISS-B06-A0 and DV2-3-VERIFY | Admit scoped results, capture immutable export state and expose typed callable commands. | Exact chart sets, shared authority, truthful status cards and no partial output. |
| DV2-4B · Plotly images and PNG | DV2-4A | Render bounded offscreen figures and wire the managed chart PNG action. | Exact figure/PNG metadata, abort and failure handling, unchanged V1 and unmanaged modebar. |
| DV2-4C · Full dashboard PDF | DV2-4B | Plan pages from frozen rows and encode them with a lazy PDF/font adapter. | Exact order, pair fallback, embedded labels and metadata, limits and lazy loading. |
| DV2-4 · Accept export | DV2-4C | Independently verify callable parity and rendered files before integration. | Real browser PNG/PDF, font and metadata checks, measured render bounds and stale-download refusal. |
| DV2-5 · Integrate and accept | Accepted THEISS-B06-A0, DV2-3-VERIFY, DV2-4 and VERIFY-THEISS-B06 | Verify shared authority, accepted V2 presentation/export and B06 on the same candidate. Reconcile B07 real-data acceptance and changed public contracts. | Synthetic lifecycle, stale-session and export gates before activation. Carry evidence to B07 for deployed and real-data acceptance under Plan 23. |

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
status: complete
implementation_commit: d0f63624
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
status: complete
implementation_commit: 22ec1aef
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
  - Compute named volume rank once per marked chart request inside the owned snapshot, after resolving and checking the full requested set. Select the first matching market capability from the complete frozen definition, independent of the requested chart subset or layout. The current Theiss definition resolves to the annual volume graph. Require the common retained grain and selected measure. Reuse the existing full mapping ownership check.
  - Use the global dates, audience, category set, mode and named selection. Exclude the synthetic pool in SQL, group observed real values and sum the selected measure. Order by volume descending, then canonical value ascending with deterministic C collation. Keep observed zero and omit absent selections. Reuse the existing count-before-fetch helper and transfer only identities within the smaller graph and total row budget. Options-only and V1 requests do not compute the rank.
  - Define market_entity_rank on the query repository protocol and implementation with graph ID, dashboard ID, RowScope, budget and session arguments. Return the exact named-group count and the ordered named IDs within budget, or the count and an empty result on overflow. Keep any affected test doubles aligned.
  - Select the affected market families through their declared annual-total, annual-share and weekly comparison capabilities. Project the same rank onto the groups observed for each result. Append the synthetic pool and keep the prior line separate.
  - Preserve each chart's counted result rows when refusing overflow. Rank cardinality cannot substitute for chart row count. For equivalent retained grains, every same-scope chart has at least one row per observed named group. Fail closed if an apparently complete result is missing a required rank identity. Preserve the V1 ordering branch. Comparable YTD and structure ranks belong to DV2-2.
acceptance_criteria:
  - Combined and separate G01/G02/G04 requests produce the same named order for one generation and scope, with deterministic ties and Others last in the bottom-to-top group list. Spy through the real repository to prove a single rank call and the same canonical runtime graph for G02-only and G04-only. Confirm no rank call for V1, options-only and refused mixed requests.
  - Literal amounts and denominators survive ordering. Missing groups have no fabricated rows. G04 retains its full-market prior comparison.
  - Fixtures distinguish selected measures, date-period crossovers, equal totals, excluded high-volume category/audience values, real zero and absent names. Rank is computed before transfer limits. Use an overflow with more chart bucket rows than rank entries to prove the refusal retains the actual chart count. Work stays inside the existing snapshot and deadline.
tests_to_run:
  - tests/dashboard_packages/test_dashboard_query_entity_scope.py for the marked fixture and rank authority
  - tests/dashboard_packages/test_dashboard_query_calculations.py for rank and bound fixtures
  - tests/dashboard_packages/test_dashboard_query_api.py and test_dashboard_query_snapshot.py for subset, generation and ownership proofs
```

```yaml
id: DV2-1-VERIFY
title: Verify additive entity scope and market rank
type: verification
status: complete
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

## DV2-2 · Calculator tasks

Use [spec 02](../problems/02_theiss_dashboard_design_v2_spec.md) and the [calculator handoff](_code-context/design-v2-calculator-handoff-2026-11-05.md). Each slice requires independent preflight before edits and acceptance before its successor. Keep task records here. Use trusted marked test definitions on `dashboard_queries.package_query_endpoint` with stable chart IDs, order, dimensions, measures and processor. Retain the distributed V1 resource, request fields, route, storage grain and schema. All reductions use one verified graph each inside the existing authorized Repeatable Read snapshot, with the existing deadline and generation checks. Before any option lookup or reduction, reject the whole marked request with `VALIDATION_ERROR` if the resolved chart set includes an unfinished family. This covers mixed requests and omitted or null `chart_ids` resolving to all charts. Keep V1 dispatch unchanged.

### DV2-2A · Comparable YTD

```yaml
id: DV2-2A
title: Calculate comparable YTD on the G03 graph
type: implementation
status: complete
depends_on: [DV2-1-VERIFY]
risk_level: high
semantic_targets:
  - src/mkobi/models/enums.py::PackagePeriodPolicy
  - src/mkobi/dashboard_packages/models.py::PackageChartDefinition.validate_calculation, DashboardPackageDefinition.validate_references
  - src/mkobi/interfaces/repository_interfaces.py::IDashboardQueryRepository.comparable_ytd_bounds, comparable_ytd_totals (add)
  - src/mkobi/db/repositories/dashboard_query_repo.py::DashboardQueryRepository.comparable_ytd_bounds, comparable_ytd_totals (add)
  - src/mkobi/services/dashboard_query_service.py::DashboardQueryService._validate_v2_chart_set, _query_in_snapshot, _chart_result, _finalize, _comparable_ytd_chart (add)
  - src/mkobi/models/dashboard_query.py::ChartResult and frontend/src/shared/types/managedDashboard.types.ts::ChartResult
  - frontend/src/shared/types/api.types.ts::PackagePeriodPolicy
  - tests/dashboard_packages/test_dashboard_query_comparable_ytd.py (add), test_dashboard_query_entity_scope.py and affected protocol doubles
```

- Admit trusted `grouped_bar` / `comparable_ytd` / `none` with no segment under `entity_scope_v2`. Keep G03 outside `_V2_MARKET_CALCULATIONS`. Dispatch it before legacy annual fallback. Move marked measure validation out of the market-rank branch so all marked chart requests remain checked. Call `_market_rank_source` for market rank only when a market-rank chart is requested. G03-only requests use G03's own verified graph and rank.
- Read `MIN/MAX` eligible dates with one cutoff query on G03, applying global date bounds, audience and category union and ignoring entity display selection. No observations yield `EMPTY` with no YTD payload. The comparison years run from the requested start year, or the earliest observed year without an interval, through `cutoff.year`. Reduce the same eligible audience and categories with global date bounds replaced by the bound year range and `month < cutoff.month OR (month = cutoff.month AND day <= cutoff.day)`. Derive from civil dates before grouping. This handles February 29 in non-leap years without constructing invalid dates in SQL. Use one set-based relation grouped by `(year, group_kind, group_value)` with the existing display fold and full-market observed `MIN/MAX(date)` for each represented year. Reuse `_count_and_fetch`. Transfer no daily rows and issue no per-year queries.
- Keep `TypedRow` keys `year`, `group` and `values.value`. Omit unobserved groups and years, preserve observed zero, rank cutoff-year names by volume descending then canonical ID ascending, append older-only names in canonical order, then Others. After a complete bounded fetch, build `ChartResult.comparable_ytd` with `cutoff` and chronological `windows` containing `year`, `start`, `end`, `observed_start`, `observed_end`. `start` is January 1 and `end` is the cutoff month/day clamped to the calendar year's valid date. Omit the field from V1, unrelated charts and overflow using local serialization. Extend `ChartResult.limit_carries_no_payload` and retain V1 null/default wire fields.
- Independent preflight approved the G03 contract. Use inclusive date bounds that also work for year 9999, and preserve the typed OpenAPI response when omitting the new field. Verify that an unselected entity can set the cutoff, reject a comparable tuple with an invalid declaration or missing capability, and move the unfinished-family fixture to a profile chart.
- Test April 2021–December 2024 with cutoff `2024-02-29`, January 2021 A=60, February 28 2021 Zero=0 and March 1 2021 excluded. Expect 2021 window end `2021-02-28` and observed January start/February 28 end. Omit 2022 with only October data, missing 2023 and 2020 outside the range. Later excluded-audience and excluded-category rows leave cutoff unchanged. With 2024 A=1 and B=9, rank B ahead of A. Cover canonical ties, older-only names, Others, absent pairs, omitted interval, empty interval and exact group/year count refusal with no payload or budget charge. Compare G03 alone and with completed market charts. G05–G11 still fail whole-set validation.

Run `.\Makefile.ps1 test-select tests/dashboard_packages/test_dashboard_query_comparable_ytd.py tests/dashboard_packages/test_dashboard_query_entity_scope.py tests/dashboard_packages/test_dashboard_query_calculations.py -q`.

Accepted in `3a0340f8`. Independent source review and Docker run 52702 passed all 216 query tests, including the actual OpenAPI schema, V1 hashes and no-op activation, and exact output bounds. Scoped Ruff and mypy, the frontend build, and 26 enum checks passed. The finite civil-date workaround is limited to G03. The distributed resource stays V1.

### DV2-2B1 · Structure year and channels

```yaml
id: DV2-2B1
title: Share the structure scope and rank across G05–G10
type: implementation
status: complete
depends_on: [DV2-2A]
risk_level: high
semantic_targets:
  - src/mkobi/dashboard_packages/models.py::PackageChartDefinition.validate_calculation, DashboardPackageDefinition.validate_references
  - src/mkobi/services/dashboard_query_service.py::DashboardQueryService._validate_v2_chart_set, _query_in_snapshot, _market_rank_source, _profile_chart, _measure_family_pair, _sort_profile_rows, _finalize, _resolve_v2_structure_scope (add), _own_selections, _option_page
  - src/mkobi/interfaces/repository_interfaces.py::IDashboardQueryRepository.profile_segments
  - src/mkobi/db/repositories/dashboard_query_repo.py::DashboardQueryRepository.latest_profile_year, market_entity_rank, profile_segments, duration_family_totals
  - src/mkobi/models/dashboard_query.py::ChartResult and frontend/src/shared/types/managedDashboard.types.ts::ChartResult
  - tests/dashboard_packages/test_dashboard_query_structure.py (add), test_dashboard_query_entity_scope.py and affected protocol doubles
```

- Admit only `profile_year` / `display_group` with `stacked_bar` and `duration_seconds` or `share_bar` and one of `ad_type`, `distribution`, `prime_status`, `position`, `channel`. Require `show_duration_average` for marked G05 and bind both raw and standard family companions on the chart for every supported G05 measure. Validate the trusted definition and fail the entire invalid marked request with typed `VALIDATION_ERROR` before calculation or option queries. Preserve V1 validation and dispatch.
- Resolve one year and one named rank for the requested structure set, including G10-only, from the verified canonical common-grain source. Default via one `latest_profile_year` read in the global market scope. Honor explicit 1–9999 even when empty. Set each `QueryScope.profile_year` and intersect the inclusive global range with January 1–December 31. A disjoint range yields `EMPTY` with the year and absent date bounds. No eligible default year also yields `EMPTY`. Skip structure year and rank reads on options-only or G01–G04-only calls. V2 year options derive from the global dates independently of the selected year. Keep an eligible selected year in the candidate relation and validate its membership against the complete relation independently of the current page. Preserve V1 option behaviour.
- Use `market_entity_rank` once on the narrowed structure scope and project that order onto present identities. Append Others when present. Preserve each chart's own exact refusal count on rank overflow and fail closed if a complete result misses a required identity. Reuse the full per-group share and duration reductions, including `duration_scale_seconds * sum(standard) / sum(raw)`, observed zero-duration rows and `ZERO_DENOMINATOR`. Keep G08 `Unknown` distinct through the fold.
- For G10 add keyword-only `rank_segments: bool = False` to `profile_segments`. When enabled, order the complete SQL fold by summed rating volume per canonical channel descending and channel ID ascending on ties. Use segment totals rather than shares. Include contributions in Others once and preserve canonical suffix merging. Assemble `ChartResult.segment_order` bottom-to-top from the bounded SQL result before V1 row sorting can change encounter order. Apply the same omission and limit-payload checks as G03. DV2-3 owns legend reversal. Keep G11 refused at this checkpoint.
- Test shared scope, one year/rank resolution and identical values together or separately, with two audiences, both modes and all four measures. Verify explicit disjoint year, omitted year, ties, zeros, per-chart overflow, canonical graph use and unchanged G01–G04 on structure year change. Request an options-only year page with the selected year outside that page, confirm it remains valid and discoverable on its own page, and assert no structure year or rank resolution. Check an ineligible selected year is invalid. In G10, A has Ch-A=7 and Ch-B=2, and pooled B has Ch-B=12. Expect order Ch-B then Ch-A, A shares `7/9` and `2/9` respectively for Ch-A and Ch-B, and Others' Ch-B share `1`. Add suffix merge and canonical tie cases. In G05 use duration 0 (raw 4, standard 0) and duration 20 (raw 6, standard 6) with scale 20, and assert widths 4 and 6, shares `0.4` and `0.6`, Av 12 seconds and a separate zero-raw case. Exercise a missing G05 flag or family companion and assert typed refusal before any calculations or option queries. Assert G08 Unknown retains its value and share after pooling.

Run `.\Makefile.ps1 test-select tests/dashboard_packages/test_dashboard_query_structure.py tests/dashboard_packages/test_dashboard_query_entity_scope.py tests/dashboard_packages/test_dashboard_query_options.py tests/dashboard_packages/test_dashboard_query_calculations.py -q`.

Accepted in `6179361d` after independent source review, 176 focused checks in Docker run 42247, and 187 query and YTD compatibility checks in run 17272. Scoped Ruff and mypy and the frontend build passed. G11 stays gated until DV2-2B2.

### DV2-2B2 · Observed-week scatter

```yaml
id: DV2-2B2
title: Calculate calendar-year G11 points and market centres
type: implementation
status: complete
depends_on: [DV2-2B1]
risk_level: high
semantic_targets:
  - src/mkobi/models/enums.py::PackageDenominator and frontend/src/shared/types/api.types.ts::PackageDenominator
  - src/mkobi/dashboard_packages/models.py::PackageChartDefinition.validate_calculation, DashboardPackageDefinition.validate_references
  - src/mkobi/interfaces/repository_interfaces.py::IDashboardQueryRepository.profile_scatter (add)
  - src/mkobi/db/repositories/dashboard_query_repo.py::DashboardQueryRepository.profile_scatter (add)
  - src/mkobi/services/dashboard_query_service.py::DashboardQueryService._validate_v2_chart_set, _chart_result, _resolve_v2_structure_scope, _finalize, _profile_scatter_chart (add)
  - src/mkobi/models/dashboard_query.py::ChartResult and frontend/src/shared/types/managedDashboard.types.ts::ChartResult
  - tests/dashboard_packages/test_dashboard_query_structure.py, test_dashboard_query_entity_scope.py and affected protocol doubles
```

- Admit trusted `scatter` / `profile_year` / `observed_weeks`, without segment, legacy scatter config or arrows, only under `entity_scope_v2`. Validate and dispatch before generic profile and legacy scatter. In the marked test fixture bind the structure year control to G11 and remove the legacy threshold control and its layout references. Preserve the distributed V1 definition, threshold validation and arrays. Use the same verified structure scope and rank, including G11-only requests.
- Filter dates before grouping by raw real entity identity from `_entity_value` in the selected mode and `(ISO year, ISO week)`. Reduce each entity to total rating `R` and distinct observed week count `W`, including a zero-rating week once across selected categories and channels. Read one SQL scalar summary with full-relation `N`, `sum(R)`, `sum(W)` and `COUNT(*) FILTER (WHERE <visible entity predicate>)`. An empty entity selection makes every real entity visible. If the count fits the remaining and per-chart budget, fetch only the visible aggregates with a bounded query in the same snapshot. Refuse overflow before fetching points. Order points by the shared named rank. Keep real `OTHERS` identities addressable and exclude the synthetic Others point.
- Return `ChartResult.profile_scatter` with `year`, ordered points (`group`, `total_rating`, `observed_weeks`, `aww = R/W`), and typed `x_center = sum(W)/N`, `y_center = sum(R)/sum(W)`. Use the visible point count for `true_row_count` and budget. For a resolved year with zero visible points return `EMPTY` with zero allocation and scatter metadata. The centres remain known when the eligible market has entities but the selection has no matches. When the eligible market is empty, both centres carry `NO_DATA`, including an explicit disjoint year handled without scatter or structure-rank SQL. An unresolved year returns `EMPTY` with zero allocation and no scatter metadata. Include point identities in `_finalize`'s group list and avoid fabricated rows. Apply local omission and `limit_carries_no_payload` as above. Preserve legacy arrays.
- Test A `(R=500,W=5)` and B `(800,10)` with points `(5,100)`, `(10,80)` and centres `(7.5,1300/15)`, unchanged when only A is selected. Add C `(0,1,0)` for rating/weeks/AWW and expect centres `(16/3,1300/16)` even when C's week is duplicated across channels/categories. Verify January 1 and December 31 of 2018 count as distinct week-1 observations, partial-week clipping, a real `OTHERS` identity, omitted selection, a single entity and exact visible-point refusal. Assert zero allocation and the exact metadata for a selection with no matches, an empty eligible market, an explicit disjoint year and an unresolved year. Verify disjoint G11 skips scatter and structure-rank SQL. Check that an empty or refused chart leaves the later chart's layout-order budget available. Compare G11-only against the combined structure set.

Run `.\Makefile.ps1 test-select tests/dashboard_packages/test_dashboard_query_structure.py tests/dashboard_packages/test_dashboard_query_entity_scope.py tests/dashboard_packages/test_dashboard_query_calculations.py tests/dashboard_packages/test_dashboard_query_deadline.py -q`.

Accepted in `6e5415ba` after independent source review. The full dashboard package run 95769 passed 498 tests. It covers full-market centres, observed zero weeks, calendar and ISO boundaries, exact point budgets, marked resource controls and V1 compatibility. Scoped Ruff, mypy, the frontend build and 26 enum checks passed.

### DV2-2-VERIFY · Calculator acceptance

```yaml
id: DV2-2-VERIFY
title: Verify the marked calculator set and V1 compatibility
type: verification
status: complete
depends_on: [DV2-2B2]
verifies: [DV2-2A, DV2-2B1, DV2-2B2]
failure_action: Return failing slices before starting DV2-3.
```

- Check the implemented family gates at each slice, then exercise omitted and explicit full chart sets with a complete marked fixture. Preserve G04 clipping, full prior ISO week, missing prior week 53 and observed zero. Check graph mapping ownership, ACL, generation, deadline, and per-chart/total limits (defaults 2,000/20,000) using complete relation counts and layout-order allocation. Verify no daily rows, entity-week rows or unselected entity lists cross the repository boundary.
- Reassert the literal DV2-0 V1 definition/data hashes, exact V1 byte boundary, V1 response shape, saved binding, queued publication fence and V1 no-op lifecycle. A marked definition changes the definition hash while preserving the data hash. The distributed resource stays V1.
- From repository root run `.\Makefile.ps1 test-select tests/dashboard_packages -q`, `npm --prefix frontend run test -- src/shared/types/__tests__/enums.test.ts --coverage.enabled=false --maxWorkers=1`, and `npm --prefix frontend run build`. Run `uv run --frozen --no-sync ruff check src/mkobi/dashboard_packages/models.py src/mkobi/models/enums.py src/mkobi/models/dashboard_query.py src/mkobi/interfaces/repository_interfaces.py src/mkobi/db/repositories/dashboard_query_repo.py src/mkobi/services/dashboard_query_service.py` and the same file list with `uv run --frozen --no-sync mypy`. Record marked and V1 checks separately. Independent acceptance gates DV2-3.

Independent review and run 95769 accepted the eleven-chart marked API, V1 snapshots and publication fences, and the retained-data compatibility contract. The distributed resource stays V1 until integration.

## DV2-3 · Presentation tasks

Use the [presentation handoff](_code-context/design-v2-presentation-handoff-2026-11-05.md), [spec 02](../problems/02_theiss_dashboard_design_v2_spec.md) and the [design packet](design/MKOBI_REQUIREMENTS_V2.md). Require independent preflight before each slice and acceptance before its successor. Use a trusted capability-marked test fixture and the existing package query route. Retain the distributed V1 resource and existing managed and unmanaged paths. Each scoped HTTP request has its own server deadlines and result limits. Two valid scoped responses may together carry more rows than one combined request would accept. Use the same scopes in the headless verification and render server refusals directly. Add no client-side competitor cap.

### DV2-3A · Scoped commands

```yaml
id: DV2-3A
title: Build callable V2 selection transitions, requests and cache identities
type: implementation
status: complete
depends_on: [DV2-2-VERIFY]
risk_level: high
semantic_targets:
  - frontend/src/features/dashboards/model/managedDashboardState.ts::ManagedRequestSlot, resolveRequestSlot, normalizeManagedContext, revalidateSelections, parseCivilDate, formatCivilDate
  - frontend/src/features/dashboards/api/managedDashboardApi.ts::managedGenerationSignature, managedDashboardContextSignature, managedDashboardQueryKey, managedOptionPageQueryKey, requestManagedQuery, optionRequest, requestManagedOptions
  - frontend/src/features/dashboards/ui/managed/managedDashboardViewState.ts::buildExpectedGeneration
  - frontend/src/features/dashboards/__tests__/managedDashboardApi.test.tsx and ManagedDashboardFilters.test.tsx
```

- Select V2 from the trusted binding's `entity_scope_v2` capability. Resolve control bindings by declaration, chart scope from the accepted calculator tuples and presentation order from layout. Build the market and structure requests through one callable V2 normalizer. Emit exact deduplicated, deterministically sorted category/entity IDs in `entity_scope` and omit legacy entity and threshold fields, including explicit nulls. Emit explicit market G01–G04 without `profile_year`, and structure G05–G11 with the selected year or an omitted year. Options-only requests always use `chart_ids: []`. Preserve the V1 wire path.
- Keep `['managedQuery', dashboardId]` and `['managedOptionPage', dashboardId]` prefixes for B06. Under them key V2 by actor ID, session revision, full generation signature, scoped normalized context and exact response-shaping request fields. Include chart IDs and every option control ID, offset, limit and literal search as applicable. Distinguish explicit `[]` from null and omitted chart selection. A mode change changes both analytic identities even for equal entity strings. A year change affects only the structure identity. Search affects only the requested option operation. Palette is outside all analytic identities. Treat actor ID and session revision as pure key inputs here. DV2-3B wires the shared authority. Keep credentials out of keys.
- Add callable transitions for mode and selections. Commit mode change and clear prior-mode entity IDs atomically. Preserve exact IDs and clear the category or entity list for the full-population action. Validate complete `YYYY-MM-DD` endpoints and commit a same-day or forward interval as one change. Keep civil string comparison in the transition and local `Date` conversion at the picker boundary. Correct year 1–99 mapping and test both supported endpoints, leap validity, reversed dates, clear and DST.
- Verify the literal request bodies, options-only scope, normalized set equivalence, equal labels in different modes, different actors and same actor with different revisions, publication/reset and definition changes, option search/paging and V1 key/body regressions. Verify legacy field omission and that no UI-specific state changes the command contract.
- Independent preflight approved this callable slice. Build request bodies without adding a transport. DV2-3B sends them through the shared client after A0 and owns single-send handling and 409 recovery. Key identity includes the nine response generation fields and exact chart ID field presence. Keep Gregorian validation independent of local time and keep A0 and host changes out of this slice.

Run `npm --prefix frontend run test -- src/features/dashboards/__tests__/managedDashboardApi.test.tsx src/features/dashboards/__tests__/ManagedDashboardFilters.test.tsx --coverage.enabled=false --maxWorkers=1`.

Accepted in `5f0d3b65`. Independent source review, 70 focused Vitest cases, ESLint and the production build passed. The shared date adapter now supports civil years 1–99. DV2-3B must send the exact builder-produced body used to form the cache key.

### DV2-3B · Host and controls

```yaml
id: DV2-3B
title: Admit scoped results and wire parity controls
type: implementation
status: complete
depends_on: [DV2-3A, THEISS-B06-A0]
risk_level: high
semantic_targets:
  - frontend/src/features/dashboards/ui/managed/ManagedDashboardView.tsx::ManagedDashboardView, ManagedBody, HeaderRegion
  - frontend/src/features/dashboards/ui/managed/managedDashboardViewState.ts::buildExpectedGeneration and ManagedDashboardQueryLifecycle
  - frontend/src/features/dashboards/api/managedDashboardApi.ts::useManagedDashboardQuery, useManagedOptionPage, requestManagedQuery, requestManagedOptions, classifyManagedQueryError
  - frontend/src/features/dashboards/api/dashboardApi.ts::dashboardApi.getDashboard, useDashboard
  - frontend/src/features/dashboards/ui/DashboardView.tsx::DashboardView and frontend/src/shared/auth/identity.ts::useAuthIdentity and frontend/src/shared/auth/tokenStore.ts::getAuthenticatedSessionAuthority (read accepted A0 seams)
  - frontend/src/features/dashboards/model/managedDashboardState.ts::useManagedDashboardControls, revalidateSelections
  - frontend/src/features/dashboards/ui/managed/ManagedDashboardFilters.tsx::ManagedDashboardFilters, ManagedFilterControl, MultiSelectControl, DateIntervalControl
  - frontend/src/features/dashboards/__tests__/ManagedDashboardView.test.tsx, ManagedDashboardFilters.test.tsx, managedDashboardApi.test.tsx, dashboardApi.queryKey.test.tsx
```

- Send initial global option pages on the market request. Before audience selection send discovery with `chart_ids: []` and defer both chart sets. Request the year page and selected-year validity with structure. Display the server-resolved year without writing an explicit selection to mirror a default. On a year-only transition keep the market results and chart identities. While structure is pending, retain accepted year candidates only within the same actor, full generation and global context. Keep chart and option failures separate.
- Run subsequent pages, literal entity search and their retries through the callable options-only command. Drop stale pages and pending operations when actor, revision, mode, analytic context, search or generation changes. Apply category validity first from a matching accepted response carrying those selections. If it changes the category set, commit that transition, discard downstream entity/year validity from the old context, and request fresh matching validity before pruning those selections. Apply complete-relation validity against the exact selections sent, preserving eligible off-page values. The complete population action clears the list even during search. Do not enumerate candidates for it. Preserve V1 option semantics and app header/action availability.
- Wait for the shared auth actor and a live A0 session revision. Use one `['dashboards', dashboardId, actorId, sessionRevision]` detail key builder for the route's initial read before managed/unmanaged discrimination and the forced V2 metadata fetch. Preserve the dashboard prefix and the V1/unmanaged response and navigation behavior. Never admit metadata from another authority or fall back to an actorless cached detail. Gate cached and live metadata, chart and option responses on current authority, with full generation and scoped request identity where applicable. Propagate cancellation to all HTTP calls.
- On a typed `DASHBOARD_PACKAGE_GENERATION_CONFLICT`, synchronously fence the old generation, abort its direct page/search and chart work, and await cancellation of its exact market, structure and option query keys and the exact actor/revision detail key before forcing metadata. Recheck authority after cancellation. Coalesce concurrent conflicts into one `staleTime: 0`, `retry: false` detail fetch for that recovery. Disable default retry and focus/reconnect/manual replay of conflicted V2 keys. A compatible refreshed binding creates fresh requests under fresh keys. A missing, unchanged, incompatible or denied refresh, or a further conflict on the rebound requests, ends that attempt. A terminal authority failure suppresses both chart sets, options and export eligibility. A transient structure failure can retain the current market result.
- Use one labelled civil-range trigger with the locked Community MUI `DateCalendar` in a popover or dialog. Draft start and end locally, commit once through the callable transition, cancel draft on dismissal and restore focus. An incomplete draft sends no request. Keep category, audience, mode and entity changes on the same transitions used by programmatic calls.
- Test exact request counts, audience-absent discovery, off-page validity, category pruning before fresh entity/year validity and year-only market preservation. For concurrent 409s use delayed old metadata/chart/option completions and changed binding/control IDs. Assert abort and exact awaited cancellation precede the single forced GET, no stale data or old-key replay, and same-actor relogin isolation. Exercise terminal authority and transient section failures independently. Test keyboard start/end, same day, dismissal, focus restoration and no draft request.
- Consume the accepted [THEISS-B06-A0 authority](../tasks/THEISS-B06.yaml). Preserve B06's dashboard-prefix matching and current action seam. B06-C owns the awaited post-upload/reset barrier, cache removal, storage epochs and action mounting. DV2-5 verifies both paths together and carries `VAL-B06-02` through the integrated regression.
- A0 is accepted at `83ba630e`. Its 88 focused cases, 507-case coverage retry, production build, ESLint and real cookie verification passed. [Browser evidence](_code-context/theiss-b06-a0-browser-verification-2026-11-06.md).
- Independent preflight approved DV2-3B. Validate forced metadata inside the query function before it can enter the shared detail cache. Use one actor and revision key for initial detail, V1 refresh and V2 recovery. Keep the last authority-owned header during recovery and block stale chart, option and export admission. Category validity settles before entity or year validity is applied. Keep V2 selections in memory for this slice and leave persistent restoration to B06-C.
- Reserve the exact detail key through recovery. Check admission before ordinary dispatch and at cache publication so a routine response settling during cancellation cannot replace accepted metadata. B06-C must explicitly supersede a held recovery when an authorized upload or reset advances the dashboard generation. Keep routine refreshes on the accepted reservation path.
- Accepted in `a7fafc50` after independent source review, 161 focused dashboard and unmanaged regression cases, ESLint and the production build. The rebound tests verify exact changed chart and control IDs, a single validated forced read, and stale ordinary writes rejected at the shared cache boundary.

Run `npm --prefix frontend run test -- src/features/dashboards/__tests__/ManagedDashboardView.test.tsx src/features/dashboards/__tests__/ManagedDashboardFilters.test.tsx src/features/dashboards/__tests__/managedDashboardApi.test.tsx src/features/dashboards/__tests__/dashboardApi.queryKey.test.tsx --coverage.enabled=false --maxWorkers=1`.

### DV2-3C · Trusted layout

```yaml
id: DV2-3C
title: Render the trusted dashboard rows, headings and chart cards
type: implementation
status: complete
depends_on: [DV2-3B]
risk_level: high
semantic_targets:
  - src/mkobi/dashboard_packages/models.py::PackageLayoutSection
  - src/mkobi/models/dashboard_package.py::definition_fingerprints, DashboardPackageApplyResult.binding.snapshot (regression boundary)
  - src/mkobi/api/routes/dashboard_packages.py::apply_dashboard_package_endpoint (OpenAPI boundary)
  - frontend/src/shared/types/api.types.ts::PackageLayoutSection
  - frontend/src/features/dashboards/ui/managed/managedDashboardLayoutState.ts::resolveLayoutSections, sectionGridColumns
  - frontend/src/features/dashboards/ui/managed/ManagedDashboardLayout.tsx::ManagedDashboardLayout
  - frontend/src/features/dashboards/ui/managed/ManagedDashboardView.tsx::HeaderRegion, ManagedBody
  - frontend/src/features/dashboards/ui/managed/ManagedChartCard.tsx::ManagedChartCard
  - tests/dashboard_packages/test_resource_contracts.py and test_package_provisioning_api.py
  - frontend/src/features/dashboards/__tests__/ManagedDashboardLayout.test.tsx and ManagedChartCard.test.tsx
```

- Add an optional heading to the layout section and TypeScript mirror. Use field-local omission when absent so trusted V1 dumps and hashes remain identical. Validate and render headings, chart titles and the section-year control from a marked fixture. Keep chart IDs, retained measure/dimension order and section references. Preserve exact rows `[1,2]`, `[3]`, `[4]`, `[5,6]`, `[7,8]`, `[9]`, `[10]`, `[11]`. The first market and structure rows receive their approved headings, with the year control beside the structure heading. Keep pairs at desktop widths and stack on narrow screens.
- In the marked fixture and final definition, bind the global Period control to G11 explicitly. G11 intersects it with the shared structure year, so the declared scope must match the calculation. The V1 resource keeps its original control references.
- Backend and frontend preflight approved this slice. Use a local `PackageLayoutSection` wrap serializer that omits an absent heading from both dump modes and a local schema hook that preserves the typed response under Pydantic 2.6.4. Use a dedicated presentation fixture so the market-rank test can keep its reversed layout row. Forward the V2 control props to the section, use the accepted resolved year, suppress the in-body dashboard title and description, and keep the shared app header and action slot.
- Render one wrapping title per chart with the approved styling, one context summary with full labels and accessible details for chart-specific scope and observed coverage. Keep the shared header and existing action slot accessible on loading and errors. Verify exact declared order, two section headings, year-control placement, label wrapping, one title per chart and no duplicate duration card. Verify both literal DV2-0 V1 hashes and saved binding serialization plus marked data compatibility. Inspect the actual apply operation's `200` OpenAPI response through `DashboardPackageApplyResult.binding.snapshot.layout.sections` and assert optional string heading, following schema references. Assert marked apply emits the heading and V1 apply omits it. Preserve typed serialization when omitting the field.
- Keep the approved Theiss display copy in trusted resource labels and a small marked-presentation JSON dictionary for dynamic singular and plural mode labels. The wire retains stable mode and selection IDs. Use declared or supplied labels for other managed packages.

Run `.\Makefile.ps1 test-select tests/dashboard_packages/test_resource_contracts.py tests/dashboard_packages/test_package_provisioning_api.py -q` and `npm --prefix frontend run test -- src/features/dashboards/__tests__/ManagedDashboardLayout.test.tsx src/features/dashboards/__tests__/ManagedChartCard.test.tsx --coverage.enabled=false --maxWorkers=1`.

Accepted in `8ca501ea` after independent review, 76 backend checks, 115 focused frontend checks, scoped Ruff and mypy, ESLint and native and Docker frontend-stage builds. The frontend test fixture stays inside the Docker build input. The marked test resource preserves the retained-data fingerprint and the V1 resource and definition hashes remain frozen. Docker `npm ci` reported 31 audit findings in the existing lockfile, including two critical.

### DV2-3D · Figures and palette

```yaml
id: DV2-3D
title: Convert scoped results into sparse palette-aware figures
type: implementation
status: complete
depends_on: [DV2-3C]
risk_level: high
semantic_targets:
  - frontend/src/features/dashboards/ui/charts/managedChartConversion.ts::convertManagedChartPresentation, classifyManagedChart, escapeHtml
  - frontend/src/features/dashboards/ui/charts/managedChartPalette.ts (add callable V2 palette catalogue and identity mapping)
  - frontend/src/features/dashboards/ui/charts/ManagedChartRenderer.tsx::ManagedChartRenderer
  - frontend/src/features/dashboards/ui/managed/ManagedDashboardView.tsx::ManagedV2DashboardView and ManagedChartCard.tsx::ManagedChartCard
  - frontend/src/features/dashboards/ui/charts/managedChartConversion.test.ts and ManagedChartRenderer.test.tsx
  - frontend/src/features/dashboards/__tests__/ManagedDashboardView.test.tsx
```

- Extend the existing callable converter with a verified V2 presentation path and keep V1 default behavior. Use sparse per-series indexes and stable categorical ID coordinates with escaped tick labels and explicit ordering. Preserve numeric positions where annotations require them. Keep work proportional to returned observations and supported metadata. Avoid dense group/period or group/segment grids. For G04 retain a shared ordered week index and real nulls in the prior line to preserve gaps. Build fresh data/layout without mutating results. Consume server values, rank, windows, segment order and centres without recalculating them.
- Use one marked chart drawability classification for the card, renderer and export. A share-only chart with unavailable shares remains unavailable even when its absolute values exist. Treat G11 with known centres and zero visible points as a separate state from an empty market and an unresolved year.
- G01/G02/G04 use server trace order bottom-to-top, Others on top, reversed right-hand legend and a separate neutral G04 prior line last. Preserve totals, prior gaps, real zero and exact hover values. Use vertical segment labels with hover fallback on G04. G03 groups by stable entity ID, uses a chronological year legend above the plot and anchors vertical labels inside at the bar start with hover fallback. Report actual observed bounds and missing window ends. Hide Y axis and grid on G01–G04. G05–G09 show descending named rank top-to-bottom with Others last and horizontal wrapping legends above. Keep G05 absolute widths, percentage labels and a right-side Av rail keyed by group ID with known zero and typed unavailability. Preserve G08 Unknown. G10 uses server `segment_order` bottom-to-top, reversed right-side legend with full canonical channel labels and named rank left-to-right. Use supplied shares for share bars and retain exact values in hover.
- G11 plots exact weeks and AWW in server order with point labels and full hover including total rating. Pad finite linear display ranges to contain both visible points and supplied centres, including degeneracy and zero. Use native X and Y axis lines with `anchor: 'free'`, `showline: true`, `showgrid: false`, `zeroline: false` and `fixedrange: true`. Project the opposite centre to its paper domain using `domainStart + (centre - rangeMin) / (rangeMax - rangeMin) * (domainEnd - domainStart)`. Preserve hover and responsive resize. Distinguish known market centres with no visible points from empty market and unresolved year. Keep legacy scatter isolated.
- Assign explicit `legendrank` values with G04 `legend.traceorder: 'normal'` so the separately ranked neutral prior line stays last. Keep G10 stack order and legend order independent.
- Use the five approved palettes from [the palette source](design/implementation/chartPalettes.ts), default D and validated local persistence under `mkobi.dashboard.chart_palette.v2`. Expose a callable palette selection/figure input shared with UI and export. Assign stable slots by typed entity and mode, year or canonical segment ID. Reserve neutral entity colour for the typed pool where entity is encoded by colour, keep segment/year colours on pooled bars, and use deterministic reuse plus distinguishing markers or patterns where supported. Keep labels and full hover. Palette updates change presentation and export state without any analytic request.
- Use `ManagedDashboardFilters.headerExtra` for the palette selector between the analytical controls and the shared context. Pass the typed marked figure input from the V2 host through the existing card and renderer. Independent preflight approved this path.
- Test literal API-shaped results, large sparse cardinality, identical labels with different typed IDs, exact trace/legend direction, zero/gap/Unknown/Av, YTD coverage and all palette IDs. Verify stable identity across filtering. For G11 verify the weighted centres, one point, a centre outside visible points, negative rating, zero and all empty states. Assert native axis configuration, projected intersection and no auxiliary axis shapes.

Run `npm --prefix frontend run test -- src/features/dashboards/ui/charts/managedChartConversion.test.ts src/features/dashboards/ui/charts/ManagedChartRenderer.test.tsx src/features/dashboards/__tests__/ManagedDashboardView.test.tsx --coverage.enabled=false --maxWorkers=1`.

### DV2-3-VERIFY · Presentation acceptance

```yaml
id: DV2-3-VERIFY
title: Verify scoped API parity and actual Plotly presentation
type: verification
status: blocked
depends_on: [DV2-3D, '033', '034', '038', '040', '041']
verifies: [DV2-3A, DV2-3B, DV2-3C, DV2-3D]
failure_action: Return the failing slice before starting DV2-4.
```

- Run the focused commands above, `npm --prefix frontend run lint`, `npm --prefix frontend run build` and `npm --prefix frontend run test -- --maxWorkers=1`. Verify the touched backend layout model with `uv run --frozen --no-sync ruff check src/mkobi/dashboard_packages/models.py` and `uv run --frozen --no-sync mypy src/mkobi/dashboard_packages/models.py`. Record marked and V1 results separately.
- Use the isolated fixture and credential/cleanup boundaries in the [browser verification recipe](_code-context/theiss-browser-validation-recipe.md) and [agent verification playbook](../../docs/99-reference/agent-verification-playbook.md). Adapt to a trusted marked fixture. First run the same two scoped POST bodies and options-only commands headlessly. Record exact chart sets, returned generation and status, and each request's independent budget/deadline. Verify the case in which both scoped requests succeed and a combined request hits its total-row budget. Check stale expected-generation refusal and same-binding V1 behavior. Carry the scoped recipe and per-request limit distinction to the existing DV2-5 playbook update.
- For the marked live fixture, mount only its manifest, charts, filters and layout as read-only overrides in the isolated API and worker. Use the complete marked HTTP test resource with the accepted DV2-3C order, headings, titles and Period control references. Preserve processing and metrics, the chart storage order and retained data hash. Provision a separate V1 dashboard before applying the override and keep its frozen binding for regression checks. Publish synthetic rows through the public managed batch API with an isolated worker and shared staging. Separate a small geometry category with known G11 centres from the large paging and search category. Record both fingerprints, the publication outcome and an unchanged distributed V1 resource, then remove the owned services and data after verification.
- In real Plotly at 1920×1080, 1366×768 and a narrow viewport, check the three pairs, right and wrapping legends, full labels, range keyboard flow and page width. Assert G11 native axis intersection at the known supplied centres before and after resize. Try zoom/pan and confirm fixed axes, then verify hover. Verify market chart identity across a year change, no HTTP on palette change, authority failure suppression, and managed, V1 and unmanaged navigation. Capture evidence from real API data and actual rendered axes. Activation and rendered export acceptance remain in their later slices.

**Export handoff.** Accepted B06-A0 and DV2-3-VERIFY gate DV2-4. Full-dashboard export readiness requires the exact declared market and structure chart sets with one result per chart, matching current actor, session revision, full generation and scoped selection. Capture palette and the server-resolved year with the coherent result envelope. Recheck current authority before capture and again before releasing an artifact, including after asynchronous rendering. Refuse full PDF for any `OUTPUT_LIMIT`, missing, duplicate or unexpected result, or an incoherent envelope. Render complete labelled empty and unavailable states truthfully in the PDF. Suppress chart PNG when its result has no drawable figure. DV2-4 owns the callable output and render checks.

## DV2-4 · Export tasks

Use the [export handoff](_code-context/design-v2-export-handoff-2026-11-05.md) and [spec 02](../problems/02_theiss_dashboard_design_v2_spec.md). Require independent preflight before each slice and acceptance before its successor. The V2 UI and programmatic caller use the same exported commands and the already accepted scoped query results. Test the commands headlessly with injected render and encoding adapters. The production Plotly adapter runs in the existing browser runtime. Keep server query behavior, V1 and unmanaged rendering, and the distributed V1 resource intact. Use trusted capability-marked fixtures through acceptance.

### DV2-4A · Snapshot and commands

```yaml
id: DV2-4A
title: Capture immutable authorized snapshots for callable exports
type: implementation
status: delivered
depends_on: [THEISS-B06-A0, DV2-3-VERIFY]
blocked_by: [Independent DV2-4A preflight]
risk_level: high
semantic_targets:
  - frontend/src/features/dashboards/model/managedDashboardExport.ts::captureManagedExportSnapshot, exportManagedChartPng, exportManagedDashboardPdf (add)
  - frontend/src/features/dashboards/ui/managed/ManagedDashboardView.tsx::ManagedDashboardView, ManagedBody (accepted scope, authority and labels)
  - frontend/src/features/dashboards/api/managedDashboardApi.ts::managedGenerationSignature and accepted scoped request key builders (read seams)
  - frontend/src/shared/auth/tokenStore.ts::getAuthenticatedSessionAuthority (read accepted A0 seam)
  - frontend/src/features/dashboards/ui/charts/managedChartConversion.ts::convertManagedChartPresentation (reuse)
  - frontend/src/features/dashboards/model/managedDashboardExport.test.ts (add)
```

- Capture synchronously at invocation from the trusted binding, accepted market and structure request identities and envelopes, active palette and shared label resolver. Validate the current actor, session revision, dashboard, full generation and exact scoped contexts. Freeze declared layout order, figure inputs, full human labels and the server-resolved structure year. A null year requires an accepted unresolved year. Keep palette captured throughout rendering. Use accepted data and labels, independent of visible DOM, Plotly interaction state and incomplete candidate pages. Report missing required context explicitly and issue no analytic request from export.
- For full PDF require the exact distinct market and structure chart sets from the binding and one matching result per ID. Reject missing, duplicate, unexpected, stale or `OUTPUT_LIMIT` results and inconsistent generation or scope. A coherent `EMPTY` or unavailable chart produces one labelled status placeholder in its declared position. Keep known zeros drawable and preserve partial-data notes. For PNG require the target's current accepted result, drawable figure and current server-resolved year evidence. A limit on an unrelated chart does not block this PNG when the target and context are complete.
- Commands return a typed artifact with bytes, MIME and suggested filename, or an actionable refusal without bytes. Share the accepted figure converter and inject adapters for headless verification. Check live authority, generation and captured scoped request identities before render, between awaited work and immediately before release. Stop further work and discard late completion after authority loss or cancellation. Never release a partial document. The browser caller repeats the guard immediately before download.
- Define the versioned UTF-8 metadata projection shared by PNG and PDF. Include `dimension_mode`, exact `category_ids`, `date_from`, `date_to`, `audience_id`, `rating_type`, exact `entity_ids`, resolved `structure_year`, `palette_id`, full human labels and generation provenance. Include chart ID for PNG. Exclude actor ID, session revision, credentials and cache keys. Use full labels in visible captions and reserve raw IDs for metadata unless they are actual source labels.
- Test missing, duplicate, unexpected and limited results, exact scope/generation identity, same-actor relogin, late authority loss, partial and all-empty PDF placeholders, known-zero PNG and PNG with an unrelated limited chart. Test immutable palette, labels and year, deferred adapter failure, no partial bytes and zero export-triggered data requests.

Run `npm --prefix frontend run test -- src/features/dashboards/model/managedDashboardExport.test.ts --coverage.enabled=false --maxWorkers=1`.

### DV2-4B · Plotly images and PNG

```yaml
id: DV2-4B
title: Render bounded Plotly figures and write managed PNG metadata
type: implementation
status: delivered
depends_on: [DV2-4A]
blocked_by: [Independent DV2-4B preflight]
risk_level: high
semantic_targets:
  - frontend/src/features/dashboards/ui/charts/managedChartExportRenderer.ts (add Plotly image adapter)
  - frontend/src/features/dashboards/model/managedPngMetadata.ts (add bounded PNG metadata writer)
  - frontend/src/features/dashboards/ui/managed/ManagedChartCard.tsx::ManagedChartCard and ManagedDashboardView.tsx::ManagedBody
  - frontend/src/features/dashboards/ui/charts/ManagedChartRenderer.tsx::ManagedChartRenderer and frontend/src/shared/components/PlotlyComponent.tsx::PlotlyChart (existing config seam)
  - frontend/src/features/dashboards/model/managedPngMetadata.test.ts (add), frontend/src/features/dashboards/__tests__/ManagedChartCard.test.tsx and frontend/src/features/dashboards/ui/charts/ManagedChartRenderer.test.tsx
```

- Confirm the existing Plotly bundle's figure-object `toImage` interop in Vite development and production. Build fresh figure objects using captured context and palette. Render in Plotly's offscreen path with explicit logical dimensions, white background and `scale: 2`. Choose sizing from the intended output, independently of viewport and current Plotly zoom or series toggles. Preserve source values, legends, scope notes and native scatter axes.
- Freeze explicit finite logical size, per-image and cumulative decoded pixels, metadata, temporary buffers, encoded bytes and render-time limits in preflight. Admit one in-flight browser export at a time across PNG and PDF and refuse overlapping requests. Stop scheduling work after timeout, failure, cancellation or lost authority. Keep the slot until the active adapter settles and disposes its resources, including when the adapter cannot interrupt. Check actual bytes before release. Refuse over-limit output without reducing data or cropping labels. Dispose application-owned resources on all terminal paths. Plotly owns its internal offscreen host.
- Insert one uncompressed PNG `iTXt` chunk keyed `mkobi.export.snapshot.v1` with UTF-8 snapshot JSON and valid CRC before `IEND`. Validate signature and chunk boundaries and preserve other image chunks. For both formats use an ASCII filename stem starting with `mkobi-` and up to 120 characters from lowercase letters, digits, and hyphens. Use a chart-code or dashboard fallback when sanitization empties the label. Append the exact format extension. Test malformed input, long and Cyrillic labels, path/control characters, correct CRC, preserved image data, exact metadata and byte-limit refusal.
- Use the callable command for the V2 card PNG action. Suppress it when no drawable figure exists and remove Plotly's built-in `toImage` action only for V2. Preserve V1 and unmanaged modebars. Keep download and Blob URL disposal in a thin caller and prevent a deferred stale result from starting a download. Verify that PNG never loads the PDF encoder or font bundle.

Run `npm --prefix frontend run test -- src/features/dashboards/model/managedPngMetadata.test.ts src/features/dashboards/model/managedDashboardExport.test.ts src/features/dashboards/__tests__/ManagedChartCard.test.tsx src/features/dashboards/ui/charts/ManagedChartRenderer.test.tsx --coverage.enabled=false --maxWorkers=1`.

### DV2-4C · Full dashboard PDF

```yaml
id: DV2-4C
title: Plan readable pages and compose full V2 dashboard PDF bytes
type: implementation
status: delivered
depends_on: [DV2-4B]
blocked_by: [Independent DV2-4C preflight]
risk_level: high
semantic_targets:
  - frontend/src/features/dashboards/model/managedDashboardPdfPlan.ts::planManagedPdfPages (add pure page plan)
  - frontend/src/features/dashboards/ui/managed/managedDashboardPdf.ts (add lazy PDF adapter)
  - frontend/src/features/dashboards/ui/managed/ManagedDashboardView.tsx::HeaderRegion, ManagedDashboardView (export action and accepted state)
  - frontend/package.json and frontend/package-lock.json (one pinned browser PDF writer and required types)
  - frontend/src/features/dashboards/model/managedDashboardPdfPlan.test.ts (add), frontend/src/features/dashboards/model/managedDashboardExport.test.ts and frontend/src/features/dashboards/__tests__/ManagedDashboardView.test.tsx
```

- Use a lazy `pdfmake` 0.3 browser adapter with bundled Roboto. Before dependency edits, verify the exact pin, license, types, Node 20 Docker compatibility, browser entry and production chunk isolation. Load encoder and fonts only for PDF. Use Plotly-generated in-memory images and bundled fonts, with labels passed as text and external resource references refused. Encode the shared UTF-8 snapshot JSON as a Unicode PDF document-info string under `MKOBIExportSnapshotV1`. Verify exact decoding with an independent parser. Keep context, headings, captions and status text as extractable text. Refuse with a specific error if a required glyph has no verified bundled fallback.
- Plan from frozen rows `[1,2]`, `[3]`, `[4]`, `[5,6]`, `[7,8]`, `[9]`, `[10]`, `[11]` with a landscape baseline. Keep a pair only when both figures and full labels fit at the verified font floor. Split a pair onto consecutive pages in order when needed. Preserve section headings and allow context continuations for full labels. Use at most two charts per page. Fit images without aspect distortion. Give high-cardinality rows and long legends more height or a larger page within the measured bounds. Render sequentially using the same 2× adapter as PNG. Keep text/status separate from images and include all eleven chart positions.
- Preflight freezes page-size, page-count, cumulative decoded pixels, working buffers and encoded document byte bounds plus a readable font floor in PDF points after placement and scaling. Measure actual fixture fit and memory before acceptance. On a complete figure that cannot fit, encoder failure or lost authority, return an explicit error without partial bytes. Preserve the active palette, G04 prior line, G05 Av, G08 Unknown, G10 channel order and G11 native axes.
- Wire the V2 dashboard PDF action to the callable command through the existing header seam. Test exact order and pair fallback, caption and status placement, selected filter labels and metadata, font/size/byte refusal, lazy loading, encoder failure and authority recheck. Preserve B06 action mounting and V1/unmanaged UI.

Run `npm --prefix frontend run test -- src/features/dashboards/model/managedDashboardPdfPlan.test.ts src/features/dashboards/model/managedDashboardExport.test.ts src/features/dashboards/__tests__/ManagedDashboardView.test.tsx --coverage.enabled=false --maxWorkers=1` and `npm --prefix frontend run build`.

### DV2-4 · Export acceptance

```yaml
id: DV2-4
title: Independently verify callable export and rendered artifacts
type: verification
status: blocked
depends_on: [DV2-3-VERIFY, DV2-4C, '031', '032', '038']
verifies: [DV2-4A, DV2-4B, DV2-4C]
failure_action: Return scoped failures before DV2-5 integration.
```

- Run the focused commands above, `npm --prefix frontend run lint`, `npm --prefix frontend run build` and `npm --prefix frontend run test -- --maxWorkers=1`. Verify that user actions and headless calls use the same command/admission paths, with no analytical calls and no stale or partial bytes. Check saved V1 and unmanaged export regression behavior.
- Use the isolated marked fixture to run actual Plotly and PDF paths in a browser, in development and production where interoperability differs. Inspect exported PNG pixels and PDF pages at actual dimensions. Exercise all three fitting pairs, split fallback, long Cyrillic labels, high cardinality, known zero, empty status cards, live palette changes and G11 axis placement. Verify expected series order, readable unclipped labels and the exact metadata round trip. Inspect PDF fonts and extractable text with `pdffonts` and `pdftotext`, document info with `pdfinfo`, and PNG `iTXt` and CRC with the independent fixture decoder. Record actual dimensions, font floors, encoded bytes and measured worst-case rendering against the agreed bounds.
- Exercise renderer/encoder failure, exceeded limits and same-actor logout/relogin during deferred export. Verify no stale download or partial PDF and that application-owned URLs are cleaned up. Verify that initial dashboard and PNG paths skip the PDF/font chunk. Provide DV2-5 with artifact evidence and any observed compatibility limits. Activation remains behind the integration gate.

## DV2-5 · Integration and activation gate

```yaml
id: DV2-5
title: Verify integrated V2 presentation, export and managed batch authority
type: verification
status: blocked
depends_on: [THEISS-B06-A0, DV2-3-VERIFY, DV2-4, G-BATCH-ACCEPT, '025']
failure_action: Return the scoped failure to its owner before activation or B07 real-data acceptance.
```

- Reconcile compatible B05 browser evidence with DV2-3 and retain the accepted C/B03 producer proof. The [B06 batch gate](../tasks/THEISS-B06.yaml) uses that evidence and accepted DV2-3 before its A/B/C slices. This integration gate follows independent B06 acceptance. Exercise same-actor logout/relogin during delayed metadata, chart, option and export work. Retain anonymous current-revision `POST /client-errors` through `VAL-B06-02`. Prove upload/reset's awaited barrier removes only old owned data, suppresses stale completions and refreshes the current authority.
- Verify exact export chart coverage, captured palette and resolved year, labelled empty and unavailable results, refusal on incomplete or limited PDF and no PNG for a nondrawable chart. Recheck authority across deferred rendering. Apply the existing release and rollback steps only after this gate and on authorized compatible preview. Preserve saved V1 and queued publication fences. Hand the accepted candidate and evidence to B07 for installed/deployed and real-data acceptance under [Plan 23](23-theiss-dashboard-implementation-execution.md). Update the API capability inventory and verification playbook for the actual V2 request scopes and per-request limits.

## Release and activation

DV2-1A passed independent source review after preserving explicit null request fields and refusing them under V1. Parent Docker runs 70662 and 79268 passed 160 existing regressions and 73 marked API/snapshot/deadline cases. The 26 enum parity tests, frontend lint/build and scoped Ruff and six-module mypy passed. Both original package hashes and the exact V1 request byte boundary were unchanged after implementation. The Docker cache warning concerns pytest's temporary cache path. The distributed Theiss resource remains V1.

DV2-1B passed independent source review, 176 existing query/snapshot/deadline tests (31872), all 29 entity scope and ranking HTTP tests (74572), scoped Ruff and six-module mypy. Combined and separate market requests used the same authorized rank source and preserved chart bucket counts on overflow. The distributed definition and frontend presentation are unchanged. This closes DV2-1 verification and leaves activation for the later integration step.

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
