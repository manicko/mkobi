---
phase: "09"
phase_name: "test-coverage"
id_prefix: "TST"
mode: "problems-only"
report_status: "validated"
executor: "validator"
severity_taxonomy: ".kilo/commands/audit/phases/09-audit-test-coverage.md#severity-taxonomy"
code_ref: "d7ff8516"
---

# Audit Findings — Validation Report

## Summary

Eight audited findings (`TST-001`–`TST-008`) were re-derived from this tree (`d7ff8516`). All
eight are confirmed at their audited bands; none is rejected, merged, re-graded, or recorded as
not substantiated. One carries a recorded adjustment to its text, not its substance: `TST-001`
attributes the expiry-blind double to the store's unit tests, which define a separate
module-local `MockRedis`; both doubles ignore `ex`, so the finding and its inversion proof stand.

Three of the input's runtime claims were independently reproduced. `TST-003`'s segmentation
fault reproduced on the first attempt (`--cov=mkobi.api.deps`), with the `--no-cov` control
passing `27` tests. `TST-002`'s canonical invocation reproduced as `24 passed`, exit `0`, with no
coverage table. `TST-008`'s four skipped modules collected exactly `84` cases, split
`14/24/31/15`, inside the same `test-app` image that has no `pwsh`. `TST-005`'s census reproduced
exactly (`158` modules, `101/55/1/1`). The remaining findings are confirmed statically.

The product risk the input records is unchanged: a dropped credential expiry or a dropped
rate-limit `EXPIRE` ships green, and the suite that pins the canonical command entry point never
executes in CI. The audit's own output carries one LOW presentation defect (`VAL-09-001`):
`TST-008`'s skip-split and CI claims are asserted in `Repro` without the pasted fence the shared
template's fourth gate requires. It changes no verdict.

## Scope

**Examined:** every primary anchor and disambiguator of `TST-001`–`TST-008`; the harness in
`tests/conftest.py` (`MockRedis`, `_auto_mock_redis`, `strict_redis`, `test_user`,
`TEST_RUN_ROOT`, `pytest_sessionstart`, `pytest_sessionfinish`, `setup_test_database`); the
store and limiter in `src/mkobi/core/{temp_password_store,security}.py`; the sweep in
`src/mkobi/services/file_cleanup.py`; `pyproject.toml` `[tool.pytest.ini_options]`,
`[tool.coverage.run]` and `[tool.coverage.report]`; `Makefile.ps1` `Invoke-Test`,
`Invoke-TestAll`, `Invoke-TestSelect`; the installed `pytest-cov 7.1.0` activation path; the four
`tests/test_makefile_*.py` skip guards; `docker/Dockerfile`'s `test` stage;
`.github/workflows/ci.yml`; `docs/06-backend/testing.md`; the role vocabulary in
`src/mkobi/models/enums.py`, `src/mkobi/core/permissions.py` and the `user_role` PostgreSQL enum;
and the `TST-` namespace against all sixteen raw sibling reports and the eight validated reports.

**Tools:** static reading with `read`/`grep`; `uv run --no-sync pytest`; `.\Makefile.ps1
test-select` (host and `test-app` container); PowerShell counting commands; `docker version`;
`git rev-parse`.

**Not verified:** the complete `test-all` run (`3844 passed, 106 skipped, 1 deselected`, 19:18,
coverage `85.55%`) was not re-executed, so the `106` total and the two coverage percentages are
context, not re-derived evidence. `TST-004`'s `971`-directory host census was not re-derived: the
host TEMP enumeration was denied by the environment, while the ownership defect is confirmed
from the executing path. `TST-001`'s scratch-plugin inversion was not re-run; its conclusion is
established from the shipped assertions and from both doubles' code. `TST-008`'s skip counts were
re-derived, but not the full-run `106`. The frontend suite is phase 13's and was not run. No
source, test, documentation, `.kilo`/`.agents`/`.codex` file, or raw findings report was
modified.

## Distribution

| Severity | Audited | Confirmed in place | Confirmed with adjustment | Re-graded | Merged | Rejected | Not substantiated | Unsettled |
|---|---|---|---|---|---|---|---|---|
| CRITICAL | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| HIGH | 2 | 1 | 1 (`TST-001`) | 0 | 0 | 0 | 0 | 0 |
| MEDIUM | 3 | 3 | 0 | 0 | 0 | 0 | 0 | 0 |
| LOW | 3 | 3 | 0 | 0 | 0 | 0 | 0 | 0 |
| **Total** | **8** | **7** | **1** | **0** | **0** | **0** | **0** | **0** |

After adjudication the actionable bands are unchanged: HIGH 2 (`TST-001`, `TST-008`), MEDIUM 3
(`TST-002`, `TST-003`, `TST-004`), LOW 3 (`TST-005`, `TST-006`, `TST-007`). Validation-level
findings are counted separately in the `VAL-09-` section and are never interleaved with these
bands.

## Findings

| ID | Audited band | Disposition | Final band | Anchor resolved |
|---|---|---|---|---|
| TST-001 | HIGH | confirmed (attribution corrected) | HIGH | yes |
| TST-008 | HIGH | confirmed | HIGH | yes |
| TST-002 | MEDIUM | confirmed | MEDIUM | yes |
| TST-003 | MEDIUM | confirmed (reproduced) | MEDIUM | yes |
| TST-004 | MEDIUM | confirmed (census not re-derived) | MEDIUM | yes |
| TST-005 | LOW | confirmed (counts re-derived) | LOW | yes |
| TST-006 | LOW | confirmed | LOW | yes |
| TST-007 | LOW | confirmed | LOW | yes |

### TST-001 — [HIGH] — CONFIRMED (attribution corrected)

**Anchor:** `tests/conftest.py::MockRedis` resolves; the secondary anchors
`src/mkobi/core/temp_password_store.py::TempPasswordStore.store` and
`src/mkobi/core/security.py::AsyncRateLimiter.check_rate_limit` resolve. **Disambiguator:**
`"TTL not enforced in mock"` occurs inside the primary `set` method. **Checked:** static; the
shipped assertions and both doubles were read, the input's scratch plugin was not re-run.

**Re-derived:** the conftest double accepts `ex` and discards it, its `get` never removes an
expired key, and its `ttl` fabricates `300` for an unseeded key. The store applies
`ex=self._ttl` as the credential's only expiry, and the limiter applies
`pipeline.expire(key, ttl)` as the window. No shipped test advances a clock past either window:
the real-Redis single-use test stores with a `60`-second TTL and retrieves immediately; the
rate-limit reset test deletes the derived keys instead of waiting. The service-level test asserts
only the token argument to `store`, not the `ex` argument inside it.

**Adjustment recorded:** the input says the conftest double is "constructed directly by the
store's unit tests". It is not. `tests/core/test_temp_password_store.py` defines its own
module-local `MockRedis`, which also discards `ex` and has no `ttl` method. The conftest double
is the one handed to the app's `TempPasswordStore` fixture and to the limiter. Both ignore `ex`,
so the defect, the inversion proof and the fix survive; only the class attribution is corrected.
A second, smaller imprecision: the "fabricated `300`" belongs to the conftest double only, not to
the module-local one.

**Band:** HIGH retained, under the rubric clause "a decision exercised only through a stand-in
for the thing it decides". CRITICAL was considered and not applied: the rubric's CRITICAL clause
requires a green verdict that is affirmatively false, and no shipped assertion claims the expiry
is applied. The gap is exactly the HIGH class — silent today and mistakable for coverage,
including by the test named `test_ttl_setting_is_pinned_as_the_accepted_window`, which pins the
setting value, not the lifetime mechanism.

**Disposition:** confirmed; actionable with the corrected class attribution. The fix order in the
input is retained: the double change must land with the two new lifetime tests, never before
them.

```text
tests/conftest.py
416:    async def set(self, key, value, ex=None):
417:        """Set a key with optional TTL (TTL not enforced in mock)."""
418:        self._data[key] = value
...
453:    async def ttl(self, key):
454:        """Return TTL for key."""
455:        return self._ttls.get(key, 300)

src/mkobi/core/temp_password_store.py
114:            await self._redis.set(key, password, ex=self._ttl)

src/mkobi/core/security.py
146:                await pipeline.expire(key, ttl)

tests/core/test_temp_password_store.py
53:class MockRedis:
59:    async def set(self, key: str, value: str, ex: int | None = None) -> None:
60:        """Set a key with optional TTL (TTL not enforced in mock)."""
61:        self._data[key] = value
```
*(supports: the conftest double and the module-local double both discard `ex`; the two product
lifetimes are unobserved)*

### TST-008 — [HIGH] — CONFIRMED

**Anchor:** the four module-level skip guards resolve — `tests/test_makefile_dev_env_guard.py`
(`"pwsh is required to exercise Makefile.ps1 behavior"`), `tests/test_makefile_test_shadow.py`
(`"pwsh and git are required to exercise the test-shadow runner"`),
`tests/test_makefile_worktree_isolation.py` (`"pwsh and git are required to exercise worktree
identity"`), `tests/test_makefile_worktree_provisioning.py` (`"pwsh is required to exercise
Makefile.ps1 behavior"`), plus `.github/workflows/ci.yml::"pwsh -NoProfile -File
./Makefile.ps1 test-all"`. **Disambiguator:** `pwsh is required` occurs inside the primary
anchor. **Checked:** ran; collection re-executed in the `test-app` container.

**Re-derived:** all four modules carry `pytestmark = pytest.mark.skipif(shutil.which(...))`; the
`test` stage of `docker/Dockerfile` installs only `git`, never PowerShell, so the guard is true
inside the container. CI's only suite step is `test-all`, whose `Invoke-TestAll` runs `pytest`
inside `test-app`; a repository-wide search of `.github/workflows/` finds no direct `pytest`
invocation and no host-side suite step. Re-running collection over the four files reports exactly
`84 tests collected`, split `14/24/31/15` — the input's per-module counts and its `84` total are
exact.

**Band:** HIGH retained, under "a check that can never stop a change". The suite pins the guard,
isolation and plan behaviour of the command entry point every documented gate runs through, and
no automated lane executes it. Not CRITICAL: nothing product-facing is unobserved, and no shipped
assertion is false. Not MEDIUM: the skipped property is exercised by no other test, and the four
modules are the bulk of the run's skips.

**Limit:** the input's `106` total skip count and the `3844 passed` figure belong to the full
19-minute run, which was not re-executed here; the `84` figure was re-derived.

**Disposition:** confirmed; the input's host-lane fix is executable and is the only lane that can
carry these modules, since the container has neither `pwsh` nor a mounted `.git` checkout. The
`test-app` image alone cannot host them.

```text
> .\Makefile.ps1 test-select tests/test_makefile_dev_env_guard.py `
    tests/test_makefile_test_shadow.py tests/test_makefile_worktree_isolation.py `
    tests/test_makefile_worktree_provisioning.py -o addopts= --collect-only -q

tests/test_makefile_dev_env_guard.py            14
tests/test_makefile_test_shadow.py              24
tests/test_makefile_worktree_isolation.py       31
tests/test_makefile_worktree_provisioning.py    15
```
*(supports: the four modules collect 84 cases, all skipped by the `pwsh` guard in this image)*

```text
docker/Dockerfile (test stage)
179:RUN apt-get update && apt-get install -y --no-install-recommends \
180:    git \
181:    && rm -rf /var/lib/apt/lists/*

.github/workflows/ci.yml
- name: Backend test suite (test-all)
  run: pwsh -NoProfile -File ./Makefile.ps1 test-all
```
*(supports: the container has no `pwsh`; CI's only suite lane runs pytest inside it)*

### TST-002 — [MEDIUM] — CONFIRMED

**Anchor:** `pyproject.toml::"cov-fail-under=65"` resolves inside `addopts`;
`pyproject.toml::"[tool.coverage.report]"` resolves; `Makefile.ps1::Invoke-Test` resolves.
**Disambiguator:** `cov-fail-under=65` occurs inside the primary anchor. **Checked:** ran; the
canonical invocation was re-executed on the host.

**Re-derived:** `addopts` supplies `--cov-fail-under=65` but no `--cov` source. The installed
`pytest-cov 7.1.0` registers its `CovPlugin` only when `known_args_namespace.cov_source` is
truthy, which only `--cov` sets; a bare `pytest` therefore measures nothing and never reaches
the floor. `[tool.coverage.run]` does name `source = ["src/mkobi"]`, but pytest-cov does not read
it without `--cov`. The report section's `fail_under = 65` is read only when the CLI option is
absent, and `addopts` always supplies it — so that copy is inert. `Invoke-Test` forwards no
`--cov`; `Invoke-TestAll` supplies `--cov=src/mkobi`. No command in the repository runs
`coverage report`. The host run reproduced `24 passed`, exit `0`, with no coverage table.

**Band:** MEDIUM retained. The rubric's HIGH clause "a measurement whose effective scope is
narrower than the population it is read for" was considered, but the merge-blocking lane
(`test-all` in CI) does measure and does enforce the floor; the local `test` target is an entry
point a person chooses to run, which the phase's own gate block calls "a report, not a gate". The
effect is bounded to the contributor workflow: a false local green, and a threshold whose second
home cannot change the applied value. That is "bounded and real, with a specific audience".

**Limits:** the input's `56%` and `85.55%` percentages were not re-derived; the mechanism and the
missing local measurement were.

**Disposition:** confirmed; the fix (one measurement site, one threshold) is executable. Phase
08 independently recorded the same observation as "recorded, not filed", which corroborates this
finding and confirms phase 09 is its owner.

```text
> uv run --no-sync pytest tests/test_time_utils.py -q
configfile: pyproject.toml
plugins: anyio-4.13.0, asyncio-1.4.0, cov-7.1.0, mock-3.15.1, xdist-3.8.0
collected 24 items

tests\test_time_utils.py ........................

============================= 24 passed in 0.36s ==============================
EXIT=0
```
*(supports: the canonical invocation measures no coverage and cannot fail the floor)*

```text
.venv/Lib/site-packages/pytest_cov/plugin.py
191: def pytest_load_initial_conftests(early_config, parser, args):
...
202:     if early_config.known_args_namespace.cov_source:
203:         plugin = CovPlugin(options, early_config.pluginmanager)
204:         early_config.pluginmanager.register(plugin, '_cov')
```
*(supports: coverage is activated only by `--cov`, never by `--cov-fail-under` alone)*

### TST-003 — [MEDIUM] — CONFIRMED (reproduced)

**Anchor:** `tests/conftest.py::setup_test_database` resolves; `DatabaseStarter`.
`recreate_test_database` resolves in `src/mkobi/db/starter.py`. **Disambiguator:**
`recreate_test_database` occurs inside the primary fixture. **Checked:** ran, independently of
the input; the crash reproduced on the first attempt.

**Re-derived:** `.\Makefile.ps1 test-select tests/test_deps.py -q --cov=mkobi.api.deps` aborts
during session database setup with `Fatal Python error: Segmentation fault`, current frame in
`asyncpg/connect_utils.py::_create_ssl_connection`, reached from
`starter.py::recreate_test_database` through `conftest.py::setup_test_database`; no test summary
is printed. The control on the same image, same selection, `--no-cov`, passes `27` tests. This
matches the input's four-run capture and its control matrix. The mechanism is not established,
and the input does not claim it is; this validation does not either.

**Band:** MEDIUM retained: reproducible, bounded to one invocation form, and destructive of the
run's diagnostic output, while the gate's own `--cov=src/mkobi` invocation is unaffected.

**Disposition:** confirmed. The fix is a mitigation rather than a root-cause repair (pin the
`asyncpg`/PostgreSQL pair, add a harness regression, document the supported coverage invocation);
that is executable and does not depend on the unestablished cause.

```text
> .\Makefile.ps1 test-select tests/test_deps.py -q --cov=mkobi.api.deps
collected 27 items

Fatal Python error: Segmentation fault

Current thread ... (most recent call first):
  File ".../asyncpg/connect_utils.py", line 1027 in _create_ssl_connection
  ...
  File "/app/src/mkobi/db/starter.py", line 372 in recreate_test_database
  File "/app/tests/conftest.py", line 770 in setup_test_database

> .\Makefile.ps1 test-select tests/test_deps.py -q --no-cov
collected 27 items
tests/test_deps.py ...........................
============================== 27 passed in 7.66s ==============================
```
*(supports: the module-scoped source crashes session setup; the same selection without coverage passes)*

### TST-004 — [MEDIUM] — CONFIRMED (host census not re-derived)

**Anchor:** `tests/conftest.py::pytest_sessionfinish`, `tests/conftest.py::TEST_RUN_ROOT` and
`src/mkobi/services/file_cleanup.py::_sweep_directory` resolve. **Disambiguator:**
`cleanup_stale_temp_files` occurs inside the primary hook. **Checked:** static; the host directory
census was not re-derived.

**Re-derived:** the harness creates `TEST_RUN_ROOT`, `legacy` and `cache` at import.
`pytest_sessionfinish` calls `cleanup_stale_temp_files(max_age_hours=0)` and drops the owned
database; it never removes `TEST_RUN_ROOT`. `_sweep_directory` iterates `*.csv*` and calls
`unlink()` only; it removes no directory. No `rmtree` or directory removal exists anywhere in the
harness. `pytest_sessionstart` initialises configuration and validates the JWT secret; it does
not log the staging root. The only unconditional reference to the run token is the migration log's
safe database URL, which a run that dies before migrations never emits.

**Limit:** the `971`-directory census with `0` files was not re-derived here; host TEMP
enumeration was denied by the environment. The ownership defect does not depend on that count.

**Band:** MEDIUM retained, under "a resource left unbounded ... state carried forward between
runs". Not HIGH: the observed residue is empty directories, so no result is wrong. Not LOW: the
growth is unbounded, and the death path that skips the hook is the one this same run reproduces
(`TST-003`).

**Disposition:** confirmed; the fix (remove the per-run root in `pytest_sessionfinish`, log the
root at `pytest_sessionstart`, or age-sweep at session start) is executable and must keep the
file-cleanup tests and concurrent-run isolation green.

```text
tests/conftest.py (session end)
281: def pytest_sessionfinish(session, exitstatus):
...
311:             result = cleanup_stale_temp_files(max_age_hours=0)
...
319:     _drop_test_database_if_owned()

src/mkobi/services/file_cleanup.py
158:     for file_path in directory.glob("*.csv*"):
...
162:                 file_path.unlink()
```
*(supports: the session hook sweeps files and drops the database; it never removes the staging root)*

### TST-005 — [LOW] — CONFIRMED (counts re-derived)

**Anchor:** `docs/06-backend/testing.md::"139 test modules"` resolves in the `Test Structure`
paragraph. **Disambiguator:** `139 test modules` occurs inside the primary anchor. **Checked:**
ran; the census was re-executed.

**Re-derived:** the tree holds `158` `test_*.py` files — root `101`,
`tests/dashboard_packages/` `55`, `tests/api/` `1`, `tests/core/` `1` — against the document's
`139` (`94/43/1/1`). The eight root modules the input names are absent from the document: each
of `test_dashboard_deletion_retention`, `test_dependency_scan`,
`test_makefile_dev_env_guard`, `test_makefile_test_shadow`,
`test_makefile_worktree_isolation`, `test_makefile_worktree_provisioning`,
`test_managed_import_env` and `test_nginx_edge_listener` returns zero occurrences.

**Band:** LOW retained: self-description with no runtime consequence; nothing in the suite reads
the count.

**Disposition:** confirmed as a documentation defect; the code is correct and the documentation
is stale (`DOC-UPDATE`). The input's decision not to add a count assertion is accepted: a fixed
total fails on every added module, which is the brittle text-subject pattern phase 09 warns
about. This is the one `Verify:` value that does not use either template form; it is justified
by the phase file and is recorded, not corrected.

```text
> (Get-ChildItem tests -Recurse -Filter test_*.py).Count
total: 158
root: 101
dp: 55
api: 1
core: 1

modules present in the tree but absent from docs/06-backend/testing.md:
test_dashboard_deletion_retention : 0
test_dependency_scan              : 0
test_makefile_dev_env_guard       : 0
test_makefile_test_shadow         : 0
test_makefile_worktree_isolation  : 0
test_makefile_worktree_provisioning : 0
test_managed_import_env           : 0
test_nginx_edge_listener          : 0
```
*(supports: the stated 139-module inventory is 19 modules short of the current 158-module tree)*

### TST-006 — [LOW] — CONFIRMED

**Anchor:** `tests/conftest.py::_auto_mock_redis` resolves. **Disambiguator:** `pass-through`
occurs inside the primary fixture's docstring. **Checked:** static.

**Re-derived:** `_get_original_auth_init()` runs before the patch and memoises the pre-patch
function in a module global. `strict_redis` obtains the original from that same accessor and
patches the module attribute with it; it never reads `AuthService.__init__` to recover the
original. The `patched_init` installed by the autouse fixture calls the captured original and is
behaviourally identical, so it protects nothing while replacing the initialiser with a distinct
function object for the whole suite. The opt-in `mock_redis` fixture carries the same redundant
patch.

**Band:** LOW retained: test-layer self-description contradicted by the code, with no behavioural
divergence today.

**Disposition:** confirmed; the removal is executable, and the input's rollout note names the
tests that must stay green. If a patch target must remain resolvable for a future fixture, that
target should be named and asserted, as the input's fix already allows.

```text
tests/conftest.py
637:    _ = _get_original_auth_init()
...
658:    original_init = _get_original_auth_init()
660:    def patched_init(self, *args, **kwargs):
661:        original_init(self, *args, **kwargs)
663:    monkeypatch.setattr(auth_service_module.AuthService, "__init__", patched_init)
...
728:    original_init = _get_original_auth_init()
729:    monkeypatch.setattr(auth_service_module.AuthService, "__init__", original_init)
```
*(supports: the capture precedes the patch; `strict_redis` restores from the capture, not the module attribute)*

### TST-007 — [LOW] — CONFIRMED

**Anchor:** `tests/conftest.py::test_user` resolves. **Disambiguator:** `role="admin"` occurs
inside the primary fixture. **Checked:** static.

**Re-derived:** the shared identity fixture creates the authenticated user with the bare literal
`role="admin"`, while `tests/dashboard_packages/conftest.py::managed_query_env` uses
`UserRole.ADMIN`. `tests/test_rate_limiting.py` carries exactly seven `role="viewer"` literals.
`UserRole` is the production `StrEnum`, and the persistence column is the PostgreSQL `user_role`
enum (`admin`, `editor`, `viewer`), so a drifted literal fails at insert rather than silently
assigning the wrong role. The admin bypass the input names exists in
`mkobi/core/permissions.py::_check_access_with_session`.

**Band:** LOW retained: hygiene with no runtime consequence today. The admin default is
deliberate, and non-admin access decisions are exercised elsewhere (for example
`tests/test_permissions.py`, `tests/test_data_endpoint.py`), so this finding is not a HIGH-grade
"unobserved decision" claim and does not assert one.

**Disposition:** confirmed; the literal-to-enum change is executable and is the test-layer copy
of the vocabulary concern filed as `QLT-005` in phase 08, which is validated and confirmed. This
finding is a cross-reference to that vocabulary, not a duplicate of its production-side fix.

```text
tests/conftest.py
928:        role="admin",

tests/dashboard_packages/conftest.py
55:            password_hash="unused", role=UserRole.ADMIN,

tests/test_rate_limiting.py
role="viewer" sites: 29, 164, 247, 324, 382, 435, 491   (seven)

src/mkobi/models/enums.py
11:class UserRole(StrEnum):
14:    ADMIN = "admin"
15:    EDITOR = "editor"
16:    VIEWER = "viewer"
```
*(supports: one closed vocabulary spelled as a literal by the shared identity fixture)*

## Validation-Level Findings

### VAL-09-001 — [LOW] `TST-008`'s skip-split and CI claims are not backed by a pasted fence

**Observation:** the shared template's fourth gate requires every "we ran X" claim to carry its
output in the fence below it. `TST-008` asserts the per-module skip split (`14/24/31/15`) in
`Repro` step 2 and the CI search result in `Repro` step 3, but its single evidence fence shows
only the run summary and one `SKIPPED` line. The claims are true — this validation re-derived the
`84` total and the `14/24/31/15` split, and confirmed that `.github/workflows/` contains no
`pytest` invocation — so the defect is presentational, not substantive.

**Band:** LOW: a template mandate unmet with no remediation consequence; no audited finding is
displaced.

**Disposition:** recorded, not repaired. The raw report must not be edited. If the report is
reused as evidence, the missing `rg` and per-module `--collect-only` outputs should be appended
to its Appendix.

## Rejected and Merged Findings

**Rejected:** none. **Merged:** none. No two findings share a root cause; `TST-002` and `TST-003`
both touch the `addopts`/entry-point surface but describe independent defects (a missing
measurement switch versus a crash that only occurs with a switch). The seam check found zero
findings outside the input's own declared scope: all eight fall inside the harness, configuration,
entry-point, CI, test-layer reference or shipped-fixture surfaces the `Scope` paragraph names.

## Cross-Finding Analysis

- **Namespace:** phase 09 declares `TST-`; the raw report mints `TST-001`–`TST-008`, contiguous
  and sorted by band. No other phase declares `TST-` (all sixteen prefixes checked: `TOPO`,
  `CFG`, `TXN`, `AUTH`, `DP`, `ART`, `EXT`, `QLT`, `TST`, `OPS`, `PERF`, `AUTZ`, `FE`, `MIG`,
  `SEC`, `CHT`). No in-source `TST-` marker exists in the working tree, so there is no provenance
  to migrate or retire. The compound form is unresolved by construction: the shared template
  enumerates no prefixes and its front matter carries only the phase value.
- **Cross-phase ownership:** `TST-002` is the coverage-floor observation phase 08 explicitly
  recorded and did not file; 09 owns it. `TST-001`'s accepted-risk statement is owned by phase 04
  (`AUTH-011` is about the retrieval handle in the access log, a different subject); 09 records
  only that the test layer cannot observe the lifetime. `TST-003`'s `postgres:19` pin is phase
  10's; 09 records only that the test layer crashes. `TST-007` cross-references `QLT-005`
  (validated, confirmed) for the production vocabulary. No opposite conclusions about one
  subject were found.
- **Shared angles:** phase 09 binds the vacuous-control angle in its gate block, in the
  gate-and-suite form ("what it is configured to examine and what it actually examined"). The
  binding preserves the definition's three questions: existence (loaded or not), declared scope
  (configured to examine), and actual examination (what it examined). The phase does not bind the
  cross-resource side-effect angle, whose live instance belongs to another phase; that absence is
  not a defect. One control is green over zero items and is named as such: the local `test`
  coverage measure examines no source at all (`TST-002`).
- **Template:** all seven front-matter fields are present and honest (`report_status` is `draft`,
  `code_ref` matches HEAD). All eight findings carry the eleven per-finding fields; none is
  omitted or renamed. One `Verify:` value (`TST-005`) uses the phase-justified "no new test"
  form rather than either template form; it is recorded, not corrected. One evidence-fence gap is
  `VAL-09-001`.
- **Grade against the rubric:** all eight bands reproduce against phase 09's taxonomy; no
  re-grade is applied. `TST-001` HIGH (stand-in for the decision; CRITICAL considered), `TST-008`
  HIGH (check that can never stop a change), `TST-002` MEDIUM (local report, merge gate enforces),
  `TST-003` MEDIUM (bounded crash), `TST-004` MEDIUM (unbounded carried-forward resource), and
  the three LOWs match the self-description/hygiene clause.

## Fix Order and Roadmap

The input's order is executable and is retained with two corrections.

- **Dependencies:** `TST-002` before `TST-003` only for review locality (same `addopts` surface);
  neither blocks the other. `TST-008` before `TST-005` (the reference should name the lane the
  four modules run in). `TST-004` beside `TST-003` (cleanup must run on the same death path).
  `TST-007` before any new non-admin assertion through `authenticated_client`. `TST-001`'s double
  change must land with its two new lifetime tests, never before them.
- **Correction 1:** `TST-001`'s new tests must cover both lifetimes — the temporary-password TTL
  and the limiter window — and must not lengthen a TTL to stay green. The double must record
  absolute deadlines from `set`/`setex`/`expire` and have `get`/`exists`/`ttl` honour them.
- **Correction 2:** `TST-008`'s fix must be a host lane. Installing `pwsh` in `test-app` is
  insufficient by itself: `test_makefile_worktree_*` bind to a real repository and the image does
  not mount one. The CI runner already carries `pwsh` and `git`, so the host step is the shortest
  executable path.
- **Merge candidates:** none. **Conflicting evidence:** none.

## Rollout Safety

| Finding | What the fix disturbs | What must stay green |
|---|---|---|
| TST-001 | Every seed that calls `set(..., ex=...)`; the app-level `TempPasswordStore` fixture and the limiter bucket arithmetic | `tests/api/test_temp_password_retrieval.py`, `tests/core/test_temp_password_store.py`, `tests/test_rate_limiting.py`, `tests/test_auth.py` |
| TST-008 | CI time and the host-only checkout assumption | The four `test_makefile_*` modules on the host; `test-all` in the container unchanged |
| TST-002 | Local gate runtime; partial selections will fail a whole-suite floor if `--cov` is added naively | `test-fast` (already `--no-cov`), `test-all`, `tests/test_time_utils.py` |
| TST-003 | The locked `asyncpg`/PostgreSQL pair | `tests/test_starter*.py`, `tests/test_migration_lock.py`, the real-broker lane |
| TST-004 | Session teardown and concurrent-run isolation | `tests/test_file_cleanup.py`, `tests/test_config.py::test_rejects_sibling_with_matching_prefix`, `tests/test_config.py::test_rejects_symlink_to_unowned_directory` |
| TST-005 | Documentation only | The counting command after the edit |
| TST-006 | Any fixture that recovers `AuthService.__init__` from the module attribute | `tests/test_client_errors.py`, `tests/test_rate_limiting.py`, `tests/test_revocation_store_outage.py` |
| TST-007 | Fixture-created user inserts | `tests/test_deps.py`, `tests/test_upload_api.py`, `tests/test_permissions.py` |

## Execution Validation

All eight findings are execution-ready: each `Fix:` names a target symbol or entry point, and
each `Verify:` names a new test or the phase-justified re-count. Two conditions are mandatory
before execution: `TST-001`'s tests and double change are one unit, and `TST-003`'s remediation is
a mitigation until a root cause is instrumented — pinning the pair and adding the regression test
is safe, but it does not prove the crash is gone. `TST-005` is documentation-only and cannot
regress runtime behaviour. `TST-008` must be executed on a host with `pwsh` and `git`; the
container cannot validate its own fix.

## Warnings

- Three supporting observations were not re-derived and must not be cited as independent
  evidence: `TST-002`'s `56%`/`85.55%`, `TST-004`'s `971`-directory census, and `TST-008`'s
  `106`-skip total. Each finding's defect is confirmed without them.
- The phase-99 output contract names `.ai/audit/templates/audit-findings.md`; that path does not
  resolve in this checkpoint. The report was written against the path the task supplied,
  `.codex/templates/audit-findings.md`. Recorded, not repaired.
- `TST-008`'s primary anchors are reason-string tokens (`"pwsh is required ..."`). They resolve
  today and are the only stable handle for a module-level `pytestmark`, but a wording change
  would break them; a module or `pytestmark` symbol would be the durable anchor if the template
  is revised.
- `TST-005`'s `Verify:` is the only value not in either template form. It is justified by phase
  09's own warning against count assertions and is recorded, not corrected.

## Required Fixes

No audited finding requires correction before remediation. The only audit-output correction is
`VAL-09-001` (append the missing fences if the raw report is reused as evidence); it changes no
verdict. The raw findings report is not edited by this validation.

## Advisory Recommendations

- Keep one coverage threshold and one measurement site when remediating `TST-002`; a second
  literal is what made the dead copy invisible.
- When remediating `TST-004`, make the staging root's removal owner-bound rather than
  age-bound, and log the root at session start so a killed run is attributable.
- Re-run the complete `test-all` after `TST-008`'s host lane is added; the `84`-case figure is
  confirmed, but the total skip inventory should be re-read from that run.

## Appendices

### Appendix A — Reproductions performed by this validation

```text
1. TST-003 (crash):
   .\Makefile.ps1 test-select tests/test_deps.py -q --cov=mkobi.api.deps
   -> Fatal Python error: Segmentation fault, asyncpg _create_ssl_connection
      via starter.recreate_test_database and conftest.setup_test_database
   .\Makefile.ps1 test-select tests/test_deps.py -q --no-cov
   -> 27 passed in 7.66s

2. TST-002 (canonical invocation):
   uv run --no-sync pytest tests/test_time_utils.py -q
   -> 24 passed in 0.36s, exit 0, no coverage table

3. TST-008 (collection in the test-app image):
   .\Makefile.ps1 test-select <four makefile modules> -o addopts= --collect-only -q
   -> 84 collected; 14 / 24 / 31 / 15 per module

4. TST-005 (census):
   Get-ChildItem tests -Recurse -Filter test_*.py
   -> 158 total; 101 root / 55 dp / 1 api / 1 core
   -> all eight named root modules: 0 occurrences in docs/06-backend/testing.md
```

### Appendix B — Coverage ledger (residual footer)

| Phase-99 block | Items examined | Result |
|---|---|---|
| 1. Claim re-derived from the executing path | 8 findings, 18 anchors, 8 disambiguators | 18/18 anchors resolve; 8/8 claims re-derived; `TST-001`'s asserted attribution corrected |
| 2. Vacuous-control angle and bindings | pytest, the coverage measure, the CI suite lane, the four skip guards, the session hooks | 5 controls; one green over zero items (`test` coverage, `TST-002`); phase 09's binding keeps the three questions |
| 3. Grade against the audited rubric | 8 findings against 4 bands | 8/8 bands reproduce; 0 re-grades; `TST-001` CRITICAL considered and rejected |
| 4. Which side moves | 8 findings; specification/documentation corpus | `TST-005` is `DOC-UPDATE`; the other seven are code/test-layer defects; 0 re-typed, 0 merged |
| 5. Recommendation executable | 8 fixes and 8 verify targets | 8/8 targets resolve; `TST-003` is a mitigation; `TST-005`'s no-new-test is justified |
| 6. Cross-phase conflict, ownership, seam | 8 findings vs 16 raw and 8 validated sibling reports | 0 conflicts; 4 cross-references (`TST-001`→04, `TST-002`→08, `TST-003`→10, `TST-007`→`QLT-005`); 0 seam defects |
| 7. Finding-ID namespace | 1 prefix, 8 IDs, 16 phase prefixes, in-source markers | `TST-` unique; `TST-001`–`008` contiguous; 0 in-source markers; no collision |
| 8. Shared findings template | 7 front-matter fields, 11 per-finding fields × 8, 1 empty-state rule | fields present; 1 `Verify:` form deviation (`TST-005`); 1 fence gap (`VAL-09-001`) |
| 9. Input rests on its declared blocks | 8 findings | 8/8 map to declared blocks (2, 3, 5, 6, 7, 8, 9); 0 findings from an unnamed angle |
| 10. Validated report as an artefact | 8 verdicts, 1 tally, 8 preserved IDs, 1 `VAL-` item | tally matches; IDs preserved; `VAL-` kept in its own section |
| 11. Shared angles | vacuous-control definition, cross-resource side-effect definition | vacuous-control bound once by 09 in the gate form; side-effect angle not bound by 09 (no finding) |

### Appendix C — Unsettled claims and limits

| Item | Reason | Effect on the verdict |
|---|---|---|
| `TST-002` `56%` / `85.55%` percentages | full run and a coverage-enabled selection were not needed to confirm the mechanism; the full run was not re-executed | none; the mechanism and the missing local measurement are confirmed |
| `TST-004` `971`-directory census | host TEMP enumeration was denied by the environment | none; the ownership defect is confirmed from the executing path |
| `TST-008` `106` total skips / `3844 passed` | the 19-minute full suite was not re-executed | none; the `84` figure was re-derived exactly |
| `TST-001` scratch-plugin inversion | not re-run; both doubles and the shipped assertions were read | none; the inversion conclusion follows from the code |

**Unsettled findings:** 0. **Not substantiated:** 0. **Rejected:** 0. **Merged:** 0.
**Re-graded:** 0. **Confirmed:** 8 (one with a recorded attribution adjustment).
