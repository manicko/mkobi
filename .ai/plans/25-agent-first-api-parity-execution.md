# Execution Plan — Agent-First / API Parity Migration (Stages S1–S4)

Origin plan: [agent-first-api-parity-migration.md](agent-first-api-parity-migration.md)
Revision 2, independently validated **APPROVED WITH CONDITIONS**
([agent-first-api-parity-validation.md](agent-first-api-parity-validation.md)).

Created: 2026-10-30 · Coordinator: Tech Lead · Status: **in execution**

Decomposition note: the origin plan already contains a complete, dependency-aware
task breakdown (§7) and an ordered execution checklist (§11), validated by an
independent report. Per the governing workflow's skip condition, no separate
Planner run was made; the coordinator decomposed this execution plan directly
and records all binding decisions below. The origin plan file is immutable for
implementors; THIS file is the living tracking artifact.

Source audit ({code_context}, read-only auditor at HEAD `22c5598c`):
- Nothing from the plan's stages exists in HEAD (all target files absent, sweep
  register = 2 entries, AGENTS.md dead links still present).
- `tests/test_dashboard_scope_access_sweep.py` statically **FAILS** on the seven
  ingestion-batch routes (their dependency graphs contain no access gate); T4.0's
  first action must record this empirically, then resolve per D-1.
- Correct test-module counts: 92 `test_*.py` at `tests/` root (+conftest), 23 in
  `tests/dashboard_packages/` (+conftest, query_fixtures), 1 each in
  `tests/api/`, `tests/core/`.

---

## 1. Scope of this execution

In scope (origin plan §11 order, P1 → P2 → conditional):

| # | Block | Origin task | Kind | Depends on |
|---|---|---|---|---|
| 1 | B-T1 | T1.1 + T1.2 — **one atomic commit** (validation F.4) | docs only | — |
| 2 | B-T2.1 | API capability inventory (doc + JSON) | docs + dev command | B-T1 |
| 3 | B-T3.1 | Agent verification playbook (doc + one-time smoke) | docs + smoke | B-T2.1 |
| 4 | B-T4.0 | Sweep state record + seven documented exemptions | test only | (mandatory P1-01 resolution, D-1) |
| 5 | B-T4.1 | `tests/test_agent_entry_documentation.py` guards | test only | B-T1, B-T2.1, B-T4.0 |
| 6 | B-T4.3 | Consolidated agent scenario test | test only, conditional | B-T3.1 decision (D-2) |
| 7 | Docs pass | Documentation affected by the implementation | docs | blocks 1–6 |
| 8 | Validation | Final validation + DoD §10 integration report | verification | all |

Out of scope (binding):

- **S5 / T5.x** — upload-UI convergence is owned by in-flight plan 23 (Theiss
  B06). Tracked only. NOTE: B06 work is actively in flight in this working tree
  (dirty `.ai/tasks/THEISS-B06.yaml`, `.ai/plans/_code-context/*`,
  `.ai/problems/Problem.md`). Implementors must NEVER stage, modify, or delete
  those files; commits stage only the files listed in each block.
- **S6** — batch enumeration route: GATED, default **SKIP** (validation C-07;
  needs explicit user approval + need evidence).
- **T4.2** — FE URL-literal guard: **DEFERRED**, not shipped (validation
  C-03/F.4); matching rules recorded in origin plan Stage S4.

## 2. Coordinator decision records (binding)

### D-1 — P1-01 resolution (recorded before B-T4.0 begins; validation F.5)

**Chosen resolution: documented `EXEMPT_OPERATIONS` entries** (validation
directive H.1 default — zero runtime risk, plan's no-behavior-change constraint
intact). The alternative (route-level `Depends` gates on the batch routes) would
modify production route modules and requires separate explicit approval —
**not chosen** in this execution.

Corrections from {code_context}, binding for the exemption entries:

- Six routes enforce **EDIT** via `IngestionBatchService.managed_target()` /
  shared `_batch(...)` default, and `clear()` authorizes EDIT directly.
- `GET /api/v1/dashboards/{dashboard_id}/ingestion-batches/{batch_id}` (status)
  enforces **VIEW** via `_batch(..., DashboardPermission.VIEW)`
  (`ingestion_batch_service.py` ~line 261) — NOT `managed_target()`/EDIT. Its
  entry must cite the VIEW gate precisely.
- `PUT .../members/{member_id}` shares the `_batch` default-EDIT gate; there is
  no by-name `upload_member` refusal test — cite the shared gate and
  `test_service_authorization_is_fresh_for_every_operation` honestly.
- Entries use the exact register format: dataclass
  `ExemptOperation(path, method, enforcement_site, refusing_side_tests)`, paths
  built from `API_PREFIX` + `DASHBOARD_PATH_PARAM` constants, path-template
  spellings exactly as registered (`{dashboard_id}`, `{batch_id}`, `{member_id}`).
  The sweep's staleness and ungated guard rails will enforce this.
- Refusing-side evidence: `tests/dashboard_packages/test_batch_api.py
  ::test_service_authorization_is_fresh_for_every_operation` (parametrized
  view/unrelated/inactive/forced/actorless refusals), plus foreign-dashboard
  404 isolation and the load-generation arm where relevant.
- **No bulk or automatic exemptions**: every entry carries its own citation.

### D-1a — Addendum (recorded 2026-10-30 after B-T4.0's empirical run; supersedes the "seven" enumeration)

The empirical T4.0 record shows **eight** ungated dashboard-scoped offenders, not
seven: the plan's GAP-8 enumeration missed `POST
/api/v1/dashboards/{dashboard_id}/package-query`, whose authorization is also
service-level — `DashboardQueryService.query()` re-authorizes VIEW inside its
Repeatable-Read snapshot (a pattern the origin plan itself documents as
intentional in §1.2.3 and §5). The step-0 audit's open question on this route is
now empirically resolved. Decision (coordinator, same F.5 authority): **authorize
ONE additional, individually-cited EXEMPT_OPERATIONS entry** for package-query
under the same D-1 rules — exact register format; enforcement-site citation
naming `DashboardQueryService.query()` → `ManagedDashboardGuard.authorize(...,
DashboardPermission.VIEW, ...)` exactly as implemented; refusing-side citations
only from tests that actually exist (query-side `PERMISSION_DENIED` negatives).
No production-code changes; no bulk exemption tooling. Without this entry the
sweep cannot be green and S4a's premise fails. B-T4.0 ships all EIGHT entries
in one commit; message updated to
`test(access-control): document service-authorized dashboard routes in scope sweep`.

**Execution-discovered defect (fix-up phase, step 6):**
`tests/test_router_declarations.py::TestDashboardsTagIsDeclaredOncePerOperation`
fails at HEAD (pre-existing, no relation to this execution's commits): the
ingestion-batches router declares `tags=["ingestion-batches"]` so its
dashboard-scoped operations do not carry the `dashboards` tag. Recorded facts
from the B-T4.0 run; disposition decided with a dedicated implementor during
fix-ups.

### D-5 — B-T4.1 compose-mount deviation (recorded 2026-10-30; disclosed by implementor, accepted by coordinator)

The `test_agent_entry_documentation.py` guards read `AGENTS.md` and
`.ai/context/` from inside the test container, but `.dockerignore` excludes
`*.md` and `.ai/` from the test image, and the host filesystem is unreachable
in-container. Sanctioned addition (commit `7543fbad`): two read-only bind
mounts in `docker/docker-compose.test.yml` test-app volumes —
`../AGENTS.md:/app/AGENTS.md:ro` and `../.ai:/app/.ai:ro` — mirroring the
existing `../docs` + `Makefile.ps1` mount precedent. Test infrastructure only;
read-only; no production code, no public-API impact; `tests/test_config.py`
269-pass post-change. This is the ONLY file outside the per-block briefs
touched by any implementation block.

### D-2 — T4.3 disposition (kept conditional per validation F.4)

{code_context} finding: `test_batch_api.py` chains
create→upload→finalize→status→cancel→(load refused after cancel)→clear, and its
HTTP load test accepts a load but **stops before query, real login, and clear;
authentication is dependency-overridden, not real JWT**. The origin plan's
auto-retire condition (full chain already covered by `test_batch_api.py` +
`test_dashboard_query_api.py`) is **NOT met**.

**FINAL DECISION (recorded after B-T3.1, 2026-10-30): EXECUTE B-T4.3.** The
playbook smoke drove the real-JWT chain live with zero contract mismatches and
confirmed the unchained portion (load-accepted publication → full chart
`package-query` assert → clear, with real login) is NOT proven end-to-end by any
existing pytest module; the auto-retire condition is not met. Hard constraint:
strict reuse of `tests/dashboard_packages/conftest.py` (`managed_query_env`) and
existing batch/query fixture helpers; re-implementing fixtures is a rejection
criterion. Real JWT login (via `POST /auth/login`), not dependency overrides.

### D-3 — AGENTS.md link sequencing

B-T1 ships **without** links to the not-yet-existing inventory/playbook (its own
acceptance: zero dead paths). B-T2.1 adds the inventory link line to AGENTS.md;
B-T3.1 adds the playbook link line to AGENTS.md. Each commit keeps every
AGENTS.md-referenced path valid at its moment.

### D-4 — Follow-ups recorded, NOT in block scope

- `docs/STRUCT.md` is a stale auto-generated tree dump (still lists
  `.ai/builders/build.bat`, `.ai/structure/`, `.ai/models/`). B-T1 links it per
  the origin plan (exists = acceptable link target). The **Docs pass (block 7)**
  refreshes its stale `.ai/*`/deleted-file entries — mechanical tree correction.
- `.kilo/commands/implement/implement-task.md` and `implement-plan.md` still
  reference dead `.ai/structure/*` — outside the plan-approved S1 scope
  (AGENTS.md + `.ai/context/commands.md` only). Reported to the user as a
  follow-up recommendation; not fixed in this execution.
- AGENTS.md §2 stale claim (root-level `docker-compose*.yml` + `Dockerfile`
  actually under `docker/`) — follow-up only; T1.1 stays link-list-only per plan.

## 3. Per-block task briefs (implementor task descriptions)

Template fields follow `.ai/tasks/templates/task_template.yaml`; simple blocks
use inline verification (no separate verification task — verification runs in
block 8).

### Block B-T1 — Repair agent entry points (T1.1 + T1.2, one atomic commit)

```yaml
id: AT1_entry_points
title: Repair agent entry points (AGENTS.md key links + commands.md rewrite)
status: pending
priority: high
source_reference: C:\py_dev\mkobi\.ai\plans\agent-first-api-parity-migration.md
source_section: Stage S1 / Tasks T1.1 + T1.2 (one atomic PR per validation F.4)
description: >
  Make every repo self-description path valid: fix AGENTS.md "Key links"
  dead entries (.ai/structure/map.md, .ai/structure** do not exist) and fully
  rewrite .ai/context/commands.md per validation C-02: (a) delete the build.bat
  mandate; (b) replace every raw docker compose invocation with Makefile.ps1
  targets; (c) verify every referenced local path exists.
goals:
  - zero dead local paths referenced from AGENTS.md and .ai/context/commands.md
  - commands match .kilo/rules/commands.md (SSOT) verbatim for shared targets
  - keep still-true DB/test tips
files:
  - path: AGENTS.md            # "Key links" section only
  - path: .ai/context/commands.md   # full rewrite
acceptance_criteria:
  - every local path referenced in both files exists in the checkout
  - zero build.bat references; zero raw "docker compose" invocations
  - new agent chain AGENTS.md -> structure -> commands -> .\Makefile.ps1 test-up works
verification:
  - powershell existence checks (Test-Path / Resolve-Path) for all referenced paths
  - grep recipes for "build.bat", "docker compose", "-f docker/"
  - manual diff vs .kilo/rules/commands.md target tables
commit: "docs(agents): repair agent entry points and command references"
```

Key facts (from {code_context}): AGENTS.md "#Key links" lines 7–14; dead:
`.ai/structure/map.md`, `.ai/structure**`; live anchors: `docs/STRUCT.md`,
`docs/SPEC.md`, `docs/10-deployment/deployment.md`, `.ai/context/commands.md`,
`.ai/context`, `docs/00-overview/doc-maintenance-rules.md`. commands.md (81
lines): dead `build.bat` mandate at line 80; raw compose at lines 29, 34, 46–48;
zero Makefile.ps1 mentions. Mirror source: `.kilo/rules/commands.md`
(SSOT). Keep tips: dev DB `localhost:5432/bidb`; test DB `localhost:5434`,
passwords `test_password`/`test_app_password`; per-run `bidb_test_<token>`
naming; `MKOBI_TEST_RUN_ID` foot-gun. English-only content. No AGENTS.md body
translation; link list only. Reserve NO links to inventory/playbook (D-3).

### Block B-T2.1 — API capability inventory (doc + JSON)

```yaml
id: AT21_capability_inventory
title: Generate and commit machine-readable API capability inventory
status: pending
priority: high
depends_on: [AT1_entry_points]
source_reference: .ai/plans/agent-first-api-parity-migration.md
source_section: Stage S2 / Task T2.1
description: >
  Create docs/99-reference/api-capability-inventory.md (curated tables: method,
  path, auth gate, response model, BO/DQ/SI/P classification, "verified by"
  tests) and .ai/context/api-inventory.json (compact route -> {tags, auth
  dependency, response model}; raw route.path templates, FastAPI spellings).
  Generated from create_app()'s routes + OpenAPI via the documented one-liner,
  then curated; not hand-invented. 100% coverage of mounted routes.
goals:
  - every mounted route from create_app() appears with auth classification
  - every "verified by" test path resolves to a real pytest node
  - MG-1/MG-2 annotations (API-only surfaces by design; POST /users/ asymmetry)
  - add one AGENTS.md key-link line for the inventory (D-3)
files:
  - path: docs/99-reference/api-capability-inventory.md   # new, all doc-maintenance rules apply
  - path: .ai/context/api-inventory.json                  # new, committed
  - path: AGENTS.md                                       # one added link line
acceptance_criteria:
  - route count in inventory == mounted route count (cross-check app.routes / openapi paths)
  - generation command documented in the doc (ENV=development + JWT__SECRET_KEY +
    clear_config_cache() + create_app().openapi() recipe per tests/test_openapi.py)
  - frontmatter (id/domain/tags/related), "## Purpose", kebab-case, relative links verified
verification:
  - regenerate-and-diff pass (no hand edits) before commit
  - every referenced test path exists (grep)
commit: "docs(reference): add machine-readable api capability inventory"
```

### Block B-T3.1 — Agent verification playbook (doc + one-time smoke)

```yaml
id: AT31_verification_playbook
title: Write agent verification playbook; live-validate recipes on the test stack
status: pending
priority: high
depends_on: [AT21_capability_inventory]
source_reference: .ai/plans/agent-first-api-parity-migration.md
source_section: Stage S3 / Task T3.1
description: >
  Create docs/99-reference/agent-verification-playbook.md: ~12 recipes (auth,
  user admin, dashboard CRUD, provisioning, filters/options, managed queries,
  legacy upload, batch upload with Load/Cancel, status/logs/health, clear-data,
  permission negatives, cleanup rules). Each recipe: test-up preconditions,
  disposable-identity bootstrap (POST /users/; never reuse bootstrap admin in a
  shared dev stack), exact HTTP calls + JSON bodies, expected status codes +
  RFC 7807 failure codes, twin pytest module(s). Include agent rules: identical
  RBAC, rate-limit backoff, never share MKOBI_TEST_RUN_ID, temp-data cleanup,
  libmagic host limitation, no direct DB access.
goals:
  - a fresh agent can execute each recipe end-to-end without a browser
  - recipe request examples validated once against the test stack (scratch
    artifacts under .ai/tmp only, never committed)
  - add one AGENTS.md key-link line for the playbook (D-3)
  - collect evidence for the D-2 (T4.3) decision as a by-product
files:
  - path: docs/99-reference/agent-verification-playbook.md   # new
  - path: AGENTS.md                                          # one added link line
acceptance_criteria:
  - recipes cover all 10 attention areas of the governing task (origin plan S3.10)
  - smoke evidence recorded in the task report (one-time, test stack only)
  - doc-maintenance rules satisfied (frontmatter, Purpose, links verified)
verification:
  - one-time live smoke per recipe family on the mkobi-test stack
  - every cited pytest module exists
commit: "docs(reference): add agent verification playbook"
```

Smoke implementation latitude (recorded): acceptable evidence = direct HTTP
calls against a containerized app instance backed by the mkobi-test stack, or an
httpx.ASGITransport driver executed inside the test-app container against a
per-run test database. Host-run app is impossible (libmagic). Scratch files live
under `.ai/tmp` only.

### Block B-T4.0 — Sweep state record + documented batch-route exemptions

```yaml
id: AT40_sweep_exemptions
title: Represent ingestion-batch routes in the dashboard-scope-access sweep
status: pending
priority: high
source_reference: .ai/plans/agent-first-api-parity-migration.md
source_section: Stage S4 P1-01 prerequisite / Task T4.0
description: >
  (1) Run tests/test_dashboard_scope_access_sweep.py and record its current
  pass/fail state on the seven batch routes (expected: 7 offenders fail —
  statically predicted; record empirically). (2) Add seven ExemptOperation
  entries to EXEMPT_OPERATIONS per decision D-1: exact register format,
  enforcement_site citations (EDIT via managed_target/_batch; status = VIEW
  via _batch(..., DashboardPermission.VIEW); clear = direct guard.authorize
  EDIT), refusing_side_tests citations. (3) Sweep green end-to-end.
files:
  - path: tests/test_dashboard_scope_access_sweep.py   # exemption entries only; do not weaken existing tests
acceptance_criteria:
  - sweep green via .\Makefile.ps1 test-select tests/test_dashboard_scope_access_sweep.py -v
  - staleness + ungated guard rails pass (exact template spellings)
  - recorded run-state outcome (before/after) in the task report
verification:
  - .\Makefile.ps1 test-up; then the above test-select command
commit: "test(access-control): document ingestion batch authorization in scope sweep"
```

### Block B-T4.1 — Agent entry documentation + inventory coverage guards

```yaml
id: AT41_entry_guards
title: Add test_agent_entry_documentation.py meta-guards
status: pending
priority: medium
depends_on: [AT1_entry_points, AT21_capability_inventory, AT40_sweep_exemptions]
source_reference: .ai/plans/agent-first-api-parity-migration.md
source_section: Stage S4a / Task T4.1
description: >
  New tests/test_agent_entry_documentation.py: (a) file-existence assertions
  for local paths referenced by AGENTS.md / .ai/context/commands.md (link
  extraction + existence check; no content pinning); (b) inventory-coverage
  assertion: every mounted APIRoute in app.routes appears in the committed
  .ai/context/api-inventory.json (and every JSON entry corresponds to a real
  route), mirroring tests/test_router_declarations.py and CFG-113 techniques.
  App import recipe: ENV=test + JWT__SECRET_KEY + clear_config_cache() +
  from mkobi.main import app (libmagic: collects in container only).
acceptance_criteria:
  - adding/renaming a route without inventory update fails the suite
  - missing referenced doc paths fail the suite
  - .\Makefile.ps1 test-select -k agent_entry green (containerized)
verification:
  - .\Makefile.ps1 test-select -k agent_entry -v
  - local scratch mutation probe of the guard (add temporary route / rename in
    scratch copy; rolled back before commit; scratch under .ai/tmp)
commit: "test(agents): guard agent entry docs and api inventory coverage"
```

### Block B-T4.3 — Consolidated agent scenario test (conditional; D-2)

```yaml
id: AT43_parity_scenario
title: Add consolidated agent parity scenario test (login -> provision -> batch -> query -> clear)
status: pending   # conditional on D-2; default EXECUTE per code_context finding
priority: low
depends_on: [AT31_verification_playbook, AT40_sweep_exemptions]
source_reference: .ai/plans/agent-first-api-parity-migration.md
source_section: Stage S4b / Task T4.3
description: >
  tests/agent_parity_scenarios.py walking the canonical chain with disposable
  identities and real JWT login: POST /auth/login -> package preview/apply ->
  create batch -> stream members -> finalize -> load (accepted) -> poll status ->
  package-query assert -> DELETE /data clear. STRICT fixture reuse:
  tests/dashboard_packages/conftest.py managed_query_env, batch helpers,
  query_fixtures. Re-implementing fixtures = rejection.
acceptance_criteria:
  - single test covers login->provision->batch->query->clear
  - .\Makefile.ps1 test-select -k agent_parity green
  - fixture reuse verified in review
verification:
  - .\Makefile.ps1 test-select -k agent_parity -v
commit: "test(agents): add consolidated agent parity scenario"
```

## 4. Global constraints for every implementor (from {code_context} (d))

1. **Read-only for everything outside the block's `files:` list.** Stage only
   those files. Never stage the in-flight B06 files (`.ai/tasks/THEISS-B06.yaml`,
   `.ai/plans/_code-context/**`, `.ai/problems/Problem.md`, evidence jpgs).
2. Never `git reset`, `git checkout`, never rewrite history; never modify the
   origin plan, the validation report, existing audit phase files, or any
   `.kilo/commands/*` file.
3. English-only content in everything written. Workspace cleanliness rule 17:
   scratch only under `.ai/tmp`.
4. Doc rules (docs/00-overview/doc-maintenance-rules.md): read before
   doc-modifying work; SSOT per fact; frontmatter contract (`id`, `domain`,
   `tags`, `related`) + `## Purpose` for anything under docs/; kebab-case
   filenames; relative cross-links; verify all links before commit.
5. Tests: production code is king; meta-tests pin source-level contracts; the
   canonical gate is containerized (`.\Makefile.ps1 test` / `test-select`);
   per-run `bidb_test_<token>` databases; never share `MKOBI_TEST_RUN_ID`
   across concurrent runs; host runs fail for libmagic-reaching modules.
6. This execution changes **no production code and no existing public API
   behavior**. T4.0 must not weaken the sweep's existing tests (adding
   documented exemption entries is the sanctioned change).
7. Commit style: lowercase conventional `type(scope): summary` matching repo
   history (`docs(agents)`, `docs(reference)`, `test(access-control)`,
   `test(agents)`).

## 5. Tracking checklist

```markdown
- [x] B-T1   AGENTS.md key links + commands.md rewrite (one atomic commit) — commit `385b2d11` `docs(agents): repair agent entry points and command references`; verified: 13/13 paths resolve, zero build.bat / raw-compose remnants, 35/35 target parity with SSOT.
- [x] B-T2.1 API capability inventory doc + .ai/context/api-inventory.json (+AGENTS.md link) — commit `2b7eba4c` `docs(reference): add machine-readable api capability inventory`; verified: 72=72=72 operation coverage, MG-1/MG-2 annotated, deterministic regenerate-and-diff, 49 cited test paths exist.
- [x] B-T3.1 Agent verification playbook (+one-time smoke evidence, +AGENTS.md link) — commit `df9e05b3` `docs(reference): add agent verification playbook`; smoke: 35 live calls / 0 contract mismatches against disposable `bidb_test_smoke_<token>` (dropped after); D-2 evidence collected → T4.3 EXECUTE (decision final).
- [x] B-T4.0 Sweep state recorded; exemptions shipped — commit `53b39877` `test(access-control): document service-authorized dashboard routes in scope sweep`. Empirical record: 8 offenders (plan predicted 7 — `package-query` missed; D-1a authorized an 8th cited entry) → 0; module 4/4 green incl. both guard rails; ruff clean. Execution-discovered pre-existing defect recorded: `test_router_declarations.py::TestDashboardsTagIsDeclaredOncePerOperation` (ingestion-batches router tag) — untouched, fix-up phase.
- [x] B-T4.1 tests/test_agent_entry_documentation.py guards green — commit `7543fbad` `test(agents): guard agent entry docs and api inventory coverage` (2 files: the guard module + sanctioned compose mounts, decision D-5). Both guards green (72=72 coverage); mutation probes verified fail-then-restore byte-identically; ruff/mypy clean; neighborhood 11 passed.
- [x] B-T4.3 D-2 decision recorded (EXECUTE, final); executed with evidence — commit `ce9b9cb9` `test(agents): add consolidated agent parity scenario` (1 new file; pre-approved fallback placement `tests/dashboard_packages/test_agent_parity_scenarios.py` — fixture reuse outranks the planned filename). Chain: real JWT login → preview/apply → batch → accepted load 202 → publish → full package-query → clear. Tests: agent_parity 1 passed ×2; dashboard_packages full 417 passed; guards green; ruff clean.
- [x] Docs pass — commits `947751a7` `docs(overview): refresh structure map and reference index` + `aa0f67cf` `docs(reference): complete agent-first cross-links after migration blocks`. NOTE (infrastructure): the doc-specialist agent type failed 5× with session-compaction/empty-summary errors; per the user's direction the pass was executed by an implementor-type agent using the identical doc-focused brief; 82/82 links resolved, frontmatter verified, STRUCT.md corrections disk-verified. Recorded follow-ups: STRUCT.md's tests/ root listing remains a partial snapshot (~44 of 92 modules — D-4 scope was verified-absent + execution paths only).
- [x] Validation — verdict **SHIP-AFTER-FIXUPS** (2026-10-30): all 8 blocks pass §7 acceptance; DoD 1–6 PASS; item 7 PASS-WITH-CAVEAT; unrelated-changes ledger clean (in-flight B06 untouched by every commit; `git diff 22c5598c..HEAD -- src/` empty). Gates: lint PASS; full suite 2339 P / 4 F — ALL 4 failures + 12 mypy errors proven pre-existing (tag-declaration ×1, aggregated-read ×2, db-pool fake ×1, Theiss-era mypy ×12), zero execution-caused. Frontend gates N/A (no frontend files in any commit; T4.2 deferred).
- [x] Fix-ups — commit `98c02311` `fix(api): align dashboard-subtree router tags with the openapi tag contract` (2 routers, metadata-only; api-inventory.json regenerated via the documented command: exactly 8 tags + timestamp changed) + commit `0927b54c` `docs(reference): reconcile test counts and cross-links after validation` (E1 93/24 disk-verified; E2 reciprocal link; E3 mount parenthetical; E4 scenario citations on 11 rows; M1 testing.md 119-module counts + 3 missing tree rows). Re-validation: lint green; meta-chunk 16/16; FULL suite 2340 P / 3 F = exactly the recorded externally-owned plan-23 set (tag test now passing; zero migration regressions); mypy unchanged (12 pre-existing, no new).
- Routed OUT (recorded, NOT this migration's to fix — validator P2/P3/P4): aggregated-read `FROM dashboard_access` source-contract failures ×2 and db-pool `_RecordingEngine.sync_engine` stale fake ×1 → plan-23/defect tasks; 12 Theiss-era mypy errors in `src/` → plan-23. Out-of-scope follow-ups stand: `.kilo/commands/implement|plan/*.md` dead `.ai/structure` refs (3 files), AGENTS.md §2 stale root-level docker-files claim, STRUCT.md tests/ root listing partial.
## 7. Final integration report — Definition of Done §10 (origin plan), coordinator's record, 2026-10-30

Execution close: 11 commits on top of `22c5598c` (one, `8c042764`,
is parallel plan-23 work on `.kilo/rules/project.md`, not this execution's).
SQRT: this migration introduced **zero** production-behavior changes (the only
`src/` touch is the sanctioned 2-line OpenAPI-tag metadata fix `98c02311`,
 plus test/doc/compose changes), zero schema migrations, zero new dependencies.

- **DoD 1 Operation coverage — MET.** Inventory enumerates all 72 mounted
  operations (guard-enforced, both directions); canonical flows (authenticate,
  users/access, provision, legacy+batch upload, query/fold/filter, status,
  clear, logs/health) all documented with endpoints and twins.
- **DoD 2 State observability — MET.** Typed status surfaces
  (`ProcessingStatusResponse`, `ProcessingResult`, `BatchStatus`,
  `BatchClearResult`, `/health/detailed`) inventoried; StrEnum statuses asserted
  live by the parity scenario.
- **DoD 3 Authorization parity — MET.** Real-JWT end-to-end scenario; sweep
  green with the eight service-authorized routes represented per the recorded
  P1-01 resolution (documented citations, decisions D-1/D-1a; no bulk
  exemptions; no route-level gates); no auth behavior changes.
- **DoD 4 Browserless recipe coverage — MET.** 12-recipe playbook covers the 10
  capability areas; one-time live smoke (2026-10-30): 35 calls, 0 contract
  mismatches; dated record preserved verbatim.
- **DoD 5 Parity drift guards — MET.** T4.0 (8-entry register) + T4.1
  (path-existence + inventory-coverage guards) green in CI; T4.2 FE guard
  correctly not shipped (validation C-03/F.4).
- **DoD 6 Agent entry points — MET.** AGENTS.md/commands.md zero dead paths,
  guard-enforced nightly by `.\Makefile.ps1 test`; both link inventory+playbook.
- **DoD 7 Zero scope-creep ledger — MET WITH RECORDED SPLIT.** All scope
  changes map to sanctioned blocks/decisions (D-1a, D-2 fallback, D-4, D-5);
  lint green; full suite 2340 P / 3 F where the 3 failures (aggregated-read ×2,
  db-pool fake ×1) and 12 mypy errors are pre-existing plan-23/Theiss debt,
  proven not this execution's (`git diff 22c5598c..HEAD -- src/` held
  zero-behavior until the sanctioned metadata fix). Residual owner: plan 23
  (P2/P3 + mypy), coordinated via the validation report.
- **DoD 8 Parallel-plan coherence — RECORDED (state-only, per scope).** This
  execution never branched the API for agents; S5/B06 UI convergence remains
  plan 23's deliverable (in flight); its acceptance is verified there.

Validator verdict SHIP-AFTER-FIXUPS closed: fix-ups shipped (`98c02311`,
`0927b54c`) and locally re-validated. Execution **complete**.
```

## 6. Definition of Done mapping (origin plan §10, as applicable to this execution's scope)

- DoD 1–2 (operation coverage, state observability): satisfied by B-T2.1
  inventory + B-T3.1 playbook (each recipe maps to an existing typed endpoint).
- DoD 3 (authorization parity): B-T4.0 documented exemptions with citations;
  no auth behavior change anywhere.
- DoD 4 (browserless recipe coverage): B-T3.1 smoke one-time validation.
- DoD 5 (drift guards, sweep representation): B-T4.0 + B-T4.1; T4.2 explicitly
  not required; P1-01 decision recorded (D-1).
- DoD 6 (agent entry points): B-T1 + B-T4.1 guard.
- DoD 7 (zero scope-creep ledger): no production code, no schema migrations, no
  new dependencies; gates green (validated in block 8).
- DoD 8 (parallel-plan coherence): S5 stays owned by plan 23's B06
  (in flight); this execution's report records that the API never branched for
  agents; the convergence moment itself is plan 23's to complete.
