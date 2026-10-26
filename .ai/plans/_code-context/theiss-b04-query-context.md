# Theiss B04 preparatory query context

Independent Auditor, 2026-10-26. Static evidence only; no tests or real exports read. Root preserved the returned findings. B02 and B03 interfaces require refresh after acceptance. No implementation approach selected.

## Reusable query seams

- `api/routes/data.py::get_aggregated_data_endpoint` checks dashboard VIEW access, verifies graph ownership, and preserves AppException. Keep these boundaries for managed queries.
- `db/models/aggregated_data.py::AggregatedData` supplies per-dashboard/per-graph JSONB bases and composite indexes. Never sum across graph families.
- `db/repositories/aggregated_data_repo.py::_response_columns_only` avoids eager relationship loading.
- Accepted `dashboard_packages/models.py::{PackageChartDefinition,PackageFilterDefinition,PackageMetricsDefinition,PackageScatterDefinition}` and Theiss JSON resources declare chart semantics, canonical fields, scopes, measure families and ISO/YTD behavior.

## Concrete blockers

1. **HIGH: reduction happens too late.** `DataService.get_bounded_aggregated_data` calls `AggregatedDataRepository.get_by_graph_id_limited`, which orders saved rows by ID and limits them before calculation. Multiple advertisers/dates/source-channel variants remain separate. Managed totals require complete eligible-base regrouping before final output bounds; simply removing limits would abandon existing memory protection.
2. **HIGH: legacy filters cannot express managed controls.** `_graph_filter_conditions` treats supplied keys as JSONB equality/list predicates. `DataService.validate_filter_values` implements legacy type admissibility, not package semantics. Inclusive dates, required single audience, selected measure, display-brand folding, profile-year scope and numeric threshold need distinct evaluation. Brand must never become exclusion; G11 must ignore general period/profile year.
3. **HIGH: calculations are absent from current reads.** `DataService.get_bounded_aggregated_data` only merges dims/metrics. `aggregate_transforms._calculate_share` returns zero for zero denominators, conflicting with managed unavailable semantics. OTHERS must pool additive bases before shares, duration Av and weekly thresholding. G05 needs the declared ordinary/Sales raw-standardized pair; G10 needs channel regrouping.
4. **HIGH: existing YoY is unsuitable for G04/G11.** `aggregate_transforms._calculate_yoy` calculates shifted percentage growth, not prior ISO-week absolute totals. No inspected query service implements current business-clock ISO-YTD, strict active-week counting, all-period AWW numerator or displayed-group summaries. Accepted resource policies already specify these outcomes.
5. **HIGH: response cannot represent required unavailable values.** `models/data.py::GraphDataResponse.data` excludes None. Existing responses lack dataset/definition revision, effective scope, comparison/denominator policy, observed coverage, unavailable reasons and year-specific scatter summaries. Stored host graph config does not contain complete resource semantics.
6. **HIGH: revision consistency is unresolved.** The route performs separate graph reads/counts and sequential chart requests without expected revision metadata. `db/session.py::get_async_engine` sets no explicit isolation level. Shared session use alone is insufficient evidence of a coherent dashboard generation during publication/reset.
7. **MEDIUM: contextual option ownership needs assignment.** `FilterValuesService.get_filter_values` reads materialized lists by dashboard/filter name without row context or revision. Accepted controls declare exclusion of their own selection when calculating options. Clarify B04 ownership before B05 builds against this boundary.

## Integration constraints

- Storage canonicalizes scalar dimensions to strings: `data/storage/manager.py::_canonicalize_dim_scalar`. Base chart grain retains date, not year/week; derive calendar/ISO groups from persisted daily dates.
- Uncommitted B02 `DashboardPackageBinding`, `DashboardPackageDataState`, `canonical_filter_fields` and `ManagedDashboardGuard.readable` are promising integration seams, not accepted interfaces. Host projections namespace filter names and retain full semantics in the binding snapshot.
- B03 research proposes exact unsuffixed measure IDs, unlike legacy `AggregationService.aggregate_for_dashboard` aliases. Confirm actual committed keys, daily grain, publication revision and reset behavior before planning.

## Focused acceptance checks

Grouping beyond legacy caps; all four distinct measures; empty selection means all OTHERS; pooled weekly6+6 exceeds10; weekly5,20,8 gives active1/AWW33; undefined AWW excluded from mean while known zero active count remains; duration-zero contribution and family-invariant Av; ISO New Year/week53/current partial week; concurrent publication/reset; preserved unmanaged filter/cap/permission behavior.

Remaining unknowns: accepted B02/B03 signatures, actual database isolation/interleavings, grouped query cardinality/memory, typed response and contextual-option ownership. This is preparatory context, not runtime acceptance.
