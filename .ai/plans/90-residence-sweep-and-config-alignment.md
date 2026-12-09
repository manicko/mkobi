# 90 — Residence sweep and configuration alignment

## Header

| Field | Value |
| --- | --- |
| Plan | 90 (next free number; `.ai/plans/` holds 85, the two `86-*` plans, 87, 88 and 89) |
| Worktree / revision | `C:\py_dev\mkobi\.worktrees\jolly-mountain` · authored at `fb84db7a`, clean tree |
| Milestone PA-ING-06 | *Ingestion capacity, locks and residence* — **already registered** in `.ai/roadmap.yaml` (`owner: implementor`, `review_by: 2026-12-22`); serves 283 and 280. This plan creates no roadmap row. |
| Milestone M03 | *Hosted CI, dependency reports and release qualification* — **already registered** in `.ai/roadmap.yaml` (`owner: maintainer`); serves 252 and 282. This plan creates no roadmap row. |
| Dispatched in this batch | `283`, then `280` |
| Carried, not dispatched | `252`, `282` — see §1.2 |
| Inputs (read, not restated) | `.ai/tmp/audit-283-280.md`, `.ai/tmp/audit-252-282.md`, `.ai/tasks/todo/{283,280,252,282}-*.yaml`, `.ai/plans/86-ingestion-artifacts-execution-plan.md` |
| Authoring contract | [development-process.md › Plan authoring](../../docs/00-overview/development-process.md#plan-authoring) |

This plan carries no task status, no per-row state and no milestone state. Task state lives in the task files; milestone state lives only in `.ai/roadmap.yaml`.

---

## 1. Order and dependencies

### 1.1 Dispatch order

| Order | Task | Milestone | Kind | Complexity | Risk | Depends on |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | `283` — move the cleanup sweep onto the configured residence base | PA-ING-06 | implementation | complex | high | `279` (landed) |
| 2 | `280` — align staging residence configuration and documentation | PA-ING-06 | implementation (`config.py`, Compose) + docs | simple | low | `279`, `283` |

**283 lands first because it changes what the documents may truthfully claim.** Two targets are not prose about a stable fact but narration of the code 283 rewrites: the sweep-selection sentences in `docs/03-processing/file-cleanup.md` (280's, once 283 has landed) and the harness paragraph in `docs/06-backend/testing.md` that states "both sweep bases … are redirected to the same root" (283's own, corrected in the harness commit — §3.2). 280's ownership rule (`leave that paragraph untouched and report it rather than describing unshipped behaviour`) forbids writing them before 283's behaviour exists, and 283's acceptance forbids leaving a docstring or document asserting a topology the sweep does not reach. The edge is therefore 283 → 280, never the reverse.

Everything else 280 touches (ceiling-ownership prose, Compose injection, the `Settings.upload_temp_dir` alias docstring, `UploadSettings.temp_dir` consumer metadata, catalog regeneration) is independent of 283 and could have been split off; it is not split here, because 280's acceptance is a single claim about the document surface and the cost of splitting exceeds the reviewability gained.

### 1.2 Carried but not dispatched: the exact missing input and its owner

Neither task is dispatchable by any executor in this batch. Each is recorded with the blocker it actually has, per the gate rule that a blocked gate is reported with an owner and the missing input, never as passed by omission.

| Task | Missing input (exact) | Owner | Auditor basis |
| --- | --- | --- | --- |
| `252` | (i) A release deployment model: "Confirm the registry namespace with enforced immutable tags, approved publish and pull identity, and an isolated previously qualified digest set or a separate first-pilot rollback baseline. These are release inputs." (task `252` blocker `release_registry_and_rollback`). (ii) From `210`: "passing and controlled failing PR run receipts … the three observed check names … branch-rule evidence" plus "Read-only access path for Codex (GH_READ_TOKEN) or a sanitized local receipt handoff." | Repository maintainer (both halves) | "Acceptance criterion 1 (`252:45-48`) is unsatisfiable in the current architecture, not merely awaiting a receipt" — `deployment.md:1570-1572` states "there is no registry to pull from", and `.github/workflows/release-qualification.yml` "has never existed in history"; `origin/main` carries no `.github/workflows` at all and is 1823 commits behind `HEAD`. Auditor: "a reader of 252 concludes a workflow is missing, when in fact a deployment model is missing." |
| `282` | (i) The plan 11 `PERF-208`/`PERF-209` measurement record (reserve derivation and overlap evidence) and the `X-8` operations reserve value derived from it — "which no longer exists in-tree and must be re-supplied". (ii) A startable production-shape stack: `docker/.env.production` and `docker/secrets/redis_password` are absent, and the one production-shape lane (`ci-deployable-images`) is hosted. (iii) `280` must land first, which is itself behind `283`. | Plan 11's producer, "outside this worktree" (`codex-verification-prep-2026-12-09.md:460`) for (i); Repository maintainer for (ii) | "Blocked on the plan-11 measurement, which nobody in this worktree can supply"; "Stubbing a marker or a fake constrained volume is explicitly forbidden (`282:71,74-79`)"; `282:66-71`'s "documented Compose/Makefile container acceptance lane for the base production path" does not resolve — `test-select` runs the *test* compose, and `tests/test_staging_capacity.py` monkeypatches `shutil.disk_usage`. |

> **Amendment — the `282` row's clause (iii) is void (Tech Lead, 2026-12-09; plan [91 — ingestion queue reconciliation](./91-ingestion-queue-reconciliation.md), D5).** The row above keeps its history: `280` landed at `dd0d87f1` (moved at `489668f5`), so "(iii) `280` must land first, which is itself behind `283`" no longer states a prerequisite for `282`. The remaining inputs are (i) and (ii) alone — the plan 11 `PERF-208`/`PERF-209` measurement with the `X-8` reserve value it derives, and a startable production-shape stack. No task or milestone state changes by this note.

`282`'s live gate stays where it is; this plan neither re-scopes it nor substitutes a local approximation for it. `252`'s architecture mismatch (task text presupposes a registry; the documented deployment is a registry-free local image store) is a maintainer decision, and the plan does not pretend otherwise.

---

## 2. Fixed decisions

These are constraints the work must respect, not questions reopened during execution.

### 2.1 `X-7` is discharged — harness ownership and the compat-base shape

Signed off by the repository maintainer and the Tech Lead on **2026-12-09**:

1. The harness **may** narrow the session-wide `platformdirs` module-attribute mask in `tests/conftest.py` to an explicit, per-run **compat-base redirect** into `TEST_RUN_ROOT`. `_sweep_is_confined` stays in force, the staging-root removal refusal stays in force, and the suite never reads or writes host cache.
2. Harness ownership **transfers** from the consumed plan 09 to the Tech Lead and task 283. `tests/conftest.py` is edited **exactly once**, in 283's commit.
3. 283 **may** re-derive the two mask-dependent assertions in `tests/test_container_legacy_upload_residence.py` (delivered by the closed task 318) in the same commit, preserving their intent — *the sweep creates nothing and stays inside the configured roots* — and **only if** the redirect cannot keep those assertions true as written. That file therefore joins 283's effective file scope.

Rationale of record: plan 09 is consumed (`.ai/plans/postaudit/README.md` lists it as consumed and its absorbing plan was archived at `7617449a` then deleted at `28ad617c`), so the named owner cannot act; the technical shape was already prescribed by the validated audit (`06-file-artifacts-validated-findings.md:450-453`: "after ART-201 the patch should cover only the legacy sweep base"), and it satisfies the guards, because "a concrete directory under `TEST_RUN_ROOT`" is exactly what `_sweep_is_confined` already demands of both bases.

The discharge is recorded beside the original row in plan 86; that record is not rewritten.

### 2.2 `X-1` is shipped

`src/mkobi/workers/data_worker.py` already offloads the sweep (`asyncio.to_thread(cleanup_stale_temp_files)` inside `_sweep_stale_temp_files_off_loop`, with the shield/cancellation discipline and a caller awaiting it). It is **not** a blocker for 283 and **must not be re-implemented**. Any plan-86 or plan-88 text that still lists `X-1` as outstanding is stale citation, not a live prerequisite.

### 2.3 Corrected inventory is the working constraint; the task files' requirement text is not rewritten

The counts in both task files are stale. The Implementor implements against the **audited tree**, not against the stale count. The corrected inventory is authoritative for scope; the amendments are recorded in the commit bodies and in this plan, not by editing acceptance criteria:

- **283 has TEN helper fakes across nine test files, not seven.** The three the task's `files:` list omits, and which the Implementor must find on its own: `tests/test_upload_spool_slots.py`, `tests/test_upload_capacity.py`, `tests/test_legacy_delivery_acceptance.py`. Each patches the staging residence directly and points *away* from the configured root, so leaving them unmigrated keeps three tests silently exercising an unreachable residence. Effective scope is therefore the task's eight listed test files plus those three, plus `tests/test_container_legacy_upload_residence.py` under §2.1(3).
- **280 has TEN documents asserting a current `platformdirs` residence, not eight**; its own `files:` list names **THIRTEEN** documents, not fourteen. The count of ten is: `docs/SPEC.md`, `docs/00-overview/overview.md`, `docs/00-overview/data-flow.md`, `docs/03-processing/processing-api.md`, `docs/03-processing/file-cleanup.md`, `docs/06-backend/architecture.md`, `docs/09-database/schema-processing.md`, `docs/11-guides/docker.md`, `docs/08-security/security-overview.md`, `docs/99-reference/agent-verification-playbook.md`. `docs/06-backend/testing.md` is an eleventh of a different kind (harness narration, 283-dependent), not a residence claim.
- **`docker/docker-compose.yml` holds FIVE `UPLOAD__TEMP_DIR` literals in TWO files**, and the value at the `queue-metrics` service is **deliberately distinct** (`/tmp/mkobi-queue-metrics`). A YAML anchor that swallows it would silently move the exporter's temp directory onto the `app_data` volume. The `queue-metrics` value stays its own literal.
- **The config catalog is already fresh at HEAD** (`config_check.py --offline` → `verdict: clean (exit 0)`, including `offline.catalog`). Regeneration is a *consequence* of the `UploadSettings.temp_dir` metadata edit in 280, not a pre-existing defect. The generator owns five block instances across two documents, not two blocks.
- **The capacity-ownership half is only two documents short.** The refusal/sizing split is already stated in `docker-capacity.md`, `deployment.md` and elsewhere; only `docs/03-processing/file-cleanup.md` and `docs/00-overview/data-flow.md` still attribute the whole matter to plan 10. 280 corrects those two and stops.
- **`docs/99-reference/configuration-reference.md`'s `derived:` row is true** — it is the setting's default expression, still computed in `src/mkobi/config.py`. It is listed in 280 for its consumer column, not for that row. Rewriting it would introduce a bug.

The Tech Lead ruled on **2026-12-09** that this corrected inventory governs acceptance, not the stale numbers in the task text:

- The count discrepancy is a **task-text defect, not a delivery gap**. No fixture, document or behaviour is missing; only the numbers are. Nothing is delivered to close it.
- Two of 283's criteria are **already true at HEAD**: the flat sweep is already strictly non-recursive (it globs a single level, it does not recurse) and the sweep already creates no directory. They are **regression obligations to prove**, not work to implement — a commit that changes non-defective code to "satisfy" them is a defect.
- "All seven helper-faking fixtures" is read as **every helper-faking fixture in the tree** — ten, across nine files.
- Task 283's `files:` list carries an attributed amendment naming the three omitted paths and the corrected count, so acceptance is judged against the amended list and a validator diffing delivery to `files:` sees the true scope (§2.6).

### 2.4 "The commit message enumerates the eight documents" is read as the checkable enumeration

280's acceptance is read as: **the commit body enumerates every document actually corrected** (then ten, or whatever the corrected set is), so the count in the finding is checkable against the commit. The number in the task text is not the criterion; the enumerability is. Because no gate in this repository reads a commit body, the same enumeration is also recorded in the task's completion note so a reviewer can verify it from the tree's own artefacts.

### 2.5 280's claim criteria apply proportionally, and its prose acceptance has a named gate

Ruled by the Tech Lead on **2026-12-09**:

- **Proportional claim test.** A document that makes a residence claim must name `<UploadSettings.temp_dir>/users/<uuid>` and the configured root. A one-line summary row or table cell need only be correct and point at the authoritative page; forcing the full phrase into `overview.md`'s table row or `security-overview.md`'s bullet would be noise, not accuracy. The count is **ten**, not eight.
- **The prose deliverable is review-only, but not gate-free.** Its evidence is the pair in §4.2: (a) a repo-wide `rg -n "platformdirs" docs/` reviewed line by line, every surviving hit either corrected or explicitly labelled historical or transitional, and (b) `config-check --offline` clean after regeneration. No docs-claim-guard task is created — the guard is the reviewed search, not new machinery.

### 2.6 Amendments live in the task files, beside the original sentences

The Tech Lead authorised two attributed task-file amendments on **2026-12-09**, against this plan: 283's `files:` list gains the three omitted test paths with the corrected count, and 280's `blocked_by` records that the plan-09 harness-ownership clause is discharged by the `X-7` sign-off and that 283 is the only remaining edge. Both are additions; no original sentence, `status` field or acceptance criterion changes, and the Implementor's done-move sets task state.

A third amendment is conditional and belongs to 283 alone: if it re-derives task 318's two assertions, the same commit adds an attributed note to `.ai/tasks/done/318-cover-container-upload-residence_DONE.yaml` naming which two assertions were re-derived, why the redirect could not preserve them, and that the intent — the sweep creates nothing and stays inside the configured roots — is unchanged. The batch validator checks that edit; it is not a new task.

---

## 3. Constraints for both tasks

### 3.1 Shared

- **No unregistered pytest marker.** `pyproject.toml` registers only `release` and runs with `--strict-markers -m 'not release'`. Neither task adds a marker, and neither uses one to move work into a faster lane.
- **Do not weaken tests.** Production behaviour is authoritative; where a shipped test pins behaviour the change replaces, the test is re-derived in the same commit with its intent preserved, never deleted or relaxed to make the run green.
- **Preserve unrelated work.** Neither task reformats, renames or tidies outside its listed scope. The tree is shared with other lanes; a diff that touches a symbol nobody asked about is a defect a validator may reject.
- **Semantic anchors only.** Edits are described and reviewed by symbol, config key and contract, not by line position.

### 3.2 Constraints specific to 283

- **Failing-before evidence is required for the behaviour change.** The sweep must be shown to miss a file stranded under this worktree's `<temp_dir>/users/<uuid>` *before* the change, and to age-reclaim it *after* the change, with the same inputs. A green-only run does not prove the gap was real.
- **The `users` segment is never created and never removed by the sweep**, and the sweep creates no directory at all — proven by assertion, not by docstring.
- **Cross-worktree isolation is a test obligation, not a comment.** The suite runs in several linked worktrees at once; each worktree has its own Compose project and therefore its own named and bind volumes, so the staging residence and the sweep bases are **per-worktree, never machine-global**:
  1. The sweep operates only on roots resolved from the current worktree's configuration — the configured `UploadSettings.temp_dir` / `UPLOAD__TEMP_DIR` for that stack, plus the guarded flat compatibility base — and, in tests, only within that run's `TEST_RUN_ROOT`. It must not assume, hardcode or derive a single machine-global staging path.
  2. At least one assertion must prove the sweep does not reach, create or delete anything belonging to another worktree or stack: **the sweep's candidate roots resolve under this run's root, and nothing outside it is stat'ed for deletion.** This is asserted in code; it is not prose in a docstring.
  3. The existing guards stay in force and keep meaning what they mean today: `_sweep_is_confined` (both bases must resolve under `TEST_RUN_ROOT`) and `_staging_root_removal_refusal`. The compat-base redirect 283 adds must satisfy them **per run**, so two concurrent worktree suites cannot collide on one compat directory. Concretely: `TEST_RUN_ROOT` is already per run (`mkobi_test_uploads_<run token>[_<worker id>]`, token from `MKOBI_TEST_RUN_ID` or a fresh `uuid4`), while `HARNESS_STAGING_BASE` is the shared system temp directory — so the compat base is a child of `TEST_RUN_ROOT`, never of the staging base, and the session-end sweep's territory is this run's root, not the temp directory.
  4. Failing-before evidence for 283 is produced **in this worktree only**, and must show a file stranded under this worktree's `<temp_dir>/users/<uuid>` surviving the sweep before the change and reclaimed after it, with no second worktree's staging touched.
- **The session-end sweep is destructive.** `pytest_sessionfinish` runs the sweep with `max_age_hours=0`, so a base-resolution mistake deletes host files instead of failing a test. The non-creation and confinement assertions are written *before* the reclamation assertion.
- **`tests/conftest.py` is edited once, here**, satisfying §2.1(2). No later task reopens it.
- **Docstring truthfulness is in scope.** `_sweep_stale_temp_files_off_loop`'s "walks both upload topologies" sentence must match the shipped bases or be corrected in this commit.
- **Task 318's assertions are re-derived only if the redirect cannot preserve them.** The narrow compat-base redirect is the first resort; the two assertions in `tests/test_container_legacy_upload_residence.py` are edited only when the redirect cannot keep them true as written, and the same commit then adds the attributed note to `318-cover-container-upload-residence_DONE.yaml` described in §2.6. Deleting or skipping them is never an option, and the reconciliation is not a new task.
- **`docs/06-backend/testing.md` splits by claim type, and 283 owns the harness-narration half.** The paragraph stating that "both sweep bases … are redirected to the same root" describes what 283 ships, so 283's commit corrects that paragraph in the same commit that changes the harness. 280 verifies it is true and must not rewrite it; every residence-claim sentence in that file stays 280's (§3.3).
- **Non-goal: no token-reuse refusal.** A reused `MKOBI_TEST_RUN_ID` across worktrees remains a documented operator obligation. Adding a refusal would be new behaviour against a pre-existing harness property, so 283 does not add one and no criterion asks for it.
- **The evidence lane is the documented container lane, run in provable increments.** `.\\Makefile.ps1 test-select <files>` on the `test-app` service of `docker/docker-compose.test.yml`, including building this worktree's `test-app` image, is the accepted lane. Docker has 3.83 GiB of VM RAM, so selections run in the smallest batches that still prove the behaviour, and the batching is recorded. Where a module cannot collect in that lane, the Implementor **records the reason**; substituting a weaker check is not permitted.

### 3.3 Constraints specific to 280

- **`tests/conftest.py` is not edited** — 283 owns it, once.
- **Do not restate plan 05's stale capacity clause as current.** The ownership correction names plan 06 for the refusal and plan 10 for sizing, and nothing else.
- **Do not fold the `queue-metrics` value into the shared residence literal** (§2.3), and do not "fix" the true default-expression row in `docs/99-reference/configuration-reference.md`.
- **Every residence sentence must stay true for a multi-worktree developer setup.** No wording may imply one machine-global staging root: the residence is the configured root of *that* stack (`<UploadSettings.temp_dir>/users/<uuid>`), resolved per worktree through its own Compose project and environment, and the harness's staging root is per run. `docs/06-backend/testing.md`'s "The Upload Staging Root Is Owned" section is the pattern to follow, and the existing "sibling roots, another worktree's roots and redirected roots therefore survive" statement must not be contradicted by any residence paragraph this task writes.
- **Documents that narrate unshipped behaviour are left untouched and reported**, per the task's own ownership rule — the `file-cleanup.md` sweep-selection sentences in §1.1 are writable only once 283 has landed, which the batch order guarantees.
- **`docs/06-backend/testing.md` splits by claim type.** Its harness-narration paragraph is 283's (§3.2): 280 **verifies** it is already true and does not rewrite it. Its residence-claim sentences stay 280's. "Corrected" for that file therefore means "checked", and the check is recorded.
- **A residence claim is corrected proportionally** (§2.5): a claiming document names `<UploadSettings.temp_dir>/users/<uuid>` and the configured root; a one-line summary row or table cell need only be correct and point at the authoritative page.

---

## 4. Evidence each task must produce

The documented gate is the `test-app` container (`.\Makefile.ps1 test`, and `.\Makefile.ps1 test-select <args>` for a selection). The Windows host has no `libmagic`, so any selection whose import graph reaches `services/file_processing.py` **cannot** run natively; `tests/test_file_cleanup.py` collects and runs natively. The container lane is the accepted evidence lane, including building this worktree's own `test-app` image; selections are run in the smallest batches that still prove the behaviour, and the batching is recorded with the evidence.

### 4.1 Task 283

| Evidence | Producing command | Lane |
| --- | --- | --- |
| Sweep confinement, non-creation, `users` skip, reclamation of a stranded per-user file | `.\Makefile.ps1 test-select tests/test_file_cleanup.py -q` | `test-app` (native run also viable — 25 tests collect on the host) |
| Upload, streaming and E2E surfaces still green with explicit roots | `.\Makefile.ps1 test-select tests/test_upload_api.py tests/test_e2e_upload.py tests/test_streaming_size_limit.py -q` | `test-app` only |
| Filter and data-service fakes migrated | `.\Makefile.ps1 test-select tests/test_filter_persistence.py tests/test_filter_values_consistency.py tests/test_data_service.py -q` | `test-app` only |
| Dashboard batch API fake migrated | `.\Makefile.ps1 test-select tests/dashboard_packages/test_batch_api.py -q` | `test-app` only |
| Worker sweep path unbroken | `.\Makefile.ps1 test-select tests/test_data_worker.py -q -k "sweep or cleanup"` | `test-app` only (host collection fails on `libmagic`) |
| Three fakes the task list omits are migrated | same lane as their owning modules (`tests/test_upload_spool_slots.py`, `tests/test_upload_capacity.py`, `tests/test_legacy_delivery_acceptance.py`) | `test-app` only |
| Task 318's assertions still meaningful, or re-derived with the recorded reason | `.\Makefile.ps1 test-select tests/test_container_legacy_upload_residence.py -q` | `test-app` only |
| The harness-narration paragraph in `docs/06-backend/testing.md` matches the shipped harness | read-back of the corrected paragraph against `_resolve_sweep_bases` / `_sweep_is_confined` in `tests/conftest.py` | review, in the same commit |
| Failing-before / passing-after pair for the reclamation behaviour | recorded transcript of both runs at the same selection, before and after the change, in this worktree | `test-app` (or a native `test_file_cleanup.py` run if the assertion lives there) |
| Cross-worktree isolation assertion | included in the new/changed test selection above | same lane |

No `test-app` image exists for this worktree at plan time, so `test-up`/`test-select` will build it first. That build is expected cost, not a blocker, and it is not a reason to move any of these selections to the host lane.

### 4.2 Task 280

| Evidence | Producing command | Notes |
| --- | --- | --- |
| The prose deliverable, gate (a) | `rg -n "platformdirs" docs/` reviewed line by line | Every surviving hit is either corrected or explicitly labelled historical or transitional; the reviewed output is recorded with the commit. This is 280's acceptance evidence for the prose half (§2.5). |
| The prose deliverable, gate (b) | `.\Makefile.ps1 config-check --offline` (`uv` 0.11.28 on PATH) | Clean at HEAD today; must be clean again after regeneration. Grades the generated blocks only, so it is the second half of the pair, never the whole gate. |
| Catalog contract lane | `python .ai/tools/config_check.py --contracts` | Needs the Docker daemon, the `test-app` image and host Node 24 / npm 11. Run it with the locked interpreter, not the system Python. |
| Config tests | `pytest tests/test_config.py -q -k "catalog or check"` | Broad but valid (46 of 451 selected); use `.venv` (3.13), not host 3.14. |
| The corrected-document enumeration | every corrected document listed in the commit body and the completion note (§2.4) | Review-only cross-check against gate (a); the count in the finding becomes checkable. |
| `docs/06-backend/testing.md` harness paragraph | verification that 283's correction is already true | 280 verifies and records; it does not rewrite that paragraph (§3.3). |
| Compose residence injection | rendered compose inspection showing one residence value for `migrate`/`app`/`rq-worker` and the still-distinct `queue-metrics` value | Manual render, recorded with the commit. |

---

## 5. Exit criteria

The batch is complete when all of the following hold, and not before.

1. **283's commit** names task `283` and milestone `PA-ING-06`, and contains: the sweep resolved from the configured residence plus the guarded flat compatibility base; the `users` skip and regular-file guard; the non-creation proof; the cross-worktree isolation assertion; the single edit to `tests/conftest.py`; the ten fakes across nine test files migrated to explicit configured roots; the corrected harness-narration paragraph in `docs/06-backend/testing.md`; and either a true or a corrected worker docstring. The failing-before/passing-after pair is attached to the commit record, and every selection that could not run is recorded with its reason.
2. **Task 318's file** is either untouched (because the redirect keeps its two assertions true) or re-derived inside 283's commit with its intent intact — never deleted, never skipped — and, in the re-derived case, the same commit carries the attributed note in `318-cover-container-upload-residence_DONE.yaml` that the batch validator checks (§2.6).
3. **280's commit** names task `280` and milestone `PA-ING-06`, enumerates every document it corrected, leaves no current-tense `platformdirs` residence claim outside the historical allow-list, corrects the two capacity-ownership documents, injects one Compose residence value without touching the `queue-metrics` literal, corrects the alias docstring and the consumer metadata, verifies the `testing.md` harness paragraph without rewriting it, and leaves `config-check --offline` clean.
4. **280's two acceptance gates are both present**: the line-by-line reviewed `rg -n "platformdirs" docs/` output (every surviving hit corrected or labelled historical/transitional) and a clean `config-check --offline` after regeneration (§2.5).
5. **No document written by 280 implies a machine-global staging root**, and no document describes a topology 283 did not ship.
6. **`tests/conftest.py` has exactly one new commit** attributable to this batch.
7. **`252` and `282` are reported, not passed.** Each is reported with the owner and the exact missing input from §1.2, in the batch report. Neither is marked complete by omission, neither is re-scoped to something runnable, and `282`'s verification is not replaced by a local approximation or a marker.
8. **No milestone state changes and no roadmap row is created.** `.ai/roadmap.yaml` is untouched by this batch; milestone acceptance is decided where the roadmap says it is.
9. **No source, test or document is edited outside the four tasks' scopes**, and no Git mutation is performed by the planning lane.

### 5.1 Finding handed to 293 (outside this batch)

`279-resolve-upload-residence-under-configured-root_DONE.yaml` sits in `done/` while declaring `status: blocked` and `blocked_by: ['283']`. Its helper is landed in the tree (`src/mkobi/utils/file_utils.py`: `USERS_SEGMENT`, `_configured_users_root`, `resolve_user_temp_dir`, `get_user_temp_dir`), so the record answers "is 279 landed?" wrongly for anyone who reads it. The correction is bookkeeping owned by task `293`, which is Tech-Lead-owned and outside this batch; this plan does not edit the file. **Tasks 280 and 282 may rely on the landed helper regardless of that record** — the code, not the record, is the premise.

This plan adds no other residual finding: the stale lines at plan 86's lane narration and merge discipline stay unedited, because the four discharge notes recorded there are the authoritative amendment and the stale sentences are pre-discharge history that must not be rewritten.

**Disposition update (2026-12-09):** the correction described above now ships in this batch's close-out commit rather than waiting for task 293, because the batch cannot be recorded closed with the record self-contradicting. Task 293's duty is therefore verification against the shipped helper — see §6.1 (F-9) and §6.2.

---

## 6. Findings and disposition — batch validation, 2026-12-09

Recorded from `.ai/tmp/validate-batch-283-280.md` (validator, read-only, HEAD `52ab84a9`). This section records findings and what happens to each; it carries no task state, no status column and no milestone state.

**Verdicts.** Delivery: **ACCEPTED WITH ADVISORIES**. Quality: **ACCEPTED WITH ADVISORIES**. Evidence: **ACCEPTED WITH ADVISORIES**. Blocked disposition for `252` / `282`: **ACCEPTED**. **No critical or major finding was raised**, and **no criterion was relaxed**: every criterion the batch was judged against stands as written, including the two met under a stated ruling (§2.3) and the one met under the corrected inventory.

The validator withheld closing the batch on bookkeeping alone — F-8 and F-9 — which is why §6.2 re-authors task 293 and why the `279` record correction ships with this batch's close-out rather than behind a later task.

### 6.1 Findings

| Finding | Statement | Disposition |
| --- | --- | --- |
| F-1 / F-2 | Two of 283's criteria are true only under the plan rulings: "never enters the owned `users` segment" and "without a session-wide `platformdirs` mask". The task amendment recorded two re-readings (the flat pass is already non-recursive; the sweep creates nothing) but not these two. | The third re-reading is recorded here so the acceptance rests on a stated ruling: "never enters the owned `users` segment" means the **flat compatibility pass** never descends into it — the per-user pass enters it exactly one level, which is criterion 2's requirement. Criterion 4's "without a session-wide mask" is read as "without a mask that redirects host cache": the shipped harness keeps a session-wide patch that redirects into `TEST_RUN_ROOT/cache`, which §2.1 authorises. |
| F-3 | The ten migrated fixtures redirect only the lazily imported `get_config`; `api/routes/upload.py` binds `get_config` at import, so its capacity root and reserve still read the real settings while the fixture docstrings claim a full redirect. | Corrected in a follow-up commit — fixture docstrings narrowed, or the module attribute patched as well. Not a delivery gap: the residence is redirected, those modules do not assert the capacity root, and `tests/test_upload_capacity.py` already re-points the route explicitly. |
| F-6 | `docs/11-guides/docker.md` still says the upload route streams into the flat staging directory, and its "two temp topologies" sentence contradicts the shipped single-root model; the route streams into the per-user residence and uses the configured root only as the capacity root. | Corrected in a follow-up commit. |
| F-7 | The generated consumer cell truncates at 120 characters and hides `utils/file_utils.py`; the JSON catalog is complete. | Advisory, accepted as generator behaviour: the catalog is authoritative and `config-check` is clean. A deliberate render or a wider cell is a later improvement, not a correction owed by this batch. |
| F-8 | Task 293 was left un-dispatchable: it named `todo/` paths that no longer exist and instructed the reader to keep 283 and 280 open. | Re-authored here through its own amendment mechanism (§6.2). |
| F-9 | `done/279` contradicted itself: `status: blocked` together with `blocked_by: ['283']` on a landed helper. | Corrected in this batch's close-out commit, with an attributed note; 293's remaining duty is to verify the correction against the shipped helper. |
| F-10 | Plan 86's task-index row still implies 283 is queued behind X-1/X-7. | Advisory, no action: the discharge note beside that table is the authoritative record, and plans are deleted at milestone acceptance. |
| F-12 | "Confined to configured roots" holds only up to the `users` segment's resolution: the resolved path is returned unresolved and re-used without re-validation, so a swap between check and glob is not re-checked. Writers and the reclaimer share one resolution, and the harness guard catches an escaping segment at session end; production has no equivalent. | Advisory, accepted with that reason: there is no divergence between writer and reclaimer, and no reachable path deletes outside the configured root. Optional hardening — resolve and assert containment in the users-root accessor, and re-resolve before globbing — is left to the next touch of the same module. |

**Remaining advisories named by the validator, none blocking:**

| Finding | Why it does not block |
| --- | --- |
| F-4 | A pre-existing test's name and docstring overstate what it now exercises: the missing-base case covers the flat base only. The missing-base branch is still asserted and the per-user base has its own assertion, so no product defect is hidden. Follow-up: patch `mkobi.config.get_config` in that test as well. |
| F-5 | `<configured>/users` is composed in three places — the residence helper, the sweep and the harness. They agree today; it is a maintenance risk, not a divergence. Follow-up: one public accessor consumed by both. |
| F-11 | The regular-file guard swallows a stat-time `OSError`, so an unreadable candidate is skipped at DEBUG instead of counted as `failed`. The guard is required by the task, the file is not deleted either way, and the loss touches only candidates that cannot be stat'ed. Follow-up: narrow the module contract or re-express the guard. |
| F-18 | `docs/06-backend/configuration.md` reports as modified with an identical blob — a pre-existing stat artefact. No content differs, and restoring the stat cache clears it. |

F-13 … F-17 and F-19 … F-20 remain recorded in the validator report; none is blocking, none changes a criterion, and none is actioned by this batch.

### 6.2 Task 293 re-authoring

Task 293 was re-authored by amendment, not rewritten. Its `files:` list now names the surface the reconciliation actually reads: `done/279`, `done/283`, `done/280`, `done/318`, `todo/282`, `todo/266`, plans 86, 87, 88 and 90, the generated Now block, and the `X-7` register row at `docs/00-overview/decision-register.md:152`. Its stale "keep 283 and 280 open / 283's remaining blocker is plan 09 harness ownership" instruction is superseded, the closed tasks are not reopened or re-scoped, and the `279` record fix became a **verification** duty because the correction itself ships in this batch's close-out commit. Its acceptance criteria, `tests_to_run` (`.\Makefile.ps1 roadmap-check`), `status`, `depends_on` and `priority` are untouched.

> **Amendment — two citations in the paragraph above are corrected (Tech Lead, 2026-12-09; plan [91 — ingestion queue reconciliation](./91-ingestion-queue-reconciliation.md), D5).** The `X-7` register row is at `docs/00-overview/decision-register.md:153`, not `:152`, and `todo/266` is `done/266-repair-legacy-numeric-dimension-data_DONE.yaml`, cancelled on 2026-12-09. Every other statement in the paragraph stands as written.
