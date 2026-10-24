---
audit_phase: 02-configuration-secrets
source_plan: .ai/audit/99-validation/02-configuration-secrets-validated-findings.md
code_context: .ai/plans/_code-context/19-configuration-secrets-code-context.md
code_context_authority: verified at HEAD 2d2af02; overrides every stale line anchor in the source plan
source_head: 2d2af02
findings_discharged: CFG-101 … CFG-114 (14 validated findings, 6 roadmap steps)
blocks: 6
status: complete
outcome: PASS (final validator, 2026-10-24)
---

# Phase 02 — Configuration & Secrets: Remediation Execution Plan

- **Status:** **COMPLETE — PASS.** All six blocks landed and validated; docs pass committed.
- **Commits:** B1 `cb2cfb0` · B2 `1bc4aa1` · B3 `2733cbd` · B4 `5bd8160` · B5 `4f35509` · B6 `3e9d343` · docs `475bdc5` · integration fix `6a8b52a`.
- **Final gates:** backend `test` 1699 passed · `lint` clean · `typecheck` clean · `fe-test` 243 passed · `fe-lint` clean.
- **Validation note:** the final validator caught one cross-block integration gap (B5 added `CorsOriginsPlaceholder` to `enums.py` without registering it in `SERVER_ONLY_FAMILIES`); fixed in `6a8b52a` and re-validated green.
- **Written:** 2026-10-24 · **Source HEAD:** `2d2af02`.
- **Source of truth:** `.ai/audit/99-validation/02-configuration-secrets-validated-findings.md`
  (§Roadmap, §Rollout Safety, §Cross-Finding Analysis).
- **Verified state:** `.ai/plans/_code-context/19-configuration-secrets-code-context.md` (per-finding
  present/absent, per-step verification, discrepancies, owner questions, test-coverage, semantic anchors).
- **Read-only inputs:** everything under `.ai/audit/**` and the code-context report. **No audit file is
  edited.** No code is changed by the planning stages.
- **Scope rule:** every target is a **symbol, module, class, function, config key, file or component — never
  a line number.** Line numbers appear only as evidence quotes.
- **Not a redesign.** Where the report says "executable as written", that is honored verbatim.

---

## (a) Owner decisions (pre-selected, recommended options)

Per the execution instruction ("if questions to Product Owner — select recommended option and continue"),
all five owner questions raised in the code context are resolved to the recommended option. These are
binding for the blocks below:

| # | Finding | Selected option | Rationale |
|---|---|---|---|
| 1 | CFG-101 | **(a)** Drop the module-scope throw; rely on `getApiBaseUrl()`'s same-origin default. Invert `env.test.ts`. | Smallest change; `nginx.conf.template` already serves `/api/v1` same-origin. Hard-coding into the Dockerfile would re-create CFG-113. |
| 2 | CFG-111 | **(a)** Delete `.env.docker`. | Untracked, ignored on both axes, zero tracked consumers; credentials already in `.env`. |
| 3 | CFG-112 | **(a)** Give `staging` the production guard set via one shared predicate. | Preserves the declared tier; removes five-way duplication. |
| 4 | CFG-107 | **(a)** Delete the five dead `Settings` properties. | Zero readers in tracked `src/`; update the `Key Properties` table. |
| 5 | CFG-105 | **(a)** Drop the seven unreachable `WEAK_SECRETS` entries. | The 32-char length guard owns short values; `change_me`-prefixed values are already caught by `is_placeholder_credential`. |

**Guardrail:** each of these is a *shape* change to the configuration surface. The two that change runtime
behaviour (CFG-103 fallback, CFG-106 refusal) carry explicit rollout notes in §(e) and must be called out in
their commit messages.

---

## (b) Execution DAG

```
B1  CFG-101  Frontend bundle boot fix            (frontend only)      ─┐
B2  CFG-113  Declare API prefix once + derive    (backend + frontend) ─┤ independent of each other;
                                                                        │ B2 must not regress B1
B3  CFG-103 + CFG-110  Last-resort inversions    (config.py, app.yaml, db/starter.py, .env.example, docs)
B4  CFG-106 + CFG-108 + CFG-105  Credential predicates  (config.py, tests)
B5  CFG-104 + CFG-111 + CFG-114 + CFG-109  Honest templates  (config.py, enums.py, .env*, docs)  ── depends_on B3, B4
B6  CFG-112 + CFG-107  Tier & property gaps      (config.py, enums.py, docs)                   ── independent
```

**Edges:**

1. **B1 → nothing.** Frontend-only, highest priority, lands first. Independent of every other block.
2. **B1 → B2** (soft, ordering): B2 must keep B1 green. The frontend test touched by B1 is the same file B2 updates; land B1 first so B2 edits a stable assertion.
3. **B3, B4, B5, B6 all touch `config.py`** — they are **strictly serialized** (one Implementor at a time, and overlapping edits to the same module create merge conflicts). Order among them: **B3 → B4 → B5** (the roadmap's steps 3 → 4 → 5; B5 rewrites the templates B3/B4 corrected so it depends on both), and **B6 last** (shape-only, easier to review once the surface has stopped moving).
4. **B5 depends_on B3 and B4** — hard edge: B5 rewrites `.env.example` and the CORS/credential documentation that B3 and B4 also change; doing it first would rewrite the same lines twice.
5. **B2 → B5** (soft): B5 touches `enums.py` and `config.py`; B2 touches `app.py`. No file overlap, but they must not run in parallel because the Implementor runs one at a time.

**Linear execution order (the DAG is effectively a chain due to the `config.py` concentration):**

```
B1 → B2 → B3 → B4 → B5 → B6
```

---

## (c) Block definitions

Each block lists: goal, findings, semantic scope, dependencies, agent roles required, risks, and a task
skeleton the Planner refines into the `task_template.yaml` shape before the Implementor runs.

---

### B1 — Un-break the production SPA bundle (CFG-101)

- **Findings discharged:** CFG-101 (CRITICAL).
- **Goal:** The production SPA must not throw during module evaluation; `getApiBaseUrl()`'s same-origin
  default stands.
- **Semantic scope:**
  - `frontend/src/main.tsx` — remove the module-scope `validateEnv()` call (and its import if unused after).
  - `frontend/src/shared/config/env.ts` — retain `getApiBaseUrl()` / `DEFAULT_API_BASE_URL`; remove or neuter
    the fatal `validateEnv()` guard so no production build throws.
  - `frontend/src/shared/config/env.test.ts` — **invert** the assertion that a production build throws;
    assert the default resolution instead.
- **Dependencies:** none.
- **Agent roles required:** **Validator** (independent plan review — this is the CRITICAL deployment blocker
  and touches a shipped build surface). No Auditor/Researcher needed: the fix is fully specified and the
  alternative was decided in §(a).
- **Risks:**
  - Blast radius is the whole deployment (every page blank today), but the fix is small and reversible.
  - The one shipped test currently **encodes the defect** — must change in the same commit.
  - Operators who set `VITE_API_URL` at build time will have it ignored in favour of the same-origin default;
    harmless in the shipped nginx topology. Note in commit body.
- **Acceptance:** `npm run build` under `frontend/` emits a bundle with **no** `Missing required environment
  variable` string and no unconditional throw before `createRoot`; `env.test.ts` passes with the inverted
  assertion; frontend lint/tests green.

---

### B2 — Declare the API prefix once, then derive (CFG-113 + durable half of CFG-101)

- **Findings discharged:** CFG-113 (MEDIUM); completes CFG-101's durable fix.
- **Goal:** One declared backend prefix constant that all route registrations read; the SPA default derives
  from it rather than restating `/api/v1`.
- **Semantic scope:**
  - `src/mkobi/app.py` — replace the eleven literal `include_router(..., prefix="/api/v1")` calls with a
    single declared constant (module constant or a settings field; choose the one that matches existing
    patterns — a `Final[str]` module constant in a fitting location is the simplest).
  - `frontend/src/shared/config/env.ts` — make `DEFAULT_API_BASE_URL` derive from the single declaration
    (or document the single source of truth if a build-time derivation is not feasible).
  - `frontend/src/shared/config/env.test.ts` — assert the SPA default equals the backend's mounted prefix.
  - `docker/nginx/nginx.conf.template` — keep the `/api` proxy; correct/align the comment citing the prefix.
- **Dependencies:** B1 (soft ordering — must not regress the boot fix).
- **Agent roles required:** **Researcher** (multiple viable approaches for "declare once" — module constant
  vs settings field vs generated type — with architectural implications and a wide blast radius across
  every route registration). **Validator** (wide blast radius on route mounting).
- **Risks:**
  - The eleven-call migration touches every route registration — the full backend suite must be green.
  - A partial application leaves some routers on the old literal; do it in one change.
- **Acceptance:** grep finds **one** declared prefix source; all eleven registrations read it; the SPA
  default traces to it; full `.\Makefile.ps1 test` green.

---

### B3 — Close the last-resort-source inversions (CFG-103, CFG-110)

- **Findings discharged:** CFG-103 (HIGH), CFG-110 (LOW).
- **Goal:** The fallback a deployment gets when it omits a name is the least-privileged one; dead
  `migration_script_path` plumbing is resolved.
- **Semantic scope:**
  - `src/mkobi/settings/app.yaml` — remove `user: postgres` under `database`; update the trailing comment.
  - `.env.example` — correct `DATABASE__USER` to `mkobi_app` (or remove; see B5 — B5 owns the full template
    rewrite, **B3 only changes the value** so B5's rewrite sees the corrected line).
  - `src/mkobi/config.py` — `migration_script_path` field: **delete** (owner decision — investigation complete,
    zero reads) OR, if a relocation feature is intended, add an explanatory comment. Recommended: delete.
  - `src/mkobi/db/starter.py` — `DatabaseStarterConfig.migration_script_path` parameter + assignment: delete
    with the field.
  - `src/mkobi/app.py` — remove the `migration_script_path=...` pass-through.
  - `docs/06-backend/configuration.md` — record that the migration tree location is governed by
    `script_location` in `alembic.ini` via `%(here)s`.
- **Dependencies:** none (but must precede B5).
- **Agent roles required:** **Validator** (CFG-103 changes a deployment fallback — a deliberate break with a
  rollout note). No Researcher: the fix direction is unambiguous.
- **Risks:** Any environment relying on the `postgres` fallback will start connecting as `mkobi_app` and fail
  with an authentication error (correct direction, must be a deliberate break). Document in the commit body
  and in the deployment docs.
- **Acceptance:** resolving `Settings` with `DATABASE__USER` omitted yields `database.user == "mkobi_app"`;
  `migration_script_path` has zero occurrences in `src/` and `app.yaml`; docs updated.

---

### B4 — Make the credential predicates single-sourced (CFG-106, CFG-108, CFG-105)

- **Findings discharged:** CFG-106 (MEDIUM), CFG-108 (MEDIUM), CFG-105 (LOW) — **one mechanism, one change**.
- **Goal:** Every credential guard calls the shared helpers; no field keeps a narrower predicate.
- **Semantic scope:**
  - `src/mkobi/config.py`:
    - `Settings.validate_production_credentials` — add `is_weak_credential(db_admin_password, WEAK_PASSWORDS)`
      and a length floor against `ADMIN_PASSWORD_MIN_LENGTH`.
    - `Settings._log_security_warnings` — replace the three inline membership tests with
      `is_weak_credential(...)`; add the `is_placeholder_credential(...)` clause for `database.password` and
      `admin_password`.
    - `JWTSettings.WEAK_SECRETS` — drop the seven entries unreachable under the 32-char guard; keep the two
      reachable long entries; add one comment line documenting the division of labour (length guard owns
      short values).
  - `tests/test_config.py` — pin: production refuses weak `DATABASE__ADMIN_PASSWORD`; the `CHANGE_ME_*`
    development warning fires; the remaining `WEAK_SECRETS` entries are reachable.
  - `docs/06-backend/configuration.md` — correct the credential table (the password rows are not symmetric).
- **Dependencies:** B3 (serialized `config.py` edits).
- **Agent roles required:** **Validator** (CFG-106 is the **only** change in the roadmap that can make a
  currently-accepted configuration refuse at boot).
- **Risks:** A production deployment running `DATABASE__ADMIN_PASSWORD` with a weak superuser password will
  refuse at boot after the upgrade — intended, must ship with a deployment-doc note. No shipped production
  compose is affected (`app` block sets no `DATABASE__ADMIN_*`).
- **Acceptance:** production tier with `DATABASE__ADMIN_PASSWORD=postgres` is refused; development tier with
  `CHANGE_ME_*` emits the warning; the reduced `WEAK_SECRETS` keeps both long entries; new tests green.

---

### B5 — Make every operator-facing template honest (CFG-104, CFG-111, CFG-114, CFG-109)

- **Findings discharged:** CFG-104 (MEDIUM), CFG-111 (LOW), CFG-114 (LOW), and CFG-109's message.
- **Goal:** Templates only declare names the stack honors; the placeholder vocabulary is a `StrEnum`; the CORS
  refusal stops naming origins the operator never wrote.
- **Semantic scope:**
  - `.env.example` — delete the unread names (`DEBUG`, `RECREATE_TEST_DB`, `AUTO_MIGRATE`,
    `MIGRATION_SCRIPT_PATH`, `ALEMBIC_INI_PATH`, `JWT__ACCESS_TOKEN_EXPIRE_MINUTES`,
    `UPLOAD__ALLOWED_EXTENSIONS`); move the three test host ports into a comment block naming
    `docker/docker-compose.test.yml` as their only consumer and stating the test stack is invoked without
    `--env-file`. (CFG-104)
  - `.env.docker` (repo root) — **delete** (owner decision). (CFG-111)
  - `src/mkobi/models/enums.py` + `src/mkobi/config.py` — move `CORS_ORIGINS_PLACEHOLDERS` into a
    `StrEnum`/`Final[frozenset[str]]` in `enums.py` following the `MimeTypeEnum` precedent; import it in
    `config.py`. Add the coverage test asserting every placeholder origin in `docker/.env.*` and
    `.env.example` is a member. (CFG-114)
  - `src/mkobi/settings/app.yaml` — drop the `cors_origins` list so the YAML layer contributes no CORS
    origins (the development override already supplies one); this makes the Compose default the only
    placeholder that can arrive, so the refusal stops naming `app.yaml` origins. (CFG-109)
  - `docs/10-deployment/security-checklist.md`, `docs/11-guides/docker.md`,
    `docs/10-deployment/deployment.md` — correct the host-port and CORS documentation in the same pass.
  - `tests/test_config.py` — placeholder-coverage test.
- **Dependencies:** **B3** and **B4** (hard edge — templates and credential docs are rewritten once, not
  twice).
- **Agent roles required:** **Validator** (doc + template correctness; the CORS layering change alters what a
  non-Compose run resolves).
- **Risks:** Removing the `app.yaml` CORS list changes what a non-Compose, non-env-file run resolves —
  belongs with the documentation correction.
- **Acceptance:** `.env.example` declares only honored names; `.env.docker` gone; `CORS_ORIGINS_PLACEHOLDERS`
  is an enum in `enums.py` with a coverage test; the CORS refusal names only the Compose-supplied
  placeholder.

---

### B6 — Close the tier and the property gaps (CFG-112, CFG-107)

- **Findings discharged:** CFG-112 (LOW), CFG-107 (MEDIUM).
- **Goal:** One shared gate predicate covering `production` + `staging`; no dead `Settings` properties.
- **Semantic scope:**
  - `src/mkobi/config.py` — introduce one predicate (`environment in (PRODUCTION, STAGING)`) and adopt it at
    all five gate sites (admin credentials, debug mode, placeholder CORS, production credentials,
    `DATABASE_URL`); adopt in **one change**, not incrementally.
  - `src/mkobi/config.py` — delete the five dead properties (`jwt_secret_key`, `jwt_algorithm`,
    `frontend_dist_dir`, `admin_user`, `admin_pass`).
  - `docs/06-backend/configuration.md` — correct the `Key Properties` table to what survives; call out the
    `jwt_secret_key` removal explicitly in the commit.
  - `tests/test_config.py` — assert `staging` inherits the production guards.
- **Dependencies:** none (serialized last: shape-only, easiest to review once the surface is stable).
- **Agent roles required:** **Validator** (wide blast radius: five independent gate sites).
- **Risks:** Changing the gate set is small but the five sites are independent today; a partial application
  would leave them disagreeing — must land as one change.
- **Acceptance:** `staging` with `DEBUG=true` / weak credentials / `CORS_ORIGINS=["*"]` is refused exactly as
  `production`; the five properties are gone; the enum table matches; tests green.

---

## (d) Agent-role summary

| Block | Auditor | Researcher | Planner | Validator | Implementor |
|---|---|---|---|---|---|
| B1 (CFG-101, CRITICAL) | — | — | yes (light) | **yes** | 1 |
| B2 (CFG-113, wide blast) | — | **yes** | yes | **yes** | 1 |
| B3 (CFG-103 HIGH + CFG-110) | — | — | yes | **yes** | 1 |
| B4 (CFG-106/108/105) | — | — | yes | **yes** | 1 |
| B5 (CFG-104/111/114/109) | — | — | yes | **yes** | 1 |
| B6 (CFG-112/107) | — | — | yes | **yes** | 1 |

Auditors were already used for the global Step-0 code context; no block requires a second audit. A
Researcher is required only for B2 (choose the single-declaration approach). Every block carries a
Validator because all touch production configuration or a shipped build surface.

---

## (e) Rollout safety (from the report, carried forward)

- **B1** changes observable browser behaviour and touches one shipped test (`env.test.ts`), which encodes
  the defect and must change in the same commit. Operators who build-time-set `VITE_API_URL` will see it
  ignored in favour of the same-origin default — harmless in the shipped nginx topology; note for
  cross-origin deployments.
- **B3** changes what a deployment resolves when it omits a name; environments relying on the `postgres`
  fallback will start connecting as `mkobi_app` and fail with an authentication error (correct direction;
  a deliberate break).
- **B4** contains the only change that can make a currently-accepted configuration refuse at boot (weak
  `DATABASE__ADMIN_PASSWORD` in production). Intended; ship with a deployment-doc note. No shipped
  production compose sets the field.
- **B5** changes documentation operators copy from; doc corrections must land with the template corrections
  in the same pass. No runtime behaviour change.
- **B6** changes which tier a refusal applies to; the predicate must be adopted at all five sites in one
  change.

**Schema:** nothing in this roadmap touches a schema — no Alembic migration, no database rollback.

---

## (f) Per-finding disposition ledger

| Finding | Band | Block | Disposition |
|---|---|---|---|
| CFG-101 | CRITICAL | B1 (+ B2 durable) | fix frontend throw; invert test |
| CFG-113 | MEDIUM | B2 | declare prefix once; derive SPA default |
| CFG-103 | HIGH | B3 | remove `app.yaml` superuser default; correct `.env.example` |
| CFG-110 | LOW | B3 | delete dead `migration_script_path` plumbing |
| CFG-106 | MEDIUM | B4 | add weak/length clauses to superuser field |
| CFG-108 | MEDIUM | B4 | call shared helpers in `_log_security_warnings` |
| CFG-105 | LOW | B4 | drop 7 unreachable `WEAK_SECRETS` entries |
| CFG-104 | MEDIUM | B5 | delete inert `.env.example` names; fix host-port docs |
| CFG-111 | LOW | B5 | delete `.env.docker` |
| CFG-114 | LOW | B5 | move placeholder set to `enums.py` + coverage test |
| CFG-109 | MEDIUM | B5 | drop `app.yaml` CORS list; refusal names only Compose default |
| CFG-112 | LOW | B6 | shared `production`+`staging` predicate at all 5 sites |
| CFG-107 | MEDIUM | B6 | delete 5 dead properties; correct `Key Properties` table |
| CFG-102 | MEDIUM | B6 (doc-only) | document constructor-kwargs-lowest-priority in `config.py` docstring + `configuration.md` |

> CFG-102's recommendation is documentation-only (the code order is conventional and is left as-is). It is
> folded into B6, which already touches the `configuration.md` source-priority area, to avoid a second pass
> over the same file.

---

## (g) Definition of done

1. All fourteen `CFG-*` findings discharged per the ledger in §(f).
2. Each block implemented, locally validated (tests, lint, typecheck), and committed **separately** with a
   conventional-commit message naming the findings and the rollout note where applicable.
3. Documentation updated per `docs/00-overview/doc-maintenance-rules.md`, committed separately.
4. Final independent validation passed (plan completeness, integration, architecture, regressions, gates,
   docs, no unrelated changes).
