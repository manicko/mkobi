# Plan 33 — Theiss runtime-gate follow-up batch (tasks 060 → 068)

Owner: Planner (this document). The Implementor makes every code commit; this
roadmap sequences and sharpens 060–068 and records their external block.
Authoritative findings: `.ai/plans/32-theiss-runtime-gate-followups.md`.
Premises-verified audit: `.ai/tmp/audit-060-068.md` (Signed: Auditor,
2026-11-08T20:34:49Z). Task YAML files under `.ai/tasks/todo/` are the SSOT; this
roadmap adds no requirement and rewrites no task file.

Reviewed candidate: `feat/react`, HEAD `4d40c802` (working tree dirty in
`.ai/**` + `AGENTS.md` only, from other agents).

---

## 0. Rules for this batch

- **One Implementor at a time**, strict serial, one commit per task (harness/test
  module(s) + the task's own doc edit where listed) plus the task move
  `todo/*.yaml` → `done/*_DONE.yaml`. No `git add -A/.`; no reset/checkout/
  restore; no history rewrite; no push unless Codex asks.
- Python harness tasks (061–064, 065–067) run **in-container** via
  `.\Makefile.ps1 test-select …` — the Windows host cannot run them (POSIX-only
  harness, `libmagic`).
- 068 runs **host-native** (frontend), 060 is configuration + host-test defaults.
- Constraints (non-negotiable): no production code change in `src/mkobi/**` or
  `frontend/src/features/dashboards/**` (068 is test-only); no new `scripts/`
  directory — harness modules stay in `tests/dashboard_packages/`; English only;
  no `print()` (use `logging.getLogger(__name__)`); typed throughout (Pydantic v2
  at boundaries, type hints everywhere); default test selection stays **offline
  and network-free**.
- Never distort production code to make a test pass (project rule 2).

---

## 1. Objective and scope

**Done** for this batch means four independent outcomes, none of which touches
production behaviour:

1. **A manifest-bound, quota-bounded, fail-closed sizing harness (061–064).**
   The adapter copies the inventory in bounded chunks and charges both compressed
   caps *before* writing; the staged bytes are reconciled to the manifest
   *before* `prepare_batch`; a same-size replacement or a growing/unreadable
   source stops the run; the CLI reserves a private run directory *before* it
   writes anything; a run may only report `complete`/exit `0` when preparation
   succeeded, the staged inventory reconciles and scratch cleanup succeeded; and
   the approved CPU/memory/disk/wall envelope is enforced (deadline used by the
   entry point, outer hard timeout derived from the same bound, a quota-bounded
   scratch mount) with a typed resource stop — fail-closed when a bound is
   absent.
2. **A machine-readable installed-wheel report and a provable cross-role staging
   handshake wired into one operator command (065–067).** `run_release_check`
   emits a versioned JSON identity on stdout (logs on stderr); the two disposable
   role containers share one explicitly owned staging volume and prove a real
   handoff with one run ID and a bounded random challenge; and one operator
   command reads the accepted 065 report plus the explicit G-B07 candidate
   manifest, validates every candidate fact *before* Docker starts, binds the
   roles to the exact owned DB/network, and carries credentials without leaking
   them into argv/reports/logs.
3. **Deterministic dashboard candidate tests (068).** The five named failures
   (beyond-200 timeout, missed audience option, two reserved-name timeouts, the
   deferred select-all-on-Clear timeout, and the V2 calendar case) pass twice with
   one worker and no retries, with production code and timeout budgets unchanged.
4. **Dev/test Postgres host ports moved off 5432/5434 (060).** Dev publishes
   `127.0.0.1:${DEV_DB_HOST_PORT:-15432}:5432`; test publishes
   `${TEST_DB_HOST_PORT:-15434}:5432`; host-native pytest resolves `15434` by
   default and honours `TEST_DB_HOST_PORT` when `DATABASE__PORT` is absent;
   container-internal connections stay on `5432`; the production DB stays
   unpublished.

Out of scope: 045/046/047/028 and `G-INSTALLED`/`G-B07` (externally blocked; see
§8) and any change to production `src/mkobi/**` / dashboard production code.

---

## 2. Order and dependencies

DAG (edges from task `depends_on`/`blocked_by`):

```
Startable now:   060   061   065   068
062 ← 061
066 ← 065          (also depends_on 039, delivered)
063 ← 062
067 ← 066
064 ← 063
```

**Shared files that force serialisation (one Implementor):**

| Shared file | Tasks | Consequence |
|---|---|---|
| `tests/dashboard_packages/theiss_sizing_cli.py` | 061, 062, 063, 064 | 061→062→063→064 strictly serial |
| `tests/dashboard_packages/theiss_prepare_capacity.py` | 061, 063 | follows the sizing CLI order |
| `tests/dashboard_packages/theiss_installed_release_check.py` | 065, 066, 067 | 065→066→067 strictly serial |
| `docs/06-backend/testing.md` | 060, 064, 065, 067 | serialise doc edits across chains |
| `frontend/src/features/dashboards/__tests__/ManagedDashboardView.test.tsx` | 068 | independent (one file) |

**Wave order (single Implementor):** `068 → 060 → 061 → 062 → 063 → 064 → 065
→ 066 → 067`. Rationale: 068 and 060 are fully independent of both chains, so
they lead; the sizing chain (061–064) is done before the installed chain
(065–067) so the two shared-file chains never interleave, and `docs/06-backend/
testing.md` edits land once per wave. 065 could be interleaved after 061 to keep
both chain heads moving, but with one Implementor that only reorders waves
without gaining parallelism — keep the linear order.

Recreate **no** running project for 060 (see §5). The running `mkobi` dev stack
(`mkobi-db-1` on `127.0.0.1:5432`) and `mkobi-test` stack stay untouched until a
separately authorized operational step.

---

## 3. Per-task semantic breakdown

### 060 — Move Compose PostgreSQL host bindings off the common ports
*Type: configuration + host-test defaults. Files:* `docker/docker-compose.override.yml`,
`docker/docker-compose.test.yml`, `.env.example`, `tests/conftest.py`,
`docs/11-guides/docker.md`, `docs/10-deployment/deployment.md`,
`docs/06-backend/testing.md`.

- **Dev DB bind (override `db.ports`).** Change `"127.0.0.1:5432:5432"` →
  `"127.0.0.1:${DEV_DB_HOST_PORT:-15432}:5432"`. Keep the loopback-only comment
  and the `127.0.0.1` prefix. `DEV_DB_HOST_PORT` is **new**.
- **Test DB bind (`docker-compose.test.yml` `test-db.ports`).** Keep the existing
  `${TEST_DB_HOST_PORT:-…}` mechanism; change only the **default** `5434` →
  `15434`. `TEST_DB_HOST_PORT` already exists and is documented — this is a
  default bump, not a new name.
- **Host-native pytest default (`tests/conftest.py::_apply_test_environment`).**
  Replace `os.environ.setdefault("DATABASE__PORT", "5434")` with a resolver that:
  (a) preserves an explicit `DATABASE__PORT`; (b) else uses `TEST_DB_HOST_PORT`
  when the shell exports it; (c) else defaults to `15434`. Compose-internal
  service values (which set `DATABASE__PORT=5432` directly) are untouched because
  they are set before conftest runs and the resolver never overrides a set value.
- **Align other host-only test defaults and active runbooks.** Search `5432`,
  `5434`, `TEST_DB_HOST_PORT` across `tests/**` and `docs/**`. Update the
  `setdefault("DATABASE__PORT","5434")` repeats in `tests/test_dev_seeders.py`,
  `tests/test_starter.py`, `tests/test_starter_recreate_lock.py`,
  `tests/test_static_bundle.py`, and the hard-coded `localhost:5434` URLs in
  `tests/test_db_pool.py`, `tests/test_starter.py`,
  `tests/test_starter_recreate_lock.py`. Keep genuine standalone/internal examples
  (e.g. `test_data_worker.py`'s `db:5432` containment string,
  `test_rq_worker.py`'s explicit `5432`) at `5432`. Do **not** edit the protected
  agent-rule docs `.ai/context/commands.md` or `.kilo/rules/commands.md` (not in
  the task file list — separate decision).
- **Docs.** `.env.example` documents `DEV_DB_HOST_PORT` (dev, read from `.env`)
  vs `TEST_DB_HOST_PORT` (test, shell-exported, no `--env-file`); docker.md /
  deployment.md / testing.md carry the new host connection strings and a
  **port-only service recreation that preserves volumes**.
- **Invariant.** Container-internal Postgres stays `5432` everywhere; the
  production `db` block stays unpublished. Verification uses a **disposable
  Compose project only**.

### 061 — Bind the sizing manifest to the bytes the worker prepares
*Type: harness. Files:* `theiss_prepare_capacity.py`, `theiss_sizing_cli.py`, both
test modules. **No production code touched.**

- **New/changed:** pass validated ordered manifest expectations into
  `prepare_capacity` (a new input — e.g. the ordered `(compressed_bytes, sha256)`
  tuples derived from the appended manifest); `_stage` copies and hashes in
  **bounded chunks** (reuse `HASH_CHUNK_BYTES` semantics), enforcing per-member
  `settings.max_member_compressed_bytes` and cumulative
  `settings.max_total_compressed_bytes` **before writing each chunk** and calling
  `check_cancelled` while copying. This replaces the unbounded
  `shutil.copyfile` + post-hoc `member_digest`.
- **Reconcile before `prepare_batch`:** compare each staged `(size, digest)` to
  the approved entry and to `manifest.max_member_bytes`; a mismatch, a short, a
  growing or an unreadable source returns a **typed sanitized refusal** (extend
  `CapacityStop` / `Refusal` as needed — mark new members) and stops **before**
  `prepare_batch`; partial staged files are removed and originals preserved.
- **Two distinct digests, preserved:** the **path-aware authorization digest**
  (CLI `_ordered_digest`, includes `path`) stays; add a **separately named
  ordered-contents digest** computed from the same `size:sha256` representation on
  **both** sides (adapter `_inventory_digest`) and cross-check them.
- **Invariants:** the production `prepare_batch` call is unchanged; valid
  synthetic inputs still reach it; evidence reconciles actual staged bytes with
  the manifest.

### 062 — Reserve a private sizing evidence directory before writing
*Type: harness. Files:* `theiss_sizing_cli.py`, its test module.

- **Order:** validate root containment/overlap (`ensure_owned_roots` semantics)
  **before** `load_manifest`; a malformed manifest must no longer be reachable
  before root checks.
- **Reservation:** atomically reserve a **fresh private run directory** under the
  approved report parent (exclusive `mkdir` / create-exclusive, not
  `mkdir(exist_ok=True)`), expose a **safe relative run identifier** to the
  caller, and keep the run's **started and terminal artifacts inside that owned
  directory**.
- **Refusal evidence only after reservation:** write `*-evidence.json` only once
  ownership succeeded; on a reservation failure emit **log + exit status only**,
  never a file into a caller-owned/occupied directory. Never overwrite preexisting
  evidence, sources or scratch.
- **Invariants:** `_atomic_write`'s temp+replace atomicity is retained; a
  concurrent run cannot replace another run's output; symlink aliases are
  resolved (not string-compared); stable exit contract under the owned run dir.

### 063 — Require successful scratch cleanup for sizing completion
*Type: harness. Files:* `theiss_prepare_capacity.py`, `theiss_sizing_cli.py`,
both test modules.

- **Cleanup lifetime:** move **all** post-allocation setup inside the owned
  scratch cleanup lifetime in `prepare_capacity` — `disposable_context`,
  `BatchStaging(scratch, admission.id)` and the `try` must be covered by the
  `finally: _remove_scratch(scratch)`, so a setup exception cannot leak the
  private child.
- **Typed stopped report on cleanup failure:** when `cleanup` is
  `CleanupState.FAILED`, return a typed stopped report (including after a
  successful `prepare_batch`); preserve sanitized partial metrics and the original
  stop reason where available.
- **CLI gate:** `complete`/exit `0` requires **complete preparation + reconciled
  inventory + successful cleanup**. The CLI's current
  `report.state is CapacityState.COMPLETE` must additionally test the cleanup and
  reconciliation facts.
- **Invariants:** caller-owned paths remain intact; injected setup failure removes
  the private child; injected cleanup failure yields stopped evidence + nonzero
  exit even after preparation succeeds.

### 064 — Enforce the approved isolation envelope for a sizing run
*Type: harness + docs. Files:* `theiss_sizing_cli.py`, its test module,
`docs/06-backend/testing.md`. **Research: yes** (current Docker/cgroup-v2
resource-limit best practice) — see §9.

- **Cooperative deadline:** read `SizingRunManifest.max_elapsed_seconds` (currently
  validated but never read) and enforce it in **preflight, staging and the
  production callback** via the `check_cancelled` hook. The documented **outer
  hard timeout** must be **derived from the same approved bound** (not a
  hand-written `timeout --signal=KILL 3600`).
- **Envelope preflight (fail-closed):** require explicit CPU quota, memory+swap
  cap, wall deadline and scratch quota before a real run; a helper/parser flag set
  is **new**; a real run with a missing bound fails closed with a typed resource
  stop.
- **Dedicated scratch mount:** the recipe must use a **quota-bounded scratch
  mount** with verified capacity (a finite tmpfs satisfies the synthetic proof);
  the writable evidence location is separate. Pinned worker image, no network,
  read-only inputs.
- **Termination distinction:** keep cooperative (tool exit `1`) vs hard
  (`timeout`/OOM `124`/`137`, only started doc) distinct in evidence and docs.
- **Invariants:** no real inventory, deployment, runtime defaults or production
  limits change.

### 065 — Emit machine-readable installed-wheel evidence
*Type: verifier. Files:* `theiss_installed_release_check.py`
(`run_release_check`, `release_artifact_identity`, `_sanitize_report`, `_finish`),
its test module, `docs/06-backend/testing.md`.

- **Versioned JSON mode:** add an explicit output mode to `run_release_check` that
  writes **one parseable JSON report on stdout** (a stable `schema_version`
  field — new) built from the existing sanitized release report plus an
  artifact-identity block: wheel SHA-256, artifact ID, distribution, and the
  trusted resource hashes from the completed installed stage. **Operator logs go
  to stderr**, separate from JSON stdout.
- **Never a passing identity on failure:** a refused/failed run emits no passing
  identity (exit behaviour preserved: `2` config refusal, `1` stage failure).
- **Invariants:** offline wheelhouse checks preserved; the default suite stays
  offline and the opt-in `release` test stays opt-in (not collected by default).
  `release_artifact_identity` remains the single extraction point.

### 066 — Prove API and worker share the same candidate staging volume
*Type: verifier. Files:* `theiss_installed_release_check.py` (`role_run_command`,
`role_environment`, `staging_handshake`, `compare_role_reports`), its test module.
**Research: yes** (Docker shared-volume semantics) — see §9.

- **Owned shared staging:** require an explicitly owned staging volume/dir and
  mount it at the staging root in **both** disposable role containers
  (`role_run_command` currently mounts nothing; add the mount — only that staging
  source). One **run ID** + a bounded random **challenge** in a private
  `BatchStaging` namespace.
- **Handshake:** API writes the challenge, worker reads it **under the existing
  staging lock** and writes a response, API verifies and removes; report stage
  identity + sanitized verdicts.
- **Comparator requires the actual handoff:** `compare_role_reports` /
  `staging_handshake` must refuse identical local-success messages that lack
  shared challenge evidence; two volumes or a wrong challenge fails; a stale
  challenge from a prior run cannot pass; unrelated data stays intact; no checkout
  mount; no challenge content or host staging path in shared evidence; clean only
  the probe namespace on failure.
- **Proven synthetically:** a disposable two-container same-volume handshake —
  needs no real candidate.

### 067 — Wire approved candidate inputs into the role parity command
*Type: verifier + docs. Files:* `theiss_installed_release_check.py`
(`role_manifest`, `role_commands`, `_check_artefact`), its test module,
`docs/06-backend/testing.md`. **Research: yes** (credential passing without argv
leakage) — see §9.

- **One operator command:** reads the accepted 065 report + the explicit G-B07
  candidate manifest; validates matching candidate ID, wheel and resource hashes,
  **immutable** role image IDs, expected processor, owned network and staging
  identity, and finite timeouts **before** Docker starts. Reuse the existing role
  collector and comparator.
- **Fix `role_manifest`:** populate `wheel_sha256s` (from the 065 report's trusted
  resource hashes) and `manifest_sha256` — currently empty strings.
- **Bind role commands:** set `RoleCandidate.database_environment`, `artifact_id`,
  `artifact_sha256` and the owned `network`/staging so `role_commands` emits
  `DATABASE__*` + `MKOBI_RELEASE_ARTIFACT_*` (the `ROLE_ENVIRONMENT_KEYS`
  allow-list already permits them — this is the wiring gap, not new keys).
- **Credentials:** via an operator-owned `--env-file` or named env forwarding —
  never argv, report or log.
- **Outcomes:** distinct **preflight-refusal** vs **parity-failure** results;
  sanitized comparison report; document the 045→046 handoff. Candidate
  provisioning/authorization stays with Codex.
- **Proven synthetically:** fixture 065 report + injected runner.

### 068 — Stabilize the dashboard candidate interaction test group
*Type: test-only (one file). Files:*
`frontend/src/features/dashboards/__tests__/ManagedDashboardView.test.tsx`.

- **Reproduce and time** the five named failures with one worker: `loads
  candidates beyond 200 …` (times out), `commits the sorted complete union …`
  (missed `role="option" name "Adults 18+"`), `deliberately selects legal source
  value __select_all__ / __clear_all__` (time out), `aborts a deferred Select all
  on Clear …` (times out), and `ManagedDashboardFilters.test.tsx > uses one V2
  calendar …`.
- **Fixture scoping:** keep the full 207-value inventory (`brandCandidates`) only
  where offsets 100/200 or the select-all union require it; use **small
  response-shaped fixtures** for reserved-name and cancellation cases; in the
  beyond-200 case use **explicitly controlled page responses or settled page
  state** instead of opening the 200-item menu just to observe the first page.
- **Query scoping / teardown:** scope option queries (`choose`, `toggleBrand`) to
  the **active listbox**; **settle or cancel pending mocks before teardown** so a
  timed-out case cannot leak into the next.
- **Preserve:** request-shape, persisted selection, keyboard and cancellation
  assertions — offsets 100/200, no chart request during paging, late selection,
  off-page removal, legal reserved-looking names, abort on context replacement.
- **Forbidden:** production changes, timeout changes, retries.
- **Acceptance:** focused group and the combined View+Filters selection each pass
  **twice** with one worker, no retries; record exact failed IDs if a failure
  remains.

---

## 4. Test requirements (meaningful behaviour + false-green traps)

| Task | Exact acceptance property | False-green traps (must NOT pass) |
|---|---|---|
| **060** | `docker compose config` shows the two distinct defaults and the env overrides; container DB targets stay `5432`; dev loopback bind; no production DB publication. Host-native pytest config resolves `15434` by default and follows `TEST_DB_HOST_PORT` when `DATABASE__PORT` is absent, while preserving an explicit `DATABASE__PORT`. | (a) verifying against the **running** `mkobi` project (recreates live volumes); (b) passing `config` without proving `conftest.py` resolves 15434; (c) changing the wrong side (internal `5432` mutated); (d) a "default" that ignores `TEST_DB_HOST_PORT`. |
| **061** | A **same-size replacement** after source preflight and an input that **grows during copy** both stop **before `prepare_batch`**; partial staged files removed; originals preserved; valid inputs still reach the production path with evidence reconciling staged bytes. | (a) a test that re-verifies only the *source* digest (already passing); (b) monkeypatching `shutil.copyfile` to a mock (loses "grows during copy"); (c) asserting internal `_stage` tuples instead of stop-before-`prepare_batch`; (d) forgetting partial-removal / original-preservation. |
| **062** | A malformed manifest cannot write refusal evidence into an occupied/overlapping dir; root checks run **before** parse; a concurrent run cannot replace another's output; symlink aliases resolved; refusal evidence **absent** when reservation fails. | (a) testing only the malformed-manifest path without proving root checks ran first; (b) a "concurrent" test that is sequential; (c) not asserting refusal evidence absence on reservation failure; (d) string-comparing symlink aliases. |
| **063** | Injected **setup** failure removes the private child; injected **cleanup** failure produces stopped evidence + **nonzero exit even after successful preparation**; caller-owned paths intact. | (a) patching `_remove_scratch` to return `FAILED` without a surviving child; (b) a "complete" run that ignores `report.cleanup`; (c) a setup-failure test that patches *after* allocation. |
| **064** | The manifest deadline is **used by the public entry point** (preflight/staging/production callback); a bounded synthetic container with explicit CPU + disk bounds yields a **typed resource stop**; operator instructions **fail closed** when a required bound is absent. | (a) asserting the deadline is *parsed* only; (b) a synthetic run without explicit CPU/disk bounds; (c) trusting the doc without re-verifying the `/scratch` quota; (d) recording, not deriving, the outer timeout. |
| **065** | A fixture-driven invocation emits **one parseable stdout JSON** with real fields and no raw env/source-path/credential; a refused/failed run **never** emits a passing identity; default suite offline, `release` opt-in. | (a) asserting the log line instead of stdout JSON; (b) a fixture that already has a passing identity masking failure-emission; (c) leaking a host path/credential; (d) default suite collecting the `release` test. |
| **066** | One-volume handoff passes; **two volumes or a wrong challenge fails**; a **stale** challenge cannot pass and unrelated data stays intact; no checkout mount; no challenge content/host path in evidence. | (a) two roles sharing a **host tmp** path (still passes without a real handoff — the exact defect); (b) equal success strings with no shared challenge; (c) challenge visible in evidence; (d) not proving stale-challenge failure. |
| **067** | The command **refuses before Docker** on a missing resource digest, mismatched candidate, mutable image tag, or missing owned network/DB (runner not called); both role invocations receive the same validated contract; a synthetic comparison consumes the **exact 065 report shape**; argv carries no secret. | (a) asserting the command runs but not pre-Docker refusal (must spy the runner is **not** called); (b) credentials in argv; (c) a synthetic comparison not consuming the exact 065 shape. |
| **068** | Focused group and combined View+Filters selection each pass **twice** with one worker, **no retries**; the listed behaviours still proven. | (a) raising timeouts / adding retries (forbidden — keep 15 000 ms, no retries); (b) shrinking the fixture so offsets 100/200 or select-all union no longer exercise the real path; (c) dropping the "no chart request during paging" or persisted-selection assertions; (d) letting a timed-out case leak pending requests. |

Cross-cutting: never distort `src/mkobi/**` or `frontend/src/features/dashboards/**`
to make a test pass. Any in-container mutation experiment copies to `/tmp`, never
runs against the bind-mounted `/app` (validation-048-058 W-8 incident).

---

## 5. Verification commands

**060 — disposable Compose only. Do NOT recreate `mkobi` / `mkobi-test`.**
```powershell
# Resolved config, dev override and test stack (export ${VAR:?} values first).
docker compose -p mkobi-test      -f docker/docker-compose.test.yml config
docker compose -p mkobi-disposable -f docker/docker-compose.yml -f docker/docker-compose.override.yml config
# Disposable readiness through the alternate host port (never -p mkobi).
docker compose -p mkobi-disposable -f docker/docker-compose.yml -f docker/docker-compose.override.yml up -d --wait db
pg_isready -h 127.0.0.1 -p 15432
# Focused host-native config tests.
.\Makefile.ps1 test-select tests/test_config.py -q --no-cov
```

**061 / 063 — in-container, Linux:**
```powershell
.\Makefile.ps1 test-select tests/dashboard_packages/test_theiss_prepare_capacity.py tests/dashboard_packages/test_theiss_sizing_cli.py -q --no-cov
```

**062 / 064 — in-container:**
```powershell
.\Makefile.ps1 test-select tests/dashboard_packages/test_theiss_sizing_cli.py -q --no-cov
```

**065 / 066 / 067 — in-container (default offline selection; `release` marker excluded):**
```powershell
.\Makefile.ps1 test-select tests/dashboard_packages/test_theiss_installed_release_check.py -q --no-cov
```
066 additionally needs a **disposable synthetic two-container** same-volume check;
064 additionally the documented bounded synthetic Linux runner. Neither needs the
real candidate or wheelhouse.

**068 — host frontend (run twice, one worker):**
```powershell
npm --prefix frontend run test -- --run src/features/dashboards/__tests__/ManagedDashboardView.test.tsx src/features/dashboards/__tests__/ManagedDashboardFilters.test.tsx --coverage.enabled=false --maxWorkers=1
```

Host-native Python (only for modules that do not reach `libmagic`) keeps working
because `tests/conftest.py` points a host run at `localhost:5434` today; **until
the test stack is recreated for 060**, use `TEST_DB_HOST_PORT=5434` (or an
explicit `DATABASE__PORT=5434`) for host runs, e.g.
`$env:TEST_DB_HOST_PORT=5434; uv run pytest …`. After the stack is recreated, the
default becomes `15434`.

---

## 6. Constraints

- 061–067 are **harness/verifier code only** — no `src/mkobi/**` change.
- 068 is **test-only** — one frontend test file.
- 060 is **configuration + host-test defaults only**.
- English only; no `print()` (use module loggers); typed throughout.
- No new `scripts/` directory; harness modules stay in `tests/dashboard_packages/`.
- Default test selection stays **offline and network-free**; `release` stays opt-in.
- Verification of 060 uses a **disposable** project; running stacks/volumes stay
  outside operational scope.
- Do not edit protected agent-rule docs (`.ai/context/commands.md`,
  `.kilo/rules/commands.md`) as part of 060 without a separate decision.

---

## 7. Risks and gotchas

- **060 — live stacks still on 5432/5434.** Changing the dev default to 15432 and
  the test default to 15434 **silently breaks the currently running `mkobi` dev
  stack and every hard-coded `5434` host test** until a port-only recreate. Keep
  that recreate a separately authorized operational step; verify only against
  `-p mkobi-disposable`.
- **060 — `TEST_DB_HOST_PORT` is not new.** It already exists and is documented;
  the change is a **default bump** plus the **new** `DEV_DB_HOST_PORT`. The task
  text reads as if both are introduced — a rebase/expectation hazard.
- **060 — host-native resolver.** The single load-bearing line is
  `tests/conftest.py::_apply_test_environment`; a `setdefault` swap alone does not
  implement "honour `TEST_DB_HOST_PORT` when `DATABASE__PORT` is absent" — the
  resolver must branch on presence.
- **Shared `docs/06-backend/testing.md`.** Edited by 060, 064 (sizing runner) and
  065/067 (installed verifier). Serialise those edits so one wave does not
  interleave conflicting doc changes.
- **061–064 — `_classify` infers budgets from production message substrings**
  ("aggregate row", "intermediate byte"). A production reword silently
  reclassifies; do not strengthen this coupling, and keep `prepare_batch`
  unchanged.
- **061–064 — regression of 042–044's passing set** (45 + 12 + 16 offline sizing
  tests, 157 offline sizing/probe tests). Every change is confined to
  `tests/dashboard_packages/**`.
- **064 — `max_elapsed_seconds` is declarative-only today**; the deadline coercion
  (`deadline_s` finite check) is the first statement in the measure module —
  preserve that ordering when adding the envelope preflight.
- **065 — installed verifier synthetic-vs-real boundary.** The default suite must
  stay offline; the opt-in `release` test needs an operator wheelhouse that
  **does not exist** on this host. A fixture-driven test must not accidentally
  collect the `release` test.
- **067 — credential/binding hazard.** `ROLE_ENVIRONMENT_KEYS` already allows the
  keys; the risk is leaking a credential into argv/report/logs — use `--env-file`
  or named forwarding and assert absence in evidence.
- **066 — do not "strengthen" the string compare.** A real handshake needs a
  bounded challenge and an actual cross-container file exchange; folding the
  8-hex token further is not the fix.
- **068 — host contention.** The failures are CPU-load-sensitive; run the group
  twice with `--maxWorkers=1` on a quiet host, and never raise timeouts or add
  retries to mask contention.
- **Cross-cutting.** The working tree carries unrelated `.ai/**` + `AGENTS.md`
  edits from other agents; 059's clean-checkout requirement must account for them.
  `.ai/tasks/todo/028-apply-approved-import-bounds.md` (stale Markdown) coexists
  with the `.yaml` SSOT — ignore for this batch.

---

## 8. Status ledger

| Task | Status | Predecessor(s) | Notes |
|---|---|---|---|
| 060 | `DONE` | — | `a5137224`; dev 15432 / test 15434; disposable-project verification only |
| 061 | `DONE` | 044 | `047890c9`; manifest-bound staged bytes |
| 065 | `DONE` | 035 | `8dbec3c2`; `mkobi.installed-release-evidence/v1` JSON |
| 068 | `DONE` | 055 | `8acff649`; five named cases stabilized |
| 062 | `DONE` | 061 | `a92a8315`; exclusive evidence run directory |
| 063 | `DONE` | 062 | `29e9400f`; cleanup-gated completion |
| 064 | `DONE` | 063 | `88810f41`; wall deadline + quota-bounded scratch |
| 066 | `DONE` | 065, 039 | `382714aa`; cross-role staging handshake |
| 067 | `DONE` | 066 | `9bbf5fff` + `5eb1af66`; candidate handoff, env-file credentials |

**Externally blocked and out of scope for this batch:** 045 (needs G-B07 + 065),
046 (needs 045 + 067), 047 (needs 044 + 064 + G-INSTALLED + Codex approval),
`G-INSTALLED`/`G-B07` and 028 / real-data acceptance. The installed chain is
blocked at its root by G-B07 (no approved candidate commit, wheel/wheelhouse,
pinned API+worker image IDs, owned staging, or authorized read-only inventory
exists). 065–067 remove the *internal* blockers only; they do not open
`G-INSTALLED`. Accepted milestone count remains 9 of 16.

---

## 9. Agent assignment

- **Auditor:** done (`.ai/tmp/audit-060-068.md`).
- **Implementor:** one, strict serial, waves `068 → 060 → 061 → 062 → 063 → 064 →
  065 → 066 → 067`; one commit per task plus the task move. Never run 061–064
  concurrently (shared `theiss_sizing_cli.py`) and never 065–067 concurrently
  (shared verifier).
- **Validator:** after each chain — one validation after **061–064** (sizing
  harness) and one after **065–067** (installed verifier) — and one **batch**
  validation after 068 + 060 + both chains. Acceptance is the §4 properties run
  twice where the property is stability-sensitive (068) and on one candidate.
- **Researcher:** **not required as a gate.** Three tasks name research (064, 066,
  067). The identified open questions are narrow and can be resolved by the
  Implementor against the installed Docker version during the task:
  - **064** — current cgroup-v2 `--cpus`, `--memory`/`--memory-swap` semantics and
    a writable-scratch quota (tmpfs `size=` vs `--storage-opt size=`) to fix the
    recipe.
  - **066** — bind vs named-volume cross-container visibility/locking semantics.
  - **067** — `--env-file` vs env forwarding for credential passing and immutable
    image-ID resolution.
  If the Tech Lead wants a design gate before implementation, name it explicitly;
  otherwise no Researcher is launched and the Implementor records the chosen
  Docker behaviour in the task commit.

---

## 10. Design risks the Tech Lead must decide before implementation

1. **060 scope of the port bump.** Confirming that changing the *defaults* (dev
   5432→15432, test 5434→15434) is authorized now, knowing it breaks the running
   `mkobi` dev stack and every hard-coded `5434` host test until a separately
   authorized recreate — versus landing the mechanism with defaults unchanged
   until the operational window. The task text assumes the bump.
2. **060 protected-doc boundary.** Whether `TEST_DB_HOST_PORT`/host connection
   string updates belong in `.ai/context/commands.md` and `.kilo/rules/commands.md`
   (agent-rule docs, **not** in the task file list) in this batch or a separate
   decision.
3. **064 research gate.** Whether to accept the Implementor's in-task Docker
   research or insert an explicit design gate before 064 (fail-closed envelope is
   the whole point and the recipe is currently illustrative).
4. **065 output contract.** Confirm the JSON-on-stdout convention (logs to stderr)
   is the shape 045 will capture, since 045 is external and downstream of 065.

Signed: Planner, 2026-11-08T20:41:00Z

---

## Tech Lead decisions (2026-11-08) — binding for implementation

1. **060 defaults bump — AUTHORIZED.** Land `DEV_DB_HOST_PORT:-15432` and
   `TEST_DB_HOST_PORT:-15434` exactly as the task states. Do NOT recreate or stop the
   running `mkobi` / `mkobi-test` projects; verification uses a disposable Compose
   project only. During verification, host-native tests that must reach the currently
   running test database may set `TEST_DB_HOST_PORT=5434` explicitly (the task requires
   the explicit override to be honoured).
2. **060 protected docs — OUT OF SCOPE.** Do NOT edit `.kilo/**`, `.ai/context/**`, or
   `AGENTS.md`. If they contain stale port references, report them; a separate
   governance update owns those files.
3. **064 research — IN-TASK, NO RESEARCHER.** The Implementor may research Docker
   cgroup/flag behaviour while implementing. If the approved envelope cannot be
   enforced or demonstrated, stop and report `IMPLEMENTATION_BLOCKED` with the evidence
   rather than documenting an unenforceable recipe.
4. **065 output contract — JSON ON STDOUT, LOGS ON STDERR.** One versioned parseable
   document on stdout, operator logs on stderr, existing exit codes preserved. 045
   captures stdout.

Signed: Tech Lead, 2026-11-08

5. **Decision 2 superseded for host-port documentation (2026-11-09).** The minimal
   factual port alignment in `.kilo/rules/commands.md` was authorized during wave D and
   landed in `5228610e`; `.ai/context/commands.md` is now in the same scope so the agent
   context and the rule file cannot disagree. Historical changelog rows in `docs/SPEC.md`
   stay historical; current/operational port references are updated to 15434 (test) and
   15432 (dev) or the `TEST_DB_HOST_PORT`/`DEV_DB_HOST_PORT` override. `AGENTS.md` remains
   out of scope.

Signed: Tech Lead, 2026-11-09
