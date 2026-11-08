# Theiss B07 sizing gate

Status on 2026-11-08. Task 027 delivered a synthetic capacity probe. The candidate source directory contains 35 gzip files with 352,112,434 compressed bytes, matching the earlier inventory total. The earlier byte-only check expanded one member to 116,349,395 bytes, above the current 100 MiB development limit. The complete inventory has yet to produce worker-equivalent sizing evidence. [Original sizing record](23-theiss-dashboard-implementation-execution.md), [gate register](26-theiss-dashboard-design-v2-execution.md#codex-gate-register).

## What needs to change

- The current probe accepts an existing scratch directory and recursively removes it on exit. Allocate and clean up a private child only. Report output and scratch need disjoint paths outside the input tree. [Probe](../../tests/dashboard_packages/theiss_measure_sources.py).
- The current probe sums per-file groups, uses in-memory frame estimates for intermediate bytes and retains distinct tuples across files. The worker charges actual cumulative Parquet writes and aggregate rows from both member parts and the final global merge. The sizing run must call the worker's existing `prepare_batch` directly in a disposable staging root, with no publication. The legacy probe remains useful for byte diagnostics. [Worker preparation](../../src/mkobi/data/processing/package_batch.py).
- The existing wheel and role checks are implemented. The installed gate needs passing reports from the exact candidate, including a lock-verified offline wheelhouse and the API and worker role comparison. A repaired wheel build and synthetic role tests are evidence of code delivery. [Installed verifier](../../tests/dashboard_packages/theiss_installed_release_check.py), [remediation ledger](28-f11-remediation-batch-execution.md).

## Dispatch and ownership

| Task | Owner | Ready when | Output |
| --- | --- | --- | --- |
| [042](../tasks/todo/042-isolate-sizing-workspace.yaml) | Implementor | 027 delivered | Private scratch ownership, regression tests and finite stop checks |
| [043](../tasks/todo/043-measure-worker-batch-preparation.yaml) | Implementor | 042 accepted | Callable worker-equivalent preparation report, tested with synthetic overlapping members |
| [044](../tasks/todo/044-add-bounded-sizing-command.yaml) | Implementor | 043 accepted | Validated run manifest, callable CLI and Linux isolation recipe, tested on synthetic input |
| [045](../tasks/todo/045-verify-candidate-offline-wheel.yaml) | Implementor executes the approved verification | `G-B07` and accepted 030/035 | Passing isolated wheel report or bounded failure evidence |
| [046](../tasks/todo/046-verify-b07-api-worker-parity.yaml) | Implementor executes the approved verification | 045 accepted and 039 delivered | Passing comparison of the pinned API and worker images against the wheel |
| [047](../tasks/todo/047-measure-theiss-sizing-inventory.yaml) | Implementor executes the approved verification | 044 accepted and `G-INSTALLED` passed | Full sanitized sizing report, or typed stop evidence, and an unsigned decision record |
| `G-SIZING` | Codex | 047 delivered a complete run | Approved bounds manifest with exact settings, measured headroom and an owned override path |
| [028](../tasks/todo/028-apply-approved-import-bounds.yaml) | Implementor | `G-SIZING` passed | Apply approved values and verify resolved Compose configuration |

Tasks 042–044 use synthetic data. Under `G-B07`, Codex records the approved candidate commit, artifact ID, pinned API and worker images, lock and platform, wheelhouse source, owned Compose project and staging, authorized read-only inventory, and a finite resource envelope. Tasks 045–047 can then run within that authorization. Codex reviews the installed reports and opens `G-INSTALLED` before real sizing. Codex owns all setting decisions and changes to run ceilings.

## Acceptance evidence

Use an operator-owned directory under `.ai/tmp/theiss-b07/<candidate-id>/` for local evidence. Keep source paths and inventory entries in the private run manifest. The sanitized result records a digest of the ordered, verified input contents and identifies the candidate, wheel and worker image. Keep raw inputs, rows, entity names, host paths and credentials out of shared evidence.

- **Complete inventory.** All 35 expected inputs match the authorized ordered manifest. Record compressed and expanded maxima and totals, source and eligible rows, final output rows, exact cumulative intermediate rows and Parquet bytes, observed scratch and RSS high-water marks, CPU and wall time. Count both staged originals and intermediates at peak. Record process RSS and cgroup peak separately when available.
- **Bounded execution.** Use one isolated Linux process/container with read-only inputs, no network and dedicated quota-bounded scratch. Set hard memory and wall ceilings outside Python. Record any timeout, OOM, disk refusal, incomplete inventory or cleanup failure as a failed run. Probe ceilings are explicit temporary measurement inputs. Use the packaged definition and the pinned worker runtime. Record any cap hit and stop for a Codex decision.
- **Approval.** Codex records `schema_version`, `artifact_id`, `wheel_sha256`, `worker_image_digest`, `inventory_sha256`, `report_sha256`, `compose_project`, `override_path`, `managed_batch_overrides`, `infrastructure_overrides`, per-limit measured basis and headroom, `approved_by` and `approved_at`. The planned override path is `docker/docker-compose.b07.override.yml`. Task 028 owns creating it after approval. A verified no-change result is allowed if the evidence supports current settings.
- **Limit mapping.** Size `max_members`, per-member and total compressed and expanded limits, cumulative intermediate bytes and aggregate rows against the measured counters. Use observed runtime and headroom for the preparation part of job timeout. Check production configuration coherence for chunk, lease, heartbeat and DB timeouts. Match API and worker settings and check shared staging capacity, worker memory, effective API upload size and edge request size. Preparation evidence covers preparation. Browser transfer deadlines, queue behavior, DB publication, total job time and end-to-end import remain `G-REAL-DATA` checks.

The next implementation checkpoint is 042. The installed verification can proceed in parallel once `G-B07` is approved. A sizing completion date depends on that authorization, the wheelhouse and the first worker-equivalent run. The current milestone percentage is unchanged.
