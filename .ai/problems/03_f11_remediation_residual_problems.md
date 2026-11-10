---
id: f11-remediation-residual-problems
domain: quality
tags:
  - theiss
  - remediation
  - quality-gates
  - verification
  - residual-risk
related:
  - ../plans/codex/theiss-roadmap.md
  - ../plans/codex/29-theiss-b07-sizing-gate.md
  - ../plans/_code-context/theiss-post-implementation-audit-2026-11-08.md
  - 02_theiss_dashboard_design_v2_spec.md
---

# Residual problems after the F11 remediation batch

## Purpose

Record the problems that remain after the remediation batch for audit findings F1–F11
(tasks 030–041) landed, together with the evidence for each, its severity, its owner and
the recommended action. This document reports verified state; it does not claim the
repository is problem-free and it does not restate the fixed defects as open work.

Date: 2026-11-08. Branch `feat/react`. Batch range: `5ea9c771` … `dd933a87`.

Evidence base:

- Batch ledger with per-wave commits and acceptance evidence. Read it with
  `git show f66292a9:.ai/plans/28-f11-remediation-batch-execution.md`.
- [Independent validation report](../tmp/validation-batch-028-041.md) (read-only
  Validator gate: per-task verdicts, full-suite runs, baseline comparison).
- [Original audit](../plans/_code-context/theiss-post-implementation-audit-2026-11-08.md)
  (findings F1–F11).

Severity scale: **S1** blocks a release gate or can hide a defect; **S2** material
evidence or correctness gap that must close before the next gate; **S3**
maintainability or proof-depth risk; **S4** hygiene, environment constraint or
informational.

## Closed by the batch (for traceability)

| Finding | Problem | Commit |
|---|---|---|
| F1 | Release wheel contained zero packages (`namespaces = false`) | `3b11a0ac` |
| F2 | Every nonempty PDF export rejected by pdfmake (`{content}` page node) | `d7226916` |
| F3 | Unmeasured title/context and `noWrap` captions changed page geometry | `eadeef3b` |
| F4 | Live probe applied by name, waited for overlap on a fresh target, never verified the CSV digest | `4bc7dfb1` |
| F5 | Budget isolation reused one origin; option pages were not validated | `0935d673`, `b8c8871d` |
| F6 | Installed-release check depended on network access | `82a4f780` |
| F7 | 2,744-line controller mixed orchestration with pure observation policy | `0f326e6d` |
| F8 | Four docs stated RFC 7807 as the current contract | `5ea9c771`, `dd933a87` |
| F9 | Screen figure typography raised to 17 px to satisfy the PDF floor | `9a693f04` |
| F10 | Installed verifier omitted API/worker role parity | `ed599f18` |
| F11 | Real HTTPX transport exceptions escaped the probe adapter | `c713f24b` |

Two Validator warnings were also closed: the inert `@vitest-environment` directive
(`0a9e3b0b`) and the wheel member count stated as a contract (`e94090cf`).

## Open problems

### P-01 · `typecheck` is red at HEAD with 12 pre-existing mypy errors — S1 — **RESOLVED**

**Resolved** by 048–052 (`3543441b`, `ea5797a5`, `a22ce80a`, `3667e88b`, `691eee36`):
`.\Makefile.ps1 typecheck` now reports **0 errors in 144 source files**. Task 049 required
a re-validation because the first fix (`db.execute(...).scalar_one_or_none()`) broke 13
tests that use `AsyncMock(spec=AsyncSession)`; the accepted shape is an explicitly
annotated `await db.scalar(...)` local (`09e40374`), which keeps the type contract without
changing runtime behaviour.

`.\Makefile.ps1 typecheck` fails on the whole tree, so the gate cannot certify any
change, including this batch. The same 12 errors exist at the batch baseline
`d3eebfe8` and were reproduced with `--no-incremental`, so they are not a regression.

Affected modules reported by the gate: `src/mkobi/utils/batch_staging.py`,
`src/mkobi/services/managed_dashboard_guard.py`,
`src/mkobi/services/dashboard_package_service.py`, `src/mkobi/workers/data_worker.py`,
`src/mkobi/workers/ingestion_batch_worker.py`.

Impact: a red gate trains reviewers to ignore it; new type errors will not be noticed.
Recommended action: one dedicated, behaviour-preserving typing task (or a small series)
per module, with no feature work bundled. Do not lower mypy strictness to make it green.

### P-02 · Three pre-existing Python test failures — S2 — **RESOLVED**

**Resolved** by 053 (`61b12c8a`, the wiring test now wraps a real lazy `AsyncEngine`) and
054 (`e5ac79ff`, `readable` projects `Dashboard.config` by id instead of loading the entity
and its `selectin` relationships). Both aggregate-read tests pass alone and together with
`test_db_pool.py` in both file orders; the guarded read drops from 14 statements to 2.

Full suite result: **3 failed, 2675 passed, 1 deselected** (978 s). All three reproduce
from the baseline tree, and the batch does not touch the involved modules.

| Test | Failure | Nature |
|---|---|---|
| `tests/test_aggregated_read_path.py::TestAggregateReadStatementCount::test_read_does_not_cascade_into_dashboard_relationships` | `assert 2 == 0` (`FROM dashboard_access` still selected) | fails only when run together with `test_db_pool.py` |
| `...::test_read_all_graphs_does_not_cascade` | same assertion | same |
| `tests/test_db_pool.py::TestApplicationPoolWiring::test_get_async_engine_wires_settings_into_kwargs` | `AttributeError: '_RecordingEngine' object has no attribute 'sync_engine'` at `src/mkobi/db/session.py:195` | deterministic pre-existing failure |

Impact: the suite cannot be used as a clean regression signal, and the statement-count
tests are order-sensitive, which hides real N+1 regressions. Recommended action:
fix `test_db_pool.py` first (production contract vs. fake engine), then make the
aggregated-read tests order-independent (isolate the engine/pool fixture or assert on
the statement log of the single request).

### P-03 · Frontend full-suite flakes — S3 — **PARTIALLY RESOLVED**

**Named case resolved** by 055 (`7209db3b`, `b7021bd4`): the pagination case now
synchronises on request shape, passes 5/5 isolated runs and 101 tests pass with
`ManagedDashboardFilters.test.tsx`. The remaining full-suite timeouts under host
contention and the sibling flakes are tracked by task 068
(`068-stabilize-dashboard-candidate-integration.yaml`); P-03 must not be closed on 055
alone.

`ManagedDashboardView.test.tsx` (candidate pagination beyond 200) and, in one run,
`ManagedDashboardFilters.test.tsx` fail under full-suite load and pass in isolation.
Neither file is touched by the batch.

Impact: CI signal is unstable; real failures can be dismissed as flakes. Recommended
action: de-flake the pagination case (avoid wall-clock/load dependence, tighten the
query mock), then re-run the full suite twice to confirm stability.

### P-04 · The green installed-release run has never been executed — S2

Task 035 made the check offline and explicit, but the only executed evidence is the
bounded preflight refusal (exit 2, naming the first missing lock wheel) plus
deterministic identity/report tests. No complete wheelhouse exists on this host, so a
successful build → install → isolated probe has not run here. This is the input to
`G-INSTALLED` and to task 045.

Impact: the packaging fix (F1) is proven by wheel membership, but the end-to-end
installed contract is not yet proven with a real candidate. Recommended action: task
045 under `G-B07`, using an operator-supplied lock-verified wheelhouse; record the
artifact identity and keep `G-INSTALLED` blocked until it passes.

**Status 2026-11-09:** the harness is now gate-ready. 065 (`8dbec3c2`) emits the
versioned `mkobi.installed-release-evidence/v1` document; 066 (`382714aa`) proves the
cross-role staging handshake; 067 (`9bbf5fff`, `5eb1af66`) refuses an incomplete or
mismatched candidate before Docker and routes credentials through a `0600` env file.
The green run itself still requires the Codex-authorized `G-B07` candidate, wheelhouse
and pinned images (tasks 045/046).

### P-05 · The `httpx.RequestError` adapter clause is not mutation-proven — S3 — **RESOLVED**

**Resolved** by 056 (`e0f48886`): the new test drives `_HttpxTransport.fetch` directly
through a real `httpx.Client` with a `MockTransport` raising `httpx.ConnectError` and
`httpx.ReadTimeout`. Removing the concrete adapter clause makes the test fail; the
probe-level fallback is no longer the only guard.

Task 041 normalizes failures at two levels: `_HttpxTransport.fetch`
(`except (httpx.RequestError, OSError)`) and re-normalization inside `_request`.
Removing the concrete adapter clause alone leaves the tests green because `_request`
catches everything, so the clause is defence-in-depth without an independent proof.

Impact: a future refactor of `_request` could silently drop the only real guard.
Recommended action: either add a test that exercises `_HttpxTransport.fetch` directly
with a real HTTPX error class, or remove the redundant clause and keep a single,
tested normalization point.

### P-06 · The live probe does not cover the `.zip` upload member name (D2-0) — S2 — **RESOLVED**

**Resolved as verification** by 057 (`6671ba40`). The product contract is confirmed and
pinned: `.csv` and `.csv.gz` remain the only admitted kinds; a `.zip` name or an
unsupported kind is refused with `422`, `application/problem+json`,
`code=VALIDATION_ERROR` and an `errors` array, with no durable
`IngestionBatch`/`IngestionBatchMember` row. The live probe now submits the refusal case
before the valid fixture and stops on unexpected acceptance.

The probe uploads a `.csv` member name. The known D2-0 defect concerns `.zip`
upload-name admission and is not exercised by any probe test. Task 041 fixed
transport normalization only and must not be read as closing D2-0.

Impact: a regression in archive-name admission would pass the live probe. Recommended
action: decide the product behaviour for `.zip` member names, then add a probe case
that submits the archive under that name and asserts the structured refusal or
acceptance.

### P-07 · `-m 'not release'` is global and easy to break — S3

Task 035 put the release-marker exclusion into project-wide `addopts`. It currently
matches exactly one `@pytest.mark.release` test. A second real-artifact test added
without the marker would silently run in the default selection and reintroduce a
network or build dependency.

Impact: latent, not current. Recommended action: keep the one-test invariant visible in
`docs/06-backend/testing.md` (done) and add a cheap meta-test asserting that every test
touching a real build/install carries the marker.

**Status 2026-11-08:** accepted with no action by plan 31 — the opt-in selection contract
and the existing gate evidence are sufficient; the invariant stays documented.

### P-08 · Host `libmagic` is absent, so Python proof runs are container-only — S3

A host `uv run pytest` cannot collect any module whose import graph reaches
`src/mkobi/services/file_processing.py`. The packaging and probe harnesses are
therefore only runnable through the `mkobi-test` container.

Impact: developer ergonomics and CI parity; a host-only run gives false confidence.
The capacity probe has a second, unrelated host limitation: its tests call
`resource.getrusage`, which is unavailable on Windows, so 21 of 30 fail natively. The
whole sizing workstream is therefore container-only on this machine.
Recommended action: document the constraint where it already is, and keep the
`.\Makefile.ps1 test-select` path as the only supported invocation for those modules.

**Status 2026-11-08:** accepted as the supported proof boundary and documented by 058;
the installed-release harness is explicitly a Linux-shell/container path.

### P-09 · The installed-release harness hard-codes `/bin/bash` — S3

`theiss_installed_release_check.py` builds and probes through POSIX shell scripts, so
three tests cannot run on the Windows host even when the rest of the module can.

Impact: the harness is container-only on this machine, which compounds P-04.
Recommended action: keep it container-only (acceptable), or parameterize the shell so
the deterministic subset runs natively.

**Status 2026-11-08:** accepted as the supported boundary and documented by 058.

### P-10 · Stale task path reference in `docs/06-backend/testing.md` — S4 — **RESOLVED**

**Resolved** by 058 (`d8bdc78c`): the reference now names the live
`.ai/tasks/todo/028-apply-approved-import-bounds.yaml` and links the sizing gate plan.

The document points at `.ai/tasks/todo/028-apply-approved-import-bounds.md`; the live
file is `.yaml` and the `.md` was removed in the conversion. The docs pass
deliberately did not edit `.ai/` ownership.

Impact: a dead link for the next reader. Recommended action: update the reference to
the `.yaml` path in a docs-only commit.

### P-11 · Pre-existing broken relative links in `docs/07-frontend/architecture.md` — S4 — **RESOLVED**

**Resolved** by 058 (`d8bdc78c`): the three `../../` prefixes are corrected to `../` and
all local links in the edited documents resolve.

`../../01-auth/...`, `../../03-processing/...` and `../../00-overview/...` do not
resolve from `docs/07-frontend/`. Confirmed at HEAD and unrelated to the batch.

Impact: navigation only. Recommended action: fix the relative prefixes in a docs-only
commit.

### P-12 · Blocked gates, not defects — S1 (status)

| Task | Gate | What is missing |
|---|---|---|
| 028 | `G-SIZING` | Approved bounds manifest with exact settings, measured headroom and an owned override path |
| 045 | `G-B07` | Approved candidate commit, artifact ID, platform, pinned images, wheelhouse source |
| 046 | 045 | Passing wheel evidence from 045 |
| 047 | 044 + `G-INSTALLED` | Bounded sizing CLI plus a passing installed gate |

These are external authorizations owned by Codex. No implementation can substitute for
them, and inventing values would create an unapproved deployment identity. The
implementable part of the sizing workstream is 042 → 043 → 044.

**Status 2026-11-09:** the internal prerequisites are delivered — 042–044 (sizing
harness), 061–064 (manifest binding, evidence ownership, cleanup gating, wall/scratch
envelope) and 065–067 (JSON wheel evidence, cross-role staging, candidate parity
command). What remains for each gate is only the external authorization and the real
candidate/inventory inputs listed above.

## Problems the sizing workstream exists to fix

Tasks 042–044 address defects that make the current capacity evidence unsound:

1. **Recursive scratch cleanup** — `theiss_measure_sources.py` accepts a caller-owned
   scratch directory and removes it recursively on exit, so a caller's files can be
   destroyed (042).
2. **Wrong charge model** — the legacy probe sums per-file groups and estimates
   intermediate bytes in memory, while the worker charges actual cumulative Parquet
   writes and aggregate rows from member parts plus the final merge (043).
3. **Unbounded, unverifiable runs** — there is no manifest-validated, quota-bounded,
   offline way to execute the real 35-member inventory (044, 047).

## Definition of done for this report

Status at 2026-11-08: `typecheck` is green; P-02, P-05, P-06, P-10 and P-11 are closed;
P-03 is partially closed with the sibling flakes owned by task 068; P-04 and P-12 remain
bound to the Codex gates (`G-B07`, `G-INSTALLED`, `G-SIZING`).

This report can be closed when:

- `.\Makefile.ps1 typecheck` is green, or the residual errors are explicitly accepted
  with a dated decision and an owner.
- The full Python suite and the full frontend suite pass deterministically twice in a
  row on a clean checkout.
- The installed release gate has a passing report for the pinned candidate (045), and
  the role comparison consumes it (046).
- The `.zip` member-name behaviour is decided and covered by a probe test.
- 042–044 are accepted and the 35-member sizing run (047) has produced evidence, or
  typed stop evidence, for `G-SIZING`.

Signed: Tech Lead, 2026-11-08
