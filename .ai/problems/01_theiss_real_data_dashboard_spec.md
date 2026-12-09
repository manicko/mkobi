---
id: theiss-real-data-dashboard-spec
domain: dashboards
tags:
  - specification
  - theiss
  - dashboard-resources
  - real-data
related:
  - dashboards-api
  - data-flow
  - deployment
---

# Theiss: first dashboard from real uploaded data

## Purpose and readiness

Prepare a development specification for a real-data dashboard, reusable dashboard resources, and a reliable upload-to-chart workflow. This document describes proposed development; it does not claim that the dashboard or import scripts have been implemented.

Date: 2026-10-26. Status: **ready for implementation planning; business clarification complete**. All requested chart forms, calculations, summary populations, period-warning behavior and current-year YTD comparison are specified below. This is analytical readiness, not a claim of completed implementation or successful real-data import.

The production code is the source of truth for current capabilities. Evidence consists of static code inspection, visual review of all 10 PDF pages, and the first 20,000 records of one representative CSV.gz. No database writes, real uploads, or application end-to-end checks were performed.

## Problem statement

An editor must be able to upload the real Theiss export through the existing interface and obtain correctly calculated, filterable charts. Developers must be able to locate and maintain everything specific to this dashboard together, without adding client-specific business rules to the generic website.

This requires more than chart configuration: current multi-file publication, aggregate queries, layout rendering, and several chart/filter capabilities do not yet satisfy the reference workflow.

## Confirmed requirements and Product Owner decisions

| ID | Confirmed requirement / decision | Source |
|---|---|---|
| R01 | A dashboard has its own maintainable resource containing preprocessing, chart definitions, filter definitions, and placement settings. | Initial request. |
| R02 | The generic host website must support creating, updating, and removing dashboards without scattering their business definitions through host components. | Initial request. |
| R03 | `data/tmp_uploads/theiss/template.pdf` supplies chart and filter forms. Actual brand names, dates, values, and available categories come from uploaded data. Bank examples and historical audiences are not production constants. | Owner clarification. |
| R04 | Include every distinct requested chart form. Keep only the first duration design (PDF p4), placed beside the ad-type chart as in the paired layout on p5. Omit the duplicate duration design on p5 left. **Final total: 11 charts.** | Latest owner correction, superseding the earlier all-panels answer. |
| R05 | Globally switch between all four supplied measures: `RtgPerSum`, `StandRtgPerSum`, `SalesRtgPerSum`, `StandSalesRtgPerSum`. | Owner clarification. |
| R06 | Retain only records where `Competitor` is `yes`. This is mandatory ingestion eligibility, not an optional UI filter. | Initial request. |
| R07 | Brand and category use the source columns containing `_clean`: `brandName_clean`, `articleLevel4Name_clean`. | Initial request. |
| R08 | Investigate only a representative input structure; do not read all similarly structured files during specification research. | Initial request. |
| R09 | Preserve FastAPI/Pydantic/SQLAlchemy async/PostgreSQL JSONB/Polars and React/TypeScript/Plotly architecture, service boundaries, access checks, RFC Problem Details, and cleanup rules. | Project instructions. |
| R10 | The 35 supplied files are disjoint parts of one export, partitioned across dates, channels and audiences. Initial upload loads them all; later uploads regularly add a new period without replacing all history. | Owner answers. |
| R11 | Check only whether the incoming period is already represented; warn and offer Load / Cancel. Confirmation allows the normal upload. Do not introduce extra audience/channel/duplicate/completeness conflict checks. Provide Delete all data to refill from scratch. | Latest Owner answer; simplified warning-only policy. |
| R12 | Brand multiselect determines display grouping: selected brands appear separately; every unselected brand becomes OTHERS. It does not discard unselected brands from the eligible universe. | Owner answers. |
| R13 | Use Monday-Sunday ISO weeks and match prior-year ISO week numbers. AWW = all ratings in the period / number of weeks whose rating is strictly greater than a user-specified threshold. Add this numeric parameter to filters. | Owner answers. |
| R14 | Average duration = 20 * summed standardized ratings / summed raw ratings. Keep source duration 0, including its supplied contribution to the ratio. | Owner answers. |
| R15 | For channel display, remove the suffix beginning with ` (` and merge matching channel labels. Prime N/A displays as unknown. | Owner answers. |
| R16 | One shared year selector controls the whole profile group without annual breakdown, rather than an independent selector for every pair. | Owner answer; G05-G10 share this control. |
| R17 | G11 compares the current year's beginning through the current ISO week with the previous year's beginning through the same ISO week number. Keep the two summary boxes (average AWW and average active weeks per year); no focal-brand highlighting. | Latest Owner answer. |
| R18 | Compute summary arithmetic means over displayed groups, including OTHERS once, separately for each year. Exclude groups with zero qualifying weeks from mean AWW because their AWW is undefined; their known zero count remains a value for mean active weeks. | Owner confirmed the displayed-group population and exclusion of groups with no calculable AWW. |

`advertiserName_clean` is the recommended advertiser field because it follows the supplied cleaned dimension model. `BrandReport` must not replace the explicitly required clean brand.

Confirmed measure labels and default: **TVR** = `RtgPerSum`; **TVR 20 seconds** = `StandRtgPerSum`; **Sales TVR** = `SalesRtgPerSum`; **Sales TVR 20 seconds** = `StandSalesRtgPerSum`. Default: `RtgPerSum`. Display may use the 20-second symbol `20″`; source keys remain stable IDs.

## Research summary and current architecture

Supporting research and its surviving evidence:

- Architecture and implementation seams.
- PDF inventory, input structure and calculation examples.
- Incremental-period ingestion, overlap and data-only reset, superseding early full-replacement-only proposals.

Those three research records were deleted when their milestone was accepted. Their surviving evidence is the `B01–B04` row in the [accepted milestone archive](../../docs/roadmap/archive/2026.md), which records the last revision of the accepting record at `d01a2e5a`.

| Existing capability / gap | Verified production evidence | Development consequence |
|---|---|---|
| Dashboard is already an entity with UUID, config, graphs, layout, processing config, access, and aggregates. | `src/mkobi/db/models/dashboard.py:36` | Extend this entity with a managed resource binding; do not create a second dashboard identity. |
| CSV and CSV.gz already work as supported formats. | `src/mkobi/data/loaders/loader.py:44`; `frontend/src/features/upload/ui/FileDropzone.tsx:25` | Configure parsing and eligibility; no separate gzip format subsystem is needed. |
| Multiple UI files become separate jobs using the same mode; polling follows the first job. | `frontend/src/features/upload/ui/UploadModal.tsx:58`, `:138` | Add one logical input-set operation with truthful per-file and overall progress. |
| Current OVERWRITE publishes per file; the current APPEND semantics are the pre-amendment baseline that the retained-grain load contract supersedes with additive merging. | `src/mkobi/workers/data_worker.py:1033`; `src/mkobi/data/storage/manager.py:595` | Never publish a split export as repeated independent operations; combine the members before one additive publication, and correct a value with Reset data plus a fresh import. |
| Aggregates are per graph, unique by dashboard, graph, and canonical dimensions. | `src/mkobi/db/models/aggregated_data.py:64` | Reuse per-graph storage for the first implementation. |
| Global bound filter names become grouping dimensions; API filtering does not regroup display totals. | `src/mkobi/services/aggregation_service.py:98`; `src/mkobi/db/repositories/aggregated_data_repo.py:185` | Define retained grain and server-side regrouping before calculating shares or applying output caps. |
| Layout JSON exists, but dashboard UI uses fixed sidebar and sequential cards. | `frontend/src/features/dashboards/ui/DashboardView.tsx:261` | Implement typed top filters, chart sections, paired cards, and scoped year controls. |
| Filter configuration loses labels/defaults/options in UI projection; dynamic options are not cascading. | `frontend/src/features/dashboards/ui/DashboardView.tsx:171` | Produce UI config and backend filter bindings from the same validated resource. |
| Current graph types are bar, line, pie, table; several declared graph settings and `loader` are reserved and unused. | `src/mkobi/models/enums.py:25`; `src/mkobi/models/types.py:153`, `:347` | Explicitly implement metric selection, mixed bar/line, scatter, annotations and processor dispatch. Setting an unused key does nothing. |
| Current worker freezes processing settings but reads graph/filter definitions later. | `src/mkobi/workers/data_worker.py:1287` | Freeze an entire activated definition per upload batch and reject stale publication. |
| There is no data-only clear endpoint or clear button; deleting a dashboard deletes its entity. Internal aggregate deletion helpers exist. | `src/mkobi/api/routes/dashboards_crud.py:428`; `frontend/src/features/dashboards/ui/DashboardView.tsx:244`; `src/mkobi/data/storage/manager.py:699` | Implement a coordinated data-only clear service/API/UI; do not substitute dashboard deletion or call a bare aggregate helper. |

All these are static observations. Tests and documentation are context, not evidence that unexecuted behavior passed at runtime. Historical instructions refer to `.ai/structure/map.md` and `.ai/builders/build.bat`; neither exists in the inspected checkout. This research used production files directly.

## Architecture options and recommendation

| Option | Benefits | Costs / fit |
|---|---|---|
| A. DB-only configuration plus a one-off seed script | Smallest initial bootstrap. | Does not meet the requested discoverable, versioned dashboard folder; encourages seed/script drift. |
| B. Packaged dashboard resource, explicit provisioning, generic host | A single place for each definition; code review; deterministic deployment; existing DB/API/UI remain useful. | Requires a resource schema, provisioning lifecycle, trusted processor registry, and necessary shared rendering/query extensions. **Recommended.** |
| C. Independent plugin or micro-application per dashboard | Maximum independence and client customization. | Extra frontend bundles, discovery, security and deployment contracts. Excessive for a first real dashboard. |

The recommendation follows established practices, adapted to mkobi rather than copied wholesale: Grafana provisions version-controlled definitions into runtime objects and documents source/UI overwrite conflicts; Power BI PBIP keeps report/page/visual definitions in a resource tree; Metabase serialization uses portable definitions and stable identities. [Grafana provisioning](https://grafana.com/docs/grafana/latest/administration/provisioning/), [Power BI report folders](https://learn.microsoft.com/en-us/power-bi/developer/projects/projects-report), [Metabase serialization](https://www.metabase.com/docs/latest/installation-and-operation/serialization).

These sources support the ownership pattern. They do not determine this project's ingestion rules or business calculations.

```mermaid
flowchart LR
    P[Versioned Theiss resource] --> V[Validate and provision]
    V --> D[Activated dashboard definition]
    U[Multi-file UI upload] --> B[Validate batch and warn on existing period]
    D --> B
    B --> A[Polars partial aggregates]
    A --> C[Atomic period publication]
    C --> Q[Filter, fold OTHERS, regroup, calculate]
    D --> Q
    Q --> R[Generic React and Plotly host]
```

### Proposed resource folder

```text
src/mkobi/dashboard_packages/
  __init__.py
  theiss/
    __init__.py
    manifest.json
    processing.json
    metrics.json
    charts.json
    filters.json
    layout.json
    preprocessing.py
    README.md
```

| File | Responsibility |
|---|---|
| `manifest.json` | Resource key `theiss`, schema/version, title, trusted processor key, referenced definition files, compatibility. |
| `processing.json` | Input contract, parsing, required columns, eligibility, canonical field mapping, aggregate grain. |
| `metrics.json` | Four measure IDs, source fields, additive reduction, confirmed display labels/format and default TVR. |
| `charts.json` | Stable local chart IDs, retained dimensions, selected-measure binding, presentation, denominator and comparison rules. |
| `filters.json` | Stable filter IDs, field/measure binding, scope, selection cardinality, defaults, option policies. |
| `layout.json` | Top filter area, section order, paired/wide chart placement, local year control placement. |
| `preprocessing.py` | Trusted, typed Polars preparation for this source, including optional future cleanup/joins. No API, DB session, permission, or UI responsibility. |
| `README.md` | Source contract, known business rules, operating instructions and worked checks. |

This is a proposed structure, not an existing implementation. JSON matches existing configuration and Pydantic validation. It is not a promise of a universal visual builder or support for arbitrary Plotly JSON.

Read packaged resources relative to a fixed trusted package using `importlib.resources`; explicitly include JSON in the built wheel and API/worker images. Do not depend on the working directory. A statically registered processor key selects reviewed Python code. Files uploaded through the interface are data; upload contents and configuration cannot supply executable module paths. [Python package resources](https://docs.python.org/3/library/importlib.resources.html).

### Identity, configuration ownership and lifecycle

1. Keep the current dashboard UUID as runtime identity. Resource key/version/fingerprint identify its activated definition and live in a validated dashboard config binding. Explicitly extend DashboardConfig request/read schemas, service serialization and frontend types: undeclared JSON metadata can currently be dropped. Stable local chart/filter IDs reconcile to runtime IDs; updating or renaming a chart preserves identity.
2. Provide explicit validate / preview-diff / create-or-sync operations. Proposed command shape: `uv run python -m mkobi.dashboard_packages validate theiss` and an authorized provisioning entry point that specifies the target dashboard UUID for updates. These commands are **development deliverables**, not commands currently available.
3. Validate all files, types, references, scopes and required host capabilities before writes. Provision through a transaction-owning service with transaction-participating internal operations. Existing CRUD services commit internally; simply wrapping them is not atomic and must not be presented as a working implementation. Do not expose unrestricted SQL or file execution.
4. Package definitions own managed presentation and processing fields; DB holds the activated snapshot for reads. Access grants, ownership, uploads, logs and data remain runtime state. API/service guards must reject or reconcile direct managed graph/filter/layout/processing mutations and coordinate fingerprints; UI mirrors those restrictions. UI-only protection is insufficient.
5. Reapplying an identical definition is a no-op. Presentation-only changes preserve compatible data. Changes to eligibility, canonical mappings, grains or calculation bases mark data as requiring reupload; do not serve old data under new semantics.
6. Serialize provisioning, dashboard deletion and data publication using the existing dashboard coordination boundary, or refuse stale fingerprints. Freeze the complete accepted definition and processor version in a batch; API and worker must agree.
7. Deleting the resource folder alone does not delete database content. Runtime dashboard deletion uses authorized service behavior and removes only its owned state; shared filter/layout objects must not be removed while referenced elsewhere. There is no startup auto-seed or automatic resurrection.
8. Configuration changes are versioned; raw exports, user identities, credentials and imported aggregates are not stored in the resource package. Cleanup means a data-dependent rebuild normally requires reupload.

## Input data contract

Observed inventory: 35 `.csv.gz` files, same export naming pattern; file sizes were listed, not all contents inspected. Exactly one file was sampled: `data_table_20261023-114606_1.csv.gz`, first 20,000 records; 9,285 had `Competitor=yes`. The sample contains January 2024 and multiple audiences. These figures do not establish full-export coverage or row count. Disjoint partitioning by dates/channels/audiences is confirmed by the Owner, not inferred from this sample.

CSV: UTF-8, semicolon separator, decimal comma, date values such as `2024-01-03`. Polars supports gzip input and decimal-comma parsing, but integration must be checked against the installed version and existing loader. [Polars CSV scan](https://docs.pola.rs/api/python/stable/reference/api/polars.scan_csv.html).

| Source column | Canonical field / use | Required behavior |
|---|---|---|
| `Competitor` | ingestion eligibility | Keep only normalized exact `yes`; report excluded count. Missing/invalid flag is a validation issue, not an automatic yes. |
| `researchDate` | `date`; derive year and week | Exposure/research date; do not use creative first-issue date. |
| `targetAudience` | `audience` | Retain as dimension; select exactly one audience per query. Never sum across audiences. |
| `articleLevel4Name_clean` | `category` | Category filter and retained slice. |
| `advertiserName_clean` | `advertiser` | Recommended clean advertiser filter. |
| `brandName_clean` | `brand` | All brand axes, filtering and groupings. |
| `RtgPerSum` | measure `RtgPerSum` | Parse numeric; preserve supplied sum. |
| `StandRtgPerSum` | measure `StandRtgPerSum` | Parse numeric; preserve supplied sum. |
| `SalesRtgPerSum` | measure `SalesRtgPerSum` | Parse numeric; preserve supplied sum. |
| `StandSalesRtgPerSum` | measure `StandSalesRtgPerSum` | Parse numeric; preserve supplied sum. |
| `QuantitySum` | `placements` diagnostic | Additive supplied placement count; not the number of CSV rows. Useful for diagnostics, not required by approved Av/AWW formulas. |
| `adStandardDuration` | `duration_seconds` | Numeric duration category, used by duration chart and Av bases. |
| `adTypeName` | `ad_type` | Ad-type mix. |
| `adDistributionTypeName` | `distribution` | Distribution mix. |
| `adPrimeTimeStatusName` | `prime_status` | Prime mix; unknown semantics remain explicit. |
| `adPositionTypeName` | `position` | Position mix. |
| `tvCompanyName` | `channel` | Preprocessing input only: the display `channel` is the prefix of the raw company string before the first ` (`. The raw channel string is not stored. G10 retains the display `channel` as its segment dimension, and raw variants that share a prefix are pooled at read time. |

The projection contains 16 required analytical/eligibility columns plus optional diagnostic `QuantitySum` (17 total if retained). Do not load the remaining creative text, notes, program metadata or raw category/brand columns into working chart frames unless an approved rule requires them. `adId` must not be treated as a unique airing identifier: event identity has not been established. No extra source join is currently evidenced as necessary; the preprocessing module supplies a place for future approved joins.

Validation proposal: reject the batch for missing required columns, malformed dates, non-finite/invalid required numeric values or unavailable required calculation dimensions; show structured file/column/count diagnostics. Do not silently turn invalid values into zero. Empty optional labels may use an explicit unknown bucket only under a documented field policy. A valid zero-eligible-row file is reported as such; an entirely empty eligible APPEND batch changes no aggregates and must never clear existing data. The separate clear-all action is the only requested data reset.

Sample caveats that affect formulas:

- `QuantitySum` includes 2 and 3, so one record can represent several placements.
- Rating values are already supplied sums; **do not multiply them by `QuantitySum` again**.
- Duration-zero sponsor records can have positive raw ratings and zero standardized ratings. Do not drop these records globally.
- `BrandReport` can differ from clean brand, e.g. a subbrand-specific report name under a broader clean brand.
- The standardized/raw ratio suggests a 20-second normalization in the sample; it does not establish an authoritative dictionary for every export field. Source names remain the safe labels.

## Upload and publication workflow

### First load, regular additions and clear-all

The editor opens the dashboard upload dialog, selects the input set, reviews files and validation results, and starts one logical operation. The first batch fills the empty dashboard; subsequent disjoint periods extend history. This is a coherent multi-file operation, not repeated one-file jobs. Destructive full reset is a separate Delete all data action, followed by a fresh import if required.

1. Create a dashboard-scoped batch, upload members, then explicitly finalize its inventory. A batch is not accepted for processing until all declared members are present and validated.
2. Validate role/dashboard access, MIME, per-file compressed and expanded limits, cumulative batch limits, filenames and schema. File bounds must be measured: roughly 10 MB compressed does not imply less than the current 100 MiB expanded limit.
3. Record uploader, dashboard, batch members and the complete activated definition version. Extract incoming dates from valid data. Report the three overlap levels defined in the load contract below: no represented date publishes silently; a represented date without a matching segment-graph key publishes with an informational top-up notice; a matching segment-graph key warns of a double-counting risk and offers Load / Cancel. The date-presence step is not restricted by audience, channel, advertiser, brand or selected display filters. Confirmation permits the additive APPEND; cancellation leaves data unchanged and the batch loadable. Do not introduce a source-partition ledger, hash-based deduplication or channel-completeness analysis. All new operations retain dashboard authorization and ordinary input validation.
4. Process members sequentially or with a measured bounded strategy. Filter eligibility and project columns early; reduce to additive partial aggregates. Combine matching partial groups across all files before publication. Do not concatenate the full raw export into memory.
5. Validate totals, required graphs and filter options. Publish the combined batch once under the dashboard lock using the additive APPEND contract: insert new aggregate keys, add the additive primitives on matching keys, and retain keys absent from the incoming batch. Preserve unrelated periods. Level 2 is an informational notice and Level 3 waits for explicit confirmation before the merge; do not add a partition-level reconciliation. Existing definition-version and clear/reset guards still prevent stale jobs from publishing incompatible data. Failure leaves the previous published dataset and filter values intact.
6. Return overall and per-file progress; completion requires every member plus final publication. The UI cannot infer completion for all files from the first file's log.
7. Cleanup batch inputs and intermediate files on success, failure, cancellation and expiry using managed platformdirs roots. Keep aggregate diagnostics/logs without retaining raw source data accidentally. Staging must be visible to the RQ worker via the configured shared data volume.

Proposed route responsibility: create batch; upload members; report the three overlap levels; confirm Load or Cancel at Level 3; get status; cancel while admissible; clear dashboard data. The overlap report is part of batch status, without an independent conflict subsystem. Add only necessary status values through `StrEnum`; reuse existing vocabulary where accurate. Lost/failed enqueue and incomplete batches need bounded recovery rather than indefinite queued state.

APPEND adds: a new aggregate key is inserted, while a matching key adds the incoming additive primitives to the stored aggregate instead of replacing them. Distinct selected files are summed **inside the batch before this merge**, so shared aggregate keys across disjoint export shards are correct. An already represented period is a top-up, not a replacement, and old groups absent from an incoming set remain; this simple workflow is not complete period-snapshot reconciliation. A correction is made with Delete all data followed by a fresh import, never with APPEND. The additive merge is the target contract for managed dashboards; until the generic metric state is designed separately, the shipped merge stays scoped to the managed write contract.

Delete all data must preserve dashboard UUID, definition, charts, filters and access. It clears imported aggregate rows, imported option/coverage state and invalidates data caches under the same coordination boundary. Present the affected dashboard and a destructive-action confirmation before execution. Production currently has internal aggregate-deletion helpers but no complete data-only clear route/UI: add the service/API/action rather than deleting the dashboard. In-flight/queued older batches must not repopulate cleared data: advance a data epoch and reject stale jobs, or explicitly cancel/serialize them. This is specification of the requested action, not authorization to clear data during research.

No additional tuple-level checks, raw-event archive, partition ledger, automatic slice deletion, export deduplication or correction-completeness guarantees are required. Normal file/schema/security validation, batch atomicity and accurate numerical aggregation remain necessary; the Owner's simplification concerns existing-period detection and confirmation.

When concurrent publication introduces overlap before a previously non-overlapping batch commits, repeat the same three-level overlap check under the dashboard lock and request confirmation if a segment-graph key now matches. An already confirmed overlapping batch proceeds normally. No separate conflict category is introduced.

Keep the existing single publication transaction first; add a staged aggregate generation only if measured cardinality makes the transaction unsuitable. Cross-request chart reads must use a consistent published revision so one dashboard refresh cannot combine old and new chart versions. With overwrite-in-place storage, a stale revision request must trigger a whole-dashboard refresh/retry or a consistent all-chart response; it does not imply historical versions remain readable.

## Aggregation and query design

### Retained grain

Use existing `aggregated_data` storage, partitioned by its real graph IDs. Common retained dimensions are `date`, `audience`, `category`, `advertiser` and `brand`; a profile chart additionally retains its one segment dimension. `source_channel` is a preprocessing input only: the raw company string derives the display `channel` and is never a stored key, an overlap check or a user filter. All four rating sums and optional placement diagnostics remain additive bases. This reuses JSONB keys without a separate partition ledger.

| Graph family | Retained profile dimension | On-read grouping |
|---|---|---|
| Annual totals / annual shares / annual comparison | None | year + display brand; share or pivot afterward. |
| Weekly comparison | None | selected week + display brand; separate prior-period total. |
| Duration | duration seconds | display brand + duration, plus Av from approved sufficient statistics. |
| Ad type / distribution / prime / position / channel | Respective one profile field | display brand + segment, then within-brand share. |
| AWW scatter | None | date -> week + brand -> period point and benchmark. |

The four BAR base graphs G01–G04 share one stored base graph, and G11 keeps its own separate copy of the same base grain; the segment graphs keep their own per-segment rows. Never sum totals across graph families. A shared fact/cube subsystem is out of initial scope unless a measured feasibility check rejects per-graph cardinality.

Persist daily bases because arbitrary period endpoints can cut a week or year. Weekly-only storage cannot answer an arbitrary partial-week range correctly. Do not persist fixed percentages, Av, or distinct-week counts as additive metrics.

#### Load contract

APPEND adds. A batch key that is absent from the store is inserted; a key that already exists merges by adding the stored additive primitives — the rating sums and their per-measure observation counts, the jointly observed pair counts and sums where a conditional ratio needs them, the eligible-fact count and the coverage counts. A finished ratio or derived value is never summed; shares, Av, AWW and the summary means remain read-time derivations. Because addition is the contract, a partial batch is valid and no channel-completeness rule exists.

RESET + LOAD replaces. Reset data deletes every aggregate row, and a fresh import then loads the replacement dataset from empty. This, not APPEND, is the correction path: a correction that changes a value or a dimension would otherwise add to the stored total, so every correction uses Reset data followed by a fresh import.

Overlap is reported after preparation and before publication at three levels. Level 1 — no incoming date is already represented — publishes silently. Level 2 — some dates are represented but no prepared segment-graph key matches an existing same-graph key — publishes with an informational top-up notice and no confirmation. Level 3 — at least one prepared segment-graph key (G05–G10) matches an existing same-graph key — warns that appending may double count and waits for explicit Load / Cancel confirmation before it merges. Level 3 is triggered only by a segment-graph key match and never by the base or G11 key, which serves only the date-overlap step; any match is a risk signal, not proof of duplication. This supersedes the earlier warning-only, date-only period policy without rewording that history.

Additive APPEND is the universal target semantics. The shipped merge is scoped to the managed write contract while the generic metric state — the non-additive aggregate functions that store finished values with no components — is designed separately by the mergeable-state design; no generic dashboard may be merged with these rules before that design lands.

### Query order and API contract

For each chart: authorize dashboard/graph -> resolve activated definition and dataset revision -> validate one selected measure and filter scopes -> filter all matching saved bases -> map selected brands to their own labels and every unselected brand to OTHERS -> regroup/fold additive bases to the required display or weekly grain -> derive denominators/comparisons/Av/AWW -> sort -> enforce result bounds -> return chart-ready data and metadata. OTHERS must be pooled before nonlinear calculations; never add or average brand percentages/Av/AWW.

Use SQLAlchemy expressions and allowlisted canonical dimensions/measure keys; never compose raw SQL from client field strings. Query-time arithmetic belongs in services/repositories, not React. Query reductions must happen before current raw-row caps; a partial aggregate must never be displayed as a complete total/share. If final output still exceeds limits, expose a clear incomplete/too-large state rather than misleading figures.

Response metadata must include selected measure, units/display label, effective date/audience scope, dataset revision, denominator/comparison policy, observed coverage, and empty/unavailable reason where relevant. Do not claim an export completeness audit. Cache keys include dashboard, revision, definition version, selected measure, applicable row filters, display-brand selection, AWW threshold, shared profile year where applicable and G11's clock-derived reference year/week. Changing a rating or threshold requires data requery, not source reprocessing or a replacement upload.

Proposed query example (new contract; not an existing endpoint payload):

```json
{
  "chart_id": "annual-brand-share",
  "measure": "StandSalesRtgPerSum",
  "filters": {
    "audience": "all 18+",
    "date_from": "2024-01-01",
    "date_to": "2024-12-31",
    "category": [],
    "advertiser": []
  },
  "display_brands": [],
  "profile_year": null,
  "active_week_threshold": 0
}
```

This example does not assert complete 2024 coverage or that this audience is the intended default. Use a dedicated typed date interval, not the retired generic `range` filter or a two-value string list that is interpreted as membership.

## Dashboard layout and all 11 chart specifications

Proposed desktop composition: top global filters; annual overview pair; annual brand comparison wide; weekly comparison wide; paired duration and ad type; paired distribution and prime; position wide; channel wide; AWW scatter wide. Narrow screens stack paired cards in the same order. Source/chart titles and tooltips show the selected measure and effective period/audience; do not copy historical Mediascope footnotes as provenance for this export.

Let `M` be the selected supplied rating, `S` the eligible filtered data, and `V(b,p)` its sum for brand `b` and period `p`. The following arithmetic examples are **illustrative**, not real export totals. Open business rules remain explicitly marked.

| ID / resource key | PDF / placement | Specification, bindings and example |
|---|---|---|
| G01 `annual-brand-volume` | p1 left; overview pair left | Vertical stacked bars. X = calendar year of `researchDate`; series = approved display grouping of clean brand; Y = sum(M). Show segment values, total above stack, consistent brand colors. Example: A=100, B=200, OTHERS=50 -> total 350. Years derive from data and current period. |
| G02 `annual-brand-share` | p1 right; overview pair right | Same annual groups and brand colors as G01; divide by eligible year total after category, advertiser, audience and period filters. Brand selection folds the rest into OTHERS without discarding it. Example 100/350 = 28.57%. Total zero -> unavailable, not 0% for every segment. |
| G03 `brand-year-comparison` | p2; wide | Grouped vertical bars. X = display brand; series = year; Y = sum(M). Example A: prior=100, current=150. Shared brand ordering across years; full values in hover, K abbreviation only in presentation. Do not hardcode bank brands or three years. |
| G04 `weekly-brand-comparison` | p3; wide | Stacked bars by week and display brand; total labels. Gray line = prior ISO-year total for the matching ISO week under the same eligible universe and row filters. Example current week A=30,B=20 -> 50; prior comparable total=40. Apply the same mapping for each displayed week even when the selected period crosses years. Implement actual mixed bar/line traces; partial-week and missing-coverage states follow the comparison rules below. |
| G05 `duration-mix` | p4 design, p5 left position | Horizontal absolute stacked bars by display brand and exact `adStandardDuration`; segment length = sum(M), segment label = within-brand percentage; right annotation `Av ... s`. Numeric duration legend includes real 0 and nonstandard values. Example raw 10-sec M=100 and 20-sec M=300, standardized 50+300 -> lengths 100/300, labels 25%/75%, Av=20*350/400=17.5 sec. Use the approved raw/standardized pair, not QuantitySum. This is the only duration chart. |
| G06 `ad-type-mix` | p5 right; paired with G05 | Horizontal 100% stacks by brand and `adTypeName`. Example roll=80,sponsor=20 -> 80%/20%. Use full source labels in hover, no forced closed list copied from cropped PDF legend. |
| G07 `distribution-mix` | p6 left; paired with G08 | Horizontal 100% stacks by brand and `adDistributionTypeName`. Example orbital=20,network=80 -> 20%/80%. Preserve additional valid source categories. |
| G08 `prime-mix` | p6 right; paired with G07 | Horizontal 100% stacks by display brand and `adPrimeTimeStatusName`. Example prime=60,off-prime=35,unknown=5 -> 60/35/5%. Confirmed: `N/A` displays as `Не определено`, not `Вне блока`. No source airing time exists to recompute prime status. |
| G09 `position-mix` | p7; wide | Horizontal 100% stacks by brand and `adPositionTypeName`. Example first=20,middle=50,last=30 -> 20/50/30%. Retain supplied first/second/middle/penultimate/last/outside-block classes; do not derive from unexplained numeric IDs. |
| G10 `channel-mix` | p8; wide | Vertical 100% stacks. X = display brand; series = prefix of `tvCompanyName` before ` (`. Example network channel1=10 + internet channel1=20, channel2=70 -> merged 30%/70%. Pool OTHERS additive bases before shares. Legend scroll/wrap, full display labels in hover. |
| G11 `weekly-weight-scatter` | p9; wide | Current-year YTD through the current ISO week versus prior-year YTD through the same week number. Paired points per display brand, arrows prior -> current; X = weeks strictly above threshold; Y = sum of ALL YTD ratings / that count. At threshold10, weekly5,20,8 -> (1,33). Two year-specific boxes show arithmetic means of displayed groups' AWW and active weeks, with OTHERS counted once. Undefined AWW is excluded from mean AWW. No focal-brand highlighting. |

Plotly supports grouped/stacked bars and mixed traces; the host's renderer must wire the required capabilities explicitly. The PDF's ability to show a plot does not prove the current renderer supports it. [Plotly bar examples](https://plotly.com/javascript/bar-charts/).

### Confirmed calculation rules and remaining comparison details

- **Within-brand mixes G05-G10:** numerator is segment sum(M), denominator is brand sum(M) in the exact same global and local period/audience context. Missing segments must not disappear from a nonzero denominator. Round only in display; preserve full arithmetic precision.
- **Duration Av, confirmed:** selecting TVR or TVR 20 seconds uses `20 * sum(StandRtgPerSum) / sum(RtgPerSum)`; selecting either Sales variant uses `20 * sum(StandSalesRtgPerSum) / sum(SalesRtgPerSum)`. Changing raw to standardized within a family leaves Av unchanged. Include duration-zero rows as supplied; zero raw denominator -> unavailable. Do not multiply by QuantitySum or average precomputed means.
- **Four measures and Av:** retain all four supplied sums. Do not recompute standardized columns from raw values or divide standardized by standardized when that display measure is selected.
- **Brand ordering / OTHERS, confirmed:** selected clean brands appear separately; every unselected clean brand is pooled into OTHERS under the same other global filters. No top-N rule. Apply the same selected set to both periods; sum additive bases before ratios. Empty selected set means all eligible brands are in OTHERS; provide Select all and Clear actions. Proposed stable order: selected labels alphabetically, OTHERS last, with stable colors. A default brand selection can be configured without changing these rules.
- **Weeks, confirmed:** ISO Monday-Sunday weeks, prior ISO year and matching week number. For G04, align the preceding-year total to each displayed current ISO week. ISO week-year can differ from calendar year; use the ISO year/week pair, never week number alone. Proposed unmatched-week53 behavior: show prior comparison unavailable, not an invented week52 baseline.
- **G11 YTD scope, confirmed:** derive reference year/week from today's business date, not the last uploaded date or the profile-year selector. Compare ISO weeks1..W in the current ISO year with weeks1..W in the preceding ISO year. Week1 uses its ISO Monday boundary, which can fall in the adjacent calendar year; label the ISO-year/week scope explicitly. The current week is included and can be partial, so label that status. Use available current-year rows up to the reference date and prior-year rows through the corresponding ISO week; do not silently shift the comparison to the latest loaded year or force equal weekday truncation. If either year's data is absent, show unavailable information. The general date filter and shared profile-year selector do not override G11's specific YTD window; category, advertiser, audience, rating, brand grouping and weekly threshold still apply. The reference date is derived in the configured business timezone; use Europe/Podgorica for this user's configured context until a deployment timezone is specified.
- **AWW, confirmed:** `sum(ALL period M) / count(distinct weeks whose weekly M > threshold)`. Threshold only changes the qualifying-week count and X coordinate, not numerator eligibility. At exactly the threshold a week does not qualify. Pool weekly OTHERS ratings before thresholding (A=6 and B=6 in one week at threshold10 -> OTHERS=12 qualifies); do not average brand AWW. Zero qualifying weeks -> unavailable AWW, even if a nonzero numerator exists. The threshold applies equally to current and prior periods.
- **Scatter summaries, confirmed:** arithmetic mean of displayed groups' defined AWW values, and arithmetic mean of displayed groups' qualifying-week counts, separately per year; OTHERS counts as one displayed group. A present group with zero qualifying weeks has unavailable AWW and is excluded from mean AWW; its known zero count contributes to mean weeks. Missing groups/data are not fabricated as zero. If every AWW is undefined, display an unavailable marker rather than 0. A group without a numerical AWW has no numerical scatter Y coordinate; never fabricate a point at Y=0.
- **Worked summary example:** displayed A has AWW100 and2 active weeks; B has no qualifying weeks, so AWW is unavailable and active weeks=0; OTHERS has AWW50 and1 active week. Mean AWW=(100+50)/2=75, not50; mean active weeks=(2+0+1)/3=1. At threshold10, weekly ratings2,5,8 produce sum15 and0 qualifying weeks: AWW is unavailable, not15 or0, and contributes nothing to mean AWW.
- **Observed date availability:** absence of an eligible row alone cannot distinguish no advertising from missing source data. Display gaps/unavailable information rather than asserting a complete zero-filled period. Acceptance checks verify this missing-data presentation; they do not require a source-completeness audit.

## All filter specifications

| Control | Binding | Scope / behavior | Default / decision status |
|---|---|---|---|
| Category | `articleLevel4Name_clean` -> category | Global single selection plus All as pictured; include only eligible values. Multiselect can be introduced later if requested. | Proposed All. |
| Period | inclusive `researchDate` date interval | Date inputs plus synchronized slider, bounded by loaded dates, controlling G01-G10. Shared profile year intersects this interval. Prior-comparison queries fetch their baseline separately. G11 displays its explicit clock-derived YTD window. | Proposed loaded range. |
| Rating type | selected measure ID | Global single selector: TVR, TVR 20 seconds, Sales TVR, Sales TVR 20 seconds. Changes measure, not row eligibility. Applies to totals, shares, prior comparison and AWW; duration Av uses its corresponding family pair. | Confirmed `RtgPerSum`. |
| Audience | `targetAudience` -> audience | Global required single selection; no implicit All across overlapping audiences. | Proposed `all 18+` if available, otherwise require a choice before querying. |
| Advertiser | `advertiserName_clean` -> advertiser | Global multiselect; OR within values, AND across dimensions. Empty selection = All eligible advertisers in context. | Proposed All. |
| Brand | `brandName_clean` -> display grouping | Global multiselect of brands to show separately. All unselected brands remain in OTHERS; this control must not compile to a row-exclusion predicate. | Empty set = all OTHERS; configurable initial selection, with Select all/Clear. |
| Shared profile year | calendar year of date | One segmented selector above G05-G10, populated from data. The same year affects all six profiles; it does not narrow annual/weekly comparisons or replace G11's current-year YTD scope. | Proposed latest eligible year. |
| Minimum weekly rating | `active_week_threshold` query parameter | Numeric nonnegative single input, labelled as affecting active weeks/AWW only; strictly greater than the threshold. Never use the retired generic range type or apply it as a row-level rating filter. | Proposed 0 initially; user can enter 10 or any valid finite nonnegative value. |

`Competitor` is absent from UI. No subbrand, channel, drilldown or numeric-range control is added without a requirement.

Proposed option behavior: derive options from eligible data under applicable row filters, excluding the control's own current selection; preserve valid selections and visibly clear invalid ones. Brand display selection and AWW threshold must not remove other brands or restrict unrelated option sets. Advertiser/brand/category must remain consistent when audience or period changes. Rating choice does not remove legitimate zero-valued dimension options. Cache by effective context and dataset revision; refresh after publication and clear-all. Existing static option fetching does not yet provide these semantics.

## Conceptual development tasks

| Task | Purpose and expected result | Dependencies |
|---|---|---|
| T01. Establish calculation acceptance fixtures | Encode the confirmed simple period warning, ordinary confirmed upload, current-year YTD/previous ISO weeks, displayed-group summary means, undefined-AWW exclusion and no brand highlighting. | Business decisions resolved; use the worked examples in this specification. |
| T02. Dashboard resource schema and lifecycle | Typed manifest/metrics/charts/filters/layout and dashboard binding/read/write/TS schemas; trusted registry; explicit idempotent provisioning using transaction-participating operations; API/service managed-write guards; preserved UUIDs and access. | Architecture decision; calculation-dependent fields from T01. |
| T03. Theiss canonical preparation | Typed Polars mapping, semicolon/decimal/date parsing, mandatory eligibility, validation report and necessary sufficient statistics. | T01, T02. |
| T04. Multi-file incremental batch and clear | Combine members before one additive APPEND; three-level overlap notice and Load/Cancel at Level 3; no partition ledger. Preserve history, freeze definition, implement data-only clear with stale-job fencing, all-file progress and atomic publication/cleanup. | T02, T03; period-warning policy is resolved. |
| T05. Aggregate query reduction | Per-graph daily bases, filters -> grouping -> derived calculations -> bounds; truthful revision, coverage and missing-data metadata. | T01-T04. |
| T06. Generic filter/layout UI | Top six reference controls plus numeric active-week threshold, measure and display-brand state, date interval/slider, one shared profile year, paired cards, options/defaults and complete cache keys. | T02, T05. |
| T07. Required chart capabilities | Horizontal multi-series orientation, grouped/absolute/100% stacks, absolute length with percent labels, annotations, bar+line, scatter/arrows and summary boxes under approved rules. | T01, T05, T06. |
| T08. Theiss definition and bootstrap | Instantiate all 11 charts, filters, layout and processing references together in its resource folder; provide inspectable provisioning command/diff. | T02-T07. |
| T09. Deployment and verification | Package JSON/Python in both API/worker artifacts, apply minimal new migrations only if required, verify fixtures, import a measured representative set and then the authorized full export through UI. | T04-T08; normal file/schema validation and approved arithmetic checks. |
| T10. Documentation | Update existing upload/resource/query/chart/deployment SSOT documents to match implemented behavior; English-only docs with valid links. | Completed production changes, T09. |

Sequence: T01 unblocks exact behavior; T02 and generic host research can be prepared independently; T03/T04/T05 establish numerical correctness before final chart acceptance. This is conceptual decomposition, not authorization to claim implementation completed.

## Acceptance and verification strategy

Use a small independent fixture with at least two brands, advertisers, categories, years and audiences; all four intentionally different ratings; `yes` and `no`; a split group across two files; QuantitySum > 1; duration-zero sponsor; channel variants; missing prior year; zero denominator and partial-week boundaries.

1. Eligibility affects every chart and option: `no` never contributes; non-clean brand/category never replace clean fields.
2. Selecting each of the four measure IDs produces independently expected different values in all affected chart volumes, percentages and comparison data; changing it requires no reupload. Approved duration Av is identical for raw/standardized display choices within a family. No cross-audience double counting.
3. A two-file group with M=100 and M=150 produces 250 after one batch merge. A failed second member preserves the prior dataset and options. New periods preserve old periods. A batch with no represented date publishes silently; a represented date without a matching segment-graph key publishes with an informational top-up notice; a matching segment-graph key waits for Load/Cancel, Cancel changes nothing, and Load adds. An existing key of 100 that receives an incoming 250 becomes 350; an old key absent from the incoming batch remains. A corrected value is replaced only by Reset data followed by a fresh import. No automatic whole-date/slice deletion, no channel-completeness rule and no partition ledger is tested or promised.
4. No status marks all files completed while any required member or publication is unfinished. Cancellation/expiry/failure cleanup is bounded and observable.
5. Filtering two advertisers into the same displayed year/brand produces one correctly summed segment, independent of stored row order and pre-group caps.
6. Shares use all eligible data after row filters; brand selection shows selected brands + pooled OTHERS and does not reduce the denominator. Duration Av uses the approved 20*standard/raw family ratio, including duration 0. Weekly values 5,20,8 with threshold10 produce one active week and AWW33; a value equal to10 does not qualify. Pooled OTHERS weekly6+6 qualifies at10. Zero qualifying weeks -> unavailable AWW. Present zero is distinct from missing/unavailable; comparison gaps and week53 follow documented examples.
7. All 11 chart forms appear. Duration uses the p4 design next to ad type; the p5-left duplicate does not appear. Distribution/prime are paired; one shared profile year updates all G05-G10 together without changing annual/weekly panels. Threshold affects G11 active-week/AWW calculations, not unrelated chart row eligibility. Channel suffix variants merge; prime N/A is unknown.
   G11 always uses current ISO year weeks1..current week versus prior ISO year through the same week, independent of the global date/profile-year controls. It includes both summary boxes and no focal highlighting. A fixture/reference-clock test covers year boundaries, current partial week, missing current-year data and a missing prior week53. Verify the displayed A/B/OTHERS example yields mean AWW75 and mean active weeks1; undefined AWW is neither a zero nor a plotted numerical point. When no AWW is defined, its summary is unavailable.
8. Chart/legend/annotation labels show actual clean dimensions and selected measure. No bank brand, example date or historical audience is inserted as a data value.
9. Provisioning twice preserves dashboard and graph identities; invalid definitions do not partially update state. Direct managed CRUD cannot bypass activated-version guards. A queued old definition cannot publish against changed settings. Clear-all removes data/options/coverage but retains dashboard/graphs/access; an old queued batch cannot refill it. Access checks cover every new operation and graph reference.
10. Installed wheel/container inspection confirms all resource files are present and API/worker versions agree. Use real MIME/expanded-size validation; processing remains within explicitly agreed memory/time limits established by measurement, not arbitrary promises.
11. Final UI acceptance uses a controlled real upload after the Owner confirms file meaning and expected calculation spot checks. The full supplied export is processed during implementation/import acceptance, not during this specification research.

Run focused backend tests for new behavior, resource packaging and transaction/permission boundaries; frontend tests for measure/query keys, filter scopes, mixed traces and batch status; then an actual UI import/render check. Follow the current Makefile/verified project commands and start/check Docker services before tests, lint, type checks or DB operations. Backend Ruff/mypy and frontend build/lint must pass for changed code. No tests were run for this documentation-only specification task.

## Assumptions and constraints

- Recommendation: one generic host and reviewed developer-managed packages; a resource represents a reusable definition, while a dashboard UUID represents an instance.
- No persistent raw-data store is currently required. It would change retention, storage and rebuild scope and needs separate requirements.
- The supplied path is research input, not the future production staging root.
- Initial deployment remains the existing application/RQ/PostgreSQL/Redis topology. Executable resources ship in read-only images; writable inputs/intermediates use configured shared managed data paths.
- The additive APPEND contract in Retained grain, enum discipline, API/service/repository boundaries and frontend FSD remain constraints.
- Confirmed calculations are marked separately from remaining proposals. Pending answers must not be inferred from elapsed time. Technical default proposals (threshold initially 0, no prior ISO week53 -> unavailable) can be reviewed without reopening settled business decisions.

## Risks and mitigations

| Risk | Consequence / mitigation |
|---|---|
| A confirmed repeated-period upload contains incomplete or changed exports | APPEND adds, so a confirmed re-upload adds to the stored totals and does not correct a partial or changed export. Level 3 warns on matching segment-graph keys and Level 2 is informational; corrections and clean rebuilds use Delete all data plus a fresh import. There is no completeness audit or snapshot reconciliation. |
| Partial coverage and unknown comparison dates | Misleading zero/YTD trends. Establish coverage, label partial periods and unavailable baselines explicitly. |
| High daily/JSONB cardinality across 11 graphs | Slow publication/query or excessive memory. Project fields, aggregate per part, measure row counts and query plans, then choose staging/index changes only as needed. |
| Fixed percentages or capped underlying rows | Incorrect filtered totals. Derive only after full server aggregation, before display limits. |
| Mixed live/package definition versions | Wrong calculations despite apparently successful import. Pin complete definition and reject stale publication under dashboard coordination. |
| UI/file configuration drift | Updates overwrite edits or become ambiguous. Declare package ownership, show managed status and apply explicit validated sync. |
| Misapplied media formulas | Plausible but wrong AWW if threshold also removes numerator weeks, or wrong Av from standardized/standardized division. Enforce confirmed formulas and independent examples. |
| Permanent source data placed in resource folder | Cleanup, privacy and deployment problems. Separate reviewed definition from transient uploads and runtime aggregates. |

## Open questions and Definition of Ready

No blocking business questions remain. The Owner confirmed arithmetic means over displayed groups, including OTHERS once, and exclusion of groups with no calculable AWW from mean AWW. Known zero active-week counts remain zero in their separate count summary; absent data is unavailable.

Definition of Ready is satisfied for implementation planning: R01-R18 incorporated; production architecture and affected seams verified statically; all11 graphs and controls mapped; upload/period-warning/reset behavior specified; current-year YTD, ISO matching, Av, shares, thresholded-week AWW and summary edge cases have worked acceptance examples; conceptual tasks have outcomes and dependencies. Initial selections/threshold default and deployment budgets remain explicit configurable/implementation choices to verify during implementation. No production code or real imported data was changed by this specification task.

## Out of scope

A universal no-code graph editor; arbitrary uploaded Python/SQL/JavaScript; a dashboard microservice or frontend build per client; additional subbrand/channel/drilldown filters not in the request; raw-event archival and general source connectors; advanced plugin marketplace; changing the meaning of APPEND application-wide; copying historical bank data or reconstructing the PDF pixel-for-pixel.
