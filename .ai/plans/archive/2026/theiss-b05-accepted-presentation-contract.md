# Accepted B05 annotation and scope contract

Date: 2026-10-28. Gate: **THEISS-B05-ANNOTATION-REFRESH — GO**.

## Purpose and evidence

This note accepts the wire interface needed by B05 slice 4. It does not accept
the renderer implementation, browser behavior, D01 domain-documentation update,
or final operational gates. Slice 2/3 dependencies remain separate.

Accepted backend: R1 `a8c39376`, R2 `40017a69`, R3 `893d9097`. Independently
inspected `ChartAnnotation`, `TypedValue`, `QueryWeekScope`, `QueryScope`,
`ChartResult`, `DashboardQueryGeneration`, the annotation/reason StrEnums,
`_weekly_chart`, `_scatter_chart`, `_profile_chart`, `_stack_annotations`,
`_finalize`, and the frozen Theiss `charts.json` flags.

The coordinator's accepted PostgreSQL run `81790` passed **445 tests in 176.19s**,
including calculation/API/options/snapshot/deadline suites and configuration.
No broad suite was repeated for this gate. Literal examples below come from the
independent source rows in `query_fixtures.py` and these calculation tests:

- `test_server_stack_totals_and_duration_annotation_contract` covers all four
  measures and exact annotation serialization.
- `test_g04_week_scopes_clip_interval_across_iso_years` and
  `test_g04_missing_prior_week53_and_zero_stack_are_explicit` cover clipping,
  complete prior weeks, known zero, and impossible prior ISO week 53.
- `test_g11_ignores_disjoint_global_dates_and_profile_year`,
  `test_g11_week53_retains_current_and_marks_entire_prior_unavailable`,
  `test_g11_no_current_data_does_not_fall_back_to_latest_observed_year`, and
  `test_g11_standardized_b_undefined_but_zero_count` cover the scope/reason cases.

## Accepted interface and required interpretation

| Element | Accepted wire contract |
| --- | --- |
| Annotation | Required `key`, `value: TypedValue`, `kind`, `dimensions`; no position field. |
| Kind | `duration_average` or `stack_total`; mirror `DashboardQueryAnnotationKind` and remove its temporary `SERVER_ONLY_FAMILIES` entry in slice 4. |
| Dimensions | Object values are strings, integers, or null. Numeric dimensions on the wire are integers. |
| Duration Av | `kind=duration_average`, `key=<group_id>`, `dimensions={group:<group_id>}`. |
| Annual total | `kind=stack_total`, `key=stack:year:<year>`, `dimensions={year:<integer>}`. |
| Weekly total | `kind=stack_total`, `key=stack:iso:<year>:<week>`, `dimensions={iso_year:<integer>,iso_week:<integer>}`. |
| Typed value | A finite numeric `value` and null `reason`, or null `value` and explicit reason. Known zero is numeric zero. |
| Weekly period | Required ISO year/week integers, full/effective date strings, partial boolean; nullable prior date pair/reason. |
| Query scope | Existing nullable fields plus serialized `weekly_periods: []` default and nullable `prior_date_start`, `prior_date_end`, `prior_reason`. |

`QueryWeekScope` prior dates are both present with null reason, or both null with
`missing_iso_week`. G11's ISO scope uses the same paired prior-window invariant.
There is one weekly-period entry per returned ISO bucket, independent of brand
count. Effective dates describe the selected interval's clipping, not observed
row completeness. Its prior baseline is the complete matching ISO week even when
current effective dates are clipped.

G11 uses the server business clock: ISO week 1 Monday through the reference date,
and the prior ISO year through the matching week's Sunday. It ignores general
date controls and profile year. **`profile_year` serializes as null**, rather than
being omitted; the task's wording "absent" means no profile-year scope applies.
The server supplies `current_partial_week`; Sunday is false. `weekly_periods` is
empty for G11 because its ISO range is represented by the scope-level fields.

## Representative serialized examples

This JSON groups model-serialized examples for handoff; these grouping keys are
not additional API fields. Annotation arrays occupy `ChartResult.annotations`,
scopes occupy `ChartResult.scope`, points occupy `scatter_points`, and comparisons
occupy `comparisons`. The ordinary measure is `RtgPerSum` unless stated otherwise.
The undefined-duration example represents the verified zero-denominator code
branch with a synthetic zero raw-family total, rather than the nonzero B row in
the ordinary source fixture.

```json
{
  "annual_annotations": [
    {"key":"stack:year:2025","value":{"value":100.0,"reason":null},"kind":"stack_total","dimensions":{"year":2025}},
    {"key":"stack:year:2026","value":{"value":500.0,"reason":null},"kind":"stack_total","dimensions":{"year":2026}}
  ],
  "weekly_annotations": [
    {"key":"stack:iso:2026:2","value":{"value":100.0,"reason":null},"kind":"stack_total","dimensions":{"iso_year":2026,"iso_week":2}},
    {"key":"stack:iso:2026:3","value":{"value":400.0,"reason":null},"kind":"stack_total","dimensions":{"iso_year":2026,"iso_week":3}}
  ],
  "duration_annotations": [
    {"key":"brand:A","value":{"value":16.0,"reason":null},"kind":"duration_average","dimensions":{"group":"brand:A"}},
    {"key":"others","value":{"value":0.0,"reason":null},"kind":"duration_average","dimensions":{"group":"others"}}
  ],
  "sales_duration_annotation": {"key":"brand:A","value":{"value":9.2,"reason":null},"kind":"duration_average","dimensions":{"group":"brand:A"}},
  "undefined_duration_annotation": {"key":"brand:B","value":{"value":null,"reason":"zero_denominator"},"kind":"duration_average","dimensions":{"group":"brand:B"}},
  "known_zero_annotation": {"key":"stack:iso:2026:53","value":{"value":0.0,"reason":null},"kind":"stack_total","dimensions":{"iso_year":2026,"iso_week":53}},
  "missing_observed_prior_comparison": {"key":{"iso_year":2026,"iso_week":3,"group":"brand:A"},"values":{"prior":{"value":null,"reason":"no_prior_data"}}},
  "clipped_weekly_scope": {
    "audience":"A1","category":null,"advertisers":[],"date_start":"2025-12-27","date_end":"2026-01-06","profile_year":null,
    "iso_year":null,"iso_week_start":null,"iso_week_end":null,"current_partial_week":true,"active_week_threshold":null,
    "weekly_periods":[
      {"iso_year":2025,"iso_week":52,"week_start":"2025-12-22","week_end":"2025-12-28","effective_start":"2025-12-27","effective_end":"2025-12-28","current_partial_week":true,"prior_start":"2024-12-23","prior_end":"2024-12-29","prior_reason":null},
      {"iso_year":2026,"iso_week":1,"week_start":"2025-12-29","week_end":"2026-01-04","effective_start":"2025-12-29","effective_end":"2026-01-04","current_partial_week":false,"prior_start":"2024-12-30","prior_end":"2025-01-05","prior_reason":null},
      {"iso_year":2026,"iso_week":2,"week_start":"2026-01-05","week_end":"2026-01-11","effective_start":"2026-01-05","effective_end":"2026-01-06","current_partial_week":true,"prior_start":"2025-01-06","prior_end":"2025-01-12","prior_reason":null}
    ],
    "prior_date_start":null,"prior_date_end":null,"prior_reason":null
  },
  "missing_week53_weekly_scope": {
    "audience":"A1","category":null,"advertisers":[],"date_start":"2026-12-30","date_end":"2027-01-01","profile_year":null,
    "iso_year":null,"iso_week_start":null,"iso_week_end":null,"current_partial_week":true,"active_week_threshold":null,
    "weekly_periods":[{"iso_year":2026,"iso_week":53,"week_start":"2026-12-28","week_end":"2027-01-03","effective_start":"2026-12-30","effective_end":"2027-01-01","current_partial_week":true,"prior_start":null,"prior_end":null,"prior_reason":"missing_iso_week"}],
    "prior_date_start":null,"prior_date_end":null,"prior_reason":null
  },
  "g11_sunday_scope": {
    "audience":"A1","category":null,"advertisers":[],"date_start":"2025-12-29","date_end":"2026-01-18","profile_year":null,
    "iso_year":2026,"iso_week_start":1,"iso_week_end":3,"current_partial_week":false,"active_week_threshold":10.0,"weekly_periods":[],
    "prior_date_start":"2024-12-30","prior_date_end":"2025-01-19","prior_reason":null
  },
  "g11_week53_scope": {
    "audience":"A1","category":null,"advertisers":[],"date_start":"2025-12-29","date_end":"2026-12-31","profile_year":null,
    "iso_year":2026,"iso_week_start":1,"iso_week_end":53,"current_partial_week":true,"active_week_threshold":10.0,"weekly_periods":[],
    "prior_date_start":null,"prior_date_end":null,"prior_reason":"missing_iso_week"
  },
  "g11_missing_current_point": {"group":{"kind":"brand","value":"A","id":"brand:A","label":"A"},"iso_year":2027,"x":{"value":null,"reason":"no_current_data"},"y":{"value":null,"reason":"no_defined_aww"},"active_weeks":{"value":null,"reason":"no_current_data"}},
  "g11_missing_observed_prior_point": {"group":{"kind":"brand","value":"C","id":"brand:C","label":"C"},"iso_year":2025,"x":{"value":null,"reason":"no_prior_data"},"y":{"value":null,"reason":"no_defined_aww"},"active_weeks":{"value":null,"reason":"no_prior_data"}},
  "g11_missing_iso_prior_point": {"group":{"kind":"brand","value":"A","id":"brand:A","label":"A"},"iso_year":2025,"x":{"value":null,"reason":"missing_iso_week"},"y":{"value":null,"reason":"missing_iso_week"},"active_weeks":{"value":null,"reason":"missing_iso_week"}},
  "g11_zero_qualifying_point": {"group":{"kind":"brand","value":"B","id":"brand:B","label":"B"},"iso_year":2026,"x":{"value":0.0,"reason":null},"y":{"value":null,"reason":"no_qualifying_weeks"},"active_weeks":{"value":0.0,"reason":null}}
}
```

The last point uses `StandRtgPerSum`: B has observed data and a known zero count,
but undefined AWW. `SalesRtgPerSum` gives A the supplied Av 9.2; ordinary Av is
16.0, and the pooled zero-duration group has Av 0.0. These are family ratios,
not averages calculated from the displayed segment labels.

## Missing periods, observed data, and rendering rules

- An impossible matching prior ISO week 53 has null prior dates and
  `missing_iso_week`; no substitute week 52 or zero is allowed. G11's current
  endpoints remain available; all its prior point and summary values use this
  reason. A complete current result is not a wholly unavailable chart merely
  because its prior scope is impossible.
- A real period with no observed matching data retains its valid date pair and
  null scope reason. G04's comparison uses `no_prior_data`. G11's count/active
  values use `no_current_data` or `no_prior_data`; its undefined AWW uses
  `no_defined_aww`. These are distinct from `missing_iso_week`.
- Observed rows with zero qualifying weeks have numeric zero counts and
  `no_qualifying_weeks` for AWW. Never draw an unavailable AWW at zero.
- Use resource `segment_labels`: absolute labels use each supplied row's
  `values.value`; percent labels use its supplied `values.share`, formatted as
  a percentage. `show_totals` selects supplied `stack_total` annotations.
  `show_duration_average` selects `duration_average` by its group dimension.
  Do not dispatch these semantics by chart ID or sum browser traces for totals.
- Map annual/weekly total dimensions to the matching category and position at
  the supplied typed total. Format only; real zero remains visible and an
  unavailable annotation remains unavailable. There is no wire position field.
- G04 details present each server period once, with full/effective dates and full
  prior dates/reason. G11 presents server ISO range, effective current dates,
  partial flag, reference date/timezone, and prior window/reason. Never derive
  ISO boundaries, flags, prior periods, or completeness in the browser.
- `coverage=observed_only` remains an evidence limitation. A complete week scope
  and `current_partial_week=false` do not assert complete source ingestion.

## Preserved response and ownership boundaries

The response's full generation contains dashboard/package identity, schema and
package versions, definition revision, contract fingerprint, definition
fingerprint, published revision, and reset epoch. Preserve all nine fields in
compatibility guards. The request's expected-generation signal remains its four
accepted revision/reset/definition/fingerprint fields, compared inside the same
fresh authorized Repeatable Read snapshot as the results.

Complete-chart counts describe the complete grouped result. An `output_limit`
chart carries its exact positive true count, zero returned rows,
`unavailable_reason=output_limit`, and no rows/comparisons/annotations/scatter
payload or partial totals. Empty charts carry zero counts and no fabricated
annotations. G11 counts paired endpoints over actual groups present in either
comparison window; absent-in-both selections do not create points. Respect
typed reasons and existing empty/unavailable/output-limit states independently.

This gate accepts production shapes and literal semantics for typed fixtures.
Renderer tests should deliberately supply totals different from their segment
sums to prove direct consumption. The gate does not require a new runtime parser;
the existing axios typed-response boundary remains the selected architecture.

Focused local model validation round-tripped all 18 examples through the accepted
Pydantic models with `model_validate_json` and `model_dump(mode="json")`, including
integer annotation dimensions. Four invalid cases were rejected: absent required
annotation fields, a half prior-date pair, missing ISO-week reason, and a numeric
zero carrying an unavailable reason. This was a model-contract check only.
