---
id: extend-filters
domain: guides
tags:
  - guide
  - filters
  - extensibility
  - howto
related:
  - dashboards-api
  - dashboards-managed-query-api
  - processing-api
  - schema-core
  - data-flow
  - extend-graphs
  - create-dashboard
---

## Purpose

This guide walks developers through extending filter capabilities in the mkobi BI
Dashboard System. It covers the current workflow — from trusted package filter
declarations and the shared evaluation vocabulary to the managed filter panel —
for new filter types or controls. It assumes you have read the
[Dashboards API](../02-dashboards/dashboards-api.md),
[Managed Dashboard Query API](../02-dashboards/dashboards-managed-query-api.md)
and [SPEC.md](../SPEC.md) overview.

For graph extension, see the companion guide: [Extend Graphs](./extend-graphs.md).

> **This file is the single source of truth for filter extension.** A former
> `extend-graphs-filters.md` covered the same two subjects as a partial copy of this
> file and `extend-graphs.md`; it was removed so that one subject has one home.

**The Generic filter routes are retired.** There is no `/api/v1/filters` CRUD, no
dashboard-scoped filter-binding route and no `filter-values` endpoint; those paths
answer `404`. Trusted template packages declare their filters, and package apply
provisions them. The managed query serves option pages and the managed filter
panel renders the declared controls.

## Prerequisites

- Familiarity with the codebase structure (FastAPI backend, React + TypeScript
  frontend, Polars processing) and Clean Architecture/FSD layers
- Familiarity with trusted package definitions:
  [Create Dashboard](./create-dashboard.md)
- The [Managed Dashboard Query API](../02-dashboards/dashboards-managed-query-api.md)
  contract for options, `context_slots`, calculations and coverage
- The [Core Schema](../09-database/schema-core.md) reference for the retained
  `filters` table structure

## Two filter vocabularies

Two declarations answer different questions and must not be aliased:

- **Package control vocabulary** — `PackageControlKind` (`select`, `multiselect`,
  `date_interval`, `segmented`, `number`) describes the controls a trusted package
  declares and the managed query/filter panel can serve.
- **Evaluation vocabulary** — `EvaluableFilterType` (`select`, `multiselect`,
  `date`) in `src/mkobi/models/dashboard.py` is the closed set of declared types a
  submitted filter value can be evaluated against by the shared filter rule.
  `FilterType` remains the **storage** vocabulary on the `filters` table backed by
  the PostgreSQL `filter_type` enum; its `range` label is retained and inert.

### Managed filter controls

A managed (package-bound) dashboard's filter controls are served by the managed
`POST /api/v1/dashboards/{dashboard_id}/package-query` operation. Contextual
options are the same operation's options-only mode: each control declares its
option context on the backend as `context_slots`, derived from the option read
the server executes rather than authored in the package or template. The
frontend keeps a **draft** selection and an **applied** selection; draft edits
do not dispatch chart requests, Apply commits, and restore is options-first. See
[Managed filters](../07-frontend/pages.md#managed-filters-draft-apply-and-restore)
and the [dashboard interaction standard](../07-frontend/architecture.md#dashboard-interaction-standard-normative).

The legacy unmanaged panel (`DashboardFilters`), its `filter-values` client and
its per-field cache were deleted with the Generic dashboard surface. A managed
control never reads `filter-values`; its options come from the package-query
response and are refreshed only when its declared option context or data
generation moves.

## `range` is retired

There is **no** range filter control and no range evaluation:

| Surface | Behaviour |
| ------- | --------- |
| Filters panel | No control. A stored `range` filter renders a **non-blocking warning inside the panel** and **sends no value**. The dashboard is **not** blanked, and this is **not** an empty state |
| Package definition / apply | A filter declaration must use an accepted package control/evaluable type; undeclared or retired values are refused by name at validation |
| Shared evaluability boundary | `EvaluableFilterType` excludes `range`; the shared `DataService.validate_filter_values` refuses a `range`-declared key by name whatever the value shape |
| `FilterType.RANGE` enum member | **Still exists, and is inert.** The label's removal and stored-row migration are deferred to phase 14 (`C14-17`) |
| `filter_type` PostgreSQL label | **Still exists.** The column still accepts `'range'` — retirement is in evaluation, not in the schema |

The `FilterType` / `EvaluableFilterType` split is deliberate: aliasing the
storage enum to evaluability would make the storage vocabulary authoritative and
recreate the defect.

### Adding a type back, or adding a new one, to the evaluable set

A new filter type is only evaluable once **three** declarations agree:

1. `FilterType` — the storage enum, plus an `ALTER TYPE filter_type ADD VALUE` migration.
2. `EvaluableFilterType` — the closed evaluable vocabulary. Omitting it makes the type
   storable through a direct write but un-evaluable at the shared boundary.
3. `DataService.validate_filter_values` — the admissibility rule. A `list` is refused by
   name on every key not declared `multiselect`; a `range`-declared key is refused by
   name unconditionally.

For a new **managed package control**, also add the corresponding
`PackageControlKind` member (and package validation / frontend panel support), as
described below.

## Conceptual Overview

```
Trusted package definition (filters.json + validation)
    │
    ▼
Package apply provisions retained Filter rows / dashboard links
    │
    ▼
Managed query (POST /dashboards/{id}/package-query)
    ├─ options-only read (declared context_slots)
    └─ chart calculation snapshot
    │
    ▼
Managed filter panel (draft / applied / Apply / Discard / restore)
    │
    ▼
MUI control for the declared package control kind
```

**Key design principle:** the backend is the authority for control validity,
option context, admissibility and evaluation; the client renders typed controls
and evidence from the managed query. Adding a new kind is a contract change on
both tiers, never a frontend-only switch.

## Extending filter types

### Step 1: Extend the storage/evaluable vocabulary

Edit `src/mkobi/models/enums.py` for the storage enum (if persisted) and
`src/mkobi/models/dashboard.py` for evaluation:

```python
class FilterType(StrEnum):
    SELECT = "select"
    MULTISELECT = "multiselect"
    RANGE = "range"        # retired and inert; kept until phase 14 (C14-17)
    DATE = "date"
    # SEARCH = "search"    # <-- storage value

class EvaluableFilterType(StrEnum):
    SELECT = "select"
    MULTISELECT = "multiselect"
    DATE = "date"
    # SEARCH = "search"    # <-- required, or the shared boundary refuses it
```

Add the Alembic migration for the PostgreSQL `filter_type` enum when a new
storage label is introduced:

```python
def upgrade() -> None:
    op.execute("ALTER TYPE filter_type ADD VALUE 'search'")
```

### Step 2: Add the package control kind and validation

Add the new control capability to `PackageControlKind` in
`src/mkobi/models/enums.py` and the package validation in
`src/mkobi/dashboard_packages/models.py`. A trusted package filter declaration
must state its canonical binding (row field, measure/parameter, or display
group), chart/control scope and any validation requirements. The package model
uses `extra="forbid"` and strict validation, so an incomplete or unknown
declaration fails at manifest/package validation before apply.

### Step 3: Add the frontend enum mirrors

Update `frontend/src/shared/types/enums.ts` for any vocabulary the client
branches on (`FilterType` when mirrored, `PackageControlKind` for managed
controls):

```typescript
export const FilterType = {
  SELECT: 'select',
  MULTISELECT: 'multiselect',
  RANGE: 'range',
  DATE: 'date',
  // SEARCH: 'search',
} as const
```

Keep string values identical to the backend. The enum-synchronisation suite
asserts the mirrored families exactly.

### Step 4: Add the managed panel control

The live filter panel is the managed control surface in
`frontend/src/features/dashboards/ui/managed/` (used by
`ManagedDashboardView`). Add the control for the new `PackageControlKind` and
render explicit unsupported/refusal states rather than a silent `null` or
control that does nothing. Do **not** add a `FilterField` case to the deleted
unmanaged `DashboardFilters.tsx`; that component no longer exists.

### Step 5: Write the evaluation

Add the evaluation in the shared query path. The current predicates are the
repository's per-key predicates: a **scalar** becomes `dims ->> :key = :value`,
and a **non-empty list** becomes `dims ->> :key IN (…)` over the same `->>`
operator. An **empty list is skipped entirely** — it imposes no constraint, and
it is deliberately not `IN ()`.

A new operator (for example substring search with `ILIKE`) needs its own bound.
The predicates never interpolate and never emit `@>`; `->>` extraction does not
reach the `idx_aggregated_data_dims_gin` index. See
[Indexes](../09-database/indexes.md#4-idx_aggregated_data_dims_gin).

### Step 6: Declare the control's option context

A control whose options depend on another control's value must publish that
dependency on the option-control contract. The declaration is **derived, not
authored**: `DashboardQueryService` evaluates the row context
(`_option_context`, compared through `_option_context_key`) and the
value-expression key (`_option_dim_key`) once per candidate `OptionContextSlot`,
and publishes a slot exactly when moving it changes one of those answers — see
[Declared option dependencies](../02-dashboards/dashboards-managed-query-api.md#declared-option-dependencies-context_slots).

If the control's options read something the request cannot express yet, add the
member to `OptionContextSlot` in `src/mkobi/models/dashboard_query.py`, then
extend the request shape and the read that consumes it. The client builds its
invalidation set only from `context_slots`; when a declaration is absent or
unknown it re-reads every slot — slow but correct, never fewer.

### Step 7: There is no admin form or filter HTTP endpoint to update

**No filter-editing UI or HTTP route exists anywhere in the product.** The global
filter CRUD routes, dashboard filter bindings and filter-values endpoint were
retired; `/api/v1/filters` is a placeholder module that registers no route. A
filter row reaches the database through a trusted package definition applied by
package apply, a seeder or a direct write — not through a public form or route.

## Data Pipeline Implications

Filter types do not change the aggregation pipeline; they affect how users select
dimension values to filter by. The shared worker still rebuilds the
`dashboard_filter_values` vocabulary after a managed ingestion publication as
shared infrastructure and retained history; managed option pages are served by
package-query, not by a standalone filter-values route.

A new filter type that introduces **no new evaluation** needs its control plus
its package/evaluable declarations and the Step 6 option-context derivation. A
new predicate rides the same read statement as the reduction; it is not a reason
to re-process the population, and any completeness count reported beside the
filtered rows comes from that same statement rather than a second one (`PERF-R2`).
See
[Backend Architecture → Single-pass transformation and derived completeness](../06-backend/architecture.md#single-pass-transformation-and-derived-completeness-perf-r1-perf-r2).

## Appendix

### Example: Adding a Search Filter Type

1. Add the storage/evaluable vocabulary (`FilterType.SEARCH` and
   `EvaluableFilterType.SEARCH`) plus the `filter_type` migration.
2. Add the package control capability and validation requirements.
3. Mirror the enum values in `frontend/src/shared/types/enums.ts`.
4. Add the managed panel control for the package control kind.
5. Implement the predicate in the shared query path: `ILIKE '%term%'` against the
   extracted dimension text needs its own bound; it is not expressible as `->>`
   equality or `IN (…)`.
6. Declare any option context the control reads through `OptionContextSlot`
   derivation.

No aggregation-pipeline change is needed: the filter operates on already
aggregated/filtered data against published rows.

### Bound: the retired `range` type is not fully closed

A **retired type is not the same as a closed hole**. A filter value of two
strings — `["0", "100"]` — is indistinguishable on the wire from a legitimate
two-value multiselect. A dashboard that declares **no** filters and receives such
a value is permitted and matched as a membership test. That path is unreachable
from any input the application produces and is not covered for non-browser
clients; it is recorded as a **bound**. The live managed query is the product
read path; the legacy aggregate route is retired.

The same discipline governs option context: a new type whose options depend on
another control's value must publish that dependency on the backend, where the
declaration layer derives it from the executed read. Closing it in the client — a
switch, an allowlist or a hand-written slot list — is the defect rather than the
fix. See [Step 6](#step-6-declare-the-controls-option-context).

## Cross-Links

- [Dashboards API](../02-dashboards/dashboards-api.md) — dashboard metadata, access, package catalog/apply and managed reads
- [Managed Dashboard Query API](../02-dashboards/dashboards-managed-query-api.md) — options pages, `context_slots`, calculations and coverage
- [Processing API](../03-processing/processing-api.md) — managed ingestion batches, processing modes and reset
- [Core Schema](../09-database/schema-core.md) — retained `filters` table, enum types and JSONB columns
- [Processing Schema](../09-database/schema-processing.md) — `aggregated_data`, `dashboard_filter_values`, `processing_configs` and `processing_logs`
- [Database Enums](../09-database/enums.md#4-filtertype) — `FilterType`, `EvaluableFilterType` and the retired `range` label
- [Indexes](../09-database/indexes.md#4-idx_aggregated_data_dims_gin) — what the filter predicates do and do not reach
- [Data Flow](../00-overview/data-flow.md) — end-to-end managed ingestion-to-display pipeline
- [Frontend Architecture → Dashboard interaction standard](../07-frontend/architecture.md#dashboard-interaction-standard-normative) — draft/applied boundary, render isolation, declared dependencies and evidence-based Apply
- [Extend Graphs](./extend-graphs.md) — how to add graph types (companion guide)
- [Create Dashboard](./create-dashboard.md) — trusted template package authoring path
