---
id: adr-009-dashboard-template-package
domain: adr
tags:
  - dashboards
  - managed-dashboards
  - template-packages
  - architecture
related:
  - decision-register
  - adr-007-mergeable-generic-aggregate-states
---

# ADR-009 Dashboard Template Package and Managed-only creation

## Status

Approved by the Product Owner on 2026-12-17. Implementation is in progress: task 488 delivered the typed template contract, trusted hook registry and immutable release identity; task 489 delivered the deterministic development scaffold and the distinct registered Managed Demo package with development/test-only selection scope; the remaining cutover members track the approved transition below. `TRR-R14` approves the direct Managed-only cutover. `TRR-R13` and `TRR-R15` govern the APPEND policy and check stages. [Decision register](../00-overview/decision-register.md#ingestion-and-publication), [APPEND rules](adr-007-mergeable-generic-aggregate-states.md#target-append-behavior).

## Audit at `3bd0457c`

| Area | Implemented and reusable | Gap |
| --- | --- | --- |
| Template Contract | Strict resource models validate a manifest, processing, metrics, charts, filters and layout. Cross-document checks cover references, shared stored-graph identity and compatible controls. The activated snapshot has definition and retained-data fingerprints. | Processor versions and several model rules reflect Theiss, including daily base grain, required rating and duration pairs, and field assumptions under entity scope. The shared preparation module imports Theiss numeric handling and metric pairs. The current APPEND probe chooses graph projections. The target needs explicit capabilities, input/identity declarations and template-selected APPEND policy. [Resource models](../../src/mkobi/dashboard_packages/models.py), [preparation](../../src/mkobi/data/processing/package_batch.py), [binding](../../src/mkobi/models/dashboard_package.py). |
| Template Scaffold | Theiss demonstrates a checked-in package layout. The package CLI validates one already registered key. | No scaffold path is exposed by this CLI. Wheel resources are explicitly declared for Theiss, so a second package can be present in source yet absent from a built artifact. [CLI](../../src/mkobi/dashboard_packages/__main__.py), [wheel packaging](../../pyproject.toml). |
| Template Registry | The registry resolves a fixed reviewed package key to a trusted resource anchor and a known processor version. Theiss is the single registered resource package. Catalog and apply use the same trusted keys. | The catalog loads manifests only, while full resource checks run on package load. There is no publishable release reference enforced by the database or complete validation of every candidate as a single registry admission gate. [Registry](../../src/mkobi/dashboard_packages/registry.py), [catalog](../../src/mkobi/dashboard_packages/catalog.py). |
| Platform lifecycle | Package apply provisions access, layout, charts, filter definitions and the binding in one transaction. Managed ingestion supplies staging, progress, confirmation, publication and reset. Managed queries supply scoped data and authoritative filter dependencies. | Managed apply currently inserts the dashboard with a temporary unbound config, then reconciles the graph and writes the binding. Unbound creation remains available through Generic service, HTTP, Admin Blank and the development seeder. The DB allows nullable config and contains no mandatory package reference. [Apply](../../src/mkobi/services/dashboard_package_service.py), [dashboard service](../../src/mkobi/services/dashboard_service.py), [dashboard table](../../src/mkobi/db/models/dashboard.py), [seeder](../../src/mkobi/db/seeders/test_media_dash.py), [Admin creation](../../frontend/src/features/admin/model/dashboardCreation.ts). |
| Template Compliance Tests | Resource and catalog tests cover schema and trusted anchors. Provisioning tests cover atomic apply, malformed requests, guards, conflicts and refusal of generic adoption. Package suites cover managed upload, chart queries, parity and installed artifacts. CI already invokes backend `test-all` and frontend/configuration lanes. | There is no common suite parameterized over the publishable registry. Existing package tests and the artifact verifier largely use Theiss or derived Theiss fixtures. A small fixture with different identity and measures is needed to expose hidden Theiss dependencies. [Resource tests](../../tests/dashboard_packages/test_resource_contracts.py), [provisioning tests](../../tests/dashboard_packages/test_package_provisioning_api.py), [agent parity tests](../../tests/dashboard_packages/test_agent_parity_scenarios.py), [installed artifact verifier](../../tests/dashboard_packages/test_theiss_installed_release_check.py), [CI](../../.github/workflows/ci.yml). |

## Target

### Template Contract

Extend the existing validated package documents. Keep them as the single authoring source. The manifest declares a trusted key, contract schema version, immutable release version, processor version and supported capabilities. The input contract declares source mappings, typed fields, required and nullable rules, the date or period, dimensions and measures. Metrics declare units, null and zero semantics, retained grain, aggregation inputs and named calculations. The package declares graph projections, filters and their dependencies, layout and visualization options. APPEND is optional by template, with date or complete identity checking as established in ADR-007. Theiss uses date checking. Its contract requires no source-row hash registry.

Use resource declarations for common behavior. A package can supply a typed, deterministic input transform or domain calculation through a reviewed hook if the declarations cannot express it. Hooks consume validated input and return canonical data or a calculation result. The core owns API authorization, file IO, queue, retries, staging, monitoring, overlap warnings, persistence, transaction and reset boundaries, query orchestration, graph rendering and export delivery. Domain code selects the calculation and presentation. Shared adapters provide execution and rendering. Dependency tests enforce the allowed import direction, and package code remains reviewed application code.

Separate definition identity from storage compatibility. A change to retained grain, identity, preprocessing or required metric components needs an attributable retained-data compatibility decision. Release identity must cover semantic and provisioning resources, including stored-graph mappings. The existing fingerprints omit `stored_graph` by design, so the existing definition fingerprint alone cannot identify the full immutable release. Keep the existing data invalidation and reset epoch semantics. [Current fingerprints](../../src/mkobi/models/dashboard_package.py).

### Template Scaffold

Extend the existing package CLI with a development scaffold operation for a new key. Generate the standard manifest and resource files, a hook stub when needed, a small synthetic fixture and a short authoring checklist. A basic scaffold should run through the shared validator and declare explicit fields and an APPEND choice. It leaves reviewed registration as a separate step. It refuses to overwrite an existing package and copies no queue, storage, route, UI or monitoring code. Scaffold output is deterministically runnable from a clean checkout after registration. Use the same resource inclusion rules for all registered packages.

### Template Registry

Keep the explicit, repository-owned registry. One registration resolves a trusted package release and the reviewed processor hooks. Validate every candidate through the same loader during build and release checks, including references, capabilities, processor availability, retention and APPEND declarations, and packaged files. The catalog exposes releases eligible for activation. During deployment, install the validated release metadata in PostgreSQL under a migration or release role. The runtime verifies support for new releases before presenting them as creatable. During rolling deploys, creation against a new release is enabled only after API and workers can run it. Existing instances may continue to use supported historical releases.

The DB release catalogue is a projection of the validated repository registry. Each release row is immutable and identifies the package, its version, schema version, processor and complete release digest. Keep the validated definition snapshot with the release. Preserve the existing public binding response through a typed projection, with per-instance runtime graph IDs, instance definition revision, publication state and reset epoch.

### Enforcement by layer

| Layer | Proposed guard | Evidence required |
| --- | --- | --- |
| Database | An immutable, trusted `dashboard_template_releases` row must exist. After migration, `dashboards.template_release_id` is a required foreign key. Retain referenced releases. Ordinary application writes lack permission to admit or mutate releases. The relational reference is authoritative, and JSON is a typed runtime projection. | Direct insert with missing, null or unknown release fails. Clearing the reference or deleting a referenced release fails. A valid release-backed insert succeeds. Test migration from the current schema and absence of null references after enforcement. |
| Backend | Keep package apply as the one provisioning service. Resolve and authorize the release, calculate the initial binding and insert the dashboard with the release reference from its first write. Reconcile runtime graph IDs, access and layout within that transaction. Only the dedicated lifecycle can change the release reference with compatibility checks. Keep release metadata outside ordinary editable config. | Test direct callable and repository boundary. Reject caller-supplied snapshots and unknown or incompatible releases with no writes. Provisioning failure rolls back the instance, access and owned resources together. Preserve authorized metadata and access edits. |
| API | Use the existing package catalogue and authenticated package apply operation. Retire the public blank-create request and generic binding mutations. Expose one creation contract with a required trusted release, and regenerate API inventory, OpenAPI and client projections with the route change. Keep dashboard listing, metadata, access and deletion APIs where they remain shared. | Test missing, unknown, retired and unauthorized template selection, successful create, typed refusal and identical callable behavior. Exercise old blank-create and binding-mutation entry points after cutover and verify no side effects. |
| Frontend | Keep the package picker as the only creation form. Submission requires an available selection. Package-owned charts, filters and layout use managed routes. Dashboard reads always use the managed view. | Test empty and unavailable catalog states, no selection, successful selected-template create, API failure and retry. UI and callable paths use the same provisioning rules. |

A JSON-only check for the presence of a binding could catch nulls but cannot guarantee that a registered release exists. The required foreign key provides that guarantee without reimplementing template semantics as SQL checks. Registration remains an explicit reviewed control.

```mermaid
flowchart LR
    S["Scaffold and author input contract"]
    P["Reviewed template package"]
    V["Shared validator and CI"]
    R["Trusted release registry"]
    D["PostgreSQL release catalogue"]
    A["Package apply API and callable"]
    I["Dashboard with required release"]
    M["Core import, query, render and export"]
    S --> P
    P --> V
    V --> R
    R --> D
    R --> A
    D --> I
    A --> I
    I --> M
```

### Template Compliance Tests

Add one common required CI entry point within the existing pipeline. Run structural validation for every registered release and keep runtime fixtures small enough for routine pull requests.

| Gate | Checks |
| --- | --- |
| Admission and installed artifacts | Schema/reference checks, duplicate registration, unavailable capability or processor, and missing resources. Verify every release loads from the built wheel. Exercise scaffold generation, validate its registered fixture and check refusal to overwrite. |
| Architecture | Prevent package imports from reaching route, ORM/repository, queue or worker entry points. Require database and API guard tests, including no unbound creation through the seeder or callable. Prove an unrelated template can use different field names, grain and measures without changing core behavior. |
| Functional | The common harness exercises fixture validation, publication, applicable registration and APPEND modes, query/options and exported output. Check coverage, nulls and stable identity against expected values. Check pipeline rollback and retries across ownership boundaries. |
| Interaction and parity | Reuse the managed interaction tests and callable control/query paths for `DIA-1` through `DIA-5` where applicable. Keep browser evidence for rendered behavior. Pin Theiss chart values, export and date-overlap warning with its existing small fixtures and value oracle. |

Theiss is the maintained reference package. Cover the full date-mode warning path, including cancellation and explicit continuation. Use a distinct minimal registered Demo package as both the disposable development dashboard and the second compliance fixture. Limit development seeding to non-production environments. Only require full-key hash lifecycle cases when that capability is shipped. This avoids adding identity storage to Theiss.

## Delivered contract, hooks and release identity (task 488)

The shared loader in [`registry.py`](../../src/mkobi/dashboard_packages/registry.py) is the single admission gate. A reviewed `TrustedPackageAnchor` names the only importable package directory, the processor keys that package owns and one optional reviewed validation hook; there is no filesystem scan, request-supplied path or dynamic discovery. `load_package_release(key)` resolves the fixed key, reads and validates the manifest and every manifest-declared resource, resolves an exact reviewed processor version, enforces processor-key ownership and runs the reviewed hook before computing and returning a frozen `ValidatedDashboardPackage`. `load_dashboard_package(key)` returns that admission's definition.

The manifest keeps its strict resource model (`extra="forbid"`), schema version, immutable release `version`, processor identity and declared resource files. `required_capabilities` is validated against the extended `DashboardPackageCapability` vocabulary without duplicates. Shared structural, capability-gate, reference, placement and stored-graph-identity validators stay in the shared [resource models](../../src/mkobi/dashboard_packages/models.py). Theiss-specific semantics live in the reviewed Theiss validation hook ([`validation.py`](../../src/mkobi/dashboard_packages/theiss/validation.py)), invoked only through the Theiss registration: eligibility and Theiss-era processing declarations, supplied rating-sum semantics, duration bases and scale, duration annotation segments and entity-scope controls. The inert Theiss-era processing keys remain optional shared fields solely so existing Theiss resource bytes and V1/V2 fingerprints stay byte-identical; a scaffolded package omits them.

Shared declaration helpers (`numeric_fields`, `resolve_source_columns`, `is_blank_numeric`, `parse_decimal`, `duration_pairs`) form the leaf [`declarations.py`](../../src/mkobi/dashboard_packages/declarations.py), still re-exported at the legacy Theiss import path. The shared preparation path reads duration pairs from the frozen validated definition carried on `PreparedGraph.measure_pairs`; it imports no template package. Dependency-direction tests prohibit package imports of routes, ORM/DB, workers, task queue, services, main or app.

### Compatibility fingerprints

`definition_fingerprints(definition)` continues to return `(definition_fingerprint, data_contract_fingerprint)` over the document with `stored_graph` stripped. It drives `DashboardPackageBinding.fingerprint`, `data_contract_fingerprint`, preview change detection, retained-data incompatibility acknowledgement and reset fences. Its values and tuple shape are unchanged.

### Immutable release identity

[`release.py`](../../src/mkobi/dashboard_packages/release.py) computes canonical SHA-256 `release_digest` over a document with schema `mkobi.dashboard_package.release/v1`: manifest, processing, metrics, charts (including each `stored_graph` mapping), filters and layout from the validated model dump, plus processor key, version, retained-data semantics and the reviewed preprocessor and validation-hook identities (`module.qualname`, not source bytes). The digest is exposed as `ValidatedDashboardPackage.digest` and re-exported from [`dashboard_package.py`](../../src/mkobi/models/dashboard_package.py). A stored-graph mapping edit changes the release digest while both existing fingerprints remain unchanged. A change to reviewed hook implementation semantics requires a package release version bump. The release identity is distinct from the fence fingerprints and is persisted by the later release-projection migration, not in the binding schema here.

The catalog builds from validated releases for every eligible registered key; an invalid release fails visibly instead of being omitted, and its cache is keyed by the environment and registration snapshot. Every registered package's manifest-declared JSON files are included by the shared setuptools package-data wildcard `"*" = ["*.json"]` from source and wheel. Real isolated-wheel evidence remains conditional on the operator wheelhouse inputs (`B2`); deterministic source and synthetic installed-directory checks prove the inclusion rule and admission gate.

## Delivered scaffold and Demo (task 489)

The package CLI [`__main__.py`](../../src/mkobi/dashboard_packages/__main__.py) keeps `python -m mkobi.dashboard_packages validate <key>` as the read-only admission check and adds `python -m mkobi.dashboard_packages scaffold <key> [--destination <dir>]`. The deterministic scaffold in [`scaffold.py`](../../src/mkobi/dashboard_packages/scaffold.py) validates the key as an importable lowercase identifier that is not a registered package, creates an absent destination (including a missing parent chain from a clean checkout), refuses any existing destination before writing, and emits fixed bytes with LF line endings: `manifest.json`, `processing.json`, `metrics.json`, `charts.json`, `filters.json`, `layout.json`, `__init__.py`, a thin declaration-driven `preprocessing.py` processor stub, a fixed-seed `sample.csv` and a `README.md` authoring checklist. The generated document is validated through `DashboardPackageDefinition` before any file is written. Registration stays a separate explicit reviewed edit in [`registry.py`](../../src/mkobi/dashboard_packages/registry.py): the author adds the `_PROCESSORS` versions and the `TRUSTED_PACKAGES` anchor, then validates the key again. Task 490 delivered the shared APPEND policy declaration: the scaffold manifest emits `"append_policy": "date_only"` and its checklist states that this release admits `date_only` only while `full_key` is reserved. No timestamps, absolute paths or OS-dependent line endings enter generated content.

The shared declaration-driven preparation leaf [`declarative.py`](../../src/mkobi/dashboard_packages/declarative.py) handles any validated package whose fields and measures are expressed by resource declarations: exact required-header resolution, declared projection, strict declared dates, shared decimal parsing with the declared separator, version 1 blank-numeric refusal, version 2 blank-as-null with supplied zero preserved, optional declared eligibility filtering and refusal of unimplemented derived fields. Theiss keeps its owned package preparation.

The distinct registered Demo package lives at [`src/mkobi/dashboard_packages/demo`](../../src/mkobi/dashboard_packages/demo). It has its own identity (`demo`, title `Demo`, version `1.0.0`, processor `demo_v1` version 2), fields `date`, `audience`, `brand`, `views` and `reactions`, measures `views` and `reactions`, two simple annual charts (`views-by-brand` grouped bar and `views-share` share bar), one global `audience` filter and layout, with no Theiss field, duration, scatter or entity-scope dependency. Its reviewed preparation wrappers in [`preprocessing.py`](../../src/mkobi/dashboard_packages/demo/preprocessing.py) delegate to the shared declaration leaf. [`fixture.py`](../../src/mkobi/dashboard_packages/demo/fixture.py) generates the deterministic six-row comma-delimited synthetic dataset from fixed seed `20261218`; the fixture exercises core managed publication and query behaviour with a different schema and does not replace the disposable seed (task 491 owns that cutover). Both charts query through the shared service; the query repository's measure allowlist is bound to the frozen definition's declared measures (`RowScope.allowed_measures`, defaulting to the existing Theiss set) and the service threads that set through every scope including option probe scopes.

Selection environment scope is declared on the reviewed registration: `TrustedPackageAnchor.environments` is optional, `None` means every tier (Theiss, unchanged) and Demo declares `(DEVELOPMENT, TEST)`. Pure registry helpers (`package_available`, `packages_available`, `ensure_package_available`) enforce the tier without reading application config; the catalog requires an explicit environment, includes the environment and declared scopes in its cache key, and the Admin catalog route passes the configured environment. `DashboardPackageService._load_definition` refuses out-of-scope packages with a typed `VALIDATION_ERROR` before any write, so preview and apply are refused in production and staging while the registry admission gate (`load_package_release`, `validate`) remains environment-independent for every registered release.

## Delivered date-only APPEND warning (task 490)

`DashboardPackageManifest` declares the typed `PackageAppendPolicy` field (`date_only` admitted; reserved `full_key` refused at validation; omission serialized away so frozen V1 bytes and fingerprints stay unchanged), and registry admission requires a declared policy on every publishable release. Theiss (kept at version `2.0.0`), Demo and scaffolded manifests declare `date_only`; the policy enters the definition fingerprint and release digest but remains outside the retained-data fingerprint and reset fences.

The Managed worker resolves the policy from the frozen binding snapshot and runs the date-only overlap pass in two bounded stages: one bounds aggregate on the base graph, then only when bounds intersect one bounded exact-represented-date query over the intersection, with one lease renewal between stages. Disjoint ranges exit after the bounds statement; an intersection with no common represented date publishes normally; a shared represented date yields `level=date_overlap` with `confirmation_required=true` (zero aggregate rows, empty `per_graph`, every chart excluded) and pauses in `AWAITING_CONFIRMATION`. Existing `confirm_load`/`cancel` routes, report digest, advisory lock and atomic publication boundaries are reused unchanged. The upload UI maps that typed pair to the possible-duplication date warning with **Append anyway** and **Cancel upload**. Full-key checking and its persistence remain outside this task.

## Approved transition

1. **Validate the contract and tools.** Extend the existing loader and registry. Validate every trusted package from source and the built wheel. Add the scaffold and prove it with a minimal Demo package whose fields and measures differ from Theiss. The Demo package uses a small deterministic synthetic dataset generated from a fixed random seed.
2. **Make Theiss the reference.** Retain chart, calculation and publication semantics. Move Theiss assumptions to its package and implement the date-only APPEND warning. Validate demonstrated package independence through Theiss and Demo. Theiss test data can be loaded again from source.
3. **Cut over creation and storage together.** Install trusted release metadata and require the release reference from the first dashboard write. Replace only the explicitly identified disposable dashboard with a freshly provisioned Demo instance. A deployment preflight rejects unexpected dashboard records or pending Generic jobs before making changes. Exercise a fresh database and an upgrade from the current schema with the one disposable instance, including rollback and restart.
4. **Retire the Generic product paths.** Remove blank creation and Generic-only authoring, upload/status and read paths. Preserve shared access, metadata, loaders, validation, storage, lifecycle, charts and calculations that Managed uses. Keep API and worker deployment aligned and update generated contracts and active documentation.
5. **Accept the cutover.** Require the common compliance suite through existing CI and independently verify DB, service, API and Admin enforcement and both registered packages.

The approved inventory has one disposable test dashboard and no Generic customers. The cutover has no Generic compatibility or read/export window. Demo provisioning and synthetic data generation use the same managed lifecycle as any other template.

## Baseline verification

The package CLI validated Theiss 2.0.0 with 11 charts, seven controls and four measures. The resource and catalog suites passed all 62 tests. These results precede the cutover.
