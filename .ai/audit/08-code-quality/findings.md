---
phase: "08"
phase_name: "code-quality"
id_prefix: "QLT"
mode: "problems-only"
report_status: "draft"
severity_taxonomy: ".kilo/commands/audit/phases/08-audit-code-quality.md#severity-taxonomy"
code_ref: "d7ff8516"
---

# Audit Findings — Code Quality

## Summary

The code is well annotated and the gates that do run are green, but several of the project's
declared conventions are enforced nowhere, and one user-visible rule already has four different
implementations in the two tiers. Twelve findings are recorded: one high, seven medium and four
low. The broadest consequence is that a contributor or client cannot tell which of several
"authoritative" declarations a change must satisfy, and a dashboard name can be stored in shapes
that the product's own create path would refuse.

## Scope

**Examined:** the backend package `src/mkobi` (151 type-checked modules, 12 SQLAlchemy model
modules, 16 repositories, 18 services, 23 routers), `src/mkobi/models/enums.py` as the fixed-value
surface, `src/mkobi/models/*.py` write boundaries, `src/mkobi/utils/validators.py`,
`src/mkobi/app.py` health and SPA mount, `src/mkobi/workers/data_worker.py`, `alembic/env.py`,
`pyproject.toml` tool configuration, the `Makefile.ps1` quality-gate functions, `.github/workflows/ci.yml`
and `dependency-maintenance.yml`, and the frontend contract surface (`package.json`,
`eslint.config.js`, `src/shared/types/enums.ts`, `src/shared/types/formSchemas.ts`,
`src/app/routes.tsx`).

**Tools:** `rg`, `ruff 0.15.17`, `mypy 2.1.0`, `pytest` (host smoke subset), `eslint` (via
`npm run lint`), `uv`, `docker version`.

**Not verified:** every Docker-backed gate (`.\Makefile.ps1 check`, `test`, `test-all`,
`migration-check`, `config-check --contracts`) was left unrun, so no statement here rests on a
database or container observation; `ruff`/`mypy` were therefore executed directly against the host
environment instead of inside the pinned `tools` service. No browser or HTTP surface was exercised.
The drift check's behaviour when a migration is genuinely missing cannot be settled without the
test database and is recorded as a limit in Appendix G, not as a finding.

## Findings

| ID | Severity | Anchor | Title |
|---|---|---|---|
| QLT-001 | HIGH | `src/mkobi/models/dashboard.py::DashboardCreate.validate_name` | The dashboard-name rule has four homes; update and package-apply accept names create refuses |
| QLT-002 | MEDIUM | `pyproject.toml::"I001"` | Import ordering is selected, configured, then globally ignored; `format` claims the opposite |
| QLT-003 | MEDIUM | `pyproject.toml::"E501"` | The declared formatting contract is enforced by no gate, and its two stated reasons are false |
| QLT-004 | MEDIUM | `pyproject.toml::"mkobi.interfaces.*"` | Two whole packages are exempt from type checking, with no recorded reason; docs say `src/` is checked |
| QLT-005 | MEDIUM | `src/mkobi/utils/validators.py::validate_role` | Role validation has three implementations and the shared one is unused |
| QLT-006 | MEDIUM | `src/mkobi/app.py::_setup_static_files` | SPA route segments are duplicated across tiers with no equality check |
| QLT-007 | MEDIUM | `Makefile.ps1::Invoke-Check` | The aggregate gate omits `fe-build`, the only TypeScript type check |
| QLT-008 | MEDIUM | `src/mkobi/workers/data_worker.py::_process_csv_file_async._run_with_transaction` | One ~550-line unit owns load, cast, validate, transform, aggregate, store, log and cleanup |
| QLT-009 | LOW | `src/mkobi/workers/data_worker.py::_store_aggregates` | Aggregation-name resolution is duplicated with a different failure contract |
| QLT-010 | LOW | `src/mkobi/db/models/filters.py::Filter.dashboards` | Stale `# type: ignore` comments are masked by the package-wide mypy override |
| QLT-011 | LOW | `src/mkobi/utils/validators.py::validate_string` | Three exported validators have no production caller; the module claims centralised use |
| QLT-012 | LOW | `src/mkobi/models/processing_logs.py::ProcessingLogRead` | Published OpenAPI examples carry values outside their own vocabularies |

#### QLT-001 — [HIGH] The dashboard-name rule has four homes; update and package-apply accept names create refuses

**Anchor:** `src/mkobi/models/dashboard.py::DashboardCreate.validate_name`
**Anchor:** `src/mkobi/models/dashboard.py::DashboardUpdate`
**Anchor:** `src/mkobi/models/dashboard_package.py::DashboardPackageApplyRequest`
**Anchor:** `frontend/src/shared/types/formSchemas.ts::updateDashboardSchema`
**Anchor:** `frontend/src/features/admin/model/dashboardCreation.ts::packageDashboardDraftSchema`
**Anchor:** `src/mkobi/db/models/dashboard.py::Dashboard.name`
**Disambiguator:** `"Name can only contain letters, numbers, spaces, and hyphens"`
**Checked:** ran
**Why this band:** HIGH — the same rule has four executable homes and they already disagree on the
value an operator types into the one visible "dashboard name" field, and any future change to the
rule must be made in five places with no single discoverable one. Not CRITICAL because nothing wrong
is in storage yet: the strictest path refuses rather than stores, and the loosest path is bounded by
the client schema's 100 characters.
**Problem:** "Dashboard name" is one column (`String(255)`) behind four different contracts. Blank
create refuses anything outside `^[a-zA-Z0-9\s-]+$` and outside 3–100 characters. Package apply
accepts any Unicode between 3 and 100. `DashboardUpdate` accepts any string at all, unbounded, and
`DashboardService.update_dashboard` passes `model_dump(exclude_unset=True)` straight to the
repository. The client mirrors the split: blank mode enforces the ASCII rule, package mode enforces
length only, and the edit form accepts a one-character name. A name the product refuses to create
can therefore be created through the package path and stored through the edit path.
**Repro:** ran the four models on the host (Appendix D). Blank create with `Рынок Москвы` →
`Name can only contain letters, numbers, spaces, and hyphens`; blank create with `a` → `Name must be
at least 3 characters`; `DashboardUpdate(name="Рынок Москвы")` → accepted; `DashboardUpdate(name="a")`
→ accepted; `DashboardUpdate(name="a"*200)` → accepted, so a 200-character name is storable through a
bound the create contract caps at 100; `DashboardPackageApplyRequest(name="Рынок Москвы")` → accepted.
**Impact:** admins. The same dialog refuses a Cyrillic dashboard name in blank mode and accepts it in
package mode, and an existing dashboard can be renamed to a shape the product will never let anyone
create again. The shipped frontend test `dashboardCreation.test.ts` asserts both halves of the
asymmetry, so it is a remediation blocker rather than a gate.
**Root cause:** the rule was written at the first boundary that needed it (`DashboardCreate`) and
re-expressed per surface instead of once at a shared declaration; no consistency guard compares the
four.
**Fix:** move the name rule into one declaration (for example a Pydantic annotated type in
`mkobi.models.dashboard` that both `DashboardCreate` and `DashboardUpdate` use, and have
`DashboardPackageApplyRequest` reference it), then project that one declaration into
`createDashboardSchema`/`updateDashboardSchema`/`packageDashboardDraftSchema` through the existing
constraint-projection lane.
**Verify:** new test needed: test_dashboard_name_rule_is_identical_on_create_update_and_package_apply
**Related:** QLT-006, QLT-012; EXT-015 (same models, different defect — the `extra` policy)

**Evidence — `git grep -n "class DashboardUpdate" src/mkobi/models/dashboard.py`** *(supports: "update declares no name rule")*:
```text
src/mkobi/models/dashboard.py:class DashboardUpdate(BaseModel):
    name: str | None = None
    description: str | None = Field(None, max_length=DASHBOARD_DESCRIPTION_MAX_LENGTH)
```
**Evidence — `git grep -n "min_length=3, max_length=100" src/mkobi/models/dashboard_package.py`** *(supports: "package apply has a different rule")*:
```text
src/mkobi/models/dashboard_package.py:74:    name: str | None = Field(default=None, min_length=3, max_length=100)
```

#### QLT-002 — [MEDIUM] Import ordering is selected, configured, then globally ignored; `format` claims the opposite

**Anchor:** `pyproject.toml::"I001"`
**Anchor:** `Makefile.ps1::Show-Help`
**Anchor:** `Makefile.ps1::Invoke-Format`
**Disambiguator:** `I001`
**Checked:** ran
**Why this band:** MEDIUM — a convention rule is broken across the whole codebase (283 import
blocks) while every gate reports green, so the cost is consistency and review noise, not runtime
behaviour. Not HIGH because no code path branches on it and the only consequence of a wrong sort is
a later reformatting diff.
**Problem:** `[tool.ruff.lint]` selects the `I` family and configures its isort behaviour
(`known-first-party`, `combine-as-imports`), then `ignore` disables `I001`, which is the only
diagnostic that family emits. The recorded reason in the same block is "handled by isort", but
`isort` is not a dependency of the project (`uv.lock` carries ruff only) and no target invokes it.
`Invoke-Format` runs `ruff check --fix`, which cannot sort an ignored rule, while the help text a
contributor reads advertises `format — Ruff auto-fix (incl. import sorting)`.
**Repro:** `uv run ruff check --select I001 src/ tests/` reports `Found 283 errors` (Appendix A) while
`uv run ruff check src/ tests/ alembic/env.py alembic/versions/` — the exact `lint` gate command —
prints `All checks passed!`. `.\Makefile.ps1 format` therefore changes no import order.
**Impact:** the on-call developer and every reviewer: 283 files cannot be brought to the declared
order without a mass diff, and the documented command to do it does not do it.
**Root cause:** a rule was disabled to avoid a conflict with a tool that was never added, and the
disable comment was left as the only record of that decision.
**Fix:** remove `"I001"` from `[tool.ruff.lint] ignore`, run `ruff check --fix` once (or accept the
diff as a formatting commit), and correct the `format` line in `Makefile.ps1::Show-Help`.
**Verify:** new test needed: test_lint_gate_reports_no_import_sort_findings
**Related:** QLT-003

**Evidence — `uv run ruff check --select I001 src/ tests/`** *(supports: "declared order is violated at scale")*:
```text
I001 [*] Import block is un-sorted or un-formatted
  --> src\mkobi\api\deps.py:13:1
   |
13 | / from __future__ import annotations
   | | ...
help: Organize imports

Found 283 errors.
[*] 283 fixable with the `--fix` option.
```

#### QLT-003 — [MEDIUM] The declared formatting contract is enforced by no gate, and its two stated reasons are false

**Anchor:** `pyproject.toml::"E501"`
**Anchor:** `pyproject.toml::"[tool.ruff.format]"`
**Anchor:** `pyproject.toml::"[tool.black]"`
**Anchor:** `pyproject.toml::"[tool.isort]"`
**Anchor:** `Makefile.ps1::Invoke-Format`
**Disambiguator:** `E501`
**Checked:** ran
**Why this band:** MEDIUM — three tool configurations declare a formatting contract that no gate
reads, and `E501` is suppressed on a stated reason that does not hold; the consequence is drift and
review noise, bounded to style. Not HIGH because nothing is stored, served or decided differently.
**Problem:** `[tool.ruff.format]` sets `quote-style`, `indent-style` and `preview = true`;
`line-length` is 88. Nothing in `Makefile.ps1` or either workflow runs `ruff format` or
`ruff format --check`; `Invoke-Format` is `ruff check --fix`. `[tool.black]` and `[tool.isort]`
configure two tools that are not installable in this environment (`black` and `isort` are absent from
`uv.lock`), and the `E501` ignore is annotated "We ignore line length because Black enforces it" even
though Black is never installed or run.
**Repro:** `uv run ruff format --check src/ tests/ alembic/env.py alembic/versions/` →
`281 files would be reformatted, 55 files already formatted`, exit 1 (Appendix B).
`uv run ruff check --select E501 src/` → `Found 748 errors` although the configured line length is
88. `uv run ruff check src/ tests/ alembic/env.py alembic/versions/` → `All checks passed!`.
**Impact:** the on-call developer: the first person to run `ruff format` produces a 281-file diff,
and until then every edit is formatted by hand under a rule the project claims to hold.
**Root cause:** the formatter was configured and then the enforcement step was never wired into a
target; the `E501` suppression assumed a tool that was never adopted.
**Fix:** add `ruff format --check` to `Invoke-Check` (or a dedicated `format-check` gate named from
`Invoke-Check`), remove the `E501` ignore and the `[tool.black]`/`[tool.isort]` blocks that reference
uninstalled tools, and make `Invoke-Format` run `ruff check --fix` followed by `ruff format`.
**Verify:** new test needed: test_aggregate_gate_runs_the_formatter_in_check_mode
**Related:** QLT-002

**Evidence — `uv run ruff format --check ...` and `uv run ruff check --select E501 src/`** *(supports: "the formatter has never been applied")*:
```text
281 files would be reformatted, 55 files already formatted

E501 Line too long (93 > 88)
  --> src\mkobi\api\deps.py:38:89
Found 748 errors.
```

#### QLT-004 — [MEDIUM] Two whole packages are exempt from type checking, with no recorded reason; docs say `src/` is checked

**Anchor:** `pyproject.toml::"mkobi.interfaces.*"`
**Anchor:** `pyproject.toml::"mkobi.db.models.*"`
**Anchor:** `docs/99-reference/run-guide.md::"type-checks"`
**Disambiguator:** `ignore_errors`
**Checked:** ran
**Why this band:** MEDIUM — an undocumented sanctioned-suppression population that disables checking
for 14 modules; the population is small enough to retire and the decision is recorded nowhere, so the
next change inside those modules is made against no type gate. Not HIGH because the lifted probe
exposes only six diagnostics and none is a live defect.
**Problem:** `[[tool.mypy.overrides]]` sets `ignore_errors = true` for `mkobi.db.models.*` and for
`mkobi.interfaces.*`, so 12 model modules plus 2 interface modules receive no type checking at all —
including `warn_unused_ignores`, which is why stale suppressions survive there (QLT-010). Neither
override carries a comment stating why. The run-guide tells contributors "it type-checks `src/` and
`alembic/env.py` only" and describes the overrides only as keying "real modules under `src/`", so the
published description of the gate is broader than what the gate decides.
**Repro:** a probe config reproducing `[tool.mypy]` without the two overrides reports 6 errors, all in
`mkobi.db.models` and none in `mkobi.interfaces` (Appendix C). The shipped `typecheck` gate reports
`Success: no issues found in 151 source files` for the same tree.
**Impact:** the on-call developer: a regression inside the ORM models or the service/repository
protocols is invisible to `.\Makefile.ps1 typecheck`, and the interface package's exemption buys
nothing measurable.
**Root cause:** an override added to silence SQLAlchemy mapping noise was generalised to a package and
never revisited; the project records type-check scope in prose but not the per-module overrides.
**Fix:** delete the `mkobi.interfaces.*` override (it suppresses nothing), and for
`mkobi.db.models.*` fix the four `no-any-return` sites (`Filter.__str__`, `User.__str__`,
`Layout.__str__`, `Dashboard.__str__`) with a `cast(str, ...)` or a targeted `# type: ignore[no-any-return]`
so the package-level override can be removed; state the outcome in `run-guide.md`.
**Verify:** new test needed: test_typecheck_gate_covers_every_module_under_src
**Related:** QLT-010

**Evidence — `uv run mypy --config-file .ai/tmp/mypy-probe2.ini src/`** *(supports: "six diagnostics are being suppressed")*:
```text
src\mkobi\db\models\processing_configs.py:46: error: Unused "type: ignore" comment  [unused-ignore]
src\mkobi\db\models\filters.py:68: error: Unused "type: ignore" comment  [unused-ignore]
src\mkobi\db\models\filters.py:79: error: Returning Any from function declared to return "str"  [no-any-return]
src\mkobi\db\models\user.py:117: error: Returning Any from function declared to return "str"  [no-any-return]
src\mkobi\db\models\layout.py:73: error: Returning Any from function declared to return "str"  [no-any-return]
src\mkobi\db\models\dashboard.py:167: error: Returning Any from function declared to return "str"  [no-any-return]
Found 6 errors in 5 files (checked 150 source files)
```

#### QLT-005 — [MEDIUM] Role validation has three implementations and the shared one is unused

**Anchor:** `src/mkobi/utils/validators.py::validate_role`
**Anchor:** `src/mkobi/services/auth_service.py::AuthService._validate_role`
**Anchor:** `src/mkobi/services/user_service.py::_validate_role`
**Disambiguator:** `"Check if role is valid"`
**Checked:** static
**Why this band:** MEDIUM — a duplicated rule with three homes that already disagree on the message
they raise and the shape they log, while membership still agrees. Not HIGH because no value accepted
by one and refused by another exists yet; not LOW because the three are the same rule and the shared
copy is dead, which is the state that guarantees the next divergence.
**Problem:** `AuthService._validate_role` and `UserService._validate_role` both resolve a role against
`UserRole` and raise `ValueError` with an "Allowed values:" sentence; they differ in ordering
(`UserService` sorts the allowed values, `AuthService` does not) and in logging (`extra={...}` versus a
formatted message). `utils.validators.validate_role` is a third copy with a different contract — it
returns `bool` and never raises — and has no production caller, only `tests/test_validators.py`.
**Repro:** static. `rg -n "def _validate_role" src/mkobi` returns the two service copies;
`rg -n "validate_role" src/mkobi` shows the validators copy is referenced only by its own module and
the tests (Appendix D, first fence).
**Impact:** the on-call developer: a change to the role vocabulary or its error text is a three-site
edit, and the "centralised" helper is the one site nobody calls.
**Root cause:** the helper was written before the services and never adopted; the services each wrote
their own because the helper's return-`bool` shape did not fit a path that must raise.
**Fix:** keep one raising implementation (in `AuthService`, next to the other identity rules) and have
`UserService` call it; delete `utils.validators.validate_role`, whose bool contract no caller uses.
**Verify:** new test needed: test_invalid_role_is_refused_identically_on_every_service_path
**Related:** QLT-011

**Evidence — `rg -n "validate_role" src/mkobi`** *(supports: "the shared copy has no production caller")*:
```text
src\mkobi\utils\validators.py:53:def validate_role(role: str | UserRole) -> bool:
src\mkobi\services\user_service.py:29:def _validate_role(role: UserRole) -> None:
src\mkobi\services\auth_service.py:68:    def _validate_role(self, role: str) -> None:
src\mkobi\services\auth_service.py:154:        self._validate_role(role)
```
**Evidence — `rg -n "Allowed values" src/mkobi`** *(supports: "the three copies differ in the sentence they raise")*:
```text
src\mkobi\services\auth_service.py:86:                f"Allowed values: {', '.join([e.value for e in UserRole])}"
src\mkobi\services\user_service.py:49:            f"Allowed values: {', '.join(sorted([e.value for e in UserRole]))}"
```

#### QLT-006 — [MEDIUM] SPA route segments are duplicated across tiers with no equality check

**Anchor:** `src/mkobi/app.py::_setup_static_files`
**Anchor:** `frontend/src/app/routes.tsx::AppRoutes`
**Disambiguator:** `SPA_TOP_LEVEL_SEGMENTS`
**Checked:** static
**Why this band:** MEDIUM — one value written once in the serving tier and once in the client tier
with nothing keeping them equal; a new client route segment silently answers 404 on a hard refresh.
Not HIGH because the two sets agree today and the failure is a deep-link, not lost data.
**Problem:** the SPA fallback admits only the first path segments listed in the literal
`SPA_TOP_LEVEL_SEGMENTS` inside `_setup_static_files`, with a comment naming
`frontend/src/app/routes.tsx` as the owner of that list. Nothing compares the two: the frontend parity
suite compares enum vocabularies only, and `config_check.py` has no guard naming `routes.tsx`. Adding a
route to `AppRoutes` (a change made entirely inside `frontend/`) makes that route, and every deep link
to it, answer the RFC 9457 404 instead of the shell.
**Repro:** static. `rg -n "SPA_TOP_LEVEL_SEGMENTS" src/mkobi` returns the literal and its only use;
`rg -n "routes.tsx|SPA_TOP_LEVEL" .ai/tools/config_check.py frontend/src/shared/types/__tests__`
returns no comparison (Appendix E, first fence).
**Impact:** end users following a bookmarked or shared link to a newly added page, and the admin
audience who cannot tell a routing defect from a missing page.
**Root cause:** the serving tier cannot import the client router, so the list was copied by hand and
the project's cross-tier consistency machinery was extended to enums and request bounds but not to
route segments.
**Fix:** make `.ai/tools/config_check.py` parse the top-level segments out of
`frontend/src/app/routes.tsx` and compare them with `SPA_TOP_LEVEL_SEGMENTS`, alongside the existing
`ui-limits` guard; keep the literal until the guard exists.
**Verify:** new test needed: test_spa_fallback_segments_match_the_client_router
**Related:** QLT-001

**Evidence — `rg -n "SPA_TOP_LEVEL|routes.tsx" .ai/tools/config_check.py`** *(supports: "no guard compares the two tiers")*:
```text
(no matches)
```

#### QLT-007 — [MEDIUM] The aggregate gate omits `fe-build`, the only TypeScript type check

**Anchor:** `Makefile.ps1::Invoke-Check`
**Anchor:** `frontend/package.json::"build"`
**Disambiguator:** `'migration-check'`
**Checked:** static
**Why this band:** MEDIUM — the entry point contributors are pointed at invokes five of the six
declared pre-merge gates; the missing one is `tsc -b`, so a frontend type error first appears in CI.
Not HIGH because the omission is stated in `docs/06-backend/testing.md`, which tells the reader to run
the build separately, and because CI runs `fe-build`, so nothing undeclared reaches production.
**Problem:** `Invoke-Check` accumulates `lint`, `typecheck`, `fe-lint`, `fe-test` and
`migration-check`. `fe-lint` is ESLint with type-aware rules, and `fe-test` is Vitest, which
transforms without checking; the only step that runs the TypeScript compiler is
`npm run build` (`tsc -b && vite build`), which is a CI step and a separate manual command. A
contributor who runs the aggregate gate, sees green and opens a pull request has not type-checked the
frontend at all.
**Repro:** static. `Invoke-Check` names five gates and prints them as the pass line; `ci.yml` runs
`fe-build` as its own step after `fe-test` (Appendix F, second fence).
**Impact:** the on-call developer and the reviewer: a red PR for a one-line type error that a local
gate could have reported, plus the assumption that "check passed" covers the frontend.
**Root cause:** `fe-build` was added to CI as a deployment-readiness gate and never folded into the
contributor aggregate, and the assertion printed by `Invoke-Check` was updated to match the shorter
list instead of the declared one.
**Fix:** add `Invoke-FeBuild` to `Invoke-Check`, include it in the failure accumulator and the pass
line, and update `run-guide.md`'s aggregate description.
**Verify:** new test needed: test_aggregate_gate_runs_every_declared_static_gate
**Related:** none

**Evidence — `Makefile.ps1` `Invoke-Check` body** *(supports: "five gates, no fe-build")*:
```text
    Invoke-Lint
    Invoke-Typecheck
    Invoke-FeLint
    Invoke-FeTest
    Invoke-MigrationCheck -PrepareWorktree:$Stack.Isolated
    ...
    Write-Host "check passed: lint, typecheck, fe-lint, fe-test, migration-check"
```

#### QLT-008 — [MEDIUM] One ~550-line unit owns load, cast, validate, transform, aggregate, store, log and cleanup

**Anchor:** `src/mkobi/workers/data_worker.py::_process_csv_file_async._run_with_transaction`
**Anchor:** `src/mkobi/workers/data_worker.py::_process_csv_file_async`
**Disambiguator:** `"Execute all processing and DB operations within the main transaction"`
**Checked:** static
**Why this band:** MEDIUM — one unit performs at least ten distinct jobs and its docstring doubles as
the register of four file-removal sites, so no single responsibility can be reasoned about or tested
alone. Not HIGH because every job is reachable and today behaves as documented; this is a
maintainability defect, not a live misbehaviour.
**Problem:** `_process_csv_file_async` spans roughly 550 lines and wraps a ~285-line nested
`_run_with_transaction`. Inside one unit it: extracts and defaults CSV settings by hand, loads the
file through `CSVLoader`, applies a decimal-separator rewrite and per-column casts, applies renames,
runs `DataValidator`, adds computed fields, runs `apply_transformations`, runs
`calculate_aggregations`, applies a post-aggregation limit, writes aggregates through
`_store_aggregates`, rebuilds filter values, writes status transitions in two places (production and
test arms), classifies failures, and owns four documented file-removal sites. The docstring's role as
the only register of those four sites is itself a signal: the rule lives in prose because the code has
no single home for it.
**Repro:** static. `rg -n "Deletion site|_run_with_transaction" src/mkobi/workers/data_worker.py`
(Appendix E, second fence) shows four deletion sites inside the one function and two call sites of the
nested transaction body.
**Impact:** the on-call developer: a change to parsing, validation, aggregation or cleanup reopens the
same function, and a regression in any one of them is only observable by running the whole pipeline.
**Root cause:** the worker grew by accretion around a single "run the job" entry point; extraction was
deferred because the transaction, the status log and the scratch-file rule all share one session.
**Fix:** extract the frame-building half (settings extraction, decimal rewrite, casts, renames,
validation, computed fields, transformations) into a pure function that takes the path and the config
and returns a frame plus warnings, leaving `_process_csv_file_async` to own only the transaction,
status transitions and file lifecycle.
**Verify:** new test needed: test_frame_builder_is_testable_without_a_session
**Related:** QLT-009; DP-208, DP-209 (consequences inside the same unit)

**Evidence — `rg -n "Deletion site|_run_with_transaction" src/mkobi/workers/data_worker.py`** *(supports: "one unit, many responsibilities")*:
```text
732:    async def _run_with_transaction(
1018:            result = await _run_with_transaction(db_session)
1019:            # Deletion site 1 of 4 (success, test path). Terminal state reached:
1039:            # Deletion site 2 of 4 (failure/rollback, test path). The run did not
1123:                    result = await _run_with_transaction(session)
1124:            # Deletion site 3 of 4 (success, production path). Reached only after
1168:            # Deletion site 4 of 4 (failure/rollback, production path). The run
```

#### QLT-009 — [LOW] Aggregation-name resolution is duplicated with a different failure contract

**Anchor:** `src/mkobi/workers/data_worker.py::_store_aggregates`
**Anchor:** `src/mkobi/services/aggregation_service.py::_resolve_metric_agg`
**Disambiguator:** `AggregationFunctionEnum`
**Checked:** static
**Why this band:** LOW — the two copies normalise identically and the worker copy is defensive only
(the API already validates the setting), so nothing user-visible differs today. It is recorded
because the copies do not agree on what a bad name *is*: one raises the RFC 9457 validation error the
rest of the surface uses, the other a bare `ValueError`.
**Problem:** `_store_aggregates` resolves the stored aggregation name itself
(`AggregationFunctionEnum(str(metric_agg).strip().lower())`, after an `or "sum"` default), then
passes an enum to `AggregationService.aggregate_for_dashboard`, which calls `_resolve_metric_agg` and
performs the same normalisation again. If the worker's copy were removed, an unrecognised name would
be refused by `_resolve_metric_agg` with `AppException(code=VALIDATION_ERROR)`; with the copy in
place, the same input raises `ValueError` before the service is reached, so the run is classified by
a different path.
**Repro:** static. `rg -n "def _resolve_metric_agg|AggregationFunctionEnum\(str\(metric_agg\)" src/mkobi`
(Appendix E, third fence) shows the two sites; the worker default `"sum"` also duplicates the service's
`metric_agg: ... = "sum"` default.
**Impact:** the on-call developer: a future repair of the stored-config path has to discover that the
worker, not the service, decides the failure shape.
**Root cause:** a defensive normalisation added at the worker boundary after the service already had
one, rather than reusing it.
**Fix:** delete the `isinstance` branch in `_store_aggregates` and pass the raw value to
`aggregate_for_dashboard`, whose `_resolve_metric_agg` already accepts a member or a string; keep the
`or "sum"` default there or move it into the service signature.
**Verify:** new test needed: test_unknown_metric_agg_raises_validation_error_from_the_worker_path
**Related:** QLT-008; DP-209 (error classification in the same worker)

**Evidence — `rg -n "def _resolve_metric_agg|AggregationFunctionEnum\(str\(metric_agg\)" src/mkobi`** *(supports: "two implementations of one normalisation")*:
```text
src/mkobi\workers\data_worker.py:1387:        metric_agg = AggregationFunctionEnum(str(metric_agg).strip().lower())
src/mkobi\services\aggregation_service.py:22:def _resolve_metric_agg(metric_agg: AggregationFunctionEnum | str) -> AggregationFunctionEnum:
```

#### QLT-010 — [LOW] Stale `# type: ignore` comments are masked by the package-wide mypy override

**Anchor:** `src/mkobi/db/models/filters.py::Filter.dashboards`
**Anchor:** `src/mkobi/db/models/processing_configs.py::ProcessingConfig.dashboard`
**Disambiguator:** `name-defined`
**Checked:** ran
**Why this band:** LOW — two suppressions have outlived the construct they silence, and the reason
nobody noticed is QLT-004. No runtime consequence; recorded because the project's own
`warn_unused_ignores = true` is supposed to catch exactly this.
**Problem:** both relationship annotations carry `# type: ignore[name-defined]`, and both files
reference `"Dashboard"` as a string without importing it. When the `mkobi.db.models.*`
`ignore_errors` override is lifted, mypy reports each comment as an unused ignore — so the code they
were added for no longer needs them, and the override prevents `warn_unused_ignores` from saying so.
**Repro:** `uv run mypy --config-file .ai/tmp/mypy-probe2.ini src/` (Appendix C) reports
`Unused "type: ignore" comment [unused-ignore]` at both sites; the shipped gate reports none.
**Impact:** the on-call developer: two false statements about the type checker remain in the model
package, and a reader is told a suppression is required where it is not.
**Root cause:** the module-level override suppresses `unused-ignore` along with every other
diagnostic, so the project's own unused-suppression rule cannot fire there.
**Fix:** delete both `# type: ignore[name-defined]` comments while retiring the override (QLT-004).
**Verify:** new test needed: test_no_unused_type_ignore_in_the_model_package
**Related:** QLT-004

**Evidence — `rg -n "type: ignore\[name-defined\]" src/mkobi`** *(supports: "two stale suppressions")*:
```text
src/mkobi\db\models\processing_configs.py:46:    dashboard: Mapped["Dashboard"] = relationship(  # type: ignore[name-defined]
src/mkobi\db\models\filters.py:68:    dashboards: Mapped[list["Dashboard"]] = relationship(  # type: ignore[name-defined]
```

#### QLT-011 — [LOW] Three exported validators have no production caller; the module claims centralised use

**Anchor:** `src/mkobi/utils/validators.py::validate_string`
**Anchor:** `src/mkobi/utils/validators.py::validate_uuid`
**Anchor:** `src/mkobi/utils/validators.py::raise_if_invalid`
**Disambiguator:** `min_length`
**Checked:** ran
**Why this band:** LOW — reachability and documentation drift with no runtime consequence; nothing
imports them, so nothing can regress through them. Recorded because the module docstring advertises a
role the code does not have, and because the same docstring is the only explanation of why they exist.
**Problem:** `validate_string`, `validate_uuid` and `raise_if_invalid` are defined, exported and
covered by `tests/test_validators.py`, but no module under `src/` references them (a fourth,
`validate_role`, is filed as QLT-005); only
`EMAIL_REGEX`, `password_policy_schema_extra` and `validate_password_or_raise` are consumed. The
module docstring nevertheless says the functions are "Used for centralized validation throughout the
application". `validate_string` also declares `value: str` while its body branches on `None` and on
`not isinstance(value, str)`, so its annotation is narrower than the contract it implements.
**Repro:** `rg -n "validate_string|validate_uuid|raise_if_invalid" src/mkobi` returns only the
definitions and their doctest lines (Appendix D, first fence).
**Impact:** the on-call developer: a helper drawer that looks authoritative but is wired to nothing,
and a docstring that misdirects a later reader looking for where validation actually happens.
**Root cause:** helpers were written against an anticipated API layer and the callers were later built
with Pydantic models instead; the docstring was never revised.
**Fix:** either adopt them at the boundaries that need plain-string checks or delete the three
functions and correct the module docstring to name the two symbols that are actually shared.
**Verify:** new test needed: test_validators_module_exports_only_functions_with_a_caller
**Related:** QLT-005

**Evidence — `rg -n "validate_string|validate_uuid|raise_if_invalid" src/mkobi`** *(supports: "no production caller")*:
```text
src/mkobi\utils\validators.py:78:def validate_uuid(uuid_str: str) -> bool:
src/mkobi\utils\validators.py:88:        >>> validate_uuid("550e8400-e29b-41d4-a716-446655440000")
src/mkobi\utils\validators.py:90:        >>> validate_uuid("not-a-uuid")
src/mkobi\utils\validators.py:101:def validate_string(
src/mkobi\utils\validators.py:119:        >>> validate_string("hello", min_length=1, max_length=10)
src/mkobi\utils\validators.py:121:        >>> validate_string("", required=True)
src/mkobi\utils\validators.py:198:def raise_if_invalid(condition: bool, message: str, exception_type: type = ValueError) -> None:
```

#### QLT-012 — [LOW] Declared value enumerations disagree with the authoritative vocabulary

**Anchor:** `src/mkobi/models/types.py::AggregationConfig`
**Anchor:** `src/mkobi/models/processing_logs.py::ProcessingLogRead`
**Anchor:** `src/mkobi/models/dashboard.py::DashboardConfig`
**Disambiguator:** `"sum", "avg", "count", "min", "max"`
**Checked:** static
**Why this band:** LOW — three declarations state a membership that the enum does not have, and none
is read by a branch, so nothing behaves differently today. `AggregationConfig` in `types.py` is a
second, unreferenced structure for a vocabulary that already has a Pydantic home, which is the
duplicate-implementation condition even though the duplicate is inert.
**Problem:** `mkobi.models.types` declares its own `AggregationConfig(TypedDict)` with
`type: str  # "sum", "avg", "count", "min", "max"` and its own `TransformationConfig(TypedDict)`,
while the same module imports the Pydantic `AggregationConfig` as `TransformationAggregationConfig`
for `ProcessingSettingsModel` — two structures for one vocabulary in one file, their membership
disagreeing (`avg` here, `mean` there; five of the enum's ten members missing here), and the plain
`str` field cannot catch a wrong value. The `ProcessingLogRead` OpenAPI example publishes
`"status": "success"` although `ProcessingStatus` has no such member, and the `DashboardConfig`
example publishes `{"type": "avg", ...}` for an `AggregationFunctionEnum` that spells it `mean`.
**Repro:** static. `rg -n '"success"|"avg"' src/mkobi/models` (Appendix D, second fence) shows the two
examples and the comment; `mkobi.models.enums.AggregationFunctionEnum` lists `MEAN = "mean"` and no
`avg`, and `ProcessingStatus` lists no `success`.
**Impact:** a client author reading the generated OpenAPI examples or the type module is taught two
values the server will never accept — `avg` for an aggregation and `success` for a status.
**Root cause:** the TypedDicts predate the Pydantic models and were left in place, and the examples
were written by hand rather than derived from the vocabulary.
**Fix:** delete the unreferenced `TransformationConfig`/`AggregationConfig`/`ProcessingConfigData`
TypedDicts from `models/types.py`, and derive the two `json_schema_extra` examples from enum members
so the published example cannot name a non-member.
**Verify:** new test needed: test_published_examples_only_use_vocabulary_members
**Related:** QLT-001; EXT-015 (same dashboard models)

**Evidence — `rg -n '"success"|"avg"' src/mkobi/models`** *(supports: "three declarations outside the vocabulary")*:
```text
src/mkobi/models\types.py:93:    type: str  # "sum", "avg", "count", "min", "max"
src/mkobi/models\processing_logs.py:101:                "status": "success",
src/mkobi/models\dashboard.py:103:                    {"type": "avg", "field": "sales"},
src/mkobi/models\enums.py:220:    SUCCESS = "success"
src/mkobi/models\data.py:242:                "success": True,
```

## Fix Order

- **Dependencies:** QLT-002's single reformatting commit must land before QLT-003, or the
  format pass and the import-sort pass produce one unreadable 281-file diff. QLT-004 must land before
  QLT-010: retiring the package override is what makes the two stale ignores visible to the gate that
  is supposed to report them. QLT-001's fix must land with a regenerated client contract in the same
  change, because the shipped `frontend/src/features/admin/__tests__/dashboardCreation.test.ts`
  currently asserts the asymmetry and will fail once the rule is unified.
- **Merge candidates:** QLT-002 + QLT-003 (one root cause: a formatting/import contract declared in
  configuration that no target executes). QLT-004 + QLT-010 (one root cause: the package-wide
  `ignore_errors` override).
- **Conflicting evidence:** none.
- **Cross-phase conflicts:** QLT-001 touches the same dashboard write models as EXT-015, but EXT-015
  is the undeclared-key policy and this is the name rule; it is owned here (block 3 and block 6) and
  must not be re-filed under phase 07. QLT-009's only user-visible consequence (failure
  classification) sits inside the worker paths already covered by DP-208 and DP-209; any decision to
  change the failure code belongs to phase 05.
- **Rollout risk:** QLT-001 — the create contract relaxes, so a name the server refused yesterday is
  accepted today; the six package/blank/update client tests and the API suite that assert the current
  refusal must be updated deliberately, not deleted. QLT-002/QLT-003 — a large mechanical diff that
  must keep `lint`, `typecheck` and `test` green; no behavioural change is permitted in the reformat
  commit. QLT-004 — the model package starts being type-checked, so any latent error there becomes a
  red gate; land the fix in the same change. QLT-007 — `check` becomes slower and now needs the
  frontend toolchain (`fe-install`) where it previously needed only Docker and Node.
  QLT-008/QLT-009 — moving code inside the worker must keep the transaction, the two committed status
  transitions and the four deletion sites' ordering exactly as they are; `tests/test_data_worker.py`
  and `tests/test_file_cleanup.py` are the gates that must stay green.

## Appendices

### Appendix A — Import-ordering probe

```text
$ uv run --no-sync ruff check --select I001 src/ tests/
I001 [*] Import block is un-sorted or un-formatted
  --> src\mkobi\api\deps.py:13:1
   |
13 | / from __future__ import annotations
14 | |
15 | | import logging
16 | | from typing import TYPE_CHECKING, Annotated, Any, cast
17 | |
18 | | from fastapi import Depends, Request
19 | | from mkobi.services.ingestion_batch_service import IngestionBatchService
...
Found 283 errors.
[*] 283 fixable with the `--fix` option.

$ uv run --no-sync ruff check src/ tests/ alembic/env.py alembic/versions/
All checks passed!
```
*(supports: "the declared order is violated 283 times while the shipped gate is green")*

### Appendix B — Formatting probe

```text
$ uv run --no-sync ruff format --check src/ tests/ alembic/env.py alembic/versions/
281 files would be reformatted, 55 files already formatted

$ uv run --no-sync ruff check --select E501 src/
E501 Line too long (93 > 88)
  --> src\mkobi\api\deps.py:38:89
   |
38 |     from mkobi.db.repositories.registration_request_repo import RegistrationRequestRepository
   |                                                                                         ^^^^^
...
Found 748 errors.
```
*(supports: "the configured formatter and the configured line length are enforced by no gate")*

### Appendix C — Type-checker probe

```text
$ uv run --no-sync mypy src/ alembic/env.py
Success: no issues found in 151 source files

$ uv run --no-sync mypy --config-file .ai/tmp/mypy-probe2.ini src/
src\mkobi\db\models\processing_configs.py:46: error: Unused "type: ignore" comment  [unused-ignore]
src\mkobi\db\models\filters.py:68: error: Unused "type: ignore" comment  [unused-ignore]
src\mkobi\db\models\filters.py:79: error: Returning Any from function declared to return "str"  [no-any-return]
src\mkobi\db\models\user.py:117: error: Returning Any from function declared to return "str"  [no-any-return]
src\mkobi\db\models\layout.py:73: error: Returning Any from function declared to return "str"  [no-any-return]
src\mkobi\db\models\dashboard.py:167: error: Returning Any from function declared to return "str"  [no-any-return]
Found 6 errors in 5 files (checked 150 source files)

$ uv run --no-sync mypy --config-file .ai/tmp/mypy-probe.ini src/   # + disallow_untyped_defs
src\mkobi\db\models\aggregated_data.py:32: error: Function is missing a return type annotation  [no-untyped-def]
src\mkobi\interfaces\repository_interfaces.py:76: error: Function is missing a type annotation for one or more parameters  [no-untyped-def]
src\mkobi\interfaces\repository_interfaces.py:81: error: Function is missing a type annotation for one or more parameters  [no-untyped-def]
src\mkobi\db\repositories\dashboard_repo.py:45: error: Function is missing a return type annotation  [no-untyped-def]
src\mkobi\db\repositories\user_repo.py:24: error: Function is missing a return type annotation  [no-untyped-def]
Found 11 errors in 9 files (checked 150 source files)
```
*(supports: "the two package overrides suppress six diagnostics and nothing in `mkobi.interfaces`")*
The probe configs reproduce `[tool.mypy]` without the two `ignore_errors` overrides; the second adds
`disallow_untyped_defs = true`. The only production definitions lacking annotations are the five
listed, which `check_untyped_defs = true` still checks internally — recorded as inventory, not a
finding.

### Appendix D — Vocabulary and reachability scans

```text
$ rg -n "validate_role" src/mkobi
src/mkobi\utils\validators.py:53:def validate_role(role: str | UserRole) -> bool:
src/mkobi\utils\validators.py:63:        >>> validate_role("admin")
src/mkobi\utils\validators.py:65:        >>> validate_role("invalid_role")
src/mkobi\services\user_service.py:29:def _validate_role(role: UserRole) -> None:
src/mkobi\services\auth_service.py:68:    def _validate_role(self, role: str) -> None:
src/mkobi\services\auth_service.py:154:        self._validate_role(role)

$ rg -n "Allowed values" src/mkobi
src/mkobi\services\user_service.py:49:            f"Allowed values: {', '.join(sorted([e.value for e in UserRole]))}"
src/mkobi\services\graph_service.py:77:                f"Allowed values: {', '.join([e.value for e in GraphType])}"
src/mkobi\services\auth_service.py:86:                f"Allowed values: {', '.join([e.value for e in UserRole])}"
src/mkobi\services\filter_service.py:290:                f"Allowed values: {', '.join(sorted([e.value for e in FilterType]))}"
```
*(supports: "a fourth copy of the same shape exists in graph and filter services; the two role copies differ in ordering")*

```text
$ rg -n "validate_string|validate_uuid|raise_if_invalid" src/mkobi
src/mkobi\utils\validators.py:78:def validate_uuid(uuid_str: str) -> bool:
src/mkobi\utils\validators.py:88:        >>> validate_uuid("550e8400-e29b-41d4-a716-446655440000")
src/mkobi\utils\validators.py:90:        >>> validate_uuid("not-a-uuid")
src/mkobi\utils\validators.py:101:def validate_string(
src/mkobi\utils\validators.py:119:        >>> validate_string("hello", min_length=1, max_length=10)
src/mkobi\utils\validators.py:121:        >>> validate_string("", required=True)
src/mkobi\utils\validators.py:198:def raise_if_invalid(condition: bool, message: str, exception_type: type = ValueError) -> None:
```
*(supports: "definitions and doctests only — no production caller")*

```text
$ rg -n '"success"|"avg"' src/mkobi/models
src/mkobi/models\types.py:93:    type: str  # "sum", "avg", "count", "min", "max"
src/mkobi/models\processing_logs.py:101:                "status": "success",
src/mkobi/models\dashboard.py:103:                    {"type": "avg", "field": "sales"},
src/mkobi/models\enums.py:220:    SUCCESS = "success"
src/mkobi/models\data.py:242:                "success": True,
```
*(supports: "three declarations outside the vocabulary")* — `enums.py:220` is
`ButtonVariant.SUCCESS` (a UI style variant, not a status), and `data.py:242` is a boolean key; neither
is a `ProcessingStatus` member.

```text
$ .ai/tmp/probe_names.py   (host, PYTHONIOENCODING=utf-8)
blank create: REFUSED ['Value error, Name can only contain letters, numbers, spaces, and hyphens']
blank create 1-char: REFUSED ['Value error, Name must be at least 3 characters']
update: ACCEPTED name='Рынок Москвы' len=12
update 1-char: ACCEPTED name='a' len=1
update 200-char: ACCEPTED name='aaaa...aaaa' len=200
package apply: ACCEPTED name='Рынок Москвы' len=12
```
*(supports: "the four name contracts already disagree; a 200-character name is storable through update")*

### Appendix E — Cross-tier and worker scans

```text
$ rg -n "SPA_TOP_LEVEL|routes.tsx" .ai/tools/config_check.py
(no matches, exit 1)
```
*(supports: "no consistency guard compares the SPA segment list with the client router")*

```text
$ rg -n "Deletion site|_run_with_transaction" src/mkobi/workers/data_worker.py
732:    async def _run_with_transaction(
1018:            result = await _run_with_transaction(db_session)
1019:            # Deletion site 1 of 4 (success, test path). Terminal state reached:
1039:            # Deletion site 2 of 4 (failure/rollback, test path). The run did not
1076:        # session.begin()), not just failures from _run_with_transaction.
1123:                    result = await _run_with_transaction(session)
1124:            # Deletion site 3 of 4 (success, production path). Reached only after
1168:            # Deletion site 4 of 4 (failure/rollback, production path). The run
```
*(supports: "one unit, four documented file-removal sites, two session modes")*

```text
$ rg -n "def _resolve_metric_agg|AggregationFunctionEnum\(str\(metric_agg\)" src/mkobi
src/mkobi\workers\data_worker.py:1387:        metric_agg = AggregationFunctionEnum(str(metric_agg).strip().lower())
src/mkobi\services\aggregation_service.py:22:def _resolve_metric_agg(metric_agg: AggregationFunctionEnum | str) -> AggregationFunctionEnum:
```
*(supports: "one normalisation written twice")*

### Appendix F — Gate inventory

| Gate | Declared at | Invoked from | Reaches a contributor identically | Verdict |
|---|---|---|---|---|
| `lint` (ruff check) | `pyproject.toml` `[tool.ruff.lint]` | `Invoke-Check`, `ci-static-and-frontend` | yes | decided, but `I001`/`E501` disabled (QLT-002, QLT-003) |
| `typecheck` (mypy) | `pyproject.toml` `[tool.mypy]` | `Invoke-Check`, CI | yes | two packages exempt (QLT-004) |
| `fe-lint` (eslint) | `frontend/eslint.config.js` | `Invoke-Check`, CI | yes | passed (`npm run lint`, exit 0) |
| `fe-test` (vitest + coverage) | `frontend/package.json` `test` | `Invoke-Check`, CI | yes | declared, not run in this environment |
| `fe-build` (`tsc -b && vite build`) | `frontend/package.json` `build` | CI only | manual only | omitted from the aggregate (QLT-007) |
| `migration-check` (`alembic check`) | `Makefile.ps1::Invoke-MigrationCheck` | `Invoke-Check`, CI (after an explicit `test-migrate` step) | yes | wired |
| `config-check` (`--offline`, `--contracts`) | `Makefile.ps1::Invoke-ConfigCheck` | `ci-config` | manual, documented | wired; `--offline` ran clean (exit 0) |
| `scan` | `Makefile.ps1::Invoke-Scan` | `dependency-maintenance.yml` (daily + PR) | manual | wired |
| `api-inventory -Check` | `Makefile.ps1::Invoke-ApiInventory` | meta-test `tests/test_agent_entry_documentation.py` inside the suite | manual, documented | wired through the suite |
| `test` / `test-all` | `pyproject.toml` `[tool.pytest.ini_options]` | `ci-backend-tests` only | manual | deliberately outside `check` (phase 09) |

```text
$ Makefile.ps1::Invoke-Check (body)
    Invoke-Lint
    Invoke-Typecheck
    Invoke-FeLint
    Invoke-FeTest
    Invoke-MigrationCheck -PrepareWorktree:$Stack.Isolated
    ...
    Write-Host "check passed: lint, typecheck, fe-lint, fe-test, migration-check"

$ .github/workflows/ci.yml (ci-static-and-frontend steps)
    - name: Frontend lint      → ./Makefile.ps1 fe-lint
    - name: Frontend tests     → ./Makefile.ps1 fe-test
    - name: Frontend build     → ./Makefile.ps1 fe-build
```
*(supports: "the aggregate lists five gates; CI runs six, the sixth being the only `tsc` step")*

### Appendix G — Block coverage record

| Block | Artefact examined | Result |
|---|---|---|
| 1. Fixed values, one named home | `models/enums.py` (49 `StrEnum` families + `CsvLoaderLimit`), the cross-tier parity suite, `app.py::_setup_static_files`, the dashboard name contracts | QLT-001, QLT-012. Raw-literal sweep over the enum members found no live literal comparison on a production branch (the eight `== "date"` sites compare column-type names, a different vocabulary). |
| 2. Constant surface as an artefact | per-family docstrings, `__all__` of `models/__init__.py`, `api/routes/__init__.py`, `data/processing/transformations.py`, the MIME→extension property on `MimeTypeEnum` | QLT-012. Numbering in `ErrorCode` and the status families is grouped by area and documented; `transformations.__all__` publishes nine private names but records the reason ("backward compatibility") and its consumer (`data_worker`) still imports them, so the exclusion holds. |
| 3. Boundary validation coverage | all request models under `models/`, `DashboardFilterConfig` (`extra="allow"`, documented), `ProcessingSettingsModel` (`extra="forbid"`), the dashboard write models | QLT-001. No shared strict base exists — every model carries its own `ConfigDict`; the undeclared-key policy divergence on the dashboard models is EXT-015's and was not re-filed. `DashboardFilterConfig`'s permissive policy is recorded in its own docstring, so it is a deliberate departure. |
| 4. Type width and suppressions | `[tool.mypy]`, both `ignore_errors` overrides, two probe configs, all `# type: ignore` sites in `src/` | QLT-004, QLT-010. Population measured: 6 suppressed diagnostics (2 unused-ignore, 4 `no-any-return`), 0 in `mkobi.interfaces`, 5 untyped production definitions. No `cast` on a read path and no container return without an element type were found outside the suppressed packages. |
| 5. Responsibility inside a unit | file sizes (`config.py` 2304, `dashboard_query_service.py` 2079, `data_worker.py` 1772, `dashboard_query_repo.py` 1644, `api/deps.py` 987), method inventories, `_process_csv_file_async` | QLT-008. `config.py` is one responsibility (settings schema with per-field metadata); `api/deps.py` is thin factories; `dashboard_query_service` is many single-purpose methods, reported as a size signal with the chart-math/option-page split noted but not filed; `_process_csv_file_async` is the one unit whose bulk is several responsibilities. |
| 6. One rule, one home | derived from the code: role validation, dashboard name, metric-agg normalisation, dimension coercion | QLT-001, QLT-005, QLT-009. Deliberate exclusion checked: `aggregation_service._coerce_dim_value` is documented as intentionally not shared with `storage/manager._canonicalize_dims`; the layering reason still holds (one builds records, the other enforces stored identity), and the numeric-identity consequence is DP-205's. |
| 7. Convention compliance | `print()` sweep, Cyrillic sweep, ruff per-file ignores, formatter/linter split, `startup.py` self-check, deferred imports | QLT-002, QLT-003, QLT-011. Zero `print()` in `src/`; the only Cyrillic in `src/` is a filter-name character class (domain data, not prose); both per-file-ignore paths exist. `startup.APP_REQUIRED_MODULES` names `asyncpg`, which is imported by the SQLAlchemy dialect rather than by name — the docstring overstates, recorded here, not filed. |
| 8. Declared contracts and enforcement | module/function docstrings across `app.py`, `health`, `validators.py`, `Makefile.ps1::Show-Help`, `models/types.py` | QLT-004, QLT-012; the `format` help line is filed under QLT-002. The `HealthStatus` docstring claim ("no handler carries a bare status literal") holds against both handlers. |
| 9. The declared gates | `Makefile.ps1` gate functions, `pyproject.toml`, both workflows, `frontend/package.json` | QLT-002, QLT-003, QLT-007; full inventory in Appendix F. The coverage floor is inert on `test` and live on `test-all`, which `docs/99-reference/run-guide.md` states — recorded, not filed. |
| 10. Schema drift | `alembic/env.py` (`target_metadata`, the explicit model import list, the advisory lock), `Makefile.ps1::Invoke-MigrationCheck`, `ci.yml`, `db/dev_seeders.py` | No finding. One drift check exists, runs `alembic check` inside the hermetic test compose against `bidb_test`, and is invoked by both `check` and CI after an explicit upgrade step. The single-baseline chain and `Base.metadata` completeness were confirmed statically. **Limit:** the check was not executed here (no test stack), so "a missing migration fails" is established from configuration and wiring only, not from an observed failure; the seeders' second-run idempotency is likewise unverified. |

