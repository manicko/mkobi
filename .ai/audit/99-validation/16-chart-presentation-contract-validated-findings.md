---
phase: "16"
phase_name: "chart-presentation-contract"
id_prefix: "CHT"
mode: "problems-only"
report_status: "validated"
executor: "validator"
severity_taxonomy: ".kilo/commands/audit/phases/16-chart-presentation-contract.md#severity-taxonomy"
code_ref: "d7ff8516"
---

# Audit Findings — Validation Report

## Summary

Ten audited findings (`CHT-009`–`CHT-018`) were re-derived from this tree (`d7ff8516`). All ten are
confirmed: eight exactly as filed and two with a recorded correction to supporting detail, never to the
defect. None is rejected, merged, re-typed, re-graded, recorded as not substantiated, or left unsettled.
Every anchor resolves and every disambiguator token sits inside its primary symbol.

The evidence class is **static** throughout. The raw auditor's session could not execute shell, so every
input finding is a static proof or a stated reproduction path; this pass re-derived each claim from the
working tree and added only read-only commands (`git rev-parse`, directory listing). No test suite,
service, browser or Docker stack was run, so no finding is upgraded to an observed result.

Two defects in the audit's own output are recorded as `VAL-CHT-001` and `VAL-CHT-002`, both LOW.

This pass wrote no source, test, documentation, `.kilo`/`.agents`/`.codex` or raw-findings file.

## Scope

**Examined:** `frontend/src/features/dashboards/ui/charts/{ChartRenderer.tsx,chartStates.ts,chartConversion.ts,TableChart.tsx,ChartRenderer.test.tsx}`;
`frontend/src/features/dashboards/ui/{UnmanagedDashboardView.tsx,DashboardFilters.tsx}`;
`frontend/src/features/dashboards/api/dashboardApi.ts`;
`frontend/src/features/dashboards/model/managedDashboardState.ts`;
`frontend/src/shared/types/{api.types.ts,enums.ts}`;
`src/mkobi/models/{types.py,enums.py,dashboard.py,data.py,graph.py}`;
`src/mkobi/api/routes/data.py`; `src/mkobi/services/{aggregation_service.py,data_service.py,graph_service.py,managed_dashboard_guard.py}`;
`src/mkobi/workers/data_worker.py` (`_store_aggregates`); `src/mkobi/db/repositories/aggregated_data_repo.py`;
`alembic/versions/000000000001_add_scatter_graph_type.py`; `src/mkobi/db/seeders/test_media_dash.py`;
`tests/test_aggregated_read_path.py`, `tests/dashboard_packages/test_scatter_migration.py`;
`docs/11-guides/extend-graphs.md`; `docs/09-database/enums.md`; the phase-16 severity taxonomy; the shared
findings template; and the sibling raw/validated reports for contested claims.

**Tools:** static reading with `read`/`grep`; read-only `git rev-parse` and a directory listing. No
`pytest`, `vitest`, `ruff`, `mypy`, `npm`, browser or Docker run was performed.

**Not verified:** runtime rendering, actual HTTP creation of a scatter graph, browser-visible layout, and
the managed `/dashboards/{id}/package-query` presentation path (a separately declared contract, out of
scope in the input's own Scope).

## Findings

| ID | Audited band | Disposition | Final band | Anchors resolved |
|---|---|---|---|---|
| CHT-009 | CRITICAL | confirmed | CRITICAL | yes (2/2) |
| CHT-010 | HIGH | confirmed (one supporting mode-detail corrected) | HIGH | yes (1/1) |
| CHT-011 | HIGH | confirmed | HIGH | yes (3/3) |
| CHT-012 | MEDIUM | confirmed | MEDIUM | yes (2/2) |
| CHT-013 | MEDIUM | confirmed | MEDIUM | yes (2/2) |
| CHT-014 | MEDIUM | confirmed | MEDIUM | yes (2/2) |
| CHT-015 | MEDIUM | confirmed (impact condition noted) | MEDIUM | yes (3/3) |
| CHT-016 | MEDIUM | confirmed | MEDIUM | yes (2/2) |
| CHT-017 | MEDIUM | confirmed | MEDIUM | yes (2/2) |
| CHT-018 | LOW | confirmed | LOW | yes (2/2) |

The index order is the input's severity order, with numeric order inside a band. Every identifier is
preserved; none is renumbered.

### CHT-009 — [CRITICAL] — CONFIRMED

**Anchor:** `frontend/src/features/dashboards/ui/charts/ChartRenderer.tsx::traceTypeFor` and
`src/mkobi/models/enums.py::GraphType` — both resolve. **Disambiguator:** `if (graphType === 'pie')
return 'pie'` occurs inside `traceTypeFor`. **Checked:** static.

**Re-derived:** `traceTypeFor` maps only `pie` and `line`; every other type returns `'bar'` (lines 38-42).
`GraphType.SCATTER` exists in the backend enum, the client `GraphType` union, the `graph_type` PostgreSQL
enum via `000000000001_add_scatter_graph_type.py` (forward `ALTER TYPE ... ADD VALUE IF NOT EXISTS
'scatter'`), and a shipped persistence test `tests/dashboard_packages/test_scatter_migration.py`. The
route serves `GraphDataResponse.type` unchanged, and `GraphDataResponse.type` is typed `GraphType`. A
`scatter` graph therefore reaches the non-table/non-line branch and is built from the bar path.

**Cause tested separately:** "`scatter` was added for the managed chart; the standalone renderer was never
extended" holds — no test exercises a type outside bar/line/pie/table, and `traceTypeFor`'s default is the
bar path. The server-side persistence claim reproduces (enum + migration + test), so the type is accepted
and stored, not merely declared.

**Band:** CRITICAL retained. Phase 16's CRITICAL band names "a declared type rendering from a source other
than the one declared for it", which is exactly this. Not HIGH, because the whole chart type is wrong, not
one setting.

**Type:** SPEC-DEVIATION.

**Fix / Verify:** the primary target `ChartRenderer.traceTypeFor` + `chartConversion.makeTrace` exists; the
alternate refusal target `GraphService._validate_graph_data` exists but is not projection-scoped (recorded
as `VAL-CHT-002`). `test_scatter_graph_renders_a_scatter_trace` is a valid new-test name.

**Disposition:** confirmed; actionable via the primary fix. `docs/09-database/enums.md` still lists four
graph types (`bar, line, pie, table`) while the enum has five — a real DOC-UPDATE the input notes only under
`Related`; see the advisory note in Cross-Finding Analysis.

### CHT-010 — [HIGH] — CONFIRMED (one supporting mode-detail corrected)

**Anchor:** `frontend/src/features/dashboards/ui/charts/ChartRenderer.tsx::convertToPlotlyData` — resolves.
**Disambiguator:** `makeTrace(traceType, series.x, series.y, { name })` occurs inside it. **Checked:** static.

**Re-derived:** `const orientation = config.orientation ?? 'v'` is computed before the branch (line 87). The
no-colour branch forwards `orientation` (bar) and `mode: 'lines'` (line); the `if (colorCol)` branch builds
every trace with `{ name }` only (lines 97-102). A bar configured `orientation: 'h'` with a colour column is
drawn with vertical bars, and a line with a colour column loses its forced `'lines'` mode.

**Cause tested separately:** "options assembled at the single-trace call site instead of applied to every
trace" holds. One supporting phrase is imprecise: the input says Plotly "chooses `lines`/`lines+markers`
from the point count". Plotly's scatter default is `'lines'` for multi-point traces and `'markers'` for a
single point; `'lines+markers'` is not a default. Corrected here; the defect (the forced mode is lost) is
unaffected.

**Band:** HIGH retained. Phase 16's HIGH band includes "a presentation setting converted and then
overwritten before it is read"; the orientation is computed and then not forwarded in one branch, so the
frame is complete-looking and wrong in one declared respect. Not CRITICAL: values, grouping and `barmode`
remain correct.

**Type:** SPEC-DEVIATION.

**Fix / Verify:** forward the same `orientation`/`mode` options bag in the `if (colorCol)` branch (target
exists). The shipped test at `ChartRenderer.test.tsx` (lines 100-103) asserts `{ x, y, type: 'bar', name }`
with no `orientation`, so it is a remediation blocker to revise, not a gate.

**Disposition:** confirmed; actionable. The named blocker reproduces exactly.

### CHT-011 — [HIGH] — CONFIRMED

**Anchor:** `frontend/src/features/dashboards/ui/charts/chartStates.ts::resolveMeasureColumn`,
`ChartRenderer.tsx::convertToPlotlyData`, `src/mkobi/services/aggregation_service.py::AggregationService.aggregate_for_dashboard`
— all resolve. **Disambiguator:** `graph.config?.metrics?.[0]` occurs inside `resolveMeasureColumn`.
**Checked:** static.

**Re-derived:** `resolveMeasureColumn` reads only `config.metrics?.[0]` then `graph.metrics?.[0]`
(chartStates.ts line 88); `convertToPlotlyData` uses that single column for `y`/pie values (line 86). The
aggregator aliases every declared metric (`f"{m}_{agg_name}"`) and the read path serves the union of all
served measure keys (`_served_row_keys`), so rows carry every measure while the frame draws one. No other
code in the chart feature reads `graph.metrics`/`config.metrics` (one grep hit, same function).

**Cause tested separately:** "`config.metrics[0]` usually fails to resolve post-alias (`revenue` vs
`revenue_sum`), so the fallback `graph.metrics[0]` decides, and the served order is the stored JSONB key
order" holds as a static inference. PostgreSQL JSONB stores keys sorted (length then bytewise), and
`graph.metrics` is iterated from `record.metrics`; this is a property of the storage engine, not observed in
a running request, and is labelled static.

**Band:** HIGH retained. Phase 16's HIGH band names "a branch consuming only a leading part of what it was
given, leaving part of what was asked for absent from an otherwise correct figure". Not CRITICAL, because a
single-measure graph still draws its only measure.

**Type:** SPEC-DEVIATION.

**Fix / Verify:** build one trace per resolved served measure, or narrow the metric arrays to one element
(`GraphBase.metrics` exists). `test_multi_measure_graph_draws_each_declared_measure` is valid.

**Disposition:** confirmed; actionable. The shipped test asserting both measures are served reproduces
(`tests/test_aggregated_read_path.py` lines 783, 929).

### CHT-012 — [MEDIUM] — CONFIRMED

**Anchor:** `src/mkobi/models/types.py::GraphConfigDict` and
`frontend/src/features/dashboards/ui/charts/ChartRenderer.tsx::convertToPlotlyData` — both resolve.
**Disambiguator:** `names the metric column` occurs inside the `GraphConfigDict` docstring. **Checked:**
static.

**Re-derived:** `GraphConfigDict` declares `y` (line 192) and its docstring says "`y` names the metric column
the renderer's ``config.metrics?.[0] ?? 'y'`` fallback falls back to" (lines 164-165). `docs/11-guides/
extend-graphs.md` repeats the role and says it is "Not read directly". No reader exists: `convertToPlotlyData`
uses `resolveMeasureColumn(graph) ?? 'y'` (line 86), a literal column name, and `resolveMeasureColumn`
consults only `config.metrics[0]` and `graph.metrics[0]`. A frontend search for a `config.y` read returns
none, so the only consumer of the key `y` is the schema generator.

**Cause tested separately:** "`y` is a legacy key whose fallback was implemented as a literal and the
docstring was never reconciled" holds; `y` is not in the D-16-1 RESERVED set (six named keys), so the
"documented but unread" framing is accurate.

**Band:** MEDIUM retained. Phase 16's MEDIUM band covers "a declared measure or dimension the renderer
discards while drawing from a broader selection". Not HIGH, because top-level `metrics` remains the governing
declaration.

**Type:** SPEC-DEVIATION (the docstring asserts a fallback the code does not implement).

**Fix / Verify:** make `y` the last fallback in `resolveMeasureColumn`/`convertToPlotlyData`, or remove `y`
from `GraphConfigDict` and correct both texts (both targets exist).
`test_configured_y_selects_the_measure_column` is valid.

**Disposition:** confirmed; actionable.

### CHT-013 — [MEDIUM] — CONFIRMED

**Anchor:** `frontend/src/features/dashboards/ui/UnmanagedDashboardView.tsx::UnmanagedDashboardView` and
`frontend/src/features/dashboards/ui/DashboardFilters.tsx::FilterField` — both resolve. **Disambiguator:**
`multi: filterConfig.multi` occurs inside `UnmanagedDashboardView`. **Checked:** static.

**Re-derived:** the adapter at `UnmanagedDashboardView.tsx` (lines 157-170) rebuilds `FilterDetail.config`
with only `field`, `source`, `multi`, discarding `options` and `default`. `FilterField` computes
`config.source === 'data' ? dynamic : (config.options || [])` (DashboardFilters.tsx lines 138-140), so for a
non-`data` source the select/multiselect has no menu items. The frontend dashboard config declares `options:
Array<{ label, value }>` (`api.types.ts` line 120) while the backend `FilterConfigDict` declares `options:
list[str | int] | None` (types.py line 229); the panel handles only the object shape.

**Cause tested separately:** "the adapter copies the three keys the control switch needs and drops the two
that populate it" holds. Reachability requires a static-options filter created through the API; no shipped
seeder writes one (the dev seeder uses `source: "data"` only), which the MEDIUM band accommodates.

**Band:** MEDIUM retained — phase 16 explicitly names "a configured filter that reaches neither the request
nor the frame". Not HIGH: no value is misstated; the frame is the unfiltered figure.

**Type:** SPEC-DEVIATION.

**Fix / Verify:** carry `options` and `default` into `FilterDetail.config` and align the element shape, or
have `FilterField` read the bound filter record (targets exist).
`test_static_option_filter_renders_its_options` is valid.

**Disposition:** confirmed; actionable.

### CHT-014 — [MEDIUM] — CONFIRMED

**Anchor:** `frontend/src/features/dashboards/ui/DashboardFilters.tsx::DashboardFilters` and
`src/mkobi/services/data_service.py::DataService.validate_filter_values` — both resolve. **Disambiguator:**
`useState<` occurs inside `DashboardFilters`. **Checked:** static.

**Re-derived:** `DashboardFilters` initialises `localFilters` from the `values` prop only (lines 44-46);
`UnmanagedDashboardView` seeds only from sessionStorage; the server's `_declared_filter_types`
(`data_service.py` lines 72-93) reads only `field`/`type`. `default` is preserved at the write boundary
(`DashboardFilterConfig(extra="allow")`, `models/dashboard.py` lines 41-59) and served, but nothing on the
legacy path reads it. The managed path does read it
(`frontend/src/features/dashboards/model/managedDashboardState.ts::defaultControlValue`).

**Cause tested separately:** "the default was added to the vocabulary without a producer on the legacy read
path" holds. The input's parenthetical names `managedDashboardState` without a directory; the symbol is
under `model/`, not `ui/` — a reference detail, not a defect.

**Band:** MEDIUM retained — phase 16 names "a configured filter that reaches neither the request nor the
frame". Not HIGH: the reader can select the value manually.

**Type:** SPEC-DEVIATION.

**Fix / Verify:** seed the initial state and first request from `config.default` when no persisted value
exists, or remove `default` from the accepted vocabulary (targets exist).
`test_declared_filter_default_seeds_first_request` is valid.

**Disposition:** confirmed; actionable.

### CHT-015 — [MEDIUM] — CONFIRMED (impact condition noted)

**Anchor:** `frontend/src/features/dashboards/ui/UnmanagedDashboardView.tsx::UnmanagedDashboardView`,
`src/mkobi/workers/data_worker.py::_store_aggregates`, and
`src/mkobi/db/repositories/aggregated_data_repo.py::AggregatedDataRepository._graph_filter_conditions` — all
resolve. **Disambiguator:** `dashboard?.config?.filters` occurs inside `UnmanagedDashboardView`. **Checked:**
static.

**Re-derived:** the panel is built from `dashboard.config.filters` (line 157). `_store_aggregates` retains
group-by dimensions from the `dashboard_filters` join table (`select(Filter).join(dashboard_filters)`, lines
1367-1372). The read filters `dims[key].astext` where `key` is the submitted field
(`aggregated_data_repo.py` lines 249-261). `dashboard_service` writes only `config`, and
`dashboards_filters.py` bind/unbind writes only the join table; no writer reconciles them.
`canonical_filter_fields` returns `{}` for an unbound dashboard (`managed_dashboard_guard.py` lines 107-115).
The two names (`Filter.name` retained, `config.filters[].field` submitted) must agree by convention only.

**Cause tested separately:** "two stores with two readers and no reconciler" holds. Impact nuance: the
"blank chart" outcome needs the filter field not to be a graph dimension and not to be bound; if the field is
already a grouped graph dimension, `dims` carries it and the predicate matches. The input's repro assumes the
common case (a filter on a non-axis dimension), so the defect stands but the wide-open consequence is
conditional.

**Band:** MEDIUM retained. The shipped seeder keeps both stores equal (`test_media_dash.py` writes
`config.filters` for `targetaudience`/`category` and binds Filters of the same names), so the plain product
arrangement works and the divergence needs one store without the other — exactly the MEDIUM "populated only
under an arrangement the product does not ship"-class. Not HIGH on present state.

**Type:** SPEC-DEVIATION, with the mechanism deferred to phase 02 / phase 13 as the input states.

**Fix / Verify:** read the bound filters in the panel, or make `config.filters` the single store; keep the
declared field name and the retained dimension name one value (targets exist).
`test_bound_filter_appears_in_panel_and_filters_rows` is valid.

**Disposition:** confirmed; actionable. Cross-phase deferral re-derived as correctly owned elsewhere; the
reader consequence is legitimately recorded here.

### CHT-016 — [MEDIUM] — CONFIRMED

**Anchor:** `frontend/src/features/dashboards/ui/charts/ChartRenderer.tsx::ChartRenderer` and
`frontend/src/features/dashboards/ui/charts/TableChart.tsx::TableChart` — both resolve. **Disambiguator:**
`graph.type === 'table'` occurs inside `ChartRenderer`. **Checked:** static.

**Re-derived:** the table branch passes only `{ rows: graph.data }` (ChartRenderer.tsx lines 150-152).
`TableChart` derives `displayColumns = data.columns || Object.keys(data.rows[0] || {})` (line 31) although
`TableChartData.columns` exists and `TableChartProps.title` exists; neither is supplied. The response already
serves the union in `graph.dimensions`/`graph.metrics` over the whole page (`_served_row_keys`,
`data_service.py` lines 52-69). Heterogeneous stored rows are reachable and a shipped test stores exactly
that (`test_served_keys_union_a_later_row_that_row_zero_lacks`, lines 866-930), so a key only on later rows is
served and then dropped from the table.

**Cause tested separately:** "the table branch bypasses the served lists and the layout converter, relying on
row 0" holds.

**Band:** MEDIUM retained — phase 16 names "a declared measure or dimension the renderer discards while
drawing from a broader selection". Not HIGH: the rows and values shown are correct.

**Type:** SPEC-DEVIATION.

**Fix / Verify:** pass `columns={[...(graph.dimensions ?? []), ...(graph.metrics ?? [])]}` and
`title={graph.layout?.title}` in the `table` branch (both props exist).
`test_table_chart_uses_served_column_union_and_layout_title` is valid.

**Disposition:** confirmed; actionable.

### CHT-017 — [MEDIUM] — CONFIRMED

**Anchor:** `src/mkobi/api/routes/data.py::_chart_layout` and `src/mkobi/models/types.py::GraphConfigDict` —
both resolve. **Disambiguator:** `config.get("layout")` occurs inside `_chart_layout`. **Checked:** static.

**Re-derived:** `_chart_layout` returns only `config.get("layout")` (lines 60-73). `convertChartLayoutToPlotly`
reads `graph.layout` only; `GraphDataWithConfig.config` declares only `x`, `color`, `metrics`, `orientation`,
`barmode` (`api.types.ts` lines 257-263); `convertToPlotlyData` never reads `config.title`/`config.showlegend`.
`GraphConfigDict` declares both as contract keys (types.py lines 205, 202), and `GraphDataResponse.config`
serves the stored config unchanged. The documentation explicitly states the working path
(`docs/11-guides/extend-graphs.md` lines 130-136: "Writing `config.title` therefore has no effect ... write
`config.layout.title`"), and `tests/test_aggregated_read_path.py::TestServedGraphLayout` pins the non-lifting.

**Cause tested separately:** "the two config-level twins are declared for backward compatibility but not
lifted; the vocabulary still advertises them as writable" holds. The docstring calls them "contract keys",
while `models/data.py::GraphDataResponse` and the test call the same twins "RESERVED" — a wording split that
strengthens the finding rather than weakening it.

**Band:** MEDIUM retained. The frame stays true (cosmetic omission, and an alternate documented path exists);
it is not the HIGH "never supplied" shape and not LOW "no shipped arrangement ever populates", because the
keys are accepted and served but inert. The shipped test is a remediation blocker, not a gate.

**Type:** SPEC-DEVIATION (the accepted write contract advertises inert keys); a DOC-UPDATE alternative
(reclassify as RESERVED like D-16-1's six keys) is equally valid.

**Fix / Verify:** lift `title`/`showlegend` into the served `layout` in `_chart_layout`, or delete them from
`GraphConfigDict` (targets exist). `test_config_level_title_reaches_the_rendered_layout` is valid.

**Disposition:** confirmed; actionable. The pinned non-lifting test must be explicitly revised with the lift
branch, which the input records.

### CHT-018 — [LOW] — CONFIRMED

**Anchor:** `frontend/src/features/dashboards/ui/charts/chartConversion.ts::toLayoutAxis` and
`src/mkobi/models/types.py::AxisConfig` — both resolve. **Disambiguator:** `converted.title = { text:
axis.title }` occurs inside `toLayoutAxis`. **Checked:** static.

**Re-derived:** `AxisConfig` declares `label` with a docstring marking it RESERVED and "converter reads title
only" (types.py lines 110-121); `toLayoutAxis` reads only `title`, `type` and `range` (chartConversion.ts
lines 163-173). A stored `xaxis.label`/`yaxis.label` passes through `_chart_layout` inside `layout` and is
dropped by the converter.

**Cause tested separately:** "`label` is a reserved axis member with no converter, documented only by a code
comment" holds; `label` is served and never becomes a Plotly axis title.

**Band:** LOW retained — drift with no value consequence: ticks and data still render and `title` works on the
same axis. Not MEDIUM: no scale, category or measure is misstated.

**Type:** BEST-PRACTICE (the vocabulary accepts a key nothing converts; refuse it by name or convert it).

**Fix / Verify:** map `label` to Plotly's axis `title` in `toLayoutAxis` with `title` taking precedence, or
remove `label` from `AxisConfig` (targets exist). `test_layout_axis_label_renders` is valid.

**Disposition:** confirmed; actionable.

## Distribution

| Severity | Audited | Confirmed in place | Confirmed with adjustment | Re-graded | Merged | Rejected | Not substantiated | Unsettled |
|---|---|---|---|---|---|---|---|---|
| CRITICAL | 1 | 1 | 0 | 0 | 0 | 0 | 0 | 0 |
| HIGH | 2 | 1 | 1 (`CHT-010`) | 0 | 0 | 0 | 0 | 0 |
| MEDIUM | 6 | 5 | 1 (`CHT-015`) | 0 | 0 | 0 | 0 | 0 |
| LOW | 1 | 1 | 0 | 0 | 0 | 0 | 0 | 0 |
| **Total** | **10** | **8** | **2** | **0** | **0** | **0** | **0** | **0** |

The two adjusted rows correct supporting detail only; the defects and bands are unchanged. Actionable
bands remain CRITICAL 1 (`CHT-009`), HIGH 2 (`CHT-010`, `CHT-011`), MEDIUM 6 (`CHT-012`–`CHT-017`), LOW 1
(`CHT-018`). Validation-level findings are counted separately below and are never interleaved with these bands.

## Validation-Level Findings

These are defects in the audit output, graded on the phase-99 scale. The `VAL-CHT-` range is not used by any
sibling validated report. None changes an audited finding's verdict.

| ID | Severity | Anchor | Title |
|---|---|---|---|
| VAL-CHT-001 | LOW | `.ai/audit/16-chart-presentation-contract/findings.md::"Identifiers resume at CHT-009"` | The namespace-provenance claim is only partly reproducible in the tree |
| VAL-CHT-002 | LOW | `.ai/audit/16-chart-presentation-contract/findings.md::"refuse `GraphType.SCATTER` in `GraphService._validate_graph_data`"` | `CHT-009`'s alternate fix is not projection-scoped |

### VAL-CHT-001 — [LOW] The namespace-provenance claim is only partly reproducible in the tree

**Observation:** the Summary states "`CHT-001` … `CHT-008` are held by the prior remediation record
(referenced in `tests/test_aggregated_read_path.py` and the adjudicated `D-16-*` rulings)". Re-derived with a
whole-worktree search, only `CHT-001` and `CHT-006` appear in that test file (lines 794, 934); `CHT-003` and
`CHT-004` appear in `.ai/plans/decisions/`; `CHT-002`, `CHT-005`, `CHT-007` and `CHT-008` resolve nowhere in
the working tree. The ruling (resume at `CHT-009`, never renumber) is conservative and safe, so no identifier
collides; only the stated support is larger than the tree shows.

**Band:** LOW — a phase note that cannot be fully reproduced against the working tree; no verdict or band
depends on it.

**Disposition:** recorded, not repaired. A future run should cite the remediation record that actually mints
`CHT-002`/`005`/`007`/`008`, or state that the IDs are held by policy rather than by an in-tree reference.

### VAL-CHT-002 — [LOW] CHT-009's alternate fix is not projection-scoped

**Observation:** `CHT-009`'s Fix offers, as an alternative, "refuse `GraphType.SCATTER` in
`GraphService._validate_graph_data` for the flat projection until that builder exists". `_validate_graph_data`
(`graph_service.py` lines 59-78) is the validator called by the global `GraphService.create`; it is not
projection-specific. Refusing `scatter` there would refuse every scatter graph creation, including the
persisted-scatter path the same finding cites (`tests/dashboard_packages/test_scatter_migration.py`). The
primary fix (add a `scatter` branch to `ChartRenderer.traceTypeFor` + `chartConversion.makeTrace`) is correct
and unaffected; only the alternative is unsafe as written.

**Band:** LOW — a block-5 "what else breaks" condition on a secondary option; the primary recommendation is
executable and safe.

**Disposition:** recorded, not repaired. If the refusal option is ever chosen, it must be scoped to the flat
projection (or to the renderer), not to the global create validator.

## Cross-Finding Analysis

- **Merge candidates (advisory, not validation merges).** The input lists `CHT-011`/`CHT-012` (measure
  selection), `CHT-013`/`CHT-014` (filter declaration → request), `CHT-016`/`CHT-018` (declared presentation
  dropped by a converter or bypassed branch) and `CHT-009`/`CHT-010` (per-type branch coverage). Each pair is
  adjacent in mechanism but fixes a distinct symbol; none is the same root cause filed twice, so none is
  merged here. They stay actionable as separate rows.
- **No conflicting evidence.** `CHT-015` (declaration store vs retained dimension) and `CHT-013` (option-drop
  in the control adapter) describe different filters and can both be true, as the input states. `CHT-017`
  (config-level `title`/`showlegend`) and `CHT-018` (`AxisConfig.label`) are distinct fields with distinct
  converters.
- **Cross-phase ownership.** `CHT-015`'s mechanism (filter declaration duplicated across `config.filters` and
  `dashboard_filters`) is correctly deferred to phase 02 (dashboard/filter binding) and the served-shape angle
  of phase 13; the input records only the reader consequence here, which this phase's Scope explicitly allows.
  `CHT-017`/`CHT-018` touch phase 08's declared-contract angle but are filed on the rendered frame, which
  phase 16 owns. No duplicate claim or opposite conclusion was found in the sibling raw or validated reports.
- **Seam check.** Every finding falls inside phase 16's declared scope (measure/dimension selection,
  per-chart-type interpretation, filter-to-figure binding). No finding is filed outside the input's own
  declared scope paragraph.
- **`docs/09-database/enums.md` drift.** The input records under `CHT-009`'s `Related` that the enum doc
  "still lists four graph types". Confirmed: the doc names `bar, line, pie, table` while `GraphType` has five
  members (`SCATTER`). This is a DOC-UPDATE independent of the runtime defect; it is not filed as a separate
  `CHT` identifier (the input chose to reference it), and the owning output for the enum reference is the
  database-doc set.

## Fix Order

- **Dependencies:** `CHT-011` before `CHT-012` (both decide the measure column); `CHT-013` before `CHT-014`
  (both populate the same `FilterDetail`). `CHT-009`, `CHT-010`, `CHT-016`, `CHT-017` and `CHT-018` are
  independent. The dependency order is executable and no fix depends on a moved symbol.
- **Merge candidates:** see Cross-Finding Analysis; advisory only.
- **Conflicting evidence:** none.
- **Cross-phase conflicts:** none upheld; `CHT-015` is a live deferral, not an ownership conflict.
- **Rollout risk:** `CHT-009` changes only persisted `scatter` graphs (bars → points); keep
  `test_scatter_migration` green. `CHT-010` changes grouped bar/line traces to carry `orientation`/`mode`;
  the shipped grouped-series expectation must be revised with the fix. `CHT-011` adds traces for multi-measure
  graphs (a contract narrowing instead would break existing multi-measure rows). `CHT-017`/`CHT-018` change a
  rendered output only when the key is stored; `TestServedGraphLayout` must stay green or be explicitly
  revised for a lift. `CHT-013`/`CHT-014`/`CHT-015` change only the legacy unmanaged panel; managed dashboards
  use the package path and must not be affected.

## Appendices

### Appendix A — commands that were re-run, and their output

```text
$ git -C . log -1 --format="%H %h"
d7ff85160e8030f84249aa8ed611f87db2c8354d d7ff8516
$ git -C . rev-parse --short=8 HEAD
d7ff8516
```

*(supports: this report describes `d7ff8516`, matching the input's `code_ref`; the tree was not built, linted
or tested by this pass)*

```text
$ ls .ai/audit
01-process-architecture ... 15-security-baseline  16-chart-presentation-contract  99-validation
```

*(supports: fifteen sibling raw reports and fifteen prior validated reports were available to compare for
contested claims; the phase-16 report has no prior validation pass)*

```text
$ grep -rn "CHT-00[2-5]|CHT-00[7-8]" .
.ai/audit/16-chart-presentation-contract/findings.md:22   (the claim itself)
.ai/plans/decisions/PO-2026-10-03-product-owner-rulings.md:249  (CHT-004)
.ai/plans/decisions/ADJUDICATED-2026-10-03-product-owner-rulings.md:307 (CHT-004)
.ai/plans/decisions/ADJUDICATED-2026-10-03-product-owner-rulings.md:1057 (CHT-003)
```

*(supports `VAL-CHT-001`: `CHT-002`, `CHT-005`, `CHT-007`, `CHT-008` have no in-tree occurrence; `CHT-001`
and `CHT-006` occur in `tests/test_aggregated_read_path.py`)*

### Appendix B — coverage ledger

| Phase-99 block | Reached | Items re-derived |
|---|---|---|
| 1. Claim re-derived from the executing path | yes | 10/10 findings; 19/19 anchors resolved by symbol (no line-number locators); disambiguators inside the primary symbol for 10/10; asserted cause tested separately for all 10; 2 supporting corrections (`CHT-010` Plotly mode default; `CHT-015` blank-chart condition) |
| 2. Vacuous-control angle | yes | 4 controls leaned on (`ChartRenderer.test.tsx` grouped-series test, `test_served_keys_union_a_later_row_that_row_zero_lacks`, `TestServedGraphLayout`, `test_scatter_migration`); each exists and its assertion reproduces; each pins current behaviour and is a remediation blocker, not a gate; 0 controls green over zero items |
| 3. Grade against phase 16's rubric | yes | 10 bands compared; 10 retained; 0 re-graded; `CHT-009` matches the CRITICAL "declared type from another source" clause; `CHT-010`/`CHT-011` match HIGH; the six MEDIUMs match the filter/measure/field clauses; `CHT-018` matches LOW |
| 4. Which side moves | yes | 9 code-load-bearing; `CHT-017` is code-load-bearing with a valid DOC-UPDATE alternative (docs already name `config.layout.title`); `CHT-018` is BEST-PRACTICE; no dead-code label; 0 findings re-typed |
| 5. Recommendation executable | yes | 9 fixes name existing, stable targets; `CHT-009`'s alternate refusal is not projection-scoped (`VAL-CHT-002`); `CHT-017`'s lift branch disturbs a pinned test, recorded as a blocker; dependencies and order recorded |
| 6. Cross-phase conflict / ownership / merge / seam | yes | 15 raw sibling reports and the prior validated set compared; 0 duplicate claims; 0 opposite conclusions; 1 live deferral (`CHT-015` → 02/13) re-derived as correctly owned; 0 mis-filed findings; 0 seam violations |
| 7. Finding-ID namespace | yes | 1 prefix declared (`CHT-`); 10 minted (`CHT-009`–`CHT-018`); compound form `16`+`CHT`; no sibling reuse; in-source markers found for `CHT-001/003/004/006`; provenance claim partially reproducible (`VAL-CHT-001`) |
| 8. Shared findings template | yes | 7 front-matter fields present and honest (`phase`, `phase_name`, `id_prefix`, `mode`, `report_status`, `severity_taxonomy` resolves, `code_ref` matches HEAD); per-finding fields present on 10/10; no `Status` field; index sorted by severity; evidence fences present; required sections present; no Zone field in the resolving template |
| 9. Input rests on its own declared blocks | yes | 10/10 map to blocks 1–4 (declared-field inventory, measures/dimensions, per-type derivation, filter binding) and appendices A–C; support is independent static proof, not a passing check; the phase's "runtime evidence" line and its static/observed evidence-class clause conflict (recorded below), not a finding |
| 10. Report as artefact | yes | tally 10 = 8 in place + 2 adjusted; identifiers preserved; `CHT` and `VAL-CHT` tables separate; every mandated field present; 0 unsettled claims recorded as confirmed; evidence class labelled static throughout |
| 11. Shared angles defined once | yes | phase 16 binds neither shared angle; the vacuous-control angle is applied substantively (block 2); the cross-resource side-effect angle is not bound here; no binding drift to record |

### Appendix C — residual limits

- **No runtime observation.** The input's session could not execute shell; this pass re-derived every claim
  statically from the working tree and labels each `Checked: static`. No `pytest`, `vitest`, `ruff`, `mypy`,
  `npm`, browser or Docker run was performed, so no finding is upgraded to an observed result.
- **`CHT-011`'s storage-order claim is a static inference.** PostgreSQL JSONB's length-then-bytewise key
  ordering and the resulting `graph.metrics[0]` pick were not observed in a live response; the code path
  (single-column resolution + post-alias served names) is confirmed statically.
- **The phase's own evidence rule is stricter than phase 99's.** Phase 16's Report Output says "every finding
  needs runtime evidence"; phase 99 accepts "a static proof that a stated property does not hold". The input
  used static proofs and disclosed the limit; this is recorded as a tension, not a defect.
- **Sibling reports were compared for contested claims only.** The fifteen raw reports and prior validated
  reports were searched for the subjects of these ten findings; their own claims were not re-audited.
- **No file was modified except this validated report.** No source, test, documentation, `.kilo`, `.agents` or
  `.codex` file and not the raw findings report was edited.
