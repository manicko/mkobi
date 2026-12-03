# Project-wide configuration management and contract synchronization

**Status: principles and expanded scope approved; DeepSeek read-only audits ready.** Baseline: `be7bb111`, planning updated 2026-12-03. Owner: Codex planning, report validation and architecture; DeepSeek performs audits 211–213 and later approved implementation. Codex does not execute these audits or launch its own substitute audit agents. Milestone: `C01`, a project-wide extension tracked alongside the historical Theiss MVP. Existing 35-member acceptance does not establish 500-member support. The consolidated findings and final architecture require a separate user approval before implementation tasks or production refactoring.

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

## Approved direction; final architecture pending audit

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
| [211](../../tasks/todo/211-audit-backend-policy-and-contract-constants.yaml) | DeepSeek | Ready; read-only | Backend/worker/DTO policy ledger and evidence |
| [212](../../tasks/todo/212-audit-frontend-runtime-policy-duplication.yaml) | DeepSeek | Ready; read-only | Frontend/API-type/UI policy ledger and evidence |
| [213](../../tasks/todo/213-audit-persistence-and-deployment-policy-boundaries.yaml) | DeepSeek | Ready; read-only | Schema/deployment/tooling/documentation ledger and evidence |
| Principles and scope approval | User | Approved | Project-wide classification, registry, synchronization, fail-fast and CI requirements confirmed |
| Consolidation and architecture proposal | Codex | After DeepSeek reports | Validate evidence and coverage, reconcile concepts and propose the final architecture; do not repeat the full file audits |
| Final findings/architecture approval | User | After consolidation | Explicit approval required before implementation task creation or production refactoring |
| Implementation task specifications | Codex | After final approval | Issue small YAML tasks only for approved, evidence-backed changes |
| Refactoring | DeepSeek | Not dispatched | Implement only the approved, evidence-backed task set |
| Acceptance | Codex | After implementation | Independent boundary, migration, contract-generation and public-flow checks |

## Candidate refactoring sequence after final approval

1. Codex accepts the three DeepSeek reports, consolidates their inventories and proposes one owner per concept. Obtain the user's final findings/architecture approval before creating implementation tasks. Record existing supported hard bounds; no automatic mass extraction.
2. Implement the batch-count migration and backend admission policy with compatible reads, bounds and rollback checks.
3. Add the minimal capability DTO/read and generated contract/check; keep existing HTTP behavior.
4. Replace browser policy mirrors with capability-driven pure validation and truthful labels/timing. Preserve authority changes, cancellation and recovery.
5. Add generated inventory/docs, ENV parity, fail-fast/deployment and OpenAPI checks plus focused hardcoding guards. Follow the evidence-backed project-wide priorities; roll out the batch-count changes as migration → compatible backend/worker → frontend → operator env increase. Old browser bundles may remain more restrictive during the transition; do not claim their UI immediately supports 500.
6. Codex verifies 1/default/custom/500/501 boundaries, 500-member real persistence and tiny-file completion, existing 35-member compatibility, API/worker consistency, stale/missing capability cases, no-secret exposure, deadline/restart behavior and downgrade refusal. Expensive real-data performance measurements remain separately owned.

No production code, tests, migrations, live services or real env files change during this proposal/audit stage. Approved principle documentation, instructions and task specifications may change now. Refactoring tasks are authored only after the consolidated audit findings and final architecture are approved. No separate configuration service, generic registry framework, broad transport rewrite or unrelated performance/dependency implementation is authorized.

## Active dependency graph

```mermaid
flowchart TD
    A["211 · Backend policy audit<br/>DeepSeek · Ready"]
    B["212 · Frontend policy audit<br/>DeepSeek · Ready"]
    C["213 · Persistence/deployment audit<br/>DeepSeek · Ready"]
    R["Validate reports and consolidate final architecture<br/>Codex · After DeepSeek audits"]
    U["Approve consolidated findings and final architecture<br/>User · After consolidation"]
    T["Specify approved refactoring tasks<br/>Codex · After final approval"]
    A --> R
    B --> R
    C --> R
    R -.-> U
    U -.-> T
```

## Sources and architectural interpretation

- [Twelve-Factor configuration](https://12factor.net/config): deployment-varying settings belong outside code; stable internal application structure need not become env configuration.
- [FastAPI settings](https://fastapi.tiangolo.com/advanced/settings/) and [generated clients](https://fastapi.tiangolo.com/advanced/generate-clients/): validated server settings and OpenAPI-derived clients support separate runtime-policy and schema channels. The small capability projection and incremental type-generation scope are this proposal's architectural choices.
- [OpenAPI schemas](https://learn.openapis.org/specification/content.html): schema constraints describe request shapes; do not confuse a static schema ceiling with a deployment's effective policy.
- [PostgreSQL CHECK constraints](https://www.postgresql.org/docs/18/ddl-constraints.html): database integrity expressions cannot safely depend on changing external/table configuration.
- [OWASP input validation](https://cheatsheetseries.owasp.org/cheatsheets/Input_Validation_Cheat_Sheet.html) and [secure code review](https://cheatsheetseries.owasp.org/cheatsheets/Secure_Code_Review_Cheat_Sheet.html): client feedback supplements authoritative server validation; automated inspection needs manual review of actual control/data paths.
