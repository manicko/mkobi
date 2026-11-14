# B07 approval readiness

Reviewed 2026-11-13 on `f50300d2ad7d5408e82eea5a2d210e0ce69974b4`. Checkout changes were limited to planning and task files. This record documents preflight evidence for 097 and 098.

Task 112 subsequently repaired the export failures below. Codex independently verified the downloads and started live batch verification on `d6207951`. [Current acceptance evidence](50-resolve-live-dashboard-export-timeout.md#codex-acceptance-review).

## Browser preview

The isolated `mkobi-082-b07` project served the 25-file production bundle with SHA-256 `a79ccbb77c45c8cadcbde0cf321993b1e8e3453711bd1b660f0ad5914f6e0bd6`. The handoff was consumed and teardown left no containers, volumes or networks under its project label.

- With `Cat Geometry`, `A20-54` and `TVR`, the browser rendered all 11 figures. At 1920×1080 the three intended pairs aligned. The SVG contained both right-side and above-plot legends.
- Changing palette D to E left the API log count for package query and options at seven. The remaining presentation and V1 interactions are listed in the [browser handoff record](48-theiss-browser-handoff-acceptance.md).
- The first chart PNG timed out twice, including in a visible tab. The full-dashboard PDF also timed out. The UI reported “The export took too long and was stopped.” No download was observed in the in-app Chromium browser. [112](../../tasks/done/112-resolve-live-dashboard-export-timeout_DONE.yaml) records the fixes and successful downloads.

## Candidate and sizing

- **097 remains blocked on DV2-5.** [109](../../tasks/done/109-scope-rollback-variant-build_DONE.yaml) provides clean-image rollback rehearsal evidence. All 28 rollback contract tests passed independently on the host. The Linux test image lacked Git for three of these host-oriented tests. The preview uses read-only source mounts and does not establish installed candidate identity. Candidate authorization, pinned role artifacts and the bounded sizing envelope remain to be recorded after the integrated verdict.
- The existing read-only inventory generator hashed the 35 ordered compressed members and reconciled exactly 352,112,434 bytes. Ordered content SHA-256 is `d8340def9050137b938578cf8de31f310580e81a12eb1e47465a3b7304984564`. The private draft is under `.ai/tmp/theiss-b07/097-preflight/`. The probe used a 16 MiB member ceiling, 384 MiB total ceiling and 45-second deadline for compressed hashing only. These values do not size the production worker or import settings.
- **098 remains blocked on 047.** All 125 sizing CLI and inventory tests passed on Linux. The Windows attempt had 24 sizing failures and one skip, including symlink privilege and Linux cgroup requirements. The available local preparation report is an unapproved synthetic demo. There is no complete approved 35-member worker sizing report tied to accepted 045 and 046 artifacts, so no limits or manifest were approved.
