# Theiss batch 081–088 review and next batch

Historical review of the first delivery. The [batch 2 acceptance review](41-theiss-batch-2-acceptance.md) records which findings were resolved and what remains.

Reviewed candidate `8d82917b` and the correction subsequently committed as `e76ae9a2` on 2026-11-10. The [roadmap](theiss-roadmap.md) owns milestone status. This record explains acceptance decisions and the next task scopes.

## Findings and acceptance

| Task | Decision | Verified finding and required evidence |
| --- | --- | --- |
| 081 | Reopened | The DONE record explicitly leaves AC2 unrun. The source now reconciles row caps, but a fresh two-origin public proof is still required. Recorded 079 counts are synthetic input to a checker. |
| 082 | Reopened | `LiveStageActions.prepare` creates ordinary dashboards for both V1 and unmanaged roles. It provisions no frozen V1 binding and publishes no rows. `render_compose` includes no worker. Route 200 responses and constant G11 centres cannot establish chart readiness. The recorded target was also torn down before Codex acceptance. |
| 083 | API preparation accepted | The API and worker rehearsal covers publication, Cancel, Load and Clear. The correction in `e76ae9a2` retires terminal batches through production cleanup. The independent selection passed 625 tests, including the worker module after the rehearsal. Browser cache and authority acceptance remain open. |
| 084 | Preparation delivered with follow-ups | The independent PNG decoder and CLI are present. The quoted chart ID correction is in the working tree. Input file reads are unbounded and an evidence path can overwrite an input. Tasks 090 and 091 address these defects. |
| 085 | Reopened | Tests feed shaped Poppler output. There is no actual passing Poppler inspection of the generated PDF. Local `pdfinfo` observes four A3 pages and exposes the snapshot with `-custom`, without an `Info:` header. Use that real interface to simplify metadata extraction. The partial-toolchain host also reproduces a failing availability test, assigned to 092. Raster typography still requires captured rendering and placement evidence at `G-EXPORT`. |
| 086 | Reopened | The documented image is the upstream Python base, while the command requires the derived image's `/app/.venv/bin/python`. Running that exact image and entry point fails with `no such file or directory`. A Dockerfile FROM digest identifies the base only. The earlier validator's claimed bootstrap reproduction is insufficient. |
| 087 | Preparation accepted | Explicit ordered inventory, bounded digest streaming, containment and manifest round-trip checks pass in the independent selection. Synthetic inventory preparation supplies neither an approved real inventory nor measured production bounds. |
| 088 | Reopened | The reverse branch creates a second dashboard already bound to V1, copies data into it and reapplies V1 at revision 1. This is a no-op. Verify a real V2-to-V1 definition change on the same upgraded dashboard. |

## Gate decisions

No product acceptance gate is closed by this batch review. Presentation still requires 081 and a truthful, live 082 handoff. V1 acceptance requires an actual retained V1 binding. Export requires real artifact checks and browser downloads. Batch acceptance requires browser interactions. Candidate acceptance requires the real reverse transition. Installed verification and sizing still require candidate authorization and complete evidence.

Tasks 045–047 and 028 retain their release prerequisites. Correcting 086 is a further execution prerequisite for 045. The 087 helper is available for private inventory preparation. There is no approved sizing manifest or basis to apply 028.

## Recheck of 081 and 082

Rechecked after the implementor's completion claim, with HEAD at `e76ae9a2`. No subsequent changes to either implementation or new live proof were found.

- **081** retains `evidence.ac2.status: not-run` and explicitly states that recorded 079 values were supplied as synthetic reconciliation input. The independent Python selection passes the checker tests, which establishes its source behavior. A fresh runtime capture remains the task's unmet acceptance criterion.
- **082** still describes its V1 and unmanaged dashboards as deliberately unapplied and unpublished in `LiveStageActions`. Both are created through the ordinary dashboard route. Its Compose renderer has no worker, and its handoff records teardown and absence of the target. A route named retained V1 is insufficient to exercise the managed V1 browser path or supplied G11 centres.

Both tasks remain pending corrective work. Their original evidence is preserved in the reopened YAML files, alongside the precise revision instructions.

## Next batch

All entries below can start against existing source and synthetic inputs. Reopened tasks retain their original IDs and completion evidence with a Codex review addendum.

| Task | Roadmap milestone | Scoped outcome |
| --- | --- | --- |
| [081](../../tasks/done/081-verify-effective-presentation-row-budget_DONE.yaml) | DV2-3-VERIFY | Run the missing fresh two-origin proof and record actual effective caps and returned totals. |
| [082](../../tasks/done/082-stage-owned-browser-acceptance-fixture_DONE.yaml) | DV2-3-VERIFY | Repair and stage a populated V2, genuinely retained V1 and unmanaged browser target. |
| [085](../../tasks/done/085-inspect-dashboard-pdf-acceptance-artifacts_DONE.yaml) | DV2-4 | Validate the inspector against actual Poppler output and simplify snapshot extraction. |
| [086](../../tasks/done/086-make-offline-wheel-verification-bootstrap-runnable_DONE.yaml) | B07 | Use a real derived tools image identity and reproduce the offline bootstrap. |
| [088](../../tasks/done/088-rehearse-compatible-package-rollback_DONE.yaml) | DV2-5 | Rehearse a real reverse transition on the upgraded dashboard. |
| [089](../../tasks/done/089-make-test-startup-reset-explicit_DONE.yaml) | B07 | Make test reset explicit and preserve the seeded admin after an intentional reset. |
| [090](../../tasks/done/090-bound-png-inspection-inputs_DONE.yaml) | DV2-4 | Bound PNG and snapshot reads and enforce the export pixel ceiling. |
| [091](../../tasks/done/091-protect-inspector-inputs-from-evidence-writes_DONE.yaml) | DV2-4 | Refuse evidence destinations that alias input artifacts or expectation files. |
| [092](../../tasks/done/092-make-pdf-tool-availability-tests-deterministic_DONE.yaml) | DV2-4 | Fix the availability test that assumes finding pdfinfo means every Poppler tool is installed. |

Use one implementor at a time. Serialize 081 and 082 on the fixture files, 085, 091 and 092 on PDF inspection, and 090 and 091 on PNG inspection. Task 082 uses development mode on its own disposable database, so it can stage independently of 089. Codex owns browser acceptance, sizing decisions and the independent quality reruns in 059.

## Verification record

- The exact 086 upstream-image/interpreter invocation fails at OCI process creation. No wheelhouse check is reached.
- Real local `pdfinfo` observes four pages at 1190.55 × 841.89 points. `pdfinfo -custom` returns one `mkobi.export.snapshot.v1` field and no `Info:` block. The full Poppler toolchain is still needed for font and text acceptance.
- Frontend production build and lint pass. The initial frontend test run failed during sandbox temporary-file renames before collection and was rerun outside the sandbox.
- The shared test container was replaced during the first backend run. That interrupted run supplies no gate evidence. Further backend validation uses the owned `mkobi-codex-batch-audit` Compose project and the installed interpreter, with separate DB and Redis ports.
- The isolated backend selection passed **625 tests, 3 skipped and 1 deselected** in 653.76 seconds. It includes all eight tasks' Python modules, sizing CLI and the worker module after the rehearsal. The three skips require Docker inside the test image and supply no live proof.
- The focused frontend selection passed **74 tests and failed 1** in 17.07 seconds. The failure is `typed unavailable > resolves a missing tool to a typed verdict on the real host through the committed CLI`. The test expects exit 0 or 1 when only pdfinfo exists, while the CLI correctly reports missing remaining tools with exit 2. The earlier full frontend fork run stalled and was stopped, so it supplies no full-suite acceptance.
- Fresh-cache nonincremental mypy passed the rollback and browser-stage modules with no issues in two files. The invocation used `/app/.venv/bin/python -m mypy --no-incremental --cache-dir /tmp/codex-mypy-audit`. The earlier three-error report did not reproduce and creates no fix task.
- A disposable copy of the real 084 PNG passed inspection with its own path as the evidence destination, then contained JSON instead of PNG bytes. Task 091 addresses this reproduced input-destruction defect.
- The 083 regression source tested by this run matches the correction committed in `e76ae9a2`. Its working-file SHA-256 was `682ccccefb29b3ac7f55b175a8fb215a3fef6b6ea1ed41fe35877529e4f899a7`. The audit project's containers, volumes and network were removed with its exact Compose project name.
