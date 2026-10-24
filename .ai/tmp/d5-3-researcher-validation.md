# D5-3 Researcher Validation — DP-103 (injective dimension identity)

## Status: Research complete — approach validated, one additional issue found

## What's been done so far (execution DAG progress)

| Block | Finding | Status | Commit |
|---|---|---|---|
| D5-1 | DP-101 (HIGH) | **Done** | `054218e` |
| D5-2 | DP-102 (MEDIUM) | **Done** | `3b8c3aa` |
| D5-9a | VAL-05-101 (MEDIUM docs) | **In progress** (uncommitted) | — |
| D5-3 | DP-103 (CRITICAL) | **Not started** | — |

D5-1 coerces nullable settings at the worker read (`dict.get` with present-None key).
D5-2 adds `_validate_finite_values` to `DataValidator.validate`.
D5-9a scopes "full recalculation" to OVERWRITE and documents APPEND as an accumulating
exception — this must land before D5-3's implementation (plan edge: D5-9a → D5-3).

## D5-3 approach validation

### 1. Core fix: JSON `null` for missing dimension values — VALIDATED

**Current code** (`storage/manager.py:90-91`):
```python
if value is None:
    return ""
```

**Proposed fix**: `None → None` (real JSON null), making the canonicalization injective.
- `null` ≠ `""` as distinct JSON values
- `dims->>'key'` on JSON null yields SQL NULL, which is `≠ ""` in every comparison
- This resolves the CRITICAL silent cross-upload overwrite (DP-103 evidence lines 282-292)

### 2. NaN/inf guard — VALIDATED

**Current code** (`manager.py:92-93`): no NaN/inf check. `str(float('nan'))` = `"nan"`,
`str(float('inf'))` = `"inf"` — these collide with their literal-string counterparts.

**Proposed fix**: add `import math` + check `isinstance(value, float) and not math.isfinite(value)`
→ return `None` (JSON null). This makes `NaN`/`"nan"` and `inf`/`"inf"` distinct identities.

**Note**: D5-2 (`_validate_finite_values`) already refuses NaN/inf in *metric* columns
upstream in the validator. The canonicalizer's NaN guard is defense-in-depth for direct
`save_aggregates`/`upsert_aggregate` calls that bypass the validator.

### 3. `_coerce_dim_value` (`aggregation_service.py:66-67`) — CONSISTENCY FIX NEEDED

**Current**: `None → ""`. Must change to `None → None` to match the storage layer.
Return type needs `None` added: `str | int | float | bool | None`.

### 4. Read path null arms (`aggregated_data_repo.py`) — VALIDATED

`_graph_filter_conditions` (lines 235-247) uses `dims[key].astext` (`->>`) which returns
SQL NULL on JSON null. Both branches need null arms:

- Line 241: `dims[key].astext.in_(value)` — `IN(...)` never matches NULL in SQL
- Line 245: `dims[key].astext == str(value)` — `NULL = anything` is NULL (unknown)

**Fix**: add `or_(...astext.is_(None))` clauses. Need `or_` added to imports
(line 41: `from sqlalchemy import delete, func, insert, select`).

### 5. Dormant methods (`aggregated_data_repo.py`) — NULL HANDLING NEEDED

**Verified**: `get_dims_values` (line 482) and `count_dims_values` (line 550) have
**zero production callers** — only declared on the interface and implemented. They are
dormant but still need null handling per the fix.

- **`get_dims_values` (line 534)**: `[row[0] for row in result if row[0] is not None]`
  silently drops null dim values (returned as Python `None` by `->>` on JSON null).
  Fix: remove the `if row[0] is not None` filter; update return type to `list[str | None]`.

- **`count_dims_values` (line 571-577)**: `func.count(func.distinct(value_expr))` —
  `COUNT(DISTINCT ...)` ignores NULLs in SQL. Fix: wrap in `COALESCE` to count nulls
  as a distinct value.

### 6. `extract_filter_values` (`aggregation_service.py:174-205`) — NEW FINDING (gap not in original plan)

**Problem**: With `_coerce_dim_value` changed to `None → None`, `extract_filter_values`
will receive Python `None` values in its `value_sets`. The sorting at line 203:
```python
sorted(list(values), key=lambda v: (isinstance(v, str), v))
```
This will raise `TypeError` when `None` is mixed with non-string scalars:
- `None` vs int: `(False, None)` vs `(False, 5)` → first elements equal → compares `None < 5` → TypeError

Additionally, `data_worker.py:1318` does `str(value)` which would produce `"None"` strings
in the `dashboard_filter_values` cache table (`VARCHAR(1024) NOT NULL`).

**Fix**: skip `None` values in `extract_filter_values` — a null dimension value means
"no value" and is not a meaningful filter option. The UI multiselect should only offer
actual values, not null/"None"/"None" entries.

### 7. Alembic migration — VALIDATED

Head revision: `c3d4e5f6a7b8` (verified via down_revision chain).
New migration `down_revision = "c3d4e5f6a7b8"`.

**Backfill SQL** (top-level keys only — cannot distinguish `""` from `None` origins):
```sql
UPDATE aggregated_data
SET dims = (
    SELECT jsonb_object_agg(k,
        CASE WHEN v::text = '""' THEN 'null'::jsonb ELSE v END
    )
    FROM jsonb_each(dims) AS e(k, v)
)
```
This converts all existing `""` dimension values to JSON `null`. Legitimate empty
strings are indistinguishable from null-originated ones (information was lost at write
time before this fix). Documented limitation.

### 8. `FilterValue` type — PLAN CITATION CORRECTION

The plan references `src/mkobi/models/aggregated_data_repo.py:26` for `FilterValue`,
but the type is actually at `src/mkobi/models/data.py:509`:
```python
FilterValue = str | int | float | bool | list[str]
```
Adding `None` to this type is **not strictly required** for D5-3 — filter values
arrive from the UI as strings (from the text-backed `dashboard_filter_values` cache).
But if null filtering is desired, `None` should be added and the read path should
gain a null arm. This is an optional semantic extension, not in D5-3's core scope.

### 9. Data validator citation — PLAN CITATION CORRECTION

The plan references `src/mkobi/data/data_validator.py:145`, but the file is actually
`src/mkobi/data/loaders/validator.py:190`. The `_validate_finite_values` method already
exists and is wired into `validate()` (confirmed by D5-2 commit `3b8c3aa`).

## Files to modify for D5-3

1. `src/mkobi/data/storage/manager.py` — `_canonicalize_dim_scalar` (None→null, NaN guard), `import math`, docstring update
2. `src/mkobi/services/aggregation_service.py` — `_coerce_dim_value` (None→None), `extract_filter_values` (skip None), docstrings
3. `src/mkobi/db/repositories/aggregated_data_repo.py` — `_graph_filter_conditions` (null arms), `get_dims_values` (include None), `count_dims_values` (COALESCE), `or_` import
4. `alembic/versions/` — new migration with backfill SQL
5. `docs/03-processing/processing-api.md` — line 155 (None→"" → None→null)
6. `docs/00-overview/data-flow.md` — line 152 (None becomes "" → None becomes null)
7. `docs/09-database/schema-processing.md` — add null canonicalisation note
8. `tests/test_storage_manager.py` — lines 365, 650 (comment updates)
9. `tests/test_data_worker.py` — line 1920 (comment update)
10. New regression test covering None/"" and NaN/"nan" pair distinctness

## Risk assessment

- **Backfill data hazard**: converting all `""` to `null` is lossy. If any dimension
  legitimately used empty string as a value, it becomes null. This must be documented.
  The migration's downgrade converts `null` back to `""` (reversible).
- **Read path compatibility**: the null arms must be added to ALL `->>` comparison
  paths in `_graph_filter_conditions` before the canonicalizer change, otherwise
  existing filters on null dimensions would silently drop rows.
- **`extract_filter_values` sorting**: must be fixed alongside `_coerce_dim_value`
  to prevent TypeError in production.
- **Filter values cache**: `dashboard_filter_values` stores text; null dim values
  should be excluded (not stored as `"None"` or `""`).
