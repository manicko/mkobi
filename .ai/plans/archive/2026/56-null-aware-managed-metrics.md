# Null-aware managed metrics — living roadmap (Tasks 123–129)

Planner: read-only. Repo HEAD at planning time `1077a3ac2bd362ea3756ac9c1fceb96650e712f9`
(branch worktree; dirty with planning/task-doc edits only). Number `56` verified free
in `.ai/plans/` (top level stops at `44-*`; `.ai/plans/codex/` stops at `55-*`).

Sources reconciled in full: audit `.ai/tmp/audit-123-129.md`, design intent
`.ai/plans/codex/55-managed-import-blank-cells.md`, gate context
`.ai/plans/codex/29-theiss-b07-sizing-gate.md` and `.ai/plans/codex/49-b07-approval-readiness.md`,
tasks `123–129`, `AGENTS.md`, `.kilo/rules/project.md`, `.kilo/rules/commands.md`.

This document is the plan of record for execution sequencing. The seven tasks in
`.ai/tasks/todo/123..129` remain the authoritative requirement text; this roadmap
adds ordering, decisions, risk gates and per-task verification. Planning addenda live in
`.ai/tasks/plan/`.

---

## 1. Scope in one paragraph

The managed Theiss source parser (`prepare_source`, processor `theiss_v1` v1) currently
**refuses** any blank numeric cell (`_validate_retained` raises). Real member files 8–13 of
the 35-member B07 inventory carry blank numeric cells, so the production contract stops 047
by design. The approved policy turns declared numeric blanks into **null** (a real missing
observation) while preserving explicit zero as a real observation. This requires a
versioned processor, null-preserving aggregation with observation counts, a reserved
coverage contract in the existing JSONB, bounded member diagnostics, coverage-aware
queries, coverage presentation in charts/PNG/PDF, and a Codex requalification of the
rebuilt B07 candidate before 047/098/028.

---

## 2. Status table

Status legend: `pending` = startable now, `blocked` = gated by an upstream task,
`execution` = run by an external harness (Codex).

| Task | Title | Status | Owner agent (first round) | Commit |
|---|---|---|---|---|
| 123 | Normalize declared numeric blanks as null | **done** | Implementor (DeepSeek V4.1 Flash), Planner-specified | `39aa86aa` + `ee00500c` (rehearsal) |
| 124 | Preserve null measures and observation counts through publication | **done** | Implementor, Planner-specified | `a3c0b493` + `57998fab` + `aa729fec` (validation fixes) |
| 125 | Report structured numeric-blank diagnostics in batch status | **done** | Implementor, Planner-specified | `ab366325` + `6adeb5a4` (shared seam) |
| 126 | Show numeric-blank notices from batch status | **done** | Implementor (inline verify; no Planner) | `780dafad` |
| 127 | Query observed metrics and report coverage | **done** | Implementor, Planner-specified | `064bd5a2` + `f351a495` (source-fact unit) |
| 128 | Present metric coverage in charts, PNG and PDF | **done** | Implementor, Planner addendum | `ab4240c5` + `8cd9eac6` (contract alignment) |
| 129 | Requalify the null-aware B07 candidate | **out of scope** — remains in `todo/`, not run this session | — | — |
| 130 | Keep missing selected ratings out of G11 coordinates | **done** | Implementor, Validator-reviewed | `5f13a729` + `b0756a93` (scoped coverage population) |
| 131 | Present source facts and rating weeks separately | **done** | Implementor, Validator-reviewed | `739e9a8a` + `8c2ded29` (pluralisation and export proofs) |
| 132 | Count G03 coverage over the comparable YTD window | **done** | Implementor, Validator-reviewed | `834f5c4e` |
| 133 | Count G04 coverage in source facts across both weekly windows | **done** | Implementor, Validator-reviewed | `b340f966` |
| 134 | Keep G11 measured_facts in the common source-fact unit | **done** | Implementor, Validator-reviewed | `b25e2e5b` |
| 135 | Verify the candidate's declared processor version in the offline release check | **done** | Implementor, Validator-reviewed | `0dcd7936` + `f90f9543` (falsifiable AC4 tests) |

Commit column left blank intentionally; Planner is read-only and records commit identity
only when a task lands.

---

## 3. Dependencies and order

From the audit §2.3 graph, unchanged:

```
123 (parser) ──► 124 (worker null + coverage persistence) ──► 125 (status diagnostics)
                                                          └► 127 (query coverage) ──► 128 (charts/export)

126 (frontend notice) ─────────────────────────────────────────────────────────────► 129
125, 126, 128 ─────────────────────────────────────────────────────────────────────► 129 ──► 047 ──► 098 ──► 028
```

Execution order (wave = safe parallelism; one implementor at a time per
`.kilo/rules/commands.md`):

1. **Wave 1 (start now):** 123 and 126. Independent; 123 is the parser/versioning
   foundation, 126 is a self-contained frontend notice over typed fixtures whose optional
   `blank_numeric_cells` field shape is already frozen by plan 55.
2. **Wave 2:** 124 — null-preserving worker + coverage persistence. Riskiest step; resolve
   the `_group`/`float()`/`PreparedAggregateRecord` contract before writing code.
3. **Wave 3:** 125 and 127 in parallel after 124. Both consume 123's predicate; neither
   depends on the other. They touch disjoint file sets (125: `package_batch.py` diagnostics
   pass + `ingestion_batch_service.py`; 127: `dashboard_query_repo.py` +
   `dashboard_query_service.py` + `models/dashboard_query.py`). 125 and 124 both edit
   `package_batch.py` and `models/ingestion_batch.py`, so 125 must follow 124 — not run
   alongside it.
4. **Wave 4:** 128 after 127 (export snapshot schema review first).
5. **Wave 5:** 129 (Codex) last, then 047 → 098 → 028.

---

## 4. Architecture decisions (binding for the Implementor)

These remove open design questions. Symbol-level only; no line numbers.

### (a) Task 123 — versioned processor exposure

- **Contract:** keep processor **key** `theiss_v1` for the legacy path and add a
  **new version** on the same key. `get_preprocessor(key, version)` becomes a version
  dispatch table: `(theiss_v1, 1)` → current `prepare_source` unchanged; `(theiss_v1, 2)`
  → the new blank-normalizing processor. `load_dashboard_package` keeps validating
  `manifest.processor` + `manifest.processor_version` against the table.
- **What bumps `processor_version`:** setting `manifest.json.processor_version` from `1`
  to `2` (and leaving `processor` = `theiss_v1`). This is the single switch. The
  `data_contract_fingerprint` (`definition_fingerprints`) already folds
  `processor` + `processor_version` + `processing`, so the bump automatically makes
  `managed_target` and the worker refuse to mix v1 aggregates with v2 imports
  (`DASHBOARD_PACKAGE_DATA_INCOMPATIBLE` → reset/re-import path). No fingerprint code
  change is required — only the manifest value.
- **Versioned processor contract:** add a small declarative record to
  `dashboard_packages/models.py` describing the processor version contract
  (e.g. an enum of supported versions and the semantics tag "blank_numeric_is_null").
  Do **not** invent a plugin loader; the registry stays a fixed trusted table
  (`AGENTS.md` rule 7 — follow existing pattern).
- **Shared seam (so 125 can import without importing the worker):** place the
  **field resolution + blank predicate** in a new leaf module
  `src/mkobi/dashboard_packages/theiss/numeric_input.py` (no imports from
  `data/processing/` or `workers/`). It exposes:
  - `numeric_fields(definition) -> tuple[str, ...]` — canonical numeric fields derived
    from **`processing.fields` where `parser == PackageParser.DECIMAL`** (schema-driven;
    NOT the hard-coded `_numeric_fields()` list);
  - `is_blank_numeric(token: str | None, separator: str) -> bool` — the single blank
    predicate (empty or whitespace-only after strip);
  - `parse_decimal(token, separator) -> float | None` — canonical parse returning `None`
    for blank, raising for nonblank-invalid.
  `preprocessing.py` imports this module; `package_batch.py` (125) imports this module.
  Neither imports the other. The predicate is the one shared rule required by the design.
- **Decimal separator:** the parser must use `processing.decimal_separator` (currently
  `","`) rather than the literal `,` hard-coded in `preprocessing.py`. `processing.json`
  needs **no content change** for the separator; it already declares `","`. The header
  mapping stays in `processing.json`; a header rename changes only `source`.
- **Keep v1 frozen:** do not edit the v1 code path's behavior. The v2 processor is a
  separate callable (either a new `prepare_source_v2` or a parametrized factory) that
  reuses `_validate_eligibility`/text/date rules but swaps numeric casting to the
  blank→null rule and drops the raise-on-blank branch for numeric fields only.
- **Migration:** none (JSON resources + Python only). `processing.json`/`manifest.json`
  changes are package resources, not DB schema.

### (b) Task 124 — null-preserving aggregation and coverage persistence

- **Null-preserving aggregation primitive:** `_group` must stop using bare `.sum()`.
  Per measure produce **two columns**: the observed sum and the observation count. Use
  `pl.col(name).sum().alias(name)` **only when an observation exists**, i.e. compute
  `pl.col(name).count().alias(count_key)` alongside. To keep `0.0 ≠ null`, express the
  measure as `pl.when(count > 0).then(sum).otherwise(None)`. Concretely: aggregate with
  `sum` and `count` per measure, then null out the sum where count == 0. This yields
  `None` for an all-null group (the probe-confirmed defect: bare `.sum()` returns `0.0`).
  The observation count for each measure and each declared raw/standardized pair is
  carried forward.
- **`_write_parts` guard:** replace the unconditional
  `pl.all_horizontal([is_finite()]).all()` assertion — it must **allow null** and only
  refuse non-finite (`NaN`/`inf`) values. Use `is_null() | is_finite()` per measure so a
  legitimate null passes while `NaN`/`inf` still refuse with `VALIDATION_ERROR`.
- **`PreparedAggregateRecord.metrics`:** widen from `dict[str, float]` to
  **`dict[str, float | None]`**. Keep `allow_inf_nan=False`. Remove the `float(...)`
  hard cast in `iter_prepared_graph_chunks`; map a Polars `None` through as JSON `null`
  (a real `None`), and cast a present number via `float(...)`.
- **Backward compatibility to stored JSONB:** existing `aggregated_data.metrics` rows
  keep plain finite floats — unchanged shape remains valid under `float | None`. A legacy
  aggregate with no coverage object is read as **legacy / not fully observed** (never
  reinterpreted). No data backfill; legacy rows simply lack the reserved key. This is a
  read-time distinction, not a migration.
- **Reserved coverage object name and placement:** the object lives **inside the same
  `metrics` JSONB** under the reserved key **`__mkobi_coverage`** (per plan 55). It does
  **not** collide with measure reads: `dashboard_query_repo._MEASURE_KEYS` is a closed
  frozenset of the four rating keys and `_measure_value` only addresses those names, so
  an extra key is invisible to measure reduction. The coverage object shape (a strict
  Pydantic model, `extra="forbid"`) is:
  ```json
  {
    "eligible_facts": <int>,
    "measures": { "<measure>": { "observed": <int> } },
    "pairs": { "<raw>__<standard>": { "joint_observed": <int>, "raw_sum": <float>,
                                      "standard_sum": <float> } }
  }
  ```
  Salt the reserved key so it can never equal a declared measure id (the `__mkobi_` prefix
  guarantees this; measure ids are `LocalId` = `^[A-Za-z][A-Za-z0-9_-]*$`, which cannot
  start with `_`).
- **Where it is built:** in `_group` (per member) and again in the global merge. Counts
  and pair sums are **added** across members during the merge (member→final), so the
  coverage must be part of the aggregated frame, not a side channel. Carry it through the
  same Parquet parts as extra columns, then lift it into `__mkobi_coverage` in
  `iter_prepared_graph_chunks` when building each `PreparedAggregateRecord`.
- **`_canonicalize_dims` interaction:** metrics are **not** canonicalised (only dims are);
  the coverage object is nested JSON and must be stored verbatim. Confirm the storage
  write path does not stringify nested metric values (it does not today — assert this in
  the task's tests).
- **Legacy query behavior:** add a per-response flag path only in 127; in 124 keep old
  bindings' stored rows untouched and ensure a legacy row (no `__mkobi_coverage`) is
  publishable/readable.
- **`BatchCounts` invariant:** untouched by 124. Any observation counts live in the
  aggregation frame/coverage object, **not** in `BatchCounts`
  (`eligible_rows + excluded_rows == source_rows` stays intact).

### (c) Task 125 — diagnostics persistence placement

- **Decision: reuse the existing member `counts` JSONB column. No new column. No Alembic
  migration.** Rationale: `ingestion_batch_members.counts` is already a JSONB column owned
  by member preparation (`record_prepared_member` writes
  `preparation.counts.model_dump(mode="json")`). The plan's `blank_numeric_cells` is
  member-preparation-derived, generation-owned and clearable on invalidation — exactly the
  lifecycle `counts` already has (`_invalidate_outputs` nulls `counts`). Adding a sibling
  column would require an Alembic revision (rule 13) for no behavioral gain.
- **Shape change:** extend `BatchPreparation` (and the persisted `counts` JSONB) with an
  **optional** `blank_numeric_cells` object (a strict Pydantic model). Because `counts`
  is currently a bare `BatchCounts` dump, introduce a wrapper model
  `MemberPreparationCounts` = `{counts: BatchCounts, blank_numeric_cells: ... | None}`
  **or** keep `counts` = `BatchCounts` and add a sibling key inside the same JSONB blob.
  Decision: keep the persisted JSONB as a **single object** with two keys —
  `{"counts": {...}, "blank_numeric_cells": {...} | null}` — and make the projection
  tolerant of the legacy single-`BatchCounts` payload (`status` currently does
  `BatchCounts.model_validate(m.counts)`; the new read must accept both). No migration
  because JSONB content shape is application-defined.
- **`BatchCounts` invariant preserved:** `blank_numeric_cells.affected_rows` and
  `blank_cells` are **separate counters**, never folded into `BatchCounts`. Count blanks
  across **all parsed data records including eligibility-skipped ones** using original
  one-based record ordinals excluding the header.
- **Bounding:** cap `columns` at 50, `samples` at 3 records per member, bounded header
  labels, exact totals retained when `details_truncated` is true. Expose header names +
  record numbers only — **never** raw cell values or local paths.
- **Projection:** `BatchStatus`/`BatchMemberStatus` gain an optional
  `blank_numeric_cells` field; FastAPI derives OpenAPI automatically. Mirror in the
  frontend type (owned by 126, but the wire field is defined here as the parity anchor,
  rule 18).

### (d) Task 127 / 128 — coverage response shape and snapshot version

- **Do not repurpose the populated `CoverageMetadata`.** `models/dashboard_query.py`
  `CoverageMetadata` + `DashboardPackageQueryResponse.coverage` already mean
  **date-range observed coverage** (`DashboardQueryCoverage.OBSERVED_ONLY`), rendered by
  `ManagedChartCard.coverageText`. Adding per-measure fields there would silently change
  an existing populated contract.
- **Decision: add a NEW per-measure coverage contract** named **`MeasureCoverage`**
  (or `MetricCoverage`) placed **per chart** on `ChartResult` as an optional
  `metric_coverage: MeasureCoverage | None` (omitted from serialization when absent, via
  the existing `serialize_chart` wrap serializer — same pattern as `segment_order`).
  Shape: per measure `{observed: int, available: bool}` plus per-chart
  `observed_facts: int` and `unavailable_reason: DashboardQueryValueReason | None`. This
  keeps the date-range `coverage` field untouched and gives charts/export one reusable
  object. Naming avoids the `CoverageMetadata` collision entirely.
- **Availability semantics:** a mixed bucket sums observed values and reports coverage; an
  all-missing scope is `unavailable` (reason `NO_DATA`) — never zero. Explicit zero stays a
  real `0`. Rank entities on observed selected metrics with the full observed market in the
  denominator (incl. Others). Duration ratio uses paired observations with existing
  zero-denominator rules. Scatter keeps observed airing weeks incl. zero-rating weeks;
  rating-per-week uses only weeks with an observed selected rating and reports both counts.
- **Legacy results stable:** a legacy binding (no `__mkobi_coverage`) yields
  `metric_coverage = None` and existing behavior — never reinterpreted as fully observed.
- **Export snapshot version (128):** because we are ADDING an optional field to
  `ChartResult` (already embedded per-chart in `ManagedExportSnapshotV1`), the snapshot
  schema changes. **Decision: bump `MANAGED_EXPORT_SNAPSHOT_VERSION` from `1` to `2`** and
  update `MANAGED_EXPORT_SNAPSHOT_KEY` (`mkobi.export.snapshot.v1` → `mkobi.export.snapshot.v2`),
  only if 128 actually embeds coverage in the snapshot metadata. If 128 concludes coverage
  is presentation-only and NOT embedded, **no version bump** — the roadmap records the
  conditional. The task must state which branch it took and why. Both PNG (`iTxt`) and PDF
  (`info.MKOBIExportSnapshotV1`) encoders import the shared projection, so a bump touches
  both encoders plus the snapshot module.

### (e) Task 129 — Codex requalification scope (no code design)

- 129 is a **verification task** (`type: verification`, `executor: Codex`). No code design
  here. The roadmap records its prerequisites and what "requalification" concretely
  re-runs.
- **Prerequisites:** 125, 126, 128 landed and integrated; the null-aware candidate built
  from the post-123–128 source.
- **Requalification concretely re-runs:** (1) rebuild/re-pin the wheel + role image from
  the new source, recording `source revision`, `wheel_sha256`, `worker_image_digest`;
  (2) replay the **045 offline wheel** procedure and the **046 role parity** procedure
  producing new report digests with the same accepted harnesses; (3) reconcile the
  unchanged **35-member read-only inventory** (352,112,434 compressed bytes, ordered
  content SHA `d8340def…`) and (4) issue a **revised sizing authorization** before 047
  reruns. Earlier 045/046 records stay attributable to the old candidate `d28dc1a3`.
- Do not disturb the leftover `mkobi-b07-parity-db` container (owned by the 046 sandbox).

---

## 5. Risks and mitigation

| # | Risk | Impact | Mitigation |
|---|---|---|---|
| R1 | `_group` bare `.sum()` collapses all-null → `0.0` (probe-verified) | "observed zero" indistinguishable from "all missing" | 124 uses sum+count → null-when-unobserved; regression test proves null ≠ 0.0 |
| R2 | `iter_prepared_graph_chunks` `float(row[name])` raises on null | publication `TypeError`/`ValidationError` | 124 widens `metrics` to `float \| None` and maps Polars `None` through; test the null path |
| R3 | `PreparedAggregateRecord.metrics: dict[str, float]` has `allow_inf_nan=False` | contract cannot represent null | 124 changes type to `float \| None`, keeps `allow_inf_nan=False` |
| R4 | `CoverageMetadata` name collision (date-range vs per-measure) | silently changes an existing populated contract; frontend renders wrong | 127 adds a NEW `MeasureCoverage` per chart; `coverage` untouched |
| R5 | `__mkobi_coverage` / `blank_numeric_cells` treated as existing | Implementor assumes absent behavior | Roadmap + addenda state they are NEW contracts (audit §3.4, §6) |
| R6 | `BatchCounts` invariant `eligible+excluded==source` | model-enforced `ValueError` on bad counting | diagnostics are a separate counter; never folded into `BatchCounts` |
| R7 | `processor_version` bump changes `data_contract_fingerprint` | legacy bindings / queued jobs could refuse or mix representations | intentional: v1 stays served by `get_preprocessor`; fingerprint change is the guard; test old-binding retention (124) |
| R8 | `_write_parts` `is_finite()` guard rejects legitimate null | false `VALIDATION_ERROR` on all-null sub-batch | 124 relaxes guard to `is_null() \| is_finite()` |
| R9 | Export snapshot schema change breaks PNG/PDF readers | old artifacts unreadable | 128 bumps snapshot version ONLY if coverage is embedded; both encoders updated together; older-response test |
| R10 | Diagnostics persist JSONB shape change breaks legacy `counts` validation | older stored batches fail `status` | 125 read accepts both legacy `BatchCounts` and new wrapper; older-batch test |
| R11 | `process_entry` / v1 code touched by accident | breaks every managed import (frozen bindings) | v2 is an additive callable; v1 path untouched; v1-behavior regression test in 123 |

---

## 6. Confirmed audit discrepancies (recorded, must be handled by the named task)

1. **all-null → `0.0` in `_group`** (probe-verified, polars 1.41.2). The current aggregate
   cannot represent "observed zero vs all missing". Owned by **124** (R1).
2. **`float()` in `iter_prepared_graph_chunks`** hard-casts every measure; a null raises.
   Owned by **124** (R2).
3. **`PreparedAggregateRecord.metrics: dict[str, float]`** with `allow_inf_nan=False` — no
   nullable metrics, no coverage slot. Owned by **124** (R3).
4. **`CoverageMetadata` name collision** — the existing `coverage` field is date-range
   `OBSERVED_ONLY`, already populated and rendered. Owned by **127** (R4).
5. **`__mkobi_coverage` and `blank_numeric_cells` are NEW contracts**, present only in plan
   55, absent from `src/` (grep negative). Introduced by **124** / **125** respectively (R5).
6. **`BatchCounts` invariant** `eligible_rows + excluded_rows == source_rows` is
   model-enforced; diagnostics must be a separate counter. Owned by **125** (R6).
7. **`get_preprocessor` is hard-pinned to `theiss_v1` v1**; `load_dashboard_package`
   validates the processor at load. **123** must edit `registry.py` (R7, R11).
8. **126 files list is minimal**; the wire field must also be mirrored in
   `ingestionBatch.types.ts` `BatchMemberStatus` for the diagnostics payload.

---

## 7. Agent notes per task

- **Auditor** = deeper investigation when a premise is unverified or a hidden contract is
  suspected.
- **Researcher** = compare credible approaches **only where a real fork exists**.
- **Validator** = review a high-risk plan or validate a critical milestone.
- **Planner** = refine into semantic code units (addenda in `.ai/tasks/plan/`).

| Task | Auditor | Researcher | Validator | Planner |
|---|---|---|---|---|
| 123 | Not needed — premises verified (audit §6) | Not needed — versioning path is determined by `definition_fingerprints` | **Recommended** before implementation: `registry.get_preprocessor` + fingerprint change is the highest-blast-radius edit (breaks every managed import if wrong) | Done — addendum `123-...-PLAN.yaml` |
| 124 | Not needed | Not needed — the null-preserving primitive is settled (sum+count→null) | **Recommended** — review the `metrics: float \| None` + `_write_parts` guard + JSONB coverage placement before code | Done — addendum |
| 125 | Not needed | Not needed — persistence placement decided (reuse `counts` JSONB) | Not needed — medium risk, mechanical once 124 lands | Done — addendum |
| 126 | Not needed | Not needed — existing notice pattern | Not needed | Not needed (audit §7: do NOT send to Planner) |
| 127 | Not needed | **Possibly** — only if the per-chart `MeasureCoverage` shape must be reconciled with an unknown consumer; audit found none, so default is no Researcher | **Recommended** — invasive reduction changes across every chart type | Done — addendum |
| 128 | Not needed | Not needed — snapshot version is a conditional decision, recorded | Not needed | Addendum (snapshot compatibility) |
| 129 | Not needed | Not needed — reuses accepted 045/046 harnesses | **Recommended** — validate the revised authorization record before 047 | Done — scope note (§4e) |

**First round recommendation:** start 123 and 126 in parallel now. Send 123 to a
**Validator** before its implementation approval (fingerprint/registry blast radius). No
Researcher round is required to start. A Validator pass is recommended again at the 124
milestone (highest-risk step) and at the 127 milestone.

---

## 8. Test requirements per task (behavior / integration only)

**Explicitly forbidden:** trivial internals tests — no test that only asserts a private
helper exists, a constant equals itself, a `StrEnum` member's `.value`, a Pydantic field
type, or that a function returns its input. Every listed scenario must exercise an
observable contract (parser output, persisted JSONB/rows, API response, rendered notice,
ChartResult fields, export snapshot bytes).

### 123 — parser (host-runnable: imports `theiss.preprocessing` only)
- Blank cell (`""`) vs **quoted whitespace** (`"  "`) vs **explicit zero** (`"0"` vs
  `"0,0"`) vs **invalid nonblank** (`"abc"`) → null / null / `0.0` / raise respectively,
  for every declared decimal field.
- Renamed numeric headers: a header rename in `processing.json.source` preserves canonical
  output (mapping-only change).
- Arbitrary ad types and unrelated text columns keep existing rules; text/date/eligibility
  unchanged; undeclared columns unchanged.
- Decimal separator from the package (`","`) honored; a `"."`-separated value under `","`
  schema and vice versa behave per schema.
- **v1-behavior regression:** `get_preprocessor("theiss_v1", 1)` still raises on blank
  numeric cells (existing barrier test stays green).
- Data-contract change prevents mixing: `(theiss_v1, 2)` fingerprint differs from
  `(theiss_v1, 1)`; a v1 binding refused against a v2 definition and vice versa.

### 124 — worker aggregation (container-backed: `.\Makefile.ps1 test-select`)
- **All-null** measure group → metric `null`, not `0.0`; observation count 0.
- **Mixed** group (some observed, some blank) → sum = observed sum; count = observed.
- **Explicit zero** observed → metric `0.0`, count > 0 (distinct from all-null).
- **Jointly observed** raw/standard pair: pair split counts and pair sums survive the
  member→global merge (joint count ≤ each marginal count).
- Member → final merge addition correctness; DB publication (`save_aggregates`) round-trips
  `null` metrics and the `__mkobi_coverage` object verbatim (not stringified).
- **Old bindings / queued snapshots** retain their contract: legacy rows (no coverage key)
  publish/read unchanged.

### 125 — diagnostics (container-backed)
- Exact totals with **truncated** samples: >50 columns and >3 records → totals exact,
  `details_truncated` true, `columns` capped at 50, `samples` capped at 3.
- Record ordinals correct for **quoted multiline** CSV (one-based data-record ordinal
  excluding header).
- Multiple blanks on one record counted once per affected record and per cell.
- Blanks in **eligibility-skipped** records included.
- Older stored batches (legacy `counts` payload) still project without error.
- Authorization: another user cannot read the batch status.
- No sample cell values or local paths leak in the response.
- Prepared diagnostics survive a status refresh and terminal publication.
- `BatchCounts` invariant still holds alongside diagnostics.

### 126 — frontend notice (vitest, host-native)
- Typed status fixtures **with** diagnostics → one non-blocking notice shows counts,
  bounded samples, truncation.
- Fixtures **without** diagnostics and old responses render normally (no notice, no crash).
- Existing lifecycle controls and progress remain usable.

### 127 — query coverage (container-backed)
- No observations → chart `metric_coverage` unavailable; explicit zero preserved.
- Incomplete coverage → observed values summed, coverage reported.
- Jointly observed pair ratio uses paired observations; zero-denominator rules unchanged.
- Missing numeric chart dimension (duration) → row kept for other charts; reduced coverage
  exposed; not treated as zero.
- Weeks with **observed zero** vs **all missing** distinguished.
- Legacy binding (no coverage) → `metric_coverage` null; legacy results stable.

### 128 — charts/PNG/PDF (vitest + export tests)
- Older responses (no `metric_coverage`) render; all-missing fixture shows unavailable;
  mixed fixture shows partial coverage + observed zero distinct.
- Both export formats (PNG iTxt, PDF info) carry/omit coverage per the snapshot decision;
  snapshot version consistent with the chosen branch.

### 129 — Codex verification (no new tests; produces evidence)
- Synthetic import exercised through API and UI; persisted warning, nullable aggregates,
  dashboards and exports checked; old binding and queued-batch fences verified;
  activation keeps existing published data until an authorized reset/re-import.
- New candidate identity + matching installed evidence + full inventory authorization
  recorded before 047 reruns.

---

## 9. Environment notes (from audit §5)

- Test stack already up (`mkobi-test-test-db-1`, `mkobi-test-test-redis-1` healthy);
  `test-up` not required.
- 123's parser tests are host-runnable (`libmagic` not needed). 125/127/128 touch
  `services/`/`file_processing` graphs → run via `.\Makefile.ps1 test` / `test-select`.
  126/128 frontend via `.\Makefile.ps1 fe-test` / `fe-lint` (node_modules present).
- Do not disturb the leftover `mkobi-b07-parity-db` container (046 sandbox owner).

---

## 10. Planning note (self, no audit modification)

The audit was left unmodified as instructed. Three premises remain design-intent only
until code exists (audit §6 last bullet): the exact `PreparedAggregateRecord` serialization
of `null` metrics, the `_write_parts` guard relaxation, and the coverage object's survival
through `_canonicalize_dims` — all are assignments to 124, not unresolved forks. No
Researcher round is required to start. The one **conditional** decision is 128's snapshot
version bump (embedding-dependent); it is recorded, not guessed, and resolved by 128's own
implementation. See §11 for the single open item the Planner is flagging.

---

## 11. Unresolved forks

**None blocking start.** One conditional (not a fork requiring a Researcher before
implementation): 128's decision to bump `MANAGED_EXPORT_SNAPSHOT_VERSION` depends on
whether coverage is embedded in the snapshot. The roadmap pre-decides the branch rule
(bump iff embedded; both encoders together otherwise no bump). If, during 128, a real
consumer conflict appears, the named Researcher question would be:
**"Does any external reader depend on `mkobi.export.snapshot.v1` key stability, such that
adding coverage should be carried outside the versioned snapshot instead of bumping it?"**
No such consumer was found by the audit, so no Researcher round is scheduled now.

— Planner

---

## 12. Progress log (Tech Lead)

### 2026-11-15 — Task 123 DONE

- Commits: `39aa86aa` (product) and `ee00500c` (rollback rehearsal realignment).
- Delivered as decided in §4a: fixed `(theiss_v1, version)` dispatch, `prepare_source` v1
  untouched, `prepare_source_v2` with schema-driven numeric fields and separator, leaf
  module `theiss/numeric_input.py` (`numeric_fields` / `is_blank_numeric` /
  `parse_decimal`), `PackageProcessorContract` + `PackageProcessorVersion` /
  `PackageSemanticTag` StrEnums, `manifest.processor_version` 1 → 2.
- Blocker found and closed: the 078/079 rollback rehearsal encoded the superseded
  "presentation-only upgrade" premise and therefore failed on the new data fence. The
  Implementor's HOLD offered (A) re-scope or (B) retire. **Tech Lead chose (A)**: the
  rehearsal now proves the unacknowledged apply is refused (422), the acknowledged apply
  moves the data contract and bumps `reset_epoch`, the pre-reset read returns the 409
  `DASHBOARD_PACKAGE_DATA_INCOMPATIBLE` fence, and the documented reset/re-import
  (`DELETE /dashboards/{id}/data`) restores a readable census. The fence assertions were
  not weakened.
- Verification: `tests/dashboard_packages` 1364 passed / 3 skipped / 0 errors
  (previously 1351 + 11 errors); targeted suite 461 passed / 3 skipped; ruff clean;
  mypy clean on the changed packages.
- Consequence carried forward: every v1↔v2 package transition is data-invalidating. Tasks
  124–128 must not assume ack-free transitions, and 129 must re-run its live harness
  against the null-aware candidate.
- Hand-off signatures for downstream tasks: `numeric_fields(processing)` and
  `is_blank_numeric(token, separator)` from `theiss/numeric_input.py` (125),
  `get_preprocessor(key, version)`, `processor_contract(key, version)` (124 wiring).

— Tech Lead

### 2026-11-15 — Tasks 124–128 DONE; 129 out of scope

Validation round (`.ai/tmp/validate-123-128.md`) found 1 BLOCKER, 6 MAJOR and 3 MINOR.
All were fixed and re-validated to **0 BLOCKER / 0 MAJOR**, with 5 minors recorded as
accepted residuals (see below).

| Task | Product commit | Follow-up fixes |
|---|---|---|
| 124 | `a3c0b493` | `57998fab` (merge invariant + legacy-tolerant mixed store), `aa729fec` (mypy gate, legacy partition, total validation) |
| 125 | `ab366325` | `6adeb5a4` (single field resolution, predicate type honesty) |
| 126 | `780dafad` | `e38123a6` (enum allowlist for the two new backend families) |
| 127 | `064bd5a2` | `f351a495` (source-fact unit, total/disjoint coverage states, joint-sum construction test) |
| 128 | `ab4240c5` | `8cd9eac6` (completeness against `applicable_facts`, `no_data` precedence) |

Decisions taken during the fix round (supersede the earlier roadmap text where they differ):

1. **Merge invariant.** A stored measure is `observed_count > 0 ? observation_sum : null`.
   Two carried columns (`__mkobi_sum_<m>`, `__mkobi_observed_<m>`) make the result
   partition-invariant; the count, never the sum's nullness, decides "unobserved" because
   a Polars float `sum` over an all-null column returns `0.0`. Guarded by a five-partition
   property test over `prepare_batch` → `merge_parts` → `aggregate_record`.
2. **Mixed store is legacy-tolerant.** A legacy part contributes its value once and its
   counts stay `null` ("not stated", distinct from `0`). `merge_parts` scans under an
   explicit union schema so the aggregate is order-independent.
3. **Blank predicate is `str | None` only**, enforced with `TypeError`; the dead float
   branch added by 125 was deleted. `resolve_source_columns(processing, available)` in
   `theiss/numeric_input.py` is the single source resolution for both the v2 processor and
   the diagnostics. CRLF was proven non-reproducing and pinned by an LF-equivalence test.
4. **Coverage unit is source facts** everywhere (`eligible_facts` == `observed_facts`).
   Coverage states are total and disjoint; a covered store with an empty window reports
   `no_data`, and only a legacy store / legacy-only window / window with no rows omits the
   object. The renderer measures completeness against `applicable_facts`.

Accepted residuals (documented, not fixed): scatter sentence mixes weeks with facts;
a pre-`f351a495` API response renders stale coverage fields on the post-`8cd9eac6` card
(no stored artifact affected); `observed_facts_between` and `_measure_coverage_available`
remain lightly exercised; DONE yamls' `files:` sets under-declare legitimate companion
files.

Documentation: `38cdc36a` documents the processor versions and the
v1→v2 data-invalidating reset/re-import runbook, the reserved `__mkobi_coverage` object,
member blank-cell diagnostics, per-chart `metric_coverage`, the v2 export snapshot, and
splits the managed-query contract into `docs/02-dashboards/dashboards-managed-query-api.md`.

Open item for whoever picks up 129: `blank_evidence` materialises the member once more
than before preparation (a throughput, not correctness, risk — re-measure it against the
35-member inventory).

— Tech Lead

### 2026-11-16 — Tasks 130–131 DONE (scatter observations and coverage units)

Both tasks were the residuals from the §13 validation round (M2). The worktree already
contained an uncommitted implementation of each when the batch started; each was taken
over, reviewed critically, completed and committed rather than reimplemented.

| Task | Commit | What landed |
|---|---|---|
| 130 | `5f13a729` | A G11 point now requires an observed selected-rating week; unrated entities are omitted, genuine zero ratings keep a point; X = total airing weeks, AWW divides by rated weeks; centres are market-wide and selection-independent; `true_row_count`/budget count drawable points only |
| 130 fix | `b0756a93` | Coverage numerator and denominator describe **one population**: the chart's selected scope (unrated entities included), available on the truncation path; `scope_census` now takes the full `RowScope`, which corrected the same denominator defect for the other chart types; `measured_facts` documented as reduction inputs |
| 131 | `739e9a8a` | One formatter (`describeMeasureCoverage`) feeds both the card and the PNG/PDF snapshot; facts and rated weeks are distinct units; a transitional object without `applicable_facts` is omitted (no `NaN`, no inferred completeness); snapshot stays v2 and old notes still parse |
| 131 fix | `8c2ded29` | Pluralisation (`1 rated week`), observed-zero proven at the export seam, TS mirror of the `measured_facts` unit |

Validator verdict: **ship both**. Final gates: backend selection 1450 passed / 3 skipped;
ruff clean; mypy clean (144 files); `fe-lint` clean; `fe-test` 1319 passed; `tsc -b` exit 0.

Decisions recorded:

1. **Coverage describes the chart scope, not the window.** The denominator is the scoped
   source-fact population (audience/category/advertisers/entity selection/profile year);
   the numerator is the stored observed count over the same rows. The scatter's centres
   stay market-wide by design, so "points narrow, centres do not".
2. **`measured_facts` is the reduction's own inputs.** Source facts for most charts, but
   plotted entities for the entity-dimension scatter. The field is not renamed; the unit
   is documented in the model, the service and the TS mirror.
3. **A transitional coverage object is not annotated.** Without a real
   `applicable_facts` denominator it is treated exactly like legacy, never inferred
   complete and never rendered as `NaN`.
4. **The snapshot note is now the shared statement text.** Version stays v2; a stored v2
   artifact carrying the old short word still parses, and v1 still reads as legacy.

Deferred / accepted residuals:

- Task 131's "Check the live artifact under 129" clause is **deferred by design** — 129
  did not run. It stays unverified until 129 executes.
- **G04 comparable-YTD** still pairs a whole-window census with rows restricted to
  `first_year…cutoff`; the same class of defect as the scatter MAJOR, pre-existing from
  127 and not introduced here. Fix with the next coverage change (follow-up task).
- The `scope_census(scope=None, date_start=…)` arm has no caller; the scatter
  selection vs OTHERS-pooling population asymmetry is not yet documented in the model.
- Task yaml files move unchanged, so their `status:` field still reads `pending` in
  `done/`; the roadmap table and the commits are the authoritative record.

— Tech Lead

### 2026-11-16 — Tasks 132–134 DONE (one source-fact unit on every chart)

These three close the residuals recorded after 130–131: the G03 window/census
mismatch, the G04 week-vs-fact counting, and the G11 `measured_facts` unit drift.

| Task | Commit | What landed |
|---|---|---|
| 132 | `834f5c4e` | `comparable_ytd_census` derives facts and observations from the **same** per-year cutoff predicate and emitted-market scope `comparable_ytd_totals` reduces; one bounded aggregate row, so coverage survives output-budget truncation; cutoff, leap-day rule, year metadata, selection and Others unchanged |
| 133 | `b340f966` | `scatter_window_census` sums stored facts and observed counts over the **same current and prior ISO YTD windows** the weekly projection reads; rated weeks stay separate; threshold, comparable windows, ranking and Others unchanged |
| 134 | `b25e2e5b` | `measured_facts` for G11 is the source-fact population behind **emitted** points (`0` when nothing is emitted); observed ratings, rated weeks and the drawable point count stay separate; model, service, TS mirror and API docs state one unit; no snapshot schema change |

Validator verdict: **ship all three**. Final gates: backend selection 1466 passed /
3 skipped; ruff clean; mypy clean (144 files); `tsc -b` exit 0; `fe-lint` clean;
`fe-test` 1319 passed.

Decisions recorded:

1. **One unit, one window.** Every chart's three coverage counters are source facts over
   the window its reduction actually reads. `measured_facts` is no longer a
   reduction-input exception; it is the facts behind what was emitted.
2. **Coverage survives truncation.** Both new censuses are single aggregate rows computed
   before the budget branch, so a refused payload still states a true pair.
3. **G03/G04 pair from shared predicates.** The census re-uses the totals/weekly window
   construction rather than re-deriving it, so the two sides cannot drift.

Deferred / accepted residuals:

- **G03 ignores `category`, `advertisers` and `display_brands`** in both
  `comparable_ytd_totals` and `comparable_ytd_census` — the pair is consistent, but a
  filtered request is not honoured. Pre-existing, not introduced here; follow-up task.
- An `OUTPUT_LIMIT` G03 can render `Complete: N of N facts observed` with
  `returned_row_count == 0` — a recorded presentation choice, not a counting defect.
- G03 now scans the comparable window twice (totals + census) — a performance note.
- `_scatter_coverage` passes the same value for `scoped_population` and
  `relevant_facts`; harmless duplication.
- A concurrent participant's task-registry sync currently shows the `done/132..134`
  files deleted and `todo/132..134` re-added in the worktree. The commits contain the
  task moves; the churn is outside this batch's scope and was not reverted.

— Tech Lead

### 2026-11-16 — Task 135 DONE (release check binds to the declared registration)

| Commit | What landed |
|---|---|
| `0dcd7936` | `declared_registration` reads the pinned checkout manifest through the validated package model; both probes report `processor_key`/`processor_version`; stage 4 binds to the declared triple, compares installed manifest bytes with the pinned manifest and refuses absent/unsupported/mismatched registrations with distinct diagnostics; passing evidence carries the triple; `parity_manifest` derives its expectation from evidence; `ParityPreflight.PROCESSOR_EVIDENCE_MISSING` refuses incomplete identity before Docker |
| `f90f9543` | AC4 tests made falsifiable; the exercise exposed a real gap — parity accepted evidence whose callable disagreed with the declared registration. `_processor_evidence_resolves` now refuses `PROCESSOR_MISMATCH` in preflight, before any container starts |

Key decisions:

1. **Expected identity comes from the pinned manifest, not a constant.** `PINNED_PROCESSOR`
   survives only as documented history and an `__all__` mark; no decision path reads it.
2. **The schema marker stays `v1`.** 045/046 documents remain readable history but cannot
   qualify a new live verdict; they are classified `PROCESSOR_EVIDENCE_MISSING`, not
   `PROCESSOR_MISMATCH`.
3. **Both gates use the same witness.** Stage 4 and parity resolve the callable through
   `declared_callable(key, version)`, so they cannot disagree about what a registration
   means.
4. **No production change.** Only `tests/dashboard_packages/theiss_installed_release_check.py`
   and its test changed; no `src/mkobi`, no registry, no processor.

Validator verdict: **accept**. Focused suite 280 passed; broader packaging selection 659
passed / 3 skipped; ruff clean; `mypy src/` 0 errors; the harness keeps its four
pre-existing mypy errors, none new.

Hand-off to Codex for 129: a v2 candidate now passes end-to-end where it previously failed
stage 4 by construction. Evidence captured before `0dcd7936` must be regenerated; a replayed
old `identity` block is refused by preflight. The installed probe emits two extra JSON
fields, so a strict stdout consumer must tolerate them.

Remaining minor items: three redundant post-sentinel assertions; the registered-key test
monkeypatches private registry tables; DONE yamls keep `status: pending` by process.

— Tech Lead

### 2026-11-16 — Task 047 rerun BLOCKED on the intermediate-byte cap

The authorized 35-member sizing run on candidate `19038507` executed and stopped on a
production cap. It is **not** a measured 35-member report and G-SIZING remains blocked.

| Item | Value |
|---|---|
| Run dir | `.ai/tmp/codex-129-19038507-135/sizing/run-20261116T141248Z` |
| Report SHA-256 | `e43e801fc8ac271332327c79624dc459893e70c30d113f45a2f78cd4902db927` |
| Inventory SHA-256 | `57f903b8dcb6beb5e1897e674da327dd59076fa6fa73a1dd1664eb2bc5a043c1` |
| Cap | `intermediate_bytes` (`ManagedBatchSettings.max_intermediate_bytes`), limit 1,073,741,824 from manifest settings |
| Phase | production preparation, inside a member's part writes; no member completed |
| Observed | intermediate charge `< 1,073,741,824` (next write crossed); scratch tree 1,425,798,303 |
| Envelope | CPU 943.6 s of 7,440; cgroup memory 2.04 GB of 4.29 GB; RSS 651 MB; swap 0; scratch 1.43 GB of 2.15 GB; elapsed 418 s of 1,800 |

Every runtime limit had headroom; only the byte budget bound. `member_count: 0` is the
truthful zero-of-a-stopped-run: a member is appended only after all its parts are written,
so the refusal discarded the loop position and gave no per-member attribution.

Decisions:

1. **No 35-member bound can be derived from this run.** It died inside the first member;
   any whole-inventory number would be a guess.
2. **The task stays in `todo/` with its stop block.** The task's `failure_action` keeps
   G-SIZING blocked, so a blocked verification does not move to `done/`.
3. **`098` must not consume this run.**

Open question for Codex: authorize a **single-member** measurement first (recommended — it
turns the extrapolation into a calculation), or raise `max_intermediate_bytes` for another
full 35-member rerun.

— Tech Lead

### 2026-11-16 — Task 047 rerun PASSED under the revised authorization

Codex issued `codex-retry-authorization` after the cap hit: `max_intermediate_bytes`
2 GiB (from 1 GiB), memory 5 GiB, scratch 3 GiB, CPU 4, swap 0, hard kill 1860 s. The
authorization is based on single-member and largest-member samples and carries their
evidence digests. The 35-member rerun completed with **exit 0 and no cap hit**.

| Quantity | Measured |
|---|---|
| Members / graphs | 35 / 11 |
| Compressed / expanded | 352,112,434 / 4,212,736,734 |
| Intermediate bytes | 1,441,799,151 = 717,462,221 parts + 724,336,930 merge, residual 0 |
| Aggregate rows | 7,112,420 (of 20,000,000) |
| Intermediate rows | 14,279,226 (of 20,000,000, 71.4%) |
| cgroup memory peak | 2,443,747,328 of 5,368,709,120 (45.5%) |
| RSS peak | 800,399,360 |
| Scratch | 1,793,911,585 of 3,221,225,472 (55.7%) |
| CPU | 1,066.42 CPU-s over 476.72 s = 2.24 of 4 vCPU |
| Elapsed | 476.72 s of 1,800 s (26.5%) |

Report canonical body `4c4aa63d…`, file bytes `37c4cd23…`; inventory `57f903b8…` and
contents `d8340def…` match the authorization. Evidence is sanitized; cleanup complete;
all four earlier run directories preserved. Task moved to `done/` (`65f29986`, evidence
reconciliation `5213b32b`).

Decisions and corrections:

1. **The intermediate row counter is definitional, not a bug.** The report value is
   `budget.rows` (member part writes + merge output). The Validator's decomposition used a
   non-existent `MemberEvidence.intermediate_rows` field; the true decomposition is
   `7,166,806 + 7,112,420 = 14,279,226`, residual 0. No cap depends on the label, and no
   rerun was needed.
2. **The row cap is consumed at 71.4%, not 35.6%.** `max_aggregate_rows` is enforced by the
   same cumulative counter, so 14,279,226 of 20,000,000 is the relevant figure. The decision
   record was corrected.
3. **The sole tight limit is total expanded bytes.** The run used 4,212,736,734 of
   4,294,967,296 — **1.9% (82,230,562 bytes) free**. Every other limit has comfortable
   headroom. This is the one allowance a normal import could exhaust.

Open decision for Codex: adopt production limits from these counters and **raise the
total-expanded allowance**; transfer, publication and end-to-end limits remain for
`G-REAL-DATA`. `098` may consume the r2 measurement.

— Tech Lead

### 2026-11-16 — Task 028 DONE (approved B07 import bounds applied)

`docker/docker-compose.b07.override.yml` now applies only the measured and approved
values from `29-theiss-b07-approved-bounds.json` (`0dd51b11…`). Commit `6268c023`.

| Area | Applied |
|---|---|
| Managed batch (app + rq-worker) | the eight `MANAGED_BATCH__*` values: 35 members, 16 MiB member, 384 MiB total compressed, 256 MiB expanded member, **5 GiB total expanded**, 2 GiB intermediate, 20 M rows, 1800 s |
| API | `TMPDIR=/app/data/tmp_uploads`, `UPLOAD__MAX_FILE_SIZE_MB=100` |
| Worker | `UPLOAD__MAX_FILE_SIZE_MB=100`, `mem_limit=memswap_limit=5,368,709,120` (swap disabled), `cpus: 4.0`, `deploy.resources.limits.memory: "5368709120"` |
| Edge | `NGINX_CLIENT_MAX_BODY_SIZE=512m`, production profile inherited, no config duplication |

Verification: render with base + override under project `mkobi-b07` and the production
profile → exit 0; 23 projection rows / 30 distinct keys, 0 failures; base-only vs
base+override drift confined to the intended additions; the rendered env resolves into
`ManagedBatchSettings` as ints with `coherent_limits()` accepting. Tests:
`tests/test_config.py -k managed_batch` 35 passed; `test_batch_preparation.py` 23 passed.
Effective member ceiling `min(100 MiB, 16 MiB) = 16,777,216`; edge 512 MiB stays above it.
The 4 GiB `app_data` free-space floor is recorded in the override header and the evidence as
a `G-REAL-DATA` live-preflight gate — it is not compose-expressible.

Decisions and hand-off:

1. **The override is a faithful application of the approved manifest.** No base compose
   change, no preserved lease/heartbeat/DB-timeout restatement, no secrets in the overlay
   or evidence, no import or deployment run.
2. **Carry to `G-REAL-DATA`: re-derive `max_total_expanded_bytes`.** The approved 5 GiB
   derives from the 047 **all-periods** expansion (4,212,736,734), while production
   accumulates **per-member, period-specific** expanded bytes. The member and intermediate
   caps bind first, so B07 is not blocked, but the ceiling must be measured on the quantity
   production actually charges. The 047 harness hard-codes `period=None`, so this needs its
   own attributable run, not a reinterpretation of r2.
3. **The 8,120-row discrepancy is closed.** `14,279,226 = 7,166,806 + 7,112,420`, residual
   0; member records carry `aggregate_rows`, not `intermediate_rows`. The approved 20 M row
   cap is unaffected.
4. **The no-op pins are deliberate.** `UPLOAD__MAX_FILE_SIZE_MB=100` and
   `NGINX_CLIENT_MAX_BODY_SIZE=512m` equal the base defaults and are restated so a future
   base change cannot silently diverge from the approved manifest.

— Tech Lead

### 2026-11-16 — Tasks 136–139 DONE (live-gate repairs)

| Task | Commit | What landed |
|---|---|---|
| 136 | `af7cd978` | Edge listens on IPv4 (`listen 80;` beside `[::]:80`), healthcheck probes `http://127.0.0.1/`; isolated production-profile sandbox proves pre-fix IPv4 empty reply (curl 52) with a healthy Docker status, post-fix IPv4 SPA 200, proxied `/health` 200, container IPv6 200, healthcheck healthy; static regression test added |
| 137 | `52715786` | `_identity_select()` with `raiseload("*")` on the four identity/credential lookups; pre-fix 13 statements with 2 `aggregated_data` selects, post-fix 1/0 per method; tripwire raises; login and authenticated batch status bounded end-to-end |
| 138 | `68e9d5ce` | Same-graph publication buffer flushes at 8000 rows / graph change / end; 2200 → 11 `save_aggregates` calls on the identical 4,400-row publication (123.10 s → 92.08 s), 4,400 persisted rows identical; 8000 < 16383 statement bound, no write spans graphs; rollback/empty/legacy preserved |
| 139 | `3430b58c` | 60 s RQ grace at `_ensure_batch_delivery` for initial delivery and redelivery; managed deadline stays 1800, RQ timeout 1860, effective ceiling 1920; controlled 2 s deadline yields `FAILED` with a non-null error, prior revision untouched, no partial aggregates, generation retained |

Documentation: `f3a37748` (nginx probe and deadline behavior), `b41a8230` (plan 29 addendum reconciling 1800/1860/1920), plus the plan status-row fix.

Validator verdict: **ship 136–138 and 139's code**; the plan/doc reconciliation is now committed. Final gates: backend selection 226 passed / 3,265 deselected; ruff clean; `mypy src/` 0 errors (144 files); `tsc -b` exit 0.

Decisions and accepted residuals:

1. **The 60 s grace is delivery-layer only.** The approved manifest's `job_timeout_seconds: 1800` remains the managed deadline and is unchanged; the RQ timeout becomes 1860 and RQ's monitor margin makes the non-cooperative ceiling 1920. Plan 29 and the docs now state all three.
2. **The non-cooperative AC is met by proxy.** The test pins the finite inputs and RQ's unchanged kill path (`get_heartbeat_ttl = timeout + 60`); an actual force-kill could not be reproduced in this container. The hard-kill reconciliation fallback still covers it.
3. **138's mechanism is proven; its timing numbers are from one run.** The call reduction and identical aggregates are asserted in tests; the 123.10 → 92.08 s figure is recorded here and in the commit body, not as a tree artefact.
4. **137's statement counts differ by probe** (13 in the fix's test vs 9 in Codex's identity-loader proof) because the fixtures differ; both show the same aggregate-select defect and the same one-statement result.
5. **139's task yaml under-declares `test_batch_publication.py`** as a required test file; the test lives there because the publication fixtures do. The file is in the commit.
6. **DONE yamls keep `status: pending`** by process; the commits and this roadmap are the authoritative record.

— Tech Lead

### 2026-11-16 — Task 138 reopened/fixed; Task 140 done (automatic observation)

**138 — ceiling split fixed.** Codex's review found the buffer appended a whole part before
checking the ceiling: parts `[2000,2000,2000,1999,2000]` produced one **9999-row** write.
`e08afcc5` feeds each part into the remaining capacity, flushes at exactly 8000 and carries
the remainder; a part larger than the ceiling splits. Measured on real PostgreSQL with the
review's exact shape (two runs each): pre-fix `[9999]` → fixed `[8000,1999]`, 9,999 rows
persisted once and identical content in every run. The original 2200→11 figure is the graph
cardinality, not a ceiling proof; it is no longer used as one.

**140 — observation handoff.** `observeKnownBatch` existed but had no production caller, so
a 202-queued admission left the dialog in `observing` with zero automatic GETs.
`64d1119c` calls it after `finishOperation` in both `runAdmission` and `runLoad`, inside the
admitting body and before the outer `.finally`. The existing read-only observer supplies the
visibility, authority, busy and single-read rules; terminal admission sends no read and no
write is ever replayed. Tests prove a rendered Start → 202 → automatic reads → terminal
render with no Refresh click and no direct observer call, plus terminal admission, settled
Load, hidden/stale/revoked and multi-render.

Validator verdict: **ship 138 outright; ship 140's controller with AC3 deferred.**

Decisions and open items:

1. **140's browser AC is deferred, not skipped.** The Python stage harness refuses at
   seeding because the frozen V1 and packaged V2 resources do not share the retained-data
   contract (`51c1ae87…` vs `ca33a50c…`) — introduced by task 123 (`39aa86aa`) and asserted
   by `ee00500c`. It affects every browser AC in this chain, not just 140. The two-fixture
   seeding path needs an owner before the next browser requirement; Codex's handoff covers
   the eventual live verification.
2. **138's measurement fixture is a one-off script**, preserved at
   `.ai/tmp/measure-138-fixture.py.bak`; the durable proof is the seam regression tests.
3. **140's task yaml lists `ManagedBatchUploadModal.tsx`, which needed no change** — the
   handoff belongs in the controller's admission body, not the presentation layer.
4. **Some new tests are guards rather than discriminators** (4/8 publication, 2/6
   controller); the discriminating ones are named in the validation report.

— Tech Lead

### 2026-11-17 — Task 141 measured; Task 139 reopened/fixed

**141 — full publication measured on the frozen `2b1b4453` candidate.** The run used the
candidate images only (no host `src/` mount), the approved settings, a scratch 2400 s
`MANAGED_BATCH__JOB_TIMEOUT_SECONDS` on app and worker, and the public API driver
(`theiss_v2_managed_batch_rehearsal`, recipe 8) for one dashboard and one finalize.

| Quantity | Measured |
|---|---|
| finalize → all 35 prepared | 541.38 s |
| finalize → first store flush | 553.91 s |
| publication store span | 1,519.0 s |
| publication basis (total − preparation) | 1,537.53 s |
| finalize → complete | **2,078.91 s** of the 2,400 s diagnostic (321.09 s margin) |
| storage calls / rows / max | **893 / 7,112,420 / 8,000**, zero over |
| terminal | `completed`, revision 1, 35/35 members, progress 100 |
| reconciliation | source 3,421,233; eligible 2,152,877; excluded 1,268,356; digests `d8340def…`/`57f903b8…` |
| coverage diagnostics | 6 members, 12,289 rows, 34,523 blank cells, 5 headers, truncated |

The 1,800 s deadline would still have missed by 278.91 s, which matches the 6,533,306/7,112,420
row stop. The 2400 s figure is a diagnostic basis, not a production limit, and does not close
`G-REAL-DATA`. Evidence `fc50cac4…` (relabelled to `b80d55b1…` when the duration names were
disambiguated).

**139 — reopened and fixed.** The cooperative deadline rolls back the publication
transaction, which also discards every in-transaction lease renewal; the committed lease is
then expired, `_terminal`'s lease-liveness predicate matched zero rows, and the batch stayed
`preparing`. `ca995dbe` adds `settle_deadline_failure`, one CAS in a new bounded transaction
on the exact observed claim (id, generation, status, token, observed lease, non-terminal,
executing, `expires_at > now`, deliberately **no** lease-liveness predicate). It clears the
token and lease and never renews. A concurrent recovery winner or terminal batch makes it
return `False` and leaves the winner intact. `INVALID_TRANSITION` still routes through
`repo.fail`, preserving the live-deadline/redeliver behaviour.

Validator verdict: **accept 141 and the 139 reopen.** Gates: 55 passed; ruff clean;
`mypy src/` 0 errors (144 files).

Open follow-ups, each with an owner:

1. **Post-publication staging cleanup** reports incomplete (`FILE_PROCESSING_ERROR`) on a
   fully successful import. The revision and rows are committed; the staging tree is not
   reclaimed. Owner: Codex / next B07 task.
2. **The reconciler's own `repo.fail`** (`ingestion_batch_reconciliation.py`) still uses the
   live-lease CAS, so a lapsed candidate can end the sweep with no committed status. Schedule
   it onto `settle_deadline_failure` before the next recovery-path change.
3. **Transfer wall-clock is unrecorded** for 141 because the driver JWT expired during the
   long poll; all 35 uploads provably completed before finalize. Owner: `G-REAL-DATA`.

— Tech Lead

### 2026-11-17 — 139 (r3), 142–145 DONE (deadline, window, refresh)

| Task | Commit | What landed |
|---|---|---|
| 139 r3 | `f47ae37f` | The expired-claim settlement is gated on the **owned** `asyncio.timeout` scope or the monotonic deadline. Unrelated errors and external cancellation keep the live-lease `fail` + reconciler; cancellation propagates. The recovery-winner test now starts from an expired executing lease and proves `generation == G+1` before the CAS refusal; terminal and expired-lifetime fences and the public-status `FAILED` are covered |
| 142 | `4f0a3931` | `MANAGED_BATCH__JOB_TIMEOUT_SECONDS` 1800 → **2400** on app and rq-worker only. The 098/028 sizing manifest stays byte-identical (`0dd51b11…`) as history; the render shows both roles 2400 and RQ 2460 / monitor 2520 |
| 143 | `cc35b6d4` | `BatchStatus.observation_window_seconds = job_timeout_seconds + 300` (B07: **2700**), optional and `gt=0`, on every write response and GET; the hand-maintained TS mirror updated. No OpenAPI→TS codegen exists — documented deviation |
| 144 | `68c084d2` | Only the status GET opts out of `skipAuthRefresh`; the existing interceptor refreshes once and replays exactly one GET, preserving authority and abort. All mutations keep no-refresh/no-replay |
| 145 | `e8eae13b` | The advertised window is frozen on the first healthy read (legacy 900 s when absent/invalid, clamp 60 min); 2 s cadence for 60 s then 15 s; the frozen window and 300-read cap gate healthy **and** transient polling without rebasing. A 2700 s / 35-minute import renders terminal with one finalize and no Refresh |
| — | `a66626e9` | Comment records why the 2700 s client window deliberately outlives the 2520 s broker kill |

Validator verdict: **ship all five**, 0 blockers. Gates: backend selection **81 passed**; `fe-test` **77 files / 1355 passed**; `ruff` clean; `mypy src/` 0 errors (144 files); `fe-lint` and `tsc -b` clean.

Decisions and residuals:

1. **The client window intentionally exceeds the broker ceiling.** 2700 s advertised vs
   2520 s effective kill (2400 + 60 grace + 60 monitor). The surplus keeps a slow status
   read observable while the server rolls back and records the terminal settlement.
2. **The 300-read cap is a ceiling, not a reachable stop.** Under the 60-minute clamp the
   elapsed window binds first (≈240–267 polls); the test now asserts the cap is never
   exceeded rather than that polling stops at read 300.
3. **No TypeScript codegen exists.** The response-model mirror is hand-maintained; only
   StrEnum families have a parity test, so a future field can drift silently. A mirror
   parity guard is a worthwhile follow-up.
4. **The reconciler still uses the live-lease `repo.fail`** (`ingestion_batch_reconciliation.py`)
   and can silently refuse a lapsed candidate's failure. It must move onto
   `settle_deadline_failure` before the next recovery-path change. Owner: next recovery task.
5. **DONE yamls keep `status: pending`** by process.

— Tech Lead

### 2026-11-18 — 145 (r2) and 146 DONE; full suite green

| Task | Commit | What landed |
|---|---|---|
| 145 r2 | `48e08272` | Automatic timers are clamped to the remaining frozen window (`scheduleBoundedRead`); `observeRead`/`readOnce` re-check the elapsed and read budgets at dispatch before counting and before the GET. A 1 s window arms one 1 s timer and stops on `budget`; a retry that cannot fit is refused; a late callback cannot dispatch. Foreground Refresh and the uncertain-write budget are unchanged |
| 146 | `cd2d63ce` | Public dashboard reads refuse the eight unused relationships by name and load only `layout` for detail. `get` 12 → **2** statements with aggregate reads 2 → **0**; `get_by_name` 2/0; `get_by_user` both branches and `get_all` bounded/0. A listener that refuses `from aggregated_data` lets all metadata routes complete; layout, permission, pagination and mutations unchanged |
| — | `2644be32`, `33810d4b` | The transport test now expects the graced RQ timeout (`managed_delivery_timeout(900) = 960`) instead of the stale 900 |

Validator verdict: **ship all three**. **Full backend suite: 3474 passed, 37 skipped, 1 deselected, 0 failed** (18 m 49 s). `fe-test` 77 files / 1365 passed; `ruff` clean; `mypy src/` 0 errors (144 files); `fe-lint` and `tsc -b` clean.

Decisions and residuals:

1. **A keyword selection is not a gate.** The full suite had been red since `3430b58c` because
   every prior gate used `-k` selections that exclude `test_batch_transport`. The full
   `.\Makefile.ps1 test` target is now the gate for changes the narrow selections miss.
2. **The 145 window is enforced twice.** The earlier ad-hoc transient check from `e8eae13b`
   remains alongside `scheduleBoundedRead`; both use the same predicate. Harmless but
   redundant — collapse it when the policy is next touched.
3. **146 refuses relationships by name, not `raiseload("*")`.** A wildcard also refused
   `layout`, which no option ordering restored; naming the eight unused relationships keeps
   the one allowed load explicit.
4. **The TS mirror remains hand-maintained** (no codegen), so a future field can drift.
5. **DONE yamls keep `status: pending`** by process.

— Tech Lead
