---
id: dashboards-managed-query-api
domain: dashboards
tags:
  - dashboards
  - managed-packages
  - package-query
  - coverage
  - data-invalidation
related:
  - dashboards-api
  - dashboard-configuration-api
  - schema-processing
  - enums
  - error-format
---

# Managed Dashboard Query API

## Purpose

The managed package-query surface for every product dashboard, which is bound
to a trusted package definition, plus the operational consequence of a
data-invalidating package upgrade. Dashboard creation is template-only; an
unbound row fails closed in the product view, and the legacy aggregate read was
retired. The package-query operation is the single data read. The retired
`DASHBOARD_PACKAGE_QUERY_REQUIRED` code remains vocabulary for shared internal
guards and is not emitted by a live HTTP route.

## Main Concepts

- **One generation per response.** Every chart and option page belongs to one
  coherent `REPEATABLE READ` snapshot of the activated definition and published
  data state.
- **Source facts are the counting unit.** Coverage counts measure source facts,
  the same unit the worker stores in `__mkobi_coverage.eligible_facts`.
- **A data-invalidating upgrade withdraws the old data.** Moving the processor
  version changes `data_contract_fingerprint`; the old aggregates are not served
  until they are reset and re-imported.

## Endpoint

Every product dashboard carries an activated `dashboard.config.package_binding`
and uses this server-calculated API. The legacy `GET /data/aggregated` read was
retired and answers `404`. Charts, contextual options, resource definition, and
published data state belong to one fresh `REPEATABLE READ` snapshot. A concurrent
publish or clear cannot interleave with that calculation. SQL applies allowlisted
filters, display-group folding, and additive reductions; the service calculates
shares, duration-family ratios, AWW, and population means from bounded, complete
typed inputs. Clients format these supplied values.

See [Dashboards API → Data Access Pattern](dashboards-api.md#data-access-pattern)
for the managed-only read and write paths.

### 33. Calculate Managed Dashboard Charts and Contextual Options

| Attribute | Value |
| --- | --- |
| **Method** | `POST` |
| **Path** | `/api/v1/dashboards/{dashboard_id}/package-query` |
| **Path parameter** | `dashboard_id`: UUID |
| **Auth level** | Authenticated actor with active `VIEW`, rechecked inside the snapshot by `ManagedDashboardGuard` |

Only the actor UUID is taken from the authentication session; this operation
neither reads nor commits that session's transaction. Every frozen
chart-to-stored-graph key must resolve to a graph row owned by this dashboard
inside the snapshot, including for options-only requests. **Several charts may
share one stored graph**: a chart declares the local `stored_graph` key it
publishes into, so two charts resolve to the same row whenever their graph type,
dimensions, measures and orientation agree, and the read verifies a shared row by
identity instead of expecting one row per chart. The shipped Theiss definition
resolves its eleven charts to eight stored graph rows. A share whose row
disagrees with either chart's declaration is refused; the mechanism and its
fingerprint boundary are in
[ADR-006](../90-adr/adr-006-graph-identity-and-shared-host-graphs.md).

**Request body** (`DashboardPackageQueryRequest`, closed and frozen):

The activated package selects V1 or V2 semantics. A package declaring the
`entity_scope_v2` capability requires a non-null `entity_scope` on every request,
including options-only discovery. Omit the legacy `category`, `advertisers`,
`display_brands` and `active_week_threshold` fields entirely for V2: explicitly
sending even their empty/default values is refused with 422. A V1 package refuses
the presence of `entity_scope`, including explicit `null`.

| Field | Type | Default | Description |
| --- | --- | --- | --- |
| `chart_ids` | `list[str] \| null` | `null` | `null` = all charts; `[]` = options only; duplicate IDs refused (422). Max 64. |
| `measure` | `str \| null` | `null` | Resource measure ID; resolves to the resource default. |
| `audience` | `str \| null` | `null` | Required when any chart is requested. |
| `category` | `str \| null` | `null` | Row category filter. |
| `advertisers` | `list[str]` | `[]` | Advertiser membership filter. Max 10,000. |
| `date_interval` | `QueryDateInterval \| null` | `null` | Inclusive `{start, end}`; reversed dates refused (422). Constrains V2 G11; V1 G11 retains its business-clock ISO window. |
| `display_brands` | `list[str]` | `[]` | Selected brands retain distinct identities; other brands pool into `OTHERS`. Max 10,000. |
| `profile_year` | `int \| null` | `null` | Single-year V2 structure year for G05–G11 (and V1 G11 compatibility), intersected with the global interval; omitted year resolves to the latest eligible year. V1 G11 ignores it. Retained for existing single-year callers; a `all_profile_years` request must leave it `null`. |
| `all_profile_years` | `bool` | `false` | Requests every available structure year for all requested structure charts in one response (`profile_years` plus chart-order × year-ascending normal `ChartResult`s). Serialized only when `true`; forbidden with `profile_year`, options-only `chart_ids: []`, non-structure charts or `chart_ids: null` resolving to non-structure charts, absent `entity_scope` (V1), or non-empty `options` (422 `VALIDATION_ERROR`). |
| `active_week_threshold` | `float \| null` | `null` | Non-negative scatter qualifying-week threshold; affects the active-week denominator, not eligible observations. |
| `options` | `list[QueryOptionControl]` | `[]` | Contextual option discovery requests. Max 8. |
| `expected_generation` | `ExpectedGeneration \| null` | `null` | Optional stale-client guard. |
| `entity_scope` | `QueryEntityScope \| null` | omitted | Required by V2 packages; selects brand/advertiser mode, category population and named display entities. Forbidden in V1 requests. |

Each option control has `control_id` (1–256 characters), `offset` (≥ 0), and
`limit` (1–200). V2 category/entity controls additionally accept `search`, a
case-insensitive literal substring applied by the server before stable paging.
Other controls refuse the presence of `search`, including explicit `null`.
The compact normalized model JSON, including default fields,
must encode to at most **1,048,576 UTF-8 bytes**; model validation rejects larger
requests with 422. This is a parsed-model bound, independent of raw HTTP-body
formatting and the individual field/count limits.

**V2 entity scope and calculations:**

```json
{"chart_ids":["annual-brand-volume"],"measure":"<resource measure id>","audience":"<accepted audience>","entity_scope":{"dimension_mode":"brand","category_ids":[],"entity_ids":[]},"options":[]}
```

`dimension_mode` is `brand` or `advertiser`. Category values are exact canonical
values from contextual options; entity values are the returned typed ids
(`brand:<value>` or `advertiser:<value>`). Each selection list accepts up to
10,000 values and deduplicates them without changing their spelling. These are
request/work safeguards, not a fixed business limit on displayed competitors.

- Empty categories include all eligible categories. Empty entity selection shows
  every eligible real entity. Explicit entity selection keeps those names;
  unselected entities remain in market totals and pool into synthetic `others`
  on charts that render a pool. A source entity literally named `OTHERS` keeps its
  real typed identity. Upload never discards the real entities to create this pool.
- G01/G02/G04 rank named entities by selected-measure volume across the global
  interval. G03 ranks by the latest comparable YTD volume and reports its cutoff
  and observed-year windows in `comparable_ytd`. G05–G11 share the selected
  structure-year rank. Ties use stable entity ids; the synthetic pool remains
  separately identified.
- V2 G11 returns `profile_scatter`, not the V1 two-window endpoints. Its point has
  `group`, `total_rating`, `observed_weeks` and `aww`. X counts eligible airing
  weeks, including a known zero rating; AWW divides total rating by weeks that
  actually observed the selected rating. An entity with no rated week has no
  point. The centres use all eligible real entities in the effective structure
  interval: mean airing weeks for X and market total rating divided by market
  rated entity-weeks for Y. Selection changes visible named points, not these
  centres. No synthetic Others point is created.
- Missing selected-measure observations remain missing, rather than becoming
  zero. Existing per-chart coverage reports source facts separately from rated
  weeks. The date/profile-year exceptions and G11 endpoint-count descriptions
  below describe the retained V1 path only.

**Generation semantics:**

The optional request guard contains four fields:

```json
{"published_revision":3,"reset_epoch":0,"definition_revision":2,"fingerprint":"sha256-of-resource-snapshot"}
```

All four are compared inside the authorized snapshot. A mismatch returns
`409 DASHBOARD_PACKAGE_GENERATION_CONFLICT`; refetch the whole dashboard under
the new generation. `409 DASHBOARD_PACKAGE_DATA_INCOMPATIBLE` instead requires
reupload of retained data under the activated definition. Neither returns a
partial calculation. The response generation retains all nine fields:
`dashboard_id`, `package_key`, `schema_version`, `version`, `definition_revision`,
`data_contract_fingerprint`, `fingerprint`, `published_revision`, and `reset_epoch`.
See [Conflict Errors](../08-security/error-format.md#errorcode-reference-table).

The only way a read reaches `DASHBOARD_PACKAGE_DATA_INCOMPATIBLE` is an
incompatible published data state: the binding's `data_contract_fingerprint`
differs from the published-contract fingerprint, or the data state is
`reupload_required`. A data-invalidating upgrade produces exactly that state
(see [Operational consequence of a data-invalidating upgrade](#operational-consequence-of-a-data-invalidating-upgrade)
below), so a read issued between the acknowledged apply and the re-import is
refused with this 409 rather than serving stale aggregates.

**Snapshot lifecycle and deadlines:**

`get_dashboard_query_session()` sets `REPEATABLE READ` before the first statement,
shares the existing engine/pool, and rolls back and closes on exit without a commit.
The operation deadline covers connection acquisition, in-snapshot authorization,
all chart/option/coverage queries, cooperative bounded assembly, and normal session
exit. Transaction-local PostgreSQL `statement_timeout` additionally limits each SQL
statement; it alone does not bound cumulative work or Python assembly.

`DATA__MANAGED_QUERY_TIMEOUT_SECONDS` supplies the work budget (default 30 seconds).
Cancellation/rollback/close/draining share **one absolute**
`DATA__MANAGED_QUERY_TEARDOWN_GRACE_SECONDS` allowance (default 3 seconds), which
is never restarted for another cleanup step. Still-owned connections are discarded
when graceful teardown cannot finish; owned work is drained before return. The
supported cooperative paths are bounded by work plus this shared grace; arbitrary
coroutines that suppress cancellation and remote failure modes outside those paths
have no universal finite-completion guarantee. Owned expiry or SQLSTATE `57014`
returns `503 SERVICE_UNAVAILABLE`, without partial results; external cancellation
and existing `AppException` outcomes remain distinct. Setting validation is defined
in [Configuration](../06-backend/configuration.md#environment-variables).

**Response** (`200 OK` — `DashboardPackageQueryResponse`):

| Field | Type | Description |
| --- | --- | --- |
| `generation` | `DashboardQueryGeneration` | One complete generation for every result. |
| `context` | `QueryContext` | Measure vocabulary, controls with their declared `context_slots`, business timezone, and reference date. |
| `charts` | `list[ChartResult]` | Typed rows, comparisons, annotations, V1 scatter endpoints/summaries, V2 `profile_scatter`/`comparable_ytd`, effective scope, optional `metric_coverage`, optional `observed_range`, and the refusal's `output_limit`. |
| `options` | `list[OptionPage]` | Contextual candidates and full selected-value validity. |
| `coverage` | `CoverageMetadata` | Required `coverage` discriminator: `observed_only` range/gap evidence on a chart read, or `uncomputed` on an options-only read. |
| `total_returned_rows` | `int` | Returned rows/points/endpoints across complete charts. |
| `output_limit_reached` | `bool` | Whether any chart was refused by the output budget. |
| `entity_scope` | `QueryEntityScope`, V2 only | The accepted V2 scope; absent from retained V1 responses. |
| `profile_years` | `list[int] \| null` | Optional sorted ascending available structure-year list for an `all_profile_years` response; serialized only when not `null`, absent from responses to ordinary single-year requests. |

A `TypedValue` is either a finite numeric `value` with `reason:null`, or
`value:null` with an explicit reason. Known zero remains numeric zero. Chart
states `complete`, `empty`, `output_limit`, and `unavailable` remain distinct;
see [row statuses](../09-database/enums.md#19-dashboardqueryrowstatus) and
[value reasons](../09-database/enums.md#21-dashboardqueryvaluereason).

**Multi-year structure read (`all_profile_years`) contract:**

- **Available years.** The server reads `profile_years` once on the
  `_market_rank_source` graph under the global structure row context — audience,
  `entity_scope.category_ids`, the display entities' effect on the row scope,
  `date_interval` intersection and measure context — the same row context
  `latest_profile_year` uses. On Theiss this rank graph coincides with the year
  option page's common graph, but availability is defined by the rank-graph
  context and is not a universal equality for arbitrary packages. The list is
  sorted ascending and distinct. When no year is available, `profile_years` is
  `[]` and the response carries one `EMPTY` `ChartResult` per requested
  structure chart with the unbounded structure scope (`profile_year: null`,
  `date_start: null`, `date_end: null`), mirroring the single-year
  `latest_profile_year → None` path.
- **Order and per-year parity.** For a non-empty `profile_years`, `charts`
  contains one ordinary `ChartResult` per requested structure chart per
  available year in deterministic **chart order × year ascending** order (each
  requested chart's years form an ascending block, in requested chart order).
  Repeated `chart_id`s are expected only in this mode; each entry is
  distinguished by `scope.profile_year`. Every entry has the exact payload the
  existing single-year request returns for that chart and year: status, clipped
  `date_start`/`date_end`, groups, rows, segment order, annotations, profile
  scatter points/centres, `metric_coverage` and `observed_range`, including
  empty/absent years, rows-with-zero-rendered-segments years, G05
  duration-family behaviour and G11 per-year scatter/coverage parity. Each
  per-year entry carries its own `observed_range` under that year's clipped
  per-year scope and equals the single-year request's `observed_range` for the
  same chart and year. No new `ChartResult` shape is introduced beyond the
  additive optional per-chart `observed_range` field.
- **Response totals and global coverage.** `total_returned_rows` is the sum over
  all entries; `output_limit_reached` is true when any entry is `output_limit`;
  response-level `coverage` is computed once by the existing
  `_coverage`/`observed_range` and remains audience/global-range evidence, not
  per-year evidence. `generation`, `context` and `entity_scope` are unchanged.
- **Single-pass execution and budget.** The service resolves available years
  once, resolves the per-year scopes from the existing clipping rule, and
  executes each existing reduction once with year-partitioned SQL plus one
  per-year rank statement (`market_entity_rank_by_year`) and the unchanged
  `observed_range`. Statement count is constant in the number of available
  years (no per-year loop or fallback statement). Budget accounting processes
  entries chart order × year ascending with the existing
  `min(max_rows_per_graph, remaining_budget)` rule; a refused entry carries its
  exact `true_row_count`/`output_limit`, consumes no returned-row budget, and
  carries the same `metric_coverage` presence or absence as its single-year
  branch. Years are never silently truncated.
- **Unchanged boundaries.** Single-year `profile_year` and V1 paths keep their
  exact semantics and payloads; options-only requests (`chart_ids: []`) keep
  their existing shape/behaviour and never support `all_profile_years`;
  `all_profile_years` is refused with 422 (`VALIDATION_ERROR`) for
  `profile_year` non-null, options-only, absent `entity_scope`, any non-structure
  requested chart, `chart_ids: null` when the binding includes non-structure
  charts, or non-empty `options`. Missing/unknown chart IDs, control errors,
  duplicate mappings and malformed requests retain their existing 422 cases;
  generation conflicts remain 409 and authorization/snapshot isolation remain
  unchanged.
- **Client response-echo rules.** A client validating an all-years response
  requires `profile_years` to be present, an array of finite integers, sorted
  ascending and distinct (empty permitted). For non-empty `profile_years`, the
  chart sequence must be the requested `chart_ids` repeated per year block in
  chart order × year ascending, with each entry's `scope.profile_year` equal to
  its block year and each per-chart year block ascending. For `profile_years: []`,
  there must be exactly one entry per requested chart id in requested order with
  `scope.profile_year === null` — never zero charts. The existing
  authority/generation/entity-scope/options echo checks apply to both branches,
  and non-all-years requests keep the exact `chart_ids` sequence equality.

**Per-chart metric coverage (`ChartResult.metric_coverage`):**

Each chart result may additionally carry an optional `metric_coverage` object,
omitted from the serialized response when the chart has none (never sent as
`null`). It states how many **source facts** observed the selected measure. This
is a different concept from the response-level `coverage` (`CoverageMetadata`),
which reports only the observed eligible *date range*; both are unchanged in
meaning and coexist.

A refused (`output_limit`) chart on a covered store carries the object only when its
census ran before the count check — the comparable-YTD and entity-scatter
reductions — and it then states that census rather than a fixed zero: a refused
comparable-YTD chart states the comparable-window facts it measured, while the
entity scatter states `measured_facts == 0` because it emits no point. Every other
family attaches coverage on the success path only; its refusal carries no
`metric_coverage` object at all, which is a documented shape rather than a lost
diagnostic. The census also sums the selected measure's observations, and the
profile family derives its census and its missing-dimension counts from one
segment reduction, falling back to the bounded census when no segment rendered.
The `applicable_facts + missing_dimension_facts == observed_facts` invariant holds
on a refusal that carries the object exactly as it does on a complete chart. A
legacy store states no coverage at all: it has none to state, which is the same
rule as the **legacy** state below. Every refusal carries the exact
`true_row_count`, `returned_row_count: 0` and
`unavailable_reason: "output_limit"`.

> **Superseded in part by `PERF-R2`.** The cost justification in the paragraph above — that a
> refusal-path census "would add one or two scans to a read that is already at its budget" — no
> longer decides this shape. Completeness is derived from the reduction's own result wherever
> exact equivalence is proven, and one bounded refusal-path query remains allowed
> ([decision register → Performance and single-pass processing](../00-overview/decision-register.md#performance-and-single-pass-processing)).
> A refusal still makes no completeness claim and keeps its truthful `output_limit`; what a
> chart family attaches on refusal is re-decided against that rule, not against a scan count.
> The field meanings, the three states and the refusal's `true_row_count` are unchanged. The
> `PERF-01` read-path changes implement that rule here: each reduction is counted once, and the
> census is derived from the reduction wherever exact equivalence holds. The statements that
> still read a population separately, with the reason each remains, are listed once in
> [Backend Architecture → Single-pass transformation and derived completeness](../06-backend/architecture.md#single-pass-transformation-and-derived-completeness-perf-r1-perf-r2).

```json
{"strict":true,"observed_facts":120,"applicable_facts":100,"measured_facts":100,
 "missing_dimension_facts":20,"ratio_observed_weeks":null,
 "measures":{"rtg_per_sum":{"observed":64,"available":true}},
 "unavailable_reason":null}
```

| Field | Type | Description |
| --- | --- | --- |
| `strict` | `true` | Always `true` when the object is present; a covered store. |
| `observed_facts` | `int` | The chart's source-fact population (the sum of stored `eligible_facts` for the rows the chart read). |
| `applicable_facts` | `int` | The part of that population the chart's own dimension renders. |
| `measured_facts` | `int` | Source facts behind what the chart emitted, in the same source-fact unit; `measured_facts <= applicable_facts`. For the entity-dimension scatter it is the source-fact population behind the plotted points (`0` when nothing is emitted), never the drawable point count. |
| `missing_dimension_facts` | `int` | Facts the dimension cannot place (for example, a fact without a duration). |
| `ratio_observed_weeks` | `int \| null` | Only where a calculation reports two week counts: observed weeks that also carried the selected measure. |
| `measures` | `map[str, {observed, available}]` | Per measure, the source facts that carried a numeric value. On a duration-family chart (G05 `duration-mix`, whose graph dimension includes `duration_seconds`) `observed` states the **joint pair count** — the source facts that observed *both* members of the raw/standard pair on the chart's own dimension key — not a per-measure marginal, so it is legitimately smaller than the individual marginal observations in the same scope. `available` is true exactly when `observed > 0`. |
| `unavailable_reason` | `DashboardQueryValueReason \| null` | `no_data` when no fact observed the selected measure. |

The unit is the **source fact**, the same unit the worker stores in the row's
`__mkobi_coverage.eligible_facts` (see
[Processing Schema → the reserved coverage object](../09-database/schema-processing.md#the-reserved-metric-coverage-object)).
Two source facts in one chart bucket count twice. The states are total and
disjoint:

- **legacy** — the stored rows predate the reserved coverage object, so the
  chart carries no `metric_coverage` at all and renders with its exact
  pre-coverage payload.
- **covered** — the chart's store carries the reserved coverage and `strict` is
  `true`, so the counts are real.
- **unavailable** — a covered chart whose selected measure no fact observed:
  `unavailable_reason` is `no_data` and the measure's `observed` is `0`. A
  covered store with an empty date window still reports the object this way;
  it is never omitted and never rendered as a fallback to legacy.

A measure observed `0` is unavailable, never a zero. The frontend classifies
these states as complete / source-gap / unavailable and adds a distinct
observed-zero tonal state; see [Frontend Pages → Managed coverage](../07-frontend/pages.md#managed-coverage-affordance).
Counts are measured against `applicable_facts`, so a chart that legitimately
cannot place some facts is measured against what it can show, never against the
whole scope.

**Per-chart observed range (`ChartResult.observed_range`):**

Each chart result carries its own inclusive observed date range under its chart
graph and the full applied `RowScope` (audience, category, entity-scope
categories, advertisers, date bounds and profile year). It is deliberately
separate from the response-level `coverage` (`CoverageMetadata`): that block is
one generation-wide, audience-only range on the first chart's shared graph,
while `observed_range` states the dates the chart itself actually observed. A
consumer **MUST** use `ChartResult.observed_range`, never `CoverageMetadata`, as
the chart cutoff source.

```json
{"coverage":"observed_only","observed_start":"2026-01-01","observed_end":"2026-11-30"}
```

| Field | Type | Description |
| --- | --- | --- |
| `coverage` | `DashboardQueryCoverage` | Required discriminator: `observed_only` states the computed chart bounds; `uncomputed` states no chart calculation was performed and carries no bounds. |
| `observed_start` | `string \| null` | Inclusive first observed civil date (`YYYY-MM-DD`), or `null` when a computed chart observed no date. |
| `observed_end` | `string \| null` | Inclusive last observed civil date (`YYYY-MM-DD`), or `null` when a computed chart observed no date. |

The bounds are inclusive and computed per chart graph and full applied row scope;
on `COMPLETE`, `EMPTY` and `OUTPUT_LIMIT` results the chart attaches the computed
range (an empty or refused chart still states explicit coverage facts; a chart
that observed no date has both bounds `null`, never a zero or invented date).
Within a computed range the two bounds are always both set or both `null`
(serialized with `null` values when no date was observed), and `observed_start`
never follows `observed_end`. `UNCOMPUTED` carries no bounds — both values are
`null` when the object is present — and a legacy payload omits the
`observed_range` field entirely (never `null`). Chart families derive the bounds
inside their own reduction so the chart read stays one statement: annual
totals/shares, comparable YTD totals, weekly current, profile segments and the
legacy weekly scatter's group count carry their scope-wide min/max as window
columns; the profile and entity-scatter empty/refused paths and G11 use the
census bounds read by the same statement. Only the unbounded profile structure
scope with no resolved year or date bounds (including the all-years
no-available-years entry) uses the index-supported bounded row-scope aggregate.
The query-level `CoverageMetadata` contract, counters and options-only
`uncomputed` behaviour are unchanged.

**Completeness rule.** A managed chart result is **complete** when, for the
applied filter scope, `observed_facts == applicable_facts` — every fact in scope
is placeable — and `measured_facts == applicable_facts` — the reduction read
every applicable fact. Completeness is a property of a **non-refused** result: a
chart with `status: output_limit` is never complete, regardless of the coverage
counters it carries; a coverage object whose `measured_facts == applicable_facts`
does not by itself establish completeness; and a completeness statement is
emitted only for a result that is neither refused nor truncated — the coverage
object is diagnostics, never a completeness certificate. A chart whose dimension
cannot place some facts states
`observed_facts = applicable_facts + missing_dimension_facts` instead. A measure
may still be observed fewer times than `applicable_facts` where the deficit is
**source-absent** — the source cell was blank. That residue is a diagnostic
(`measures[m].observed`, `missing_dimension_facts`), not a defect and not a
visible warning: the managed card, the export snapshot and the PDF carry no
`Partial coverage` chip, sentence or line for it (maintainer ruling of
2026-12-10). Facts the dimension cannot place stay machine-readable in
`missing_dimension_facts`. The ordinary (unmanaged) aggregate-read path and its
row-level `Showing N of M` presentation were retired with the Generic dashboard
surfaces; every product dashboard uses this managed contract.

**Complete-result bounds and contextual options:**

The repository counts the complete final SQL grouped relation before transferring
chart rows. It fetches in stable order only if the exact count fits
`min(max_rows_per_graph, remaining_total)`; raw rows, denominator contributors,
and weeks are never capped before complete reductions. Budgets are allocated in
frozen resource-layout order, independent of request chart order. A refused chart
consumes no returned-row budget, so later small charts can still fit.

An `output_limit` result has its exact positive `true_row_count`,
`returned_row_count:0`, and `unavailable_reason:"output_limit"`; `groups`, `rows`,
`comparisons`, `annotations`, `scatter_points`, and `scatter_summaries` are empty.
Prior-week/duration auxiliary reads and typed payload assembly are skipped on
refusal. Empty relations have zero counts and no fabricated annotations. For V1 G11,
the exact count is twice the actual distinct display-group union across both YTD
windows; selected brands absent from both add no endpoints. Successful weekly
transfer is bounded by 53 times that union size per year, with all transferred
weeks pooled before AWW and full-population means are calculated.

**The refusal states its own numbers (`ChartResult.output_limit`).** The limit
bounds **grouped output rows**, not distinct chart series: it is
`min(data.max_rows_per_graph, remaining_budget)` and the service has already
computed it to decide the refusal, so the payload states **that** value — no
extra query, no `DISTINCT` pass, no additional count for the limit itself. The
frontend renders one sentence from
those two typed values, `This chart requires {true_row_count} data points,
exceeding the limit of {series_limit}. Narrow the filters and try again.`, and
shows no coverage statement beside it — once, in the card's status area, with no
repeat in the chart body. The `{series_limit}` token keeps its
approved name and binds to the payload's effective cap `ChartResult.output_limit`
(`min(data.max_rows_per_graph, remaining_budget)`), never a hardcoded number,
while the setting remains `data.max_rows_per_graph`; the cap bounds grouped
output rows, not distinct chart series. The sentence appears only for a real
technical limit: a source-blank gap, a missing or explicit-null value and an
ordinary NULL never produce it. The value is per graph and per response, never a
frontend constant.

V2 G11 instead counts drawable selected real-entity points; wholly unrated
entities do not inflate `true_row_count`. Its full-market centres and
selection-scoped metric coverage remain independent of row transfer/refusal.

Options use exact SQL candidate counts and a stable database ordering; the page
window is a rank predicate over that ordering, so ordering, collation, matching
and paging never run in Python. Selected values are excluded from alternative
candidates; their validity is checked against the complete eligible relation,
independently of the current page. Each control clears its own predicate
(including audience), while retaining other applicable row context; profile year,
display grouping, ratings, and threshold do not remove otherwise eligible options.
Static controls keep their frozen resource values and issue no SQL, and date
bounds use scalar min/max projections. A page is not a complete selection
universe; subsequent pages retain the generation guard. Measures come from the
resource vocabulary.

Data-derived vocabularies that share one option context are served by **one
grouped statement per distinct context**. The grouping key is the rendered
row-predicate identity — `_option_context_key` over the applicable row context —
not a control's identity and not whether its own field was cleared, so two
controls that clear fields the predicate does not render share one statement. On
the shipped seven-control store, `entity_ids` and `profile-year` share a
vocabulary statement — entity selection never restricts option eligibility, and
the option context excludes the year for every control — while `category` and
`audience` each clear the field their predicate renders and have one group each.
The `period` control is answered by the index-supported bounds statement rather
than the grouped vocabulary pass, and `rating` and `dimension_mode` are static and
issue no SQL. An options-only store covering all seven controls is therefore
**four statements: three grouped vocabulary statements plus one bounds statement**,
with no coverage aggregate (tasks 371 and 372). The grouped pass changes statement
shape only: the response fields, counts, ordering, page bounds and authoritative
`validity` are unchanged, and the work deadline and row caps stay as documented
above.

**Required annotation contract and rendering:**

Each `ChartAnnotation` requires `key`, `value:TypedValue`, `kind`, and `dimensions`.
Kinds are `stack_total` and `duration_average`; dimension values are strings,
integers, or null. Numeric dimensions serialize as integers. There is no wire
position field.

| Producer | `kind` | `key` | `dimensions` |
| --- | --- | --- | --- |
| G01 annual bucket | `stack_total` | `stack:year:<year>` | `{"year":<integer>}` |
| G04 ISO bucket | `stack_total` | `stack:iso:<year>:<week>` | `{"iso_year":<integer>,"iso_week":<integer>}` |
| G05 duration Av | `duration_average` | `<group_id>` | `{"group":"<group_id>"}` |

Example elements of `ChartResult.annotations`:

```json
[
  {"key":"stack:year:2026","value":{"value":500.0,"reason":null},"kind":"stack_total","dimensions":{"year":2026}},
  {"key":"stack:iso:2026:53","value":{"value":0.0,"reason":null},"kind":"stack_total","dimensions":{"iso_year":2026,"iso_week":53}},
  {"key":"brand:A","value":{"value":16.0,"reason":null},"kind":"duration_average","dimensions":{"group":"brand:A"}}
]
```

These illustrate separate charts. With `show_totals`, G01/G04 supply exactly one
stack annotation per returned bucket. `segment_labels` uses supplied row
`values.value` for absolute labels or `values.share` for percentages;
`show_duration_average` selects the supplied duration annotation by group.
Clients position and format supplied totals and Av, without adding traces,
recomputing shares/family ratios/AWW/means, or dispatching semantics by chart ID.

**Effective ISO scopes:**

G04 `scope.weekly_periods` contains one `QueryWeekScope` per distinct returned
current ISO bucket, shared across brands. Required fields are `iso_year`,
`iso_week`, `week_start`, `week_end`, `effective_start`, `effective_end`, and
`current_partial_week`. Nullable `prior_start`/`prior_end` are present together
with null `prior_reason`, or both null with `prior_reason:"missing_iso_week"`.
Current dates intersect the selected interval with the full ISO week; the prior
baseline always covers the full matching prior ISO week. For example:

```json
{"iso_year":2026,"iso_week":2,"week_start":"2026-01-05","week_end":"2026-01-11","effective_start":"2026-01-05","effective_end":"2026-01-06","current_partial_week":true,"prior_start":"2025-01-06","prior_end":"2025-01-12","prior_reason":null}
```

V1 G11 ignores general dates and profile year. It uses the server's single business
reference date in `Europe/Podgorica`: current ISO week 1 Monday through that date,
with the prior ISO year through the matching week's Sunday. Scope `date_start`
and `date_end` report those effective current dates; `iso_year`, `iso_week_start`,
and `iso_week_end` report the range. `profile_year` serializes as **null**,
`weekly_periods` as `[]`; `current_partial_week` is false on Sunday. Scope-level
`prior_date_start`/`prior_date_end` follow the same paired-date/reason invariant.
For reference date 2026-12-31, the effective `QueryScope` is:

```json
{
  "audience":"A1","category":null,"advertisers":[],
  "date_start":"2025-12-29","date_end":"2026-12-31","profile_year":null,
  "iso_year":2026,"iso_week_start":1,"iso_week_end":53,
  "current_partial_week":true,"active_week_threshold":10.0,"weekly_periods":[],
  "prior_date_start":null,"prior_date_end":null,"prior_reason":"missing_iso_week"
}
```

An impossible prior ISO week 53 preserves current results but marks G04's matching
prior comparison, or G11's entire prior window/endpoints/summaries, unavailable
with `missing_iso_week`; it never substitutes week 52. A real period with no
observations retains its valid prior dates and null scope reason: G04 uses
`no_prior_data`; G11 uses `no_current_data`/`no_prior_data` for counts and
`no_defined_aww` for undefined AWW. Observed data with zero qualifying weeks has
numeric zero counts and AWW reason `no_qualifying_weeks`, never a point at y=0.
Clients display server periods, reasons, partial flags, and context clock without
reconstructing ISO boundaries. `coverage:observed_only` and a full-week scope do
not establish complete source ingestion.

**Error responses** use [RFC 9457](../08-security/error-format.md):

| Status | Condition | Error code |
| --- | --- | --- |
| `403` | Actor lacks active `VIEW`, or is not an active authorized actor | `PERMISSION_DENIED` |
| `404` | Dashboard absent / mapped graph absent or not owned | `DASHBOARD_NOT_FOUND` / `GRAPH_NOT_FOUND` |
| `409` | Stale expected generation | `DASHBOARD_PACKAGE_GENERATION_CONFLICT` |
| `409` | Retained data incompatible with definition | `DASHBOARD_PACKAGE_DATA_INCOMPATIBLE` |
| `422` | No activated binding; duplicate mapping; unknown chart/control; malformed or oversized normalized request | `VALIDATION_ERROR` |
| `503` | Owned work/grace expiry, SQL timeout, or backend unavailable | `SERVICE_UNAVAILABLE` |

## Interaction and computation contract

This section is an **approved requirement**, shipped by tasks 369–374 and plan
105 (profile-year read/presentation), and benchmarked by task 378, but **not yet
verified compliant**. It records the maintainer rulings of 2026-12-11 and
2026-12-15, kept as
[`DIA-1`](../00-overview/decision-register.md#dashboard-interaction-and-rendering),
[`DIA-2`](../00-overview/decision-register.md#dashboard-interaction-and-rendering),
[`DIA-3`](../00-overview/decision-register.md#dashboard-interaction-and-rendering),
[`DIA-4`](../00-overview/decision-register.md#dashboard-interaction-and-rendering) and
[`DIA-5`](../00-overview/decision-register.md#dashboard-interaction-and-rendering) in
the decision register. The remediation is milestone
[`DAI-01`](../roadmap/r-05-dashboard-interaction-architecture.md#dai-01) (tasks
369–382); the frontend half of the standard is
[Frontend Architecture → Dashboard interaction standard](../07-frontend/architecture.md#dashboard-interaction-standard-normative).
Each subsection separates the approved requirement from the shipped behaviour and
its verification status. Nothing here may be read as verified compliant before
verification task 382 reports it.

### Options-only computation boundary

**Approved requirement.** `chart_ids: []` is the declared options-only mode of this
operation. An options-only read **MUST NOT** perform chart calculation and **MUST
NOT** perform a full-relation coverage calculation; it returns index-supported
observed bounds only, and the exact coverage calculation stays a property of a
chart read. A read that returns chart results keeps computing coverage exactly as
documented above.

**Shipped (tasks 370 and 372).** The boundary is the `chart_ids` guard in
`DashboardQueryService.query`: an options-only request computes no chart result and
pays for no coverage aggregate. The period control still answers from
`_observed_bounds`, whose text `min`/`max` over `dims ->> 'date'` is served by
`idx_aggregated_data_dashboard_graph_date` (the access path, with its EXPLAIN, is
recorded in the [benchmark record](../../.ai/research/dai-01-option-read-benchmark.md)).
A chart request keeps the exact coverage read.

A scoped options-only request names only the controls it needs; the `options` subset
is independent of `chart_ids`:

```json
{"chart_ids":[],"audience":"<accepted audience>","entity_scope":{"dimension_mode":"brand","category_ids":["Cat 1"],"entity_ids":["B01"]},"profile_year":2026,"options":[{"control_id":"period"},{"control_id":"category"}]}
```

Its response carries no chart, one `OptionPage` per requested control, and the
explicit uncomputed coverage block; `generation` and `context` are present in the
real response and omitted here, and the values and counts are illustrative:

```json
{
  "charts": [],
  "options": [
    {"control_id":"period","total_count":2,"offset":0,"limit":100,
     "values":[{"value":"2024-01-01","label":"2024-01-01"},{"value":"2026-12-05","label":"2026-12-05"}],
     "validity":{"control_id":"period","valid":[],"invalid":[]}},
    {"control_id":"category","total_count":9,"offset":0,"limit":100,
     "values":[{"value":"Cat 1","label":"Cat 1"}],
     "validity":{"control_id":"category","valid":["Cat 1"],"invalid":[]}}
  ],
  "coverage": {"coverage":"uncomputed","observed_start":null,"observed_end":null,"observed_date_count":0,"observed_gaps":false},
  "total_returned_rows": 0,
  "output_limit_reached": false,
  "entity_scope": {"dimension_mode":"brand","category_ids":["Cat 1"],"entity_ids":["B01"]}
}
```

The `period` page's two values are the observed inclusive bounds, not a computed
distinct-date count: `observed_date_count` stays `0` because no full-relation
aggregate ran, and the `uncomputed` discriminator — not that `0` — states it.

**Verification.** Task 382 evaluates this boundary. No compliance verdict is
claimed here.

### Explicit uncomputed coverage state

**Approved requirement.** `CoverageMetadata` exposes an explicit state that
separates a value that was **computed** from one that was **not computed**: a
consumer can distinguish an uncomputed value from a computed zero without having
observed the other variant, an uncomputed value is never read or rendered as an
observed zero, a computed observed bound remains reportable beside an uncomputed
full-relation calculation, and a chart read keeps the exact calculation and its
existing fields.

**Shipped encoding (task 372).** The state is the required
`CoverageMetadata.coverage` discriminator, typed by `DashboardQueryCoverage`:

```python
class DashboardQueryCoverage(StrEnum):
    OBSERVED_ONLY = "observed_only"
    UNCOMPUTED = "uncomputed"
```

`CoverageMetadata.coverage` is required at construction, so no payload can inherit a
state it was not given. The response's own default block is
`CoverageMetadata(coverage=DashboardQueryCoverage.UNCOMPUTED)`, so an omitted
`coverage` block serialises as `uncomputed` — never as `observed_only` with zeroed
counters.

| Reader | `coverage` | Serialised block |
| --- | --- | --- |
| Chart read (`chart_ids` non-empty) | `observed_only` | `observed_start`, `observed_end`, the exact `observed_date_count`, and `observed_gaps` |
| Options-only read (`chart_ids: []`) | `uncomputed` | `{"coverage":"uncomputed","observed_start":null,"observed_end":null,"observed_date_count":0,"observed_gaps":false}` |

A consumer **MUST** read `coverage` first. Under `uncomputed` the other fields are
the model's defaults, not measurements of this request: `observed_date_count: 0`
does not mean zero dates were observed, `observed_start: null` is not an empty
range, and no consumer may read or render either as an observed zero. The
discriminator itself is never a zero and the block is never omitted. A chart read
keeps `observed_only` with its exact counters, so a computed observed bound and an
uncomputed full-relation calculation cannot be confused. The frontend draws no
coverage line for `uncomputed`; see
[Frontend Architecture → Options-only computation](../07-frontend/architecture.md#dashboard-interaction-standard-normative).
The vocabulary is also published in
[Database Enums → `DashboardQueryCoverage`](../09-database/enums.md#20-dashboardquerycoverage).

**Verification.** Task 382 owns the compliance verdict; nothing in this subsection
is verified compliant yet.

### Declared option dependencies (`context_slots`)

**Approved requirement.** Filter dependencies are declared by the backend on this
option-control contract and consumed by the client; the client **MUST NOT**
reconstruct or infer filtering semantics locally, and an edit revalidates only the
controls whose declared context changed.

**Shipped field (task 374).** `OptionControl` — the response's
`context.controls[]` entry — carries **`context_slots`**: the request slots that
this control's own option context actually reads. The field is additive on the
option-control wire shape: every control publishes a JSON array of slot names,
`[]` when the control reads no request slot, and its presence changes no option
page, count, ordering, page bound or `validity`.

The slot names are a typed vocabulary, `OptionContextSlot`:

| Member | Wire value |
| --- | --- |
| `AUDIENCE` | `audience` |
| `CATEGORY` | `category` |
| `CATEGORY_IDS` | `category_ids` |
| `ADVERTISERS` | `advertisers` |
| `DISPLAY_BRANDS` | `display_brands` |
| `DATE_INTERVAL` | `date_interval` |
| `DIMENSION_MODE` | `dimension_mode` |
| `ENTITY_IDS` | `entity_ids` |
| `MEASURE` | `measure` |
| `PROFILE_YEAR` | `profile_year` |

The candidate vocabulary is package-shaped: a V2 entity-scope package can carry
`audience`, `category_ids`, `date_interval`, `dimension_mode`, `entity_ids`,
`measure` and `profile_year`; a V1 package has no entity scope and declares over
`audience`, `category`, `advertisers`, `display_brands`, `date_interval`, `measure`
and `profile_year` instead. `category` and `category_ids` both exist so a V1
package's declaration stays truthful.

The server derives each set rather than transcribing it: it evaluates the two
functions the option read executes — the row context `_option_context`, compared
through `_option_context_key`, and the value-expression key `_option_dim_key` —
once per candidate slot, and declares a slot exactly when moving it changes one of
those answers. The control's own slot is excluded by construction. On the shipped
seven-control V2 Theiss store the derivation is:

| Control | `context_slots` |
| --- | --- |
| `category` | `["audience","date_interval"]` |
| `audience` | `["category_ids","date_interval"]` |
| `entity_ids` | `["audience","category_ids","date_interval","dimension_mode"]` |
| `profile-year` | `["audience","category_ids","date_interval"]` |
| `period` | `["audience","category_ids"]` |
| `rating` | `[]` |
| `dimension_mode` | `[]` |

A scoped option read revalidates only the controls whose declared context the edit
changed; an edit that changes no declared slot revalidates no control. The client
builds its invalidation set only from `context_slots`. When a control publishes no
declaration, or names a slot the request shape cannot express, the client treats
**every** slot as read — slow but correct, never stale authority. A dependency the
declaration omits does not exist for the client: the client has no allowlist of its
own and never infers one from a control kind or a template. A dimension-mode edit
therefore revalidates exactly the `entity_ids` control, because its declaration
includes `dimension_mode`, and nothing else. The client behaviour is recorded in
[Frontend Architecture → Dependency declaration](../07-frontend/architecture.md#dashboard-interaction-standard-normative).

**Verification.** Task 382 owns the compliance verdict; the declaration is shipped,
not yet verified compliant.

### Options-only latency target

**Approved requirement.** The target for an options-only read is **200 ms p95** on
the documented harness with representative datasets.

**Shipped measurement (task 378).** The committed harness record is
[`.ai/research/dai-01-option-read-benchmark.md`](../../.ai/research/dai-01-option-read-benchmark.md).
It measures the shipped options-only body (`chart_ids: []`) with all seven controls
of the Theiss store, in-process through `DashboardQueryService.query`, so snapshot
setup, guard authorization, statement execution and assembly are inside the timed
window. **The target is not met.**

| Item | Envelope |
| --- | --- |
| Target | 200 ms p95 |
| Method | Wall clock around one query call; three discarded warm-ups, then 15 measured runs on a warm session factory (shared buffers, prepared statements, package binding); nearest-rank p95 on the ascending sample |
| Dataset | The documented shape at the declared count: 269,892 rows, 1,070 days, 3 audiences, 9 categories, 59 brands |
| Environment | The isolated test stack: PostgreSQL 19.0, `shared_buffers = 128MB`, `work_mem = 4MB`, `max_parallel_workers_per_gather = 2`, 8 CPUs visible to the test-app container |
| Measured | **median 2 576.6 ms, p95 3 303.2 ms** — 16.5× the target at p95, verdict **miss** |
| Residual | One statement: the grouped option-vocabulary scan, 2 245.0 ms of the instrumented 2 576.6 ms run (**87.1 %**); the period-bounds statement is 5.0 ms |

The synthetic dataset is uniform where the real store is uneven; the record's
real-store cross-check shows the same statement dominating. Nothing was tuned,
cached out, dropped or narrowed to reach a different number. The residual is owned
by tasks 339 (index/GIN disposition) and 365 (chart-read capacity and the census
decision); this document cites the measurement and changes neither guarantee.

**Verification status.** Not compliant. Task 382 evaluates the target reproducibly
and reports before/after evidence; until it does, the 200 ms p95 is an approved
target and the measured miss is the shipped behaviour. The pointer and its numbers
live only while the committed benchmark record lives; if that record is retired,
this envelope retires with it.

### Profile-year structure read and client-side switch (`DIA-5`)

**Approved requirement.** The profile-year commit remains the one declared chart
lifecycle event that promotes its own applied slot immediately without Apply and
built from `applied`. A V2 structure chart read MUST request every available
structure year once (`all_profile_years: true`, no `profile_year`) under a
structure query key that excludes the year; after that payload is loaded a year
change MUST select the selected year's structure slice from the cached response
with zero HTTP and database reads while production `context_slots` declarations
exclude `profile_year`. The `DIA-2` fail-safe for absent/unsupported declarations
may dispatch an options-only read on a year change but MUST never dispatch a
chart read. The year control state MUST paint before the structure chart
presentation swap, which runs behind a real after-paint boundary and redraws only
the structure charts; market charts and unchanged cards stay untouched. The raw
all-years response remains the retention/query-identity object while every
chart-facing consumer (`results`, `segments`/paired geometry, export capture and
year evidence) reads the memoized presented-year projection. Export capture
identity keys on capture content rather than `applied`, and PDF snapshot/planner
work runs on press, not render.

**Shipped (plan 105).** `managedDashboardApi.ts` emits the all-years structure
body and validates the response echo; `managedDashboardStructureYear.ts` owns
year availability, active-year resolution and the memoized projection;
`ManagedDashboardView.tsx` derives chart request identities from the main-filter
projection and reserves the raw response for retention/generation/context/options/
coverage/query identity; `usePostPaintYearReveal.ts` implements the double-frame
after-paint reveal with coalescing, cancellation, sync precedence and hidden-tab
waiting; `managedDashboardExportSnapshot.ts` exposes the shared cheap inspection
used by `captureManagedExportSnapshot` and the lazy PDF action; and
`ManagedChartCard`/`useManagedChartPngAction` use the stable
`readExportCapture`/`exportCaptureReady` seam. Single-year `profile_year`, V1 and
options-only semantics are unchanged.

**Qualification and verification.** Zero requests on a year switch holds under
the production declarations (every shipped V2 control excludes `profile_year`
from `context_slots`); the fail-safe missing-declaration case is documented in
`DIA-5` and covered by the interaction contract suite. Task 382 owns the
compliance verdict; this subsection records shipped behaviour and approved
requirements, not verified compliance.

---

## Measured read envelope

The full eleven-chart managed read was measured on the pinned environment — the app
and the database each at 1 vCPU and 1 GiB, the database on the PostgreSQL 19 image
defaults (`shared_buffers` 128 MB, `work_mem` 4 MB, `maintenance_work_mem` 64 MB,
`effective_cache_size` 4 GB, `max_parallel_workers_per_gather` 2,
`random_page_cost` 4, `jit off`), and every read-path setting at its shipped
default — against the same campaign workload and audience at three source volumes,
re-ingested between the pre-change baseline and the post-change sets; the two
dashboard identities therefore hold identical row and fact counts, and comparing
across them compares the same workload rather than the same stored row:

| Source volume | Stored rows | Change set | Host | Outcome | Elapsed |
| --- | --- | --- | --- | --- | --- |
| 1× | 677,349 (886,198 source facts) | shipped change set, `773cfa77` (`retake-1x`) | contended: foreign frontend 52–64 %, rq-worker 24–54 % CPU | completes; 3,303 rows; every chart complete | 5 runs, 2.96–5.98 s, median 4.10 s |
| 3× | 2,032,047 | pre-change baseline, `41cd01c4` (`SUMMARY.md`, `volume/3x/runs.json`) | quieter host | completes; every chart complete | 22.95–24.61 s, median 23.73 s |
| 3× | 2,032,047 | shipped change set, `773cfa77` (`final-3x`) | contended: same foreign projects; no per-run stats log for this set | completes under the 600 s diagnostic deadline; 2 of 3 runs inside the 30 s budget | 22.26 / 29.36 / 61.88 s, median 29.36 s |
| 10× | 6,773,490 | shipped change set, `773cfa77` (`retake-10x-503` at the budget, `retake-10x` lifted) | contended: same foreign load (per-run stats captured) | **refused** at the budget in 3/3 runs; completes under the 900 s diagnostic deadline with it lifted | 30.03 / 30.10 / 30.05 s at the budget; 70.36 / 90.76 / 105.79 s lifted |

**The 10× full-dashboard requirement remains in force and is not met.** Ten times the
representative volume is the accepted target for the full managed read; nothing in
this section narrows, replaces or withdraws it. At that volume the read does not
complete inside the 30-second work budget
(`DATA__MANAGED_QUERY_TIMEOUT_SECONDS`): all three runs refused with `503` between
30.03 s and 30.10 s and returned no partial result, and with the deadline lifted the
same read took 70.36, 90.76 and 105.79 s — 2.3 to 3.5 times the budget. The 1× and 3×
rows measure headroom against that same budget and neither raise nor lower the target.
On the shipped change set, 1× finishes in 2.96–5.98 s, and 3× finishes in 22.26, 29.36
and 61.88 s: its median leaves 0.64 s of headroom and its slowest run would refuse at
the budget, having been measured under a 600-second diagnostic deadline. Every row
names the set it was measured on, and per-run host telemetry exists for the 1× and 10×
retakes and the `r2-*` refusal sets, while the post-change 3× set is the one inferred
from the shared host rather than recorded per run. The ruling and its evidence are
recorded in the decision register row
[`TRR-R9`](../00-overview/decision-register.md#capacity-and-admission).

**Series growth is refused, not completed.** At 1×, 3× and 10× source volume a chart
whose grouped series exceed the effective cap
(`min(data.max_rows_per_graph, remaining_budget)`) returns `status: output_limit` with
the exact `true_row_count` — 6,451 for annual shares and 6,291 for comparable YTD,
identical across the three volumes on the rebuilt stress fixture — `returned_row_count:
0`, `unavailable_reason: "output_limit"`, and `metric_coverage` present, as recorded in
the [capacity report](../../.ai/research/365-managed-read-path-capacity.md); every such
refusal completed inside the timeout. That refusal is the intended product outcome:
the cap bounds what one response may carry, so more series are a refusal and not a
capacity failure that an index or a memory setting could cure.

---

## Operational consequence of a data-invalidating upgrade

The packaged Theiss processor is served at two versions on the same key
`theiss_v1`: version **1** rejects a blank declared numeric cell, version **2**
records it as `null` (a missing observation) while a supplied `0` stays a real
observation. `manifest.json`'s `processor_version` is the single switch and is
currently `2`; both versions remain served by `get_preprocessor("theiss_v1", v)`.

Because `data_contract_fingerprint` folds the processor version, any v1 ↔ v2
transition is **data-invalidating** even though the definition version may be
unchanged. The processor version is one instance of the rule: **any** definition
change that moves `data_contract_fingerprint` — for example the stored-grain
`source_channel` drop recorded in
[ADR-008](../90-adr/adr-008-theiss-row-reduction-grain-and-collapse.md) — is
equally data-invalidating and takes the identical reset-and-re-import path. The
operator sequence is:

1. **Preview.** `POST /api/v1/dashboards/packages/{package_key}/preview` reports
   `requires_acknowledgement: true` when the bound dashboard's
   `data_contract_fingerprint` differs from the installed one. No `apply` commit
   happens on preview.
2. **Apply with acknowledgement.** Without explicit consent the apply is
   **refused with `422 VALIDATION_ERROR`** (`"Data contract changed;
   acknowledge_data_invalidation is required"`). Re-issue the apply with
   `acknowledge_data_invalidation: true`.
3. **The apply invalidates the old data.** An acknowledged apply increments
   `reset_epoch` and sets the data state to `reupload_required`. The previously
   published aggregates are no longer compatible with the definition.
4. **Reads are refused until re-import.** A managed read issued before the
   re-import returns `409 DASHBOARD_PACKAGE_DATA_INCOMPATIBLE`, not stale data.
5. **Perform the documented reset and re-import.** `DELETE /api/v1/dashboards/{id}/data`
   clears the retained data and advances the generation; then re-import through
   the managed ingestion batch. The data state returns to `empty` on clear and
   `compatible` once the new-contract data is published.

The `reset_epoch` in the generation fence means any client holding the previous
generation must refetch; the `409 DASHBOARD_PACKAGE_GENERATION_CONFLICT` path is
the ordinary stale-client response and needs no data repair. Only
`DASHBOARD_PACKAGE_DATA_INCOMPATIBLE` requires the reset-and-re-import step.

> The same transition can be reverted: applying a definition whose processor
> version is `1` invalidates v2 data and requires the same acknowledgement, so a
> rollback follows the identical sequence.

## Cross-References

- [Dashboards API](dashboards-api.md) - Dashboard CRUD, access management, package catalog/apply, and managed-only data access
- [Database Enums](../09-database/enums.md) — `DashboardQueryRowStatus`, `DashboardQueryValueReason`, `DashboardQueryCoverage`
- [Processing Schema](../09-database/schema-processing.md) — the reserved `__mkobi_coverage` object and `aggregated_data`
- [Error Format](../08-security/error-format.md) - `DASHBOARD_PACKAGE_GENERATION_CONFLICT`, `DASHBOARD_PACKAGE_DATA_INCOMPATIBLE` and the retained `DASHBOARD_PACKAGE_QUERY_REQUIRED` vocabulary
- [Configuration](../06-backend/configuration.md) — managed-query work deadline and shared teardown-grace settings
