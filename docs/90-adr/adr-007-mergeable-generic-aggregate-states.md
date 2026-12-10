---
id: adr-007-mergeable-generic-aggregate-states
domain: adr
tags:
  - aggregation
  - append
  - mergeable-state
  - generic-dashboards
  - metric-keys
  - storage
related:
  - decision-register
  - processing-api
  - schema-processing
  - adr-006-graph-identity-and-shared-host-graphs
---

# ADR-007: Mergeable Aggregate States for Generic Dashboard Metrics

## Status

Proposed — awaiting the owner ruling requested at the end of this record. This task ships no production change.

## Date

2026-12-10

## Context

Additive APPEND is the owner-ruled target semantics for every dashboard, but it is only correct where the stored row is additive. Managed package rows already store additive primitives: four measure sums, per-measure observed counts, joint pair counts and sums, the eligible-fact count and coverage. Generic dashboards do not. `AggregationService.aggregate_for_dashboard` writes one **finished** value per metric, keyed `f"{metric}_{agg}"` by `build_measure_key`, where `agg` is the dashboard's configured `ProcessingConfig.metric_agg`. `AGG_FUNC_MAP` implements every `AggregationFunctionEnum` member — `sum`, `mean`, `count`, `min`, `max`, `median`, `std`, `var`, `first`, `last` — as a finished Polars reduction.

`StorageManager._bulk_upsert` and its `_write_set_based` statement are shared by managed publication and the legacy upload path, and their conflict action assigns `metrics = excluded.metrics`. A merge that "adds the metrics" would therefore corrupt every non-additive function, and replace-by-key never combines. The owner scoped the shipped merge to the managed write contract (decision-register `TRR-R5`) and asked for this separate design of the mergeable generic state. The overlap standard that consumes that state is product-wide (`TRR-R8`), so a generic dashboard joins it only once this record is ruled and implemented.

## Decision

**Recommended option: a per-function mergeable aggregate state, with explicit refusals where no bounded exact state exists.** No product-wide merge ships from this record: the shipped scope stays managed-only until the owner rules and a separate implementation task lands. This task changes no production code and no stored data.

### The universal combination rule

A merge combines the underlying aggregate **components** of two rows mathematically correctly. It never sums finished values, and it never turns a derived ratio into an additive one. A row that carries no components for its function is not mergeable: APPEND is refused and the replacement path is RESET + LOAD (generic/legacy only — not the managed upload contract, whose one operation is APPEND).

### Per-function classification and the state each one needs

| Function | Class | State the row must carry | Merge |
|---|---|---|---|
| `sum` | additive | `sum` (null when every observed value was null) | add; null + value = value |
| `count` | additive | `count` = non-null count | add |
| `min` | mergeable by function | `min` | min of both |
| `max` | mergeable by function | `max` | max of both |
| `mean` | derivable from a named sufficient statistic | `count` (non-null) and `sum` | `(sum1 + sum2) / (n1 + n2)`; the merged mean is derived, never summed |
| `var` | derivable from a named sufficient statistic | `count`, `sum`, `sum_of_squares`, or the Welford triple `count`, `mean`, `m2` | `m2 = m2₁ + m2₂ + δ²·n1·n2 / (n1 + n2)`, `var = m2 / (n − ddof)` |
| `std` | derivable from a named sufficient statistic | same state as `var` | `sqrt(merged var)` |
| `median` | not mergeable from a finished value | the exact multiset of non-null values, or an exact order-statistics structure — unbounded in a JSONB row; a bounded histogram or quantile sketch is approximate | refused for APPEND; RESET + LOAD (generic/legacy) |
| `first` | not mergeable from a finished value | a declared ordering key stored with the value, plus a tie rule — the input row order is not persisted | with a declared unique ordering key: pick by key; without one: refused |
| `last` | not mergeable from a finished value | same as `first` | same as `first` |

Null convention: Polars skips nulls in `sum`, `mean`, `min`, `max`, `var`, `std` and `median`, and `count` returns the non-null count (not the row count), so the state must carry the non-null count and a merge must never reconstruct a denominator from a finished ratio. `first` and `last` observe position, so their state includes nulls. `var` and `std` use the sample convention (`ddof=1`) that `AGG_FUNC_MAP` already applies; the state must pin `ddof` so a merged value uses the same denominator. Float sums are order-sensitive: sequential merges and one full pass agree only within a documented tolerance (the existing convention is 1e-6); counts are exact.

### Why summing stored values is wrong, and the correct combination

- **`mean`** — rows `(count 2, mean 10)` and `(count 8, mean 20)`: summing the stored means yields 30, which is no mean of anything; averaging them yields 15, which ignores the weights. The single pass is `(2·10 + 8·20) / 10 = 18`. `mean` is derivable only from `sum` and `count`.
- **`median`** — rows `{1, 100, 101}` (median 100) and `{2, 3, 4}` (median 3): no function of 100 and 3 gives the union's median 3.5 (`(3 + 4) / 2`). The median is an order statistic of the union, so a merge needs the union's ordering information, not the two medians.
- **`std`** — rows `{1, 3}` (n=2, sample `var` 2) and `{10, 14}` (n=2, sample `var` 8): adding the standard deviations gives 4.243 and averaging 2.121; the single pass over `{1, 3, 10, 14}` gives `m2 = 110`, `var = 110 / 3 ≈ 36.667`, `std ≈ 6.055`. The pooled formula `m2 = m2₁ + m2₂ + (mean₁ − mean₂)²·n1·n2 / (n1 + n2)` needs `count` and `m2`, which no finished `std` carries.

### Metric-key and row shape

The finished measure key stays `f"{metric}_{agg}"`; readers, the worker's expected-key contract and `build_measure_key` already agree on that spelling. The components live in one reserved object in the same `metrics` document, following the existing reserved-prefix convention (`__mkobi_coverage`, and the worker's `_`-prefixed helper exclusion), keyed by the finished measure key:

```json
"metrics": {
  "revenue_mean": 12.5,
  "__mkobi_state": {
    "revenue_mean": {"function": "mean", "count": 40, "sum": 500.0}
  }
}
```

The finished key remains the read projection and is always derived from the components: `finished == apply(function, state)`. A merge reads only `__mkobi_state` from both rows, combines the components and writes the derived finished key and the merged state together in one statement. A row that carries a finished key but no state for it is legacy and is refused for APPEND until it is re-uploaded.

### Seams it would change (named, not edited by this record)

- `AggregationService.aggregate_for_dashboard` and `AGG_FUNC_MAP` — produce the components beside the finished value.
- `measure_keys.build_measure_key` and `resolve_metric_agg` — the one spelling shared by the writer, the APPEND contract and the read projection.
- `StorageManager._bulk_upsert` and `StorageManager._write_set_based` — the conflict action selects the merge by write contract or by the row's state; it never becomes a global sum.
- `ProcessingConfig.metric_agg` — selects the function, so a stored state's `function` must match the configured one; a mismatch is refused.

### Storage, write-path cost and migration

- **Storage:** one reserved object per row. `sum`/`count` need one number, `min`/`max` one, `mean` two, `var`/`std` three. That is roughly 1–3 extra numbers per metric — small against the JSONB row, non-zero at millions of rows.
- **Write path:** the aggregation step computes the extra reductions in the same group-by (cheap); the merge becomes a per-function expression instead of `excluded.metrics`, so publication costs more than replace. Measure it on a fixture before promising a bound.
- **Migration:** `sum`, `count`, `min` and `max` finished values are already their own state, so those rows can be adopted in place. `mean`, `var` and `std` finished values cannot yield `count`, `sum` or `sum_of_squares`, and there is no persistent raw store to recompute from, so the only correct migration is a re-upload. `median`, `first` and `last` stay non-mergeable. A backfill that guesses components is unacceptable.

### Refusal behaviour

APPEND is refused with a problem+json refusal (reusing the existing validation vocabulary until a dedicated stable code is ruled) when: the function has no exact bounded state (`median`; `first`/`last` without a declared ordering key); the stored row lacks the state the function needs (legacy `mean`/`var`/`std`); ordering keys tie with different values; or the stored state's `function` disagrees with `ProcessingConfig.metric_agg`. The refusal names RESET + LOAD as the replacement path in the generic/legacy path only; it is not a step of the managed upload contract.

## Consequences

- **Positive:** `sum`, `count`, `min`, `max`, `mean`, `var` and `std` gain an exact merge from a bounded, small state; the universal target becomes attainable for seven of the ten functions.
- **Positive:** the rule is explicit and testable — no merge may read a finished value, and no ratio becomes additive.
- **Neutral:** reads keep the finished key, so current generic dashboards render unchanged; the state is additive metadata beside it.
- **Negative:** `median`, `first` and `last` stay replace-only, so a product-wide APPEND is a partial merge with a per-function refusal, not one universal arithmetic.
- **Negative:** legacy `mean`/`var`/`std` dashboards must be re-uploaded before they can merge; the rollout needs an operator instruction and a measured publication cost.
- **Unchanged until ruled:** the shipped merge stays scoped to the managed write contract; generic APPEND keeps replace-by-key.

## Rejected alternatives

1. **Sum every stored value (the implicit reading of "additive APPEND").** Wrong for `mean`, `var`, `std`, `median`, `first` and `last`; it silently changes dashboard values.
2. **Refuse APPEND for every non-additive metric and keep the stored shape.** Correct but gives up the exact merge available to `sum`/`count`/`min`/`max`/`mean`/`var`/`std` and keeps a blanket replace for most dashboards.
3. **Keep replace-by-key for generic dashboards indefinitely and document the asymmetry.** Abandons the owner's universal target without a technical reason and lets the managed and generic contracts diverge permanently.
4. **A quantile sketch or bounded histogram for `median`.** Approximate, not the single-pass value; it violates the exactness rule unless the owner accepts an approximation as a separate product decision.
5. **Retain every value to merge `median` exactly.** Exact but unbounded and larger than the aggregates it replaces; it is a raw store by another name.
6. **Merge `first`/`last` by input row order.** The order is not persisted and differs between batches and workers, so the result is not reproducible.

## Ruling request

Addressed to the owner: adopt the per-function mergeable state above — with `median` and unordered `first`/`last` refused — as the generic APPEND target, and rule the rollout: in-place adoption for `sum`/`count`/`min`/`max`, re-upload for `mean`/`var`/`std`, refusal for `median`/`first`/`last`; or choose a different option from the rejected list. The decision-register row is the owner's write. Until that ruling and a separate implementation task, no generic merge ships and the scope stays managed-only.

## Related

- [Decision Register](../00-overview/decision-register.md) — `TRR-R8`, the product-wide APPEND overlap standard this state would let generic dashboards join (successor to `TRR-R4`); `TRR-R5`, the managed-only scope and universal target
- [Processing API](../03-processing/processing-api.md)
- [Schema Processing](../09-database/schema-processing.md)
- [ADR-006: Graph Identity and Shared Host Graphs](./adr-006-graph-identity-and-shared-host-graphs.md)
