---
phase: "02"
phase_name: "configuration-secrets"
id_prefix: "CFG"
mode: "problems-only"
report_status: "validated"
executor: "validator"
severity_taxonomy: ".kilo/commands/audit/phases/02-audit-configuration-secrets.md#severity-taxonomy"
code_ref: "d7ff8516"
---

# Audit Findings — Validation Report

## Summary

All nine findings in the configuration-and-secrets audit were re-derived against
commit `d7ff8516` and confirmed; none was rejected or re-typed. The highest
severity remains the startup refusal that can write a rejected credential into
the service log. One repository-hygiene finding carries an imprecise stated cause
and one remediation step that would not change anything on its own; that is
recorded as an adjustment and as a separate validation note rather than a
rejection, because the defect it reports is real.

## Scope

**Examined:** the nine audited findings `CFG-201`–`CFG-209`, their anchors,
evidence, severity bands, recommendations, the `CFG-` namespace, and the shared
template contract; `src/mkobi/config.py`, `src/mkobi/app.py`,
`docker/docker-compose.yml`, `docker/docker-compose.override.yml`,
`docker/.env.production`, `.gitignore`, `.dockerignore`,
`.ai/tools/verify_deployment_config.py`, `.github/workflows/ci.yml`,
`Makefile.ps1`, the configuration/security/deployment docs, and the two shipped
tests the report relies on; tree `d7ff8516`.

**Tools:** `git ls-files`, `git check-ignore -v`, `git grep`, `Select-String`,
`uv run --no-sync python` host reproductions, and static reading of the executing
paths.

**Not verified:** the audited report's container-image reproductions were not
re-executed this pass (host equivalents were run instead); no real production or
staging boot was available; the `config-check --contracts` lane was not run; no
frontend build was run.

## Distribution

| Severity | Audited | Confirmed | Rejected | Adjusted |
|---|---|---|---|---|
| CRITICAL | 0 | 0 | 0 | 0 |
| HIGH | 1 | 1 | 0 | 0 |
| MEDIUM | 5 | 5 | 0 | 1 |
| LOW | 3 | 3 | 0 | 0 |
| **Total** | **9** | **9** | **0** | **1** |

`Adjusted` is a subset of `Confirmed`: `CFG-203` keeps its band; its asserted
cause and one remediation step are corrected below. No severity band was
re-graded.

## Findings

| ID | Audited band | Disposition | Anchor resolved | Re-derived by |
|---|---|---|---|---|
| CFG-201 | HIGH | confirmed | yes | host run + static |
| CFG-202 | MEDIUM | confirmed | yes | host run + static |
| CFG-203 | MEDIUM | confirmed (adjusted) | yes | `git ls-files`/`check-ignore` |
| CFG-204 | MEDIUM | confirmed | yes | host run + static |
| CFG-205 | MEDIUM | confirmed | yes | `git grep` |
| CFG-206 | MEDIUM | confirmed | yes | `git grep` + docs |
| CFG-207 | LOW | confirmed | yes | `git ls-files` + scan |
| CFG-208 | LOW | confirmed | yes | static |
| CFG-209 | LOW | confirmed | yes | `git grep` |

### CFG-201 — [HIGH] — CONFIRMED

**Anchor:** `src/mkobi/config.py::JWTSettings.validate_secret_key` (class at
`config.py`, method present) — resolved. Secondary anchors `Settings` and
`src/mkobi/app.py::"config = get_config()"` also resolve (`app.py` line 52).
**Disposition:** confirmed. **Band:** HIGH retained.
**Re-derivation:** `hide_input_in_errors` is set nowhere in the tree;
`Settings.model_config` does not define it, so Pydantic's default
(`hide_input_in_errors=False`) applies. `get_config()` runs at `app.py` import
before `setup_logging`, so the `ValidationError` is uncaught and its text reaches
stderr. A host run reproduces the leak verbatim:

```text
$ ENV=production JWT__SECRET_KEY=leakedjwtsecret uv run --no-sync python -c "from mkobi.config import Settings; Settings(_env_file=None)"
pydantic_core._pydantic_core.ValidationError: 1 validation error for Settings
jwt.secret_key
  Value error, JWT secret key must be at least 32 characters for security [type=value_error, input_value='leakedjwtsecret', input_type=str]
```

A `model_validator(mode="after")` error was separately observed to carry a
truncated input mapping, matching the report's second disclosure path.
**Why this band:** the phase rubric places "secret values reaching standard
output, logs, error paths" in HIGH; the value is emitted automatically and
persisted by the container runtime. Not CRITICAL today because it requires a
misconfiguration and log-store access.
**Recommendation:** executable — `model_config = ConfigDict(...,
hide_input_in_errors=True)` is an existing Pydantic option and the report's
appendix shows it suppresses nested-model inputs. Wrapping the import-time call
is the alternative. No shipped test matches `input_value`, so the change is safe.

### CFG-202 — [MEDIUM] — CONFIRMED

**Anchor:** `src/mkobi/app.py::create_app` and
`src/mkobi/config.py::Settings._requires_production_guards` — resolved.
**Disposition:** confirmed. **Band:** MEDIUM retained.
**Re-derivation:** `_requires_production_guards` returns true for `STAGING` and
`PRODUCTION`; `create_app` gates the empty-origin refusal on
`config.environment == EnvironmentEnum.PRODUCTION` only. A host run shows the
staging `Settings` accepts an empty list while the shared predicate says the tier
is guarded:

```text
$ ENV=staging CORS_ORIGINS=[] ADMIN_USERNAME=... ADMIN_PASSWORD=... DATABASE__PASSWORD=... JWT__SECRET_KEY=<32+> uv run --no-sync python -c "..."
env= staging
cors= []
guards= True
```

The documentation promises a refusal in "production or staging" at
`docs/08-security/security-overview.md` and `docs/06-backend/configuration.md`.
**Why this band:** the rubric's MEDIUM includes an ineffective origin policy in
one variant; the tier fails closed (deny-all), so it is not HIGH.
**Recommendation:** executable — gate on the tier predicate and expose it
publicly. The report correctly notes that moving the check into `Settings` would
break `test_production_settings_without_cors_origins_fail_closed`, which asserts
construction succeeds with `cors_origins == []` (`tests/test_config.py` line
1903); that caveat is accurate.

### CFG-203 — [MEDIUM] — CONFIRMED (adjusted cause and one remediation step)

**Anchor:** `.gitignore::"!docker/.env.production"`,
`docker/.env.production::"REQUIRED: Copy this file to docker/.env.production"`,
`docs/11-guides/docker.md::"docker compose --env-file docker/.env.production"` —
all three resolve.
**Disposition:** confirmed. **Band:** MEDIUM retained.
**Re-derivation:** `git ls-files docker/.env.production` returns the path (tracked);
the header instructs copying the example onto itself and filling it; the Docker
guide's production recipe runs Compose against that same tracked path. Committed
values are placeholders, verified by
`tests/test_managed_import_env.py::test_templates_are_valid_dotenv_and_hold_no_secret_value`.
**Adjustment (asserted cause):** the report says `.gitignore` "negates the general
env-file ignore" for this path. There is no general rule that would ignore
`docker/.env.production`: `/.env.*` is root-anchored and `.env` matches only a
file literally named `.env`. `git check-ignore -v docker/.env.production` exits 1
(not ignored) and a sibling `docker/.env.production2` also exits 1. The negation
on line 165 is therefore redundant, and the file is tracked because the comment
block deliberately keeps `docker/` templates. The defect survives; its stated
mechanism does not.
**Recommendation:** the "change the header and guide to copy to an ignored path"
half is executable and sufficient. The "remove the `!docker/.env.production`
negation" step is a no-op by itself and would not untrack the file; executing it
alone would leave the defect in place. See `VAL-001`.

### CFG-204 — [MEDIUM] — CONFIRMED

**Anchor:** `src/mkobi/config.py::SecretsFileSource.__call__` — resolved
(`__call__` begins at `config.py` line 201; the existence test is inside it).
**Disposition:** confirmed. **Band:** MEDIUM retained.
**Re-derivation:** the branch is `if file_path.exists():` with no `else`; the only
diagnostic is the `OSError` warning after a successful existence check. A host run
with `JWT__SECRET_KEY_FILE` pointing at a non-existent path resolves the field to
`None` and logs nothing naming the variable or the file:

```text
$ ENV=development JWT__SECRET_KEY_FILE=C:\definitely\not\mounted\jwt_secret ... 
jwt.secret_key = None
```

The documentation describes the non-secret-field warning and the no-field debug
cases but not the configured-but-missing case.
**Why this band:** silent secret-provenance fallback is a policy/operational
defect; it is not HIGH because the shipped Compose supplies no `*_FILE` variables,
so the path is latent today.
**Recommendation:** executable — add a warning (or a secret-scoped refusal) in
`SecretsFileSource.__call__`. The rollout note (gate a refusal to secret-bearing
fields) is correct.

### CFG-205 — [MEDIUM] — CONFIRMED

**Anchor:** `src/mkobi/config.py::ChartsSettings` — resolved (class at
`config.py` line 1509; container field on `Settings` line 1691).
**Disposition:** confirmed. **Band:** MEDIUM retained.
**Re-derivation:** `git grep` over `src/` finds only the class definition and the
`Settings.charts` field; no `config.charts` / `settings.charts` read exists. The
`charts` hits elsewhere are dashboard-package data, not the settings group. The
generated catalog `docs/99-reference/configuration-reference.md` publishes all five
`CHARTS__*` names.
**Why this band:** the rubric names "unread configuration" under MEDIUM exactly.
**Recommendation:** substantiated but owner-gated — the report deliberately defers
deletion to an owner ruling (wire the consumer or mark the group reserved and
remove the operator-facing names). That is a correct reading of the dead-code
policy, but the recommendation offers alternatives and is not executable until the
owner decides; treat it as an open decision, not a ready patch.

### CFG-206 — [MEDIUM] — CONFIRMED

**Anchor:** `.ai/tools/verify_deployment_config.py::SYNTHETIC_INTERPOLATION`,
`.github/workflows/ci.yml::"verify_deployment_config.py rendered"`,
`Makefile.ps1::"function Invoke-ConfigCheck"` — all resolve.
**Disposition:** confirmed. **Band:** MEDIUM retained.
**Re-derivation:** CI contains a single invocation, `verify_deployment_config.py
rendered`. `Makefile.ps1`'s `config-check` does not call the verifier. The
verifier's `SETTINGS_GROUPS` covers `ManagedBatchSettings`, `DatabaseSettings`,
`DataSettings`, `UploadSettings` only; the source states "`Settings()` is never
constructed". Interpolation inputs are the `config-verify-placeholder…` literals.
So no automated environment resolves the shipped definition at a guarded tier.
**Why this band:** it is a representativeness gap in automated verification; the
guards are unit-tested directly and the rendered lane is documented as a static
projection, so no control is claimed to run and pass falsely.
**Recommendation:** executable with one dependency the report does not state —
constructing `Settings()` has side effects (`Settings.__init__` calls
`_ensure_upload_dir()` → `mkdir`, and `_log_security_warnings`), which is why the
verifier avoids it. The new gate must isolate or tolerate that side effect. See
Rollout Safety.

### CFG-207 — [LOW] — CONFIRMED

**Anchor:** `.gitignore::"*.log"` and `data/logs/app.json.log.1::"hash_password"`
— resolved (line 63; the token appears 1873 times in the file).
**Disposition:** confirmed. **Band:** LOW retained.
**Re-derivation:** `git ls-files --error-unmatch data/logs/app.json.log.1` succeeds;
`.gitignore` has only `*.log` (line 63) and no `*.log.*` rule. A scan for `eyJ`
JWT material, `postgresql://`/`redis://` DSNs and literal secrets found none; the
12 `secret_key` matches are the attribute name `JWT_SECRET_KEY` inside error text,
not a value. The file does contain runtime log records and Russian-language
messages (an English-only concern owned by phase 08), but no secret today.
**Why this band:** no secret is present now, so this is a secret-surface/hygiene
gap, not an observed exposure.
**Recommendation:** executable — add `*.log.*` and `data/logs/`, and confirm the
tracked sample's role before untracking it.

### CFG-208 — [LOW] — CONFIRMED

**Anchor:** `src/mkobi/config.py::DatabaseSettings.validate_password_not_placeholder`
— resolved (definition line 554; body `return v` at line 571).
**Disposition:** confirmed. **Band:** LOW retained.
**Re-derivation:** the registered `field_validator("password")` body is `return v`
with no predicate; it is referenced nowhere else and no test names it. The real
refusal is the `Settings`-level validator (`validate_production_credentials`) and
`Settings.DATABASE_URL`, so no production control is disabled.
**Why this band:** the phase rubric's HIGH example "a validation gate whose body
cannot fail" applies to the control in force. Here the hook is not the control —
the control lives at `Settings` and works — so the present-state effect is
maintainer confusion, which is LOW. This was reviewed as a potential re-grade and
retained deliberately; the tension is recorded rather than silently applied.
**Recommendation:** executable — remove the dead validator or move the predicate
into it and delete the `Settings` duplicate so one guard owns the rule.

### CFG-209 — [LOW] — CONFIRMED

**Anchor:** `docs/06-backend/configuration.md::"supplied as"` — resolved (line 430).
**Disposition:** confirmed. **Band:** LOW retained (documentation drift).
**Re-derivation:** the paragraph says the migration superuser credential is
"supplied as `DATABASE__ADMIN_PASSWORD` in the compose files for `db`/`migrate`".
`docker/docker-compose.yml` supplies `POSTGRES_PASSWORD` and `DATABASE__PASSWORD`
for `db`/`migrate`; `DATABASE__ADMIN_PASSWORD` appears only in the development
override, on `app` and `rq-worker`. A later paragraph in the same doc describes
the split, so the document contradicts itself.
**Why this band:** documentation-only drift with no runtime effect; it misdirects a
credential-rotation edit.
**Recommendation:** executable — correct the sentence to name
`DATABASE__PASSWORD` for `db`/`migrate` and scope `DATABASE__ADMIN_PASSWORD` to the
override and test stack. This is `DOC-UPDATE`, not a code change.

## Rejected Findings

None. All nine audited identifiers were independently reproduced on the executing
path and are retained; no finding was stale, duplicated, or unsupported.

## Merged Findings

None merged. The report's three "merge candidates" are cross-references, not
shared root causes, and remain distinct filings:
- `CFG-203` + `CFG-207` share the repository secret-surface *umbrella* but have
  different carriers and fixes (tracked deployment path vs rotation-suffix ignore).
- `CFG-202` + `CFG-206` share guarded-tier representativeness but different
  defects (a tier-predicate divergence vs no automated resolution).
- `CFG-201` + `CFG-208` share the startup-validation area but different defects
  (secret disclosure vs a vacuous hook).

## Validation Findings (VAL-)

Validation-level findings use the audit-defect scale and never share the `CFG`
table above.

### VAL-001 — [LOW] `CFG-203` cause and remediation step do not resolve against `.gitignore`

**Anchor:** `.gitignore::"!docker/.env.production"` — resolves, but the rule is
redundant. **Disposition:** confirmed (audit-output defect).
**Observation:** there is no rule that would ignore `docker/.env.production`;
`git check-ignore -v` exits 1 for it and for a non-existent sibling. The negation
therefore changes nothing, and the finding's "remove the negation" step would
leave the file tracked and the defect intact.
**Impact:** a maintainer executing the fix exactly as written would not remove the
hazard; the substantive step (copy to an ignored deployment path) must lead.
**Fix:** reword the finding to drop the non-existent "general env ignore", and make
"add an ignore rule for the deployment path and untrack/copy it" the operative
step.

### VAL-002 — [LOW] The phase's declared template path does not resolve

**Anchor:** `.kilo/commands/audit/phases/02-audit-configuration-secrets.md`
Report Output declares `.ai/audit/templates/audit-findings.md`.
**Disposition:** confirmed (tooling/template contract defect).
**Observation:** `.ai/audit/templates/audit-findings.md` is absent from the tree;
the shared template that actually resolves is `.codex/templates/audit-findings.md`.
The audited report's front matter points its `severity_taxonomy` at a path that
does resolve, so the report is readable, but the phase's declared template
contract does not.
**Impact:** a future run following the phase verbatim finds no template.
**Fix:** repoint the phase's Report Output at the template that ships, or restore
the missing `.ai/audit/templates/audit-findings.md`. Not repaired here.

## Fix Order

- **Dependencies:** `CFG-201` first and alone (import-time secret disclosure).
  `CFG-204` depends on the same secret-source review but is independent of
  `CFG-201`. `CFG-202` and `CFG-206` border the guarded-tier predicate; `CFG-206`
  must account for `Settings()` construction side effects before it can gate CI.
  `CFG-205` needs an owner ruling before any patch. `CFG-208` and `CFG-209` are
  isolated.
- **Cross-references (not merges):** `CFG-203`↔`CFG-207`, `CFG-202`↔`CFG-206`,
  `CFG-201`↔`CFG-208`.
- **Conflicting evidence:** `test_production_settings_without_cors_origins_fail_closed`
  blocks one *variant* of the `CFG-202` fix (emptiness in `Settings`), not the
  finding; the report scopes the fix to `create_app`, so there is no conflict.
- **Cross-phase ownership:** pool/capacity → 03, Redis/transport posture → 10,
  English-only wording → 08. The report declares and excludes all three; no
  finding is filed outside phase 02's scope.
- **Rollout risk:** see Rollout Safety.

## Cross-Finding Analysis

The three clusters the audited report names hold under re-derivation. Refusal
paths (`CFG-201`, `CFG-202`, `CFG-208`) are one boundary: a leak, a tier
divergence, and a vacuous hook. Secret material crossing the repository boundary
(`CFG-203`, `CFG-207`) and the runtime boundary (`CFG-204`) are the same class on
three carriers. Inventory truth (`CFG-205`) and gate representation (`CFG-206`)
undermine confidence in the catalog and the guards. `CFG-209` is documentation
drift that points the first cluster's remediation at the wrong name.

## Roadmap

1. `CFG-201` — suppress inputs on the settings model (highest return).
2. `CFG-202` — make the staging refusal real, or correct the docs; add the staging
   test.
3. `CFG-203` + `CFG-207` — separate the production deployment path from the
   tracked template and extend the ignore rules; apply `VAL-001` to the fix text.
4. `CFG-204` — report a configured-but-missing secret file.
5. `CFG-205` + `CFG-208` — resolve the unread chart group and the vacuous validator
   after an owner ruling.
6. `CFG-206` + `CFG-209` — add a guarded-tier resolution gate (with the side-effect
   guard) and fold in the doc correction.

## Rollout Safety

- **`CFG-201`:** hiding inputs changes only error text; a test matching `input_value`
  would break (none does). The nested-model property was confirmed.
- **`CFG-202`:** refusing empty origins in staging can stop a staging stack that
  currently starts; operators must set `CORS_ORIGINS` first.
- **`CFG-203`/`CFG-207`:** ignore changes do not affect already-tracked files;
  untracking/renaming must be a deliberate commit and must not delete a fixture.
  Per `VAL-001`, removing the negation alone is inert.
- **`CFG-204`:** a hard refusal could stop a deployment whose pointer was optional;
  gate it to secret-bearing fields.
- **`CFG-205`:** do not delete until the owner confirms the tokens are not reserved.
- **`CFG-206`:** constructing `Settings()` creates the upload directory and runs
  security-warning logging; the new gate must isolate those side effects or assert
  them deliberately.

## Appendices

### Appendix A — Coverage ledger

| Phase block | Reached | Items re-derived |
|---|---|---|
| 1. Source precedence / variant | indirectly | precedence order in `settings_customise_sources`; `CFG-204` fallthrough |
| 2. Name universes | yes | `CFG-205`, `CFG-209` |
| 3. Guarded preconditions | yes | `CFG-201`, `CFG-202`, `CFG-208` |
| 4. Secret provenance/surfaces | yes | `CFG-201`, `CFG-203`, `CFG-204`, `CFG-207` |
| 5. Tier divergence | yes | `CFG-202` |
| 6. Automated environments | yes | `CFG-206` |
| 7. Posture switches | not directly | no finding relies on it |
| 8. Unread/derived config | yes | `CFG-205` |
| 9. Vacuous configuration gates | yes | `CFG-208`, `CFG-206` |
| 10. Wrong defaults | not directly | no finding relies on it |

Not settled in this environment: the audited report's container-image runs were
not re-executed (host equivalents reproduced `CFG-201`, `CFG-202`, `CFG-204`); no
real production/staging boot; `config-check --contracts` not run. These are limits
on this validation, not findings.

### Appendix B — Finding-ID namespace ruling

The phase declares `CFG-`; the report mints `CFG-201`–`CFG-209`. In-source markers
`CFG-102`–`CFG-114` exist in `src/`, `frontend/`, `tests/` and `docs/` (distinct
values observed: 102,103,105,106,107,108,109,112,113,114). No `CFG-20x` marker
exists outside `.ai/audit`, and no prior findings file exists under `.ai/audit/`,
so there is no collision. Ruling: the declared namespace is reused and continued
at 201; no second namespace is minted; the historical markers are load-bearing
provenance, not drift.

### Appendix C — Template contract

Front matter carries `phase`, `phase_name`, `id_prefix`, `mode`, `report_status`,
`severity_taxonomy`, `code_ref` (and `executor` for this validated report), all
honest. In the audited report, every finding carries Anchor, Disambiguator, Checked,
Why this band, Problem, Repro, Impact, Root cause, Fix, Verify, Related. Anchors use
`path::Symbol` / `path::"token"` with no line-number locators in locator fields;
line numbers appear only inside pasted output. The reserved empty-state string is
not applicable (nine findings). `VAL-002` records the one template-path defect.

### Appendix D — Independent reproductions

```text
# CFG-201 (host)
pydantic_core._pydantic_core.ValidationError: 1 validation error for Settings
jwt.secret_key
  Value error, JWT secret key must be at least 32 characters for security [type=value_error, input_value='leakedjwtsecret', input_type=str]

# CFG-202 (host)
env= staging
cors= []
guards= True

# CFG-204 (host)
jwt.secret_key = None

# CFG-203 (static)
git ls-files docker/.env.production            -> docker/.env.production
git check-ignore -v docker/.env.production     -> exit 1 (not ignored)
git check-ignore -v docker/.env.production2    -> exit 1 (no general rule)

# CFG-207 (static)
git ls-files --error-unmatch data/logs/app.json.log.1 -> tracked
.gitignore:63:*.log
```

