# Theiss candidate verification readiness

Historical readiness review for batch 060–068. Use the [Theiss roadmap](theiss-roadmap.md) for current gates.

Reviewed the 060–068 delivery and follow-up commits through `efd83913` on 2026-11-09. The validator recorded a passing 2,787-test backend run and passing frontend runs before the final follow-up commits, then 866 focused dashboard-package passes after those fixes. Independent checks on the current source passed all 144 files under nonincremental mypy and all 101 tests in the two-file dashboard interaction selection. Docker reports that the running development database publishes `127.0.0.1:15432` to internal `5432`. Test Compose and host-native pytest use `15434` by default. The current Docker inventory has no isolated test stack. [Runtime implementation ledger](33-theiss-runtime-gate-implementation.md), [completed port task](../tasks/done/060-change-compose-postgresql-host-ports_DONE.yaml).

## Gate decisions

| Gate or task | Status | Evidence and remaining work |
| --- | --- | --- |
| 059 · Independent quality verification | Ready | The 068 source repair is delivered and supported by the validator's repeated interaction checks. Record two complete backend and frontend runs on the same accepted candidate in a dedicated test environment. |
| `G-PRESENTATION` and `G-B05` | Live verification outstanding | Prepare the owned two-origin and three-dashboard fixture in 074. Use the actual API and browser on the pinned candidate. |
| 045 and `G-B07` | Blocked | 065's structured report is delivered. The remaining blocker for 045 is approved candidate readiness and the lock-verified wheelhouse. |
| 046 and `G-INSTALLED` | Blocked | 045 and 069–071. The current default role command cannot complete the staging handshake. |
| 047 and `G-SIZING` | Blocked | Passing installed evidence, 072–073 and one approved bounded run across all 35 files. |
| 028 and `G-FINAL` | Blocked | Approved sizing and real-data acceptance, followed by release documentation and independent quality evidence. |

The accepted product milestone count stays at 9 of 16. The earlier full runs do not supply task 059's required pair on the same candidate.

## Next implementation batch

| Task | Status | Finding and decision |
| --- | --- | --- |
| [069](../tasks/todo/069-run-role-handshake-concurrently.yaml) | Ready | `run_role_parity` collects the API result before invoking the worker. The API role waits for the worker's response. An injected collector reproduced the ordering with a bounded wait. Exercise the actual operator command concurrently under one deadline. |
| [070](../tasks/todo/070-restrict-role-credential-environment.yaml) | After 069 | The operator env file can include arbitrary Docker environment entries. Verify only the approved credential keys and pass the validated bytes in a private per-run file. |
| [071](../tasks/todo/071-require-complete-installed-role-identity.yaml) | After 070 | The role preflight accepts an incomplete resource map and length-only wheel digests. Require the complete trusted resource identity and typed refusal before launching probes. |
| [072](../tasks/todo/072-bound-sizing-preflight-stream.yaml) | Ready | The CLI completes its preflight hashes before it creates the cooperative cancellation callback. Apply the approved deadline and member bounds to the actual preflight read. |
| [073](../tasks/todo/073-verify-real-sizing-container-envelope.yaml) | After 072 | `--envelope-bound` currently checks the manifest's positive wall deadline. Real sizing needs evidence of the observed CPU, memory, swap and scratch constraints from the operator invocation. |
| [074](../tasks/todo/074-prepare-isolated-presentation-fixture-handoff.yaml) | Ready | The existing browser recipe predates the shipped V2 package and the separate low-budget origin. Document and prove the current synthetic setup, then hand the exact targets to Codex for browser acceptance. |

[Role verifier](../../tests/dashboard_packages/theiss_installed_release_check.py), [sizing CLI](../../tests/dashboard_packages/theiss_sizing_cli.py), [live presentation probe](../../tests/dashboard_packages/theiss_v2_live_checks.py), [previous browser recipe](_code-context/theiss-browser-validation-recipe.md).

069–071 share the installed verifier. 072–073 share the sizing CLI. 074 can proceed independently with synthetic inputs. Codex owns 059, actual browser acceptance and all real candidate, wheelhouse, inventory and release authorizations.
