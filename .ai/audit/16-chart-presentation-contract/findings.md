---
phase: "16"
phase_name: "chart-presentation-contract"
id_prefix: "CHT"
mode: "problems-only"
report_status: "draft"
severity_taxonomy: ".kilo/commands/audit/phases/16-chart-presentation-contract.md#severity-taxonomy"
code_ref: "d7ff8516"
---

# Audit Findings — CHART-PRESENTATION-CONTRACT

## Summary

Ten findings: one critical, two high, six medium and one low. The most serious is that a chart configured as a
scatter is drawn as a bar, so the picture is a different kind of chart and nothing on screen says so. The rest
cluster around figures that silently draw only part of what was configured — one of several declared measures, a
horizontal orientation that turns vertical once colours split the series, declared filter choices and defaults that
never reach the query, and a table that omits the columns and title it was told to show.

The declared-field inventory, the per-type derivation record and the filter-binding record are in the appendices.
Identifiers resume at `CHT-009`: `CHT-001` … `CHT-008` are held by the prior remediation record (referenced in
`tests/test_aggregated_read_path.py` and the adjudicated `D-16-*` rulings) and are not re-used.

**Severity distribution:** CRITICAL 1 · HIGH 2 · MEDIUM 6 · LOW 1.

## Scope

**Examined:** the flat presentation contract served by `GET /api/v1/data/aggregated` — the `GraphDataResponse`
declaration and its two construction sites in `api/routes/data.py`, the `GraphConfigDict` / `ChartLayoutConfig` /
`AxisConfig` declared vocabularies, the client's `ChartRenderer` / `chartConversion` / `chartStates` / `TableChart`
consumption, the legacy dashboard filter panel (`DashboardFilters` / `UnmanagedDashboardView`) and its request
binding through `useAggregatedData` into `AggregatedFiltersRequest` and the JSONB `dims` predicate, and the
aggregation-time dimension retention (`aggregation_service` / `data_worker._store_aggregates`) that the read-side
filter depends on. The per-type behaviour of bar, line, pie, table and scatter was derived from the branches.
**Tools:** `grep`, `read` (static source inspection only). No command, service, test suite or Docker stack was run —
shell execution was denied in this session, so every finding is a static proof or a stated reproduction path, not
an observed result.
**Not verified:** runtime rendering (no service started), actual HTTP creation of a scatter graph, browser-visible
layout, and the managed `/dashboards/{id}/package-query` presentation path (a separately declared contract,
examined only at its boundary). The managed path's filter and figure derivation is another contract and was not
audited here.

<!-- FORBIDDEN
     - line numbers as locators; Effort / Owner / Target Date / Likelihood / CVSS / R# numbering
     - a field restating what the #### heading or index row carries: ID, Title, Severity, Status
     - a passing check dressed as a finding; "Fixed" or "Verified" as a report_status
     - renaming a shipped test so a finding goes away
     - a Fix that names no target symbol
-->

## Findings

| ID | Severity | Anchor | Title |
|---|---|---|---|
| CHT-009 | CRITICAL | `frontend/src/features/dashboards/ui/charts/ChartRenderer.tsx::traceTypeFor` | A graph declared `scatter` is drawn as a bar chart |
| CHT-010 | HIGH | `frontend/src/features/dashboards/ui/charts/ChartRenderer.tsx::convertToPlotlyData` | Colour-grouped series drop the declared orientation (and line mode) |
| CHT-011 | HIGH | `frontend/src/features/dashboards/ui/charts/chartStates.ts::resolveMeasureColumn` | Only the first measure is drawn; on a multi-measure graph the drawn one is storage-ordered |
| CHT-012 | MEDIUM | `src/mkobi/models/types.py::GraphConfigDict` | `config.y` is declared and documented as the measure fallback but no code reads it |
| CHT-013 | MEDIUM | `frontend/src/features/dashboards/ui/UnmanagedDashboardView.tsx::UnmanagedDashboardView` | Static filter `options` are dropped before the control is built, so the filter applies nothing |
| CHT-014 | MEDIUM | `frontend/src/features/dashboards/ui/DashboardFilters.tsx::DashboardFilters` | A declared filter `default` never seeds the first request |
| CHT-015 | MEDIUM | `frontend/src/features/dashboards/ui/UnmanagedDashboardView.tsx::UnmanagedDashboardView` | Filter declaration and retained filter dimension are two stores with no synchroniser |
| CHT-016 | MEDIUM | `frontend/src/features/dashboards/ui/charts/ChartRenderer.tsx::ChartRenderer` | Table charts ignore the served column union and the stored layout |
| CHT-017 | MEDIUM | `src/mkobi/api/routes/data.py::_chart_layout` | Config-level `title` / `showlegend` are accepted, stored, served and never rendered |
| CHT-018 | LOW | `frontend/src/features/dashboards/ui/charts/chartConversion.ts::toLayoutAxis` | A declared layout axis `label` is accepted and served but never converted |

#### CHT-009 — [CRITICAL] A graph declared `scatter` is drawn as a bar chart

**Anchor:** `frontend/src/features/dashboards/ui/charts/ChartRenderer.tsx::traceTypeFor`
**Anchor:** `frontend/src/shared/types/enums.ts::GraphType`
**Anchor:** `src/mkobi/models/enums.py::GraphType`
**Anchor:** `alembic/versions/000000000001_add_scatter_graph_type.py::upgrade`
**Disambiguator:** `if (graphType === 'pie') return 'pie'`
**Checked:** static
**Why this band:** the phase bands CRITICAL as “a declared type rendering from a source other than the one declared for it”. `scatter` is a persisted, API-accepted type (enum member plus forward `ALTER TYPE` migration plus a shipped persistence test), and `traceTypeFor` has no `scatter` branch, so the value falls through to `'bar'`. Nothing on screen names the type. Not HIGH, because the whole chart type is wrong rather than one setting.
**Problem:** `GraphType.SCATTER` is declared in the backend enum, accepted by `GraphCreate`, persisted by the `graph_type` PostgreSQL enum (migration `000000000001`), served unchanged in `GraphDataResponse.type`, and present in the client's `GraphType` union. `traceTypeFor` maps only `pie` and `line`; every other type — including `scatter` — returns `'bar'`, and `makeTrace` builds bar traces. The legacy unmanaged dashboard therefore draws bars for a graph the configuration declares as points.
**Repro (not executed):** `POST /api/v1/graphs/` with `"type": "scatter"` on an unmanaged dashboard, upload data, open the dashboard. The response carries `"type": "scatter"`; the rendered figure is a vertical bar chart.
**Impact:** the only graph writer is an HTTP client, and the product's own guide documents creating a graph by API. A reader shown bars for a scatter cannot see the point distribution or correlation the configuration asked for, and no caption distinguishes the two.
**Root cause:** the `scatter` value was added for the managed G11 chart and its persistence path; the standalone `ChartRenderer` was never extended, and no test exercises a type outside bar/line/pie/table.
**Fix:** add a `scatter` branch to `ChartRenderer.traceTypeFor` with a marker-mode builder in `chartConversion.makeTrace`, or refuse `GraphType.SCATTER` in `GraphService._validate_graph_data` for the flat projection until that builder exists.
**Verify:** new test needed: test_scatter_graph_renders_a_scatter_trace
**Related:** CHT-011; `docs/09-database/enums.md` still lists four graph types.

**Evidence — source excerpts, `ChartRenderer.tsx` and `models/enums.py`** *(supports: “declared type falls through to bar”)*:
```text
function traceTypeFor(graphType: GraphDataWithConfig['type']): ChartTraceType {
  if (graphType === 'pie') return 'pie'
  if (graphType === 'line') return 'scatter'
  return 'bar'
}

class GraphType(StrEnum):
    BAR = "bar"
    LINE = "line"
    PIE = "pie"
    TABLE = "table"
    SCATTER = "scatter"
```
**Evidence — source excerpt, `000000000001_add_scatter_graph_type.py`** *(supports: “persisted, not merely declared”)*:
```text
def upgrade() -> None:
    op.execute("ALTER TYPE graph_type ADD VALUE IF NOT EXISTS 'scatter'")
```

#### CHT-010 — [HIGH] Colour-grouped series drop the declared orientation (and line mode)

**Anchor:** `frontend/src/features/dashboards/ui/charts/ChartRenderer.tsx::convertToPlotlyData`
**Disambiguator:** `makeTrace(traceType, series.x, series.y, { name })`
**Checked:** static
**Why this band:** HIGH — “a presentation setting converted and then overwritten before it is read”: `orientation` is defaulted and converted once, then passed to `makeTrace` only in the single-series branch, while the colour-group branch passes `{ name }` alone. A `bar` with `config.orientation: 'h'` and a `color` column is drawn with vertical bars. Not CRITICAL, because values, grouping and `barmode` remain true; only the declared orientation is discarded.
**Problem:** `convertToPlotlyData` computes `const orientation = config.orientation ?? 'v'` before branching. The no-colour branch forwards `orientation` (for bar) and `mode: 'lines'` (for line); the `if (colorCol)` branch builds every trace with `{ name }` only. A bar configured horizontal therefore renders vertical once a colour column splits the series, and a line configured as a line loses its forced `'lines'` mode (Plotly then chooses `lines`/`lines+markers` from the point count).
**Repro (not executed):** graph `config = {"x":"period","color":"region","barmode":"group","orientation":"h"}`, rows carrying `period`, `region`, a measure. The traces built are `{x, y, type:'bar', name}` with no `orientation`; the frame is a vertical grouped bar chart.
**Impact:** the reader is shown a chart in a different orientation than the configuration states, with no indication; for a time series split by colour the trace mode can also vary with the row count, changing how the same graph is drawn between datasets.
**Root cause:** per-type presentation options are assembled at the single-trace call site instead of being applied uniformly to every trace the same branch builds.
**Fix:** pass the same `orientation` / `mode` options bag to `makeTrace` in the `if (colorCol)` branch of `convertToPlotlyData`.
**Verify:** new test needed: test_grouped_bar_honours_horizontal_orientation
**Related:** CHT-009; blockers below.
**Remediation blocker:** `frontend/src/features/dashboards/ui/charts/ChartRenderer.test.tsx` test “renders a multi-trace grouped series when a color column is declared” asserts the grouped traces equal `{ x, y, type:'bar', name }` with no `orientation`; that expectation must be revised, not preserved.

**Evidence — source excerpt, `ChartRenderer.tsx`** *(supports: “options lost in the colour branch”)*:
```text
const orientation = config.orientation ?? 'v'
...
if (colorCol) {
  const groups = groupByColor(graph.data, colorCol, xCol, metricCol)
  return [...groups.entries()].map(([name, series]) =>
    makeTrace(traceType, series.x, series.y, { name }),
  )
}
const { xVals, yVals } = collectSeries(graph.data, xCol, metricCol)
return [
  makeTrace(traceType, xVals, yVals, {
    orientation: graph.type === 'bar' ? toOrientation(orientation) : undefined,
    mode: graph.type === 'line' ? 'lines' : undefined,
  }),
]
```

#### CHT-011 — [HIGH] Only the first measure is drawn; on a multi-measure graph the drawn one is storage-ordered

**Anchor:** `frontend/src/features/dashboards/ui/charts/chartStates.ts::resolveMeasureColumn`
**Anchor:** `frontend/src/features/dashboards/ui/charts/ChartRenderer.tsx::convertToPlotlyData`
**Anchor:** `src/mkobi/services/aggregation_service.py::AggregationService.aggregate_for_dashboard`
**Disambiguator:** `graph.config?.metrics?.[0]`
**Checked:** static
**Why this band:** HIGH — “a branch consuming only a leading part of what it was given, leaving part of what was asked for absent from an otherwise correct figure.” The served rows carry every declared measure (the aggregator aliases each), but the renderer resolves one column with `[0]`. The band is not CRITICAL because a single-measure graph still draws its only measure; the wrong-measure case needs a multi-measure graph.
**Problem:** `resolveMeasureColumn` reads `config.metrics?.[0]` and then `graph.metrics?.[0]`; `convertToPlotlyData` uses that one column for `y` / pie values. No other code reads `graph.metrics` or `config.metrics` in the chart feature, so members past the first never reach a trace. Because the docs define `config.metrics` as the **pre-alias** input while the served list is **post-alias**, `config.metrics[0]` normally does not resolve (`"revenue"` vs `"revenue_mean"`), so the fallback `graph.metrics[0]` decides — and the served order is the stored JSON key order (PostgreSQL canonicalises keys length-then-bytes), not the operator's declared order. The drawn measure can therefore be a different one than the operator listed first.
**Repro (not executed):** create a graph with top-level `metrics = ["revenue","profit"]` and `config.metrics = ["revenue","profit"]`, aggregate with `sum`. Served rows carry `revenue_sum` and `profit_sum`; the response's `metrics` carries both, but the frame draws exactly one trace whose `y` is whichever served key sorts first.
**Impact:** a reader of a two-measure graph sees one measure drawn as if it were the whole chart; if storage order differs from the declaration order, the drawn measure is not the configured first measure, and no axis title or legend states which measure is shown.
**Root cause:** the renderer's measure model is one column per graph while the write contract (`GraphBase.metrics` and `config.metrics`, both `list[str]`) and the aggregation path admit several; the pre/post-alias difference is bridged only by a first-key fallback.
**Fix:** build one trace per resolved served measure in `convertToPlotlyData` (or one trace per declared measure that resolves), or narrow `GraphBase.metrics` / `GraphConfigDict.metrics` to a single element so a multi-measure graph cannot be created for a one-measure renderer.
**Verify:** new test needed: test_multi_measure_graph_draws_each_declared_measure

**Evidence — source excerpts** *(supports: “[0] only; served rows carry all measures”)*:
```text
export function resolveMeasureColumn(graph: GraphDataWithConfig): string | undefined {
  return resolveColumnName(graph.config?.metrics?.[0], graph.metrics) ?? graph.metrics?.[0]
}
```
```text
metric_cols = [m for m in graph.metrics if m in df.columns]
agg_exprs = [AGG_FUNC_MAP[agg_enum](m).alias(f"{m}_{agg_name}") for m in metric_cols]
...
metrics = {k: v for k, v in row.items() if k not in groupby_cols and not k.startswith("_")}
```
**Evidence — shipped test asserting both measures are served** *(supports: “the data path keeps them; the frame discards them”)*:
```text
assert set(graph["metrics"]) == {"revenue", "profit"}
assert graph["metrics"] == list(graph["data"][0].keys())[1:]
```

#### CHT-012 — [MEDIUM] `config.y` is declared and documented as the measure fallback but no code reads it

**Anchor:** `src/mkobi/models/types.py::GraphConfigDict`
**Anchor:** `frontend/src/features/dashboards/ui/charts/ChartRenderer.tsx::convertToPlotlyData`
**Disambiguator:** `names the metric column`
**Checked:** static
**Why this band:** MEDIUM — “a declared measure or dimension the renderer discards while drawing from a broader selection.” `y` is accepted, stored and served, and the renderer falls back to the literal `'y'` or the first served metric, never to the configured value. Not HIGH, because top-level `metrics` remains the governing measure declaration and `y` is a secondary key.
**Problem:** `GraphConfigDict` declares `y` and its docstring says “`y` names the metric column the renderer's … fallback falls back to”. `docs/11-guides/extend-graphs.md` repeats that role while also saying it is “Not read directly”. No reader exists: `convertToPlotlyData` uses `resolveMeasureColumn(graph) ?? 'y'`, a literal string, and `resolveMeasureColumn` consults only `config.metrics[0]` and `graph.metrics[0]`. The only reader of the YAML/JSON key `y` is the OpenAPI schema generator.
**Repro (not executed):** create a graph with `config = {"y": "profit"}` and top-level `metrics = ["revenue"]`. The frame draws the `revenue` series; the configured `profit` column is never selected, and nothing on screen names the measure.
**Impact:** an API client that follows the declared vocabulary and sets `y` gets a chart of a different measure; the docstring's claim that the fallback honours `y` is false, so the mismatch is not even discoverable from the contract text.
**Root cause:** `y` is a legacy dashboard-chart key retained in the graph vocabulary; the renderer's fallback was implemented as a literal column name and the docstring was never reconciled with the code.
**Fix:** either make `y` the last fallback in `resolveMeasureColumn` / `convertToPlotlyData`, or remove `y` from `GraphConfigDict` (and correct the `GraphConfigDict` and `extend-graphs` text) so the boundary refuses it by name.
**Verify:** new test needed: test_configured_y_selects_the_measure_column
**Related:** CHT-011.

**Evidence — source excerpts** *(supports: “declared as a fallback; literal used instead”)*:
```text
metric_col = resolveMeasureColumn(graph) ?? 'y'
```
```text
    y: str | None
...
    ``y`` names the metric column
    the renderer's ``config.metrics?.[0] ?? 'y'`` fallback falls back to.
```

#### CHT-013 — [MEDIUM] Static filter `options` are dropped before the control is built, so the filter applies nothing

**Anchor:** `frontend/src/features/dashboards/ui/UnmanagedDashboardView.tsx::UnmanagedDashboardView`
**Anchor:** `frontend/src/features/dashboards/ui/DashboardFilters.tsx::FilterField`
**Disambiguator:** `multi: filterConfig.multi`
**Checked:** static
**Why this band:** MEDIUM — “a configured filter that reaches neither the request nor the frame.” Some static-option filters are documented as the default (`source: "dims"` → `config.options`); their control is empty, so no value can be sent. Not HIGH, because no value is misstated — the frame is simply the unfiltered figure.
**Problem:** the dashboard detail already carries each filter's `options` and `default`. `UnmanagedDashboardView` rebuilds `FilterDetail.config` with only `field`, `source` and `multi`, discarding `options` and `default`. `FilterField` then computes `options = config.source === 'data' ? dynamic : (config.options || [])`; for a non-`data` source `config.options` is now `undefined`, so the select/multiselect has no menu items and the request carries no value for that filter. The element shape is also divergent: the dashboard config declares `options: Array<{label,value}>`, while `FilterConfigDict` declares `options: list[str | int]`; the panel handles only the object shape.
**Repro (not executed):** dashboard `config.filters = [{"field":"year","type":"select","source":"dims","options":[{"label":"2024","value":"2024"}]}]`. Open the dashboard: the select has no options; the `GET /data/aggregated` request carries no `year` key.
**Impact:** a documented filter cannot be applied at all, and the reader sees a filter control that silently offers nothing while the figures answer the wider question.
**Root cause:** the `FilterDetail` adapter copies the three keys the control switch needs and drops the two that populate it; the control's option resolution has no path back to the stored config.
**Fix:** carry `options` and `default` into `FilterDetail.config` in `UnmanagedDashboardView` and align the element shape with `FilterConfig`; or have `FilterField` read the bound filter record. 
**Verify:** new test needed: test_static_option_filter_renders_its_options
**Related:** CHT-014, CHT-015.

**Evidence — source excerpts** *(supports: “options dropped, then read as empty”)*:
```text
dashboard.config.filters.map((filterConfig, index) => ({
  id: `filter-${index}-${filterConfig.field}`,
  name: filterConfig.field,
  type: filterConfig.type as FilterType,
  config: {
    field: filterConfig.field,
    source: filterConfig.source,
    multi: filterConfig.multi,
  },
}))
```
```text
const options = config.source === 'data'
  ? dynamicValues.map(v => ({ label: v, value: v }))
  : (config.options || [])
```

#### CHT-014 — [MEDIUM] A declared filter `default` never seeds the first request

**Anchor:** `frontend/src/features/dashboards/ui/DashboardFilters.tsx::DashboardFilters`
**Anchor:** `src/mkobi/services/data_service.py::DataService.validate_filter_values`
**Disambiguator:** `useState<`
**Checked:** static
**Why this band:** MEDIUM — “a configured filter that reaches neither the request nor the frame.” The declared default is stored and served but never applied to the first aggregate request. Not HIGH, because the reader can select the value manually and no figure misstates a number.
**Problem:** `default` is declared in `FilterConfigDict`, preserved by `DashboardFilterConfig(extra="allow")`, and served in `DashboardConfig.filters`, but nothing reads it on the legacy path. `DashboardFilters` initialises `localFilters` from the `values` prop (sessionStorage or `{}`), `UnmanagedDashboardView` seeds only from sessionStorage, and the server's `_declared_filter_types` reads only `field`/`type`. Only the managed package path reads a `default` (`managedDashboardState`).
**Repro (not executed):** dashboard filter `{"field":"year","type":"select","default":"2024"}` with no stored session filters. The first `GET /data/aggregated` carries no `year`; the first frame shows all years although the configuration names 2024 as the default.
**Impact:** the first figure is wider than the configuration describes; the reader must discover and re-apply a selection the product was told to start with.
**Root cause:** the default was added to the declarative vocabulary without a producer on the legacy read path; the panel's initial state has only one source (the persisted selection).
**Fix:** seed `DashboardFilters`' initial state and the first `useAggregatedData` call from `config.default` when no persisted value exists, or remove `default` from the accepted filter vocabulary.
**Verify:** new test needed: test_declared_filter_default_seeds_first_request
**Related:** CHT-013, CHT-015.

**Evidence — source excerpts** *(supports: “state from values only; no default reader”)*:
```text
const [localFilters, setLocalFilters] = useState<
  Record<string, string | string[] | number | number[]>
>(() => values || {})
```
```text
    default: str | int | list[str | int] | None
```

#### CHT-015 — [MEDIUM] Filter declaration and retained filter dimension are two stores with no synchroniser

**Anchor:** `frontend/src/features/dashboards/ui/UnmanagedDashboardView.tsx::UnmanagedDashboardView`
**Anchor:** `src/mkobi/workers/data_worker.py::_store_aggregates`
**Anchor:** `src/mkobi/db/repositories/aggregated_data_repo.py::AggregatedDataRepository._graph_filter_conditions`
**Disambiguator:** `dashboard?.config?.filters`
**Checked:** static
**Why this band:** MEDIUM — the configured selection reaches neither the query nor the frame in the bind-only case, and in the config-only case it reaches the request but the query cannot evaluate it. Not HIGH, because the shipped seeder keeps both stores equal, so the plain product arrangement works; the divergence needs one store without the other.
**Problem:** the panel is built from `dashboard.config.filters`. The aggregation's retained group-by columns come from the `dashboard_filters` join table (`_store_aggregates` joins `Filter` through `dashboard_filters`). The read then filters `dims[key]` where `key` is the submitted field name. Nothing keeps `config.filters` and the join table equal: the bind/unbind endpoints write only the join table, the dashboard create/update writes only `config.filters`, and the legacy `canonical_filter_fields` returns `{}` for an unbound dashboard. A bind-only dashboard shows no control (the panel is hidden when `config.filters` is empty); a config-only dashboard shows a control whose key was never grouped into `dims`, so `dims->>'field' = value` matches no row and every chart returns an empty `data` list. The retained name is `Filter.name`, while the submitted key is `config.filters[].field` — two names the tiers must keep equal by convention.
**Repro (not executed):** bind a filter via `POST /api/v1/dashboards/{id}/filters` on a dashboard whose `config.filters` is empty; no control appears. Alternatively set `config.filters` without binding; upload and aggregate; selecting the filter returns graphs with `returned_rows = 0`.
**Impact:** the reader either cannot use a filter the documentation says will appear, or applies one and watches every figure blank with no explanation.
**Root cause:** the dashboard filter declaration is duplicated in the dashboard config JSONB and the `dashboard_filters` join table, with two readers and no writer that reconciles them; the panel reads one store and the aggregation retention reads the other.
**Fix:** make the panel read the bound filters (the join table) or make `config.filters` the single store the aggregation also reads; keep the declared field name and the retained dimension name one value.
**Verify:** new test needed: test_bound_filter_appears_in_panel_and_filters_rows
**Cross-phase deferral:** the split-store mechanism belongs to dashboard/filter ownership (phase 02) and the served-shape comparison (phase 13); this phase records the reader consequence only.
**Related:** CHT-013, CHT-014.

**Evidence — source excerpts** *(supports: “panel from config; dimensions from bindings; predicate on dims”)*:
```text
const filterDetails: FilterDetail[] = dashboard?.config?.filters && dashboard.config.filters.length > 0
  ? dashboard.config.filters.map(...)
```
```text
result = await db_session.execute(
    select(Filter).join(dashboard_filters).where(
        dashboard_filters.c.dashboard_id == dashboard_id
```
```text
value_expr = aggregated_data_model.AggregatedData.dims[key].astext
...
predicate = value_expr == str(value)
```

#### CHT-016 — [MEDIUM] Table charts ignore the served column union and the stored layout

**Anchor:** `frontend/src/features/dashboards/ui/charts/ChartRenderer.tsx::ChartRenderer`
**Anchor:** `frontend/src/features/dashboards/ui/charts/TableChart.tsx::TableChart`
**Disambiguator:** `graph.type === 'table'`
**Checked:** static
**Why this band:** MEDIUM — “a declared measure or dimension the renderer discards while drawing from a broader selection.” The table draws its columns from the first served row and never receives the stored layout, so a served column that only later rows carry and a configured title are both absent. Not HIGH, because the rows and values shown are correct.
**Problem:** the table branch passes only `{ rows: graph.data }`. `TableChart` derives `displayColumns` from `Object.keys(data.rows[0])`, although `TableChartData.columns` exists and the response already carries the union in `graph.dimensions` / `graph.metrics` (taken over the whole page, per `_served_row_keys`). Heterogeneous stored rows are reachable — the shipped test `test_served_keys_union_a_later_row_that_row_zero_lacks` stores exactly that — so a column present only on later rows is served and then silently dropped as a table column. The stored `layout` (including `title`) is not passed to `TableChart`, which has a `title` prop that would render it.
**Repro (not executed):** store one graph with row 0 `{category, revenue}` and row 1 `{category, segment, revenue, profit}`; the response serves `metrics = ["revenue","profit"]` and `dimensions = ["category","segment"]`; open the table graph: no `profit` or `segment` column is rendered.
**Impact:** a table reader sees an incomplete column set and no title, so columns the server explicitly reported as present are missing from the frame.
**Root cause:** the conversion path for non-table types resolves served names, but the table branch bypasses the served lists and the layout converter, relying on the first row's self-describing shape.
**Fix:** pass `columns={[...(graph.dimensions ?? []), ...(graph.metrics ?? [])]}` and `title={graph.layout?.title}` in the `table` branch of `ChartRenderer`.
**Verify:** new test needed: test_table_chart_uses_served_column_union_and_layout_title

**Evidence — source excerpts** *(supports: “only rows passed; columns from row 0”)*:
```text
if (graph.type === 'table') {
  return <TableChart data={{ rows: graph.data }} />
}
```
```text
const displayColumns = data.columns || Object.keys(data.rows[0] || {})
```

#### CHT-017 — [MEDIUM] Config-level `title` / `showlegend` are accepted, stored, served and never rendered

**Anchor:** `src/mkobi/api/routes/data.py::_chart_layout`
**Anchor:** `src/mkobi/models/types.py::GraphConfigDict`
**Disambiguator:** `config.get("layout")`
**Checked:** static
**Why this band:** MEDIUM — a declared field no construction site lifts into the figure. The write boundary accepts `config.title` / `config.showlegend`, the response serves them inside `config`, and the renderer reads only the response's `layout`. Not HIGH, because the documentation names the working path (`config.layout.title`) and the omissions are cosmetic, not a measure or axis value.
**Problem:** `_chart_layout` returns only `config["layout"]`. `convertChartLayoutToPlotly` reads `graph.layout` only; `GraphDataWithConfig.config` does not even declare `title`/`showlegend`, and `convertToPlotlyData` never reads them. A graph stored with `config.title` or `config.showlegend` therefore shows neither, although both keys are accepted by `GraphCreate`/`GraphUpdate` and returned in `GraphDataResponse.config`.
**Repro (not executed):** create a graph with `config = {"title":"Revenue","showlegend":false,"metrics":["revenue"]}`; open the dashboard: the chart has no title and keeps the default legend.
**Impact:** an operator following the accepted schema rather than the guide sees none of the presentation they declared, with no response signal that the keys were inert.
**Root cause:** the two config-level twins are declared in `GraphConfigDict` for backward compatibility but deliberately not lifted into `GraphDataResponse.layout`; the vocabulary still advertises them as writable.
**Fix:** lift `title`/`showlegend` into the served `layout` in `_chart_layout` (then the pinned non-lifting test must be revised), or delete them from `GraphConfigDict` so the boundary refuses them by name.
**Verify:** new test needed: test_config_level_title_reaches_the_rendered_layout
**Remediation blocker:** `tests/test_aggregated_read_path.py::TestServedGraphLayout` pins that config-level `xaxis`/`yaxis`/`title`/`showlegend` are **not** lifted; that test is the blocker, not a gate.
**Related:** CHT-018.

**Evidence — source excerpts** *(supports: “only config['layout'] is served; twins never read”)*:
```text
layout = config.get("layout")
if isinstance(layout, dict):
    return cast(ChartLayoutConfig, layout)
return None
```
```text
    showlegend: bool | None
...
    title: str | None
```
```text
              # The graph's stored ``config["layout"]``, served as stored, or
              # None. NOT a merge of the config-level title/showlegend/xaxis/
              # yaxis twins, which stay RESERVED and unwired.
```
**Evidence — shipped test phrase pinning the current behaviour** *(supports: “blocker”)*:
```text
config-level ``xaxis`` / ``yaxis`` / ``title`` / ``showlegend`` are not lifted into it,
and that non-lifting is pinned here so a later block that does lift fails loudly.
```

#### CHT-018 — [LOW] A declared layout axis `label` is accepted and served but never converted

**Anchor:** `frontend/src/features/dashboards/ui/charts/chartConversion.ts::toLayoutAxis`
**Anchor:** `src/mkobi/models/types.py::AxisConfig`
**Disambiguator:** `converted.title = { text: axis.title }`
**Checked:** static
**Why this band:** LOW — drift with no value consequence: every datum and tick still renders, and `title` works on the same axis; only an explicit `label` is discarded. MEDIUM not graded because no scale, category or measure is misstated.
**Problem:** `AxisConfig` declares `label` (with a code docstring marking it RESERVED), `GraphConfigDict.layout` accepts it, `_chart_layout` serves it inside `layout`, and `toLayoutAxis` reads only `title`, `type` and `range`. A stored `xaxis.label` / `yaxis.label` never becomes a Plotly axis title.
**Repro (not executed):** create a graph with `config.layout = {"xaxis":{"label":"Period","type":"category"}}`; the axis renders with category ticks and no `Period` label.
**Impact:** a configured axis label silently disappears; a reader relies on tick labels for the axis meaning, which may not name the unit.
**Root cause:** `label` is a reserved member of the declared axis vocabulary with no converter, and the only statement of that is a code docstring rather than a boundary refusal.
**Fix:** map `label` to Plotly's axis `title` in `toLayoutAxis` (with `title` taking precedence), or remove `label` from `AxisConfig` so the boundary refuses it.
**Verify:** new test needed: test_layout_axis_label_renders
**Related:** CHT-017.

**Evidence — source excerpts** *(supports: “label declared, converter reads three members”)*:
```text
export function toLayoutAxis(
  axis: { title?: string; range?: number[]; type?: string },
): Partial<Layout['xaxis']> {
  const converted: Partial<Layout['xaxis']> = {}
  if (axis.title !== undefined) converted.title = { text: axis.title }
  const axisType = toAxisType(axis.type)
  if (axisType !== undefined) converted.type = axisType
  if (axis.range !== undefined) converted.range = axis.range as [number, number]
  return converted
}
```
```text
class AxisConfig(TypedDict, total=False):
    title: str
    label: str  # RESERVED: converter reads title only
```

## Fix Order

- **Dependencies:** CHT-011 before CHT-012 (both decide the measure column); CHT-013 before CHT-014 (both populate the same `FilterDetail`); CHT-009, CHT-010, CHT-016 and CHT-018 are independent.
- **Merge candidates:** CHT-011 / CHT-012 (measure selection); CHT-013 / CHT-014 (filter declaration → request); CHT-016 / CHT-018 (declared presentation dropped by a converter or bypassed branch); CHT-009 / CHT-010 (per-type branch coverage).
- **Conflicting evidence:** None. CHT-015's two-store finding and CHT-013's option-drop finding describe different filters (declaration vs control population) and can both be true.
- **Cross-phase conflicts:** CHT-015's mechanism (filter declaration duplicated in `config.filters` and `dashboard_filters`) is claimed by phase 02 (dashboard/filter binding) and the served-shape angle of phase 13; recorded here as a deferral with the reader consequence. CHT-017 / CHT-018 touch the declared-contract angle of phase 08 b8, but the findings are about the rendered frame, which this phase owns.
- **Rollout risk:** CHT-009 changes the trace type of any persisted scatter graph from bars to points — no existing bar/line/pie/table graph changes, and `test_scatter_migration` must stay green. CHT-010 changes grouped bar traces to carry `orientation`, which breaks the shipped grouped-series expectation noted in that finding; that test must be revised with the fix. CHT-011 adds traces for multi-measure graphs, changing every such chart; a contract narrowing instead would break graph creation for existing multi-measure rows. CHT-017 / CHT-018 each change a rendered output only when the corresponding key is stored; the non-lifting test in `TestServedGraphLayout` must stay green or be explicitly revised. CHT-013 / CHT-014 / CHT-015 change only the legacy unmanaged panel; managed dashboards use the package path and must not be affected.

## Appendices

### Appendix A — Per-type derivation record

| Declared type | Branch | Figure built from | Declared members read | Declared members discarded |
|---|---|---|---|---|
| `bar` (no colour) | `PlotlyChart` | `traceTypeFor` → bar; `x` = resolved dimension, `y` = resolved measure | `x`, `metrics[0]`, `orientation`, `barmode`, `layout` | `metrics[1:]`, `y`, `title`, `showlegend`, `layout.xaxis.label` |
| `bar` (with `color`) | `PlotlyChart` | `groupByColor` → one bar trace per colour | `x`, `color`, `metrics[0]`, `barmode`, `layout` | `orientation`, `metrics[1:]`, `y`, `title`, `showlegend`, `layout.xaxis.label` |
| `line` (no colour) | `LineChart` | scatter with `mode: 'lines'` | `x`, `metrics[0]`, `layout` | `metrics[1:]`, `y`, `title`, `showlegend`, `orientation`, `barmode` |
| `line` (with `color`) | `LineChart` | scatter traces with no `mode` (Plotly default) | `x`, `color`, `metrics[0]`, `layout` | forced `'lines'` mode, `metrics[1:]`, `y`, `title`, `showlegend` |
| `pie` | `PlotlyChart` | `makePieTrace` → labels/values | `x`, `color` (splits pies), `metrics[0]`, `layout.title` etc. | `metrics[1:]`, `orientation`, `barmode`, `y`, `title`, `showlegend`, `layout.xaxis.label` |
| `table` | `TableChart` | first served row's keys | none (rows only) | `layout` entirely, served `metrics` / `dimensions` union, `x`/`color`/`metrics` |
| `scatter` | `PlotlyChart` (bar path) | bar trace via the default of `traceTypeFor` | bar members only | the declared type itself |

### Appendix B — Declared-field inventory and verdicts

**`GraphConfigDict` (15 keys).** `x` populated/read; `color` populated/read; `metrics` populated, only member `[0]` read (CHT-011);
`orientation` populated, read only on the single-series branch (CHT-010); `barmode` populated/read; `layout` populated from
`config["layout"]` and read; `y` populated, never read (CHT-012); `title`, `showlegend` populated, never lifted into the frame
(CHT-017); `xaxis`, `yaxis`, `yoy`, `secondary_y`, `sort_x`, `sort_color` populated, never read — reclassified RESERVED by `D-16-1`
and documented, so not filed.

**`ChartLayoutConfig` (7 keys).** `title`, `xaxis`, `yaxis`, `showlegend`, `height`, `width`, `template` are each read by
`convertChartLayoutToPlotly`. `AxisConfig` (4 keys): `title`, `type`, `range` read; `label` never read (CHT-018).

**`GraphDataResponse` (11 fields).** Every field has a construction site: `layout` conditionally from `config["layout"]`, the rest
unconditionally. No response field is never-populated; the never-rendered members are config keys, not response fields.

### Appendix C — Filter binding record

| Configured filter element | Stored in | Becomes visible to the data path as | Reaches the frame? |
|---|---|---|---|
| `field` / `type` | dashboard `config.filters` (panel) and `filters`/`dashboard_filters` (retention) | panel control; retained group-by column named `Filter.name` | only when both stores agree (CHT-015) |
| `options` (static) | dashboard `config.filters[].options` | `FilterDetail.config.options` — dropped by the adapter | never for non-`data` sources (CHT-013) |
| `options` (dynamic, `source:"data"`) | `dashboard_filter_values` | `GET /dashboards/{id}/filter-values` | yes |
| `default` | dashboard `config.filters[].default` | nothing on the legacy path | never (CHT-014) |
| selected value | `filters` query param | `AggregatedFiltersRequest` → `dims->>key` predicate | yes when the key is a retained dimension |
| `range` | stored, inert | refused by name | never (documented `D-16-2`; not filed) |

Caveat: this report's evidence is static source inspection only. Every “Repro” is a reproduction path, not an executed
observation; no service, test suite or Docker stack was started in this session.

