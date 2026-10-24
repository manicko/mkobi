---
phase: 02-configuration-secrets
source_plan: .ai/audit/99-validation/02-configuration-secrets-validated-findings.md
source_head: 2d2af02
verified_head: 2d2af02
verified_at: 2026-10-24
author: auditor
authority: overrides every stale line anchor in the source plan
---

# `{code_context}` — Phase 02: Configuration & Secrets (Step 0)

> This file is the authoritative code-context report for phase 02 remediation. Where the source plan
> and this report disagree, **this report wins** (the plan's anchors exhibit the systematic drift it
> itself records as VAL-02-001). The source plan is at `.ai/audit/99-validation/` and is never edited.

## HEAD Identity

| Field | Value |
|---|---|
| **Commit SHA** | `2d2af022ea6dd5f53f748cadb2befc84df9d5136` |
| **Date verified** | 2026-10-24 |
| **Source plan** | `.ai/audit/99-validation/02-configuration-secrets-validated-findings.md` |
| **Working tree** | Concurrent peer work present (modified docs, untracked `.ai/tasks/RB*.yaml`, `.ai/plans/18-*.md`, `.ai/audit/99-validation/zz-code_context-report.md`). **No file cited by a CFG finding is among the dirty set.** |

All anchors below are resolved against the working tree at the SHA above, not the plan's cited lines.

---

## Per-Finding Table (CFG-101 … CFG-114)

| ID | Final Band | Verdict | Still present? (at 2d2af02) | Current anchor (semantic) |
|---|---|---|---|---|
| **CFG-101** | CRITICAL | CONFIRMED | **present** | `frontend/src/main.tsx` module-scope `validateEnv()`; `frontend/src/shared/config/env.ts` `validateEnv()` throw + `DEFAULT_API_BASE_URL`; `docker/Dockerfile` `frontend-builder` stage; `frontend/src/shared/config/env.test.ts` asserts the throw |
| **CFG-103** | HIGH | CONFIRMED | **present** | `src/mkobi/settings/app.yaml` `database.user: postgres`; `src/mkobi/config.py` `DatabaseSettings.user` default `mkobi_app`; `.env.example` `DATABASE__USER=postgres` |
| **CFG-102** | MEDIUM | CORRECTED | **present** | `Settings.settings_customise_sources` tuple ends with `init_settings`; sole `Settings()` call has no kwargs; tests use `_env_file` only |
| **CFG-104** | MEDIUM | CONFIRMED | **present** | `.env.example` inert names (`DEBUG`, `RECREATE_TEST_DB`, `AUTO_MIGRATE`, `MIGRATION_SCRIPT_PATH`, `ALEMBIC_INI_PATH`, `JWT__ACCESS_TOKEN_EXPIRE_MINUTES`, `UPLOAD__ALLOWED_EXTENSIONS`, `DATABASE__USER`) + test host ports interpolated only by `docker-compose.test.yml` |
| **CFG-106** | MEDIUM | CONFIRMED | **present** | `Settings.validate_production_credentials` — `db_admin_password` gets only placeholder + emptiness clauses; `WEAK_PASSWORDS` contains `postgres` |
| **CFG-107** | MEDIUM | CORRECTED | **present** | 5 dead `Settings` properties: `jwt_secret_key`, `jwt_algorithm`, `frontend_dist_dir`, `admin_user`, `admin_pass`; `configuration.md` "Key Properties" table |
| **CFG-108** | MEDIUM | CONFIRMED | **present** | `Settings._log_security_warnings` three inline membership tests, no `is_placeholder_credential` clause |
| **CFG-109** | MEDIUM | CONFIRMED | **present** | `CORS_ORIGINS_PLACEHOLDERS`; production CORS gate; `app.yaml` `cors_origins` list; compose `CORS_ORIGINS` default |
| **CFG-113** | MEDIUM | CORRECTED | **present** | 11 `include_router(..., prefix="/api/v1")` calls in `app.py`; no shared constant; `env.ts` literal; `vite.config.ts` `/api` proxy; `nginx.conf.template` `/api` proxy |
| **CFG-105** | LOW | CORRECTED | **present** | `JWTSettings.WEAK_SECRETS` (9 entries); `validate_secret_key` length guard precedes membership test |
| **CFG-110** | LOW | CONFIRMED | **present** | `migration_script_path` — field in `config.py`, `app.yaml`, passed via `app.py` into `DatabaseStarterConfig`, assigned in `db/starter.py`, **zero reads** |
| **CFG-111** | LOW | CORRECTED | **present** | `.env.docker` at repo root: untracked, ignored by `.gitignore` + `.dockerignore`; 6 assignments |
| **CFG-112** | LOW | CONFIRMED | **present** | `EnvironmentEnum.STAGING`; five guards gated on `PRODUCTION` only; zero `staging` refs in `docker/` / `Makefile.ps1` |
| **CFG-114** | LOW | CONFIRMED | **present** | `CORS_ORIGINS_PLACEHOLDERS: ClassVar[set[str]]`; `MimeTypeEnum` precedent in `models/enums.py` |

**All fourteen findings remain present at `2d2af02`.** No finding was fixed by concurrent work since 2026-10-05.

### VAL Defects (report-level, all confirmed)

VAL-02-001 (line drift), VAL-02-002 (reflowed evidence), VAL-02-003 (false premise on `.env.production`),
VAL-02-004 (CFG-106 title backwards), VAL-02-005 (CFG-107 phantom symbols), VAL-02-006 (nonexistent
`api/router.py` + unrelated `config.py:96`), VAL-02-007 (static reproduction counted as runtime),
VAL-02-008 (missing front-matter).

---

## Per-Roadmap-Step Verification

| Step | Goal | Report's stated current state accurate? | Executable as written? |
|---|---|---|---|
| **1** | Un-break production bundle (CFG-101) | **Yes** — defect intact | Yes. Direction is an owner question (recommended: drop the throw, rely on same-origin default). |
| **2** | Declare API prefix once, then derive (CFG-113 + durable CFG-101) | **Yes** — 11 literals, no constant | Yes, but its stated first step ("derive from the backend's declared prefix") **cannot** be taken until the backend declares the prefix once. |
| **3** | Close last-resort inversions (CFG-103, CFG-110) | **Yes** — both intact | Yes. CFG-103 changes a deployment fallback (rollout note required). |
| **4** | Single-source credential predicates (CFG-106, 108, 105) | **Yes** — all three intact | Yes. CFG-106 is the only change that can refuse a currently-accepted config. |
| **5** | Honest operator templates (CFG-104, 111, 114, 109 message) | **Yes** — all intact | Yes. Depends on steps 3 & 4 to rewrite templates once. |
| **6** | Close tier/property gaps (CFG-112, CFG-107) | **Yes** — both intact | Yes. CFG-112 gate change has wide blast radius (5 independent sites). |

---

## Discrepancies & Risks

1. **`config.py` concentration** — carries 8 findings (CFG-102,103,105,106,107,108,109,110,112). Any change has broad blast radius; blocks touching it must not overlap in time.
2. **CFG-101 is the deployment blocker** — no browser-based verification of the production tier is possible until it is fixed.
3. **CFG-113 blocks its own fix** — a single backend prefix constant must exist before the SPA can derive from it.
4. **No `env_file:` directive anywhere** — `.env*` reaches containers only through Compose `.env` interpolation (`Makefile.ps1` uses `--env-file .env` for dev) or operator-invoked `--env-file docker/.env.production`. `.env.docker` (CFG-111) is genuinely unreachable.
5. **Superuser co-residence** — `docker-compose.override.yml` and `docker-compose.yml` `migrate` supply `DATABASE__ADMIN_USER: postgres` alongside the admin password.
6. **Line anchors in the source plan have drifted** (VAL-02-001). Downstream tasks must use semantic anchors from this report.

---

## Blocking Owner Questions (resolved by recommended option per execution instruction)

| # | Finding | Question | Options | **Selected (recommended)** |
|---|---|---|---|---|
| 1 | CFG-101 | Fix direction | (a) drop the throw, rely on same-origin default; (b) required Dockerfile `ARG` | **(a)** smallest change; nginx already serves `/api/v1` same-origin. `env.test.ts` must be inverted. |
| 2 | CFG-111 | `.env.docker` disposition | (a) delete; (b) keep + document | **(a) delete** — untracked, ignored, zero tracked consumers; credentials already in `.env`. |
| 3 | CFG-112 | `staging` tier | (a) give it production guards via shared predicate; (b) remove `STAGING` from enum | **(a) give it the guards** — preserves the declared tier, removes five-way duplication. |
| 4 | CFG-107 | 5 dead `Settings` properties | (a) delete; (b) keep | **(a) delete** — zero readers in tracked `src/`; update `Key Properties` table. |
| 5 | CFG-105 | `WEAK_SECRETS` short entries | (a) drop the 7 unreachable; (b) pad to ≥32 | **(a) drop** — length guard owns short values; `change_me` prefix already caught in production. |

---

## Test-Coverage Notes

| Finding | Test file | Current coverage | Required change |
|---|---|---|---|
| CFG-101 | `frontend/src/shared/config/env.test.ts` | asserts production throw | **Invert** — encodes the defect |
| CFG-113 | `frontend/src/shared/config/env.test.ts` | asserts literal `/api/v1` | Update to derived value; add cross-language assertion |
| CFG-102 | `tests/test_config.py` | none | Pin constructor-kwargs-lowest-priority behaviour (or document) |
| CFG-103 | `tests/test_config.py` | none | Assert `database.user` default when `DATABASE__USER` omitted |
| CFG-106 | `tests/test_config.py` | none | Assert production refuses weak `DATABASE__ADMIN_PASSWORD` |
| CFG-108 | `tests/test_config.py` | none | Pin the `CHANGE_ME_*` warning |
| CFG-114 | `tests/test_config.py` | none | Assert placeholder set covers template origins |
| CFG-107 | `tests/test_config.py` | none | (Regression) assert removed properties absent |
| CFG-112 | `tests/test_config.py` | none | Assert `staging` inherits production guards |
| CFG-105 | `tests/test_config.py` | none | Assert remaining `WEAK_SECRETS` reachable |

---

## Semantic Anchors (per finding)

### CFG-101
- `frontend/src/main.tsx` — `validateEnv()` module-scope call
- `frontend/src/shared/config/env.ts` — `DEFAULT_API_BASE_URL`, `getApiBaseUrl()`, `validateEnv()`
- `frontend/src/shared/config/env.test.ts` — production-throw assertion
- `docker/Dockerfile` — `frontend-builder` stage, `npm run build`
- `docker/nginx/nginx.conf.template` — `/api` proxy
- `.dockerignore` — `.env*` exclusion

### CFG-103
- `src/mkobi/config.py` — `DatabaseSettings.user` default `mkobi_app`
- `src/mkobi/settings/app.yaml` — `database.user: postgres`
- `.env.example` — `DATABASE__USER`
- `docker/docker-compose.yml` — `migrate` / `app` / `rq-worker` role literals

### CFG-102
- `src/mkobi/config.py` — `Settings.settings_customise_sources` tuple (ends with `init_settings`), docstring
- `docs/06-backend/configuration.md` — source-priority list

### CFG-104
- `.env.example` — inert names + test host ports
- `Makefile.ps1` — `$TestCompose` (no `--env-file`)
- `docs/11-guides/docker.md`, `docs/10-deployment/deployment.md` — host-port documentation

### CFG-105
- `src/mkobi/config.py` — `JWTSettings.WEAK_SECRETS`, `validate_secret_key`

### CFG-106
- `src/mkobi/config.py` — `Settings.validate_production_credentials`, `WEAK_PASSWORDS`
- `src/mkobi/db/starter.py` — `ensure_admin_user`, `is_weak_admin_password`
- `docs/06-backend/configuration.md` — credential table

### CFG-107
- `src/mkobi/config.py` — the five dead `Settings` properties
- `docs/06-backend/configuration.md` — "Key Properties" table

### CFG-108
- `src/mkobi/config.py` — `Settings._log_security_warnings`, `is_weak_credential`, `is_placeholder_credential`

### CFG-109
- `src/mkobi/config.py` — `CORS_ORIGINS_PLACEHOLDERS`, production CORS gate
- `src/mkobi/settings/app.yaml` — `cors_origins`
- `docker/docker-compose.yml`, `docker-compose.override.yml` — `CORS_ORIGINS` defaults
- `docs/10-deployment/security-checklist.md`

### CFG-110
- `src/mkobi/config.py` — `migration_script_path` field
- `src/mkobi/settings/app.yaml` — `migration_script_path`
- `src/mkobi/app.py` — pass into `DatabaseStarterConfig`
- `src/mkobi/db/starter.py` — `DatabaseStarterConfig.migration_script_path`
- `alembic.ini` — `script_location`
- `.env.example` — `MIGRATION_SCRIPT_PATH`

### CFG-111
- `.env.docker` (repo root, untracked)
- `.gitignore`, `.dockerignore`
- `.ai/context/commands.md`, `.env.example`

### CFG-112
- `src/mkobi/models/enums.py` — `EnvironmentEnum`
- `src/mkobi/config.py` — the five `== PRODUCTION` gates
- `docker/docker-compose*.yml`, `Makefile.ps1`

### CFG-113
- `src/mkobi/app.py` — 11 `include_router(..., prefix="/api/v1")` calls
- `frontend/src/shared/config/env.ts` — `DEFAULT_API_BASE_URL`
- `frontend/src/shared/config/env.test.ts`
- `frontend/vite.config.ts`
- `docker/nginx/nginx.conf.template`
- `docs/07-frontend/` (frontend configuration surface — missing)

### CFG-114
- `src/mkobi/config.py` — `CORS_ORIGINS_PLACEHOLDERS`
- `src/mkobi/models/enums.py` — `MimeTypeEnum` precedent
- `.kilo/rules/project.md` — StrEnum rule
