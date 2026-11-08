# Plan 30 — Theiss B07 sizing workstream (tasks 042 → 044) execution roadmap

Owner: Planner (this document) — Implementor makes every code commit.
Gate plan: `.ai/plans/29-theiss-b07-sizing-gate.md`.
Audit input: `.ai/tmp/audit-042-044.md` (Signed: Auditor, 2026-11-08 13:21:45 UTC).
Precedent / evidence style: `.ai/plans/28-f11-remediation-batch-execution.md`.
Task files are the SSOT. This roadmap adds no requirement; it sequences and
sharpens 042/043/044 and records the external block on 045/046/047/028. It does
**not** rewrite any task YAML. Where a task's wording drifts from the repository
( §4 of the audit), the addendum below states the resolution and the plan keeps
the original task schema.

Branch/HEAD at authoring: `feat/react`, `dd933a87`.

---

## 0. Rules for this workstream

- One Implementor at a time; **strict serial** 042 → 043 → 044 (repo rule: max 1
  implementor). No background agents. Resume the same session rather than
  spawning a new one.
- Every one of 042/043/044 is **exactly one commit** — test module(s) + harness
  module(s) + (044) the single doc edit — plus the task move
  `todo/*.yaml` → `done/*_DONE.yaml`. No `git add -A/.`, no reset/checkout/
  restore, no history rewrite, no push.
- Python harness tasks run **in-container**: `.\Makefile.ps1 test-select <args>`.
  The Windows host cannot run them (see §7).
- Constraints are non-negotiable: **no production code change** in
  `src/mkobi/**`; **no new `scripts/` directory** — harness modules live in
  `tests/dashboard_packages/`; English only; **no `print()`** — use
  `logging.getLogger(__name__)`; typed throughout (Pydantic v2 at boundaries,
  type hints everywhere); **no DB session, queue, network or publication** in any
  of 042–044.

---

## 1. Objective and scope

**Done** for this workstream means a measurement capability that a Codex sizing
gate can trust, built from synthetic data, that:

1. reflects the **worker-equivalent** preparation path — it calls the production
   `prepare_batch` once per complete inventory, so the counter it reports is the
   same cumulative charge the ingestion worker will pay (member parts **plus** the
   final global merge), not a re-implementation;
2. is **quota-bounded and offline** — every production bound is the caller's
   explicit `ManagedBatchSettings`; the run touches no database, no queue, no
   network, and publishes nothing;
3. is **manifest-validated** — the CLI resolves an ordered inventory inside an
   approved read-only root, verifies size and SHA-256 during staging, and refuses
   before any work on mismatch, escape, duplicate member or nonfinite bound;
4. is **ownership-safe** — the run allocates a fresh private scratch child and
   removes only that child; preexisting caller files and input hashes survive
   success, refusal and a setup exception.

Deliverables by task:

- **042** — the ownership fix and the input/ownership refusals in the legacy probe
  (`tests/dashboard_packages/theiss_measure_sources.py`) plus its adjusted tests.
- **043** — a new adapter module that wraps `prepare_batch` and reports sanitized
  complete/stopped evidence (`tests/dashboard_packages/theiss_prepare_capacity.py`).
- **044** — a new bounded CLI over that adapter, a closed versioned manifest, and
  the Linux isolation recipe documented in `docs/06-backend/testing.md`
  (`tests/dashboard_packages/theiss_sizing_cli.py`).

Explicitly **out of scope** for 042–044: any real-data run, any change to
production settings, any `docker/docker-compose.b07.override.yml`, any
publication, any API/worker image rebuild.

---

## 2. Order, dependencies and why 045–047/028 cannot start

```
027 (DONE)
  └─> 042 (startable NOW) ──> 043 (internal dep) ──> 044 (internal dep)
                                                        └─> 047
G-B07 (Codex) ──> 045 ──> 046 ──> G-INSTALLED ──┐
                                                 └─> 047 ──> G-SIZING ──> 028
```

**Serialisation of 042 → 043 → 044 is forced by shared files/imports, not
preference:**

- 043's adapter module imports the **ownership helper that 042 must expose** from
  `tests/dashboard_packages/theiss_measure_sources.py`. If 043 lands first it has
  no stable callable to import.
- 044's CLI imports 043's adapter module. Both target files of 043 must exist and
  be importable before 044 can call them.
- 044 also edits `docs/06-backend/testing.md` — the only file in the chain shared
  with anything outside 042–044 (028 references the same doc). It does not
  conflict with 042/043, but if 028 ever edits that section 028 must rebase.
- No other file is shared: 042 touches only the probe + its test; 043 touches only
  its two new files; 044 touches only its two new files + the doc.

**Why 045–047 and 028 cannot start now (external gates, not code):**

| Task | Blocking gate | Why it cannot run today |
|---|---|---|
| 045 | **`G-B07`** (Codex) | No approved candidate ID / commit / platform / pinned images / lock-verified offline wheelhouse exists in the repo. Verified: no `.ai/tmp/theiss-b07/` evidence dir. |
| 046 | `045` report + `G-B07` | Needs 045's report **and** the pinned API/worker image IDs to populate `manifest["wheel_sha256s"]`/`manifest_sha256` (audit §4.5 operator glue). |
| 047 | `044` accepted **and** `G-INSTALLED` | Needs the accepted CLI and a passed installed gate, plus the authorized 35-file inventory, which is **absent locally** (audit §6; only `data/test/test_data.csv.gz` exists). |
| 028 | **`G-SIZING`** (Codex) | No approved bounds manifest; `docker/docker-compose.b07.override.yml` does not exist and must not be invented. |

Per instruction, this plan does **not** plan the internals of 045/046/047/028
beyond what plan 29 already fixes; they appear only in the status ledger (§8).

---

## 3. Per-task semantic breakdown

All names below exist in the repo unless marked **(new)**. Targets are semantic
(files, classes, functions, fields), never line numbers.

### 3.1 Task 042 — isolate scratch ownership for the probe

**File:** `tests/dashboard_packages/theiss_measure_sources.py`
**Test file:** `tests/dashboard_packages/test_theiss_measure_sources.py`

**Code units to change**

| Unit | Responsibility |
|---|---|
| `_prepare_workspace(workspace: Path \| None) -> Path` | **Change of contract.** When `workspace is None`, keep `tempfile.mkdtemp(prefix="mkobi-measure-")` as today. When `workspace` is supplied, treat it as a **scratch parent only**: `workspace.mkdir(parents=True, exist_ok=True)`, then allocate a **fresh private child** with `tempfile.mkdtemp(prefix="mkobi-measure-", dir=workspace)` and **return the child**. The caller's own directory is never returned and never removed. This returned child is the reusable unit 043 imports. |
| `_remove_workspace(root: Path) -> CleanupState` | Unchanged in body (`shutil.rmtree(root, ignore_errors=True)` + COMPLETE/FAILED), but now it is only ever handed the private **child**, so recursion can only touch the child. Keep the return type and the FAILED semantics. |
| `measure_sources(...)` (public entry point) | Reorder the startup so all refusal checks happen **before** any scratch or report file exists; move definition loading **inside** the protected lifetime; keep the `try/finally` that removes only the child; keep "incomplete legacy run creates no report file" (`if report.outputs:`) and `report_complete(...)` semantics. |

**New helpers to add in the probe module** (pick clear names; the plan uses these):

| New unit | Responsibility |
|---|---|
| `_ensure_disjoint_roots(scratch_parent: Path \| None, output: Path, scope: str \| None, corpus: Corpus) -> None` | Refuse, with `MeasurementError` **before creating anything**: (a) a scratch parent resolving inside the source tree (scope root or any member parent); (b) a scratch parent that **is** the source tree, contains a member, or is contained by a member; (c) scratch and output roots that **overlap**. All comparisons on **resolved** paths (`Path.resolve()` on both sides) so a symlink alias is caught. |
| `_ensure_finite_startup(tolerances, deadline_s) -> None` | Raise `MeasurementError` when `deadline_s` or any `MeasurementTolerances` time bound is nonfinite (`math.isnan` / `math.isinf`) — complementing the existing `<= 0` check — before scratch/report creation. |
| `_ensure_unique_members(corpus: Corpus) -> None` | Raise `MeasurementError` when two members resolve to the same file (same path twice, or a symlink that resolves to a member). Check on `member.path.resolve()`. |
| Ownership helper (the mkdtemp-child allocator above) | Must be **module-level and importable** by 043. Keep `_prepare_workspace` public-enough to import; if the underscore is undesirable for cross-module reuse, expose a thin non-underscore alias in the same commit — but do not change the probe's own call sites' behaviour. |

**Changed private function**

| Unit | Responsibility |
|---|---|
| `MeasurementTolerances.__post_init__` | Extend to reject nonfinite `max_seconds`, `max_disk_bytes`, `max_rss_bytes` and negative-nonfinite `rss_baseline_bytes`. Currently only `<= 0` is rejected, so `nan`/`inf` slip through. |

**Inputs / outputs / invariants**

- Input: caller inventory, explicit `settings: ManagedBatchSettings`, probe-local
  `tolerances`, `output_dir`, optional `workspace` scratch **parent**, `deadline_s`.
- Output: unchanged `MeasurementReport` (sanitized numbers + state names only).
- Invariants: (I1) only the private child is removed — never the caller's
  directory; (I2) every refusal fires before scratch/report creation; (I3)
  resolved-alias comparison on all roots and members; (I4) source files are never
  opened for writing and their hashes are unchanged across every outcome; (I5) an
  incomplete run publishes nothing.

**Addendum for the spec-vs-test inversion (audit §4.6).** Three existing tests
assert the *old* destructive contract and must be **rewritten in the same commit**
to the new contract (production/behaviour is king; the test is wrong):
`test_disk_budget_stops_before_the_copy_exceeds_it` (asserts
`not workspace_for(tmp_path).exists()`), `test_temp_workspace_is_removed_and_sources_are_preserved`,
and `test_stopped_runs_leave_no_workspace_behind`. Their replacement asserts the
caller's directory **survives** and only a `mkobi-measure-*` child under it is gone.

---

### 3.2 Task 043 — worker-equivalent preparation measurement (no publication)

**New module:** `tests/dashboard_packages/theiss_prepare_capacity.py` **(new)**
**New test:** `tests/dashboard_packages/test_theiss_prepare_capacity.py` **(new)**

**Code units to add**

| New unit | Responsibility |
|---|---|
| `prepare_capacity(...) -> PrepareCapacityReport` **(new)** | The adapter entry point. Calls the production `prepare_batch` **once per complete inventory** and returns sanitized evidence. |
| `PrepareCapacityReport` **(new)** (frozen dataclass or Pydantic model with an `as_report() -> dict`) | The report value: state (complete/stopped), stop reason + typed code, per-member rows/bytes, merged graph rows, cumulative charge, compressed sizes, scratch/RSS/CPU/wall, ordered content digest. |
| Disposable-context builder **(new)** | Reuses the exact pattern of `tests/dashboard_packages/test_batch_preparation.py::batch_input`: `load_dashboard_package("theiss")` → `definition_fingerprints(definition)` → `DashboardPackageBinding(..., snapshot=definition, runtime_ids=DashboardPackageRuntimeIds(graphs={c.id: uuid4() for c in definition.charts}))` → `FrozenBatchContext(dashboard_id, uploader_id, binding, reset_epoch=0)` → `BatchAdmission(id=..., context=..., members=tuple(BatchMemberDeclaration(...)))` → `ExecutionClaim(batch_id=admission.id, generation=1, token=uuid4())`. **No DB, no queue.** |
| Stage-and-measure loop **(new)** | For each inventory member: create a `BatchStaging(<private child from 042>, admission.id)`, copy the bounded source into `staging.create_parent(declaration.original_reference)` (the file that `prepare_batch` reads at `package_batch.py:234`), compute the **compressed** size from `staging.resolve(...).stat().st_size` (the model carries no compressed surface — audit §4.1) and feed the ordered content digest, then call `prepare_batch(admission, claim, staging, settings, on_member_prepared=..., check_cancelled=...)`. |
| Cancellation hook **(new)** | A callable passed as `check_cancelled` that raises when the caller requests a cooperative stop (the production callback at `_Budget.check`); the adapter catches it and returns **stopped** evidence rather than propagating. |

**Fields read from `PreparedBatch` (all existing — do not add fields)**

- `PreparedBatch.intermediate_rows` / `intermediate_bytes` — the **cumulative**
  whole-run production charge, including the final global merge
  (`package_batch.py:348-349`). Use **these**, never the sum of member bytes.
- `PreparedBatch.members[i].preparation.expanded_bytes`,
  `.intermediate_bytes`, `.counts` (`BatchCounts`) — **per-member part** facts.
- `PreparedBatch.graphs[j].parts[k].rows` / `.bytes`
  (`PreparedGraphPart`) — **merged graph** facts.
- `PreparedBatch.counts` (`source_rows`, `eligible_rows`, `excluded_rows`,
  `aggregate_rows`), `incoming_dates`.

**Inputs / outputs / invariants**

- Input: caller inventory (paths), explicit `settings: ManagedBatchSettings`
  (all production charges), the 042 ownership helper, optional cooperative
  `check_cancelled`, an injected clock.
- Output: `PrepareCapacityReport` with state `complete` or `stopped`; **sanitized**
  (no host paths, no rows, no entity names).
- Invariants: (I1) `prepare_batch` is called **exactly once** per complete
  inventory — the merge is inside one call; (I2) ownership preconditions are met
  exactly: `claim.batch_id == admission.id` and `staging.root == staging.base /
  str(admission.id)`; (I3) one private `BatchStaging` root, itself inside 042's
  private child, written nowhere else; (I4) production `FILE_TOO_LARGE` refusals
  (aggregate rows, intermediate bytes) become **stopped** evidence, never an
  uncaught raise; (I5) source files and input hashes unchanged; (I6) no DB/queue/
  publication; importing the module must not drag
  `src/mkobi/services/file_processing.py` into the test import graph (host
  constraint, §7).

**Addendum (audit §4.1 — compressed sizes).** The task text says "capture
compressed sizes … while staging". `PreparedBatch` has no such field, so the
adapter computes them itself from the staged originals at staging time, mirroring
`package_batch.py:234`. The plan does **not** propose adding a field to
`PreparedBatch` (that would be a production change, forbidden here).

---

### 3.3 Task 044 — bounded sizing CLI

**New module:** `tests/dashboard_packages/theiss_sizing_cli.py` **(new)**
**New test:** `tests/dashboard_packages/test_theiss_sizing_cli.py` **(new)**
**Doc edit:** `docs/06-backend/testing.md`

**Code units to add**

| New unit | Responsibility |
|---|---|
| `SizingRunManifest` **(new)**, Pydantic v2, `model_config = ConfigDict(extra="forbid")` (closed), versioned | Carries: `schema_version`, `artifact_id`, `worker_image_digest`, `wheel_sha256`, the **ordered** relative input paths, per-input compressed size, per-input SHA-256, finite probe bounds and measurement settings. Field validators reject nonfinite bounds and duplicate resolved paths. |
| Approved-root resolver **(new)** | Resolve each manifest input **within** an approved read-only root; refuse path escape, `..`, absolute paths and symlink escapes (`Path(...).resolve().is_relative_to(approved_root.resolve())`). |
| Staging verifier **(new)** | While staging, compare each input's **size and SHA-256** to the manifest; refuse on mismatch before preparation. |
| Root guard **(new)** | Require the report root and the scratch root to be **outside** the approved read-only tree. Reuses the 042 disjointness discipline. |
| Adapter caller **(new)** | Invoke 043's `prepare_capacity(...)` from the CLI. |
| Atomic evidence writer **(new)** | Write sanitized evidence **atomically** (temp file + `os.replace`, same as `_publish` in the probe) into an **owned** output directory; record the ordered inventory digest and candidate identity. Persist **safe partial** evidence on a stop, never as approval. |
| `main() ` / `__main__` **(new)** | Exit codes: **0** complete, **1** stopped, **2** refused preflight. |

**Inputs / outputs / invariants**

- Input: the manifest (closed model), an approved read-only root, scratch parent,
  owned output dir.
- Output: one atomic sanitized evidence JSON; a process exit code in {0,1,2}.
- Invariants: (I1) a manifest mismatch (size, SHA-256, escape/symlink, duplicate)
  reaches **neither** preparation **nor** publication — refuse at preflight;
  (I2) exit codes are deterministic and stable across repeated runs on one input;
  (I3) hard runner stop leaves safe partial evidence, **not** approval; (I4)
  report/scratch roots never inside the input tree; (I5) offline — no DB/queue/
  network.

**Doc edit (the only shared file).** Add a sibling subsection under
`docs/06-backend/testing.md` → "Installed release acceptance is explicit"
(currently around line 520) documenting the **exact Linux invocation**: pinned
candidate worker runtime, `--network none`, read-only input mount, dedicated
quota-bounded scratch, hard memory and wall limits set **outside Python**, an
owned report dir, staging only the needed probe modules **outside the checkout**,
and an assertion that `mkobi` imports from the pinned image (not the checkout).
Document how the caller captures an outer timeout / OOM and cleans up **only**
the owned run. This subsection is the precedent set by the release-check recipe.

---

## 4. Test requirements — exact acceptance property per test

Tests are behaviour/integration and must prove the property, not that a helper was
called. Below, "AC" ties each test to the task's `acceptance_criteria`.

### 042 — `test_theiss_measure_sources.py`

| Test (new or rewritten) | Proves | AC |
|---|---|---|
| Caller-workspace survival, all three outcomes | Pre-populate the caller `workspace` with a **sentinel file**. Run a **success**, a **refusal** (truncated gzip), and a **setup exception** (monkeypatch `_run_inventory` to raise). Assert: sentinel bytes intact after all three; caller `workspace` still exists; **no** `mkobi-measure-*` child remains under it. Assert on the **filesystem**, never `mock.assert_called_*`. | AC1 |
| Source integrity across outcomes | Hash every input before/after success, refusal and setup exception (`probe.member_digest`); assert unchanged. | AC1 |
| Scratch inside the source tree refused | Pass `workspace` equal to a path inside `scope`/member parents, including a **resolved symlink alias**; assert `MeasurementError`; assert **no** scratch dir and **no** report file created. | AC1, AC2 |
| Overlapping scratch and output roots refused | Pass overlapping roots incl. resolved aliases; assert `MeasurementError` before anything is created. | AC1 |
| Nonfinite bounds rejected before work | `MeasurementTolerances(max_seconds=float("nan")/float("inf"), …)` and `deadline_s=float("inf")` → refusal; assert no scratch and no report file. | AC2 |
| Duplicate resolved members rejected before work | Same path twice **and** a symlink alias of one member → refusal before scratch. | AC2 |
| Rewritten ownership tests (3) | Replace the old "caller directory is removed" assertions with "caller directory survives; only the private child is gone". | AC2 |

**False-green traps to avoid (audit §5):** do not assert the cleanup helper was
called; do not pass a fresh-empty `workspace` (it must be **pre-populated**);
assert the private child by name prefix is absent.

### 043 — `test_theiss_prepare_capacity.py` (new)

| Test | Proves | AC |
|---|---|---|
| Two synthetic gzip members sharing an **exact** graph key | Evidence **distinguishes**: member-part rows (`PreparedMember…part.rows`), merged graph rows (`PreparedGraph…part.rows`), and the **cumulative** `PreparedBatch.intermediate_rows`/`intermediate_bytes`. Assert the cumulative charge **exceeds** the sum of member-part bytes (the merge contributes). | AC1 |
| Parquet charges reconcile to actual part sizes | `sum(p.stat().st_size for p in staging.root.rglob("*.parquet"))` equals the cumulative charge, **before** cleanup. | AC1 |
| Production refusals surface as stopped evidence | A `max_aggregate_rows` and a `max_intermediate_bytes` refusal each return **stopped** evidence (not raised) with typed `ErrorCode.FILE_TOO_LARGE`. | AC2 |
| Source integrity + cleanup | After a successful run and after an interrupted run (cooperative `check_cancelled` raising): source hashes unchanged, scratch child removed, no leftover. | AC2 |
| No DB/session, no publication | Assert nothing is written outside the owned scratch tree; assert no session/publication is opened. | AC2 |

**False-green traps (audit §5):** do not report `intermediate_bytes` from
`PreparedMember` only — demand the cumulative `PreparedBatch` value; keep
`test_batch_preparation.py` green unchanged (it is the production contract).

### 044 — `test_theiss_sizing_cli.py` (new)

| Test | Proves | AC |
|---|---|---|
| Successful synthetic run | Exit **0**; atomic sanitized evidence in the owned output dir; ordered inventory digest + candidate identity recorded. | AC1 |
| Manifest mismatch | Size or SHA-256 disagreement, or a path escaping the approved root (incl. symlink) → exit **2**/refused, and **neither preparation nor publication ran** (spy on 043's adapter — assert **not called**). | AC2 |
| Duplicate member | Refused at preflight. | AC2 |
| Hard runner stop | Outer timeout simulated → exit **1**; safe partial evidence persisted; **not** treated as approval. | AC2 |
| Deterministic status | Repeated runs on the same input give identical status/exit. | AC1 |

**False-green traps (audit §5):** a manifest-mismatch test that only checks the
exit code is false-green — it must prove the adapter was never invoked.

---

## 5. Verification commands

**Canonical in-container (required; Linux only):**

```powershell
# 042
.\Makefile.ps1 test-select tests/dashboard_packages/test_theiss_measure_sources.py -q --no-cov

# 043 (adapter + production-path regression)
.\Makefile.ps1 test-select tests/dashboard_packages/test_theiss_prepare_capacity.py tests/dashboard_packages/test_batch_preparation.py -q --no-cov

# 044 (CLI + adapter)
.\Makefile.ps1 test-select tests/dashboard_packages/test_theiss_sizing_cli.py tests/dashboard_packages/test_theiss_prepare_capacity.py -q --no-cov
```

**Host-side regression for 043 only** (the two modules do not reach
`file_processing.py`, so `libmagic` is not needed; verified green today):

```powershell
uv run pytest tests/dashboard_packages/test_batch_preparation.py -q --no-cov
```

Do **not** run `test_theiss_measure_sources.py` or `test_theiss_sizing_cli.py` on
the Windows host: the former fails on `getrusage` (21/30 red, verified), the
latter is POSIX-only by design.

**Per-task quality gates** additionally: `.\Makefile.ps1 lint` and
`.\Makefile.ps1 typecheck` for each Python change (report, do not fix, the
pre-existing mypy baseline — see §7).

**Coverage note.** `pyproject.toml` `addopts` sets `--cov-fail-under=65` but
**no `--cov=`**; only `Makefile.ps1 test-all` adds `--cov=src/mkobi`. So
`--cov-fail-under=65` is **inert** for `test`/`test-select`, and `--no-cov` in the
`tests_to_run` lists is **defensive** (it guarantees determinism if an operator
locally adds `--cov`) rather than load-bearing. Keep `--no-cov` exactly as the
tasks specify.

---

## 6. Constraints (repeat, binding)

- **No production code change** in `src/mkobi/**`. 042–044 create/adjust harness
  modules and tests only.
- **No new `scripts/` directory.** Harness modules live in
  `tests/dashboard_packages/`.
- English only; **no `print()`** (use `logging`); typed throughout (Pydantic v2 at
  boundaries, type hints everywhere).
- **No DB session, queue, network or publication** in 042–044.
- Do not weaken production contracts to make a test pass. If a test conflicts
  with behaviour, the test is wrong (e.g. the three 042 ownership assertions).
- Stay within the assigned task; report unrelated defects in the final message
  rather than fixing them.

---

## 7. Risks and gotchas (per task)

**042 — highest risk.**
- The defect is destructive: getting the ownership boundary wrong deletes real
  caller data. Always allocate a **child** (`tempfile.mkdtemp(dir=workspace)`) and
  remove **only the child**. Never `shutil.rmtree(workspace)`.
- **Failure ordering matters:** nonfinite bounds, duplicate members, and
  inside-tree/overlap refusals must fire **before** any scratch or report file is
  created (AC2).
- Resolved-alias comparison must use `.resolve()` on **both** roots and on the
  source tree and members; a symlink alias must be caught.
- Preserve "incomplete legacy run creates no report file" and `report_complete`
  semantics.
- The three existing deletion-assertion tests **must** be rewritten; that is part
  of the task, not a regression.
- `deadline_s <= 0` is checked today but `nan`/`inf` are not — extend.

**043.**
- Call `prepare_batch` **once** per complete inventory; the final merge only
  happens inside one call. Summing member bytes under-counts by the merge and
  would pass a weak assertion.
- Ownership preconditions are strict (`claim.batch_id == admission.id`;
  `staging.root == staging.base / str(admission.id)`). Use
  `BatchStaging(<042 child>, admission.id)` exactly.
- `PreparedBatch` carries **no** compressed size — compute from staged originals
  (mirror `package_batch.py:234`).
- Cumulative vs per-member accounting: report the **cumulative**
  `PreparedBatch.intermediate_rows`/`intermediate_bytes` as the production charge;
  `PreparedMember…intermediate_bytes` is the member part only
  (`test_batch_preparation.py:162-166` already proves they differ).
- Keep the module free of DB/queue/publication; do not let its import graph reach
  `src/mkobi/services/file_processing.py` (else the host regression fails to
  collect).

**044.**
- Exit-code contract is exact: `0` complete, `1` stopped, `2` refused preflight.
  Never conflate "stopped" with "failed".
- The manifest must be a **closed** Pydantic model (`extra="forbid"`) with finite
  bounds; reject nonfinite/duplicate before any work.
- Resolve each input within the approved read-only root and compare **size +
  SHA-256 during staging**; refuse symlink escapes.
- Hard memory/wall/quota limits belong **outside Python** (the container runner),
  not inside the tool; the tool reports failure if isolation/bounds cannot be
  established.
- The Linux recipe must pin the worker runtime, `--network none`, read-only input,
  quota-bounded scratch, and an owned report dir; assert `mkobi` imports from the
  pinned image.
- **POSIX-only** — never exercise the CLI on the Windows host.

**Windows-host limitations (all tasks).**
- `resource.getrusage` is unavailable on Windows: `test_theiss_measure_sources.py`
  is **21/30 red** on the host (`theiss_measure_sources.py:431`). In-container only.
- 044's CLI and `/proc/self/status` RSS reads are POSIX-only.
- Modules whose import graph reaches `file_processing.py` fail to collect on the
  host (`libmagic`). 043's modules must avoid that graph.

**Coverage interaction.** As in §5, the coverage floor is inert for
`test`/`test-select`; keep `--no-cov` per the tasks.

**Pre-existing baseline (do not fix here).** `.\Makefile.ps1 typecheck` has a
known mypy baseline at HEAD (12 errors across `batch_staging.py`,
`managed_dashboard_guard.py`, `dashboard_package_service.py`, `data_worker.py`,
`ingestion_batch_worker.py` — recorded in plan 28). Report it to the Validator;
do not fix it in this workstream.

**Temptation to weaken production contracts.** The 042 test inversion and any
urge to add a `compressed_bytes` field to `PreparedBatch` are both cases where the
correct action is to keep production/behaviour intact and adjust the harness/test.

---

## 8. Status ledger

| id | title | gate | status | commit | notes |
|---|---|---|---|---|---|
| 042 | Isolate scratch ownership for Theiss capacity probes | — | pending | — | Startable now. One commit: probe + test (incl. 3 rewritten ownership tests). |
| 043 | Measure the exact worker preparation path without publication | internal dep 042 | pending | — | Blocked until 042 accepted. Creates two new files; imports 042's ownership helper. |
| 044 | Expose the worker sizing run through a bounded CLI | internal dep 043 | pending | — | Blocked until 043 accepted. Creates two new files + edits `docs/06-backend/testing.md`. |
| 045 | Verify candidate offline wheel | **`G-B07`** | blocked | — | External (Codex) authorization missing; no candidate/wheelhouse/pinned images in repo. |
| 046 | Verify B07 API/worker parity | `045` + **`G-B07`** | blocked | — | Needs 045 report + operator glue for `wheel_sha256s`/`manifest_sha256`. |
| 047 | Measure Theiss sizing inventory | `044` + **`G-INSTALLED`** | blocked | — | Also needs the authorized 35-file inventory (absent locally). |
| 028 | Apply approved import bounds | **`G-SIZING`** | blocked | — | Override file absent; must not be invented. Owned by plan 29. |

Fill `commit` and `notes` during execution. The Implementor records evidence
under `.ai/tmp/theiss-b07/<candidate-id>/` for local runs (not created yet; 042–044
use synthetic data and need no candidate subtree).

---

## 9. Agent assignment

- **Implementor** — one, **serial**, 042 → 043 → 044. Per repo rule, only one
  implementor at a time and no background agents; resume the same session between
  tasks. Each task is one commit plus the task move.
- **Auditor** — already used (`.ai/tmp/audit-042-044.md`); no further audit
  required.
- **Validator** — one, **after 044** lands, over the whole 042–044 chain (files,
  tests, the doc edit, the exit-code contract, the ownership fix). This is the
  workstream acceptance gate.
- **Researcher** — **none needed.** The audit found no open design question: the
  `prepare_batch` contract is fully readable, the disposable-context pattern
  already exists in `test_batch_preparation.py`, and the ownership fix is a
  standard `mkdtemp` child. I do **not** disagree with the audit on this: there is
  exactly one place I would consider a held-for-Tech-Lead decision rather than
  research — whether 043's per-member Python-loop-plus-copy staging faithfully
  models the worker's own staging (see the design risk below). That is a scope
  judgement for the Tech Lead, not a research task.

**Design risk for the Tech Lead to decide before 044 implementation (not before
042):** 043's adapter stages each member with its **own** `BatchStaging` root and
copies the source into `originals/<id>.<ext>` before calling `prepare_batch`. The
production worker stages all members of a batch into **one** `BatchStaging` root
**before** the single `prepare_batch` call and charges compressed sizes as it
receives them. If the sizing evidence must be byte-for-byte faithful to the
worker's staging/charge ordering (including disk head-room at staging time, before
preparation begins), the adapter should stage **all** members first, then call
`prepare_batch` once — the same shape as `batch_input` in
`test_batch_preparation.py`, which stages every member before the call. The audit
reads 043's "one private `BatchStaging` root" as consistent with either shape; the
Tech Lead should confirm which shape the sizing numbers must reflect, because it
changes whether the reported scratch high-water covers originals+intermediates at
their true peak. Everything else in 043 is unambiguous.

Signed: Planner, 2026-11-08 13:26:19 UTC

---

## Tech Lead decision (2026-11-08) — 043 staging shape

**Decision: stage all members first into ONE private `BatchStaging` root, then call
`prepare_batch` exactly once per complete inventory.** Rationale:

1. The task text is explicit: "Stage bounded copies into one private `BatchStaging`
   root" and "Call `prepare_batch` once per complete inventory." A per-member root
   contradicts the first sentence; a per-member call contradicts the second.
2. Production fidelity is the purpose of the task. The worker stages every member of
   the batch into one root before the single preparation call, so the reported
   scratch high-water must include originals and intermediates at their true peak.
   A one-at-a-time shape would understate disk pressure and invalidate the sizing
   evidence used for `G-SIZING`.
3. The `batch_input` pattern in `test_batch_preparation.py` already stages every
   member before the call, so the adapter follows an existing, tested shape.

Constraint for the Implementor: the ordered content digest and compressed sizes are
captured while staging, before `prepare_batch` runs; cancellation is checked during
staging and at the production callback; only the owned child is removed.

Signed: Tech Lead, 2026-11-08
