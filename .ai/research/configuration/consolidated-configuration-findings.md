# Consolidated configuration audits — Codex validation

**Reviewed 2026-12-03 at `d8dcfd721f1ac4bb2e36ad9038432204078ac549`.**
**Verdict: audits 211–213 accepted as pinned research, with the architectural corrections below.** This accepts their evidence, not every recommendation or any production change. DeepSeek performed the file audits; Codex validated the reports and consolidated their findings.

## Evidence and coverage

| Check | Independent result |
| --- | --- |
| Audited revision | `018298216f4f6ae0d8c04792b182c47ae0e5b5ce` |
| 211 backend ledger | 342 paths; 166 inventory rows |
| 212 frontend ledger | 254 paths; 70 inventory rows |
| 213 deployment ledger | 688 paths; 80 inventory rows |
| Ledger union | Exactly 1,284 tracked paths at the audited revision; no duplicate, missing or invented paths |
| Inventory union | 316 rows → 296 distinct concepts; 20 concepts shared across reports |
| Ownership/classification | No conflicting owner or classification for a shared concept; all ledger concept references resolve |
| Source anchors | 318 parsed inventory authority anchors resolve to existing files and valid line numbers; this checks locations, not the semantics of every citation |
| Task moves | All three baseline todo blobs equal their delivered DONE blobs before Codex acceptance annotations |
| Seven reported commits | File changes confined to research, task moves and four documentation files; no production/test/migration/Compose changes in these commits |
| Current revision drift | 1,300 tracked paths: backend/tests 343, frontend 254, remaining 703 |

Coverage is exact **at the audited revision**, not a claim that Codex re-audited every current path. The reports explicitly exclude 599 generated/binary/historical/other justified paths in total; ledger accounting is not a claim of semantic review of excluded contents. Since the baseline, 20 paths were added and 4 removed through task moves; existing changes are Makefile scan wiring and four documentation status clauses. Application source, frontend, Compose and migrations have no changes in this interval.

The current extra backend-test path is `tests/test_dependency_scan.py`. New live tooling is `.ai/tools/run_dependency_scan.py`, documented in `docs/10-deployment/dependency-maintenance.md`; Makefile adds only the scan command and does not change `Invoke-Check`. These belong to the parallel 208/210 dependency-maintenance work, not an audit performed by Codex here. The generated inventory rollout must account for that integration delta at its implementation revision; the 296-concept CSV is a consolidated **baseline research inventory**, not a complete current runtime registry or an enforced policy.

Independent validation used strict CSV parsing, pinned `git ls-tree` set comparison, Git blob comparison and commit scope checks. Selected source witnesses were reread for member limits, worker reconstruction, preparation, lock ordering, timing, description validation and the actual Makefile gate. The installed FastAPI 0.136.3 handler was inspected without importing application settings: body reading precedes dependency resolution. A synthetic declaration probe produced 148,013 bytes for 500 long names versus 24,562 bytes for 501 short names, disproving a proposed pre-parse member-count test based on bytes.

No pytest/lint/build, Docker/database operation, source-data import or real `.env` read was required or performed by this consolidation. This review is not fresh production regression qualification. Scratch verification scripts/results are local ignored evidence, not committed reproduction tools.

## Consolidated inventory and metadata reconciliation

[Consolidated inventory](consolidated-configuration-inventory.csv) retains one row/owner/classification per concept, source audit IDs, baseline/review revisions and provenance. It contains 52 operational, 75 infrastructure, 89 internal constants, 22 derived values, 43 API contracts, 7 design tokens and 8 secret concepts. Secret defaults are redacted.

There were **38 metadata-field differences** despite zero owner/classification conflicts. Most were `int` versus `integer`, equivalent range wording or a derived default versus its evaluated value. Backend/source-owner metadata is canonical for shared server concepts; consumer references/provenance are merged. Explicit rulings:

| Concept | Reconciliation |
| --- | --- |
| Batch total compressed bytes | Publicly disclosable admission capability; retain member/total coherence relation |
| Admission duration | Publicly disclosable; actual current deadline exposure is still missing |
| Intermediate-byte and aggregate-row budgets | Internal policy; no client-side admission prediction from these counters |
| Observation window | Preserve formula `job_timeout + 300`, not only its default result 1200 |
| Catalog page size | Default 20 descriptors, range 1..100; distinguish client page preference from server default |
| Password byte bound | Fixed implementation constraint of 72 UTF-8 bytes, not an operator range |

Here `visibility` means permitted disclosure classification. It does **not** assert that a capability endpoint already exposes a value. The individual reports are retained unchanged; this document supersedes contradictory metadata/recommendations for consolidation.

## Confirmed priorities

| Group | Evidence | Disposition |
| --- | --- | --- |
| Member-count policy duplicated across settings/DTOs/DB/browser | 211 F1–F4; 212 F1; 213 D1/D5 | First functional change: default remains 64, configured 500 becomes representable, 501 refused before durable admission |
| Worker reconstructs the capped DTO and preparation reads live count | 211 F3/F4; `package_batch.py:721`, `ingestion_batch_worker.py:352` | Use persisted accepted inventory/integrity; changing the new-admission limit must not invalidate accepted batches |
| Count guard follows dashboard row-lock acquisition | `ingestion_batch_service.py:338-339` | Authenticate/authorize and reject excessive count without acquiring the publication/admission row lock; retain locked revalidation for valid writes |
| No effective admission capability; 110-second client window vs persisted 120-second server default | 211 F5/F6; 212 F2/F5; 213 D11 | Runtime capability for new drafts; persisted server timing for accepted batches; no independent copied client total |
| ENV reachability is incomplete | 211 F18; 213 D4 | Independently confirmed 13 managed-batch keys absent from shipped Compose text; approve supported ENV matrix rather than forwarding everything blindly |
| Request parsing lacks application-side early byte protection | 211 F8; 213 D10 | Bounded actual receive bytes before JSON decoding, including requests without Content-Length |
| Conflicting form validation and hardcoded failure copy | 212 F3/F6/F7 | Fix 200-vs-500 description and password-policy mismatch through generated/static contract projections and shared server rules |
| Policy lifetime and fail-fast gaps | 211 F6/F7/F9/F10; 213 D7/D12 | Explicit accepted-policy lifetime; validated deterministic timing/limit relationships and deployment/runtime checks |
| Packaged YAML/default duplication, missing generation and documentation drift | 211 F12/F13/F14/F17; 212 F13; 213 D3/D6/D15 | Settings/schema/token owners; override-only YAML semantics; generated catalog/contracts/docs and scoped drift checks |
| Release-gate integration is missing | 213 D14; current `Makefile.ps1:1114-1116` | Coordinate standalone configuration checks with 210; do not silently redefine the deliberate backend-suite exclusion |

## Recommendations corrected or not accepted

1. **A dependency is not an early JSON-body guard on the installed stack.** The FastAPI handler reads/parses the body before resolving dependencies. A route-scoped receive guard must execute before that parsing; merely copying the client-error endpoint's dependency is insufficient. Content-Length can reject early, but actual bytes must also be bounded for missing/misleading lengths and chunked requests. [FastAPI route customization](https://fastapi.tiangolo.com/how-to/custom-request-and-route/)
2. **501 members is a semantic count refusal, not a byte-size refusal.** A 501-member short-name body can be smaller than a legal 500-member long-name body. Require 413 before parsing for a byte-budget breach; require 422 after bounded parsing and before row locking/writes for excess count. Prove ordering with instrumentation, not elapsed time. Account for Unicode/JSON escaping in the supported descriptor byte budget.
3. **Types-only generation does not enforce `maxItems`.** The static schema's deployment-specific 64 is still wrong, and generated validators/schema-driven consumers may inherit it. Do not claim every generated TypeScript type enforces array length. Runtime capabilities and schema constraints solve different problems.
4. **CSV expanded bytes and RAM are not interchangeable.** Reject 213 D8's proposed hard memory-ratio rule as unmeasured. File size alone does not prove OOM or safety with streaming processing. Use actual container/resource validation, measured capacity evidence and a warning for unqualified envelopes; do not invent a bytes-to-RAM formula or automatically change budgets.
5. **Do not impose `upload ceiling <= worker /tmp tmpfs` globally.** Resolve each path's real temp destination and live-file lifecycle first. Managed preparation uses configured staging; legacy temporary copies may use a different destination. Only enforce a storage bound supported by the actual path. Cumulative intermediate charge is not peak disk occupancy.
6. **Do not parse CHECK SQL with a generic numeric-bound recognizer at every startup.** Use migration head plus targeted known integrity-constraint checks in deployment/integration qualification. Preserve positivity/uniqueness/FKs; version the intended schema. `alembic check` alone is not the proof for these CHECK changes.
7. **Do not freeze another arbitrary count ceiling or extract every literal.** The declared storage representation is a legitimate technical bound; a new unexplained 500/1000/10000 is not. Repeated independent concepts, fixtures and historical migrations remain valid exceptions.
8. **A local duplicate `Settings` test does not prove deployed API/worker parity.** Separate local model, rendered Compose and runtime evidence. Do not expose full settings or hash secrets to obtain a policy comparison.
9. **Audit 213's "900 s lease" wording is incorrect.** The default is job timeout 900 s, admission 120 s, execution lease 120 s (`config.py:620-624`, also 211 probe). Treat this as a report wording correction, not a production defect.
10. **Keep deliberate client policy separate.** Catalog page size can be a named UI preference within the server contract; independent export inspectors are intentional oracles. A shared default is not automatically one concept. No blanket numeric-literal rule or one global transport timeout is approved.

## Final proposal and approval boundary

The proposed final architecture and phased acceptance criteria are in [plan 79](../../plans/codex/79-configurable-limits-and-api-contracts.md#final-architecture-proposal-after-consolidation).

Audits 211–213 were accepted at their pinned baseline. The user approved the consolidated findings and final architecture on 2026-12-03. The [implementation task register](../../plans/codex/79-configurable-limits-and-api-contracts.md#implementation-tasks) records execution and acceptance. The inventory remains baseline evidence. Task 229 refreshes changed and newly added tooling before claiming current inventory coverage.

The malformed `eb8b70e0` subject is history hygiene only. No amend/reset/rebase was performed.
