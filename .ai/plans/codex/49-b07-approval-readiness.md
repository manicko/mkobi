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
| API and worker image | Both use local production image `mkobi/b07-candidate@sha256:b9eda3153cddcca8ea9243bba3d7cf3658b2ea90fa9e05cc87ab21e96a4e574b`, linux/amd64. The role commands differ. |
| Lock and wheelhouse | `uv.lock` SHA-256 `3fe1a9ffef47f69d17de3882af9df98ce5851dcf00fc323634dd7d8a91485171`. Build the Linux CPython 3.12 wheelhouse from locked, hash-checked artifacts in the existing cache or at the PyPI source recorded in the lock. Use network none for the install check. |
| Owned sandbox | Compose project `mkobi-b07-d28dc1a3-parity`, project network `mkobi-b07-d28dc1a3-parity_default`, dedicated volume `mkobi-b07-d28dc1a3-parity_staging`. Run the pinned migration against a dedicated synthetic PostgreSQL service and use a fresh run UUID. Keep evidence and private staging under `.ai/tmp/theiss-b07/d28dc1a3/` in separate directories. Use a finite 900-second bootstrap/verification deadline and 120 seconds per role handshake. |
| Read-only sizing inventory | The 35 ordered entries in `.ai/tmp/theiss-b07/097-preflight/sizing-inventory-draft.json`, totaling 352,112,434 compressed bytes. Ordered contents SHA-256 `d8340def9050137b938578cf8de31f310580e81a12eb1e47465a3b7304984564`. Reconcile the inventory before measuring. |
| Sizing container envelope | 4 CPUs, 4 GiB memory, swap disabled, 2 GiB dedicated tmpfs scratch, read-only inputs and no network. 1,800-second cooperative deadline plus the runner's existing hard-kill grace. The scratch counts against the memory limit. |
| Temporary sizing probe limits | 35 members, 16 MiB compressed per member and 384 MiB total, 256 MiB expanded per member and 4 GiB total, 1 GiB cumulative intermediate output, 20 million cumulative aggregate rows, 1,800-second preparation limit. Use the existing values for other settings. Record a typed stop if any limit is reached. |

046 must consume the accepted 045 report. 047 must use both accepted reports and the verified wheel digest in its private manifest. The probe limits apply only to measurement. Task 098 uses the measured result to approve production limits.

### Offline wheel failure review

- Codex verified the attributed report SHA-256 `ece99ec1…`. The build passed, the install failed on bcrypt, and both the source guard and import probe were skipped. The wheel selector matched only `py3` or the exact interpreter tag. In the pinned Linux CPython 3.12 tools container, the standard tag matcher accepted the locked `cp38-abi3` and `cp39-abi3` examples and rejected the future ABI and older interpreter-specific examples. The available Linux bcrypt wheel matched the pinned lock digest. Candidate source and lock remain at the approved values.
- The shared evidence directory now contains a separate report with all stages passing (SHA-256 `7699792e…`). Its run notes describe a broader wheelhouse, a 30-minute bound and a manual change from `--tmpfs /tmp:rw` to `--tmpfs /tmp:rw,exec`. Codex reproduced the scratch execution refusal with the documented mount and its resolution with explicit `exec`. The shared report lacks the provenance and approved invocation needed to release 046. Both runs remain diagnostic evidence.
- [120](../../tasks/done/120-align-offline-wheel-verifier-with-installer_DONE.yaml) repaired wheel selection and the generated bootstrap in `2ebb19b6`. Codex independently reran the Linux verifier suite: 236 passed, one release-only case deselected. [045](../../tasks/done/045-verify-candidate-offline-wheel_DONE.yaml) passed all four stages with the generated offline command, the approved 900-second bound and an 88-wheel manifest. Codex verified the report digest `f5146a807eb899ad365028280e3e39b5bb3bbf90ccfb1df386b4f3f8148d3fef`, the wheelhouse manifest digest and all six reported resource digests against the pinned Git blobs.

### Role parity failure review

Codex verified the failed 046 report digest `82f27cb2…`. The emitted role script references `time` without importing it. The test helper supplies `time` independently, which explains why those tests missed the crash. [121](../../tasks/done/121-run-role-probe-with-its-own-imports_DONE.yaml) repairs the script and its test. The reported migration mismatch came from the missing synthetic database credential. The rerun checks connectivity and migration through the existing credential-file mechanism.

The approved image's four differing resource blobs have exactly 144, 84, 14 and 29 CRLF pairs respectively. Normalizing those bytes produces the Git and wheel digests for `charts.json`, `filters.json`, `layout.json` and `manifest.json`. Codex chose to rebuild from the pinned Git blobs and keep the comparator's exact digest rule. A passing 046 report remains required before 047.

Codex approved the replacement role image on 2026-11-15. The build context was extracted from `d28dc1a3` and verified against its Git blobs before building. All 158 checked source and lock files in the image matched Git, all six package resource digests matched 045, and the dashboard bundle asset matched the integrated browser evidence. This replaces role image `sha256:5bde66630e95eb60b55a0eea9019ee72a8c3560ed11a58c5252e9f7f82bd8c79` for 046 and 047. The 045 wheel remains `1f4d7e3c…` from the same source and lock.

The previous parity network has the long-lived development database attached. The rerun uses the dedicated project above. The original network, volume and database are left for their owner.

- Codex compared the current backend with the replay at `d6207951`. Production Python source and the lock are unchanged, and the Dockerfile change adds Git to the test stage. The production base built locally and 28 host rollback checks passed. A fresh synthetic replay on `76f07579` confirmed revisions 1→2→3 on one dashboard, both stale-generation HTTP 409 responses, and removal of the isolated project's resources and image tags. The prepared-batch fence remains covered by the 088 rehearsal. The 097 decision still needs the integrated verdict and exact artifact identities.
- [109](../../tasks/done/109-scope-rollback-variant-build_DONE.yaml) records the earlier clean-image rollback rehearsal. The 119 review replayed it on the approved production image. Installed candidate identity is verified separately by 045 and 046.
- The existing read-only inventory generator hashed the 35 ordered compressed members and reconciled exactly 352,112,434 bytes. Ordered content SHA-256 is `d8340def9050137b938578cf8de31f310580e81a12eb1e47465a3b7304984564`. The private draft is under `.ai/tmp/theiss-b07/097-preflight/`. The probe used a 16 MiB member ceiling, 384 MiB total ceiling and 45-second deadline for compressed hashing only. These values do not size the production worker or import settings.
- **098 remains blocked on 047.** All 125 sizing CLI and inventory tests passed on Linux. The Windows attempt had 24 sizing failures and one skip, including symlink privilege and Linux cgroup requirements. The available local preparation report is an unapproved synthetic demo. There is no complete approved 35-member worker sizing report tied to accepted 045 and 046 artifacts, so no limits or manifest were approved.

Codex accepted 121 after the Linux verifier suite passed. An independent 16-case handshake and staging run passed, and removing the script import in memory reproduced the NameError. The replacement image also migrated a fresh isolated PostgreSQL database to `000000000002`, and Codex verified teardown. This preflight does not replace 046 role connectivity and staging proof.

### Role parity cleanup review

Codex checked the 046 rerun report at SHA-256 `4c595db57d9fd59f7f99305be42aa6ae94c233c8e0cf9290bb3a2d85c6e2f6d6`. Both roles reported a successful handshake and matched candidate facts. The comparator refused on `container_cleanup_unproved` and `handshake_cleanup_failed`. Docker shows no remaining role probes. The dedicated synthetic database is still running and carries the approved project ownership label.

The Python absence helper and the generated shell settle branch matched lowercase stderr only. Codex independently reproduced the shell mismatch with the recorded capitalized message. [122](../../tasks/done/122-recognize-docker-container-absence_DONE.yaml) fixed both branches and added controls for timeout, daemon errors and foreign ownership.

### Installed candidate acceptance

Codex accepted 122, 046 and `G-INSTALLED`. The 046 report SHA-256 is `dc5f3762b6cb0f76c1c8be1e150ba79afab4fc837a33062033d53efbe6eca83b`. Codex checked both roles against the accepted 045 wheel and the six resource digests. Both reached migration `000000000002`, passed the staging handshake and reported the role containers absent. The handshake cleanup was proved. The independent Linux verifier, sizing CLI and Theiss preprocessing selection passed 353 tests, with one release-only case deselected. [046 record](../../tasks/done/046-verify-b07-api-worker-parity_DONE.yaml)

### Sizing input decision

047 reached production preparation and stopped with `VALIDATION_ERROR`. Report SHA-256 `2f8453e415c4ed00aa360e93591fdc2fc3673a22b970a8aa1239d50ac03ed73b`. All 35 members were staged and zero were prepared. Peak memory was 577 MiB, scratch reached 375 MiB, elapsed time was 73.38 seconds and cleanup completed. These are partial observations. Task 098 requires a complete preparation and merge report.

Codex checked the 35 input hashes and independently counted blanks. Only members 8–13 are affected. Their blank counts include eligible rows in all five affected columns. Explicit zero ratings remain valid. The existing parser converts declared comma decimals and refuses blank retained values.

The numeric blank policy is approved. Expected numeric types come from the package schema and apply regardless of header names or cell values. Both ordinary and sales ratings are covered, as are other fields declared numeric. Blank text, date, and eligibility inputs keep their existing validation rules. [Implementation plan](55-managed-import-blank-cells.md)

The six files match the original manifest hashes. No file replacement or exclusion is required. The existing installed reports remain accepted for their original candidate. Task 129 verifies and authorizes the revised candidate before 047 reruns on the same 35 files.

The current comma parser did not cause the sizing stop. The new typed parser reads the declared decimal separator from the schema. Existing bindings retain their current processor.
