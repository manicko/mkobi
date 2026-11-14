# B07 approval readiness

Reviewed 2026-11-13 on `f50300d2ad7d5408e82eea5a2d210e0ce69974b4`. Checkout changes were limited to planning and task files. This record documents preflight evidence for 097 and 098.

Task 112 subsequently repaired the export failures below. Codex independently verified the downloads and started live batch verification on `d6207951`. [Current acceptance evidence](50-resolve-live-dashboard-export-timeout.md#codex-acceptance-review).

## Browser preview

The isolated `mkobi-082-b07` project served the 25-file production bundle with SHA-256 `a79ccbb77c45c8cadcbde0cf321993b1e8e3453711bd1b660f0ad5914f6e0bd6`. The handoff was consumed and teardown left no containers, volumes or networks under its project label.

- With `Cat Geometry`, `A20-54` and `TVR`, the browser rendered all 11 figures. At 1920×1080 the three intended pairs aligned. The SVG contained both right-side and above-plot legends.
- Changing palette D to E left the API log count for package query and options at seven. The remaining presentation and V1 interactions are listed in the [browser handoff record](48-theiss-browser-handoff-acceptance.md).
- The first chart PNG timed out twice, including in a visible tab. The full-dashboard PDF also timed out. The UI reported “The export took too long and was stopped.” No download was observed in the in-app Chromium browser. [112](../../tasks/done/112-resolve-live-dashboard-export-timeout_DONE.yaml) records the fixes and successful downloads.

## Candidate and sizing

### Approved B07 verification run

Codex approved isolated B07 verification on 2026-11-14 after accepting DV2-5. [Integrated evidence](48-theiss-browser-handoff-acceptance.md#task-119-acceptance-and-integrated-candidate)

| Input | Approved value |
| --- | --- |
| Artifact ID and source revision | `theiss-b07-d28dc1a3`, `d28dc1a3232f5c4c43e93eb0d916d0b3f4e48742` |
| API and worker image | Both use local production image `sha256:5bde66630e95eb60b55a0eea9019ee72a8c3560ed11a58c5252e9f7f82bd8c79`, linux/amd64, Python 3.12.15. The role commands differ. |
| Lock and wheelhouse | `uv.lock` SHA-256 `3fe1a9ffef47f69d17de3882af9df98ce5851dcf00fc323634dd7d8a91485171`. Build the Linux CPython 3.12 wheelhouse from locked, hash-checked artifacts in the existing cache or at the PyPI source recorded in the lock. Use network none for the install check. |
| Owned sandbox | Compose project `mkobi-b07-d28dc1a3`, project network `mkobi-b07-d28dc1a3_default`, dedicated volume `mkobi-b07-d28dc1a3_staging`. Use a fresh synthetic database and run UUID. Keep evidence and private staging under `.ai/tmp/theiss-b07/d28dc1a3/` in separate directories. Use a finite 900-second bootstrap/verification deadline and 120 seconds per role handshake. |
| Read-only sizing inventory | The 35 ordered entries in `.ai/tmp/theiss-b07/097-preflight/sizing-inventory-draft.json`, totaling 352,112,434 compressed bytes. Ordered contents SHA-256 `d8340def9050137b938578cf8de31f310580e81a12eb1e47465a3b7304984564`. Reconcile the inventory before measuring. |
| Sizing container envelope | 4 CPUs, 4 GiB memory, swap disabled, 2 GiB dedicated tmpfs scratch, read-only inputs and no network. 1,800-second cooperative deadline plus the runner's existing hard-kill grace. The scratch counts against the memory limit. |
| Temporary sizing probe limits | 35 members, 16 MiB compressed per member and 384 MiB total, 256 MiB expanded per member and 4 GiB total, 1 GiB cumulative intermediate output, 20 million cumulative aggregate rows, 1,800-second preparation limit. Use the existing values for other settings. Record a typed stop if any limit is reached. |

045 may start. 046 must consume the accepted 045 report. 047 must use both accepted reports and the verified wheel digest in its private manifest. The probe limits apply only to measurement. Task 098 uses the measured result to approve production limits.

- Codex compared the current backend with the replay at `d6207951`. Production Python source and the lock are unchanged, and the Dockerfile change adds Git to the test stage. The production base built locally and 28 host rollback checks passed. A fresh synthetic replay on `76f07579` confirmed revisions 1→2→3 on one dashboard, both stale-generation HTTP 409 responses, and removal of the isolated project's resources and image tags. The prepared-batch fence remains covered by the 088 rehearsal. The 097 decision still needs the integrated verdict and exact artifact identities.
- [109](../../tasks/done/109-scope-rollback-variant-build_DONE.yaml) records the earlier clean-image rollback rehearsal. The 119 review replayed it on the approved production image. Installed candidate identity is verified separately by 045 and 046.
- The existing read-only inventory generator hashed the 35 ordered compressed members and reconciled exactly 352,112,434 bytes. Ordered content SHA-256 is `d8340def9050137b938578cf8de31f310580e81a12eb1e47465a3b7304984564`. The private draft is under `.ai/tmp/theiss-b07/097-preflight/`. The probe used a 16 MiB member ceiling, 384 MiB total ceiling and 45-second deadline for compressed hashing only. These values do not size the production worker or import settings.
- **098 remains blocked on 047.** All 125 sizing CLI and inventory tests passed on Linux. The Windows attempt had 24 sizing failures and one skip, including symlink privilege and Linux cgroup requirements. The available local preparation report is an unapproved synthetic demo. There is no complete approved 35-member worker sizing report tied to accepted 045 and 046 artifacts, so no limits or manifest were approved.
