---
phase: 05-data-pipeline
source_plan: .ai/audit/99-validation/05-data-pipeline-validated-findings.md
source_head: 0ae6ddf
verified_head: dbc136e
verified_at: 2026-10-24
author: auditor
authority: overrides every stale line anchor in the source plan
---

# `{code_context}` — Phase 05: Data Pipeline (Step 0)

> Authoritative code context. Where the source plan disagrees, **this report wins**.

## HEAD Identity

| Field | Value |
|---|---|
| **Commit SHA** | `dbc136e` (branch `feat/react`) |
| **Date verified** | 2026-10-24 |
| **Source plan** | `.ai/audit/99-validation/05-data-pipeline-validated-findings.md` |

Line numbers drifted throughout (report `0ae6ddf` → current); **all 12 defects re-verified present**; content identical.

## Per-Finding Table

| ID | Band | Present? | Anchor (symbols) | Note |
|---|---|---|---|---|
| **DP-101** | HIGH | present | `data_service.py::_execute_upload`; `data_worker.py::_run_with_transition` (`settings.get("required_columns", [])`); `models/types.py::ProcessingSettingsModel.required_columns` (`None` default); `models/data.py::LoaderConfig.required_columns` (non-nullable) | `dict(model)` emits a present `None` key; `.get(k, default)` returns `None`; `LoaderConfig` rejects → every configured dashboard upload fails, cause absent from the row. |
| **DP-102** | MEDIUM | present | `storage/manager.py::_write_set_based` (metrics verbatim); `data/loaders/validator.py::DataValidator.validate` | No finiteness check; a non-finite metric reaches the `ARRAY(JSONB)` bind and fails the run. |
| **DP-103** | **CRITICAL** | present | `db/models/aggregated_data.py::AggregatedData.__table_args__` (unique on `(dashboard_id, graph_id, (dims)::text)`); `storage/manager.py::_canonicalize_dim_scalar`; `aggregation_service.py::_coerce_dim_value`; `_bulk_upsert` merge | Both canonicalisers collapse `None`/`""`→`""` and `nan`/`"nan"`→`"nan"`; APPEND upsert silently replaces one identity with another across uploads. |
| **DP-104** | MEDIUM | present | `data_worker.py::_store_aggregates` (guard detail); `_durable_failure_message` at the two handlers; `models/data.py::ProcessingStatusResponse` (now **9** fields, none carries the detail) | The detail naming skipped graphs is discarded at the terminal write. |
| **DP-105** | MEDIUM | present | `data_worker.py::_store_aggregates` (zero-graph early `return` above the guard); `_update_processing_log_status(COMPLETED)`; `aggregated_data` graph FK `ondelete=CASCADE` | Graph-less dashboard → COMPLETED, nothing stored, no failure. |
| **DP-106** | MEDIUM | present | `data_worker.py` `result_data["rows"]` vs logged `processed`; `data_service.py::get_processing_result` (`len(agg_data)` from `graphs[0].id`) | Three different figures for one run; none is the stored count. |
| **DP-107** | MEDIUM | present | `data/processing/formula_parser.py::_token_to_expr`, `_VALID_COLUMN_RE`; `filter_transforms.py` dispatcher; `processing_config_service.py::_validate_settings` | Grammar admits any identifier; no `df.columns` existence check → run fails with the cause discarded. |
| **DP-108** | MEDIUM | present | `api/routes/data.py::get_aggregated_data` (budget loop); `graph_repo.py::GraphRepository.get_by_dashboard_id` (no `order_by`) | Chart order unpinned; shared row budget consumed order-dependently. |
| **DP-109** | MEDIUM | present | `data_worker.py::_store_aggregates` APPEND branch (`manager.get_aggregates(dashboard_id)`); `storage/manager.py::get_aggregates` (no limit) | Unbounded read of the full dashboard history while holding the rebuild lock. |
| **DP-110** | LOW | present | `db/repositories/aggregated_data_repo.py::AggregatedDataRepository.bulk_insert`; interface `IAggregatedDataRepository.bulk_insert` | Second write surface: no canonicalisation, no `ON CONFLICT`, no transaction management despite the class docstring; zero production callers. |
| **DP-111** | LOW | present | `docs/03-processing/processing-api.md` prose (unlink-before-write) vs the code (unlink after commit); `docs/03-processing/file-cleanup.md` (correct) | Doc prose contradicts the code and its own step table (the table was corrected; prose was not) — internally inconsistent now. |
| **VAL-05-101** | MEDIUM | present | `api/routes/upload.py` (`mode` param); `frontend/.../UploadModal.tsx` (Append toggle); `data_worker.py` (`clear_old = mode == OVERWRITE`); `storage/manager.py::_bulk_upsert` | APPEND is not a full recomputation; `AGENTS.md` + `processing-api.md` claim the recompute is unconditional, while other parts of the same doc now acknowledge APPEND — self-contradiction. |

## Roadmap / Execution Sequence

Report sequence: DP-101 first (feature totally disabled) → DP-103 (CRITICAL) → DP-102 → rest. The validation **recommends deciding VAL-05-101 before DP-103**, because DP-103's fix is only correct under OVERWRITE semantics. Executable as written; adopt the inversion for VAL-05-101.

## Discrepancies & Risks

1. **`processing_log_repo.py` was deleted** by phase-03/TXN-106 (the dead retention path). Expected; not a regression.
2. **DP-104 model now has 9 fields**, not 8 (`error_code` added since validation). The finding is unaffected.
3. **DP-111 doc is now internally inconsistent** (step table corrected to "after the commit"; prose still says "before") — the prose is the target.
4. **VAL-05-101 docs now self-contradict** about APPEND (some sections acknowledge accumulation; the header claims unconditional recompute).
5. **`clear_old` is computed at two sites** (`data_worker.py` and `storage/manager.py`) — either could be the DP-103/VAL-05-101 boundary; keep them consistent.
6. **DP-103 carries a data-migration hazard** — the fix changes identity, so a backfill plan is mandatory before any revert.

## Blocking Owner Questions (resolved to recommended option)

| # | Finding | **Selected (recommended)** |
|---|---|---|
| 1 | DP-103 | **(a)** Store a real JSON `null` for missing dimension values (distinct from `""`), with read-path null arms + a backfill/regression test covering the `None`/`""` and `NaN`/`"nan"` pairs. |
| 2 | VAL-05-101 | **(a)** Document APPEND as a deliberate, documented exception; scope "full recalculation" to OVERWRITE in `AGENTS.md` and `processing-api.md`; fix the self-contradiction. |
| 3 | DP-110 | **Keep the interface method but make it safe** — delegate to the canonical write path (or refuse with a pointer) and fix the false docstring; do not leave a canonicalisation-bypassing surface. Do NOT delete the interface declaration without an ownership ruling. |
| 4 | DP-106 | **(a)** The stored count from `StorageManager.save_aggregates` is the single authoritative "rows processed" figure. |
| 5 | DP-107 | **(a)** Validate column existence at parse time in the formula layer (the grammar boundary), where the frame's columns are known. |
| 6 | DP-108 | **(a)** Order charts by `Graph.id` (same key the row read path already uses). |

## Test-Coverage Notes

| ID | Existing | Required change |
|---|---|---|
| DP-101 | worker tests pass a literal dict, never a `ProcessingSettingsModel`-derived one; boundary test always supplies `required_columns` | add a test passing `dict(ProcessingSettingsModel.model_validate({...}))` to the worker |
| DP-102 | `test_data_validator.py` covers columns/types/duplicates | add a finiteness-refusal test (inf/nan) |
| DP-103 | `test_storage_manager.py` dims matrix (`None→""`), hand-built collision test | add the `null`/`""` and `NaN`/`"nan"` collision pair; backfill test |
| DP-104 | `test_empty_overwrite_selection_fails_and_preserves_state` asserts the detail is NOT durable | add a durable/response assertion for the skipped-graph detail |
| DP-105 | `test_store_aggregates_no_graphs` asserts only `execute.assert_called()` | assert the outcome (no COMPLETED, nothing stored) |
| DP-106 | `test_e2e_upload.py` asserts `rows_processed > 0` | assert all three figures agree on one run |
| DP-107 | `TestParseFormula` uses columns present in the frame | add a missing-column rejection test |
| DP-108 | `test_repositories.py` asserts count only | add an id-ascending order assertion |
| DP-109 | `test_store_aggregates_append_mode` mocks the read | bound the read (DISTINCT) + a real-shape test |
| DP-110 | none call the repo method | add a safety test (refusal/delegation) |
| DP-111 | `test_file_cleanup.py` covers artefact absence | doc-only (no code change) |
| VAL-05-101 | APPEND paths tested; no test pins the recompute claim | doc-only decision (option a) |

## Semantic Anchors

- **DP-101**: `data_worker.py` settings read; `models/types.py::ProcessingSettingsModel`; `models/data.py::LoaderConfig`; `data_service.py::_execute_upload`.
- **DP-102**: `data/loaders/validator.py::DataValidator.validate`; `storage/manager.py::_write_set_based`.
- **DP-103**: `aggregation_service.py::_coerce_dim_value`; `storage/manager.py::_canonicalize_dim_scalar`; `db/models/aggregated_data.py`; `db/repositories/aggregated_data_repo.py` read filters; an Alembic migration + backfill.
- **DP-104**: `data_worker.py::_store_aggregates` + `_durable_failure_message`; `models/data.py::ProcessingStatusResponse`.
- **DP-105**: `data_worker.py::_store_aggregates`.
- **DP-106**: `data_worker.py` completion; `data_service.py::get_processing_result`; `storage/manager.py::save_aggregates` return.
- **DP-107**: `data/processing/formula_parser.py`; `data/processing/filter_transforms.py`.
- **DP-108**: `db/repositories/graph_repo.py::get_by_dashboard_id`; `api/routes/data.py`.
- **DP-109**: `storage/manager.py::get_aggregates`.
- **DP-110**: `db/repositories/aggregated_data_repo.py::bulk_insert`; `interfaces/repository_interfaces.py`.
- **DP-111**: `docs/03-processing/processing-api.md`.
- **VAL-05-101**: `AGENTS.md`; `docs/03-processing/processing-api.md`.
