# Theiss runtime gate follow-ups

Tasks 060–068 are archived. The [2026-11-09 candidate review](34-theiss-candidate-verification-readiness.md) records the current gate decisions and next batch.

Reviewed candidate source at `d8bdc78c`. Tasks 042–044 and 048–058 landed and their archived contracts are present. The earlier sizing validator recorded 794 dashboard-package tests and a successful synthetic container run. Current nonincremental Linux mypy passed all 144 checked files. Independent validation passed 157 offline sizing, probe and native-lock tests, and 48 tests covering the pool, aggregate SQL, provisioning and batch API. The two-file frontend selection passed 96 of 101 tests. A standalone rerun of the candidate interaction group passed 15 of 17 and reproduced the pagination timeout and missing audience option. These results keep frontend quality acceptance open. [Quality recovery](31-theiss-residual-quality-recovery.md), [B07 sizing gate](29-theiss-b07-sizing-gate.md).

## Findings and next implementation batch

| Task | Finding and decision |
| --- | --- |
| 060 | Development PostgreSQL currently binds host `127.0.0.1:5432`. Use host defaults `15432` for development and `15434` for tests, with distinct Compose overrides. Keep all container-internal database connections on `5432` and production unpublished. |
| 061 | `verify_inputs` hashes the source before `prepare_capacity` makes its own copy. `_stage` uses unbounded `copyfile` followed by a digest, and the CLI returns complete without matching the staged bytes to the manifest. Verify the actual staged stream before production preparation and charge both compressed caps before writing. |
| 062 | The CLI attempts to write refusal evidence when the report directory is occupied or overlaps scratch, and a malformed manifest is handled before root checks. Reserve a run directory exclusively before any output, and keep caller-owned paths and existing evidence intact. |
| 063 | The preparation adapter allocates scratch before some setup and can return `complete` when cleanup fails. Require successful cleanup and reconcile the staged inventory before emitting exit `0`. |
| 064 | The example runner has a hard timeout and memory flags, but the writable `/scratch` bind itself has no enforced quota and the manifest deadline is only recorded. Require an executable isolation recipe with an approved CPU, memory, disk and wall envelope before a real run. |
| 065 | The installed-wheel CLI emits an identity log line. Role parity needs the full sanitized resource-digest report. Emit a stable machine-readable report from the existing callable and bind it to the candidate. |
| 066 | Each role's staging check writes and deletes its own random sentinel. Equal success strings can pass even with different filesystems, and the generated role command mounts no shared staging volume. Prove an actual cross-role handoff on one owned volume. |
| 067 | `role_manifest` starts with empty wheel and manifest digests. Generated role commands default to network `none` and omit the database coordinates and artifact identity that parity checks require. Build the runnable role invocation from accepted 065 evidence and explicit owned candidate inputs. |
| 068 | The current candidate test group still timed out or failed to open the audience option in five cases. The 055 repair adds a large intermediate menu render, and neighboring tests use the same large fixture and async interaction helpers. Use controlled responses, fit each fixture to the behavior and prove the complete group without extending timeouts. |

[Sizing CLI](../../tests/dashboard_packages/theiss_sizing_cli.py), [worker capacity adapter](../../tests/dashboard_packages/theiss_prepare_capacity.py), [isolated runner documentation](../../docs/06-backend/testing.md), [installed release verifier](../../tests/dashboard_packages/theiss_installed_release_check.py), [Compose development port](../../docker/docker-compose.override.yml), [Compose test port](../../docker/docker-compose.test.yml).

## Gate decisions

| Item | Decision | Required next evidence |
| --- | --- | --- |
| 059 | Blocked on 068 | Backend typecheck and focused tests passed. Resolve the five frontend failures, then run nonincremental typecheck and two independent full runs of each suite on one candidate. |
| `G-PRESENTATION` and `G-B05` | Live verification outstanding | Owned V2 primary and low-budget targets and a retained V1 target, followed by the public probe and actual browser evidence. Probe code is delivered. |
| `G-EXPORT`, `G-BATCH-ACCEPT`, `G-CANDIDATE`, `G-DV2-5` | Blocked | Presentation and regression checks, real artifact and batch acceptance, then candidate compatibility and rollback. |
| 045 and `G-B07` | Blocked | Accepted candidate and ownership preflight. 065 delivers the structured wheel report contract. |
| 046 and `G-INSTALLED` | Blocked | Passing 045 evidence and accepted cross-role staging and role invocation fixes. |
| 047 and `G-SIZING` | Blocked | Passing installed candidate, accepted 061–064, complete worker-equivalent measurements, and Codex approval of the exact limits and override. |
| 028, real-data acceptance and final acceptance | Blocked | Approved bounds, representative and full real-data checks, release docs and independent quality evidence. |

Run the independent 060 port task against a disposable Compose project. Recreate existing containers only in a separately authorized operational step. Verification of 060 does not change the scope of the dashboard acceptance gates. Tasks 061–064 serialize shared sizing code. Tasks 065–067 serialize the installed verifier changes. Codex owns candidate and live environment authorization. The accepted milestone count remains 9 of 16.
