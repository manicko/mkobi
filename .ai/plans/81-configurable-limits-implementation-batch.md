# Plan 81 — Configurable limits and API contracts, implementation batch (217–235)

**Merged validation on 2026-12-04.** The batch delivery below is historical.
The current [Codex acceptance record](codex/79-configurable-limits-and-api-contracts.md#merged-candidate-validation)
covers `72ba1e3f`. Task 220 needs a snapshot correction and task 238 covers the
live upload quota refusal. Both block 233. Hosted 234 still waits for 210.

Owner: Tech Lead. Author: `planner` subagent (writes only this file). Repo `C:\py_dev\mkobi`, worktree
`C:\Users\Om\.local\share\opencode\worktree\d5504e\shiny-harbor`, HEAD `55ed27094f2b97754cc0e119df78a9af531b1298`
(detached, clean tree and index). Windows 11, PowerShell 7, Docker 29.9.2 / Compose v5.6.1, host Python 3.14,
no `.venv` in this worktree, `frontend/node_modules` absent.

Purpose: execute the C01 implementation batch approved in plan 79 as one serial, single-implementor lane. This
plan turns the three signed audits' verified anchors into executable semantic units with named gates, frozen
controls and stop conditions. **17 tasks are implemented; 2 are reported blocked with evidence (233, 234).**
Nothing here reopens an audit conclusion or the architecture; §1 records rulings only.

Status legend: `pending` · `in_progress` · `done` · `blocked` (evidence returned, file stays in `todo/`) ·
`deferred` (handed to another owner, recorded in §9).
Owners: **Implementor** (DeepSeek per task YAML; edits + focused evidence), **docs-specialist** (close-out prose),
**Validator** (batch acceptance), **Tech Lead** (scope of record), **Codex** (external verification owner; never
claimed here), **CI maintainer** (task 210 / hosted inputs).

## 0. Canonical inputs (authoritative; never edited by this batch)

| Input | Role |
|---|---|
| [Plan 79 — configurable limits and API contracts](../plans/codex/79-configurable-limits-and-api-contracts.md) | User-approved architecture, 2026-12-03, review `d8dcfd72`. Authoritative. |
| [Configuration management standard](../../docs/06-backend/configuration-management-standard.md) | Authoritative classification/ownership. Its enforcement machinery is a target, not a claim. |
| [Plan 77](77-env-configurable-import-capacity.md) | Format, gate naming (`G204‑A`), `D-n` rulings, stop-condition and evidence-hygiene precedent. |
| Task YAMLs `.ai/tasks/todo/217-…` … `235-…` | Scope, acceptance criteria, declared `depends_on`. Never edited (L‑14). |
| `.ai/tmp/audit-217-222.md` | Signed audit, evidence revision `55ed2709`. Primary technical source for 217–222. |
| `.ai/tmp/audit-223-235.md` | Signed audit, evidence revision `55ed2709`. Primary technical source for 223, 224, 225, 232, 235. |
| `.ai/tmp/audit-226-234.md` | Signed audit, evidence revision `55ed2709`. Primary technical source for 226–231, 233, 234. |
| [Commands](../context/commands.md) | Canonical commands; SSOT is `C:\py_dev\mkobi\.kilo\rules\commands.md`. |
| `AGENTS.md`, [doc maintenance rules](../../docs/00-overview/doc-maintenance-rules.md) | Rules 1, 2, 7, 9, 12, 13, 14, 15, 16, 17, 18, 19; frontmatter and 800/1000-line thresholds. |

Verified at plan time: HEAD matches the audits' evidence revision; `git status --porcelain` empty;
`alembic/versions/` holds exactly `000000000000/001/002/003/005` (no `004`); `.github` absent;
`frontend/node_modules` absent; `.ai/plans/` has no 81. All anchors below are the audits' verified anchors at
this revision, plus the small number of line numbers this plan re-verified and marks as such.

## 1. Rulings (scope of record)

L‑1…L‑14 are the Tech Lead's approved rulings and are reproduced here as binding scope; they are not reopened.

| ID | Ruling | Audit evidence that justifies it |
|---|---|---|
| **L‑1** | `config-check` (231) has two explicit lanes: `--offline` (host, no Docker, no services: configuration catalog/ENV drift + known policy-copy guards) and `--contracts` (runs in the pinned `test-app` image: OpenAPI→TypeScript drift). The contracts lane cannot be host-native because `mkobi.main` is not importable on Windows (libmagic) and there is no app venv. Neither lane may pass by skipping: a missing Docker engine makes `--contracts` non-success. Task 231's "offline check requires no Docker" is satisfied by the `--offline` lane. | `.ai/tmp/audit-223-235.md` F‑1, P1; `.ai/tmp/audit-226-234.md` §3/231, §6; `.ai/tools/generate_api_inventory.py:9-12` |
| **L‑2** | 225 write scope extends to `src/mkobi/models/auth.py` and `src/mkobi/models/user.py`, limited to public schema metadata on existing password fields. No validation-behaviour change; the server validator stays authoritative. | `.ai/tmp/audit-223-235.md` F‑2, P3 |
| **L‑3** | There is no frontend `typecheck` script; every frontend "typecheck passes" acceptance means `npm --prefix frontend run build`. 223 additionally owns `frontend/eslint.config.js`, `frontend/vite.config.ts` and `.ai/context/commands.md`. The first frontend task runs `.\Makefile.ps1 fe-install` because `frontend/node_modules` is absent. | `.ai/tmp/audit-223-235.md` F‑13, F‑14, P1, P7; `.ai/context/commands.md:198-202` |
| **L‑4** | 217 updates `tests/dashboard_packages/theiss_installed_release_check.py` (`PINNED_MIGRATION_HEAD` → `000000000006`) and its guard test. Real head is `000000000005`; `000000000004` never existed; the new revision is `000000000006`. | `.ai/tmp/audit-217-222.md` §3.1, §6.1; verified: `alembic/versions/` has 5 files, no `004` |
| **L‑5** | 217's evidence asserts `pg_constraint` text against real PostgreSQL, plus >64 retention and downgrade refusal. `alembic check` is blind to CHECK constraints (alembic 1.18.4). | `.ai/tmp/audit-217-222.md` §3.1, §6.1, §7 |
| **L‑6** | 219 ordering: authorization first, then the policy count gate, then IDs/lock/persistence, then the existing locked identity/epoch/state revalidation. An unauthorized caller must not learn the configured limit. Prove "no lock acquired" by spying `acquire_dashboard_rebuild_lock`, not by counting rows. | `.ai/tmp/audit-217-222.md` §2/219, §6.4, §7; `tests/dashboard_packages/test_batch_api.py:127-141` |
| **L‑7** | 219 also updates `tests/test_managed_import_env.py:382-387`, `docs/11-guides/docker-capacity.md:52`, and `src/mkobi/interfaces/repository_interfaces.py` if the signature changes. | `.ai/tmp/audit-217-222.md` §2/219 "External edges"; verified `:387` is the `MANAGED_BATCH__MAX_MEMBERS = "80"` case and `docker-capacity.md:52` is the "Hard application cap: 64" row |
| **L‑8** | 221 must NOT add `MANAGED_BATCH__ADMISSION_TIMEOUT_SECONDS` to Compose. 221 makes the persisted window authoritative; deployability of that key arrives in 228. No unvalidated authority ahead of 226. | `.ai/tmp/audit-217-222.md` §2/221 "External constraint", §7 "Explicitly not recommended" |
| **L‑9** | 222 uses route-level `Depends(require_dashboard_write_access)`, and regenerates `.ai/context/api-inventory.json` + updates `docs/99-reference/api-capability-inventory.md:242-247` in the same commit. | `.ai/tmp/audit-217-222.md` §2/222, §6.9, §7; `docs/99-reference/api-capability-inventory.md:240-248` verified |
| **L‑10** | 226 validates only the four audit-proven gaps: unbounded `upload.max_file_size_mb` vs the 1 GiB loader limit; unbounded `database.lock_timeout_ms` with `0` meaning unbounded (keep `0` legal globally, enforce a finite wait at the aggregate-rebuild route); `job_timeout_seconds` never related to `lifetime_seconds`; documented-but-unvalidated broker grace vs `db_statement_timeout_seconds`. Do not re-add relations `coherent_limits` already enforces. Do not duplicate the `60` literal — import `MANAGED_DELIVERY_GRACE_SECONDS`. | `.ai/tmp/audit-226-234.md` §3/226 (gaps 1–4, "already present" list), §5.1, §8.1–8.2 |
| **L‑11** | 227 removes the redundant `app.yaml` entries (audit proves every value duplicates its owning Python default; no intentional override exists), keeps the file as a comment-only document, introduces a synthetic-YAML test seam without adding a new supported setting/ENV switch, replaces `src/mkobi/settings/README.md` with a pointer to the maintained docs, and updates `tests/test_mime_admission_contract.py`. | `.ai/tmp/audit-226-234.md` §3/227 value table, §5.2, §8.7, §8.10 |
| **L‑12** | 229's catalog generator must never call `Settings()` and must be host-runnable (no `mkobi.main` import), deterministic via `SOURCE_DATE_EPOCH`, with a `--check` mode that writes nothing. Metadata lives at the owning definitions. | `.ai/tmp/audit-226-234.md` §3/229 "Implementation constraint", §5.4, §8.5 |
| **L‑13** | 230/231 reuse the `scan` exit contract: `0` clean / `1` finding / `2` unavailable / `3` usage, never `0` without evidence. 231 preserves the deliberate `check` composition (`lint, typecheck, fe-lint, fe-test, migration-check`) and adds only a standalone target. | `.ai/tmp/audit-226-234.md` §3/230, §3/231, §5.5–5.6, §8.6; verified `Makefile.ps1:1117-1137` |
| **L‑14** | Task YAML files are never edited; each moves byte-identical from `todo/` to `done/` as `*_DONE.yaml` inside its own conventional commit, staging explicit paths only. | Plan 79 §Implementation tasks; plan 77 §6 ownership/tree guards |

Additional rulings required by the audits' unresolved seams:

| ID | Ruling | Evidence |
|---|---|---|
| **R‑1** | Stale "hard cap 64" ownership is split: **219** updates `docs/11-guides/docker-capacity.md:52` (named in L‑7) **and `:211`** ("Members are capped at 64"), which L‑7 did not name; **228** updates `.env.example:71` and `docker/.env.production:57`. No other task edits those lines. | Verified at HEAD: `docker-capacity.md:52` and `:211`; audit‑226‑234 §8.3 names the two template lines and requires them with 228 |
| **R‑2** | `.ai/context/commands.md` is written by 223 (its `generate`/`check` rows) and by 231 (its `config-check` rows). Both are appends under the serial order; 231 appends only after 223's commit and touches no existing row. | L‑3; audit‑226‑234 §3/231 "Handoff obligations" |
| **R‑3** | `Makefile.ps1` is single-writer per commit, serial: 229 may add a `config-catalog` wrapper, 231 adds the standalone `config-check` target. Neither edits `Invoke-Check`. No task adds a new required dev ENV var. | L‑13; audit‑226‑234 §5.6 |
| **R‑4** | `src/mkobi/models/ingestion_batch.py` and `src/mkobi/services/ingestion_batch_service.py` are written by 218/219/220/221/222 in that order. Each task may edit only the symbols its units name and must not reformat unrelated blocks. | audit‑217‑222 §2 (per-task seams); audit‑223‑235 P6 |
| **R‑5** | 218 creates `src/mkobi/models/ingestion_admission_limits.py`. Its import direction is **limits → `models.ingestion_batch` only**; `models/ingestion_batch.py` never imports the limits module. `config.py` imports the derived maximum from the limits module exactly as it already imports `CsvLoaderLimit` from `models.enums` (`config.py:613-615`). No cycle, no second copy of the formula. | audit‑217‑222 §2/218 "External", §7 BEST‑PRACTICE 5; verified `config.py:613-615` imports `CsvLoaderLimit`; `models/ingestion_batch.py:3-10` does not import `config` |
| **R‑6** | 223 generates **one whole-document** types-only module (no filtered document, no second generator config). Consumers import the subset they need. Scope reduction is a consumer-side import decision, not a second artifact. | Task 223 "emitting one generated module"; audit‑223‑235 §7.6 |
| **R‑7** | 221's `server_time` comes from the same PostgreSQL clock read used to project the deadline (`clock_timestamp()` basis, never `TimeUtils`/`datetime.now`), issued inside the status projection's existing transaction. One added scalar read is accepted; a mixed Python/DB clock is not. | audit‑217‑222 §2/221 risk 2, §3.5; `ingestion_batch_repo.py:68,78-80` |
| **R‑8** | 220's stored policy is a frozen, `extra="forbid"`, version-first value model. NULL resolves through the explicit legacy path. An unknown/future version or an extra field is treated as corrupt inventory and settles through the owned FAILED path — it is never coerced, defaulted or silently upgraded. | audit‑217‑222 §2/220 BEST‑PRACTICE, §6.5; task 220 "refuse invalid stored versions safely" |
| **R‑9** | 220 accepts the single-source compressed minimum as an intentional behaviour change: `min(config.max_file_size, admitted.max_member_compressed_bytes)` becomes the only authority for upload **and** preparation. The Implementor records it in the task evidence as a reviewed behaviour change, because preparation currently uses the raw setting. | audit‑217‑222 §2/220 "the compressed minimum is currently applied inconsistently", §3.4, §7 |
| **R‑10** | 227's synthetic-YAML seam is a private module-level helper in `config.py` beside the YAML source construction (replacing the inline path expression), monkeypatchable from tests. No ENV switch, no new supported setting, no new `Settings` field. | audit‑226‑234 §3/227 "There is no seam … Adding an ENV switch … should be avoided"; L‑11 |
| **R‑11** | `tests/test_openapi.py` is written by 223, 235 and 225 in that order (serial). Each adds uniquely named test functions and does not modify, reorder or reformat the others' tests. | audit‑223‑235 P6 |
| **R‑12** | If adding the generator rewrites `frontend/package-lock.json` from `lockfileVersion 2` to `3`, that rewrite is isolated in its own commit inside 223 before the code commit, so the real diff stays reviewable. | audit‑223‑235 §7.3, P1 |
| **R‑13** | 230's runtime mode runs on the **host**, never in the credential-free `tools` container (`network_mode: none`, no Docker socket). It uses an owned disposable project name and ports, never `mkobi`/`mkobi-test` or the checkout at `C:\py_dev\mkobi`. | audit‑226‑234 §3/230, §5.5, §6; `docker/docker-compose.override.yml:42` |
| **R‑14** | 235's `files:` entry `src/mkobi/api/routes/` is a directory. It is interpreted as **only** the twelve enumerated files in §3.17. No other route file is edited, so 222's `ingestion_batches.py` cannot collide. | audit‑223‑235 §2.5 table, §7.8 |
| **R‑15** | 226 does not validate or relate `OBSERVATION_SETTLEMENT_ALLOWANCE_SECONDS` (`models/ingestion_batch.py:126`); the constant stays with its current owner and 221 keeps its contract. 226 only must not merge observation timing into worker/broker timing. | L‑10; audit‑226‑234 §3/226 gap 5 and "Deliberately not gaps" |
| **R‑16** | The broker-grace relation is owned beside the constant in `src/mkobi/core/task_queue.py` as a pure predicate over `MANAGED_DELIVERY_GRACE_SECONDS`, called by its test and by 230's preflight. `config.py` must not import `task_queue`: `task_queue.py:22` imports `mkobi.config.get_config`, so that import is a cycle. It therefore must not become a `Settings` rejection. | L‑10; audit‑226‑234 §3/226 planning question (a); verified `task_queue.py:22` |
| **R‑17** | 226's finite-lock requirement is enforced at the aggregate-rebuild (publication) call site as an explicit policy refusal when the effective lock wait is `0`/unbounded, not as a global rejection of `0` and not inside `db/advisory_lock.py`. The audit names "the aggregate-rebuild route" without a file:line; the Implementor must confirm the single call site in the load/publication path and record it, or stop (§8 #11). | L‑10; audit‑226‑234 §3/226 gap 2, §8.2 |
| **R‑18** | 235 binds `models/processing_logs.py:15-16`'s default `limit` to the shared named default but adds **no** new upper bound there (no unrequested contract tightening). The distinct catalogue contract (`dashboard_package_catalog.py:46-47`) and the body contract (`dashboard_query.py:53-54`, written by 232) stay local. | audit‑223‑235 §2.5, F‑10; R‑14 |
| **R‑19** | 233 and 234 receive **no implementation units** in this batch. They stay in `todo/`; §3.18 records the blocker statement, the exact prerequisite and the evidence that would unblock them. | Task 233 `executor: Codex`, `type: verification`, `depends_on: ['231']`; task 234 `depends_on: ['210','231']`, `external_prerequisite`; audit‑226‑234 §7 |

## 2. Batch roadmap

| Task | Status | depends_on (verified) | Complexity / risk | Agents | Gates | Doc scope |
|---|---|---|---|---|---|---|
| **217** storage + policy column | `done` (`a5224669`) | none | complex / high | Implementor, Validator | G217‑A/B/C ✅ | `docs/09-database/migration-index-policy.md` note (deferred) |
| **218** pre-parse JSON guard | `done` (`69d1c52c`) | none | complex / high | Implementor, Validator | G218‑A/B ✅ | route docstring only |
| **219** policy before lock | `done` (`88459499`) | 217, 218 | complex / high | Implementor, Validator | G219‑A/B/C/D ✅ | `docker-capacity.md:52,:211` |
| **220** accepted workload snapshot | `done` (`ad72103c`) | 219 | complex / high | Implementor, Validator | G220‑A/B ✅ | `docker-capacity.md` snapshot/live table |
| **221** admitted timing | `done` (`1365fa94`) | 220 | complex / high | Implementor, Validator | G221‑A/B/C ✅ | status/DTO docstrings; no capacity doc until 228 |
| **222** capabilities read | `done` (`348002aa`) | 221 | simple / low (gate labelling medium) | Implementor, Validator | G222‑A/B/C ✅ | `api-capability-inventory.md:242-247` |
| **227** packaged defaults | `done` (`2d8fe0c5`) | none | small / medium-low | Implementor, Validator | G227‑A/B ✅ | `settings/README.md` pointer only |
| **226** startup validation | `done` (`39535f3f`) | 221 | medium / medium | Implementor, Validator | G226‑A/B/C ✅ | none (constants unchanged); 229 owns docs |
| **228** ENV forwarding | `done` (`daeb9d36`) | 226, 227 | medium / medium-high | Implementor, Validator | G228‑A/B/C ✅ | `docker-capacity.md:52-60`; 4 templates |
| **229** config inventory | `done` (`7bae5ec7`) | 228 | large / medium | Implementor, docs-specialist, Validator | G229‑A/B/C ✅ | new `docs/99-reference/` config reference; `configuration.md` managed rows |
| **230** deployment verification | `done` (`8870be7e`) | 228, 221 | large / medium-high | Implementor, Validator | G230‑A/B/C ✅ | `docker-capacity.md`; `deployment.md` |
| **223** TS contract generation | `done` (`3cc9ab46`) | none | large / high | Implementor, Validator | G223‑A/B/C/D ✅ | `.ai/context/commands.md` |
| **235** pagination contract | `done` (`376b20b9`) | 223 | small-medium / medium | Implementor, Validator | G235‑A/B/C ✅ | `useDashboardPackageCatalog.ts:24-25` comment |
| **225** form contract alignment | `done` (`2ad553e4`) | 223 | medium-large / medium-high | Implementor, Validator | G225‑A/B/C ✅ | none in docs (deferred) |
| **232** managed-query projections | `done` (`e42d5832`) | 223 (soft: 225) | medium / medium | Implementor, Validator | G232‑A/B ✅ | none |
| **224** upload UI capabilities | `done` (`c427539f`, corrected `beeb1431`) | 222, 223 (+221 transitively) | large / high | Implementor, Validator | G224‑A/B/C ✅ | `docs/07-frontend/architecture.md:270` |
| **231** config/contract checks | `done` (`ad61c12a`) | 224, 225, 229, 230, 232, 235 | medium-large / medium | Implementor, Validator | G231‑A/B/C ✅ | `configuration.md`, `.ai/context/commands.md` |
| **233** release qualification | `blocked` — 231 now `done`; needs Codex-owned release baseline + browser evidence | 231 ✅ | large / high | **Codex** (not this batch) | none | blocking record only |
| **234** hosted config checks | `blocked` — 210 blocked (`hosted_ci_inputs` open), no hosted workflow exists; 231 now `done` | 210 (blocked), 231 ✅ | small-medium (once inputs exist) / medium | — | none | blocking record only |

**Batch order — confirmed, single implementor, serial:**

`217 → 218 → 219 → 220 → 221 → 222 → 227 → 226 → 228 → 229 → 230 → 223 → 235 → 225 → 232 → 224 → 231`
then blocked: `233`, `234`.

Rationale of record: 217/218 are the storage/transport foundations; 219–222 build the admitted policy and the
capability read; 227/226/228/229/230 are the configuration chain (226 needs 221, 228 needs 226+227); 223 is
deliberately after all backend DTO changes so its first generation is not churned; 235→225→232 minimises
regeneration churn and establishes the constraint-projection mechanism before 232 consumes it; 224 is last on the
client side because it consumes 221's status fields and 222's capability route; 231 requires 224, 225, 229, 230,
232, 235. No pair of tasks may run concurrently: every one of them either shares a file in §7 or regenerates a
shared generated artifact.

## 3. Per-task semantic units (execution order)

Format: unit · file · anchor · change · invariants · DoD. `new` marks a new file; everything else is an edit.
Proposed symbol names are marked *(proposed)* — the Implementor may rename within the named file, never relocate
ownership.

### 3.1 Task 217 — compatible managed batch storage

Inputs: `.ai/tmp/audit-217-222.md` §2/217, §3.1, §5.2, §6.1.

- **U217‑1** `alembic/versions/000000000006_*.py` — **new**. Anchor: head `000000000005`
  (`alembic/versions/000000000005_cascade_processing_logs_on_dashboard_delete.py`), `down_revision =
  "000000000005"`. Change: upgrade drops `ck_ingestion_members_count` and re-adds `expected_members >= 1`; drops
  `ck_ingestion_member_ordinal` and re-adds `ordinal >= 0`; adds nullable `JSONB accepted_execution_policy` with
  no server default and no backfill. Invariants: one file, one linear revision, no edit to
  `000000000002_add_ingestion_batches.py`; single transaction (`alembic/env.py` `do_run_migrations`); no
  `NOT VALID`/`VALIDATE` pair (audit rejects it under one-transaction `ACCESS EXCLUSIVE`); every other constraint,
  FK and index untouched; column unused by code until 220. DoD: fresh install at head and upgrade from
  `000000000005` both succeed.
- **U217‑2** same file, downgrade branch. Change: take `ACCESS EXCLUSIVE` on `ingestion_batches` **and**
  `ingestion_batch_members` before the retained-row probe; refuse when any retained row would violate the old
  constraints (member `ordinal >= 64`, batch `expected_members` outside `1..64`) or carries a non-null
  `accepted_execution_policy`; only then restore the two original expressions verbatim and drop the column.
  Invariants: refusal happens before any DDL reversal, so the single transaction leaves no partial change; the
  error text names the offending relation and row count; no truncation, no deletion. DoD: refusal leaves schema
  and data byte-identical.
- **U217‑3** `src/mkobi/db/models/ingestion_batch.py`. Anchors `:87-89` (`ck_ingestion_members_count`), `:153`
  (`ck_ingestion_member_ordinal`), `:41` (`context` JSONB pattern). Change: replace both CHECK texts; add
  `accepted_execution_policy: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)`. Invariants:
  no column default; no ORM-side validation of the payload (220 owns the value model); names unchanged.
- **U217‑4** `tests/dashboard_packages/test_batch_migration.py`. Anchors `:47` (upgrade→`000000000001`), `:95`
  (upgrade→head), `:121` (downgrade), `:132` (re-upgrade). Change: extend the existing harness with >64 stored
  members accepted; `expected_members = 0` and `ordinal = -1` refused; duplicate `(batch_id, ordinal)` and
  `(batch_id, original_reference)` still refused; legacy rows keep NULL policy after upgrade; downgrade refusal on
  retained >64 with no partial change; downgrade success on compatible rows. DoD: all cases green on real
  PostgreSQL (`test-app`, G217‑A).
- **U217‑5** same file. Change: assert `pg_constraint`/`pg_get_constraintdef` text for both CHECKs (L‑5).
  Invariants: the assertion compares the live definition to the expected expression, so an ORM/migration drift in
  the too-permissive *and* too-restrictive direction is caught. DoD: deliberately corrupting either side makes the
  test red.
- **U217‑6** `tests/dashboard_packages/theiss_installed_release_check.py:322` `PINNED_MIGRATION_HEAD` →
  `"000000000006"`; guard `tests/dashboard_packages/test_theiss_installed_release_check.py:1855-1874` must pass
  unchanged (L‑4). DoD: single-head assertion green.
- **U217‑7** record only: do not create `000000000004`; do not renumber `000000000005`.

Out of scope: any admission behaviour (219), the policy value model (220), `alembic check` as CHECK proof.

### 3.2 Task 218 — bound create-batch JSON before parsing

Inputs: `.ai/tmp/audit-217-222.md` §2/218, §3.2, envelope arithmetic.

- **U218‑1** `src/mkobi/models/ingestion_admission_limits.py` — **new**. Content: `ADMISSION_JSON_CEILING_BYTES =
  2 * 1024 * 1024`, `PER_MEMBER_ALLOWANCE_BYTES = 128`, `ESCAPED_CHAR_FACTOR = 12`, `max_filename_chars` derived
  from the `BatchInput.filename` field metadata (not the literal `255`), `admission_json_budget(max_members) ->
  int` returning `min(ceiling, 64 + max_members * (ESCAPED_CHAR_FACTOR * max_filename_chars +
  PER_MEMBER_ALLOWANCE_BYTES))`, and `DERIVED_MAX_DESCRIPTOR_COUNT` = the largest `n` whose budget ≤ ceiling
  (audit computes `657` at 255 chars; the module computes, the doc may quote). Invariants: imports only
  `models.ingestion_batch`/pydantic; no ENV, no settings read, no second formula (R‑5). DoD: unit arithmetic
  pinned for `64 → 204 096`, `500 → 1 594 064`, `501 → 1 597 252`, `658 → >2 MiB`.
- **U218‑2** `src/mkobi/models/ingestion_batch.py` `:45`, `:444` (filename bound). Change: point both declarations
  at one named bound that U218‑1 reads, so the envelope cannot silently shrink. Invariant: public
  `maxLength = 255` unchanged; no new public field.
- **U218‑3** `src/mkobi/api/routes/ingestion_batches.py` create route (`:23-30`, router construction `:18-20`).
  Change: a route-scoped receive guard as an `APIRoute` subclass attached **only** to create, via
  `add_api_route(..., route_class_override=...)` or a dedicated sub-router with `route_class=` (the
  `@router.post` decorator cannot carry it); it wraps `request._receive`/`request.stream()`, counts actual
  delivered bytes, pre-fills `request._body`, uses `Content-Length` only for early refusal, and raises the shared
  `AppException` 413 shape through the installed handler (RFC 9457 `application/problem+json`), never a bare
  `HTTPException`. Invariants: guard executes before FastAPI's JSON decode; `PUT .../members/{member_id}` and every
  other route unchanged; the route docstring states that nginx still buffers up to `512m` at the edge
  (`docker/docker-compose.yml:413`) so this bound is process-scoped, not end-to-end. DoD: 413 arrives without the
  parser running.
- **U218‑4** same route/limits module. Change: per-admission budget computed once from resolved `max_members`
  using `admission_json_budget`; nothing re-derives it inline. DoD: one call site, one constant set.
- **U218‑5** `tests/dashboard_packages/test_batch_transport.py`. Change: long-name 500-member payload fits at
  policy 500 (including escaped supplementary Unicode); a 501 short-name body still fits the byte budget;
  declared/absent/misleading `Content-Length`; chunked overflow returns 413 before decode, proven by instrumenting
  the parser entry (patch `Request.json` to fail if reached), never by timing; an accepted create still returns
  201; unrelated multipart upload unchanged. Invariants: this module needs live Redis (audit §5.3) → container
  lane only.

Out of scope: the derived-count validation (219), multipart routes, nginx config.

### 3.3 Task 219 — enforce configured count before locking

Inputs: `.ai/tmp/audit-217-222.md` §2/219, §3.3, §6.4, §6.5.

- **U219‑1** `src/mkobi/services/ingestion_batch_service.py` `managed_target` (`:122-176`, lock at `:132`,
  authorization `:146-148`, not-found `:149-152`, binding `:153-158`, data-state `:159-167`, frozen `:168-174`,
  runtime `:175`) and create (`:334-369`, lock at `:338`). Change (L‑6 order): extract the non-locking
  authorization/not-found/binding/data-state reads into a lock-free path; create then runs authorize → policy gate
  → IDs → `lock_dashboard` → keep the existing locked identity/epoch/state revalidation. Invariants: an
  unauthorized caller never reaches the policy gate, so 403 never becomes a 422 that discloses the limit; every
  other `managed_target` consumer (`finalize`, `load`, `clear`, worker, `publish_prepared`) keeps its current
  ordering and behaviour. DoD: both orders covered by tests (U219‑8).
- **U219‑2** same create method. Change: after authorization, reject `len(request.members) > effective
  max_members` with the existing semantic invalid-request `AppException` (422 problem+json) before IDs, lock or
  persistence. Invariants: no lock, no rows, no dashboard mutation on refusal.
- **U219‑3** `src/mkobi/config.py:610`. Change: `max_members: int = Field(default=64, ge=1,
  le=DERIVED_MAX_DESCRIPTOR_COUNT)` importing from U218‑1 (R‑5), plus a message naming the derived ceiling.
  Invariants: default 64 unchanged; 500 valid; `657` valid; `658` rejected; no storage-representation constant
  duplicated.
- **U219‑4** `src/mkobi/models/ingestion_batch.py:65`, `:459`. Change: remove `max_length=64` from both tuples,
  keep `min_length=1`. Invariant: no replacement static ceiling; published `maxItems` disappears (no
  deployment-derived `maxItems` anywhere).
- **U219‑5** `src/mkobi/db/repositories/ingestion_batch_repo.py:66-67`. Change: remove the duplicate
  `settings.max_members` comparison so the service is the single policy authority; if
  `create_admission(admission, settings, db)` changes shape, update the Protocol at
  `src/mkobi/interfaces/repository_interfaces.py:34` (L‑7). Invariant: the repository still enforces identity
  uniqueness and `_ready()`'s `count(*) == expected_members` (`:124-137`).
- **U219‑6** `src/mkobi/workers/ingestion_batch_worker.py:351-366`. Change: rebuild `BatchAdmission` from stored
  rows without a DTO ceiling; validate ordinal contiguity/uniqueness and compare the member count to the persisted
  `expected_members`; on genuine corruption raise the owned typed failure so settlement is `FAILED` (no raw
  `pydantic.ValidationError` escaping the job). Invariants: no publication on corruption; a valid >64 inventory
  prepares normally.
- **U219‑7** `src/mkobi/data/processing/package_batch.py:721-724`. Change: delete the live `max_members` check.
  Invariant: no other preparation setting is re-read here (220 owns budgets).
- **U219‑8** tests. `tests/dashboard_packages/test_batch_api.py`: 1 / default / custom / 500 / 501 through both
  direct service and HTTP; 501 returns 422 problem+json **without** `acquire_dashboard_rebuild_lock` being called
  (spy, not row counts — L‑6) and without inserts; authorization still enforced; no static `maxItems` in the
  published schema. `tests/dashboard_packages/test_batch_preparation.py`: a prepared worker reads >64 persisted
  members after the deployment count is lowered; corrupt inventory fails safely. `tests/test_config.py`: bounds
  incl. `657` accepted / `658` rejected. `tests/test_managed_import_env.py:382-387`: the "80 is invalid"
  assertion is replaced by a value above the derived ceiling (L‑7).
- **U219‑9** docs (R‑1): `docs/11-guides/docker-capacity.md:52` and `:211` → "default 64; up to 657 supported
  (derived from the 2 MiB request envelope); 500 is the qualified operator value". No other doc.

Out of scope: budget snapshots (220), capability publication (222), any Compose change.

### 3.4 Task 220 — freeze accepted workload budgets

Inputs: `.ai/tmp/audit-217-222.md` §2/220, §3.4.

- **U220‑1** `src/mkobi/models/ingestion_batch.py` (beside `MemberPreparationCounts`, `:181-231`). Change
  *(proposed)* `AcceptedExecutionPolicy`: `version: Literal[1]` first, then `max_member_compressed_bytes`,
  `max_total_compressed_bytes`, `max_member_expanded_bytes`, `max_total_expanded_bytes`,
  `max_intermediate_bytes`, `max_aggregate_rows`, `execution_duration_seconds`; `ConfigDict(frozen=True,
  extra="forbid")`. Invariants: no secret, no full settings, no field beyond the admitted set.
- **U220‑2** same file. Change *(proposed)* `accepted_execution_policy_of(payload)` mirroring
  `member_counts_of`/`coverage_of` (`:188-217`, `:421-433`): `None` for NULL, the model for version 1, typed owned
  error otherwise (R‑8).
- **U220‑3** one shared helper *(proposed)* `effective_member_compressed_limit(config, policy)` returning
  `min(config.max_file_size, policy.max_member_compressed_bytes)`, consumed by the service upload path
  (`services/ingestion_batch_service.py:431-452`) **and** preparation (`data/processing/package_batch.py:756-806`)
  (R‑9). Invariant: the literal `min(...)` exists once.
- **U220‑4** legacy resolver: NULL policy derives the same field set from live settings through one named path,
  used by upload, preparation and status. Invariant: no fabricated historical snapshot, no backfill.
- **U220‑5** `src/mkobi/db/repositories/ingestion_batch_repo.py:60-103` `create_admission`. Change: persist the
  snapshot in the admission transaction via 217's column. Invariant: atomic with `admission_deadline`/`expires_at`;
  no separate commit.
- **U220‑6** `services/ingestion_batch_service.py:431-452`, `data/processing/package_batch.py:756-806`,
  `:85-102`. Change: compressed/expanded/intermediate/aggregate budgets read from the admitted policy (never live);
  `chunk_rows` stays live but is capped by the admitted row budget; lease/heartbeat/DB timeouts stay live.
- **U220‑7** `src/mkobi/workers/ingestion_batch_worker.py:351-366`. Change: load the policy with the admission and
  pass it into preparation; expose the admitted duration for 221. Invariant: legacy NULL uses U220‑4.
- **U220‑8** tests. Round-trip exact effective bounds; only allowed fields persisted; usable after env change and
  worker restart; NULL rows follow legacy resolution; positive **and** negative overrides discriminate snapshot vs
  live for upload and preparation; existing byte/row accounting, the 205 typed refusal, partition semantics and
  atomicity still pass.
- **U220‑9** `docs/11-guides/docker-capacity.md`: one table stating which managed values are per-batch snapshots
  and which stay live.

Out of scope: status timing (221), capability fields (222), any new ENV key.

### 3.5 Task 221 — admitted timing for delivery, execution, status

Inputs: `.ai/tmp/audit-217-222.md` §2/221, §3.5; risk 1–2.

- **U221‑1** `src/mkobi/models/ingestion_batch.py` `BatchStatus` (`:480-500`). Change: add `admission_deadline:
  datetime | None` and `server_time: datetime` (proposed types) with docstrings naming the DB clock basis (R‑7) and
  stating that a client derives a remaining window and never rebases.
- **U221‑2** `services/ingestion_batch_service.py:323-329`. Change: project both fields from the transaction's
  `clock_timestamp()`-based read; `observation_window_seconds` = admitted duration +
  `OBSERVATION_SETTLEMENT_ALLOWANCE_SECONDS` (unchanged constant, legacy NULL → live fallback).
- **U221‑3** `src/mkobi/core/task_queue.py` (near `:59-68`). Change: one shared deadline helper *(proposed)*
  `effective_deadline(persisted_deadline, now_db, now_mono)` so delivery and worker use the same clamp.
  Invariants: `MANAGED_DELIVERY_GRACE_SECONDS` and `managed_delivery_timeout` semantics unchanged; no Python clock
  mixed with DB time.
- **U221‑4** `services/ingestion_batch_service.py:487-510` (`_deliver`), `services/ingestion_batch_reconciliation.py:38-49`.
  Change: initial and recovery delivery timeouts derive from the admitted duration.
- **U221‑5** `src/mkobi/workers/ingestion_batch_worker.py:374`, `:453`, `:481-483`. Change: compute **one**
  effective deadline = `min(monotonic now + admitted duration, remaining persisted expiry)` and use it for
  settlement *and* preparation; clamp to `batch.expires_at`; keep ownership/CAS fences and cancellation checks;
  settle expiry through the existing lifecycle paths.
- **U221‑6** tests: `tests/dashboard_packages/test_batch_recovery.py` (supported short/long durations, absolute
  expiry, retry/redelivery parity, restart under changed settings, legacy NULL fallback, cancellation/deadline
  settlement — the file already manipulates `admission_deadline` `:124` and `job_timeout` `:179`);
  `test_batch_publication.py` (no partial publication on a failed/cancelled execution); `test_batch_api.py`
  (consistent deadline/server_time, stable observation advice).
- **U221‑7** do not add `MANAGED_BATCH__ADMISSION_TIMEOUT_SECONDS` to Compose and do not claim a configurable
  admission duration in docs (L‑8).

Out of scope: Compose/template changes (228), capability fields (222).

### 3.6 Task 222 — publish upload capabilities

Inputs: `.ai/tmp/audit-217-222.md` §2/222, §3.6, §6.9.

- **U222‑1** `src/mkobi/models/ingestion_batch.py` (beside `BatchStatus`). Change *(proposed)* `BatchCapabilities`
  with exactly `max_members`, `max_member_compressed_bytes`, `max_total_compressed_bytes`, `accepted_extensions`,
  `admission_timeout_seconds`. Invariant: no settings dump, topology, credentials or unrelated policy.
- **U222‑2** `services/ingestion_batch_service.py`. Change: one shared effective-policy derivation used by create
  and the capability read, including the legacy compressed minimum; read through `managed_target(lock=False)`
  (`:140-145`) only. Invariants: no advisory lock, no `db.add`/`commit`.
- **U222‑3** `src/mkobi/api/routes/ingestion_batches.py`. Change: declare `GET /ingestion-batches/capabilities`
  **before** the dynamic `GET .../{batch_id}` (`:33`), gated by
  `Depends(require_dashboard_write_access)` (`src/mkobi/api/deps.py:657`, verified; pattern
  `processing_configs.py:52,115`), responding `Cache-Control: private, no-store` (L‑9). Invariants: no
  exemption-register entry needed.
- **U222‑4** regenerate `.ai/context/api-inventory.json` with `.\Makefile.ps1 api-inventory` and update
  `docs/99-reference/api-capability-inventory.md:242-247` **in the same commit** (L‑9). Invariants:
  `tests/test_agent_entry_documentation.py:301-334` and `tests/test_dashboard_scope_access_sweep.py:391-456` stay
  green; the generator now emits `dashboard:edit` for the new route, not `service:ingestion-batch(edit)`.
- **U222‑5** `tests/dashboard_packages/test_batch_api.py`. Change: route resolves 200 and does not fall through to
  `{batch_id}`; authorization for viewer/editor/unmanaged; no lock (spy `acquire_dashboard_rebuild_lock`); no
  writes; exact field set; legacy compressed minimum reflected; cache header asserted.

Out of scope: client consumption (224), inventory-generator classifier changes as a substitute for the dependency.

### 3.7 Task 227 — remove redundant packaged YAML defaults

Inputs: `.ai/tmp/audit-226-234.md` §2/227 value table, §5.2, §8.7, §8.10.

- **U227‑1** `src/mkobi/config.py:1087-1091`. Change: extract the inline
  `Path(__file__).parent / "settings" / "app.yaml"` into a private module-level helper/constant used by the YAML
  source (R‑10). Invariants: no ENV key, no new `Settings` field, source priority unchanged
  (`settings_customise_sources` `:1059-1100`).
- **U227‑2** `src/mkobi/settings/app.yaml` — every entry listed in the audit's value table is removed (all proved
  duplicates); the file becomes a comment-only document stating "intentional overrides only" and keeps its
  existing explanatory comments (`:1-16`). Invariants: file still exists (no missing-file behaviour change); no
  real value, no secret.
- **U227‑3** `src/mkobi/settings/README.md` → short pointer to `docs/06-backend/configuration.md` and the
  configuration standard, keeping only packaged-directory notes (L‑11).
- **U227‑4** `tests/test_config.py`. Change: retarget `test_constructor_kwargs_are_lowest_priority` (`:383-397`)
  at the synthetic YAML seam; rewrite the `app:`/`auto_migrate` string split (`:444-469`) so removal cannot raise
  `IndexError`; rename/retarget the "from YAML" test (`:157-161`); add — effective defaults unchanged, explicit
  synthetic YAML beats the code default, ENV beats YAML, a conflicting synthetic projection is distinguishable,
  and every case uses `_env_file=None` with no real env/secret file.
- **U227‑5** `tests/test_mime_admission_contract.py:57-62`. Change: stop indexing `parsed["upload"]`; assert the
  effective extension default through `Settings` instead (L‑11). Invariant: the admission contract itself is
  unchanged.
- **U227‑6** do not edit `docs/06-backend/configuration.md:49,61,90,347-354` (229 owns) or
  `docker/.env.production:43-44` (228 owns); record in the close-out (§9).

Out of scope: adding any real override, any new setting, any precedence change.

### 3.8 Task 226 — reject incompatible operational settings at startup

Inputs: `.ai/tmp/audit-226-234.md` §3/226 (gaps 1–4), §5.1, §8.1–8.2, §8.9.

- **U226‑1** `src/mkobi/config.py:591` `UploadSettings.max_file_size_mb`. Change: `ge=1, le=1024` derived from
  `CsvLoaderLimit.MAX_FILE_BYTES` (`models/enums.py:209`), so the derived bytes can never exceed the loader bound
  (`models/data.py:347-352`). Invariant: default `100` unchanged; the message names the setting and the derived
  byte bound.
- **U226‑2** `src/mkobi/config.py:276` `DatabaseSettings.lock_timeout_ms`. Change: `ge=0` only, documented that
  `0` means unbounded. Invariant: `0` stays legal globally (L‑10); negative values are now rejected at
  construction instead of inside PostgreSQL.
- **U226‑3** `config.py` `coherent_limits` (`:635-652`). Change: add `job_timeout_seconds < lifetime_seconds`.
  Invariants: no existing relation is re-added or reworded; `admission_timeout_seconds` vs `job_timeout_seconds`
  stay independent; `database.lock_timeout_ms` and `managed_batch.db_lock_timeout_seconds` stay separate.
- **U226‑4** finite lock wait at the aggregate-rebuild call site (R‑17). Change: one explicit policy refusal when
  the effective lock wait is `0`/unbounded on that path. Invariants: no global rejection of `0`; no edit to
  `db/advisory_lock.py` semantics; the confirmed call site is recorded in the task evidence.
- **U226‑5** `src/mkobi/core/task_queue.py` beside `MANAGED_DELIVERY_GRACE_SECONDS` (`:59-63`). Change: a pure
  predicate *(proposed)* `delivery_grace_covers(db_statement_timeout_seconds)` that imports nothing from
  `config` (R‑16). Invariant: the `60` literal stays single-sourced; `config.py` does not import `task_queue`.
- **U226‑6** `tests/test_config.py`. Change: real `Settings(_env_file=None)` construction with
  `monkeypatch.setenv`/`delenv` for invalid / exact-bound / valid custom cases; **add explicit `MANAGED_BATCH__`
  isolation** because the base fixture's `clean_env` (`:84-100`) does not cover it and
  `TestManagedBatchSettings` (`:2653`) does not inherit it; assert the default preset and the B07 preset
  (`tests/test_config.py:2774-2786`) pass. `tests/dashboard_packages/test_batch_recovery.py` covers the
  route-finite refusal.
- **U226‑7** invariants: no RAM-ratio reasoning, no "deployed parity" claim, no change to approved defaults or
  B07 values.

Out of scope: observation allowance (R‑15), any Compose key, any enforcement of `0` at construction.

### 3.9 Task 228 — forward supported ENV settings

Inputs: `.ai/tmp/audit-226-234.md` §3/228, §5.3, §6.

- **U228‑1** supported-ENV projection matrix (recorded in the task evidence, and as comments beside the Compose
  blocks): classify the eight unforwarded managed fields (`admission_timeout_seconds`,
  `execution_lease_seconds`, `heartbeat_seconds`, `lifetime_seconds`, `max_attempts`,
  `db_statement_timeout_seconds`, `db_lock_timeout_seconds`, `lease_safety_margin_seconds`), the six
  `DATABASE__*` connection controls and `DATA__*`; the five cleanup/reconciliation fields stay internal.
  Invariant: one classification per key, with restart/recreation requirement recorded.
- **U228‑2** `docker/docker-compose.yml`: forward the approved keys to their actual consumers, with identical text
  in `app` (`:196-204`) and `rq-worker` (`:310-318`) for shared admission policy — including
  `MANAGED_BATCH__ADMISSION_TIMEOUT_SECONDS`, which L‑8 deferred to this task. Invariants: no `env_file:`, no
  wholesale host-ENV import, no new required dev var, defaults equal the owning Python defaults.
- **U228‑3** `docker/docker-compose.override.yml` (`:169-212`, `:251-279`, `:314-316`): dev-only forwarding where
  required; no literal that masks a base entry.
- **U228‑4** templates: `.env.example`, `docker/.env.example`, `docker/.env.development`,
  `docker/.env.production` gain the new supported keys, the "hard cap 64" claims at `.env.example:71` and
  `.env.production:57` are corrected (R‑1), and `.env.production:43-44` stops pointing at `app.yaml`. Invariants:
  no secret is given a value; all four files stay valid dotenv.
- **U228‑5** `tests/test_managed_import_env.py`: extend the existing render matrix — consumer-specific
  projection, API/worker parity for shared policy, defaults preserved, B07 precedence, no forwarding to unrelated
  services. Invariants: render tests still skip where the Docker CLI is absent, and the release lane must not treat
  that skip as success (L‑1). Host/Docker-CLI lane only.
- **U228‑6** `docs/11-guides/docker-capacity.md:52-60`: reconcile the cap claim, add the new keys and the
  recreate-not-restart requirement.
- **U228‑7** frozen: `docker/docker-compose.b07.override.yml` and the approved manifest stay byte-identical;
  `docker/docker-compose.test.yml` and the `tools` service untouched (§6).

### 3.10 Task 229 — generate configuration inventory and ENV reference

Inputs: `.ai/tmp/audit-226-234.md` §3/229, §5.4, §8.4–8.5.

- **U229‑1** `src/mkobi/config.py`: add typed metadata at the owning field/group (classification, unit,
  disclosure, owner, restart requirement) using existing `json_schema_extra`/description conventions, group
  defaults with field exceptions. Invariants: metadata only — no live value, no secret default, no second
  registry, no behaviour change.
- **U229‑2** `.ai/tools/` new generator *(proposed)* `generate_config_catalog.py`: reads `model_fields`, nested
  model classes and `default_factory`; **never** constructs `Settings()` (L‑12); deterministic via
  `SOURCE_DATE_EPOCH`; sorted/canonical output; `--check` compares and writes nothing; derived defaults such as
  `app.version` recorded as derived/unknown; secrets redacted. Invariants: its import graph must not reach
  `mkobi.main` or `magic` (host-runnable property).
- **U229‑3** artifacts: a generated catalog under `.ai/`-owned context or `docs/99-reference/` plus the maintained
  ENV reference, with clearly marked generated blocks; `docs/06-backend/configuration.md` gains the managed-batch
  rows it currently lacks (audit: zero `MANAGED_BATCH__` matches today). Invariants: no live values, relative
  links valid, frontmatter per doc rules, file sizes under thresholds.
- **U229‑4** baseline refresh: re-review the 51 paths changed since the pinned audit `0182982`, including
  `.ai/tools/run_dependency_scan.py`, `tests/test_dependency_scan.py`, `Makefile.ps1`, `renovate.json` and the
  changed docs; record each as represented or explicitly excluded.
- **U229‑5** tests: `--check` fails on drift with concept evidence and leaves the tree unchanged; two generations
  under different ambient ENV are identical; defaults, override provenance, derived formulas and secret redaction
  covered; every reviewed concept represented or excluded with a documented reason (internal constants, contract
  values, derived settings, design tokens).
- **U229‑6** `Makefile.ps1`: only a wrapper target if needed; R‑3 single-writer, 229 before 231.

Out of scope: runtime values, a configuration service, changing source precedence.

### 3.11 Task 230 — read-only deployment configuration verification

Inputs: `.ai/tmp/audit-226-234.md` §3/230, §5.5, §6.

- **U230‑1** `.ai/tools/` new verifier *(proposed)* `verify_deployment_config.py` with modes `local`, `rendered`,
  `runtime` and the scan exit contract `0/1/2/3` (L‑13); no path returns `0` without evidence.
- **U230‑2** rendered mode: parse rendered Compose (never print it), compare the sanitized resolved API/worker
  policy, expected migration head/CHECK integrity, and reuse 218/219 constants plus 226's predicates. Invariant:
  a render is never reported as deployed proof.
- **U230‑3** runtime mode: host only (R‑13), owned disposable project name and ports, inspect actual owned
  services/resources and PostgreSQL connection capacity only where replica/process counts are known.
- **U230‑4** redaction and scope: no secret, no weak digest of a secret, no capacity inferred from a RAM ratio;
  unqualified workload envelopes reported separately.
- **U230‑5** `tests/test_managed_import_env.py`: synthetic rendered overrides distinguishing effective agreement,
  deliberate role mismatch, invalid local values, stale schema, unavailable runtime and actual resource mismatch;
  offline/rendered unit tests must not need Docker (`test-app` skip recorded); the runtime lane is a separate
  required lane.
- **U230‑6** docs: `docs/11-guides/docker-capacity.md` (verification entry point and modes) and
  `docs/10-deployment/deployment.md` (deployment-time usage, exit codes, owned-project rule).

### 3.12 Task 223 — generate TypeScript contracts from backend OpenAPI

Inputs: `.ai/tmp/audit-223-235.md` §2.1, P1, F‑13, F‑14; L‑1, L‑3.

- **U223‑0** run `.\Makefile.ps1 fe-install` before any frontend command (L‑3).
- **U223‑1** `.ai/tools/` new exporter *(proposed)* `export_openapi.py`: copy the loader pattern from
  `generate_api_inventory.py:61-76` (`ENV=test`, `JWT__SECRET_KEY` `setdefault`, `sys.path` insert,
  `from mkobi.main import app`, `app.openapi()`); canonical serialisation (stable key order, no timestamp,
  `SOURCE_DATE_EPOCH`); `--output`; `--check` writes nothing. Invariants: runs in `test-app` only (host has no
  `libmagic`); no lifespan, no DB.
- **U223‑2** `frontend/scripts/` new *(proposed)* `generate-api-types.mjs`: one lockfile-pinned
  `openapi-typescript` in types-only mode producing **one** module under `frontend/src/shared/api/generated/`
  (R‑6); `--check` generates into a temp directory and diffs without touching the tree.
- **U223‑3** `frontend/package.json` (+ `package-lock.json`): pinned devDependency and `generate`/`check` scripts;
  one lockfile regeneration; if `lockfileVersion` flips 2→3, isolate that rewrite in its own commit (R‑12).
- **U223‑4** `frontend/eslint.config.js` and `frontend/vite.config.ts`: add the generated path to the eslint
  ignore and the coverage exclude (L‑3, F‑14). Invariants: thresholds and lint scope elsewhere unchanged; no
  generated file is hand-edited.
- **U223‑5** `.ai/context/commands.md`: document both commands and their lanes (R‑2).
- **U223‑6** `tests/test_openapi.py`: add a test that calls the export function in-process (no shell), pins
  determinism (two calls byte-identical) and asserts `--check` leaves the tree intact. Invariant: new uniquely
  named function (R‑11).
- **U223‑7** invariants: existing authenticated HTTP transport untouched; no secret/default material enters the
  artifact; `npm --prefix frontend run build` is the typecheck gate (L‑3).

### 3.13 Task 235 — unify shared list pagination

Inputs: `.ai/tmp/audit-223-235.md` §2.5, P5, F‑10; R‑14, R‑18.

- **U235‑1** `src/mkobi/models/` (a named shared module): `DEFAULT_LIST_LIMIT = 100`, `MAX_LIST_LIMIT = 1000`,
  `DEFAULT_LIST_SKIP = 0` and one reusable query-parameter factory *(proposed)* `list_pagination_query()`
  publishing the same OpenAPI default/maximum metadata. Invariant: one authority for the number and for the
  published description (the prose "max. 1000" must not be re-typed).
- **U235‑2** substitute the factory in the **twelve** enumerated declarations (R‑14): `admin.py:59/60` and
  `:368/369`; `dashboards_access.py:149/150`; `dashboards_crud.py:64/65` and `:215/216`;
  `dashboards_filters.py:202/203`; `dashboards_graphs.py:156/157`; `filter_values.py:58/59`; `graphs.py:164/165`;
  `layouts.py:157/158`; `processing_logs.py:57/62`; `users.py:105/106`. Invariants: public names `skip`/`limit`
  and the accepted/rejected behaviour are unchanged; no other route file is touched.
- **U235‑3** leave distinct contracts local: `dashboard_package_catalog.py:46-47` (`offset`, default 20,
  `le=100`) and `models/dashboard_query.py:53-54` (body contract 100/200; 232 owns that file).
- **U235‑4** `src/mkobi/models/processing_logs.py:15-16`: bind the default to the shared constant, add no upper
  bound (R‑18).
- **U235‑5** tests: `tests/test_collection_route_bounds.py` keeps its `[1000]` pin (`:284-300`) and gains two
  representative routes × (default applied, 1000 accepted, 1001 rejected, `limit=0` rejected) plus the distinct
  catalogue contract; `tests/test_openapi.py` (R‑11) pins the published default/maximum for the same routes.
- **U235‑6** regenerate artifacts with 223's pipeline; `frontend/src/features/admin/model/useDashboardPackageCatalog.ts:24-25`
  keeps its page size but its comment stops calling a client preference "the server default".

### 3.14 Task 225 — align dashboard and password form contracts

Inputs: `.ai/tmp/audit-223-235.md` §2.3, P3, F‑2, F‑6, F‑7, F‑8; L‑2.

- **U225‑1** `src/mkobi/models/dashboard.py:131`, `:217`. Change: both description fields point at one named
  constant (`200`) so create and update cannot diverge. Invariant: server bound unchanged; `DashboardUpdate.name`
  untouched.
- **U225‑2** `src/mkobi/models/auth.py:118`, `:200`, `src/mkobi/models/user.py:136`. Change: add allow-listed
  `json_schema_extra` public metadata describing the existing policy (minimum length 8, requires an ASCII letter
  and a decimal digit, maximum UTF‑8 bytes = `MAX_PASSWORD_LENGTH`). Invariant: no validation change; the server
  validator stays authoritative; bcrypt's internal byte bound stays internal (L‑2).
- **U225‑3** `src/mkobi/utils/validators.py`: expose the policy values used by U225‑2 as named constants imported
  by the metadata, so metadata cannot drift from validation. Invariant: no rule change (`:149`, `:152`, `:155`,
  `:158`).
- **U225‑4** `frontend/scripts/`: extend 223's generator with the allow-listed constraint projection (description
  `maxLength`, password policy) into the generated module; deterministic, `--check` capable. Invariant: this is
  the mechanism 232 reuses (audit F‑5).
- **U225‑5** `frontend/src/shared/types/formSchemas.ts:31`, `:40`, `:54-63`. Change: create stays 200; update
  `500 → 200` from the projection; the password schema consumes the projected policy with a Python-compatible
  code-point count and a UTF‑8 byte count (`TextEncoder`), the ASCII letter rule and decimal-digit rule.
  Invariants: malformed/unpaired surrogates rejected consistently; no hand-written literal bound.
- **U225‑6** `frontend/src/features/admin/model/dashboardCreation.ts:27`, `:53`, `:66`: bind to the generated
  constant, keeping the deliberate-copy rationale comment.
- **U225‑7** tests: `tests/test_openapi.py` pins the published description `maxLength` and the password metadata
  (new function, R‑11); `tests/test_validators.py` gains 200/201-character and 72/73-byte service-boundary cases;
  `frontend/src/shared/types/__tests__/formSchemas.test.ts` rewrites `:122-125`, `:184-194`, `:209` and adds
  astral-plane and unpaired-surrogate cases. The reversal of `:184-194` is documented as intentional because the
  mirror is now generated (F‑6).

### 3.15 Task 232 — consume managed-query contract projections

Inputs: `.ai/tmp/audit-223-235.md` §2.4, P4, F‑5, F‑9.

- **U232‑1** `frontend/scripts/`: add the option-bound projection section to 225's mechanism (single writer,
  225 first).
- **U232‑2** `frontend/src/features/dashboards/api/managedDashboardApi.ts`: import generated request/response
  shapes and bounds; `clampPageLimit` (`:783-788`) sources its 1/200/100 from the projection; keep the manual
  response validation (`:391-403`), the enumerated-value call (`:977`) and the transport.
- **U232‑3** `frontend/src/shared/types/managedDashboard.types.ts`: remove the confirmed dead mirrors after tracing
  (`QueryChartSelection` `:468-476`, `UnavailableTypedValue` `:124`, `PresentTypedValue` `:130`) and the three
  unused constants (`:41`, `:42`, `:45`); keep structurally referenced types; keep the runtime XOR doc comment
  (`:108-121`) because the backend validator remains authoritative.
- **U232‑4** `src/mkobi/models/dashboard_query.py:48-54`: only add owner-side metadata needed by the projection;
  no bound change. Invariant: 235 does not touch this file (R‑14).
- **U232‑5** tests: the existing 988-line suite passes unchanged; add valid and out-of-bound request cases and a
  regeneration-drift case.

### 3.16 Task 224 — consume capabilities and server deadline in the upload UI

Inputs: `.ai/tmp/audit-223-235.md` §2.2, P2, F‑3, F‑4, F‑11; audit‑217‑222 §2/221, §2/222.

- **U224‑1** capability client in `frontend/src/features/upload/api/`: typed method over the generated contract,
  runtime validation of the small response, cache keyed by API origin/actor/session/dashboard, invalidated on
  authority change.
- **U224‑2** `frontend/src/features/upload/model/managedBatchState.ts:40` and consumers (`:102`, `:196`, `:222`;
  `ui/BatchFileDropzone.tsx:22,115`; `ui/ManagedBatchUploadModal.tsx:44,277`; `index.ts:58`): remove
  `MAX_BATCH_MEMBERS = 64`, inject the effective policy; collapse the never-read duplicate
  `ADMISSION_LIMITS.maxMembers` (`useManagedBatchController.ts:224`, F‑4).
- **U224‑3** `useManagedBatchController.ts:222-233`, `:1543-1546`: local budget derives from the advertised
  admission duration instead of the fixed `110_000`; finite per-request budgets and `maxAdvertisedWindowMs`
  clamp preserved; no security budget silently extended.
- **U224‑4** status anchoring: derive the remaining window once from `server_time` + `admission_deadline` on a
  monotonic clock with a conservative travel allowance; never rebase after a read; never replay a mutation.
- **U224‑5** read-recovery: missing/invalid capability disables Start with a visible recovery state and preserves
  the draft; no 64/unlimited fallback.
- **U224‑6** `frontend/src/features/upload/model/errorMessages.ts:10` and
  `model/__tests__/errorMessages.test.ts:8`: remove the fictitious "maximum 100 MB"; use typed safe server detail
  where available with the neutral fallback at `shared/api/errorMessages.ts:46`.
- **U224‑7** `frontend/src/features/dashboards/ui/managed/useManagedBatchLane.ts:88-102`: thread the policy into
  the controller.
- **U224‑8** tests: 500/501, invalid/stale/changed authority, lowered policy with an open draft vs an accepted
  batch, past deadline, a long admission exceeding 110 s, no rebase/replay; rewrite the hard-coded 64/110 s/100 MB
  assertions (`managedBatchState.test.ts` ×3, `BatchProgress.test.tsx`, `errorMessages.test.ts`,
  `managedBatchAdmission.test.ts`); keep valid smaller batches behaving as today.
- **U224‑9** `docs/07-frontend/architecture.md:270`: replace the "≤ 64 members" statement with the capability
  statement (verified stale at HEAD).

### 3.17 Task 231 — standalone configuration and contract checks

Inputs: `.ai/tmp/audit-226-234.md` §3/231, §5.6; `.ai/tmp/audit-223-235.md` F‑1; L‑1, L‑13.

- **U231‑1** `.ai/tools/` new *(proposed)* `config_check.py` with the two lanes of L‑1: `--offline` (no Docker:
  catalog/ENV drift via 229's `--check`, known policy-copy guards, committed OpenAPI artifact comparison) and
  `--contracts` (runs in the pinned `test-app` image: OpenAPI→TypeScript drift via 223's `--check`). Exit contract
  `0/1/2/3`; a missing Docker engine makes `--contracts` `2`, never `0`.
- **U231‑2** `Makefile.ps1`: add only a standalone `config-check` target; `Invoke-Check` (`:1117-1137`) and its
  deliberate composition stay byte-identical; no new required dev var (L‑13, R‑3).
- **U231‑3** guards with a documented exception list (historical migrations, fixtures, independent oracles,
  design tokens): a removed supported projection, changed generated output, or a restored hardcoded UI limit
  (64 / 110 s / 100 MB) yields `1` with actionable diagnostics.
- **U231‑4** tests: `tests/test_config.py` keeps its Makefile-reading gate assertions green and gains lane
  behaviour tests (drift → non-zero, tree unchanged, `--offline` without Docker succeeds, `--contracts` without
  Docker is non-success and never "skipped = pass").
- **U231‑5** docs `docs/06-backend/configuration.md` and `docs/10-deployment/deployment.md`: exact commands,
  working directory, required tools/ENV, lane split and exit codes; plus the written handoff for 210's owner and
  234 (§3.18).
- **U231‑6** `.ai/context/commands.md`: append the `config-check` rows (R‑2).

### 3.18 Blocked records (no implementation units)

**233 — "Qualify configurable batch imports and configuration parity".** `executor: Codex`,
`type: verification`, `status: blocked`, `depends_on: ['231']`.
Prerequisite: 231 accepted `done`, which itself requires 224, 225, 229, 230, 232, 235 (and transitively 222,
221, 220, 219, 218, 217, 227, 226, 228, 223). The functional premise does not exist at this revision: public DTOs
cap members at 64 (`models/ingestion_batch.py:65`, `:459`), settings cap is `le=64` (`config.py:610`), the browser
hardcodes `MAX_BATCH_MEMBERS = 64` (`managedBatchState.ts:40`) — audit‑226‑234 §7.
Evidence that would unblock: (1) 231 moved to `done/` with an accepted validate gate; (2) at that accepted
revision, no static 64 ceiling remains in DTOs, settings or browser (grep proof); (3) an owned disposable release
baseline recorded (project name, ports, image digests — never `mkobi`/`mkobi-test` or `C:\py_dev\mkobi`);
(4) a deterministic fixture generator producing 500 tiny members and 501 for refusal; (5) manual/agent browser
evidence, since there is no Playwright/Cypress harness. This batch does not implement, and does not claim, any of
it.

**234 — "Integrate configuration checks into hosted release qualification".** `depends_on: ['210','231']`,
`external_prerequisite: Confirmed hosted CI inputs and workflow ownership from task 210.`
Prerequisite: task 210 `done` (its blocker `hosted_ci_inputs` — provider, approved runner, protected branch,
registry access, pilot PR — closed by the CI maintainer) **and** 231 `done`. At HEAD there is no `.github/`
(verified `Test-Path .github` → `False`), no tracked hosted workflow of any kind, `210` is `status: blocked`, and
234's own file entry `.github/ or confirmed CI workflow directory` does not exist. Audit‑226‑234 §5.7, §7.
Evidence that would unblock: the confirmed workflow path, runner, protected branch and one approved pilot
PR/branch from 210; then 231's lane contract (commands, working directory, required tools/ENV, exit codes,
offline vs Docker lanes) wired into that workflow, with one passing and one deliberately failing receipt that
distinguishes failing / skipped / unavailable. Creating a competing pipeline would violate 234's instruction to
reuse 210's workflow.

## 4. Verification strategy

Two lanes only. A task may claim an acceptance criterion **only** from the lane that proves it.

### (a) Lanes that genuinely work on this Windows host

| Lane | Command | Proves |
|---|---|---|
| Frontend install (once, before 223) | `.\Makefile.ps1 fe-install` | `frontend/node_modules` exists (L‑3) |
| Frontend tests | `.\Makefile.ps1 fe-test` / `fe-test-fast <files>` | vitest + jsdom behaviour |
| Frontend lint | `.\Makefile.ps1 fe-lint` | eslint, incl. generated ignore |
| Frontend typecheck | `npm --prefix frontend run build` | the only typecheck gate (L‑3) |
| Compose render | `docker compose -f docker/docker-compose.yml config --format json` and the dev/production forms with synthetic required vars | key projection/parity; parse only, never print |
| Pure-DTO import | `python -c "import mkobi.models.ingestion_batch"`-style checks | model metadata only; no service/app import (libmagic) |
| Config generator (229) / offline lane (231) | the generator's own CLI, `--check` | drift detection without Docker — **provided** its import graph avoids `mkobi.main` and `magic` (L‑12) |

**D‑3 (Tech Lead, verified lane).** `.\Makefile.ps1 lint` and `.\Makefile.ps1 typecheck` run through the dev
`tools` service and abort in pre-flight because this worktree has no `.env`. The accepted substitutes, executed in
the `mkobi-test` project and verified at `a5224669` (ruff `All checks passed!`, mypy `no issues in 148 files`):

```
docker compose -p mkobi-test -f docker/docker-compose.test.yml run --rm --no-deps test-app \
  sh -lc "cd /app && .venv/bin/ruff check --cache-dir=/tmp/ruff_cache src/ tests/ alembic/env.py alembic/versions/ \
  && .venv/bin/mypy --cache-dir=/tmp/mypy_cache src/ alembic/env.py"
```

They must never create a `.env`, never start the `mkobi` project, and never print resolved configuration.

**D‑4 (Tech Lead, verified frozen-artifact check).** `tests/test_managed_import_env.py::test_frozen_acceptance_fixtures_are_unchanged`
hashes `path.read_bytes()` and is skipped inside `test-app` by `@_requires_repo_root_files`, and this Windows worktree
materialises CRLF (`core.autocrlf=true`, no `eol` attribute for `.yml`/`.json`) while the pins are the LF blob
digests. The guard therefore proves nothing in our lanes. The accepted frozen check for every task is the **committed**
content, not the working-tree bytes:

```
python -c "import subprocess,hashlib;print(hashlib.sha256(subprocess.run(['git','cat-file','blob',':<path>'],capture_output=True).stdout).hexdigest())"
```

Expected: `docker/docker-compose.b07.override.yml` → `998a8cd9…bccd7f`; `.ai/plans/codex/29-theiss-b07-approved-bounds.json`
→ `0dd51b11…cd5b5d`. Verified equal at `a5224669`, `69d1c52c`, `88459499` and `ad72103c`. Never "fix" the pins, never
re-normalise the fixtures, never edit the skip.

**D‑5 (Tech Lead, host render lane).** `tests/test_managed_import_env.py` is the only Python file that can run on this
host: it needs stdlib + `pytest` + `yaml` + `pydantic`/settings and imports `mkobi.config` / `mkobi.models.*` inside
tests, never the libmagic graph. Its render tests are skipped in `test-app` (no docker CLI), so Compose-render evidence
must come from the host. Accepted: provision a worktree-local, gitignored `.venv` with `uv sync --frozen`, then run
`uv run --no-sync pytest tests/test_managed_import_env.py -q --no-cov`, proving `mkobi.__file__` resolves inside this
worktree. Fallback: the main checkout's venv with `PYTHONPATH=<worktree>/src` and the same `mkobi.__file__` proof.
No other host pytest lane is claimed, and a render skip is never counted as success (L‑1).

**D‑6 (Tech Lead, 223 renderer ownership).** Task 223 must test the export **in-process, without a shell**, so the
deterministic renderer lives in `src/mkobi/api/openapi_document.py` (one owner: stable key order, no timestamp,
`SOURCE_DATE_EPOCH` support) and `.ai/tools/export_openapi.py` is a thin CLI over it. `tests/test_openapi.py` imports
the module directly; no `sys.path` surgery for `.ai/tools`. The module must not run lifespan or touch the DB.

**D‑7 (Tech Lead, doc size guard).** `docs/10-deployment/deployment.md` is 996 lines against the 1000-line hard threshold.
Task 231 documents `config-check` in `docs/06-backend/configuration.md` (492 lines) and `.ai/context/commands.md`, and
must **not** grow `deployment.md`: a cross-link is allowed only if the file stays ≤ 1000 lines, otherwise the link is
recorded for the closing docs pass, which owns any split.

Caveat stated honestly: **no host pytest lane is claimed in this worktree.** The worktree has no `.venv`
(audit‑217‑222 §5.1); running `C:\py_dev\mkobi\.venv` grades the wrong tree unless paths are pinned, and the
frontend container pins `node:20-alpine` while the host runs Node 24 (audit‑223‑235 P7). Any Python test claim
therefore comes from lane (b). With a locally provisioned worktree venv the same selections would become
host-runnable; that provisioning is an open decision (§11).

### (b) Lanes that must run in the container

| Lane | Command | Proves |
|---|---|---|
| Canonical gate | `.\Makefile.ps1 test` | repo-wide state; render tests appear as skips |
| Focused DB/Redis | `.\Makefile.ps1 test-up` → `.\Makefile.ps1 test-select <paths> -q --no-cov` → `.\Makefile.ps1 test-down` | migration, persistence, worker, transport behaviour |
| Migration drift | `.\Makefile.ps1 migration-check` | `alembic check` only — **not** CHECK parity (L‑5) |
| Inventory drift | `.\Makefile.ps1 api-inventory -Check` | committed inventory matches live routes |
| OpenAPI export / TS generation | the 223 commands inside `test-app` | schema export and contract drift |
| Lint / typecheck (backend) | `.\Makefile.ps1 lint`, `.\Makefile.ps1 typecheck` | changed Python |

### Environment traps (state them in evidence; never work around them)

1. No `libmagic` on the host: any module reaching `services/file_processing.py` fails at **import**, not at
   assertion (`mkobi.main` too). Import errors are not task failures.
2. The test stack is currently down: nothing listens on `15434`/`6381`. Bring it up for DB/Redis selections.
3. Host `REDIS__PORT` defaults to `6379` in `tests/conftest.py:176-177` while the test stack publishes `6381`;
   a host run needs it exported explicitly. Container runs set `REDIS__HOST/port` themselves.
4. `addopts` carries `--cov-fail-under=65` (`pyproject.toml:191`): every focused run uses `--no-cov`, otherwise a
   correct narrow selection fails on coverage.
5. `test-app` has **no docker CLI**: render tests skip there, so the canonical gate proves "nothing else broke",
   never a render claim. Conversely a skipped required lane is non-success (L‑1, L‑13).
6. `migration-check` needs the test stack running.
7. `mkobi_app` must pre-exist in `test-db`; if pytest reports the role missing, run `.\Makefile.ps1 test-reset`
   once.
8. `.\Makefile.ps1 config` / `config-test` print resolved secrets — never paste output; parse only.
9. Never run against `-p mkobi` or `-p mkobi-test` for a disposable probe, and never touch the checkout at
   `C:\py_dev\mkobi` (R‑13).

### Per-task gates

Legend: **C** = `test-app` container (`test-select … -q --no-cov`, or `test`), **H** = host-native, **R** = Compose
render (host Docker CLI, no daemon work), **G** = the task's own generator/verifier CLI.

| Gate | Task | Lane | Command / artefact | Proves |
|---|---|---|---|---|
| G217‑A | 217 | C | `test-select tests/dashboard_packages/test_batch_migration.py -q --no-cov` | fresh/upgrade, >64 retention, invalid count/ordinal/duplicate refusal, downgrade refusal and success |
| G217‑B | 217 | C | same file, `pg_constraint` assertions | live CHECK text equals the ORM expectation (L‑5) |
| G217‑C | 217 | C | `test-select tests/dashboard_packages/test_theiss_installed_release_check.py -q --no-cov`; `.\Makefile.ps1 migration-check` | single head pin, no autogen drift |
| G218‑A | 218 | C | `test-up`; `test-select tests/dashboard_packages/test_batch_transport.py -q --no-cov`; `test-down` | fits/refusals, declared/absent/misleading length, chunked 413 before decode |
| G218‑B | 218 | C | `test-select tests/dashboard_packages/test_batch_api.py -q --no-cov`; `.\Makefile.ps1 test` | accepted create and unrelated upload unchanged |
| G219‑A | 219 | C | `test-select tests/dashboard_packages/test_batch_api.py -q --no-cov` | 1/default/custom/500/501, no-lock spy, authorization, no static `maxItems` |
| G219‑B | 219 | C | `test-select tests/dashboard_packages/test_batch_preparation.py -q --no-cov` | >64 prepared after lowering, corruption fails safely |
| G219‑C | 219 | C | `test-select tests/test_config.py tests/test_managed_import_env.py -q --no-cov` | derived bound (657/658), updated 80-case |
| G219‑D | 219 | C | `.\Makefile.ps1 test` | repo-wide state |
| G220‑A | 220 | C | `test-select tests/dashboard_packages/test_batch_api.py tests/dashboard_packages/test_batch_preparation.py -q --no-cov` | round-trip, legacy NULL, positive/negative snapshot-vs-live discrimination |
| G220‑B | 220 | C | `test-select tests/dashboard_packages/test_batch_publication.py -q --no-cov`; `.\Makefile.ps1 test` | accounting, 205 typed refusal, partition, atomicity |
| G221‑A | 221 | C | `test-select tests/dashboard_packages/test_batch_recovery.py -q --no-cov` | durations, expiry clamp, redelivery parity, restart, legacy fallback, settlement |
| G221‑B | 221 | C | `test-select tests/dashboard_packages/test_batch_publication.py tests/dashboard_packages/test_batch_api.py -q --no-cov` | no partial publication; deadline/server_time consistency |
| G221‑C | 221 | C | `.\Makefile.ps1 test` | repo-wide state; assert no Compose key was added (L‑8) |
| G222‑A | 222 | C | `test-select tests/dashboard_packages/test_batch_api.py -q --no-cov` | route resolution, authorization, no lock/write, exact fields, cache header |
| G222‑B | 222 | C | `.\Makefile.ps1 api-inventory -Check`; `test-select tests/test_agent_entry_documentation.py tests/test_dashboard_scope_access_sweep.py -q --no-cov` | inventory/doc/gate parity |
| G222‑C | 222 | C | `.\Makefile.ps1 test` | repo-wide state |
| G227‑A | 227 | C | `test-select tests/test_config.py tests/test_mime_admission_contract.py -q --no-cov` | defaults unchanged, YAML/ENV precedence, synthetic negative control, no real env |
| G227‑B | 227 | C | `.\Makefile.ps1 test` | repo-wide state |
| G226‑A | 226 | C | `test-select tests/test_config.py -q --no-cov` | invalid / exact-bound / valid custom, default and B07 presets, `MANAGED_BATCH__` isolation |
| G226‑B | 226 | C | `test-select tests/dashboard_packages/test_batch_recovery.py -q --no-cov` + the grace predicate test | route-finite refusal; grace relation rejects a consuming statement timeout |
| G226‑C | 226 | C | `.\Makefile.ps1 test` | repo-wide state |
| G228‑A | 228 | R + G | `docker compose … config --format json` for base/dev/production with synthetic vars, parsed assertions | consumer-specific projection, API/worker parity, preserved defaults, B07 precedence |
| G228‑B | 228 | C | `.\Makefile.ps1 test` | repo-wide state; render file's skip recorded, never counted as success |
| G228‑C | 228 | H | frozen digests; dotenv parse of the four templates | B07/hermetic untouched; no secret value |
| G229‑A | 229 | G | generator `--check` | drift detected, tree unchanged |
| G229‑B | 229 | G | two generations under different ambient env | byte-identical output |
| G229‑C | 229 | C | `test-select tests/test_config.py -q --no-cov`; `.\Makefile.ps1 test` | settings unaffected; repo-wide state |
| G230‑A | 230 | G | verifier `local` + `rendered` synthetic cases | agreement / role mismatch / invalid values / stale schema distinguished; no Docker needed |
| G230‑B | 230 | R + owned runtime | verifier `runtime` on an owned disposable project | resource and connection claims; unavailable ⇒ `2` |
| G230‑C | 230 | C | `.\Makefile.ps1 test` | repo-wide state |
| G223‑A | 223 | C | exporter run twice; `--check` | byte-identical generation; stale artifact fails and tree intact |
| G223‑B | 223 | H | `.\Makefile.ps1 fe-install`; `npm --prefix frontend run build` | the only typecheck gate (L‑3) |
| G223‑C | 223 | H | `.\Makefile.ps1 fe-lint`; `.\Makefile.ps1 fe-test` | lint/coverage with generated exclusions |
| G223‑D | 223 | C | `.\Makefile.ps1 test`; `.\Makefile.ps1 api-inventory -Check` | repo-wide state; inventory untouched by 223 |
| G235‑A | 235 | C | `test-select tests/test_collection_route_bounds.py tests/test_openapi.py -q --no-cov` | accepted/rejected boundaries, published default/max, distinct catalogue kept |
| G235‑B | 235 | H | `.\Makefile.ps1 fe-test`; `npm --prefix frontend run build` | catalog hook unchanged; generated contract compiles |
| G235‑C | 235 | C | `.\Makefile.ps1 test` | repo-wide state |
| G225‑A | 225 | C | `test-select tests/test_openapi.py tests/test_validators.py -q --no-cov` | published metadata, 200/201 chars, 72/73 bytes |
| G225‑B | 225 | H | `.\Makefile.ps1 fe-test`; `npm --prefix frontend run build` | projection consumed, Unicode boundaries, types compile |
| G225‑C | 225 | G | generator `--check` | projection drift fails |
| G232‑A | 232 | H | `.\Makefile.ps1 fe-test` (`managedDashboardApi.test.tsx` + suite) | behaviour preserved, bounds valid/out-of-bound |
| G232‑B | 232 | H + G | `npm --prefix frontend run build`; generator `--check` | compiles; regeneration drift detected |
| G224‑A | 224 | H | `.\Makefile.ps1 fe-test` (upload feature suites) | 500/501, stale capability, lowered policy, past deadline, no rebase/replay, copy |
| G224‑B | 224 | H | `.\Makefile.ps1 fe-lint`; `npm --prefix frontend run build` | lint + the only typecheck gate |
| G224‑C | 224 | C | `.\Makefile.ps1 test` | backend regression for the consumed contract |
| G231‑A | 231 | G | `config-check --offline`, asserting the lane makes no Docker invocation | offline lane works and needs no Docker |
| G231‑B | 231 | C | `config-check --contracts` in the pinned image; and once with the engine unavailable | drift fails closed; unavailable ⇒ `2`, never `0` |
| G231‑C | 231 | C | `test-select tests/test_config.py -q --no-cov`; `.\Makefile.ps1 test` | gate wiring preserved, composition unchanged |

### Batch-level gates

| Gate | Command | When |
|---|---|---|
| G‑BATCH‑1 | `.\Makefile.ps1 test` at HEAD after 231 | every task boundary, and at close |
| G‑BATCH‑2 | `.\Makefile.ps1 lint`, `typecheck`, `fe-lint`, `fe-test`, `npm --prefix frontend run build` | at 231 and at close |
| G‑BATCH‑3 | `.\Makefile.ps1 migration-check`, `api-inventory -Check` | after 217, 222, 225, 235, 231 |
| G‑BATCH‑4 | frozen-artifact digests + `git diff --stat` review (§6) | start and end of every task |
| G‑BATCH‑5 | `config-check --offline`, then `config-check --contracts` | after 231 |
| G‑BATCH‑V | Validator batch acceptance | after 231 |

## 5. Failing-before evidence policy

Almost every assertion in this batch is new behaviour, so "failing before" applies only where an existing test
asserts the old value and must be seen red first: `tests/test_managed_import_env.py:382-387` (219),
`tests/test_config.py:383-397`/`:444-469` and `tests/test_mime_admission_contract.py:57-62` (227),
`tests/dashboard_packages/theiss_installed_release_check.py` head pin (217), the hard-coded 64/110 s/100 MB
frontend assertions (224), `tests/test_collection_route_bounds.py:284-300` (235).

Required approach (choose one, record which):

- Preferred: an **isolated worktree** at immediately-before HEAD (`git worktree add <dir> <sha>`), run the
  selection there, capture the red output, remove the worktree.
- Acceptable: path-scoped `git stash push -- <explicit paths>` immediately followed by `git stash pop`, with the
  red run performed between the two and the pop verified before any edit resumes.

Forbidden: unscoped `git stash`, `git stash drop` of a stash not created for this purpose, `git checkout -- <path>`,
`git restore`/`git reset --hard` on paths the agent did not edit, `git add -A`, `git add .`, `git commit -a`,
"revert from memory", and any reliance on `.ai/tmp` being tracked (it is gitignored).

Proof of restoration (record in the task evidence, every time): `git rev-parse HEAD` unchanged, `git status
--porcelain` byte-identical to the pre-run snapshot, and SHA-256 of each touched path equal to its pre-run value.
No failing-before run may leave the working tree dirty.

## 6. Frozen artifacts and structural guards

Frozen — byte-identical, digest-checked at the start and end of every task:

| Artifact | Guard |
|---|---|
| `docker/docker-compose.b07.override.yml` | SHA-256 `998a8cd9…bccd7f` pinned in `tests/test_managed_import_env.py:46` |
| `.ai/plans/codex/29-theiss-b07-approved-bounds.json` | SHA-256 `0dd51b11…cd5b5d` pinned at `:47` |
| `docker/docker-compose.test.yml` | hermetic project; no managed-batch keys, no `include:` of the base file |
| `Makefile.ps1` `Invoke-Check` (`:1117-1137`) | composition `lint, typecheck, fe-lint, fe-test, migration-check` unchanged (L‑13) |
| B07 `MAX_MEMBERS: "35"` | `docker/docker-compose.b07.override.yml:25`; `tests/test_managed_import_env.py:333` asserts `batch.max_members == 35` |
| 35-member compatibility claim | preserved; the configurable route uses env/base configuration, the overlay still wins when applied last |
| `docker/docker-compose.override.yml` | no literal that masks a base key |
| `tools` service | `network_mode: none`, no Docker socket (R‑13) |
| nginx edge cap | `client_max_body_size ${NGINX_CLIENT_MAX_BODY_SIZE}` default `512m` (`docker/docker-compose.yml:413`) untouched; the 2 MiB guard is process-scoped |

Acceptance values of record: default `64`, qualified operator value `500`, refusal at `501`, derived ceiling
`657`, request envelope `2 MiB`, edge cap `512m`. No task may "unify" 64 with 35.

## 7. Shared-file coordination and single-writer rule

**Rule:** one task writes a given file per commit; the batch order in §2 is the serialisation mechanism. A task
touches only the symbols its units name and must not reformat, reorder imports across, or "tidy" another task's
region.

| File / directory | Writers (in order) | Note |
|---|---|---|
| `src/mkobi/models/ingestion_batch.py` | 218 → 219 → 220 → 221 → 222 | distinct symbols per task (R‑4) |
| `src/mkobi/services/ingestion_batch_service.py` | 219 → 220 → 221 → 222 | admission, budgets, timing, capabilities |
| `src/mkobi/api/routes/` | 222 (`ingestion_batches.py`), 235 (twelve files, R‑14) | no directory-wide edit |
| `src/mkobi/db/models/ingestion_batch.py` | 217 only | ORM, distinct from the DTO file |
| `src/mkobi/config.py` | 219 → 226 → 229 | bound, validators, metadata |
| `tests/test_config.py` | 219 → 227 → 226 → 229 → 231 | each adds uniquely named tests |
| `tests/test_openapi.py` | 223 → 235 → 225 | R‑11 |
| `tests/test_managed_import_env.py` | 219 → 228 → 230 | L‑7, templates/render/verifier |
| `frontend/src/shared/api/generated/**` | 223 → 235 → 225 → 232 → 224 | generated; never hand-edited |
| `frontend/scripts/**` | 223 → 235 → 225 → 232 (231 later) | one generator, incremental sections |
| `frontend/package.json`, `frontend/package-lock.json` | 223 only | later lanes re-install, never re-lock |
| `frontend/eslint.config.js`, `frontend/vite.config.ts` | 223 only | L‑3, F‑14 |
| `frontend/src/features/dashboards/api/managedDashboardApi.ts` (+ its test) | 232 (and out-of-batch 214–216) | cross-lane; 232 must be scheduled before those or accept a rebase |
| `src/mkobi/models/dashboard_query.py` | 232 (235 must not touch it) | R‑14 |
| `Makefile.ps1` | 229 → 231 | R‑3 |
| `.ai/tools/**` | 223 → 229 → 230 → 231 | sequential additions |
| `.ai/context/commands.md` | 223 → 231 | R‑2 |
| `.ai/context/api-inventory.json`, `docs/99-reference/api-capability-inventory.md` | 222 (regenerates/updates); 223 may add a sibling artifact | same commit per task |
| `docs/11-guides/docker-capacity.md` | 219 → 220 → 228 → 230 | R‑1 |
| `src/mkobi/settings/*` | 227 only | |
| `docs/07-frontend/architecture.md` | 224 | `:270` |
| `src/mkobi/core/task_queue.py` | 221 → 226 | deadline helper, grace predicate |
| `src/mkobi/models/processing_logs.py` | 235 only | distinct from `api/routes/processing_logs.py` |

Ownership/tree guards: preserve `.ai/plans/codex/theiss-roadmap.md`, plan 79, plan 80 and every untracked
`.ai/tasks/todo/` file byte-for-byte; stage explicit paths only; if a tracked file's content changes between read
and write, stop and report rather than reconcile silently.

## 8. Stop conditions

Report, do not improvise. Each leaves the task in `todo/` with evidence.

1. **217** — the migration chain shows a second head, a missing `000000000005`, or a pre-existing
   `000000000006`/`000000000004`. Stop; the numbering premise (L‑4) is invalid.
2. **217** — downgrade cannot refuse without first mutating schema or data in the same transaction. Stop; do not
   accept "mostly refusing".
3. **217** — a CHECK assertion must be relaxed to pass. Stop; `alembic check` is not a substitute (L‑5).
4. **218** — the guard cannot be attached to create alone without a second route declaration or a sub-router.
   Stop before adding a global middleware.
5. **218** — proving "before decode" would require timing. Stop; the instrumented-parser seam is mandatory.
6. **218** — the guard would apply to multipart member upload. Stop; that is a scope change.
7. **219** — the reorder changes behaviour of `finalize`, `load`, `clear`, worker or `publish_prepared`. Stop;
   those methods are shared and out of scope.
8. **219** — "no lock" can only be shown by row counts. Stop; spy `acquire_dashboard_rebuild_lock` (L‑6).
9. **220** — an existing read site cannot be moved off live settings without changing a documented behaviour
   other than U220‑3's minimum. Stop and report the site.
10. **221** — a single effective deadline cannot be shared by settlement and preparation without a second clock
    basis. Stop; do not mix Python time with DB time (R‑7).
11. **226** — more than one plausible "aggregate-rebuild" call site remains (R‑17). Stop and report the
    candidates instead of enforcing on all of them.
12. **226** — closing the gap requires rejecting `DATABASE__LOCK_TIMEOUT_MS=0` globally. Stop; `0` is documented
    behaviour.
13. **227** — removing an entry changes an effective default for any preset. Stop; the entry is not redundant.
14. **228** — forwarding a key needs editing the B07 overlay or the hermetic test stack. Stop.
15. **229/231** — the generator cannot avoid `Settings()` (L‑12) or the offline lane needs Docker (L‑1). Stop.
16. **223** — the generated module cannot pass lint/coverage without weakening thresholds. Stop; fix the
    exclusion, not the thresholds.
17. **235** — `tests/test_collection_route_bounds.py`'s `[1000]` pin or a distinct catalogue contract would need
    to change. Stop.
18. **231** — any lane would report `0` after skipping. Stop by definition (L‑1, L‑13).
19. **Any task** — a task YAML would need editing (L‑14), or a frozen digest differs at start (§6).
20. **Any task** — a required lane is unavailable (test stack down and not authorized to start, Docker absent for
    `--contracts`). Report the task `blocked` with host-native evidence; never downgrade the criterion.

## 9. Documentation scope

Per task (owner: Implementor, reviewed by Validator):

| Task | Docs |
|---|---|
| 217 | none in this batch; a constraint-replacement/refusing-downgrade note in `docs/09-database/migration-index-policy.md` is **deferred** to the close-out pass |
| 218 | route docstring only (edge vs process bound) |
| 219 | `docs/11-guides/docker-capacity.md:52`, `:211` |
| 220 | `docs/11-guides/docker-capacity.md` snapshot/live table |
| 221 | DTO docstrings; capacity doc waits for 228 (L‑8) |
| 222 | `docs/99-reference/api-capability-inventory.md:242-247` + regenerated JSON |
| 227 | `src/mkobi/settings/README.md` pointer |
| 226 | none (constants unchanged); documentation is 229's |
| 228 | `docs/11-guides/docker-capacity.md:52-60` + four templates |
| 229 | new configuration reference under `docs/99-reference/` + `docs/06-backend/configuration.md` managed rows |
| 230 | `docker-capacity.md`, `docs/10-deployment/deployment.md` |
| 223 | `.ai/context/commands.md` |
| 235 | `useDashboardPackageCatalog.ts:24-25` comment only |
| 225 | none (behaviour is the documentation) |
| 232 | none |
| 224 | `docs/07-frontend/architecture.md:270` |
| 231 | `configuration.md`, `deployment.md`, `.ai/context/commands.md` |

Deferred to one closing **docs-specialist** pass after 231 (single writer, one commit):

1. `docs/06-backend/configuration.md` narrative corrections owned by 227's removal but written by 229
   (`:49`, `:61`, `:90`, `:347-354`).
2. `docs/09-database/migration-index-policy.md` constraint-replacement and refusing-downgrade rehearsal shape.
3. A managed-batch section in the configuration reference if 229's generated block needs narrative.
4. `frontend/README.md` (still the untouched Vite template, F‑12).
5. Link audit across `docker-capacity.md`, `deployment.md`, `configuration.md`, `docs/07-frontend/**`; frontmatter
   and line-count check (800/1000) for every touched file.

## 10. Notes log

- 2026-12-03 · Plan 81 authored. Inputs read in full: plan 79 (approved), configuration standard, plan 77, the
  three signed audits, `.ai/context/commands.md`, `AGENTS.md`, doc-maintenance rules, and all 19 task YAMLs.
- Evidence revision for every audit anchor: `55ed27094f2b97754cc0e119df78a9af531b1298`. Verified at plan time:
  HEAD equals that revision, tree clean, `alembic/versions/` = `000/001/002/003/005` (no `004`), `.github` absent,
  `frontend/node_modules` absent, `.ai/plans/` has no 81.
- Re-verified line numbers not spelled out by the audits: `config.py:276/591/610/620/624/636/1259`;
  `models/ingestion_batch.py:65/126/459/480/500`; `docker-capacity.md:31/52/211`; `Makefile.ps1:1117-1137`
  (`Invoke-Check`) and `:1992-2013` (dispatch); `api-capability-inventory.md:240-248`;
  `docs/07-frontend/architecture.md:270`; `tests/test_managed_import_env.py:46-47/333/387/401`;
  `tests/test_collection_route_bounds.py:284-300`; `docker-compose.override.yml:42`; `task_queue.py:22`.
- **Batch-size correction:** the user's list is 19 tasks, 217–235 inclusive. Two of them are blocked and receive
  no implementation units: **233** (Codex-owned `verification`; predecessor 231 undone; the 500-member public
  flow does not exist) and **234** (`depends_on` 210, which is `status: blocked` with an open `hosted_ci_inputs`
  blocker, and no `.github/` or any hosted workflow exists at this revision). Implemented tasks: **17**.
- 217–222 anchors are the audit's, including the two "external edge" files the task `files:` lists omit
  (release-check pin, `tests/test_managed_import_env.py`, `docs/11-guides/docker-capacity.md`,
  `interfaces/repository_interfaces.py`). R‑1 adds `docker-capacity.md:211`, found while verifying L‑7.
- 223–235 anchors are that audit's, including the undeclared `224 → 221` edge (F‑3), the `225 → 232` soft edge
  (F‑5), the scoped password-file extension (F‑2, L‑2) and the missing frontend `typecheck` (F‑13, L‑3).
- 226–234 anchors are that audit's; R‑16/R‑17 resolve its two open planning questions (grace ownership, finite
  lock placement) without touching `db/advisory_lock.py` or importing `task_queue` from `config`.
- Plan 79's implementation table marks 219–235 "Blocked"; that is the pre-implementation dependency state, not a
  finding. This plan schedules them; the YAML `status` fields are not modified (L-14).
- 2026-12-04 · **Close-out.** All 17 implementable tasks are committed and the independent batch Validator
  (`.ai/tmp/validate-217-235.md`) returned 15 pass / 3 pass-with-findings (221, 222, 228) / 0 fail, with every task
  YAML move verified byte-identical and all 18 commits scope-clean. Routed and resolved: V-01/V-02/V-03/V-16 in one
  documentation pass (204 relative links and anchors re-verified, `deployment.md` held at 999 lines, generated blocks
  untouched); V-05/V-06 in `acf741b0` (catalog generation routed through the `ProcessRunner` seam; an unavailable
  generator now exits `2`, never `1`, with the drift path still proven `1` and restored by SHA-256); V-09 in
  `7c1daa2d`; V-07 satisfied by an executed host receipt for 228's two remaining assertions (3 passed, revision
  `ad61c12a`). Accepted with recorded rationale, not fixed: V-04 (duplicated projection allow-list — mitigated by the
  required `--contracts` lane; follow-up), V-08 (pre-existing `test_external_cancellation_is_not_settled` flake,
  introduced by `f47ae37f`, outside this batch), V-11/V-12/V-13 (`config.py` 2304 lines, `config_check.py` 1243 lines,
  container-export/host-Node split — all judged acceptable now, with a split trigger recorded).
- 2026-12-04 · **Blocked, not attempted.** 233 is `executor: Codex`, `type: verification`: its declared dependency
  231 is now in `done/`, but it needs an owned disposable release baseline (project, ports, image digests), real
  DB/API/worker/browser evidence for 500 and 501 tiny members, lowered-settings/restart/legacy-fallback evidence and a
  35-member compatibility regression; the repo has no Playwright/Cypress harness. Nothing in this batch can honestly
  sign it. 234 remains blocked on task 210 (`hosted_ci_inputs` open, CI maintainer) and on the absence of any `.github/`
  or tracked hosted workflow; 231's handoff section is the only deliverable available, and inventing a competing
  pipeline would violate 234's instruction.
- 2026-12-04 · **Reported, not fixed (out of scope).** Pre-existing documentation/code disagreements found during the
  docs pass: `docs/07-frontend/architecture.md` states React 18+/MUI v5 while `frontend/package.json` pins React 19.2.5
  and MUI 9.x; `docs/07-frontend/frontend-security.md` still describes the dev server on port 3000 rather than 5173;
  `docs/08-security/security-overview.md` qualifies `.env` as development-only although `Settings` loads it in every
  tier. Also pre-existing: the cancellation/deadline ambiguity behind V-08.

## 11. Open decisions for the Tech Lead

1. **Host Python lane provisioning.** This worktree has no `.venv`. Confirm that all Python evidence comes from
   `test-app` (my recommendation: yes, container-only, with the host lanes limited to frontend + Compose render +
   the Docker-free generators), or authorize one `uv sync` in the worktree to enable plan-77-style host pytest
   selections for the cheap model/settings files.
2. **229 artifact placement.** Confirm the generated ENV reference *replaces* the hand-maintained ENV table in
   `docs/06-backend/configuration.md` (one SSOT section, generated) or *coexists* as a separate
   `docs/99-reference/configuration-reference.md` with `configuration.md` reduced to prose and a link. My
   recommendation: generated blocks inside `configuration.md` with stable markers, plus the catalog JSON under
   `.ai/context/`, because 231's `--offline` drift check then has one target per concept.
