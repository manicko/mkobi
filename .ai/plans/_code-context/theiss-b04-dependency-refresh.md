# B04 dependency refresh

Independent Auditor, 2026-10-27. Static refresh after accepted A/B, with C implementation pending. Baseline theiss-b04-query-context.md remains valid. No code edits, tests or real-file reads.

## Accepted foundations

B96895c44 reduces each frozen graph grain using four unsuffixed measures and globally unique merged keys. Runtime graph UUID comes from the frozen mapping. Storage canonicalizes dimension scalars to strings. Bases retain date/audience/category/advertiser/brand/raw source_channel and declared profile segments; G10 retains derived display channel too. Preprocessing year/ISO fields generally do not survive grouping: derive them from persisted dims.date.

B02 binding.snapshot/runtime maps/fingerprints/readable guard are authoritative. C will atomically publish data/options/state, advance revision/reset epoch and preserve revision on empty APPEND; refresh exact accepted C interfaces before B04 planning. Imported static options, including C's derived profile years, do not replace contextual options.

## Existing seams

- api/routes/data.py::get_aggregated_data_endpoint: VIEW/ownership checks, legacy JSON filters and raw budgets.
- DataService.get_bounded_aggregated_data: readable guard, raw limited read, separate count, flattened rows.
- AggregatedDataRepository._graph_filter_conditions: unconditional equality/list predicates; get_by_graph_id_limited caps before reduction. Preserve legacy behavior for unmanaged dashboards.
- models/data.py response contracts cannot express nullable derived values, effective scopes/revision/coverage/scatter summaries.
- FilterValuesService/API expose static owned-name lists only.
- PackageChart/Filter/Metrics/Scatter definitions are authoritative; Graph.config is a projection.
- Reads must select exactly the intended graph base, not sum equivalent graph families.

## Research gates

1. Request-wide generation consistency: default shared sessions alone do not guarantee one snapshot across binding/state/options/eleven reads. Define snapshot/expected-revision behavior and prove publication/reset races.
2. Complete eligible server regrouping before output limits, ratios and AWW; no raw-row truncation.
3. Typed absent versus known zero versus denominator-zero/undefined AWW; summaries per year.
4. Audience required single; display-brand folding; selected measure and duration family; profile year G05-G10 only; threshold G11 only.
5. Contextual options exclude own selection, obey applicable row filters, derive years/date bounds and ignore measure/brand-folding/threshold as eligibility.
6. Injectable business clock/Europe-Podgorica ISO YTD; global dates/profile year never override G11.
7. Observed eligible dates do not prove source completeness or zero advertising.
8. Display group identity must distinguish actual clean brand OTHERS from pooled OTHERS.
9. Stored date/duration strings require allowlisted casts/order; no arbitrary client keys.

No new business uncertainty. B04 implementation remains gated on C acceptance and its own planning/validation.
