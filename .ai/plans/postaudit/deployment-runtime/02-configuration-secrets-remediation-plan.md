# 02 — Configuration and secrets remediation plan

## Source and coverage

Source report: [02-configuration-secrets-validated-findings.md](../../../audit/99-validation/02-configuration-secrets-validated-findings.md).

| Finding | Disposition | Implementation or closure |
| --- | --- | --- |
| CFG-201 | Fix here first | Redact invalid settings input at Pydantic's presentation boundary, including nested fields and whole-settings validator errors. |
| CFG-202 | Fix here | Reuse the guarded-tier predicate in the app factory and refuse unset/empty origins in staging and production. |
| CFG-203 | Fix here | Rename the tracked file to `docker/.env.production.example`, and ignore the live `docker/.env.production` path explicitly. |
| CFG-204 | Fix here | Make configured unreadable/missing secret-file input visible while preserving settings-source precedence initially. |
| CFG-205 | Fix here, deletion deferred | Keep the unused group as reserved compatibility data, label it unused in generated inventory, and withdraw operator guidance to set it. Removal has no operational benefit until an owner can confirm the compatibility contract. |
| CFG-206 | Fix here | Add a guarded-tier settings-resolution lane to the verification command and CI alongside static Compose projection. |
| CFG-207 | Fix here | Extend ignore coverage and untrack generated runtime logs. The config inventory calls this tracked file generated, and a reference search found no test fixture dependency. |
| CFG-208 | Fix here | Remove the identity field validator and keep the actual tier-aware credential guard at `Settings` level. |
| CFG-209 | Fix here | Correct the migration credential mapping and documented dev/test-only admin field. |
| VAL-001 | Fix here with CFG-203 | Existing gitignore negation is redundant. Rename the tracked placeholder file and add a real ignore rule for the instantiated path. |
| VAL-002 | Handled in [01](01-process-architecture-remediation-plan.md) | Shared tooling repair will update phase 02's template link to the shipped canonical file. |

## Decision and rationale

`src/mkobi/config.py::Settings` owns the guarded-tier credential decisions. `app.py` owns when the web service needs valid CORS configuration. `Pydantic` renders rejected values before app logging is configured, and the app factory currently applies its own, narrower tier check. Hide the input representation at settings validation, keep errors field-specific, and expose a public guarded-tier property that both the current settings validators and the app factory use. Settings-only consumers such as config tooling can still instantiate an empty origin list, while serving in either guarded tier requires an explicit origin list.

Keep the tracked template and private deployment path distinct by name. The template remains placeholder-only and the live Compose argument stays `--env-file docker/.env.production`. Existing installs retain their live values across that transition through an operator-controlled move before checkout or through a retained external env file, and the runbook has to make that sequence explicit. `*_FILE` warnings identify the configured variable and missing or unreadable condition without logging secret contents or the raw path. Preserve successful-secret and fallback source precedence. Use the already generated inventory for the charts reservation, without introducing runtime chart configuration alongside the actual presentation owners in [16](../dashboard-chart-performance/16-chart-presentation-contract-remediation-plan.md).

The existing verifier keeps a deliberate static, render-only contract. Add a separate guarded validation mode that constructs real settings and exercises app creation against selected sanitized service environments from disposable rendered inputs. Keep its filesystem and environment effects in a subprocess using a temporary upload directory. Preserve the existing render/runtime distinction and exit contract.

## Implementation sequence

1. **Redaction first.** Extend the existing `Settings.model_config` with `hide_input_in_errors=True` without replacing other options. Review validation exception logging at settings/bootstrap boundaries. Where structured diagnostics are explicitly emitted, use sanitized field/type output that excludes input and context containing values. Retain the exception class and failure behavior. Reuse the guard for any direct Settings entry point the new verifier invokes.
2. **Policy and diagnostics.** Make `Settings._requires_production_guards` a public predicate and update all internal uses and `create_app`. Remove the no-op database password field validator and leave the working guard and migration DSN ownership in place. In `SecretsFileSource.__call__`, handle absent and unreadable files for recognized secret settings with consistent redacted warnings. Keep the current distinction for known non-secret and unknown field names. Before deploying the CORS change, provision and verify explicit staging origins. Coordinate concurrent `app.py` changes with [01](01-process-architecture-remediation-plan.md) and [10](10-production-ops-remediation-plan.md).
3. **Repository boundary.** Rename only the placeholder file in git, add an anchored ignore for `docker/.env.production`, add a rotated log pattern and ignore generated `data/logs/`. Remove the tracked rotated log from the index through the normal review path. Update `.env.example`, Docker/Compose usage comments, deployment/security and capacity guides, live command examples, and tests referencing the tracked template. Leave historical audit/task paths intact. Stage release instructions before operator checkouts so existing edited live files can first be moved to a private location, then restored at the ignored path. Keep the production dotenv behavior consumed by 10's backup and TLS lanes.
4. **Configuration truth.** Mark `ChartsSettings` reserved and unused in its owning metadata and generated catalog via `.ai/tools/generate_config_catalog.py`, keeping accepted env fields for compatibility. Update `docs/06-backend/configuration.md`: production DB initialization uses `POSTGRES_PASSWORD`, migrate gets `DATABASE__PASSWORD`, and dev/test admin credentials use their separately documented setting. The inventory/documentation and repository boundary can run in parallel with steps 1–2.
5. **Guarded verifier.** Extend `.ai/tools/verify_deployment_config.py`, wire the new mode into `.github/workflows/ci.yml` and make it callable from `Makefile.ps1::Invoke-ConfigCheck`. Use synthetic strong-looking credentials, explicit CORS lists and per-case temporary paths, with a clean environment for each subprocess. Test both production and staging using resolved inputs, assert the runtime checks are enabled, and require intentional negative cases to refuse invalid config with safe diagnostics. Use the resulting projection test for [10](10-production-ops-remediation-plan.md)'s required deployment settings and its runtime smoke for live behavior. Keep service secrets and raw resolved YAML out of CI output. Publish trusted compose contracts incrementally so the verifier can be implemented before the independent ops changes.

## Acceptance criteria

- `tests/test_config.py` and a fresh process exercising real startup failure show a useful field locator and no synthetic secret value in stderr or structured diagnostic output, including a nested credential and an after-validator failure. A valid configuration is still accepted.
- Staging and production app factories reject an empty origin list and accept an explicitly allowed origin. Development and test retain their existing behavior. Model-only Settings construction remains available for guarded tiers.
- Valid secret files still take effect with current precedence. Missing, directory and permission/error cases produce identifying warnings free of file contents and raw paths. Also cover normal env fallback and ignored non-secret file declarations.
- `git ls-files` lists the production example but excludes the live dotenv file and old generated log. `git check-ignore` accepts the live path and a rotated log suffix while the example stays trackable. Existing template-placeholder tests read the new tracked path, and documented Compose commands render with a temporary private env file.
- A catalog regeneration shows compatibility-only `CHARTS__*` settings with no runtime consumer. Supplying a legacy key still parses as before. Database credentials follow the same working production refusal rules after deleting the identity validator.
- CI proves both targeted tiers resolve the real settings projection and exercising the app factory decides positive and negative cases. Missing checks fail as unavailable, synthetic credentials stay redacted, and existing rendered/runtime modes retain their semantics.

## Open decisions

None for implementation. Any eventual removal of reserved `CHARTS__*` keys requires the configuration owner to establish that no supported deployment relies on accepting those fields.
