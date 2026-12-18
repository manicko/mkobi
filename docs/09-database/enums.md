---
id: enums
domain: database
tags:
  - strenum
  - postgresql-enum
  - user-role
  - graph-type
  - filter-type
  - processing-status
  - upload-mode
related:
  - schema-core
  - schema-processing
  - schema-access
  - indexes
---

# Database Enums (StrEnum)

## Overview

All fixed values in the system are defined as `StrEnum` classes in `src/mkobi/models/enums.py`. StrEnum members are string-valued, making them directly serializable and compatible with PostgreSQL ENUM types.

**Total StrEnum classes:** 53

This page documents the families that carry a storage, wire or package-contract
role on the pages it cross-links — aggregate storage, the managed query and
options contract, the managed batch contract and the package manifest. The
remaining classes live in the same module and are documented by the flow page
that owns them (ingestion batches, the reconciler, package validation). The
reference table and the detailed definitions are numbered independently, so a
table number is not the number of the detailed section that describes the same
class.

---

## Reference Table

| #  | Class Name               | Values                                          | PostgreSQL ENUM       | Used In Table(s)         |
| -- | ------------------------ | ----------------------------------------------- | --------------------- | ------------------------ |
| 1  | `UserRole`               | `admin`, `editor`, `viewer`                     | `user_role`           | `users`                  |
| 2  | `DashboardPermission`    | `view`, `edit`, `admin`                         | `dashboard_permission_level` | `dashboard_access` |
| 3  | `GraphType`              | `bar`, `line`, `pie`, `table`, `scatter`        | `graph_type`          | `graphs`                 |
| 4  | `FilterType`             | `select`, `multiselect`, `range` (**retired, inert**), `date` | `filter_type`         | `filters`                |
| 5  | `RegistrationStatus`     | `pending`, `approved`, `rejected`               | `registration_status` | `registration_requests`  |
| 6  | `UploadMode`             | `overwrite`, `append`                           | —                     | API parameter            |
| 7  | `ProcessingStatus`       | `started`, `uploaded`, `queued`, `processing`, `completed`, `failed` | `processing_status` | `processing_logs` |
| 8  | `EnvironmentEnum`        | `production`, `staging`, `development`, `test`  | —                     | Configuration            |
| 9  | `MimeTypeEnum`           | `text/csv`, `application/gzip`, `application/x-gzip` | —              | Upload validation        |
| 10 | `FileExtensionEnum`      | `csv`, `csv.gz`                                 | —                     | Upload validation        |
| 11 | `AggregationFunctionEnum`| `sum`, `mean`, `count`, `min`, `max`, `median`, `std`, `var`, `first`, `last` | — | Processing config |
| 12 | `FilterOperatorEnum`     | `==`, `!=`, `>`, `<`, `>=`, `<=`               | —                     | Filter logic             |
| 13 | `OrientationEnum`        | `v`, `h`                                        | —                     | Graph config (JSONB)     |
| 14 | `BarmodeEnum`            | `group`, `stack`                                | —                     | Graph config (JSONB)     |
| 15 | `YoyModeEnum`            | `absolute`, `percent`                           | —                     | Graph config (JSONB)     |
| 16 | `ButtonVariant`          | `primary`, `secondary`, `success`, `danger`, `warning`, `info`, `light`, `dark` | — | `Layout vocabulary only (not enforced)` |
| 17 | `ComponentSize`          | `sm`, `md`, `lg`                                | —                     | `Layout vocabulary only (not enforced)` |
| 18 | `LeaseAcquisitionResult` | `acquired`, `not_acquired`, `unreachable`       | —                     | Redis reconciler lease acquisition |
| 19 | `ReconcilerLeaseState`   | `unknown`, `holder`, `not_holder`, `unprotected` | —                    | Redis reconciler lease reporting  |
| 20 | `ErrorCode`              | `UPPER_SNAKE_CASE` API error codes              | —                     | RFC 9457 error responses          |
| 21 | `DashboardQueryGroupKind` | `brand`, `others` | — | Managed chart display groups |
| 22 | `DashboardQueryRowStatus` | `complete`, `empty`, `output_limit`, `unavailable` | — | Managed chart result availability |
| 23 | `DashboardQueryCoverage` | `observed_only`, `uncomputed` | - | Managed query coverage reporting |
| 24 | `DashboardQueryValueReason` | `no_data`, `no_current_data`, `no_prior_data`, `zero_denominator`, `no_qualifying_weeks`, `no_defined_aww`, `missing_iso_week`, `output_limit` | — | Why a managed-query value is unavailable |
| 25 | `OverlapLevel`         | `none`, `date_overlap`, `key_overlap`             | —                     | Managed APPEND overlap classification (`BatchStatus.overlap`) |
| 26 | `AggregateMergePolicy` | `replace`, `additive`                            | —                     | APPEND conflict action (managed write contract) |

---

## Detailed Definitions

### 1. `UserRole`

Defines system user roles for role-based access control.

```python
class UserRole(StrEnum):
    ADMIN = "admin"
    EDITOR = "editor"
    VIEWER = "viewer"
```

| Value     | Description                                      |
| --------- | ------------------------------------------------ |
| `admin`   | Full system access: CRUD dashboards, manage users, grant access |
| `editor`  | Can upload CSV and trigger data processing       |
| `viewer`  | Read-only access to assigned dashboards          |

**PostgreSQL ENUM:** `user_role`
**Table:** `users.role`

---

### 2. `DashboardPermission`

Defines access levels for the `dashboard_access` join table.

```python
class DashboardPermission(StrEnum):
    VIEW = "view"
    EDIT = "edit"
    ADMIN = "admin"
```

| Value   | Description                                      |
| ------- | ------------------------------------------------ |
| `view`  | Read-only access to dashboard data               |
| `edit`  | Can upload data and modify processing configs    |
| `admin` | Full dashboard management                        |

**PostgreSQL ENUM:** `dashboard_permission_level`
**Table:** `dashboard_access.permission`

`read` and `write` are **rejected at the boundary, not normalised**: the API
body model declares ``permission`` as ``DashboardPermission``, so a value
outside ``view``/``edit``/``admin`` fails validation (422) before any handler
runs, and the service never rewrites one spelling into another. The stored
labels are exactly the three above.

---

### 3. `GraphType`

Defines supported chart types.

```python
class GraphType(StrEnum):
    BAR = "bar"
    LINE = "line"
    PIE = "pie"
    TABLE = "table"
    SCATTER = "scatter"
```

| Value    | Plotly Equivalent                                |
| -------- | ------------------------------------------------ |
| `bar`    | `plotly.graph_objects.Bar`                       |
| `line`   | `plotly.graph_objects.Scatter` (mode=lines)      |
| `pie`    | `plotly.graph_objects.Pie`                       |
| `table`  | HTML `<table>`                                   |
| `scatter`| `plotly.graph_objects.Scatter` (mode=markers)    |

**PostgreSQL ENUM:** `graph_type`
**Table:** `graphs.type`

---

### 4. `FilterType`

Defines filter UI control types.

```python
class FilterType(StrEnum):
    SELECT = "select"
    MULTISELECT = "multiselect"
    RANGE = "range"        # RETIRED and inert; see the note below
    DATE = "date"
```

| Value         | UI Control       | Evaluable (shared filter rule / managed query) |
| ------------- | ---------------- | ---------------------------------------------- |
| `select`      | Dropdown         | Yes — scalar `->>` equality |
| `multiselect` | Multi-select     | Yes — a `list[str]` membership union |
| `range`       | **None. No control is rendered.** | **No — refused by name** |
| `date`        | Date picker      | Yes — scalar `->>` equality |

**The `range` member and the `filter_type` label are retired but still present, and
that is deliberate.** The retirement is in the *evaluation*, not in the schema:

- `FilterType.RANGE` and the live PostgreSQL `filter_type` label `'range'` still
  exist. The `filters.type` column therefore still **accepts** the label, and this
  table's value list remains accurate as a storage vocabulary.
- `range` has no control in the filters panel, and a stored `range` filter is
  refused **by name** at the shared evaluation/package validation boundary (the
  generic dashboard save and aggregate-read HTTP routes are retired). A dashboard
  that already stores one renders a **non-blocking warning inside the filters
  panel** and sends no value — it is **not** blanked, and it is **not** an empty
  state.
- The label's removal and the migration of stored rows are **deferred to phase 14**
  (`C14-17`). Until that lands, the member must stay: a stored `range` row still has
  to round-trip through `FilterType` on the read path, and deleting the label from
  the enum would make the read model assert something the database does allow.

**The controlling vocabulary for a submitted filter value is a different enum.**
`EvaluableFilterType` (`src/mkobi/models/dashboard.py`) declares the closed set of
types a value can be *evaluated against* — `select`, `multiselect`, `date` — and
deliberately omits `range`. Aliasing the two would make the storage enum
authoritative over evaluability. `FilterType` describes what a column can hold;
`EvaluableFilterType` describes what a filter can do.

**PostgreSQL ENUM:** `filter_type`
**Table:** `filters.type`

---

### 5. `RegistrationStatus`

Defines the lifecycle of registration requests.

```python
class RegistrationStatus(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
```

| Value      | Description                                  |
| ---------- | -------------------------------------------- |
| `pending`  | Awaiting admin review                        |
| `approved` | User account created with temp password      |
| `rejected` | Request denied                               |

**PostgreSQL ENUM:** `registration_status`
**Table:** `registration_requests.status`

---

### 6. `UploadMode`

Defines data upload behavior.

```python
class UploadMode(StrEnum):
    OVERWRITE = "overwrite"
    APPEND = "append"
```

| Value       | Description                                  |
| ----------- | -------------------------------------------- |
| `overwrite` | Replace all existing data for the dashboard  |
| `append`    | Add to existing data: the managed path merges the incoming **additive components** into an existing key and inserts a new key. The legacy replace-by-key APPEND route was retired. The template's declared `append_policy` decides overlap: under the admitted `date_only` policy a shared represented date raises `date_overlap` with `confirmation_required=true` (the possible-duplication warning with **Append anyway** or **Cancel upload**); `confirmation_required=false` is the informational notice path and `key_overlap` is reserved for the future full-key policy. See [Processing API → Processing Modes](../03-processing/processing-api.md#the-append-overlap-contract-product-wide-standard). |

**Not a PostgreSQL ENUM** — retained API vocabulary; the generic upload query parameter that used `UploadMode` was retired.

---

### 7. `ProcessingStatus`

Defines the lifecycle of data processing tasks.

```python
class ProcessingStatus(StrEnum):
    STARTED = "started"
    UPLOADED = "uploaded"
    QUEUED = "queued"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"
```

| Value        | Description                              |
| ------------ | ---------------------------------------- |
| `started`    | Processing task created                  |
| `uploaded`   | File uploaded to temporary storage       |
| `queued`     | Admitted and awaiting processing         |
| `processing` | Data being parsed and aggregated         |
| `completed`  | Final state after success (post-processing) |
| `failed`     | Processing encountered an error          |

> There is **no** `success` value. It was a legacy alias of `completed` and is
> not in the current schema: the baseline declares the six-value set above, and
> the code writes `completed`, never `success`.

**PostgreSQL ENUM:** `processing_status`
**Table:** `processing_logs.status`

---

### 8. `EnvironmentEnum`

Defines application deployment environments.

```python
class EnvironmentEnum(StrEnum):
    PRODUCTION = "production"
    STAGING = "staging"
    DEVELOPMENT = "development"
    TEST = "test"
```

**Not a PostgreSQL ENUM** — used for configuration and feature flags.

---

### 9. `MimeTypeEnum`

Defines allowed MIME types for file uploads.

```python
class MimeTypeEnum(StrEnum):
    TEXT_CSV = "text/csv"
    APPLICATION_GZIP = "application/gzip"
    APPLICATION_X_GZIP = "application/x-gzip"
```

**Not a PostgreSQL ENUM** — used for upload validation.

---

### 10. `FileExtensionEnum`

Defines allowed file extensions for upload.

```python
class FileExtensionEnum(StrEnum):
    CSV = "csv"
    CSV_GZ = "csv.gz"
```

**Not a PostgreSQL ENUM** — used for upload validation.

---

### 11. `AggregationFunctionEnum`

Defines data aggregation functions for processing.

```python
class AggregationFunctionEnum(StrEnum):
    SUM = "sum"
    MEAN = "mean"
    COUNT = "count"
    MIN = "min"
    MAX = "max"
    MEDIAN = "median"
    STD = "std"
    VAR = "var"
    FIRST = "first"
    LAST = "last"
```

**Not a PostgreSQL ENUM** — used in processing configuration (JSONB).

---

### 12. `FilterOperatorEnum`

Defines filter comparison operators.

```python
class FilterOperatorEnum(StrEnum):
    EQ = "=="
    NE = "!="
    GT = ">"
    LT = "<"
    GTE = ">="
    LTE = "<="
```

**Not a PostgreSQL ENUM** — used in filter logic.

---

### 13. `OrientationEnum`

Defines chart bar orientation.

```python
class OrientationEnum(StrEnum):
    VERTICAL = "v"
    HORIZONTAL = "h"
```

**Not a PostgreSQL ENUM** — stored in graph `config` JSONB.

---

### 14. `BarmodeEnum`

Defines bar chart display mode.

```python
class BarmodeEnum(StrEnum):
    GROUP = "group"
    STACK = "stack"
```

**Not a PostgreSQL ENUM** — stored in graph `config` JSONB. The frontend mirrors this family: `frontend/src/shared/types/enums.ts` exports `BarmodeEnum` with the same two values so the client renders a bar chart with the mode the server stored. `SERVER_ONLY_FAMILIES` and `CLIENT_ONLY_FAMILIES` in the same module record the families that are deliberately *not* mirrored, so a missing mirror is an explicit decision rather than an omission.

---

### 15. `YoyModeEnum`

Defines year-over-year comparison display mode.

```python
class YoyModeEnum(StrEnum):
    ABSOLUTE = "absolute"
    PERCENT = "percent"
```

**Not a PostgreSQL ENUM** — stored in graph `config` JSONB.

---

### 16. `ButtonVariant`

Defines button style variants for UI components.

```python
class ButtonVariant(StrEnum):
    PRIMARY = "primary"
    SECONDARY = "secondary"
    SUCCESS = "success"
    DANGER = "danger"
    WARNING = "warning"
    INFO = "info"
    LIGHT = "light"
    DARK = "dark"
```

**Not a PostgreSQL ENUM** — declared in `src/mkobi/models/enums.py` as the shared vocabulary for dashboard layout presentation, and **not enforced by the server**: `layouts.definition` is unconstrained `JSONB` and the retained `LayoutService` performs no variant check, so a definition carrying an unknown variant is stored unchanged. Generic layout write routes are retired; layout definitions arrive through trusted template package definitions. Server-side validation of layout definitions remains a stated intent, not an implemented capability, and the accepted shape of a valid definition is undecided. The frontend keeps its own button-styling vocabulary and records `ButtonVariant` in `SERVER_ONLY_FAMILIES` (`frontend/src/shared/types/enums.ts`), with no import of this enum.

---

### 17. `ComponentSize`

Defines component size variants for UI elements.

```python
class ComponentSize(StrEnum):
    SMALL = "sm"
    MEDIUM = "md"
    LARGE = "lg"
```

**Not a PostgreSQL ENUM** — declared in `src/mkobi/models/enums.py` as the shared vocabulary for dashboard layout presentation, and **not enforced by the server**: `layouts.definition` is unconstrained `JSONB` and the retained `LayoutService` performs no size check, so a definition carrying an unknown size is stored unchanged. Generic layout write routes are retired; layout definitions arrive through trusted template package definitions. Server-side validation of layout definitions remains a stated intent, not an implemented capability, and the accepted shape of a valid definition is undecided. The frontend keeps its own component-sizing vocabulary and records `ComponentSize` in `SERVER_ONLY_FAMILIES` (`frontend/src/shared/types/enums.ts`), with no import of this enum.

---

### 18. `DashboardQueryGroupKind`

Defines collision-free display group identity for managed dashboard chart results.
A real selected brand **named** `OTHERS` is `kind=BRAND` with `value=OTHERS`; every
unselected brand is pooled into one `kind=OTHERS` group whose `value` is `null`.
Identifying a group solely by its visible label would let those two collide.

```python
class DashboardQueryGroupKind(StrEnum):
    BRAND = "brand"
    OTHERS = "others"
```

| Value     | Description |
| --------- | ----------- |
| `brand`   | A separately displayed selected brand; `value` carries the exact brand name. |
| `others`  | The single pooled unselected-brand group; `value` is `null`. |

**Not a PostgreSQL ENUM** — used in the managed package-query response
(`src/mkobi/models/dashboard_query.py`). The frontend mirrors it in
`frontend/src/shared/types/enums.ts` as `DashboardQueryGroupKind`.

---

### 19. `DashboardQueryRowStatus`

Defines the availability of one chart's calculated rows within a generation.

```python
class DashboardQueryRowStatus(StrEnum):
    COMPLETE = "complete"
    EMPTY = "empty"
    OUTPUT_LIMIT = "output_limit"
    UNAVAILABLE = "unavailable"
```

| Value          | Description |
| -------------- | ----------- |
| `complete`     | All rows calculated and returned (may be bounded by the output limit, in which case `output_limit` applies instead). |
| `empty`        | No rows matched the scope; carries `true_row_count` / `returned_row_count` = 0 and no payload. |
| `output_limit` | The true row count exceeds the output budget; carries only the true count and **no** partial payload, so a partial ratio or population mean is never served. |
| `unavailable`  | The chart could not be calculated at all within the generation. |

**Not a PostgreSQL ENUM** — used in the managed package-query response (`src/mkobi/models/dashboard_query.py`). The frontend mirrors it in
`frontend/src/shared/types/enums.ts` as `DashboardQueryRowStatus`.

---

### 20. `DashboardQueryCoverage`

Defines how far observed stored rows can be trusted as evidence of data, and
whether the response's coverage counters were computed at all.

```python
class DashboardQueryCoverage(StrEnum):
    OBSERVED_ONLY = "observed_only"
    UNCOMPUTED = "uncomputed"
```

| Value           | Description |
| --------------- | ----------- |
| `observed_only` | Coverage metadata reports only the observed date range, distinct-date count and gap flag. This is **evidence of rows observed**, never a source-completeness claim. |
| `uncomputed`    | No coverage calculation ran for this response. An options-only read computes no chart and no full-relation aggregate, so it states this member instead: the counters are meaningless and **must never be read as an observed zero** (`uncomputed` is not `0`). |

The member is required in `CoverageMetadata` (`src/mkobi/models/dashboard_query.py`),
so a response cannot inherit a state it was not given; an omitted block serialises
as `uncomputed`, never as `observed_only` with zeroed counters. A computed
response keeps `observed_only` and its exact counters. The same discriminator is
required on `ChartObservedRange.coverage`: `observed_only` states that chart's
computed inclusive bounds, and `uncomputed` carries no bounds.

**Not a PostgreSQL ENUM** — used in the managed package-query response (`src/mkobi/models/dashboard_query.py`). The frontend mirrors it in
`frontend/src/shared/types/enums.ts` as `DashboardQueryCoverage`.

---

### 21. `DashboardQueryValueReason`

Defines why a nullable numerical value is unavailable in managed query results.
A known numerical zero is **never** represented by one of these reasons — it is
a real `0`. Each reason names a distinct condition so the client can distinguish
"no data at all" from "a zero denominator" from "an undefined ratio".

```python
class DashboardQueryValueReason(StrEnum):
    NO_DATA = "no_data"
    NO_CURRENT_DATA = "no_current_data"
    NO_PRIOR_DATA = "no_prior_data"
    ZERO_DENOMINATOR = "zero_denominator"
    NO_QUALIFYING_WEEKS = "no_qualifying_weeks"
    NO_DEFINED_AWW = "no_defined_aww"
    MISSING_ISO_WEEK = "missing_iso_week"
    OUTPUT_LIMIT = "output_limit"
```

| Value                 | Description |
| --------------------- | ----------- |
| `no_data`             | No data at all for this value's scope. |
| `no_current_data`     | No data for the current period being compared. |
| `no_prior_data`       | No data for the prior period used as a comparison baseline. |
| `zero_denominator`    | The denominator is zero; the ratio is undefined rather than zero. |
| `no_qualifying_weeks` | No weeks passed the active-week threshold; AWW is undefined. |
| `no_defined_aww`      | Average weekly weight could not be defined (no qualifying weeks). |
| `missing_iso_week`    | The prior ISO year lacks the requested ISO week (e.g. week 53 absent). |
| `output_limit`        | The output row budget was exhausted before this value could be calculated. |

**Not a PostgreSQL ENUM** — used in the managed package-query response (`src/mkobi/models/dashboard_query.py`). The frontend mirrors it in
`frontend/src/shared/types/enums.ts` as `DashboardQueryValueReason`.

---

### 22. `PackageProcessorVersion`

Names the supported versions of a trusted source processor. A version selects
one preparation contract; it is **not** the resource `version` (which stays
`2.0.0`). The packaged Theiss resource sets `processor` `theiss_v1` and
`processor_version` `2` in `manifest.json`; version `1` of the same key remains
served, so `get_preprocessor("theiss_v1", v)` resolves both.

```python
class PackageProcessorVersion(StrEnum):
    BLANK_NUMERIC_REJECTED = "1"
    BLANK_NUMERIC_IS_NULL = "2"
```

| Value | Description |
| ----- | ----------- |
| `1`   | A blank declared numeric cell is **rejected**; a supplied `0` is an observation. |
| `2`   | A blank declared numeric cell is recorded as `null` (a missing observation); a supplied `0` remains a real observation. |

The version folds into `data_contract_fingerprint`, so moving between `1` and
`2` is a retained-semantics change; see
[Managed Dashboard Query API → Operational consequence of a data-invalidating upgrade](../02-dashboards/dashboards-managed-query-api.md#operational-consequence-of-a-data-invalidating-upgrade).

**Not a PostgreSQL ENUM** — declared in `src/mkobi/models/enums.py` and used by
the processor registry (`src/mkobi/dashboard_packages/registry.py`) and the
package manifest.

---

### 23. `PackageSemanticTag`

Names the retained-data semantics a processor version guarantees, as declared
in the processor contract.

```python
class PackageSemanticTag(StrEnum):
    BLANK_NUMERIC_REJECTED = "blank_numeric_rejected"
    BLANK_NUMERIC_IS_NULL = "blank_numeric_is_null"
```

| Value | Description |
| ----- | ----------- |
| `blank_numeric_rejected` | Rows retain only observations; a blank declared numeric cell refuses the member. |
| `blank_numeric_is_null`  | A blank declared numeric cell is a stored `null`, distinct from an observed `0`. |

**Not a PostgreSQL ENUM** — declared in `src/mkobi/models/enums.py` and used in
the package processor contract.

---

### 24. `OverlapLevel`

Classifies how an APPEND batch's incoming dates or keys relate to data already
published for the dashboard. A managed batch reports it as
`BatchStatus.overlap.level`, and the interface uses `confirmation_required` with it
to publish silently, show an informational notice, or stop for a decision. The
template's declared `append_policy` decides: the admitted `date_only` policy (Theiss
and Demo) compares stored bounds first, then exact represented dates only inside an
intersecting range, and reports `date_overlap` with `confirmation_required=true` on
a shared represented date; no key, segment or hash probe runs in date mode. Metric
values never decide the level.

```python
class OverlapLevel(StrEnum):
    NONE = "none"
    DATE_OVERLAP = "date_overlap"
    KEY_OVERLAP = "key_overlap"
```

| Value | Description |
| ----- | ----------- |
| `none` | No represented date (or key) matches published data; with disjoint or non-intersecting bounds the exact-date stage does not run. The batch publishes with no notice. |
| `date_overlap` | A represented date is shared (date-only policy), or the legacy/non-date overlap form. With `confirmation_required=true` it is the date-only possible-duplication warning: the batch stops in `AWAITING_CONFIRMATION` with exactly two actions, **Append anyway** (adds the whole batch) and **Cancel upload** (leaves published data unchanged). With `confirmation_required=false` it is an informational notice that needs no confirmation and no current template declares it. |
| `key_overlap` | Reserved for the future full-key contract (`full_key` is refused at manifest validation): at least one aggregate key matches and the batch stops in `AWAITING_CONFIRMATION` with **Append anyway** and **Cancel upload**. The level is never a permanent block; the confirmation binding and its freshness rule are stated in [Processing API → Processing Modes](../03-processing/processing-api.md#the-append-overlap-contract-product-wide-standard). |

**Not a PostgreSQL ENUM** — declared in `src/mkobi/models/enums.py` and returned
on the managed batch status. Server-only: the frontend consumes it only as a
generated wire type and does not mirror the family. See
[Processing API → Processing Modes](../03-processing/processing-api.md#processing-modes)
and
[Upload UI → Overlap warning and Load](../07-frontend/upload-ui.md#overlap-warning-and-load-three-levels).

---

### 25. `AggregateMergePolicy`

Selects how an APPEND write combines an incoming aggregate row with the stored
row at the same key.

```python
class AggregateMergePolicy(StrEnum):
    REPLACE = "replace"
    ADDITIVE = "additive"
```

| Value | Description |
| ----- | ----------- |
| `replace` | The stored `metrics` document is overwritten by the incoming one. Retained route-less legacy/generic internal callers keep this policy for rows storing finished, non-additive values; no legacy HTTP route exposes it. |
| `additive` | The managed publication path merges the row's additive components — measure sums, observation counts, joint pair sums, `eligible_facts` and coverage — instead of overwriting them. |

**Not a PostgreSQL ENUM** — declared in `src/mkobi/models/enums.py` and selected
by the write contract. Server-only: the frontend consumes it only as a generated
wire type. The Managed-only direction and shared APPEND warning rule are recorded
in `TRR-R10` and `TRR-R11`. [ADR-007](../90-adr/adr-007-mergeable-generic-aggregate-states.md)
describes the proposed storage and identity contract.

---

## PostgreSQL ENUM Types

The following 6 StrEnum classes have corresponding PostgreSQL ENUM types:

| PostgreSQL ENUM Type          | StrEnum Class        | Values                                          |
| ----------------------------- | -------------------- | ----------------------------------------------- |
| `user_role`                   | `UserRole`           | `admin`, `editor`, `viewer`                     |
| `dashboard_permission_level`  | `DashboardPermission`| `view`, `edit`, `admin`                         |
| `graph_type`                  | `GraphType`          | `bar`, `line`, `pie`, `table`, `scatter` (added by revision `000000000001`) |
| `filter_type`                 | `FilterType`         | `select`, `multiselect`, `range` (**retired, inert**), `date` |
| `processing_status`           | `ProcessingStatus`   | `started`, `queued`, `uploaded`, `processing`, `completed`, `failed` |
| `registration_status`         | `RegistrationStatus` | `pending`, `approved`, `rejected`               |

**Note:** PostgreSQL ENUM types are created in the initial migration using `checkfirst=True` for idempotency:
```python
user_role_enum = ENUM('admin', 'editor', 'viewer', name='user_role')
user_role_enum.create(op.get_bind(), checkfirst=True)
```

---

## Cross-References

- [Core Schema](./schema-core.md) — Tables using ENUM types
- [Processing Schema](./schema-processing.md) — Processing-related ENUM types
- [Access Schema](./schema-access.md) — Access-related ENUM types
- [Indexes](./indexes.md) — Index definitions
- [Source Code](../../src/mkobi/models/enums.py) — StrEnum implementation
- [Dashboards API](../02-dashboards/dashboards-api.md) — `GraphType`, `FilterType`, and managed-query StrEnum usage in API
- [Processing API](../03-processing/processing-api.md) — `ProcessingStatus`, `UploadMode` usage in API
- [Access Control](../08-security/access-control.md) — `UserRole`, `DashboardPermission` in access model
