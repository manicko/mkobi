---
phase: "08"
phase_name: "code-quality"
id_prefix: "QLT"
mode: "problems-only"
report_status: "validated"
executor: "validator"
severity_taxonomy: ".kilo/commands/audit/phases/08-audit-code-quality.md#severity-taxonomy"
code_ref: "d7ff8516"
---

# Audit Findings — Validation Report

## Summary

Twelve audited findings (`QLT-001`–`QLT-012`) were re-derived from this tree (`d7ff8516`).
Eleven are confirmed at their audited bands and one (`QLT-006`) is re-graded from MEDIUM to
HIGH against phase 08's own rubric clause "a value with two homes". Every probe the input
declares (`ruff` counts, `ruff format --check`, the shipped and lifted `mypy` runs, the
dashboard-name model probe) was re-executed and reproduces exactly. Six confirmed findings
carry a recorded adjustment to their text, not their substance: `QLT-001`'s "four homes"
undercounts the sites it itself lists and its "bounded by the client schema" rationale is
false for the server update path; `QLT-004`+`QLT-010` are ordered so that the first change
turns the type gate red; `QLT-005`'s fix names an instance method as a shared helper;
`QLT-007`'s rollout note claims a new toolchain dependency that `check` already has;
`QLT-008`'s nested body is 269 lines, not ~285; `QLT-011`'s fix offers two materially
different directions. No finding is rejected, merged away or recorded as not substantiated.
The dominant audit-output defect is a namespace collision: the run re-mints `QLT-001`–`QLT-010`,
identifiers a completed `08-code-quality-remediation` phase already consumed under different
subjects (`VAL-08-008`), including two items still recorded as open in `docs/SPEC.md`. Three
further audit-output defects are recorded under `VAL-08-…`; none invalidates an audited finding.

## Scope

**Examined:** `QLT-001`–`QLT-012`; every primary, secondary and disambiguator token; each band
against phase 08's `Severity Taxonomy`; each `Fix:`, `Verify:` and `Related:` target; the
`QLT-` namespace against `docs/SPEC.md`, `.ai/plans`, `Makefile.ps1` and the sibling reports
(01–16 raw, 01–07 validated); the report's front matter and per-finding fields against
`.codex/templates/audit-findings.md`; and the vacuous-control angle applied to every shipped
gate or test the findings lean on. Executing paths read include `pyproject.toml`,
`Makefile.ps1`, `src/mkobi/models/{dashboard,dashboard_package,types,processing_logs,enums}.py`,
`src/mkobi/db/models/{dashboard,filters,processing_configs,user,layout}.py`,
`src/mkobi/db/repositories/dashboard_repo.py`, `src/mkobi/services/{dashboard,dashboard_package,
aggregation,auth,user}_service.py`, `src/mkobi/utils/validators.py`, `src/mkobi/app.py`,
`src/mkobi/workers/data_worker.py`, `src/mkobi/models/transformation_configs.py`,
`frontend/src/shared/types/formSchemas.ts`, `frontend/src/features/admin/model/dashboardCreation.ts`,
its test, `frontend/src/app/routes.tsx`, `frontend/package.json`, `frontend/eslint.config.js`,
`.ai/tools/config_check.py`, `.github/workflows/ci.yml`, `docs/06-backend/testing.md` and
`docs/99-reference/run-guide.md`.

**Tools:** static reading with `read`/`grep`; host `.venv` `ruff 0.15.17` and `mypy 2.1.0`;
the input's `.ai/tmp/mypy-probe2.ini`; the input's `.ai/tmp/probe_names.py` re-run with
`PYTHONIOENCODING=utf-8`; PowerShell `Select-String`; `git rev-parse`. The working tree carries
two uncommitted documentation edits (`docs/06-backend/configuration.md`,
`docs/99-reference/configuration-reference.md`) that no finding touches; `code_ref` matches HEAD.

**Not verified:** no Docker stack, test database, Redis, browser or HTTP surface was started, so
no project gate (`test`, `test-fast`, `fe-lint`, `fe-test`, `fe-build`, `migration-check`,
`config-check --contracts`) was re-run and no finding is confirmed on a runtime observation. The
input's `mypy-probe.ini` (untyped-def probe) was not re-run; only `mypy-probe2.ini`, which carries
`QLT-004`/`QLT-010`, was. The prior phase-08 audit report is absent from the tree, so the
identifier collision is re-derived from its remediation record in `docs/SPEC.md` rows 3.42–3.43,
not from the earlier report. Stored dashboard names were not inspected, so the input's "nothing
wrong is in storage yet" is unsettled, not confirmed; it is recorded against `QLT-001`.

## Distribution

| Severity | Audited | Confirmed in place | Re-graded | Merged | Rejected | Not substantiated | Unsettled |
|---|---|---|---|---|---|---|---|
| CRITICAL | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| HIGH | 1 | 1 | 0 | 0 | 0 | 0 | 0 |
| MEDIUM | 7 | 6 | 1 (`QLT-006` → HIGH) | 0 | 0 | 0 | 0 |
| LOW | 4 | 4 | 0 | 0 | 0 | 0 | 0 |
| **Total** | **12** | **11** | **1** | **0** | **0** | **0** | **0** |

After the recorded re-grade the actionable bands are: HIGH 2 (`QLT-001`, `QLT-006`), MEDIUM 6
(`QLT-002`, `QLT-003`, `QLT-004`, `QLT-005`, `QLT-007`, `QLT-008`), LOW 4 (`QLT-009`, `QLT-010`,
`QLT-011`, `QLT-012`). Validation-level findings are counted separately in the `VAL-08-` section
and are never mixed into this table.

## Findings

| ID | Audited band | Disposition | Final band | Anchor resolved |
|---|---|---|---|---|
| QLT-001 | HIGH | confirmed (rationale, count and fix target adjusted) | HIGH | yes |
| QLT-002 | MEDIUM | confirmed | MEDIUM | yes |
| QLT-003 | MEDIUM | confirmed | MEDIUM | yes |
| QLT-004 | MEDIUM | confirmed (sequencing corrected) | MEDIUM | yes |
| QLT-005 | MEDIUM | confirmed (fix target corrected) | MEDIUM | yes |
| QLT-006 | MEDIUM | re-graded | HIGH | yes |
| QLT-007 | MEDIUM | confirmed (rollout note corrected) | MEDIUM | yes |
| QLT-008 | MEDIUM | confirmed (size corrected) | MEDIUM | yes |
| QLT-009 | LOW | confirmed | LOW | yes |
| QLT-010 | LOW | confirmed | LOW | yes |
| QLT-011 | LOW | confirmed (fix direction unresolved) | LOW | yes |
| QLT-012 | LOW | confirmed | LOW | yes |

### QLT-001 — [HIGH] — CONFIRMED (rationale, count and fix target adjusted)

**Anchor:** `src/mkobi/models/dashboard.py::DashboardCreate.validate_name` — resolves (class 133,
validator 141–150). Secondary anchors resolve: `DashboardUpdate` (219), `DashboardConfig` (83),
`DashboardPackageApplyRequest` (`dashboard_package.py` 66), `createDashboardSchema`/
`updateDashboardSchema` (`formSchemas.ts` 130, 147), `genericDashboardDraftSchema`/
`packageDashboardDraftSchema` (`dashboardCreation.ts` 52, 70) and `Dashboard.name`
(`db/models/dashboard.py` 47–48). **Disambiguator:** `"Name can only contain letters, numbers,
spaces, and hyphens"` occurs inside the primary validator (149). **Checked:** static plus the
model probe re-run on the host.

**Problem re-derived:** the rule has six executable homes in five distinct shapes (the generic
client draft mirrors create): blank create
(`len` 3–100 and `^[a-zA-Z0-9\s-]+$`, 144–149), update (no rule at all, 222), package apply
(length 3–100 only, `dashboard_package.py` 74), the generic client draft (same ASCII rule,
`dashboardCreation.ts` 52–58), the edit client schema (`min(1)` and `max(100)`, no pattern,
`formSchemas.ts` 148) and package client (length only, `dashboardCreation.ts` 70–73). The server
update path is not bounded by any client: `DashboardService.update_dashboard` passes
`model_dump(exclude_unset=True)` straight through (`dashboard_service.py` 324–331) to
`DashboardRepository.update`, which spreads the keys onto the row (`dashboard_repo.py` 250); the
column is `String(255)` (`db/models/dashboard.py` 47–48). Package apply does store the submitted
name (`dashboard_package_service.py` 277). Re-running `.ai/tmp/probe_names.py` reproduced every
line of the input's Appendix D fence, including `update 200-char: ACCEPTED ... len=200`.

**Band:** HIGH retained. The rubric's HIGH clause "a rule that must be changed in several
places with no single discoverable one" and "a value with two homes" apply directly, and the
contracts already disagree on the value an operator types. CRITICAL is not established: that
clause requires a wrong value in storage *now*, and stored dashboard rows were not inspected.

**Adjustments recorded:** (1) the title's "four homes" is undercounted — the report itself
names six anchors / five distinct rules, and its own rationale says "five places"; (2) "the
loosest path is bounded by the client schema's 100 characters" is false — the loosest path is
the server update boundary, which the same report proves accepts 200; (3) the fix names
`mkobi.models.dashboard` as the shared type's home and tells `DashboardPackageApplyRequest` to
reference it, but `dashboard.py` already imports `dashboard_package` (line 10), so that reference
is an import cycle; the type belongs in a neutral module both can import; (4) the fix lists three
client schemas and omits `genericDashboardDraftSchema`, the fourth client copy; (5) "nothing
wrong is in storage yet" is an unverified claim about production data — it is unsettled here and
should read as a limit. The finding, its band and its remediation intent stand.

**Disposition:** confirmed; actionable with the corrected target module and the four client
schemas enumerated. `Verify:` target is appropriate.

### QLT-002 — [MEDIUM] — CONFIRMED

**Anchor:** `pyproject.toml::"I001"` — resolves (132). Secondary: `Makefile.ps1::Show-Help`
(resolves at 302; the line is 357) and `Makefile.ps1::Invoke-Format` (1983).
**Disambiguator:** `I001` occurs in the primary `ignore` entry. **Checked:** ran.

**Problem re-derived:** `[tool.ruff.lint]` selects `I` (123) and configures
`[tool.ruff.lint.isort]` (136–138), then `ignore` disables `I001` (132) under the comment
"handled by isort" (131). `isort` and `black` appear in no `uv.lock` `name =` entry and in no
`Makefile.ps1`/workflow target; `ruff` does (lock 1360). `Invoke-Format` is
`ruff check --fix ...` (1984), which cannot sort an ignored rule, while `Show-Help` advertises
`format — Ruff auto-fix (incl. import sorting)` (357). Re-ran on the host: `ruff check --select
I001 src/ tests/` reports **283**, and the exact lint-gate command reports **All checks passed!**

**Band:** MEDIUM retained; the rubric's "a convention rule broken in a narrow surface only"
is the closest named class and the effect is consistency and review noise, not runtime
behaviour. HIGH is not implied: no path branches on import order, and the fix is one mechanical
commit. The docs and configuration both move; the configuration is load-bearing (it decides the
gate), the help line is downstream.

**Disposition:** confirmed; actionable as filed.

### QLT-003 — [MEDIUM] — CONFIRMED

**Anchor:** `pyproject.toml::"E501"` — resolves (129). Secondary: `[tool.ruff.format]` (146),
`[tool.black]` (72), `[tool.isort]` (87), `Makefile.ps1::Invoke-Format` (1983).
**Disambiguator:** `E501` occurs in the primary `ignore` entry. **Checked:** ran.

**Problem re-derived:** `[tool.ruff.format]` sets `quote-style`, `indent-style` and
`preview = true` (146–150); the global `line-length` is 88 (94). No target or workflow invokes
`ruff format` or `ruff format --check` (re-scan: no match in `Makefile.ps1` or
`.github/workflows`). `E501` is ignored under "We ignore line length because Black enforces it"
(127–129), while `black` and `isort` are absent from `uv.lock`. Re-ran on the host:
`ruff format --check src/ tests/ alembic/env.py alembic/versions/` → **281 files would be
reformatted, 55 files already formatted**, exit 1; `ruff check --select E501 src/` → **748**;
the lint gate → All checks passed.

**Band:** MEDIUM retained, same effect class as `QLT-002` (style only, bounded blast radius).
The "two stated reasons" in the title span this finding (Black) and `QLT-002` (isort); that
overlap does not change the defect.

**Disposition:** confirmed; actionable as filed.

### QLT-004 — [MEDIUM] — CONFIRMED (sequencing corrected)

**Anchor:** `pyproject.toml::"mkobi.interfaces.*"` — resolves (180). Secondary:
`mkobi.db.models.*` (176), `docs/99-reference/run-guide.md::"type-checks"` (149).
**Disambiguator:** `ignore_errors` occurs inside the primary override (181).
**Checked:** ran.

**Problem re-derived:** both overrides set `ignore_errors = true` with no comment (175–181);
the populations are 12 model modules plus 2 interface modules (`db/models/*.py` 13 files
including `__init__`, `interfaces/*.py` 3 including `__init__`). The run-guide says the gate
"type-checks `src/` and `alembic/env.py` only" (149–150) and describes the overrides only as
keying "real modules under `src/`" (170–172). Re-ran: `.venv\Scripts\mypy.exe src/
alembic/env.py` → `Success: no issues found in 151 source files`; with
`.ai/tmp/mypy-probe2.ini` → 6 errors in 5 files, every one in `mkobi.db.models`, none in
`mkobi.interfaces`.

**Band:** MEDIUM retained ("a declared rule whose reason is recorded nowhere" and an
undocumented sanctioned-suppression population). Not HIGH: no live defect is exposed by the
lifted probe, and the audience is the next editor of 14 modules.

**Adjustments recorded:** the Fix Order says `QLT-004` "must land before `QLT-010`". That is
wrong as written: removing the `mkobi.db.models.*` override makes `mypy` report the two
`unused-ignore` errors (`processing_configs.py:46`, `filters.py:68`) that `QLT-010` owns, so
`QLT-004` alone fails `typecheck`. The two must land in one change (or delete the ignores first).
This is recorded as `VAL-08-009`.

**Disposition:** confirmed; actionable atomically with `QLT-010`.

### QLT-005 — [MEDIUM] — CONFIRMED (fix target corrected)

**Anchor:** `src/mkobi/utils/validators.py::validate_role` — resolves (53). Secondary:
`AuthService._validate_role` (`auth_service.py` 68), `user_service.py::_validate_role` (29).
**Disambiguator:** `"Check if role is valid"` occurs inside the primary docstring (54).
**Checked:** static (re-ran the scans).

**Problem re-derived:** three implementations. `AuthService._validate_role` (instance method,
68–87) logs `extra={...}` and joins unsorted values; `UserService._validate_role` (module
function, 29–50) logs a formatted message and joins `sorted(...)`; `utils.validators.validate_role`
returns `bool`, never raises, and has no `src/` caller — only `tests/test_validators.py`
imports it. Re-ran the repository scans: the only production call is
`auth_service.py:154`.

**Band:** MEDIUM retained ("a duplicated helper with no divergence yet" — the copies differ
only in message order and log shape; membership agrees).

**Adjustments recorded:** the fix says "keep one raising implementation (in `AuthService`) and
have `UserService` call it". `_validate_role` is an instance method and `UserService` holds no
`AuthService`; as written the shared call cannot be made. The natural home is a module-level
raising helper (replacing the dead bool helper in `utils.validators`). Recorded as
`VAL-08-009`.

**Disposition:** confirmed; actionable with the corrected shared-helper location.

### QLT-006 — [MEDIUM → HIGH] — CONFIRMED AND RE-GRADED

**Anchor:** `src/mkobi/app.py::_setup_static_files` — resolves (530). Secondary:
`frontend/src/app/routes.tsx::AppRoutes` (59). **Disambiguator:** `SPA_TOP_LEVEL_SEGMENTS`
occurs inside the primary function (556). **Checked:** static.

**Problem re-derived:** the serving tier owns a literal
`frozenset({"login", "register", "dashboards", "dashboard", "admin", "profile"})` (556–558)
whose comment names `routes.tsx` as the owner (552), and the fallback branches on it (599).
`AppRoutes` declares the same six top-level segments (63, 71, 81, 91, 101, 113) plus the
nested `/profile/change-password` and `/`. Nothing compares the two: `.ai/tools/config_check.py`
has no `SPA`/`routes` guard (its checks are the OpenAPI, constraints, ui-limits and policy
guards), and the only cross-tier parity suite is the frontend enum suite
(`frontend/src/shared/types/__tests__/enums.test.ts`), which reads backend enums only. A route
added to `AppRoutes` alone therefore falls outside the set and answers the 404 instead of the
shell.

**Band:** re-graded MEDIUM → HIGH. Phase 08's own rubric places "silent today, and the next
change is guaranteed to be made wrongly in the same place: a value with two homes" in HIGH.
This finding is that value: the same six segments have two homes and the next client route is
made in one of them. The input's reason — "the two sets agree today" — is the premise HIGH
explicitly names ("silent today"), and the affected audience (any user following a deep link)
is not the "specific, limited audience" of the MEDIUM clause. The re-grade is recorded, not
applied silently to the input report.

**Disposition:** confirmed; actionable, at HIGH.

### QLT-007 — [MEDIUM] — CONFIRMED (rollout note corrected)

**Anchor:** `Makefile.ps1::Invoke-Check` — resolves (2046). Secondary:
`frontend/package.json::"build"` (line 8). **Disambiguator:** `'migration-check'` occurs inside
the primary body (2056, 2065). **Checked:** static.

**Problem re-derived:** `Invoke-Check` accumulates `lint`, `typecheck`, `fe-lint`, `fe-test`
and `migration-check` (2048–2057) and prints exactly those five (2065). `frontend/package.json`
`build` is `tsc -b && vite build` (8); `lint` is `eslint .` (9) and `test` is
`vitest run --coverage` (10). CI runs `fe-build` as its own step after `fe-test`
(`ci.yml` 108–110). The docs do tell the reader to run the build separately:
`docs/06-backend/testing.md` 539–540 says "Run `.\Makefile.ps1 check` ... and
`npm --prefix frontend run build` for the production build." The omission and the stated
mitigation both hold.

**Band:** MEDIUM retained (a bounded operability gap: a local gate that does not surface a
frontend type error, with CI covering it).

**Adjustments recorded:** the rollout note says `check` "now needs the frontend toolchain
(`fe-install`) where it previously needed only Docker and Node". `check` already runs `fe-lint`
and `fe-test`, both of which require the npm install (`Assert-FrontendDeps`); `fe-build` adds a
slower step, not a new dependency. The correction does not change the fix.

**Disposition:** confirmed; actionable as filed.

### QLT-008 — [MEDIUM] — CONFIRMED (size corrected)

**Anchor:** `src/mkobi/workers/data_worker.py::_process_csv_file_async._run_with_transaction` —
resolves (nested def 732). Secondary: `_process_csv_file_async` (663).
**Disambiguator:** `"Execute all processing and DB operations within the main transaction"`
occurs inside the nested function (735). **Checked:** static.

**Problem re-derived:** the outer function spans 663–1204 (542 lines) and the nested body
732–1000 (269 lines); the input says "roughly 550" and "~285", only the second being ~6% high.
The responsibilities are visible in one pass: CSV settings extraction and defaults (736–748),
`CSVLoader` load (750–762), decimal rewrite and casts, renames, `DataValidator` (840), computed
fields, `apply_transformations` (889), `calculate_aggregations` (911), post-aggregation limit,
`_store_aggregates` (958), filter rebuild, the PROCESSING/COMPLETED/FAILED writes in both the
test arm (1011–1063) and production arm (1102–1191), failure classification, and four
"Deletion site" edges (1019, 1039, 1124, 1168). The docstring (671–727) is the rule's register
and names the fifth removal site outside the function (`file_processing.enqueue_processing_job`,
710–715). Size is the prompt; the multiplicity is confirmed.

**Band:** MEDIUM retained ("responsibility inside a unit" — maintainability, no live
misbehaviour).

**Adjustments recorded:** nested length is 269 lines, not ~285 (the outer 542 matches "~550").

**Disposition:** confirmed; actionable as filed.

### QLT-009 — [LOW] — CONFIRMED

**Anchor:** `src/mkobi/workers/data_worker.py::_store_aggregates` — resolves (1259).
Secondary: `src/mkobi/services/aggregation_service.py::_resolve_metric_agg` (22).
**Disambiguator:** `AggregationFunctionEnum` occurs inside the primary function (1386–1387).
**Checked:** static.

**Problem re-derived:** the worker defaults with `... or "sum"` (1385) and normalises with
`AggregationFunctionEnum(str(metric_agg).strip().lower())` (1387); it then passes an enum to
`AggregationService.aggregate_for_dashboard` (1391), whose signature defaults to `"sum"` (103)
and calls `_resolve_metric_agg` (121), which repeats the strip/lower and raises
`AppException(code=VALIDATION_ERROR)` (42–49). The input's claim that removing the worker copy
moves the failure from a bare `ValueError` to the service's typed refusal is correct: the
worker normalisation raises before the service is reached.

**Band:** LOW retained (no user-visible divergence today; the API validates the setting and the
worker copy is defensive).

**Disposition:** confirmed; actionable as filed.

### QLT-010 — [LOW] — CONFIRMED

**Anchor:** `src/mkobi/db/models/filters.py::Filter.dashboards` — resolves (class 24, attribute
68). Secondary: `src/mkobi/db/models/processing_configs.py::ProcessingConfig.dashboard` (46).
**Disambiguator:** `name-defined` occurs inside the primary comment (68). **Checked:** ran.

**Problem re-derived:** both relationship annotations carry `# type: ignore[name-defined]`
(68 and 46) and both reference `"Dashboard"` as a string without importing it. Re-ran the lifted
probe: `mypy --config-file .ai/tmp/mypy-probe2.ini src/` reports `Unused "type: ignore" comment
[unused-ignore]` at both sites; the shipped gate reports none. `[tool.mypy]` sets
`warn_unused_ignores = true` (161), so the project's own rule would catch it but the
package-wide `ignore_errors` suppresses it.

**Band:** LOW retained (hygiene; no runtime consequence).

**Disposition:** confirmed; actionable, but only inside the `QLT-004` change (see
`VAL-08-009`).

### QLT-011 — [LOW] — CONFIRMED (fix direction unresolved)

**Anchor:** `src/mkobi/utils/validators.py::validate_string` — resolves (101). Secondary:
`validate_uuid` (78), `raise_if_invalid` (198). **Disambiguator:** `min_length` occurs inside
the primary signature (103). **Checked:** ran (re-ran the reachability scan).

**Problem re-derived:** `validate_string`, `validate_uuid` and `raise_if_invalid` are defined
and exported but referenced only inside their own module (docstrings) and
`tests/test_validators.py`; the only consumed names are `EMAIL_REGEX`,
`password_policy_schema_extra` and `validate_password_or_raise` (imported in
`auth_service.py` 26, `models/user.py` 6, `models/auth.py` 7). The module docstring (1–6) still
says "Used for centralized validation throughout the application". `validate_string` declares
`value: str` (102) while branching on `None` and on `not isinstance(value, str)` (124–132). The
specification corpus does not mention these helpers (a docs/plans scan finds only the test-suite
reference in `docs/06-backend/testing.md` 157), so the dead-code label is substantiated.

**Band:** LOW retained (reachability and documentation drift; no runtime consequence).

**Adjustments recorded:** block 5 outcome — the fix "either adopt them ... or delete the three
functions" offers two materially different directions and is therefore not executable until one
is chosen. The finding is confirmed, not rejected; the reader owns the choice.

**Disposition:** confirmed; remediation undecided.

### QLT-012 — [LOW] — CONFIRMED

**Anchor:** `src/mkobi/models/types.py::AggregationConfig` — resolves (90). Secondary:
`src/mkobi/models/processing_logs.py::ProcessingLogRead` (78),
`src/mkobi/models/dashboard.py::DashboardConfig` (83). **Disambiguator:**
`"sum", "avg", "count", "min", "max"` occurs inside the primary class comment (93).
**Checked:** static.

**Problem re-derived:** `types.AggregationConfig` is a `TypedDict` whose `type: str` comment
names `avg` (93), while the module imports the Pydantic `AggregationConfig` as
`TransformationAggregationConfig` (12–14) whose field is `AggregationFunctionEnum` (35), which
spells the member `MEAN = "mean"` and has ten members (257–269). `types.TransformationConfig`,
`types.AggregationConfig` and `types.ProcessingConfigData` have no reader outside `types.py`;
`models/__init__.py` exports the Pydantic class (59–65). The `ProcessingLogRead` example
publishes `"status": "success"` (101) while `ProcessingStatus` has no such member (61–86), and
the `DashboardConfig` example publishes `{"type": "avg"}` (103). `json_schema_extra` is never
validated, so nothing fails today.

**Band:** LOW retained ("documentation, reachability and hygiene drift" — a client author is
the audience, and no branch reads the declarations).

**Disposition:** confirmed; actionable as filed.

## Rejected Findings

None. All twelve findings reproduce from the executing paths in this tree.

## Merged Findings

None. The input's two "merge candidates" are reviewed in *Cross-Finding Analysis* and retained
as separate findings with a shared change window, not merged.

## Validation-Level Findings

These are defects in the audit output, graded on the phase-99 scale. The `VAL-08-` range is
partly taken: `VAL-08-006` is cited in `docs/SPEC.md` row 3.42 and `VAL-08-007` in
`Makefile.ps1:2044`, `.ai/plans/80-dependency-maintenance-batch.md:181` and
`.ai/research/configuration/213-deployment-policy-audit.md:73`; `VAL-08-001`–`005` are cited
nowhere in the tree and are treated as taken but not reproducible. This pass therefore starts at
`VAL-08-008`. None of these rows changes an audited finding's band or disposition; `VAL-08-009`
records the corrections already noted against `QLT-001`, `QLT-004`, `QLT-005` and `QLT-010`.

| ID | Severity | Anchor | Title |
|---|---|---|---|
| VAL-08-008 | MEDIUM | `.ai/audit/08-code-quality/findings.md::"id_prefix: \"QLT\""` | `QLT-001`–`QLT-010` are re-minted over identifiers a completed remediation already consumed |
| VAL-08-009 | MEDIUM | `.ai/audit/08-code-quality/findings.md::"QLT-004 must land before"` | Three remediation instructions cannot be executed as written |
| VAL-08-010 | LOW | `.ai/audit/08-code-quality/findings.md::"## Fix Order"` | Three sections the phase's Report Output names are absent |
| VAL-08-011 | LOW | `.ai/audit/08-code-quality/findings.md::"**Examined:**"` | The Scope list omits two artefacts the findings cite, so the seam check cannot be applied cleanly |

### VAL-08-008 — [MEDIUM] `QLT-001`–`QLT-010` collide with the remediated namespace

**Anchor:** `.ai/audit/08-code-quality/findings.md::"id_prefix: \"QLT\""` — resolves (4).
Secondary: `docs/SPEC.md::"audit findings `QLT-001` … `QLT-010`"` (row 3.43) and
`docs/SPEC.md::"audit finding `QLT-009`"` (row 3.42).
**Problem:** phase 08's Report Output requires a collision check before minting ("report the
collision rather than creating a second namespace"), and none is recorded. `docs/SPEC.md` row
3.43 records a completed phase `08-code-quality-remediation` that consumed `QLT-001` … `QLT-010`
with different subjects: `QLT-001` (`CQLT-1`) was a dashboard-access re-grant that wrote nothing;
`QLT-002` (`CQLT-2`) the grant/list/revoke audience; `QLT-003` (`CQLT-10`) published commands and
paths; `QLT-004` (`CQLT-6`) the schema-drift gate; `QLT-005` (`CQLT-7`) the toolchain
declarations; `QLT-006` (`CQLT-4`) typed repository providers; `QLT-007` (`CQLT-5`) `barmode`;
`QLT-008` (`CQLT-3`) the accessible-dashboard rule; `QLT-009` (`CQLT-9`) the
`ButtonVariant`/`ComponentSize` vocabulary; `QLT-010` (`CQLT-8`) twelve empty declarations. Two
of those are still recorded as **open** — `QLT-005` (`CQLT-7`, suspended) and `QLT-009`
(`CQLT-9`, integration half owned by the Product Owner) — so the collision is between live
claims, not only historical ones. This run re-mints the same ten strings with unrelated
meanings, and its `Related` fields (`QLT-005`, `QLT-009`) therefore point at both the new
findings and the open remediation items. The family's working precedent is the opposite: after
the `DP-001`–`DP-019` remediation, phase 05's next audit starts at `DP-201`, and phase 11's at
`PERF-201`; a prefix whose low range is spent continues in a new hundred range rather than
restarting at `001`.
**Impact:** a reader or task created from `QLT-009` cannot tell the layout-config residual from
the aggregation-name duplication; the same holds for every reused identifier. The audited
findings themselves are valid; only their addresses are ambiguous.
**Evidence:** see Appendix A. Outside the audit family, `QLT-001`–`QLT-010` appear only in
`docs/SPEC.md` rows 3.42–3.43 and the design-reference copy of that file; no `QLT-` marker
appears in `src/`, `tests/` or configuration, and `QLT-011`/`QLT-012` are new and collide with
nothing.
**Fix:** disclose the collision in the report's next revision (a namespace note is sufficient);
qualify downstream references by subject and run (for example "QLT-009 (aggregation-name
normalisation)"); the next phase-08 run continues at `QLT-013`. Do not renumber from this report.
**Verify:** not applicable (audit-tooling defect).

### VAL-08-009 — [MEDIUM] Three remediation instructions cannot be executed as written

**Anchor:** `.ai/audit/08-code-quality/findings.md::"QLT-004 must land before"` — resolves
(Fix Order, Dependencies). Secondary: `::"keep one raising implementation"` (`QLT-005` Fix) and
`::"DashboardPackageApplyRequest` reference it"` (`QLT-001` Fix).
**Problem:** the instructions were not re-derived against import direction or gate state.
(a) `QLT-001` places the shared name type in `mkobi.models.dashboard` and has
`DashboardPackageApplyRequest` reference it; `dashboard.py` already imports `dashboard_package`
(`models/dashboard.py` 10), so the reverse reference is a cycle. The fix also projects into three
client schemas and omits `genericDashboardDraftSchema`, the fourth copy.
(b) `QLT-005` keeps the raising implementation "in `AuthService`" and has `UserService` call it;
`AuthService._validate_role` is an instance method (`auth_service.py` 68) and `UserService` holds
no `AuthService`, so the call cannot be made as written.
(c) `QLT-004` "must land before `QLT-010`"; removing the `mkobi.db.models.*` override makes
`mypy` report the two `unused-ignore` errors (`processing_configs.py:46`, `filters.py:68`) that
`QLT-010` owns, so the first change alone turns `typecheck` red. The report's own "merge
candidates" line (`QLT-004` + `QLT-010`) contradicts its "before" ordering.
**Impact:** the implementer must redesign the shared-helper location, the projection target and
the landing order before the first commit; none of the findings is wrong.
**Fix:** (a) put the type in a module both DTOs already import (a new `models` module or
`models.enums`-adjacent home) and project into all four client schemas; (b) make the one raising
check a module-level helper (the natural home is `utils.validators`, replacing the dead bool
copy); (c) land `QLT-004` and `QLT-010` in one change. Correct the report/plan; do not change the
findings.
**Verify:** not applicable (audit-output defect); the type gate itself is the check.

### VAL-08-010 — [LOW] Three sections the phase's Report Output names are absent

**Anchor:** `.ai/audit/08-code-quality/findings.md::"## Fix Order"` — resolves (542).
**Problem:** phase 08's Report Output names "front matter, summary, findings, distribution,
cross-finding analysis, roadmap, rollout safety, appendices". The report carries Summary, Scope,
Findings, Fix Order and Appendices; it has no distribution table, no cross-finding analysis and
no roadmap. Rollout safety exists only as the "Rollout risk" bullet inside Fix Order. The
resolving template does not itself require those headings (the family-wide pointer drift is
`VAL-07-007`), but the phase file does.
**Impact:** the reader cannot see the band distribution or the work order in the shape the phase
declares; no finding is affected.
**Fix:** add the three sections (and lift the rollout bullet into its own section) in the next
revision of the report.
**Verify:** not applicable (report structure).

### VAL-08-011 — [LOW] The Scope list omits two artefacts the findings cite

**Anchor:** `.ai/audit/08-code-quality/findings.md::"**Examined:**"` — resolves (24).
**Problem:** the Scope paragraph enumerates the frontend contract surface as `package.json`,
`eslint.config.js`, `src/shared/types/enums.ts`, `src/shared/types/formSchemas.ts` and
`src/app/routes.tsx`, and names no documentation surface. `QLT-001` leans on
`frontend/src/features/admin/model/dashboardCreation.ts` and its test, and on the client schemas;
`QLT-004` anchors `docs/99-reference/run-guide.md`; `QLT-007` relies on
`docs/06-backend/testing.md`. All primary anchors are inside the scope, so no finding is
out-of-scope by its primary site; the seam check phase 99 owns cannot be applied mechanically to
the secondary sites because they are not declared as examined.
**Impact:** a later seam audit must re-derive whether those artefacts were in scope; no finding
is invalidated.
**Fix:** list `frontend/src/features/admin/model/dashboardCreation.ts` and
`docs/99-reference/run-guide.md` (and the testing guide) under `Examined`, or drop the secondary
anchors.
**Verify:** not applicable (scope declaration).

## Cross-Finding Analysis

**The two "merge candidates" are not duplicates.** `QLT-002` (I001 disabled) and `QLT-003`
(no formatter gate, E501 disabled) share a theme but not an executable defect: removing the
`I001` ignore does not add a `ruff format --check`, and adding the formatter does not sort
imports. They are co-scheduled in one reformatting commit, which is what the report already
proposes; merging them would erase one of the two gate omissions from the record. `QLT-004`
(the undocumented 14-module exemption) and `QLT-010` (two stale ignores inside it) are
cause-and-consequence, not one finding: deleting the ignores is a separate step from fixing the
four `no-any-return` sites and retiring the override, and both are required. They stay separate
and land together (the input's own "before" ordering is corrected in `VAL-08-009`).

**No two audited findings contradict each other.** The input's cross-phase notes hold:
`QLT-001` and `EXT-015` touch the same dashboard models with different defects (name rule vs
undeclared-key policy) and `QLT-009`'s failure-class consequence is phase 05's (`DP-209`
covers the classifier). Sibling reports 05 and 09 already cite the current `QLT-003`,
`QLT-005` and `QLT-008` correctly, so the new numbering is at least internally consumed; the
SPEC collision (`VAL-08-008`) is the external ambiguity.

**Cross-phase ownership conflict, not new:** phase 07's validated report re-typed `EXT-015`
to phase 08 (`VAL-07-006`), and this report still declines it ("the undeclared-key policy
divergence on the dashboard models is EXT-015's and was not re-filed", coverage row 3). The
concern therefore still has no owning phase; that defect is recorded at `VAL-07-006` and is
not re-minted here. It matters for `QLT-001`'s remediation because the name-rule change and the
`extra` policy change touch the same DTOs and the same client schemas; they should be sequenced
together.

**The vacuous-control angle explains the survival of every gate-related finding.** Six shipped
controls were examined: (1) the `lint` gate runs and reports green over 283 suppressed import
blocks and 748 suppressed long lines — a control deciding nothing; (2) `ruff format --check`
is not invoked by any target, so the formatter control does not exist in the pipeline; (3) the
`typecheck` gate is green over 14 modules, and the lifted probe exposes 6 diagnostics there;
(4) `warn_unused_ignores = true` is green over 0 items in `mkobi.db.models` because the
package override suppresses its own signal; (5) the frontend parity suite examines enum
vocabularies only, 0 route segments; (6) `tests/test_validators.py` exercises three helpers that
no production path calls, and `dashboardCreation.test.ts` deliberately encodes the very split
`QLT-001` reports. Each is a control that runs and reports clean over the exact gap its finding
names; the dashboard test is a remediation blocker, not a gate.

**The input rests on its declared blocks.** All twelve findings map to phase 08's named blocks
(1: `QLT-001`, `QLT-006`, `QLT-012`; 2: `QLT-012`; 3: `QLT-001`, `QLT-012`; 4: `QLT-004`,
`QLT-010`; 5: `QLT-008`; 6: `QLT-001`, `QLT-005`, `QLT-009`; 7: `QLT-002`, `QLT-003`, `QLT-011`;
8: `QLT-004`, `QLT-011`, `QLT-012`; 9: `QLT-002`, `QLT-003`, `QLT-007`), and no finding arrives
from an angle the block list does not name.

## Roadmap

1. **Now:** `QLT-001` (single name rule; corrected shared-module target; all four client
   schemas; regenerate the client contract and update the `dashboardCreation` tests
   deliberately). Coordinate with `EXT-015`, which touches the same DTOs.
2. **Now, one mechanical commit:** `QLT-002` then `QLT-003` (sort imports, then apply the
   formatter; wire `ruff format --check` into the aggregate and fix the `format` help line).
3. **One atomic change:** `QLT-004` + `QLT-010` (fix the four `no-any-return` sites, delete the
   two stale ignores, delete the `mkobi.interfaces.*` override, update the run-guide).
4. **Now:** `QLT-006` at HIGH (add the route/segment equality guard to
   `.ai/tools/config_check.py`, hoisting or parsing the literal as needed).
5. **Then:** `QLT-007` (add `Invoke-FeBuild` to `Invoke-Check` and its pass line),
   `QLT-005` (one module-level raising role check), `QLT-008` (extract the frame builder),
   `QLT-009` (delete the worker normalisation).
6. **Any time — documentation/hygiene:** `QLT-011` (choose adopt-or-delete), `QLT-012`
   (remove the dead TypedDicts and derive the examples from enum members).
7. **Audit tooling:** `VAL-08-008`–`VAL-08-011` before the next phase-08 run.

## Rollout Safety

- **`QLT-001`:** the create contract relaxes; names refused yesterday are accepted today. The
  six client tests and the API suite that assert the current refusal must be updated, never
  deleted. The fix must keep the DB `String(255)` bound in mind: unifying at 100 avoids an
  insert-time `DataError` for longer names.
- **`QLT-002`/`QLT-003`:** a 281-file mechanical diff; `lint`, `typecheck` and the backend suite
  must stay green, and no behavioural change is permitted in that commit. Run the import sort
  before the formatter.
- **`QLT-004`/`QLT-010`:** the model package starts being type-checked; the change is red until
  both the four `no-any-return` sites and the two stale ignores are fixed. One atomic change.
- **`QLT-006`:** the guard must read the literal the server actually uses. Today
  `SPA_TOP_LEVEL_SEGMENTS` is function-local; either hoist it to module scope or parse
  `app.py`, and compare case-sensitively. The route set must remain the six segments plus the
  nested `/profile/change-password` (which is covered by its first segment).
- **`QLT-007`:** `check` becomes slower; it adds no new toolchain requirement (`fe-lint`/
  `fe-test` already require `fe-install`). CI already runs `fe-build`, so nothing undeclared
  reaches production.
- **`QLT-005`:** the shared helper must raise the same `ValueError` shape both services raise
  today; keep the existing service tests green.
- **`QLT-008`/`QLT-009`:** moving code must preserve the transaction boundaries, the two
  committed status transitions and the four deletion-site orderings; `tests/test_data_worker.py`
  and `tests/test_file_cleanup.py` are the gates.
- **`VAL-08-…`:** audit-text corrections, no runtime effect.

## Warnings

- **Architectural:** the same pattern — one rule, a named home, then a second copy that bypasses
  it — appears three times in this set (`QLT-001` name rule, `QLT-005` role check, `QLT-006`
  route segments). Fixing each individually leaves the pattern; the shared-helper and
  cross-tier guard directions in `QLT-001`/`QLT-006` are the reusable part.
- **Reliability:** `QLT-006` is now HIGH on the phase's own rubric: the failing path is a deep
  link that answers 404, and nothing fails at the moment the second home drifts.
- **Maintainability:** `QLT-004` and `QLT-010` are one change window; landing either alone
  leaves a red or a blind gate. `QLT-005`'s fix as written would couple `UserService` to
  `AuthService`; prefer a neutral helper.
- **Dependency:** the formatting/import contract depends on tools the project does not declare
  (`black`, `isort`) and on a `ruff format` step no target runs. Removing the dead configuration
  is part of `QLT-003`, not an optional cleanup.
- **Documentation:** the report's "four homes" undercounts its own anchors, and its
  "bounded by the client schema" claim is contradicted by the 200-character update it proves.
  Separately, `src/mkobi` carries many RFC 7807 comments (`app.py:569`, `utils/exceptions.py:4`,
  `models/error_response.py:1`, `models/processing_logs.py:60/88`, …) while the project rule names
  RFC 9457; that drift is outside the filed set and is recorded here as a coverage observation,
  not a new finding.
- **Cross-phase:** `EXT-015` still has no owning phase (`VAL-07-006`); phase 08's `QLT-001` fix
  touches the same DTOs, so the two remediations must be sequenced together.
- **Namespace:** `QLT-001`–`QLT-010` are ambiguous with the completed remediation record
  (`VAL-08-008`) and two of those identifiers remain open at their old meaning.

## Required Fixes

1. Disclose the `QLT-001`–`QLT-010` namespace collision and qualify downstream references
   (`VAL-08-008`); the next phase-08 run continues at `QLT-013`. Do not renumber from this report.
2. Correct the three remediation instructions (shared-type module, role-helper location, and the
   atomic `QLT-004`+`QLT-010` change) in the report or its follow-up plan (`VAL-08-009`).
3. Add the distribution, cross-finding-analysis and roadmap sections the phase's Report Output
   names (`VAL-08-010`).
4. Add the two secondary artefacts the findings cite to the Scope list, or drop those anchors
   (`VAL-08-011`).
5. Do not close any finding without the `Verify:` test it names; `QLT-006` is now HIGH and must
   be scheduled as such.
6. Resolve `EXT-015`'s ownership before treating phase 08's boundary discipline as complete
   (`VAL-07-006`, still open).

## Advisory Recommendations

- Put the dashboard-name rule in one neutral module (not `models.dashboard`) and project the
  pattern, not only the length, through `frontend/scripts/generate-api-types.mjs`; the generator
  already carries an allow-list, and a `pattern` entry would make all four client schemas derive
  from the server.
- Hoist `SPA_TOP_LEVEL_SEGMENTS` to module scope so `.ai/tools/config_check.py` can read one
  authority rather than parse a function body, and add a `ui-limits`-style guard for it.
- Replace the three role checks with one module-level raising helper and delete the bool helper;
  this is the smallest change that satisfies "one rule, one home".
- Make `ruff format --check` part of `Invoke-Check` in the same commit that removes the `E501`
  and `I001` ignores, so the corpus cannot drift again between the two.
- Derive the OpenAPI `json_schema_extra` examples from enum members (or assert them against the
  vocabulary) so `QLT-012`'s class cannot return.

## Appendices

### Appendix A — Finding-ID namespace ruling

The phase declares `QLT-` in its Report Output. This run mints `QLT-001`–`QLT-012`; the numbers
`001`–`010` were previously consumed by the completed phase `08-code-quality-remediation`
recorded in `docs/SPEC.md` rows 3.42–3.43, so the same strings denote two different findings.
Re-derived provenance (repository-wide scan, `.venv`/`node_modules` excluded):

```text
docs/SPEC.md row 3.43: "audit findings `QLT-001` … `QLT-010`; blocks `CQLT-1` … `CQLT-11`"
  QLT-001 (CQLT-1)  dashboard-access re-grant was a silent no-op
  QLT-002 (CQLT-2)  grant/list/revoke enforce their declared audience
  QLT-003 (CQLT-10) published commands and paths match the code
  QLT-004 (CQLT-6)  a schema-drift gate exists
  QLT-005 (CQLT-7)  toolchain declarations — suspended, still open
  QLT-006 (CQLT-4)  repository providers are typed
  QLT-007 (CQLT-5)  barmode matches the server
  QLT-008 (CQLT-3)  accessible-dashboard rule has one implementation
  QLT-009 (CQLT-9)  ButtonVariant/ComponentSize are vocabulary — integration half open
  QLT-010 (CQLT-8)  twelve declarations that state nothing are gone
docs/SPEC.md row 3.42: "audit finding `QLT-009`; `VAL-08-006` applied"
```

`QLT-011` and `QLT-012` have no prior occurrence. The compound form is `QLT-0NN` (the template's
front-matter `phase` value `"08"` pairs with the phase's own `QLT-` prefix, not a numeric
prefix). No other phase uses `QLT-`; 05 and 09 cite the current strings as cross-references. The
`VAL-08-` spacing: `VAL-08-006` and `VAL-08-007` are in the tree; `VAL-08-001`–`005` are cited
nowhere and are treated as taken; this pass mints `008`–`011`. **Ruling:** the declared prefix
is the correct one, but the numbers are not reusable while the remediation record is load-bearing.
No `QLT-00x` marker appears in `src/`, `tests/` or configuration; the only non-audit occurrences
are the two `docs/SPEC.md` rows and the design-reference copy, and both are provenance, not drift.
The family precedent supports the same ruling: phase 05 continued a spent prefix at `DP-201`
and phase 11 at `PERF-201` after their low ranges were remediated. This pass does not renumber;
the next phase-08 run must continue at `QLT-013`, and every `QLT-00x` reference below `011` must
be read with its subject attached.
The collision itself is `VAL-08-008`; the report's omission of it is the defect.

### Appendix B — Template contract

The resolving template is `.codex/templates/audit-findings.md` (phase 99's declared
`.ai/audit/templates/audit-findings.md` is absent; family-wide, `VAL-07-007`). Front matter:
`phase` (`"08"`, correct), `phase_name`, `id_prefix` (`QLT`, declared), `mode`
(`problems-only`), `report_status` (`draft`, correct for a raw report), `severity_taxonomy`
(resolves to the phase file's `## Severity Taxonomy`) and `code_ref` (`d7ff8516` = HEAD) —
7/7 present and honest. Per finding: Anchor, Disambiguator, Checked, Why this band, Problem,
Repro, Impact, Root cause, Fix, Verify and Related — 11/11 present for 12/12. All twelve
primary anchors resolve and all twelve disambiguators occur inside the primary anchor. No
`:<digits>` locator occurs in a locator field (line numbers appear only in evidence/appendices).
The template carries no `Zone` field, so phase 99's zone-verbatim rule cannot be adjudicated
(family-wide; not re-minted). The reserved empty-state string is not used because the report has
findings. The report's `phase: "08"` is the phase that wrote it. Mandated sections: the template
requires Summary, Scope, Findings, Fix Order and Appendices (all present); the phase's Report
Output additionally names distribution, cross-finding analysis and roadmap (absent —
`VAL-08-010`). Scope declares no documentation surface although two findings anchor into it
(`VAL-08-011`).

### Appendix C — Evidence re-derived

```text
$ .venv\Scripts\ruff.exe --version
ruff 0.15.17
$ .venv\Scripts\ruff.exe check --select I001 src/ tests/ --statistics
283  I001  [*] unsorted-imports
Found 283 errors.
[*] 283 fixable with the `--fix` option.
$ .venv\Scripts\ruff.exe check src/ tests/ alembic/env.py alembic/versions/
All checks passed!
$ .venv\Scripts\ruff.exe format --check src/ tests/ alembic/env.py alembic/versions/
281 files would be reformatted, 55 files already formatted          (exit 1)
$ .venv\Scripts\ruff.exe check --select E501 src/ --statistics
748  E501  line-too-long
Found 748 errors.
```
*(reproduces `QLT-002`, `QLT-003` and their `Why this band` counts exactly)*

```text
$ .venv\Scripts\mypy.exe --version
mypy 2.1.0 (compiled: yes)
$ .venv\Scripts\mypy.exe src/ alembic/env.py
Success: no issues found in 151 source files
$ .venv\Scripts\mypy.exe --config-file .ai/tmp/mypy-probe2.ini src/
src\mkobi\db\models\processing_configs.py:46: error: Unused "type: ignore" comment  [unused-ignore]
src\mkobi\db\models\filters.py:68: error: Unused "type: ignore" comment  [unused-ignore]
src\mkobi\db\models\filters.py:79: error: Returning Any from function declared to return "str"  [no-any-return]
src\mkobi\db\models\user.py:117: error: Returning Any from function declared to return "str"  [no-any-return]
src\mkobi\db\models\layout.py:73: error: Returning Any from function declared to return "str"  [no-any-return]
src\mkobi\db\models\dashboard.py:167: error: Returning Any from function declared to return "str"  [no-any-return]
Found 6 errors in 5 files (checked 150 source files)
```
*(reproduces `QLT-004` and `QLT-010`: 14 modules exempt, 6 diagnostics, 0 in `mkobi.interfaces`)*

```text
$ $env:PYTHONIOENCODING='utf-8'; .venv\Scripts\python.exe .ai\tmp\probe_names.py
blank create: REFUSED ['Value error, Name can only contain letters, numbers, spaces, and hyphens']
blank create 1-char: REFUSED ['Value error, Name must be at least 3 characters']
update: ACCEPTED name='Рынок Москвы' len=12
update 1-char: ACCEPTED name='a' len=1
update 200-char: ACCEPTED name='aaaa…aaaa' len=200
package apply: ACCEPTED name='Рынок Москвы' len=12
```
*(reproduces `QLT-001`'s Appendix D fence; the first run without `PYTHONIOENCODING` failed on
the Cyrillic print, so the input's documented environment is required)*

```text
$ Select-String -Path .ai\tools\config_check.py -Pattern 'routes|SPA|SPA_TOP_LEVEL'
config_check.py:67:  * ``offline.ui-limits`` - the upload feature in ``frontend/src`` must not ...
config_check.py:956/975/980: "offline.ui-limits"
(no SPA/route-segment guard)
$ Get-ChildItem frontend\src -Recurse ... | Select-String 'SPA_TOP_LEVEL|routes\.tsx'
frontend\src\shared\__tests__\layering.test.ts:44: // the lazy-loading idiom `app/routes.tsx` already uses.
$ Get-ChildItem tests -Recurse -Filter *.py | Select-String 'parity'
(no enum/route cross-tier parity module; the only cross-tier comparison is
 frontend/src/shared/types/__tests__/enums.test.ts, which reads backend enums)
```
*(reproduces `QLT-006`'s absence claim)*

```text
src\mkobi\app.py:552-558  comment names routes.tsx; SPA_TOP_LEVEL_SEGMENTS literal
src\mkobi\app.py:599      first_segment in SPA_TOP_LEVEL_SEGMENTS
frontend\src\app\routes.tsx:63,71,81,91,101,113  /login /register /dashboards /dashboard /admin /profile
```

```text
src\mkobi\workers\data_worker.py:663   async def _process_csv_file_async
src\mkobi\workers\data_worker.py:732   async def _run_with_transaction
src\mkobi\workers\data_worker.py:1000  }   (nested return; 269 lines)
src\mkobi\workers\data_worker.py:1019,1039,1124,1168  Deletion site 1..4 of 4
src\mkobi\workers\data_worker.py:1385  metric_agg = (processing_config_dict or {}).get("metric_agg") or "sum"
src\mkobi\workers\data_worker.py:1387  AggregationFunctionEnum(str(metric_agg).strip().lower())
src\mkobi\services\aggregation_service.py:22   _resolve_metric_agg
src\mkobi\services\aggregation_service.py:103  metric_agg: ... = "sum"
src\mkobi\services\aggregation_service.py:121  agg_enum = _resolve_metric_agg(metric_agg)
```
*(reproduces `QLT-008` and `QLT-009`; the nested body is 269 lines, not ~285)*

```text
pyproject.toml:123  "I", # import-sorted checks
pyproject.toml:127  # We ignore line length because Black enforces it
pyproject.toml:129  "E501",
pyproject.toml:131  # optionally ignore import-sort warning which is handled by isort:
pyproject.toml:132  "I001",
pyproject.toml:146  [tool.ruff.format]
pyproject.toml:176  module = ["mkobi.db.models.*"]   -> ignore_errors = true (177)
pyproject.toml:180  module = ["mkobi.interfaces.*"]  -> ignore_errors = true (181)
Makefile.ps1:357    format  Ruff auto-fix (incl. import sorting)
Makefile.ps1:1983-1985  Invoke-Format -> ruff check --fix
Makefile.ps1:2046-2065  Invoke-Check: lint, typecheck, fe-lint, fe-test, migration-check
```
*(reproduces `QLT-002`, `QLT-003`, `QLT-004`, `QLT-007`, `QLT-010`)*

```text
src\mkobi\utils\validators.py:53  def validate_role(...) -> bool
src\mkobi\services\user_service.py:29  def _validate_role(role: UserRole) -> None
src\mkobi\services\auth_service.py:68  def _validate_role(self, role: str) -> None
src\mkobi\services\auth_service.py:154 self._validate_role(role)
src\mkobi\utils\validators.py:101 def validate_string(value: str, ...)
(no src/ reference to validate_string / validate_uuid / raise_if_invalid outside the module)
tests\test_validators.py: imports all four helpers
```
*(reproduces `QLT-005` and `QLT-011`)*

```text
src\mkobi\models\dashboard.py:144-149  create: len 3..100 + ^[a-zA-Z0-9\s-]+$
src\mkobi\models\dashboard.py:222      update: name: str | None = None
src\mkobi\models\dashboard_package.py:74  name: Field(min_length=3, max_length=100)
frontend\src\shared\types\formSchemas.ts:130-142   create: len+regex
frontend\src\shared\types\formSchemas.ts:148       update: min(1), max(100), no regex
frontend\src\features\admin\model\dashboardCreation.ts:52-58  generic: len+regex
frontend\src\features\admin\model\dashboardCreation.ts:70-73  package: len only
frontend\src\features\admin\__tests__\dashboardCreation.test.ts:90-123  asserts Unicode rejected in generic, accepted in package
src\mkobi\db\models\dashboard.py:47-48  String(255)
src\mkobi\services\dashboard_service.py:327  model_dump(exclude_unset=True)
src\mkobi\db\repositories\dashboard_repo.py:250  setattr(dashboard_obj, key, value)
src\mkobi\services\dashboard_package_service.py:277  name=request.name or definition.manifest.title
```
*(reproduces `QLT-001`; the report undercounts: five distinct rules / six anchors)*

```text
src\mkobi\models\types.py:90-104   TypedDict AggregationConfig/TransformationConfig/ProcessingConfigData
src\mkobi\models\types.py:12-14    AggregationConfig as TransformationAggregationConfig
src\mkobi\models\transformation_configs.py:31-36  Pydantic AggregationConfig.function: AggregationFunctionEnum
src\mkobi\models\enums.py:257-269  SUM, MEAN, COUNT, MIN, MAX, MEDIAN, STD, VAR, FIRST, LAST
src\mkobi\models\processing_logs.py:101  "status": "success"   (ProcessingStatus has no SUCCESS)
src\mkobi\models\dashboard.py:103        {"type": "avg", "field": "sales"}  (member is MEAN)
```
*(reproduces `QLT-012`; `ButtonVariant.SUCCESS` at enums.py:220 is a UI variant, not a status)*

### Appendix D — Coverage ledger and residual footer

| Validation block | Reached | Items re-derived |
|---|---|---|
| 1. Claim re-derived from the executing path | yes | 12/12 findings; 12/12 primary anchors and 24 secondary anchors resolved; 12/12 disambiguators located; 3 probes re-run; 9 scan claims re-run; 1 cause tested separately (`QLT-009`) |
| 2. Vacuous-control angle and bindings | yes | 6 controls: lint gate (283 + 748 suppressed items), formatter gate (absent), typecheck gate (14 exempt modules / 6 suppressed diagnostics), `warn_unused_ignores` (0 items in `mkobi.db.models`), enum parity suite (0 route items), `test_validators.py`/`dashboardCreation.test.ts` (dead helpers / asymmetry pinned). Phase 08 binds neither shared angle by name; 0 drifted bindings |
| 3. Grade against the phase rubric | yes | 12 bands compared; 1 re-graded (`QLT-006` MEDIUM→HIGH); 0 re-typed; 11 retained |
| 4. Which side moves | yes | 11 code/config-load-bearing; 1 documentation side corrected (`QLT-011`); `QLT-004`/`QLT-007` carry doc updates; 0 dead-code labels without a corpus check (`QLT-011` checked) |
| 5. Recommendation executable | yes | 8 executable as filed; 3 require correction (`QLT-001`, `QLT-005`, `QLT-004` order — `VAL-08-009`); 1 undecided by design (`QLT-011`); 0 vague |
| 6. Cross-phase conflict, ownership, merge, seam | yes | 16 raw + 7 validated sibling reports searched; 05, 07, 09, 13 read; 0 new merges; 0 new contradictions; 1 unresolved ownership (`EXT-015` / `VAL-07-006`, recorded not re-minted); 1 namespace conflict (`VAL-08-008`); 1 scope-list gap (`VAL-08-011`); 0 primary anchors outside scope |
| 7. Finding-ID namespace | yes | `QLT-` declared; 12 minted; 10 prior collisions reproduced from `docs/SPEC.md`; `QLT-011`/`012` free; `VAL-08-006`/`007` taken, `001`–`005` unreproducible; ruling in Appendix A |
| 8. Shared template contract | yes | 7/7 front-matter fields; 11/11 per-finding fields × 12; no `Zone` field in the resolving template; 3 sections absent (`VAL-08-010`); 0 wrong `phase:`; 0 fabricated locators |
| 9. Input rests on its own blocks | yes | 12/12 map to declared blocks 1–9; 12/12 also rest on an independent scan, probe or executing-path read; 0 findings from an undeclared angle |
| 10. Report as artefact | yes | tally 12 = 11 confirmed + 1 re-graded; IDs preserved; `QLT` and `VAL` tables separate; no mandatory field missing; no unsettled claim recorded as confirmed |
| 11. Shared angles defined once | yes | vacuous-control angle defined here and applied; cross-resource side-effect angle not bound by phase 08; 0 drifted bindings; 0 citations of an undefined angle |

Not settled in this environment, and never recorded as confirmed beyond the static proof stated
above: whether any stored dashboard row already holds a name the create path would refuse
(`QLT-001`'s "nothing wrong is in storage yet" is a limit, not a verified fact); the `mypy`
untyped-def probe (`mypy-probe.ini`) was not re-run; the project gates `test`, `test-fast`,
`fe-lint`, `fe-test`, `fe-build`, `migration-check` and `config-check --contracts` were not run;
and the earlier phase-08 report is absent, so the collision is derived from the SPEC remediation
rows. Sample re-derivation rates: anchors 12/12 primary and 24/24 secondary; disambiguators
12/12; probe outputs 3/3 (ruff, mypy, name probe); every host-executable evidence fence was
re-run.

