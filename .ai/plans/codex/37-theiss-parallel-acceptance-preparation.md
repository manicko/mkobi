# Theiss parallel acceptance preparation

Use the [Theiss roadmap](theiss-roadmap.md) for current milestones and blockers. This plan records the 075–080 review, the rationale for 081–088 and the 059 run evidence.

Reviewed 075–080 and their follow-ups through `3204e0d5` on 2026-11-10. The batch recheck reported 439 focused passes, one skip and one deselection. The real Docker role and sizing proofs support the delivered harness changes. The 079 public probe reported 16 passing steps, real primary publication, a retained V1 response and distinct primary and secondary generations. The checked-in completion record leaves one unresolved inconsistency in the secondary row-budget evidence. [079 evidence](../../tasks/done/079-verify-live-presentation-fixture-handoff_DONE.yaml).

The implementation ledger is available with `git show f66292a9:.ai/plans/36-theiss-runtime-evidence-closure-075-080.md`.

## Review findings

The row-budget discrepancy is an evidence failure pending reconciliation. An independent synthetic check fed the 079 counts to the calibration function and reproduced a 42-row recommendation with a 45-row combined capture. The server loop subtracts each emitted chart's returned rows, while the live probe checks the output-limit flag and generation without checking totals against the effective cap. A cap mismatch and a service defect have different fixes. 081 must record which occurred. [Query service](../../../src/mkobi/services/dashboard_query_service.py), [live probe](../../../tests/dashboard_packages/theiss_v2_live_checks.py).

The review cleared the 076 code blocker from 046 and the 080 code blocker from 047. Installed verification still requires the approved candidate and actual wheel and role evidence. Sizing still requires approved inputs, a complete measurement and a bounds decision.

## Ready batch

| Task | Work independent of the blocked release gates |
| --- | --- |
| [081](../../tasks/todo/081-verify-effective-presentation-row-budget.yaml) | Bind and verify the secondary's actual row caps and counts. |
| [082](../../tasks/todo/082-stage-owned-browser-acceptance-fixture.yaml) | Recreate the owned synthetic browser target and hand it to Codex. |
| [083](../../tasks/todo/083-rehearse-managed-batch-api-acceptance.yaml) | Run the two-member, overlap, Cancel, Load and Clear scenarios through the public API on a separate synthetic target. |
| [084](../../tasks/todo/084-inspect-dashboard-png-acceptance-artifacts.yaml) | Prepare independent PNG artifact inspection for G-EXPORT. |
| [085](../../tasks/todo/085-inspect-dashboard-pdf-acceptance-artifacts.yaml) | Prepare independent PDF artifact and geometry inspection for G-EXPORT. |
| [086](../../tasks/todo/086-make-offline-wheel-verification-bootstrap-runnable.yaml) | Replace the plain Python container example with an executable offline tools-image bootstrap and reuse wheelhouse preflight. |
| [087](../../tasks/todo/087-generate-private-sizing-inventory-manifest.yaml) | Generate private manifest entries from an explicit synthetic inventory with bounded reads. |
| [088](../../tasks/todo/088-rehearse-compatible-package-rollback.yaml) | Rehearse compatible V1/V2 activation and rollback on a separate synthetic candidate. |

Tasks 082, 083 and 088 are bounded synthetic verification assignments. Use distinct disposable projects and follow the [batch execution order](../38-theiss-acceptance-preparation-batch-081-088.md) for Docker capacity. Tasks 084 and 085 own distinct inspection surfaces.

## 059 execution record

- Backend runs at `37994b84` passed in 1,000.27 and 1,003.09 seconds. Both selected 2,886 cases and deselected the explicit installed-release test. The 11 skips were the Docker CLI case and ten PowerShell cases in the Linux test container.
- The frontend pair was started with the frontend tree matching `37994b84`. No outcome for either run is recorded here.
