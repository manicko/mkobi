---
phase: "06"
phase_name: "file-artifacts"
id_prefix: "ART"
mode: "problems-only"
report_status: "validated"
executor: "validator"
severity_taxonomy: ".kilo/commands/audit/phases/06-audit-file-artifacts.md#severity-taxonomy"
code_ref: "d7ff8516"
---

# Audit Findings — Validation Report

## Summary

Four audited findings. All four name a defect that reproduces from the executing paths of this tree.
None was rejected and none was re-graded. Three are confirmed as filed — `ART-203`, `ART-204`, and
`ART-201` with two additions its record omits — and one is merged into an existing filing: `ART-202`
is the same residue as phase 05's `DP-201`, which that phase's validated report already owns. The
highest audited band, HIGH, stands for both HIGH findings.

Two validation-level defects are recorded. `VAL-06-016`: one residue reaches the roadmap under three
identifiers and two bands, and the phase-06 report names no rival. `VAL-06-017`: the legacy-upload
residence fix is scheduled as though it restores the legacy surface, while a second, independently
filed blocker (`OPS-017`) keeps every upload above 1 MiB failing in the deployment the compose header
calls production. Neither changes a band or an identifier.

`ART-201` and `ART-202` carry recorded amendments. `ART-201`'s defect and band are sound; its
cross-phase and dependency record omits the sibling filing and the second blocker. `ART-202`'s merged
remediation must be re-expressed: `ProcessingLog` carries no `user_id` and the governing ruling
forbids a new column, so the proposed "look the file up by the log id" cannot resolve a path under the
per-user tree.

## Scope

**Examined:** all four audited findings — 14 anchor references (4 primary-plus-secondaries in
`ART-201`, 4 in `ART-202`, 3 in `ART-203`, 3 in `ART-204`), their four disambiguators, every
`Checked:`/`Repro:`/evidence fence, each band against the phase-06 rubric, each `Fix:` and `Verify:`
target, the report's front matter and section shape against `.codex/templates/audit-findings.md`, the
`ART-` namespace and its in-tree markers, the `VAL-06-` namespace, and the seams against every sibling
report under `.ai/audit/` (15 raw peers, 5 of which also carry a validated report).

**Files read on the executing paths:** `src/mkobi/utils/file_utils.py`,
`services/file_processing.py`, `api/routes/upload.py`, `services/file_cleanup.py`,
`utils/batch_staging.py`, `services/ingestion_batch_reconciliation.py`,
`services/ingestion_batch_service.py`, `workers/data_worker.py`, `services/data_service.py`,
`db/models/processing_logs.py`, `services/managed_dashboard_guard.py`, `services/processing_log_service.py`,
`core/temp_password_store.py`, `core/task_queue.py`, `config.py`, `app.py`,
`docker/Dockerfile`, `docker/docker-compose.yml`, `docker/docker-compose.override.yml`,
`docker/docker-compose.test.yml`, `docker/docker-compose.b07.override.yml`, `docker/.env.production`,
`tests/conftest.py`, `docs/03-processing/file-cleanup.md`, `docs/10-deployment/deployment.md`,
`docs/00-overview/data-flow.md`, `docs/SPEC.md`, `.kilo/commands/audit/phases/06-audit-file-artifacts.md`,
`.ai/plans/decisions/ADJUDICATED-2026-10-03-product-owner-rulings.md`.

**Tools:** `read`, `rg`, `glob`, `Test-Path`, `Get-Content`, `git log`, `git status --porcelain`,
`git ls-files`, `git rev-parse`.

**Not verified:** no Docker container was run in this validation and no service was started, so the
audited container probe (`mkobi/app:codex-c01-233-dec05`) was not re-executed; the residence claim is
proven statically from this tree and corroborated by two sibling probes that read this tree
(`TOPO-201` mounts `src/`, `OPS-017` uses the same image). No HTTP request, database row, Redis key or
full test run was executed. The historical half of `ART-201`'s namespace note ("no `06-file-artifacts`
directory existed before this run") is not reproducible from an untracked tree. The ruling record
`D-06-G` cited by `core/temp_password_store.py` and the reconciliation note `docs/SPEC.md` row 3.32
points at (`.ai/plans/_code-context/06-file-artifacts-reconciliation-note.md`) do not exist in this
checkout; the acceptance they describe is documented in the code docstring and asserted by a shipped
test, which is what the block-5 no-finding rests on.

## Distribution

| Severity | Audited | Confirmed | Merged | Rejected | Adjusted |
|---|---|---|---|---|---|
| CRITICAL | 0 | 0 | 0 | 0 | 0 |
| HIGH | 2 | 1 | 1 | 0 | 2 |
| MEDIUM | 2 | 2 | 0 | 0 | 0 |
| LOW | 0 | 0 | 0 | 0 | 0 |
| **Total** | **4** | **3** | **1** | **0** | **2** |

`Adjusted` is a subset of `Confirmed` plus `Merged`: the defect and its band stand, and a supporting
or remediation claim is corrected in place. No band was re-graded. `Merged` is not a rejection — the
defect stays actionable under its owning filing. Validation-level findings are counted in the
`VAL-06-` table and never in this table.

## Findings

| ID | Audited band | Disposition | Anchor resolved | Re-derived by |
|---|---|---|---|---|
| ART-201 | HIGH | confirmed (amended: missing sibling filing and second blocker recorded) | yes | static + sibling-report and image evidence |
| ART-202 | HIGH | merged → `DP-201` (defect confirmed; remediation corrected) | yes | static + state/identifier scan |
| ART-203 | MEDIUM | confirmed | yes | static + repo-wide enumerator scan |
| ART-204 | MEDIUM | confirmed | yes | static + document and API scan |

### ART-201 — [HIGH] — CONFIRMED (amended)

**Anchor:** `src/mkobi/utils/file_utils.py::get_user_temp_dir` — resolves (definition at 18; the
`platformdirs.user_cache_dir` call the disambiguator names is at 27, the `mkdir` at 29). Secondaries
resolve: `api/routes/upload.py::upload_file_endpoint` (165, with the helper call at 234),
`services/file_processing.py::process_upload_with_session` (145, helper call at 191),
`services/file_cleanup.py::cleanup_stale_temp_files` (47, inline `platformdirs` call at 116–118).
Disambiguator `"user_cache_dir"` occurs inside the primary body at 27.
**Checked:** ran (audited); re-derived statically here.

**Problem re-derived:** the residence is `platformdirs.user_cache_dir("mkobi", appauthor=False) /
"uploads" / <user_id>` with `mkdir(parents=True, exist_ok=True)` (`utils/file_utils.py` 27–29). Both
acceptance sites call it — the route before streaming a byte (`api/routes/upload.py` 234), the service
again before the final name is computed (`services/file_processing.py` 191) — so the failure precedes
the log row, the move and the enqueue. The image creates `app` with `adduser --system --group app`
(`docker/Dockerfile` 85/129), which on Debian gives the account the home `/nonexistent` and no home
directory; the compose file's migrate block records the same fact in its own comment
(`docker/docker-compose.yml` 105–106: "HOME is /nonexistent in the prod image, which makes the
platformdirs default uncreatable for the app user") and injects no `HOME`/`XDG_CACHE_HOME`. The `app`
service is `read_only: true`
(`docker/docker-compose.yml` 242) and mounts only `app_data:/app/data` (239); `rq-worker` mounts the
same volume (381). The route's blanket handler maps the `OSError` to `INTERNAL_ERROR` (320–325). The
sweep's per-user base is a second inline call (116–118), so the finding's claim that the reclaimer shares
the broken base holds. The test suite cannot see it: `tests/conftest.py::_configure_upload_staging_isolation`
patches the `platformdirs` module attribute for the whole session (102–127), and the test compose tier
sets `HOME: /tmp` (`docker/docker-compose.test.yml` 105 and 156).

**Asserted cause tested separately:** "the residence was moved to `platformdirs` (TOPO-109/111) without
a settings-controlled root" — reproduced. `docs/SPEC.md` row 3.46 records exactly that change ("Per-user
upload tree (TOPO-109+111) … `user_cache_dir("mkobi", appauthor=False) / "uploads" / <user_id>`"), and
`UploadSettings.temp_dir` is settings-owned, created at startup (`config.py` 996–1000, 2120–2123) and
pinned to `/app/data/tmp_uploads` for all three application services. The two decisions are unjoined.

**Amended — what the record omits:** (i) phase 01's `TOPO-201` files the same defect with the same
anchors and the same fix at HIGH; that phase's validated report confirms it and states "TOPO-201's
admission/keying/lifetime remain phase 06's", so `ART-201` is the owning filing and the audit should say
so; (ii) phase 10's `OPS-017` (HIGH) is a second, independent blocker on the same surface — the base
production `app` service has no `TMPDIR` and no `tmpfs`, so the multipart spool rolls over to an
unavailable temp file for any part above 1 MiB and the route never runs. The compose header defines
production as `docker compose --env-file docker/.env.production -f docker/docker-compose.yml --profile
production up -d` (no B07 overlay, which is the one that sets `TMPDIR`), so the dependency is not
theoretical. Applying `ART-201`'s fix alone leaves the surface dead for every upload above 1 MiB; see
`VAL-06-017`.

**Why this band:** HIGH retained. The rubric's MEDIUM band is a bounded-resource/operability gap and its
CRITICAL band requires exposure or destruction; neither holds, and a total loss of the only upload path
for non-package dashboards is a correctness failure with no self-healing path. One tension is recorded:
the HIGH clause's word "silent" is not met (the caller receives a 500), but the band's alternatives are
worse fits, so the band is not changed.
**Verify:** the audited `new test needed:
test_legacy_upload_residence_is_writable_and_shared_in_container_image` is the right shape; it must not
patch `platformdirs`.

### ART-202 — [HIGH] — MERGED into `DP-201` (defect confirmed, remediation corrected)

**Anchor:** `src/mkobi/services/file_processing.py::process_upload_with_session` — resolves (145; the
`QUEUED` write at 211–216, the commit at 227, the move at 235, the unlink-and-reraise at 261–264).
Secondaries resolve: `workers/data_worker.py::cleanup_stale_processing_logs` (481; predicate at 504),
`workers/data_worker.py::mark_orphaned_uploaded_logs_failed` (550; predicate at 591),
`services/data_service.py::get_processing_status` (519; progress map at 551). Disambiguator
`"reclaimed by the orphan sweep"` occurs inside the primary body at 226, in the comment the finding
calls false.

**Problem re-derived:** the accepting path commits `QUEUED` before the move and before the enqueue; on
enqueue failure it unlinks the moved file and re-raises (261–264), leaving a committed `QUEUED` row with
no file and no job. The two periodic row sweeps select `PROCESSING` (504) and `UPLOADED` (591) only;
`UPLOADED` has no production writer — `ProcessingLogService.update_to_uploaded` is called only by
`tests/test_processing_logs.py`. `ProcessingLog` carries no `job_id` and no `user_id`
(`db/models/processing_logs.py` 30–90), so no row can be reconciled against the broker or its artefact.
`get_processing_status` maps every non-`PROCESSING`, non-`COMPLETED` status to `progress=0` (551), so a
lost job is indistinguishable from a queued one. `docs/SPEC.md` row 3.45 records the window as residual
`R-04-4`, and the accepting-path comment still claims reclamation while
`docs/03-processing/file-cleanup.md` 95 still names the legacy `uploaded` status for a direction no sweep
selects.

**Disposition — merged, not rejected:** phase 05's `DP-201` (HIGH) and phase 01's `TOPO-203` (MEDIUM)
are the same residue: the same anchor set (`process_upload_with_session` plus both sweeps), the same
false comment, the same fix shape. Phase 05's
validated report already confirms `DP-201` at HIGH, names `ART-202` and `TOPO-203` as rivals, and rules
that phase 05 is the owning filing because its blocks 2, 3 and 10 own the reclamation set; phase 06's
own Scope Boundaries assign "side effects spanning a record and the file it names, written by different
processes" to 05. `ART-202` is therefore carried as one work item under `DP-201`, with these unique
contributions folded into it: the lost-job variant (job accepted, 201 returned, worker killed or broker
restarted), the evidence-based fix, the blocking test
`tests/test_processing_logs.py::test_marker_shares_the_horizon_and_sweeps_only_its_own_status` (exists
at 877 and plants a `QUEUED` row with no file), and the `file-cleanup.md` row correction. The set now
carries one residue under two bands (HIGH at 05/06, MEDIUM at 01) — recorded as `VAL-06-016`, not
re-graded here because phase 01's report is already validated.

**Correction to the merged remediation:** the audited Fix proposes to "look the file up by the log id".
That cannot resolve a path in the shipped tree: the artefact lives at
`<upload_root>/<users/<user_id>>/<log_id>.<ext>`, and `ProcessingLog` has no `user_id`; the TOPO-103
ruling recorded in `docs/SPEC.md` row 3.45 forbids a new column and a persisted job id. The executable
detector is the broker-registry limb alone — make the RQ job id deterministic from the log id
(`enqueue_job` forwards `**kwargs` to `queue.enqueue`, so `job_id=` is available without a signature
change) and settle a `QUEUED` row older than a grace whose job id is absent from the registry; the file
lookup is an optional confirmation that must glob the per-user base, not a directory read. The rest of
the audited Fix (expose the settled count beside the sweep counters; correct the comment and the doc
row) is executable as written.

**Why this band:** HIGH stands on the phase-06 rubric's first clause (a record naming an artefact that is
not there, with nothing detecting it in that direction) and its fourth (absence reported to the caller as
a pending state). The merge does not lower it; the band disagreement inside the set is an audit-output
defect, not a reason to re-grade.
**Verify:** `test_queued_row_without_job_and_without_artefact_is_failed`, plus the shipped contract test
above, which must keep asserting that age alone never settles a `QUEUED` row.

### ART-203 — [MEDIUM] — CONFIRMED

**Anchor:** `src/mkobi/utils/batch_staging.py::BatchStaging.namespace_lock` — resolves (93; the lock root
is built at 95, the path at 99, the open at 102, and the `finally` closes the descriptor without
unlinking at 122–131). Secondaries resolve: `BatchStaging.cleanup_pass` (133; the depth-0 predicate is
157 and the refusal is 169–170), `services/ingestion_batch_reconciliation.py::IngestionBatchReconciler.cleanup`
(132; the lock is taken at 173 and the pass is launched at 189–196). Disambiguator `"batch_locks"` occurs
inside the primary body at 95.

**Problem re-derived:** `namespace_lock` creates `<upload_root>/batch_locks/<batch_id>.lock` and never
unlinks it, by design. `cleanup_pass` walks only `BatchStaging.root` (the `batches/<batch_id>` tree) and at
depth 0 accepts only `originals` and `generations`, raising on anything else, so the sibling directory is
outside every path the walk can reach. `BatchStaging.remove` cannot address it either: `resolve` refuses
any reference that is not relative to `root`. A repo-wide search finds the token only in the producer and
two test modules — no reclaimer, no health signal, no document. The legacy age sweep globs `*.csv*`
non-recursively at the legacy flat root and inside per-user directories
(`services/file_cleanup.py` 105–124, 158), so a `.lock` under `batch_locks/` is invisible to it. No
operator path in `Makefile.ps1` or `src/mkobi/db/starter.py` clears the upload root. Three call sites
create the lock (the admission/publish service, the batch worker, the reconciler), so every managed batch
that reaches admission adds one permanent inode.

**Asserted cause tested separately:** "the shipped test asserts the residue instead of the cleanup
contract" — reproduced at `tests/dashboard_packages/test_batch_namespace_cleanup.py` 96 (and the setup at
60), which asserts the lock file still exists after a completed cleanup.

**Why this band:** MEDIUM retained. The rubric's clause "an area reclaimed by age but unbounded in count
or in bytes" covers it; nothing is corrupted and no record/artefact mismatch is created, so HIGH's
clauses do not apply. The finding correctly refuses to promote it.
**Verify:** `test_lock_file_is_reclaimed_after_batch_cleanup_completes`. The advisory on *where* the
reap runs is in the Warnings section: the reconciler's cleanup holds the same lock, so the unlink cannot
sit inside the `with staging.namespace_lock()` block.

### ART-204 — [MEDIUM] — CONFIRMED

**Anchor:** `api/routes/upload.py::upload_file_endpoint` — resolves (165; the per-file check is 187, the
in-stream cumulative check 247–261, the per-caller limiter 202–210). Secondaries resolve:
`services/ingestion_batch_service.py::IngestionBatchService.upload_member` (462; the per-member/per-batch
byte checks are 531–539, the partial is opened at 520), `services/file_cleanup.py::cleanup_stale_temp_files`
(47; selection on `st_mtime` only, 158–162). Disambiguator `"max_file_size"` occurs inside the primary
body at 187 (and in the in-stream check at 247).

**Problem re-derived:** every byte control is per artefact or per caller — 100 MiB per file, 100 requests
per hour per caller for the legacy path (187, 202–210), 100 MiB per member and 512 MiB compressed per
batch with a 128 MiB intermediate budget for the managed path (compose 209–214; service 531–539). No
control consults free space: a source search for `statvfs`, `disk_usage` or `free_space` across
`src/mkobi` returns nothing. The managed tree is staged under the same `upload.temp_dir` (service 505;
`BatchStaging` 21–23), the volume is shared by `app` and `rq-worker`, and `/health` checks the database
only (`app.py` 334–368), so exhaustion stops every write while orchestration stays green. The published
50 GB derivation counts processing-log handlers, "upload scratch", loader expansion and headroom
(`docs/10-deployment/deployment.md` 740–771) and never the managed-batch tree, which is the larger term.
The same section states that nothing enforces the ceiling and assigns the pre-accept check to this phase
as `FAB-5` (774–779).

**Asserted cause tested separately:** "the enforcement half was handed to this phase as `FAB-5`" —
supported, and confirmed by a Product Owner ruling rather than only a guide: `C11-7`
(`.ai/plans/decisions/ADJUDICATED-2026-10-03-product-owner-rulings.md` 435–436) says "phase 06 owns the
artefact area's **ceiling**; phase 10 owns the **budget**; phase 11 owns the **capacity measurement**".
Two documents assign the same concern elsewhere — `docs/03-processing/file-cleanup.md` 283–286 and
`docs/00-overview/data-flow.md` 119 both say the bound is phase 10's — a corpus contradiction recorded in
Warnings, not a defect in this finding.

**Why this band:** MEDIUM retained. The rubric's bounded-resource clause ("unbounded in count or in
bytes") is exactly the mechanism; no correctness failure or undetected loss exists today, so HIGH does
not apply, and the area is not unowned (it is bounded by age), so CRITICAL is excluded.
**Verify:** `test_upload_is_refused_when_free_space_cannot_hold_the_declared_size`. The fix's target and
ordering are executable; the error-code choice is an advisory below.

## Validation-Level Findings

| ID | Severity | Anchor | Title |
|---|---|---|---|
| VAL-06-016 | MEDIUM | `.ai/audit/06-file-artifacts/findings.md::"Cross-phase conflicts:"` | One residue is filed by three phases under two bands, and this report names no rival |
| VAL-06-017 | MEDIUM | `.ai/audit/06-file-artifacts/findings.md::"ART-201 lands before ART-202's detector"` | The legacy-upload residence fix is scheduled without the sibling filing or the second blocker on the same surface |

### VAL-06-016 — [MEDIUM] One residue is filed by three phases under two bands

**Anchor:** `.ai/audit/06-file-artifacts/findings.md::"Cross-phase conflicts:"` — resolves (355).
**Problem:** `ART-202` (this phase, HIGH), `DP-201` (phase 05, HIGH, confirmed by
`.ai/audit/99-validation/05-data-pipeline-validated-findings.md` at lines 94–127 and 448–456) and
`TOPO-203` (phase 01, MEDIUM, confirmed by that phase's validated report at line 152) are one root cause:
the same anchors (`services/file_processing.py::process_upload_with_session` and both sweeps — each
report's primary anchor differs, its set does not), the same false "reclaimed by the orphan sweep"
comment, and the same fix shape. The phase-06
report's cross-phase paragraph names only phase 10 and phase 11 — neither `DP-201` nor `TOPO-203` — and
its "Conflicting evidence: None" is correct only inside this phase. The set therefore carries one defect
up to three times under two bands, and phase 05's validated report already ruled `DP-201` the owning
filing and required `ART-202` be carried as a reference to it.
**Impact:** the roadmap can schedule the same reclaimer change three times; the band a reader implements
against is undetermined; and the phase-06 report's own boundary paragraph ("Side effects spanning a
record and the file it names, written by different processes, are 05's") is contradicted by its own
block 3/8 filings without a word of adjudication.
**Disposition of the audited finding:** `ART-202` is recorded as `merged` into `DP-201` in the findings
table above; the defect remains confirmed at HIGH, and `ART-202`'s unique material is preserved as part
of the consolidated item. No identifier is renumbered and no sibling report is edited.
**Fix:** in the next revision of the phase-06 report, name `DP-201` and `TOPO-203` in "Cross-phase
conflicts" and state that the residue is carried once under `DP-201`; at the dimension-level
consolidation, fold `ART-202`'s lost-job variant, blocking test and `file-cleanup.md` row correction into
`DP-201`'s Fix and record a band ruling for `TOPO-203` when phase 01 is next revised. Do not re-grade
from inside a per-phase validation.
**Verify:** not applicable (audit-output defect).

### VAL-06-017 — [MEDIUM] The residence fix is scheduled without the sibling filing or the second blocker

**Anchor:** `.ai/audit/06-file-artifacts/findings.md::"ART-201 lands before ART-202's detector"` —
resolves (352, the `Dependencies` bullet of `Fix Order`).
**Problem:** two things the reader must know before acting on `ART-201` are absent from the report.
First, phase 01's `TOPO-201` (HIGH, confirmed) files the same defect with the same anchors and the same
fix, and that phase's validated report assigns the residence half to phase 06 — so `ART-201` is the
owning filing but is not identified as one, and the roadmap can carry the move twice. Second, and
materially, phase 10's `OPS-017` (HIGH) is a second blocker on the same surface: the production `app`
service is `read_only: true` with no `tmpfs` and no `TMPDIR` (`docker/docker-compose.yml` 238–247; the
only `TMPDIR` is in `docker/docker-compose.b07.override.yml` 20), and the compose header defines
production without that overlay. A multipart part above 1 MiB therefore rolls the Starlette spool onto an
unavailable temp file before the endpoint runs, so after `ART-201`'s residence is fixed every upload above
1 MiB still fails, and the "legacy surface restored" reading of the Fix Order is false for the deployed
posture. `ART-201`'s own `Impact` already says the surface is unusable; nothing in the report says two
changes are required to make it usable.
**Impact:** an implementer commits the residence move, re-runs the legacy uploader, sees >1 MiB requests
fail, and cannot tell from this report that the residual is a separately filed finding owned by phase 10
rather than a failure of the fix. The 06 roadmap under-reports its own dependency set.
**Disposition of the audited finding:** `ART-201` remains confirmed at HIGH; the omission is recorded as
an amendment in its entry above, not as a change to the finding or its band.
**Fix:** add `TOPO-201` (ownership already assigned to 06) and `OPS-017` to the phase-06 dependency
paragraph, and state that `ART-201` + `OPS-017` land together for the legacy surface to be usable in the
documented production composition.
**Verify:** not applicable (audit-output defect).

## Cross-Finding Analysis

The four findings are two mechanisms, not four. **The writable area has no single owner** — `ART-201`
(the per-user tree resolves under an uncreatable, container-local home) and `ART-204` (no aggregate byte
bound; the managed tree uncounted in the published derivation) are the same absence of an owned,
settings-resolved root, seen first as a path defect and then as an admission defect. Fixing `ART-201`
with an explicit root is also where `ART-204`'s check is most cheaply expressed, but the check does not
have to wait for it: `UploadSettings.temp_dir` already exists, is created at startup and is on the shared
volume. **A state has no owner that ever looks at it** — `ART-202` (a committed `QUEUED` row no sweep
selects, no column can reconcile) and `ART-203` (a lock file no cleanup pass can reach) are one shape: a
persistent object whose only writer is also its only potential reclaimer, and no reader enumerates it.
The report's own merge-candidate line states exactly this and it survives re-derivation.

Two compounding pairs are real. `ART-201` + `ART-202`: the only reclaimer of an abandoned artefact is the
stale sweep, and it reads the same broken base; moving the base without moving the sweep (and the
session-wide test patch) leaves the detector's file-absence leg unverifiable. `ART-203` + `ART-204`:
both accumulate in the same `app_data` volume, and once a free-space refusal exists the lock leak becomes
a cause of refused uploads rather than only a leak — the reap is therefore a precondition for the
ceiling to be meaningful over a long-lived deployment.

No two audited findings depend on each other to be true, and none contradicts another. The report's
"Conflicting evidence: None" is correct inside the phase; its "Cross-phase conflicts" paragraph is not
complete (`VAL-06-016`, `VAL-06-017`).

## Roadmap

1. **Now — `ART-201` with `OPS-017`.** The residence move is the owning filing for both phase 01's
   `TOPO-201` and this phase; it is a three-site change (writer, sweep base, session-wide test patch) plus
   the compose `TMPDIR` change, and the legacy surface stays unusable until both land. No migration is
   needed: nothing exists at `/nonexistent`.
2. **Next — the consolidated `QUEUED` reclaimer (`ART-202` = `DP-201`).** It is observationally useful
   only after step 1 and it carries a shipped contract test that must be respected; the
   deterministic-job-id limb is the only executable absence proof without a schema change.
3. **Then — `ART-204`.** Independent of steps 1–2 in code: the check is expressed against
   `UploadSettings.temp_dir`, which already exists. What it needs first is the budget derivation corrected
   to count the managed-batch term (phase 10's figure, not this phase's).
4. **`ART-203`** is independent and can land in any slot; it becomes more valuable after step 3.

## Rollout Safety

- **`ART-201`:** the writer, the sweep's per-user base and the session-wide `platformdirs` patch in
  `tests/conftest.py` must change together, and the new root must sit under the mounted volume and not
  inside the legacy flat directory the sweep also walks. The shipped tests that patch the helper
  (`test_streaming_size_limit`, `test_e2e_upload`, `test_data_service`, `test_upload_api`,
  `test_filter_values_consistency`, `test_filter_persistence`, `test_file_cleanup`) must stay green and
  none of them proves the residence. Same release: `OPS-017`'s `TMPDIR`, or the surface remains dead
  above 1 MiB.
- **`ART-202` (merged):** the detector must be absence-based, not age-based — a jobless row exists
  transiently between commit and submission, so the grace must exceed that window, or
  `test_marker_shares_the_horizon_and_sweeps_only_its_own_status` breaks (it plants a `QUEUED` row with no
  file and asserts it survives). A deterministic job id changes the RQ registry key: it must be unique per
  submission and safe across retries, and no new column may be added (TOPO-103 ruling). The file-lookup
  leg must not assume a per-user path is derivable from the row.
- **`ART-203`:** only a terminal batch whose `cleanup_status` is `COMPLETED` and which has been settled for
  longer than the cleanup lease may be reaped; a lock that is held or whose batch can still be claimed must
  never be unlinked, because unlinking a held lock splits the mutex across two inodes. The reap cannot run
  inside the `with staging.namespace_lock()` block the same reconciler pass holds. The shipped assertion at
  `tests/dashboard_packages/test_batch_namespace_cleanup.py` 96 pins the residue and must be replaced, not
  deleted silently.
- **`ART-204`:** the refusal must stay RFC 9457 and must not change the advertised capability; the headroom
  must exceed the largest single artefact or the check refuses everything; both write surfaces must consult
  it before the first byte. `tests/dashboard_packages/test_batch_api.py` and
  `docs/11-guides/docker-capacity.md` pin the advertised per-batch values and must stay consistent.

## Warnings

1. **The documentation corpus contradicts the ceiling's ownership.** `docs/03-processing/file-cleanup.md`
   283–286 and `docs/00-overview/data-flow.md` 119 say the bound on the artefact area is phase 10's under
   `C06-04`; `docs/10-deployment/deployment.md` 774–779 and the Product Owner ruling `C11-7` say the
   **ceiling** is phase 06's while only the **budget** is 10's. `ART-204` is correctly filed in 06, but a
   reader who follows the two processing documents will defer it. This is a system-documentation defect
   (owned by phase 10 / the doc owner), not a defect in the audit.
2. **The container probe's image is not tied to `code_ref`.** `ART-201`'s fence runs
   `mkobi/app:codex-c01-233-dec05`, a local tag whose `/app/data` listing is dated Nov 13 while
   `code_ref` is `d7ff8516` (Dec 5). The claim is proven statically from this tree and corroborated by
   `TOPO-201`'s probe, which mounts this tree's `src/`; the audited fence is corroboration, not proof.
3. **Three of four findings are `Checked: static`.** The phase file's Report Output says "every finding
   needs runtime evidence", while the resolving template explicitly admits `Checked: static` with a
   permitted `Repro`; the family has accepted static findings (phase 05's `DP-201`). The phase file's
   wording is stricter than the template it points at — a tooling inconsistency, not a finding defect.
4. **`ART-202`'s blocked-test list is incomplete in the other direction.** It names the no-age-sweep
   contract test; it does not name the admission tests that assert `QUEUED` on success
   (`tests/test_upload_api.py`, `tests/test_e2e_upload.py`), which any change to the commit/move/enqueue
   order also touches. Phase 05's validated report records the same gap for `DP-201`.
5. **The ruling record `D-06-G` and the reconciliation note do not exist in this checkout.**
   `core/temp_password_store.py` cites it and `docs/SPEC.md` row 3.32 points at
   `.ai/plans/_code-context/06-file-artifacts-reconciliation-note.md`, which is absent. The block-5
   no-finding still holds (the TTL is applied to every `SET` and the acceptance is asserted by a shipped
   test), but the audit's word "ruling-backed" is not reproducible here.
6. **Template pointer.** The phase file names `.ai/audit/templates/audit-findings.md`, which does not
   exist; `.codex/templates/audit-findings.md` resolves. Recorded already as `VAL-04-005` and not
   re-minted. The report also omits the `Cross-Finding Analysis`, `Roadmap` and `Rollout Safety` headings
   (substance survives inside `Fix Order`), already recorded family-wide as `VAL-05-007` and not
   re-minted for this report.
7. **The phase file's own admission wording is ambiguous.** Block 2 says "the admission controls
   themselves are 05's" while `C11-7` and the deployment guide assign the ceiling to 06. `ART-204`
   resolves the ambiguity toward the ruling; a later phase-file revision should say which limb is whose.

## Required Fixes

1. **Consolidate, do not renumber.** At the next revision, phase 06's "Cross-phase conflicts" must name
   `DP-201` and `TOPO-203` (residue carried once under `DP-201`) and `TOPO-201` and `OPS-017` (residence
   carried once under `ART-201`). `VAL-06-016`, `VAL-06-017`.
2. **Re-express the merged `QUEUED` remediation.** The detector must be the broker-registry lookup keyed
   on a deterministic job id; the per-user file cannot be located from the log row, and no column may be
   added. `ART-202` (merged), `VAL-06-016`.
3. **Schedule `OPS-017` with `ART-201`.** Without it the documented production composition still refuses
   every upload above 1 MiB after the residence move. `VAL-06-017`.
4. **Correct the ceiling-ownership contradiction** in `docs/03-processing/file-cleanup.md` 283–286 and
   `docs/00-overview/data-flow.md` 119, or record it as a doc task in phase 10's report. Do not edit it
   from inside this validation.

## Advisory Recommendations

- **`ART-204` need not wait for `ART-201`.** The check's target root (`UploadSettings.temp_dir`) already
  exists and is created at startup; scheduling it last delays a two-file change for no technical reason.
- **Name the refusal's code and status.** No `ErrorCode` member fits an "insufficient space" refusal
  today; adding one is a cross-tier change (`frontend/src/shared/types/enums.ts` mirrors the backend and
  a parity test enforces it), so the Fix should say which code and HTTP status it introduces and that the
  parity test is expected to change.
- **Name the counters the two new loops publish.** `ART-202`'s settled count and `ART-203`'s reaped-lock
  count belong beside `last_swept_count`/`last_failed_count` on `/health/detailed`; naming them in the Fix
  keeps the "no owner that looks at it" mechanism from recurring in the remediation.
- **Narrow the session-wide `platformdirs` patch once the tree is settings-owned.** Today
  `tests/conftest.py` redirects the module attribute for the whole session, which is why the production
  residence is exercised by no test; after `ART-201` the patch should cover only the legacy sweep base, so
  a future regression fails a test instead of being hidden (test-design owner: phase 09).
- **Record the `ART-203` reap as its own step in the reconciler tick.** Reusing the cleanup pass that holds
  the namespace lock is correct in intent but the unlink must happen after the lock context exits, or under
  a separate owner; the report's Fix should say so.

## Appendices

### Appendix A — Coverage ledger

| Validation block | Items examined | What was re-derived |
|---|---|---|
| 1. Claim re-derived from the executing path | 4 findings, 14 anchors, 4 disambiguators, 10 evidence fences | 14/14 anchors resolve to the symbol named; 4/4 disambiguators occur inside the primary body; every quoted code line in the 10 fences matches the tree; the one `Checked: ran` claim (`ART-201`) was re-derived statically instead of re-run (reason in Scope) |
| 2. Vacuous-control angle | 5 controls | per-user tree creation (exists, fails before any row); stale-file sweep (exists, reads the broken base — `ART-201`); stale-`PROCESSING` and orphan-`UPLOADED` sweeps (exist, select 0 `QUEUED` rows — `ART-202`); batch cleanup walk (exists, reaches 0 lock files — `ART-203`); free-space admission (absent — `ART-204`) |
| 3. Grade against the phase rubric | 4 bands | 4/4 match the phase-06 rubric; 0 re-graded; 1 tension recorded (`ART-201`, the word "silent") |
| 4. Which side moves | 4 findings | 4/4 are code defects; `ART-202` carries a secondary doc drift (the `file-cleanup.md` row) that is folded into its fix, not re-typed |
| 5. Recommendation executable | 4 recommendations | 4/4 name an existing target; `ART-202`'s file-lookup leg corrected (no `user_id` column, no new column permitted); `ART-203`'s reap location corrected (holds the lock it would unlink) |
| 6. Cross-phase conflict, ownership, merge, seam | 15 sibling reports (5 with a validated report: 01–05) | 1 duplicate cluster (`ART-202` ↔ `DP-201` ↔ `TOPO-203`, `VAL-06-016`); 1 duplicate plus missing dependency (`ART-201` ↔ `TOPO-201`, ↔ `OPS-017`, `VAL-06-017`); 1 adjacent surface (`OPS-017`); 0 contradictions; 0 seam violations after the `ART-202` merge is recorded |
| 7. Finding-ID namespace | `ART-` prefix; `VAL-06-` prefix | declared `ART-`; 4 minted (`ART-201`–`204`); in-tree markers found for `ART-001/002/004/007/101/102/104/105` and the `ART-001 … ART-009` range; no `ART-2xx` outside `.ai/`; `VAL-06-` already holds 001, 004–010, 012, 015, so this run mints from **016** |
| 8. Shared template as a controlled artefact | 7 front-matter fields, 11 per-finding fields, zone rule, empty state, sections | all 7 and all 11 present for 4/4; zone rule not adjudicable (the resolving template defines no zone); empty state N/A; 3 section headings absent (family-wide, `VAL-05-007`); template pointer absent (`VAL-04-005`) |
| 9. Input rests on its declared blocks | 4 findings | 4/4 map to declared blocks (`ART-201`/`ART-204` → block 2; `ART-202` → block 3; `ART-203` → blocks 3 and 7); 0 findings from an angle the blocks do not name; `ART-204`'s ownership additionally rests on an external hand-over (`FAB-5`/`C11-7`) |
| 10. Validated report as artefact | this file | one disposition per audited finding; identifiers preserved; tally checked against verdicts; `VAL-` in its own table |
| 11. Shared angles | 2 angles | phase 06 binds neither by name; its Scope explicitly cedes the cross-resource side-effect angle to 05, which binds it; no drift between the two bindings |

**Unsettled (never recorded as confirmed):**

1. **`ART-201`'s container probe** — not re-executed here (no Docker run performed). Reason: the static
   path in this tree is decisive on its own, and two sibling probes that read this tree reproduce the same
   failure. The image tag's provenance relative to `code_ref` is unproven.
2. **`ART-201`'s history claim** ("no `06-file-artifacts` directory existed before this run") — not
   reproducible from an untracked `.ai/audit/`; the load-bearing half (no identifier collision) reproduces.
3. **The `D-06-G` ruling** — cited by code and a test, absent from `docs/` and `.ai/`; the acceptance it
   describes is documented in the code docstring and asserted by `tests/core/test_temp_password_store.py`.
4. **The audited report's "documented" claims** about the lock directory and the per-user tree were checked
   against `docs/`; no other documentation corpus (issue tracker, wiki) was available to inspect.

### Appendix B — Template contract

The resolving template is `.codex/templates/audit-findings.md`. The phase's declared
`.ai/audit/templates/audit-findings.md` does not exist (`Test-Path` false) — the same template-pointer
defect recorded as `VAL-04-005` for phase 04 and `VAL-05-007`'s companion note for phase 05, not repaired
from inside a per-phase run.

**Front matter:** the audited report carries all seven mandated fields (`phase` `"06"`, `phase_name`
`"file-artifacts"`, `id_prefix` `"ART"`, `mode` `"problems-only"`, `report_status` `"draft"`,
`severity_taxonomy` pointing at the phase file's `#severity-taxonomy`, which resolves, `code_ref`
`"d7ff8516"`, which is HEAD). This validation report adds `executor: "validator"` and sets
`report_status: "validated"`, as the phase-99 contract requires. The audited values agree with the phase
file's `name: 06-file-artifacts` and its `Finding-ID prefix: ART-`.

**Per finding:** all eleven mandated fields (`Anchor`, `Disambiguator`, `Checked`, `Why this band`,
`Problem`, `Repro`, `Impact`, `Root cause`, `Fix`, `Verify`, `Related`) are present for 4/4; a `Blocking
tests` field is added by all four (an addition the template's comment anticipates). Every `Checked: ran`
claim has a pasted fence; the three `Checked: static` findings carry a `Repro` and no runtime fence,
consistently. No `:<digits>` locator appears in any `Anchor`, `Disambiguator` or index-row field; line
numbers occur only inside fences and in prose references to a resolved symbol.

**Zone rule:** the resolving template defines no `zone` field, so the phase-99 rule that a zone be the
block title quoted verbatim cannot be adjudicated against it — the same conclusion phases 04 and 05
reached. The report's `By audit block` table uses short labels, not verbatim titles, which the template
does not forbid.

**Empty state:** not applicable (four findings); the reserved string is absent and no padding paragraph
stands in its place.

**Sections:** four of the seven section types the phase's Report Output names are present as headings
(summary, findings, distribution, appendices); three are absent as headings (cross-finding analysis,
roadmap, rollout safety) and survive only as bullets inside `Fix Order`. Already recorded as a
family-wide shape drift in `VAL-05-007`; not re-minted here.

**Seam:** two anchor groups fall inside the area one sentence of the phase's own Scope Boundary cedes to
phase 05 — `ART-202` (record-plus-file side effect) and, indirectly, `ART-201`'s sweep anchor. Both are
declared in the report's `Examined:` list and both are the subjects of declared blocks 3 and 8, so the seam
question is resolved as an ownership merge (`VAL-06-016`), not as an out-of-scope filing. Every other
anchor and cited path — including the `frontend/src/features/upload/api/uploadApi.ts` mentioned as context
in `ART-201`'s Impact — falls inside the declared surfaces.

### Appendix C — Identifier namespace

**`ART-` (audited):** declared in the phase file's Report Output. This run minted `ART-201` … `ART-204`.
Re-derived against the working tree, the report's provenance claim reproduces: `ART-001`
(`tests/test_data_csv_loader.py`), `ART-002` (`tests/test_openapi.py`), `ART-004` and the `ART-001 … ART-009`
range (`docs/SPEC.md` row 3.32), `ART-007` (`src/mkobi/app.py`, `tests/test_static_bundle.py`), `ART-101`
(`tests/test_mime_validation.py`), `ART-102` and `ART-105` (`tests/test_upload_api.py`), `ART-104`
(`tests/test_file_cleanup.py`). No `ART-2xx` identifier exists anywhere outside `.ai/` (`rg` returns
nothing), so the 2xx mint collides with nothing and renumbers nothing. `.ai/audit` is untracked
(`git ls-files .ai/audit` returns no lines), which is why the earlier report was not available for a
collision check.

**`VAL-06-` (validation):** ten identifiers are already in the tree — `001`, `004`, `005`, `006`, `007`,
`008`, `009`, `010` (`docs/SPEC.md` row 3.32 and the 06 remediation markers), plus `012`
(`tests/test_mime_validation.py`) and `015` (`tests/test_upload_api.py`). Minting at `VAL-06-001` would
collide with a recorded range, and `011`–`014` sit inside an unresolved gap between cited identifiers, so
the only unambiguous start is above the highest citation: this run mints `VAL-06-016` and `VAL-06-017`
and reports the collision rather than restarting the namespace.

### Appendix D — Sibling reports compared

Raw reports read or scanned: `01-process-architecture` (`TOPO-201`, `TOPO-203`), `02-configuration-secrets`,
`03-db-concurrency`, `04-authentication`, `05-data-pipeline` (`DP-201`), `07-external-boundary` (its
`app_data` table already defers aggregate capacity to phase 06/10), `08-code-quality`, `09-test-coverage`,
`10-production-ops` (`OPS-017` and the capacity/volume findings), `11-performance`, `12-authorization`,
`13-client-tier` (the managed upload surface), `14-schema-migrations`, `15-security-baseline` (the upload
rate-bound table), `16-chart-presentation-contract`. Validated reports compared: `01`–`05`, used as
recorded rulings, not as sources of truth — each ownership claim above was re-derived from the phase files
and the tree before it was adopted.
