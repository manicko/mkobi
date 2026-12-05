# Project-wide configuration management and contract synchronization

**Status on 2026-12-04: merged delivery reviewed.** Consolidated findings and final architecture were approved on 2026-12-03. Audit baseline 0182982 and Codex review d8dcfd72. Tasks 211–213 are accepted as research. Tasks 217–235 specify C01 implementation and verification. DeepSeek owns implementation and Codex owns task acceptance, local release verification and roadmap updates.

[Consolidated findings and review corrections](../../research/configuration/consolidated-configuration-findings.md) · [296-concept baseline inventory](../../research/configuration/consolidated-configuration-inventory.csv). Coverage is exact at the pinned 1,284-path baseline; the review revision has 1,300 tracked paths, including parallel dependency tooling. The inventory is research evidence, not implemented current configuration enforcement.

## Approved scope and permanent standard

The [project configuration standard](../../../docs/06-backend/configuration-management-standard.md) is authoritative for classification and ownership. Its principles are approved; its enforcement machinery is not yet implemented. Cover operational settings, infrastructure settings, internal technical constants, derived values, API contracts, design tokens and secrets across the entire project, not only managed uploads or Theiss. Every meaningful setting has one authoritative definition and explicit consumer projections. Derive dependent values instead of independently copying them. Legitimate structural literals and immutable historical migrations are not defects merely because they contain numbers.

ENV is required for supported deployment-varying operational/infrastructure controls. Internal algorithm/protocol bounds, domain rules, API shapes and design tokens remain in their owning typed modules/contracts; changing supported implementation capacity still needs code qualification. Derived values have no second independent override unless a real operator requirement justifies it and validates coherence. Secrets use the existing private env/secret-file mechanism and never enter capabilities, generated public assets or inventory output.

The audit must propose a configuration inventory generated from authoritative definitions wherever feasible, with ownership, classification, type, default, unit, valid range, visibility, dependencies and restart/recreation requirements. Include env key, consumers, source location and provenance. Redact secret defaults/values. Use existing Settings/schema metadata, Compose declarations and design tokens; do not create a parallel registry of live values or a configuration service. Codex chooses the smallest generation/annotation mechanism after reviewing evidence.

Audit fail-fast checks at settings construction/startup and read-only deployment preflight: invalid values, unsupported lower-layer limits, API/worker policy disagreement, resource inconsistencies and timeout/lease relationships. A static endpoint schema or a Compose render alone does not prove effective cross-service agreement. Do not promise dynamic hot reload where settings require process restart or service recreation.

Specify minimal CI checks for regenerated inventory/docs, ENV propagation/documentation, OpenAPI TypeScript drift, semantic duplicate-policy/hardcoding regressions and integration tests with overridden settings. Recommend scoped syntax/semantic rules and justified exceptions, not a noisy ban on all numeric literals. Coordinate shared CI files with tasks 207–210 without implementing their dependency work. Preserve the existing private configuration-source precedence.

## Confirmed problem

One deployment policy is repeated as a structural limit in several layers:

| Boundary | Current evidence |
| --- | --- |
| Validated settings | `src/mkobi/config.py`: `ManagedBatchSettings.max_members`, default 64 and `le=64` |
| Internal admission | `src/mkobi/models/ingestion_batch.py`: `BatchAdmission.members`, `max_length=64` |
| Public request | Same file: `BatchCreateRequest.members`, `max_length=64`; `BatchInput` itself describes one file |
| Database and ORM | `expected_members BETWEEN 1 AND 64`, `ordinal BETWEEN 0 AND 63` in the original migration and current ORM model |
| Browser | `MAX_BATCH_MEMBERS=64`, used by draft validation, controller limits and upload copy |
| Service/repository | Both compare against settings, but request/config/DB limits prevent a higher setting from working |

There is no OpenAPI client generation script in the current frontend manifest. Shared TypeScript models are hand maintained. A separate scaling assumption exists in `useManagedBatchController.ts`: the whole create/upload/finalize window is fixed at 110 seconds; server admission defaults to 120 seconds. These must be traced, not blindly enlarged. API and worker resource/byte/row budgets also remain independent of member count.

The earlier 204–206 review accepted explicit documented bounds and a real 35-member recovery. The guide disclosed the 64-member maximum. That acceptance did not establish arbitrary env configurability; the new requirement exposes a design limitation that must now be removed deliberately.

## Approved design direction

Use one authoritative owner **per concept**, with explicit projections across boundaries. Do not create a global variable bag, share a Python file with JavaScript, or expose the complete Settings model.

| Kind | Authoritative home | Deployment override? | Frontend consumption |
| --- | --- | --- | --- |
| Deployment policy: member/byte/row limits, operation windows, page ceilings | Existing typed backend Settings; existing Compose env mapping | Yes, where operationally justified | Allow-listed runtime capability response where needed for a user action |
| Container memory/CPU, database pool sizes, internal worker controls | Compose or backend settings in the owning subsystem | Yes | Not exposed merely because they are configurable |
| Derived values: effective byte limits, deadline allowances and display labels built from policy | Computation beside the owning definitions | Normally no independent override | API projection or local pure derivation from supplied authoritative inputs |
| Public request/response fields, enum values and stable structural constraints | Backend DTOs → OpenAPI | Schema changes require code review | Generated TypeScript definitions, with a regeneration check |
| Genuine implementation/protocol bound, e.g. the current 1 GiB CSV loader maximum | Named constant in its owning backend module/model | No, until the implementation supports a different bound | Expose the resulting effective capability if the client needs it |
| Persistent integrity: positive counts, nonnegative ordinals, uniqueness, foreign keys | ORM plus versioned database migrations | No | Reflected through API behavior, not a configuration endpoint |
| Stable domain formulas and package definitions | Existing business modules and versioned package resources | No generic env switch | Existing API/package contracts |
| Presentation: colors, spacing, chart typography | Existing frontend design tokens/builders | Normally no | Local named tokens; only server-owned values come from the API |
| Secrets and private infrastructure addresses | Existing secret/deployment configuration | Yes | Never in a capability response or public frontend build variables |

An immutable constant is legitimate. The defect is an unexplained restriction, competing authorities, or a deployment policy duplicated as a permanent invariant. Numeric constants need numeric types; do not convert every number into a string enum just to centralize it.

### Backend-to-client boundary

1. Add a small authenticated, dashboard-scoped ingestion capability read through the existing service/authorization patterns. Return only fields needed to prepare and validate uploads: effective member and compressed-size limits, supported input kinds and relevant admission timing. Expanded/preparation limits may be included when needed to explain a refusal. No credentials, full Settings dump, resource topology or unrelated policy registry.
2. Derive this DTO from the same resolved policy used by admission; compute effective minima where an existing lower boundary applies. Keep defaults finite and conservative.
3. The browser reads capabilities for its current API/dashboard/authority and passes them into pure draft/controller validation. It does not keep a second authoritative `64`, use a `VITE_MAX_*` copy, or require a frontend rebuild for an operator policy change. A missing/invalid capability response needs a visible read-recovery state, not an invented unlimited setting or silent fallback that claims server agreement.
4. The server validates every write independently. Stale client limits produce an actionable RFC 9457 refusal; refreshing policy must not replay a create/upload/finalize mutation automatically.
5. Generate TypeScript contract definitions from backend OpenAPI and add a deterministic regeneration/diff check. Start with the affected ingestion contracts; preserve the existing authenticated HTTP transport and no-write-replay rules. Do not replace the whole client library. Generated types describe shapes; runtime capability values describe deployment policy. Code generation alone cannot synchronize runtime values or ensure runtime response validity.

### Batch count and persistence

- Keep the current default count of 64; make a coherent operator setting of 500 representable. Do not replace every occurrence of 64 with 500 or invent a new arbitrary hidden ceiling.
- Remove deployment-specific 64/63 maxima from DTO/ORM constraints through a new migration. Keep positive counts, nonnegative contiguous/unique ordinals and existing identity/atomicity/fencing rules. Retain genuine storage/parser safety limits with a named rationale; request-body protection must remain bounded before expensive materialization. The audit must identify the current request-body protection and any missing early bound before implementation is approved.
- Do not make database CHECK expressions read env variables or a mutable settings table. Never edit the original migration to change existing installations. Downgrade must refuse incompatible retained >64-member data rather than delete or truncate it.
- Validate the runtime member policy before persistent admission. Trace all other constructors/readers to ensure accepted >64-member batches remain readable and executable.
- Admission policy changes apply to new admissions. Preserve already accepted inventory and stored deadlines; determine the smallest additional persisted policy fields actually needed. Audit current API/worker reads and deployment mismatch first. No broad configuration-snapshot framework is authorized.
- The fixed 110-second client admission budget and server admission timeout must have explicit ownership and consistent advertised/persisted timing. Increasing count alone must not silently extend all security/time budgets. Separate genuine per-request timeouts from whole-upload policy.
- Frozen B07 acceptance fixtures remain historical. An explicitly added last B07 overlay still pins its literals, including 35 members; the configurable route uses the intended env/base configuration. Test this precedence and document it.

**500 members is a functional requirement, not a claim that 500 large files fit the previous 35-file byte/resource/time envelope.** Prove 500 tiny members through the real public flow and reject 501 under a configured limit of 500. Qualifying a particular large corpus remains a separate measured capacity decision with the parallel performance owner.

## Audit method and deliverables

DeepSeek performs three independent read-only audits, tasks 211–213. Review every tracked file in its declared scope; use search to locate candidates and semantic/data-flow review to establish meaning. A search hit is not automatically a defect. Historical migrations, generated files, lockfiles and test fixtures are identified separately, not rewritten.

Each task delivers a file ledger, configuration-inventory fragment and findings report in `.ai/research/configuration/`. Ledger columns: path, review status, relevant concept IDs, exclusion reason if generated/binary/historical, evidence revision. Every source/config file gets an explicit reviewed/no-relevant-policy entry or a justified exclusion; no claim of full coverage based only on searching for `64`. Inventory columns: concept_id, classification, owner, authoritative_source, type, default, unit, valid_range, visibility, dependencies, restart_requirement, env_key, consumers, provenance. Missing information is recorded as unknown, never invented; secret defaults/values are redacted.

For each finding record: concept/unit, exact source location, default, effective runtime value if measured, authority, all consumers, duplication/conflict, scope (global/dashboard/batch/request), visibility/sensitivity, env and Compose path, minimum/maximum provenance, existing tests, smallest recommendation and compatibility risk. Label observations versus proposals and unmeasured assumptions. Never persist real env values, source data or secrets.

Trace each user-facing policy end to end: env → settings → HTTP parsing → service → persistence → worker → status/capability → client validation/copy. Include a direct API caller and one plausible configuration change. Prioritize broken configuration promises over cosmetic constant extraction.

| Task | Owner | State | Deliverable |
| --- | --- | --- | --- |
| [211](../../tasks/done/211-audit-backend-policy-and-contract-constants_DONE.yaml) | DeepSeek; Codex review | Accepted at `d8dcfd72` | 342 paths / 166 concepts at the pinned baseline |
| [212](../../tasks/done/212-audit-frontend-runtime-policy-duplication_DONE.yaml) | DeepSeek; Codex review | Accepted at `d8dcfd72` | 254 paths / 70 concepts at the pinned baseline |
| [213](../../tasks/done/213-audit-persistence-and-deployment-policy-boundaries_DONE.yaml) | DeepSeek; Codex review | Accepted at `d8dcfd72` | 688 paths / 80 concepts at the pinned baseline |
| Principles and scope approval | User | Approved | Project-wide classification, registry, synchronization, fail-fast and CI requirements confirmed |
| Consolidation and architecture proposal | Codex | Complete at `d8dcfd72` | 1,284 paths verified; 296 distinct concepts reconciled; recommendations corrected; current revision delta recorded |
| Final findings/architecture approval | User | Approved, 2026-12-03 | User accepted the findings and architecture, including the accepted-policy snapshot |
| Implementation task specifications | Codex | Complete | Tasks 217–235 define changes, dependencies and acceptance checks |
| Refactoring | DeepSeek | Two tasks ready | Reopened 220 and new 238 block the end-to-end qualification |
| Acceptance | Codex | After implementation | Independent boundary, migration, contract-generation and public-flow checks |

## Final architecture proposal after consolidation

The user approved these architectural decisions on 2026-12-03, including the persisted accepted-policy snapshot. The consolidated review records corrections to the original recommendations.

### 1. Authoritative settings and generated inventory

- Keep existing typed Settings and configuration-source precedence. Settings fields own operational defaults/ranges; module constants, domain contracts and frontend tokens retain their own authorities. Packaged `app.yaml` becomes an intentional-overrides input rather than a second hand-maintained copy of defaults. Preserve genuine overrides and verify effective-default compatibility before removing redundant entries.
- Add small typed metadata at the owning definitions for classification, unit, disclosure, owner and restart requirements; default metadata can be inherited by a settings group with field exceptions. Use existing schema/default/alias/secret metadata where available. No registry of live values and no generic configuration service.
- Generate a deterministic catalog and ENV reference without reading real env values or contacting services. Secret defaults/values are redacted. For non-settings constants/tokens, use owner-local metadata and explicit references; generated output never becomes another policy authority. Cross-field formulas remain executable owner logic, with named dependencies; do not duplicate them as a separate rule language.
- Keep declared default, intentional deployment override, derived formula and measured runtime value distinct. Include restart/recreation/build/migration requirements. At implementation baseline, refresh the pinned audit inventory for added/changed paths, including 208's new scanner and tests; do not claim the current 296-concept research CSV is already exhaustive for newer tooling.

### 2. Explicit deployment projection and fail-fast checks

- Publish an explicit supported-ENV matrix by class/consumer; supported deployment-varying controls are forwarded to intended API/worker/infrastructure services. Add the missing supported managed controls, including admission duration, rather than copying all host ENV into containers. Internal implementation bounds remain non-configurable.
- Generate/check documented ENV blocks from owner definitions. Validate Compose defaults/projections against those definitions with explicit intentional override entries (including historical frozen B07 artifacts). Do not build a second complete settings model in YAML or silently change source priority.
- Settings construction rejects invalid local ranges and deterministic relationships. Cover member/total consistency, loader support, lease/heartbeat/statement safety and execution/admission windows relative to batch lifetime. Preserve current sensible defaults and current B07 approvals.
- Provide one read-only deployment verification entry point with separate local/rendered/runtime results and non-success for required unavailable checks. Compare sanitized resolved API/worker policy and migration compatibility; inspect actual resources when deployed-runtime proof is requested. Do not publish secrets or claim a Compose render proves a running process's state.
- Validate only defensible resource relationships: memory/swap identity and disabled-swap behavior, known request-body framing, actual temporary paths and available DB connections when process/replica counts are known. Do not derive CSV capacity from a fixed RAM ratio, cumulative intermediate bytes from tmpfs capacity, or a worker scratch bound from an unrelated upload route. Unmeasured workload envelopes remain explicitly unqualified.

### 3. Batch admission, body safety and persistence

- Default `max_members` stays 64; ENV=500 is supported. Remove deployment-specific count maxima from request/admission DTOs and DB CHECKs. Storage representation and the bounded JSON descriptor envelope set technical limits. The initial 2 MiB request-body ceiling budgets for worst-case escaped filenames in a 500-member declaration. A conservative per-member allowance derives the supported count from that ceiling. Task 218 owns the sizing proof and 219 enforces the derived maximum.
- Add one forward migration numbered from the actual head. Replace the two upper-bound CHECKs with positive expected count and nonnegative ordinal rules. Preserve uniqueness, foreign keys, deadline integrity and original migrations. Downgrade refuses incompatible retained >64 records and rows with admitted policy that the older schema cannot preserve. Take the appropriate locks before checking retained rows.
- Bound actual create-request bytes before FastAPI JSON parsing with a route-scoped receive guard, not an ordinary body dependency. Derive a documented byte budget from configured inventory capacity and bounded descriptor syntax, including Unicode/JSON escaping and supported serialization overhead. Content-Length is an early hint, not the only enforcement. Keep the edge body cap as additional protection and account for multipart framing on file routes.
- Authenticate/authorize and reject excess member count without acquiring the dashboard's write/publication row lock. Then retain locked identity/epoch/state revalidation before valid admission. A 501-short-member request may pass the byte guard but must get semantic 422 before lock/write; an actual byte overflow gets 413 before parsing. Use call/receive instrumentation, not timing-based tests.
- After acceptance, validate member integrity against the persisted `expected_members`; remove the worker's live new-admission count check and the capped reconstruction DTO. Lowering max-members must affect new admissions, not invalidate an accepted inventory.

### 4. Small accepted-policy snapshot and timing

- Keep persisted expected count, admission deadline and expiry as their existing authorities. Do not add another frozen member-count field or recompute accepted admission expiry from new ENV.
- Add one nullable, versioned accepted-execution-policy JSON column on the existing batch, validated by one small Pydantic value model. New admissions snapshot only effective per-member/total compressed and expanded budgets, intermediate-byte/row budgets and managed execution duration. Effective compressed member capacity includes the existing legacy lower bound until that lower-bound design is deliberately changed. Store no secret or full Settings object.
- API, worker preparation, broker delivery and observation projection use that admitted workload/timing policy for new batches; future ENV changes govern new admissions. Read current lease/heartbeat, DB timeout, cleanup and chunk-size tuning live where safe; they do not become per-batch configuration snapshots. Current implementation safety limits still apply.
- Legacy rows with no snapshot retain explicitly tested legacy policy resolution, while count/inventory integrity uses their stored count. Drain existing active legacy batches before changing incompatible deployment policy; do not fabricate historical snapshots. The migration must not backfill invented accepted values.
- Publish persisted admission deadline and a server-time reference in status, plus effective execution/observation timing from the admitted policy. The client uses a monotonic remaining-window calculation from that reference, with no rebasing after a read. Preserve finite per-request transport budgets and no-write-replay behavior. Clamp execution to the batch's stored absolute expiry; freeze observation recommendations consistently rather than reading a changed job timeout for an accepted new batch.

The small snapshot is intentionally narrower than Settings. It prevents the same accepted-batch failure class for byte/row/time edits without a configuration framework. Backward-compatibility and restart checks are part of acceptance.

### 5. Runtime capabilities and contract generation

- Add one authenticated, dashboard/authority-scoped ingestion capability read using existing service patterns. Return effective member and compressed-size limits, accepted kinds and admission duration needed for draft validation. Do not expose full settings, worker topology, secret defaults or internal intermediate counters.
- Inject capabilities into existing pure draft/controller validation. Key reads by API origin/actor/session/dashboard; invalidate on authority changes. Unknown/stale capabilities get visible read recovery, never a silent 64/unlimited fallback. An accepted batch uses its admitted status policy; a capability refresh never replays a mutation.
- Export backend OpenAPI deterministically in an isolated non-secret environment, without running lifespan/DB work. Use one pinned schema-to-TypeScript generator in types-only mode and preserve the existing authenticated HTTP client. Begin consumer migration with ingestion, managed queries and forms with proven mismatches; progressively cover the rest without rewriting transport.
- Generate schema constraint/vocabulary projections for browser checks that need runtime values, rather than assuming TypeScript types enforce lengths/enums. Use a small allow-list of needed schema properties; no generic schema compiler or duplicated Python validation engine. Server-only validators stay authoritative; expose explicit public password-policy metadata for constraints not represented by standard schema keywords. Keep bcrypt's byte bound internal as an implementation constant while allowing its safe validation hint to be disclosed.
- Fix dashboard-description and password-policy disagreement and inaccurate upload error copy. Keep catalog paging as a named client preference within the generated contract if that is its intent; do not force all client UX defaults into ENV. Preserve design tokens and independent export-inspection oracles.

### 6. CI and regression enforcement

- One standalone `config-check` verifies generated catalog/docs, supported ENV projections and cross-layer consistency. Offline generation/hardcoding checks do not require Docker; deployment checks are separate required lanes and cannot pass merely because Docker-dependent tests skipped.
- Add OpenAPI/types/constraint-projection regeneration checks and tests with non-default settings. Include default/1/custom/500/501 members, maximum-length Unicode declarations, missing/misleading Content-Length, chunked overflow, no lock/write on excess count, lowered settings after admission, worker restart, legacy rows, secrets, stale capability and mutation single-send cases.
- Prove migrated constraint semantics in a real database and through new/existing database upgrades and safe downgrade refusal. `alembic check` alone does not establish CHECK parity. Keep accepted 35-file behavior and B07 artifacts; use 500 tiny files for functional acceptance, not a newly assumed large-corpus SLA.
- Use scoped syntax/semantic checks for known policy redefinitions and generated artifacts, plus owner-reviewed exceptions for migrations/fixtures/independent oracles. Do not ban all numbers or make source equality the sole integration proof.
- Task 210's owner wires approved configuration checks into developer/release CI after the commands exist. Preserve the deliberate current `check` composition until that owner changes it; require backend regression evidence in the release path rather than quietly reinserting the full suite here. Dependency scanning, runtime upgrades and performance qualification remain independently owned.

## Implementation tasks

### Merged candidate validation

Codex reviewed merged HEAD `72ba1e3f` on 2026-12-04, which includes DeepSeek's
delivery at `502b27f5`. The merge also contains the parallel Theiss and edge
work. **16 tasks accepted. 220 reopened. 238 ready. 233 and 234 blocked.**

| Check | Independent result |
| --- | --- |
| Configuration and generated contracts | Offline 7/7 and contracts 3/3. After a Windows lock stopped `npm ci`, `npm install --ignore-scripts` restored the local dependencies. The lockfile remained unchanged and the contracts check passed. |
| Frontend | Production build and 248 focused tests across six files passed on merged HEAD. |
| Owned release target | `mkobi-c01-233` used actual base+development Compose with an isolated release image `sha256:da8a87a59319ba54ecb469571152ac72f3d5df2ae2f95c2fae1aebfe051e5dcb`. Resolved API/worker settings agreed on max_members 500 and admission 600 s. The runtime verifier confirmed worker 512 MiB, combined 1 GiB and 0.5 CPU. |
| Schema and downgrade | Fresh target ran `000000000006`. A real downgrade refused two policy-bearing rows and the retained 500-member inventory. The revision and both batch records remained intact. |
| Small compatibility control | 35 tiny members completed at revision 1, with 2,563 aggregate rows. The browser read the capability (500), required explicit Apply after choosing its single audience, and rendered all eleven charts. Prior 35-file real-data performance evidence retains its original revision. |
| Count boundary | 501 short declarations returned 422. Exactly two batch rows existed after the control and successful 500-member create. The latter persisted its 500 declarations. |
| Transfer blocker | A fresh actor with ordinary Redis-backed limiting transferred 100 members. File 101 returned HTTP 429 with Retry-After 3600. The batch stayed admitting with zero prepared members. Task 238 owns the quota fix. |
| Accepted-policy blocker | `execution_policy_snapshot` persists the managed compressed limit. Upload and preparation apply a newly read legacy upload maximum. The existing test explicitly asserts that behavior. It contradicts the approved effective-limit snapshot and can invalidate an accepted batch on restart. Task 220 is reopened and owns a V2 effective-value snapshot while preserving existing V1 and NULL semantics. |
| Cleanup | Browser closed. Exact project-label checks found no residual containers, volumes or networks after teardown. |

The implementor reported 3,826 backend passes and 1,917 frontend passes on its
delivery. Codex checked the focused and live evidence above rather than claiming
a fresh full-suite run. Qualification of the 500-file workflow resumes after
220 and 238. The hosted workflow still depends on 210 and CI-maintainer inputs.


### Task register

| Task | Owner | Status | Prerequisites |
| --- | --- | --- | --- |
| [217](../../tasks/done/217-migrate-managed-batch-inventory-and-policy-storage_DONE.yaml) · Add compatible managed batch storage | DeepSeek | Accepted | — |
| [218](../../tasks/done/218-bound-managed-admission-json-before-parsing_DONE.yaml) · Bound create-batch JSON before parsing | DeepSeek | Accepted | — |
| [219](../../tasks/done/219-admit-managed-batches-by-effective-member-policy_DONE.yaml) · Enforce configured count before locking and preserve accepted inventories | DeepSeek | Accepted | 217, 218 |
| [220](../../tasks/done/220-persist-and-use-accepted-batch-workload-budgets_DONE.yaml) · Freeze admitted workload budgets | DeepSeek | Accepted | 219 accepted |
| [221](../../tasks/done/221-derive-managed-batch-timing-from-admitted-policy_DONE.yaml) · Use admitted timing for delivery, execution and status | DeepSeek | Accepted | 220 |
| [222](../../tasks/done/222-publish-managed-upload-runtime-capabilities_DONE.yaml) · Expose effective upload capabilities | DeepSeek | Accepted | 221 |
| [223](../../tasks/done/223-generate-typescript-contracts-from-backend-openapi_DONE.yaml) · Generate TypeScript API types | DeepSeek | Accepted | — |
| [224](../../tasks/done/224-consume-managed-upload-capabilities-and-server-deadline_DONE.yaml) · Use capabilities and server timing in the upload UI | DeepSeek | Accepted | 222, 223 |
| [225](../../tasks/done/225-align-dashboard-and-password-form-contracts_DONE.yaml) · Align dashboard and password form validation | DeepSeek | Accepted | 223 |
| [226](../../tasks/done/226-validate-operational-settings-at-startup_DONE.yaml) · Reject incompatible operational settings at startup | DeepSeek | Accepted | 221 |
| [227](../../tasks/done/227-reconcile-packaged-setting-defaults_DONE.yaml) · Remove redundant packaged YAML defaults | DeepSeek | Accepted | — |
| [228](../../tasks/done/228-forward-supported-environment-settings_DONE.yaml) · Forward supported ENV settings to their owning services | DeepSeek | Accepted | 226, 227 |
| [229](../../tasks/done/229-generate-configuration-inventory-and-env-reference_DONE.yaml) · Generate configuration inventory and ENV reference | DeepSeek | Accepted | 228 |
| [230](../../tasks/done/230-verify-configuration-across-deployment-layers_DONE.yaml) · Add read-only deployment configuration verification | DeepSeek | Accepted | 228, 221 |
| [231](../../tasks/done/231-check-configuration-and-contract-drift_DONE.yaml) · Add standalone configuration and contract checks | DeepSeek | Accepted | 224, 225, 229, 230, 232, 235 |
| [232](../../tasks/done/232-consume-managed-query-contract-projections_DONE.yaml) · Use generated managed-query contract projections | DeepSeek | Accepted | 223 |
| [233](../../tasks/todo/233-verify-configurable-managed-batch-release.yaml) · Qualify configurable batch imports and configuration parity | Codex | Waiting for owned Docker runtime | 220, 238 accepted |
| [234](../../tasks/todo/234-qualify-hosted-configuration-checks.yaml) · Add configuration and contract checks to the PR workflow | DeepSeek | Blocked | 248; 231 accepted |
| [235](../../tasks/done/235-unify-shared-list-pagination-contract_DONE.yaml) · Unify shared list pagination defaults and bounds | DeepSeek | Accepted | 223 |
| [238](../../tasks/done/238-align-managed-upload-rate-with-admitted-inventory_DONE.yaml) · Align managed quota with admitted inventory | DeepSeek | Accepted | 219 accepted |

Codex accepted 220 and 238 at `f60425aa`. Task 233 needs a serial slot on an owned release-shaped Compose project. Task 234 follows 248 locally and ships with it in the hosted pilot verified in 210. Task 252 covers release runtime checks. [Review and evidence](../83-deepseek-batch-238-220-215-237.md#14-codex-review-and-next-actions-2026-12-05)

## Active dependency graph

The YAML files specify exact dependencies. Completed research and approval are recorded above.

```mermaid
flowchart LR
    V["233 · 500-file verification<br/>Codex · Waiting for Docker"]
    G["248 · Draft PR workflow<br/>DeepSeek · Ready"]
    I["Publish and run hosted pilot<br/>Repository maintainer"]
    H["210 · Verify hosted pilot<br/>Codex · Blocked"]
    C["234 · Add configuration checks<br/>DeepSeek · After 248"]
    R["252 · Release qualification<br/>DeepSeek · After 210 and registry inputs"]
    G --> C
    C --> H
    I -.-> H
    H --> R
```

## Sources and architectural interpretation

- [Twelve-Factor configuration](https://12factor.net/config): deployment-varying settings belong outside code; stable internal application structure need not become env configuration.
- [FastAPI settings](https://fastapi.tiangolo.com/advanced/settings/) and [generated clients](https://fastapi.tiangolo.com/advanced/generate-clients/): validated server settings and OpenAPI-derived clients support separate runtime-policy and schema channels. The small capability projection and incremental type-generation scope are this proposal's architectural choices.
- [OpenAPI schemas](https://learn.openapis.org/specification/content.html): schema constraints describe request shapes; do not confuse a static schema ceiling with a deployment's effective policy.
- [PostgreSQL CHECK constraints](https://www.postgresql.org/docs/18/ddl-constraints.html): database integrity expressions cannot safely depend on changing external/table configuration.
- [OWASP input validation](https://cheatsheetseries.owasp.org/cheatsheets/Input_Validation_Cheat_Sheet.html) and [secure code review](https://cheatsheetseries.owasp.org/cheatsheets/Secure_Code_Review_Cheat_Sheet.html): client feedback supplements authoritative server validation; automated inspection needs manual review of actual control/data paths.
