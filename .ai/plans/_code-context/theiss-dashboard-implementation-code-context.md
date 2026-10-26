# Theiss implementation: initial code context

Source: independent Auditor, stage 0 of implement-plan-multiagent, 2026-10-26. Static inspection only; no implementation or tests claimed. The coordinator preserved the returned context after interrupting lengthy report packaging.

The specification matches the existing architecture. The Theiss resource, coherent multi-file batch, derived chart queries, required rendering and data-only reset are not implemented.

| Area | Established anchors and constraints |
|---|---|
| Entity | `db/models/dashboard.py::Dashboard` already owns UUID, JSONB config, graphs, layout, access and aggregates. No parallel dashboard entity is needed. |
| Resource state | `models/dashboard.py::_DashboardConfigBase` and `DashboardService.create_dashboard/update_dashboard/_dashboard_to_read` convert through declared schemas. Unknown resource/revision/epoch metadata is dropped. |
| Provisioning | Graph, filter, layout, processing-config and dashboard mutation services commit internally. Wrapping existing CRUD cannot provide atomic provisioning. |
| Source preparation | `CSVLoader.load_csv/_read_csv/_read_csv_via_scan` supports CSV/gzip and separator/encoding controls. Worker handles decimal conversion, casts, renames and computed fields. The scan path materializes via `collect()`. |
| Processor dispatch | `data/processing/registry.py` contains only a docstring. `ProcessingSettingsModel.loader` is reserved. Setting it to theiss does not invoke processing. |
| Multi-file correctness | `UploadModal.handleUpload` submits separate jobs with identical mode; polling follows the first log. Repeated OVERWRITE loses prior contributions; APPEND cannot sum overlapping shard groups. |
| APPEND | `StorageManager._write_aggregates_set_based` inserts new exact keys and replaces matching metrics. Combine incoming shards before upsert. Absent old keys remain. |
| Worker consistency | `enqueue_processing_job` freezes processing settings; `_store_aggregates` loads live graphs/filters. Complete snapshots and reset-epoch protection are absent. |
| Locking | `acquire_dashboard_rebuild_lock` provides bounded transaction-scoped exclusion, but does not invalidate previously accepted jobs after reset. |
| Filter identity | Names are globally unique/reusable. `AggregationService.aggregate_for_graphs` uses `Filter.name`, not `config.field`. Explicitly resolve namespacing and shared ownership. |
| Query correctness | Limited repository reads filter/cap stored groups; `ChartRenderer.groupByColor` does not reduce hidden dimensions. Group/fold/calculate before caps. |
| Reset | Aggregate/option deletion primitives exist; no complete data-only clear route/button. Dashboard DELETE removes its entity. |
| Rendering | Fixed sidebar/sequential cards; label/default/option projection loss; missing mixed/scatter/layout/summaries/annotations; horizontal color-series orientation omitted. |
| Vocabulary | Python/PostgreSQL GraphType permits bar/line/pie/table. Expansion needs a forward migration and enum parity. Generic range is intentionally retired. |

Critical risks: independent member publication, pre-group limits, nested commits, dropped or bypassable managed state, and stale queued publication after reset.

B02 scoped-audit clarification: DashboardService.create_dashboard is commit-free and its creation route commits; update/delete do commit. Authentication/read queries autobegin sessions, so provisioning must participate in the route-owned transaction rather than blindly entering another begin block.

Bounded B01: resource schemas/registry/package-data and pure Theiss canonicalization/arithmetic fixture contracts may proceed without changing upload/query endpoints. This does not yet deliver an operational dashboard.

Later investigations: provisioning transaction composition/shared-filter identity; batch persistence/recovery/staging; snapshot/reset fencing; grouped queries; frontend integration. Keep each investigation bounded to its execution block.

Environment: development services healthy; test-db/test-redis started and healthy on5434/6381. Verified start: `docker compose -f docker/docker-compose.test.yml up -d --wait --wait-timeout 120 test-db test-redis`. Installed dependencies use React19/MUI9/TypeScript6; preserve them rather than downgrading based on old prose. Historical builders/map paths are missing. Preserve unrelated user deletions and task files.

No full real-file scan occurred. Expanded sizes, cardinality, memory and end-to-end behavior remain runtime checks. All business rules are resolved; no tuple ledgers, snapshot reconciliation, hash/channel/audience conflict checks or preview tokens are required.
