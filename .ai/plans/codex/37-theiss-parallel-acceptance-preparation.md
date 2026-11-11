# Theiss parallel acceptance preparation

Historical planning record for the 075–080 review and 081–088 dispatch. Use the [roadmap](theiss-roadmap.md) and [081–088 acceptance review](39-theiss-batch-081-088-review.md) for current decisions. The 059 record below covers its earlier candidate.

Reviewed 075–080 and their follow-ups through `3204e0d5` on 2026-11-10. The batch recheck reported 439 focused passes, one skip and one deselection. The real Docker role and sizing proofs support the delivered harness changes. The 079 public probe reported 16 passing steps, real primary publication, a retained V1 response and distinct primary and secondary generations. The checked-in completion record leaves one unresolved inconsistency in the secondary row-budget evidence. [079 evidence](../../tasks/done/079-verify-live-presentation-fixture-handoff_DONE.yaml).

The implementation ledger is available with `git show f66292a9:.ai/plans/36-theiss-runtime-evidence-closure-075-080.md`.

## Review findings

At dispatch, the row-budget discrepancy was an evidence failure pending reconciliation. An independent synthetic check reproduced a 42-row recommendation with a 45-row combined capture. Task 081 subsequently added effective-cap reconciliation, while its required fresh live proof remains open. [Query service](../../../src/mkobi/services/dashboard_query_service.py), [live probe](../../../tests/dashboard_packages/theiss_v2_live_checks.py).

The review cleared the 076 code blocker from 046 and the 080 code blocker from 047. Installed verification still requires the approved candidate and actual wheel and role evidence. Sizing still requires approved inputs, a complete measurement and a bounds decision.

## Ready batch

The following table records the original assignment scopes. Reopened tasks now carry their corrective instructions in Plan 39.

| Task | Work independent of the blocked release gates |
| --- | --- |
| [081](../../tasks/todo/081-verify-effective-presentation-row-budget.yaml) | Bind and verify the secondary's actual row caps and counts. |
| [082](../../tasks/todo/082-stage-owned-browser-acceptance-fixture.yaml) | Recreate the owned synthetic browser target and hand it to Codex. |
| [083](../../tasks/done/083-rehearse-managed-batch-api-acceptance_DONE.yaml) | Run the two-member, overlap, Cancel, Load and Clear scenarios through the public API on a separate synthetic target. |
| [084](../../tasks/done/084-inspect-dashboard-png-acceptance-artifacts_DONE.yaml) | Prepare independent PNG artifact inspection for G-EXPORT. |
| [085](../../tasks/todo/085-inspect-dashboard-pdf-acceptance-artifacts.yaml) | Prepare independent PDF artifact and geometry inspection for G-EXPORT. |
| [086](../../tasks/todo/086-make-offline-wheel-verification-bootstrap-runnable.yaml) | Replace the plain Python container example with an executable offline tools-image bootstrap and reuse wheelhouse preflight. |
| [087](../../tasks/done/087-generate-private-sizing-inventory-manifest_DONE.yaml) | Generate private manifest entries from an explicit synthetic inventory with bounded reads. |
| [088](../../tasks/todo/088-rehearse-compatible-package-rollback.yaml) | Rehearse compatible V1/V2 activation and rollback on a separate synthetic candidate. |

Tasks 082, 083 and 088 were bounded synthetic verification assignments. The [original batch plan](../38-theiss-acceptance-preparation-batch-081-088.md) retains the implementation reports. Follow Plan 39 for corrective dispatch and shared-file serialization.

## 059 execution record

- Backend runs at `37994b84` passed in 1,000.27 and 1,003.09 seconds. Both selected 2,886 cases and deselected the explicit installed-release test. The 11 skips were the Docker CLI case and ten PowerShell cases in the Linux test container.
- The frontend pair was started with the frontend tree matching `37994b84`. No outcome for either run is recorded here.
