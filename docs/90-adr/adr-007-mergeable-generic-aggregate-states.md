---
id: adr-007-mergeable-generic-aggregate-states
domain: adr
tags:
  - aggregation
  - append
  - managed-dashboards
  - overlap
  - storage
related:
  - decision-register
  - processing-api
  - schema-processing
  - adr-006-graph-identity-and-shared-host-graphs
---

# ADR-007: Managed dashboard storage and APPEND contracts

## Status

The former proposal to make Generic Dashboard APPEND additive through `__mkobi_state` was rejected by the Product Owner on 2026-12-17. The Product Owner approved the Managed-only direction and the common APPEND warning rule in [the decision register](../00-overview/decision-register.md#ingestion-and-publication). The Product Owner also selected date-only APPEND for Theiss and specified the template choices and warnings below. The full-key storage design remains a proposal. The old proposal remains available at revision `c8a18c7`.

## Context

### Current Managed and Generic paths

| Boundary | Managed today | Generic today | Proposed disposition |
| --- | --- | --- | --- |
| Creation and definition | The catalog lists trusted packages. Package apply validates and provisions the dashboard, layout, charts and controls, then stores a versioned `package_binding`. | Admin offers **Blank**. Generic dashboard creation, graph and filter editing, and processing configuration build a dashboard without a package. | Require a selected trusted template in both the UI and programmatic creation path. Retain catalog, preview, apply, dashboard metadata, permissions and shared layout/graph primitives. Retire blank creation and the unbound authoring workflow at the approved direct cutover. |
| Input and publication | Managed ingestion batches own admission, staging, preparation, status, confirmation, cancellation and atomic publication. The shared Import Monitor is fed by the managed batch contract. | The legacy single-file upload and worker use editable processing settings, a separate lifecycle surface, and replace-on-conflict APPEND or dashboard-wide OVERWRITE. | Reuse the managed lifecycle and monitor. Keep useful loaders, validation primitives, queue, storage and cleanup. Retire the legacy upload, worker and status surface after removing their exclusive consumers and settling existing data and jobs. Preserve shared queue/runtime services. |
| Read and rendering | `DashboardView` routes a binding to the managed view, which reads `package-query` and projects the template's charts and exports. Managed V1 and V2 use the same binding concept. | An unbound dashboard mounts `UnmanagedDashboardView` and uses the legacy aggregate/static-filter paths. An existing guard rejects that read for package-bound data. | Standardize on the managed query and interaction lifecycle. Retire the unbound viewer and its exclusive query endpoints. Preserve reusable rendering and data-access helpers and supported managed binding versions. |

Code evidence at `c8a18c737c962897ea5ffedcf4885d109a508e91`. [Admin creation](../../frontend/src/features/admin/model/dashboardCreation.ts), [dashboard CRUD](../../src/mkobi/api/routes/dashboards_crud.py), [package apply](../../src/mkobi/services/dashboard_package_service.py), [view routing](../../frontend/src/features/dashboards/ui/DashboardView.tsx), [legacy upload](../../src/mkobi/api/routes/upload.py), [legacy worker](../../src/mkobi/workers/data_worker.py), [managed batch routes](../../src/mkobi/api/routes/ingestion_batches.py), [managed query guard](../../src/mkobi/services/data_service.py).

### Storage and template boundaries

| Data | What exists today | What the proposal shares |
| --- | --- | --- |
| Dashboard and template metadata | The trusted registry has one packaged template, Theiss, with two reviewed versions of its processor. Validated resources declare source mappings, parsing, base grain, metrics, chart dimensions, filters and layout. Apply persists the definition snapshot, runtime graph IDs, definition and data fingerprints, and the separate publication revision and reset epoch. | One trusted lifecycle and compatibility model. Each template supplies its fields, validation, transformations, period and identity rules, reductions, calculations and presentation. |
| Upload bytes and canonical rows | Files reside in bounded staging. Managed preparation scans each member, validates and normalizes it, then holds its canonical rows while producing graph reductions. These artifacts follow cleanup and retry ownership. | A shared staging, validation and cleanup protocol. The publication store provides no durable source-row archive or general replay source. |
| Intermediate reductions | Managed preparation writes temporary per-member Parquet parts and merges them into per-stored-graph parts. They carry aggregation contributions, including sums and observation counts. | Keep bounded preparation and streaming into publication. Intermediate formats can evolve independently of the template's durable contract. |
| Published rows | Both paths use PostgreSQL `aggregated_data` and `StorageManager`. Each row has a dashboard, a host graph, canonical `dims` and `metrics` in JSONB. The conflict key is `(dashboard_id, graph_id, dims::text)`. Legacy rows can store finished reductions. Managed publication stores measure sums, fact and observation counts and pair statistics in the existing `__mkobi_coverage` shape. | Keep one storage, isolation, publication, compatibility and reset standard. Let template definitions choose their grains and metric components within that standard. |
| Batch and query metadata | Batch/member records hold status, accepted policy, warning and confirmation evidence, and timing. Filter values are derived. The managed query computes presentation metrics and validates the current publication. | Reuse batch status, monitoring, diagnostics and query contracts. Counts, upload filenames and a warning digest cannot reconstruct the identity of past source rows. |

The platform primitives are already shared. The current Managed contract is still shaped by Theiss in places. Preparation requires a canonical `date`, package validation uses a common daily base grain, entity-scope rules refer to category/brand/advertiser, and query code and expression indexes support the shipped shapes. The first additional template should exercise these seams before widening them. The standard can constrain stable capabilities without a catalogue of future columns. [Trusted registry](../../src/mkobi/dashboard_packages/registry.py), [package model](../../src/mkobi/dashboard_packages/models.py), [binding and fingerprints](../../src/mkobi/models/dashboard_package.py), [preparation](../../src/mkobi/data/processing/package_batch.py), [shared table](../../src/mkobi/db/models/aggregated_data.py), [batch storage](../../src/mkobi/db/models/ingestion_batch.py), [query service](../../src/mkobi/services/dashboard_query_service.py).

One concrete cross-template limitation is `package_batch._pairing`. It reads the packaged Theiss metric catalogue and caches by measure names. Two templates can use the same names with different pairing rules. Before supporting such a template, resolve its declared pairs through the frozen binding used for preparation. The existing pair representation and additive arithmetic can serve the same purpose. If independent pairing rules affect retained components, compatibility must cover them. The current retained-data fingerprint projects measure definitions but has no separate pairing field. [Preparation](../../src/mkobi/data/processing/package_batch.py), [retained-data fingerprint](../../src/mkobi/models/dashboard_package.py).

### APPEND behavior and identity gap

The existing Managed flow already implements the transition table for its current probe. With disjoint dates it publishes. With shared dates and no matching probe keys it publishes with an informational notice. A matching key pauses publication to offer **Append anyway** or **Cancel**. The key probe uses canonical dimensions within one dashboard. Metrics equality is diagnostic. Confirmation binds the warning to the batch and the published revision, so a moved revision is checked again under the publication lock. Batch completion, aggregate writes, option refresh and publication revision commit together. Retrying the same completed batch is separate from checking overlap with a newly submitted batch. [Overlap and transaction](../../src/mkobi/workers/ingestion_batch_worker.py), [set-based key equality](../../src/mkobi/db/repositories/aggregated_data_repo.py), [confirmation contract](../../src/mkobi/models/ingestion_batch.py).

**Current probe.** Theiss has 11 charts and eight stored graph IDs. G01–G04 share the daily base graph, G11 has a separate graph at the same grain, and G05–G10 each retain the base dimensions plus one of duration, ad type, distribution, prime status, position or normalized channel. The worker finds the date source through a bare `next(...)` on a chart matching `base_grain`. It probes graphs selected by `segment_field`. A package without that base chart can fail before publication. A package without segment charts can report date overlap but can never reach the key-warning branch. Today there is no independent declaration that makes these chart choices the authoritative source-row identity. [Theiss fields and base grain](../../src/mkobi/dashboard_packages/theiss/processing.json), [Theiss charts](../../src/mkobi/dashboard_packages/theiss/charts.json).

**What can be proved.** Existing published keys are sufficient to check equality at a retained projection's grain. They cannot in general prove equality of a combined source-row key. For one identical base key, prior rows `(15 seconds, A)` with `(30 seconds, B)` and prior rows `(15 seconds, B)` with `(30 seconds, A)` have the same separately stored duration and channel groups when their other data are equal. An incoming `(15 seconds, A)` overlaps a combined key in only the first history. A duration or channel probe still reports a match in both. The normalized channel also loses distinctions present in `source_channel`. Thus a projected hit can warn when the proposed full key is absent, and missing identity coverage or a missing probe graph cannot certify that the full key is absent. This audit does not choose the authoritative Theiss identity.

**Merge is a separate question.** Distinct source keys can still contribute to the same published aggregate key. They must be combined correctly even when no warning is due. The existing Managed writer combines measure sums, counts and jointly observed pair components and calculates derived results at read time. That is already mergeable state for supported measures and is sufficient for Theiss under its current published data contract. The rejected proposal addressed finished Generic measures such as mean or variance. No approved Managed template currently requires a universal `__mkobi_state` envelope or Welford implementation. If an approved template needs a calculation that cannot be maintained using existing components, that template must show the missing information, a single-pass equivalence test, and the storage and recomputation costs before choosing additional components. [Merge implementation](../../src/mkobi/models/ingestion_batch.py), [storage writer](../../src/mkobi/data/storage/manager.py).

## Target APPEND behavior

Full replacement is the usual workflow. During template design, ask whether users need APPEND and, if so, which overlap check they need. This is a template decision made with a sample of its real input and planned charts.

| Template choice | Compare with published data in the same dashboard | When to show the warning |
| --- | --- | --- |
| Full replacement | Replace the dashboard's dataset with the prepared publication | The APPEND warning does not apply to replacement. |
| APPEND with date check | Compare the incoming and published dates using the template's canonical date | At least one date appears in both datasets. **Theiss uses this mode.** |
| APPEND with full-key check | Compare complete canonical row identities, including the date or period | At least one full key matches. A shared date with distinct keys proceeds. |

Both APPEND modes first compare the stored and incoming minimum and maximum periods. Disjoint bounds skip further overlap work. If the bounds intersect, check exact dates or complete row identities only in that intersection, as declared by the template. Both APPEND modes use the same confirmation flow. With a match, show the reason, pause publication, and offer **Cancel upload** or **Append anyway**. Cancel leaves published data intact. Append anyway adds the incoming batch under the existing aggregation rules. The warning neither proves that data are duplicated nor removes matching rows. With no match and sufficient coverage, publish normally. If the published revision changes before the write, recheck overlap and request fresh confirmation if the warning still applies.

| Match | Proposed warning copy |
| --- | --- |
| Date | “Some dates in this upload already exist in the dashboard. Appending may double-count data for those dates.” |
| Full key | “Some rows in this upload match published rows on all identifying fields, including the period. Appending may double-count those rows.” |

### Defining the template key

Inspect the actual input and decide which fields serve charts and how. Classify every field in the agreed input contract as a measure or a non-measure field. In full-key mode, the complete key contains all non-measure input fields, including the period. Retention in a chart projection has no bearing on whether an input field belongs to the key. The template records those fields with their canonical types and stable names. Adding or reclassifying a field is a versioned template decision.

The core takes the key values by name after validation and normalization, before graph aggregation, from rows that contribute to publication. Sort the canonical key field names lexicographically to fix the order used for every row hash. File column order and file row order have no effect on identity. No sort of the entire input file is required. Use a deterministic encoding that preserves field boundaries, canonical dates and types, and the declared distinction between null and empty text.

### Storage and cost

**Date mode** reuses the published date evidence already available to Managed APPEND. Theiss needs no per-row hashing or identity registry. **Full-key mode** uses the proposed SHA-256 registry in PostgreSQL, with one binary digest per distinct key per dashboard. The registry stores no metric values or source rows. Template setup must explain the added database and write load before selecting this option. At one million distinct row keys, allow roughly **50 MB of payload** for the 32-byte digest and dashboard UUID. PostgreSQL table and index overhead come on top. Fewer distinct keys take less space.

Proposed template setup warning. “Full-key checking adds database writes and stores about 50 MB per million distinct row keys, plus table and index overhead.”

For full-key mode, store the identity contract fingerprint and coverage with the published revision. The fingerprint covers field names, types, period, normalization and encoding/hash version. Compute keys on publication so a later APPEND can compare against complete history. Compare in bounded sets and keep only the unique digests. During APPEND, replacement, reset or deletion, update the registry and the published dataset in the same transaction. A missing or incompatible registry means coverage is unknown. Full replacement can establish coverage before a later full-key APPEND. Existing Theiss data need no backfill and will be reloaded from source using date mode.

The overlap policy determines whether to warn. The published aggregate contract determines how to combine contributions. Theiss continues to use its existing sums and counters.

## Related work and approvals

- **338:** Cancelled after the Product Owner approved direct Managed-only cutover. The design and delivery scope are in [ADR-009](adr-009-dashboard-template-package.md).
- **321:** Keep as historical research into merge algebra. Its function table can inform a future template with a demonstrated need. It does not authorize a shared state format.
- **OBJ-006 / TRR-01:** Keep evidence for the shipped managed reduction and warning behavior. The approved objective amendments supersede the Generic and segment-grain obligations. Do not infer that source-row overlap has been qualified by the earlier chart-key checks.
- **Current related work:** The managed publication, Import Monitor and read capacity work retain their own scope and evidence. A future identity change must preserve the published-data revision fence, the warning actions, reset semantics and monitored transaction outcome.

The Theiss date field comes from its existing template. The Product Owner specified a fresh reload and a full-replacement-first workflow. A future template opting into full-key mode requires its own field inventory and confirmation of the storage design. The Product Owner confirmed that there are no Generic customers and approved replacing the disposable test dashboard through a managed Demo template.

## Audit verification

Resource and catalog checks passed 62 tests on the pinned source. A focused callable check confirmed 11 charts, eight stored graph IDs, six independent segment dimensions, and addition through `merge_additive_metrics`. The equal-marginals example above is a reproducible counterexample to inferring combined keys. The Windows publication/null-aggregation test attempt stopped during collection because `libmagic` was unavailable. Publication lifecycle claims are based on code and the maintained Level 1/2/3, cancel, revision and idempotency cases. No new live publication or data inventory was run. [Publication regression suite](../../tests/dashboard_packages/test_batch_publication.py).
