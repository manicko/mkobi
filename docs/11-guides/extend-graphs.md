---
id: extend-graphs
domain: guides
tags:
  - guide
  - graphs
  - extensibility
  - charts
  - howto
related:
  - dashboards-api
  - dashboards-managed-query-api
  - processing-api
  - schema-core
  - data-flow
  - extend-filters
  - create-dashboard
---

## Purpose

This guide walks developers through extending chart/graph capabilities in the
mkobi BI Dashboard System. It covers the current extension workflow — from the
trusted package chart-kind vocabulary to the managed renderer — and states which
`config` keys are actually **consumed** and which are **reserved**. It assumes
you have read the [Dashboards API](../02-dashboards/dashboards-api.md),
[Managed Dashboard Query API](../02-dashboards/dashboards-managed-query-api.md)
and [SPEC.md](../SPEC.md) overview.

**The Generic graph endpoints are retired.** There is no `/api/v1/graphs/*`, no
dashboard-scoped `/graphs` route, no graph-editing UI and no public graph
configuration writer. Trusted template packages declare their charts, and
package apply provisions the stored graphs, layout and filters. See
[Create Dashboard](./create-dashboard.md) for the package path. For filter
extension, see the companion guide: [Extend Filters](./extend-filters.md).

## Prerequisites

- Familiarity with the codebase structure (FastAPI backend, React + TypeScript
  frontend, Polars processing) and the Clean Architecture/FSD layers
- Familiarity with the trusted package model and managed query contract:
  [Managed Dashboard Query API](../02-dashboards/dashboards-managed-query-api.md)
  and [Create Dashboard](./create-dashboard.md)
- The [Core Schema](../09-database/schema-core.md) reference for the retained
  `graphs` table and its enum vocabulary

## Current chart vocabulary

Two vocabularies exist and serve different layers:

- **`PackageChartKind`** (`src/mkobi/models/enums.py`) is the declarative
  package vocabulary: `stacked_bar`, `share_bar`, `grouped_bar`, `bar_line`,
  `scatter`. It drives package validation and the managed query/renderer path.
- **`GraphType`** remains the retained stored-graph schema vocabulary
  (`bar`, `line`, `pie`, `table`, `scatter`) on the `graphs` table and typed
  read models. It is not a public graph-creation API vocabulary any more.

| Package chart kind | Managed presentation path |
| --- | --- |
| `stacked_bar` | `ManagedChartRenderer` over the compiled managed figure |
| `share_bar` | `ManagedChartRenderer` over the compiled managed figure |
| `grouped_bar` | `ManagedChartRenderer` over the compiled managed figure |
| `bar_line` | `ManagedChartRenderer` over the compiled managed figure |
| `scatter` | `ManagedChartRenderer` over the compiled managed figure |

The frontend compile path lives in
`frontend/src/features/dashboards/ui/charts/`:
`managedChartV2Figure.ts` builds the typed figure/traces,
`managedChartFigureType.ts` selects screen versus PDF typography,
`managedChartConversion.ts` provides V2 presentation conversion and drawability,
`managedChartExportRenderer.ts` handles offscreen PNG export, and
`ManagedChartRenderer.tsx` renders the compiled Plotly figure through
`PlotlyChart.tsx`.

## No graph-editing UI or HTTP route exists

**Every graph reference in `frontend/src/` is a read.** There is no create,
update or delete call against any graph path. The admin panel has no graph
editor and no graph-type selector; package apply is the only product write path
that provisions stored graphs. The shared graph service and write models remain
route-less guarded internals for package apply, workers and shared query
infrastructure; they are not reachable through HTTP.

As a consequence, the stored graph `config` vocabulary below is a **server-side
contract with no user-editable form**. Reserved keys still have no producer as
well as no consumer.

## The config vocabulary

`GraphConfigDict` (`src/mkobi/models/types.py`) declares a closed set of fifteen
keys. The refusal set is computed from that TypedDict's own annotations, so it
cannot drift from the declared vocabulary. The retained `GraphCreate` /
`GraphUpdate` write models and package apply validation refuse an undeclared key
**by name**; there is no HTTP route on which a caller can submit one.

### Consumed keys

| Key | Read by | Effect |
| --- | ------- | ------ |
| `x` | Shared presentation/query path | Axis column when it resolves against the served data |
| `color` | Shared presentation/query path | Grouping column when it resolves against the served data |
| `metrics` | Shared presentation/query path | Measure selection; resolved measure keys become chart series |
| `orientation` | Shared presentation path | Bar orientation, `"v"` (default) or `"h"` |
| `barmode` | Shared presentation path | Bar grouping mode; defaults to `group` |
| `y` | Shared presentation path | Retained single-measure fallback |
| `layout` | Shared presentation/query path | Stored presentation layout; nested `layout` is authoritative over legacy `title` / `showlegend` twins |

The managed package path additionally conveys chart kind, period policy,
dimension list, measure ids, segment field, denominator, label mode and
scatter capability through the package resource models. The managed query
returns typed `ChartResult` objects whose fields, coverage and annotations are
owned by [Managed Dashboard Query API](../02-dashboards/dashboards-managed-query-api.md#33-calculate-managed-dashboard-charts-and-contextual-options).

### Reserved keys

Six keys are **RESERVED**: validated by the retained write models, stored and
returned on read, and read by **nothing** in `src/` or `frontend/src/`:

| Key | Why it is kept |
| --- | -------------- |
| `yoy` | Year-over-year comparison. No consumer |
| `secondary_y` | Secondary measure axis. No consumer |
| `xaxis` | Axis config at the config level. **Deliberately unwired** |
| `yaxis` | Axis config at the config level. **Deliberately unwired** |
| `sort_x` | X-axis sorting. No consumer |
| `sort_color` | Colour-value sorting. No consumer |

They are deliberately neither deleted nor silently ignored. A **declared** key
means the boundary accepts it, not that anything reads it. `xaxis` / `yaxis`
are reserved **and deliberately not wired**, because managed presentation reads
axis configuration from its compiled figure/presentation contract only. The
legacy unmanaged `ChartRenderer` that once consumed the route-level aggregate
payload was deleted with the Generic dashboard surface.

## Extending graph types

### Step 1: Extend the relevant enum vocabulary

For a new **managed package chart capability**, add a member to
`PackageChartKind` in `src/mkobi/models/enums.py`:

```python
class PackageChartKind(StrEnum):
    STACKED_BAR = "stacked_bar"
    SHARE_BAR = "share_bar"
    GROUPED_BAR = "grouped_bar"
    BAR_LINE = "bar_line"
    SCATTER = "scatter"
    # HEATMAP = "heatmap"  # <-- new capability
```

Update package validation in `src/mkobi/dashboard_packages/models.py` (and any
query/presentation branch that must understand the new kind). `PackageChartKind`
is declared independently of runtime `GraphType` support.

If the stored graph schema itself needs a new `GraphType` member, update
`GraphType` in `src/mkobi/models/enums.py` and add the PostgreSQL `graph_type`
enum migration:

```python
def upgrade() -> None:
    op.execute("ALTER TYPE graph_type ADD VALUE 'heatmap'")
```

The stored type is provisioned by package apply; no public create/update graph
route exists to submit it.

### Step 2: Validate the package definition

Extend the trusted package resource validation so a chart declaring the new kind
is accepted only with the fields it requires. `ResourceModel` uses
`extra="forbid"` and strict validation, so a malformed or incomplete chart
definition fails at manifest/package validation before apply.

### Step 3: Add the frontend enum mirror

Update `frontend/src/shared/types/enums.ts` when the client must branch on the
new vocabulary value:

```typescript
export const PackageChartKind = {
  STACKED_BAR: 'stacked_bar',
  SHARE_BAR: 'share_bar',
  GROUPED_BAR: 'grouped_bar',
  BAR_LINE: 'bar_line',
  SCATTER: 'scatter',
  // HEATMAP: 'heatmap',
} as const
```

Ensure the string matches the backend exactly. The enum-synchronisation suite
asserts the mirrored families exactly.

### Step 4: Wire the managed renderer/figure builder

Add the new presentation branch in the managed chart pipeline under
`frontend/src/features/dashboards/ui/charts/`:

- extend the figure/trace construction in `managedChartV2Figure.ts` or the
  appropriate managed conversion helper;
- ensure `managedChartConversion.ts` and `managedChartFigureType.ts` select
  compatible geometry/typography;
- keep the screen figure and the per-chart PNG/PDF export on the same compiled
  figure so the drawn artifact and exported artifact cannot disagree;
- read values from the typed `ChartResult` returned by package-query, never from
  a guessed raw column name or client-derived count.

`ManagedChartRenderer.tsx` renders the compiled figure through `PlotlyChart.tsx`.
There is no legacy `ChartRenderer.tsx`, `LineChart.tsx`, `TableChart.tsx`,
`chartStates.ts` or `chartConversion.ts` path as those modules were deleted.

### Step 5: Keep the data pipeline contract

The shared `AggregationService` produces the single transformed member result
and per-graph reductions. The single-pass rules bind a new chart kind in the one
place it touches the pipeline: it may add a **reduction or conversion** over the
member's one transformed result, but must not re-run that member's
transformation and must not add a second population statement to report
completeness. Completeness counts, when displayed, derive from the reduction
that produced the rows. See
[Backend Architecture → Single-pass transformation and derived completeness](../06-backend/architecture.md#single-pass-transformation-and-derived-completeness-perf-r1-perf-r2).
The managed read contract, refusal states and coverage rules are owned by
[Managed Dashboard Query API](../02-dashboards/dashboards-managed-query-api.md).

### Step 6: There is no admin form to update

**No graph-editing UI exists anywhere in the product.** A new kind becomes
available only through a trusted package definition applied by package apply
(and its seeded/test definitions). The frontend enum mirror from Step 3 is what
any future UI would reference.

## Data Pipeline Implications

The aggregation pipeline produces per-graph reductions over the member's single
transformed result. The GROUP BY grain comes from the template definition's
dimensions and the applied controls; it is no longer a generic dashboard filter
configuration edited over HTTP. Nothing about a new chart kind requires
re-running the transformation per chart.

**Summary:** The package definition's chart kind and the managed query's typed
`ChartResult` are the single source of truth for a chart. The managed
presentation layer compiles the figure from that typed result; a new chart kind
adds a package-kind branch and a managed figure/renderer path. You rarely need
to modify the aggregation itself.

## Appendix

### Example 1: Adding a Scatter Chart Kind (Simple)

1. Add the `SCATTER` capability if not already present to `PackageChartKind`
   and the (optional) stored `GraphType` enum plus migration if the graph schema
   requires it.
2. Add/confirm package model validation for the chart fields the kind requires
   (`dimensions`, `measure_ids`, `period`, `orientation`, `scatter` capability).
3. Mirror the enum in `frontend/src/shared/types/enums.ts` if the client
   branches on it.
4. Build the scatter figure path in `managedChartV2Figure.ts` using the typed
   chart result's points/annotations; `ManagedChartRenderer` renders it.
5. No backend aggregate-record construction change is needed unless the typed
   result shape itself changes.

### Example 2: Adding a Heatmap Chart Kind (Medium Complexity)

A heatmap needs a cross-tabulated shape with two dimension axes. Declare the
`HEATMAP` package kind and its required validation fields, mirror the enum, and
add a managed figure builder that pivots the typed chart result into a matrix
using its declared axes. If the shared query cannot express the shape from a
single reduction, extend the shared query/reduction layer deliberately while
preserving the single-pass transformation rule; do not add a second population
pass.

## Cross-Links

- [Dashboards API](../02-dashboards/dashboards-api.md) — dashboard metadata, access, package catalog/apply and managed-only reads
- [Managed Dashboard Query API](../02-dashboards/dashboards-managed-query-api.md) — `ChartResult`, coverage and generation contract consumed by the managed renderer
- [Processing API](../03-processing/processing-api.md) — managed ingestion batches, processing modes and reset
- [Core Schema](../09-database/schema-core.md) — retained `graphs` table, enum types and JSONB columns
- [Processing Schema](../09-database/schema-processing.md) — retained `aggregated_data`, `processing_configs` and `processing_logs`
- [Data Flow](../00-overview/data-flow.md) — end-to-end managed ingestion-to-display pipeline
- [UI Pages](../07-frontend/pages.md) — Managed Dashboard View and its presentation states
- [Extend Filters](./extend-filters.md) — how to add new filter types (companion guide)
- [Create Dashboard](./create-dashboard.md) — trusted template package authoring path
