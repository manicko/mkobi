# Plan 85 — Multi-task batch 210 / 216 / 233 / 234 / 248 / 249 / 250 / 251 / 252

**Status:** batch execution complete. See the [integrated Codex review](#codex-review-of-the-integrated-batch) for the current dispositions and the [roadmap](codex/theiss-roadmap.md#release-dependencies) for open dependencies.

**Batch id:** 85 · **Date:** 2026-12-05

**Repository / revision:** `C:\py_dev\mkobi\.worktrees\eager-moon` (git worktree) · branch `worktree/mkobi-eager-moon-b15a2c2e` · base `d3723f687b77021dd6ed8ee100fcfa2562114f52` · working tree clean at plan time.

**Working tree = eager-moon only.** Sibling worktrees exist and are out of scope: `C:\py_dev\mkobi` (main, `feat/react`, shared dev stack), `calm-falcon`, `kind-engine`, `nimble-harbor`, `shiny-island`, and a shadow checkout under `worktree-pool`. Never `git add -A`; stage explicit paths.

**Evidence base (read by path, never copied):**

| Source | Used for |
| --- | --- |
| `.ai/tmp/audit-210-252-batch.md` | facts, dependency graph, per-task classification, blockers (§A–§E) |
| `.ai/tmp/research-248-251-ci-design.md` | CI design for 248 / 234 / 251 (job topology, action versions, lane wiring, local recipes, R1–R17) |
| `.ai/tmp/research-250-pdf-refusal.md` | 250 root cause, reproduction design, fix boundaries, acceptance ceiling |
| Task YAMLs `.ai/tasks/todo/{210,216,233,234,248,249,250,251,252}-*.yaml` | contracts and acceptance criteria |

**Marking:** **[S]** specified by task/acceptance · **[B]** evidenced in audit/research with path · **[D#]** Tech Lead decision, binding · **[A]** planning assumption.

---

## 1. Selected batch

| id | type | state | complexity | risk | owner | order | status | acceptance gate | evidence path |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 249 | implementation | pending, unblocked | medium | medium | DeepSeek (Codex verifies) | 1 (T1) | pending | Frozen install resolves `polars==2.2.0`; scoped checks green; managed replay meets 239 output + resource criteria; receipt names revision, image, lock, fixture, rollback | `.ai/research/249-polars-2-2-0-adoption.md` [D4] |
| 248 | implementation | pending, unblocked | complex | medium/high | DeepSeek (Codex verifies) | 2 (T2) | pending | Workflow syntax validates + command mapping exercised locally with platform gaps reported; backend suite runs explicitly; failing command fails the check and cleanup still runs; handoff lists check names, runner prerequisites, pilot criteria | `.github/workflows/ci.yml` + docs section; local receipts in the handoff |
| 234 | implementation | blocked by 248 | simple | low/medium | DeepSeek (Codex verifies) | 3 (T3) | blocked→pending after T2 | Both config lanes run; one drift refusal + one missing-prerequisite failure demonstrated; 248 base checks/permissions preserved; outcomes visible on fail/unavailable | `.github/workflows/ci.yml` + docs subsection |
| 251 | implementation | pending, unblocked | complex | medium | DeepSeek (Codex verifies) | 4 (T4) | pending | YAML validates; attributable baseline, unavailable case, proposal report executed locally; scanner error never clean; handoff lists names, schedules, ownership, hosted receipts | `.github/workflows/dependency-maintenance.yml` + docs subsection |
| 250 | implementation | pending, unblocked | complex | high | DeepSeek (Codex verifies live) | 5 (T5) | pending | Boundary isolated + focused regression + fix; PDF/PNG artifact acceptance is Codex-owned; close gate below | `.ai/research/250-managed-dashboard-pdf-export.md` [D4] |
| 210 | verification | blocked | complex | high | Codex + maintainer | — | **blocked** | Hosted passing + deliberate failing pilot on one SHA; required names; read-only PR permissions | `.ai/plans/codex/78-dependency-upgrade-roadmap.md` |
| 216 | verification | blocked (soft) | complex | high | Codex | — | **blocked** | 215 behaviour verified through tests + populated browser fixture; matched three-sample timing campaign | `.ai/research/216-theiss-dashboard-read-and-filter-verification.md` |
| 233 | verification | blocked | complex | high | Codex | — | **blocked** | Release-shaped 500-upload parity with admission-window budget; 501 no-write; rollback evidence | `.ai/plans/codex/79-configurable-limits-and-api-contracts.md#merged-candidate-validation` |
| 252 | implementation | blocked | complex | high | DeepSeek prepares / maintainer runs | — | **blocked** | Hosted digests tie build, scan, smoke, config checks; mismatch/unavailable blocks; previous digests + rollback proven | `.github/workflows/release-qualification.yml` (not authored this session) |

**Executable set (this session):** 249 → 248 → 234 → 251 → 250. Rationale: settle the Python lock before 248/252 freeze it; `ci.yml` has one owner at a time (248 → 234); the shared docs file is serialized; 250 is disjoint frontend.

---

## 2. Dependency graph and enforced serialization

```
208 ─┬─> 251                231 ─┐
209 ─┘                           ├─> 234 ─┐
248 ─────────────────────────────┘        ├─> 210 ─> 252
248 ──────────────────────────────────────┘        (252 also depends on 208)

220 ─┐
231 ─┼─> 233        214 ─┐
238 ─┘                    ├─> 216
                    215 ─┘
239 ─> 249          237 ─> 250 ─> (243, in done/, blocked_by 250)
```

No cycles, no missing prerequisite. Metadata defects (audit §E) do not change the executable set: 214 is `pending` inside `done/` (content complete, gate never closed); 243 is `blocked` inside `done/`; 216/233 carry `status: blocked` with `blocked_by: []`.

**Enforced serialization (hard):**

| Shared artefact | Writers | Rule |
| --- | --- | --- |
| `.github/workflows/ci.yml` | 248, 234 | strictly 248 then 234; one writer at a time; 234 never restructures 248's jobs |
| `docs/10-deployment/dependency-maintenance.md` | 248, 234, 251 (252 reserved) | append-only, serial 248 → 234 → 251; 252's section is **not** authored this session [D5] |
| `pyproject.toml` + `uv.lock` | 249 only | no other task touches the Python lock; 248/234 receipts are re-validated after 249 |
| `.ai/research/238-242-toolchain-qualification.md` | none of the five | closed source; 249 and 250 write **new** receipts [D4] |
| `frontend/package-lock.json` | none of the five expected | 250 must not change the frontend lock; if it does, stop and escalate |

**Execution split inside `ci.yml`:** 248 creates `ci-static-and-frontend` and `ci-backend-tests`; 234 creates `ci-config` wholesale. A placeholder config job would be a trivially-green required check; both commits land before the pilot, so there is no exposure window. Final state matches [D1] exactly.

---

## 3. T1 · 249 — Adopt the qualified Polars 2.2.0 pin

### Objective
Tighten the Python input constraint to the exact qualified candidate and regenerate the frozen lock with the pinned resolver, without touching any other dependency.

### Units to create or edit
| Unit | Change |
| --- | --- |
| `pyproject.toml` — `[project].dependencies` Polars entry | `"polars>=0.20.16"` → `"polars==2.2.0"` (exact pin) [D4] |
| `uv.lock` | regenerate with **uv 0.11.16**; expect `polars 2.2.0` + `polars-runtime-32 2.2.0` and no other package movement |
| `.ai/research/249-polars-2-2-0-adoption.md` | **new** receipt [D4]; never append to `238-242-toolchain-qualification.md` |
| `tests/test_dependency_pins.py` (optional, recommended) | 1 guard: `import polars; assert polars.__version__ == "2.2.0"` |

### Constraints
- 249 is the only writer of `pyproject.toml` / `uv.lock`. No independent dependency upgrades, no import-path changes, no loader edits (retired in 239).
- Regenerate with uv **0.11.16**: `docker run --rm -v "${PWD}:/repo" -w /repo ghcr.io/astral-sh/uv:0.11.16 uv lock` (or an equivalent pinned binary). The host has uv **0.11.28**; a universal lock from a different resolver can churn unrelated entries — inspect the whole diff and reject unrelated movement.
- Keep `polars-runtime-32==2.2.0` platform entries (`win_amd64`, `manylinux_2_17_x86_64`) and the `py3-none-any` top-level wheel; justify any other runtime entry in the receipt.
- No secrets; no registry writes; frozen installs only (`uv sync --frozen`).
- Do not run a 35-member replay (239 constraint). Only the `_18`/`_19` pair.
- Isolated Compose project only — see below.

### Tests first (expected pre-fix failure)
1. **Resolver contract (red before the fix):** apply the `polars==2.2.0` constraint **without** regenerating the lock, then run `uv sync --frozen`. It must fail because the lock still resolves 1.41.2 ("lockfile needs update"). Record the verbatim error as the pre-change red.
2. **Scoped suites (run in `test-app`, after lock regen):**
   - `tests/test_data_csv_loader.py` (host-runnable: 51 pass at baseline)
   - `tests/test_data_worker.py` (needs PG/Redis; host shows 13 connection-refused errors)
   - `tests/dashboard_packages/test_theiss_preprocessing.py` (host-runnable: 26 pass)
   - `tests/dashboard_packages/test_batch_preparation.py` (needs PG/Redis for 2 cases)
   The host cannot import `magic` (`src/mkobi/services/file_processing.py:11`), so the authoritative run is inside the container:
   `docker compose -p mkobi-test-eager-moon-b15a2c2e -f docker/docker-compose.test.yml run --rm --no-deps -e COVERAGE_FILE=/tmp/.coverage test-app pytest -o cache_dir=/tmp/pytest_cache <paths>`
3. Run the same scoped set on the **previous** lock first (baseline), then on the new lock; both must be green. A 2.2.0-only failure is a candidate defect, not a test to weaken.

### Managed replay (serial measurement slot)
- **Fixture, absolute host paths (verified present):**
  - `C:\py_dev\mkobi\data\tmp_uploads\theiss\data\data_table_20261023-114606_18.csv.gz` — SHA-256 `5BF0F7C377767C1D4982412C07899DBBB9A95872A7F28C03F353B2199C63D5F2`, 10,079,750 B
  - `C:\py_dev\mkobi\data\tmp_uploads\theiss\data\data_table_20261023-114606_19.csv.gz` — SHA-256 `38ADD8E083EB27E6B4A77E069FD6244BA137847834C9552C1FE93945F32C426A`, 9,470,501 B
  - Verify both hashes **before** staging into the owned test environment; record the verification command output in the receipt.
- **Isolated project (do not disturb the shared dev stack):** this worktree is an isolated worktree; `pwsh -File ./Makefile.ps1 stack-info` reports projects `mkobi-eager-moon-b15a2c2e` / `mkobi-test-eager-moon-b15a2c2e`, image tag `local-mkobi-eager-moon-b15a2c2e`, ports app 27422 / db 27423 / frontend 27424 / test-db 27425 / test-redis 27426 / test-app 27427. Never use `mkobi` / `mkobi-test`, never stop, rebuild or reuse the healthy shared dev stack, and do not touch sibling stacks.
- **Limits:** B07 overlay `docker/docker-compose.b07.override.yml` — worker `mem_limit == memswap_limit == 5368709120` (5 GiB, no swap), 4 CPU, `MANAGED_BATCH__MAX_MEMBERS=35`, 2400 s job timeout. Report peak worker memory against the **5 GiB cap** (`WORKER_MEMORY_BYTES=5368709120`) from inside the container (`cgroup.memory.peak` / `VmHWM`), plus wall time and any spill observation.
- **Comparison:** audit outputs for counts, exact keys, coverage/diagnostics, publication state. Reuse the 239 baseline only where conditions match: 571,683 aggregate rows; 102.961 s on 1.41.2 vs 80.228 s on 2.2.0; max relative difference 5.7e-16; tolerance is the existing float tolerance (187 A/A `2.84e-14`; harness `math.isclose(rel_tol=…, abs_tol=1e-9)`). The receipt must **name the tolerance applied** and label the reused baseline as "Recorded", not "Measured".
- **Interpreter identity (must be stated in the receipt):** authoritative run is the container `python:3.12`; worktree `.venv` is 3.13.14; host is 3.14.0. `polars 2.2.0` is `py3-none-any` with a `polars-runtime-32 2.2.0` `cp311-abi3` wheel set, so all three interpreters are valid — but only one may be quoted as the measured one.
- **Slot:** one serial slot, one run, no parallel import/measurement work (216/233 also need such slots).

### Acceptance gates (verbatim from the task)
1. Frozen install resolves Polars 2.2.0 and the scoped checks are green.
2. The managed replay meets the 239 output and resource criteria.
3. The receipt identifies the revision, image, lock, fixture and rollback.

### Local-only vs hosted-only evidence
Local only: frozen install, scoped suites, replay, memory, rollback. No hosted action; no registry access. Codex reviews lock scope and published-output evidence after the run.

### Rollback
Revert the single commit (`git revert <sha>`), or restore `pyproject.toml` + `uv.lock` from the parent commit, then `uv sync --frozen`. The receipt records the pre-change `uv.lock` SHA-256 and the previous manifest constraint verbatim.

### Known risks
uv 0.11.28 host churn; loose-constraint drift if the pin is written as a range; replay contention with 216/233; the 239 candidate is "Recorded", not measured — this task is the first measured 2.2.0 run.

### Handoff
Deliver: lock diff (full), scoped-suite results per file, replay table (counts, keys, coverage, tolerance, wall time, peak memory), rollback command, interpreter identity. Label every number local.

---

## 4. T2 · 248 — Prepare the GitHub Actions pull request workflow

### Objective
Create the initial unprivileged `pull_request` workflow from the repository's existing targets and locked dependencies, plus its documentation section. Repository changes and local validation only; the maintainer publishes and runs the pilot (210).

### Units to create or edit
| Unit | Change |
| --- | --- |
| `.github/workflows/ci.yml` | **create** (`.github/` does not exist) |
| `docs/10-deployment/dependency-maintenance.md` | append `## Hosted continuous integration` (+ its subsections) at end of file, after the `### Gaps and unverified behaviour` table and its closing paragraph |

### Job shape (final state per [D1]; this task authors two of three)
- `ci-static-and-frontend` — `lint`, `typecheck`, `fe-lint`, `fe-test`, `fe-build`, plus a frontend dependency install and the `.env` provision step.
- `ci-backend-tests` — `test-up`, build `test-app`/`test-migrate` from the checkout, explicit `test-migrate` upgrade, `migration-check`, explicit `test-all`, teardown.
- `ci-config` — **not** authored here; 234 creates it.
- Exactly one Compose project per job: `mkobi` (dev/tools) or `mkobi-test` (test stack). Non-isolated CI clone → `Isolated = false` → `mkobi` / `mkobi-test`; `config_check.py --contracts` hard-codes `-p mkobi-test`, so keep that name.
- No workflow-wide `paths:` filters [D1]. Stable name rendering: GitHub shows `<workflow> / <job name>`; the authoritative job names are `ci-static-and-frontend`, `ci-backend-tests`, `ci-config`. Record the rendered name observed in pilot 210 in the docs; do not rename.

### Required steps (why each exists)
- Toolchain contract as the first step after setup actions, failing the job on any mismatch [D2]: `UV_VERSION=0.11.16`, `NODE_VERSION=24.23.0`, `NPM_VERSION=11.21.3`, `PYTHON_VERSION=3.12`, `UV_PYTHON=3.12`; assert `uv --version`, `node --version`, `npm --version`, `pwsh >= 7`.
- `cp .env.example .env` — `Assert-DevEnv` hard-fails on a missing `.env` on the non-isolated path (placeholders only warn).
- `npm --prefix frontend ci` at both lock boundaries before frontend gates.
- Explicit `docker compose -p mkobi-test -f docker/docker-compose.test.yml run --rm test-migrate` **before** `migration-check`; `alembic check` does not migrate `bidb_test` on a non-isolated clone.
- Explicit `test-all` step with `if: always()` (the suite lives in `test-app`; `check` deliberately excludes it).
- Teardown `if: always()` with `down -v --remove-orphans` for every project the job touched; the dev `down` needs `--env-file .env` and `|| true`.
- Action pinning [D2]: SHAs with version comments for `actions/checkout@v5.1.0`, `astral-sh/setup-uv@v10.4.2`, `actions/setup-node@v7.2.0`. `setup-uv` has **no `v10` major tag**; resolve and re-verify the exact-version tag SHA (`git ls-remote https://github.com/astral-sh/setup-uv refs/tags/v10.4.2`) at execution; the research SHAs are major-tag refs and must not be copied blindly.

### Constraints
- `permissions: contents: read`; `persist-credentials: false`; `pull_request` for code under test; no secrets, no write scopes, no `GH_READ_TOKEN`.
- Do not edit `Makefile.ps1`, `.env.example`, Dockerfiles, Compose files, or provisioning owned by 246/247.
- Caching: `setup-uv` and `setup-node` package caches only; never cache `.venv` or `frontend/node_modules` (Makefile init stamps are content hashes).
- Cleanup scoped to the job's own projects; no `trap`-as-primary teardown.

### Tests first (expected pre-fix failure)
- Validation harness **first**: `docker run --rm -v "${PWD}:/repo" -w /repo rhysd/actionlint:1.7.12` and `uvx check-jsonschema --schemafile https://json.schemastore.org/github-workflow.json .github/workflows/ci.yml` — both fail while the file does not exist; keep that output as the red.
- PyYAML parse (repo dependency): `uv run --no-sync python -c "import sys,yaml;[yaml.safe_load(open(p,encoding='utf-8')) for p in sys.argv[1:]]" .github/workflows/ci.yml`.
- Compose model: `docker compose -f docker/docker-compose.test.yml config --quiet` and `docker compose -f docker/docker-compose.yml -f docker/docker-compose.override.yml --env-file .env config --quiet`.
- Command mapping: run every mapped `run:` command locally that the host can host (`lint`, `typecheck`, `fe-lint`, `fe-test`, `fe-build`, `migration-check`, `test-all` in `test-app`, `uv-sync`, `fe-install`); record each command and result.

### Acceptance gates (verbatim)
1. Workflow syntax validates and its command mapping is exercised locally as far as the environment allows. Report each command and its result, including any platform-specific gap that needs the hosted pilot.
2. The workflow runs the backend test suite explicitly because check does not include it. A failed command yields a failing check and cleanup still runs. The maintainer handoff lists stable check names, runner prerequisites and the hosted passing/failing pilot criteria. Local evidence is labeled local.

### Local-only vs hosted-only evidence
Local: schema/actionlint/YAML/compose config, command mapping, `.env` + migration ordering proof, permission/pinning inspection. Hosted-only: `ubuntu-24.04` path/lock/mount and uid behaviour, `up --wait` vs registry pulls, cache restore, SHA/tag resolution, check-run names in branch protection, schedule, artifact quotas.

### Known risks
`migration-check` false red if the upgrade step is dropped; lint/typecheck red on missing `.env`; `setup-uv` 404 if a major tag is used; suite duration/coverage (`--cov-fail-under=65`, no `-n`); Linux-vs-PowerShell drift.

### Handoff
Deliver: the local diff, the check-name list, runner prerequisites, the hosted passing/failing pilot script, and a labelled local evidence table. Explicitly state which gates were not executable here.

---

## 5. T3 · 234 — Add configuration and contract checks to the PR workflow

### Objective
Extend the workflow locally with the two configuration lanes and the synthetic rendered check, as visible required outcomes, before the single hosted pilot.

### Units to create or edit
| Unit | Change |
| --- | --- |
| `.github/workflows/ci.yml` | add job `ci-config` (toolchain assert, `uv-sync`, `fe-install`, build `test-app`, offline lane, contracts lane, rendered check, teardown) |
| `docs/10-deployment/dependency-maintenance.md` | append `### Configuration and contract lanes` under 248's block (append-only) |

### Constraints
- Preserve 248's jobs, permissions, no-path-filter rule and teardown pattern.
- `--offline` and `--contracts` are mutually exclusive → two steps, both `if: always()` after the first.
- `fe-install` (`npm ci`) is a prerequisite, not a convenience: without `frontend/node_modules` the contracts lane reports `contracts.typescript-projection` unavailable → exit 2.
- `verify_deployment_config.py rendered` uses its own `mkobi-config-verify` project; do not point it at `mkobi` or `mkobi-test`.
- No `.env` needed in this job (not in `$EnvDependentTargets`; the rendered verifier supplies synthetic interpolation and scrubs `COMPOSE_*`).
- Exit contract 0/1/2/3 with precedence 2→1→0; no `continue-on-error`, no `|| true`, no gating that can hide an unavailable result.

### Tests first (expected pre-fix failure)
- Both lanes must be green before the edit: `pwsh -File ./Makefile.ps1 config-check --offline` (7/7, exit 0) and `--contracts` (3/3, exit 0, Docker engine 29.9.2).
- **Drift refusal (intended red, exit 1):** materialise a read-only copy (`git archive HEAD | tar -x -C .ai/tmp/drift-copy`), alter one guarded projection, run `uv run --no-sync python .ai/tools/config_check.py --offline --root .ai/tmp/drift-copy`; expect `offline (exit 1)` with the failing check id named. No checkout file is touched.
- **Unavailable (intended red, exit 2):** `DOCKER_HOST=npipe:////./pipe/does-not-exist` (Windows) with `--contracts`; expect `contracts.docker-engine` unavailable and exit 2 — proving unavailable is never clean.
- After adding the job: actionlint + schema validation must still pass.

### Acceptance gates (verbatim)
1. Validate local workflow syntax and run both configuration check modes. Independently demonstrate one drift refusal and document how a missing required prerequisite fails the job. Record local evidence for task 210 and give the maintainer the expected check names and pilot steps.
2. Preserve 248's base checks and read-only workflow permissions. Checkout credentials stay unpersisted. Required outcomes remain visible when the check fails or is unavailable. The maintainer owns publishing and dispatch.

### Local-only vs hosted-only evidence
Local: both lanes, four exit codes (0/1/2), syntax. Hosted-only: lane behaviour on `ubuntu-24.04`, `setup-node` npm resolution, candidate image build timing.

### Known risks
Hard-coded `-p mkobi-test` (never run `test-all` and `--contracts` in one job); missing `frontend/node_modules` producing exit 2; a `setup-node` npm drift caught only by the assert step.

### Handoff
Deliver: the job diff, the four exit codes with commands, the missing-prerequisite demonstration, the expected check name, pilot steps.

---

## 6. T4 · 251 — Prepare read-only dependency scanning and scheduled reports

### Objective
Add a separate read-only maintenance workflow: PR candidate-vs-base comparison, daily scan, weekly Renovate report. Core PR workflow stays with 248/234.

### Units to create or edit
| Unit | Change |
| --- | --- |
| `.github/workflows/dependency-maintenance.yml` | **create** |
| `docs/10-deployment/dependency-maintenance.md` | append `### Read-only dependency maintenance` (append-only, after 234's subsection) |

### Gating policy (verbatim [D3])
- **Advisory, not a required check.** `paths:` filters are allowed here.
- `compare` job **fails** on introduced high-risk findings (208 policy: candidate-minus-base keyed by `(target, vulnerability_id, package, installed_version)`), **always fails** on scanner error or unavailable.
- `daily` / `weekly` scheduled runs are report-only: findings do **not** fail (annotate with `::warning::`); scanner error/unavailable **does** fail.

### Constraints
- `permissions: contents: read`; `persist-credentials: false` on every checkout; no `RENOVATE_TOKEN`, `GH_READ_TOKEN`, `GITHUB_TOKEN` in any `env:`; no `gh`; no PR/issue mutation; no `docker push`.
- Reuse the pinned scanner (`.ai/tools/run_dependency_scan.py`, Trivy `ghcr.io/aquasecurity/trivy:0.77.0`); never override `-TrivyImage`.
- Two checkouts for the comparison (candidate = PR merge ref; base = `github.event.pull_request.base.sha`, `fetch-depth: 1`); copy the candidate advisory cache into the base tree and scan base with `--offline` so both grade against the same DB. A bad copy yields exit 2, not clean.
- Comparison logic inline (bash + `python3 - <<'PY'`); `files:` allows only the workflow and the docs — no new repository script.
- Artifacts with `if: always()` and `if-no-files-found: error`; sanitize logs (`sed` token/URL redaction). Raw multi-MB Trivy JSON stays uncommitted by default.
- Scan release images only if an approved digest set and read access exist; report image coverage separately from lockfiles (gap is acceptable and must be recorded).

### Tests first (expected pre-fix failure)
1. Cold-cache unavailable: `pwsh -File ./Makefile.ps1 scan --output .ai/tmp/scan/local --offline` with no warm cache → exit 2; confirms "scanner unavailable is never clean".
2. Attributable baseline: `pwsh -File ./Makefile.ps1 scan --output .ai/tmp/scan/baseline` → exit 0 or 1 per policy; record the verdict, DB status and per-target counts.
3. Comparison harness: feed two synthetic `summary.json` fixtures (base-only finding → pass; introduced finding → exit 1; either side exit 2 → fail) without touching the checkout.
4. Renovate report: host Node 24.15.0 is below Renovate 45.13.1's `^24.22.3`, so extraction exits 1 locally. Produce the local receipt in the pinned image: `docker run --rm -v "${PWD}:/repo" -w /repo node:24.23.0-bookworm npx --yes --package renovate@45.13.1 renovate --platform=local --dry-run=extract`; `renovate-config-validator` passes on the host.
5. `docker run --rm -v "${PWD}:/repo" -w /repo rhysd/actionlint:1.7.12` + `check-jsonschema` on the new file.

### Acceptance gates (verbatim)
1. Validate the YAML and execute the underlying commands locally with an attributable scan baseline, an unavailable case and a proposal report. A scanner error cannot count as a clean or successful required check.
2. The handoff identifies check names, schedules and ownership, and lists commands for the maintainer to obtain hosted receipts. Report local and hosted evidence separately. Record any optional image coverage gap.

### Local-only vs hosted-only evidence
Local: baseline, unavailable case, comparison logic, Renovate report in a Node 24.23 container, YAML lint. Hosted-only: schedule firing (default branch only, disabled after 60 days of inactivity, UTC), fork-PR `base.sha` checkout, `$GITHUB_STEP_SUMMARY` rendering, artifact quotas.

### Known risks
Path-filtered workflow accidentally made required (documented trap); Node floor for local extraction; two Trivy DBs producing false introduced findings; scanner wrapper being single-tree.

### Handoff
Deliver: workflow, documented schedule semantics, check names (`dependency / candidate-vs-base`, `dependency / daily-scan`, `dependency / renovate-report`), ownership, hosted receipt commands, local/hosted split, image-coverage gap.

---

## 7. T5 · 250 — Restore PDF export for a populated managed dashboard

### Objective
Isolate the **first** failing boundary of the real export command, fix only at that boundary, and land a regression that fails before and passes after. Live browser/CSP artifact acceptance stays Codex-owned.

### Root cause (from `.ai/tmp/research-250-pdf-refusal.md`)
**H1 — the content render-plan readability gate refuses before any chart render and is reported as `render_failed`.** HIGH that this is the boundary; MEDIUM that it fires for the live document; LOW which predicate (`pdf_floor` vs G11 `labels_incomplete`).

- Producer: `frontend/src/features/dashboards/model/managedExportRenderPlan.ts` `refusalReason()` maps `labels_incomplete` / `pdf_floor` → `render_failed` (:486–503).
- Returned by `planForInput` (`frontend/src/features/dashboards/model/managedDashboardExport.ts:1138`) and by `execute` **before** `plan.run` (:1266–1268, :1294) → **zero** `Plotly.toImage` calls, with the message `render_failed: 'A chart could not be rendered for export.'` (:376). It is the **only** pre-render producer of `render_failed`.
- Why the UI does not block first: the action's preflight uses **uniform 1600×650** geometry (`frontend/src/features/dashboards/ui/managed/managedDashboardPdfPlan.ts:75-90`); the command's content plan uses the real compiled heights.
- Why 12/12 does not catch it: `managedDashboardExport.onePlan.test.ts` fakes the `render`/`encode` ports and uses an under-dense fixture (`frontend/src/test/managedExportRealFixture.ts`: weekly **2 groups × 4 weeks**, channel **3 segments**, annual **30 groups**) versus the live dump (**42 traces / 103 x / 1,566 bars**, **32 traces / 255 bars**, **41 groups**). `managedExportRenderPlan.test.ts` re-measures heights against that same fixture, so it is self-consistent but not live-representative.
- Rejected leads — do not spend budget: H2 renderer rejection (direct `toImage` reportedly succeeded for all 11 live charts) and H3 CSP/canvas (`img-src`/`worker-src` already grant `blob:` in `docker/nginx/nginx.conf.template:65`; the working PNG export uses the same path). Plotly 4 is irrelevant to this boundary (the refusal exists on 3.5.1 too).

### Files (scope assigned here; the task YAML has no `files:` list)
| Unit | Change |
| --- | --- |
| `frontend/src/features/dashboards/model/managedExportRenderPlan.ts` | the fix boundary for H1-a: `contentSearch` / `nextContentWidth` (:370–439) must probe the resource-feasible width and the observed floor band within the **unchanged** 8-attempt budget; plus the taxonomy split so a readability refusal is not reported as `render_failed` |
| `frontend/src/features/dashboards/ui/charts/managedChartV2Figure.ts` | only if the live figures are genuinely too tall: owning figure geometry (legend/row bands); G11 height/label strip (:1936–1996) plus `managedScatterLabels.ts` for H1-b |
| new focused test beside `managedDashboardExport.onePlan.test.ts` | public-command regression with a density-faithful capture |
| `.ai/research/250-managed-dashboard-pdf-export.md` | **new** receipt [D4] |

**Do not touch:** the 9 pt `chartLabelFloorPt`, the 48M job cap, 1920×2400 image limits, the 1600×650 viewport contract, CSP (nginx), the pdfmake encoder, the planner contracts, or the frontend lock.

### Tests first (expected pre-fix failure)
- New public-command test through the real boundary:
  ```ts
  const h = harness()                       // fake render/encode ports only
  const result = await createManagedExportCommands(h.ports).exportManagedDashboardPdf({
    capture: liveDensityCapture(),
    viewport: { width: 1600, height: 650 },
    sizing: 'content',
    signal: new AbortController().signal,
  })
  // pre-fix: { ok: false, reason: 'render_failed' } and h.renders.length === 0
  // post-fix: result.ok === true and h.renders.length === 11
  ```
  The zero-render assertion is the discriminator: `0` renders ⇒ H1; `≥1` ⇒ H2; success ⇒ the live density was not reproduced and the browser run becomes mandatory.
- Density-faithful capture sources (both available offline): the persisted chart definitions in the dev DB (`dashboards.config.package_binding.snapshot.charts`, dashboard `d500ef4b-1ed9-499d-8ba9-2b3989d20c50`) and the trace dump `C:\py_dev\mkobi\.ai\tmp\243-evidence\candidate-managed.json` (verified present, 145,964 B, 11 plots). Label the capture **reconstructed**, not live-captured.
- **Do not** build a DOM-mounted dashboard test: this path never reads page DOM; `toImage` receives `{data, layout, config}`.
- Re-run `managedDashboardExport.onePlan.test.ts` (12/12) and `managedExportRenderPlan.repair.test.ts` (19/19) as regression.

### Acceptance split and close gate
- **DeepSeek owns:** reproduction, boundary isolation, focused regression, fix, local receipt. **Codex owns:** live PNG and PDF browser-under-CSP acceptance and artifact inspection (`npm run inspect:pdf`, `pdfinfo`, `pdffonts`, `pdftotext`, `pdftoppm`; expected charts = the accepted page plan G01–G11; 9-check inspector).
- **Tech Lead close gate (binding):** 250 may move to `done` **only** if the local artifact path is demonstrably produced and inspected with the expected charts. Otherwise **commit nothing**, leave 250 in `todo/`, and report it blocked with the boundary evidence. If the fix and regression are correct but the live artifact cannot be produced, record the exact Codex-owned remainder and do **not** claim acceptance.

### Acceptance gates (verbatim from the task)
1. Managed dashboard PDF downloads successfully and contains the expected charts.
2. PNG export and scoped export and planner tests pass, with no new CSP violations.
3. The receipt identifies the first failing boundary, the tested revision and the fixture.

### Local-only vs hosted-only evidence
Local: boundary isolation, regression, fix, writer-side artifact (`npm run fixture:pdf` → `npm run inspect:pdf`; Poppler 26.09.0 present), scoped tests. Not local: the live dense dashboard (this DB's only managed dashboard is 11 graphs with **one tiny aggregated row each** — populated, not dense), the frontend server (not running), and the first refusal in a real browser. Importing and publishing the dense Theiss inventory is Codex verification work.

### Known risks
No retained live capture (the 243 `baseline-pdf-calls.json` `[]` is not probative — its generator was not retained); reconstruction may under- or over-trigger; the receipt must distinguish measured from reconstructed; the fix could be figure geometry (larger diff) rather than search coverage.

### Handoff
Deliver: boundary receipt line ("first failing boundary: `managedDashboardExport.ts` → `planForInput` → `managedExportRenderPlan.ts` `refusalReason`, `labels_incomplete`/`pdf_floor` → `render_failed`, zero renders"), the reproduction, the regression, the diff, the reconstructed-capture identity, and the exact Codex-owned remainder.

---

## 8. Blocked tasks (report only — no implementation this session)

### 210 — Accept the maintainer-run GitHub Actions PR pilot
- **Blocker:** `hosted_ci_inputs` (owner: repository maintainer, state open). Needs a target branch, an approved GitHub-hosted runner, published 248+234 changes, and passing **and** controlled failing pilot runs. Required checks can only be applied after the stable names are observed.
- **Current evidence:** 248/234 are in `todo/`; no hosted run exists; `.github` is created by 248. `GH_READ_TOKEN` scope cannot be verified from the checkout. The task is a verification task (name/title drift only).
- **To unblock, the maintainer must supply:** the PR target branch, the approved runner, the published revisions, Actions run URLs or sanitized receipts for both the passing and the deliberate failing pilot, and the branch-rule evidence. Codex then reviews read-only.

### 216 — Verify Theiss filter behaviour and dashboard read timings
- **Blocker (soft):** prerequisite 214 is `status: pending` / `validate_gate: pending` inside `done/` (deliverable complete and signed); plus the `owned_pg19_measurement_slot` blocker (Codex verifier, Docker, browser, serial slot). The "Docker Desktop denied API access" claim is **stale** — engine 29.9.2 is reachable and the dev stack is healthy.
- **Current evidence:** 215 accepted at `f60425aa`; `ManagedDashboardView.test.tsx` search-context test; focused suite 112/112; 214 baseline timings recorded (options 6.1 s median, market 7.7 s, structure 12.8 s).
- **To unblock:** close/annotate the 214 record gate; provide a rebuilt populated PG19 fixture with recorded identity/row counts; run both timing arms, three samples per scenario, on equivalent resources; drive the browser scenarios. Codex-owned.

### 233 — Qualify configurable batch imports and configuration parity
- **Blocker:** `owned_release_runtime` (Codex verifier with Docker). The Docker-denial claim is stale; ownership, a release-shaped project, a browser, and an admission-window budget for 500 sequential PUTs remain.
- **Current evidence:** 220/231/238 accepted; `MANAGED_BATCH__MAX_MEMBERS` default 64, range 1..657; explicit 500-accepted / 501-refused transport tests.
- **To unblock:** build the revision's images in an owned release-shaped project, plan the 500-upload admission window, run the full gate (fresh + upgrade schema, restart/lowered settings, rollback refusal, 501 no-write, capability check, backend/frontend/config lanes), record revision, images, effective policy and cleanup. Codex-owned.

### 252 — Qualify release image digests and the isolated rollback path
- **Blocker:** `release_registry_and_rollback` (owner: maintainer) plus `blocked_by: ['210']`. No registry namespace, no immutable-tag policy, no previously qualified digest set is recorded anywhere.
- **Current evidence:** `IMAGE_TAG` operator selector exists in `docker/docker-compose.yml`; release assets and rollback docs exist; no registry state.
- **To unblock:** confirm the registry namespace with enforced immutable tags, publish/pull identities, an isolated previously qualified digest set (or a first-pilot rollback baseline), and a completed 210. 252's docs section is **not** authored this session [D5].

---

## 9. Checkpoint plan

| Checkpoint | Trigger | Actor | Scope | Rejection criteria |
| --- | --- | --- | --- | --- |
| C1 — CI foundation | after T2 (248) | Validator | `ci.yml` structure, [D1] job names, [D2] env + SHA pinning, no path filters, `contents: read`, `persist-credentials: false`, `.env` provisioning, `test-migrate` before `migration-check`, explicit `test-all`, `if: always()` teardown, docs append-only diff | any extra `permissions`, a placeholder green job, a dropped teardown, a Makefile edit, a docs rewrite |
| C2 — high risk | after T5 (250) | Validator | boundary evidence, zero-render discriminator, regression fails-before/passes-after, frozen contracts (9 pt floor, 48M, 1920×2400, viewport, CSP), receipt identity, commit-or-block decision | a fix outside the indicated boundary, a weakened test, a green claim without an artifact |
| C3 — final batch | after T1–T5 | Validator | full diff review, lock diff scope, cross-task collisions, task-file moves, evidence paths, no stray files | shared-evidence appends, unrelated lock churn, missing receipts |
| C4 — documentation pass | before close | docs-specialist | docs consistency with the shipped workflows, append-only ordering preserved, terminology, no 252 section | duplicated headings, rewritten history, undocumented check names |

**Commits:** one conventional commit per task, task file moved `todo/<id>-*.yaml → done/<id>-*_DONE.yaml` **in the same commit**. Never `git add -A` (sibling worktrees, untracked 254/255 task files).

Suggested subjects: `chore(deps): pin polars 2.2.0` · `ci: add the pull request checks workflow` · `ci: add configuration and contract checks` · `ci: add the read-only dependency maintenance workflow` · `fix(frontend): restore the managed dashboard PDF export`.

---

## 10. Risk register

| # | Risk | Trigger / evidence | Mitigation | Owner |
| --- | --- | --- | --- | --- |
| R1 | `migration-check` false red on a non-isolated CI clone | `alembic check` does not migrate `bidb_test`; `-PrepareWorktree` is false on CI | explicit `docker compose … run --rm test-migrate` step before `migration-check`; assert the step exists at C1 | T2 implementor |
| R2 | Missing `.env` provisioning | `Assert-DevEnv` hard-fails on the non-isolated path | `cp .env.example .env` as an early step; placeholders only warn | T2 implementor |
| R3 | `setup-uv` tag resolution (no `v10` major tag, 404) | verified 404 on `refs/tags/v10` | pin the exact-version SHA with a version comment; re-verify with `git ls-remote` at execution | T2 implementor |
| R4 | Backend suite duration/coverage | `--cov-fail-under=65`, no `-n`, no full-suite receipt exists | `timeout-minutes: 60`; the first hosted duration is a 210 finding; never lower the coverage gate | T2 + 210 |
| R5 | Linux-vs-PowerShell drift | `Makefile.ps1` has no OS branch; only Windows+Docker has run it | no Makefile edits; the hosted pilot is the acceptance gate; keep the pilot script minimal | 210 |
| R6 | Renovate Node floor (24.15.0 < 24.22.3) | extraction exits 1 on the host | local receipt in `node:24.23.0-bookworm`; hosted job uses `setup-node` 24.23.0 | T4 implementor |
| R7 | Shared-evidence collision | 249 and 250 both cite `238-242-toolchain-qualification.md` | 249 → `.ai/research/249-polars-2-2-0-adoption.md`; 250 → `.ai/research/250-managed-dashboard-pdf-export.md`; never append to 238-242 [D4] | T1, T5 |
| R8 | uv 0.11.28 host churn | universal `uv lock` from a different resolver | regenerate with uv 0.11.16 in the pinned image; inspect the entire diff; reject unrelated entries | T1 implementor |
| R9 | 250 root cause is H1 with MEDIUM live confidence | no retained live capture; only a reconstructed density fixture | zero-render discriminator first; label the capture reconstructed; live acceptance remains Codex-owned | T5 implementor |
| R10 | 249 replay resource contention | one serial slot also needed by 216/233 | isolated project + ports 27422–27427; one run; coordinate the slot before starting | T1 + Tech Lead |
| R11 | Contamination of the shared dev stack | `mkobi` / `mkobi-test` are healthy on this host; sibling worktrees exist | always use `mkobi-eager-moon-b15a2c2e` / `mkobi-test-eager-moon-b15a2c2e`; never stop, rebuild or reuse shared volumes | all implementors |
| R12 | 250 closes green without an artifact | acceptance criterion 1 needs a live PDF | close gate: commit nothing and leave 250 in `todo/` unless a produced + inspected artifact exists; otherwise record the Codex remainder | Tech Lead |
| R13 | Path-filtered maintenance workflow made required | PRs would block forever on a missing check | keep it advisory [D3]; document the trap; 248's `ci.yml` has no path filters | T4 implementor |
| R14 | Frontend lock touched by 250 | frontend fixture change pulling dependencies | forbid frontend lock edits; stop and escalate if npm reports a needed lock change | T5 implementor |

---

## 11. Living status log (append-only)

| timestamp | task | event | commit | notes |
| --- | --- | --- | --- | --- |
| 2026-12-05 | 85 | plan authored; executable set 249→248→234→251→250; 250 section finalized from `research-250-pdf-refusal.md` | — | base `d3723f68` |
| 2026-12-05 | 249 | in_progress — handed to Implementor with pre-flight import gate (clean-tree protection) | — | snapshot `645b1e6e…`; no destination collision |
| 2026-12-05 | 249 | **completed** — accepted; R100 move verified; 184 scoped tests green on 2.2.0; replay 571,683 rows, rel diff 2.95e-15, peak 673 MB / 5 GiB; receipt written | `4a464d57` | `uv lock --check` is the red/green gate (uv 0.11.16 `sync --frozen` does not check manifest); shared `mkobi` stack found Exited externally, untouched |
| 2026-12-05 | 248 | in_progress — handed to fresh Implementor (CI domain) | — | snapshot `8014b0aa…`; `.github/` absent; docs append-only |
| 2026-12-05 | 248 | correction round 1 — rejected `77a37c34`: `uv --version` equality fails (prints metadata); docs claim dev stack/tools image; dead `mkobi` teardown | — | revalidation required before acceptance; 234 stays blocked |
| 2026-12-05 | 248 | correction round 2 — Tech Lead error corrected: `lint`/`typecheck` run in `docker compose run … tools` on `mkobi`; restore `if: always()` teardown, add explicit `build tools`, fix docs bullet | `57f65d62` | 234 still blocked pending acceptance |
| 2026-12-05 | 248 | **completed** — accepted after 2 correction rounds; actionlint/schema/YAML green; R100 move verified; only workflow+docs in commits | `96e1dde3` | check names `ci / ci-static-and-frontend`, `ci / ci-backend-tests`; hosted pilot deferred to 210 |
| 2026-12-05 | 234 | in_progress — released to same Implementor; adds `ci-config` job + docs subsection | — | snapshot `992348d1…`; must preserve 248 jobs/permissions |
| 2026-12-05 | 234 | **completed** — accepted; R100 move verified; offline 7/7, contracts 3/3, drift exit 1, unavailable exit 2, rendered clean; actionlint/schema green | `7220a69e` | check name `ci / ci-config`; docs precedence glyph cosmetic fix deferred to C4 |
| 2026-12-05 | C1 | **PASS** — validator found no blockers; SF-1 (redundant `npm ci` because `fe-install` writes no stamp) is out of 248 scope (needs Makefile change) | — | `.ai/tmp/validator-c1-248.md` |
| 2026-12-05 | 251 | in_progress — fresh Implementor; advisory read-only workflow (compare/daily/renovate) | — | snapshot `8ce8e4e9…`; Node floor handled in container |
| 2026-12-05 | 251 | correction round 1 — rejected `3026e3d5`: comparison summary labels `base-candidate` as "accepted baseline"; should be resolved vs accepted(inter) | — | pass/fail logic correct; label-only defect |
| 2026-12-05 | 251 | **completed** — accepted after 1 correction; labels fixed (`accepted`=intersection, `resolved`=base−candidate, only introduced fails); actionlint/schema/YAML green; scanner stdlib-only | `233d619c` | advisory; check names `dependency / candidate-vs-base|daily-scan|renovate-report`; image coverage gap recorded |
| 2026-12-05 | 250 | in_progress — fresh Implementor; live pre-flight via Playwright on isolated stack + dense `_18/_19` import (249 harness), then fix at pre-render plan boundary | — | snapshot `54663ff8…`; close gate = live PDF with expected charts |
| 2026-12-05 | 250 | **BLOCKED — false premise**; live dense export succeeds (11-page/11-chart PDF, 1.95 MB, no refusal, no CSP violation); PNG + 31/31 planner tests green; no edits, no commit, task untouched | — | evidence `.ai/tmp/250/blocked-report.md`; H1/H2 not triggered; recommend re-scope or close + clear 243 PDF pendency; provisioning defect (admin@mkobi.local rejected) reported |
| 2026-12-05 | C2 | **PASS** — independent validation confirms premise (a) false; 41/42-trace candidate is not a product state (brand grouping max 20); 243 PDF refusal half clearable; `.ai/tmp/validator-c2-250.md` | — | new findings: seeded admin email rejected by EmailStr; `render_failed` taxonomy mislabels readability refusals |
| 2026-12-05 | C3 | **PASS** — commits isolated, 4 moves verified, workflows/security/lock/docs consistent; 3 doc should-fix (check-name prefix, rendered forms, stale two-job wording); `.ai/tmp/validator-c3-batch.md` | — | no code blocker; docs pass C4 owns fixes |
| 2026-12-05 | C4 | **completed** — docs aligned: check-name prefix `dependency-maintenance /`, rendered forms `base+production`, three-job wording, `ci-config` row/bullet; 12+/10−, sections preserved, no 252/250 content | — | optional follow-up: index blurbs in docs/README, deployment, security-checklist |
| 2026-12-05 | batch | **closed** — 4 completed (249, 248, 234, 251), 5 blocked (250 false premise; 210/216/233/252 external) | — | new findings: admin email rejected by EmailStr; `render_failed` taxonomy mislabel; C1 SF-1 redundant `npm ci` |
| 2026-12-07 | batch | **reopened** — session selects 258 → 251 → 250 from `todo/`; 237/208/209 already in `done/`; signed audits `.ai/tmp/audit-258.md`, `audit-251.md`, `audit-250.md` | — | base `d805b287`; task snapshots 258 `c26296d3…`, 251 `ced8a29f…`, 250 `c7dbbfe8…`; no destination collision; clean index |
| 2026-12-07 | 258 | in_progress — handed to Implementor (dev-env scope); fallback literal + guide line + executable-harness regression | — | `.ai/tmp/audit-258.md`; override surface is the worktree `.env`, not an exported variable; `.env` must stay untouched |
| 2026-12-07 | 251 | research opened — supported structured Renovate report vs `LOG_FORMAT=json` parsing, plus digest pin and `:ro` mount shape | — | `.ai/tmp/audit-251.md`; four states all exit 0, so exit-code-only reporting cannot separate unavailable from zero |
| 2026-12-07 | 250 | re-scope confirmed — export is client-side only; the refusal is the pre-render readability gate (`pdf_floor`/`labels_incomplete` → `render_failed`, zero renders); fixture density (209 brands / 233 rows) is the differentiator, not the production tier | — | fixture `C:\py_dev\mkobi\.ai\tmp\codex-182-live\controlled-upload.csv` SHA-256 `97192713…d80f82`; close gate unchanged: no produced and inspected local artifact → no commit, task stays in `todo/` |
| 2026-12-07 | 251 | research closed — supported structured artifact confirmed (`reportType=file` + `reportPath`, report schema `repositories[].packageFiles[][].deps[].{updates,warnings,currentVersion}` gives four disjoint states); official `renovate/renovate:45.13.1@sha256:5a2c3aa9…` runs 6 s vs 75 s for node+npx; `:ro` mount proven clean; `exitCodeForErrors` does **not** separate failed lookups | — | `.ai/tmp/research-251-renovate-report.md`; correction: "non-git directory ⇒ zero lookups" (audit F10) did not reproduce — state (d) is reachable only via extract mode |
| 2026-12-07 | 251 | **Tech Lead decision — scope extension authorized**: the verdict predicate ships as `.ai/tools/renovate_report.py` with `tests/test_renovate_report.py`, called by the workflow, instead of inline YAML. Rationale: the silent-zero predicate is the exact defect that forced this rework, the repo already guards scan policy this way (`.ai/tools/run_dependency_scan.py` + `tests/test_dependency_scan.py`), and plan 85's inline-only rule leaves it untestable. The task YAML is moved byte-identical, so the deviation is recorded here and in the commit body; the workflow stays the only CI surface | — | ownership still confined to the renovate-report job and its doc subsection |
| 2026-12-07 | 258 | **completed** — accepted at `97976c0c`; task move verified (`c26296d3…` → R100); tests execute the shipping provisioning functions and seed + log in through the JSON API; explicit `.env` values preserved; host and container lanes pinned to one another | — | `.ai/tmp/audit-258.md`; `admin@example.com` is a weak-username warning in dev only (production refusal intact); G6 `run-guide.md` password wording stays out of scope |
| 2026-12-07 | 258 | full-suite gate passed — `test-all` 4008 passed / 131 skipped / 1 deselected in 1692 s, coverage 85.73 %; the end-to-end case ran mid-suite with >1000 later tests on the same per-run DB, so the committed row cleanup is proven non-leaking | `97976c0c` | no follow-up commit; two doc paths are stat-dirty only and byte-identical to HEAD |
| 2026-12-07 | 251 | in_progress — fresh Implementor; lookup-mode report-only job (`renovate/renovate@sha256:5a2c3aa9…`, `:ro`, structured report) plus the authorized classifier module and its contract tests | — | audit `.ai/tmp/audit-251.md`, research `.ai/tmp/research-251-renovate-report.md` |
| 2026-12-07 | 251 | **completed** — accepted at `5d653fa9` + correction `44dd8546`; task move verified (`ced8a29f…` → R100); lookup mode, digest pin, `:ro` mount, structured `reportType=file`; the classifier separates `candidates` (1), `zero_updates` (0), `unavailable`/`lookup_skipped`/`not_extracted`/`config_error`/`report_missing` (2); actionlint, workflow schema and YAML parse green; 22 classifier+scanner tests green; candidate/base and daily jobs untouched | `5d653fa9` | correction removed a `print()` (AGENTS rule 12) and named the zero-dependency extraction; hosted schedules remain maintainer-owned |
| 2026-12-07 | 250 | in_progress — Phase 1 diagnosis only: reconstruct the 209-brand capture, drive the public command with faked render/encode ports, record the zero-render discriminator, the predicate and per-chart geometry, and whether any of the 8 candidate widths clears the floor | — | `.ai/tmp/audit-250.md`; hard stop gate: a genuine refusal at every width returns to the Tech Lead before any geometry, floor, page-plan, viewport or CSP change |
| 2026-12-07 | 250 | **Phase 1 complete — boundary proven, stop gate triggered**: `planForInput` → `refusalReason` maps `pdf_floor`/`labels_incomplete` → `render_failed` before any render (0 render, 0 encode calls). No feasible width exists: the 9 pt floor is height-bound (~1031 px ceiling), so G05–G09 are 6400 px at 209 rows (1.45 pt) and G01/G02/G04 are 1302 px from 209 legend entries. Plateau measured: 30 brands passes by 1 px, 31 already refuses | — | `.ai/tmp/250/phase1-report.md`, `.ai/tmp/250/measurements.json`, capture `b3c35aef…b295` (reconstructed). This is a geometry/pagination defect, not a search miss |
| 2026-12-07 | 250 | **product decision (owner)**: do not lower the floor, do not cap the data — split a figure that cannot clear the floor into balanced data windows, each rendered as its own image with a part label (`Brands 1-105 of 209`). Authorized file set widened to the export orchestrator, the render plan, the figure compilation seam, the page plan as a metrics consumer only, the new test, the receipt, and `frontend/scripts/generate-managed-pdf-fixture.mjs` parameterised by a capture input (default fixture unchanged). 24-page cap must be met, not raised — otherwise stop and report | — | dense artifact via `fixture:pdf --capture` then `inspect:pdf`; close gate unchanged |
| 2026-12-07 | 250 | **feasibility gate fired** — chunking the 209-brand capture needs 63 images / **64 pages** against the frozen 24-page cap, and ~100 M decoded px against the 48 M cap and 384 MiB buffer (area bound ~56 pages of pure ink). Structurally impossible without moving three deliberate client-memory guards; nothing implemented, nothing committed | — | `.ai/tmp/250/phase2-feasibility.md`, `.ai/tmp/250/chunk-feasibility.json` |
| 2026-12-07 | 250 | **product decision (owner), final**: bounded population with a derived N. Per family, keep the largest population whose compiled figure clears the 9 pt floor and label it (`Top N of M brands (X not shown)`); 11 images, no limit changes, no browser-memory growth, no silent truncation. Chunking withdrawn; taxonomy split retained; Codex-owned live browser/CSP acceptance unchanged | — | limits (24 pages, 48 M decoded, 384 MiB buffer) stay frozen; below the ceiling the document is unchanged |
| 2026-12-07 | 250 | **completed** — accepted at `49e0f6cc` + `2fd8e0a3` + `84502d85`; task move verified (`c7dbbfe8…` → R100). Bounded population with derived N (G01 23, G05 18, G07–G10 19, G11 30 labels); derived ceiling from the planner's values, now evaluated against the caption actually printed; below-threshold document proven byte-identical to an independent pre-fix plan (width 1287, 11 images, 11 pages). Dense artifact: 12 pages, 41 442 B, A3, 9 inspector checks, ten truthful population notes. Frozen surfaces untouched by diff; lockfile unchanged; full frontend suite 1967 tests green | `49e0f6cc` | `.ai/research/250-managed-dashboard-pdf-export.md`; capture **reconstructed** (builder, 8.8 KB) from CSV `97192713…`; Codex-owned live browser/CSP acceptance remains |
| 2026-12-07 | 251 | **completed** — correction `a83d6be8` closes the validator's green-on-crash gap: the job accepts a `0`/`1` exit only when the verdict artifact exists, parses and records `zero_updates`/`candidates`; a missing or mismatched verdict fails. Guard exercised on four synthetic cases plus an out-of-contract exit, all as specified | `5d653fa9` | `.ai/tmp/audit-251.md`; hosted schedules still maintainer-owned |
| 2026-12-07 | C2/C3 | **validator: BATCH_REJECTED → cleared** — independent review confirmed provenance (three `R100` moves in their own commits, additive corrections), frozen surfaces untouched by diff, maximality/no-fabrication properties, artifact↔receipt agreement, 22 classifier tests, no cross-task collisions. Blocker B1 (new heavy tests timed out under the coverage run; full frontend target red) fixed in `84502d85`: 1967 tests green in 199 s. Should-fixes S1 (caption-aware ceiling), S2 (below-threshold pin, which exposed a dropped total-annotation regression below the ceiling), S3 (taxonomy sweep) and the 251 crash guard all landed | `84502d85` | `.ai/tmp/validator-c2c3-batch.md` |
| 2026-12-07 | 250 | should-fix closed — `e4110e9a` exports `managedPdfTextLines` from the page planner and deletes the numeric wrap copy inside the ceiling, removing the drift class between the ceiling and the page planner. Pure extraction: artifact still 12 pages / 41 442 B with an identical expect-JSON (`BDC817E6…`), 30-brand document unchanged | `e4110e9a` | final validator pass `BATCH_ACCEPTED` (`.ai/tmp/validator-final-batch.md`) |
| 2026-12-07 | batch | **closed** — 3 completed: 258 (`97976c0c`), 251 (`5d653fa9` + `44dd8546` + `a83d6be8`), 250 (`49e0f6cc` + `2fd8e0a3` + `84502d85` + `e4110e9a`); docs `5ebd4ae7`; this log `5988a7bb`. Evidence: backend suite 4008 passed (28 min), frontend suite 1967 passed (247 s), actionlint/schema/YAML green, task moves verified `R100` | — | 210/216/252 remain outside this batch with their recorded external blockers; remaining nits (duplicate refusal-reason union, roadmap N summary detail) recorded as out of scope |
| 2026-12-07 | docs | docs pass — bounded export behaviour and taxonomy owned by `docs/07-frontend/architecture.md`, `pages.md` and the playbook carry a summary plus link; `run-guide.md` login note corrected to the `.env`-owned credentials | `5ebd4ae7` | dependency-maintenance guide verified consistent (no edit); `06-backend/configuration.md` and the security docs describe code defaults, not the `init` provisioning default, and stay unchanged |

---

## 12. Verification matrix

| Task | Check | Exact command | Lane |
| --- | --- | --- | --- |
| all | stack identity / isolation | `pwsh -NoProfile -File ./Makefile.ps1 stack-info` | local |
| all | engine reachable | `docker info` | local |
| 249 | frozen resolver red→green | `uv sync --frozen` before/after the lock regeneration (pinned uv 0.11.16) | local |
| 249 | lock scope | `git diff --stat uv.lock pyproject.toml`; `Get-FileHash uv.lock` before/after; assert only polars + polars-runtime-32 entries moved | local |
| 249 | scoped suites | `docker compose -p mkobi-test-eager-moon-b15a2c2e -f docker/docker-compose.test.yml run --rm --no-deps -e COVERAGE_FILE=/tmp/.coverage test-app pytest -o cache_dir=/tmp/pytest_cache tests/test_data_csv_loader.py tests/test_data_worker.py tests/dashboard_packages/test_theiss_preprocessing.py tests/dashboard_packages/test_batch_preparation.py` | local (container) |
| 249 | replay | isolated project + B07 overlay; stage `_18`/`_19` after SHA-256 verification; one serial run; record peak memory vs 5 GiB | local |
| 248 | workflow lint | `docker run --rm -v "${PWD}:/repo" -w /repo rhysd/actionlint:1.7.12` | local |
| 248 | schema | `uvx check-jsonschema --schemafile https://json.schemastore.org/github-workflow.json .github/workflows/ci.yml` | local |
| 248 | YAML parse | `uv run --no-sync python -c "import sys,yaml;[yaml.safe_load(open(p,encoding='utf-8')) for p in sys.argv[1:]]" .github/workflows/ci.yml` | local |
| 248 | compose model | `docker compose -f docker/docker-compose.test.yml config --quiet`; `docker compose -f docker/docker-compose.yml -f docker/docker-compose.override.yml --env-file .env config --quiet` | local |
| 248 | mapped gates | `pwsh -File ./Makefile.ps1 {lint,typecheck,fe-lint,fe-test,fe-build,uv-sync,fe-install,migration-check,test-all}` | local (backend suite in `test-app`) |
| 248 | hosted behaviour | pilot per 210 (paths, mounts, uid, caches, check names) | hosted-pilot only |
| 234 | lanes | `pwsh -File ./Makefile.ps1 config-check --offline`; `pwsh -File ./Makefile.ps1 config-check --contracts` | local |
| 234 | drift refusal | `uv run --no-sync python .ai/tools/config_check.py --offline --root .ai/tmp/drift-copy` → exit 1 | local |
| 234 | unavailable | `DOCKER_HOST=npipe:////./pipe/does-not-exist` + `--contracts` → exit 2 | local |
| 234 | rendered check | `uv run --no-sync python .ai/tools/verify_deployment_config.py rendered --output .ai/tmp/config-rendered.json` | local |
| 251 | scanner baseline | `pwsh -File ./Makefile.ps1 scan --output .ai/tmp/scan/baseline` | local |
| 251 | unavailable never clean | cold cache + `--offline` → exit 2 | local |
| 251 | comparison logic | two synthetic `summary.json` inputs → introduced exit 1 / baseline-only exit 0 / either side exit 2 → fail | local |
| 251 | Renovate report | `docker run --rm -v "${PWD}:/repo" -w /repo node:24.23.0-bookworm npx --yes --package renovate@45.13.1 renovate --platform=local --dry-run=extract` | local (container; host Node too old) |
| 251 | schedules / fork checkout / artifact quotas | hosted only | hosted-pilot only |
| 250 | focused regression | `npm --prefix frontend run test -- managedDashboardExport.onePlan` (plus the new density-faithful test) | local |
| 250 | planner regression | `npm --prefix frontend run test -- managedExportRenderPlan.repair` | local |
| 250 | lint / typecheck / build | `pwsh -File ./Makefile.ps1 fe-lint`; `npm --prefix frontend run build` | local |
| 250 | writer artifact | `npm --prefix frontend run fixture:pdf -- --out .ai/tmp/250/managed.pdf` then `npm --prefix frontend run inspect:pdf -- .ai/tmp/250/managed.pdf`; `pdfinfo` / `pdffonts` / `pdftotext -raw` / `pdftoppm -png -r 72` | local (Poppler 26.09.0) |
| 250 | live PNG/PDF under CSP, 11 expected charts | browser on a dense dashboard at the nginx edge with `securitypolicyviolation` capture | Codex-owned |
| 210/216/233/252 | hosted/verifier evidence | see each task's handoff | not this session |

---

## 13. Planner verdict

The five-task executable set stands in the order **249 → 248 → 234 → 251 → 250**; nothing in the audit or the 250 research constitutes a hard blocker that changes it. Two things are tightened rather than moved: 250's root cause is now a specific pre-render planner refusal (`refusalReason` mapping `labels_incomplete`/`pdf_floor` → `render_failed`, zero renders) with a bounded fix surface and a zero-render discriminator, so it is executable as reproduce-isolate-fix-regress while its acceptance criterion 1 stays Codex-owned and gated by an explicit "no artifact, no close" rule; and `ci.yml` is split so 248 authors two jobs and 234 authors `ci-config`, which matches [D1]'s final three fixed names without introducing a trivially-green placeholder. The four blocked tasks (210, 216, 233, 252) remain report-only: 210 and 252 need maintainer-hosted and registry state that does not exist, and 216/233 need verifier-owned dense fixtures, browsers and serial slots even though the Docker-denial claims are stale. 249 lands first so the Python lock is settled before any frozen-lock receipt is produced, and all five write disjoint artefacts except the two deliberately serialized files (`ci.yml` 248→234; the dependency-maintenance doc 248→234→251).

**Summary:** roadmap at `.ai/plans/85-multi-task-batch-210-252.md`; order **249 → 248 → 234 → 251 → 250**; **no task recommended to move from executable to blocked** — 250 is executable with a verifier-owned acceptance half and an explicit close gate.

## Codex review of the integrated batch

Reviewed 2026-12-05 on `feat/react` at `b1eaf35d`. The delivered changes were already present under rebased commit IDs. This section supersedes the pre-execution verdict above.

| Task | Decision | Evidence or owner |
| --- | --- | --- |
| 248, 234 | Accepted locally | `3457bc79`, `ca337084`, `f8b45c48`, `32c0307d`. Both workflows parse. Every referenced action uses an exact commit. Checkout credentials are unpersisted and each workflow grants `contents: read`. Offline configuration checks passed 7/7. The implementor's contracts, drift and backend results remain separate local receipts. |
| 249 | Accepted | `916ae5ef` changes only Polars and its runtime in the lock. `uv lock --check` passed, and both live production roles imported 2.2.0. The [scoped two-member replay](../research/249-polars-2-2-0-adoption.md) is the supplied comparison evidence. |
| 233 | Accepted | See [qualification below](#233-configurable-batch-qualification). |
| 251 | Reopened and ready | Weekly Renovate execution uses `--dry-run=extract`. Local platform lookup is needed for the requested candidate report. PR and daily scans are already delivered. [Renovate local platform](https://docs.renovatebot.com/modules/platform/local/) |
| 250 | Re-scoped and ready | Dense development G01–G11 PDF independently inspected, with 11 chart images at A3 size. Production task 233 fixture at `A20-54` rendered 11 figures in the browser. The PDF action displayed “A chart could not be rendered for export” twice with no PDF blob and no security policy violation on the clean isolated repeat. G01 generated a 420,045-byte PNG under the same policy. The first failing internal boundary remains unknown. |
| 258 | Ready | Independently reproduced `EmailStr` rejection of the generated `admin@mkobi.local` and acceptance of `admin@example.com`. The task preserves explicit and already-generated credentials. |
| 216 | In progress | 214 accepted as research. The view suite passed 112 tests. The read-only snapshot copy proved the original dashboard is absent from the current PG19 volume. Rebuild the 35-member fixture and run the matched campaign. [Verification](../research/216-theiss-dashboard-read-and-filter-verification.md#integrated-revision-b1eaf35d) |
| 210 | Blocked by maintainer publication and pilot | Local dependencies are satisfied. Read-only GitHub API still returned zero visible workflows. The maintainer publishes and provides a passing and a deliberate-failing PR run, then sets required checks on the selected target branch. Observed local job names are `ci-static-and-frontend`, `ci-backend-tests`, and `ci-config`. |
| 252 | Blocked | Requires accepted 210 plus maintainer confirmation of immutable registry tags, controlled identities and a rollback digest set or isolated first-pilot baseline. |

The PDF planner suite passed 26 tests, and the managed upload modal suite passed 34. GitHub verification used GET only. The review changed planning records and task files.

### 233 configurable batch qualification

- `mkobi-c01-233-dec05` used the production Compose profile, nginx, PostgreSQL 18, Redis and real API and worker images built from `b1eaf35d`. App image `017f1e8eca34`, worker `2822c2b486b5`, nginx `71b08364fd24`. Worker policy was 2 CPU and 2 GiB with swap disabled. The initial 500-member setting and 600 s admission window were effective on the public API.
- The 501-member request returned typed HTTP 422. PostgreSQL contained only the expected 35-, 36- and 500-member batches. The 35-member control published 2,563 aggregates. With one tiny source row per file, 500 uploads passed through the normal API and real worker and committed 11 aggregates at publication revision 1. These are functional counts for the bounded synthetic fixture.
- A 36-member batch admitted before restart retained its exact version-2 execution policy. After both roles restarted with a 35-member limit, a new 36-member request returned HTTP 422 and the accepted batch published all 36. The same browser bundle showed both advertised limits on the production path. The first restart was rejected because the expanded member and total overrides were incompatible. Pairing the overrides corrected startup. Codex recreated nginx to refresh its upstream address after the API restart.
- The migration ran to `000000000006`. A real downgrade refused with `IncompatibleDowngradeRefused`, citing the 500-member inventory, 436 high ordinals and retained accepted policies. Migration head and row counts stayed unchanged. Legacy fallback and upgraded schema compatibility also use the previously accepted 220 and 231 regression evidence.
- Scoped teardown left zero project containers, networks and volumes. Local sanitized receipt SHA-256 prefixes are `43fa2500f631` (publication) and `6cb9bfd66fc6` (restart). The production-like PDF refusal remains tracked separately under 250.
