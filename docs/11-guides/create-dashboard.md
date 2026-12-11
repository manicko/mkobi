---
id: create-dashboard
domain: guides
tags:
  - guide
  - admin
  - dashboard-creation
  - workflow
  - howto
related:
  - dashboards-api
  - processing-api
  - schema-core
  - data-flow
  - docker
  - extend-graphs
  - extend-filters
  - docker-capacity
---

## Purpose

This guide walks administrators through the end-to-end process of creating a new dashboard in the mkobi BI Dashboard System — from pre-creation planning through configuration, first upload, access management, and ongoing operations. It assumes familiarity with the application UI and focuses on workflow rather than detailed API field specifications, which are covered in the [Dashboards API](../02-dashboards/dashboards-api.md) reference.

## Prerequisites

You must have the Admin role to create dashboards. Additionally, you should:

- Have identified the data source (CSV or CSV.gz file) that will populate the dashboard
- Understand the column structure of your data (dimensions and metrics)
- Know which graph types best represent your data for analysis

## Pre-Creation Planning

Before creating a dashboard, plan the following:

- **Data source:** Identify the CSV/CSV.gz file that will provide the data. Each dashboard expects data with specific column structures.
- **Columns:** Determine which columns represent dimensions (categorical data used for grouping and filtering) versus metrics (numerical values to aggregate).
- **Graph types:** Decide which graphs to create — bar, line, pie, or table — based on how you want to visualize each data relationship.
- **Processing config:** Prepare the processing configuration that defines how CSV columns are parsed (separator, encoding, column types, date format, etc.). See [Processing API](../03-processing/processing-api.md) for details on settings structure.
- **Filters:** Plan which dimensions users should be able to filter by. Filters can have static options (`source: "dims"`) or dynamic values extracted from data (`source: "data"`).
- **Interaction:** Answer the [dashboard interaction checklist](#plan-the-dashboard-interaction-must) - draft/applied staging, declared dependencies, evidence-based Apply and the options-only read. It binds every template that renders charts, so plan it before the first upload rather than after the first complaint.
- **Processing path:** Decide how one uploaded member is transformed once and how every chart reduces that result, and how each chart's completeness follows from it - see [Plan the processing path](#plan-the-processing-path) below.

## Create the Dashboard

There are two ways to create a dashboard in **Admin → Dashboard Management → Create Dashboard**.
The choice appears above the fields; **Blank dashboard** is the default.

### Blank dashboard

Use this when you want to build the dashboard up yourself (layout, graphs and filters chosen
later). It sends `POST /api/v1/dashboards/` with the generic create request.

**Request body:**

```json
{
  "name": "Sales Dashboard",
  "description": "Quarterly sales metrics",
  "config": {
    "graph_types": ["bar", "line"]
  }
}
```

**Fields:**

| Field | Required | Description |
| ---- | -------- | ----------- |
| `name` | Yes | Unique name (3–100 chars, alphanumeric + spaces + hyphens) |
| `description` | No | Brief description (max 200 chars) |
| `config` | No | Dashboard configuration object (defaults to `{"graph_types": ["bar"]}`) |
| `layout_id` | Optional | UUID of an existing layout template |

The `config` field is a `DashboardConfig` object with the following structure:

| Field | Type | Description |
| ---- | ---- | ----------- |
| `graph_types` | `GraphType[]` | List of allowed graph types (at least one required). Controls which graph types can be created for this dashboard. |
| `filters` | `object[]` | Optional filter configuration presets |
| `aggregations` | `object[]` | Optional aggregation presets |
| `charts` | `object[]` | Optional chart presets |
| `title` | `string` | Optional display title |
| `description` | `string` | Optional display description |

**What happens on creation:**

1. The dashboard is created in the `dashboards` table
2. The creating user is automatically granted `admin` permission on the dashboard via the `dashboard_access` table
3. The response includes the full dashboard object with `permission: "admin"`

On success the dialog closes and the form resets for the next open, and both the admin table and
your own dashboards list refresh — a blank creation stays in Admin and never navigates away.

See [Dashboards API](../02-dashboards/dashboards-api.md) for field-level details.

### From package

Use this to create a **configured, managed** dashboard from a trusted package (for example
Theiss). The package owns the charts, filters and layout, so this mode has **no Layout
selector**: you choose a package and give the new instance a name and an optional description.
Nothing else is sendable — there is no preview step, no generic dashboard is created first and no
metadata update follows.

**How to use it:**

1. Choose **From package**. The catalog field appears; the blank form fields are kept.
2. Search by package title or key, and page through the catalog with **Previous**/**Next** if
   there are many packages. The list shows one page at a time (20 rows) plus your current
   selection; it does not download the packages themselves.
3. Select a package. Its title fills the name while the name is still untouched; a name you
   typed is never overwritten, including when you pick another package.
4. Adjust the name (any scripts are accepted, 3–100 characters) and description (max 200
   characters), then select **Create**.

Each creation is one new **named instance** of that package. Creating the same package again
produces another dashboard with its own name and data. Dashboard names are unique, so a duplicate
name is refused with a `409` conflict; correct the name and try again.

**What happens on creation:** a single `POST /api/v1/dashboards/packages/{package_key}/apply`
with `{"name", "description"}` creates the new dashboard, applies the packaged graphs, filters and
layout in one transaction, and grants you admin access. The form then opens the new dashboard.
If the outcome is not known (for example the response never arrives), the form says the dashboard
may have been created, asks you to check the dashboard list, and does not resend the same
creation; you can dismiss it and start a new, explicit attempt.

The package catalog and apply request are described in
[Dashboards API → Dashboard Package Catalog and Creation](../02-dashboards/dashboards-api.md#dashboard-package-catalog-and-creation).
Next, continue with **Upload data** below to populate the managed dashboard.

## Configure the Layout

Layouts define the UI composition of a dashboard through a grid system. Each layout organizes graphs in rows and columns. Layouts are reusable — multiple dashboards can reference the same layout.

Key concepts:

- **Grid:** A responsive grid system where graphs are positioned
- **Graph slots:** Each slot in the layout corresponds to a graph
- **Layouts are optional:** A dashboard can be created without a layout (`layout_id` is nullable)

To attach a layout to a dashboard, include `layout_id` in the create request or update the dashboard later via `PUT /api/v1/dashboards/{id}`. Layouts are managed separately via `POST/GET/PUT/DELETE /api/v1/layouts`. See [Dashboards API](../02-dashboards/dashboards-api.md#layout-endpoints) for layout CRUD operations.

## Add Graphs

Graphs are the visualizations within a dashboard. Each graph belongs to exactly one dashboard.

**Graph types available:**

| Type | Description |
| ---- | ----------- |
| `bar` | Vertical or horizontal bar charts for comparing values across categories |
| `line` | Line charts for trend analysis over time or continuous data |
| `pie` | Pie or donut charts for showing proportions of a whole |
| `table` | Tabular display of aggregated data |

**Creating a graph:**

Use the dashboard-scoped endpoint `POST /api/v1/dashboards/{dashboard_id}/graphs`:

```json
{
  "name": "Revenue by Category",
  "type": "bar",
  "dimensions": ["category"],
  "metrics": ["revenue"],
  "config": {
    "x": "category",
    "metrics": ["revenue"],
    "orientation": "v"
  }
}
```

**Fields:**

| Field | Required | Description |
| ---- | -------- | ----------- |
| `name` | Yes | Graph name |
| `type` | Yes | Graph type (`bar`, `line`, `pie`, `table`) |
| `dimensions` | Yes | List of dimension column names for GROUP BY |
| `metrics` | Yes | List of metric column names to aggregate |
| `config` | Yes | Chart configuration |

**Dimensions vs. Metrics:**

- **Dimensions** are categorical fields used for grouping and X-axis values (e.g., `month`, `category`, `region`)
- **Metrics** are numerical fields that are aggregated (summed by default) for display on the Y-axis (e.g., `revenue`, `cost`, `profit`)

The aggregation pipeline groups by `graph.dimensions + dashboard.filter.names` and sums all metric columns. See [Dashboards API](../02-dashboards/dashboards-api.md#graph-endpoints) for complete details.

**`config` is a closed vocabulary.** It accepts exactly fifteen declared keys, and an
undeclared key is **refused by name** with a `422`. Several declared keys are
**reserved** — accepted, stored, returned, and read by nothing — so a key being accepted
does not mean it changes the chart. Six of them are reserved, plus the config-level axis
twins, which are deliberately unwired. The full classification is in
[Extend Graphs → The config vocabulary](./extend-graphs.md#the-config-vocabulary).

**`config.metrics` names the pre-alias column; the response reports the served name.**
The aggregation aliases every aggregate as `{column}_{function}`, so an operator who
writes `"revenue"` under a `mean` aggregation receives rows keyed `revenue_mean`. The
response's top-level `metrics` / `dimensions` are read off the rows and are therefore
correct by construction; a client reads those and applies no suffix rule. See
[Processing API → Served measure and dimension names](../03-processing/processing-api.md#served-measure-and-dimension-names).

**No graph-editing UI exists.** Every graph reference in the frontend is a read, so
graphs are created through the API above rather than through a form.

## Add/Bind Filters

Filters allow users to interactively narrow down the data displayed in graphs.

**Filter types available:**

| Type | Description | UI Control | Value shape sent |
| ---- | ----------- | ---------- | ---------------- |
| `select` | Single value selection from a dropdown | Dropdown | Scalar |
| `multiselect` | Multiple values selection | Multi-select with chips | **`list[str]`** — a membership union; an empty list constrains nothing |
| `date` | Date selection | Date picker | Scalar |

There is **no** `range` type. The `range` filter type is **retired**: it has no control
in the panel, a stored `range` filter is refused **by name** with a `422` on a dashboard
save, and the aggregate read refuses it too. A dashboard that already stores one renders
a **non-blocking warning inside the filters panel** and sends no value — the dashboard is
**not** blanked, and it is **not** an empty state. The `FilterType.RANGE` enum member and
the `filter_type` PostgreSQL label still exist and are inert; their removal is deferred to
phase 14 (`C14-17`). See [Database Enums](../09-database/enums.md#4-filtertype) and
[Processing API → Filter values and admissibility](../03-processing/processing-api.md#filter-values-and-admissibility).

**Filter value source:**

Filters can receive their option values from two sources, controlled by `config.source`:

| Source | Description |
| ------ | ----------- |
| `"dims"` (default) | Static options defined in `config.options` array |
| `"data"` | Dynamic values extracted from aggregated data during CSV processing, stored in `dashboard_filter_values` table |

On an **ordinary (unmanaged) dashboard**, `source === "data"` fetches values from
`GET /api/v1/dashboards/{dashboard_id}/filter-values?filter_name={name}`. Values are rebuilt on
each upload, and that option list is cached for the process lifetime and invalidated explicitly
when an upload completes, so it never describes the previous file; every other query keeps its
normal refetch behaviour. That read takes **no context**: it cannot narrow by another control's
value, so a category edit revalidates no vocabulary. That is a recorded gap in the legacy surface,
not the pattern a new control copies.

A **managed (package-bound) dashboard** does not use that read. Its option controls are served by
the managed query operation, and each control publishes the request slots its option context
reads (`context_slots`), so the client's invalidation set follows the backend declaration instead
of a file generation. See
[Declared option dependencies](../02-dashboards/dashboards-managed-query-api.md#declared-option-dependencies-context_slots).

**Creating and binding filters:**

Filter records are seeded directly into the `filters` table (the development
seeder upserts them); there is **no global-filter creation HTTP endpoint** —
the `/api/v1/filters` CRUD routes were removed as orphaned and
`src/mkobi/api/routes/filters.py` is now a placeholder that holds no route.

1. A filter row has this shape:

```json
{
  "name": "category",
  "type": "multiselect",
  "config": {
    "field": "category",
    "source": "data",
    "multi": true
  }
}
```

2. Bind the filter to your dashboard via `POST /api/v1/dashboards/{dashboard_id}/filters?filter_id={filter_id}`

3. List bound filters via `GET /api/v1/dashboards/{dashboard_id}/filters`

4. Unbind via `DELETE /api/v1/dashboards/{dashboard_id}/filters/{filter_id}`

Once bound, filters appear in the dashboard's filter panel. An edit is **staged**: it changes the
panel's local draft only, and the charts change when the reader selects **Apply**. **Discard**
returns the controls to the applied selection and **Reset** clears the draft; neither reads nor
renders anything. That staging is the draft/applied boundary shipped on the unmanaged panel
(task 376) — keep it when you add a control, and answer the checklist below before the dashboard's
first upload. See [Dashboards API](../02-dashboards/dashboards-api.md#filter-endpoints) for the
complete API specification.

### Plan the dashboard interaction (MUST)

Every dashboard template that renders charts inherits one interaction standard. The rule is
stated once, in
[Frontend Architecture → Dashboard interaction standard](../07-frontend/architecture.md#dashboard-interaction-standard-normative),
with its computation half in
[Managed Dashboard Query API → Interaction and computation contract](../02-dashboards/dashboards-managed-query-api.md#interaction-and-computation-contract);
it is not repeated here. The checklist below is what a new dashboard or package must answer before
it is accepted, in the form of [Plan the overlap grain](#plan-the-overlap-grain): one box per
obligation, the reason it exists, and the evidence a reviewer records against it.

**`DIA-1` — a draft edit never reaches the charts.**

- [ ] **A draft edit dispatches no chart read and produces no plot render.** A draft edit is
  local-only state, so the boundary must hold by construction rather than by a guard added after
  the fact. *Evidence:* with the dashboard open, edit one control and record the network log and
  the DEV-only probe `window.__mkobiPlotlyReactProbe` — zero chart reads and zero completed
  `Plotly.react` calls before Apply; the reproducible check is the case
  `a draft edit issues no chart read and produces no plot render while the applied inputs stand` in
  `managedDashboardInteractionContract.test.tsx`. *Owned by*
  [Render isolation and stable identities](../07-frontend/architecture.md#dashboard-interaction-standard-normative).
- [ ] **Chart inputs stay referentially stable and chart components are isolated from unrelated
  parent state.** A parent re-render, a loading caption, a validity update or an option page must
  not reconstruct a figure while the legitimate chart inputs stand. *Evidence:* the same probe
  counts exactly one completed render per chart on Apply and zero for any non-chart state change,
  and the export capture identity is unchanged across a draft edit (case
  `re-plots each chart once on an applied change and captures the applied selection, not the draft`).
  *Owned by* the same section.

**`DIA-2` — dependencies are declared, never inferred.**

- [ ] **Each control publishes the request slots its option context reads
  (`context_slots`), and its edits invalidate exactly the controls whose declaration includes a
  slot it writes.** Both directions are read off the backend declaration: a dependency it does not
  name cannot exist, and a guessed one cannot go stale. *Evidence:* the `context` block of one
  managed query response lists a `context_slots` array per control; a one-control edit's
  options-only read names only the controls whose declared slots that edit moved (cases
  `re-reads no declared dependent on an entity toggle and keeps Apply available`,
  `re-reads exactly the entity control on a dimension-mode edit`,
  `re-reads exactly the declared dependents of a category edit and blocks while they are unknown`;
  backend cases `test_context_slots_are_derived_from_the_executed_option_read` and
  `test_option_context_key_moves_exactly_with_the_rendered_predicate`). *Owned by*
  [Declared option dependencies](../02-dashboards/dashboards-managed-query-api.md#declared-option-dependencies-context_slots).
- [ ] **The declaration is derived from the executed option read — not authored in the package,
  the template or the client.** A hand-written slot list, or a frontend switch that maps an edit to
  affected controls, is the second account `DIA-2` exists to prevent. *Evidence:* the published
  slots match the slots the control's own read executes, and no module maps an edit to a dependent
  set; removing the declaration, or naming a slot the request cannot express, makes the client
  re-read every slot (slow but correct) and never fewer. *Owned by* the same section.

**`DIA-3` — Apply follows established validity.**

- [ ] **Apply is blocked only by an invalid or not-yet-established *affected* selection, never by a
  pending request.** A background read is not an invalid value; gating on it makes every new draft
  look invalid. *Evidence:* an edit that provably moves no vocabulary leaves Apply enabled with
  nothing in flight (case
  `re-reads no declared dependent on an entity toggle and keeps Apply available`); an affected
  value that is unknown or reported invalid still blocks (`re-reads exactly the declared dependents
  of a category edit and blocks while they are unknown`,
  `blocks Apply outright when an affected value is reported invalid`); a pending read for an
  unaffected control leaves Apply enabled (case
  `keeps Apply available while a pending request concerns no affected selection`). *Owned by*
  [Evidence-based Apply](../07-frontend/architecture.md#dashboard-interaction-standard-normative).
- [ ] **There is one commit path on every surface that renders filtered charts, including the
  unmanaged/legacy path.** A surface that commits on a timer, a blur or an edit violates `DIA-1`
  whether or not the managed host complies, and an `Apply` button that gates nothing misleads more
  than no button at all. *Evidence:* on an ordinary dashboard, edits before Apply issue no
  `/data/aggregated` request and produce no plot render, Discard returns to the applied selection
  with no request, and Apply commits exactly once (cases
  `keeps an edit local until Apply, which commits it exactly once`,
  `drops the draft on Discard without a request or a plot render`,
  `keeps Reset local, with no second commit path before Apply`). *Owned by* the draft/applied
  boundary in the standard above.

**`DIA-4` — an options-only read stays an options read.**

- [ ] **An options-only read does no chart work and no full-relation coverage work.** The option
  page is what a control needs to draw; a chart result, or a `count(distinct …)` over the whole
  relation, is not. *Evidence:* the request is `chart_ids: []`, the response carries `charts: []`
  and one page per requested control, and the recorded statement log for that read contains no
  chart statement and no coverage aggregate — the period bounds come from an index-supported
  bounds statement (backend cases
  `test_options_only_read_declares_uncomputed_coverage_and_keeps_bounds` and
  `test_option_vocabulary_statement_is_bounded_to_the_option_graph`). *Owned by*
  [Options-only computation boundary](../02-dashboards/dashboards-managed-query-api.md#options-only-computation-boundary);
  the latency envelope and its measured miss are
  [tracked separately](../02-dashboards/dashboards-managed-query-api.md#options-only-latency-target).
- [ ] **Coverage reads `uncomputed`, and no reader renders it as zero.** `observed_date_count: 0`
  under an uncomputed read is a default, not a measurement; a chart read keeps the exact counters.
  *Evidence:* the options-only response's coverage block is
  `{"coverage":"uncomputed", …}` and the chart card draws no coverage line for it, while a chart
  read reports `observed_only` with the exact `observed_date_count`. *Owned by*
  [Explicit uncomputed coverage state](../02-dashboards/dashboards-managed-query-api.md#explicit-uncomputed-coverage-state).

**What this checklist does not certify.** It is what a new dashboard or package must answer; it is
not evidence that the shipped ones do. The
[compliance audit](../../.ai/audit/18-dashboard-template-compliance.md) judged every surface that
existed at its revision and found no compliant cell. Remediation task 376 closed the unmanaged
staging gap and carried the managed V1 findings as accepted escalations; the unmanaged vocabulary
read still takes no context and that panel still holds no validity authority, and the managed V1
host still has no draft/applied split, no declared-dependency consumption and no Apply row — a new
dashboard must not be authored onto it. Verification task 382 owns the verdict, so until it reports
no shipped template is implied compliant.

## Set Up Processing Config

The processing config defines how CSV data is parsed and transformed before aggregation. It is stored in the `processing_configs` table with a `settings` JSONB object.

**Key settings:**

| Setting | Type | Default | Description |
| ------- | ---- | ------- | ----------- |
| `loader` | `string` | — | Accepted compatibility field with no worker behaviour: stored and returned, read by nothing in the worker |
| `date_column` | `string` | — | Accepted compatibility field with no worker behaviour: declare YoY sources in `yoy_config.year_column` / `yoy_config.month_column` |
| `timezone` | `string` | — | Accepted compatibility field with no worker behaviour: no date operation reads it |
| `encoding` | `string` | `"UTF-8"` | Character encoding |
| `separator` | `string` | `","` | CSV delimiter character |
| `decimal_separator` | `string` | — | Decimal separator (e.g., `","` for EU format) |
| `column_types` | `object` | — | Column type casting map (e.g., `{"age": "int", "price": "float"}`) |
| `date_format` | `string` | — | Date format string for parsing date columns |
| `renames` | `object` | — | Column renaming map |
| `computed_fields` | `object[]` | — | Computed column expressions |
| `filters` | `object[]` | — | Row-level filters applied during processing |
| `groupby` | `string[]` | — | GROUP BY columns for pre-aggregation |
| `aggregations` | `object[]` | — | Aggregation config (sum, avg, count, etc.) |
| `yoy_config` | `object` | — | Year-over-year comparison config |
| `share_config` | `object` | — | Share calculation config |
| `custom_metrics` | `object[]` | — | Custom metric formulas |

**Compatibility keys.** `loader`, `date_column` and `timezone` are accepted so
stored payloads and the development seeder keep validating, but the worker reads
none of them: they change no parse, no date operation and no aggregation.
Year-over-year comparison is configured by `yoy_config`, which names its own
`year_column` and optional `month_column`.

`metric_agg` is a **top-level** field of the processing-config request and response, not
a key inside `settings`. It selects the default aggregation function and accepts any of
the ten `AggregationFunctionEnum` values; an unrecognised name is rejected rather than
stored as a sum.

**An unknown `settings` key is a `422`.** The settings model forbids extras, so a
misspelled setting is named in the error rather than silently dropped.

### Plan the overlap grain

An APPEND compares the incoming aggregate keys with the keys already published in the
same dashboard, so a dashboard needs its key decisions recorded before its first
upload. The operational rule is stated once in
[Processing API → Processing Modes](../03-processing/processing-api.md#the-append-overlap-contract-product-wide-standard);
this checklist is what a new dashboard or package must answer.

- [ ] **Authoritative overlap grain.** Name the most detailed aggregate grain the
  dashboard declares — the one whose key still resolves to a single stored row. Keys
  are compared only at that grain; coarser charts are outside key matching and serve
  the date step. Theiss, the current package, uses the six segment charts G05–G10; the
  base graph shared by G01–G04 and the G11 scatter are coarser.
- [ ] **Canonical key dimensions.** Name the dimensions that make two rows the same
  aggregate. In the current model a key is `(graph_id, dims)` inside one dashboard, so
  every dimension that differentiates a fact — a segment field such as `channel` — must
  be part of `dims`, and every value is compared in the canonical form the storage
  layer writes.
- [ ] **Mergeable metric components.** Name which measures are additive from stored
  components (sums with their per-measure observation counts, joint pair counts and
  jointly observed sums) and which are derived at read time (shares, `Av`, AWW, summary
  means). A metric that cannot be recomputed from stored components cannot be merged,
  and its APPEND still replaces the finished value until the generic component state
  ships — see [ADR-007](../90-adr/adr-007-mergeable-generic-aggregate-states.md).
- [ ] **Confirmation rule.** A single matching key at that grain is enough to require
  confirmation, whatever the metric values are. Metric values are a diagnostic, never
  the test.

The product standard applies to every dashboard, managed or ordinary. The shipped
capability is narrower: only the managed write contract merges additively and reports
the overlap levels today; an ordinary dashboard's `append` and the legacy upload still
replace an existing key's finished value and run no overlap detection.

### Plan the processing path

The processing rules are stated once in
[Backend Architecture → Single-pass transformation and derived completeness](../06-backend/architecture.md#single-pass-transformation-and-derived-completeness-perf-r1-perf-r2)
and ruled in [the decision register](../00-overview/decision-register.md#performance-and-single-pass-processing).
They are **mandatory acceptance criteria** for a new dashboard, template or package. A
definition that cannot answer every item below is not ready, and being a first upload, a
small dashboard or "not Theiss" creates no exemption.

- [ ] **One transformation, named.** You can name the single canonical transformation step
  for one uploaded member (row filters, casts, renames, computed fields) and say where its
  result lives — a materialised frame, or the bounded runs of the chunked variant. If two
  charts each execute that step, the template fails: a lazy plan collected once per chart is
  still one execution per chart.
- [ ] **Every chart reduces the same result.** Each chart's grouping, comparison, share or
  pivot derives from that one result. Reductions may differ per chart; the input to them may
  not, and no chart re-applies a filter, cast, rename or computed field to the source.
- [ ] **The memory escape hatch is a decision.** You can state whether the whole-member frame
  fits the worker's memory ceiling. If it does not, the definition names the chunked
  bounded-memory variant with incremental reduction, and the measurement that chose it. "It
  happened to work" is not a decision.
- [ ] **Completeness comes from the reduction.** For every chart that reports completeness,
  the counts behind it (`observed_facts`, `applicable_facts`, `measured_facts`,
  `missing_dimension_facts`, the output limit) are produced by the same reduction that
  produced the values. A second population statement is acceptable only where you can prove
  exact equivalence, and no more than one bounded refusal-path query is added beyond that.
- [ ] **The semantics survive the derivation.** `observed_facts == applicable_facts` still
  means complete, a source-absent fact stays distinguishable from a fact the system could not
  place, and an `output_limit` chart still refuses truthfully. Deriving a count may not change
  what it claims, and a truthfully truncated result is never presented as complete.
- [ ] **No redundant work, and no resource excuse.** Removing a scan, query, validation or
  transformation step changes no value, and no step is kept because it is "cheap". A
  performance problem is not closed by raising a cap, timeout, CPU or memory allowance; a
  limit that is genuinely wrong is a separate, measured decision.

The milestone that audits every shipped template against these criteria, with the measured
baseline, is [the PERF track](../roadmap/r-05-dashboard-performance.md#perf-01).

**Important:** The upload pipeline automatically fetches the dashboard's processing config and passes it to the background worker. No manual wiring is needed.

**Character Support:** All text fields support both Cyrillic and Latin characters through UTF-8 encoding. Russian and English content can be displayed side-by-side in dashboard data, chart labels, and filter values.

**Date Format:** The standard date format for user-facing displays is `dd/mm/yyyy` (e.g., `31/12/2024`). The `date_format` setting in processing config defines how input dates are parsed from CSV files (e.g., `%d.%m.%Y`, `%Y-%m-%d`).

Set up the processing config via `PUT /api/v1/processing-configs/{dashboard_id}`. See [Processing API](../03-processing/processing-api.md) for annotated examples.

## Upload Data

After setting up graphs, filters, and processing config — or right after creating a dashboard
**From package** — upload your CSV data to populate the dashboard. A packaged dashboard is
already fully configured (package-owned charts, filters and layout); the only setup left is
uploading the data it reads. Use the managed **Upload data** action opened from the dashboard, or
the equivalent endpoint below.

**Endpoint:** `POST /api/v1/upload/{dashboard_id}`

| Attribute | Value |
| --------- | ----- |
| **Method** | `POST` |
| **Path** | `/api/v1/upload/{dashboard_id}` |
| **Auth level** | Editor+ |
| **Query param** | `mode` — `overwrite` (default) or `append` |
| **Body** | `multipart/form-data` with file field |

> A managed (package-bound) dashboard uploads through the ingestion-batch operations —
> `POST /api/v1/dashboards/{dashboard_id}/ingestion-batches` plus its member, finalize
> and Load calls — not through this legacy route. Only the managed batch merges
> additively and runs overlap detection.

**File constraints:**

- Allowed extensions: `.csv`, `.csv.gz`
- Allowed MIME types: `text/csv`, `application/gzip`, `application/x-gzip`
- MIME type detection uses server-side content sniffing (`python-magic`), not the client header
- Maximum file size enforced on the backend (including during streaming writes), measured on the **decompressed** stream for `.csv.gz`
- Rate limiting enforced on the upload endpoint

For a managed package batch, the `MANAGED_BATCH__*` admission envelope also
applies, and raising only the legacy `UPLOAD__MAX_FILE_SIZE_MB` does not widen a
full import. Units, defaults, the approved full-import example, verification and
recovery are in [Import capacity and container resources](docker-capacity.md).

**Upload modes:**

- **overwrite** — Clears all existing aggregated data for the dashboard, then stores new aggregates
- **append** — Keeps existing aggregated data and adds: a managed batch merges the incoming additive components into an existing key and inserts a new key; legacy/generic APPEND still replaces by key. A key match at the dashboard's overlap grain raises the possible-double-counting warning before publication; a date-only overlap gets an informational notice and no confirmation.

An overlapping managed load reports one of three levels; the full contract is
[Processing API → Processing Modes](../03-processing/processing-api.md#the-append-overlap-contract-product-wide-standard).
What the operator sees:

- **Level 1 — dates do not overlap.** Nothing is shown; the batch publishes normally.
- **Level 2 — dates overlap, no matching key.** An informational notice says the
  incoming values are added to the existing dates rather than replacing them. There is
  no decision to make and the batch proceeds.
- **Level 3 — at least one aggregate key matches.** A warning states the possible double
  count and names the two actions: **Append anyway** adds the entire batch, **Cancel**
  leaves the published data unchanged. The warning appears whatever the metric values
  are — equal values do not make the upload a duplicate.

The level is decided by keys at the dashboard's authoritative overlap grain (the
Theiss package uses G05–G10; the base graph and G11 serve the date step), never by
metric values. The upload contract has no correction or rewrite route; `Reset data` is
a separate operation — see
[Upload UI → Overlap warning and Load](../07-frontend/upload-ui.md#overlap-warning-and-load-three-levels).

> The legacy `POST /api/v1/upload/{dashboard_id}?mode=append` route runs no overlap
> detection and reports no level; its `append` still replaces an existing key's
> finished value. The three levels above apply to the managed ingestion batch.

**Processing pipeline:**

When a file is uploaded, the following happens automatically:

1. File is streamed to temporary storage (8KB chunks)
2. File is validated (MIME type, extension, size)
3. A processing log entry is created with status `started`
4. Status is updated to `uploaded`
5. File is moved to final location
6. Background job is enqueued
7. The background worker (`data_worker.py`):
   - Parses CSV using Polars with the parse-time processing config settings (separator, encoding)
   - Applies post-read transformations (column-type casts from `column_types`, decimal separator, column renames, computed fields)
   - Applies processing config (filters, aggregations, YoY, custom metrics)
   - For each graph, performs GROUP BY on `graph.dimensions + dashboard.filter.names`
   - Stores results in `aggregated_data` table
   - Extracts distinct filter values and stores in `dashboard_filter_values` table
   - Deletes the temporary file
   - Updates processing log to `completed` or `failed`

**Task lifecycle:**

```
started → uploaded → processing → completed/failed
```

Check processing status via `GET /api/v1/upload/status/{task_id}`. There is **no**
`success` status; a successful run reports `completed`. See [Processing API](../03-processing/processing-api.md) for complete endpoint details.

## Verify Results

After upload completes, verify the results:

**Check processing status:**

Use `GET /api/v1/upload/status/{task_id}`. A successful status returns `"completed"` with a `rows_processed` count.

**View uploaded data:**

Open the dashboard view to see graphs rendered with your data. If graphs show data, the upload and processing completed successfully.

**Test the filter interaction.** Select values in the filter panel and verify the staged boundary,
not only that a chart changed:

- Filter options populate for `source: "data"` filters; on a managed dashboard, one edit re-reads
  only the controls its declaration names as affected.
- Before **Apply**, no chart read is issued and no chart is re-plotted. The panel holds a draft;
  **Discard** returns to the applied selection with no request, and **Reset** clears the draft only.
- **Apply** commits exactly once and re-plots each chart exactly once. On a managed dashboard it is
  unavailable only for an invalid or not-yet-established affected selection, never merely because an
  option read is in flight.
- Multiple filters work together under the declared dependencies, not under a whole-store refresh.

Record what you saw — the request log, the `Plotly.react` probe count, or the contract cases — against
each box of [Plan the dashboard interaction](#plan-the-dashboard-interaction-must). **An enabled
Apply is not the completion signal**: the test is that an edit made before Apply reaches neither the
chart data nor the chart rendering.

The unmanaged panel stages its edits but holds no validity authority, so it does not gate Apply on
established validity; that gap and the context-free legacy vocabulary read are carried by the
[compliance audit](../../.ai/audit/18-dashboard-template-compliance.md), and no surface is verified
compliant until task 382 reports.

**Read the render states.** A chart that shows data is not the only success signal. The
dashboard distinguishes four states plus one more after a failed refetch — no charts, a
chart with no rows, a chart whose measure is **absent** from the served data (drawn as a
gap, with a per-chart note naming the column), a chart rendered normally, and retained
data marked out of date. A present **zero is never** the absent state. See
[UI Pages → Dashboard View Page](../07-frontend/pages.md#4-dashboard-view-page-dashboardid).

See [Data Flow](../00-overview/data-flow.md) for the complete end-to-end pipeline.

## Grant Dashboard Access

Share your dashboard with other users by granting access permissions.

**Endpoint:** `/api/v1/dashboards/{dashboard_id}/access`

| Action | Method | Auth level |
| ------ | ------ | ---------- |
| Grant access | `POST` | Owner or administrator |
| List access | `GET` | Owner or administrator |
| Revoke access | `DELETE` | Owner or administrator |

**Permission levels:**

| Level | Description |
| ----- | ----------- |
| `view` | Read-only access to dashboard and its data |
| `edit` | Can upload data and trigger processing |
| `admin` | Full control including dashboard management and access grants |

**Grant access request body:**

```json
{
  "user_id": "550e8400-e29b-41d4-a716-446655440000",
  "dashboard_id": "660e8400-e29b-41d4-a716-446655440001",
  "permission": "view"
}
```

Note: The `dashboard_id` in the request body must match the URL path parameter.

**Re-granting is a write.** Granting over an existing `(user_id, dashboard_id)` pair
applies the requested permission and updates the stored row — it is not a no-op, and the
response echoes the requested permission because that is what the boundary admitted.

**Revoke access:** `DELETE /api/v1/dashboards/{dashboard_id}/access/{user_id}`

See [Dashboards API](../02-dashboards/dashboards-api.md#dashboard-access-management) for API details and [Access Schema](../09-database/schema-access.md) for the table structure.

## Ongoing Operations

Dashboard management continues after initial setup. Common ongoing tasks include:

**Re-uploading data:**

Upload new data files at any time. Use `overwrite` to replace existing data or `append` to add to it (a managed batch merges the incoming additive components; legacy append replaces by key). An append always adds; if the upload's keys match published rows at the dashboard's overlap grain, it warns before publication and offers **Append anyway** or **Cancel**, while a date-only overlap publishes with an informational notice. The `dashboard_filter_values` table is also rebuilt on each upload, and the client's cached option lists are invalidated with it.

**Modifying processing config:**

Update the processing configuration via `PUT /api/v1/processing-configs/{dashboard_id}` when your CSV format changes. Changes take effect on the next upload.

**Managing filters:**

- Bind/unbind filters via `POST/DELETE /api/v1/dashboards/{id}/filters`
- Re-upload data to update dynamic filter values (when `source: "data"`)
- Filter **rows** have no update endpoint — the `/api/v1/filters` CRUD routes were removed as orphaned. Change a filter's `type` through the dashboard's `config.filters` on a dashboard save, or rewrite the row directly

**Re-granting access:**

Access permissions are persistent. Users retain their permission level until revoked. You can change a user's permission level by granting a new level (the system upserts the record).

## Troubleshooting

Common issues and their resolutions:

**Upload rejected:**

- Verify file extension is `.csv` or `.csv.gz`
- Check that the file content matches allowed MIME types (server-side detection)
- Ensure file size is within backend limits
- Confirm you have Editor+ role on the dashboard
- For a managed batch, check the [import capacity](docker-capacity.md) envelope;
  raising only `UPLOAD__MAX_FILE_SIZE_MB` does not enable a full import

**Processing stuck in `processing` state:**

- Check processing logs via Admin → Processing Logs
- Verify the CSV structure matches the processing config
- Ensure all required columns are present in the data
- Check for malformed data rows that might cause parsing failures
- Note: a periodic cleanup task marks entries stuck in `processing` for more than 30 minutes as `failed`

**No data after upload:**

- Verify graphs have correct `dimensions` and `metrics` configured
- Check that processing completed with `"completed"` status
- Ensure at least one graph exists on the dashboard
- Review processing config settings (separator, encoding, column_types) for mismatches

**Filter not working:**

- Verify filter is bound to the dashboard
- Check `config.field` matches a dimension name in your data
- For `source: "data"` filters, re-upload to populate filter values
- Ensure filter values exist in the aggregated data
- Check the panel for a warning alert — a declared type with no evaluable control sends no value, and the request may be refused with a `422`

**Chart shows a gap instead of a value:**

- The measure column resolved for that series is not among the served metric names
- Compare the chart's configured `config.metrics` entries with the response's top-level `metrics`; the served names are post-alias, the configured ones are pre-alias
- A re-upload under a different `metric_agg` changes the alias

**Access grant not working:**

- Confirm you have the Admin role
- Verify the target user exists in the system
- Check that `dashboard_id` in request body matches the URL parameter

## Appendix

**Simple processing config example:**

```json
{
  "settings": {
    "encoding": "utf-8",
    "separator": ","
  }
}
```

A minimal configuration for standard CSV files with comma separator and UTF-8 encoding.

**Medium processing config example (with date parsing):**

```json
{
  "settings": {
    "date_format": "%Y-%m-%d",
    "encoding": "utf-8",
    "separator": ",",
    "yoy_config": {
      "year_column": "sale_date",
      "value_column": "revenue_sum"
    }
  }
}
```

`date_format` drives date parsing. The year-over-year comparison reads
`yoy_config.year_column` (and its optional `month_column`); the top-level
`date_column` and `timezone` keys are accepted for compatibility but change
nothing about how dates are parsed or compared.

**Complex processing config example (custom separators, type casting, computed fields):**

```json
{
  "settings": {
    "date_format": "%d.%m.%Y",
    "separator": ";",
    "encoding": "utf-8",
    "decimal_separator": ",",
    "column_types": {
      "region": "str",
      "revenue": "float",
      "units": "int"
    },
    "renames": {
      "old_name": "new_name"
    },
    "computed_fields": [
      {
        "name": "profit_margin",
        "expr": "(revenue - cost) / revenue * 100"
      }
    ]
  }
}
```

Uses semicolon separator (common in European CSV files), explicit column type casting, column renaming, and computed fields.

Every setting above lives **inside** `settings`. There is no `dimension_columns` or
`metric_columns` key: which columns are dimensions and which are metrics is declared on
the **graph** (`dimensions` / `metrics`), not in the processing config.

## DB/API Reference

| Table | Purpose | Key Columns | Docs |
| ----- | ------- | ----------- | ---- |
| `dashboards` | Dashboard definitions | `id`, `name`, `description`, `config` (JSONB), `layout_id` | [schema-core.md](../09-database/schema-core.md) |
| `graphs` | Graph configurations | `id`, `dashboard_id`, `name`, `type`, `dimensions`, `metrics`, `config` (JSONB) | [schema-core.md](../09-database/schema-core.md) |
| `filters` | Global filter definitions | `id`, `name`, `type`, `config` (JSONB) | [schema-core.md](../09-database/schema-core.md) |
| `dashboard_filters` | Dashboard-filter bindings | `dashboard_id`, `filter_id` | [schema-access.md](../09-database/schema-access.md) |
| `dashboard_filter_values` | Cached filter options | `dashboard_id`, `filter_name`, `filter_value` | [schema-processing.md](../09-database/schema-processing.md) |
| `processing_configs` | CSV parsing settings | `dashboard_id`, `settings` (JSONB) | [schema-processing.md](../09-database/schema-processing.md) |
| `processing_logs` | Task status tracking | `id`, `dashboard_id`, `status`, `message`, `started_at`, `finished_at` | [schema-processing.md](../09-database/schema-processing.md) |
| `aggregated_data` | Stored chart data points | `dashboard_id`, `graph_id`, `dims` (JSONB), `metrics` (JSONB) | [schema-processing.md](../09-database/schema-processing.md) |
| `dashboard_access` | User permissions | `user_id`, `dashboard_id`, `permission` | [schema-access.md](../09-database/schema-access.md) |

## Cross-Links

- [Dashboards API](../02-dashboards/dashboards-api.md) — CRUD for dashboards, graphs, filters, access management
- [Processing API](../03-processing/processing-api.md) — Upload, processing, and data endpoints
- [Core Schema](../09-database/schema-core.md) — Table definitions for users, dashboards, layouts, graphs, filters
- [Processing Schema](../09-database/schema-processing.md) — Table definitions for aggregated data, processing configs, processing logs
- [Access Schema](../09-database/schema-access.md) — Table definitions for dashboard_access, dashboard_filters
- [Database Enums](../09-database/enums.md#4-filtertype) — `FilterType` and the retired `range` label
- [Data Flow](../00-overview/data-flow.md) — End-to-end upload-to-display pipeline
- [UI Pages](../07-frontend/pages.md#4-dashboard-view-page-dashboardid) — The dashboard's render states
- [Extend Graphs](./extend-graphs.md) — How to add new graph types
- [Extend Filters](./extend-filters.md) — How to add new filter types