---
phase: "09"
phase_name: "test-coverage"
id_prefix: "TST"
mode: "problems-only"
report_status: "draft"
severity_taxonomy: ".kilo/commands/audit/phases/09-audit-test-coverage.md#severity-taxonomy"
code_ref: "d7ff8516"
---

# Audit Findings — Test Coverage

## Summary

Eight findings. The most serious are two blind spots in what the green suite actually guarantees: the expiry of a stored credential is never observed, and the whole suite that pins the project's own command entry point is skipped by every automated run. Three further findings are about what the local gate measures and what a run leaves behind: the default local check measures no coverage while appearing to enforce a floor, aiming coverage at a single module crashes the runner, and every run appends a staging directory that nothing removes. The rest are documentation and fixture-hygiene defects with no runtime consequence today.

## Scope

**Examined:** the Python test harness (`tests/conftest.py`, `tests/dashboard_packages/conftest.py`), the pytest and coverage configuration in `pyproject.toml`, the test entry points in `Makefile.ps1` (`test`, `test-all`, `test-fast`, `test-select`), the CI workflow `.github/workflows/ci.yml`, the test-layer reference `docs/06-backend/testing.md`, and the shipped tests that stand in for Redis and for identity. The complete backend gate was executed once (`test-all`, `3844 passed, 106 skipped, 1 deselected`, 19:18, coverage 85.55%) and targeted selections were executed on the host and inside the documentation's own `test-app` container.
**Tools:** `rg`, `uv run pytest`, `.\Makefile.ps1 test-select`, `.\Makefile.ps1 test-all`, `docker compose` (test stack), `git ls-files`.
**Not verified:** the root cause of the SIGSEGV in `TST-003` (the crash is reproduced and located, but no instrumented fault attributes it); the frontend Vitest suite (phase 13 owns its architecture); the 84 `Makefile.ps1` contract cases and the 14 Compose-render cases that the container gate skips (see Appendix E — their skip is itself `TST-008`'s subject, and their behaviour was read from the source, not observed passing anywhere).

## Findings

| ID | Severity | Anchor | Title | 
|---|---|---|---|
| TST-001 | HIGH | `tests/conftest.py::MockRedis` | The shared Redis double never expires a key, so no test observes any credential or rate-limit lifetime |
| TST-008 | HIGH | `tests/test_makefile_dev_env_guard.py::"pwsh is required"` | The suite that pins the canonical entry point is skipped by every automated run |
| TST-002 | MEDIUM | `pyproject.toml::"cov-fail-under=65"` | The canonical local gate measures no coverage, and the configured floor is never the one applied |
| TST-003 | MEDIUM | `tests/conftest.py::setup_test_database` | A module-scoped coverage source crashes every database-backed run before the first test |
| TST-004 | MEDIUM | `tests/conftest.py::pytest_sessionfinish` | Every run leaves an unattributable staging directory behind, and nothing ever removes it |
| TST-005 | LOW | `docs/06-backend/testing.md::"139 test modules"` | The test-layer reference describes an inventory that no longer exists |
| TST-006 | LOW | `tests/conftest.py::_auto_mock_redis` | An autouse `AuthService.__init__` stand-in is a no-op its own description calls load-bearing |
| TST-007 | LOW | `tests/conftest.py::test_user` | The shared identity fixture spells the role vocabulary as a bare string |

#### TST-001 — [HIGH] The shared Redis double never expires a key, so no test observes any credential or rate-limit lifetime

**Anchor:** `tests/conftest.py::MockRedis`
**Anchor:** `src/mkobi/core/temp_password_store.py::TempPasswordStore.store`
**Anchor:** `src/mkobi/core/security.py::AsyncRateLimiter.check_rate_limit`
**Disambiguator:** `"TTL not enforced in mock"`
**Checked:** ran
**Why this band:** the lifetimes the product relies on are exercised only through a stand-in for the mechanism that decides them, and the suite stays green when the decision is removed — HIGH under "a decision exercised only through a stand-in for the thing it decides". Not CRITICAL: no shipped test asserts that the expiry is applied, so no green verdict is affirmatively false; the gap is that a security-relevant decision has no observer at all.
**Problem:** the suite's Redis double — `MockRedis`, handed out by the autouse `_auto_mock_redis` fixture and constructed directly by the store's unit tests — has a `set(key, value, ex=None)` that accepts the expiry argument and discards it, a `get` that never removes an expired key, and a `ttl` that returns a fabricated `300` for any key it did not seed. The two product lifetimes that depend on that argument are therefore unobservable: `TempPasswordStore.store` applies `ex=self._ttl` as the credential's *only* expiry (the class documentation says so explicitly), and `AsyncRateLimiter.check_rate_limit` applies `pipeline.expire(key, ttl)` as the rate-limit window.
**Repro:** 1. `uv run --no-sync pytest tests/core/test_temp_password_store.py -q --no-cov` → `12 passed, 1 skipped`. 2. Re-run with a scratch pytest plugin that replaces `TempPasswordStore.store` with a byte-for-byte copy whose only difference is `await self._redis.set(key, password)` (the `ex` argument dropped) → `12 passed, 1 skipped` again. The shipped assertions cannot distinguish a credential that expires from one that never does.
**Impact:** a regression that drops the expiry argument ships with a fully green suite, and every credential minted afterwards — a temporary password for a newly approved account, an admin password reset — remains retrievable by anyone holding its token for the lifetime of the Redis dataset. The same stand-in hides a dropped `EXPIRE` in the limiter, which would turn every rate-limited bucket into a permanent lockout.
**Root cause:** the shared double models Redis as a dictionary with no clock: `ex` is accepted for signature compatibility and never recorded as a deadline, so the one property the production code delegates to Redis cannot be observed by any consumer of the double.
**Fix:** give `MockRedis` a clock (record an absolute deadline from `ex`/`setex`/`expire`, and have `get`/`exists`/`ttl` drop and report expired keys), or add one real-broker test beside `test_retrieve_concurrent_claimants_single_winner_real_redis` that stores with a one-second TTL, waits past it, and asserts `retrieve` returns `None`; add the equivalent window-expiry assertion for `AsyncRateLimiter.check_rate_limit`.
**Verify:** new test needed: test_temp_password_token_is_unretrievable_after_its_ttl
**Related:** none filed; the accepted-risk statement this lifetime protects lives in `TempPasswordStore`, which the authentication phase (04) owns.

**Evidence — `rg -n 'async def set\(|async def setex|def ttl\(' tests/conftest.py`** *(supports: "the double discards `ex`")*:
```text
416:    async def set(self, key, value, ex=None):
437:    async def setex(self, key, ttl, value):
453:    async def ttl(self, key):
```

**Evidence — `tests/conftest.py::MockRedis.set`** *(supports: "accepted and discarded")*:
```text
    async def set(self, key, value, ex=None):
        """Set a key with optional TTL (TTL not enforced in mock)."""
        self._data[key] = value
```

**Evidence — `rg -n 'ex=self._ttl' src/mkobi/core/temp_password_store.py`** *(supports: "the product's only expiry")*:
```text
114:            await self._redis.set(key, password, ex=self._ttl)
```

**Evidence — `uv run --no-sync pytest tests/core/test_temp_password_store.py -q --no-cov` with `TempPasswordStore.store` patched to omit `ex`** *(supports: "every assertion survives the decision being inverted")*:
```text
collected 13 items

tests\core\test_temp_password_store.py ............s

=========================== short test summary info ===========================
SKIPPED [1] tests\core\test_temp_password_store.py:317: real Redis not reachable at redis://test-redis:6379/0: Timeout connecting to server
======================== 12 passed, 1 skipped in 9.88s ==========================
```

**Evidence — `tests/test_rate_limiting.py::TestRateLimitingIntegration.test_rate_limit_reset_allow_writes`** *(supports: "the window is simulated by deleting keys, never observed to elapse")*:
```text
        # Clear both derived buckets on the app's OWN Redis instance. ...
        app_redis = async_client._transport.app.state.mock_redis
        for key in _rate_limit_keys(
            "login",
            "127.0.0.1",
            _identifier_digest("rate_limit_reset_test@example.com"),
        ):
            app_redis._data.pop(key, None)
            app_redis._ttls.pop(key, None)
```

#### TST-008 — [HIGH] The suite that pins the canonical entry point is skipped by every automated run

**Anchor:** `tests/test_makefile_dev_env_guard.py::"pwsh is required to exercise Makefile.ps1 behavior"`
**Anchor:** `tests/test_makefile_test_shadow.py::"pwsh and git are required to exercise the test-shadow runner"`
**Anchor:** `tests/test_makefile_worktree_isolation.py::"pwsh and git are required to exercise worktree identity"`
**Anchor:** `tests/test_makefile_worktree_provisioning.py::"pwsh is required to exercise Makefile.ps1 behavior"`
**Anchor:** `.github/workflows/ci.yml::"pwsh -NoProfile -File ./Makefile.ps1 test-all"`
**Disambiguator:** `pwsh is required`
**Checked:** ran
**Why this band:** a check that cannot stop a change because it never executes in any automated lane — HIGH under "a check that can never stop a change". Not CRITICAL: the suite's green is not false about a product decision (nothing product-facing is unobserved); what is unobserved is the tooling every gate runs through. Not MEDIUM: this is not accepted noise, it is 84 of the run's 106 skips, and the skipped property is exercised by no other test.
**Problem:** four modules pin the behaviour of `Makefile.ps1` — the dev-environment guard's refusals, the changed-path `test-shadow` plan and its checkout binding, worktree identity and worktree provisioning. Every case in them is guarded by `shutil.which("pwsh")`, and the gate runs pytest inside the `test-app` container, which has no `pwsh`; CI runs the same container gate and no job runs pytest on the host. The complete backend run therefore reports `3844 passed, 106 skipped` with 84 of those skips belonging to this one suite, and a change that breaks one of the behaviours those modules pin — a refusal that stops refusing, a worktree that stops isolating, a plan that stops refusing a dirty checkout — lands with a green suite, because the cursory invocations CI makes of `Makefile.ps1` never reach those branches.
**Repro:** 1. `.\Makefile.ps1 test-all` → `== 3844 passed, 106 skipped, 1 deselected, 41 warnings in 1158.39s (0:19:18) ===`. 2. The skip summary lists `test_makefile_dev_env_guard.py` (14), `test_makefile_test_shadow.py` (24), `test_makefile_worktree_isolation.py` (31) and `test_makefile_worktree_provisioning.py` (15), all with the `pwsh` reason. 3. `rg -n 'test-all' .github/workflows/ci.yml` → the only suite step is `pwsh -NoProfile -File ./Makefile.ps1 test-all`, and `Invoke-TestAll` runs pytest inside the `test-app` container, which has no `pwsh`; no workflow invokes `pytest` directly (`rg -n 'pytest' .github/workflows/` returns nothing).
**Impact:** a maintainer who edits `Makefile.ps1` — the entry point for every documented gate — gets no automated verdict on the guard, isolation or plan behaviour the four modules pin. A broken refusal path (a placeholder credential accepted, a dirty worktree graded anyway, a worktree provisioning step skipping its copy) reaches the default branch; the developer who notices is the one who happens to run those files on a host that has PowerShell.
**Root cause:** the suite is separated from its subject by an execution model: the tests need `pwsh` from a host shell, while the gate runs them inside an image built without it, and no lane bridges the two.
**Fix:** run the `test_makefile_*` selection on the host as its own CI step (`uv run --no-sync pytest tests/test_makefile_dev_env_guard.py tests/test_makefile_test_shadow.py tests/test_makefile_worktree_isolation.py tests/test_makefile_worktree_provisioning.py`) on the runner where `pwsh` and `git` exist, or install `pwsh` in the `test-app` image and drop the `shutil.which` guard for the container; document the chosen lane in `docs/06-backend/testing.md` beside the host-limit list.
**Verify:** new test needed: test_makefile_contract_suite_runs_in_a_gate
**Related:** TST-005 (the same four modules are missing from the test-layer reference's tree).

**Evidence — the complete gate summary** *(supports: "green with the suite skipped")*:
```text
SKIPPED [1] tests/test_makefile_dev_env_guard.py:103: pwsh is required to exercise Makefile.ps1 behavior
...
SKIPPED [2] tests/test_nginx_edge_listener.py:424: a Docker daemon is required for the live production edge check
== 3844 passed, 106 skipped, 1 deselected, 41 warnings in 1158.39s (0:19:18) ===
TOTAL                                                       14197   2051    86%
Required test coverage of 65% reached. Total coverage: 85.55%
```

#### TST-002 — [MEDIUM] The canonical local gate measures no coverage, and the configured floor is never the one applied

**Anchor:** `pyproject.toml::"cov-fail-under=65"`
**Anchor:** `pyproject.toml::"[tool.coverage.report]"`
**Anchor:** `Makefile.ps1::Invoke-Test`
**Disambiguator:** `cov-fail-under=65`
**Checked:** ran
**Why this band:** a check that cannot stop a change for the documented canonical command, plus a threshold restated as a literal so one of the two copies is dead — MEDIUM because the merge gate in CI does enforce the floor through `test-all`, so the coverage regression is caught before landing, not never. Not HIGH for that reason; not LOW because the local gate's silence is not merely cosmetic.
**Problem:** `addopts` ends with `--cov-fail-under=65` but supplies no `--cov` source. `pytest-cov` installs its measurement plugin only when a source is supplied, so a plain `pytest` invocation — which is exactly what `Invoke-Test` runs, and what the testing guide calls "the canonical gate" — measures nothing, prints no coverage table, and can never fail the floor. The separate floor in `[tool.coverage.report]` is never the effective value either: `pytest-cov` falls back to the coverage configuration only when the CLI option is absent, and `addopts` always supplies it. No command in the repository runs `coverage report`, so that whole section is inert.
**Repro:** 1. `uv run --no-sync pytest tests/test_time_utils.py -q` (addopts active) → `24 passed`, exit `0`, no coverage output, although the same selection measures 56% when coverage is actually collected. 2. The same selection inside the documented test container with `--cov=mkobi` → `56%`, exit `1`, `Required test coverage of 65% not reached`.
**Impact:** a contributor who runs the documented local gate before pushing gets a green verdict for a change that drops coverage; only CI's `test-all` later rejects it. A maintainer who raises the floor in `[tool.coverage.report]` — the place the configuration looks authoritative — changes nothing at all, and no check notices that the two literals disagree. Even the lane that does measure is bound 20.5 points below the measured total (85.55% against a 65% floor), so a regression of that size would still pass.
**Root cause:** the threshold exists twice, as an `addopts` literal and as a coverage-config value, while the only command that reads a coverage configuration is never invoked; and the measurement switch (`--cov=<source>`) is supplied by `test-all` alone rather than by the gate that runs the suite by default.
**Fix:** keep one bound threshold and one measurement site — drop `--cov-fail-under=65` from `[tool.pytest.ini_options].addopts`, add `--cov=src/mkobi` to `Invoke-Test` so the default gate measures what it claims, and let `[tool.coverage.report].fail_under` be the single floor (or delete that section if `test-all` keeps passing the literal explicitly).
**Verify:** new test needed: test_canonical_gate_measures_coverage
**Related:** TST-003 (same `addopts` surface).

**Evidence — `rg -n 'cov-fail-under|fail_under|show_missing' pyproject.toml`** *(supports: "the threshold is restated, and the report section is never read")*:
```text
191:addopts = "--import-mode=importlib -ra -v --strict-markers -m 'not release' --cov-fail-under=65"
208:fail_under = 65
209:show_missing = true
```

**Evidence — host run of the canonical invocation, exit code 0 with no coverage measured**:
```text
tests\test_time_utils.py ........................
============================= 24 passed in 0.33s ==============================
EXIT CODE = 0
```

**Evidence — the same selection with a coverage source, inside the `test-app` container** *(supports: "the floor is only enforced when `--cov` is present")*:
```text
ERROR: Coverage failure: total of 56 is less than fail-under=65
TOTAL                                                        6060   2671    56%
FAIL Required test coverage of 65% not reached. Total coverage: 55.92%
```

**Evidence — the complete gate** *(supports: "the enforcing lane measures 85.55% against a 65% floor")*:
```text
TOTAL                                                       14197   2051    86%
Required test coverage of 65% reached. Total coverage: 85.55%
```

#### TST-003 — [MEDIUM] A module-scoped coverage source crashes every database-backed run before the first test

**Anchor:** `tests/conftest.py::setup_test_database`
**Disambiguator:** `recreate_test_database`
**Checked:** ran
**Why this band:** reproducible and bounded to one invocation form, and it destroys the run's diagnostic output (exit `139`, no test report) — MEDIUM. Not HIGH: the gate's own invocation (`--cov=src/mkobi`) is unaffected, so no gate verdict is wrong and no green is false. Not LOW: it is a hard crash of the documented container runner, not a cosmetic defect.
**Problem:** aiming coverage at a single `mkobi` module that reaches the persistence layer crashes the run during session database creation, before the first test executes: `Fatal Python error: Segmentation fault` with the current frame inside `asyncpg`'s SSL connect, reached from `DatabaseStarter.recreate_test_database` through `setup_test_database`; the process exits `139` and prints no test summary. The same selection without coverage, and with `--cov=mkobi`, `--cov=mkobi.api` or `--cov=mkobi.core.security`, passes. The mechanism is not established: a dotted source spec may change which `mkobi` modules the collector imports before the harness applies its environment, but no instrumented fault attributes the crash to that, and the persistence layer builds its engine lazily rather than at import.
**Repro:** 1. `.\Makefile.ps1 test-up`; 2. `.\Makefile.ps1 test-select tests/test_deps.py -q --cov=mkobi.api.deps` → exit `139`, fatal segmentation fault in `asyncpg/connect_utils.py::_create_ssl_connection` via `starter.py::recreate_test_database`. 3. `.\Makefile.ps1 test-select tests/test_deps.py -q --no-cov` → `27 passed`. 4. Same crash for `tests/test_health.py --cov=mkobi.api.deps` and `tests/test_health.py --cov=mkobi.db.session`; no crash for `--cov=mkobi.core.security`, and `COVERAGE_CORE=sysmon` does not change the outcome.
**Impact:** a maintainer who wants the coverage of the module they just changed gets a process crash with no result and no test names; anyone triaging that in CI has a stack dump in library frames instead of a failure. The run also aborts before the tests, so it grades nothing.
**Root cause:** not established. What is established is that the crash sits in the session-setup path (not in a test), occurs while `asyncpg` negotiates TLS with the pinned `postgres:19-bookworm` service from a worker thread, and is selected by which coverage source the invocation names; the toolchain interaction rather than any product decision is where the fault is produced.
**Fix:** make the failure visible and bounded before changing behaviour: add a harness regression test that runs one database-backed selection with a module-scoped `--cov` source, and pin the `asyncpg`/PostgreSQL pair in `pyproject.toml` and `docker/docker-compose.test.yml` (the lock currently resolves `asyncpg` 0.32.0 against `postgres:19`) until the TLS-connect crash is resolved; document the supported coverage invocation in `docs/06-backend/testing.md` beside the `test-all` floor.
**Verify:** new test needed: test_module_scoped_coverage_source_keeps_the_session_fixture_alive
**Related:** TST-002 (same `addopts` surface).

**Evidence — `.\Makefile.ps1 test-select tests/test_deps.py -q --cov=mkobi.api.deps` (four consecutive runs)** *(supports: "reproducible, not a flake")*:
```text
configfile: pyproject.toml
collected 27 items

Fatal Python error: Segmentation fault

Current thread 0x00007c6aa0e5cb80 (most recent call first):
  File "/app/.venv/lib/python3.12/site-packages/asyncpg/connect_utils.py", line 1027 in _create_ssl_connection
  File "/app/.venv/lib/python3.12/site-packages/sqlalchemy/ext/asyncio/base.py", line 121 in __aenter__
  File "/app/src/mkobi/db/starter.py", line 372 in recreate_test_database
  File "/app/tests/conftest.py", line 770 in setup_test_database
```
```text
1 exit=139
2 exit=139
3 exit=139
```

**Evidence — the control runs** *(supports: "the crash is tied to the source selection")*:
```text
deps --no-cov        -> 27 passed in 7.39s (exit 0)
deps --cov=mkobi     -> TOTAL 42% (exit 1, floor enforced, no crash)
deps --cov=mkobi.api -> TOTAL 35% (exit 1, no crash)
deps --cov=mkobi.core.security -> TOTAL 38% (exit 1, no crash)
deps --cov=mkobi.api.deps with COVERAGE_CORE=sysmon -> exit 139 (no change)
```

#### TST-004 — [MEDIUM] Every run leaves an unattributable staging directory behind, and nothing ever removes it

**Anchor:** `tests/conftest.py::pytest_sessionfinish`
**Anchor:** `tests/conftest.py::TEST_RUN_ROOT`
**Anchor:** `src/mkobi/services/file_cleanup.py::_sweep_directory`
**Disambiguator:** `cleanup_stale_temp_files`
**Checked:** ran
**Why this band:** an unbounded, unattributable resource that every run appends to and no owner ever removes — MEDIUM under "a resource left unbounded ... state carried forward between runs". Not HIGH: the residue observed today is empty directories, so nothing is degraded and no result is wrong. Not LOW: the growth is unbounded, and the identifier that would let an operator map a leftover to the run that made it is not emitted for the runs that most often leave one.
**Problem:** the harness resolves a per-run staging root under the system temp directory and creates `TEST_RUN_ROOT`, `legacy` and `cache` at import. The session-end sweep deletes `*.csv*` files inside the two base directories and never removes a directory, and `pytest_sessionfinish` — the only place the sweep runs — does not execute at all when the process dies, which `TST-003` demonstrates happens. The harness never logs the staging root; the only emitted reference to the run token is the migration log's database URL, which a run that never reaches migrations — every `test-fast` run, and every run that dies during setup — never produces. The directory name therefore carries no reference a reader can resolve for the runs that most often leave it behind.
**Repro:** 1. `Get-ChildItem $env:TEMP -Directory -Filter 'mkobi_test_uploads_*'` on the host that ran this audit → `971` directories, the oldest dated 25/10/2026. 2. `Get-ChildItem` over them recursively → `0` files, i.e. the sweep removed the payload but never the container. 3. Six of the directories carry today's date, created by the host pytest invocations this audit made; each is still present and empty after its run ended.
**Impact:** the machine that runs the suite accumulates three directories per run for ever; a run that dies mid-upload — any death before `pytest_sessionfinish`, of which `TST-003` reproduces one — leaves staged CSVs in that directory with no sweep and, for a run that died before migrating, no record of which run owns them. An operator cleaning up by hand cannot tell a live run's directory from a month-old one.
**Root cause:** the staging root is created eagerly at import while its removal depends on a session hook that owns only files, so ownership is never released, and the harness emits no session-start line naming the root it created.
**Fix:** remove `TEST_RUN_ROOT` in `pytest_sessionfinish` after the sweep, and log the resolved run token and staging root once at session start (`pytest_sessionstart`) so a directory left by a killed run can be matched to the run that made it; alternatively sweep directories by age at session start as well as at session end.
**Verify:** new test needed: test_session_finish_removes_the_per_run_staging_root
**Related:** TST-003 (the crash path that skips the hook).

**Evidence — staging-directory census on the host that ran this audit** *(supports: "unbounded and never removed")*:
```text
total dirs: 971
files inside: 0
oldest observed: mkobi_test_uploads_4734d005   25/10/2026 00:00:07
```

**Evidence — `src/mkobi/services/file_cleanup.py::_sweep_directory`** *(supports: "the sweep removes files, not directories")*:
```text
    for file_path in directory.glob("*.csv*"):
        try:
            file_age_seconds = current_time - file_path.stat().st_mtime
            if file_age_seconds > cutoff_seconds:
                file_path.unlink()
```

#### TST-005 — [LOW] The test-layer reference describes an inventory that no longer exists

**Anchor:** `docs/06-backend/testing.md::"139 test modules"`
**Disambiguator:** `139 test modules`
**Checked:** static
**Why this band:** self-description with no runtime consequence — LOW. Nothing in the suite depends on the count; the document is the layer's own account of itself.
**Problem:** the testing guide states "The suite holds **139 test modules**: 94 at the root of `tests/`, 43 in `tests/dashboard_packages/`, one in `tests/api/`, and one in `tests/core/`", and presents the following tree as "the full root inventory". The tree holds 101 root modules and `tests/dashboard_packages/` holds 55, for 158 in total; eight root modules are absent from the tree altogether.
**Repro:** 1. `(Get-ChildItem tests -Recurse -Filter test_*.py).Count` → `158`; per-directory counts `root: 101`, `dp: 55`, `api: 1`, `core: 1`. 2. Diff each root module name against the document text: `test_dashboard_deletion_retention.py`, `test_dependency_scan.py`, `test_makefile_dev_env_guard.py`, `test_makefile_test_shadow.py`, `test_makefile_worktree_isolation.py`, `test_makefile_worktree_provisioning.py`, `test_managed_import_env.py` and `test_nginx_edge_listener.py` do not appear.
**Impact:** a maintainer using the reference to decide where a new test belongs, or to check whether a module exists before adding it, works from a list that is 19 modules short and is told it is complete. The meta-test `tests/test_agent_entry_documentation.py` checks agent entry documents and the API inventory, not this document, so nothing corrects it.
**Root cause:** a hand-maintained census in prose with no generating command and no test that recounts it.
**Fix:** replace the hand-written count and partial tree in `docs/06-backend/testing.md` with the directory listing as the single source (or a short per-directory grouping that names no total), and keep the per-module responsibility list only for modules whose purpose is not evident from the name.
**Verify:** no new test — a count assertion fails on every added module (the brittle text-subject pattern this phase warns about); verify by re-running the counting command after the edit.
**Related:** none.

**Evidence — module counts** *(supports: "139 vs 158")*:
```text
158
root: 101
dp: 55
api: 1
core: 1
```

#### TST-006 — [LOW] An autouse `AuthService.__init__` stand-in is a no-op its own description calls load-bearing

**Anchor:** `tests/conftest.py::_auto_mock_redis`
**Disambiguator:** `pass-through`
**Checked:** static
**Why this band:** test-layer self-description that the code contradicts, with no behavioural divergence today — LOW. Nothing fails because of it; a future fixture that trusts the description would.
**Problem:** the autouse fixture replaces `AuthService.__init__` with a pass-through for every test and documents the patch as "kept only so an early capture of the original is available to `strict_redis`". The capture does not depend on the patch: `_get_original_auth_init()` runs on the line before the patch is installed and memoises the function object in a module global, and `strict_redis` restores from that global, never from the module attribute. The patch therefore protects nothing while making `AuthService.__init__` a distinct function object for the whole suite.
**Repro:** read `tests/conftest.py::_auto_mock_redis`: `_ = _get_original_auth_init()` precedes `monkeypatch.setattr(auth_service_module.AuthService, "__init__", patched_init)`; `tests/conftest.py::strict_redis` calls `_get_original_auth_init()` and patches with its return value. Nothing reads `AuthService.__init__` to recover the original.
**Impact:** a maintainer reading the fixture believes there is a bypass that `strict_redis` has to undo, and a future fixture written on that belief (restoring from the module attribute instead of the captured original) would silently restore the pass-through rather than the real initialiser. It also defeats identity and signature inspection of the initialiser for every test.
**Root cause:** the shim outlived the behaviour it was introduced for (the removed service-owned limiter, SECB-2) and was kept with a rationale that the capture order makes unnecessary.
**Fix:** remove the `patched_init` block from `tests/conftest.py::_auto_mock_redis` (and the duplicate in `mock_redis`), or, if a patch target must stay resolvable, name the target that needs it and assert that target in a test.
**Verify:** new test needed: test_auto_mock_redis_leaves_auth_service_initialiser_intact
**Related:** none.

**Evidence — `rg -n 'pass-through|_get_original_auth_init' tests/conftest.py`** *(supports: "the stated purpose is not the mechanism's purpose")*:
```text
633:    monkeypatch below is a pass-through to the original initialiser, kept only
676:    ``AuthService.__init__`` monkeypatch below is a pass-through to the original
709:    ``AuthService.__init__`` (its pass-through stand-in carries no behaviour of
724:    # pass-through, so restoring the original simply means the service is
```

#### TST-007 — [LOW] The shared identity fixture spells the role vocabulary as a bare string

**Anchor:** `tests/conftest.py::test_user`
**Disambiguator:** `role="admin"`
**Checked:** static
**Why this band:** hygiene with no runtime consequence today — LOW. The database column is a PostgreSQL enum, so a drifted literal fails loudly at insert rather than producing a wrong-role user.
**Problem:** the shared identity fixture creates every authenticated test user with `role="admin"` — a literal for a value the production vocabulary already names as `UserRole.ADMIN`. Seven call sites in `tests/test_rate_limiting.py` do the same with `role="viewer"`, while `tests/dashboard_packages/conftest.py::managed_query_env` in the same suite uses `UserRole.ADMIN`. Because the shared fixture defaults to the highest-privilege role, every consumer of `authenticated_client` is an administrator, so the per-object access comparison those requests exercise is short-circuited by the admin bypass in `mkobi/core/permissions.py::_check_access_with_session`; tests that need a lower role must construct it explicitly, and the literal makes the divergence between fixtures easy to miss.
**Repro:** `rg -n 'role="admin"' tests/conftest.py` → `928: role="admin"`; `rg -n 'role="viewer"' tests/test_rate_limiting.py` → seven sites; `rg -n 'role=UserRole.ADMIN' tests/dashboard_packages/conftest.py` → `55`.
**Impact:** a change to the role vocabulary surfaces as a driver-level invalid-input error in whichever fixture runs first, rather than at the site that names the role; and a reader comparing the two conftests sees two conventions for one closed set.
**Root cause:** the fixture predates the typed vocabulary and was not migrated when the enum became the convention for role values.
**Fix:** use `UserRole.ADMIN` in `tests/conftest.py::test_user` and `UserRole.VIEWER` at the seven `tests/test_rate_limiting.py` sites; keep `authenticated_client` as the admin identity deliberately, and add a non-admin header fixture for tests that mean to exercise the grant path.
**Verify:** new test needed: test_shared_fixtures_use_the_role_vocabulary
**Related:** QLT-005 (the same vocabulary has three enforcement sites in production; this finding is the test-layer copy of the same value).

**Evidence — `tests/conftest.py::test_user`** *(supports: "a closed vocabulary restated as a literal")*:
```text
    user = await repo.create(
        db=async_db_session,
        email=f"test_{unique_id}@example.com",
        password_hash=hash_password("TestPass123!"),
        role="admin",
    )
```

## Distribution

| Severity | Count | Findings |
|---|---|---|
| CRITICAL | 0 | — |
| HIGH | 2 | TST-001, TST-008 |
| MEDIUM | 3 | TST-002, TST-003, TST-004 |
| LOW | 3 | TST-005, TST-006, TST-007 |

The CRITICAL band is empty: no shipped assertion is affirmatively false today. One HIGH hides a security-relevant product decision behind a green suite; the other is a whole suite that never executes in any automated lane. The three MEDIUMs are entry-point and resource-ownership defects that a maintainer meets directly; the LOWs are the layer's account of itself and one fixture-hygiene convention. The index order above is the work order.

## Fix Order

- **Dependencies:** TST-002 before TST-003 only in the sense that both touch the same `addopts`/entry-point surface and one edit can be reviewed together; neither blocks the other's correctness. TST-008 before TST-005: once the four `test_makefile_*` modules run in some lane, the reference can name the lane they run in; until then the document would describe modules that never execute. TST-004 is easiest to review beside TST-003, because its cleanup has to run on the same death path the crash reproduces. TST-007 should land before any change that asserts a non-admin outcome through `authenticated_client`, otherwise the new assertion inherits the admin default. TST-001's double change must land with the two new lifetime tests, not before them, or the new tests encode the old fiction.
- **Merge candidates:** None — no two findings share a root cause.
- **Conflicting evidence:** None. The coverage-floor observation (TST-002) and the crash (TST-003) are independent even though both live on the `addopts` surface: one is a missing measurement switch, the other a crash that only occurs *with* a switch.
- **Cross-phase conflicts:** None filed. Two adjacent observations are recorded rather than re-filed: the accepted-risk statement that makes the temporary-password lifetime security-relevant lives in `TempPasswordStore` (phase 04, authentication), and the `postgres:19` image pin named in TST-003 is phase 10's; this phase records only that the test layer cannot observe them. TST-002 is complementary to QLT-003 (a declared pyproject contract no gate enforces) but covers the coverage floor rather than formatting.
- **Rollout risk:** TST-001 — an expiry-enforcing double will make every test that seeds a key with `set(..., ex=...)` (`tests/api/test_temp_password_retrieval.py`) depend on the recorded deadline; those seeds use 3600 s and stay green, but a future seed with a short TTL would start failing and must not be lengthened to make it pass. TST-002 — adding `--cov=src/mkobi` to `Invoke-Test` makes the default gate slower and makes coverage regressions visible locally; `tests/test_time_utils.py` and every partial selection will then fail the floor, so the gate must measure the full suite, not selections. TST-003 — pinning `asyncpg` changes the locked environment and must keep `tests/test_starter*.py`, `tests/test_migration_lock.py` and the real-broker lane green. TST-004 — removing the per-run root at session end must keep `tests/test_file_cleanup.py`, `tests/test_config.py::test_rejects_sibling_with_matching_prefix` and `tests/test_config.py::test_rejects_symlink_to_unowned_directory` green, and must not delete a directory another concurrent run owns (the run token already makes the roots distinct). TST-008 — the host lane needs a checkout with `.git`, `git` and `pwsh` 7+, which the container does not have; installing `pwsh` in the image alone is not enough, because `test_makefile_worktree_*` bind to a real repository and the image does not mount one. TST-005 — a documentation edit only. TST-006 — removing the pass-through must keep `tests/test_client_errors.py`, `tests/test_rate_limiting.py` and `tests/test_revocation_store_outage.py` green. TST-007 — a literal-to-enum change must keep every fixture-created user insertable, i.e. `tests/test_deps.py` and `tests/test_upload_api.py` green.

## Appendices

### Appendix A — The inversion proof for TST-001

A scratch pytest plugin (written under `.ai/tmp`, not part of the repository) replaces the shipped store method with a byte-for-byte copy whose only difference is the omitted `ex` argument, then the shipped test module is run unchanged.

```python
async def _store_without_expiry(self, token, password):
    """Byte-for-byte the shipped method with ``ex=self._ttl`` omitted."""
    key = f"temp_pwd:{token}"
    try:
        await self._redis.set(key, password)
        _tps.logger.info(
            "Temp password stored for token %s... (TTL=%ds)", token[:8], self._ttl
        )
        return True
    except Exception as exc:
        _tps.logger.error("Failed to store temp password in Redis: %s", exc)
        return False
```
```text
> uv run --no-sync pytest tests/core/test_temp_password_store.py -q --no-cov
tests\core\test_temp_password_store.py ............s
SKIPPED [1] tests\core\test_temp_password_store.py:317: real Redis not reachable at redis://test-redis:6379/0: Timeout connecting to server
======================== 12 passed, 1 skipped in 9.88s ==========================
```
*(supports: "the shipped assertions survive the expiry being removed")*

### Appendix B — The coverage-floor A/B for TST-002

```text
> uv run --no-sync pytest tests/test_time_utils.py -q
tests\test_time_utils.py ........................
============================= 24 passed in 0.33s ==============================
EXIT CODE = 0

> .\Makefile.ps1 test-select tests/test_time_utils.py -q --cov=mkobi
ERROR: Coverage failure: total of 56 is less than fail-under=65
TOTAL                                                        6060   2671    56%
FAIL Required test coverage of 65% not reached. Total coverage: 55.92%
```
*(supports: "the same selection fails only when a coverage source is supplied")*

### Appendix C — The crash capture for TST-003

```text
> .\Makefile.ps1 test-select tests/test_deps.py -q --cov=mkobi.api.deps
============================= test session starts ==============================
collected 27 items

Fatal Python error: Segmentation fault

Thread 0x000070dd121336c0 (most recent call first):
  File "/usr/local/lib/python3.12/concurrent/futures/thread.py", line 90 in _worker
Current thread 0x000070dd3174bb80 (most recent call first):
  File "/app/.venv/lib/python3.12/site-packages/asyncpg/connect_utils.py", line 1139 in <lambda>
  File "/app/.venv/lib/python3.12/site-packages/asyncpg/connect_utils.py", line 1027 in _create_ssl_connection
  File "/app/.venv/lib/python3.12/site-packages/sqlalchemy/util/_concurrency_py3k.py", line 196 in greenlet_spawn
  File "/app/.venv/lib/python3.12/site-packages/sqlalchemy/ext/asyncio/engine.py", line 275 in start
  File "/app/src/mkobi/db/starter.py", line 372 in recreate_test_database
  File "/app/tests/conftest.py", line 770 in setup_test_database
Exit code: 139
```
*(supports: "the session dies in database setup, before any test")*

### Appendix D — The documentation census for TST-005

```text
> (Get-ChildItem tests -Recurse -Filter "test_*.py" | Measure-Object).Count
158
> root 101 / dashboard_packages 55 / api 1 / core 1
> root modules present in the tree but absent from docs/06-backend/testing.md:
test_dashboard_deletion_retention.py
test_dependency_scan.py
test_makefile_dev_env_guard.py
test_makefile_test_shadow.py
test_makefile_worktree_isolation.py
test_makefile_worktree_provisioning.py
test_managed_import_env.py
test_nginx_edge_listener.py
```
*(supports: "the stated census and the tree are both stale")*

### Appendix E — Limits of this environment

```text
Full backend gate (.\Makefile.ps1 test-all, container, --cov=src/mkobi):
  == 3844 passed, 106 skipped, 1 deselected, 41 warnings in 1158.39s (0:19:18) ===
  TOTAL  14197  2051  86%
  Required test coverage of 65% reached. Total coverage: 85.55%
  Exit code 0. Green today, inside CI's 60-minute job budget (19:18).

Skip inventory in that run (106 tests), by what the harness cannot host:
  84  tests/test_makefile_{dev_env_guard,test_shadow,worktree_isolation,worktree_provisioning}.py
      -- "pwsh is required" / "pwsh and git are required" (TST-008)
  14  tests/test_managed_import_env.py -- "the Docker CLI is required to render real
      Compose configuration" (9) and "root templates and the .ai manifest are not
      mounted into the test image" (5)
   4  tests/test_nginx_edge_listener.py -- one CSP baseline is operator-local (2),
      the live edge check needs a Docker daemon (2)
   3  tests/dashboard_packages/test_theiss_v2_* stage/fixture -- "docker CLI is
      unavailable; the live stage is operator-run"
   1  tests/test_config.py -- "the test-app image does not mount frontend/"

Frontend suite (.\Makefile.ps1 fe-test): not run by this phase (phase 13 owns it).

Host-side limits: any module whose import graph reaches services/file_processing.py
  cannot be collected on the host (no libmagic); all database- and file-backed
  evidence above was taken inside the documentation's own test-app container.

The real-broker single-use test (tests/core/test_temp_password_store.py::
  test_retrieve_concurrent_claimants_single_winner_real_redis) skips on the host:
  its default URL names the compose service (redis://test-redis:6379/0) while the
  stack publishes a host port, so a host run with the stack up still reports
  "real Redis not reachable ... Timeout connecting to server". In the container
  gate it ran and passed:
  tests/core/test_temp_password_store.py::test_retrieve_concurrent_claimants_single_winner_real_redis PASSED

The audit's own output directory (.ai/audit/) is untracked, so .\Makefile.ps1
  test-shadow (which refuses a dirty checkout) could not be exercised here; its
  behaviour was read from the target and pinned by tests/test_makefile_test_shadow.py
  rather than run.
```
*(supports: "what could not be verified here, and why")*


