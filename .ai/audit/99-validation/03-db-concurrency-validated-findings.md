---
phase: "03"
phase_name: "db-concurrency"
id_prefix: "TXN"
mode: "problems-only"
report_status: "validated"
executor: "validator"
severity_taxonomy: ".kilo/commands/audit/phases/03-audit-db-concurrency.md#severity-taxonomy"
code_ref: "d7ff8516"
---

# Audit Findings — Validation Report

## Summary

All five audited findings were re-derived from the executing paths in this tree and
all five are supported; none was rejected, re-typed, or merged away. One band is
raised: the reconciler-lease finding was filed LOW but the phase rubric's own
MEDIUM clause covers an exclusion that does not cover the work it guards, so it is
re-graded MEDIUM. Three findings carry a recorded correction to a sub-claim: one
remediation target cannot be applied as written (a `raiseload` select on the delete
path collides with the ORM's delete cascade), one supporting sentence about the
pool-budget document overstates what that document says, and one "this is the only
path" characterisation is wider than the tree. Four validation-level defects are
recorded separately: the unusable remediation target, an identifier-provenance note
that cannot be reproduced, a `Checked:` value that understates an observation the
report itself pasted, and a template path in the phase file that does not resolve.

## Scope

**Examined:** audited identifiers `TXN-201`–`TXN-205`; every primary and secondary
anchor and each primary disambiguator; each finding's `Checked:`/`Repro:`/evidence
set; each band against the phase rubric of record; each Fix and `Verify:` target for
executability; the `TXN-` namespace against in-source markers; the report's front
matter and per-finding fields against the shipped template; and the seams to phases
01, 05, 06, 10 and 11.

Paths read on the executing paths: `db/repositories/user_repo.py`,
`db/repositories/registration_request_repo.py`, `db/models/user.py`,
`db/models/dashboard.py`, `db/models/graphs.py`, `db/models/access.py`,
`db/models/registration_request.py`, `db/session.py`, `db/starter.py`,
`services/user_service.py`, `services/auth_service.py`,
`services/dashboard_query_service.py`, `services/ingestion_batch_reconciliation.py`,
`workers/data_worker.py`, `core/reconciler_lease.py`, `api/deps.py`,
`api/routes/admin.py`, `api/routes/auth.py`, `api/routes/users.py`,
`api/routes/dashboard_queries.py`, `config.py`, `app.py`,
`tests/test_user_service.py`, `tests/test_admin_user_management.py`, plus
`docs/04-admin/admin-api.md`, `docs/05-health/health-api.md`,
`docs/06-backend/architecture.md`, `docs/99-reference/agent-verification-playbook.md`,
`docs/SPEC.md`, the phase file, the shared template, and the sibling reports under
`.ai/audit/`.

**Tools:** read-only static reading of the executing paths with `read` and ripgrep
(`grep`), plus a directory read of `.ai/audit/` and of the phase directory. No
command execution was available in this pass: `git`, `docker`, Python and the test
runners could not be invoked, so `code_ref` (`d7ff8516`) is accepted from the
audited report and was **not** independently re-derived, and no audit-time probe
was re-executed.

**Not verified:** the audit-time container probes behind `TXN-201` (14 statements,
`maxrss_delta_kib 359856`), `TXN-202` (emitted unconditional `UPDATE`) and
`TXN-204` (`IntegrityError 23505`) were not re-executed; no service, database or
multi-replica deployment was started. Live concurrent request interleavings, the
package-query double checkout on the wire, production data volume and the Redis
broker path were not observed. No disposition below rests on a runtime observation
this pass did not make; each states the evidence class that carried it.

## Distribution

| Band (as filed) | Audited | Confirmed | Re-graded | Adjusted | Rejected |
|---|---|---|---|---|---|
| CRITICAL | 0 | 0 | 0 | 0 | 0 |
| HIGH | 1 | 1 | 0 | 1 | 0 |
| MEDIUM | 2 | 2 | 0 | 1 | 0 |
| LOW | 2 | 2 | 1 | 1 | 0 |
| **Total** | **5** | **5** | **1** | **3** | **0** |

Bands after adjudication: HIGH 1, MEDIUM 3, LOW 1. `Adjusted` is a subset of
`Confirmed`: the finding, its anchor and its band stand, and one sub-claim or one
remediation target is corrected in place. The one `Re-graded` item keeps its claim
and moves LOW → MEDIUM.

## Findings

| ID | Audited band | Disposition | Band after | Anchor resolved | Re-derived by |
|---|---|---|---|---|---|
| TXN-201 | HIGH | confirmed (fix target corrected) | HIGH | yes | static |
| TXN-202 | MEDIUM | confirmed | MEDIUM | yes | static |
| TXN-203 | MEDIUM | confirmed (doc sub-claim corrected) | MEDIUM | yes | static |
| TXN-204 | LOW | confirmed (scope sub-claim corrected) | LOW | yes | static |
| TXN-205 | LOW | re-graded (claim confirmed) | MEDIUM | yes | static |

### TXN-201 — [HIGH] — CONFIRMED (remediation target corrected)

**Disposition:** confirmed. **Band:** HIGH retained.
**Re-derivation:** the primary anchor `UserRepository.get_admins_for_update`
resolves at its definition; its body is `select(user_model.User).where(role ==
ADMIN).order_by(id).with_for_update()` and the disambiguator `"with_for_update"`
occurs inside it. `get_all`, `delete` and `service.user_service.py::
_check_admin_deletion_allowed` resolve as the secondary anchors state.
`UserService.delete_user` calls the guard for an admin target and then performs the
delete and `db.commit()` on the same session, so the whole guard's reads sit inside
the `FOR UPDATE` transaction. `get_all` and `get_admins_for_update` use a bare
`select(user_model.User)`; `_identity_select()` with `raiseload("*")` is applied
only to `get`, `get_by_email`, `get_by_email_with_hash` and `get_with_hash`. The
eager fan-out is the mapper default, not an opt-in: `User.accesses`, `User.dashboards`,
`User.reviewed_registration_requests`, `Dashboard.accesses/graphs/aggregated_data/
filters/filter_values/processing_logs`, and `Graph.aggregated_data` all declare
`lazy="selectin"`. Two aggregate loads are structurally implied because
`Dashboard.aggregated_data` and `Graph.aggregated_data` both selectin over the same
table by different keys. No wait bound is installed on this path: the application
engine passes only `server_settings.application_name` at connect, and every
transaction-scoped `lock_timeout` in the tree belongs to the advisory-lock,
test-database-lock and ingestion-batch modules, none of which the admin-deletion
request reaches.
**Claim tested on its own terms:** holds. The guard's *decision* is correct; what the
path does is load two whole relationship trees, then hold admin row locks with
PostgreSQL's default `lock_timeout = 0`.
**Asserted cause tested separately:** holds. The `raiseload` discipline exists in the
same repository and was not extended to the three reads the guard and delete path
use; the guard's transaction installs no wait bound.
**Not re-derived:** the exact statement count (14) and `maxrss_delta_kib 359856` are
the audit's own probe output. They were not re-executed. The band does not depend on
them.
**Why this band:** the phase rubric's HIGH clause "store work serialised behind a
single unbounded resource so one blocked operation degrades a whole process" is
satisfied by the unbounded `FOR UPDATE` wait alone. Not CRITICAL: nothing partially
commits and no row is lost. Not MEDIUM: the wait has no bound at all, which the
rubric reserves for the lower band only when the window is bounded.
**Recommendation:** executable for `get_admins_for_update` (its caller consumes only
`len()`) and for `get_all` (`UserRead` is scalar-only: `email`/`role`/`id`/
`is_active`/`created_at`/`updated_at`/`force_password_change` plus a computed
`display_name`). The third named target, `UserRepository.delete`, is **not**
executable as written — see `VAL-001`.
**Verify:** the named new test is appropriate; the shipped
`tests/test_user_service.py::test_concurrent_admin_deletions_leave_one_admin` exists,
forces the lock deterministically, and reads only scalar columns off the guarded
rows, so it is a valid remediation blocker and not an obstacle.

### TXN-202 — [MEDIUM] — CONFIRMED

**Disposition:** confirmed. **Band:** MEDIUM retained.
**Re-derivation:** `RegistrationRequestRepository.update_status` resolves;
`req.status = status` is inside it. The method re-selects the row by primary key,
assigns the new status as an ORM attribute, flushes and refreshes; the emitted
statement therefore carries no status predicate. Both decision sites are reachable
and both read-then-write: `admin.approve_registration_request_admin_endpoint` reads
via `repo.get_by_id`, tests `status != PENDING`, then delegates to
`AuthService.approve_registration_request`, which re-reads the row, tests `PENDING`
again, creates the user with `commit=False`, sets the flag, assigns the status and
commits once. `admin.reject_registration_request_admin_endpoint` reads, tests
`PENDING`, calls `update_status` and commits. Two requests run on two sessions, so
neither guard sees the other's uncommitted write; each write is unconditional, so
whichever transaction commits last determines the row and the audit columns.
**Claim tested on its own terms:** holds. The "pending" predicate is not part of the
write, so the documented 409 for a non-pending request is unreachable in the
interleaving, and the durable audit columns name the last writer.
**Asserted cause tested separately:** holds with one refinement. The cause is
read-then-write over an ORM entity; the repository helper also re-selects by id,
which is what removes the possibility of a conditional write even if a caller passed
the expected state.
**Not re-derived:** the pasted `transition2_succeeded True final rejected` output.
The static path is sufficient: the second `UPDATE` is unconditional and the endpoint
guard is a prior read.
**Why this band:** the rubric's MEDIUM clause "a mutation acting on rows its own
selection predicate excluded" matches exactly. Not HIGH: no privilege is escalated
and the account it can create is one an administrator asked for. Not LOW: the refusal
contract documented at `docs/99-reference/agent-verification-playbook.md` (409
`DUPLICATE_RESOURCE` for a non-pending request) is bypassed, and the audit row can
end `rejected` beside a user the same request created.
**Recommendation:** executable. The target symbol is stable, the conditional
`UPDATE … WHERE id = … AND status = 'pending' RETURNING id` (or `with_for_update()`
on the decision read) removes the gap, and the zero-row path maps to the 409 that
both endpoints already raise for a non-pending request. Ordering: apply together
with `TXN-204`; applying `TXN-202` alone also removes the approval-race 500 subclass,
because a lost `create_user` race currently escapes `approve_registration_request`
as `IntegrityError` and reaches the endpoint's blanket `except Exception`
(`AuthService.create_user` has no conflict classifier).
**Verify:** the named new test is appropriate. No shipped test asserts that a second
transition on a non-pending request is allowed: the `update_status` occurrences in
`tests/test_auth_service.py` are `AsyncMock` attributes, so there is no blocker.

### TXN-203 — [MEDIUM] — CONFIRMED (one supporting sentence corrected)

**Disposition:** confirmed. **Band:** MEDIUM retained.
**Re-derivation:** `DashboardQueryService._run_snapshot` resolves and is the site that
opens the second unit of work (`get_dashboard_query_session(ownership)` unless a test
factory is injected). `package_query_endpoint` declares `current_user: CurrentUser`
and no `db` parameter, so its only session comes from the dependency chain:
`deps.CurrentUser` → `get_current_user_dependency`, whose own signature declares
`db: AsyncSession = Depends(get_db_dependency)` and whose body runs
`auth_service.get_user_by_id(user_id, db)` and ends. `get_db_dependency` yields the
session from `get_session()` and its own docstring states that it "does not commit and
does not roll back". FastAPI keeps a `yield` dependency open until the response is
finished, so the auth session's implicit transaction — begun by the first `SELECT` —
stays open for the whole handler. `get_dashboard_query_service` adds no session of
its own (it takes the guard and a repository), so the request's checkout count is
exactly two, and the second one is the Repeatable Read snapshot. The managed-query
budget (`DATA__MANAGED_QUERY_TIMEOUT_SECONDS`, 30 s default) is the upper bound on
how long the first connection sits idle in transaction.
**Claim tested on its own terms:** holds. One request, two pooled connections, one
idle in transaction for the snapshot's duration, and the auth connection never used
again after the actor UUID is read.
**Asserted cause tested separately:** holds. The snapshot session is deliberate and
correct; the defect is that the transport session that authenticated the request is
left open instead of released after the projection is built.
**Not re-derived:** no HTTP request was issued, so the two checkouts were not observed
in `pg_stat_activity`. The dependency graph and session lifecycle are sufficient for
the claim (`Checked: static` is accurate for this finding).
**Why this band:** the phase's own block 2 declares that "a path that opens a second
unit of work inside a request that already has one is a finding", and the rubric's
MEDIUM clause "degraded operability" covers a read endpoint that consumes double pool
capacity for one calculation. Not HIGH: no single request fails, and the pool ceiling
itself is phase 11's. Not LOW: the cost is paid on every managed query, not only when
a race occurs.
**Correction to a sub-claim:** the report says the pool-budget table in
`docs/06-backend/architecture.md` "counts one application-engine connection per
concurrent request". The section is a *capacity* model (`application engine 10 + 20 =
30` per process, `125` reachable, `210` ceiling) and never states a per-request
checkout count. The finding's substance survives — the arithmetic has no term for this
endpoint's second checkout, so it understates this path's demand — but the sentence
should say "the budget is stated per process and per pool, with no per-request
checkout term", not that the document asserts one connection per request.
**Recommendation:** executable. Releasing the auth checkout after the `UserRead`
projection is built (`await db.rollback()` at the end of the dependency) keeps the
session usable and re-checking out on the next statement, and the snapshot machinery
is untouched. Blast radius to confirm at implementation time: any dependency that
reads the auth session *after* the handler (none does today) and the
forced-password-change gate, which already runs on the loaded projection.

### TXN-204 — [LOW] — CONFIRMED (scope sub-claim corrected)

**Disposition:** confirmed. **Band:** LOW retained.
**Re-derivation:** `RegistrationRequestRepository.create` resolves and
`RegistrationRequest(email=email` is inside it. `RegistrationRequest.email` is
`unique=True`. `AuthService.register_request` performs a `get_by_email` pre-check and
then calls `create`, which is a plain `db.add` + `flush`; the pre-check cannot see a
concurrent uncommitted row, and nothing in the service converts the resulting
`IntegrityError`. `create`'s handler is a bare `raise`, so the driver error reaches
`register_request`'s `except Exception … raise` and then the route's `except
Exception` → `AppException(INTERNAL_ERROR)`, i.e. 500, while the route's `except
ValueError` branch (422) is the pre-check's outcome. The finding's stated contrast
with other conflict-tolerant writes is accurate as far as it goes:
`DatabaseStarter.ensure_admin_user` uses `ON CONFLICT (email) DO NOTHING` and
`AccessRepository.grant_access` uses `ON CONFLICT … DO UPDATE`.
**Claim tested on its own terms:** holds. The unique index is the only detector of a
concurrent duplicate, and the loser's user-visible outcome is a server fault.
**Asserted cause tested separately:** holds. A TOCTOU pre-check is the only duplicate
handling.
**Correction to a sub-claim:** the report calls this "the one path where a constraint
is both the last line of defence and the user-visible outcome". That is too narrow in
one direction and too broad in another. `UserService.create_user` already ships the
exact classifier this fix asks for (catch `IntegrityError`, `rollback`, re-read, raise
`ValueError` when the winner exists, re-raise otherwise), and
`tests/test_admin_user_management.py` pins it (422 on the race, 500 for a
non-duplicate `IntegrityError`). By contrast `AuthService.create_user` — reachable
only from `approve_registration_request` — has no classifier, so the approval race is
a second unclassified path. The defect claim stands; the uniqueness claim does not.
**Why this band:** the rubric's LOW band is the right fit. The end state is correct
(one request row, one user), a retry returns the defined refusal, and the loser's 500
is an error-*classification* defect: the rubric's LOW clause names observability, and
the finding's own impact statement is that a client race "look(s) like a backend
defect". It is not MEDIUM: no stored state is wrong, no control is bypassed, and no
invariant is violated.
**Recommendation:** executable, and cheaper than the report implies — the shipped
`UserService.create_user` classifier is a working precedent for the same constraint
on `users.email`. The suggested `on_conflict_do_nothing().returning(id)` shape removes
the transaction abort as well as the misclassification, and
`AuthService.register_request` already contains the `if req is None: raise
ValueError(...)` branch the fix relies on.
**Verify:** the named new test is appropriate. No shipped test asserts a 500 on the
concurrent registration duplicate; `tests/test_auth_service.py`'s duplicate tests all
exercise the pre-check path.

### TXN-205 — [LOW → MEDIUM] — CONFIRMED, RE-GRADED

**Disposition:** re-graded. The claim is confirmed; the band was below what the
phase's own rubric implies.
**Re-derivation:** `start_stale_processing_cleanup_task` resolves and
`renew_or_reelect` occurs only at the top of a loop iteration. `_sleep_with_lease_renewal`
renews in slices no longer than a third of the TTL, and only while sleeping. Between
those two sites the tick runs four operations with no lease activity:
`cleanup_stale_processing_logs`, `mark_orphaned_uploaded_logs_failed`,
`cleanup_stale_temp_files`, `managed_reconciler.tick()`. The TTL is
`min(DEFAULT_LEASE_TTL_SECONDS=90, STALE_PROCESSING_CLEANUP_INTERVAL_SECONDS // 3)`
with the interval defaulting to 300, i.e. 90 s. `IngestionBatchReconciler.tick`
loops `while processed < cap` over two passes, each capped by
`recovery_candidates_per_tick`/`cleanup_candidates_per_tick` (100 each), and each
cleanup candidate runs a `cleanup_pass` bounded by `cleanup_pass_seconds` (5 s), so a
backlogged tick can exceed 90 s by an order of magnitude. `ReconcilerLease.acquire`
is `SET … nx=True, ex=ttl` and `renew` extends by the same TTL, so an expired key is
acquirable by another replica while the original tick is still mid-flight; the
original only learns it lost ownership at its next `renew_or_reelect`.
**Claim tested on its own terms:** holds. The lease's lifetime does not cover the work
it guards, and the published `lease_state` keeps reading `holder` until the next
iteration.
**Asserted cause tested separately:** holds. Renewal is scheduled around the work, not
during it; `_sleep_with_lease_renewal`'s own docstring reasons about the idle interval
and does not address a long tick.
**Not re-derived:** no two-replica deployment was run; the overlap window is derived
from the TTL/interval arithmetic and the Redis `SET NX EX` semantics.
**Why the band changes:** the phase rubric's MEDIUM band names "an exclusion that does
not cover the work dispatched under it", and block 7 asks whether "each lifetime
matches the path the operation actually runs on". Both are satisfied literally: the
90 s TTL does not match a tick that can run for minutes. The LOW band is defined as
"observability and documentation drift with **no runtime consequence today**", and
that premise does not hold — a lapsed lease produces concurrent sweeps, duplicated
file passes and duplicated log lines, which is a runtime consequence even where every
sweep is idempotent. The report's own justification ("what fails is the documented
exclusivity") describes the exclusion failing, which the rubric grades MEDIUM, not
LOW. HIGH is not reached: no row, file or batch ends in a wrong state.
**Recommendation:** executable. Renewing between the tick's operations, or running a
renewal task for the tick's duration and setting `status.lease_state` from its
outcome, removes both halves of the defect. Blast radius: added Redis round trips
during a tick, and the documented fail-open direction must be preserved (an
unreachable Redis must still sweep). Cross-phase: the tick's exception coupling and
the per-replica liveness publication remain `TOPO-204`/`TOPO-205` (phase 01); this
finding owns only the lease lifetime.
**Verify:** the named new test is appropriate and should assert both halves: no other
replica can acquire mid-tick, and `lease_state` reflects a lost lease.

## Validation-Level Findings

Defects in the audit output, not in the system. Separate scale, separate table; never
interleaved with the `TXN-` index above.

| ID | Severity | Anchor | Title |
|---|---|---|---|
| VAL-001 | MEDIUM | `.ai/audit/03-db-concurrency/findings.md::TXN-201 Fix` | The remediation names `UserRepository.delete` as a `raiseload` target it cannot be |
| VAL-002 | LOW | `.ai/audit/03-db-concurrency/findings.md::Appendix D` | The identifier-provenance note names references that are not in the tree |
| VAL-003 | LOW | `.ai/audit/03-db-concurrency/findings.md::TXN-204 Checked` | `Checked: static` understates a result the same finding pasted |
| VAL-004 | LOW | `.kilo/commands/audit/phases/03-audit-db-concurrency.md::Report Output` | The template path the phase contract names does not resolve |

### VAL-001 — [MEDIUM] The TXN-201 fix names a target that cannot take a `raiseload` select

**Anchor:** `.ai/audit/03-db-concurrency/findings.md::TXN-201 Fix`
**Disambiguator:** `"give `UserRepository.get_admins_for_update`, `get_all` and `delete`"`
**Checked:** static
**Problem:** the fix tells the implementer to give `delete` the same
`_identity_select()`/`raiseload("*")` the identity reads use. `User.accesses` declares
`cascade="all, delete-orphan"`, and the delete path is `db.delete(user_obj)` on the ORM
entity, so the unit of work must load that collection at flush time to emit the child
`DELETE`s. A `raiseload`-marked relationship is not allowed to load, so the flush raises
`InvalidRequestError` instead of deleting.
**Impact:** an implementer following the fix literally breaks user deletion. The shipped
last-admin test calls `repo.delete` directly and would surface the
`InvalidRequestError` on the cascade load — but its users hold no access, dashboard or
review rows, so a green test after a `passive_deletes` change would not prove that a
user who does hold them is still cleaned up. The defect TXN-201 names is real; only
this target of the recommendation is unusable.
**Root cause:** the recommendation generalised the identity-read discipline to a write
path whose ORM cascade needs the relationship it suppresses.
**Fix:** state the scope precisely — apply `raiseload` to `get_admins_for_update` and
`get_all`. For `delete`, either keep the plain select (the row count is one; the eager
tree is the cost the finding already measures), or pair `raiseload` with
`passive_deletes=True` on the association-bearing relationships (`User.accesses` and the
`User.dashboards` secondary) so the database's `ON DELETE CASCADE` on
`dashboard_access.user_id` performs the cleanup, and prove the association rows still
go. `User.reviewed_registration_requests` needs the same treatment for a different reason:
without `delete` cascade, the unit of work nulls the child's `reviewed_by` in Python
and must load the collection to do it, so the database's `ON DELETE SET NULL` only
takes effect once the ORM stops loading it (`passive_deletes=True`).
**Verify:** the `raiseload` change needs a test that deletes a non-admin user who holds
a `dashboard_access` row, not only the admin-guard test.

### VAL-002 — [LOW] The Appendix D provenance note is not reproducible

**Anchor:** `.ai/audit/03-db-concurrency/findings.md::Appendix D`
**Disambiguator:** `"TXN-005"`
**Checked:** ran (`rg`, read-only)
**Problem:** Appendix D states that `TXN-001`, `TXN-003`, `TXN-005`–`TXN-007`,
`TXN-010` and `TXN-104`–`TXN-107` are referenced by `tests/test_starter.py`,
`tests/test_user_service.py`, `docs/06-backend/configuration.md` and
`.ai/plans/_code-context/theiss-task-cleanup.md`. In this tree the identifiers that
actually appear are `TXN-001`, `TXN-003`, `TXN-006`, `TXN-008`, `TXN-012` (all in a
range statement in `docs/SPEC.md`), `TXN-101`–`TXN-108`, `TXN-111` and `TXN-112`
(`docs/SPEC.md`), and `TXN-104` (`tests/test_user_service.py`), `TXN-105` and
`TXN-106` (`tests/test_starter.py`), plus `TXN-107`
(`docs/06-backend/configuration.md`).
`TXN-005`, `TXN-007` and `TXN-010` appear nowhere; the named plan file exists but
contains no `TXN-` string.
**Impact:** low. The ruling this phase is asked to render survives — the prefix is
declared `TXN-` in the phase file, `TXN-201`–`TXN-205` collide with nothing (no `TXN-2xx`
marker exists anywhere in the tree), and the prefix is not reused across phases. Only
the supporting locations are wrong, and a reader tracing remediation history would look
in the wrong file.
**Root cause:** the note was written from a superseded snapshot of the marker set
rather than re-derived from the working tree.
**Fix:** restate the marker inventory in Appendix D from `rg -o "TXN-[0-9]{3}"`, or drop
the file list and keep only "historical `TXN-1xx` markers exist in `docs/SPEC.md` and two
test modules".
**Verify:** `rg -o "TXN-[0-9]{3}" . | sort -u` reproduces the inventory above.

### VAL-003 — [LOW] A `Checked:` value understates the finding's own pasted observation

**Anchor:** `.ai/audit/03-db-concurrency/findings.md::TXN-204`
**Disambiguator:** `"duplicate_insert_raised IntegrityError 23505"`
**Checked:** static
**Problem:** TXN-204 carries `Checked: static`, yet its `Repro` says "at the repository
boundary (observed)" and its evidence fence pastes `created_status pending` /
`duplicate_insert_raised IntegrityError 23505`, which is a run result.
**Impact:** low. The finding is correct and the template's `Checked:` field is the only
thing that misstates its own evidence class; a reviewer triaging evidence strength would
discount an observation that was in fact made.
**Root cause:** `Checked:` describes only the response-mapping half, while the fence
carries a run; the template has one field for a finding whose evidence is two classes.
**Fix:** set `Checked: ran` and state in `Repro` which half is static (`the 500 mapping
is static; the 23505 at the repository boundary was observed`).
**Verify:** the template's gate forces the label only in one direction ("every 'we ran
X' claim has its output pasted in the fence below it"). Here the output is pasted and the
label denies the run, which the gate does not catch; a check for the reverse direction is
missing.

### VAL-004 — [LOW] The phase contract's template path does not resolve

**Anchor:** `.kilo/commands/audit/phases/03-audit-db-concurrency.md::Report Output`
**Disambiguator:** `".ai/audit/templates/audit-findings.md"`
**Checked:** ran (directory read)
**Problem:** the phase's Report Output names `.ai/audit/templates/audit-findings.md` as
the template. That path does not exist; the shared template resolves at
`.codex/templates/audit-findings.md`. `.agents/skills/99-validate/references/workflow.md`
— cited by the template's validation block — also does not exist in this checkpoint.
**Impact:** low, and systemic rather than this report's: an auditor following the phase
file cannot load the template it is told to follow, and the report's front matter
inherits the same legacy path shape. Recorded, not repaired (this phase never repairs a
shared artefact).
**Fix:** correct the phase file's template path and the template's validation reference
once, for the whole set.
**Verify:** `Test-Path` on both paths.

## Cross-Finding Analysis

The audited report's own cluster reading survives re-derivation: two mechanisms,
conditional decisions enforced by a separate read (`TXN-202`, `TXN-204`) and work
whose cost is not bounded by the thing it protects (`TXN-201`, `TXN-205`), plus a
read-side counterpart (`TXN-203`). The seams hold where the report drew them and one
seam holds more tightly than it states:

- **`TXN-202` + `TXN-204` are one change set,** as the report's merge candidates say:
  same repository, same table, and the same shape — the predicate that justifies the
  write is not in the write. One fixture serves both. They are also ordered: the
  conditional status write (`TXN-202`) removes the approval-race `IntegrityError` that
  `AuthService.create_user` leaves untranslated, so applying `TXN-204`'s
  conflict-tolerance without `TXN-202` still leaves the approve path able to answer 500
  on a lost `users.email` race.
- **`TXN-201` and `TXN-202` touch one review topic but not one patch,** as stated. The
  same surface (`api/routes/admin.py`, the user repository) means one reviewer; the
  modules and the failure modes are unrelated.
- **`TXN-203` is genuinely independent** of the other four, and the pool arithmetic it
  hands to phase 11 is a real dependency: phase 11's budget (`docs/06-backend/
  architecture.md`, 10 + 20 per process) has no term for a second checkout, so the
  hand-over must land in the same release as the read-path change or the document stays
  wrong in the other direction.
- **`TXN-205` overlaps phase 01 without conflicting.** `TOPO-204` (one failing sweep
  suppresses the others) and `TOPO-205` (per-replica liveness signal) touch the same
  function and the same `ReconcilerStatus`, but neither claims the lease lifetime.
  Applying `TOPO-204`'s split before `TXN-205`'s mid-tick renewal makes the renewal
  placement easier (one renewal point per split operation); applying them in parallel
  invites a merge conflict in the same loop body. Order: phase 01's split first.
- **`TXN-204`'s root cause has a sibling the report does not file:** `AuthService.create_user`
  (line-level read: pre-check then plain insert, `except Exception: raise`) has the same
  TOCTOU shape on `users.email` and is reachable from `approve_registration_request`.
  `UserService.create_user` already ships the classifier for the identical constraint.
  This is the same root cause and belongs in `TXN-204`'s change set rather than a new
  identifier.

No cross-phase conflict and no seam violation was found: every `TXN-` finding falls
inside the phase's declared scope (store access paths, unit-of-work boundaries,
read-modify-write, constraint-enforced invariants, exclusion lifetimes). The pool
ceiling, the tick's exception coupling and the health contract are correctly left to
11, 01 and 10.

## Roadmap

1. **Now — availability under an administrative action.** `TXN-201` (HIGH): isolate the
   two guard reads and bound the admin-deletion lock wait. `delete` is the excluded
   target (`VAL-001`). Only finding whose cost scales with retained data volume.
2. **Now — pool cost of the read path.** `TXN-203` (MEDIUM): release the auth checkout
   before the snapshot opens; hand the two-checkout term to phase 11's budget.
3. **Next — one registration-request change set.** `TXN-202` (MEDIUM) + `TXN-204` (LOW):
   conditional status write (`TXN-202`) first, then the conflict-tolerant request insert,
   reusing the `UserService.create_user` classifier pattern and extending the same
   classification to `AuthService.create_user`. One patch, one fixture, one review.
4. **Next — scheduler honesty.** `TXN-205` (MEDIUM after re-grade): renew across the tick
   and make `lease_state` reflect the outcome; sequence after phase 01's `TOPO-204` split.

`TXN-205` leaves the last position: the re-grade lifts it from LOW to MEDIUM, so it is
sequenced with the MEDIUM work. It follows the `TXN-202`/`TXN-204` bundle only because
that pair shares one patch and one fixture; if the bundle is split, `TXN-205` precedes
`TXN-204`.

## Rollout Safety

- **`TXN-201`.** `raiseload` on `get_admins_for_update` and `get_all` is safe for the
  current callers (`len()`; `UserRead` scalars) and must leave
  `tests/test_user_service.py::test_concurrent_admin_deletions_leave_one_admin` green.
  Do **not** add it to `delete` without `passive_deletes` (`VAL-001`); the cascade is the
  thing that breaks. A new transaction-local `lock_timeout` converts a rare unbounded
  wait into SQLSTATE `55P03`; the endpoint must map that to a defined response rather
  than a 500, and the bound must be installed with `set_config(…, true)` so it does not
  survive `COMMIT` on a pooled connection (the repository's own documented rule).
- **`TXN-202`.** A compare-and-set turns a silent overwrite into a 409 for a client that
  today receives 200. Any client or test that retries an approve/reject must be checked;
  the approval arm must roll back the created user on the losing path, and the temp
  password must not be stored when the status write loses.
- **`TXN-203`.** Releasing the auth transaction before the route body must not break a
  dependency that reads the session after the handler (none today) or the
  forced-password-change gate (it runs on the already-built projection). The managed
  snapshot's isolation and teardown must not be touched.
- **`TXN-204`.** Returning `None` from `create` instead of raising changes the route's
  error path from 500 to 422; the route already has the `except ValueError` branch. The
  shipped `tests/test_admin_user_management.py` classifier tests are the pattern to
  mirror, not to modify.
- **`TXN-205`.** Mid-tick renewal adds Redis round trips to a tick and must preserve the
  documented fail-open direction: an unreachable Redis still sweeps. Renewal failure must
  not raise out of the loop, and `lease_state` must be written from the renewal outcome,
  or the health document becomes wrong in the other direction.

## Required Fixes

1. **`VAL-001`** — restate `TXN-201`'s fix scope so `UserRepository.delete` is not
   given a bare `raiseload` select; pair it with `passive_deletes` or exclude it.
2. **`VAL-002`** — re-derive Appendix D's marker inventory from the tree
   (`TXN-005`, `TXN-007`, `TXN-010` and the plan file do not support the note).
3. **`VAL-003`** — `TXN-204`'s `Checked:` value must not contradict its own pasted run.
4. **`TXN-202` / `TXN-204`** — land as one change set, in that order.
5. **Documentation obligations that follow the confirmed findings, not this phase's to
   edit:** `docs/04-admin/admin-api.md` (the guard is not one locked read of the admin
   set), `docs/06-backend/architecture.md` (lease "elects a single replica" is true only
   between ticks; pool budget has no second-checkout term), `docs/05-health/health-api.md`
   ("elects exactly one replica" — same qualification), and `api/routes/users.py`'s
   docstring claim that the user-create service raises `ValueError` for the unique-index
   race (true for `UserService.create_user`, false for `AuthService.create_user`).

## Advisory Recommendations

- Cite `TXN-104` in `TXN-201`'s `Related` field. `TXN-104` is the historical finding
  that introduced this guard (`docs/SPEC.md`, release note 3.47) and `TXN-201` is its
  cost follow-up; distinct identifiers and distinct claims, so no collision, but the
  remediation history is currently untraceable from the new finding.
- Record the `AuthService.create_user` sibling in `TXN-204`'s text rather than leaving
  it to the implementer's discovery.
- Add one assertion to the `TXN-205` test that a second replica's `acquire()` fails while a
  slow tick is running. `tests/test_data_worker.py` already covers election, a lapsed
  lease re-acquisition between ticks, and the fail-open arm; none of those exercises a
  tick that outlives the TTL, which is the window the finding names.
- `TXN-203`'s `Verify` test can be written without HTTP: assert the checkout count
  through the session factory, which the service already allows replacing.

## Appendices

### Appendix A — Coverage ledger

| Block | Examined | Item count reached |
|---|---|---|
| 1. Claim re-derived from the executing path | anchors, disambiguators, asserted causes, documented-contract statements | 5 findings × 3 claims = 15; all 5 primary anchors resolved; 5/5 disambiguators present |
| 2. Vacuous-control angle | the `lock_timeout` absence the report leans on; the shipped last-admin test; the Redis lease as a control | 3 controls, each deciding: the lock-timeout search is the finding's own evidence (not a green), the admin test asserts the lock (1 item), the lease renews (1 item). No control was found green over zero items. |
| 3. Grade against the audited rubric | 5 bands vs the rubric's four clauses | 5; 4 upheld, 1 re-graded (`TXN-205`) |
| 4. Which side moves | load-bearing artefact per finding; specification-corpus answer | 5; all code-load-bearing, 0 re-typed, 0 merged |
| 5. Recommendation carryout | 5 fixes; target existence, dependencies, blast radius, order | 5; 4 executable as written, 1 partially (`TXN-201`/`VAL-001`) |
| 6. Cross-phase conflict and seam | sibling phases 01, 05, 06, 09, 11, 12; scope paragraph | 6 sibling reports; 0 conflicts, 0 seam violations |
| 7. Namespace integrity | declared prefixes, minted ids, in-source markers, compound form | 1 prefix (`TXN-`); 15 distinct historical ids; 5 new ids; 0 collisions |
| 8. Template as controlled artefact | front matter fields, per-finding fields, zone rule, empty-state string | 7/7 front-matter fields present and honest; per-finding fields complete; 1 metadata defect (`VAL-003`); template path defect (`VAL-004`) |
| 9. Input rests on its own declared blocks | support class per finding; unnamed angles | 5; 4 rest on the phase's own blocks (5, 6, 7, 7/8), 1 (`TXN-203`) on block 2's explicit second-unit-of-work rule; 0 findings from an unnamed angle |
| 10. Validated report as artefact | tally vs verdicts, identifier preservation, field completeness | 5/5 dispositions; 5/5 ids preserved; 0 renumbered; two scales kept in separate tables |
| 11. Shared angles bound by name | vacuous-control; cross-resource side-effect | 2 angles; phase 03 binds both — the vacuous-control rule verbatim ("any concurrency guard is judged by whether it would fail if the protection it names were removed") and the multi-resource purpose ("what an effect that spans more than one resource leaves in between", with the live record-and-file instance deferred to 05); 0 drift into a different question, 0 angle cited without a definition |

### Appendix B — Namespace ruling

The phase file declares `TXN-`; the report minted `TXN-201`–`TXN-205` alongside, not
inside, the historical `TXN-0xx`/`TXN-1xx` range. No `TXN-2xx` marker exists anywhere
in the tree, so no identifier resolves to more than one finding and no second namespace
was created beside the declared one. The `TXN-` prefix is not reused by any other
phase: each sibling phase file declares its own in its Report Output — `TOPO` (01),
`CFG` (02), `AUTH` (04), `DP` (05), `ART` (06), `EXT` (07), `QLT` (08), `TST` (09),
`OPS` (10), `PERF` (11), `AUTZ` (12), `FE` (13), `MIG` (14), `SEC` (15), `CHT` (16) —
and none declares `TXN-`. Of the sixteen phases only 01 and 02 have a report in the
tree, so the "no reuse" ruling is established from the phase contracts, not from
fifteen existing reports. The in-source `TXN-104`/`TXN-105`/`TXN-106`/`TXN-107` markers are
load-bearing provenance — they are release-history references to findings, not markers
of an active defect — and are to be migrated by a follow-up only if the SPEC's release
history is ever restructured; they are not drift to retire. Ruling: keep the namespace,
keep the identifiers, correct only the inventory sentence (`VAL-002`).

### Appendix C — Input-report integrity (blocks 8 and 9)

Front matter carries every field the template declares (`phase`, `phase_name`,
`id_prefix`, `mode`, `report_status`, `severity_taxonomy`, `code_ref`); `phase: "03"`
matches the phase that wrote it and `report_status: "draft"` is the correct raw value.
Every finding carries the per-finding fields the template mandates. The template
enumerates no separate `zone` field for this report class, so the zone rule is not
engaged and nothing is omitted or renamed. The empty-state string is correctly absent
because findings exist. Per finding, the support class is: `TXN-201` the phase's own
exclusion inventory (block 7) plus an observed probe; `TXN-202` block 6 (read-modify-
write) plus an observed probe; `TXN-203` block 2's second-unit-of-work rule plus a
dependency-graph derivation; `TXN-204` block 5 (constraint-enforced invariants) plus an
observed probe; `TXN-205` blocks 7 and 8 (exclusion lifetime, background safety) plus
derivation. Every substantive finding therefore rests on a block the phase declares;
none arrives from an unnamed angle, which is the signature this validation phase warns
about in other phases and does not apply here.

### Appendix D — Claims left unsettled

| Claim | Why unsettled |
|---|---|
| `TXN-201`: "14 statements", `maxrss_delta_kib 359856`, "~352 MiB for 120k rows" | Audit-time container probe not re-executed; no database or service was started in this pass. The mechanism is statically proven; the magnitudes are accepted as reported and are not load-bearing for the band. |
| `TXN-201`: a second deleter waits without bound in practice | Multi-replica/live concurrency not exercised. Derived from `lock_timeout = 0` and the absence of any install on this path. |
| `TXN-202`: "transition2_succeeded True final rejected" | Probe not re-executed; the emitted statement shape is statically determined (unconditional `UPDATE … WHERE id`). |
| `TXN-204`: `IntegrityError 23505` at the repository boundary | Probe not re-executed; `unique=True` on the column and the plain insert are statically sufficient. |
| `TXN-203`: two checkouts observed in `pg_stat_activity` | No HTTP request issued. The claim rests on the FastAPI dependency graph and `get_session`'s documented no-commit/no-rollback contract. |
| `TXN-205`: two replicas actually overlap | No multi-replica deployment. Derived from TTL arithmetic (90 s) against a worst-case tick (100 × 5 s plus the recovery pass) and `SET NX EX` semantics. |
| Working-tree fidelity of the audit's measurements | `HEAD` is `d7ff8516`, matching `code_ref`; the only working-tree modifications are two documentation files. The probes' exact tree state cannot be reconstructed beyond that. |

