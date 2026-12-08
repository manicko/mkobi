# Plan 86 — Identity & access remediation execution plan

Approved in substance by Tech Lead review (2026-12-06); ready for block execution, starting at B01.
**Batch id:** 86 · **Date:** 2026-12-06 · **Reviewed:** 2026-12-06
**Milestone:** `IA-01` — its state lives in `.ai/roadmap.yaml`, not in this plan.
**Repository:** `C:\py_dev\mkobi\.worktrees\glowing-rocket` (linked git worktree)
**Branch:** `worktree/mkobi-glowing-rocket-c0493721` · **HEAD:** `39d477a6` · **Working tree:** clean at plan time
**Owner:** Tech Lead. One implementor per block; implementors never run in parallel.

**Scope.** This plan converts four already-validated remediation plans in
`.ai/plans/postaudit/identity-access/` into a dependency-ordered, block-by-block
execution sequence. It does not re-decide, weaken, or extend any of their
requirements. Every numbered step of all four plans is accounted for in
[§1](#1-coverage-matrix) with an explicit disposition; anything that cannot be
completed on this branch appears in [§4.21 Deferred and blocked](#421-deferred-and-blocked-items)
with its owner and the reason.

**Evidence sources (read by absolute path; never copied wholesale).**

| Source | Used for |
| --- | --- |
| `.ai/plans/postaudit/identity-access/03-db-concurrency-remediation-plan.md` | steps 03.1–03.4 and their acceptance criteria |
| `.ai/plans/postaudit/identity-access/04-authentication-remediation-plan.md` | steps 04.1–04.5 and their acceptance criteria |
| `.ai/plans/postaudit/identity-access/12-authorization-remediation-plan.md` | steps 12.1–12.5 and their acceptance criteria |
| `.ai/plans/postaudit/identity-access/15-security-baseline-remediation-plan.md` | steps 15.1–15.5 and their acceptance criteria |
| `.ai/plans/postaudit/README.md` | integration order and cross-branch ownership |
| `.ai/tmp/identity-access-readiness-audit.md` | verified current state, discrepancies F1–F16, gating table, test-infra reality, Alembic state, draft block skeleton |
| `.ai/plans/85-multi-task-batch-210-252.md` | format reference for an execution plan |
| `AGENTS.md`, `.agents/skills/implement-plan-multiagent/SKILL.md` | process rules and boundaries |

**Marking legend.**

| Mark | Meaning |
| --- | --- |
| **[S]** | Specified by one of the four source plans (step, decision, or acceptance criterion). |
| **[B]** | Verified in the readiness audit or in the current tree, with a cited symbol. |
| **[D#]** | Binding Tech Lead decision; overrides a conflicting reading. Never silently dropped. |
| **[A]** | Planning assumption made by this plan where no source fixes the detail. Must be confirmed during the block, not treated as policy. |
| **[Q#]** | Tech Lead review answer, recorded in [§10](#10-review-decisions-q1q8). Binding. |

No **[A]** assumptions remain after the 2026-12-06 review: every open question is
decided in [§10](#10-review-decisions-q1q8).

**Evidence limitations (binding on every block).**

- **Redis is mocked for the whole suite.** `tests/conftest.py` installs an autouse
  Redis double, so no acceptance criterion that says "with real Redis" can be
  proven by the suite as written. Those criteria are proven with the stateful
  doubles plus targeted fault injection, and the live-Redis half is recorded as
  deferred (owner: plan 09 fixtures / plan 10 operations integration) [D11].
  See [§4.21](#421-deferred-and-blocked-items) DF4.
- **No service, database, Redis or browser was started while writing this plan.**
  Every current-state claim below comes from the readiness audit and from static
  reading of the named symbols.
- **The Docker test tier runs Python 3.12; the host venv is 3.13.** Any test whose
  behaviour could be interpreter-sensitive is run in the container lane only.

**Boundaries that apply to every block.**

- No changes to the four source plans, to `.ai/tmp/identity-access-readiness-audit.md`, or to any audit definition.
- Semantic anchors only (modules, classes, functions, contracts, tables, indexes, config keys). No line-number references anywhere in this plan.
- Stage explicit paths only. Never `git add -A`. Never reset, restore, checkout, or rewrite history.
- One scoped conventional commit per block. The Tech Lead records the commit in [§8](#8-block-ledger).
- Keep temporary scratch work under `.ai/tmp`.
- **External worktrees and stacks are out of scope.** This worktree owns the Compose projects `mkobi-glowing-rocket-c0493721` / `mkobi-test-glowing-rocket-c0493721` only. Never stop, rebuild, or reuse `mkobi` / `mkobi-test` or sibling worktree stacks.

---

## 1. Coverage matrix

One row per numbered source step. `implement` = fully satisfiable on this branch.
`partial` = the stated subset is implemented here and the remainder is in
[§4.21](#421-deferred-and-blocked-items) with an owner. `defer` = nothing is
implemented here.

| Source step | Requirement (short) | Block | Disposition | Evidence / reason |
| --- | --- | --- | --- | --- |
| **03.1** | Namespaced transaction advisory lock before any guard read; scalar administrator population read; identity-scoped paginated listing; FK-backed `DELETE … RETURNING`; `55P03` → existing retryable service-unavailable problem after rollback | B01 | implement | `user_repo.py::get_admins_for_update` (renamed `get_admin_population` in B01), `::get_all`, `::delete`; `user_service.py::_check_admin_deletion_allowed`, `::delete_user`; `db/advisory_lock.py`; `[D8]`, `[D2]`, `[F4]`, `[F11]` |
| **03.2** | Typed pending-only transition returning the claimed email; absent vs non-pending distinguished; approval committed once (user + flag + status + reviewer); credential after commit; classified email conflict → 409 after rollback; PostgreSQL conflict-ignore on the request email key | B02 | implement | `registration_request_repo.py::update_status`, `::create`; `auth_service.py::approve_registration_request`, `::register_request`; `admin.py` approve/reject; `[D3]`, `[F5]` |
| **03.3** | Dedicated, testable identity session opened after the Redis/token checks; DTO returned after its context closes; conftest seam adapted; write routes still commit | B03 | implement | `api/deps.py::get_current_user_dependency`; `tests/conftest.py::async_client`; `[F13]` |
| **03.4** | One renewal job per running reconciler; per-operation ownership position; stop dispatch on known loss; token-checked release and shutdown join | B18 | **partial** | Implement renewal/ownership/stop-dispatch with an injected clock. The "tick longer than TTL including the legacy filesystem sweep" acceptance is deferred to plan 11 PERF-205 by `[D9]`; see [§4.21](#421-deferred-and-blocked-items) |
| **04.1** | Remove `clear_user_tokens_revocation` and the reactivation delete branch; typed `RevocationStoreUnavailableError` on both blacklist writers; monotonic cutoff; reactivation requires fresh login; logout 503 with expiry cookie on the error response; truthful deactivation/reset partial state; correct the stale comment | B09 | implement | `core/security.py`; `admin.py`; `auth.py::logout`; `[D4]`, `[F6]`, `[F14]` |
| **04.2** | Signed `session_started_at` on fresh login, carried through refresh; absolute family lifetime = configured refresh lifetime; cap refresh expiry, cookie Max-Age and refreshed access expiry; one-release `iat`-as-origin for legacy tokens | B10 | implement | `core/security.py::create_access_token`, `::create_refresh_token`, `::are_tokens_revoked`; `auth_service.py`; `auth.py`; `deps.py`; `[D5]`, `[F7]` |
| **04.3** | One normalization function used by login DTO/form, registration, user create/update, both email repositories, throttle digest, `ensure_admin_user`; settings/provisioning alignment; `admin@example.com` for local development | B11 | implement | `utils/validators.py`; `models/auth.py`; `models/user.py`; both repositories; `db/starter.py`; `config.py`; `Makefile.ps1`; `.env.example` |
| **04.4** | Alembic revision for `users.email` and `registration_requests.email`; frozen canonical transform; read-only collision/invalid-address preflight before any `UPDATE`; coordinated writer window; backup/rollback preserving original case | B12 | **implement** | Revision `000000000008` with `down_revision = "000000000007"` after plan 14's ingestion paging index, authored and verified here per `[D10]`. The merged-chain rehearsal (`006 → 007 paging index → 008 identity`) ran during integration; see [§4.21](#421-deferred-and-blocked-items) DF6 |
| **04.5** | Application access-log redaction for credential-shaped path segments; AUTH-012 documentation correction; then retire the deprecated GET route, its OpenAPI entry and its compatibility test | B13 | **partial** | Redaction + AUTH-012 documentation implemented now. Route retirement deferred by `[D12]`; see [§4.21](#421-deferred-and-blocked-items) |
| **12.1** | Reuse the 03.1 lock in `update_user_role`, `update_user_active_status` and all delete paths; post-transition **active** administrator availability; one typed business refusal shared by current and deprecated routes | B04 | implement | `user_service.py`; `user_repo.py`; `admin.py`; `users.py`; `[F16]` |
| **12.2** | One typed effective-permission resolver for list/detail/update; explicit subject contract on update; remove the summary `VIEW` fallback and hardcoded `EDIT`; remove `get_dashboard_by_name` service read | B06 | implement | `dashboard_service.py`; `core/permissions.py`; `interfaces/service_interfaces.py`; `dashboards_crud.py`; `[F9]` |
| **12.3** | Whole-referencing-set authorization for layout read and bind; unbound → 404, unreadable → 403; bind requires destination edit + existing layout view; `USER_NOT_FOUND` / `LAYOUT_NOT_FOUND` 404 with rollback on FK loss | B07 | implement | `layouts.py`; `dashboard_service.py`; `managed_dashboard_guard.py`; `layout_repo.py::get_dashboard_ids_for_layout` |
| **12.4** | Classify only availability failures on the auth gate → 503 without `WWW-Authenticate`; keep typed credential arms; let statement construction/mapping/unrelated defects reach the central 500 | B05 | implement | `deps.py::get_current_user_dependency`; `[D6]`, `[F8]` |
| **12.5** | `INSUFFICIENT_PERMISSIONS` on the three layout writes via `require_admin_role`; `PERMISSION_DENIED` for last-admin business denials in both routes; typed replacement before dropping the `ValueError` arm; OpenAPI + four docs | B08 | implement | `layouts.py`; `admin.py`; `users.py`; `docs/08-security/*`, `docs/04-admin/admin-api.md`, `docs/02-dashboards/dashboard-configuration-api.md`; `[F16]` |
| **15.1** | Issuer-local plaintext holder + opaque Redis locator registry; post-commit publication; atomic claim; local expiry and cleanup on lifecycle; 404 for missing/expired/spent/previous-process; Redis fault → typed 503; `credential_stored: false` preserved; no credential logging | B14 | **partial** | Holder, locator registry and issuance hand-off implemented locally with an injectable test seam. Enabling issuer locality in deployment is blocked by plan 01 `[D13]`; see [§4.21](#421-deferred-and-blocked-items) |
| **15.2** | One deployment Redis secret through `RedisSettings.password` / `REDIS__PASSWORD_FILE`; Compose, app, worker, healthcheck and backup consumers; no secret in argv, output or URLs | B15 | **partial** | Authenticated wiring implemented and proven locally against the isolated test stack. The production credential cutover is 15.3 and is blocked `[D13]` |
| **15.3** | One coordinated cutover: plan 01 single issuer, settled approval transaction, application + edge redaction, secret provisioned, legacy plaintext namespace retired, TTL announcement | — | **defer** | Every prerequisite is external (plans 01, 02, 04-edge/10, 03.2). Listed in [§4.21](#421-deferred-and-blocked-items) with owners |
| **15.4** | Enrol `_enforce_dual_rate_limit` before `AuthService.change_password`; 72 UTF-8-byte bound on `current_password` enforced before hashing; valid bytes preserved; RFC 9457 422/429 with `Retry-After` | B16 | implement | `auth.py::change_password`; `models/auth.py::ChangePasswordRequest`; `docs/08-security/security-overview.md`; `[D1]`, `[F1]` |
| **15.5** | Gate reads, writes, cleanup **and** storage listeners on one explicit Vite development opt-in defaulting off; clear stale development entry on init; memory fallback on storage denial; document flag and default | B17 | implement | `frontend/src/shared/auth/tokenStore.ts`; its tests; `docs/07-frontend/frontend-security.md`; `[D7]`, `[F10]` |

Every source step is present. No step is marked implemented-before-this-plan.

---

## 2. Dependency graph and enforced serialization

### 2.1 Graph

```mermaid
graph TD
  B01["B01 · 03.1 admin lock + scalar reads + FK delete"]
  B02["B02 · 03.2 pending transition + conflict insert"]
  B03["B03 · 03.3 short identity session"]
  B04["B04 · 12.1 last-active-admin invariant"]
  B05["B05 · 12.4 gate 503 classification"]
  B06["B06 · 12.2 effective permission + dead read"]
  B07["B07 · 12.3 layout referencing set + references"]
  B08["B08 · 12.5 refusal codes + docs"]
  B09["B09 · 04.1 withdrawal / logout / reactivation"]
  B10["B10 · 04.2 absolute session lifetime"]
  B11["B11 · 04.3 canonical identity writers"]
  B12["B12 · 04.4 identity migration + preflight"]
  B13["B13 · 04.5 redaction + AUTH-012 docs"]
  B14["B14 · 15.1 holder + locator registry"]
  B15["B15 · 15.2 authenticated Redis wiring"]
  B16["B16 · 15.4 change-password dual bound"]
  B17["B17 · 15.5 frontend token-storage opt-in"]
  B18["B18 · 03.4 reconciler lease"]
  V1["V1 · validator gate B01–B04 (read-only)"]
  B19["B19 · documentation pass"]
  B20["B20 · final validation + fix cycle"]

  B01 --> B02
  B01 --> B04
  B01 --> B09
  B02 --> B09
  B03 --> B05
  B04 --> V1
  V1 --> B05
  B05 --> B10
  B06 --> B07
  B04 --> B08
  B07 --> B08
  B08 --> B09
  B09 --> B10
  B03 --> B10
  B02 --> B11
  B01 --> B11
  B11 --> B12
  B09 --> B13
  B02 --> B14
  B09 --> B14
  B14 --> B15
  B09 --> B16
  B03 --> B16
  B19 --> B20
  B18 --> B20
```

Text form (execution order; `X → Y` means Y starts only after X is accepted):

```
B01 → B02 → B04 → [V1] → B08 → B09 → B10
B03 → B05 ↗            (B05 also depends on B03; B05 starts only after V1 passes)
B06 → B07 → B08
B11 → B12
B13 (after B09)
B14 (after B02, B09) → B15
B16 (after B09, B03)
B17 (independent)
B18 (independent; release gated by plan 01 / plan 11)
B19 (after all implementation blocks) → B20
```

Two independent chains may interleave but never run two implementors at once
([SKILL.md](../../.agents/skills/implement-plan-multiagent/SKILL.md) boundary):
`{B01→B02→B04→V1→B08→B09}` (administrative surface), `{B03→B05}` and `{B06→B07}`
(identity/authorization read paths), `{B11→B12}` (account identity data),
`{B13}`, `{B14→B15}` (credential delivery), `{B16}`, `{B17}`, `{B18}`.

**V1 is a read-only checkpoint, not an implementation block.** It reviews B01–B04
as delivered, must not edit code or tests, and gates the start of B05. If V1
raises findings, one implementor applies scoped fixes to the B01–B04 surface and
V1 re-checks before B05 starts. B20 remains the final, whole-plan validator.

### 2.2 Enforced serialization (hard)

| Shared artefact | Writers | Rule |
| --- | --- | --- |
| `src/mkobi/api/routes/admin.py` | B01, B02, B04, B08, B09 | strictly in that order `[D14]`. The fifth and last writer is B09 (04.1 withdrawal). B13's `admin.py` edit is deferred by `[D12]`, and B11 (04.3) writes `users.py`/repositories, not `admin.py`. Confirmed by Tech Lead review. |
| `src/mkobi/api/deps.py` | B03, B05, B10, (B14 dependency seam) | strictly `B03 → B05 → B10`, then B14's store dependency `[D14]` |
| `src/mkobi/api/routes/auth.py` | B09 (logout), B10 (login/refresh), B16 (change-password) | `B09 → B10 → B16` |
| `src/mkobi/core/security.py` | B09 (cutoff/blacklist writers), B10 (token minting) | `B09 → B10` |
| `src/mkobi/services/user_service.py` | B01 (delete guard/listing), B04 (role/active/deletion invariant) | `B01 → B04` |
| `src/mkobi/db/repositories/user_repo.py` | B01 (population/list/delete), B11 (canonical comparison) | `B01 → B11` |
| `src/mkobi/db/repositories/registration_request_repo.py` | B02 (transition/insert), B11 (canonical comparison) | `B02 → B11` |
| `src/mkobi/services/auth_service.py` | B02 (approval/registration), B09 (reset/deactivate coordination), B11 (canonical writers), B14 (issuer hand-off) | `B02 → B09 → B11 → B14` |
| `tests/conftest.py` | B03 (identity session seam), B14 (holder seam) | `B03 → B14` |
| `alembic/versions/*` | B12 only | no other block authors or edits a revision; `000000000004` stays reserved and untouched `[D10]` |
| `docs/**` | every block appends its own rows; B19 consolidates | append-only per block; B19 may not rewrite shipped behaviour, only align wording and cross-links |
| `frontend/src/shared/auth/tokenStore.ts` | B17 only | no other block edits it |

**Never run two implementors concurrently.** A block is "accepted" only after its
acceptance criteria and evidence exist in the ledger.

---

## 3. Binding Tech Lead decisions

Recorded verbatim in substance; `[D#]` markers are referenced from the blocks.

| Id | Decision |
| --- | --- |
| **D1** | Change-password bound: plan 15 SEC-202 is authoritative for enrollment. `ChangePasswordRequest.current_password` gets a strict 72 UTF-8-byte bound validated before verification, preserving valid bytes. Login/form verification keeps plan 07's larger auth-envelope input bound for legacy compatibility. Record that plan 07's "match that bound in the change-password DTO" is intentionally superseded by this stricter inner bound; the outer envelope stays plan 07's. |
| **D2** | `get_admins_for_update` is renamed to `get_admin_population` and becomes a scalar administrator-identifier read with no row lock, because the old name asserts a lock the method no longer takes. Rename the test helper `_read_admin_emails` to `_read_admin_population` and update the remediation-blocker test in `tests/test_user_service.py` so both assert the administrator-population advisory lock is held rather than a `FOR UPDATE` read. No silent lock loss. |
| **D3** | `RegistrationRequestRepository.update_status` becomes a typed pending-transition result; update all eight `AsyncMock` stubs in `tests/test_auth_service.py` to return it and add assertions that non-pending/absent outcomes are distinguished. |
| **D4** | Removing `clear_user_tokens_revocation` requires replacing the two deletion-pinning tests in `tests/test_admin_user_management.py` with tests asserting the withdrawal cutoff is preserved across reactivation and that reactivation requires a fresh login (AUTH-007). |
| **D5** | `session_started_at` is minted inside `create_access_token` (defaulting to issuance time) so hand-built test tokens stay valid; introduce/extend one shared test helper rather than editing 117 call sites ad hoc. Legacy tokens without the claim use signed `iat` once per the plan. |
| **D6** | The auth-gate outage arm classifies only availability failures (connection acquisition, pool exhaustion/timeout, DBAPI `OperationalError`/`InterfaceError` and the project's classified availability errors). Statement construction, mapping and unrelated defects must reach the central 500 handler. Do not catch all `SQLAlchemyError` in that arm. |
| **D7** | The token-store storage listener and stale-entry cleanup are gated by the same development-only opt-in; update the ~22 Vitest cases that assume `sessionStorage`. |
| **D8** | Administrator advisory-lock bound: always issue a positive PostgreSQL `lock_timeout`. Use the configured positive `lock_timeout_ms`; if configured `0`/negative, fall back to the project `DatabaseSettings` default (180 000 ms) — never unbounded. Map SQLSTATE `55P03` to the existing RFC 9457 retryable service-unavailable problem after rollback. |
| **D9** | Plan 03 step 4 lease work is implemented for renewal/ownership/stop-dispatch, but the acceptance scenario "tick longer than TTL including the legacy filesystem sweep" is deferred to plan 11 PERF-205 integration. Tests use an injected clock; no dependency on the sweep. |
| **D10** | Plan 04 step 4: author Alembic revision `000000000008` with `down_revision` `000000000007`, a frozen Python canonical transform, read-only collision preflight before any `UPDATE`, and the documented merged-chain order (`006 → 007 paging index → 008 identity`). Plan 14's ingestion-batch paging index owns `000000000007`; the identity revision lands next. Do not touch the reserved `004` revision. Verify upgrade/downgrade and preflight in the Docker test tier. |
| **D11** | Real-Redis acceptance items in plans 04/15 are verified with the existing mocked-Redis fixtures plus targeted fault injection; live-Redis evidence is recorded as deferred and owned by plan 09 fixtures / plan 10 operations integration. State this limitation explicitly in the plan's evidence section. |
| **D12** | Plan 04 step 5: implement application access-log path redaction and the AUTH-012 documentation correction now; defer removal of the legacy GET route, its OpenAPI entry and its compatibility test until plan 15 cutover and client migration (plan 01 + 10 + 15.3). |
| **D13** | Plan 15 steps 1–3: implement the issuer-local holder + opaque locator registry and authenticated Redis wiring locally, but defer the Redis credential cutover (15.3) and single-issuer topology (plan 01) as blocked. The holder must work under tests without lifespan (audit LOW finding) via an injectable seam while the production holder is lifespan-scoped. |
| **D14** | Blocks touching `src/mkobi/api/routes/admin.py` serialize in order B01→B02→B04→B08→B09. The fifth writer is B09 (04.1 withdrawal): B13's `admin.py` edit is deferred by D12, and B11 (04.3) writes canonical identity in `users.py` and the repositories, not `admin.py`. Blocks touching `src/mkobi/api/deps.py` serialize B03→B05→B10. Never run two implementors. |
| **D15** | The OpenAPI artifact `.ai/context/openapi.json` is a committed contract and must be regenerated in the pinned test-app image whenever a response declaration, description or example changes; drift is a release blocker, not a documentation detail. |
| **D16** | B12's `downgrade()` is a documented no-op. A case-preserving backup restore is the only true rollback; the migration must never attempt a lossy reconstruction of original case. |
| **D17** | `canonical_email` applies `strip().lower()` to already validated addresses. Stripping surrounding ASCII whitespace is approved normalization of validated input and does not invalidate the one-canonical-rule requirement; passwords are never touched. |
| **D18** | The health contract is unchanged: `/health` is database-only for the production healthcheck, and `/health/detailed` reports Redis as a component while remaining HTTP 200 (Redis is fail-open by design). Plan 15's "readiness must fail with a mismatched credential" is satisfied at component level; credential verification at deployment belongs to the blocked 15.3 cutover. |
| **D19** | The reactivation pre-read race is accepted as a fail-closed availability issue: the worst case writes an unnecessary cutoff and forces a fresh login. Fixing it requires the status transition to own the cutoff inside the advisory lock, which conflicts with the current route/service split; it is recorded for post-integration hardening, not silently patched. |

---

## 4. Blocks

### 4.0 Block index

| Block | Plan step | Objective (one line) | Risk |
| --- | --- | --- | --- |
| B01 | 03.1 | Admin population lock, scalar reads, FK-backed delete, bounded timeout | **H** |
| B02 | 03.2 | Typed pending transition + conflict-tolerant insert and approval claim | **H** |
| B03 | 03.3 | Dedicated short identity session in the auth gate | **M** |
| B04 | 12.1 | Last-active-admin invariant across role, active-state and delete | **H** |
| V1 | — | Read-only validator gate for B01–B04 (gates B05) | **L** |
| B05 | 12.4 | Auth gate outage classification → 503, availability only | **M** |
| B06 | 12.2 | One effective dashboard permission; subject contract; dead read removed | **M** |
| B07 | 12.3 | Layout referencing-set authorization + typed reference 404 | **M** |
| B08 | 12.5 | Stable refusal codes, OpenAPI and docs | **L** |
| B09 | 04.1 | Withdrawal cutoff, logout 503, reactivation requires fresh login | **H** |
| B10 | 04.2 | Absolute session lifetime with origin claim | **H** |
| B11 | 04.3 | Canonical account identity across all writers | **H** |
| B12 | 04.4 | Identity migration revision + collision preflight | **H** |
| B13 | 04.5 | Application log redaction + AUTH-012 documentation | **M** |
| B14 | 15.1 | Issuer-local credential holder + opaque locator registry | **H** |
| B15 | 15.2 | Authenticated Redis wiring across the local stack | **M** |
| B16 | 15.4 | Change-password dual bound (rate + 72-byte ceiling) | **M** |
| B17 | 15.5 | Frontend token-storage development opt-in | **L** |
| B18 | 03.4 | Reconciler lease renewal, ownership and stop-dispatch | **M** |
| B19 | — | Documentation specialist pass | **L** |
| B20 | — | Independent validation and scoped fix cycle | **M** |

Each implementation block is one implementor session and one commit. **V1 is the
exception:** it is a read-only validator checkpoint between B04 and B05 and
produces a report, not a commit. Read the block's "Source step" and the linked
plan section if anything is ambiguous; the block is written to be executable on
its own.

---

### B01 · 03.1 — Administrator population lock, scalar reads, FK-backed deletion

**Objective.** Serialize every administrator-population mutation on one namespaced
transaction advisory lock, replace loaded-entity guard reads with scalar reads,
delete a user with one database-level `DELETE … RETURNING id`, and bound the
wait with a positive `lock_timeout` that maps to the existing retryable 503.

**Source step.** [S] plan 03 step 1; acceptance criteria 1 and 2.
**Evidence.** [B] `user_repo.py::get_admins_for_update` still issues
`select(User)…with_for_update()`; `get_all` still selects the ORM entity;
`_check_admin_deletion_allowed` loads all users plus the locked admin set;
`delete_user` deletes through the ORM entity; `advisory_lock.py` is the only
transaction-scoped lock precedent. Caveats [F4], [F11], plus the [D2] rename.

**Files / semantic units.**

| Unit | Change |
| --- | --- |
| `src/mkobi/db/advisory_lock.py` | new `ADMIN_POPULATION_LOCK_NAMESPACE`, `admin_population_lock_key()` (stable 64-bit digest, single global key), `acquire_admin_population_lock(session)` that sets the transaction-scoped `lock_timeout` then takes `pg_advisory_xact_lock`; reuses `is_lock_timeout_error`. Do **not** reuse `REBUILD_LOCK_NAMESPACE` or `acquire_dashboard_rebuild_lock` |
| `src/mkobi/config.py` (`DatabaseSettings`) | read the existing positive-timeout predicate; no new setting |
| `src/mkobi/interfaces/repository_interfaces.py` (`IUserRepository`) | `get_admins_for_update` is renamed `get_admin_population` (scalar administrator identifiers, no row lock); add a scalar "other users exist" predicate |
| `src/mkobi/db/repositories/user_repo.py` | scalar administrator read (no row lock); `get_all` uses `_identity_select()`; `delete` issues `delete(User).where(User.id == id).returning(User.id)` |
| `src/mkobi/services/user_service.py` (`_check_admin_deletion_allowed`, `delete_user`) | acquire the lock before any read; scalar reads; keep the current deletion rule unchanged; map lock timeout |
| `src/mkobi/db/models/user.py` | no relationship or loading change |

**Implementation sequence.**

1. Add the namespaced key helper and `acquire_admin_population_lock`. It must
   issue exactly two statements inside the caller's already-open transaction:
   `SELECT set_config('lock_timeout', :value, true)` (transaction-scoped; a bare
   `SET` leaks onto the pooled connection) and `SELECT pg_advisory_xact_lock(:key)`.
   [D8] bound selection: `bound_ms = configured_lock_timeout_ms if configured_lock_timeout_ms > 0 else DatabaseSettings default (180000)`. Never pass `0`.
   When the configured value is `0` or negative, emit exactly one `WARNING` at
   lock acquisition stating that the bound fell back to the project default; the
   warning must not include the configured value, the key, or any credential
   material, and must not repeat per statement. Do not refuse the configuration.
2. Rename `get_admins_for_update` to `get_admin_population` in the repository
   protocol, `user_repo.py`, all callers in `user_service.py`, and the tests. The
   method returns scalar administrator identifiers and takes no row lock; the old
   name asserted a lock it no longer takes and must not survive. Its docstring
   must state that serialization comes from the caller's transaction advisory
   lock, not from row locking, and that the caller must hold that lock.
3. Add the scalar other-user predicate and switch `get_all` to `_identity_select()`,
   preserving offset/limit and the existing ordering contract.
4. Rework `_check_admin_deletion_allowed` to read all three facts (target role,
   other users, administrator count) inside the locked transaction using scalars
   only. Keep the existing rule; B04 replaces the rule, not this block.
5. Replace the ORM delete with the Core `DELETE … RETURNING id` statement. The
   existing foreign keys supply the behaviour: `dashboard_access.user_id` CASCADE,
   `dashboards.created_by` SET NULL, `registration_requests.reviewed_by` SET NULL,
   `ingestion_batches.uploader_id` SET NULL. Do **not** add a Python cascade and do
   **not** add an identity loader to the ORM relationship.
6. Catch `DBAPIError` around the lock acquisition and around the delete. On
   `is_lock_timeout_error`, `await db.rollback()` and raise
   `AppException(code=ErrorCode.SERVICE_UNAVAILABLE, detail=…)` using the same
   503 problem shape already used for the temporary-password store. Every other
   error propagates unchanged.

**Architectural constraints.**

- The advisory lock is transaction-scoped and must be taken **before** any guard
  read, target-row lock, or write. It must be held through commit.
- The `lock_timeout` is transaction-wide by design; document in the helper that
  it also bounds the cascading `DELETE` and any later wait in the same
  transaction [F11].
- No relationship loading strategy on `User` changes. `User.accesses` stays
  `cascade="all, delete-orphan"`; the database action is what matters for a Core
  delete.
- Do not touch `db/models/user.py`, dashboard queries, or plan 11's metadata
  loader.

**Required behavior tests (PostgreSQL two-connection lane).**

- Lock held by session A; deletion through session B returns the 503 problem
  within the configured bound, and the target user plus every related row are
  unchanged afterwards.
- After A commits, a later transaction on the same pooled connection inherits no
  bound: assert the effective `lock_timeout` is back to the session default.
- Delete a user who owns dashboard access, created a dashboard, reviewed a
  registration request and is attributed on an ingestion batch. Assert access
  rows are gone, and the dashboard, request and batch survive with nullable user
  references cleared.
- Capture emitted SQL (a SQLAlchemy `before_cursor_execute` listener) for the
  guard read, the paginated listing and the delete while aggregate relationships
  are populated. Assert no `SELECT` of an aggregate/relationship table is issued
  and that the listing still returns the documented order, count and page window.

**Negative / error-path tests.**

- Missing user id: predicate false, no lock escalation, no write.
- Lock timeout on the guard path leaves no partial write and no leaked
  `lock_timeout` on the connection.
- A configured `0`/negative `lock_timeout_ms` still installs the 180 000 ms bound
  and emits exactly one warning at acquisition; the warning carries no configured
  value, key or credential material [D8, Q8].
- Duck-typed repository doubles in unit tests must be updated to the new
  protocol (scalar returns), or the unit tests fail for the wrong reason.

**[D2] test updates.** In `tests/test_user_service.py`, rename the helper
`_read_admin_emails` to `_read_admin_population` (it returns scalar administrator
identifiers, not emails read under a row lock) and update its callers. The helper
and `test_concurrent_admin_deletions_leave_one_admin` must hold and assert the
administrator-population advisory lock — for example by holding it in the second
session and asserting the contender's bounded refusal — instead of asserting a
`FOR UPDATE` read. Assert the lock is actually taken: emit
`pg_locks`/`pg_stat_activity` evidence or assert the 55P03 path fires.

**Evidence commands.**

```
pwsh -NoProfile -File .\Makefile.ps1 stack-info
pwsh -NoProfile -File .\Makefile.ps1 test-select tests/test_user_service.py tests/test_advisory_lock.py tests/test_users_api.py -q
pwsh -NoProfile -File .\Makefile.ps1 lint
pwsh -NoProfile -File .\Makefile.ps1 typecheck
```

DB-backed tests run only inside the Docker test tier; there is no `postgres`
marker and none may be added (`pyproject.toml` `markers` holds only `release`).

**Risk.** **H** — lock ordering, transaction scope, and multi-row deletion.
Silent lock loss would reintroduce the race; a leaked `lock_timeout` would bound
unrelated work on the pooled connection.

**Acceptance criteria.** Source-plan criteria 1 and 2 hold. The advisory lock is
observable in `pg_locks` during the guarded transaction. The 503 problem is
returned only for `55P03`. No relationship load is issued by guard, listing or
delete.

**Commit.** `fix(db): serialize admin population transitions and delete through foreign keys`

**Out of scope.** The last-active-admin rule (B04); `update_user_role` /
`update_user_active_status` locking (B04); any index change (plan 14).

---

### B02 · 03.2 — Pending-only registration transition and conflict-tolerant insert

**Objective.** Make the status write the single decision point for approval and
rejection, distinguish absent from non-pending rows, keep approval's single
commit, classify the user-email conflict as the existing 409 after rollback, and
make the registration insert conflict-tolerant.

**Source step.** [S] plan 03 step 2; acceptance criterion 3.
**Evidence.** [B] `update_status` re-selects and assigns with no status predicate;
both callers read-then-write; the service repeats the `PENDING` test; `create`
is `db.add` + `flush` after a TOCTOU pre-check; `AuthService.create_user` has no
integrity classifier. Caveats [F5], [D3].

**Files / semantic units.**

| Unit | Change |
| --- | --- |
| `src/mkobi/db/repositories/registration_request_repo.py` | `update_status` becomes a conditional pending→target transition returning a typed result; `create` uses `insert(...).on_conflict_do_nothing` on the `email` key |
| `src/mkobi/interfaces/repository_interfaces.py` | protocol updated to the typed result |
| `src/mkobi/services/auth_service.py` | `approve_registration_request` claims the transition before provisioning; `register_request` maps the empty insert to the existing duplicate refusal; `create_user` classifies the users-email unique violation |
| `src/mkobi/api/routes/admin.py` | approve/reject use the typed outcome; remove the now-duplicated pending pre-test |
| `src/mkobi/api/routes/auth.py` | registration duplicate outcome unchanged (`VALIDATION_ERROR` 422 on this route; the 409 belongs to the approval path) |

**Implementation sequence.**

1. Define the typed transition result in the repository module: an outcome of
   `claimed` / `absent` / `not_pending` plus the claimed email when claimed.
   Implement with one conditional `UPDATE … WHERE id = :id AND status = 'PENDING'
   RETURNING email`; a zero-row result triggers one follow-up existence read to
   distinguish `absent` from `not_pending`. Do not use `SELECT … FOR UPDATE`.
2. `approve_registration_request`: claim the transition **first** (reviewer and
   timestamp set on the claim). On `not_pending`/`absent` return the typed
   refusal the caller maps. Then generate the password, create the user with
   `commit=False`, set the forced-password flag, and commit exactly once. A
   failure between claim and commit rolls the claim back with everything else.
   Publish the credential only after the commit.
3. `reject_registration_request_admin_endpoint`: use the same transition; map
   `absent` to `NOT_FOUND` and `not_pending` to `DUPLICATE_RESOURCE`; commit once.
4. `register_request` / `create`: PostgreSQL conflict-ignore on the registration
   request email key; an empty return maps to the same business refusal the
   pre-check produced. Keep the pre-check for the friendly path, but the insert is
   now the authority.
5. `create_user`: catch the integrity violation on the users email unique
   constraint, `await db.rollback()`, and raise the existing duplicate-user
   refusal (`DUPLICATE_RESOURCE` 409) — the same response a pre-existing email
   produces. Re-raise every other `IntegrityError`/`SQLAlchemyError` so the
   central 500 contract applies.
6. [D3] update all eight `AsyncMock` stubs of `update_status` in
   `tests/test_auth_service.py` to return the typed result and add assertions
   that a non-pending and an absent outcome produce different downstream results.

**Architectural constraints.**

- One commit per approval transaction: user, flag, status, reviewer.
- The credential store stays a post-commit, non-transactional side effect;
  `credential_stored` keeps its meaning.
- The request row's `email` and the created user's `email` are the same value;
  do not normalize here (B11 does).
- Do not change the reject endpoint's `SuccessResponse` contract.
- Coordinate the approval boundary with B14: the hand-off point stays
  "after commit, before response".

**Required behavior tests.**

- Race approve/approve, approve/reject, reject/approve through the service and
  one HTTP-level pair. Exactly one decision commits; the winning reviewer is the
  recorded reviewer; a single user exists only for an approval winner; at most
  one post-commit credential write occurs.
- Approval with a pre-existing user email returns 409 `DUPLICATE_RESOURCE`, the
  request stays `PENDING`, no user is created and no credential is stored.
- A separate user-creation race inside approval produces the same 409, not a 500.
- A duplicated registration submission leaves exactly one request row and the
  documented duplicate outcome for that route.

**Negative / error-path tests.**

- Injected failure between the claim and the commit: retry from `PENDING`
  succeeds and no orphan user row exists.
- Unrelated integrity violation (for example a check constraint) still reaches
  the server error contract, not the 409 mapping.
- `update_status` on an already-approved row while rejecting: `not_pending`, no
  write, no reviewer change.
- Reject on a missing id: `absent` → `NOT_FOUND`, no commit.

**Evidence commands.**

```
pwsh -NoProfile -File .\Makefile.ps1 test-select tests/test_auth_service.py tests/test_admin_user_management.py tests/test_auth.py tests/test_auth_api.py -q
pwsh -NoProfile -File .\Makefile.ps1 lint
pwsh -NoProfile -File .\Makefile.ps1 typecheck
```

**Risk.** **H** — approval is account provisioning. A wrong zero-row
interpretation can provision twice or refuse a legitimate approval.

**Acceptance criteria.** Source-plan criterion 3 holds. Every `update_status`
consumer inspects the typed result. The approval path commits once.

**Commit.** `fix(registration): make approval and rejection a pending-only transition`

**Out of scope.** Canonical email normalization (B11); the migration (B12);
credential locality (B14).

---

### B03 · 03.3 — Short identity session in the authentication gate

**Objective.** Give the gate's user lookup its own explicitly scoped session that
closes before the endpoint's Repeatable Read snapshot starts, while every write
route keeps its own committed session.

**Source step.** [S] plan 03 step 3; acceptance criterion 4.
**Evidence.** [B] `get_current_user_dependency` depends on `get_db_dependency`,
which neither commits nor rolls back and stays open for the whole response; the
package-query route opens its own snapshot; `tests/conftest.py::async_client`
overrides `get_db_dependency`. Caveat [F13].

**Files / semantic units.**

| Unit | Change |
| --- | --- |
| `src/mkobi/api/deps.py` | new injectable identity session factory dependency; `get_current_user_dependency` opens it, builds the DTO, closes it, returns the DTO |
| `src/mkobi/api/deps.py::__all__` | export the new symbol if it is public; the module-surface test enforces the list |
| `tests/conftest.py::async_client` | override the new factory |
| `tests/test_deps.py` | gate tests exercise the seam; the module-surface test is updated if the symbol is public |

**Implementation sequence.**

1. Add a dependency that returns an async session factory (or an async context
   manager producing a session) bound to the same engine as `get_db_dependency`,
   with the production default resolving through `db/session.py`. Name it for its
   single purpose (identity/gate lookup), not for "auth service", because
   `get_auth_service` is also injected into write routes that must keep the
   route session.
2. In `get_current_user_dependency`, replace the `Depends(get_db_dependency)`
   parameter with the factory. After the token and revocation checks, open the
   session, call `auth_service.get_user_by_id(user_id, session)` inside the
   context, close the context, and only then evaluate the active flag and the
   forced-password gate on the returned `UserRead`. `_identity_select()` already
   returns a relationship-free projection; no loading change is needed.
3. Update `tests/conftest.py::async_client` to override the factory. When the
   override lends the fixture's transaction, the fixture keeps cleanup
   ownership; do not commit or close the fixture session inside the gate.
4. Nothing else in the gate changes here: token arms, the forced-password 403 and
   the current blanket 401 stay exactly as they are. Availability classification
   is B05.

**Architectural constraints.**

- The gate must not change the endpoint's session, and no later reader of the
  identity session may exist.
- Preserve the response contract: same DTO type, same outcome codes.
- Do not narrow the exception arms in this block; that is B05 and it is a
  different decision.
- Keep the dependency overridable by tests and by `dependency_overrides`.

**Required behavior tests.**

- Checkout/check-in instrumentation on the engine around `POST /dashboards/package-query`:
  the identity connection is returned before the snapshot checkout.
- The snapshot's isolation level is still Repeatable Read.
- An authenticated write route still commits normally with the new gate.
- Inactive, revoked, missing-account and forced-password cases keep their current
  outcomes.

**Negative / error-path tests.**

- A gate override that lends the fixture transaction leaves its cleanup to the
  fixture: assert no extra commit or close occurs.
- The gate closes its session even when the user lookup returns `None`.

**Evidence commands.**

```
pwsh -NoProfile -File .\Makefile.ps1 test-select tests/test_deps.py tests/dashboard_packages/test_dashboard_query_api.py tests/test_auth_api.py -q
pwsh -NoProfile -File .\Makefile.ps1 lint
pwsh -NoProfile -File .\Makefile.ps1 typecheck
```

**Risk.** **M** — a session-lifetime change on the hottest dependency. Wrong
scope leaks a connection per request; closing too early detaches the DTO.

**Acceptance criteria.** Source-plan criterion 4 (identity half) holds. One
connection is checked out and returned by the gate per request.

**Commit.** `refactor(auth): scope the identity lookup session to the gate`

**Out of scope.** Outage classification (B05); pool sizing (plan 10 PERF-206);
absolute lifetime (B10).

---

### B04 · 12.1 — Last-active-admin invariant

**Objective.** Enforce "at least one active administrator" across demotion,
deactivation and deletion by reusing the B01 lock and evaluating the
**post-transition active** administrator set, with one typed business refusal
shared by the current and deprecated routes.

**Source step.** [S] plan 12 step 1; acceptance criterion 1.
**Evidence.** [B] `update_user_role` and `update_user_active_status` read no
population and commit unconditionally; the only guard is
`_check_admin_deletion_allowed` keyed on total users; both routes pass only the
target id; no DB constraint exists.

**Files / semantic units.**

| Unit | Change |
| --- | --- |
| `src/mkobi/services/user_service.py` | shared invariant helper; lock acquired before any read in `update_user_role`, `update_user_active_status`, `delete_user` |
| `src/mkobi/interfaces/service_interfaces.py` | document the typed refusal in the service contract |
| `src/mkobi/api/routes/admin.py` | role/active/delete handlers translate the typed refusal |
| `src/mkobi/api/routes/users.py` | deprecated handlers translate the same refusal |
| `src/mkobi/db/repositories/user_repo.py` | scalar active-administrator read/predicate |

**Implementation sequence.**

1. Add one shared helper in `user_service.py` that, inside the
   `acquire_admin_population_lock` transaction: reads the target's current
   state, computes the projected post-transition active-administrator count, and
   raises a typed business refusal when the projection leaves zero active
   administrators **while other users remain**.
2. Wire it into `update_user_role` (only when the transition removes an active
   administrator: admin → non-admin), `update_user_active_status` (only on
   active → inactive for an administrator), and `delete_user` (all paths,
   including self-delete). Acquiring the lock before the existence read is
   mandatory so no path inverts the order.
3. Keep the documented behaviour that deleting the final user may leave the
   installation empty, and that an admin can hand over to another active admin
   through self-demotion or self-deactivation.
4. Do not count inactive administrators. Do not add a self-target ban: the
   restriction is availability, not identity. Keep the separate
   self-password-reset restriction untouched.
5. The refusal must be a typed service-level exception carrying
   `ErrorCode.PERMISSION_DENIED`. B08 normalizes the route codes; here both route
   families must at least stop raising the generic `ValueError` for this case.
6. Coordinate with B09: the invariant runs and can refuse **before** any
   revocation write. A refused status change performs no Redis call.

**Architectural constraints.**

- One serialization point (the B01 lock) for role, active state and deletion.
- The lock is acquired before the target write lock and held through commit.
- Promotion and activation also take the lock when they update a row, so no path
  can invert the order.
- SQL-level behaviour must be visible in the two-connection test.

**Required behavior tests (two-connection PostgreSQL).**

- Pair matrix against two administrators: delete×demote, delete×deactivate,
  demote×deactivate. Run both serial orders. Exactly one removal succeeds, one
  active administrator remains, and no pairing deadlocks.
- Singleton active administrator: demotion and deactivation return 403 and leave
  both database and revocation state unchanged.
- With a second active administrator present, self-demotion and
  self-deactivation succeed.
- A second administrator who is inactive does not satisfy the invariant.
- Final-user deletion keeps its documented behaviour.

**Negative / error-path tests.**

- Refused transition writes no revocation marker and performs no Redis call
  (assert with the mock).
- Lock timeout on the invariant path returns the 503 problem and leaves the row
  unchanged.
- Unknown target id returns the existing not-found behaviour.

**Evidence commands.**

```
pwsh -NoProfile -File .\Makefile.ps1 test-select tests/test_user_service.py tests/test_users_api.py tests/test_admin_user_management.py -q
pwsh -NoProfile -File .\Makefile.ps1 lint
pwsh -NoProfile -File .\Makefile.ps1 typecheck
```

**Risk.** **H** — lock inversion with the B01 delete path would deadlock two
administrative requests. Availability regression would lock the installation out.

**Acceptance criteria.** Source-plan criterion 1 holds in both serial orders.
The invariant is enforced in the same transaction as the write.

**Commit.** `fix(admin): enforce the last-active-admin invariant on role, status and delete`

**Out of scope.** Refusal-code normalization and docs (B08); session withdrawal
semantics (B09).

---

### V1 · Independent validation gate for B01–B04 (read-only)

**Objective.** Prove the administrative surface (B01–B04) is correct, coherent and
free of unintended behaviour change **before** B05 starts editing the auth gate.

**Nature.** This is a checkpoint, not an implementation block. It produces a
report and a verdict; it never edits code, tests, plans or audit files.

**Scope.** Only the commits delivered by B01, B02, B04, and the parts of the tree
they touched (`db/advisory_lock.py`, `db/repositories/user_repo.py`,
`db/repositories/registration_request_repo.py`, `interfaces/*`,
`services/user_service.py`, `services/auth_service.py`, `api/routes/admin.py`,
`api/routes/users.py`, `api/routes/auth.py` where registration output changed, and
the affected tests).

**Checklist.**

1. **Lock scope and ordering** — the advisory lock is transaction-scoped
   (`set_config(..., true)`), acquired before any guard read or target-row lock,
   held through commit, and released on rollback. No path acquires it after a row
   lock. No reuse of the rebuild namespace or key.
2. **Transaction and session boundaries** — approval commits exactly once; a
   failure between claim and commit leaves nothing durable; the gateway still owns
   its own session; no function closes a caller's session.
3. **Statement-level evidence** — the captured SQL shows a scalar guard/list read,
   a single `DELETE … RETURNING id`, and no relationship or aggregate loads.
4. **Test realism** — the two-connection tests genuinely hold the lock across
   sessions, are not savepoint-illusion tests, commit-and-clean their own rows, and
   would fail if the lock or the FK behaviour regressed.
5. **No overreach** — no rule change that belongs to B04, no refusal-code change
   that belongs to B08, no canonical-identity work that belongs to B11, no
   unrelated file movement.

**Outputs.** A report under `.ai/tmp` (findings with severity, evidence, and a
pass/fail verdict for each checklist line) and one ledger row update.

**Verdict rule.** `pass` → B05 starts. `findings` → one implementor applies
scoped fixes to the B01–B04 surface, then V1 re-checks. `blocked` → the Tech Lead
decides before B05 continues.

**Risk.** **L** — a review step can miss an interaction it does not test. It
complements, and does not replace, the B01–B04 block evidence or B20.

**Acceptance criteria.** All five checklist lines have a verdict and evidence; the
report states explicitly whether the `get_admins_for_update` →
`get_admin_population` rename is complete, with no remaining importer of the old
name.

**Commit.** None. V1 is read-only and produces no commit.

**Out of scope.** Any code change, any test change, B05 and later blocks, and the
final whole-plan review (B20).

---

### B05 · 12.4 — Auth gate dependency-outage classification

**Objective.** Classify only genuine availability failures on the auth gate as a
503 dependency problem without a `WWW-Authenticate` challenge, while statement
construction, mapping and unrelated defects reach the central 500 handler.

**Source step.** [S] plan 12 step 4; acceptance criterion 4.
**Evidence.** [B] the arm order is `AppException → AuthenticationError →
RevocationStoreUnavailableError → Exception(401 + challenge)`, so a database fault
is published as a credential verdict. Caveats [D6], [F8].

**Files / semantic units.**

| Unit | Change |
| --- | --- |
| `src/mkobi/api/deps.py::get_current_user_dependency` | new availability arm above the blanket arm; scoped to acquiring the identity session and fetching the user |
| `src/mkobi/api/deps.py` | reuse the project's existing classified availability predicate if one exists; otherwise a small local predicate over `OperationalError` / `InterfaceError` / pool-exhaustion timeout |
| `tests/test_deps.py` | failure-injection tests |

**Implementation sequence.**

1. Scope the classification to the two operations the plan names: opening the
   identity session and fetching the user. A failure in token decoding stays a
   credential verdict.
2. The arm catches exactly: connection-acquisition failure, pool exhaustion or
   checkout timeout, DBAPI `OperationalError`, DBAPI `InterfaceError`, and the
   project's existing classified availability errors. [D6] Do **not** catch
   `SQLAlchemyError`, `StatementError`, or `InvalidRequestError` here.
3. Raise `AppException(code=ErrorCode.SERVICE_UNAVAILABLE, detail=…)` with **no**
   `WWW-Authenticate` header.
4. Leave the typed token/credential arms and the forced-password 403 exactly as
   they are. The blanket `Exception` arm stays last and unchanged.

**Architectural constraints.**

- "Unavailable dependency" and "unexpected programming fault" must remain
  distinguishable in the response, not only in logs.
- No response-body shape change beyond the error code and status already defined
  by the central handler.
- The SPA already does not treat 503 as a 401; server must land before any client
  sign-off (plan 13 FE-006 consumes this).

**Required behavior tests.**

- Inject an availability failure during session acquisition and during the user
  fetch. Both return `503 application/problem+json` with no Bearer challenge.
- Malformed, revoked, missing-account and inactive credentials keep their 401
  outcomes and challenge.

**Negative / error-path tests.**

- `StatementError` raised from statement construction → central 500 handler, not
  503.
- `InvalidRequestError` (ORM misuse) → 500.
- An unrelated service error raised after the fetch → 500.
- A Redis revocation fault still maps through the existing
  `RevocationStoreUnavailableError` arm, unchanged.

**Evidence commands.**

```
pwsh -NoProfile -File .\Makefile.ps1 test-select tests/test_deps.py tests/test_security_headers_500.py -q
pwsh -NoProfile -File .\Makefile.ps1 lint
pwsh -NoProfile -File .\Makefile.ps1 typecheck
```

**Risk.** **M** — too broad an arm converts real bugs into retryable 503s and
hides them; too narrow an arm leaves the mass-401 sign-out.

**Acceptance criteria.** Source-plan criterion 4 (gate half) holds. The arm
cannot catch `SQLAlchemyError` as a category.

**Commit.** `fix(auth): classify auth-gate availability failures as 503`

**Out of scope.** Client behaviour (plan 13); the identity session lifetime (B03's
scope).

---

### B06 · 12.2 — Effective dashboard permission, subject contract, dead read

**Objective.** Resolve the caller's effective dashboard permission once, report
the same grant on list, detail and update, pass the subject into the update
service instead of a caller-supplied permission label, and remove the uncalled
unrestricted name read.

**Source step.** [S] plan 12 step 2; acceptance criterion 3.
**Evidence.** [B] `get_user_dashboards` substitutes `VIEW` for an admin without a
stored grant; `get_dashboard` returns `ADMIN`; `update_dashboard` accepts a
`permission` argument defaulting to `VIEW`; the route hardcodes `EDIT`;
`get_dashboard_by_name` has no caller. Caveat [F9].

**Files / semantic units.**

| Unit | Change |
| --- | --- |
| `src/mkobi/core/permissions.py` | one typed effective-permission resolver (global-admin override, else the stored grant) |
| `src/mkobi/services/dashboard_service.py` | `get_user_dashboards`, `get_dashboard`, `update_dashboard` use the resolver; `update_dashboard` takes the subject; `get_dashboard_by_name` removed |
| `src/mkobi/interfaces/service_interfaces.py` | `IDashboardService` updated; name read removed |
| `src/mkobi/api/routes/dashboards_crud.py` | pass the authenticated subject to update; derive the verdict and the response permission from the resolved value |

**Implementation sequence.**

1. Add the resolver as one function returning a typed value that carries both the
   grant and its provenance (global-admin override vs stored grant). One resolver,
   three call sites, no duplicated branch.
2. `get_user_dashboards`: report the resolved grant for every row. An
   administrator without a stored row reports the override, not `VIEW`.
3. `get_dashboard`: same resolver; the detail response permission equals the list
   permission for the same principal.
4. `update_dashboard`: replace the caller-supplied `permission` parameter with the
   authenticated subject (id + role as needed). Resolve inside the service, keep
   the current order that refuses unauthorized callers **before** any resource
   read, and report the resolved permission.
5. Update `IDashboardService` and the known direct callers: the route,
   `tests/test_services_integration.py`, and the two package tests that call
   `update_dashboard` positionally [F9]. Keep package writes on their existing
   worker/service path — they must not be re-routed through this signature.
6. Remove `get_dashboard_by_name` from the service and the interface. Keep
   `DashboardRepository`'s name lookup for internal workflows. Mention the
   interface change in release notes (B19 confirms the wording).

**Architectural constraints.**

- No user-supplied permission labels anywhere on the update path.
- Global admin bypasses the dashboard grant check, but the reported permission is
  still the documented value.
- No new query per row on the list path: the resolver takes what the existing
  access query already returns.

**Required behavior tests.**

- Global admin, dashboard-admin (stored `ADMIN`), editor and viewer each receive
  the same grant on list, detail and update for the same dashboard.
- A viewer still cannot update.
- No-grant and unknown-dashboard cases keep their existing access outcomes.
- Package clients and callable service entry points still mutate through their
  supported paths.

**Negative / error-path tests.**

- A caller-supplied permission value is impossible to inject (the parameter is
  gone) — assert by signature and by an HTTP request that carries no permission
  field.
- Unauthorized update is refused before the resource read: force a missing
  dashboard and an unauthorized caller, and assert the refusal wins.
- `DashboardRepository.get_by_name` still used internally: a regression test for
  the repository method remains.

**Evidence commands.**

```
pwsh -NoProfile -File .\Makefile.ps1 test-select tests/test_dashboards_api.py tests/test_services_integration.py tests/dashboard_packages/test_package_managed_guards.py tests/dashboard_packages/test_package_concurrency.py tests/test_permissions.py -q
pwsh -NoProfile -File .\Makefile.ps1 lint
pwsh -NoProfile -File .\Makefile.ps1 typecheck
```

**Risk.** **M** — a permission resolver reused on three surfaces can silently
change who may write. Order-before-read must survive the refactor.

**Acceptance criteria.** Source-plan criterion 3 holds. One resolver, three call
sites. The unrestricted service read no longer exists; the repository lookup does.

**Commit.** `refactor(dashboards): resolve effective permission once and pass the subject`

**Out of scope.** Layout authorization (B07); refusal codes (B08); the package
worker's own authorization.

---

### B07 · 12.3 — Layout referencing-set authorization and reference classification

**Objective.** Authorize layout reads and generic binds against the **entire**
referencing dashboard set, return typed 404 for unknown user/layout references,
403 for an existing but unreadable layout, and roll back cleanly when a
referenced row disappears mid-operation.

**Source step.** [S] plan 12 step 3; acceptance criteria 2 and 5.
**Evidence.** [B] the item read resolves one parent with `LIMIT 1` and no
ordering; `get_dashboard_ids_for_layout` already exists; `ManagedDashboardGuard.attachment`
only rejects reserved names and never checks readability; the layout routes carry
inline global-admin checks.

**Files / semantic units.**

| Unit | Change |
| --- | --- |
| `src/mkobi/db/repositories/layout_repo.py` | keep `get_dashboard_ids_for_layout`; add a set-based batch lookup for a candidate layout set (no per-dashboard query) |
| `src/mkobi/api/routes/layouts.py` | create/update/delete stay global-admin; the detail read is aligned with the **existing** collection filter; the generic bind uses the referencing-set policy |
| `src/mkobi/services/dashboard_service.py` (dashboard update) | bind check inside the authorized mutation, before persisting, using preexisting references |
| `src/mkobi/services/managed_dashboard_guard.py::attachment` | keep reserved-name rules; add the readability/authorization half it lacks |

**Implementation sequence.**

1. Establish the existing contract first: the collection read already filters for
   non-admin callers through `get_accessible_dashboard_ids` — a non-admin sees
   layouts referenced by accessible dashboards, and unbound layouts are
   admin-only. Do **not** broaden or re-implement that filter; re-read it and
   reuse it.
2. Define one policy function: given a principal and a layout, return
   `readable`, `unreadable`, or `unbound` (no referencing dashboards). Global
   admin is always readable, including a draft.
3. Collection read: leave the existing `get_accessible_dashboard_ids`-based filter
   in place. If the implementation currently queries per layout, replace it with
   one batched intersection over the candidate set (no per-dashboard query); the
   result must not change for the same principal.
4. Detail read: align it with the same accessible-dashboard intersection the
   collection uses. A non-admin sees a layout when at least one referencing
   dashboard is in their accessible set; an unbound layout is admin-only
   (`404` for a non-admin); an existing layout with references but none accessible
   is `unreadable` → 403. Global admin always `200`. Collection and detail must
   agree for the same principal.
   Replace the inline `role != UserRole.ADMIN` check in the detail handler with
   this policy; the three **write** handlers keep their global-admin requirement
   and are re-coded in B08.
5. Generic bind inside `update_dashboard`: require **edit on the destination
   dashboard** and **existing view of the layout**. Binding a draft for the first
   time requires a global administrator (404 vs 403 follows the same policy).
   Check before persisting, using references that existed before the mutation.
6. User/layout references in the same mutation: unknown target → 404
   `USER_NOT_FOUND` / `LAYOUT_NOT_FOUND` after the destination gate. Keep the
   foreign key authoritative; catch the named FK violation if the row vanishes
   during the operation, `await db.rollback()`, then return the typed 404.
7. Preserve the library-supported layout-to-many-dashboard relationship, null
   detach, reserved package rules, and the package service's internal bind. The
   filter binding API keeps its distinct dashboard-admin contract; document that
   separation (B08 owns the docs table, this block supplies the wording).

**Architectural constraints.**

- No permission expansion: the collection filter is the reference behaviour, and
  the detail path is brought into line with it.
- No per-dashboard user/grant query loop.
- No new schema; no index change.
- Duplicate and unrelated integrity violations keep their existing
  classifications; only the named reference failures are bounded.
- Package-authorized application continues through `DashboardPackageService`.

**Required behavior tests.**

- Layout referenced by two dashboards where the caller is granted only on the
  association the old single-row query could miss: detail readable; flipping the
  association insertion order does not change the verdict.
- Collection and detail agree for the same principal, including the negative case:
  a layout absent from a non-admin's collection must not be readable by detail,
  and an unbound layout is admin-only on both surfaces.
- Authorized sharing works; attempted attachment without layout view is refused
  and the destination is unchanged; null detach works.
- Missing and orphan layouts; global admin; package-owned layout.
- Unknown user and unknown layout references return the typed 404.

**Negative / error-path tests.**

- Forced FK race: the referenced row disappears at flush and at commit; both roll
  back cleanly and return the typed 404 without a 500.
- Caller without destination authorization receives the ordinary refusal (not a
  404 that leaks existence).
- Duplicate/unrelated integrity violations keep their current classification.

**Evidence commands.**

```
pwsh -NoProfile -File .\Makefile.ps1 test-select tests/test_layouts.py tests/test_layout_service.py tests/test_dashboards_api.py tests/test_dashboard_access.py -q
pwsh -NoProfile -File .\Makefile.ps1 lint
pwsh -NoProfile -File .\Makefile.ps1 typecheck
```

**Risk.** **M** — opening the layout read path is a real authorization change; a
missed association leaks a draft.

**Acceptance criteria.** Source-plan criteria 2 and 5 hold. The bind verdict is
order-independent and destination-safe.

**Commit.** `fix(layouts): authorize reads and binds against the full referencing set`

**Out of scope.** The three layout **write** refusal codes (B08); filter-binding
policy; graph duplicate classifications.

---

### B08 · 12.5 — Stable refusal codes, OpenAPI and documentation

**Objective.** Normalize role-gate denials to `INSUFFICIENT_PERMISSIONS` and
last-admin business denials to `PERMISSION_DENIED`, replace the per-route
`ValueError` translation with the typed refusal, and align OpenAPI and the four
permission documents. Status stays 403.

**Source step.** [S] plan 12 step 5; acceptance criterion 6.
**Evidence.** [B] three layout writes test `role != UserRole.ADMIN` inline and
answer `PERMISSION_DENIED`; the admin delete route answers `ACCESS_DENIED` while
the deprecated delete answers `PERMISSION_DENIED`; `test_refusal_code_normalisation.py`
pins already-normalized sites and does not pin `admin.py`. Caveat [F16].

**Files / semantic units.**

| Unit | Change |
| --- | --- |
| `src/mkobi/api/routes/layouts.py` | the three write handlers depend on `require_admin_role`; delete the inline role test and its `PERMISSION_DENIED` raise |
| `src/mkobi/api/routes/admin.py` | last-admin refusal renders `PERMISSION_DENIED` (was `ACCESS_DENIED`) |
| `src/mkobi/api/routes/users.py` | same code on the deprecated route; remove the generic `ValueError` arm once the typed refusal is what the service raises |
| `docs/08-security/error-format.md` | code table rows for role prerequisites vs policy denials |
| `docs/08-security/access-control.md` | same separation; layout read policy; dashboard-admin grants vs global role |
| `docs/04-admin/admin-api.md` | last-admin refusal code; 403 rows |
| `docs/02-dashboards/dashboard-configuration-api.md` | layout/bind refusal codes and effective-permission reporting |
| `tests/test_refusal_code_normalisation.py` | additive coverage for admin/users and the three layout writes |

**Implementation sequence.**

1. Layout writes: switch to the shared `require_admin_role` dependency. The
   dependency already raises `INSUFFICIENT_PERMISSIONS`; delete the inline check.
2. Admin last-admin refusal: answer `PERMISSION_DENIED`. Do the same on the
   deprecated route. [F16] Before removing any `except ValueError` arm, confirm
   the service raises the typed refusal for this business case; if
   `UserService._validate_role` can still emit `ValueError` for an invalid role,
   keep a typed conversion rather than deleting the arm blindly. A residual
   `ValueError` must not become a 500.
3. Update OpenAPI `responses` on the touched routes: the 403 entry remains, its
   example/problem type reflects the new code, and the descriptions match the
   behaviour.
4. Update the four documents. State separately: (a) global role requirement,
   (b) dashboard-scoped admin grants and what they may manage, (c) the
   global-admin-only dashboard create and unbound-layout behaviour.
5. Add the normalization tests for `admin.py` and `users.py` plus the three
   layout writes; keep the existing pins intact.

**Architectural constraints.**

- HTTP status stays 403; only the stable code changes.
- One code per refusal class: role prerequisite vs authorization policy denial.
- No frontend message-map edit; the client owns the vocabulary (the existing
  suite states this).

**Required behavior tests.**

- Three layout writes return `INSUFFICIENT_PERMISSIONS` for a non-admin.
- Last-admin demotion/deactivation/delete return `PERMISSION_DENIED` on both the
  current and the deprecated route.
- OpenAPI for the touched operations declares the 403 problem response and the
  documented code. `tests/test_openapi.py` and the contract checks agree.
- The docs tables agree with the emitted codes.

**Negative / error-path tests.**

- A viewer calling a layout write still receives 403 (not 404) and no write
  occurs.
- An invalid role on a user update still yields the documented validation
  outcome, not a 500.
- Unrelated 403 sites are unchanged (the existing normalization pins still pass).

**Evidence commands.**

```
pwsh -NoProfile -File .\Makefile.ps1 test-select tests/test_refusal_code_normalisation.py tests/test_openapi.py tests/test_layouts.py tests/test_admin_user_management.py tests/test_users_api.py -q
pwsh -NoProfile -File .\Makefile.ps1 config-check --offline
```

**Risk.** **L** — code/label change with a broad but shallow surface. The main
hazard is deleting a `ValueError` arm before the typed replacement exists.

**Acceptance criteria.** Source-plan criterion 6 holds. OpenAPI and docs agree
with the wire codes.

**Commit.** `refactor(authz): normalize refusal codes and document the permission model`

**Out of scope.** Any change to who may do what (B04, B07 already decided that).

---

### B09 · 04.1 — Session withdrawal, logout fault contract, reactivation

**Objective.** Make administrative withdrawal monotonic and durable, make
reactivation require a fresh sign-in, make logout fail loudly with an expired
cookie when revocation cannot be confirmed, and make deactivation/reset
partial-state responses truthful.

**Source step.** [S] plan 04 step 1; acceptance criteria 1 and 3.
**Evidence.** [B] `clear_user_tokens_revocation` exists and is imported only by
the reactivation branch; both blacklist writers are bare `setex`; `logout` awaits
both and deletes the cookie last; deactivation and reset answer
`INTERNAL_ERROR`; `change_password` answers 503 while its comment claims
otherwise. Caveats [D4], [F6], [F14].

**Files / semantic units.**

| Unit | Change |
| --- | --- |
| `src/mkobi/core/security.py` | remove `clear_user_tokens_revocation`; `revoke_token` and `revoke_refresh_token` translate Redis faults to `RevocationStoreUnavailableError`; monotonic cutoff in `revoke_all_user_tokens`; marker retained for at least the refresh lifetime |
| `src/mkobi/api/routes/admin.py` | delete the reactivation marker-delete branch; require a successful cutoff establishment before an inactive→active commit; leave an already-active account's sessions alone; truthful 503 partial state on deactivation and reset |
| `src/mkobi/api/routes/auth.py::logout` | on writer fault, raise the 503 with the cookie-expiry header attached to the error response; on success, both revocations and cookie expiry still occur |
| `src/mkobi/api/routes/auth.py::change_password` | correct the stale comment |
| `src/mkobi/api/routes/admin.py` | OpenAPI response declarations for the changed operations |
| `tests/test_admin_user_management.py` | [D4] replace the two deletion-pinning tests |
| `tests/test_revocation_store_outage.py`, `tests/test_user_token_revocation_marker.py` | fault and cutoff coverage |

**Implementation sequence.**

1. Remove `clear_user_tokens_revocation` and its reactivation call. Reactivation
   leaves the cutoff in place; the user must sign in again.
2. Wrap both per-token writers so a Redis fault raises
   `RevocationStoreUnavailableError`. Keep `is_token_revoked` /
   `is_refresh_token_revoked` reads fail-closed as they are.
3. Make the user-wide cutoff monotonic: a later cutoff never moves backwards for
   the same user, and its TTL covers already-issued refresh credentials.
4. `admin.py` reactivation: take the cutoff **before** committing the
   inactive→active change. A failed cutoff write leaves the account inactive so a
   retry is safe (including recovery from an earlier failed deactivation writer).
   Setting an already-active user to active performs no withdrawal work.
5. Deactivation and admin reset: when the primary write succeeded but the
   post-commit withdrawal write failed, answer the typed 503 with truthful
   partial-state detail (operation-specific text preserved).
6. `logout`: attempt both revocations; on the first fault, raise the 503 problem
   with `Set-Cookie` expiring the refresh cookie attached to the **error**
   response. Rearranging FastAPI's temporary success response loses the header —
   attach it to the exception response.
7. [D4] Replace `test_reactivation_removes_the_marker_key` and
   `test_reactivation_restores_authentication` with: (a) a pre-cutoff credential
   stays refused after reactivation while a new login is admitted, and (b) an
   already-active activation leaves existing sessions untouched.
8. Fix the change-password comment so it states the actual 503 behaviour.

**Architectural constraints.**

- Two mechanisms stay distinct: user-wide cutoff for administrative withdrawal,
  per-token blacklist for logout.
- Concurrent-tab refresh behaviour stays as it is (SPEC 3.22).
- No revocation write on a refused last-active-admin transition (B04 decides
  first).
- [D11] Real Redis is mocked in the suite; use the stateful doubles plus targeted
  fault injection and label the evidence accordingly.

**Required behavior tests.**

- Deactivate then reactivate: a credential issued before the cutoff is still
  refused after reactivation; a fresh login succeeds.
- Repeated activate on an already-active account leaves sessions alone.
- Failed withdrawal write on deactivation, then failed reactivation cutoff: the
  account stays inactive; a successful retry requires a fresh login.
- Logout: both revocations and cookie expiry occur on success; each writer fault
  individually returns an RFC 9457 503 carrying the expiry cookie and a message
  that revocation could not be confirmed.
- Deactivation and reset return the documented 503 partial-state responses while
  the successful primary writes remain committed.

**Negative / error-path tests.**

- A last-active-admin refusal makes no withdrawal write (assert no Redis call).
- `clear_user_tokens_revocation` has no remaining importer: a module-surface or
  grep assertion in the test suite.
- Cookie-on-error: assert the header is present on the exception response, not on
  a discarded success response.

**Evidence commands.**

```
pwsh -NoProfile -File .\Makefile.ps1 test-select tests/test_admin_user_management.py tests/test_revocation_store_outage.py tests/test_user_token_revocation_marker.py tests/test_token_revocation.py tests/test_auth_api.py -q
pwsh -NoProfile -File .\Makefile.ps1 lint
pwsh -NoProfile -File .\Makefile.ps1 typecheck
```

**Risk.** **H** — withdrawal is the security-critical control. A monotonicity
bug either strands revoked users or readmits withdrawn sessions.

**Acceptance criteria.** Source-plan criteria 1 and 3 hold, with the [D11]
Redis-evidence limitation stated in the block hand-off. The deliverable is API
behaviour, the error message and the documentation; there is no reactivation UI
change [Q5].

**Commit.** `fix(auth): preserve the withdrawal cutoff and fail logout revocation loudly`

**Out of scope.** Absolute lifetime (B10); the legacy route retirement (deferred,
[D12]); any frontend change [Q5].

---

### B10 · 04.2 — Absolute session lifetime

**Objective.** Put one signed origin claim on every session family, cap refresh
expiry, cookie Max-Age and refreshed access expiry by the remaining absolute
lifetime, and keep one release of `iat`-as-origin for legacy tokens.

**Source step.** [S] plan 04 step 2; acceptance criterion 2.
**Evidence.** [B] `create_access_token` sets `exp`/`iat`/`jti`; `create_refresh_token`
does the same for the refresh lifetime; login sets a full `max_age`; refresh
re-mints both and re-sets the full cookie; no origin claim exists. Caveats [D5],
[F7].

**Files / semantic units.**

| Unit | Change |
| --- | --- |
| `src/mkobi/core/security.py` | `session_started_at` minted inside `create_access_token` and `create_refresh_token` (default = issuance time); a monkeypatchable clock helper; remaining-lifetime computation |
| `src/mkobi/core/security.py::are_tokens_revoked` | compare the marker against the origin claim when present, else `iat` |
| `src/mkobi/services/auth_service.py` | initial login mints the origin |
| `src/mkobi/api/routes/auth.py::refresh` | validate the origin, cap the new expiry and the cookie, refuse past the deadline |
| `src/mkobi/api/deps.py` | access gate passes the origin (or `iat` for legacy) to the revocation comparison |
| `docs/01-auth/auth-api.md`, `docs/08-security/security-overview.md`, `docs/SPEC.md`, `docs/90-adr/adr-005-session-lifetime-and-withdrawal.md` | timing and withdrawal rules |
| `tests/conftest.py` or one shared test helper | single helper that builds test tokens with the claim |

**Implementation sequence.**

1. Add the clock seam: one module-level helper returning epoch milliseconds, so a
   test can freeze it. No new dependency, no per-call parameter threaded through
   117 call sites [D5].
2. Mint `session_started_at` inside both token factories, defaulting to the
   current time. Hand-built test tokens therefore stay valid [D5]. Extend one
   shared test helper for tokens that must carry a specific origin; do not edit
   call sites ad hoc.
3. Carry the origin unchanged through refresh: a refreshed access token inherits
   the family's origin. `iat` remains the issuance time; rewriting it would make
   a refreshed token look older than a withdrawal marker and break the rotation
   contract.
4. Absolute deadline = origin + configured refresh lifetime. Cap the new refresh
   `exp`, the cookie `max_age`, and any access token minted from refresh at that
   deadline. Past the deadline, refresh is refused as an authentication failure.
5. Change the withdrawal comparison input in `are_tokens_revoked` and the gate:
   origin claim when present, else the signed `iat`. Legacy access tokens still
   compare `iat` until they expire.
6. Document the transition timeline where operators read it: one release of
   `iat`-as-origin, then one full refresh lifetime before the claim is required.
   [Q2] Author `docs/90-adr/adr-005-session-lifetime-and-withdrawal.md`, following
   `adr-004-cookie-refresh-tokens.md`'s front matter and format. If another branch
   has already claimed the `adr-005` number, renaming at integration is a B19 task,
   not a blocker. Keep `docs/SPEC.md` in sync.

**Architectural constraints.**

- One claim, one convention (epoch milliseconds, matching `iat`).
- No change to the cookie attributes or `SameSite`/`HttpOnly` policy.
- Backward compatibility is a hard requirement: tokens without the claim must
  keep working through the documented window.
- `api/deps.py` edits follow B03 and B05 [D14].

**Required behavior tests.**

- Injected clock: rotation carries one origin across three rotations.
- Expiry and cookie duration shrink with remaining lifetime.
- Parallel refreshes inside the allowed window both succeed.
- Every token in the family is unusable at the same deadline.
- A legacy token without the claim transitions using its signed issuance time.
- A rotation racing withdrawal cannot mint a usable access credential for the
  withdrawn family.

**Negative / error-path tests.**

- A token with a future-dated origin is refused.
- A token with a malformed/non-integer origin is refused as an invalid token.
- A refresh exactly at the deadline boundary is refused (assert the boundary
  convention chosen and documented).

**Evidence commands.**

```
pwsh -NoProfile -File .\Makefile.ps1 test-select tests/test_security.py tests/test_auth_api.py tests/test_auth.py tests/test_deps.py -q
pwsh -NoProfile -File .\Makefile.ps1 lint
pwsh -NoProfile -File .\Makefile.ps1 typecheck
```

**Risk.** **H** — a wrong origin comparison silently shortens or extends every
session; a wrong `iat` rewrite breaks refresh after any password change.

**Acceptance criteria.** Source-plan criterion 2 holds. Hand-built tokens in the
existing suite still validate.

**Commit.** `feat(auth): enforce an absolute session lifetime with a signed origin claim`

**Out of scope.** A separately configurable absolute window (the plan explicitly
defers it); refresh-token rotation semantics beyond the cap.

---

### B11 · 04.3 — Canonical account identity across writers

**Objective.** Apply one lowercase normalization to validated addresses at every
identity writer and lookup — login DTO and form, registration, user create/update,
both email repositories, the throttle digest, and bootstrap provisioning — and
align settings and provisioning so the shipped local identity is expressible.

**Source step.** [S] plan 04 step 3; acceptance criterion 4 (writer half).
**Evidence.** [B] both repositories compare exactly; the service lowercases only
the domain and only for the blocklist; `LoginRequest.email` is `EmailStr`; the
admin default is `admin` while provisioning supplies `admin@mkobi.local`, which
`EmailStr` rejects; no normalization function exists. Caveats: keep the byte-exact
unique index over canonical values (no functional index) — `[DOC-UPDATE]` for
plan 14's inventory.

**Files / semantic units.**

| Unit | Change |
| --- | --- |
| `src/mkobi/utils/validators.py` | one `canonical_email(value: str) -> str` operating on the **validated** address |
| `src/mkobi/models/auth.py` | `LoginRequest`, the registration request DTO and the form-login input normalize via the same function |
| `src/mkobi/models/user.py` (create/update DTOs) | same normalization |
| `src/mkobi/db/repositories/user_repo.py`, `registration_request_repo.py` | lookups and writes use the canonical value |
| `src/mkobi/services/auth_service.py` | registration, create/update, and login paths use the canonical value; remove the domain-only ad hoc lowercase |
| `src/mkobi/api/routes/auth.py::_identifier_digest` call path | digest the canonical identifier |
| `src/mkobi/db/starter.py::ensure_admin_user` | normalize the configured address before the upsert; `ON CONFLICT (email)` keeps working |
| `src/mkobi/config.py`, `.env.example`, `Makefile.ps1` | local development default becomes `admin@example.com`; deployed environments require an operator-provided address under the existing strength checks |

**Implementation sequence.**

1. Add `canonical_email` next to the existing validators. It lowercases a
   validated address; it does not invent, trim, or repair one. Note that `EmailStr`
   normalizes IDN domains to punycode, so the canonical value derives from the
   validated form.
2. Apply it at every writer/lookup listed above. Keep the repository comparison
   exact (`==`) over canonical values — the byte-exact unique indexes are the
   concurrency guard.
3. Normalize before the throttle digest is computed, so case-varied attempts
   share one budget.
4. Bootstrap: normalize the configured address; change the local development
   default to `admin@example.com`; deployed tiers keep requiring an
   operator-provided address under the existing strength checks and refuse before
   provisioning with actionable English guidance.
5. Align `Makefile.ps1`, `.env.example`, the run guide and worktree/Docker docs
   with the new default. Keep the Pydantic DTOs and the OpenAPI artifact in sync
   (`config-check --offline`).
6. Do not change passwords, ids, roles or relationships.

**Architectural constraints.**

- One rule (lowercase on validated addresses), one function, every writer.
- No functional index; the existing unique constraints over canonical values
  remain the guard. Plan 14 must not add one — record this for its inventory.
- `.local` addresses stop being a supported shape; the shipped default must be a
  valid address.

**Required behavior tests.**

- Case-varied login succeeds against the stored canonical value.
- Registration with a case variant of an existing address is the documented
  duplicate.
- User create/update via the admin API stores the canonical value.
- Throttle keys are normalized: two case-varied failures share one budget.
- JSON login, form login and SPA bootstrap all accept the provisioned identity.
- Concurrent case-variant writes: exactly one row (DB-backed).
- Invalid deployed settings fail before provisioning with actionable guidance.
- A renamed bootstrap account keeps its id, hash, role and grants.

**Negative / error-path tests.**

- A bare username or `.local` address is refused by the DTO with a validation
  error, not silently repaired.
- A repository lookup with a non-canonical argument still resolves only through
  the canonical path (assert the caller normalizes; the repository does not
  double-normalize).
- No normalization of the password field anywhere.

**Evidence commands.**

```
pwsh -NoProfile -File .\Makefile.ps1 test-select tests/test_auth_service.py tests/test_auth.py tests/test_users_api.py tests/test_validators.py tests/test_config.py -q
pwsh -NoProfile -File .\Makefile.ps1 config-check --offline
pwsh -NoProfile -File .\Makefile.ps1 lint
pwsh -NoProfile -File .\Makefile.ps1 typecheck
```

**Risk.** **H** — identity normalization touches login, registration and
provisioning at once; a mismatch between writer and lookup locks everyone out of
a fresh stack.

**Acceptance criteria.** Source-plan criterion 4 (writer half) holds. A fresh
local stack produces an identity usable from JSON login, form login and the SPA.

**Commit.** `feat(identity): canonicalize account emails across writers and lookups`

**Out of scope.** The data migration (B12); password policy; the OpenAPI artifact
regeneration mechanics (use the existing tooling).

---

### B12 · 04.4 — Identity migration revision and collision preflight

**Objective.** Author Alembic revision `000000000008` that rewrites
`users.email` and `registration_requests.email` to their canonical form, with a
frozen Python transform, a read-only collision/invalid-address preflight before
any `UPDATE`, and the documented merged-chain order behind plan 14's ingestion
paging index (`000000000007`).

**Source step.** [S] plan 04 step 4; acceptance criterion 4 (migration half).
**Evidence.** [B] the integrated head below this revision is `000000000007`
(plan 14's ingestion-batch paging index `ix_ingestion_paging`); `000000000004` is
reserved and absent; `000000000006` is the precedent for a refusing downgrade;
single migration transaction under a session-scoped advisory lock; `alembic check`
runs in CI. Caveats [D10], [F3].

**Files / semantic units.**

| Unit | Change |
| --- | --- |
| `alembic/versions/000000000008_<slug>.py` | **new** revision: `revision = "000000000008"`, `down_revision = "000000000007"` (plan 14's paging index) |
| same file | frozen canonical transform (Python-side row loop, not SQL `lower()`), read-only preflight, ordered `UPDATE`s, explicit downgrade refusal |
| `tests/` | a migration rehearsal module `tests/test_identity_email_migration.py`, modelled on `tests/dashboard_packages/test_batch_migration.py` |
| `docs/` (run guide / migration notes) | coordinated-window, preflight, backup/rollback and linearization notes |

**Implementation sequence.**

1. Write the preflight as a read-only query over both tables: case-variant
   collisions within each table, and addresses that the writer's `EmailStr` would
   reject. Raise a named exception (mirroring `IncompatibleDowngradeRefused` in
   `000000000006`) **before** issuing any `UPDATE`.
2. Freeze the transform in the revision file as Python: apply the same lowercase
   rule the application writer uses. Do not delegate to SQL `lower()`, whose
   result under the builtin `C.UTF-8` collation is not guaranteed to match
   `str.lower()` for non-ASCII input.
3. Update both tables inside the existing single migration transaction. Preserve
   foreign keys and account-to-request history; do not rewrite ids, hashes, roles
   or grants.
4. Downgrade: refuse when a value rewrite cannot restore original case; point at
   the backup/rollback procedure instead of a Python "restore".
5. Document the linearization: this revision becomes the single head **after**
   plan 14's paging index. The order is
   `... → 000000000006 → 000000000007 (paging index) → 000000000008 (identity)`,
   so this revision's `down_revision` is `000000000007`. A merged-chain rehearsal
   runs that full sequence and re-runs the collision/preflight and downgrade
   rehearsals. Do **not** touch `000000000004`.
6. Add the rehearsal test: a throwaway database, upgrade with a colliding fixture
   → refusal with zero rows written; upgrade with clean data → canonical values;
   downgrade refusal when case was rewritten; `alembic check` clean afterwards.

**Architectural constraints.**

- Exactly one transaction per run; no `CONCURRENTLY`; no new index.
- The revision must be idempotent-safe to re-run only in the Alembic sense (it
  runs once); tests recreate the database.
- The migration must not invent addresses for invalid legacy rows: the preflight
  refuses and operators resolve.

**Required behavior tests (Docker test tier).**

- Upgrade from `000000000007` to `000000000008` on a database seeded with
  case-variant duplicates in `users` and in `registration_requests`: the revision
  raises before any row changes; assert row counts and values are untouched.
- Clean fixture: both tables hold canonical lowercase values afterwards; unique
  constraints still hold; ids/hashes/roles unchanged.
- Downgrade refusal after a case rewrite: named exception, no reversing DDL.
- `alembic check` reports no drift after upgrade.
- An invalid legacy address fixture refuses with an actionable message.

**Negative / error-path tests.**

- A collision only in `registration_requests` (not `users`) still refuses.
- A preflight failure leaves the Alembic version table at `000000000007`.

**Evidence commands.**

```
pwsh -NoProfile -File .\Makefile.ps1 stack-info
pwsh -NoProfile -File .\Makefile.ps1 test-select tests/test_identity_email_migration.py -q
pwsh -NoProfile -File .\Makefile.ps1 migration-check
```

**Risk.** **H** — a data rewrite with unique constraints. A missed collision
aborts mid-update or, worse, silently merges accounts.

**Acceptance criteria.** Revision `000000000008` upgrades and downgrades as
specified, the preflight aborts before writes, and the merged-chain order behind
plan 14's `000000000007` is documented and rehearsed.

**Commit.** `feat(migrations): canonicalize account emails with a collision preflight`

**Out of scope.** Plan 14's index revision itself (owned by plan 14 at
`000000000007`). The joint merged-chain rehearsal now runs during integration;
see [§4.21](#421-deferred-and-blocked-items) DF6.

---

### B13 · 04.5 — Application log redaction and AUTH-012 documentation

**Objective.** Redact credential-shaped path segments from the application's own
access records while the compatibility route still serves, and document the admin
reset as the only recovery for a committed approval whose credential was not
stored.

**Source step.** [S] plan 04 step 5 (application half only) [D12].
**Evidence.** [B] the deprecated GET carries the handle in the path; the
application access log is the `uvicorn.access` logger configured in
`core/logging_config.py`; the C04-5 gap is documented at the route.

**Files / semantic units.**

| Unit | Change |
| --- | --- |
| `src/mkobi/core/logging_config.py` | a redaction filter applied to the access-log handler/logger, rewriting credential-shaped segments in the recorded path |
| `src/mkobi/core/logging_config.py::setup_logging` | install the filter for both console and file handlers |
| `docs/08-security/security-overview.md` | both delivery paths and their logging behaviour |
| `docs/01-auth/auth-api.md` | AUTH-012 correction: admin reset is the recovery; the same approval cannot be repeated |
| `docs/04-admin/admin-api.md` | reset operation, including the `user_id` it takes |
| `tests/` | redaction unit test + a request-level assertion with an inert fixture marker |

**Implementation sequence.**

1. Implement the redaction as a logging filter over the record's message: any
   path segment matching the credential-shaped route (the temp-password retrieval
   path) is replaced with a stable placeholder. Keep it a pure function so it is
   unit-testable.
2. Install the filter in `setup_logging` on the handlers attached to
   `uvicorn.access` and on the application handlers, so JSON and standard formats
   both get it.
3. Keep the redaction on the 404 path: an unknown handle must also be redacted.
4. Document AUTH-012: a committed approval whose credential publication failed
   is recovered by an admin reset for the returned `user_id`; repeating the
   approval is impossible once the request is approved.
5. This block does **not** remove the deprecated GET route, its OpenAPI entry or
   its compatibility test [D12].

**Architectural constraints.**

- No behavioural change to credential delivery; only log content.
- The filter must be idempotent and must not touch non-credential paths.
- Edge log redaction belongs to plan 10; do not edit nginx.

**Required behavior tests.**

- A record whose message carries a credential-shaped path segment is rewritten;
  the marker is absent from the emitted record.
- An unrelated path (for example a dashboard id) is unchanged.
- The filter is actually installed after `setup_logging` (assert on the handler
  filters).
- A request to an unknown handle emits records without the marker.

**Negative / error-path tests.**

- A message with no path is untouched.
- Multiple occurrences in one message are all redacted.
- Non-string record arguments do not raise.

**Evidence commands.**

```
pwsh -NoProfile -File .\Makefile.ps1 test-select tests/api/test_temp_password_retrieval.py tests/test_health.py -q
pwsh -NoProfile -File .\Makefile.ps1 lint
pwsh -NoProfile -File .\Makefile.ps1 typecheck
```

**Risk.** **M** — a half-done redaction is worse than none: it invites confidence
without covering the format actually deployed.

**Acceptance criteria.** The marker never appears in application access records,
for the compatibility route and its 404. AUTH-012 is documented in both the auth
and admin guides.

**Commit.** `feat(security): redact credential paths from application access logs`

**Out of scope.** Edge redaction (plan 10 OPS-023); route retirement (deferred,
[D12]).

---

### B14 · 15.1 — Issuer-local credential holder and opaque locator registry

**Objective.** Keep the delegated plaintext credential only in issuing-process
memory, publish an expiring opaque locator in Redis, claim it atomically, and
preserve post-commit issuance, one-time retrieval, 404 semantics and the typed
503 on a store fault.

**Source step.** [S] plan 15 step 1; acceptance criterion 1 (local half).
**Evidence.** [B] `TempPasswordStore.store` writes the password itself under
`temp_pwd:{token}`; `retrieve` returns the GET result; issuance passes the
plaintext after commit; `get_temp_password_store` builds a store per request; the
test client builds `ASGITransport` with no lifespan. Caveats [D13], [F2], [F15].

**Files / semantic units.**

| Unit | Change |
| --- | --- |
| `src/mkobi/core/temp_password_store.py` | split: a process-local holder for plaintext; the Redis-facing component accepts and returns opaque locators only |
| `src/mkobi/app.py::lifespan` | construct the per-process holder, schedule its expiry cleanup, and expose it on application state |
| `src/mkobi/api/deps.py::get_temp_password_store` | return the lifespan-scoped holder in production; accept an injected holder so tests work without lifespan [F15] |
| `src/mkobi/services/auth_service.py` | `reset_password_admin` and `approve_registration_request` hand the committed credential to the holder, then publish the locator |
| `tests/conftest.py` | override the store/holder dependency with a fresh in-memory instance per test |
| `tests/core/test_temp_password_store.py`, `tests/api/test_temp_password_retrieval.py` | rewrite around locator-only Redis content |

**Implementation sequence.**

1. Introduce the holder: bounded, per-process, monotonic expiry, plaintext never
   serialized. Entry removed by the claim winner only.
2. Store flow: write the plaintext into the holder first, then publish the opaque
   locator with the configured TTL. If publication fails, discard the local entry
   and report `credential_stored: false` (the existing contract).
3. Claim flow: pop the local entry and delete the locator; decide the winner so
   two concurrent claimants in one process yield exactly one 200. A missing,
   expired, spent, or previous-process locator returns 404; a Redis fault on
   retrieval returns the existing typed 503.
4. Lifespan: create the holder once per process, run expiry cleanup on the
   application lifecycle, and dispose it on shutdown. Make the dependency
   injectable so `ASGITransport(app)` tests work without a lifespan.
5. Ensure no credential or handle content is logged by service or API paths, and
   keep response caching disabled on credential delivery.
6. [D13] Do not enable issuer locality in a deployed topology here. Record the hard
   deployment gate: this code must not be released while the API runs multiple
   workers; plan 01's single issuer is the prerequisite, and 15.3 is the cutover.

**Architectural constraints.**

- Redis must never receive plaintext: the store API takes/returns opaque data
  only.
- Post-commit issuance is preserved; the holder is not transactional.
- Process exit invalidates outstanding handles — the documented, owner-accepted
  trade-off. `credential_stored: false` still reports a failed publication.
- No new service; no new dependency.

**Required behavior tests.**

- Direct key inspection of the store double: only opaque locator data enters
  Redis, never the password.
- Two concurrent authorized claimants in one process: one success, one 404.
- Unauthorized callers are refused and do not consume a claim.
- Expired and previous-process handles return 404.
- Retrieval fault returns RFC 9457 503.
- Post-commit publish failure returns `credential_stored: false` and permits the
  documented admin-reset recovery.
- Restart with a known fixture handle loses it; fresh issue/claim works after
  restart.
- No credential appears in captured log records.

**Negative / error-path tests.**

- A holder that is full or at its bound refuses cleanly without corrupting an
  existing entry (assert the bound policy chosen and documented).
- A double claim of the same locator after the winner: 404.
- The test client works without a lifespan (injectable seam) — an explicit
  regression test.

**Evidence commands.**

```
pwsh -NoProfile -File .\Makefile.ps1 test-select tests/core/test_temp_password_store.py tests/api/test_temp_password_retrieval.py tests/test_auth_service.py tests/test_app_lifespan.py -q
pwsh -NoProfile -File .\Makefile.ps1 lint
pwsh -NoProfile -File .\Makefile.ps1 typecheck
```

**Risk.** **H** — a credential-handling rewrite. A wrong claim order leaks a
credential twice or loses it after commit.

**Acceptance criteria.** Source-plan criterion 1 (local half) holds with the [D11]
evidence limitation stated. The store cannot store plaintext.

**Commit.** `feat(security): keep delegated credentials in issuer memory behind opaque locators`

**Out of scope.** Deployment topology (plan 01), the cutover (15.3), plan 09
Redis fixtures.

---

### B15 · 15.2 — Authenticated Redis wiring across the local stack

**Objective.** Give every Redis consumer one deployment secret through the
existing `RedisSettings.password` / `REDIS__PASSWORD_FILE` plumbing, enable server
authentication without exposing the secret in argv, output or interpolated URLs,
and prove authenticated readiness, queue, revocation, rate-limit and backup paths.

**Source step.** [S] plan 15 step 2; acceptance criterion 2 (local half).
**Evidence.** [B] `RedisSettings.password` exists and the secret-file source is
supported; both factories already pass it; the Compose Redis services carry no
`command`/`requirepass` and health-check with an unauthenticated `redis-cli ping`;
the backup/restore helpers call unauthenticated `redis-cli`; this worktree's
`.env` has no `REDIS__PASSWORD`. Caveats [D11], [D13]; plan 02 owns the
provisioning schema, plan 10 owns backup operations.

**Files / semantic units.**

| Unit | Change |
| --- | --- |
| `docker/docker-compose.yml` | Redis service consumes a mounted, protected config carrying `requirepass` from the stack secret; app and RQ worker receive the same secret via `REDIS__PASSWORD_FILE` |
| `docker/docker-compose.test.yml` | isolated test credential, same shape |
| `docker/docker-compose.override.yml` (if it starts Redis) | same secret plumbing; no duplicate literal |
| healthcheck | authenticated PING using `REDISCLI_AUTH` from the environment, not `-a` in argv |
| `src/mkobi/core/redis_client.py`, `src/mkobi/core/task_queue.py`, `rq_worker_wrapper.py` | verify the configured password is consumed for sync, async and worker URLs; no URL with a credential is logged |
| `Makefile.ps1` (PING / backup / restore helpers) | authenticated invocation through environment, never argv |
| `.env.example` | `REDIS__PASSWORD_FILE` documented; no secret value |
| `tests/` | a test that reads the configured password plumbing from settings rather than from a mocked client |

**Implementation sequence.**

1. Add the secret to the local stack provisioning (one value per stack). The
   Redis server reads `requirepass` from a mounted config file with restrictive
   permissions; do **not** pass the credential as a command argument and do not
   interpolate it into a URL that appears in `docker compose config` output.
2. Point app, worker and any Redis-touching one-shot service at the same file via
   `REDIS__PASSWORD_FILE`.
3. Healthcheck: use `REDISCLI_AUTH` (redis-cli reads it from the environment) so
   the secret never appears in the process arguments or health output.
4. Verify the consumer inventory: readiness, queue enqueue/consume, revocation
   read/write, rate limiting, and the backup/restore PING path.
5. Add a test that asserts the settings layer resolves the password from
   `REDIS__PASSWORD_FILE` (the autouse Redis mock hides authentication from the
   suite, so the plumbing itself must be asserted).
6. [D13] Do not perform the production credential cutover here. Record the
   release gate: enabling authentication in a deployed environment is 15.3 and
   requires the coordinated window.

**Architectural constraints.**

- One secret per stack; no second literal.
- Keep the existing fail-closed revocation and configured rate-limit degradation
  behaviour during faults.
- `docker compose config` output must not contain the secret value.
- Do not take ownership of plan 02's provisioning schema or plan 10's backup
  operations; consume what exists and list the overlap for the Tech Lead.

**Required behavior tests.**

- Authenticated readiness, queue enqueue/consume, revocation, rate limit and
  backup smoke all pass against the isolated test stack.
- A mismatched credential fails readiness loudly.
- The settings plumbing test proves `REDIS__PASSWORD_FILE` is consumed.
- No secret appears in `docker compose config`, logs, or readable command
  arguments (assert by inspection and a scripted grep of the rendered config).

**Negative / error-path tests.**

- Redis started without the secret while clients are configured with one: the
  health/readiness path fails closed, not silently unauthenticated.
- An empty or unreadable secret file refuses startup with an actionable error.

**Evidence commands.**

```
pwsh -NoProfile -File .\Makefile.ps1 stack-info
docker compose -f docker/docker-compose.test.yml config --quiet
pwsh -NoProfile -File .\Makefile.ps1 config-check --contracts
pwsh -NoProfile -File .\Makefile.ps1 test-select tests/test_config.py tests/test_task_queue.py tests/test_health.py -q
```

**Risk.** **M** — deploying Redis auth without every consumer converts a
maintenance window into an outage. Locally this is contained by the isolated
stack.

**Acceptance criteria.** Source-plan criterion 2 (local half) holds. No secret
reaches argv, logs or rendered config.

**Commit.** `chore(redis): require authentication across the local stack`

**Out of scope.** The coordinated production cutover (15.3, blocked); plan 02's
secret schema; plan 10's backup ownership; edge proxy configuration.

---

### B16 · 15.4 — Change-password dual bound and 72-byte input ceiling

**Objective.** Enrol change-password in the existing dual rate limit and reject
an over-long `current_password` before any hashing work, at a strict 72 UTF-8-byte
bound that preserves valid bytes.

**Source step.** [S] plan 15 step 4; acceptance criterion 3.
**Evidence.** [B] `change_password` calls neither `_enforce_dual_rate_limit` nor
`AsyncRateLimiter`; `ChangePasswordRequest.current_password` is a bare `str`.
Caveats [D1], [F1].

**Files / semantic units.**

| Unit | Change |
| --- | --- |
| `src/mkobi/models/auth.py::ChangePasswordRequest` | strict 72 UTF-8-byte validator on `current_password`, enforced before verification, preserving valid bytes |
| `src/mkobi/api/routes/auth.py::change_password` | call `_enforce_dual_rate_limit` with the authenticated user identifier and `_resolve_client_ip` before `AuthService.change_password` |
| `docs/08-security/security-overview.md` | rate-limit row updated; remove the stale legacy upload process row |
| `docs/08-security/error-format.md` (if it lists field constraints) | the 422 field shape |
| `docs/01-auth/auth-api.md` | request contract note for the bound |

**Implementation sequence.**

1. [D1] Add the validator: encode `current_password` as UTF-8 and reject when the
   byte length exceeds 72. Do not truncate, normalize, strip, or re-encode valid
   input. The value passed to `verify_password` must be byte-identical to the
   received value for valid input. Reuse the existing RFC 9457 422 shape.
2. Record in the model comment and the security overview that this inner bound is
   intentionally stricter than plan 07's auth-envelope input bound, which stays
   the outer limit for login and form verification. Plan 07's "match that bound in
   the change-password DTO" is superseded here, deliberately; the outer envelope
   is unchanged.
3. Enrol the route in `_enforce_dual_rate_limit`: site key for change-password,
   peer from `_resolve_client_ip(request)`, identifier from the authenticated user
   id. Use the plan's starting limits (5 per authenticated user, 50 per peer, 300
   seconds) unless the existing limiter constants already express them; reuse the
   constants rather than duplicating literals.
4. Keep the existing successful-change revocation behaviour unchanged.
5. Update the docs rows; do not touch limiter internals (plan 07).

**Architectural constraints.**

- The byte check runs before any hash/verify work.
- 429 carries `Retry-After`; 422 stays the validation shape.
- No new limiter abstraction; the shared helper signature is stable.

**Required behavior tests.**

- A stubbed verifier demonstrates independent per-user and per-peer budgets;
  exhausting one does not consume the other.
- 429 with `Retry-After` when either bound is exceeded.
- Multibyte fixtures: 72 bytes accepted (including valid surrounding whitespace
  preserved byte-for-byte), 73 rejected before the verifier is called.
- A successful change within budget still revokes sessions as before.

**Negative / error-path tests.**

- Wrong current password inside budget returns the existing failure code, not 429.
- Over-long input returns 422 and the verifier stub records zero calls.
- A multi-byte character straddling the boundary is handled by byte length, not
  character count (test with a 3-byte codepoint).

**Evidence commands.**

```
pwsh -NoProfile -File .\Makefile.ps1 test-select tests/test_auth_api.py tests/test_auth.py tests/test_pydantic_models.py -q
pwsh -NoProfile -File .\Makefile.ps1 lint
pwsh -NoProfile -File .\Makefile.ps1 typecheck
```

**Risk.** **M** — an over-strict or lossy bound locks users out of their own
password change; a misplaced check leaves the pre-hash work unbounded.

**Acceptance criteria.** Source-plan criterion 3 holds.

**Commit.** `fix(auth): bound change-password verification and input bytes`

**Out of scope.** Shared limiter internals and the ASGI body ceiling (plan 07);
trusted-peer chain policy (plan 10 OPS-020).

---

### B17 · 15.5 — Frontend token-storage development opt-in

**Objective.** Put reads, writes, stale-entry cleanup **and** storage listeners
under one explicit Vite development opt-in that defaults off, so a production
build cannot persist an access token even if the flag is supplied.

**Source step.** [S] plan 15 step 5; acceptance criterion 4.
**Evidence.** [B] `USE_MEMORY_STORAGE = import.meta.env.PROD` and
`useDevelopmentStorage = !USE_MEMORY_STORAGE && isBrowser` gate
writes/reads/listeners; `subscribeToken` attaches the cross-tab listener on the
same premise; no `VITE_*` opt-in exists; 22 Vitest cases assert the current
premise. Caveats [D7], [F10].

**Files / semantic units.**

| Unit | Change |
| --- | --- |
| `frontend/src/shared/auth/tokenStore.ts` | one development-storage flag; gate `getCurrentToken`, `storeToken`, `clearTokenStorage` and the `subscribeToken` listener; clear a stale legacy entry on init |
| `frontend/src/shared/config/env.ts` (or a small accessor in `tokenStore.ts`) | typed read of the flag following the existing `VITE_API_URL` accessor pattern; no new `.d.ts` |
| `frontend/src/shared/auth/__tests__/tokenStore.test.ts` | rewrite the premise cases |
| `docs/07-frontend/frontend-security.md` | exact flag, default and reload behaviour |
| `frontend/.env.example` | **new**: exactly `VITE_API_URL` and `VITE_DEV_SESSION_TOKEN_STORAGE`, both documented, no secrets. Confirm `frontend/.gitignore` does not exclude `.env.example` (add a negation only if it does) [Q3] |

**Implementation sequence.**

1. Define the flag: `VITE_DEV_SESSION_TOKEN_STORAGE` is enabled only when it reads
   exactly `'true'` **and** the build is not a production build
   (`!import.meta.env.PROD`). The production conjunction is what makes
   "production build cannot persist even with the flag" true; keep it explicit.
2. Gate all four behaviours on the same predicate: read, write, cleanup, and the
   cross-tab listener registration in `subscribeToken`. [D7]
3. On initialization with the flag off and storage available, remove a stale
   development storage entry without restoring it into memory.
4. Keep the existing memory fallback when storage access throws.
5. Rewrite the 22 premise cases: flag absent, flag `'false'`, flag `'true'` in a
   development build, production build with the flag supplied, listener not
   attached when disabled, stale-entry cleanup, storage-denial fallback.
6. Leave `sessionStorage.test.ts` alone: it asserts namespaced layout/filter
   clearing, not token persistence. If it truly depends on the token premise,
   raise it to the Tech Lead rather than editing it speculatively.
7. Document reload behaviour: with the flag off, a reload loses the in-memory
   token and relies on the silent refresh path.

**Architectural constraints.**

- The production build is a hard negative: the flag must be compiled such that it
  cannot enable persistence.
- One predicate, four call sites; no duplicated `import.meta.env` reads.
- No change to the axios refresh behaviour or the logout path.

**Required behavior tests.**

- Production build (or simulated `PROD`) cannot persist even when the flag is
  supplied.
- Development with the flag absent: token lives in memory; reload without a valid
  refresh cookie leaves the user signed out.
- Development with the flag enabled: token persists and is restored.
- Storage denial falls back to memory.
- A stale development entry is removed on init when the flag is off.

**Negative / error-path tests.**

- A flag value other than `'true'` (`'1'`, `'TRUE'`, `'yes'`) does not enable
  persistence.
- Removing the token also clears the storage entry when persistence is enabled.

**Evidence commands.**

```
npm --prefix frontend run test -- --coverage.enabled=false src/shared/auth/__tests__/tokenStore.test.ts
pwsh -NoProfile -File .\Makefile.ps1 fe-lint
npm --prefix frontend run build
npm --prefix frontend run check
```

**Risk.** **L** — contained to one module and its tests. The behavioural risk is a
developer reload that unexpectedly signs out; that is the intended default.

**Acceptance criteria.** Source-plan criterion 4 holds for the storage half; the
identity-loader half remains plan 13's.

**Commit.** `feat(frontend): make development token persistence an explicit opt-in`

**Out of scope.** The identity loader and client retry behaviour (plan 13 FE-006);
session storage namespacing.

---

### B18 · 03.4 — Reconciler lease renewal, ownership and stop-dispatch

**Objective.** Keep one renewal job per running reconciler, check ownership before
each legacy operation and each bounded managed candidate, stop dispatching on
known loss, and join renewal on shutdown — with an injected clock and no
dependency on the blocking filesystem sweep.

**Source step.** [S] plan 03 step 4; acceptance criterion 5 (without the long-tick
sweep scenario, [D9]).
**Evidence.** [B] renewal happens only at loop top and during sleep; the tick
operations run unrenewed; TTL is `min(90, interval//3)`; release is owner-checked;
shutdown cancels, awaits and releases. Caveats [D9], [F12]; plan 01 rewrites the
same loop body.

**Files / semantic units.**

| Unit | Change |
| --- | --- |
| `src/mkobi/workers/data_worker.py` | renewal job lifetime bound to the loop and shutdown; ownership check before each operation; stop dispatch on known loss |
| `src/mkobi/core/reconciler_lease.py` | expose the ownership/position check the tick needs; keep token-checked release |
| `src/mkobi/services/ingestion_batch_reconciliation.py` | a bounded candidate loop that consults the position callback before each unit |
| `tests/test_data_worker.py` (and the lease tests) | injected clock; no real sleep |

**Implementation sequence.**

1. Keep exactly one renewal job per running reconciler; create it where the loop
   starts and cancel/await it on shutdown **before** release, preserving the
   existing cancel-then-release order.
2. Before each of the three legacy operations and before each bounded managed
   candidate, consult the current ownership position. On known loss, let a
   started bounded unit settle or roll back, then stop before the next one.
3. Preserve the documented fail-open behaviour when Redis is unreachable, and
   keep publishing `lease_state` from the renewal outcome.
4. Make the loop's time source injectable for tests (a clock/sleep seam), so a
   test can advance time without real waits.
5. Do not modify the synchronous filesystem sweep. [D9] The acceptance scenario
   "tick longer than TTL including the legacy filesystem sweep" is a post-plan-11
   test; record it in [§4.21](#421-deferred-and-blocked-items).
6. Plan 01 owns the loop split; if it lands first, place renewal inside the split
   rather than re-splitting here.

**Architectural constraints.**

- The lease is load control; per-item state predicates and idempotent cleanup
  remain the correctness controls. Do not turn the lease into a correctness gate.
- Shutdown must not affect the shared Redis client.
- No `asyncio.sleep` of real duration in tests.

**Required behavior tests.**

- Injected clock: a tick longer than the TTL with renewal running keeps ownership
  (without the filesystem sweep).
- Ownership loss: status updates to the documented state and no further candidate
  dispatch occurs.
- Redis unavailability: the sweep proceeds unprotected and reports it; recovery
  re-elects.
- Shutdown cancels and joins renewal, then releases, without touching the shared
  client.

**Negative / error-path tests.**

- A renewal failure does not raise into a dead task and does not turn into a
  zero-delay spin.
- An exception inside one bounded unit does not stop the loop or leak the lease.

**Evidence commands.**

```
pwsh -NoProfile -File .\Makefile.ps1 test-select tests/test_data_worker.py tests/test_advisory_lock.py -q
pwsh -NoProfile -File .\Makefile.ps1 lint
pwsh -NoProfile -File .\Makefile.ps1 typecheck
```

**Risk.** **M** — a renewal/job-lifetime bug can double-sweep or strand a row.
The loop is also plan 01's file; merge-conflict risk is real.

**Acceptance criteria.** The renewal/ownership/stop-dispatch half of plan 03
criterion 5 holds. No test depends on the blocking sweep.

**Commit.** `fix(worker): renew the reconciler lease throughout the tick and stop on loss`

**Out of scope.** Plan 01's loop split; plan 11's sweep offload; plan 10's shared
health aggregate.

---

### B19 · Documentation specialist pass

**Objective.** One documentation-only commit that reconciles everything the
blocks touched: cross-links, terminology, the permission/refusal tables, auth
timing, migration notes and the release-note items.

**Scope.** Append-only where a block already added text; corrections of wording
and links only. No behaviour change, no code file, no test file.

**Checklist.**

- `docs/08-security/error-format.md`, `docs/08-security/access-control.md`,
  `docs/08-security/security-overview.md`: one vocabulary for
  `INSUFFICIENT_PERMISSIONS` vs `PERMISSION_DENIED`; the upsert/temporary-credential
  model; the change-password bound and rate limits.
- `docs/01-auth/auth-api.md`: origin claim, absolute lifetime, transition
  timeline, AUTH-012 recovery, logout 503 contract, request bound.
- `docs/04-admin/admin-api.md`: refusal codes, reset operation, reactivation
  requires fresh login.
- `docs/02-dashboards/dashboard-configuration-api.md`: effective permission,
  layout read/bind policy, reference 404s.
- `docs/07-frontend/frontend-security.md`: token-storage flag and default.
- `docs/SPEC.md` and `docs/90-adr/adr-005-session-lifetime-and-withdrawal.md`:
  timing/withdrawal rules. If another branch also claimed `adr-005`, rename this
  file and its cross-links here [Q2].
- Run guide / worktree docs: `admin@example.com` development default.
- Release notes: 403 code changes, effective-permission reporting, interface
  removal (`get_dashboard_by_name`), credential TTL and handle-loss recovery,
  Redis authentication, and the session lifetime deadline. See [§7](#7-rollout-and-compatibility-notes).

**Acceptance.** Every doc claim matches the shipped behaviour; no link is broken;
no code, test, plan or audit file changed.

**Risk.** **L** — documentation only. The hazard is drift: a block's docs text
left describing an earlier decision. B19 is the single reconciliation point.

**Out of scope.** Rewriting shipped behaviour, editing code or tests, and any
plan or audit file.

**Commit.** `docs(identity): reconcile authentication, authorization and delivery documentation`

---

### B20 · Independent validation and scoped fix cycle

**Objective.** Prove plan completeness, cross-block integration and quality gates,
then fix only what the validator finds.

**Procedure.**

1. Launch a validator with this plan, the four source plans, and the full diff.
   It must check: source-step coverage, block boundaries, the "no production
   distortion for tests" rule, cross-block integration in `admin.py` / `deps.py` /
   `auth.py` / `security.py` / `user_service.py`, the Alembic chain, the OpenAPI
   and TypeScript contract, and unrelated changes.
2. Run the full quality gate (§5.4).
3. One implementor applies scoped fixes; revalidate until passed or blocked.
4. Close the ledger, record deferred items, and report.

**Rejection criteria.** Any unaccounted source step; a weakened test; a second
Alembic head; a plaintext credential reachable from Redis; a lock path without a
bound; an OpenAPI/TypeScript drift; a block that touched a file outside its
declared units without the Tech Lead's note.

**Evidence.** The validator report under `.ai/tmp`, plus §5.4 command output.

**Risk.** **M** — the gate is only as good as the diff it sees. A validator that
reads only the block summaries cannot catch a cross-block interaction; it must be
given the diff and the full quality gate.

**Out of scope.** New features, refactors beyond the findings, and any change to
the four source plans.

**Commit.** Fix commits are conventional and scoped; the validation report lives
in `.ai/tmp`.

---

### 4.21 Deferred and blocked items

Every deferred item names its owner and the reason. None may be silently closed.

| # | Item | Owner | Reason | What this plan does instead |
| --- | --- | --- | --- | --- |
| DF1 | **15.3 Redis credential cutover** — retire the legacy plaintext namespace, coordinate the no-drain window, announce the 86 400 s TTL, validate retention of legacy snapshots/backups | Plan 15 owner + release engineering (plans 01, 02, 04-edge/10) | Every prerequisite is external: single issuer (plan 01), secret provisioning schema (plan 02), edge redaction (plan 10), settled approval transaction (03.2). `[D13]` | B14/B15 build and test the components; the cutover is a separate release event |
| DF2 | **Issuer locality in deployment** — enable the holder with a single API process | Plan 01 §1 | Production runs four Uvicorn workers; a handle minted by one worker is unreadable by another. `[D13]`, `[F2]` | B14 implements the holder with an injectable seam; the release gate is recorded in §7 |
| DF3 | **Legacy GET retrieval retirement** — remove the route, its OpenAPI entry and its compatibility test | Plan 15 cutover + client migration (plans 01, 10, 15.3) | Clients have not moved and the cutover is blocked. `[D12]` | B13 keeps redaction on the live route and its 404, and documents both delivery paths |
| DF4 | **Live-Redis acceptance evidence** — deactivation/reactivation, revocation, one-winner claim, readiness | Plan 09 fixtures / plan 10 operations integration | The suite mocks Redis by autouse fixture; there is no real-Redis fixture in this tree. `[D11]` | Every Redis-dependent criterion is proven with stateful doubles plus targeted fault injection and labelled as such |
| DF5 | **Long-tick lease test including the filesystem sweep** | Plan 11 PERF-205 | The sweep is synchronous on the event loop, so no renewal task can run during it; the test would be vacuous or flaky. `[D9]`, `[F12]` | B18 tests renewal/ownership with an injected clock and no sweep |
| DF6 | **Plan 14 linearization** — plan 14's ingestion paging index owns `000000000007`; the identity revision is `000000000008` with `down_revision = "000000000007"`, and the merged chain `006 → 007 (paging index) → 008 (identity)` must be rehearsed | Plan 14 owner (index); identity tree (renumber + rehearsal) | The identity tree cannot author plan 14's revision, so it lands after it. `[D10]`, `[F3]` | **Applied during integration:** B12's revision was renumbered `000000000007` → `000000000008` after the plan-14 paging index merged; the merged-chain rehearsal re-ran the collision/preflight and downgrade rehearsals |
| DF7 | **Edge access-log redaction and referrer removal** | Plan 10 OPS-023 | Edge log format is plan 10's. | B13 covers the application half only |
| DF8 | **Pool sizing and the measured checkout budget** | Plan 10 PERF-206 | Sizing depends on production measurements. | B03 supplies the checkout/check-in shape and the test |
| DF9 | **Shared limiter internals and body admission; trusted peer chain** | Plan 07 (limiter), plan 10 OPS-020 (peer chain) | Different branches. | B16 uses the stable helper signature and `_resolve_client_ip` as-is |
| DF10 | **Client 503 / token-storage sign-off and identity loader** | Plan 13 FE-006 | Client-side ownership. | B05 lands the server contract; B17 lands the storage default |
| DF11 | **Reconciler per-operation isolation in the loop body** | Plan 01 §2 | Plan 01 rewrites the same loop. | B18 places renewal and ownership checks without re-splitting the loop |
| DF12 | **Shared health/lease-state aggregate** | Plan 10 TOPO-205 | Shared reporting contract. | B18 publishes `lease_state`; the aggregate stays plan 10's |
| DF13 | **Reconciler index shape** | Plan 14 | Schema lane. | Nothing here; do not drop `idx_dashboards_created_by` |
| DF14 | **Backup/restore CLI authentication ownership** | Plan 10 | Operations ownership. | B15 consumes the setting and leaves the CLI's operational contract to plan 10 |

---

## 5. Test and verification strategy

### 5.1 Lanes and what each can prove

| Lane | Command | Proves | Limits |
| --- | --- | --- | --- |
| Docker test tier (real PostgreSQL + real Redis container) | `pwsh -NoProfile -File .\Makefile.ps1 test-up`, then `test`, `test-all`, `test-select <paths>` | everything DB-backed, Alembic, OpenAPI export, app import graph | Redis is still mocked by the autouse fixture; no real-Redis behaviour |
| Host pytest, DB-free | `.\.venv\Scripts\python.exe -m pytest <paths> --no-cov -q` | pure logic, filters, validators | cannot import modules that need libmagic or a DB |
| Frontend Vitest | `npm --prefix frontend run test -- --coverage.enabled=false <paths>` or `pwsh -File .\Makefile.ps1 fe-test` | token store, contracts | no browser; reload behaviour is simulated |
| Configuration and contract drift | `pwsh -File .\Makefile.ps1 config-check --offline` (host, no Docker) and `--contracts` (needs the pinned test image) | OpenAPI artifact canonicality, OpenAPI↔TypeScript projection, ENV catalogue, policy guards, live-app OpenAPI equality | `--contracts` needs the test stack and Docker engine |
| Migration drift | `pwsh -File .\Makefile.ps1 migration-check` | no autogenerate drift against the migrated test DB | requires the test stack |
| CI | `.github/workflows/ci.yml` jobs `ci-static-and-frontend`, `ci-backend-tests`, `ci-config` | the same gates on a clean runner | hosted-only; not this session |

**Two facts that constrain every block.**

1. There is **no** `postgres`, `db`, `redis` or `integration` pytest marker, and
   `addopts` uses `--strict-markers`. Do not add one: "two-connection PostgreSQL"
   simply means a test that depends on the session-scoped database fixtures and
   opens its own sessions through the session maker.
2. A test that commits through its own sessions must clean up its rows; the
   per-test session fixture is a SAVEPOINT and does not undo committed work.

### 5.2 Command catalogue

```
# stack identity and isolation (first command in every block)
pwsh -NoProfile -File .\Makefile.ps1 stack-info

# backend, scoped (runs inside the test-app container; starts test-db/test-redis)
pwsh -NoProfile -File .\Makefile.ps1 test-select <paths> -q

# backend, full suite (required before B20 closes)
pwsh -NoProfile -File .\Makefile.ps1 test-all

# migration drift (B12, and B20)
pwsh -NoProfile -File .\Makefile.ps1 migration-check

# static gates
pwsh -NoProfile -File .\Makefile.ps1 lint
pwsh -NoProfile -File .\Makefile.ps1 typecheck
pwsh -NoProfile -File .\Makefile.ps1 fe-lint

# frontend
pwsh -NoProfile -File .\Makefile.ps1 fe-test
npm --prefix frontend run test -- --coverage.enabled=false src/shared/auth/__tests__/tokenStore.test.ts
npm --prefix frontend run build

# OpenAPI / TypeScript contract (offline: host; contracts: pinned test image)
pwsh -NoProfile -File .\Makefile.ps1 config-check --offline
pwsh -NoProfile -File .\Makefile.ps1 config-check --contracts
npm --prefix frontend run check
pwsh -NoProfile -File .\Makefile.ps1 api-inventory -Check

# compose model
docker compose -f docker/docker-compose.test.yml config --quiet
docker compose -f docker/docker-compose.yml -f docker/docker-compose.override.yml --env-file .env config --quiet
```

**Ledger discipline.** The evidence cell for a block quotes the exact commands
run plus the pass/fail counts. "Local", "container" and "hosted" are always
labelled. No block is accepted on a claim without a command.

### 5.3 Evidence required per block

| Block | Behavioural evidence | Static evidence |
| --- | --- | --- |
| B01 | two-connection lock refusal + FK delete matrix + SQL capture | lint, typecheck |
| B02 | approve/approve, approve/reject, reject/approve; conflict 409; retry-after-failure | lint, typecheck |
| B03 | checkout/checkin around the package endpoint; gate outcome matrix | lint, typecheck |
| B04 | two-connection pair matrix in both serial orders | lint, typecheck |
| V1 | read-only: five-line checklist verdict per B01–B04, plus "no importer of `get_admins_for_update` remains" | report only; no code change |
| B05 | injected availability vs statement errors | lint, typecheck |
| B06 | grant matrix on list/detail/update | lint, typecheck |
| B07 | two-dashboard referencing-set, order independence, FK race | lint, typecheck |
| B08 | refusal codes on both route families | `config-check --offline`, lint |
| B09 | cutoff preservation, reactivation, logout fault matrix | lint, typecheck |
| B10 | injected-clock rotation, deadline, legacy transition | lint, typecheck |
| B11 | case-varied login/registration/throttle, bootstrap identity | `config-check --offline`, lint, typecheck |
| B12 | upgrade/downgrade + preflight refusal on real PostgreSQL | `migration-check` |
| B13 | redaction unit + request marker | lint, typecheck |
| B14 | locator-only Redis content, one winner, 404/503, restart | lint, typecheck |
| B15 | authenticated readiness/queue/backup smoke; rendered-config grep | `config-check --contracts`, compose config |
| B16 | boundary accept/reject, dual budgets, 429 | lint, typecheck |
| B17 | four flag states + production negative + stale cleanup | `fe-lint`, `fe-test`, `fe build`, `npm run check` |
| B18 | injected-clock renewal, loss, fail-open, shutdown | lint, typecheck |
| B19 | docs only | link check by inspection; no code gate |
| B20 | full quality gate below | all |

### 5.4 Final quality gate (B20)

0. **V1 passed** — the independent B01–B04 report has a `pass` verdict per
   checklist line, and no findings remain open from it.
1. `pwsh -NoProfile -File .\Makefile.ps1 test-all` — full backend suite green,
   coverage gate (`--cov-fail-under=65`) satisfied.
2. `pwsh -NoProfile -File .\Makefile.ps1 migration-check` — no drift; one head.
3. `pwsh -NoProfile -File .\Makefile.ps1 fe-test` — full frontend suite green.
4. `pwsh -NoProfile -File .\Makefile.ps1 lint`, `typecheck`, `fe-lint` — clean.
5. `pwsh -NoProfile -File .\Makefile.ps1 config-check --offline` and
   `--contracts` — no OpenAPI, TypeScript or configuration drift.
6. `npm --prefix frontend run check` and `pwsh -NoProfile -File .\Makefile.ps1 api-inventory -Check` — committed artifacts match the live app.
7. Documentation links resolve; every deferred item in
   [§4.21](#421-deferred-and-blocked-items) still has an owner.
8. `git log --oneline` shows one conventional commit per block and no unrelated
   file in any block commit.

---

## 6. Risk register

| # | Risk | Trigger / evidence | Mitigation | Owner |
| --- | --- | --- | --- | --- |
| R1 | **Lock ordering inversion** between deletion and role/active transitions | B01 lands the lock on delete only; a role change holds the target row and waits for the advisory lock while a deleter holds the lock and waits for that row | Land B04's reuse in the same release; the lock is always acquired before any target write lock; the B04 two-connection pair matrix proves both serial orders | B04 implementor |
| R2 | **Unbounded or leaked `lock_timeout`** | `0` configured; a bare `SET` instead of transaction-scoped `set_config` | [D8] always a positive bound (`configured > 0` else 180 000 ms); `set_config(..., true)` only; a test asserts the session default is restored after commit | B01 implementor |
| R3 | **Silent lock loss in tests** | Removing the `FOR UPDATE` while leaving a helper that compiles but takes no lock | [D2] the helper and the blocker test assert the advisory lock is held (via `pg_locks` or the 55P03 path) | B01 implementor |
| R4 | **Session-lifetime regression** (absolute cap) | A wrong origin on refreshed tokens makes a refresh after a password change look older than the marker | Origin is a separate claim; `iat` stays the issuance time; rotation tests with an injected clock; legacy `iat` fallback for one release | B10 implementor |
| R5 | **JWT backward compatibility** | Hand-built tokens in 117 test call sites lack the claim | Claim minted inside both factories with an issuance default [D5]; one shared test helper; legacy comparison path retained | B10 implementor |
| R6 | **Canonical-email rollout** | Writer and lookup disagree; migration merges or refuses accounts | One normalization function, exact comparisons over canonical values, preflight refuses before any `UPDATE`, coordinated writer window, backup preserves original case | B11 + B12 |
| R7 | **Credential holder across workers** | Four Uvicorn workers in production; a handle minted by one is unreadable by another | [D13] components land locally; the release gate is plan 01's single issuer; DF1/DF2; the release note states the constraint | Tech Lead + release engineering |
| R8 | **Redis auth rollout outage** | One consumer left unauthenticated (health, backup, worker, readiness) | Consumer inventory in B15; authenticated smoke for each; mismatch fails readiness loudly; production cutover is DF1 | B15 implementor |
| R9 | **Frontend storage default-off surprises developers** | A reload loses the token and signs out unless the refresh cookie is valid | Documented flag and reload behaviour; the silent refresh path is unchanged; explicit tests for both flag states | B17 implementor |
| R10 | **Approval double-provision** | A zero-row transition misread; or the claim is not the decision point | Typed transition claims first; one commit; injected-failure retry test; eight mock stubs updated [D3] | B02 implementor |
| R11 | **Two Alembic heads** | Plan 14 and this tree both author from `006` | Plan 14 owns `000000000007` (paging index); the identity revision is `000000000008` with `down_revision = "000000000007"`; `migration-check` and `alembic heads` in the gate | B12 + plan 14 owner |
| R12 | **Half redaction** | Only one of the two access-log formats filtered | Filter installed on both handler sets; JSON and standard asserted; the 404 path covered | B13 implementor |
| R13 | **Layout read expansion leaks a draft** | A referencing-set query misses the only readable association | Order-independent two-dashboard test; batch intersection; unbound → 404 | B07 implementor |
| R14 | **Merge conflict in `api/deps.py` / `admin.py` / `data_worker.py`** | Five blocks write `admin.py`; three write `deps.py`; plan 01 writes the worker loop | [D14] serialized merge order; never two implementors; sync before starting a dependent block | Tech Lead |
| R15 | **Cannot verify here: real Redis** | Autouse mock; no real-Redis fixture | Stateful doubles + fault injection; DF4 records the owner and the limitation | Tech Lead / plan 09 |
| R16 | **Cannot verify here: multi-replica reconciler** | One process in the suite | Injected clock and simulated loss; DF5/DF11 record the owners | Tech Lead / plan 01, plan 11 |
| R17 | **Cannot verify here: production build topology** | Four workers; no single-issuer deployment on this branch | The holder's release gate; DF2 | Tech Lead / plan 01 |
| R18 | **Cannot verify here: edge logs** | nginx is plan 10's | Application half only; DF7 | plan 10 |
| R19 | **Cannot verify here: hosted CI** | No runner in this session | Local gates + the existing workflow definitions | Tech Lead |
| R20 | **Test-tier interpreter drift** | Container runs Python 3.12; host venv is 3.13 | All DB and app-importing tests run in the container lane; no interpreter-sensitive assertion on the host | all implementors |

---

## 7. Rollout and compatibility notes

### 7.1 Merge order as a release concern

The blocks are merged in the order in [§2](#22-enforced-serialization-hard). Two
shared files (`api/routes/admin.py`, `api/deps.py`) are the only forced
serializations; everything else is dependency-driven. When a dependent plan
lands first in another worktree (plans 01, 07, 09, 10, 11, 14), sync and re-run
the affected block's scoped evidence before merging.

### 7.2 Migration coordination (B12)

- The revision must be deployed in a **coordinated window that excludes old
  writers**: the canonicalizing writers (B11) ship with or before the revision.
- Run the read-only preflight against the target environment and resolve every
  collision with the account owner before the window. Operators rename a legacy
  bootstrap account explicitly by id, preserving hash, role and grants.
- Take a backup that preserves original case; the downgrade path refuses and
  points at that backup rather than reconstructing case.
- The merged chain is `000000000006 → 000000000007 (plan 14 paging index) →
  000000000008 (identity)`. Rehearse the combined chain during integration; the
  identity revision's `down_revision` is `000000000007`.

### 7.3 Writer ordering (canonical identity)

1. Deploy canonicalizing writers (B11).
2. Run preflight, resolve collisions.
3. Migrate (B12).
4. Verify login from JSON, form and SPA on a fresh stack before opening to users.

### 7.4 Release-note items

| Item | Note |
| --- | --- |
| 403 codes | Layout role denials now `INSUFFICIENT_PERMISSIONS`; last-admin denials now `PERMISSION_DENIED`. Clients keyed on the old codes must update. |
| Effective permission | List, detail and update report the same effective grant; an administrator without a stored grant no longer sees a substituted `VIEW`. |
| Interface removal | `get_dashboard_by_name` is removed from the dashboard service and its interface; repository name lookup remains internal. |
| Layout read policy | Non-administrator callers can read a layout when a referencing dashboard grants view; unbound layouts are 404. |
| Session lifetime | Sessions have an absolute lifetime equal to the configured refresh lifetime; cookies and refresh expiry shrink with the remaining time. Legacy tokens migrate over one refresh lifetime. |
| Reactivation | A reactivated account must sign in again; the withdrawal cutoff is preserved. |
| Credential TTL and recovery | Temporary credentials expire after the configured TTL (86 400 s with the shipped value). A committed approval whose credential could not be stored is recovered by an admin reset for the returned user id. |
| Credential locality (when released) | Plaintext credentials live only in the issuing process; a process restart invalidates outstanding handles. Issuance and retrieval must reach the same process. **The API must not be released with the new credential holder while any deployment runs more than one issuer process**; readiness and rollout checks must verify issuer locality (single process per deployment, and no routing that splits issuance from retrieval) before the holder is enabled. |
| Redis authentication (when released) | Every Redis consumer must share one provisioned secret; a partial rollout is an outage. |
| Change-password | 5 attempts per user / 50 per peer per 300 s; submitted `current_password` is limited to 72 UTF-8 bytes. |

### 7.5 Rollback expectations

| Change | Rollback |
| --- | --- |
| B01/B04 locking | revert the commits; no schema change |
| B02 transition | revert; the conditional update is additive to the repository contract |
| B03 session scope | revert; the gate returns to the route session |
| B09 withdrawal | revert restores the reactivation marker delete — a compatibility hazard; prefer forward-fix |
| B10 lifetime | revert stops minting the claim; already-issued tokens keep working because the reader tolerates absence |
| B11 writers | revert restores exact matching; rows already canonical still match themselves |
| B12 migration | **no Python downgrade for case**; restore from the case-preserving backup |
| B13 redaction | revert restores the previous logging behaviour |
| B14/B15 | revert restores the Redis-stored credential and unauthenticated Redis; do not roll back Redis authentication without reverting every consumer |
| B16 bound | revert restores the unbounded DTO; the route stays rate-limited |
| B17 storage | revert restores the previous development persistence |

---

## 8. Block ledger

**The Tech Lead updates this table after each block** with the commit, evidence
path and gate verdict; milestone state lives in `.ai/roadmap.yaml`, not here. A
block is complete only when its gate column reads `accepted`.

| Block | Plan step | Owner | Commit | Evidence | Gate |
| --- | --- | --- | --- | --- | --- |
| B01 | 03.1 | implementor | `9ce6ae6` | `test-select tests/test_user_service.py tests/test_advisory_lock.py tests/test_admin_user_management.py tests/test_users_api.py` 62 passed; lint + typecheck clean | accepted with obligation O1 |
| B02 | 03.2 | implementor | `dc4be48` + `9bed0e5` | 145 passed; lint + typecheck clean; AST scan shows no contract-type import from the concrete repository | accepted |
| B03 | 03.3 | implementor | `d5f5bb1` | `test-select tests/test_deps.py tests/dashboard_packages/test_dashboard_query_api.py tests/test_auth_api.py` 82 passed; real-pool checkout/checkin ordering proven; lint + typecheck clean | accepted |
| B04 | 12.1 | implementor | `722e369` | 82 passed; V1 re-verified after `9eabae9` (170 passed), lint + typecheck clean | accepted |
| V1 | B01-B04 review | validator (read-only) | - (no commit) | `.ai/tmp/v1-foundation-validation.md`; findings closed by `9eabae9` (170 passed) | pass after fixes |
| B05 | 12.4 | implementor | `54867b7` | `test-select tests/test_deps.py tests/test_security_headers_500.py tests/test_auth_api.py` 85 passed; lint + typecheck clean | accepted |
| B06 | 12.2 | implementor | `54f832b` | 131 passed; extra 56 regression; lint + typecheck clean; guard re-checks the DB actor | accepted |
| B07 | 12.3 | implementor | `ee02af4` | 149 passed (+83 extra); lifecycle file run separately (pre-existing shared-DB isolation); lint + typecheck clean | accepted; V2 passed with F1–F5 closed by `cdc0480` |
| B08 | 12.5 | implementor | `4217895` + `cdc0480` | 221 passed across the B08/V2 set; lint + typecheck clean; V2 findings F1–F5 closed; inventory current | accepted |
| B09 | 04.1 | implementor | `cf2a920` | 122 passed + 235 regression; lint + typecheck clean; live-Redis evidence deferred (D11) | accepted |
| B10 | 04.2 | implementor | `9d6c38f` + `bb845fc` | 265 + 126 passed; lint + typecheck clean; boundary exclusive; docs + adr-005; one origin per login | accepted |
| B11 | 04.3 | implementor | `141cd5c` | 654 passed + 293 regression / 29 host; lint + typecheck clean; config-check clean | accepted; O13 recorded |
| B12 | 04.4 | implementor | `4bb7854` | 121 + 6 + 106 passed; migration-check exit 0; head 000000000007; lint + typecheck clean | accepted; downgrade no-op approved by D17. Renumbered `000000000007` → `000000000008` (`down_revision = "000000000007"`) when the plan-14 paging index merged; merged-chain rehearsal re-run |
| B13 | 04.5 | implementor | `40be7c8` | 77 + 200 passed; lint + typecheck clean; live handler redaction proven; docs truthful | accepted |
| B14 | 15.1 | implementor | `34c0d83` | 183 + 475 passed; lint + typecheck clean; opaque-only Redis content proven; release gate documented | accepted |
| B15 | 15.2 | implementor | `7bece0e` | 407 + 471 passed; rendered compose has no secret; auth/mismatch/readiness proven; lint + typecheck clean | accepted |
| B16 | 15.4 | implementor | `ec70443` | 140 + 32 passed; lint + typecheck clean; shared credential limits extracted | accepted |
| B17 | 15.5 | implementor | `ba2ff30` | 38/38 focused + 1978/1978 full frontend; production bundle folds predicate to false; fe-lint/build/check clean | accepted |
| B18 | 03.4 | implementor | `00266e6` | 98 passed + 1 documented skip; 66 adjacent; lint + typecheck clean | accepted (partial); DF5 sweep test deferred to plan 11 |
| B19 | docs | docs-specialist | `31b1ec5` | agent-doc check 3 passed; link scan clean; O12–O15 closed | accepted |
| B20 | validation | validator + implementor | `335487b` + `5450d44` + `ac8924d` + `7b29894` | Revalidation `pass`; contracts/inventory/TS clean; delete 403 pinned; O10/O11 closed; migration-check 0; fe-test 1978; full backend suite **4114 passed, 108 skipped, 0 failed** (86.25%) | accepted; gate green |

**Cross-block obligations carried in the ledger.**

| Id | Origin | Obligation and outcome | Owner block |
| --- | --- | --- | --- |
| O1 | B01 review | `admin.py::delete_user_admin_endpoint` catches `Exception` and re-wraps the service `SERVICE_UNAVAILABLE` problem as `INTERNAL_ERROR`. The delete route must re-raise `AppException` before generic handling so the bounded lock refusal reaches the HTTP contract as 503. **Outcome:** closed by B04 (`722e369`). | B04 |
| O2 | B01 review | `delete_user`'s `db.commit()` sits outside the `DBAPIError`/`55P03` mapping. If a deferred lock wait can surface at commit, the retryable problem is lost. V1 must decide whether the commit belongs in the mapped region; do not change it without evidence. **Outcome:** accepted: V1 proved all `users` FKs are non-deferrable, so cascade waits occur inside the mapped `DELETE`; commit-time 55P03 is unreachable. Recorded assumption; no code change. | V1 |
| O3 | B01 review | Every user deletion takes the global population lock, including non-admin deletes. Accepted for correctness; V1 must confirm the added query cost is bounded and that no non-admin path now depends on the lock. **Outcome:** accepted: bounded cost (+2 statements, +2 scalar reads, `idx_users_role`); non-admin self-delete now depends on the bounded, retryable lock, which is required to avoid the promotion race. | V1 |
| O4 | B02 review | True concurrent HTTP races are not provable with the shared-session `async_client` override; the block proves two-session races at the service/endpoint-handler level and route mapping sequentially over HTTP. Accepted as an evidence limitation; V1 must confirm the service-level race genuinely uses two sessions. **Outcome:** accepted: B02 races use two real sessions via `asyncio.gather`; the HTTP pair is sequential and honestly named. | V1 |
| O5 | B02 review | `RegistrationRequestRepository.create` returns a transient ORM instance populated only from `RETURNING` (no server-default `created_at`/`reviewed_at`). V1 must confirm no consumer reads those fields from this return value, or that the risk is documented. **Outcome:** accepted with a docstring warning obligation; no consumer reads the server defaults. | V1 |
| O6 | B02 review | The users-email unique classifier keys on SQLSTATE `23505` plus constraint/index name or statement prefix. It fails safe to 500, never to a false success. V1 must confirm the classifier still matches after B11 changes identity writers and that no other 23505 on `users` is misclassified as a duplicate email. **Outcome:** closed: real-DB 23505 test and aligned doubles landed in `9eabae9`; B11 preserved the statement shape. | V1 → test fix |
| O7 | B04 review | Policy edge: a transition that removes an inactive administrator (or demotes one) while the installation already has zero active administrators is allowed, because it does not *create* the zero-active state. Plan 12's literal wording could be read as refusing it. **Outcome:** closed: invariant wording documented in B08/B19 and the allowed cleanup is pinned by `9eabae9`. | V1 |
| O8 | V1 review | The pair matrix proves both serial orders plus a held-lock contention, but no truly concurrent delete×demote execution; the "no pairing deadlocks" claim is structural. **Outcome:** closed: a truly concurrent delete×demote case landed in `9eabae9` and passes repeatedly. | test fix / B20 |
| O9 | V1 review | Stale administrative documentation still describes the old last-admin rule, `FOR UPDATE` locking and self-delete behaviour (`docs/04-admin/admin-api.md` and route docstrings). **Outcome:** closed by `cdc0480` + B19. | B08 |
| O10 | V1 review | No positive assertion that the delete statement is `DELETE … RETURNING id` in the SQL-capture test. **Outcome:** closed by `5450d448`. | B20 |
| O11 | V1 review | Three legacy tests still tolerate `404 or 500` for unknown targets that now deterministically return 404. **Outcome:** closed by `5450d448`. | B20 |
| O12 | V2 review | `docs/02-dashboards/dashboards-managed-query-api.md` and `docs/08-security/error-handling-guide.md` still present `ACCESS_DENIED` as a live refusal, contradicting `error-format.md` (the code retains the enum for wire compatibility only). **Outcome:** closed by `31b1ec5` (actual file: `docs/99-reference/error-handling-guide.md`). | B19 |
| O13 | B11 review | The read-only case-insensitive fallback in the two user lookups and the registration lookup is a transitional rule for pre-migration mixed-case rows; after the migration is universal it must be removed or explicitly retained with one lookup rule. **Outcome:** documented in `migration-index-policy.md` §10.6 (B19); removal remains a post-rollout action. | B19 documents; removal after rollout |
| O14 | B12 review | `docs/10-deployment/deployment.md` still names `000000000006` as the Alembic head in one bootstrap sentence; the head is now `000000000008` (after the plan-14 `000000000007` paging index). **Outcome:** closed by `31b1ec5`; head literal corrected to `000000000008` during integration. | B19 |
| O15 | B14 review | `docs/SPEC.md` and the registration-approval sequence diagram in `docs/04-admin/admin-api.md` still describe the retired `temp_pwd:{token}` plaintext round-trip. **Outcome:** closed by `31b1ec5`. | B19 |
| O16 | B20 review | `/health` is database-only by the established ops ruling and `/health/detailed` stays 200 with `redis: disconnected`; plan 15's "readiness must fail with a mismatched credential" is therefore satisfied at component level only. Do not change the health contract here. **Outcome:** accepted deviation per D18; test renamed to describe component-level reporting. | 15.3 cutover (blocked) |
| O17 | B20 review | Reactivation reads the current active state before the service takes the advisory lock; two concurrent activations can have the loser write a newer cutoff after the winner commits, logging out a session created in between. Availability-only, fail-closed. **Outcome:** accepted per D19; documented residual risk. | post-integration hardening |
| O18 | B20 review | The transitional case-insensitive identity fallback and the B15 production-secret provisioning are operational follow-ups after rollout. **Outcome:** accepted; documented. | post-rollout operations |
| O19 | B20 revalidation | Dead `LayoutService`/`LayoutRepository.get_dashboard_id_for_layout` remains because `tests/test_layout_service.py` still exercises it; production has no caller. Remove the method and its tests together in a scoped cleanup. **Outcome:** accepted; recorded. | post-integration cleanup |
| O20 | B20 fixes | `users.py` delete handlers have no residual-`ValueError` arm; no current pin requires one, but a future service change raising `ValueError` there would surface as 500. **Outcome:** accepted; recorded. | future hardening |

**Post-integration revision note (applied, not conditional).** Plan 14's
ingestion-batch paging index owns `000000000007` on `feat/react`. The identity
revision lands next: it is `000000000008` with
`down_revision = "000000000007"`. B12's revision was renumbered from
`000000000007` to `000000000008` when the two lanes merged. Any merged-chain
rehearsal must run `006 → 007 (paging index) → 008 (identity)` and re-run the
collision/preflight and downgrade rehearsals. The ledger row for B12 and DF6/R11
record the completed renumber; this is the applied state, not a pending decision.

---

## 9. Traceability

Each source acceptance criterion maps to the blocks and tests that prove it. The
final validator uses this table as its coverage checklist.

**Early gate:** the plan-03 lock/delete criteria, the plan-03 registration-race
criterion and the plan-12 last-active-admin criterion are additionally reviewed by
**V1** between B04 and B05 (read-only, no commit) before later blocks build on
them.

### 9.1 Plan 03

| Criterion (abridged) | Blocks | Tests |
| --- | --- | --- |
| Two-session concurrent admin removals respect the rule; a held lock returns the retryable problem within the bound and leaves rows intact; later transactions do not inherit the bound | B01, B04 | two-connection lock refusal; post-commit `lock_timeout` reset |
| Delete a user with access, created dashboard, reviewed request and attributed batch; access rows disappear, others survive with null references; no relationship loads in guard/list/delete; list projection/sort/paging preserved | B01 | FK delete matrix; statement capture |
| Race approve/approve, approve/reject, reject/approve; exactly one decision, one user for an approval winner, at most one credential write; injected failure retries; conflict 409 leaves pending and writes no credential; duplicate submission leaves one row; unrelated integrity → server error | B02 | typed-transition matrix; injected failure; conflict 409 |
| Pool checkout/check-in around the package endpoint; identity connection returned before the snapshot; snapshot isolation intact; write routes still commit; inactive/revoked/forced-password/exempt cases | B03 | checkout instrumentation; gate outcome matrix |
| Two reconcilers, a tick longer than the TTL **including the legacy sweep**; contender idle; ownership loss stops dispatch; Redis unavailability sweeps unprotected; shutdown joins | B18 (sweep half deferred, DF5) | injected-clock renewal, loss, fail-open, shutdown |

### 9.2 Plan 04

| Criterion (abridged) | Blocks | Tests |
| --- | --- | --- |
| Deactivation/reactivation with real Redis: pre-cutoff credentials refused after reactivation, new login succeeds; cutoff survives a repeated activate; failed withdrawal then failed reactivation leaves inactive; last-admin refusal writes nothing | B09 (real-Redis half DF4) | cutoff preservation; repeated activate; failure pairing |
| Injected-clock login/refresh: one origin through rotation; success before the deadline; expiry and cookie shrink; parallel refresh inside the window; family dies at the deadline; legacy tokens use signed issuance; rotation racing withdrawal cannot mint usable access | B10 | clock-driven rotation matrix |
| Each logout blacklist writer fault individually → RFC 9457 503 with expiry cookie and "revocation could not be confirmed"; success still does both revocations and cookie expiry; documented 503 partial state at deactivation/reset with committed primary writes | B09 | writer-fault matrix; partial-state tests |
| Fresh local stack produces a bootstrap identity usable from JSON, form and SPA; invalid deployed settings fail before provisioning; case-varied login/registration; concurrent case-variant write; throttling normalization; migration fixture with collisions fails before writing; renamed bootstrap account keeps id | B11, B12 | bootstrap matrix; migration rehearsal |
| OpenAPI advertises POST body retrieval only; legacy test replaced by a refusal test and a log assertion with a non-secret marker; approval-store-failure recovery via the returned user id and admin reset | B13, B14 (route retirement deferred, DF3) | redaction marker; credential-not-stored recovery |

### 9.3 Plan 12

| Criterion (abridged) | Blocks | Tests |
| --- | --- | --- |
| Both route families honor the same typed refusal; singleton active admin refused with unchanged DB and revocation state; self-demotion/deactivation allowed with another active admin; another inactive admin insufficient; two-connection pair matrix (delete×demote, delete×deactivate, demote×deactivate) both orders: one removal, one active admin, no deadlock; final-user deletion unchanged | B04 | pair matrix; typed refusal |
| Layout on two dashboards with a caller authorized only on the missed association; order independence; authorized sharing; attach without view refused and destination unchanged; null detach; missing/orphan; global admin; package-owned layout; collection and detail agree | B06, B07 | referencing-set matrix |
| Global admin, dashboard-admin, editor and viewer receive the effective grant on list/detail/update; viewer cannot update; no-grant/unknown unchanged; package and callable paths work without user-supplied labels; repository name lookup persists; unrestricted service read gone | B06 | grant matrix; signature assertion |
| Inject availability failure at session acquisition and at user fetch → 503 without challenge; malformed/revoked/missing/inactive keep 401 and challenge; SPA skips the 401 path on 503; statement-compilation and unrelated errors still 500 | B05 | injected failure matrix |
| Unknown user/layout identifiers → typed 404; forced referential race rolls back at flush and commit; caller without destination authorization gets the ordinary refusal; duplicate/unrelated integrity keep classification | B07 | FK race; refusal ordering |
| Layout role checks and last-admin denials share stable codes within each decision, with matching OpenAPI and docs; dashboard-scoped admins keep documented management operations; global admin bypasses the dashboard grant check | B06, B08 | refusal-code suite; OpenAPI test |

### 9.4 Plan 15

| Criterion (abridged) | Blocks | Tests |
| --- | --- | --- |
| Both issuance paths keep the handle response and commit semantics; only opaque locators in Redis; logs omit passwords and handles; the issuing process serves the claim; two claimants → one 200 and one 404; unauthorized callers refused without consuming; expired/old-process → 404; retrieval fault → 503; publish failure → `credential_stored: false` with recovery | B14 (live-Redis half DF4) | locator-only content; one-winner; fault matrix |
| Production Compose resolves to a single issuer and the ordinary path reaches it without affinity; restart loses a known handle then works; authenticated readiness/queue/revocation/rate-limit/backup smoke; mismatched credential fails readiness; secrets out of config/logs/argv; release checklist covers retained snapshots and the TTL announcement | B15 (cutover DF1, topology DF2) | authenticated smoke; rendered-config grep |
| Change-password contract at UTF-8 boundaries with multibyte fixtures including preserved whitespace; overlong rejected before the verifier; stubbed verifier shows independent per-user and per-peer budgets, 429 with `Retry-After`, successful change with existing revocation | B16 | boundary matrix; dual-budget test |
| A production build cannot persist access tokens even with the flag; development with the flag absent and enabled, including storage-denial fallback, stale-entry removal, reload with and without a valid refresh cookie | B17 | four-state flag matrix |

### 9.5 Acceptance criteria with a deferred half

| Criterion | Implemented here | Deferred | Owner |
| --- | --- | --- | --- |
| 03 AC5 (long tick incl. sweep) | renewal, ownership, stop-dispatch, fail-open, shutdown | sweep-length test | plan 11 PERF-205 (DF5) |
| 04 AC4 (migration fixture) | revision, preflight, rehearsal in an isolated DB | combined chain with plan 14 | plan 14 (DF6) |
| 04 AC5 (POST only) | redaction, AUTH-012, OpenAPI unchanged for POST | route/OpenAPI/test retirement | plans 15.3/01/10 (DF3) |
| 15 AC1 (issuer locality) | holder, locator, atomic claim, 404/503/`credential_stored` | live-Redis and deployed locality | plans 09/10/01 (DF4, DF2) |
| 15 AC2 (authenticated stack) | local authenticated stack, consumer inventory, smoke | production cutover and TTL announcement | 15.3 (DF1) |

---

## 10. Review decisions (Q1–Q8)

All eight questions were answered at the 2026-12-06 Tech Lead review. They are
recorded here as binding answers; each is applied in the blocks named below.

| # | Question | Decision | Applied in |
| --- | --- | --- | --- |
| Q1 | D14's fifth `admin.py` writer | **Confirmed:** the enforced order is B01→B02→B04→B08→**B09**. B13's `admin.py` edit is deferred by D12; B11 writes canonical identity in `users.py`/repositories. D14, §2.2 and the ledger now name B09. | D14, §2.2 |
| Q2 | Which authentication ADR | **Decided:** author `docs/90-adr/adr-005-session-lifetime-and-withdrawal.md`, following adr-004's front matter and format. A competing claim of `adr-005` on another branch is a rename-at-integration task in B19, not a blocker. | B10, B19 |
| Q3 | Frontend environment example | **Decided:** create `frontend/.env.example` containing only `VITE_API_URL` and `VITE_DEV_SESSION_TOKEN_STORAGE`, documented, no secrets. The implementor confirms `frontend/.gitignore` does not exclude `.env.example`. This satisfies plan 15 step 5 and is not workspace clutter. | B17 |
| Q4 | Layout collection read | **Resolved — no permission expansion:** the collection read already filters non-admin callers through `get_accessible_dashboard_ids` (layouts referenced by accessible dashboards; unbound layouts are admin-only). B07 aligns the **detail** path with that same intersection and does not broaden the list; collection/detail agreement is tested for the same principal. | B07 |
| Q5 | Reactivation UI copy | **Decided:** no reactivation UI change. The `UserManagement.tsx` unit and the `fe-lint` evidence are removed from B09; API behaviour, the error message and the docs are the deliverable. No UI copy is invented. | B09 |
| Q6 | Credential-holder release gating | **Decided:** no runtime off-switch. B14/B15 land behind the hard release gate (plan 01 single issuer + 15.3 cutover), and readiness/rollout checks verify issuer locality before the holder is enabled. | B14, B15, §7.4, DF2 |
| Q7 | Redis fault-injection strategy | **Decided:** block-local fault injection. A shared helper is allowed only if three or more blocks need identical setup, and it lives in test support code — never a production abstraction. | B09, B14, B15 |
| Q8 | Configured `0`/negative `lock_timeout_ms` | **Decided:** fall back to the 180 000 ms project default and log exactly one warning at lock acquisition; do not refuse. The warning carries no configured value, key or credential material. | B01 |

**Residual items, none blocking.** The deferred work in
[§4.21](#421-deferred-and-blocked-items) is unchanged and still owned. No question
from the review remains open.

---

## 11. Planner verdict

The four plans are implementable on this branch in eighteen implementation blocks
plus an early validation gate (V1), a documentation pass (B19) and a final
validation cycle (B20), with fourteen deferred items that all have owners. Three
things are decided rather than discovered: the change-password bound is plan 15's
strict 72 bytes with plan 07's envelope retained `[D1]`; the identity migration is
authored here as `000000000008` after plan 14's `000000000007` paging index, with
the merged-chain order documented `[D10]`; and the issuer-local credential work lands as tested components
behind a hard release gate while its cutover stays blocked `[D13]`.

The sequence is forced in only three places: `api/routes/admin.py`
(B01→B02→B04→B08→B09), `api/deps.py` (B03→B05→B10), and the account-identity
chain (B02→B11→B12). Everything else can interleave. The two highest residual
risks are not code risks but release risks: deploying the credential holder to a
multi-worker topology (R7/DF2) and deploying Redis authentication partially
(R8/DF1). Both are gated in [§7](#7-rollout-and-compatibility-notes), and neither
can be closed on this branch.

**Recommendation:** start B01. Stop at V1 after B04 and let the independent
reviewer close the administrative surface before B05. Q1–Q8 are decided (see
[§10](#10-review-decisions-q1q8)); no open question blocks execution.

