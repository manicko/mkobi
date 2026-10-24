---
audit_phase: 05-data-pipeline
source_plan: .ai/audit/99-validation/05-data-pipeline-validated-findings.md
code_context: .ai/plans/_code-context/22-data-pipeline-code-context.md
code_context_authority: verified at HEAD dbc136e; overrides every stale line anchor in the source plan
source_head: 0ae6ddf
findings_discharged: DP-101 … DP-111 (11) + VAL-05-101
blocks: 9
status: planned
---

# Phase 05 — Data Pipeline: Remediation Execution Plan

- **Status:** **PLANNED.**
- **Source of truth:** `.ai/audit/99-validation/05-data-pipeline-validated-findings.md`.
- **Code context:** `.ai/plans/_code-context/22-data-pipeline-code-context.md`.
- **Read-only inputs:** everything under `.ai/audit/**`. **No audit file is edited.**
- **Scope rule:** every target is a symbol/module/class/function/config key/doc — never a line number.

---

## (a) Owner decisions (pre-selected, recommended options)

| # | Finding | Selected |
|---|---|---|
| 1 | DP-103 | Real JSON `null` for missing dimension values + read-path null arms + backfill/regression test. |
| 2 | VAL-05-101 | Document APPEND as a deliberate exception; scope "full recalculation" to OVERWRITE. |
| 3 | DP-110 | Keep the interface method but make it safe (delegate to the canonical path or refuse) and fix the false docstring; do not delete the interface without an ownership ruling. |
| 4 | DP-106 | The stored count from `save_aggregates` is the single authoritative "rows processed" figure. |
| 5 | DP-107 | Validate column existence at parse time in the formula layer. |
| 6 | DP-108 | Order charts by `Graph.id`. |

---

## (b) Execution DAG

```
D5-1  DP-101  coerce nullable settings at the read          (data_worker.py, types/data models, tests)
D5-2  DP-102  validator finiteness check                    (data/loaders/validator.py, tests)
D5-9a VAL-05-101 doc decision (before DP-103)               (AGENTS.md, docs/03-processing/processing-api.md)
D5-3  DP-103  injective dims identity + migration/backfill  (aggregation_service.py, storage/manager.py, db/models, repo, alembic, tests) [CRITICAL]
D5-4  DP-104 + DP-105  failure detail + zero-graph guard    (data_worker.py, models/data.py, tests)
D5-5  DP-106  authoritative rows figure                     (data_worker.py, data_service.py, tests)
D5-6  DP-107  formula column existence check                (formula_parser.py, filter_transforms.py, tests)
D5-7  DP-108 + DP-109  chart order + bounded APPEND read    (graph_repo.py, api/routes/data.py, storage/manager.py, tests)
D5-8  DP-110  safe repository write surface                 (aggregated_data_repo.py, repository_interfaces.py, tests)
D5-9b DP-111  doc correction                                (docs/03-processing/processing-api.md)
```

**Edges:**

1. **D5-1 first** — the only finding that disables a shipped feature; everything else is cheaper once the primary path works.
2. **D5-9a before D5-3** — DP-103's fix is only correct under OVERWRITE semantics; decide the APPEND contract first.
3. **D5-3 (DP-103) is CRITICAL and carries the only data-migration hazard** — must include an Alembic migration + backfill plan.
4. **`data_worker.py` concentration** — D5-1, D5-4, D5-5, D5-7 all touch it → serialize (one Implementor anyway).
5. **VAL-05-101 doc (D5-9a) and DP-111 doc (D5-9b) both touch `processing-api.md`** — serialize; do D5-9a with the decision, D5-9b after.
6. Linear order: `D5-1 → D5-2 → D5-9a → D5-3 → D5-4 → D5-5 → D5-6 → D5-7 → D5-8 → D5-9b`.

---

## (c) Block definitions

### D5-1 — Coerce nullable settings at the read (DP-101, HIGH)
- **Scope:** `data_worker.py` settings read (`settings.get("required_columns") or []`, and the same pattern for other nullable fields); `tests/test_data_worker.py`, `tests/test_processing_config_boundary.py`.
- **Fix:** coerce `None` → default at the read (closes the whole `dict(model)` nullable-key class, per the report).
- **Test:** pass `dict(ProcessingSettingsModel.model_validate({...}))` (no `required_columns`) to the worker; assert success.
- **Acceptance:** an upload whose stored config lacks `required_columns` succeeds; the class-level coercion is in place; gates green.

### D5-2 — Validator finiteness check (DP-102, MEDIUM)
- **Scope:** `data/loaders/validator.py::DataValidator.validate`; `tests/test_data_validator.py`.
- **Fix:** refuse non-finite floats in metric columns with `VALIDATION_ERROR` naming the columns.
- **Acceptance:** inf/nan in a metric column is refused before aggregation; finite frames unaffected.

### D5-9a — APPEND contract decision (VAL-05-101, MEDIUM) — docs
- **Scope:** `AGENTS.md`; `docs/03-processing/processing-api.md`.
- **Fix (option a):** scope "full recalculation" to OVERWRITE; document what APPEND accumulates; remove the self-contradiction.
- **Acceptance:** no doc claims an unconditional recompute; APPEND's semantics are stated once, consistently.

### D5-3 — Injective dimension identity + migration (DP-103, CRITICAL)
- **Scope:** `aggregation_service.py::_coerce_dim_value`; `storage/manager.py::_canonicalize_dim_scalar`; `db/models/aggregated_data.py` (index); `db/repositories/aggregated_data_repo.py` (read filters null arms); a new Alembic migration + backfill; `tests/test_storage_manager.py`.
- **Fix (option a):** missing values become a real JSON `null`, distinct from `""`; both canonicalisers agree; the read path's `==`/`IN` comparisons gain null arms; a migration normalises existing `""` rows per a documented backfill rule.
- **Roles:** Planner + Implementor + **mandatory Validator** (CRITICAL; data migration).
- **Rollout:** the migration changes stored identity — the backfill plan is mandatory; the revert path is a data restore, documented.
- **Acceptance:** `None`/`""` and `NaN`/`"nan"` are distinct identities; the loud forms raise; the silent cross-upload overwrite is gone; the read path returns each group's own values; migration + backfill validated.

### D5-4 — Failure detail + zero-graph guard (DP-104, DP-105)
- **Scope:** `data_worker.py::_store_aggregates` (fold the zero-graph case into the guard), `_durable_failure_message`; `models/data.py::ProcessingStatusResponse` (carry the detail); tests.
- **Fix:** DP-104 — a distinct terminal message carrying the skipped-graph names (never raw exception text); DP-105 — a graph-less dashboard fails (or is explicitly a documented no-op with a run message), not a silent COMPLETED.
- **Acceptance:** the skipped-graph detail reaches the client; a graph-less dashboard does not report COMPLETED with nothing stored.

### D5-5 — Authoritative rows figure (DP-106, MEDIUM)
- **Scope:** `data_worker.py` completion message; `data_service.py::get_processing_result`; `storage/manager.py::save_aggregates` return.
- **Fix:** thread the stored count as the single "rows processed" figure.
- **Acceptance:** all three surfaces agree on one run.

### D5-6 — Formula column existence (DP-107, MEDIUM)
- **Scope:** `data/processing/formula_parser.py`; `data/processing/filter_transforms.py`.
- **Fix:** reject a `pl.col(token)` whose token is not in the frame's columns, at parse time.
- **Acceptance:** a config naming a missing column fails with a clear validator error, not a discarded `ColumnNotFoundError`.

### D5-7 — Chart order + bounded APPEND read (DP-108, DP-109)
- **Scope:** `db/repositories/graph_repo.py::get_by_dashboard_id` (`order_by(Graph.id)`); `storage/manager.py::get_aggregates` (bounded/DISTINCT).
- **Acceptance:** chart order is deterministic; the APPEND rebuild reads `SELECT DISTINCT dims ->> key` (or an equivalent bounded query).

### D5-8 — Safe repository write surface (DP-110, LOW)
- **Scope:** `db/repositories/aggregated_data_repo.py::bulk_insert`; `interfaces/repository_interfaces.py`.
- **Fix:** make the method delegate to the canonical write path, or refuse with a pointer; correct the class docstring.
- **Acceptance:** no un-canonicalising write surface remains reachable; the docstring is true.

### D5-9b — Doc correction (DP-111, LOW)
- **Scope:** `docs/03-processing/processing-api.md` prose.
- **Fix:** state the unlink is after the commit (matching the code, the step table, and `file-cleanup.md`).
- **Acceptance:** no doc states the unlink precedes the terminal write.

---

## (d) Agent-role summary

| Block | Researcher | Validator | Implementor |
|---|---|---|---|
| D5-1 (DP-101 HIGH) | — | yes | 1 |
| D5-2 (DP-102) | — | yes | 1 |
| D5-9a (VAL-05-101 docs) | — | — | 1 (docs) |
| D5-3 (DP-103 CRITICAL) | yes (canonicalisation/migration approach) | **yes (mandatory)** | 1 |
| D5-4 (DP-104/105) | — | yes | 1 |
| D5-5 (DP-106) | — | yes | 1 |
| D5-6 (DP-107) | — | yes | 1 |
| D5-7 (DP-108/109) | — | yes | 1 |
| D5-8 (DP-110) | — | yes | 1 |
| D5-9b (DP-111 docs) | — | — | 1 (docs) |

A Researcher is required for D5-3 (the identity model + migration approach is the only genuinely open design question in this phase).

---

## (e) Rollout safety

- **DP-101, DP-102, DP-106, DP-107, DP-108, DP-110**: no schema change; plain revert.
- **DP-105**: changes a graph-less dashboard's outcome from silent COMPLETED to a failure/no-op message — behaviour-visible; documented.
- **DP-103**: **the only data-migration hazard in this phase** — the migration normalises stored `dims`; a documented backfill precedes any revert.
- No other schema change; no other migration.

---

## (f) Per-finding disposition ledger

| Finding | Band | Block | Disposition |
|---|---|---|---|
| DP-101 | HIGH | D5-1 | coerce nullable settings at the read |
| DP-102 | MEDIUM | D5-2 | validator finiteness refusal |
| DP-103 | CRITICAL | D5-3 | injective identity (JSON null) + migration/backfill |
| DP-104 | MEDIUM | D5-4 | durable/response detail for skipped graphs |
| DP-105 | MEDIUM | D5-4 | fold zero-graph into the guard |
| DP-106 | MEDIUM | D5-5 | single authoritative rows figure |
| DP-107 | MEDIUM | D5-6 | parse-time column existence check |
| DP-108 | MEDIUM | D5-7 | order charts by `Graph.id` |
| DP-109 | MEDIUM | D5-7 | bounded APPEND read |
| DP-110 | LOW | D5-8 | safe/canonical write surface + correct docstring |
| DP-111 | LOW | D5-9b | doc correction |
| VAL-05-101 | MEDIUM | D5-9a | document APPEND as an exception |

---

## (g) Definition of done

1. All eleven `DP-*` findings + VAL-05-101 discharged per §(f).
2. Each block implemented, locally validated, committed **separately**.
3. Documentation updated per `docs/00-overview/doc-maintenance-rules.md`, committed separately.
4. Final independent validation passed.
