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

This guide walks administrators through creating and operating a managed dashboard in
the mkobi BI Dashboard System. Every dashboard is created from a trusted template
package; there is no blank dashboard, generic graph authoring, or unbound dashboard
creation path. The guide covers the Admin template flow, the managed data lifecycle,
access management and troubleshooting. Field-level API details live in the
[Dashboards API](../02-dashboards/dashboards-api.md) reference.

## Prerequisites

You must have the Admin role to create dashboards. Additionally, you should:

- know which trusted template fits the data source (for example Theiss, or Demo in
  development/test environments);
- have the CSV or CSV.gz data source that matches the template's declared input;
- understand that the template owns the charts, filters, layout and processing
  configuration; the creator supplies only the dashboard name and optional
  description.

## Pre-Creation Planning

Before creating a dashboard, plan the following:

- **Template:** Confirm the template is registered, validated and eligible in the
  current environment. The catalog excludes templates that are out of environment
  scope; Demo is available only in development and test.
- **Data source:** Confirm the CSV/CSV.gz file has the columns the template declares.
  The template owns dimension, metric and date interpretation.
- **Interaction:** Answer the [dashboard interaction checklist](#plan-the-dashboard-interaction-must) -
  draft/applied staging, declared dependencies, evidence-based Apply and the options-only
  read. It binds every template that renders charts, so plan it before the first upload.
- **Processing path:** Decide how one uploaded member is transformed once and how every
  chart reduces that result, and how each chart's completeness follows from it - see
  [Plan the processing path](#plan-the-processing-path) below.
- **Overlap behavior:** When the template offers APPEND, confirm the declared overlap
  mode and fields - see [Plan the overlap grain](#plan-the-overlap-grain) below.

## Create the Dashboard

Open **Admin → Dashboard Management → Create Dashboard**. The dialog always shows the
required **Dashboard template** picker first; there is no mode selector.

### Required template selection

The picker reads the authenticated template catalog
(`GET /api/v1/dashboards/packages`). Its states are part of the creation flow:

- **Loading:** the picker shows `Loading templates…`; the form keeps its state and
  cannot dispatch a creation while the catalog is loading.
- **Empty catalog:** an unfiltered empty catalog shows `No templates available`; a
  search with no matches shows `No templates match this search`. Creating without a
  selection is refused by client validation with
  `Select a template to create a dashboard from` and sends no request.
- **Unavailable / error:** a failed catalog read shows `Templates are unavailable` with a
  **Retry** action. It is never reported as an empty catalog, and an existing selection
  can still be used; creating without a selection sends nothing.
- **Available catalog:** search by template title or key and move through catalog pages
  with **Previous** and **Next**. Selecting a template fills the name while the name is
  still untouched; a name you typed is never overwritten.

The picker lists one page at a time (20 rows) plus the current selection; it does not
download template definitions.

### Name, description and apply

1. Select a trusted template.
2. Adjust the name (3–100 characters) and optional description (maximum 200
   characters).
3. Select **Create**.

Creation is a single `POST /api/v1/dashboards/packages/{package_key}/apply` with only
the closed request body `{"name", "description"}`. The template supplies the charts,
filters, layout and processing configuration, and the successful apply creates the new
named instance, its managed binding and the creator's admin access in one transaction.
Creating the same template again produces another dashboard with its own name and
data.

- **Success:** the dialog closes, both the admin and personal dashboard lists are
  invalidated, and the browser navigates once to `/dashboard/{dashboardId}`.
- **Correctable refusal:** duplicate names (`409`), permission failures (`403`) and
  validation failures (`422`, for example an unknown, retired or out-of-environment
  template) keep the form and its input. For a definite `VALIDATION_ERROR` the bounded
  server detail is shown, so the reason can be corrected or another template selected.
- **Unknown outcome:** if the outcome is not known (for example the response never
  arrives), the dialog says `The dashboard may have been created`, asks you to check the
  dashboard list, and does not resend that exact attempt. Dismiss it and start a new,
  explicit attempt if needed.
- **Session change:** a reply that belongs to a superseded session claims nothing,
  changes no cache and does not navigate.

The template catalog and apply contract are described in
[Dashboards API → Dashboard Package Catalog and Creation](../02-dashboards/dashboards-api.md#dashboard-package-catalog-and-creation).
Continue with [Upload Data](#upload-data) below to populate the managed dashboard.

### Editing metadata

Dashboard metadata stays editable after creation. **Edit** in Dashboard Management
sends `PUT /api/v1/dashboards/{dashboard_id}` with `name` and/or `description` only.
The template owns the layout, charts, filters, processing configuration and binding;
those fields are not part of the metadata update contract and are refused by the
request model. The update works on managed dashboards and leaves the template
structure and release reference unchanged.

### Dashboard view

The dashboard view is Managed-only. A dashboard whose stored row has a trusted package
binding renders the managed view, charts, filters, layout and export actions. If a row
has no usable binding, the view fails closed with a clear configuration error instead
of falling back to a legacy unmanaged renderer.

## Upload Data

After creating a dashboard, upload your CSV data from the dashboard's **Upload data**
action. Upload is the managed ingestion-batch lifecycle:

- `POST /api/v1/dashboards/{dashboard_id}/ingestion-batches` creates a batch;
- `PUT /api/v1/dashboards/{dashboard_id}/ingestion-batches/{batch_id}/members/{member_id}`
  uploads each member;
- `POST /api/v1/dashboards/{dashboard_id}/ingestion-batches/{batch_id}/finalize`
  finalizes and starts processing;
- `POST /api/v1/dashboards/{dashboard_id}/ingestion-batches/{batch_id}/load` publishes
  after an overlap confirmation;
- `POST .../ingestion-batches/{batch_id}/cancel` cancels a batch;
- `DELETE /api/v1/dashboards/{dashboard_id}/data` resets all published data.

Progress, member diagnostics and status are read through the same batch endpoints
(`GET .../ingestion-batches/{batch_id}` and `GET .../ingestion-batches/capabilities`).
There is no legacy `POST /api/v1/upload/{dashboard_id}`, status, result, or
`GET /api/v1/data/aggregated` route.

**File constraints:**

- Allowed extensions: `.csv`, `.csv.gz`
- Allowed MIME types: `text/csv`, `application/gzip`, `application/x-gzip`
- MIME type detection uses server-side content sniffing (`python-magic`), not the client header
- Maximum file size and batch limits are enforced on the backend, including during
  streamed writes, measured on the **decompressed** stream for `.csv.gz`
- The `MANAGED_BATCH__*` admission envelope applies to every managed import; raising only
  legacy upload settings does not widen a full import. Units, defaults, the approved
  full-import example, verification and recovery are in
  [Import capacity and container resources](docker-capacity.md).

**Processing modes:**

- **overwrite (replace)** clears existing aggregated data for the dashboard and stores
  the new result.
- **append** keeps existing aggregated data and merges the incoming additive
  components into existing keys, inserting new keys. The template's declared overlap
  policy decides whether publication needs confirmation.

What the operator sees on an overlapping managed load, under the template's declared
`append_policy` (this release admits `date_only`; Theiss and Demo declare it):

- **No shared represented date (`level=none`).** Nothing is shown; the batch publishes
  normally. Disjoint bounds exit after one bounds query; intersecting bounds compare
  exact represented dates only inside the intersection, so no key, segment or hash
  probe runs in date mode.
- **A shared represented date (`level=date_overlap`, `confirmation_required=true`).**
  A date warning states that some dates already exist and appending may double-count
  data for those dates. **Append anyway** submits the observed `{generation,
  warning_revision, report_digest}`, which adds the whole batch; **Cancel upload**
  calls the batch cancel, which writes no aggregate row and leaves published data,
  `published_revision` and `reset_epoch` unchanged.
- **Informational notice (`level=date_overlap`, `confirmation_required=false`).**
  The non-date/legacy form only; no current template declares it. The notice says
  the values are added to the existing dates rather than replacing them, and the
  batch proceeds without a decision.
- **Key warning (`level=key_overlap`, `confirmation_required=true`).** Reserved for
  the future full-key contract (`full_key` is refused at manifest validation). It
  warns of a possible double count and offers the same **Append anyway** and
  **Cancel upload** actions; metric values are diagnostics only and never decide the
  level.

The policy is resolved from the frozen package binding, fails closed when missing or
unsupported, and there is no correction or rewrite route; **Reset data** is the
separate reset operation.
[Upload UI → Overlap warning and Load](../07-frontend/upload-ui.md#overlap-warning-and-load-three-levels)
and [Processing API → Processing Modes](../03-processing/processing-api.md#the-append-overlap-contract-product-wide-standard).

**Processing lifecycle:**

1. The batch records the member and streams the upload to managed staging.
2. Validation checks MIME type, extension, size and the admission envelope.
3. The worker parses the CSV using the template's declared processing definition
   (separator, encoding, casts, date interpretation, computed fields and filters).
4. Each template chart reduces one canonical transformed result into published
   `aggregated_data`.
5. Filter options and vocabulary are rebuilt or cleared with publication and reset.
6. The batch and its members report terminal `completed`, `failed` or `cancelled`
   status through the managed batch routes.

An unknown `settings` key in a template's processing definition is refused by the
shared validator; the template is validated before it can be registered, released or
applied.

## Verify Results

After a batch reaches `completed`:

- **Check the batch:** read `GET /api/v1/dashboards/{dashboard_id}/ingestion-batches/{batch_id}`
  or the Import Monitor in the dashboard. A completed batch reports completed members
  and published diagnostics; there is no `success` status.
- **View data:** open the dashboard. Charts are served by
  `POST /api/v1/dashboards/{dashboard_id}/package-query`, using the stored package
  binding.
- **Check chart states:** no charts, a chart with no rows, a chart whose measure is
  absent from the served data (drawn as a gap with a per-chart note), a normally
  rendered chart, and retained data marked out of date. A present zero is never the
  absent state. See
  [UI Pages → Dashboard View Page](../07-frontend/pages.md#4-dashboard-view-page-dashboardid).

**Test the filter interaction.** Select values in the filter panel and verify the
staged boundary, not only that a chart changed:

- Filter options come from the managed query's option reads; one edit invalidates only
  the controls named by the backend's declared `context_slots`.
- Before **Apply**, no chart read is issued and no chart is re-plotted. The panel holds a
  draft; **Discard** returns to the applied selection with no request, and **Reset**
  clears the draft only.
- **Apply** commits exactly once and re-plots each chart once. Apply is unavailable only
  for an invalid or not-yet-established affected selection, never merely because an
  option read is in flight.
- Multiple filters work together under the declared dependencies, not under a
  whole-store refresh.

Record what you saw - the request log, the `Plotly.react` probe count, or the contract
cases - against each box of [Plan the dashboard interaction](#plan-the-dashboard-interaction-must).
**An enabled Apply is not the completion signal**: the test is that an edit made before
Apply reaches neither the chart data nor the chart rendering.

See [Data Flow](../00-overview/data-flow.md) for the complete end-to-end pipeline.

### Plan the dashboard interaction (MUST)

Every dashboard template that renders charts inherits one interaction standard. The rule
is stated once, in
[Frontend Architecture → Dashboard interaction standard](../07-frontend/architecture.md#dashboard-interaction-standard-normative),
with its computation half in
[Managed Dashboard Query API → Interaction and computation contract](../02-dashboards/dashboards-managed-query-api.md#interaction-and-computation-contract);
it is not repeated here. The checklist below is what a new dashboard or package must
answer before it is accepted.

**`DIA-1` - a draft edit never reaches the charts.**

- [ ] **A draft edit dispatches no chart read and produces no plot render.** A draft edit
  is local-only state, so the boundary must hold by construction rather than by a guard
  added after the fact. *Evidence:* with the dashboard open, edit one control and record
  the network log and the DEV-only probe `window.__mkobiPlotlyReactProbe` - zero chart
  reads and zero completed `Plotly.react` calls before Apply; the reproducible check is
  the case `a draft edit issues no chart read and produces no plot render while the
  applied inputs stand` in `managedDashboardInteractionContract.test.tsx`.
- [ ] **Chart inputs stay referentially stable and chart components are isolated from
  unrelated parent state.** A parent re-render, a loading caption, a validity update or
  an option page must not reconstruct a figure while the legitimate chart inputs stand.
  *Evidence:* the same probe counts exactly one completed render per chart on Apply and
  zero for any non-chart state change, and the export capture identity is unchanged
  across a draft edit.

**`DIA-2` - dependencies are declared, never inferred.**

- [ ] **Each control publishes the request slots its option context reads
  (`context_slots`), and its edits invalidate exactly the controls whose declaration
  includes a slot it writes.** Both directions are read off the backend declaration: a
  dependency it does not name cannot exist, and a guessed one cannot go stale.
  *Evidence:* the `context` block of one managed query response lists a `context_slots`
  array per control; a one-control edit's options-only read names only the controls
  whose declared slots that edit moved.
- [ ] **The declaration is derived from the executed option read - not authored in the
  package, the template or the client.** A hand-written slot list, or a frontend switch
  that maps an edit to affected controls, is the second account `DIA-2` exists to
  prevent. *Evidence:* the published slots match the slots the control's own read
  executes, and no module maps an edit to a dependent set.

**`DIA-3` - Apply follows established validity.**

- [ ] **Apply is blocked only by an invalid or not-yet-established *affected* selection,
  never by a pending request.** A background read is not an invalid value. *Evidence:*
  an edit that provably moves no vocabulary leaves Apply enabled with nothing in flight;
  an affected value that is unknown or reported invalid still blocks; a pending read for
  an unaffected control leaves Apply enabled.
- [ ] **There is one commit path on every surface that renders filtered charts.** A
  surface that commits on a timer, a blur or an edit violates `DIA-1` whether or not the
  managed host complies. *Evidence:* edits before Apply issue no chart read and produce
  no plot render, Discard returns to the applied selection with no request, and Apply
  commits exactly once.

**`DIA-4` - an options-only read stays an options read.**

- [ ] **An options-only read does no chart work and no full-relation coverage work.**
  The option page is what a control needs to draw; a chart result, or a
  `count(distinct ...)` over the whole relation, is not. *Evidence:* the request is
  `chart_ids: []`, the response carries `charts: []` and one page per requested control,
  and the recorded statement log for that read contains no chart statement and no
  coverage aggregate.
- [ ] **Coverage reads `uncomputed`, and no reader renders it as zero.**
  `observed_date_count: 0` under an uncomputed read is a default, not a measurement; a
  chart read keeps the exact counters. *Evidence:* the options-only response's coverage
  block is `{"coverage":"uncomputed", ...}` and the chart card draws no coverage line for
  it, while a chart read reports `observed_only` with the exact `observed_date_count`.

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
| `view` | Read-only access to dashboard, package query and its data |
| `edit` | Can upload managed batches and trigger processing |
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
applies the requested permission and updates the stored row - it is not a no-op, and the
response echoes the requested permission because that is what the boundary admitted.

**Revoke access:** `DELETE /api/v1/dashboards/{dashboard_id}/access/{user_id}`

See [Dashboards API](../02-dashboards/dashboards-api.md#dashboard-access-management) for
API details and [Access Schema](../09-database/schema-access.md) for the table
structure.

## Ongoing Operations

**Re-uploading or resetting data:**

Use the dashboard's **Upload data** action for another managed batch, or **Reset data**
to clear published data without deleting the template-owned dashboard configuration.
An append always adds or merges as the template's `append_policy` describes; under
the admitted `date_only` policy a shared represented date shows the
possible-duplication warning before publication.

**Changing the template structure:**

Charts, filters, layout, processing configuration and the package binding belong to the
trusted template and are not editable through generic dashboard endpoints. Generic
graph, layout, filter, processing-config and filter-values routes are retired. To
change template semantics, update and release the template package and apply the new
release through the package apply contract; existing-instance apply preserves metadata
and access and reconciles the template-owned resources. See the
[template package ADR](../90-adr/adr-009-dashboard-template-package.md).

**Editing dashboard metadata:**

Use **Edit** in Dashboard Management, or
`PUT /api/v1/dashboards/{dashboard_id}` with `name` and/or `description` only.

**Re-granting access:**

Access permissions are persistent. Users retain their permission level until revoked.
You can change a user's permission level by granting a new level (the system upserts
the record).

## Plan the overlap grain

Start with full replacement. Ask the template owner whether the template also needs
APPEND. If it does, the template declares its overlap policy in the package manifest;
registry admission requires a declared policy, and this release admits `date_only`
only (`full_key` is reserved and refused at manifest validation). Theiss and Demo
declare `date_only`. [Decision register](../00-overview/decision-register.md#ingestion-and-publication)

- [ ] **Check policy and fields.** Inspect a real input sample and the planned charts.
  Date mode compares the canonical date: stored bounds first, then exact represented
  dates inside an intersecting range. Full-key mode is reserved; when admitted it must
  classify the agreed input fields and include every non-measure field, including the
  period, in the key.
- [ ] **Storage and warning.** Date mode needs no per-row key registry. A shared
  represented date warns that the upload may double-count data and lets the operator
  cancel or append anyway. A reserved full-key policy would add roughly 50 MB of
  payload per million distinct keys before PostgreSQL overhead.
- [ ] **Merge arithmetic.** Document the stored components each calculation needs to
  combine contributions correctly. Reuse the existing managed components where
  sufficient. Review any additional storage separately.
  [ADR-007 proposal](../90-adr/adr-007-mergeable-generic-aggregate-states.md)

The currently registered Theiss package uses the date-only policy (bounds then exact
represented dates). Its operational behavior is documented in
[Processing API](../03-processing/processing-api.md#the-append-overlap-contract-product-wide-standard).

### Plan the processing path

The processing rules are stated once in
[Backend Architecture → Single-pass transformation and derived completeness](../06-backend/architecture.md#single-pass-transformation-and-derived-completeness-perf-r1-perf-r2)
and ruled in [the decision register](../00-overview/decision-register.md#performance-and-single-pass-processing).
They are **mandatory acceptance criteria** for a new dashboard, template or package. A
definition that cannot answer every item below is not ready, and being a first upload, a
small dashboard or "not Theiss" creates no exemption.

- [ ] **One transformation, named.** You can name the single canonical transformation
  step for one uploaded member (row filters, casts, renames, computed fields) and say
  where its result lives - a materialised frame, or the bounded runs of the chunked
  variant. If two charts each execute that step, the template fails: a lazy plan
  collected once per chart is still one execution per chart.
- [ ] **Every chart reduces the same result.** Each chart's grouping, comparison, share
  or pivot derives from that one result. Reductions may differ per chart; the input to
  them may not, and no chart re-applies a filter, cast, rename or computed field to the
  source.
- [ ] **The memory escape hatch is a decision.** You can state whether the whole-member
  frame fits the worker's memory ceiling. If it does not, the definition names the
  chunked bounded-memory variant with incremental reduction, and the measurement that
  chose it. "It happened to work" is not a decision.
- [ ] **Completeness comes from the reduction.** For every chart that reports
  completeness, the counts behind it (`observed_facts`, `applicable_facts`,
  `measured_facts`, `missing_dimension_facts`, the output limit) are produced by the
  same reduction that produced the values. A second population statement is acceptable
  only where you can prove exact equivalence, and no more than one bounded
  refusal-path query is added beyond that.
- [ ] **The semantics survive the derivation.** `observed_facts == applicable_facts`
  still means complete, a source-absent fact stays distinguishable from a fact the
  system could not place, and an `output_limit` chart still refuses truthfully.
- [ ] **No redundant work, and no resource excuse.** Removing a scan, query, validation
  or transformation step changes no value, and no step is kept because it is "cheap".
  A performance problem is not closed by raising a cap, timeout, CPU or memory
  allowance; a limit that is genuinely wrong is a separate, measured decision.

The milestone that audits every shipped template against these criteria, with the
measured baseline, is [the PERF track](../roadmap/r-05-dashboard-performance.md#perf-01).

## Authoring a Template Package

Template creation is an explicit, reviewed code workflow, not a runtime dashboard
operation:

1. Generate a scaffold with `python -m mkobi.dashboard_packages scaffold <key>`. It
   emits a validated manifest, processing, metrics, charts, filters and layout resources,
   a thin preprocessing stub, a fixed synthetic sample and an authoring checklist. It
   refuses to overwrite an existing destination and never generates routes, UI, queue or
   storage code.
2. Edit the definition and validate it with
   `python -m mkobi.dashboard_packages validate <key>`.
3. Register the reviewed package anchor in `src/mkobi/dashboard_packages/registry.py`.
   Registration is the admission gate for the trusted key, processor ownership and
   validation hook.
4. Release the template through the reviewed deployment path. The migration projects
   every registered release into immutable `dashboard_template_releases`; package apply
   verifies the installed release before writing.

The resource model and release obligations are documented in
[ADR-009](../90-adr/adr-009-dashboard-template-package.md). The package CLI is the
authoring entry point; there is no runtime endpoint that creates a blank dashboard or
edits template structure.

### Common invariants and fixture evidence for every template

A new or changed template is accepted only when it satisfies the common
invariants for **every registered template**, not only the Theiss fixture, and
carries fixture evidence produced without assuming historical scratch scripts
(`SERVICE_FLOW_OK`, `STATEMENT_SHAPES_OK`) are available:

- **Registry-wide Template Compliance.** Register the package under
  `TRUSTED_PACKAGES` and run `.\Makefile.ps1 template-compliance` (and
  `uv run --no-sync pytest -q --no-cov tests/test_api_layering.py tests/test_architecture_hygiene.py`
  on the host). Template Compliance parameterizes admission, resources,
  capabilities, processor controls, first-write binding, the forbidden-package
  transitive guard and the canonical preparation witness over `REGISTERED_KEYS`,
  so the new template must declare a row from its own `processing.json` whose
  preprocessor yields exactly the declared canonical fields plus derived fields,
  run the canonical transformation once per member, bind each chart's
  dimension/measure into that frame, and publish one stored-graph template per
  distinct `stored_graph_key`. Do not invent Theiss-only semantics for a
  different template; build the fixture from the template's own declaration or
  its declared sample.
- **Common invariants.** The template must keep the direct backend layer rules
  (`route-imports-db`, `service-imports-api-or-fastapi`,
  `repository-imports-services-or-api`), the shared package leaf boundary, the
  DIA draft/Apply isolation checklist above, the single-pass/derived
  completeness plan above, and parity/resource bounds. Adding a template may
  not introduce an unlisted unimported module, zero-reference top-level symbol
  or unused Python dependency; any reviewed baseline exception must carry
  owner, rationale and re-entry in `tests/fixtures/static_quality_exceptions.json`
  and pass independent review (the baseline only shrinks otherwise).
- **Fixture evidence.** Provide deterministic fixture rows/sample data in the
  template package and tests that prove the canonical schema, derived coverage,
  single transformation per member, chart reduction coverage, options/Apply
  behavior and APPEND/overlap behavior for that template. Existing
  single-pass/EXPLAIN/options/coverage/DIA tests remain the base; the new
  template is not covered by citing only Theiss results.
- **Frontend/package static quality.** Keep the pinned `knip` and `jscpd`
  baselines in the manifest unchanged unless the change is explicitly reviewed;
  new clone pairs are signals requiring human/agent semantic review, not
  automatic acceptance, and generated API/test fixture paths remain ignored.

### Processing settings reference

A template's processing definition carries its `settings` object; the shared
validator applies `ProcessingSettingsModel` with `extra="forbid"`, so an unknown
key is refused by name rather than silently dropped. The worker reads these keys
inside `processing.json`; there is no `PUT /api/v1/processing-configs/...` route.

**Key settings:**

| Setting | Type | Default | Description |
| ------- | ---- | ------- | ----------- |
| `separator` | `string` | `","` | CSV delimiter |
| `encoding` | `string` | `"utf-8"` | Character encoding |
| `column_types` | `object` | — | Column type casts (for example `{"revenue": "float"}`) |
| `required_columns` | `string[]` | — | Columns that must exist before preparation |
| `decimal_separator` | `string` | — | Decimal separator (for example `","`) |
| `date_format` | `string` | — | Input date format string |
| `renames` | `object` | — | Column rename map |
| `computed_fields` | `object[]` | — | Computed columns, each with `name` and `expr` |
| `metric_agg` | `string` | `sum` | Default aggregation function for chart measures |
| `filters` | `object[]` | — | Row-level filters (`column`, `operator`, `value`) |
| `groupby` | `string[]` | — | GROUP BY columns for pre-aggregation |
| `aggregations` | `object[]` | — | Per-column aggregation configuration |
| `sort_by` | `string[]` | — | Sort keys applied after aggregation |
| `descending` | `boolean` | `false` | Sort direction paired with `sort_by` |
| `limit` | `integer` | — | Frame-level output limit applied after aggregation |
| `yoy_config` | `object` | — | Year-over-year comparison using its own time columns |
| `share_config` | `object` | — | Share calculation configuration |
| `custom_metrics` | `object[]` | — | Formula metrics evaluated on the aggregated frame |
| `metrics` | `object[]` | — | Declared metric projections |
| `loader` | `string` | — | Accepted compatibility field with no worker behaviour |
| `date_column` | `string` | — | Accepted compatibility field with no worker behaviour; declare YoY sources in `yoy_config.year_column` / `yoy_config.month_column` |
| `timezone` | `string` | — | Accepted compatibility field with no worker behaviour |

**Compatibility keys.** `loader`, `date_column` and `timezone` are accepted so
stored payloads remain valid, but the worker reads none of them and they change no
parse, date operation or aggregation. Year-over-year comparison is configured by
`yoy_config`, which names its own `year_column` and optional `month_column`.

Simple settings example:

```json
{
  "settings": {
    "encoding": "utf-8",
    "separator": ","
  }
}
```

Medium settings example with date parsing and a year-over-year configuration:

```json
{
  "settings": {
    "date_format": "%Y-%m-%d",
    "encoding": "utf-8",
    "separator": ",",
    "yoy_config": {
      "year_column": "sale_date",
      "value_column": "revenue_sum",
      "month_column": "month"
    }
  }
}
```

Complex settings example with a semicolon separator, explicit casts, renames and a
computed field:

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

`metric_agg` is a top-level member of the processing-configuration boundary rather
than a key nested under `settings`, and it accepts the enumerated
`AggregationFunctionEnum` values. `date_format` drives date parsing; year-over-year
reads `yoy_config.year_column` (and optional `month_column`), while the top-level
`date_column` and `timezone` keys change nothing.

## Troubleshooting

**Create is refused:**

- Confirm a trusted template is selected; the picker must show a selection and not
  `No templates available` or `Templates are unavailable`.
- Confirm the name is unique (3–100 characters); a duplicate name is `409`.
- Confirm you have Admin permission and an active session; a definite `422` shows the
  bounded server detail (for example an unknown, retired or out-of-environment
  template), so correct the input or choose another template.
- If the catalog could not load, choose **Retry**; an unavailable catalog is never
  reported as an empty one.

**Upload rejected:**

- Verify the file extension is `.csv` or `.csv.gz`.
- Check that the file content matches allowed MIME types (server-side detection).
- Ensure the file size is within the managed batch admission envelope; raising only a
  legacy upload setting does not enable a full import.
- Confirm you have `edit` or `admin` permission on the dashboard.
- For full imports, check the [import capacity](docker-capacity.md) envelope.

**Processing stuck in `processing` state:**

- Read the managed batch and member status through the ingestion-batch status endpoint.
- Verify the CSV structure matches the template's declared input.
- Ensure all required columns are present in the data.
- Check for malformed data rows that might cause parsing failures.
- A periodic cleanup task marks stale non-terminal rows as failed.

**No data after upload:**

- Check the batch completed and that its members completed.
- Check the template's declared dimensions and metrics against the actual CSV columns.
- Review the template declaration (separator, encoding, column types, date format) for
  mismatches.

**Filter not working:**

- Verify the filter is declared by the template and published in the managed query's
  effective filters.
- Check that the filter's declared field matches a dimension in the data.
- For data-sourced options, re-upload or wait for publication to populate the
  vocabulary.
- Check the panel for a warning alert - a declared type with no evaluable control sends
  no value, and the request may be refused with a `422`.

**Chart shows a gap instead of a value:**

- The measure column resolved for that series is not among the served metric names.
- Compare the chart's configured metrics with the response's top-level `metrics`; the
  served names are post-alias, the configured ones are pre-alias.
- A re-upload under a different metric aggregation changes the alias.

**Access grant not working:**

- Confirm you have the Admin role or own the dashboard.
- Verify the target user exists in the system.
- Check that `dashboard_id` in the request body matches the URL parameter.

## DB/API Reference

| Table | Purpose | Key Columns | Docs |
| ----- | ------- | ----------- | ---- |
| `dashboards` | Dashboard metadata and managed binding | `id`, `name`, `description`, `config`, `layout_id`, `template_release_id` | [schema-core.md](../09-database/schema-core.md) |
| `dashboard_template_releases` | Immutable trusted template releases | `id`, `package_key`, `version`, `release_digest`, `definition` | [schema-core.md](../09-database/schema-core.md) |
| `graphs` | Template-owned graph definitions | `id`, `dashboard_id`, `name`, `type`, `dimensions`, `metrics`, `config` | [schema-core.md](../09-database/schema-core.md) |
| `filters` | Template-owned filter definitions | `id`, `name`, `type`, `config` | [schema-core.md](../09-database/schema-core.md) |
| `dashboard_filters` | Dashboard-filter bindings | `dashboard_id`, `filter_id` | [schema-access.md](../09-database/schema-access.md) |
| `dashboard_filter_values` | Published filter vocabulary | `dashboard_id`, `filter_name`, `filter_value` | [schema-processing.md](../09-database/schema-processing.md) |
| `processing_configs` | Template-owned processing settings | `dashboard_id`, `settings` (JSONB) | [schema-processing.md](../09-database/schema-processing.md) |
| `ingestion_batches` | Managed import lifecycle | `id`, `dashboard_id`, `status`, `members` | [schema-processing.md](../09-database/schema-processing.md) |
| `processing_logs` | Retained legacy task history | `id`, `dashboard_id`, `status`, `message`, `started_at`, `finished_at` | [schema-processing.md](../09-database/schema-processing.md) |
| `aggregated_data` | Published chart data points | `dashboard_id`, `graph_id`, `dims` (JSONB), `metrics` (JSONB) | [schema-processing.md](../09-database/schema-processing.md) |
| `dashboard_access` | User permissions | `user_id`, `dashboard_id`, `permission` | [schema-access.md](../09-database/schema-access.md) |

**Effective dashboard API routes:**

| Method | Path | Purpose |
| ------ | ---- | ------- |
| `GET` | `/api/v1/dashboards/` | Admin dashboard list |
| `GET` | `/api/v1/dashboards/my` | Personal dashboard list |
| `GET` | `/api/v1/dashboards/{dashboard_id}` | Dashboard detail and managed binding |
| `PUT` | `/api/v1/dashboards/{dashboard_id}` | Metadata-only update (`name`, `description`) |
| `DELETE` | `/api/v1/dashboards/{dashboard_id}` | Delete dashboard |
| `GET` | `/api/v1/dashboards/packages` | Eligible template catalog |
| `POST` | `/api/v1/dashboards/packages/{package_key}/preview` | Preview apply (read-only) |
| `POST` | `/api/v1/dashboards/packages/{package_key}/apply` | Create or apply template |
| `POST` | `/api/v1/dashboards/{dashboard_id}/package-query` | Managed chart and option query |
| `POST` | `/api/v1/dashboards/{dashboard_id}/ingestion-batches` | Start managed batch |
| `GET` | `/api/v1/dashboards/{dashboard_id}/ingestion-batches/capabilities` | Batch policy |
| `GET` | `/api/v1/dashboards/{dashboard_id}/ingestion-batches/{batch_id}` | Batch status |
| `PUT` | `/api/v1/dashboards/{dashboard_id}/ingestion-batches/{batch_id}/members/{member_id}` | Upload member |
| `POST` | `/api/v1/dashboards/{dashboard_id}/ingestion-batches/{batch_id}/finalize` | Finalize member |
| `POST` | `/api/v1/dashboards/{dashboard_id}/ingestion-batches/{batch_id}/load` | Confirm and load |
| `POST` | `/api/v1/dashboards/{dashboard_id}/ingestion-batches/{batch_id}/cancel` | Cancel batch |
| `DELETE` | `/api/v1/dashboards/{dashboard_id}/data` | Reset data |
| `POST` | `/api/v1/dashboards/{dashboard_id}/access` | Grant access |
| `GET` | `/api/v1/dashboards/{dashboard_id}/access` | List access |
| `DELETE` | `/api/v1/dashboards/{dashboard_id}/access/{user_id}` | Revoke access |

## Cross-Links

- [Dashboards API](../02-dashboards/dashboards-api.md) - dashboard metadata, package
  catalog/apply, package query, ingestion batches and access management
- [Managed Dashboard Query API](../02-dashboards/dashboards-managed-query-api.md) -
  managed query, interaction and options-only computation contract
- [Processing API](../03-processing/processing-api.md) - managed ingestion, processing
  modes and overlap warning
- [ADR-009](../90-adr/adr-009-dashboard-template-package.md) - template package,
  release and enforcement architecture
- [Core Schema](../09-database/schema-core.md) - table definitions for users,
  dashboards, template releases, layouts, graphs and filters
- [Processing Schema](../09-database/schema-processing.md) - table definitions for
  aggregated data, processing configs, ingestion batches and processing logs
- [Access Schema](../09-database/schema-access.md) - table definitions for
  dashboard_access and dashboard_filters
- [Database Enums](../09-database/enums.md#4-filtertype) - `FilterType` and the retired
  `range` label
- [Data Flow](../00-overview/data-flow.md) - end-to-end managed upload-to-display
  pipeline
- [UI Pages](../07-frontend/pages.md#4-dashboard-view-page-dashboardid) - the
  dashboard's render states
- [Extend Graphs](./extend-graphs.md) - how to add new graph types
- [Extend Filters](./extend-filters.md) - how to add new filter types
