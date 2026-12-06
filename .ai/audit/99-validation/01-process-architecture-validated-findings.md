---
phase: "01"
phase_name: "process-architecture"
id_prefix: "TOPO"
mode: "problems-only"
report_status: "validated"
executor: "validator"
severity_taxonomy: ".kilo/commands/audit/phases/01-audit-process-architecture.md#severity-taxonomy"
code_ref: "d7ff8516"
---

# Audit Findings — Validation Report

## Summary

All eight findings of the process-topology audit were re-derived against commit
`d7ff8516` and confirmed; none was rejected, merged or re-graded. The two HIGH
findings hold: the legacy upload surface cannot create its working directory in
the shipped images, and a failed startup does not stop the four-worker
deployment. Two findings carry adjustments: TOPO-202's remediation does not
address the container restart policy, and TOPO-206's stated mechanism is not
what the installed Starlette version does, although the observed status swap is
real. Validation-level defects concern the incomplete restart-policy
remediation, one anchor that fails the template's own gate, a scope declaration
narrower than the documents it cites, template and tooling paths that do not
resolve, a change-set grouping labelled as a merge, and an import-placement
hazard in the upload-path fix.

## Scope

**Examined:** the eight audited findings `TOPO-201`–`TOPO-208`, their anchors,
evidence fences, severity bands, recommendations, the `TOPO-` namespace and the
shared findings template; `src/mkobi/utils/file_utils.py`,
`src/mkobi/api/routes/upload.py`, `src/mkobi/services/file_processing.py`,
`src/mkobi/services/file_cleanup.py`,
`src/mkobi/services/managed_dashboard_guard.py`,
`src/mkobi/services/data_service.py`, `src/mkobi/app.py`,
`src/mkobi/utils/exceptions.py`, `src/mkobi/workers/data_worker.py`,
`src/mkobi/core/reconciler_lease.py`, `src/mkobi/core/task_queue.py`,
`src/mkobi/db/test_database_lock.py`, `src/mkobi/db/starter.py`,
`src/mkobi/db/models/processing_logs.py`, `src/mkobi/config.py`,
`docker/Dockerfile`, the four Compose files,
`docker/nginx/nginx.conf.template`, the referenced documentation, and the
installed `uvicorn 0.49.0` / `starlette 1.3.1` sources under `.venv`.

**Tools:** `git ls-files`, `git grep`, `Select-String`, `Get-Content`, and
static reading of the executing paths and the pinned dependency sources.

**Not verified:** the audited report's container-image runs (`docker run` on
`mkobi/app:local` and `mkobi/app:codex-c01-233-dec05`) were not re-executed;
there is no production or staging Compose boot, no authenticated upload, no
broker-loss reproduction, and no multi-replica `/health/detailed` poll in this
environment. The backend suite, `ruff`, `mypy` and the frontend gates were not
run (other phases). Every unsettled item is listed in Appendix D.

## Distribution

| Severity | Audited | Confirmed | Rejected | Adjusted |
|---|---|---|---|---|
| CRITICAL | 0 | 0 | 0 | 0 |
| HIGH | 2 | 2 | 0 | 1 |
| MEDIUM | 3 | 3 | 0 | 0 |
| LOW | 3 | 3 | 0 | 1 |
| **Total** | **8** | **8** | **0** | **2** |

`Adjusted` is a subset of `Confirmed`: TOPO-202 keeps its band but its
remediation is incomplete; TOPO-206 keeps its band but its asserted cause is
wrong. No severity band was re-graded.

## Findings

| ID | Audited band | Disposition | Anchor resolved | Re-derived by |
|---|---|---|---|---|
| TOPO-201 | HIGH | confirmed | yes | static + Dockerfile/Compose |
| TOPO-202 | HIGH | confirmed (adjusted remediation) | yes | static + uvicorn source |
| TOPO-203 | MEDIUM | confirmed | yes | static |
| TOPO-204 | MEDIUM | confirmed | yes | static |
| TOPO-205 | MEDIUM | confirmed | yes | static + docs |
| TOPO-206 | LOW | confirmed (adjusted cause) | yes | static + starlette source |
| TOPO-207 | LOW | confirmed | yes | static + docs |
| TOPO-208 | LOW | confirmed | yes | static + docs |

### TOPO-201 — [HIGH] — CONFIRMED

**Anchor:** `src/mkobi/utils/file_utils.py::get_user_temp_dir` — resolves
(definition line 18). Secondary anchors `api/routes/upload.py::upload_file_endpoint`,
`services/file_processing.py::process_upload_with_session` and
`docker/docker-compose.yml::"UPLOAD__TEMP_DIR: /app/data/tmp_uploads"` also
resolve. **Disposition:** confirmed. **Band:** HIGH retained.
**Re-derivation:** `get_user_temp_dir` builds
`platformdirs.user_cache_dir("mkobi", appauthor=False) / "uploads" / <user_id>`
and calls `mkdir(parents=True, exist_ok=True)`; it never reads
`config.upload.temp_dir`. `cleanup_stale_temp_files` reads the configured root
only for the legacy flat sweep (`file_cleanup.py` line 105) and builds the
per-user base from `user_cache_dir` again (line 117); the managed-batch staging
paths read `config.upload.temp_dir` (`ingestion_batch_*`). The Dockerfile runs
`adduser --system --group app` in both `base` and `prod-base`, the Compose file
itself records that `HOME is /nonexistent in the prod image`, `app` is
`read_only: true` with only `app_data:/app/data` mounted, and `rq-worker` mounts
the same `app_data` — so even a writable home would be container-local. The
route calls the helper at `upload.py` line 234 inside the outer `try`; the
generic arm at lines 320–325 maps the `OSError` to a 500 `INTERNAL_ERROR`.
`managed_dashboard_guard.legacy_upload` refuses package-bound dashboards, so a
legacy dashboard has no alternative admission path. `docs/11-guides/docker.md`
("Application Data Directories") states the per-user row is managed through the
`app_data` volume and that "the worker reads from here"; the path is outside
`/app/data`.
**Why this band:** the rubric's HIGH covers service unavailability; the surface
fails before any row or byte exists, so it is not CRITICAL, and it fails for the
whole legacy surface rather than one degraded mode.
**Recommendation:** executable, with one import-placement constraint:
`config.py` imports `mkobi.models`, whose `auth`/`user` modules import
`mkobi.utils.validators`, which executes `mkobi/utils/__init__.py` and therefore
`file_utils`; a module-level `from mkobi.config import get_config` in
`file_utils` would close that chain onto a partially initialised `config` and
fail at import. Resolve the root with a function-local import (the codebase's
pattern for late-bound dependencies) or pass it from the caller; sweeping the
same base afterwards is unchanged. This does not weaken the finding; it is
`VAL-006`. Note for phase 09: every upload test patches `get_user_temp_dir` in
both importing modules (`test_upload_api.py`, `test_e2e_upload.py`,
`test_data_service.py`, `test_streaming_size_limit.py`,
`test_filter_persistence.py`, `test_filter_values_consistency.py`), so the
proposed new test is the only one that would exercise the real resolution.

### TOPO-202 — [HIGH] — CONFIRMED (remediation adjusted)

**Anchor:** `src/mkobi/app.py::_terminate_process` — resolves (line 68; the
disambiguator appears in its docstring). Secondary anchors `app.py::lifespan`
and `docker/Dockerfile::"--workers"` resolve. **Disposition:** confirmed.
**Band:** HIGH retained.
**Re-derivation:** `lifespan` records `startup_failed`, runs the fail-isolated
teardown, then calls `_terminate_process()` → `os._exit(1)` (lines 242–244).
The Dockerfile's production `CMD` is
`uvicorn src.mkobi.main:app ... --workers 4` (line 254) and the Compose `app`
service overrides no command. The installed `uvicorn 0.49.0`
`supervisors/multiprocess.py::Multiprocess.run` polls every 0.5 s and
`keep_subprocess_alive` kills and joins a dead child and starts a replacement;
the parent is never told the child failed at startup. `os._exit(1)` therefore
ends one worker, the parent keeps the listening socket, and the container stays
`running` with a failing healthcheck. The asserted cause is correct.
**Why this band:** the rubric's HIGH names a declared readiness/liveness
contract that does not hold; no worker reaches serving state, so no request is
answered from missing state and it is not CRITICAL.
**Adjustment (remediation):** neither named option produces a terminal failed
deployment while the `app` service keeps `restart: unless-stopped`
(`docker-compose.yml` line 240): a single-process container that exits 1 is
restarted by Docker, and a supervisor that exits its parent is restarted too.
The fix must also name the restart policy (or an orchestrator terminal state);
see `VAL-001`. The two-alternative wording is otherwise executable after an
owner selects one process model.

### TOPO-203 — [MEDIUM] — CONFIRMED

**Anchor:** `src/mkobi/services/file_processing.py::process_upload_with_session`
— resolves; the disambiguator appears at lines 225–226. Secondary anchors
`workers/data_worker.py::mark_orphaned_uploaded_logs_failed` and
`::cleanup_stale_processing_logs` resolve. **Disposition:** confirmed.
**Band:** MEDIUM retained.
**Re-derivation:** the admission path writes `QUEUED` (lines 210–216), commits
(line 227), then moves and enqueues. `queue_job_id` is only logged (lines
266–273); `ProcessingLog` has no job-id column
(`db/models/processing_logs.py` lines 28–90) and `enqueue_job` calls
`queue.enqueue` without a caller-supplied id (`core/task_queue.py` lines
254–279), so the id cannot be derived from `task_id`. The periodic sweeps
select `PROCESSING` (`data_worker.py` lines 504/521) and `UPLOADED` (lines
591/609) only; no path selects `QUEUED`. `cleanup_old_logs` deletes only
`COMPLETED`/`FAILED` rows (`db/starter.py` lines 788–791). The in-code comments
at lines 225–226 and 230–232 claim the orphan sweep reclaims these windows,
while `docs/SPEC.md` row 3.45 documents the opposite residual (`R-04-4`) and
rules out age-only reclamation; the finding's membership-verification framing is
consistent with that ruling and adds the broker-loss case the residual does not
cover.
**Why this band:** MEDIUM covers a defect an operator cannot distinguish from a
backlog. Reviewed for HIGH ("work silently abandoned at termination with nothing
reconciling it on the next start"): the ordinary graceful shutdown waits for the
in-flight request, and the trigger is a post-commit window or a broker loss, not
termination. Not LOW: no reclaimer exists for the only live pre-pickup status.
**Recommendation:** executable, with a schema/release dependency (persisted or
deterministic job identity) and the stated constraint that membership is
verified, never age alone.

### TOPO-204 — [MEDIUM] — CONFIRMED

**Anchor:** `src/mkobi/workers/data_worker.py::start_stale_processing_cleanup_task`
— resolves; the disambiguator appears at line 1766.
**Disposition:** confirmed. **Band:** MEDIUM retained.
**Re-derivation:** one `try` (line 1688) wraps the lease work and four
operations in order — `cleanup_stale_processing_logs` (line 1741),
`mark_orphaned_uploaded_logs_failed` (1750), `cleanup_stale_temp_files` (1761),
`IngestionBatchReconciler.tick()` (1762) — and `status.record_success(...)` runs
only after all four (1764). The single `except Exception` logs and falls through
to the sleep (1765–1772), so an earlier exception skips every later operation.
`ReconcilerStatus.last_success_at` starts `None` and is advanced only by
`record_success` (`core/reconciler_lease.py` lines 75–106); `/health/detailed`
reads those fields. The asserted cause and the observed effect hold.
**Why this band:** MEDIUM covers degraded operability and a signal an operator
cannot distinguish from normal behaviour. Reviewed for HIGH ("a declared
liveness contract that does not hold"): the health document states the component
is observability-only and never moves the overall status, and every sweep is
retried on the next tick, so the effect is delayed reclamation and a misleading
field, not service unavailability or lost work.
**Recommendation:** executable — split the `try`, add per-operation outcome and
a separate tick marker. The shipped tests that assert all four operations and
the `record_success` totals on a successful tick must stay green or be updated.

### TOPO-205 — [MEDIUM] — CONFIRMED

**Anchor:** `src/mkobi/app.py::lifespan` — resolves (line 88). Secondary anchors
`app.py::detailed_health_check` (resolves; nested in `create_app`) and
`docs/05-health/health-api.md::"alert on a frozen"` (resolves, line 205)
resolve. **Disposition:** confirmed. **Band:** MEDIUM retained.
**Re-derivation:** `lifespan` constructs one `ReconcilerStatus` per process
(lines 110–111) and passes it to the loop; only the replica that holds the lease
sweeps and calls `record_success`, and a replica that reaches Redis and finds a
peer holding the lease sets `NOT_HOLDER` and does not record. `detailed_health_check`
reads `request.app.state.reconciler_status` (lines 450–471) of whichever worker
served the request and publishes no replica or holder identity. The health
document states the same per-worker distribution (line 205) and then instructs
operators to "alert on a frozen `last_success_at`"; on every non-holder that
value is permanently `null` and `status` is permanently `starting`. The
contradiction and the missing attribution are real.
**Why this band:** MEDIUM covers an unreliable published judgement; the loop
itself is correct and one holder exists, so it is not HIGH.
**Recommendation:** substantiated but owner-gated — publishing a holder
heartbeat, or adding a holder aggregate and replica label, changes the
`/health/detailed` body, which the report correctly assigns to phase 10. The
anchor metadata defect is `VAL-002`.

### TOPO-206 — [LOW] — CONFIRMED (asserted cause adjusted)

**Anchor:** `src/mkobi/app.py::_setup_static_files.SPAStaticFiles.get_response`
— resolves (override at line 572; disambiguator at line 589). Secondary anchors
`docs/10-deployment/deployment.md::"unknown paths → RFC 9457 404 NotFoundException"`
(resolves, line 101) and `docs/99-reference/agent-verification-playbook.md::"MG-2"`
(resolves; MG-2 declares that `POST` to the admin role/active paths answers 405)
resolve. **Disposition:** confirmed. **Band:** LOW retained.
**Re-derivation:** in the installed `starlette 1.3.1`,
`StaticFiles.__call__` delegates to `get_response`, and the non-GET/HEAD `405`
check is *inside* `StaticFiles.get_response` (lines 109–114). The override
computes `first_segment` and raises `NotFoundException` for `api` before calling
`super().get_response`, so a wrong-method API request is answered 404 by the
guard, not by a preceding 405; a non-GET non-API request reaches the method
check and is answered 405. `starlette_exception_handler` maps only 400/401/403/
404/422, defaulting to `INTERNAL_ERROR` (`utils/exceptions.py` lines 400–407),
so the 405 body carries `code: INTERNAL_ERROR`. The observed matrix therefore
holds, but the report's stated mechanism ("StaticFiles rejects ... before
`SPAStaticFiles.get_response` can apply its api guard") is the reverse of what
this version does; the guard runs first.
**Why this band:** the effect is confined to requests that are already rejected;
no state, access or data consequence. The rubric's LOW wording is
documentation-only while this is a runtime error-surface defect; it is retained
at LOW because the effect and blast radius match the band and no product flow
depends on the codes today (recorded, not silently re-graded).
**Recommendation:** the `__call__` override alternative is executable; the
"register the six segments as explicit routes" alternative is not specified
enough to execute alone (it must still classify every other path and yield 405
for declared API paths). Add the 405 code mapping either way.

### TOPO-207 — [LOW] — CONFIRMED

**Anchor:** `docs/06-backend/architecture.md::"Step 5: Stale Temp File Cleanup"`
— resolves (line 332). **Disposition:** confirmed. **Band:** LOW retained.
**Re-derivation:** the numbered startup list still contains Step 5, which states
that orphaned temporary upload files from previous runs are removed at startup
with `STALE_FILE_THRESHOLD_HOURS`. `git grep cleanup_stale_temp_files` finds no
hit in `src/mkobi/db/starter.py`; `tests/test_starter.py` even asserts the
symbol is absent. The sweep now runs from
`workers/data_worker.start_stale_processing_cleanup_task` (line 1761), and the
same document's periodic-loop section says so. The defect and cause hold.
**Recommendation:** doc-only and executable; `tests/test_starter.py` blocks a
"move it back to startup" fix, which the report already records.

### TOPO-208 — [LOW] — CONFIRMED

**Anchor:** `docs/06-backend/architecture.md::"Redis-based"` — resolves (line
357). **Disposition:** confirmed. **Band:** LOW retained.
**Re-derivation:** the sentence says recreation is "guarded by a Redis-based
recreation lock (`db/test_database_lock.py::acquire_test_database_recreate_lock`)".
That function issues
`SELECT pg_advisory_lock(:lock_key) FROM (SELECT set_config('lock_timeout', ...))`
on the caller's autocommit connection (`test_database_lock.py` lines 24–35),
and the module docstring is correct about the session-scoped PostgreSQL lock and
its own key space. No Redis key participates. The defect and cause hold.
**Recommendation:** doc-only and executable; the report correctly keeps the
guard's bounded-wait and release semantics.

## Rejected Findings

None. All eight identifiers were independently reproduced on the executing path
or by direct static proof of the stated property; none is stale or implemented.

## Merged Findings

None. The report's "merge candidates" are change-set groupings, not shared root
causes: TOPO-201 is a path/volume mismatch and TOPO-203 a missing reclaimer;
TOPO-204 is an exception boundary and TOPO-205 a per-process publication;
TOPO-207 and TOPO-208 are unrelated doc sentences. They stay separate filings;
see `VAL-005`.

## Validation Findings (VAL-)

Validation-level findings use the audit-defect scale and never share the `TOPO`
table above.

### VAL-001 — [MEDIUM] `TOPO-202` remediation does not cover the container restart policy

**Anchor:** `docker/docker-compose.yml::"restart: unless-stopped"` (app service,
line 240) and `docker/Dockerfile::"--workers"` (line 254).
**Disposition:** confirmed (audit-output defect).
**Observation:** both recommended process models end in a non-zero container
exit on a failed startup. `unless-stopped` restarts on any exit, so the
production container still respawns indefinitely; the failure becomes visible as
restarts and exit codes, but the deployment is not terminal. The
`_terminate_process` docstring's premise that "a non-zero process exit ... stops
a container restart policy from respawning the worker" is itself inaccurate for
this policy. The report's Rollout risk names throughput and `up --wait` but not
the restart policy.
**Impact:** a maintainer executing the fix as written would still see a restart
loop and may conclude the defect is unfixed, or fix it twice.
**Fix:** extend the recommendation to name the app service's restart policy (or
the orchestrator's terminal-failure state) alongside the process-model choice.

### VAL-002 — [LOW] `TOPO-205` primary anchor fails the template's disambiguator gate

**Anchor:** `src/mkobi/app.py::lifespan` with disambiguator
`"stale_processing_reconciler"`.
**Disposition:** confirmed (template-contract defect).
**Observation:** the token does not occur inside `lifespan`; it occurs only in
`create_app.detailed_health_check` (lines 452/459). Gate 2 of the shared
template requires the disambiguator to be drawn from the primary anchor. The
secondary anchor `app.py::detailed_health_check` is a function-local definition
but is not written in the template's `enclosing_symbol.nested_name` form
(`create_app.detailed_health_check`). The finding itself is independently
verified, so only the metadata is defective.
**Impact:** the anchor metadata does not satisfy the gate that exists to catch
fabricated findings; a mechanical re-run would flag it.
**Fix:** make the primary anchor `app.py::create_app.detailed_health_check` (or
keep `lifespan` and use a token that occurs there), and use the nested form.

### VAL-003 — [LOW] The declared Scope is narrower than the documents the report cites

**Anchor:** `01-process-architecture` report `## Scope` "Examined" paragraph.
**Disposition:** confirmed (scope-statement drift).
**Observation:** the Scope lists documentation under `docs/06-backend`,
`docs/10-deployment`, `docs/05-health` and `docs/03-processing`. TOPO-201
asserts content from `docs/11-guides/docker.md` and TOPO-206 anchors
`docs/99-reference/agent-verification-playbook.md::"MG-2"`; neither directory
is declared. The filed zones (upload helper, SPA mount) are inside the declared
module set, so this is not a seam violation under block 6 — no finding's zone
falls outside the declared scope.
**Impact:** the report's examined set understates what it relied on; a rerun
following the Scope would not re-read the two contract documents.
**Fix:** add `docs/11-guides` and `docs/99-reference` to the examined list, or
drop the supporting citations.

### VAL-004 — [LOW] Template and tooling paths declared by the phase and the validation task do not resolve

**Anchor:** `.kilo/commands/audit/phases/01-audit-process-architecture.md`
Report Output (`Template: .ai/audit/templates/audit-findings.md`) and
`.codex/templates/audit-findings.md` front-matter default.
**Disposition:** confirmed (tooling/template contract defect).
**Observation:** `.ai/audit/templates/` does not exist; the template that
resolves is `.codex/templates/audit-findings.md`. That template's
`severity_taxonomy` placeholder points at
`.codex/audit-phases.md{NN}-audit-{phase-name}.md#severity-taxonomy`, which does
not exist; the audited report instead points at the real `.kilo` phase file,
which is honest. The validation task's referenced
`.agents/skills/99-validate/references/workflow.md` is likewise absent, and its
"zone = block title quoted verbatim" mandate has no corresponding field in the
resolving template. This run used the `.codex` template as instructed.
**Impact:** a future run following any of the declared paths verbatim finds no
artefact; the zone mandate cannot be adjudicated against the template that
ships.
**Fix:** repoint the phase and template at the artefacts that ship, or restore
the missing ones. Not repaired here.

### VAL-005 — [LOW] "Merge candidates" groups change sets that do not share a root cause

**Anchor:** `findings.md` `## Fix Order` → "Merge candidates".
**Disposition:** confirmed (template-semantics defect).
**Observation:** the template reserves the field for identifiers sharing one
root cause. The three pairs listed (201+203, 204+205, 207+208) are adjacent
concerns or one-file change sets: their stated causes and fixes differ.
**Impact:** a reader may collapse distinct findings into one work item and lose
one of the two dispositions.
**Fix:** relabel the pairs as cross-references/change-set groupings, or keep
only a pair that genuinely shares a root cause.

### VAL-006 — [LOW] `TOPO-201`'s suggested `get_config()` call needs a function-local import

**Anchor:** `src/mkobi/utils/file_utils.py::get_user_temp_dir` (recommendation
target); `src/mkobi/config.py::"from mkobi.models.enums import"` (line 18),
`src/mkobi/models/auth.py::"from mkobi.utils.validators import"` (line 7) and
`src/mkobi/utils/__init__.py::"from mkobi.utils.file_utils import"` (line 9).
**Disposition:** confirmed (remediation dependency).
**Observation:** `config.py` imports `mkobi.models` while it is still executing;
the models package imports `auth`/`user`, both of which import
`mkobi.utils.validators`, which executes `mkobi/utils/__init__.py` and therefore
`file_utils`. A module-level `from mkobi.config import get_config` in
`file_utils` would be requested before `get_config` (defined at line 2278)
exists, so the import fails. A function-local import at call time, or a
caller-supplied root, avoids the cycle; `services/file_cleanup.py` may import
`config` at module level only because `config` does not import services.
**Impact:** a maintainer implementing the suggested expression as a top-level
import breaks every import of `mkobi.utils` at application start.
**Fix:** state the local-import (or caller-supplied-root) requirement in
`TOPO-201`'s recommendation.

## Fix Order

- **Dependencies:** TOPO-201 before TOPO-203 (the reclaimer becomes observable
  only once acceptance works). TOPO-204 and TOPO-205 share the reconciler
  surface but are independent defects; TOPO-205's contract change is phase 10's.
  TOPO-202 needs the process-model decision plus the restart-policy decision
  (`VAL-001`) before it can land. TOPO-206 needs one classification approach
  chosen. TOPO-207 and TOPO-208 are one documentation pass after the code
  decisions they describe.
- **Cross-references (not merges):** TOPO-201↔TOPO-203 (upload admission chain),
  TOPO-204↔TOPO-205 (reconciler observability), TOPO-207↔TOPO-208 (one
  architecture-doc file). See `VAL-005`.
- **Conflicting evidence:** `tests/test_starter.py` asserts
  `cleanup_stale_temp_files` is absent from the starter and therefore blocks a
  "restore the startup sweep" fix for TOPO-207; `tests/test_health.py` and
  `tests/test_data_worker.py` pin the current per-worker health shape and sweep
  order, so TOPO-204/205 must update them deliberately. None blocks a finding.
- **Cross-phase ownership:** TOPO-201's admission/keying/lifetime remain phase
  06's; only the shared-surface classification is filed here. TOPO-203's
  pipeline effects are phase 05's. TOPO-205's endpoint/probe contract is phase
  10's. Phase 02 owns the admin-credential refusals that TOPO-202 cites as
  examples, not as a filed defect. No contested claim across the set.
- **Rollout risk:** see Rollout Safety.

## Cross-Finding Analysis

The audited three clusters hold under re-derivation. Acceptance and recovery:
TOPO-201 (cannot write the tree) and TOPO-203 (cannot reclaim a row whose job
vanished) are independent defects on one path. Process topology and liveness:
TOPO-202, TOPO-204 and TOPO-205 all fail the single-process/single-replica
assumption in different mechanisms (supervisor respawn, one exception boundary,
per-process state). Declared versus actual surface: TOPO-206, TOPO-207 and
TOPO-208 are three places where one description did not follow the code. The
report's "no single owner checks them against each other" is an analytic
observation, not a filed finding; it is not treated as one here.

## Roadmap

1. **Now:** TOPO-201 (relocate the per-user tree under the shared configured
   root and prove it in the read-only image). TOPO-202 (select one process model
   and make a failed startup terminal, including the restart policy).
2. **Next:** TOPO-203 (persist/derive the job identity, add a
   membership-verifying `QUEUED` reclaimer). TOPO-204 (isolate the four
   operations and separate tick liveness from full success).
3. **Then:** TOPO-205 with phase 10 (holder-attributed status), TOPO-206
   (preserve 404/405 through the SPA mount and map the 405 code).
4. **Then:** TOPO-207 + TOPO-208 in one architecture-doc pass, after the code
   decisions settle the described behaviour.

## Rollout Safety

- **TOPO-201:** moving the per-user base changes where existing dev/test
  artefacts live; the old and new trees must be swept during transition. Every
  upload test patches the helper, so no shipped test asserts the current path;
  the proposed new unpatched test is mandatory.
- **TOPO-202:** removing `--workers` changes process count and throughput. The
  app `restart: unless-stopped` policy must be changed or the container still
  restarts; exercise `docker compose up --wait` and the healthcheck.
- **TOPO-203:** a persisted identity is a migration/release coupling point; the
  reclaimer must verify membership and never age a live job to `FAILED`
  (TOPO-103 ruling).
- **TOPO-204:** splitting the `try` changes tick semantics; tests asserting the
  four operations and `record_success` totals on a successful tick must stay
  green.
- **TOPO-205:** a Redis key or replica label changes the `/health/detailed`
  body; phase 10 owns that contract change.
- **TOPO-206:** changing the mount's method handling can affect SPA deep links;
  the SPA, slash-routing and collection-route tests must stay green. Choose one
  classification approach before editing.
- **TOPO-207/208:** doc-only, but must not restore behaviour the code
  deliberately moved (`tests/test_starter.py` guards that).

## Appendices

### Appendix A — Finding-ID namespace ruling

The phase declares `TOPO-` in its Report Output. This run mints
`TOPO-201`–`TOPO-208`. Historical markers `TOPO-001`–`TOPO-008`,
`TOPO-101`–`TOPO-114` and `TOPO-103` are present in `docs/SPEC.md`,
`docs/06-backend/architecture.md`, `docs/03-processing/task-queue.md`,
`docs/11-guides/task-queue-migration.md`,
`src/mkobi/workers/data_worker.py`, `tests/test_auth_service.py`,
`tests/test_processing_logs.py` and `tests/test_rq_worker.py`. A tree-wide
search for `TOPO-201`…`TOPO-208` outside `.ai/audit` returns no hit, so the mint
did not collide. The compound form is `TOPO-201` (prefix + minted integer);
phase 02 uses `CFG-`, so the namespace is not shared across phases. Ruling: the
declared namespace is reused and continued at 201; no second namespace is
minted; the historical markers are load-bearing remediation provenance (SPEC
rows 3.13/3.45/3.46/3.48 and code comments) to be retained, not drift.

### Appendix B — Template contract

The resolving template is `.codex/templates/audit-findings.md` (the phase's
declared `.ai/audit/templates/` path is absent; `VAL-004`). Front matter:
`phase`, `phase_name`, `id_prefix`, `mode`, `report_status`, `severity_taxonomy`
and `code_ref` are all present and honest for the raw report; `code_ref` matches
HEAD. Per finding, all eleven mandated fields (Anchor, Disambiguator, Checked,
Why this band, Problem, Repro, Impact, Root cause, Fix, Verify, Related) are
present for 8/8. Anchors: 8/8 primary anchors resolve; in the raw report no
`:<digits>` locator occurs and line numbers appear only inside evidence fences.
One anchor fails the template's disambiguator gate (`TOPO-205`, `VAL-002`). The
empty-state string is not applicable (eight findings). The required sections are
all present; the rollout risk is carried as the resolving template's
`**Rollout risk:**` bullet inside `## Fix Order`. The resolving template defines
no "zone" field, so the phase-99 zone rule cannot be adjudicated against it; the
seam check was performed against the input's declared Scope (`VAL-003`).

### Appendix C — Static evidence re-derived

```text
$ git grep -n "user_cache_dir" -- src/mkobi/utils/file_utils.py src/mkobi/services/file_cleanup.py
src/mkobi/utils/file_utils.py:27:    cache_dir = Path(platformdirs.user_cache_dir("mkobi", appauthor=False))
src/mkobi/services/file_cleanup.py:117:        Path(platformdirs.user_cache_dir("mkobi", appauthor=False)) / "uploads"
```
*(supports TOPO-201: the admission helper and the per-user sweep both derive the
tree from `user_cache_dir`; only the legacy sweep reads the configured root)*

```text
$ Select-String .venv/Lib/site-packages/uvicorn/supervisors/multiprocess.py
168: if process.is_alive(timeout=self.config.timeout_worker_healthcheck):
171: process.kill()
172: process.join()
178: process = Process(self.config, self.target, self.sockets)
179: process.start()
```
*(supports TOPO-202: the 0.5 s supervisor loop replaces a dead worker; the
parent is not told the failure was fatal. Abridged: `Select-String` output
reformatted to `line: text` with the file name elided.)*

```text
$ git grep -n "ProcessingStatus." -- src/mkobi/workers/data_worker.py src/mkobi/services/file_processing.py
file_processing.py:213:        status=ProcessingStatus.QUEUED,
data_worker.py:504/521:    ProcessingLog.status == ProcessingStatus.PROCESSING
data_worker.py:591/609:    ProcessingLog.status == ProcessingStatus.UPLOADED
```
*(supports TOPO-203: the only live pre-pickup status is written but never
selected by a sweep. Abridged: repeated predicates at two line numbers are
collapsed to `504/521`.)*

```text
$ Select-String .venv/Lib/site-packages/starlette/staticfiles.py
113: if scope["method"] not in ("GET", "HEAD"):
114: raise HTTPException(status_code=405)
```
*(supports TOPO-206's observed matrix but refutes its stated order: the method
check is inside `StaticFiles.get_response`, which the override calls after the
`api` guard. Abridged: file name elided.)*

```text
docs/06-backend/architecture.md:332:### Step 5: Stale Temp File Cleanup
docs/06-backend/architecture.md:357: ... guarded by a Redis-based ...
docs/05-health/health-api.md:166: ... a frozen value means the loop has died ...
docs/05-health/health-api.md:205: ... alert on a frozen `last_success_at` ...
```
*(supports TOPO-207, TOPO-208 and TOPO-205 respectively. Abridged: sentence
tails elided at the `...` marks.)*

```text
$ git grep -n "from mkobi.utils.validators import|from mkobi.utils.file_utils import|from mkobi.models.enums import" -- src/mkobi/config.py src/mkobi/models/auth.py src/mkobi/models/user.py src/mkobi/utils/__init__.py
src/mkobi/config.py:18:from mkobi.models.enums import (
src/mkobi/models/auth.py:5:from mkobi.models.enums import RegistrationStatus, UserRole
src/mkobi/models/auth.py:7:from mkobi.utils.validators import password_policy_schema_extra, validate_password_or_raise
src/mkobi/models/user.py:5:from mkobi.models.enums import UserRole
src/mkobi/models/user.py:6:from mkobi.utils.validators import password_policy_schema_extra, validate_password_or_raise
src/mkobi/utils/__init__.py:9:from mkobi.utils.file_utils import get_user_temp_dir, cleanup_temp_dir, validate_file_extension, validate_mime_type
```
*(supports VAL-006: a module-level `file_utils → config` import would re-enter a
partially initialised `config` through this chain)*

### Appendix D — Coverage ledger and residual footer

| Validation block | Reached | Items re-derived |
|---|---|---|
| 1. Claim re-derived from the executing path | yes | 8/8 findings; 8/8 primary anchors; cause tested separately for 8 |
| 2. Vacuous-control angle and bindings | yes | 1 instance (the `UPLOADED` sweep runs over zero live rows, filed as TOPO-203); neither phase 01 nor the report binds the angle by name |
| 3. Grade against the phase rubric | yes | 8 bands; 0 re-graded; tensions recorded for TOPO-204/205 (liveness clauses) and TOPO-206 (runtime defect in a doc-only LOW band) |
| 4. Which side moves | yes | 6 code-load-bearing; 2 doc-only (TOPO-207, TOPO-208); no dead-code label to test |
| 5. Recommendation executable | yes | 5 executable; TOPO-201 needs local import placement (`VAL-006`); TOPO-202/205/206 need a decision; TOPO-202 incomplete (`VAL-001`) |
| 6. Cross-phase conflict, ownership, merge, seam | yes | sibling 02 raw and validated compared; 0 contested claims; 0 seam violations; 3 change-set labels (`VAL-005`) |
| 7. Finding-ID namespace | yes | 8 identifiers; 0 collisions; 0 in-source `TOPO-20x` |
| 8. Shared template contract | yes | 7 front-matter fields, 11 per-finding fields; 1 gate failure (`VAL-002`), 1 scope drift (`VAL-003`), 1 tooling defect (`VAL-004`) |
| 9. Input rests on its own blocks | yes | 8/8 map to phase 01 blocks 1/3/5/6/7/9; no finding arrived from an unnamed angle |
| 10. Report as artefact | yes | tally 8 = 8; IDs preserved; `VAL` table separate from the `TOPO` table |
| 11. Shared angles defined once | yes | vacuous-control and cross-resource angles are not bound by name in phase 01; block 7 assigns the live cross-resource instance to 05; 0 drifted bindings |

Not settled in this environment: the audited report's container-image runs
(TOPO-201, TOPO-202, TOPO-204, TOPO-206) were not re-executed — the executing
paths and the pinned `uvicorn 0.49.0` / `starlette 1.3.1` sources were read
instead; the Debian `adduser --system` home (`/nonexistent`) was not observed
this pass, though the Compose file states it; the broker-loss case (TOPO-203)
and multi-replica `/health/detailed` polling (TOPO-205) were not reproduced; the
backend suite, `ruff`, `mypy`, the frontend gates and the 78-entry route matrix
were not run. None of these is recorded as confirmed behaviour beyond the static
proof stated above.
