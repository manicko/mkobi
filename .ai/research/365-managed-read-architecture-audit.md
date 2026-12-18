# 365 - Managed read architecture audit

- **Task:** `365` ("Audit Managed read-path Single Pass behavior"), `type: audit`, `status: pending` before this report, milestone `TRR-02`, objectives `OBJ-007`, `OBJ-011`, `depends_on: []`, `executor: DeepSeek`, source findings `[PERF-01, OI-3, F-11, V-3, V-4, V-9]`.
- **Observed revision:** `f69a3946c069deb035d7f2baa3cd28fe4ef8993c` (branch `worktree/mkobi-tidy-squid-5ef10521`); source code is unchanged from the audit baseline `c6e8a64b87b318da44f37f9047d150625e93123a` (the two intervening commits are planning/batch bookkeeping only).
- **Date:** 2026-12-18.
- **Scope and method:** read-only source inspection, static compilation of the real repository query builders with stub rows, and in-memory execution of the real `DashboardQueryService` chart dispatch with a spy repository. No production code, tests, schema, indexes, limits/timeouts or documentation were changed. No Docker, application server, PostgreSQL, Redis, browser or load campaign was started. `tests_to_run: []`.
- **Historical materials:** the superseded plan 96 and old report `.ai/research/365-managed-read-path-capacity.md` were not used as current evidence. The old report's claims were checked against HEAD and are not inherited: see [§7](#7-historical-report-contradictions-and-dead-helpers).
- **Deliverable:** this report only, at `.ai/research/365-managed-read-architecture-audit.md`.

## 0. Verdict summary

| Question | Verdict | Basis |
| --- | --- | --- |
| Record-level audit verdict (`research_verdict`) | **`go`** | The read-only audit is complete; all material findings are disposed in [§8](#8-material-findings-and-residual-dispositions). No dependent requirement needs amendment: `362` remains blocked on its external/PO condition and is not weakened or edited; no new task is created. |
| **Architecture verdict** (current Managed read vs Single Pass and delivered `PERF-01`) | **`go` with named architecture residuals** | The delivered single-execution reduction shape, bucket/segment-derived census and options batching are present and verified at `f69a3946`. Two separate-census residuals remain: comparable YTD (`G03`) re-reads its scope for census after totals, and duration profile (`G05`) re-reads scope census + missing-dimension facts even when the segment reduction already returned `segments[0].scope`. Dead fused/dead coverage helpers remain with no caller. These are recorded as decisions for a later change proposal, not implemented here. |
| **Throughput verdict** (10x/30 s capacity programme) | **Not established / unverified** | No load campaign was run and none is authorized by this audit. Historical 10x runs reported **70.36 s best / 90.76 s median** with an extended deadline and **`503` in 3/3 runs** under the 30 s ceiling; the 30 s server ceiling is not a benchmark target for this audit and historical timings do not establish the current performance claim. `362` retains the capacity verification gate. A structural guard cannot clear it. Request PO disposition of the still-unmet programme — see [§6](#6-throughput-verdict-and-po-disposition). |

## 1. Read trace and present transformations

### 1.1 Request flow

1. `DashboardQueryService.query` (`src/mkobi/services/dashboard_query_service.py:641-669`) sets one request-wide deadline (`asyncio.get_running_loop().time() + self.timeout_seconds`) and owns `DashboardQuerySessionOwnership` with `teardown_grace_seconds`; the snapshot task is `_run_snapshot`, awaited/drained by `_await_snapshot`/`_drain_snapshot` (`671-766`).
2. `_run_snapshot` (`671-692`) enters the one session context, calls `_install_timeout` (`768-776`) which executes `SELECT set_config('statement_timeout', '<timeout_seconds>000ms', true)` transaction-locally, then `_query_in_snapshot`.
3. `_query_in_snapshot` (`778-960`):
   - re-authorizes the actor for `VIEW` (`guard.authorize`), scalar-loads the `Dashboard` with `raiseload('*')`, validates the package binding and readable state, compares `expected_generation` (`788-806`);
   - resolves requested chart ids in frozen resource order (`_resolve_chart_ids` `1188-1203`, `_ordered_chart_ids` `1273-1283`) and verifies chart runtime ownership against the stored `Graph` row in one select (`_verify_graph_ownership` `1205-1271`);
   - builds `scope_base` from request audience/category/advertisers/date interval/display_brands/entity_scope (`_base_scope` `1414-1428`) and per-chart scope (`_chart_scope` `1430-1448`);
   - for a V2 `entity_scope` request, may resolve `structure_scope` for the selected `profile_year` (or `latest_profile_year`) and computes market/structure rank maps via `market_entity_rank` or `market_entity_rank_by_year` (`841-899`, `1090-1118`, `1174-1186`);
   - iterates `ordered_ids` and calls `_chart_result` (`903-931`, dispatch `1463-1552`), which routes by package-declared chart contract (not by Theiss code/title):
     - `period == comparable_ytd` -> `_comparable_ytd_chart`;
     - `is_observed_scatter` -> `_profile_scatter_chart` (requires `structure_scope`);
     - `period in _PROFILE_PERIODS` (`profile_year`) -> `_profile_chart`;
     - `period == current_iso_ytd` -> `_scatter_chart` (legacy scatter path);
     - `period == iso_week_previous_year` -> `_weekly_chart`;
     - otherwise -> `_annual_chart` (which branches shares by denominator).
   - after charts, `_option_pages` (`933-935`, `3409-3506`) runs requested contextual option controls; then `_coverage` (`942-946`) runs only when `requested_chart_ids` is non-empty; an options-only request (`chart_ids: []`) states `CoverageMetadata(coverage=UNCOMPUTED)` and executes no coverage aggregate (the task-372 guard at `936-945`).
4. The response is assembled in one `DashboardPackageQueryResponse` (`948-958`) with chart results, options, query-level coverage, total returned rows, `output_limit_reached`, entity scope and profile years.

### 1.2 Stored transformations versus read transformations

- **Write side:** `src/mkobi/data/processing/package_batch.py` remains the one upload-member preparation path; stored `aggregated_data` rows carry `dims`, `metrics` and the reserved `__mkobi_coverage` object (`eligible_facts`, per-measure `observed`, family joint pair counts/sums). The read path does not transform source rows; it reduces stored JSONB aggregates in SQL.
- **Read side shared filter/relation:** `DashboardQueryRepository.row_conditions` (`src/mkobi/db/repositories/dashboard_query_repo.py:453-520`) builds one predicate from `dashboard_id`, `graph_id`, audience literal key, category, entity category ids, advertisers, typed date bounds and the implied ISO-text date bounds; `_filtered_relation` (`575-607`) materializes `typed_date`, `group_kind`, `group_value`, `measure_value`, `row_covered` and optional extra columns once in a subquery. `_group_kind_column` / `_group_value_column` implement selected-brand versus pooled `OTHERS` grouping (`522-564`).
- **One execution per reduction:** `_count_and_fetch` (`691-738`) wraps a complete grouped relation with `count(*) OVER ()` (or a custom filtered window total) and `LIMIT budget + 1`; the same statement states the bounded page and exact total, so no separate `SELECT count(*)` follows. `keep_refused=True` retains the bounded rows on refusal to read scope-wide observed bounds; `_scope_bounds` (`171-179`) reads them.
- **Window totals used across reductions:** annual totals/shares (`848-968`), comparable YTD totals (`987-1069`), weekly current (`1133-1214`), profile segments and segment-by-year (`1417-1587`), profile scatter and scatter-by-year (`2693-2854`), and market rank (`740-846`) all carry their exact total (or bounded rank total) in the same execution. `profile_scatter` additionally carries the whole-scope market tuple and selected-scope population/observed pair as window columns (`2605-2659`, `2693-2776`).
- **Refusal construction:** `DashboardQueryService._finalize` (`3255-3395`) computes `true_count = count_override if not None else len(rows)` and `budget = min(max_rows_per_graph, remaining_budget)`. A zero count yields `EMPTY`; `true_count > budget` yields `OUTPUT_LIMIT` with `returned_row_count: 0`, `unavailable_reason: OUTPUT_LIMIT`, `output_limit: budget`, no payload rows/points, and whatever `metric_coverage`/`observed_range` the caller already computed. Complete charts return `true_row_count = returned_row_count = true_count` and typed rows/annotations/scatter metadata.

## 2. Per-family map: reductions, census, missing-dimension and refusal paths

The following table is the answer to acceptance criterion 1. Statement counts are repository calls per chart (before fixed request-level auth/graph-ownership/rank reads); the next section lists the exact service-call sequence witnessed for each row.

| Chart family (Theiss codes) | Service path and reduction | Coverage / census / missing statements (present behaviour) | `output_limit` path (budget one row below true count) | Attribution of each separate statement |
| --- | --- | --- | --- | --- |
| **Annual totals** (`G01`) | `_annual_chart` (`1692-1809`) -> `annual_totals` (`848-903`) on `annual_relation`; one statement with `count(*) OVER ()`, `bucket_facts`, per-bucket observed count and scope observed bounds. | On non-empty buckets `_bucket_facts` (`273-316`) sums per-bucket facts; **no `_census` statement**. Empty buckets fall back to `_census` -> `scope_census` (`1974-2035`), and `scope_census` uses `_graph_is_covered` (`2151-2179`) only when its aggregate read zero rows (plus the bounded `LIMIT 1` probe). | `count > budget` returns `_finalize` immediately with `count_override=count`, `observed_range` from the reduction bounds and **no `metric_coverage`**. Witness: `['annual_totals']`. | Derived bucket census is exact because `annual_relation` groups the complete `row_conditions` scope by its display keys (`645-689`); no second scan on the normal success path. Empty-window fallback is one bounded census + optional probe: exactness need to distinguish covered-store-empty from legacy store. |
| **Annual shares** (`G02`) | `_annual_chart` (`1708-1753`) -> `annual_shares` (`905-968`); one `_count_and_fetch` statement adds year totals (`SUM(total) OVER (PARTITION BY year)`), year observed counts and scope bounds over the annual relation. | Buckets are `share.coverage` / `share.denominator`; `_bucket_facts` sums them; **no census** on non-empty success; empty fallback same as G01. | Refusal returns at `1713-1725` with `count_override=count`, `observed_range`, **no `metric_coverage`**; one statement. | One statement carries numerator, year denominator, observed counts and scope bounds; no separate denominator reduction. |
| **Comparable YTD** (`G03`) | `_comparable_ytd_chart` (`1556-1690`): `comparable_ytd_bounds` (`970-985`) discovers earliest/cutoff; `comparable_ytd_totals` (`987-1069`) reduces `group by year/group` with `count(*) OVER ()` and per-year + scope observed bounds; then `comparable_ytd_census` (`1071-1129`) runs its own aggregate over the same window predicate (with possible `_graph_is_covered` fallback when it reads no rows). | Coverage is built from the census **before** the count check (`1595-1615`) using `_measure_coverage`; it is present on both complete and refused results. `comparable_ytd_census` reads `eligible_facts`, the selected measure's observed count and coverage flag, with month/day cutoff predicate. | `count > budget` returns at `1619-1632` with `count_override`, census-derived `metric_coverage` and observed bounds. Witness: `['comparable_ytd_bounds','comparable_ytd_totals','comparable_ytd_census']` on both complete and refusal. | **Bounds** is an exactness/discovery need when the request date interval is absent (it supplies `first_year`/cutoff); it scans the scope once. **Totals** is the result reduction and already carries scope-wide observed date bounds. **Census** is a separate full-scope aggregate because totals does not currently project per-bucket `eligible_facts`/observed sums; it re-reads the same rows for population/observed counts and is the source of pre-count refusal coverage. This is a **residual duplicate scan** (see finding `A-365-G03-CENSUS`). |
| **Weekly comparison** (`G04`) | `_weekly_chart` (`1813-1943`): `weekly_current` (`1133-1214`) groups by ISO year/week/group with `count(*) OVER ()`, bucket facts, observed counts and scope bounds; then `weekly_prior` (`1216-1260`) runs a separate statement for requested prior ISO `(year, week)` pairs with its own `prior_scope` (does not inherit current date bounds, clears entity ids). | Non-empty current buckets derive census via `_bucket_facts`; **no separate census** on success. `weekly_prior` returns only totals, not coverage counts. Empty current (`count == 0`) skips prior pairs (empty list) and falls back `_bucket_facts -> _census` (one census plus optional probe). | Refusal returns at `1831-1843` after `weekly_current` only, with observed bounds and **no `metric_coverage`**; witness `['weekly_current']`. | **Current** is one reduction with derived census. **Prior** is a distinct predicate/window required for prior-year comparison values (exactness need; one extra scan, not a duplicate of the current relation). Success = 2 statements; refusal = 1; empty = current + census fallback. |
| **Duration profile** (`G05`) | `_profile_chart` (`1958-2066`): `profile_segments` (`1417-1487`) uses `_profile_segments_relation` (`1264-1415`) with the retained null-segment row, complete-scope window columns and filtered `count(*).FILTER(segment IS NOT NULL) OVER ()` total; when `chart.show_duration_average` and segments exist, `duration_family_totals` (`1771-1807`) runs a separate grouped pair statement limited by the distinct-group budget; when segments exist, the pair ratio supplies duration annotations. | `_profile_scope` (`2175-2222`) for `show_duration_average` **always** calls `_census` (`236-270`) -> `scope_census`, plus `_missing_segment_facts` (`2224-2252`) -> `group_missing_dimension_facts` (`1632-1661`), even when `segments[0].scope` (`_segment_scope`, `3095-3113`) already carries exact `facts`, covered facts, missing facts and observed bounds from the same complete `profile_segments` relation. `scope_census` may add the bounded graph probe when zero rows are read. | Refusal returns at `2015-2028` after `profile_segments` only, with observed bounds and **no `metric_coverage`**; witness `['profile_segments']`. No duration or census statement follows refusal. | **Segment reduction** is the one row/segment result. **Duration family** is a separate group-level pair reduction over the complete scope, limited to the accepted page's distinct group count; required for the joined raw/standard family average including families whose group facts are null-duration, because the segment grouping key differs (segment vs group). **Census + missing** are separately executed full-scope scans even when the segment reduction's `segments[0].scope` already holds the same exact values; the docstring's limit-bounded-family reason explains why a bucket-sum from `duration_family_totals` alone cannot close the population, but it does not change that `_profile_scope` ignores `segments[0].scope` for G05. This is a **demonstrated duplicate operation** when segments render (`A-365-G05-CENSUS`); empty-scope fallback needs a census (and missing is then `census.facts`/zero per branch). |
| **Profile shares** (`G06`-`G10`) | `_profile_chart` (`1958-2066`) -> `profile_segments` (`1417-1487`) only; same retained-null segment reduction and scope windows as G05 but `show_duration_average=False`, so no `duration_family_totals`. | `_profile_scope` (`2211-2222`) derives `facts`/`covered_facts`/`store_covered` from `segments[0].scope.missing_facts` etc when a segment rendered; **no `scope_census` and no `group_missing_dimension_facts`**. If no segment rendered (`segments == []`), it falls back to `_census` (`scope_census`, plus optional graph probe) and reports `missing = census.facts`. | Refusal returns at `2015-2028` after `profile_segments` only, no coverage; witness for `G07` = `['profile_segments']`. | The segment reduction is the single reduction for G06-G10; coverage and missing facts are derived from its retained-null row and group windows (`1264-1415`; tests `test_dashboard_query_coverage.py:1725-1749`). Only whole-null/empty scope needs the bounded census fallback. |
| **Observed entity scatter** (`G11`) | `_profile_scatter_chart` (`2791-2853`) -> `profile_scatter` (`2693-2776`) when `scope.date_start` is set; `_profile_scatter_entities`/`_profile_scatter_windowed` (`2510-2659`) build per-entity weekly facts and window market/scoped totals; one `LIMIT budget+1` statement returns count, market tuple and bounded points. | After the scatter statement (or with zero count when no date window), `_census` (`2843`) always runs `scope_census`; scatter refusal/complete coverage is built from the census (`_scatter_coverage` `484-525` / `_measure_coverage` `2894-2902`, `2968-2973`). | `count > budget` returns inside `_scatter_result` (`2883-2904`) with pre-count `metric_coverage` derived from `scoped_facts`/`scoped_observed`/census; `measured_facts` is 0 for a refusal because no point is emitted. Witness `['profile_scatter','scope_census']` both complete and refusal; coverage present on refusal (`observed=5, measured=0, measures observed=4`). | **Scatter reduction** combines count, market centres and page in one statement. **Census** is a separate scan of the same base-scope rows; it is an exactness need under the current statement shape because the scatter's `scoped_facts` is selected-entity-visible population while census covers the complete base scope (selected/unselected facts, unrated entities) and supplies `store_covered` for legacy state. Pre-count refusal coverage is attached by contract (`_PRE_COUNT_CENSUS_FAMILIES={'G03','G11'}`); current scan is residual work for any future fusion, not a result duplication. |
| **Legacy scatter** (`_scatter_chart`, not reached by Theiss 2.0 at HEAD) | `_scatter_chart` (`2977-3105`): `scatter_group_count` (`2870-2918`) one union-window distinct-count + bounds statement; then `scatter_weekly` (`2968-3032`) current and prior window statements, then `scatter_window_census` (`2920-2966`). | Coverage is `_weekly_scatter_coverage` (`528-557`) from `scatter_window_census`; empty count or refusal returns before weekly/census. | `count==0 or count>budget` returns after `scatter_group_count` only (`3031-3043`), no coverage; witness statement shapes captured for each helper; not exercised by Theiss package because G11 is `is_observed_scatter`. | Complete = 4 statements (or 3 when week-53 prior window is absent); union-window group count, two weekly windows (distinct current/prior predicates) and union-window census each scan the scope; recorded for future templates, not a current Theiss chart. |
| **All-profile-years structure read** (`G05`-`G10`, `G11`) | `_all_profile_years_results` (`2337-2444`): `profile_years` (`1884-1911`) one statement to discover years; `market_entity_rank_by_year` (`772-846`) one statement shared across charts; `_all_profile_chart_years` (`2446-2683`) one `profile_segments_by_year` (`1489-1587`) per non-scatter chart, plus G05-only `duration_family_totals_by_year` (`1809-1862`), `scope_census_by_year` (`2037-2075`), `group_missing_dimension_facts_by_year` (`1663-1689`), all year-partitioned single executions; `_all_profile_scatter_years` (`2685-2787`) `profile_scatter_by_year` (`2778-2854`) + `scope_census_by_year` per scatter chart. | G05 uses census/missing statements and `_graph_covered_state` cache (`1120-1132`) once per graph for a year missing from census; G06-G10 derive from segments (or summary `data.scope`); G11 derives coverage from its own census per chart; empty-year fallback `_graph_covered_state` reuses one bounded `graph_is_covered` per graph. | Per-year refusal uses `_profile_result`/`_scatter_result`; G05/G06-G10 refusals omit coverage, G11 refusal carries pre-count coverage; `output_limit` is set when any year refuses; later complete years still assemble within budget. | Statement count is fixed by chart-family count, not year count: witness 3 charts (G05, G07, G11) x 2 years = 9 repo calls, x 1 year = 9 (`profile_years`, `market_entity_rank_by_year`, G05 4, G07 1, G11 2). Full structure set including observed_range is asserted 14 reads in `test_dashboard_query_structure.py:1700-1739`. Separate census per chart is exactness need because each chart has its own stored graph/scope; no cross-chart cache; residual capacity scan count, not duplicate identical result. |
| **Contextual options** | `_option_pages` (`3409-3506`): static controls (`measure`, non-data options, V2 `dimension_mode`) run no SQL; data controls grouped by shared `_option_context_key` (`3580-3621`) are served by one `option_vocabularies` (`2291-2430`) statement per context group using unnest/distinct/`count(*) FILTER`/`row_number`; controls whose `dim_key` is `None` static or `date` are not batched; a `date` control calls `option_page` (`2217-2289`) -> `_observed_bounds` -> `chart_observed_bounds` (`2447-2497`) one statement. | Option vocabularies carry exact `total_count`, page values and selected-value membership in one statement per shared predicate context; `option_page` date uses one bounds statement; no per-control count+page+valid trio remains on the batched path. | Options are read-only lists; no `output_limit` chart refusal; `all_profile_years` validation forbids options (`183-224` in query models). | Grouping is an exactness/identity union: controls with identical rendered row predicate share one scan (`_option_context_key` deliberately excludes `entity_ids`/`dimension_mode` because `row_conditions` never reads them); different predicates keep separate statements. Existing test `test_dashboard_query_options.py:838-921` asserts three vocabulary statements + one bounds statement for the shipped store and no coverage aggregate for options-only. |
| **Query-level coverage** | `_coverage` (`3869-3894`) runs one `observed_range` (`611-641`) over the common first graph of the layout for `request.audience` and the date range min/max/distinct count. | One statement for any request with at least one requested chart; **zero statements** and `UNCOMPUTED` for an options-only request (`chart_ids=[]`) by the explicit task-372 guard (`936-945`). | Not part of chart `output_limit`; query-level coverage always `OBSERVED_ONLY` for chart requests (`3888-3894`). | Exactness need: query-level observed-only coverage spans the audience on the common graph independently of per-chart category/advertiser/date/profile filters and is distinct from each chart's `observed_range`; it is not a duplicate of chart census. Single execution regardless of chart count. |

### 2.1 Fixed request-level reads outside chart reductions

For completeness, the full request path also issues non-reduction reads which the chart-family spy intentionally did not include: `guard.authorize` authorization/access queries (`_query_in_snapshot:785-787`), one scalar `Dashboard` select (`788-793`), one `Graph` ownership select (`1238-1251`), and for V2 `entity_scope` requests optional `latest_profile_year` (`1182-1185`, one `max(year)` scalar), `market_entity_rank` (one windowed rank statement) and `market_entity_rank_by_year` (one per-year ranked statement) (`841-899`, `1090-1118`). These are fixed overheads, not per-chart family reductions. The existing full-request tests count them (`test_dashboard_query_structure.py` reads = 14 for all-profile-years seven-chart structure set including coverage; lines 1734-1739).

## 3. Reproducible bounded local witnesses

Both witnesses are standalone Python 3.13 scripts under `.ai/tmp/365/` (gitignored scratch), run with the repository virtual environment. They import the real production modules, touch no database/socket/Docker/server, and stub only the repository boundary/row results. Their full source and exact output are included in [Appendix A](#appendix-a-witness-scripts-and-exact-outputs); hashes below pin the exact copies that were run.

| Witness | Command | Result | SHA-256 |
| --- | --- | --- | --- |
| Statement shapes | `.venv\Scripts\python.exe .ai\tmp\365\witness_statement_shapes.py` | `STATEMENT_SHAPES_OK`, exit 0; 27 repository methods compiled/executed against fake session, each exactly 1 statement | script `0c966a9738791e138e94eb5fafec6cff9c2d2fe71eecc0b4c806eeb6b7630680`; log `4dc6fb2fea8f0e17af285cb9906f75d6547b4032a4656c9869c74ca1e8e75745` |
| Service flow | `.venv\Scripts\python.exe .ai\tmp\365\witness_service_flow.py` | `SERVICE_FLOW_OK`, exit 0; family call sequences, complete + refusal results, all-profile-years fixed count, null/zero/legacy helpers, defaults, dead-helper call-site scan | script `e900c928da619e48e910612a72f64b4b84cc0498bfb4a38e64e5fff40f970899`; log `b2f7e4a5018184741382a8f68bb38c98971fbf98f353a81f93ceeb0d57765d36` |
| Dead-helper source scan | `git grep -n "_census_coverage\|scope_census_with_missing" -- src tests` | only the service definition line 415, repo method definition line 2077 and interface declaration line 1105; zero call sites | output in [§7](#7-historical-report-contradictions-and-dead-helpers) |

### 3.1 Statement-shape evidence

The statement witness exercises the real `DashboardQueryRepository` builders against a fake session whose `execute/scalar/scalars` compiles each SQLAlchemy statement with the PostgreSQL dialect and returns bounded stub rows. It proves:

- every reduction method issues **exactly one** statement per method call; `_count_and_fetch` reductions contain `count(*) OVER ()` and `LIMIT` (or `count(*) FILTER (WHERE ...) OVER ()` for `profile_segments`), so page + exact total share one execution;
- annual reductions carry `bucket_facts`/`year_total`/`year_observed` and scope bounds; comparable totals carry month cutoff + scope bounds; weekly current carries `bucket_facts`/iso keys; profile segment reduction carries retained-null/group windows (`scope_missing_facts`, `group_rendered`, filtered window total); duration family carries joint pair sums; missing-dimension queries group null segments; census queries sum `eligible_facts` and selected-measure observations;
- profile scatter single statement contains `LIMIT`, `visible_count`, `market_rating`, `scoped_facts`; option vocabulary batch contains `unnest(`, `count(*) FILTER`, `row_number()`, `distinct`; observed range contains `count(distinct`, `min(`, `max(`; `chart_observed_bounds` reads the literal ISO text key `dims ->> 'date'`;
- the dead `scope_census_with_missing` method compiles as one grouped statement but is never called on the live path (also proven by the service-flow AST scan); `_census_coverage` is never called.

### 3.2 Service-flow evidence: sequences, results and refusals

The service-flow witness instantiates the real `DashboardQueryService` with a stub guard and a spy repository loaded with the real Theiss 2.0.0 definition (`load_dashboard_package('theiss')`), then drives `_chart_result`, `_profile_scatter_chart`, `_all_profile_years_results`, `_coverage` and the coverage/refusal helpers directly. Exact observed repository call sequences:

| Case | Repository call sequence | Result/refusal proof |
| --- | --- | --- |
| G01 complete | `annual_totals` | `COMPLETE`, `true_row_count=1`, coverage `observed_facts=5`, `measured_facts=5`, measure observed `4` |
| G01 refusal (budget 1, count 2) | `annual_totals` | `OUTPUT_LIMIT`, `true_row_count=2`, `returned_row_count=0`, `output_limit=1`, reason `OUTPUT_LIMIT`, `metric_coverage=None`, `rows=[]` |
| G02 complete | `annual_shares` | `COMPLETE`, share `0.5`, coverage `observed=5` |
| G03 complete | `comparable_ytd_bounds`, `comparable_ytd_totals`, `comparable_ytd_census` | `COMPLETE`, coverage `observed_facts=5`, `measured_facts=5` |
| G03 refusal | same 3 calls (census runs before limit check) | `OUTPUT_LIMIT`, `metric_coverage` present with `observed_facts=5`, `measured_facts=5` |
| G04 complete | `weekly_current`, `weekly_prior` | `COMPLETE`, prior comparison `40.0`, coverage `observed=5` |
| G04 refusal | `weekly_current` only | `OUTPUT_LIMIT`, coverage `None` |
| G05 complete | `profile_segments`, `duration_family_totals`, `scope_census`, `group_missing_dimension_facts` | `COMPLETE`, duration annotation `20 * 50/100 = 10.0`, coverage `missing_dimension_facts=1`, `applicable_facts=4`; four scans even though the segment scope already carried `facts=5, missing=1` |
| G05 refusal | `profile_segments` only | `OUTPUT_LIMIT`, coverage `None` |
| G07 complete | `profile_segments` only | `COMPLETE`, `missing_dimension_facts=1`, `measured_facts=3` |
| G06/G08/G09/G10 complete | each `profile_segments` only | `COMPLETE`, `missing_dimension_facts=1` on the shared profile-share path |
| G07 refusal | `profile_segments` only | `OUTPUT_LIMIT`, coverage `None` |
| G11 complete | `profile_scatter`, `scope_census` | `COMPLETE`, point `aww=5.0`, coverage `observed_facts=5`, `measured_facts=5`, `ratio_observed_weeks=2`, measure observed `1` |
| G11 refusal | `profile_scatter`, `scope_census` | `OUTPUT_LIMIT`, coverage present `observed_facts=5`, `measures observed=4`, `measured_facts=0` |
| All-profile-years G05+G07+G11, 2 years | `profile_years`, `market_entity_rank_by_year`, `profile_segments_by_year`, `duration_family_totals_by_year`, `scope_census_by_year`, `group_missing_dimension_facts_by_year`, `profile_segments_by_year`, `profile_scatter_by_year`, `scope_census_by_year` (9 calls, all 6 chart-year results `complete`) | fixed count independent of year count; same 9 calls with 1 year |
| All-profile-years empty years | `profile_years`, `chart_observed_bounds` | `EMPTY`, `profile_years=[]` |
| Query coverage | `observed_range` once | `observed_date_count=12`, `observed_gaps=False` |
| Null/zero/legacy helpers | no repository calls | zero preserved (`TypedValue.of(0.0)`), missing -> `NO_DATA`, zero raw denominator -> `ZERO_DENOMINATOR`, legacy `_measure_coverage` -> `None` |
| Defaults/timeout | no repository calls | `max_rows_per_graph=2000`, `max_rows_total=20000`, `timeout_seconds=30`, `teardown_grace_seconds=3.0`; SQLSTATE `57014` classified, `is_disconnect=True` excluded, `08006` not a timeout |

The witnesses therefore prove both sides of criterion 2: statement shape/count/sequence/result with stubs/spies, including one refusal case (and refusal arms for every chart family), with timeout, limits, chart completeness and null/zero semantics preserved and no Docker/PostgreSQL/app/network.

## 4. Refusal-coverage and completeness contract verified at HEAD

`tests/dashboard_packages/test_dashboard_query_coverage.py:1335-1417` (read, not executed without DB) defines the shipped refusal contract and matches the code/witness:

- `_REFUSAL_FAMILIES = ("G01","G02","G03","G04","G07","G11")`; `_PRE_COUNT_CENSUS_FAMILIES = frozenset({"G03", "G11"})`.
- G01/G02/G04/G05-G10/G11 legacy branches omit `metric_coverage` on refusal because their census runs only on the success path (or not at all); G03 and G11 run their census before the count check and attach coverage on both complete and refused results. G11 refusal coverage states `measured_facts=0`; G03 refusal coverage equals the complete equivalence class (`tests/...coverage.py:1419-1448`).
- `test_dashboard_query_calculations.py:1214-1274` asserts a refused chart never assembles typed rows or reads auxiliaries (`weekly_prior`, `duration_family_totals` forbidden), transfers at most `budget+1` rows, and that G03 is the one census-bearing refusal. `test_dashboard_query_structure.py:1373-1420` asserts G05 per-year parity and its four fixed statements; `1700-1739` asserts fixed 14-read statement count across 1 vs 3 years for all-profile-years structure set; `1864-1991` asserts one window-total statement per reduction on success and refusal.
- Completeness identity preserved: `observed_facts == measured_facts + missing_dimension_facts` where applicable; `measures[m].observed` may be below `applicable_facts` only for source-absent facts; a refused chart never carries completeness (`ChartResult` status guard; G11 refusal `measured_facts=0`; tests at `test_dashboard_query_coverage.py:1540-1720`).
- Timeout/limits defaults are unchanged (witness); no production file was edited by this audit.

These tests were read as artifacts, not run here because they require the Docker/PostgreSQL test stack (`pytestmark = usefixtures("setup_test_database")`); the standalone witnesses run on the host without those services.

## 5. Architectural findings and attribution

### 5.1 What is sound/verified

1. **Single execution per reduction (delivered `PERF-01`, task 374):** all primary chart reductions use `_count_and_fetch` with a window total (annual, comparable YTD, weekly, profile segments, profile scatter, market rank); no bare `SELECT count(*)` reduction remains. Witness confirms one statement per repository reduction call.
2. **Derived completeness where delivered (tasks 375/376):** G01/G02/G04 derive census from their own bucket facts without a separate `scope_census`; G06-G10 derive both census and missing-dimension facts from the retained-null segment relation's `segments[0].scope` (one statement); annual shares carry year denominator and observed counts in the same windowed statement; profile scatter carries count, market tuple and page in one statement.
3. **Options batching and options-only guard (task 372, 374):** `option_vocabularies` serves controls sharing a predicate context in one windowed statement; static controls run no SQL; options-only request skips coverage (`UNCOMPUTED`, no `observed_range`). The `chart_ids` guard at service `936-945` is live and must be preserved by any future work.
4. **Query-level vs chart-level coverage separated:** `_coverage` runs one `observed_range` for the common graph/audience on chart requests only; per-chart `observed_range` comes from the reduction's own bounds or census, preserving scope correctness.
5. **Null/zero/legacy/timeout semantics:** verified by witness and code; `TypedValue` unavailable reasons preserved; legacy rows keep no coverage object (`_measure_coverage` returns `None` when `store_covered` false); defaults and SQLSTATE timeout classifier unchanged.

### 5.2 Residual architecture findings (not changes; recorded for decision)

| Finding | Evidence at `f69a3946` | Classification |
| --- | --- | --- |
| **A-365-G03-CENSUS** | `_comparable_ytd_chart` always calls `comparable_ytd_bounds` + `comparable_ytd_totals` + `comparable_ytd_census` (service 1567-1602). `comparable_ytd_totals` already scans the window and carries scope observed bounds; `comparable_ytd_census` rescans the same filtered relation for `eligible_facts`/observed/coverage. Witness G03 sequence has all 3 on complete and refusal. | Residual **duplicate scan** (exactness under current projection: totals does not project bucket facts; bounds resolves unknown earliest year). Requires a later change proposal/decision; no code change authorized in this audit. |
| **A-365-G05-CENSUS** | `_profile_scope` for `show_duration_average` always runs `scope_census` and `group_missing_dimension_facts` (2175-2222) even when `profile_segments` returned `segments[0].scope` with `facts=5, covered_facts=5, store_covered=True, missing_facts=1` (service 319; witness G05). G06-G10 use that same `segments[0].scope` derivation with no separate statements (2211-2222). The docstring cites `duration_family_totals` group-budget limitation as the reason; that affects family buckets, not the scope totals already carried by the segment reduction. | Residual **demonstrated duplicate operation** when rendered segments exist; empty/all-null scope still needs fallback (census/missing). Requires a later change proposal/decision; no code change authorized. |
| **A-365-DEAD-HELPERS** | `_census_coverage` (`dashboard_query_service.py:415-434`) and `scope_census_with_missing` (`dashboard_query_repo.py:2077-2149`, interface declaration `repository_interfaces.py:1105`) have **zero call sites** across `src/mkobi` and `tests` (AST scan in service witness + `git grep` output §7). `_census_coverage` was the old refusal-coverage helper; `scope_census_with_missing` is an unused fused census+missing query. | Stale/dead code; not a safeguard. Report for later cleanup/fusion decision; no change in read-only audit. |
| **A-365-G11-CENSUS** | G11 `_profile_scatter_chart` always runs `profile_scatter` + `_census` (`scope_census`) after/before result; witness shows 2 calls on complete and refusal. Scatter's `scoped_facts` is selected-entity visible population, while census is complete base scope (including unselected/unrated entities) and supplies `store_covered`; G11 refusal must attach pre-count coverage. | **Exactness need** under current statement shape and refusal contract; no duplicate result; future fusion candidate only. |
| **A-365-G04-PRIOR** | Weekly success runs `weekly_current` + `weekly_prior` (service 1827-1848); prior query clears current date bounds/entity selection and groups requested prior-year pairs (`repo 1216-1260`). Refusal runs current only; empty skips prior. | **Exactness need**: prior comparison needs distinct window predicate; 2 scans on complete, 1 on refusal; not a duplicate query. |
| **A-365-SHARED-GRAPH** | Theiss maps G01-G04 to one stored graph (`annual-brand-volume`; `charts.json` stored_graph keys) yet each chart executes its own reduction (4 separate statements/scans with different grouping/period/predicate); no cross-chart cache or shared materialization within the snapshot. G05-G10/G11 have separate stored graphs. | Shared-row scans are semantic differences, not duplicate identical queries; recorded as capacity residual (relevant to the unverified 10x budget). No change authorized. |
| **A-365-REFUSAL-COVERAGE** | G01/G02/G04/G05/G06-G10 omit coverage on `OUTPUT_LIMIT`; G03/G11 attach it; `_finalize` sets `output_limit=budget=min(max_rows_per_graph, remaining_budget)`, `returned_row_count=0`, `unavailable_reason=OUTPUT_LIMIT`. | Verified shipped contract (`test_dashboard_query_coverage.py:1335-1417`); retain unchanged. Historical report §6.3 claim of uniform attachment is false at HEAD (see §7). |
| **A-365-STRUCTURAL-GUARD** | The two host-only witnesses are deterministic and safe on a shared host (stub session/repository, no DB/Docker/network; `.venv` only). They cover call sequence/statement shape, refusal branches, derived census and dead-helper call sites. They cannot prove latency, engine plan or 10x capacity. | A compact host-only structural guard is sound for architecture invariants and recommended only in that role, subject to Tech Lead decision; it must never be reported as throughput evidence or clear `362`. |

## 6. Throughput verdict and PO disposition

**Throughput verdict: `UNVERIFIED — not established`.**

- No timing or load measurement was run here; the task/PO decision forbids Docker, PostgreSQL, application and a load campaign for this audit. Historical 10x runs reported **70.36 s best / 90.76 s median** with an extended deadline and **`503` in 3/3 runs** under the 30 s ceiling. Those historical numbers are a scale anchor only, not a current proof; the 10x outcome remains unverified.
- The 30 s server ceiling is **not** a benchmark target for this audit. Existing read limits/timeouts remain shipped defaults (2000 rows/graph, 20000 rows total, 30 s timeout, 3 s teardown grace) and were not changed.
- The audit finds no simple sound structural proof of throughput; a structural guard can at most lock architecture call/statement invariants on a shared host. It cannot resolve execution plans, index effectiveness, row-transfer shares or the 10x budget. An attributable load method requires a separately authorized campaign and environment.
- **PO decision request:** dispose of the still-unmet **10x/30 s capacity programme** (`OBJ-011`; `362` remains blocked with its existing criteria untouched). A future change proposal could consider folding G03 census into totals, deriving G05 census/missing from `segments[0].scope`, and removing dead helpers; implementation/allocation and any new load campaign require a separate decision. Do not treat this audit or any structural guard as clearing `362`; no 7 GB index or new dependency is proposed here.

## 7. Historical report contradictions and dead helpers

The old report `.ai/research/365-managed-read-path-capacity.md` is historical input only; at `f69a3946`:

- its §6.3 claim that refusal-path `metric_coverage` is attached on `_annual_chart` shares/totals, `_weekly_chart` and `_profile_chart` via `_census_coverage` is **false**: `_census_coverage` (`dashboard_query_service.py:415-434`) has no caller; current refusal branches at `1713-1725`, `1759-1771`, `1831-1843`, `2015-2028` pass no `metric_coverage`; the current tests explicitly assert its absence on G01/G02/G04/G07 and presence on G03/G11 (`test_dashboard_query_coverage.py:1345-1416`). Witness confirms refusal `None` on G01/G04/G05/G07 and present on G03/G11.
- its §6.2 claim that `_profile_chart` uses `scope_census_with_missing` is **false**: `scope_census_with_missing` (`dashboard_query_repo.py:2077-2149`, interface `repository_interfaces.py:1105`) has no caller; the live profile path uses `profile_segments` and either `_profile_scope`'s `segments[0].scope` derivation (G06-G10) or G05's explicit `_census` + `_missing_segment_facts` (`dashboard_query_service.py:2199-2252`).
- `git grep -n "_census_coverage\|scope_census_with_missing" -- src tests` output observed:
  ```text
  src/mkobi/db/repositories/dashboard_query_repo.py:2077:    async def scope_census_with_missing(
  src/mkobi/interfaces/repository_interfaces.py:1105:    async def scope_census_with_missing(
  src/mkobi/services/dashboard_query_service.py:415:def _census_coverage(
  ```
  Only definitions/interface declaration; AST call-site scan across `src/mkobi` and `tests` finds 0 calls.
- Do not inherit the old report's `~800k rows removed per chart` attribution (withdrawn V-3/V-4), its fixture claim (V-9), or its §6.3/§6.2 claims; current code and witnesses above are the evidence.

## 8. Material findings and residual dispositions

Every entry below uses the Closure closed-set vocabulary; required decision/re-entry details are carried in `detail` (the task schema allows `id`, `disposition`, `owner`, `detail` in `residual_items`). No task is created and no open task is amended; `362` retains its existing blocked criteria unchanged.

| Residual id | Disposition | Owner | Detail / evidence |
| --- | --- | --- | --- |
| `PERF-01` | `verified_no_change` | implementor | Delivered `PERF-01` architecture is present at `f69a3946`: one windowed statement per reduction (`_count_and_fetch`), bucket-derived census for G01/G02/G04, retained-null segment-derived census/missing for G06-G10, options batching and options-only coverage guard. No production change is authorized here; residual separate census/missing scans are separately disposed in this table. Witnesses `STATEMENT_SHAPES_OK` / `SERVICE_FLOW_OK`. |
| `OI-3` | `pending_decision` | Product Owner | Historical source finding: capacity work had no task; plan 95 records the consequence and this audit confirms the programme remains unmet. Decision request: dispose of `OBJ-011`/10x-30s capacity programme and whether to authorize a later change/load proposal; what it unblocks: a future change proposal and any decision on `362` (which remains blocked with unchanged criteria). No task authored here. |
| `F-11` | `verified_no_change` | implementor | Historical source alias carried by the task record; no live server read-path defect attributable to it exists at `f69a3946` in the managed query code inspected. Client figure/Plotly timing/instrumentation is outside this server read audit and was not relied on; dead server census helpers found here are separately disposed as `A-365-DEAD-HELPERS`. No source change in this read-only audit. |
| `V-3` | `verified_no_change` | implementor | Historical validation correction stands: the `~800k rows removed per chart` attribution was withdrawn and is not relied on; this audit re-derived the live statement/call map from code and witnesses rather than the old report. No code change authorized; throughput remains unmeasured (see `A-365-10X-CAPACITY`). |
| `V-4` | `verified_no_change` | implementor | Historical census-arithmetic caution stands: the census family remains adverse in the historical evidence and is not dismissed. Current code still has separate G03 census, G05 census+missing and G11 census statements; their exactness/duplication classification is recorded in `A-365-G03-CENSUS`, `A-365-G05-CENSUS`, `A-365-G11-CENSUS`. No change authorized in this audit. |
| `V-9` | `verified_no_change` | implementor | Constant-cardinality fixture limitation stands: it cannot evidence real cardinality growth and a green result on it is not acceptable 10x evidence. No 10x/throughput claim is made here; the capacity programme decision is `A-365-10X-CAPACITY`; `362` remains blocked. |
| `A-365-G03-CENSUS` | `pending_decision` | Product Owner | Decision request: whether to authorize a follow-up change proposal to fold `comparable_ytd_census` into `comparable_ytd_totals` (project eligible/observed sums in the reduction) and/or narrow `comparable_ytd_bounds` when the date interval is known; evidence report §2 and witness G03 sequence (`bounds, totals, census` on complete and refusal). What it unblocks: optional G03 scan reduction; no implementation authorized in this read-only audit. |
| `A-365-G05-CENSUS` | `pending_decision` | Product Owner | Decision request: whether to authorize a follow-up proposal deriving G05 census/missing from `segments[0].scope` (already exact on rendered-segment results) and wiring a fused fallback such as the unused `scope_census_with_missing` for empty scopes; evidence report §2/§3.2 witness G05 four calls despite `segments[0].scope` values. What it unblocks: optional G05 duplicate-scan removal; no implementation authorized here. |
| `A-365-DEAD-HELPERS` | `pending_decision` | Tech Lead | Decision request: remove or deliberately wire the dead `_census_coverage` (service:415) and `scope_census_with_missing` (repo:2077/interface:1105) helpers; evidence AST/grep zero call sites in report §7. What it unblocks: optional cleanup/fusion change proposal; dead helpers are not a live safeguard and no code change was made here. |
| `A-365-G11-CENSUS` | `verified_no_change` | implementor | G11's separate `scope_census` is an exactness need under the current statement shape (complete base-scope population/store-covered state vs selected-entity scatter aggregates) and supplies mandatory pre-count refusal coverage with `measured_facts=0`; verified by code/witness G11 complete+refusal. No duplicate result; retain as-is for this audit. |
| `A-365-G04-PRIOR` | `verified_no_change` | implementor | G04 weekly prior statement is a distinct predicate/window (prior ISO year/week pairs without current date bounds/entity ids), exactness need for prior comparison; refusal skips it; witness complete `[weekly_current, weekly_prior]`, refusal `[weekly_current]`. Not a duplicate; retain. |
| `A-365-SHARED-GRAPH` | `verified_no_change` | implementor | G01-G04 share one stored graph row set in Theiss 2.0 but each chart's reduction has distinct period/grouping/predicate (annual totals, annual shares, comparable YTD, weekly); four separate scans are recorded as a capacity residual for the 10x discussion, not a duplicate identical query and not changed here. |
| `A-365-REFUSAL-COVERAGE` | `verified_no_change` | implementor | Verified refusal contract at HEAD: G01/G02/G04/G05/G06-G10 omit `metric_coverage`; G03/G11 attach pre-count census coverage; `_finalize` bounds/refusal fields exact (`output_limit=min(max_rows_per_graph, remaining_budget)`, `returned_row_count=0`, `OUTPUT_LIMIT`); matches tests `test_dashboard_query_coverage.py:1335-1417` and witnesses. Historical §6.3 claim refuted; retain contract. |
| `A-365-OPTIONS-GUARD` | `verified_no_change` | implementor | Options batching (`option_vocabularies`, one statement per shared predicate context) and options-only no-coverage guard (`chart_ids=[]` -> UNCOMPUTED, no `observed_range`) are live and verified by statement witness/code `936-945`; task-372 guard must be preserved. No change needed. |
| `A-365-STRUCTURAL-GUARD` | `pending_decision` | Tech Lead | Decision request: whether to promote a compact host-only structural guard from the two witnesses into the routine test lane; evidence: deterministic stub-only `.venv` runs, `STATEMENT_SHAPES_OK`/`SERVICE_FLOW_OK`. What it unblocks: optional architecture regression guard; it is sound on a shared host but is **not** throughput evidence and never clears `362`. No test change authored in this read-only audit. |
| `A-365-10X-CAPACITY` | `pending_decision` | Product Owner | Decision request: dispose of the still-unmet 10x/30 s capacity programme (`OBJ-011`) and whether to commission a separately approved load campaign; evidence: no load campaign in this audit, historical 10x 70.36 s best / 90.76 s median extended-deadline and `503` in 3/3 under 30 s ceiling, 10x remains unverified, `362` retains gate with unchanged criteria. What it unblocks: the capacity claim/`362` decision only; not cleared by structural proof. |

Note: the task record's `source_findings` are all covered by matching residual item ids (`PERF-01`, `OI-3`, `F-11`, `V-3`, `V-4`, `V-9`). No milestone or objective state is authored here; `OBJ-007`, `OBJ-011` and `TRR-02` remain as owned.

## 9. Environment and evidence commands

- Host: `.venv\Scripts\python.exe` = Python 3.13.14; host `python` = Python 3.14; `uv` present; repository head at observation `f69a3946c069deb035d7f2baa3cd28fe4ef8993c`; source unchanged from `c6e8a64b87b318da44f37f9047d150625e93123a`.
- No Docker, PostgreSQL, Redis, app server, browser or load campaign started. `.ai/tmp/365/` scratch contains the two scripts and their stdout logs; the scripts were run from the repository root with:
  ```powershell
  .venv\Scripts\python.exe .ai\tmp\365\witness_statement_shapes.py
  .venv\Scripts\python.exe .ai\tmp\365\witness_service_flow.py
  git grep -n "_census_coverage\|scope_census_with_missing" -- src tests
  ```
- Both witness commands exited 0 with `STATEMENT_SHAPES_OK` / `SERVICE_FLOW_OK`. Existing DB-backed tests were read for contract confirmation only and were not executed because they require the forbidden Compose/PostgreSQL test stack.

## Appendix A - witness scripts and exact outputs

### A.1 Statement-shape witness (`witness_statement_shapes.py`)

SHA-256 `0c966a9738791e138e94eb5fafec6cff9c2d2fe71eecc0b4c806eeb6b7630680`. Command: `.venv\Scripts\python.exe .ai\tmp\365\witness_statement_shapes.py`.

```python
"""Read-only statement-shape witness for the Managed read path (task 365).

Executes the real repository query builders against an in-memory fake session
that compiles every statement with the PostgreSQL dialect and returns bounded
stub rows. No database, Docker, application or network is touched.
"""

from __future__ import annotations

import asyncio
from datetime import date
from types import SimpleNamespace
from uuid import UUID

from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import CompileError

from mkobi.db.repositories.dashboard_query_repo import (
    DashboardQueryRepository,
    ObservedBucket,
    ObservedMeasure,
    RowScope,
)
from mkobi.models.dashboard_query import QueryEntityScope
from mkobi.models.enums import DashboardQueryDimensionMode

GRAPH = UUID("11111111-1111-1111-1111-111111111111")
DASH = UUID("22222222-2222-2222-2222-222222222222")
START = date(2026, 1, 1)
END = date(2026, 12, 31)


class FakeResult:
    def __init__(self, rows=()):
        self._rows = list(rows)

    def all(self):
        return list(self._rows)

    def one(self):
        return self._rows[0]

    def __iter__(self):
        return iter(self._rows)


class FakeDB:
    """Record compiled SQL for each executed statement and return stub rows."""

    def __init__(self, *, results=(), scalar_values=(), scalars_values=()):
        self.statements: list[str] = []
        self._results = list(results)
        self._scalar_values = list(scalar_values)
        self._scalars_values = list(scalars_values)

    @staticmethod
    def _sql(statement) -> str:
        try:
            compiled = statement.compile(
                dialect=postgresql.dialect(),
                compile_kwargs={"literal_binds": True},
            )
            return " ".join(str(compiled).split())
        except CompileError:
            compiled = statement.compile(dialect=postgresql.dialect())
            return " ".join(str(compiled).split())

    async def execute(self, statement, *args, **kwargs):
        self.statements.append(self._sql(statement))
        return self._results.pop(0) if self._results else FakeResult()

    async def scalar(self, statement, *args, **kwargs):
        self.statements.append(self._sql(statement))
        return self._scalar_values.pop(0) if self._scalar_values else None

    async def scalars(self, statement, *args, **kwargs):
        self.statements.append(self._sql(statement))
        return self._scalars_values.pop(0) if self._scalars_values else []


def row(**values):
    item = SimpleNamespace(**values)
    item._mapping = values
    return item


def two_rows():
    return [
        row(
            __mkobi_total_rows__=2,
            scope_observed_start=START,
            scope_observed_end=END,
            year=2026,
            group_kind="brand",
            group_value="A",
            segment="D1",
            segment_total=10.0,
            group_total=20.0,
            observed_facts=1,
            bucket_facts=1,
            group_observed=1,
            group_facts=1,
            covered=True,
            row_covered=True,
            facts=1,
            covered_facts=1,
            observed=1,
            rendered_segments=1,
            missing_facts=0,
            week_total=10.0,
            rating_observed=1,
            in_scope=True,
            visible_count=2,
            entity_count=1,
            market_rating=1.0,
            market_weeks=1,
            market_rating_weeks=1,
            scoped_facts=1,
            scoped_observed=1,
            entity="A",
            total_rating=1.0,
            observed_weeks=1,
            rating_weeks=1,
            rating_facts=1,
            entity_facts=1,
            candidate=True,
            control=0,
            value="v",
            total_count=1,
            rank=1,
            in_page=True,
        )
        for _ in range(2)
    ]


def scope(**overrides):
    values = {
        "audience": "A",
        "measure": "RtgPerSum",
        "date_start": START,
        "date_end": END,
    }
    values.update(overrides)
    return RowScope(**values)


async def check(name, repo_call, *, results=(), scalar_values=(), scalars_values=(), sql_contains=()):
    db = FakeDB(results=results, scalar_values=scalar_values, scalars_values=scalars_values)
    result = await repo_call(db)
    assert len(db.statements) == 1, (name, len(db.statements))
    sql = db.statements[0]
    lower = sql.lower()
    for fragment in sql_contains:
        assert fragment.lower() in lower, (name, fragment, sql[:400])
    print(f"OK {name}: statements=1 rows_returned={type(result).__name__} shape=({'; '.join(sql_contains)})")
    return result, sql


async def main() -> None:
    repo = DashboardQueryRepository()
    s = scope()
    two = FakeResult(two_rows())

    # Reductions that state their exact total with count(*) OVER (); budget=1 refuses 2 rows.
    await check(
        "annual_totals/refusal",
        lambda db: repo.annual_totals(GRAPH, DASH, s, 1, db),
        results=[two],
        sql_contains=["count(*) OVER ()", "LIMIT", "bucket_facts", "scope_observed_start"],
    )
    await check(
        "annual_shares/refusal",
        lambda db: repo.annual_shares(GRAPH, DASH, s, 1, db),
        results=[FakeResult(two_rows())],
        sql_contains=["count(*) OVER ()", "LIMIT", "year_total", "year_observed"],
    )
    await check(
        "comparable_ytd_bounds",
        lambda db: repo.comparable_ytd_bounds(GRAPH, DASH, s, db),
        results=[FakeResult([(START, END)])],
        sql_contains=["min(", "max(", "aggregated_data.dashboard_id"],
    )
    await check(
        "comparable_ytd_totals/refusal",
        lambda db: repo.comparable_ytd_totals(GRAPH, DASH, s, 2026, END, 1, db),
        results=[FakeResult(two_rows())],
        sql_contains=["count(*) OVER ()", "LIMIT", "month", "scope_observed_start"],
    )
    await check(
        "comparable_ytd_census",
        lambda db: repo.comparable_ytd_census(GRAPH, DASH, s, 2026, END, db),
        results=[FakeResult([row(facts=5, observed=4, covered=True, rows=2)])],
        sql_contains=["eligible_facts", "measure_observed", "month", "covered"],
    )
    await check(
        "weekly_current/refusal",
        lambda db: repo.weekly_current(GRAPH, DASH, s, 1, db),
        results=[FakeResult(two_rows())],
        sql_contains=["count(*) OVER ()", "LIMIT", "bucket_facts", "isoyear", "week"],
    )
    await check(
        "weekly_prior",
        lambda db: repo.weekly_prior(GRAPH, DASH, s, ((2025, 2),), db),
        results=[FakeResult([])],
        sql_contains=["group by".replace(" ", " "), "isoyear", "week", "LIMIT"],
    )
    await check(
        "profile_segments/refusal",
        lambda db: repo.profile_segments(GRAPH, DASH, s, "distribution", 1, db),
        results=[FakeResult(two_rows())],
        sql_contains=["count(*) filter (where", "over ()", "limit", "scope_missing_facts", "group_rendered"],
    )
    await check(
        "profile_segments_by_year",
        lambda db: repo.profile_segments_by_year(GRAPH, DASH, s, "distribution", 2000, db),
        results=[FakeResult([])],
        sql_contains=["row_number()", "year_rendered_count", "scope_missing_facts", "page_rank"],
    )
    await check(
        "duration_family_totals",
        lambda db: repo.duration_family_totals(GRAPH, DASH, s, "RtgPerSum", "StandRtgPerSum", 5, db),
        results=[FakeResult([])],
        sql_contains=["joint_raw", "joint_standard", "joint_observed", "missing_dimension", "LIMIT"],
    )
    await check(
        "duration_family_totals_by_year",
        lambda db: repo.duration_family_totals_by_year(
            GRAPH, DASH, s, "RtgPerSum", "StandRtgPerSum", {2026: 5}, db
        ),
        results=[FakeResult([])],
        sql_contains=["row_number()", "joint_raw", "page_rank"],
    )
    await check(
        "group_missing_dimension_facts",
        lambda db: repo.group_missing_dimension_facts(GRAPH, DASH, s, "duration_seconds", db),
        results=[FakeResult([])],
        sql_contains=["missing_facts", "rendered_segments", "segment IS NULL"],
    )
    await check(
        "group_missing_dimension_facts_by_year",
        lambda db: repo.group_missing_dimension_facts_by_year(GRAPH, DASH, s, "duration_seconds", db),
        results=[FakeResult([])],
        sql_contains=["missing_facts", "rendered_segments", "year"],
    )
    await check(
        "scope_census",
        lambda db: repo.scope_census(GRAPH, DASH, s, db),
        results=[FakeResult([row(facts=5, covered_facts=5, rows=2, observed=4, scope_observed_start=START, scope_observed_end=END)])],
        sql_contains=["eligible_facts", "covered_facts", "observed", "rows"],
    )
    await check(
        "scope_census_by_year",
        lambda db: repo.scope_census_by_year(GRAPH, DASH, s, db),
        results=[FakeResult([row(year=2026, facts=5, covered_facts=5, rows=2, observed=4, scope_observed_start=START, scope_observed_end=END)])],
        sql_contains=["group by", "year", "eligible_facts", "covered_facts"],
    )
    await check(
        "scope_census_with_missing (dead: no caller in src/tests)",
        lambda db: repo.scope_census_with_missing(GRAPH, DASH, s, "duration_seconds", db),
        results=[FakeResult([row(facts=5, covered_facts=5, observed_facts=4, missing_facts=1, rendered_segments=1, rows=2)])],
        sql_contains=["covered_facts", "missing_facts", "rendered_segments", "measure_observed"],
    )
    await check(
        "profile_years",
        lambda db: repo.profile_years(GRAPH, DASH, s, db),
        results=[FakeResult([(2025,), (2026,)])],
        sql_contains=["group by", "order by", "year"],
    )
    await check(
        "latest_profile_year",
        lambda db: repo.latest_profile_year(GRAPH, DASH, s, db),
        results=[],
        scalar_values=[2026],
        sql_contains=["max(", "year", "aggregated_data.dashboard_id"],
    )
    await check(
        "graph_is_covered",
        lambda db: repo.graph_is_covered(GRAPH, DASH, db),
        results=[],
        scalar_values=[1],
        sql_contains=["limit", "metrics", "is not null"],
    )
    await check(
        "market_entity_rank_by_year",
        lambda db: repo.market_entity_rank_by_year(
            GRAPH,
            DASH,
            scope(entity_scope=QueryEntityScope(dimension_mode=DashboardQueryDimensionMode.BRAND)),
            2000,
            db,
        ),
        results=[FakeResult([])],
        sql_contains=['collate "c"', "row_number()", "partition by", "page_rank"],
    )
    await check(
        "option_page (date uses observed bounds)",
        lambda db: repo.option_page(GRAPH, DASH, "date", s, (), (), 0, 10, db),
        results=[FakeResult([(START, END)])],
        sql_contains=["min(", "max(", "date"],
    )
    await check(
        "option_vocabularies (shared context batched)",
        lambda db: repo.option_vocabularies(
            GRAPH,
            DASH,
            s,
            [
                SimpleNamespace(
                    dim_key="category",
                    offset=0,
                    limit=10,
                    exclude_values=(),
                    selected_values=(),
                    search=None,
                )
            ],
            db,
            finite_date_bounds=False,
        ),
        results=[FakeResult([row(control=0, value="D1", candidate=True, total_count=1, rank=1, in_page=True)])],
        sql_contains=["unnest(", "count(*) filter", "row_number()", "distinct"],
    )
    await check(
        "chart_observed_bounds",
        lambda db: repo.chart_observed_bounds(GRAPH, DASH, s, db),
        results=[FakeResult([(START, END)])],
        sql_contains=["min(", "max(", "dims ->> 'date'"],
    )
    await check(
        "observed_range",
        lambda db: repo.observed_range(GRAPH, DASH, "A", db),
        results=[FakeResult([(START, END, 12)])],
        sql_contains=["count(distinct", "min(", "max("],
    )
    await check(
        "scatter_group_count",
        lambda db: repo.scatter_group_count(GRAPH, DASH, s, ((2026, START, END),), db),
        results=[FakeResult([row(group_count=2, scope_observed_start=START, scope_observed_end=END)])],
        sql_contains=["distinct", "count(*)", "isoyear"],
    )
    await check(
        "scatter_window_census",
        lambda db: repo.scatter_window_census(GRAPH, DASH, s, ((2026, START, END),), db),
        results=[FakeResult([row(facts=5, observed=4, covered=True, rows=2)])],
        sql_contains=["eligible_facts", "measure_observed", "covered", "isoyear"],
    )
    await check(
        "scatter_weekly",
        lambda db: repo.scatter_weekly(GRAPH, DASH, s, START, END, 2026, 53, db),
        results=[FakeResult([])],
        sql_contains=["limit", "group by", "isoyear", "week"],
    )
    # profile_scatter needs entity_scope and window columns; empty rows transfer no page.
    scatter_scope = RowScope(
        audience="A",
        measure="RtgPerSum",
        date_start=START,
        date_end=END,
        profile_year=2026,
        entity_scope=QueryEntityScope(dimension_mode=DashboardQueryDimensionMode.BRAND),
    )
    await check(
        "profile_scatter",
        lambda db: repo.profile_scatter(GRAPH, DASH, scatter_scope, 1, db),
        results=[FakeResult([])],
        sql_contains=["limit", "visible_count", "market_rating", "scoped_facts"],
    )
    await check(
        "profile_scatter_by_year",
        lambda db: repo.profile_scatter_by_year(GRAPH, DASH, scatter_scope, 1, db),
        results=[FakeResult([])],
        sql_contains=["row_number()", "partition by", "visible_count", "scoped_facts"],
    )

    print("STATEMENT_SHAPES_OK")


if __name__ == "__main__":
    asyncio.run(main())
```

Exact stdout (`statement-shapes.log`, SHA-256 `4dc6fb2fea8f0e17af285cb9906f75d6547b4032a4656c9869c74ca1e8e75745`):

```text
OK annual_totals/refusal: statements=1 rows_returned=tuple shape=(count(*) OVER (); LIMIT; bucket_facts; scope_observed_start)
OK annual_shares/refusal: statements=1 rows_returned=tuple shape=(count(*) OVER (); LIMIT; year_total; year_observed)
OK comparable_ytd_bounds: statements=1 rows_returned=tuple shape=(min(; max(; aggregated_data.dashboard_id)
OK comparable_ytd_totals/refusal: statements=1 rows_returned=tuple shape=(count(*) OVER (); LIMIT; month; scope_observed_start)
OK comparable_ytd_census: statements=1 rows_returned=tuple shape=(eligible_facts; measure_observed; month; covered)
OK weekly_current/refusal: statements=1 rows_returned=tuple shape=(count(*) OVER (); LIMIT; bucket_facts; isoyear; week)
OK weekly_prior: statements=1 rows_returned=dict shape=(group by; isoyear; week; LIMIT)
OK profile_segments/refusal: statements=1 rows_returned=tuple shape=(count(*) filter (where; over (); limit; scope_missing_facts; group_rendered)
OK profile_segments_by_year: statements=1 rows_returned=dict shape=(row_number(); year_rendered_count; scope_missing_facts; page_rank)
OK duration_family_totals: statements=1 rows_returned=dict shape=(joint_raw; joint_standard; joint_observed; missing_dimension; LIMIT)
OK duration_family_totals_by_year: statements=1 rows_returned=dict shape=(row_number(); joint_raw; page_rank)
OK group_missing_dimension_facts: statements=1 rows_returned=dict shape=(missing_facts; rendered_segments; segment IS NULL)
OK group_missing_dimension_facts_by_year: statements=1 rows_returned=dict shape=(missing_facts; rendered_segments; year)
OK scope_census: statements=1 rows_returned=tuple shape=(eligible_facts; covered_facts; observed; rows)
OK scope_census_by_year: statements=1 rows_returned=dict shape=(group by; year; eligible_facts; covered_facts)
OK scope_census_with_missing (dead: no caller in src/tests): statements=1 rows_returned=tuple shape=(covered_facts; missing_facts; rendered_segments; measure_observed)
OK profile_years: statements=1 rows_returned=list shape=(group by; order by; year)
OK latest_profile_year: statements=1 rows_returned=int shape=(max(; year; aggregated_data.dashboard_id)
OK graph_is_covered: statements=1 rows_returned=bool shape=(limit; metrics; is not null)
OK market_entity_rank_by_year: statements=1 rows_returned=dict shape=(collate "c"; row_number(); partition by; page_rank)
OK option_page (date uses observed bounds): statements=1 rows_returned=tuple shape=(min(; max(; date)
OK option_vocabularies (shared context batched): statements=1 rows_returned=list shape=(unnest(; count(*) filter; row_number(); distinct)
OK chart_observed_bounds: statements=1 rows_returned=tuple shape=(min(; max(; dims ->> 'date')
OK observed_range: statements=1 rows_returned=tuple shape=(count(distinct; min(; max()
OK scatter_group_count: statements=1 rows_returned=tuple shape=(distinct; count(*); isoyear)
OK scatter_window_census: statements=1 rows_returned=tuple shape=(eligible_facts; measure_observed; covered; isoyear)
OK scatter_weekly: statements=1 rows_returned=tuple shape=(limit; group by; isoyear; week)
OK profile_scatter: statements=1 rows_returned=tuple shape=(limit; visible_count; market_rating; scoped_facts)
OK profile_scatter_by_year: statements=1 rows_returned=dict shape=(row_number(); partition by; visible_count; scoped_facts)
STATEMENT_SHAPES_OK
```

### A.2 Service-flow witness (`witness_service_flow.py`)

SHA-256 `e900c928da619e48e910612a72f64b4b84cc0498bfb4a38e64e5fff40f970899`. Command: `.venv\Scripts\python.exe .ai\tmp\365\witness_service_flow.py`.

```python
"""Read-only service-flow witness for the Managed read path (task 365).

Drives the real DashboardQueryService chart dispatch in memory with a spy
repository returning bounded typed stubs. It records the exact repository call
sequence per chart family, checks result and refusal payloads, and checks the
dead census helpers have no caller. No database, Docker, app or network runs.
"""

from __future__ import annotations

import ast
import asyncio
from collections import deque
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID, uuid4

from mkobi.dashboard_packages.registry import load_dashboard_package
from mkobi.db.repositories.dashboard_query_repo import (
    AnnualShare,
    AnnualTotal,
    FamilyRatio,
    ObservedBounds,
    ObservedBucket,
    ObservedMeasure,
    RowScope,
    SegmentScope,
    SegmentShare,
    SegmentYear,
    WeeklyTotal,
)
from mkobi.models.dashboard_query import (
    DashboardPackageQueryRequest,
    QueryEntityScope,
    TypedValue,
)
from mkobi.models.enums import (
    DashboardQueryDimensionMode,
    DashboardQueryRowStatus,
    DashboardQueryValueReason,
)
from mkobi.services.dashboard_query_service import (
    DashboardQueryService,
    _ChartFacts,
    _ScopeCensus,
    _family_average,
    _is_statement_timeout,
    _measure_coverage,
    _observed_value,
)

DASH = UUID("33333333-3333-3333-3333-333333333333")
START = date(2026, 1, 1)
END = date(2026, 12, 31)
REF = date(2026, 1, 18)


def bucket(facts: int, observed: int, value: float | None) -> ObservedBucket:
    return ObservedBucket(
        facts=facts,
        available=True,
        measure=ObservedMeasure(value=value, observed=observed),
    )


def segment_scope(facts: int, missing: int, observed: int = 4) -> SegmentScope:
    return SegmentScope(
        facts=facts,
        covered_facts=facts,
        store_covered=True,
        missing_facts=missing,
        observed_start=START,
        observed_end=END,
    )


def segment_share(segment: str, scope: SegmentScope) -> SegmentShare:
    return SegmentShare(
        row=("brand", "A", segment, 60.0, 100.0),
        coverage=bucket(3, 3, 60.0),
        group=bucket(3, 3, 100.0),
        scope=scope,
    )


class SpyRepository:
    """Return configured stubs and record every call in order."""

    def __init__(self, responses: dict[str, list[object]]):
        self.responses = {name: deque(values) for name, values in responses.items()}
        self.calls: list[tuple[str, tuple[object, ...]]] = []

    def _next(self, name: str, *args: object) -> object:
        self.calls.append((name, args))
        assert name in self.responses and self.responses[name], (
            "Unexpected repository call",
            name,
        )
        value = self.responses[name].popleft()
        return value(*args) if callable(value) else value

    async def annual_totals(self, graph_id, dashboard_id, scope, budget, db):
        return self._next("annual_totals", budget)

    async def annual_shares(self, graph_id, dashboard_id, scope, budget, db):
        return self._next("annual_shares", budget)

    async def comparable_ytd_bounds(self, graph_id, dashboard_id, scope, db):
        return self._next("comparable_ytd_bounds")

    async def comparable_ytd_totals(
        self, graph_id, dashboard_id, scope, first_year, cutoff, budget, db
    ):
        return self._next("comparable_ytd_totals", budget)

    async def comparable_ytd_census(
        self, graph_id, dashboard_id, scope, first_year, cutoff, db
    ):
        return self._next("comparable_ytd_census")

    async def weekly_current(self, graph_id, dashboard_id, scope, budget, db):
        return self._next("weekly_current", budget)

    async def weekly_prior(self, graph_id, dashboard_id, scope, iso_pairs, db):
        return self._next("weekly_prior", iso_pairs)

    async def profile_segments(
        self, graph_id, dashboard_id, scope, segment_key, budget, db, *, rank_segments=False
    ):
        return self._next("profile_segments", budget, rank_segments)

    async def duration_family_totals(
        self, graph_id, dashboard_id, scope, raw, standard, group_budget, db
    ):
        return self._next("duration_family_totals", group_budget)

    async def scope_census(self, graph_id, dashboard_id, scope, db):
        return self._next("scope_census")

    async def group_missing_dimension_facts(
        self, graph_id, dashboard_id, scope, segment_key, db
    ):
        return self._next("group_missing_dimension_facts")

    async def profile_scatter(self, graph_id, dashboard_id, scope, budget, db):
        return self._next("profile_scatter", budget)

    async def chart_observed_bounds(self, graph_id, dashboard_id, scope, db):
        return self._next("chart_observed_bounds")

    async def observed_range(self, graph_id, dashboard_id, audience, db):
        return self._next("observed_range", audience)

    async def profile_years(self, graph_id, dashboard_id, scope, db):
        return self._next("profile_years")

    async def market_entity_rank_by_year(self, graph_id, dashboard_id, scope, budget, db):
        return self._next("market_entity_rank_by_year", budget)

    async def profile_segments_by_year(
        self, graph_id, dashboard_id, scope, segment_key, budget, db, *, rank_segments=False
    ):
        return self._next("profile_segments_by_year", budget, rank_segments)

    async def duration_family_totals_by_year(
        self, graph_id, dashboard_id, scope, raw, standard, group_budgets, db
    ):
        return self._next("duration_family_totals_by_year", tuple(sorted(group_budgets.items())))

    async def scope_census_by_year(self, graph_id, dashboard_id, scope, db):
        return self._next("scope_census_by_year")

    async def group_missing_dimension_facts_by_year(
        self, graph_id, dashboard_id, scope, segment_key, db
    ):
        return self._next("group_missing_dimension_facts_by_year")

    async def profile_scatter_by_year(self, graph_id, dashboard_id, scope, budget, db):
        return self._next("profile_scatter_by_year", budget)

    async def graph_is_covered(self, graph_id, dashboard_id, db):
        return self._next("graph_is_covered")


def service_for(spy: SpyRepository) -> DashboardQueryService:
    return DashboardQueryService(
        guard=SimpleNamespace(),
        repository=spy,
        max_rows_per_graph=2000,
        max_rows_total=20000,
        timeout_seconds=30,
        teardown_grace_seconds=3.0,
    )


def chart(definition, code):
    return next(item for item in definition.charts if item.code == code)


def base_scope(*, entity_scope=None):
    return RowScope(
        audience="A",
        measure="RtgPerSum",
        date_start=START,
        date_end=END,
        entity_scope=entity_scope,
    )


async def call_chart(
    service,
    definition,
    code,
    *,
    budget=20000,
    request=None,
    scope=None,
    structure_scope=None,
):
    item = chart(definition, code)
    req = request or DashboardPackageQueryRequest(audience="A")
    return await service._chart_result(
        definition,
        item,
        uuid4(),
        DASH,
        scope or base_scope(),
        req,
        "RtgPerSum",
        0.0,
        REF,
        budget,
        db=None,
        market_rank=None,
        structure_scope=structure_scope,
        structure_rank=None,
    )


def names(spy: SpyRepository) -> list[str]:
    return [name for name, _ in spy.calls]


async def main() -> None:
    definition = load_dashboard_package("theiss")

    # --- G01 annual totals: one reduction, derived bucket census; refusal omits coverage.
    spy = SpyRepository({
        "annual_totals": [
            (1, [AnnualTotal(row=(2026, "brand", "A", 100.0), coverage=bucket(5, 4, 100.0))], ObservedBounds(START, END)),
            (2, [], ObservedBounds(START, END)),
        ]
    })
    service = service_for(spy)
    result, _ = await call_chart(service, definition, "G01")
    assert names(spy) == ["annual_totals"], spy.calls
    assert result.status == DashboardQueryRowStatus.COMPLETE
    assert result.true_row_count == 1 and result.returned_row_count == 1
    assert result.metric_coverage is not None
    assert result.metric_coverage.observed_facts == 5
    assert result.metric_coverage.measured_facts == 5
    assert result.metric_coverage.measures["RtgPerSum"].observed == 4
    print("OK G01 complete: calls=", names(spy))
    refused, _ = await call_chart(service, definition, "G01", budget=1)
    assert names(spy)[-1] == "annual_totals"
    assert refused.status == DashboardQueryRowStatus.OUTPUT_LIMIT
    assert refused.true_row_count == 2 and refused.returned_row_count == 0
    assert refused.output_limit == 1
    assert refused.unavailable_reason == DashboardQueryValueReason.OUTPUT_LIMIT
    assert refused.metric_coverage is None
    assert refused.rows == []
    print("OK G01 refusal: calls=annual_totals status=output_limit coverage=None")

    # --- G02 annual shares: one reduction with year_total windows.
    spy = SpyRepository({
        "annual_shares": [
            (
                1,
                [
                    AnnualShare(
                        row=(2026, "brand", "A", 100.0, 200.0),
                        coverage=bucket(5, 4, 100.0),
                        denominator=bucket(8, 6, 200.0),
                    )
                ],
                ObservedBounds(START, END),
            )
        ]
    })
    service = service_for(spy)
    result, _ = await call_chart(service, definition, "G02")
    assert names(spy) == ["annual_shares"]
    assert result.status == DashboardQueryRowStatus.COMPLETE
    assert result.rows[0].values["share"].value == 0.5
    assert result.metric_coverage is not None
    assert result.metric_coverage.measures["RtgPerSum"].observed == 4
    print("OK G02 complete: calls=", names(spy), "share=0.5 coverage_observed=5")

    # --- G03 comparable YTD: bounds + totals + pre-count census; refusal keeps coverage.
    bounds = ObservedBounds(date(2026, 1, 1), date(2026, 6, 30))
    spy = SpyRepository({
        "comparable_ytd_bounds": [(date(2026, 1, 1), date(2026, 6, 30)), (date(2026, 1, 1), date(2026, 6, 30))],
        "comparable_ytd_totals": [
            (1, [(2026, "brand", "A", 100.0, date(2026, 1, 1), date(2026, 6, 30))], bounds),
            (2, [], bounds),
        ],
        "comparable_ytd_census": [(5, 4, True), (5, 4, True)],
    })
    service = service_for(spy)
    result, _ = await call_chart(service, definition, "G03")
    assert names(spy) == ["comparable_ytd_bounds", "comparable_ytd_totals", "comparable_ytd_census"]
    assert result.status == DashboardQueryRowStatus.COMPLETE
    assert result.metric_coverage is not None
    assert result.metric_coverage.observed_facts == 5
    assert result.metric_coverage.measured_facts == 5
    print("OK G03 complete: calls=", names(spy))
    spy.calls.clear()
    refused, _ = await call_chart(service, definition, "G03", budget=1)
    assert names(spy) == ["comparable_ytd_bounds", "comparable_ytd_totals", "comparable_ytd_census"]
    assert refused.status == DashboardQueryRowStatus.OUTPUT_LIMIT
    assert refused.true_row_count == 2 and refused.returned_row_count == 0
    assert refused.metric_coverage is not None
    assert refused.metric_coverage.observed_facts == 5
    assert refused.metric_coverage.measured_facts == 5
    print("OK G03 refusal: calls=", names(spy), "coverage.observed=5")

    # --- G04 weekly: current reduction + prior baseline; refusal skips prior.
    spy = SpyRepository({
        "weekly_current": [
            (1, [WeeklyTotal(row=(2026, 2, "brand", "A", 50.0), coverage=bucket(5, 4, 50.0))], ObservedBounds(START, END)),
            (2, [], ObservedBounds(START, END)),
        ],
        "weekly_prior": [{(2025, 2): 40.0}],
    })
    service = service_for(spy)
    result, _ = await call_chart(service, definition, "G04")
    assert names(spy) == ["weekly_current", "weekly_prior"]
    assert result.status == DashboardQueryRowStatus.COMPLETE
    assert result.comparisons[0].values["prior"].value == 40.0
    assert result.metric_coverage is not None
    assert result.metric_coverage.observed_facts == 5
    print("OK G04 complete: calls=", names(spy), "prior=40")
    spy.calls.clear()
    refused, _ = await call_chart(service, definition, "G04", budget=1)
    assert names(spy) == ["weekly_current"], names(spy)
    assert refused.status == DashboardQueryRowStatus.OUTPUT_LIMIT
    assert refused.metric_coverage is None
    print("OK G04 refusal: calls=", names(spy), "coverage=None")

    # --- G05 duration profile: segments + family + retained census/missing even with scope.
    shared_scope = segment_scope(5, 1)
    family = {
        ("brand", "A"): FamilyRatio(
            raw=ObservedMeasure(value=100.0, observed=2),
            standard=ObservedMeasure(value=50.0, observed=2),
            joint_facts=2,
            joint_raw=100.0,
            joint_standard=50.0,
            facts=4,
            missing_dimension_facts=1,
        )
    }
    spy = SpyRepository({
        "profile_segments": [
            (1, [SegmentShare(
                row=("brand", "A", "10.0", 60.0, 100.0),
                coverage=bucket(3, 3, 60.0),
                group=bucket(3, 3, 100.0),
                scope=shared_scope,
            )], ObservedBounds(START, END)),
            (2, [], ObservedBounds(START, END)),
        ],
        "duration_family_totals": [family],
        "scope_census": [(5, 5, True, 3, ObservedBounds(START, END))],
        "group_missing_dimension_facts": [{("brand", "A"): 1}],
    })
    service = service_for(spy)
    req = DashboardPackageQueryRequest(audience="A", profile_year=2026)
    result, _ = await call_chart(service, definition, "G05", request=req)
    assert names(spy) == [
        "profile_segments",
        "duration_family_totals",
        "scope_census",
        "group_missing_dimension_facts",
    ], names(spy)
    assert result.status == DashboardQueryRowStatus.COMPLETE
    assert result.metric_coverage is not None
    assert result.metric_coverage.missing_dimension_facts == 1
    assert result.metric_coverage.applicable_facts == 4
    assert result.annotations[0].value.value == 10.0
    print("OK G05 complete: calls=", names(spy), "family_avg=10.0 missing=1")
    spy.calls.clear()
    refused, _ = await call_chart(service, definition, "G05", budget=1, request=req)
    assert names(spy) == ["profile_segments"], names(spy)
    assert refused.status == DashboardQueryRowStatus.OUTPUT_LIMIT
    assert refused.metric_coverage is None
    print("OK G05 refusal: calls=", names(spy), "coverage=None")

    # --- G07 profile share: one segment reduction; census/missing derived from scope.
    spy = SpyRepository({
        "profile_segments": [
            (1, [SegmentShare(
                row=("brand", "A", "D1", 60.0, 100.0),
                coverage=bucket(3, 3, 60.0),
                group=bucket(3, 3, 100.0),
                scope=shared_scope,
            )], ObservedBounds(START, END)),
            (2, [], ObservedBounds(START, END)),
        ]
    })
    service = service_for(spy)
    req = DashboardPackageQueryRequest(audience="A", profile_year=2026)
    result, _ = await call_chart(service, definition, "G07", request=req)
    assert names(spy) == ["profile_segments"]
    assert result.status == DashboardQueryRowStatus.COMPLETE
    assert result.metric_coverage is not None
    assert result.metric_coverage.missing_dimension_facts == 1
    assert result.metric_coverage.applicable_facts == 4
    assert result.metric_coverage.measured_facts == 3
    print("OK G07 complete: calls=", names(spy), "missing=1 measured=3")
    # G06, G08 and G09 share the same non-duration profile path as G07.
    profile_spy = SpyRepository({
        "profile_segments": [
            (1, [SegmentShare(
                row=("brand", "A", "D1", 60.0, 100.0),
                coverage=bucket(3, 3, 60.0),
                group=bucket(3, 3, 100.0),
                scope=shared_scope,
            )], ObservedBounds(START, END))
            for _ in ("G06", "G08", "G09", "G10")
        ]
    })
    profile_service = service_for(profile_spy)
    for code in ("G06", "G08", "G09", "G10"):
        profile_spy.calls.clear()
        same, _ = await call_chart(profile_service, definition, code, request=req)
        assert names(profile_spy) == ["profile_segments"], (code, names(profile_spy))
        assert same.status == DashboardQueryRowStatus.COMPLETE
        assert same.metric_coverage is not None
        assert same.metric_coverage.missing_dimension_facts == 1
    print("OK G06/G08/G09/G10 complete: shared profile path calls=['profile_segments']")
    spy.calls.clear()
    refused, _ = await call_chart(service, definition, "G07", budget=1, request=req)
    assert names(spy) == ["profile_segments"]
    assert refused.status == DashboardQueryRowStatus.OUTPUT_LIMIT
    assert refused.metric_coverage is None
    print("OK G07 refusal: calls=", names(spy), "coverage=None")

    # --- G11 observed scatter: scatter reduction + pre-count census; refusal keeps coverage.
    entity_scope = QueryEntityScope(
        dimension_mode=DashboardQueryDimensionMode.BRAND,
        entity_ids=["A"],
    )
    scatter_base = base_scope(entity_scope=entity_scope)
    structure_scope = service._structure_scope_for_year(scatter_base, 2026)
    spy = SpyRepository({
        "profile_scatter": [
            (1, (1, 10.0, 3, 2, 5, 4), [("A", 10.0, 3, 2, 1, 5)]),
            (2, (1, 10.0, 3, 2, 5, 4), []),
        ],
        "scope_census": [
            (5, 5, True, 4, ObservedBounds(START, END)),
            (5, 5, True, 4, ObservedBounds(START, END)),
        ],
    })
    service = service_for(spy)
    result, _ = await call_chart(
        service,
        definition,
        "G11",
        request=DashboardPackageQueryRequest(audience="A", entity_scope=entity_scope, profile_year=2026),
        scope=scatter_base,
        structure_scope=structure_scope,
    )
    assert names(spy) == ["profile_scatter", "scope_census"], names(spy)
    assert result.status == DashboardQueryRowStatus.COMPLETE
    assert result.profile_scatter is not None
    assert result.profile_scatter.points[0].aww == 5.0
    assert result.metric_coverage is not None
    assert result.metric_coverage.observed_facts == 5
    assert result.metric_coverage.measured_facts == 5
    assert result.metric_coverage.ratio_observed_weeks == 2
    assert result.metric_coverage.measures["RtgPerSum"].observed == 1
    print("OK G11 complete: calls=", names(spy), "aww=5.0 coverage_observed=5")
    spy.calls.clear()
    refused, _ = await call_chart(
        service,
        definition,
        "G11",
        budget=1,
        request=DashboardPackageQueryRequest(audience="A", entity_scope=entity_scope, profile_year=2026),
        scope=scatter_base,
        structure_scope=structure_scope,
    )
    assert names(spy) == ["profile_scatter", "scope_census"], names(spy)
    assert refused.status == DashboardQueryRowStatus.OUTPUT_LIMIT
    assert refused.metric_coverage is not None
    assert refused.metric_coverage.measured_facts == 0
    assert refused.metric_coverage.observed_facts == 5
    assert refused.metric_coverage.measures["RtgPerSum"].observed == 4
    print("OK G11 refusal: calls=", names(spy), "coverage.observed=5 measured=0")

    # --- All-profile-years structure read: fixed per-chart statements for N years.
    shared_2025 = segment_scope(5, 1)
    shared_2026 = segment_scope(6, 0)
    share_2025 = segment_share("10.0", shared_2025)
    share_2026 = segment_share("20.0", shared_2026)
    family_2025 = {
        ("brand", "A"): FamilyRatio(
            raw=ObservedMeasure(value=100.0, observed=2),
            standard=ObservedMeasure(value=50.0, observed=2),
            joint_facts=2,
            joint_raw=100.0,
            joint_standard=50.0,
            facts=4,
            missing_dimension_facts=1,
        )
    }
    family_2026 = {
        ("brand", "A"): FamilyRatio(
            raw=ObservedMeasure(value=120.0, observed=4),
            standard=ObservedMeasure(value=60.0, observed=4),
            joint_facts=4,
            joint_raw=120.0,
            joint_standard=60.0,
            facts=6,
            missing_dimension_facts=0,
        )
    }
    spy = SpyRepository({
        "profile_years": [[2025, 2026]],
        "market_entity_rank_by_year": [{2025: (1, ["brand:A"]), 2026: (1, ["brand:A"])}],
        "profile_segments_by_year": [
            {2025: SegmentYear(count=1, segments=(share_2025,), scope=shared_2025),
             2026: SegmentYear(count=1, segments=(share_2026,), scope=shared_2026)},
            {2025: SegmentYear(count=1, segments=(share_2025,), scope=shared_2025),
             2026: SegmentYear(count=1, segments=(share_2026,), scope=shared_2026)},
        ],
        "duration_family_totals_by_year": [{2025: family_2025, 2026: family_2026}],
        "scope_census_by_year": [
            {2025: (5, 5, True, 3, ObservedBounds(START, END)),
             2026: (6, 6, True, 4, ObservedBounds(START, END))},
            {2025: (5, 5, True, 4, ObservedBounds(START, END)),
             2026: (6, 6, True, 5, ObservedBounds(START, END))},
        ],
        "group_missing_dimension_facts_by_year": [{2025: {("brand", "A"): 1}, 2026: {}}],
        "profile_scatter_by_year": [
            {2025: (1, (1, 10.0, 3, 2, 5, 4), [("A", 10.0, 3, 2, 1, 5)]),
             2026: (1, (1, 12.0, 4, 3, 6, 5), [("A", 12.0, 4, 3, 2, 5)])}
        ],
    })
    service = service_for(spy)
    graph_by_chart = {}
    stored = {}
    for item in definition.charts:
        key = item.stored_graph_key
        stored.setdefault(key, uuid4())
        graph_by_chart[item.id] = stored[key]
    requested = [chart(definition, code).id for code in ("G05", "G07", "G11")]
    all_base = RowScope(audience="A", measure="RtgPerSum", entity_scope=entity_scope)
    results, output_limit, profile_years = await service._all_profile_years_results(
        definition,
        {item.id: item for item in definition.charts},
        graph_by_chart,
        DASH,
        all_base,
        requested,
        "RtgPerSum",
        db=None,
    )
    assert names(spy) == [
        "profile_years",
        "market_entity_rank_by_year",
        "profile_segments_by_year",
        "duration_family_totals_by_year",
        "scope_census_by_year",
        "group_missing_dimension_facts_by_year",
        "profile_segments_by_year",
        "profile_scatter_by_year",
        "scope_census_by_year",
    ], names(spy)
    assert profile_years == [2025, 2026]
    assert len(results) == 6
    assert output_limit is False
    statuses = [item.status.value for item in results]
    print("all_profile_years statuses:", statuses, flush=True)
    assert all(item.status == DashboardQueryRowStatus.COMPLETE for item in results), statuses
    print("OK all_profile_years 3 charts x 2 years: calls=", len(names(spy)), names(spy))
    # The same fixed statement set covers one year (one scatter census remains one).
    spy = SpyRepository({
        "profile_years": [[2026]],
        "market_entity_rank_by_year": [{2026: (1, ["brand:A"])}],
        "profile_segments_by_year": [
            {2026: SegmentYear(count=1, segments=(share_2026,), scope=shared_2026)},
            {2026: SegmentYear(count=1, segments=(share_2026,), scope=shared_2026)},
        ],
        "duration_family_totals_by_year": [{2026: family_2026}],
        "scope_census_by_year": [
            {2026: (6, 6, True, 4, ObservedBounds(START, END))},
            {2026: (6, 6, True, 5, ObservedBounds(START, END))},
        ],
        "group_missing_dimension_facts_by_year": [{2026: {}}],
        "profile_scatter_by_year": [
            {2026: (1, (1, 12.0, 4, 3, 6, 5), [("A", 12.0, 4, 3, 2, 5)])}
        ],
    })
    service = service_for(spy)
    one_results, one_limit, one_years = await service._all_profile_years_results(
        definition,
        {item.id: item for item in definition.charts},
        graph_by_chart,
        DASH,
        all_base,
        requested,
        "RtgPerSum",
        db=None,
    )
    assert len(names(spy)) == 9, names(spy)
    assert one_years == [2026] and len(one_results) == 3 and one_limit is False
    print("OK all_profile_years 3 charts x 1 year: calls=9 fixed statement count")

    # --- Empty profile years: one observed-bounds statement per non-scatter chart.
    spy = SpyRepository({
        "profile_years": [[]],
        "chart_observed_bounds": [(START, END)],
    })
    service = service_for(spy)
    empty_results, _, empty_years = await service._all_profile_years_results(
        definition,
        {item.id: item for item in definition.charts},
        graph_by_chart,
        DASH,
        all_base,
        [chart(definition, "G07").id],
        "RtgPerSum",
        db=None,
    )
    assert names(spy) == ["profile_years", "chart_observed_bounds"], names(spy)
    assert empty_years == []
    assert empty_results[0].status == DashboardQueryRowStatus.EMPTY
    print("OK all_profile_years empty: calls=", names(spy), "status=empty")

    # --- Coverage (query-level) witness.
    spy = SpyRepository({"observed_range": [(START, START + timedelta(days=11), 12)]})
    service = service_for(spy)
    request = DashboardPackageQueryRequest(audience="A")
    coverage = await service._coverage(
        definition,
        DASH,
        request,
        graph_by_chart,
        db=None,
    )
    assert names(spy) == ["observed_range"]
    assert coverage.observed_date_count == 12 and coverage.observed_gaps is False
    print("OK coverage: calls=", names(spy), "observed_date_count=12 gaps=False")

    # --- Null/zero, legacy and refusal helper semantics.
    assert _observed_value(ObservedMeasure(value=0.0, observed=1)) == TypedValue.of(0.0)
    assert _observed_value(ObservedMeasure(value=None, observed=0)) == TypedValue.unavailable(
        DashboardQueryValueReason.NO_DATA
    )
    zero_family = FamilyRatio(
        raw=ObservedMeasure(value=0.0, observed=1),
        standard=ObservedMeasure(value=0.0, observed=1),
        joint_facts=0,
        joint_raw=0.0,
        joint_standard=0.0,
    )
    assert _family_average(zero_family, 20.0).reason == DashboardQueryValueReason.ZERO_DENOMINATOR
    legacy = _measure_coverage(
        "RtgPerSum",
        _ChartFacts((), _ScopeCensus(facts=0, covered_facts=0, store_covered=False), observed_total=0),
    )
    assert legacy is None
    print("OK null/zero/legacy helpers: zero preserved, NO_DATA, ZERO_DENOMINATOR, legacy=None")

    # --- Shipped limits/timeout defaults and SQLSTATE timeout classifier unchanged.
    defaults = DashboardQueryService(SimpleNamespace(), repository=SpyRepository({}))
    assert defaults.max_rows_per_graph == 2000
    assert defaults.max_rows_total == 20000
    assert defaults.timeout_seconds == 30
    assert defaults.teardown_grace_seconds == 3.0
    assert _is_statement_timeout(
        SimpleNamespace(is_disconnect=False, orig=SimpleNamespace(sqlstate="57014"))
    )
    assert not _is_statement_timeout(
        SimpleNamespace(is_disconnect=True, orig=SimpleNamespace(sqlstate="57014"))
    )
    assert not _is_statement_timeout(
        SimpleNamespace(is_disconnect=False, orig=SimpleNamespace(sqlstate="08006"))
    )
    print(
        "OK defaults/timeout: max_rows_per_graph=2000 max_rows_total=20000 "
        "timeout_seconds=30 teardown_grace=3.0; SQLSTATE 57014 classified, disconnect excluded"
    )

    # --- Dead census helpers have zero callers in production modules and tests.
    def call_sites(paths, symbol):
        found = []
        for path in paths:
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.Call) and (
                    (isinstance(node.func, ast.Name) and node.func.id == symbol)
                    or (
                        isinstance(node.func, ast.Attribute)
                        and node.func.attr == symbol
                    )
                ):
                    found.append((path.as_posix(), node.lineno))
        return found

    targets = list(
        Path("src/mkobi").rglob("*.py")
    ) + list(Path("tests").rglob("*.py"))
    assert call_sites(targets, "_census_coverage") == []
    assert call_sites(targets, "scope_census_with_missing") == []
    print(
        "OK dead helpers: _census_coverage and scope_census_with_missing have 0 call "
        "sites across src/mkobi and tests"
    )

    print("SERVICE_FLOW_OK")


if __name__ == "__main__":
    asyncio.run(main())
```

Exact stdout (`service-flow.log`, SHA-256 `b2f7e4a5018184741382a8f68bb38c98971fbf98f353a81f93ceeb0d57765d36`; the first two lines are the app's development-credential warnings, not witness assertions):

```text
Using default admin username in development environment - set ADMIN_USERNAME for production use
Weak admin username detected: ADMIN_USERNAME uses a known weak value. Set a secure username for production use.
OK G01 complete: calls= ['annual_totals']
OK G01 refusal: calls=annual_totals status=output_limit coverage=None
OK G02 complete: calls= ['annual_shares'] share=0.5 coverage_observed=5
OK G03 complete: calls= ['comparable_ytd_bounds', 'comparable_ytd_totals', 'comparable_ytd_census']
OK G03 refusal: calls= ['comparable_ytd_bounds', 'comparable_ytd_totals', 'comparable_ytd_census'] coverage.observed=5
OK G04 complete: calls= ['weekly_current', 'weekly_prior'] prior=40
OK G04 refusal: calls= ['weekly_current'] coverage=None
OK G05 complete: calls= ['profile_segments', 'duration_family_totals', 'scope_census', 'group_missing_dimension_facts'] family_avg=10.0 missing=1
OK G05 refusal: calls= ['profile_segments'] coverage=None
OK G07 complete: calls= ['profile_segments'] missing=1 measured=3
OK G06/G08/G09/G10 complete: shared profile path calls=['profile_segments']
OK G07 refusal: calls= ['profile_segments'] coverage=None
OK G11 complete: calls= ['profile_scatter', 'scope_census'] aww=5.0 coverage_observed=5
OK G11 refusal: calls= ['profile_scatter', 'scope_census'] coverage.observed=5 measured=0
all_profile_years statuses: ['complete', 'complete', 'complete', 'complete', 'complete', 'complete']
OK all_profile_years 3 charts x 2 years: calls= 9 ['profile_years', 'market_entity_rank_by_year', 'profile_segments_by_year', 'duration_family_totals_by_year', 'scope_census_by_year', 'group_missing_dimension_facts_by_year', 'profile_segments_by_year', 'profile_scatter_by_year', 'scope_census_by_year']
OK all_profile_years 3 charts x 1 year: calls=9 fixed statement count
OK all_profile_years empty: calls= ['profile_years', 'chart_observed_bounds'] status=empty
OK coverage: calls= ['observed_range'] observed_date_count=12 gaps=False
OK null/zero/legacy helpers: zero preserved, NO_DATA, ZERO_DENOMINATOR, legacy=None
OK defaults/timeout: max_rows_per_graph=2000 max_rows_total=20000 timeout_seconds=30 teardown_grace=3.0; SQLSTATE 57014 classified, disconnect excluded
OK dead helpers: _census_coverage and scope_census_with_missing have 0 call sites across src/mkobi and tests
SERVICE_FLOW_OK
```
