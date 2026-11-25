# Host-width and content-search acceptance

Codex reviewed **`7dd97ca0` on 2026-11-25**. **Accept 160 and 165.** Their coding defects are resolved; prior acceptances, including 163, remain valid. DV2-3D is accepted: **13/16 milestones (81.25%)**. Codex is continuing the now-ready real-response presentation/export checks in this session.

## Independently verified

- **87 files / 1651 frontend tests pass**, four workers, 83.72 s; lint and build pass. Coverage: statements 87.61%, branches 81.25%, functions 87.81%, lines 90.14%. Source/test code was not changed by Codex.
- **160:** the preserved six-category desktop case now aligns actual Plotly plot tops and corresponding rows. At 1366 the content-host witness is 627 px, gutter 142, tops **132/132**, row drift **0**; at 1920 and resize return, tops **86/86**, drift **0**. At 390 the cards stack, with complete labels/legend/Av text and no measured adjacent label overlap. Cross-card absolute row equality is not meaningful for vertically stacked cards; Plotly's local auto-margin on the longer legend is visible and fits inside its own card.
- **160:** the normalized 80-category packed legend passes at 530 px under the existing 1200 ceiling. The genuine over-ceiling test remains explicit. Declared-but-no-annotation rail members now match their unflagged controls; the independent threshold scan finds no remaining paired-band difference.
- **165:** the preserved production pure-planner witness now tries **1600/1200/1090/1145/1172/1158/1151/1154**, accepts measured width **1151**, total height 10400, decoded pixels **47881600**, within eight unique attempts and unchanged limits. Current-document public export, fixed compatibility, finite refusal and upward backtracking remain qualified.
- Ordinary three-/30-entity resize replay retains eleven cards, no horizontal overflow, native hover, selection-label retention and palette-only changes without analytical requests. Eight real PNGs and the small/dense PDFs (**six/twelve A3 landscape pages**) pass independent exact-metadata/CRC or nine-check PDF inspection. These synthetic presentation fixtures do not substitute for full source-response acceptance.

## Ready Codex chain — execution underway

The existing development database has one unmanaged dashboard and no reusable managed source-data target. Codex therefore staged an **owned V2-only target**, using the accepted backend image with the current source mount and the exact freshly built frontend, under the current approved B07 import/worker/database settings. The unchanged V1 regression remains accepted; the obsolete V1/V2 common-contract seeder is not required for this V2 check.

Project: `mkobi-082-design-7dd97ca0`; all services, volumes and data are separate from the existing stacks. All **35 original read-only source members / 352112434 compressed bytes** transferred through the public managed-batch API. The real worker is preparing/publicizing that batch. Codex owns the remaining publication observation, immediate browser/artifact consumption, exact response capture and ownership-scoped retirement. This is an executing validation action, not an external blocker or a request for another implementor task.

Current release-gate status remains provisional while that check runs: G-PRESENTATION and task 164/G-EXPORT are **in progress**; G-FINAL follows their results. No new implementation task is warranted unless those checks expose an uncovered defect. TQ-03 remains independently blocked on the CI maintainer's runner/PR inputs.

## Evidence

- [Ordinary resize and downloads](../../tmp/codex-review-7dd97ca0-20261125/browser-results.json), [six-category geometry](../../tmp/codex-review-7dd97ca0-20261125/six-long-segments/browser-results.json), [content-host/props witness](../../tmp/codex-review-7dd97ca0-20261125/six-long-segments/fiber-results.json), [dedicated native hover](../../tmp/codex-review-7dd97ca0-20261125/native/results.json).
- [Independent boundary checks](../../tmp/codex-review-7dd97ca0-20261125/boundary-probes.json), [public content export](../../tmp/codex-review-7dd97ca0-20261125/export-width-probe.json), [artifact inspections](../../tmp/codex-review-7dd97ca0-20261125/artifact-inspections.json).
- [Owned real target identity](../../tmp/codex-review-7dd97ca0-20261125/real-stage/identity.json), [input inventory and hashes](../../tmp/codex-review-7dd97ca0-20261125/real-stage/inventory.json), [public batch observation](../../tmp/codex-review-7dd97ca0-20261125/real-stage/status.json).

Implementation quality: the changes remove duplicated measurement policy, retain pure shared geometry and fix the bounded search without changing analytical values or raising caps. The acceptance evidence is now materially stronger than helper-only assertions. No implementation ETA is inferred from this validation run.
