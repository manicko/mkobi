---
phase: "12"
phase_name: "authorization"
id_prefix: "AUTZ"
mode: "problems-only"
report_status: "draft"
severity_taxonomy: ".codex/audit-phases.md12-audit-authorization.md#severity-taxonomy"
code_ref: "d7ff8516"
---

# Audit Findings — Authorization

## Summary

Seven findings: one high, four medium, two low. The most serious is that a single administrator can,
with one ordinary request, leave the whole installation with no administrator at all, even though the
same system refuses to delete the last one. The others concern a caller being refused an object the
system's own list already showed them, a level reported back to callers that the server does not
actually apply, an outage answered as a sign-in failure, one declared dashboard read that receives no
caller identity, and two documentation and error-vocabulary mismatches that make the same refusal
look different depending on which endpoint produced it.

## Scope

**Examined:** the per-request gate and every declared access guard in `src/mkobi/api/deps.py`; the
role and dashboard permission ladder in `src/mkobi/core/permissions.py`; the service-side gate in
`src/mkobi/services/managed_dashboard_guard.py`; every route module under
`src/mkobi/api/routes/`; the services that carry or omit an acting identity (`dashboard_service`,
`user_service`, `auth_service`, `data_service`, `graph_service`, `layout_service`,
`processing_config_service`, `ingestion_batch_service`, `dashboard_package_service`,
`dashboard_query_service`, `filter_values_service`); the repositories that scope a read
(`access_repo`, `dashboard_repo`, `layout_repo`, `aggregated_data_repo`); the enums, user, dashboard
and access models; the access sweep in `tests/test_dashboard_scope_access_sweep.py`; and the
documentation that states each gate (`docs/02-dashboards`, `docs/04-admin`, `docs/08-security`,
`docs/99-reference/api-capability-inventory.md`).

**Tools:** `git grep`, `Select-String`, `uv run python` probes on the host, and
`docker compose … run --rm --no-deps test-app python -` probes in the test image. No pytest run was
performed by this pass.

**Not verified:** endpoint-level reproduction of AUTZ-002, AUTZ-003 and AUTZ-005 — the one-shot test
container had no schema loaded (`relation "users" does not exist`), so no rows could be created and
those findings rest on the SQL statements and the service code, labelled `static`. The deployed
composition (nginx, `/openapi.json` reachability, hand-over HO-4) was not exercised and is phase 10's.
Which cookie attributes and origins are honoured per environment is phase 02's; the client-side route
guards and role-conditional rendering are phase 13's.

**Identifier collision check:** no `AUTZ-*` identifier exists anywhere in the tree
(`git grep -n "AUTZ-"` over `.ai`, `docs`, `src`, `tests` returns nothing), so this pass starts at
`AUTZ-001`.

## Findings

| ID | Severity | Anchor | Title |
|---|---|---|---|
| AUTZ-001 | HIGH | `src/mkobi/services/user_service.py::UserService.update_user_role` | The last administrator can be demoted or deactivated by one request that consults no one |
| AUTZ-002 | MEDIUM | `src/mkobi/api/routes/layouts.py::get_layout_endpoint` | A layout's item read decides against one arbitrary parent, so the list and the item disagree |
| AUTZ-003 | MEDIUM | `src/mkobi/services/dashboard_service.py::DashboardService.get_user_dashboards` | The reported `permission` is recomputed per surface: an administrator is told `view`, then `admin`, then `edit` |
| AUTZ-004 | MEDIUM | `src/mkobi/api/deps.py::get_current_user_dependency` | A database fault on the per-request gate is answered as a credential failure |
| AUTZ-005 | MEDIUM | `src/mkobi/services/dashboard_service.py::DashboardService.get_dashboard_by_name` | A declared dashboard read receives no caller identity and applies no access rule |
| AUTZ-006 | LOW | `src/mkobi/api/deps.py::require_admin_role` | Three error codes stand for one decision, and each surface picks its own |
| AUTZ-007 | LOW | `docs/08-security/access-control.md::"Admin role required"` | Documented gate levels disagree with the gates the code installs |

#### AUTZ-001 — [HIGH] The last administrator can be demoted or deactivated by one request that consults no one

**Anchor:** `src/mkobi/services/user_service.py::UserService.update_user_role`
**Anchor:** `src/mkobi/services/user_service.py::UserService.update_user_active_status`
**Anchor:** `src/mkobi/api/routes/admin.py::update_user_role_admin_endpoint`
**Anchor:** `src/mkobi/api/routes/admin.py::update_user_active_admin_endpoint`
**Anchor:** `src/mkobi/services/user_service.py::_check_admin_deletion_allowed`
**Disambiguator:** `_validate_user_exists`
**Checked:** static
**Why this band:** HIGH — the installation's only administrative surface becomes unreachable through
one authenticated request, and the state it creates is the exact state the sibling removal path
refuses to create, so the decision is demonstrably required and demonstrably absent. Not graded
CRITICAL: no identity reaches an object or a surface that is not its own, and no party outside the
existing administrator set gains anything. Not graded MEDIUM: the effect is loss of the whole
administration capability, recoverable only with out-of-band database access, not a mislabelled
response.
**Problem:** `UserService.delete_user` refuses to remove the last administrator and says why
("This protects against a situation where all admins are deleted and access to user management is
lost"). The two paths that reach the same end state — changing a role and changing `is_active` —
carry no such decision: both accept only `(user_id, level)` and `(user_id, is_active)`, hold no acting
identity, and read no administrator population. When the caller is the only administrator,
`PATCH /api/v1/admin/users/{own_id}/role` with `{"role": "viewer"}` answers `200` and leaves zero
administrators; so does `PATCH /api/v1/admin/users/{own_id}/active` with `{"is_active": false}`, and
so does demoting the one other administrator. Nothing downstream recovers
it: the promotion route itself is admin-gated, there is no database constraint or trigger on the
administrator count (`db/models/user.py` declares only two indexes), and the only remaining route back
is a direct row update. The same module already refuses a self-targeted destructive act elsewhere —
`AuthService.reset_password_admin` answers `Admin cannot reset own password` — so the principle is
present in the codebase and applied to one of the four acts that can strand the account.
**Impact:** the operator loses every administrative capability the product offers — user management,
registration approval, temporary-password retrieval, processing logs, dashboard administration — until
someone with database access restores a row. An administrator following the documented
`admin-api.md` role dropdown has no signal that the action is terminal.
**Root cause:** privilege reduction is three unrelated column writes with no single owner of the
"never remove the last administrator" decision; that decision lives in a private helper bound to the
delete path, and the two other paths never receive the inputs a shared decision would need.
**Fix:** move the decision into both `UserService.update_user_role` and
`UserService.update_user_active_status` — reuse the locked administrator read behind
`_check_admin_deletion_allowed`, extracted as a shared `_refuse_last_administrator_removal` — and
refuse a self-demotion/self-deactivation on the same rule the reset path already applies. State the
resulting `403` in `docs/04-admin/admin-api.md` beside the existing "Deleting the last admin" row.
**Verify:** new test needed: test_last_administrator_cannot_be_demoted_or_deactivated
**Related:** AUTZ-005, AUTZ-006

**Evidence — `git grep -n "async def update_user_role|async def update_user_active_status|async def delete_user" src/mkobi/services/user_service.py`** *(supports: "three removal paths, one of them guarded")*:
```text
src/mkobi/services/user_service.py:232:    async def update_user_role(
src/mkobi/services/user_service.py:276:    async def update_user_active_status(
src/mkobi/services/user_service.py:317:    async def delete_user(self, user_id: UUID, db: AsyncSession) -> bool:
```

**Evidence — `git grep -n "_check_admin_deletion_allowed" src/`** *(supports: "the only guard is on the delete path")*:
```text
src/mkobi/services/user_service.py:72:async def _check_admin_deletion_allowed(
src/mkobi/services/user_service.py:344:            await _check_admin_deletion_allowed(db, self.user_repo)
```

**Evidence — `git grep -n "Admin cannot reset own password|This protects against a situation" src/mkobi`** *(supports: "the self-targeted refusal exists elsewhere; the stated reason is the lockout")*:
```text
src/mkobi/services/auth_service.py:495:            raise ValueError("Admin cannot reset own password")
src/mkobi/services/user_service.py:78:    This protects against a situation where all admins are deleted and access
```

#### AUTZ-002 — [MEDIUM] A layout's item read decides against one arbitrary parent, so the list and the item disagree

**Anchor:** `src/mkobi/api/routes/layouts.py::get_layout_endpoint`
**Anchor:** `src/mkobi/db/repositories/layout_repo.py::LayoutRepository.get_dashboard_id_for_layout`
**Anchor:** `src/mkobi/db/repositories/layout_repo.py::LayoutRepository.get_layouts_by_dashboard_ids`
**Anchor:** `src/mkobi/services/dashboard_service.py::DashboardService.update_dashboard`
**Anchor:** `docs/02-dashboards/dashboard-configuration-api.md::"They are reusable across dashboards"`
**Disambiguator:** `get_dashboard_id_for_layout`
**Checked:** static
**Why this band:** MEDIUM — the taxonomy's "a correctly granular gate that reads the wrong
attribute, refusing a legitimate subject": the gate is right in kind (read access to a referencing
dashboard) and wrong in subject (one arbitrary member of the referencing set). The divergent pair is
also visible as "one identity receiving two answers" from the collection and the item. Not graded
HIGH: the divergence cannot admit a caller to any dashboard's data, and admission still requires a
grant row on the parent that was returned; the one reach it adds — a layout definition, below — is
created by a permitted `PUT` on the caller's own dashboard rather than by this gate. Not graded LOW: a
layout referenced by several dashboards is a supported state, not a hypothetical.
**Problem:** the collection path resolves the caller's dashboard set and joins through it
(`get_layouts_by_dashboard_ids` joins `dashboard` and filters `Dashboard.id IN accessible`), while the
item path asks `get_dashboard_id_for_layout`, which is `SELECT dashboard.id WHERE layout_id = :id
LIMIT 1` with no ordering and no relation to the caller. A layout is deliberately shared ("reusable
across dashboards"), so for a caller granted on dashboard B while a layout is also bound to dashboard
A, the item answers from whichever row the planner returns: `200` when it returns B, `403` when it
returns A, and the verdict is not stable across data growth or vacuum. The unconstrained
`layout_id` on the dashboard write gives the same caller a route to a definition they were never
granted: `PUT /api/v1/dashboards/{own_dashboard}` accepts any `layout_id`
(`DashboardService.update_dashboard` → `guard.attachment`, which only reserves the `pkg.` namespace),
so an editor can bind a foreign layout to their own dashboard and then be read against their own grant.
The item is also documented as reachable by "Any authenticated user" while the code requires a grant.
**Impact:** a viewer or editor who legitimately holds a grant on one referencing dashboard can be
refused a layout the collection just returned to them — a client that re-reads by id loses the
definition it is already displaying — and the refusal/render of the same object differs between two
requests. The layout `definition` (grid, chart positions, filter bindings) is reachable by a caller
holding no grant on any dashboard that referenced it when they learned its identifier: an editor with
edit rights on any dashboard can bind that identifier to their own dashboard
(`PUT /api/v1/dashboards/{own_dashboard}`, whose `layout_id` is unconstrained apart from the `pkg.`
namespace) and then read the definition back from the dashboard response itself, which
`DashboardRead.layout` includes.
**Root cause:** the authorisation unit for a layout is "a referencing dashboard", but the item path
resolves that unit with a single-row query while the collection path resolves it as a set; no single
expression of the rule exists.
**Fix:** replace the single-parent resolution in `get_layout_endpoint` with the set rule the
collection uses — enumerate `LayoutRepository.get_dashboard_ids_for_layout` and admit if any is
accessible, or ask one query for a grant on any referencing dashboard — and keep `404` only for a
layout with no reference. Either constrain `DashboardService.update_dashboard`'s `layout_id` to a
layout the caller may reference, or state that binding a layout is an act of reference that grants its
read.
**Verify:** new test needed: test_layout_detail_admits_a_grant_on_any_referencing_dashboard
**Related:** AUTZ-003, AUTZ-007

**Evidence — the two queries that disagree (`src/mkobi/db/repositories/layout_repo.py`)** *(supports: "LIMIT 1 versus the caller's whole set")*:
```text
    async def get_dashboard_id_for_layout(
        self, layout_id: UUID, db: AsyncSession
    ) -> UUID | None:
        """Get first dashboard ID associated with layout.
...
            result = await db.execute(
                select(Dashboard.id)
                .where(Dashboard.layout_id == layout_id)
                .limit(1)
            )
...
    async def get_layouts_by_dashboard_ids(
...
            query = (
                select(layout_model.Layout)
                .join(Dashboard, layout_model.Layout.id == Dashboard.layout_id)
                .where(Dashboard.id.in_(dashboard_ids))
            )
```

**Evidence — `git grep -n "get_dashboard_id_for_layout|get_layouts_by_dashboard_ids" src/`** *(supports: "the item and the collection resolve the parent differently")*:
```text
src/mkobi/api/routes/layouts.py:189:            else await layout_service.get_layouts_by_dashboard_ids(
src/mkobi/api/routes/layouts.py:258:            dashboard_id = await layout_service.get_dashboard_id_for_layout(layout_id, db)
src/mkobi/db/repositories/layout_repo.py:202:    async def get_dashboard_id_for_layout(
src/mkobi/db/repositories/layout_repo.py:249:    async def get_layouts_by_dashboard_ids(
```

#### AUTZ-003 — [MEDIUM] The reported `permission` is recomputed per surface: an administrator is told `view`, then `admin`, then `edit`

**Anchor:** `src/mkobi/services/dashboard_service.py::DashboardService.get_user_dashboards`
**Anchor:** `src/mkobi/services/dashboard_service.py::DashboardService.get_dashboard`
**Anchor:** `src/mkobi/api/routes/dashboards_crud.py::update_dashboard_endpoint`
**Anchor:** `src/mkobi/models/dashboard.py::DashboardSummary.permission`
**Disambiguator:** `perm_value`
**Checked:** static
**Why this band:** MEDIUM — the taxonomy's "a description of a decision the code does not make": the
`permission` field states the level the caller holds, and for the elevated identity it states a level
the server does not use on that same request. Not graded HIGH: no request is admitted or refused by
this value (every route re-evaluates access), so nothing is exposed. Not graded LOW: it is a
machine-readable field on three operations, not documentation prose, and an agent-first consumer is
told the opposite of what the gate does.
**Problem:** the level is derived independently at each site instead of resolved once. For one
administrator and one dashboard: `GET /dashboards/my` reports `"view"` (the admin bypass returns
`permission=None`, and the loop substitutes `VIEW` with the comment "For admin bypass, use VIEW as
default permission (admin has full access to all dashboards)"); `GET /dashboards/{id}` reports
`"admin"` (the bypass passes `DashboardPermission.ADMIN`); `PUT /dashboards/{id}` reports `"edit"`
(the handler substitutes `DashboardPermission.EDIT` on the reasoning that "every caller that reaches
this point therefore holds edit access" — true, but it does not follow that edit is the caller's
level).
The same identity therefore receives three answers for the same decision, and the collection — the
surface that enumerates what a caller may open — says an administrator may only view. Editors and
viewers do not diverge, which is why the inconsistency is invisible to the non-elevated tests.
**Impact:** any consumer that derives affordances or filters from `permission` (the SPA's unmanaged
view reads `['edit','admin'].includes(dashboard.permission)`, and rule 18 makes an API-only consumer a
first-class user) is told that an administrator cannot administer the dashboards an administrator
enumerates, and is told "editor" immediately after that administrator successfully updated the
dashboard.
**Root cause:** no single resolver maps `(global role, stored grant)` to the effective level for a
response; each site re-derives it from whatever local value it happens to hold, and one site hardcodes
it.
**Fix:** add one resolver on `DashboardService` (for example
`_effective_permission(dashboard_id, user_id, user_role, db)`) that returns `ADMIN` for the role
bypass and the stored grant otherwise, and use it for the summary, the detail and the update response;
remove the hardcoded `DashboardPermission.EDIT` from `update_dashboard_endpoint`.
**Verify:** new test needed: test_effective_permission_is_identical_on_list_detail_and_update
**Related:** AUTZ-002, AUTZ-007

**Evidence — `git grep -n "perm_value|For admin bypass, use VIEW|user_permission = DashboardPermission.EDIT|Dashboard accessed by admin" src/mkobi`** *(supports: "three sites, three derivations, plus one hardcode")*:
```text
src/mkobi/api/routes/dashboards_crud.py:389:        user_permission = DashboardPermission.EDIT
src/mkobi/services/dashboard_service.py:202:                "Dashboard accessed by admin: id=%s, user_id=%s",
src/mkobi/services/dashboard_service.py:289:            # For admin bypass, use VIEW as default permission
src/mkobi/services/dashboard_service.py:291:            perm_value = permission if permission else DashboardPermission.VIEW
src/mkobi/services/dashboard_service.py:297:                    permission=DashboardPermission(perm_value),
src/mkobi/services/dashboard_service.py:585:        perm_value = permission if permission is not None else DashboardPermission.VIEW
src/mkobi/services/dashboard_service.py:592:            "permission": perm_value,
```

#### AUTZ-004 — [MEDIUM] A database fault on the per-request gate is answered as a credential failure

**Anchor:** `src/mkobi/api/deps.py::get_current_user_dependency`
**Anchor:** `src/mkobi/api/deps.py::get_db_dependency`
**Disambiguator:** `AUTHENTICATION_FAILED`
**Checked:** ran
**Why this band:** MEDIUM — a dependency outage is reported to every caller as a credential verdict:
no privilege is granted or denied incorrectly and no data is exposed, so it is not HIGH, but every
authenticated request in the installation fails at once and the client is told the session is invalid,
which is more than a labelling defect.
**Problem:** the gate's blanket arm at the end of the body converts *any* exception raised inside the
function into `401 AUTHENTICATION_FAILED`. The user fetch (`auth_service.get_user_by_id`) runs on the
request's session, so a `SQLAlchemyError` — a lost connection, a statement timeout, a failover — is
caught there and published as "Authentication failed" with a `WWW-Authenticate` challenge. The same
function already keeps exactly this class out of the blanket arm for Redis: the
`RevocationStoreUnavailableError` arm above it answers `503 SERVICE_UNAVAILABLE` and states the reason
("a store fault is a dependency outage, not a credential verdict … so a Redis degradation does not
surface as a mass 401 sign-out on every request"). A database fault is the identical condition and
takes the arm the Redis fault was rescued from, on the dependency that every protected route resolves.
**Repro:**
1. Build a real access token with `core.security.create_access_token`; stub the revocation reader to
   return `False` and the auth service to raise `OperationalError("SELECT 1", …)` from
   `get_user_by_id` — the shape a database outage produces inside the gate.
2. Call `mkobi.api.deps.get_current_user_dependency(request, token, db, redis_client, auth_service)`
   in the test image (`docker compose … run --rm --no-deps test-app python -`; probe source in
   Appendix A).
3. Observed: `gate answer for a database fault: AUTHENTICATION_FAILED | status: 401`, preceded by the
   logged `Error getting current user: … connection refused` traceback (full output in Appendix A).
**Impact:** during a database blip every signed-in user is told their session is invalid; the SPA's
interceptor answers a `401` with a silent refresh, which also needs the user row, and then signs the
user out. Users re-authenticate for a fault they did not cause, and the incident is recorded in the
client as an authentication failure rather than an outage.
**Root cause:** the gate classifies by "anything unexpected is a bad credential" instead of by cause;
only the one dependency that was previously observed to degrade has a dedicated arm.
**Fix:** add an arm above the blanket one for `SQLAlchemyError` (and the connection-acquisition error
`get_db_dependency` can raise) answering `SERVICE_UNAVAILABLE`, exactly as the revocation-store arm
does, so a database fault is visibly an outage and is not replayed as a session expiry.
**Verify:** new test needed: test_gate_answers_503_when_the_user_read_fails
**Related:** AUTZ-006

**Evidence — `git grep -n -A7 "except RevocationStoreUnavailableError as e:" src/mkobi/api/deps.py` and the blanket arm** *(supports: "the same function already refuses this treatment for its other dependency")*:
```text
src/mkobi/api/deps.py:531:    except RevocationStoreUnavailableError as e:
src/mkobi/api/deps.py-532-        # A store fault is a dependency outage, not a credential verdict. It must
src/mkobi/api/deps.py-533-        # sit above the blanket arm below so a Redis degradation does not surface
src/mkobi/api/deps.py-534-        # as a mass 401 sign-out on every request.
...
src/mkobi/api/deps.py:540:    except Exception as e:
src/mkobi/api/deps.py-541-        logger.error("Error getting current user: %s", e, exc_info=True)
src/mkobi/api/deps.py-542-        raise AppException(
src/mkobi/api/deps.py-543-            code=ErrorCode.AUTHENTICATION_FAILED,
src/mkobi/api/deps.py-544-            detail="Authentication failed",
```

#### AUTZ-005 — [MEDIUM] A declared dashboard read receives no caller identity and applies no access rule

**Anchor:** `src/mkobi/services/dashboard_service.py::DashboardService.get_dashboard_by_name`
**Anchor:** `src/mkobi/interfaces/service_interfaces.py::IDashboardService.get_dashboard_by_name`
**Disambiguator:** `get_by_name`
**Checked:** static
**Why this band:** MEDIUM — the taxonomy's "a real defect whose only entry point is not currently
reachable": the method resolves a dashboard and returns its full detail with no owner or grant
comparison, but no route, worker or test calls it, so nothing is exposed today. Not graded CRITICAL
because it is unreachable; not graded LOW because it is a declared interface contract that the next
caller inherits, next to a sibling that does carry the caller.
**Problem:** `get_dashboard_by_name(name, db)` takes no acting identity, consults no access repository,
and returns `DashboardRead` with `permission=VIEW` — the same DTO the gated detail path returns
(configuration, layout, creator). Its sibling `get_dashboard(dashboard_id, user_id, db, user_role)`
exists precisely to consult the caller and raises `PermissionDeniedException` when there is no grant;
both are declared abstractly on the same interface, so the contract offers an accessible-by-name
variant of a resource that is otherwise authorised by identifier. `git grep` finds the two
declarations and no caller anywhere in `src/` or `tests/`, which is what places it in the MEDIUM band
rather than CRITICAL.
**Impact:** latent. Any future route, script or test that reaches for "get a dashboard by name" —
the obvious method name for a lookup — obtains an unauthenticated read of the dashboard's
configuration and layout, and the interface's presence is the invitation. Dashboard names are not
secret (a duplicate-name `409` reveals one exists).
**Root cause:** the interface was grown with a convenience lookup while the access decision was being
concentrated in `get_dashboard`; the two reads describe the same object under different input
contracts and only one carries the caller.
**Fix:** give `get_dashboard_by_name` the caller parameters and the same rule as `get_dashboard` (or
delegate to it), or remove the declaration from `IDashboardService` and the implementation — if the
name lookup is intended future-proofing, record the intended caller and its gate beside it.
**Verify:** new test needed: test_dashboard_by_name_requires_a_caller_identity
**Related:** AUTZ-001, AUTZ-003

**Evidence — `git grep -n "get_dashboard_by_name" src/`** *(supports: "declared and implemented, called from nowhere")*:
```text
src/mkobi/interfaces/service_interfaces.py:224:    async def get_dashboard_by_name(
src/mkobi/services/dashboard_service.py:243:    async def get_dashboard_by_name(
```

**Evidence — the signature beside the gated sibling** *(supports: "one read carries the caller, the other does not")*:
```text
src/mkobi/interfaces/service_interfaces.py:213:    async def get_dashboard(
src/mkobi/interfaces/service_interfaces.py-214-        self,
src/mkobi/interfaces/service_interfaces.py-215-        dashboard_id: UUID,
src/mkobi/interfaces/service_interfaces.py-216-        user_id: UUID,
...
src/mkobi/interfaces/service_interfaces.py:224:    async def get_dashboard_by_name(
src/mkobi/interfaces/service_interfaces.py-225-        self,
src/mkobi/interfaces/service_interfaces.py-226-        name: str,
src/mkobi/interfaces/service_interfaces.py-227-        db: AsyncSession,
```

#### AUTZ-006 — [LOW] Three error codes stand for one decision, and each surface picks its own

**Anchor:** `src/mkobi/api/deps.py::require_admin_role`
**Anchor:** `src/mkobi/api/routes/layouts.py::create_layout_endpoint`
**Anchor:** `src/mkobi/api/routes/admin.py::delete_user_admin_endpoint`
**Anchor:** `src/mkobi/api/routes/users.py::delete_user_endpoint`
**Anchor:** `docs/08-security/error-format.md::"ACCESS_DENIED"`
**Disambiguator:** `INSUFFICIENT_PERMISSIONS`
**Checked:** ran
**Why this band:** LOW — the taxonomy's "refusals recorded under a different convention on each
surface that produces them": the HTTP status is `403` in every case, so a client keyed on the status
code is unaffected; only a consumer keyed on the machine-readable `code` sees the divergence.
**Problem:** the vocabulary declares three codes for one refusal class and assigns none of them to a
decision. A caller lacking the global `admin` role receives `INSUFFICIENT_PERMISSIONS` from
`require_admin_role` (behind `POST /users/`, `GET /admin/users`, `GET /admin/logs/`, `GET
/health/detailed`) and `PERMISSION_DENIED` from the inline role test in the three layout write handlers,
for the same decision. The last-administrator deletion refusal is answered `ACCESS_DENIED` by
`DELETE /admin/users/{id}` and `PERMISSION_DENIED` by the deprecated `DELETE /users/{id}`, although
both reach `UserService.delete_user`. `error-format.md` lists all three with identical status and
title-style names, and one document cannot commit even to itself: the managed-query contract writes
`ACCESS_DENIED` / `PERMISSION_DENIED` for a single condition.
**Impact:** an integration (or an agent following the capability inventory) that maps `code` to a
remedy — "ask for the admin role" versus "ask for a grant" — cannot tell the two decisions apart, and
must special-case endpoints to do it. Nothing today depends on the distinction, which is why this is
LOW rather than a control failure.
**Root cause:** the three codes were added as a vocabulary without a rule for which decision each
denotes, and the role test is re-implemented inline in `layouts.py` instead of resolving
`require_admin_role`.
**Fix:** bind one code per decision in one place (global role → `INSUFFICIENT_PERMISSIONS`;
dashboard/ownership refusal → `PERMISSION_DENIED`; delete `ACCESS_DENIED` or bind it to a single named
class), install `require_admin_role` in the three layout write handlers in place of the inline test, and
align `delete_user_admin_endpoint` with `delete_user_endpoint` on the last-admin refusal.
**Verify:** new test needed: test_every_admin_decision_answers_one_error_code
**Related:** AUTZ-001, AUTZ-004

**Evidence — `uv run python` probe: every 403 code is the same status** *(supports: "the difference is only in the machine-readable code")*:
```text
PERMISSION_DENIED -> 403
INSUFFICIENT_PERMISSIONS -> 403
ACCESS_DENIED -> 403
```

**Evidence — `git grep -n "INSUFFICIENT_PERMISSIONS|ACCESS_DENIED|Only admins can" src/mkobi/api src/mkobi/utils/exceptions.py`** *(supports: "the same decision, two codes, decided by the caller's module")*:
```text
src/mkobi/api/deps.py:573:            code=ErrorCode.INSUFFICIENT_PERMISSIONS,
src/mkobi/api/deps.py:600:            code=ErrorCode.INSUFFICIENT_PERMISSIONS,
src/mkobi/api/routes/admin.py:141:            code=ErrorCode.ACCESS_DENIED,
src/mkobi/api/routes/layouts.py:93:            detail="Only admins can create layouts",
src/mkobi/api/routes/layouts.py:350:            detail="Only admins can update layouts",
src/mkobi/api/routes/layouts.py:446:            detail="Only admins can delete layouts",
src/mkobi/utils/exceptions.py:45:    ErrorCode.INSUFFICIENT_PERMISSIONS: HTTP_403_FORBIDDEN,
src/mkobi/utils/exceptions.py:46:    ErrorCode.ACCESS_DENIED: HTTP_403_FORBIDDEN,
src/mkobi/utils/exceptions.py:94:    ErrorCode.INSUFFICIENT_PERMISSIONS: "Insufficient permissions",
src/mkobi/utils/exceptions.py:95:    ErrorCode.ACCESS_DENIED: "Access denied",
```

#### AUTZ-007 — [LOW] Documented gate levels disagree with the gates the code installs

**Anchor:** `docs/08-security/access-control.md::"Admin role required"`
**Anchor:** `docs/02-dashboards/dashboard-configuration-api.md::"Admin only"`
**Anchor:** `src/mkobi/api/routes/dashboards_crud.py::delete_dashboard_endpoint`
**Anchor:** `src/mkobi/api/routes/graphs.py::delete_graph_endpoint`
**Anchor:** `src/mkobi/api/routes/graphs.py::create_graph_endpoint`
**Disambiguator:** `Admin role required`
**Checked:** static
**Why this band:** LOW — the taxonomy's own "documentation drift on a gate". The code implements one
coherent model (the one `access-control.md` states under Permission Model); three endpoint tables were
written to a different one.
**Problem:** three documented levels contradict the gates the routes resolve. `access-control.md`
writes, for `DELETE /api/v1/dashboards/:id`, "Admin only | Admin role required"; the route resolves
`require_dashboard_admin_access`, which admits any caller holding an `admin` grant on that dashboard
regardless of global role — a state the access-management endpoints exist to create. The
configuration contract writes "Admin only" for graph create/update/delete; `POST /graphs/`,
`PUT /graphs/{id}` and `DELETE /graphs/{id}` each resolve `check_dashboard_access(..., ADMIN)` inline,
so a non-admin dashboard-admin is admitted and a `403` never means "role" there. The same document
writes "Any authenticated user" for Get Layout Detail although, for a non-admin caller, the handler
requires a grant on a referencing dashboard and `404`s an unbound layout (AUTZ-002 owns the behaviour;
this finding owns the contract text that says otherwise). The inventory's `authenticated` gate column
for those operations
is a faithful projection of the dependency graph and is *not* the problem — the prose tables are.
**Impact:** a reader implementing against the documentation cannot tell who may delete a dashboard,
manage its access, or change its graphs: one table says the global role is required (and the code looks
broken when an editor with a dashboard grant succeeds), another says any authenticated user may read a
layout the code refuses. An access review conducted from these tables answers the wrong question.
**Root cause:** the gate is described by hand in three documents and derived from the dependency graph
in one machine-readable inventory; the two descriptions have no shared source, and only the inventory
is checked against the application.
**Fix:** correct the three tables to the resolved dependency — `dashboard:admin` for dashboard delete
and graph create/update/delete, `dashboard:view` (with the referencing-dashboard rule) for layout
detail — and state in `access-control.md` that a dashboard-level `admin` grant is what "owner" means,
since `created_by` confers nothing.
**Verify:** new test needed: test_documented_gate_matches_resolved_dependency
**Related:** AUTZ-002, AUTZ-003

**Evidence — `git grep -n "Admin role required" docs/08-security/access-control.md`** *(supports: "the doc requires the role; the route requires a grant")*:
```text
docs/08-security/access-control.md:122:| `POST /api/v1/dashboards/` | Admin only | Admin role required for creation; no resource-level check needed (new resource) |
docs/08-security/access-control.md:124:| `DELETE /api/v1/dashboards/:id` | Admin only | Admin role required; resource-level access check with admin bypass |
```

**Evidence — `git grep -n "Any authenticated user         |" docs/02-dashboards/dashboard-configuration-api.md`** *(supports: "the layout item's documented audience is wider than its gate")*:
```text
docs/02-dashboards/dashboard-configuration-api.md:35:| **Auth level** | Any authenticated user         |
docs/02-dashboards/dashboard-configuration-api.md:72:| **Auth level** | Any authenticated user         |
docs/02-dashboards/dashboard-configuration-api.md:178:| **Auth level** | Any authenticated user         |
```

## Distribution

| Severity | Count | IDs |
|---|---|---|
| CRITICAL | 0 | — |
| HIGH | 1 | AUTZ-001 |
| MEDIUM | 4 | AUTZ-002, AUTZ-003, AUTZ-004, AUTZ-005 |
| LOW | 2 | AUTZ-006, AUTZ-007 |

**By audit block:** block 1 (the two sources of authority) → AUTZ-003; the precedence itself (global
`admin` role short-circuits every per-dashboard grant) is decided in one place and is written down in
`access-control.md`, and the two level orderings that exist (`core/permissions.py::PERMISSION_LEVELS`
and the `levels` table inside `ManagedDashboardGuard.authorize`) agree for every reachable pair.
Block 2 (what the vocabulary can express; declared against installed guards) → AUTZ-006; of the five
declared guards, `require_admin_role` and `require_editor_role` are installed on the routes that need
them except in the three layout write handlers, whose inline `role != UserRole.ADMIN` test was measured
equivalent to `check_role` for the three-member enum; `check_dashboard_access` is re-used by six route
bodies rather than as a dependency, which the access sweep records as tracked debt. Block 3 (elevated
surfaces) → AUTZ-001, AUTZ-007; the package catalog is `AdminUser`-gated, package preview/apply
require the global role for creation and a dashboard `admin` grant for synchronisation, and
`/health/detailed` resolves `require_admin_role`. Block 4 (single-object paths) → AUTZ-002, AUTZ-005;
the user, dashboard, graph, upload-task, processing-config and batch paths all compare the caller
(user-or-admin, dashboard grant, or `batch.dashboard_id == dashboard_id`). Block 5 (list paths) →
AUTZ-002, AUTZ-003; every collection route carries `list_limit_query` bounds and every collection query
scopes by the caller's dashboard set or by `admin`, one call names one object or one dashboard (no
surface accepts a list of identifiers to mutate), and the multi-row deletions are dashboard-scoped.
Block 6 (mutation entry points with no acting identity) → AUTZ-001; `DashboardService.grant_access`,
`revoke_access`, `create_dashboard(owner_id)` and `UserService.delete_user` likewise receive no acting
identity and are safe only because each has exactly one gated caller — recorded here rather than filed
separately because no consequence is reachable today. Block 7 (account states) → no finding: `is_active`
and `force_password_change` are consulted by the single gate every protected route resolves, the
forced-change state is cleared by the reverse path (`AuthService.change_password`), and the
registration statuses are consulted by the approval and rejection paths. Block 8 (two resolutions of
one identity) → no finding beyond AUTZ-004: the gate and `POST /auth/refresh` agree on `is_active`,
agree that refresh is exempt from the forced-change gate, and each answers a revocation-store fault
with `503`; the gate's database fault is filed above. Block 9 (cross-aggregate reach) → AUTZ-002;
`GET /data/aggregated` scopes a supplied `graph_id` to the named dashboard and the managed query
re-verifies every runtime graph against `Graph.dashboard_id`, so no aggregate is reachable by another
aggregate's identifier. Block 10 (refusal disclosure) → AUTZ-006, AUTZ-007; the dashboard 403/404
dual signal is documented and deliberate, no refusal echoes a foreign identifier, and Admin versus
detailed-health refusals disclose no path or driver text. Block 11 (ambient credentials) → no finding:
one credential is attached without a script (the refresh cookie) and it is accepted on exactly one
surface; see Appendix C for what backs it.

## Cross-Finding Analysis

- **One decision, several homes.** AUTZ-001, AUTZ-003 and AUTZ-006 are three views of the same
  structural gap: the level an identity holds is re-derived at every site from whichever local value is
  at hand — a stored grant, a role column, a hardcoded constant, a route-local enum — and no single
  resolver states it. AUTZ-003 misreports it, AUTZ-006 names it inconsistently when refusing, and
  AUTZ-001 fails to consult it altogether when the level is the last one that can administer.
- **The set and the item disagree.** AUTZ-002 and AUTZ-003 both come from resolving a collection rule
  in one place and an item rule in another: layouts are authorised as a set by the collection and as
  one arbitrary member by the item, and dashboards report a level from the collection that the item and
  the update then contradict.
- **Documentation as the load-bearing artefact.** AUTZ-002 and AUTZ-007 both surfaced because a
  document asserted a gate the code does not install; AUTZ-001 surfaced because the code's own comment
  states the lockout rule that two sibling paths ignore.
- **The gate's error taxonomy is cause-blind.** AUTZ-004 (dependency fault answered as a credential
  verdict) and AUTZ-006 (one decision, three codes) are the two directions of the same weakness: the
  response shape is chosen by the raising site rather than by the class of the decision.

## Fix Order

- **Dependencies:** AUTZ-003 before AUTZ-007 — a single effective-permission resolver is what the
  corrected documentation tables can then quote, so the prose and the code are updated from one source
  rather than two. AUTZ-002 before AUTZ-007 — the layout item's gate must settle before its documented
  audience is rewritten. AUTZ-001 is independent of the rest and should land first regardless; AUTZ-004
  and AUTZ-006 are independent.
- **Merge candidates:** AUTZ-003 + AUTZ-006 (one resolver of the level, used both to report it and to
  name the refusal). AUTZ-002 + AUTZ-007 partially (both end in the same documentation correction for
  the layout item's audience; the behaviour change stays with AUTZ-002).
- **Conflicting evidence:** None. The list-scope behaviour of layouts (pinned by
  `tests/test_accessible_dashboard_filter.py::TestLayoutsListAccessScope`) and the item's single-parent
  resolution are both observable in the same tree and do not contradict each other — they are the two
  halves of AUTZ-002.
- **Cross-phase conflicts:** AUTZ-004 sits on the boundary the phase file draws at "this phase owning
  the per-request gate"; identity resolution itself and token issuance are phase 04's, and phase 04's
  report contains no finding on this gate's error taxonomy. AUTZ-007's corrections touch documents
  phase 10 owns for deployment posture (`access-control.md` is filed under `08-security` but describes
  the deployed admin bypass); only the gate description is filed here. The misclassification of a
  missing foreign key as `409`/`500` (graph create on an absent dashboard; `layout_id` or `user_id`
  that does not resolve) is recorded in Appendix C and deferred: it is the inbound-request and
  error-mapping contract, phase 07's.
- **Rollout risk:** AUTZ-001 — refusing the last administrator's demotion changes the response of two
  operations from `200` to `403`; the admin UI's role dropdown and the "deactivate" switch must show
  the refused state, and no shipped test asserts the current behaviour (the two `TestUpdateUserRole`
  success cases target other users). AUTZ-002 — admitting on any referencing dashboard can only widen
  admission to callers who already hold a grant on a dashboard that references the layout, but it does
  change a `403` to `200` for the shared-layout case; `test_get_layout_by_id` and
  `test_admin_role_caller_sees_every_layout_including_unbound` must stay green. AUTZ-003 — the
  `permission` value for administrators changes from `view`/`edit` to `admin`, which the SPA's
  `canEdit` test already accepts; any client filtering on `view` will start seeing those rows. AUTZ-004
  — a database fault becomes `503`, so the SPA's interceptor stops treating it as a session expiry and
  the retry path is exercised for the first time. AUTZ-005 — removing the interface method is a
  contract change for any out-of-tree implementer of `IDashboardService`. AUTZ-006 and AUTZ-007 — no
  behaviour change on the wire except corrected `code` values and document text.

## Appendices

### Appendix A — the gate probe used as evidence for AUTZ-004

```text
$ docker compose -p mkobi-test-playful-mountain-12c65f0a -f docker/docker-compose.test.yml \
    run --rm -T --no-deps test-app python -   # script below on stdin
import asyncio
from unittest.mock import AsyncMock, MagicMock
from sqlalchemy.exc import OperationalError
import mkobi.api.deps as deps
from mkobi.core.security import create_access_token
from mkobi.utils.exceptions import AppException

async def main():
    token = create_access_token({"user_id": "11111111-1111-1111-1111-111111111111",
                                 "email": "a@b.io", "role": "viewer"})
    deps.are_tokens_revoked = AsyncMock(return_value=False)
    auth = MagicMock()
    auth.get_user_by_id = AsyncMock(side_effect=OperationalError(
        "SELECT 1", None, Exception("connection refused")))
    request = MagicMock(); request.method = "GET"
    request.url.path = "/api/v1/dashboards/my"
    try:
        await deps.get_current_user_dependency(request=request, token=token, db=MagicMock(),
                                               redis_client=MagicMock(), auth_service=auth)
        print("NO EXCEPTION")
    except AppException as exc:
        print("gate answer for a database fault:",
              getattr(exc.code, "value", exc.code), "| status:", getattr(exc, "status_code", None))

asyncio.run(main())
```

```text
Error getting current user: (builtins.Exception) connection refused
[SQL: SELECT 1]
(Background on this error at: https://sqlalche.me/e/20/e3q8)
Traceback (most recent call last):
  File "/app/src/mkobi/api/deps.py", line 478, in get_current_user_dependency
    user = await auth_service.get_user_by_id(user_id, db)
sqlalchemy.exc.OperationalError: (builtins.Exception) connection refused
gate answer for a database fault: AUTHENTICATION_FAILED | status: 401
```
*(supports: "a database fault inside the gate is published as a credential verdict")*

### Appendix B — probes behind other claims

```text
$ uv run python -   # imports src/mkobi; no database, no network
PERMISSION_DENIED -> 403
INSUFFICIENT_PERMISSIONS -> 403
ACCESS_DENIED -> 403
DashboardPermission.ADMIN == UserRole.ADMIN : True
COOKIE_SAMESITE: strict | COOKIE_NAME: mkobi_refresh_token
```
*(supports: AUTZ-006 "the three codes are one status"; and the note in Appendix C that the two enums
share the literal `admin`, so a cross-type comparison would silently succeed)*

```text
$ uv run python -
check_role(editor,admin) False
inline role!=admin for editor: True
```
*(supports: "the inline layout role test and the shared `check_role` agree for the three-member enum",
the block-2 measurement behind AUTZ-006's "correct at the granularity it has")*

### Appendix C — limits of this report, and deferrals with owners

- **No endpoint-level reproduction for AUTZ-002, AUTZ-003, AUTZ-005.** The one-shot test image ran
  against a database with no schema (`relation "users" does not exist`), so no rows could be created
  without a pytest session; those three findings rest on the SQL statements and the service code. No
  pytest run was performed by this pass, and no claim above says otherwise.
- **Ambient credential (block 11), recorded as a verified limit, not a finding.** Exactly one
  credential is attached without a script: the `mkobi_refresh_token` cookie, `HttpOnly` +
  `Secure` + `SameSite=strict`, accepted on exactly one surface, `POST /api/v1/auth/refresh`, which
  rotates it and never revokes the presented token. Nothing on the server re-checks the request's
  origin, so the browser-side decision is the only control — and with `SameSite=strict` no cross-site
  request carries the cookie, while the response body is unreadable cross-origin. There is therefore no
  effect to report today; which attributes and origins are honoured per environment is phase 02's, and
  the transport tier is phase 10's.
- **Unreachable surfaces.** `/docs`, `/redoc` and `/openapi.json` are disabled in the production tier
  in `create_app`, and in the shipped topology nginx never forwards them (hand-over HO-4, phase 10's
  composition). This pass could not exercise the deployed composition, so no reachability claim is
  made beyond the code gate.
- **Deferred: reference-integrity refusal classification (phase 07).** `POST
  /dashboards/{id}/access` with a `user_id` that does not exist reaches `AccessRepository.grant_access`
  and fails the foreign key, which the route's blanket handler answers as `500 INTERNAL_ERROR`
  ("Access grant error"); `PUT /dashboards/{id}` with an unknown `layout_id` fails the same way, while
  `POST /dashboards/` and the graph creates classify the foreign-key violation as `409
  DUPLICATE_RESOURCE`. The documented error tables carry no arm for either. The mechanism is the
  inbound request form and the error-mapping contract (phase 07); nothing in it is an authorization
  decision, so it is recorded here and not filed.
- **Deferred: dead access-related code (phase 08).** `FilterService` (its three mutation paths gate
  through `ManagedDashboardGuard.authorize` / `global_mutation`), its `get_filter_service` DI factory,
  and the `idx_dashboards_created_by` index ("Resolve dashboards by creator", which nothing queries by)
  have no live caller; `created_by` is documented as conferring no access. Their purpose should be
  investigated before removal, and the index is phase 14's.




