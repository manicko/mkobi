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
| [097](../../tasks/done/097-approve-b07-verification-candidate_DONE.yaml) | Codex | DV2-5 accepted on the same candidate, including the browser evidence and [109 rollback replay](../../tasks/done/109-scope-rollback-variant-build_DONE.yaml) | Approved B07 run authorization (`G-B07`) |
| [120](../../tasks/done/120-align-offline-wheel-verifier-with-installer_DONE.yaml) | DeepSeek implements, Codex validates | 086 and 095 delivered | Compatible wheel selection and runnable offline bootstrap |
| [045](../../tasks/done/045-verify-candidate-offline-wheel_DONE.yaml) | Implementor executes the approved verification | 097 approved and 120 accepted | Passing structured isolated-wheel report or bounded failure evidence |
| [121](../../tasks/done/121-run-role-probe-with-its-own-imports_DONE.yaml) | DeepSeek implements, Codex validates | 120 and 076 accepted | Runnable role script and non-masking handshake test |
| [122](../../tasks/done/122-recognize-docker-container-absence_DONE.yaml) | DeepSeek implements, Codex validates | Accepted | Case-insensitive Docker cleanup verdict with ownership and failure controls |
| [046](../../tasks/done/046-verify-b07-api-worker-parity_DONE.yaml) | Implementor executes the approved verification | Accepted (`G-INSTALLED`) | Passing pinned role comparison, paired cross-role staging evidence and verified container settlement |
| [047](../../tasks/todo/047-measure-theiss-sizing-inventory.yaml) | Implementor executes the approved verification | Blocked on [129](../../tasks/todo/129-requalify-null-aware-b07-candidate.yaml). Codex verifies the revised candidate and authorizes the same inventory. | Full sanitized sizing report, or typed stop evidence, and an unsigned decision record |
| [098](../../tasks/todo/098-approve-measured-import-bounds.yaml) | Codex | 047 delivered a complete run | Approved bounds manifest with exact settings, measured headroom and an owned override path (`G-SIZING`) |
| [028](../../tasks/todo/028-apply-approved-import-bounds.yaml) | Implementor | 098 approved | Apply approved values and verify resolved Compose configuration |

Tasks 042–044 use synthetic data. Task 097 records the approved candidate and run inputs. Codex accepted the paired 045 and 046 reports and closed `G-INSTALLED`. Rerunning 047 requires the [numeric blank policy](55-managed-import-blank-cells.md) and new candidate evidence in 129. Task 098 turns a complete 047 report into the approved values consumed by 028. Codex owns setting decisions and changes to run ceilings.

086 delivers the derived tools image and offline bootstrap. The 095 cleanup ownership repair is complete. 087 provides private inventory preparation and 089 corrects test startup. Real inventory execution and bounds still require candidate approval and measurement. [095 evidence](../../tasks/done/095-protect-offline-bootstrap-container-ownership_DONE.yaml).

The 097 read-only inventory preflight reconciled all 35 compressed members. Codex accepted DV2-5 on `d28dc1a3` and approved that candidate for isolated B07 verification. [Authorization](49-b07-approval-readiness.md#approved-b07-verification-run)

## Acceptance evidence

Use an operator-owned directory under `.ai/tmp/theiss-b07/<candidate-id>/` for local evidence. Keep source paths and inventory entries in the private run manifest. The sanitized result records a digest of the ordered, verified input contents and identifies the candidate, wheel and worker image. Keep raw inputs, rows, entity names, host paths and credentials out of shared evidence.

- **Complete inventory.** All 35 expected inputs match the authorized ordered manifest. Record compressed and expanded maxima and totals, source and eligible rows, final output rows, exact cumulative intermediate rows and Parquet bytes, observed scratch and RSS high-water marks, CPU and wall time. Count both staged originals and intermediates at peak. Record process RSS and cgroup peak separately when available.
- **Bounded execution.** Use one isolated Linux process/container with read-only inputs, no network and dedicated quota-bounded scratch. Set hard memory and wall ceilings outside Python. Record any timeout, OOM, disk refusal, incomplete inventory or cleanup failure as a failed run. Probe ceilings are explicit temporary measurement inputs. Use the packaged definition and the pinned worker runtime. Record any cap hit and stop for a Codex decision.
- **Approval.** Codex records `schema_version`, `artifact_id`, `wheel_sha256`, `worker_image_digest`, `inventory_sha256`, `report_sha256`, `compose_project`, `override_path`, `managed_batch_overrides`, `infrastructure_overrides`, per-limit measured basis and headroom, `approved_by` and `approved_at`. The planned override path is `docker/docker-compose.b07.override.yml`. Task 028 owns creating it after approval. A verified no-change result is allowed if the evidence supports current settings.
- **Limit mapping.** Size `max_members`, per-member and total compressed and expanded limits, cumulative intermediate bytes and aggregate rows against the measured counters. Use observed runtime and headroom for the preparation part of job timeout. Check production configuration coherence for chunk, lease, heartbeat and DB timeouts. Match API and worker settings and check shared staging capacity, worker memory, effective API upload size and edge request size. Preparation evidence covers preparation. Browser transfer deadlines, queue behavior, DB publication, total job time and end-to-end import remain `G-REAL-DATA` checks.
