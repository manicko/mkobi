# Theiss B07 sizing gate

Use the [Theiss roadmap](theiss-roadmap.md) for current B07 status and blockers. The 2026-11-08 inventory recorded 35 gzip files totaling 352,112,434 compressed bytes. A byte-only check expanded one member to 116,349,395 bytes, above the then-current 100 MiB development limit. The worker-equivalent run below supplies the evidence for approved limits. [Original sizing record](23-theiss-dashboard-implementation-execution.md).

## Sizing and installed verification design

- Allocate and clean up a private scratch child. Keep report output and scratch in disjoint paths outside the input tree. [Probe](../../../tests/dashboard_packages/theiss_measure_sources.py).
- Measure actual cumulative Parquet writes and aggregate rows from both member parts and the final global merge. Call the worker's existing `prepare_batch` directly in a disposable staging root without publication. Use the legacy probe for byte diagnostics. [Worker preparation](../../../src/mkobi/data/processing/package_batch.py).
- The installed gate needs passing reports from the exact candidate, including a lock-verified offline wheelhouse and the API and worker role comparison. A repaired wheel build and synthetic role tests are evidence of code delivery. [Installed verifier](../../../tests/dashboard_packages/theiss_installed_release_check.py), [wheel repair evidence](../../tasks/done/030-fix-wheel-package-discovery_DONE.yaml).

## Dispatch and ownership

| Task | Owner | Ready when | Output |
| --- | --- | --- | --- |
| [042](../../tasks/done/042-isolate-sizing-workspace_DONE.yaml) | Implementor | Delivered | Private scratch ownership, regression tests and finite stop checks |
| [043](../../tasks/done/043-measure-worker-batch-preparation_DONE.yaml) | Implementor | Delivered | Callable worker-equivalent preparation report, tested with synthetic overlapping members |
| [044](../../tasks/done/044-add-bounded-sizing-command_DONE.yaml) | Implementor | Delivered | Manifest-based CLI and Linux isolation recipe with synthetic proof. Real-run follow-ups are 061–064. |
| [045](../../tasks/todo/045-verify-candidate-offline-wheel.yaml) | Implementor executes the approved verification | `G-B07`, accepted 086 bootstrap repair and delivered 065 | Passing structured isolated-wheel report or bounded failure evidence |
| [046](../../tasks/todo/046-verify-b07-api-worker-parity.yaml) | Implementor executes the approved verification | 045 accepted, 076 delivered | Passing pinned role comparison, paired cross-role staging evidence and verified container settlement |
| [047](../../tasks/todo/047-measure-theiss-sizing-inventory.yaml) | Implementor executes the approved verification | `G-INSTALLED` passed, 080 delivered | Full sanitized sizing report, or typed stop evidence, and an unsigned decision record |
| `G-SIZING` | Codex | 047 delivered a complete run | Approved bounds manifest with exact settings, measured headroom and an owned override path |
| [028](../../tasks/todo/028-apply-approved-import-bounds.yaml) | Implementor | `G-SIZING` passed | Apply approved values and verify resolved Compose configuration |

Tasks 042–044 use synthetic data. Under `G-B07`, Codex records the approved candidate commit, artifact ID, pinned API and worker images, lock and platform, wheelhouse source, owned Compose project and staging, authorized read-only inventory, and a finite resource envelope. Tasks 045–047 can then run within that authorization. Codex reviews the installed reports and opens `G-INSTALLED` before real sizing. Codex owns all setting decisions and changes to run ceilings.

The 087 inventory helper is delivered for synthetic private manifest preparation. Task 086 is reopened because its documented base image lacks the named interpreter. Task 089 repairs automatic test-tier recreation and admin seeding order. These findings supply no approval for real inventory execution or new bounds. [Batch review](39-theiss-batch-081-088-review.md).

## Acceptance evidence

Use an operator-owned directory under `.ai/tmp/theiss-b07/<candidate-id>/` for local evidence. Keep source paths and inventory entries in the private run manifest. The sanitized result records a digest of the ordered, verified input contents and identifies the candidate, wheel and worker image. Keep raw inputs, rows, entity names, host paths and credentials out of shared evidence.

- **Complete inventory.** All 35 expected inputs match the authorized ordered manifest. Record compressed and expanded maxima and totals, source and eligible rows, final output rows, exact cumulative intermediate rows and Parquet bytes, observed scratch and RSS high-water marks, CPU and wall time. Count both staged originals and intermediates at peak. Record process RSS and cgroup peak separately when available.
- **Bounded execution.** Use one isolated Linux process/container with read-only inputs, no network and dedicated quota-bounded scratch. Set hard memory and wall ceilings outside Python. Record any timeout, OOM, disk refusal, incomplete inventory or cleanup failure as a failed run. Probe ceilings are explicit temporary measurement inputs. Use the packaged definition and the pinned worker runtime. Record any cap hit and stop for a Codex decision.
- **Approval.** Codex records `schema_version`, `artifact_id`, `wheel_sha256`, `worker_image_digest`, `inventory_sha256`, `report_sha256`, `compose_project`, `override_path`, `managed_batch_overrides`, `infrastructure_overrides`, per-limit measured basis and headroom, `approved_by` and `approved_at`. The planned override path is `docker/docker-compose.b07.override.yml`. Task 028 owns creating it after approval. A verified no-change result is allowed if the evidence supports current settings.
- **Limit mapping.** Size `max_members`, per-member and total compressed and expanded limits, cumulative intermediate bytes and aggregate rows against the measured counters. Use observed runtime and headroom for the preparation part of job timeout. Check production configuration coherence for chunk, lease, heartbeat and DB timeouts. Match API and worker settings and check shared staging capacity, worker memory, effective API upload size and edge request size. Preparation evidence covers preparation. Browser transfer deadlines, queue behavior, DB publication, total job time and end-to-end import remain `G-REAL-DATA` checks.
