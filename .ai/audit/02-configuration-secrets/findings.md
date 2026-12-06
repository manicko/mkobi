---
phase: "02"
phase_name: "configuration-secrets"
id_prefix: "CFG"
mode: "problems-only"
report_status: "draft"
severity_taxonomy: ".kilo/commands/audit/phases/02-audit-configuration-secrets.md#severity-taxonomy"
code_ref: "d7ff8516"
---

# Audit Findings — Configuration & Secret Material

## Summary

Nine problems were found in how the system declares, resolves and guards its configuration. One is high severity: when a credential is refused at startup, the refusal can print the rejected credential into the service log. The others concern a staging safety rule that is documented but not enforced, a documented production procedure that places real secrets into a file tracked by source control, configurable surface that is published to operators but changes nothing at runtime, silent handling of a missing secret file, and smaller documentation and repository-hygiene gaps. The broadest business consequence is that credentials can end up in log storage or repository history while the team believes those paths are closed.

## Scope

**Examined:** the settings object and its five sources (`src/mkobi/config.py`), every validator and guard, the secret-file source, the singleton, the startup refusals and CORS/document gates (`src/mkobi/app.py`), cookie posture (`src/mkobi/core/security.py`), the startup admin guard (`src/mkobi/db/starter.py`), all shipped env templates, the four Compose files, the Dockerfile and nginx edge, `.dockerignore`, `.gitignore`, the `Makefile.ps1` provisioning and `config-check` targets, `.ai/tools/{config_check,generate_config_catalog,verify_deployment_config}.py`, the CI workflow, `alembic/env.py`, the init scripts and the configuration/security/deployment docs.

**Tools:** `git grep`, `git ls-files`, `pwsh -File ./Makefile.ps1 config-check --offline` (exit 0, clean), `uv run --no-sync python`, `docker info`, and `docker run` on a pre-existing local `test-app` image (`mkobi-test-clever-mountain-f2abc7a1-test-app:latest`) with `src/` bind-mounted from this tree at `d7ff8516`, so the application code exercised is this tree's and the Python environment is the project's pinned image.

**Not verified:** a real production or staging boot (no deployment is available here); `docker compose --env-file docker/.env.production config` (it aborts on the unfilled `${VAR:?}` names); Redis authentication and the deployed container posture (phase 10); pool/connection capacity relations (phase 03); whether an empty staging allow-list is acceptable product policy (owner decision). `mkobi.app` cannot be imported on the Windows host (`libmagic` absent), so `create_app` reproductions ran in the container. The `config-check --contracts` lane was not run.

## Distribution

| Severity | Count |
|---|---|
| CRITICAL | 0 |
| HIGH | 1 |
| MEDIUM | 5 |
| LOW | 3 |

## Findings

| ID | Severity | Anchor | Title |
|---|---|---|---|
| CFG-201 | HIGH | `src/mkobi/config.py::JWTSettings.validate_secret_key` | Refused credential is echoed into stderr/container logs by the startup ValidationError |
| CFG-202 | MEDIUM | `src/mkobi/app.py::create_app` | Staging starts with an empty CORS allow-list although the docs promise a refusal |
| CFG-203 | MEDIUM | `.gitignore::"!docker/.env.production"` | Documented production procedure writes real secrets into a tracked file |
| CFG-204 | MEDIUM | `src/mkobi/config.py::SecretsFileSource.__call__` | A configured `*_FILE` whose file is missing is silently ignored |
| CFG-205 | MEDIUM | `src/mkobi/config.py::ChartsSettings` | Five `CHARTS__*` settings are published but read by nothing |
| CFG-206 | MEDIUM | `.ai/tools/verify_deployment_config.py::SYNTHETIC_INTERPOLATION` | No automated environment resolves the shipped definition at a guarded tier |
| CFG-207 | LOW | `.gitignore::"*.log"` | Rotated log file is tracked because the ignore rule misses `.log.N` |
| CFG-208 | LOW | `src/mkobi/config.py::DatabaseSettings.validate_password_not_placeholder` | Registered validator returns its input unchanged |
| CFG-209 | LOW | `docs/06-backend/configuration.md::"supplied as"` | Doc names a credential the production Compose files do not supply |

#### CFG-201 — [HIGH] Refused credential is echoed into stderr/container logs by the startup ValidationError

**Anchor:** `src/mkobi/config.py::JWTSettings.validate_secret_key`
**Anchor:** `src/mkobi/config.py::Settings`
**Anchor:** `src/mkobi/app.py::"config = get_config()"`
**Disambiguator:** `"JWT secret key must be at least 32 characters for security"`
**Checked:** ran
**Why this band:** taxonomy HIGH covers "secret values reaching standard output, logs, error paths". It is not CRITICAL: the value must first be misconfigured, and reading it still requires access to the log store; it is not MEDIUM because the leak is a credential, is automatic, and is persisted by the platform.
**Problem:** `Settings` is constructed at `app.py` import, before `setup_logging`. A refused credential raises a Pydantic `ValidationError`; Pydantic's default (`hide_input_in_errors=False`) embeds the offending value, and an uncaught exception at import prints the whole message to stderr, which Docker captures as the container log. `JWTSettings.validate_secret_key` embeds a short JWT secret verbatim; the `Settings` model validators embed a truncated input mapping that was observed to include the admin password.
**Repro:** in the pinned test image with `src/` mounted from this tree: `ENV=production`, valid admin/db values, `JWT__SECRET_KEY=leakedjwtsecret`, then `python -c "import mkobi.app"`. Observed on stderr: `Value error, JWT secret key must be at least 32 characters for security [type=value_error, input_value='leakedjwtsecret', input_type=str]`. On the host, `Settings(_env_file=None)` with `ADMIN_PASSWORD=admin` printed `input_value={'ENV': 'production', 'da...DMIN_PASSWORD': 'admin'}`.
**Impact:** the on-call developer, CI log readers and anyone with access to the container-log store or a support bundle receive the credential the system just rejected. A secret truncated by a quoting mistake is the exact case that reaches this path, so the leaked value is usually the real secret minus its tail.
**Root cause:** `hide_input_in_errors` is left at Pydantic's default on `Settings` and its nested models, and `get_config()` is invoked at module import outside any sanitising boundary.
**Fix:** set `hide_input_in_errors=True` in `Settings.model_config` (verified to propagate to nested-model errors), or wrap the import-time `get_config()` call and re-raise a message that names only the setting and the rule. Apply the same config to any settings model constructed standalone.
**Verify:** new test needed: `test_settings_validation_error_does_not_echo_secret`
**Related:** CFG-208, CFG-202

**Evidence — refused JWT secret in the container stderr** *(supports: "the rejected value is printed")*:
```text
pydantic_core._pydantic_core.ValidationError: 1 validation error for Settings
jwt.secret_key
  Value error, JWT secret key must be at least 32 characters for security [type=value_error,
input_value='leakedjwtsecret', input_type=str]
```
*(command: `docker run --rm -v "$PWD/src:/app/src:ro" -e ENV=production ... -e JWT__SECRET_KEY=leakedjwtsecret <pin> python -c "import mkobi.app"`)*

#### CFG-202 — [MEDIUM] Staging starts with an empty CORS allow-list although the docs promise a refusal

**Anchor:** `src/mkobi/app.py::create_app`
**Anchor:** `src/mkobi/config.py::Settings._requires_production_guards`
**Disambiguator:** `"CORS origins must be configured for production"`
**Checked:** ran
**Why this band:** taxonomy MEDIUM covers "ineffective … origin … policy in one variant". It is not HIGH: the effective policy is deny-all for browsers, so it fails closed rather than open. It is not LOW: the guarded tier is a declared deployment step and the documentation states a refusal that does not exist.
**Problem:** `create_app` gates its "origins must be set" refusal on `config.environment == EnvironmentEnum.PRODUCTION`, while the credential and origin guards in `Settings` (weak credentials, wildcard, placeholders) are gated on the shared `_requires_production_guards` predicate that includes `staging`. In staging, `Settings` accepts `CORS_ORIGINS=[]`, and `create_app` starts and logs `Configuring CORS with allowed origins: []`.
**Repro:** two runs in the pinned image with `src/` mounted: (1) `ENV=staging`, `CORS_ORIGINS=[]` → prints `STAGING_OK [] /openapi.json /docs`; (2) `ENV=production`, `CORS_ORIGINS=[]` → raises `ValueError: CORS origins must be configured for production`.
**Impact:** an operator who deploys the staging tier gets a service the documentation says cannot start, with every browser cross-origin call denied; staging therefore stops being evidence that the production CORS configuration is complete. Any script that treats a healthy staging container as "configuration accepted" is wrong.
**Root cause:** the app-level copy of the guard was written against the enum member rather than the tier predicate, so the two copies of "which tiers are hardened" disagree.
**Fix:** gate `create_app` on the existing predicate (`config._requires_production_guards`, exposed as a public property) instead of `== EnvironmentEnum.PRODUCTION`. Do not move the emptiness check into `Settings`: `tests/test_config.py::TestProductionServiceSettingsSurface.test_production_settings_without_cors_origins_fail_closed` asserts that construction succeeds with `cors_origins == []` and would block that variant.
**Verify:** new test needed: `test_staging_refuses_empty_cors_origins`
**Related:** CFG-206, CFG-209

**Evidence — staging vs production, same empty allow-list** *(supports: "only production refuses")*:
```text
{"level": "INFO", ... "message": "Configuring CORS with allowed origins: []", "function": "create_app"}
STAGING_OK [] /openapi.json /docs
---
{"level": "ERROR", ... "message": "CORS origins must be set in production environment", ...}
    raise ValueError("CORS origins must be configured for production")
ValueError: CORS origins must be configured for production
```

**Evidence — the documented staging refusal** *(supports: "the docs promise a refusal in staging")*:
```text
docs/08-security/security-overview.md:149: - **`allow_origins`** must be explicitly configured in production or staging — the application validates CORS configuration at startup and raises an error if origins are not set in production or staging mode
docs/06-backend/configuration.md:459: - The application validates CORS configuration at startup and raises an error if origins are not set in production or staging mode
```

#### CFG-203 — [MEDIUM] Documented production procedure writes real secrets into a tracked file

**Anchor:** `.gitignore::"!docker/.env.production"`
**Anchor:** `docker/.env.production::"REQUIRED: Copy this file to docker/.env.production"`
**Anchor:** `docs/11-guides/docker.md::"docker compose --env-file docker/.env.production"`
**Disambiguator:** `"docker/.env.production"`
**Checked:** static
**Why this band:** it is a secret-handling policy defect with a repository-history blast radius, but it is not CRITICAL today because the committed values are placeholders, verified by `tests/test_managed_import_env.py::test_templates_are_valid_dotenv_and_hold_no_secret_value`. Following the documented steps is what turns it into the CRITICAL case.
**Problem:** `.gitignore` negates the general env-file ignore for `docker/.env.production`, so the file is tracked. The Docker guide's production recipe runs `docker compose --env-file docker/.env.production` with no copy step, and the file's own header says "Copy this file to docker/.env.production and fill in all values", i.e. fill the tracked path itself. A production operator therefore writes the database superuser password, the application role password, the JWT signing key and the admin password into a version-controlled file.
**Repro:** static: `git ls-files docker/.env.production` succeeds and `.gitignore` negates the ignore for that path; the Docker guide's production recipe runs Compose against that same path; the file header instructs filling it. The adjacent development recipe copies to the ignored `docker/.env`, proving the safe pattern exists. Exact lines are in the evidence fence.
**Impact:** after one routine `git commit -a`, every holder of the repository and its history (including mirrors, forks and CI caches) receives live production credentials. The shipped placeholder test then fails, but only after the commit exists.
**Root cause:** the example and the deployment file were given one path, and the ignore rule was written to keep the example in the repository.
**Fix:** keep `docker/.env.production` as a comment-only example, remove the `!docker/.env.production` negation, and change the guide and header to copy it to an ignored path (for example `docker/.env.production.local` or the root `.env`) before filling it. Point the recipe at that ignored path.
**Verify:** new test needed: `test_production_env_template_is_not_a_deployment_path`
**Related:** CFG-207, CFG-204

**Evidence — tracked, force-included, and instructed to be filled** *(supports: "one path is both template and deployment file")*:
```text
.gitignore:165:!docker/.env.production
docker/.env.production:2:# REQUIRED: Copy this file to docker/.env.production and fill in all values before deployment
docs/11-guides/docker.md:571:docker compose --env-file docker/.env.production \
```

#### CFG-204 — [MEDIUM] A configured `*_FILE` whose file is missing is silently ignored

**Anchor:** `src/mkobi/config.py::SecretsFileSource.__call__`
**Disambiguator:** `"if file_path.exists()"`
**Checked:** ran
**Why this band:** a secret-provenance misconfiguration is absorbed without signal, which is a policy/operational defect (MEDIUM). It is not HIGH because the shipped Compose deployment uses no `*_FILE` variables at all, so the latent path is not exercised today; it is not LOW because the supported Docker-secrets path is the one affected.
**Problem:** the source skips a `*_FILE` variable when the path does not exist, with no log line. A present-but-missing pointer is therefore indistinguishable from an absent variable, and the field falls through to `.env`, YAML or the code default. Only an existing-but-unreadable file warns. The docs describe only the unreadable-file and wrong-field-name cases.
**Repro:** on the host, with `JWT__SECRET_KEY_FILE=/run/definitely/not/mounted/jwt_secret`, `JWT__SECRET_KEY` unset and a DEBUG handler on `mkobi.config`: `Settings(_env_file=None)` returns `jwt.secret_key = None`; the captured log contains no message mentioning the variable, the path or a skip.
**Impact:** an operator rotating a credential by repointing `JWT__SECRET_KEY_FILE`, `REDIS__PASSWORD_FILE` or `DATABASE__ADMIN_PASSWORD_FILE` to a secret that is not mounted (wrong name, wrong mount, not yet recreated) keeps the stale lower-priority value or `None` with no warning. The system then authenticates with the previous credential while the operator believes rotation is complete.
**Root cause:** the existence test has no `else` branch; the only diagnostics are for a missing field name and for a read failure after a successful existence check.
**Fix:** in `SecretsFileSource.__call__`, treat "configured pointer, missing file" as a distinct state: log a warning naming the variable and path (never the contents), or raise for secret-bearing fields so a hardened deployment cannot fall back silently.
**Verify:** new test needed: `test_configured_secret_file_missing_is_reported`
**Related:** CFG-203

**Evidence — missing pointer is silent** *(supports: "no warning is emitted")*:
```text
jwt.secret_key = None
captured logs = 'Using default admin username ...\nUsing default admin password ...\nConfiguration loaded: env=development, database_host=localhost, redis_host=localhost\nWeak admin username detected ...\nWeak admin password detected ...'
```
*(the five captured lines are unrelated startup warnings; none names `JWT__SECRET_KEY_FILE` or a missing file)*

**Evidence — the silent branch** *(supports: "only an existing file is read or reported")*:
```text
src/mkobi/config.py:245:            if file_path.exists():
src/mkobi/config.py:254:                    logger.warning(f"Failed to read secret file {file_path}: {e}")
```

#### CFG-205 — [MEDIUM] Five `CHARTS__*` settings are published but read by nothing

**Anchor:** `src/mkobi/config.py::ChartsSettings`
**Disambiguator:** `"default_colors"`
**Checked:** static
**Why this band:** taxonomy MEDIUM names "unread configuration". It is not HIGH: no security or delivery posture depends on these values. It is not LOW: the operator-facing catalog advertises five live environment controls that change nothing.
**Problem:** `ChartsSettings` declares `default_colors`, `layout.template`, `layout.margin`, `yoy.current_year_style.line` and `yoy.previous_year_style.line`; the catalog publishes them as `CHARTS__*`. No module in `src/` reads `config.charts` or any member; the only occurrences are the definition and the container field on `Settings`.
**Repro:** static: `git grep -n "config\.charts\|ChartsSettings" -- src/` returns only the class definition and the `Settings` field (evidence fence). The generated reference lists all five as settings.
**Impact:** an operator who sets a palette, a Year-over-Year line style or the Plotly template to satisfy a customer or an accessibility review sees no change, and diagnosing that costs a code read. The configuration catalog overstates the live control surface, which also weakens the value of the catalog as an inventory.
**Root cause:** the chart design tokens predate the SPA moving chart rendering to the client; the server-side group was left in place after its consumer disappeared.
**Fix:** investigate before changing anything (the dead-code policy). Either wire the consumer that the tokens were meant to serve, or mark the group as reserved/internal in the catalog and remove the `CHARTS__*` names from the operator-facing surface. The prior research note `.ai/research/configuration/213-deployment-policy-audit.md` classifies these as presentation tokens, so confirm the owner's intent first; do not delete on this finding alone.
**Verify:** new test needed: `test_every_published_setting_has_a_consumer_or_documented_exclusion`
**Related:** None

**Evidence — definition and container field only** *(supports: "no reader")*:
```text
src/mkobi/config.py:1509:class ChartsSettings(BaseModel):
src/mkobi/config.py:1691:    charts: ChartsSettings = ChartsSettings()
```

#### CFG-206 — [MEDIUM] No automated environment resolves the shipped definition at a guarded tier

**Anchor:** `.ai/tools/verify_deployment_config.py::SYNTHETIC_INTERPOLATION`
**Anchor:** `.github/workflows/ci.yml::"verify_deployment_config.py rendered"`
**Anchor:** `Makefile.ps1::"function Invoke-ConfigCheck"`
**Disambiguator:** `"config-verify-placeholder"`
**Checked:** static
**Why this band:** this is a representativeness gap in automated verification (MEDIUM). It is not HIGH: the guards are unit-tested directly, and the rendered lane is explicitly documented as a static projection, so no control is disabled. It is not LOW: the project's strongest configuration claims rest on these guards.
**Problem:** the environments that start the stack run at unguarded tiers (`development` for the override, `test` for the test Compose), with values supplied as literals in the Compose file. The only CI step that inspects the production definition runs `verify_deployment_config.py rendered`, which parses `docker compose config` output and, by design, never constructs `Settings`; its interpolation inputs are literal strings (`config-verify-placeholder…`). The verifier's `local` mode, the only mode that validates settings groups, is invoked by no Makefile target and no CI job; `runtime` likewise. So a change to the production definition that makes the guarded tier refuse at boot is not observed by any automated environment.
**Repro:** static: the CI workflow runs the `rendered` mode only (evidence fence); `Makefile.ps1` has no verifier target (`git grep verify_deployment_config -- Makefile.ps1` returns nothing); `_settings_group_checks` builds only `DatabaseSettings`, `ManagedBatchSettings`, `DataSettings` and `UploadSettings`, never `Settings`; the module comment states "`Settings()` is never constructed".
**Impact:** a removed required variable, a default that becomes a placeholder, or a bound that becomes unsatisfiable reaches a human production deploy before any gate reports it. The configuration catalog and Compose projection can be green while the shipped stack cannot boot.
**Root cause:** the verifier was designed as a read-only static projection and only its rendered lane was wired into CI; no lane constructs the top-level settings object from a rendered service environment.
**Fix:** add a gate (CI step and/or a `Makefile.ps1` target) that constructs `Settings` at `ENV=production` — and once at `ENV=staging` — from a sanitised set of synthetic strong values plus the rendered service environment, asserting either a clean resolution or a refusal for the expected reason. Do not reuse the literal placeholder values for this, because they would be refused for the wrong reason.
**Verify:** new test needed: `test_production_settings_resolve_from_rendered_compose`
**Related:** CFG-202, CFG-203

**Evidence — the rendered lane's literal inputs** *(supports: "synthetic literals, no Settings construction")*:
```text
.ai/tools/verify_deployment_config.py:205:    "DATABASE__PASSWORD": "config-verify-placeholder",
.ai/tools/verify_deployment_config.py:206:    "DATABASE__ADMIN_PASSWORD": "config-verify-placeholder",
.ai/tools/verify_deployment_config.py:207:    "MKOBI_APP_PASSWORD": "config-verify-placeholder",
.ai/tools/verify_deployment_config.py:208:    "JWT__SECRET_KEY": "config-verify-placeholder-jwt-secret",
```

**Evidence — the only invocation site** *(supports: "rendered only, CI only")*:
```text
.github/workflows/ci.yml:248:          uv run --no-sync python .ai/tools/verify_deployment_config.py rendered \
```

#### CFG-207 — [LOW] Rotated log file is tracked because the ignore rule misses `.log.N`

**Anchor:** `.gitignore::"*.log"`
**Anchor:** `data/logs/app.json.log.1::"hash_password"`
**Disambiguator:** `"*.log"`
**Checked:** static
**Why this band:** LOW: no secret is present in the tracked artefact today (the sampled lines carry placeholder origins, test e-mail addresses and hashing messages only), so this is a secret-surface and hygiene gap rather than an observed exposure.
**Problem:** `*.log` matches only names ending in `.log`. A rotation artifact named `app.json.log.1` is therefore not ignored, and one is tracked at the repository root data tree. `LOGGING__LOG_FILE` remains a supported sink with a rotating file handler, so a future log line that carries a credential or a connection string would be committed by the same path.
**Repro:** static: `git ls-files --error-unmatch data/logs/app.json.log.1` succeeds; the ignore rule is `*.log` (evidence fence); the tracked file contains JSON log records from `logging.handlers.RotatingFileHandler`.
**Impact:** a future secret-bearing log line is preserved in repository history and in every clone, with no ignore rule to stop it; the tracked sample demonstrates that runtime logs are reaching the version-control surface.
**Root cause:** the ignore pattern covers the terminal extension but not rotation suffixes, and the sample artifact was never removed from tracking.
**Fix:** ignore `*.log.*` and the `data/logs/` tree in `.gitignore`, and confirm whether the committed sample is a fixture; if it is not, untrack it. If it is a fixture, move it under `tests/` so the log directory stays untracked.
**Verify:** new test needed: `test_rotation_artifacts_are_ignored`
**Related:** CFG-203

**Evidence — the tracked rotation artifact** *(supports: "the ignore rule does not cover it")*:
```text
.gitignore:63:*.log
data/logs/app.json.log.1
```
*(second line is the output of `git ls-files --error-unmatch data/logs/app.json.log.1`)*

#### CFG-208 — [LOW] Registered validator returns its input unchanged

**Anchor:** `src/mkobi/config.py::DatabaseSettings.validate_password_not_placeholder`
**Disambiguator:** `"This validator runs before we know the environment"`
**Checked:** static
**Why this band:** LOW: a vacuous control that cannot fail, but the real refusal exists at the `Settings` layer, so no production control is disabled. It is not MEDIUM because the effect is confusion, not a bypass.
**Problem:** `validate_password_not_placeholder` is decorated as a `field_validator` on `DatabaseSettings.password` and its body is `return v` with no predicate. Every construction invokes it, and it can never refuse anything. The comment explains the deferral, but the hook remains, so a reader or a future test can believe the nested model enforces the placeholder rule.
**Repro:** static: the function body is `return v`; no test references it; the real check is `Settings.validate_production_credentials` and `Settings.DATABASE_URL`.
**Impact:** a maintainer who adds or moves a nested-model test can conclude the wrong layer owns the guard, and the duplicate-looking hook invites a second, divergent implementation later.
**Root cause:** enforcement was moved up to `Settings`, but the now-empty validator was left registered.
**Fix:** remove `DatabaseSettings.validate_password_not_placeholder`, or move the real predicate into it and delete the `Settings` duplicate so exactly one guard owns the rule. Do not leave a validator whose body cannot fail.
**Verify:** new test needed: `test_database_settings_validators_can_fail`
**Related:** CFG-201

**Evidence — the no-op body** *(supports: "returns its input unchanged")*:
```text
src/mkobi/config.py:554:    def validate_password_not_placeholder(cls, v: str | None) -> str | None:
src/mkobi/config.py:569:        # Note: This validator runs before we know the environment.
src/mkobi/config.py:571:        return v
```

#### CFG-209 — [LOW] Doc names a credential the production Compose files do not supply

**Anchor:** `docs/06-backend/configuration.md::"supplied as"`
**Disambiguator:** `"supplied as"`
**Checked:** static
**Why this band:** LOW: documentation-only drift with no runtime effect, but it directs a hardening change at a name no production service reads.
**Problem:** the configuration doc states that the superuser credential used for migrations is "supplied as `DATABASE__ADMIN_PASSWORD` in the compose files for `db`/`migrate`". The production base file supplies `POSTGRES_PASSWORD` to `db` (from `DATABASE__PASSWORD`) and `DATABASE__PASSWORD` with `DATABASE__USER=postgres` to `migrate`; `DATABASE__ADMIN_PASSWORD` is supplied only by the development override, to `app` and `rq-worker`.
**Repro:** static: `git grep -n DATABASE__ADMIN_PASSWORD -- docker/docker-compose.yml docker/docker-compose.override.yml` returns only the two override lines; the base file has none.
**Impact:** an operator who rotates the migration credential by editing `DATABASE__ADMIN_PASSWORD` leaves the actual migration connection on `DATABASE__PASSWORD`, so the intended rotation does not happen and the old superuser password stays in force.
**Root cause:** the paragraph was written before the Compose role split, when the admin name served the migration connection.
**Fix:** update the paragraph to name `DATABASE__PASSWORD` for `db`/`migrate` and to scope `DATABASE__ADMIN_PASSWORD` to the development override's `app`/`rq-worker` (and the test stack).
**Verify:** new test needed: `test_configuration_doc_names_match_compose_credentials`
**Related:** CFG-203

**Evidence — only the dev override supplies it** *(supports: "production files do not")*:
```text
docker/docker-compose.override.yml:184:      DATABASE__ADMIN_PASSWORD: ${DATABASE__ADMIN_PASSWORD:?DATABASE__ADMIN_PASSWORD must be set}
docker/docker-compose.override.yml:258:      DATABASE__ADMIN_PASSWORD: ${DATABASE__ADMIN_PASSWORD:?DATABASE__ADMIN_PASSWORD must be set}
docs/06-backend/configuration.md:430:  test-database administration, supplied as `DATABASE__ADMIN_PASSWORD` in the compose
```

## Fix Order

- **Dependencies:** CFG-201 first and alone (startup validation; the only credential-exposure item). CFG-202 depends on a product decision about whether staging is a supported tier; if it is not, the fix is documentation instead. CFG-203 and CFG-207 share the ignore-rule root and can land together. CFG-205 needs an owner ruling (reserved or unread) before any change. CFG-206 is independent of the code findings and can land in any order.
- **Merge candidates:** CFG-203 + CFG-207 (repository secret-surface ignore rules); CFG-202 + CFG-206 (guarded-tier representativeness); CFG-201 + CFG-208 (the one refusal path and its vacuous sibling).
- **Conflicting evidence:** none. `tests/test_config.py::TestProductionServiceSettingsSurface.test_production_settings_without_cors_origins_fail_closed` conflicts with one *possible* CFG-202 fix (moving the emptiness check into `Settings`), not with the finding; the finding is scoped to `create_app`.
- **Cross-phase conflicts:** connection/pool capacity relations were observed but belong to phase 03 and are not filed here. Redis having no password in the Compose stack is a transport/posture concern owned by phase 10. The tracked rotated log also violates the English-only convention, which is phase 08's; only its secret-surface aspect is filed here.
- **Rollout risk:** CFG-201: hiding inputs changes only error text; any test matching the message text stays green, but a test matching `input_value` would break. CFG-202: making staging refuse empty origins could stop an existing staging stack that relies on the current start; the operator must set `CORS_ORIGINS` first. CFG-203/CFG-207: ignore-rule changes affect files already tracked, so the untracking/renaming must be a deliberate commit and must not delete a test fixture. CFG-204: a hard refusal for a missing secret file could stop a deployment whose pointer was optional; gate the refusal to secret-bearing fields. CFG-205: do not delete until the owner confirms the tokens are not reserved.

## Cross-Finding Analysis

The findings cluster into three mechanisms. First, refusal paths that disclose or diverge: CFG-201 (the refusal prints the refused secret), CFG-202 (the refusal exists in one tier only) and CFG-208 (a refusal hook that cannot refuse) share the same startup-validation area; fixing the error boundary and the tier predicate together closes the cluster. Second, secret material crossing the repository boundary: CFG-203 (real secrets written to a tracked file) and CFG-207 (rotation artifacts escaping the ignore rule) are the same class of defect on two carriers; CFG-204 is the same class at runtime, where a secret pointer that cannot resolve is silently replaced by a lower-priority value. Third, configuration that exists but does nothing or is not exercised: CFG-205 (published but unread) and CFG-206 (definition never resolved at the guarded tier) reduce confidence in the catalog as an inventory and in the guards as a gate.

## Roadmap

1. **Now (credential exposure).** CFG-201: set `hide_input_in_errors` on the settings model or sanitise the import-time failure. One-line change, highest return.
2. **Next (guarded tier).** CFG-202: make the staging refusal real or delete the claim from the docs; add the staging case to `create_app` tests.
3. **Next (repository boundary).** CFG-203 and CFG-207: separate the production template from the deployment path, extend the ignore rules, untrack the rotation artifact.
4. **Then (secret resolution).** CFG-204: report a configured-but-missing secret file.
5. **Then (inventory truth).** CFG-205 and CFG-208: resolve the unread chart group and remove the vacuous validator; decide the owner's intent first.
6. **Then (gate representativeness and docs).** CFG-206: add one automated construction of `Settings` from the rendered production environment, and fold the CFG-209 doc correction into the same documentation pass.

## Appendices

### Appendix A — Credential disclosure through the startup ValidationError

Host reproduction (short JWT secret on `Settings`):
```text
$ uv run --no-sync python -   # ENV=production, JWT__SECRET_KEY=shortsecret, other values strong
TYPE ValidationError
STR: 1 validation error for Settings
jwt.secret_key
  Value error, JWT secret key must be at least 32 characters for security [type=value_error, input_value='shortsecret', input_type=str]
    For further information visit https://errors.pydantic.dev/2.13/v/value_error
```
*(supports: "the refused JWT secret is embedded verbatim")*

Host reproduction (weak admin password on `Settings`):
```text
TYPE ValidationError
STR: 1 validation error for Settings
  Value error, Admin password is too common. Please choose a more secure password. [type=value_error, input_value={'ENV': 'production', 'da...DMIN_PASSWORD': 'admin'}, input_type=dict]
```
*(supports: "the truncated input mapping can include the admin password")*

Container reproduction (the deployed image path, `import mkobi.app`):
```text
$ docker run --rm -v "$PWD/src:/app/src:ro" -e ENV=production -e JWT__SECRET_KEY=leakedjwtsecret ... \
    mkobi-test-clever-mountain-f2abc7a1-test-app:latest python -c "import mkobi.app"
pydantic_core._pydantic_core.ValidationError: 1 validation error for Settings
jwt.secret_key
  Value error, JWT secret key must be at least 32 characters for security [type=value_error,
input_value='leakedjwtsecret', input_type=str]
```
*(supports: "the value reaches stderr, which the container runtime records")*

Verification that the recommended suppression works for nested models (synthetic models, parent config only):
```text
OUTER-ONLY: 1 validation error for Outer | inner.secret |   Value error, too short [type=value_error] |     For further information visit https://errors.pydantic.dev/2.13/v/value_error
```
*(supports: "hide_input_in_errors on the parent hides nested inputs")*

### Appendix B — Staging versus production `create_app`

```text
$ docker run ... -e ENV=staging -e 'CORS_ORIGINS=[]' ... python -c "from mkobi.app import create_app; ..."
{"timestamp": "2026-12-05 22:38:28", "level": "INFO", "service": "mkobi", "message": "Configuring CORS with allowed origins: []", "module": "app", "function": "create_app", "taskName": null}
{"timestamp": "2026-12-05 22:38:28", "level": "WARNING", "service": "mkobi", "message": "Static directory '/app/frontend/dist' not found or missing index.html. React SPA will not be served. Run 'cd frontend && npm run build' first.", "module": "app", "function": "_setup_static_files", "taskName": null}
STAGING_OK [] /openapi.json /docs

$ docker run ... -e ENV=production -e 'CORS_ORIGINS=[]' ... python -c "from mkobi.app import create_app; create_app()"
{"timestamp": "2026-12-05 22:38:39", "level": "ERROR", "service": "mkobi", "message": "CORS origins must be set in production environment", "module": "app", "function": "create_app", "taskName": null}
    raise ValueError("CORS origins must be configured for production")
ValueError: CORS origins must be configured for production
```
*(supports: "the same empty allow-list is accepted in staging and refused in production")*

The staging `Settings` half is also reproducible without the application image:
```text
$ ENV=staging CORS_ORIGINS=[] ... uv run --no-sync python
STAGING Settings constructed; environment = staging
cors_origins = []
_requires_production_guards = True
```
*(supports: "Settings accepts it and the shared predicate says the tier is guarded")*

### Appendix C — Missing `*_FILE` pointer

```text
$ JWT__SECRET_KEY_FILE=/run/definitely/not/mounted/jwt_secret ENV=development uv run --no-sync python
jwt.secret_key = None
captured logs = 'Using default admin username in development environment - set ADMIN_USERNAME for production use\nUsing default admin password in development environment - set ADMIN_PASSWORD for production use\nConfiguration loaded: env=development, database_host=localhost, redis_host=localhost\nWeak admin username detected: ADMIN_USERNAME uses a known weak value. Set a secure username for production use.\nWeak admin password detected: ADMIN_PASSWORD uses a known weak/placeholder value. Set a secure password for production use.\n'
```
*(supports: "no message names the configured file; the field silently resolves to None")*

### Appendix D — Passing checks used as methodology (not findings)

```text
$ pwsh -NoProfile -File ./Makefile.ps1 config-check --offline
config-check --offline
  [pass] offline.catalog: the configuration catalog and both generated document blocks are current
  [pass] offline.openapi-artifact: .ai/context/openapi.json is canonical and publishes every projected contract bound
  [pass] offline.constraints-projection: every committed projection matches the OpenAPI artifact
  [pass] offline.generated-modules: both generated modules keep their generated-file headers
  [pass] offline.managed-batch-compose: app and rq-worker forward all 17 managed-batch keys
  [pass] offline.batch-dto-bounds: the batch DTOs keep a live member bound and no static maxItems
  [pass] offline.ui-limits: the upload feature reads its policy from the advertised capability
verdict: clean (exit 0)
```
*(supports: "the catalog and the local projections are current; no finding is raised against them")*

### Appendix E — Identifier namespace

Historical identifiers `CFG-102` through `CFG-114` are referenced by `src/mkobi/app.py`, `frontend/src/shared/config/env.ts`, `tests/test_config.py`, `tests/test_cors.py`, `tests/test_openapi.py` and the configuration/deployment docs from earlier audits. No findings file exists under `.ai/audit/` in this checkpoint, so there is no file-level collision, but minting `CFG-101`–`CFG-114` would collide with those references. This pass therefore mints `CFG-201`–`CFG-209`; the `CFG-` prefix is preserved.

