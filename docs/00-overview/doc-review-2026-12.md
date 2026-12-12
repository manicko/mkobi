---
id: doc-review-2026-12
domain: overview
tags:
  - documentation
  - governance
  - review
  - cadence
related:
  - doc-maintenance-rules
  - development-process
  - roadmap
---

# Documentation sweep — 2026-12-11

## Purpose

The report the documentation review record names. It records what the first monthly sweep of the
inventoried key normative documents covered, the contradiction each finding names and how it was
routed, and the due state the read-only gate reads. The policy, the owner and the record itself live
in [doc-maintenance-rules.md](doc-maintenance-rules.md#ownership-and-review-cadence); this page is the
evidence, not a second copy of the policy.

## The sweep

| Field | Value |
| --- | --- |
| Date | 2026-12-11 |
| Owner | `tech-lead` |
| Cadence | Monthly, 31 days |
| Next due | 2027-01-11 |
| Method | Each covered document read against its source of truth: `.ai/roadmap.yaml`, `.ai/tasks/**`, `.ai/context/openapi.json`, `.ai/context/api-inventory.json` and the documents the claim delegates to |
| Revision | The documentation change set of task `394` (`PWF-01`), landed with the inventory, the cadence record and the anchor corrections |

**Covered.** The product specification, the system overview, the documentation maintenance rules, the
six track documents under `docs/roadmap/`, and the seven anchors the earlier baseline declared broken.
The track documents and the anchors were read in full; the overview and the specification were read
for their normative claims about the API surface and the planning artifacts.

**Not covered.** The five API contract sets (`01-auth/` to `05-health/`), the backend, frontend,
security and database standards, deployment, the operator guides, the ADRs and the decision register
were read only for the cross-references the covered documents use. Their claims against the code were
not verified in this sweep and are not reported as reviewed. The next sweep starts there.

## Findings

| # | Document | Claim | Source of truth | Correction | Disposition |
| --- | --- | --- | --- | --- | --- |
| F1 | `docs/roadmap/r-03-identity-access.md` | `IA-01` is `planned` | `.ai/roadmap.yaml` records `in-progress` | The status mirror is removed; the page points at the registry row and the generated view | Fixed in this change set |
| F2 | `docs/roadmap/r-04-theiss-row-reduction.md` | `TRR-02` carries five acceptance conditions | `.ai/roadmap.yaml` carries six `accepts_when` entries for `TRR-02` | The duplicated condition list is removed; the registry row and the plan are named as the only homes | Fixed in this change set |
| F3 | `docs/roadmap/r-01-pa-ingestion.md`, `r-02-m03-release.md`, `r-05-dashboard-interaction-architecture.md` | Each page restates a status, an owner, a review date and an acceptance-condition list | The registry row, the plan and the task queue own those facts | All three are converted to navigation over the registry row, the plan and the generated view | Fixed in this change set |
| F4 | `docs/00-overview/overview.md` | The API Overview table lists the endpoint groups the backend exposes | `.ai/context/api-inventory.json` also lists the managed ingestion-batch operations and client-error reporting | None in this change set: adding rows to a summary table is a product claim the owning category must confirm | Routed to the 2027-01-11 sweep, owner `tech-lead` |
| F5 | `docs/00-overview/overview.md`, `docs/01-auth/auth-api.md`, `docs/05-health/health-api.md`, `docs/06-backend/architecture.md` | A specification section documents the full API endpoint listing | `docs/SPEC.md` carries no API-responsibility section; the listing is `docs/99-reference/api-capability-inventory.md` | Each link is retargeted to the capability inventory, which carries the listing and its authorization gates | Fixed in this change set |
| F6 | `docs/03-processing/processing-api.md` | A `Data Models` section describes the result payload | The payload is `ProcessingResultData` in `.ai/context/openapi.json`; no section described it | A `Processing result data` section now carries the contract, and the reference points at it | Fixed in this change set |
| F7 | `docs/00-overview/development-process.md` | The artifact table gave the track documents "acceptance conditions … and a milestone row mirroring the registry" | The converted track documents are navigation only; the registry row and the plan own the status and the conditions | The `Owns` and `Must never contain` cells now describe navigation and forbid a status, owner, condition or task mirror | Fixed in this change set |

Six findings are corrected here and one is routed with an owner. The two drifts the plan recorded
(`IA-01` and `TRR-02`) are F1 and F2; they are the reason the track documents no longer carry state at
all, because a mirror that agrees today is still a second copy that can drift.

## Due state

| Fact | Value |
| --- | --- |
| Record | `docs/00-overview/doc-maintenance-rules.md#ownership-and-review-cadence` |
| Last review | 2026-12-11 |
| Next due | 2027-01-11 |
| Report | `docs/00-overview/doc-review-2026-12.md` (this page) |
| Gate | `uv run --no-sync python .ai/tools/roadmap.py docs-audit --due` — exit `0` on this change set, which prints the owner, the cadence, the last review, the next due date, the overdue days and the covered scope |
| Hosted scheduling | Unproven. No scheduled job runs this sweep; the record, this report and the gate are the implemented local fallback |

## Evidence

- `uv run --no-sync python .ai/tools/roadmap.py check` — every relative link and heading anchor under
  `docs/` resolves, so the seven declared anchor rows and the declared inventory rows now report
  `stale baseline`, which is the removal list this change set hands to the baseline edit in
  `.ai/tools/planning_docs.py`. No other class failed. A stale row is itself a failure, so the two
  edits land together and the class then reports zero findings for the resolved defects.
- `uv run --no-sync python .ai/tools/roadmap.py docs-audit --due` — exit `0`, which is the due gate
  passing on this report rather than on an asserted date. Before this change set the same command
  exited `1` with "no documentation review record exists".
- The inventory table in [doc-maintenance-rules.md](doc-maintenance-rules.md#documentation-inventory)
  classifies all sixty-eight Markdown documents under `docs/` in twenty-five category rows, and every
  source it names exists. The change set that carried it is the revision this sweep was performed at.
