---
phase: "12"
phase_name: "authorization"
id_prefix: "AUTZ"
mode: "problems-only"
report_status: "validated"
executor: "validator"
severity_taxonomy: ".kilo/commands/audit/phases/12-audit-authorization.md#severity-taxonomy"
code_ref: "d7ff8516"
---

# Audit Findings - Validation Report

## Summary

Seven audited findings (`AUTZ-001`-`AUTZ-007`) were re-derived from this tree (`d7ff8516`). All seven
are confirmed; six are confirmed in place and one (`AUTZ-001`) carries a recorded correction to a
supporting example, not to its defect. None is rejected, merged, re-graded, recorded as not
substantiated or left unsettled. Every anchor resolves except one secondary anchor on `AUTZ-001`.

The audit's own output carries four defects (`VAL-12-001`-`VAL-12-004`): a front-matter taxonomy path
that does not resolve, a `ran` finding with no `Repro` field, an anchor naming a module-level function
as a method, and two deferrals pointing at phases whose reports are already written out and do not
carry the deferred item. None changes a verdict.

This pass wrote no source, test, documentation, `.kilo`/`.agents`/`.codex` or raw-findings file.

## Scope

**Examined:** all 28 anchors and 7 disambiguators of `AUTZ-001`-`AUTZ-007`; `api/deps.py`
(`get_current_user_dependency`, `get_db_dependency`, `require_admin_role`, `require_editor_role`, the
three dashboard-access dependencies, `get_accessible_dashboard_ids`); `core/permissions.py`
(`ROLE_HIERARCHY`, `PERMISSION_LEVELS`, `check_role`, `check_dashboard_access`,
`_check_access_with_session`); `services/user_service.py` (`update_user_role`,
`update_user_active_status`, `delete_user`, `_check_admin_deletion_allowed`, `_validate_user_exists`);
`services/dashboard_service.py` (`get_dashboard`, `get_dashboard_by_name`, `get_user_dashboards`,
`update_dashboard`, `_dashboard_to_read`); `services/managed_dashboard_guard.py` (`authorize`,
`mutation`, `attachment`); `db/repositories/layout_repo.py`, `dashboard_repo.py`; `models/dashboard.py`,
`models/enums.py`, `db/models/user.py`; `api/routes/{layouts,dashboards_crud,graphs,admin,users}.py`;
`interfaces/service_interfaces.py`; `utils/exceptions.py`; the phase-12 severity taxonomy; the fifteen
raw sibling reports and the eleven validated reports already written; the three documents the input
cites; the access sweep in `tests/test_dashboard_scope_access_sweep.py`; `tests/conftest.py` fixtures.

**Tools:** static reading with `read`/`grep`; `git grep`, `git ls-files`, `git rev-parse`, PowerShell
`Select-String`, `Get-Content`. No pytest run and no database or container was started. An inline
`uv run python` re-run of the `AUTZ-004` probe was attempted and blocked before import by a missing
`libmagic` on this host (see Appendix C).

**Not verified:** endpoint-level reproduction of `AUTZ-002`, `AUTZ-003` and `AUTZ-005` (no schema was
loaded here and no test image was run; both rest on the SQL statements and the service code, as the
input itself labels them `static`); the `AUTZ-004` container probe was not re-executed; the deployed
composition, `/openapi.json` reachability and the nginx hand-over stay phase 10's; cookie attributes
and origins stay phase 02's; client-side guards stay phase 13's.

## Findings

| ID | Audited band | Disposition | Final band | Anchor resolved |
|---|---|---|---|---|
| AUTZ-001 | HIGH | confirmed (one supporting example corrected) | HIGH | yes (4/5) |
| AUTZ-002 | MEDIUM | confirmed | MEDIUM | yes (5/5) |
| AUTZ-003 | MEDIUM | confirmed | MEDIUM | yes (4/4) |
| AUTZ-004 | MEDIUM | confirmed (static) | MEDIUM | yes (2/2) |
| AUTZ-005 | MEDIUM | confirmed | MEDIUM | yes (2/2) |
| AUTZ-006 | LOW | confirmed | LOW | yes (5/5) |
| AUTZ-007 | LOW | confirmed | LOW | yes (5/5) |

### AUTZ-001 - [HIGH] - CONFIRMED (one supporting example corrected)

**Anchor:** `user_service.py::UserService.update_user_role`, `::UserService.update_user_active_status`,
`admin.py::update_user_role_admin_endpoint`, `::update_user_active_admin_endpoint` resolve;
`user_service.py::UserService._check_admin_deletion_allowed` does **not** resolve - that symbol is a
module-level function `_check_admin_deletion_allowed` at `user_service.py:72`, not a `UserService`
method (recorded as `VAL-12-003`). **Disambiguator:** `_validate_user_exists` occurs in the primary
anchor's body (line 256). **Checked:** static; re-derived here.

**Re-derived:** `update_user_role(user_id, role, db)` and `update_user_active_status(user_id,
is_active, db)` accept no acting identity, read no administrator set, and commit unconditionally; both
callers (`admin.py:93`, `users.py:250`) pass only the target id. `delete_user` is the only removal path
that consults a population: it calls `_check_admin_deletion_allowed` when the target is an admin. That
helper refuses only when `len(all_users) > 1 and len(admin_users) <= 1`. No constraint on the admin
count exists in `src/mkobi/db/models/user.py` (two indexes only: `idx_users_email`, `idx_users_role`).
Promotion is reachable only through `AdminUser`-gated routes (`users.py:250`, `admin.py:93`), so with
zero administrators no in-product path restores one. The self-targeted refusal the input cites exists
at `auth_service.py:495` ("Admin cannot reset own password").

**Band:** HIGH retained under phase 12's rubric - "a control that decides nothing where a decision is
required" and "a state one resolution refuses and the other admits" (delete refuses the zero-admin
state; demotion and deactivation create it). Not CRITICAL: no identity reaches another party's object.
Not MEDIUM: the effect is loss of the whole administration capability.

**Correction recorded:** the Problem's third example, "and so does demoting the one other
administrator", does not produce zero administrators - the caller remains an administrator. The two
self-targeted requests do, and they carry the finding. Also, `_check_admin_deletion_allowed`'s declared
scope ("all admins are deleted") is wider than what it examines: the `len(all_users) > 1` guard exempts
a single-user installation, where the sole administrator can still be deleted. The finding's comparison
("the same system refuses to delete the last one") holds only for a populated installation.

**Disposition:** confirmed; the fix names existing targets and is executable, but its self-demotion
clause must be corrected before implementation - see Fix Order, Correction 1.

### AUTZ-002 - [MEDIUM] - CONFIRMED

**Anchor:** `layouts.py::get_layout_endpoint` (line 258 calls `get_dashboard_id_for_layout`),
`layout_repo.py::LayoutRepository.get_dashboard_id_for_layout` (`select(Dashboard.id).where(...).limit(1)`,
no `order_by`), `layout_repo.py::LayoutRepository.get_layouts_by_dashboard_ids` (joins `Dashboard` and
filters `Dashboard.id.in_(dashboard_ids)`), `dashboard_service.py::DashboardService.update_dashboard`,
`docs/02-dashboards/dashboard-configuration-api.md::"They are reusable across dashboards"` (line 27) all
resolve. **Disambiguator:** `get_dashboard_id_for_layout` occurs in the primary anchor's body.
**Checked:** static; re-derived here.

**Re-derived:** the collection path passes the caller's resolved dashboard set to
`get_layouts_by_dashboard_ids`; the item path resolves exactly one parent through `LIMIT 1` and then
calls `check_dashboard_access` against that one parent. The parent row is selected without ordering or
caller constraint, so a layout bound to two dashboards admits or refuses by whichever row the planner
returns. `update_dashboard` authorises only the target dashboard (`guard.mutation(dashboard_id, EDIT)`)
and then calls `guard.attachment(data["layout_id"], db, layout=True)`, whose whole body rejects the
`pkg.` name prefix and does not check that the caller may reference the layout. `DashboardRead` carries
`layout: LayoutRead | None`, and `dashboard_repo.get` loads `layout` (`lazy="selectin"`), so an editor
who binds any existing layout id to their own dashboard reads that layout's definition back through
`GET /dashboards/{own_id}`. `docs/02-dashboards/dashboard-configuration-api.md:72` states "Any
authenticated user" for this item.

**Band:** MEDIUM retained - "a correctly granular gate that reads the wrong attribute, refusing a
legitimate subject". The added reach (a layout definition, never the aggregate data) is created by a
permitted `PUT` on the caller's own dashboard, and layouts carry no owner: the system's authorisation
unit for a layout is the set of referencing dashboards, so "not its own" has no referent for a layout.
Not HIGH: the grant that admits the caller is a real one on a referencing dashboard. Not LOW: a layout
shared by several dashboards is a supported state.

**Disposition:** confirmed. The primary fix names an existing helper (`get_dashboard_ids_for_layout`
already ships at `layout_repo.py:240`) and is executable. The second half of the fix - constrain
`layout_id` or declare binding-as-reference - is a policy choice, not a code defect to settle here; it
is a required decision, not an optional alternative (see Fix Order, Correction 3). The closing clause
("documented as reachable by 'Any authenticated user'") duplicates `AUTZ-007`'s ownership; see
Cross-Finding Analysis.

### AUTZ-003 - [MEDIUM] - CONFIRMED

**Anchor:** `dashboard_service.py::DashboardService.get_user_dashboards`,
`::DashboardService.get_dashboard`, `dashboards_crud.py::update_dashboard_endpoint` (line 389),
`models/dashboard.py::DashboardSummary.permission` all resolve. **Disambiguator:** `perm_value` occurs
in the summary loop (line 291). **Checked:** static; re-derived here.

**Re-derived:** all three routes pass the caller's role (`dashboards/my` and `GET /{id}` forward
`current_user.role`; `update_dashboard_endpoint` is gated by `require_dashboard_write_access`).
`get_dashboard` returns `_dashboard_to_read(..., DashboardPermission.ADMIN)` on the admin bypass;
`get_user_dashboards` receives `(dashboard, None)` for admin from `dashboard_repo.get_by_user` and
substitutes `VIEW` (line 291, with the comment quoted in the input); `update_dashboard_endpoint`
hardcodes `DashboardPermission.EDIT` and passes it into the service, whose fallback is also `VIEW`. For
one administrator and one dashboard the three surfaces therefore answer `view`, `admin`, `edit`. Editors
and viewers read their stored grant on all three, so only the elevated identity diverges.

**Band:** MEDIUM retained - "a description of a decision the code does not make". The field is
machine-readable and rule 18 makes an API-only consumer first-class. Not HIGH: no request is admitted or
refused by the value. `UnmanagedDashboardView.tsx:203` does read
`['edit', 'admin'].includes(dashboard.permission)`.

**Disposition:** confirmed; a single `_effective_permission` resolver and removal of the hardcoded
`EDIT` are executable and name existing symbols. No shipped backend test asserts `view` for an
administrator, so the change is test-neutral (see Rollout Safety).

### AUTZ-004 - [MEDIUM] - CONFIRMED (static)

**Anchor:** `deps.py::get_current_user_dependency`, `::get_db_dependency` resolve. **Disambiguator:**
`AUTHENTICATION_FAILED` occurs in the blanket arm (line 543). **Checked:** the input's `ran`, not
re-executed here; the mechanism was re-derived statically.

**Re-derived:** the whole body is inside one `try`. `auth_service.get_user_by_id(user_id, db)` runs at
line 478 on the request's session and catches nothing; `AuthService.get_user_by_id` performs
`user_repo.get` and re-raises. The arm order is `AppException` -> `AuthenticationError` ->
`RevocationStoreUnavailableError` (503) -> `Exception` (401 `AUTHENTICATION_FAILED`). A
`SQLAlchemyError` from the user read therefore lands in the blanket arm and is published with a
`WWW-Authenticate` challenge, exactly as the Redis arm's comment says must not happen for a dependency
outage. The input's pasted traceback points at `deps.py:478`, which matches the executing path.

**Band:** MEDIUM retained - an outage answered as a credential verdict; no privilege is granted or
denied incorrectly, but the misclassification is machine-visible and installation-wide.

**Disposition:** confirmed. The fix (a `SQLAlchemyError` arm above the blanket arm, answering
`SERVICE_UNAVAILABLE` as the Redis arm does) names an existing pattern and is executable. The input's
parenthetical about a connection-acquisition error from `get_db_dependency` is loose: that dependency
yields a lazily-connecting session, so the failure surfaces on the first statement inside the gate -
which is the filed case. Runtime reproduction was not repeated here (Appendix C).

### AUTZ-005 - [MEDIUM] - CONFIRMED

**Anchor:** `dashboard_service.py::DashboardService.get_dashboard_by_name` (line 243) and
`interfaces/service_interfaces.py::IDashboardService.get_dashboard_by_name` (line 224) resolve.
**Disambiguator:** `get_by_name` occurs in the implementation. **Checked:** static; re-derived here.

**Re-derived:** the method takes `(name, db)`, consults no access repository, and returns
`_dashboard_to_read(dashboard, db, DashboardPermission.VIEW)`, which injects the configuration and the
layout. Its sibling `get_dashboard(dashboard_id, user_id, db, user_role)` raises
`PermissionDeniedException` when no grant exists. `git grep -n "get_dashboard_by_name"` over `src`,
`tests` and `frontend` returns only the two declarations: no route, worker, test or client calls it.

**Band:** MEDIUM retained - "a real defect whose only entry point is not currently reachable". Not
CRITICAL because nothing calls it; not LOW because it is a live interface contract beside a gated
sibling.

**Disposition:** confirmed; both fix options (add the caller or remove the declaration) name existing
symbols. Removing it is a contract change for out-of-tree implementers, which the input states.

### AUTZ-006 - [LOW] - CONFIRMED

**Anchor:** `deps.py::require_admin_role` (line 573), `layouts.py::create_layout_endpoint` (line 93; the
same inline test recurs at 350 and 446), `admin.py::delete_user_admin_endpoint` (line 141),
`users.py::delete_user_endpoint` (line 366), `docs/08-security/error-format.md::"ACCESS_DENIED"`
(lines 132-134) all resolve. **Disambiguator:** `INSUFFICIENT_PERMISSIONS` occurs in the primary
anchor. **Checked:** the input's `ran`; re-derived statically here.

**Re-derived:** `require_admin_role` and `require_editor_role` answer `INSUFFICIENT_PERMISSIONS`; the
three layout write handlers answer `PERMISSION_DENIED` from an inline `role != UserRole.ADMIN` test;
both delete endpoints reach `UserService.delete_user` and its `ValueError`, and answer `ACCESS_DENIED`
(admin route) and `PERMISSION_DENIED` (deprecated route). `utils/exceptions.py` maps all three to 403;
`error-format.md` lists all three with identical status and title-style names.

**Band:** LOW retained - "refusals recorded under a different convention on each surface that produces
them". The HTTP status never diverges, so a status-keyed client is unaffected.

**Disposition:** confirmed; binding one code per decision and installing `require_admin_role` in the
three layout handlers are executable. The `ran` claim is unsupported in form by the input (no `Repro`
field) - recorded as `VAL-12-002`.

### AUTZ-007 - [LOW] - CONFIRMED

**Anchor:** `docs/08-security/access-control.md::"Admin role required"` (lines 122/124),
`docs/02-dashboards/dashboard-configuration-api.md::"Admin only"` (lines 86, 239, 282, 298),
`dashboards_crud.py::delete_dashboard_endpoint` (line 437), `graphs.py::delete_graph_endpoint`
(line 443), `graphs.py::create_graph_endpoint` (line 100) all resolve. **Disambiguator:** `Admin role
required` occurs in the cited table. **Checked:** static; re-derived here.

**Re-derived:** `delete_dashboard_endpoint` resolves `require_dashboard_admin_access`, which calls
`check_dashboard_access(..., ADMIN)`; that admits a caller holding a dashboard `admin` grant and
short-circuits only for the global `admin` role, so the documented "Admin role required" is false for a
non-admin dashboard-admin. `POST/PUT/DELETE /graphs/` each resolve `check_dashboard_access(...,
DashboardPermission.ADMIN)` inline (lines 100-104, 348-352, 443-447), so "Admin only" is likewise wider
than the gate. `docs/02-dashboards/dashboard-configuration-api.md:72` says "Any authenticated user" for
Get Layout Detail while the handler requires a grant and 404s an unbound layout. By contrast
`POST /api/v1/dashboards/` does resolve `AdminUser` (`dashboards_crud.py:121`), so the table row the
input does not contest is correct.

**Band:** LOW retained - "documentation drift on a gate". The code implements one coherent model.

**Disposition:** confirmed; correcting the three tables names the resolved dependencies and is
executable. Only the documentation moves - `AUTZ-002` owns the behaviour of the layout item.

## Distribution

| Severity | Audited | Confirmed in place | Confirmed with adjustment | Re-graded | Merged | Rejected | Not substantiated | Unsettled |
|---|---|---|---|---|---|---|---|---|
| CRITICAL | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| HIGH | 1 | 0 | 1 (`AUTZ-001`) | 0 | 0 | 0 | 0 | 0 |
| MEDIUM | 4 | 4 | 0 | 0 | 0 | 0 | 0 | 0 |
| LOW | 2 | 2 | 0 | 0 | 0 | 0 | 0 | 0 |
| **Total** | **7** | **6** | **1** | **0** | **0** | **0** | **0** | **0** |

After adjudication the actionable bands are unchanged: HIGH 1 (`AUTZ-001`), MEDIUM 4
(`AUTZ-002`-`AUTZ-005`), LOW 2 (`AUTZ-006`, `AUTZ-007`). Validation-level findings are counted
separately below and are never interleaved with these bands.

## Validation-Level Findings

### VAL-12-001 - [LOW] The front-matter `severity_taxonomy` path does not resolve

**Observation:** the input sets `severity_taxonomy:
".codex/audit-phases.md12-audit-authorization.md#severity-taxonomy"`. No `.codex/audit-phases.md` file
exists anywhere in this checkpoint (`.codex` holds `config.toml`, `agent-permissions.md`, `agents/` and
`templates/`), and no file whose name begins `audit-phases.md12` exists in the tree. The phase-12
taxonomy of record lives at `.kilo/commands/audit/phases/12-audit-authorization.md#severity-taxonomy`.
The value reproduces the shared template's own placeholder pattern verbatim
(`.codex/audit-phases.md{NN}-audit-{phase-name}.md`), so the defect is inherited from the controlled
artefact, not invented by the phase-12 pass.

**Band:** LOW - template metadata that does not resolve; no verdict depends on it, and every band above
was re-derived against the resolving phase file.

**Disposition:** recorded, not repaired (the template and the raw report are not edited from this run).
This validated report sets the field to the resolving path.

### VAL-12-002 - [LOW] `AUTZ-006` is marked `ran` and carries no `Repro` field

**Observation:** the template requires "**Repro:** required for `ran`, permitted for `static`, omitted
for `not-checked`". `AUTZ-006` declares `**Checked:** ran` and carries no `Repro` field; its support is
a three-line `uv run python` classification pasted under Evidence (`PERMISSION_DENIED -> 403`, ...),
which is an observed result without numbered steps, exact input or exact observed response. `AUTZ-004`
is the other `ran` finding and does carry a `Repro`. The claim itself reproduces statically
(`exceptions.py` lines 44-46).

**Band:** LOW - a template-mandated field omitted on one finding; the observation is real and the
defect it supports is confirmed.

**Related omission, same artefact:** the template's Summary rule is "2-4 non-technical sentences ...
No mechanism, no file names". The input's Summary is four sentences and names no file, but each sentence
describes a mechanism ("a level reported back to callers that the server does not actually apply", "an
outage answered as a sign-in failure", "one declared dashboard read that receives no caller identity").
Recorded with this item rather than as a separate identifier: both are conformance defects of the same
report against the same template.

**Disposition:** recorded, not repaired. A future run should treat the classification as `static` or
give it a numbered repro, and keep the Summary at the business consequence.

### VAL-12-003 - [LOW] An anchor names a module-level function as a `UserService` method

**Observation:** `AUTZ-001` lists `src/mkobi/services/user_service.py::UserService._check_admin_deletion_allowed`
as an anchor. The symbol is declared at module scope (`user_service.py:72`, no indent) and is called as
`await _check_admin_deletion_allowed(db, self.user_repo)` (line 344); it is not a member of
`UserService`, so the anchor does not resolve as written. The correct form is
`user_service.py::_check_admin_deletion_allowed`. The finding's primary anchor resolves and the
disambiguator sits inside it, so the verdict is unaffected. In the same finding's prose, the path
`db/models/user.py` omits the `src/mkobi/` prefix (the file is `src/mkobi/db/models/user.py`); it is not
an `Anchor:` field.

**Band:** LOW - anchor drift with no remediation consequence; the primary anchor and the claim both
hold.

**Disposition:** recorded, not repaired.

### VAL-12-004 - [MEDIUM] Two deferrals point at reports already written out that do not carry the item

**Observation:** the input records two deferrals with owners and files neither. (1) "Deferred:
reference-integrity refusal classification (phase 07)" - `POST /dashboards/{id}/access` with an unknown
`user_id` and `PUT /dashboards/{id}` with an unknown `layout_id` answered `500`, against `409
DUPLICATE_RESOURCE` on the graph creates. (2) "Deferred: dead access-related code (phase 08)" -
`FilterService`, its `get_filter_service` DI factory and `idx_dashboards_created_by`. Phase 07's and
phase 08's reports are already validated (`.ai/audit/99-validation/07-*.md`, `08-*.md`), and neither
report contains the deferred item: `08-code-quality/findings.md` has no `FilterService`, `get_filter_service`
or `created_by` occurrence, and `07-external-boundary/findings.md` has no foreign-key/`409`
classification. `FilterService` in fact has no live caller (only the factory at `deps.py:819` and the
interface), and `idx_dashboards_created_by` is queried by nothing. The third deferral (the index, to
phase 14) targets a report that is not yet validated and can still absorb it.

**Band:** MEDIUM - the disposition is invisible to a reader who consumes the per-phase reports: two real
items are recorded in a report that no later phase will revise, so the reader must re-home them before
acting. Not HIGH: nothing is approved wrongly and no raw finding is suppressed - the input names both
items and their owners.

**Disposition:** recorded as an owner gap. Phase 99 does not audit the system and files no replacement
content finding; the follow-up is to carry both items into a live owner (a new phase-07/08 follow-up or
the remediation roadmap) before the set is declared complete.

## Rejected and Merged Findings

**Rejected:** none. Each of the seven claims was re-derived from the executing path and reproduced.

**Merged:** none upheld. The input proposes `AUTZ-003 + AUTZ-006` as a merge; they are adjacent, not one
root cause. `AUTZ-003` misreports a value that three surfaces derive independently; `AUTZ-006` is the
vocabulary of refusals, decided at five raising sites. A single resolver of the level would not remove
the code divergence by itself, and binding one error code per decision would not correct the reported
permission. They stay separate with a cross-reference. The input's "`AUTZ-002 + AUTZ-007` partially" is
a cross-reference: the behaviour change is `AUTZ-002`'s and the document text is `AUTZ-007`'s.

## Cross-Finding Analysis

- **Namespace ruling (block 7).** Phase 12 declares `AUTZ-` in its own Report Output
  (`.kilo/commands/audit/phases/12-audit-authorization.md:161`). The raw report mints `AUTZ-001`-
  `AUTZ-007`. In-source markers: none - `git grep -n "AUTZ-"` returns only the template's illustrative
  `**Related:** QLT-004, AUTZ-002` line and the phase file's own declaration, so no marker is
  load-bearing provenance to migrate. The compound form is the front-matter phase value `12` paired with
  `AUTZ`; the template enumerates no prefixes. No sibling report uses an `AUTZ-` identifier. **Ruling:**
  the pass reuses the declared namespace and mints no second one; starting at `001` is correct because
  nothing occupies the range. The template's `AUTZ-002` example is not a finding and must not be read as
  a collision by a future `git grep`-based check; the input scoped its check to `.ai`, `docs`, `src`,
  `tests`, which is why it did not see the template.
- **Cross-phase ownership (block 6).** Compared against the fifteen raw sibling reports and the eleven
  validated reports. `AUTZ-004` and phase 04's scope both name the gate in `api/deps.py`, but phase 04
  files no finding on the gate's error classification (`AUTH-013` is the logout revocation writes) - a
  cross-reference, and the phase-12 scope boundary claims the per-request gate, so no ownership
  conflict. `AUTZ-004` and phase 03's finding anchored at `deps.py::get_current_user_dependency` share an
  anchor and nothing else (idle-in-transaction connection lifetime vs. error class); they should be
  verified together because both edit the same function body, but they are two findings. `AUTZ-003`'s
  and `AUTZ-004`'s Impact statements describe client behaviour that phase 13 owns (`loadIdentity` token
  clearing, the 401 refresh interceptor) - cross-references, not duplicates. `AUTZ-002`'s binding reach
  is adjacent to phase 14's layout foreign key and phase 06's storage ownership; distinct. No two phases
  reach opposite conclusions about one subject. The two deferrals to already-written-out phases are the
  separate defect `VAL-12-004`.
- **Shared angles (block 11).** Phase 99 defines the vacuous-control angle and the cross-resource
  side-effect angle. Phase 12 binds neither by name and claims neither; it *applies* the vacuous-control
  angle to `_check_admin_deletion_allowed` (see `AUTZ-001`) and to the five declared guards without
  declaring ownership, which is not the "claimed by a phase that does not bind it" defect. The
  cross-resource angle has a live instance in `AUTZ-002` (a dashboard -> layout reference whose real
  unit of atomicity is the referencing set, not the single parent), but the input does not name it and
  the live instance is phase 12's to own. No angle is cited with no definition anywhere in the set; no
  angle is bound by two phases in words asking different questions.
- **Template conformance (block 8).** All seven front-matter fields are present. Six are honest
  (`phase` `12`, `phase_name`, `id_prefix` `AUTZ`, `mode`, `report_status` `draft`, `code_ref` matching
  HEAD `d7ff8516`); `severity_taxonomy` does not resolve (`VAL-12-001`). Across the seven findings, 76 of
  77 per-finding field slots are present; `AUTZ-006` omits `Repro` while declaring `ran`
  (`VAL-12-002`). No field is renamed. The zone rule is not applicable: the template in force carries no
  `Zone` field - that contract drift is already recorded as `VAL-11-010` and is not re-filed. The
  empty-state string is not applicable. Anchor rule: `path::Symbol` or `path::"exact token"`, no `Anchor:`
  field carries a line number, 27/28 resolve (`VAL-12-003`). Required sections (Summary, Scope, Findings,
  Fix Order, Appendices) are present; the input's extra Distribution and Cross-Finding Analysis sections
  are additive. The Summary's mechanism sentences are recorded under `VAL-12-002`.
- **Grade against the rubric (block 3).** All seven bands reproduce against phase 12's taxonomy; no
  re-grade is applied. `AUTZ-001` HIGH ("a control that decides nothing where a decision is required"),
  the four MEDIUMs match "a correctly granular gate that reads the wrong attribute", "a description of a
  decision the code does not make", an outage answered as a credential verdict, and "a real defect whose
  only entry point is not currently reachable"; the two LOWs match "refusals recorded under a different
  convention on each surface" and "documentation drift on a gate". `AUTZ-002`'s layout-definition reach
  is the one place a CRITICAL reading is arguable; it is correctly MEDIUM because layouts have no owner,
  the system's authorisation unit for a layout is its referencing set, and the reaching call is a
  permitted write on the caller's own dashboard. No band is empty.
- **Input rests on its declared blocks (block 9).** Every finding maps to a named block: `AUTZ-001`
  (3, 6), `AUTZ-002` (4, 5, 9), `AUTZ-003` (1, 5), `AUTZ-004` (8, 10), `AUTZ-005` (4), `AUTZ-006`
  (2, 10), `AUTZ-007` (3, 10). All findings rest on their own evidence fields; none arrived from an
  angle the declared blocks never name. Block 2's "declared but never installed" question is answered by
  measurement (the inline layout role test is equivalent to `check_role` for the three-member enum) and
  correctly not filed - block 2 excludes "a gate correct at the granularity it has".
- **Seam check (block 6, owned by phase 99).** One anchor sits outside the input's declared Scope
  paragraph: `src/mkobi/interfaces/service_interfaces.py` (the secondary anchor of `AUTZ-005`). The
  Scope enumerates the services but not the interfaces package. The finding's subject is inside the
  Scope; only the anchor's location is not. Recorded as a LOW seam note; the verdict is unaffected. All
  other anchors fall inside the named routes, services, repositories, models and documents.

## Fix Order and Roadmap

The input's order is executable. Four corrections must be attached before implementation.

- **Dependencies:** `AUTZ-001` first and independent of the rest, as filed. `AUTZ-003` and `AUTZ-002`
  before `AUTZ-007` is a *sequencing* preference, not a build dependency: the corrected tables quote the
  resolved behaviour, so correcting them after the two behaviour/fact fixes avoids editing the same
  rows twice. `AUTZ-004` and `AUTZ-006` are independent.
- **Correction 1 - `AUTZ-001` must not refuse self-targeting as such.** The Fix says "refuse a
  self-demotion/self-deactivation on the same rule the reset path already applies". `AuthService.reset_password_admin`
  refuses *any* self-reset; applying that rule to role and `is_active` would forbid a legitimate
  handover (an administrator demoting themselves while another administrator remains) and is wider than
  the defect. The decision the sibling delete path implements is "never leave zero administrators"; the
  rule must be that, keyed on the post-transition administrator count, not on whether the target is the
  caller.
- **Correction 2 - extract the administrator read, not the delete rule.** `_check_admin_deletion_allowed`
  refuses only when `len(all_users) > 1 and len(admin_users) <= 1`. Reusing it verbatim would leave a
  single-user installation (one administrator, no other rows) able to demote or deactivate its only
  administrator, and would couple role changes to the total-user count. The shared helper must read the
  locked administrator set (`get_admins_for_update`, already used) and decide on that set alone.
- **Correction 3 - `AUTZ-002`'s layout-binding policy is a decision, not an alternative.** The Fix offers
  "constrain `layout_id` ... or state that binding is an act of reference". Whichever is chosen must be
  recorded, because the two produce different contracts. Empirically the constraint is cheap to scope:
  `dashboard_package_service.py:296-297` writes `layout_id` through `dashboard_repo.update`, not through
  `DashboardService.update_dashboard`, so package apply is unaffected; and `create_dashboard` (the only
  other `guard.attachment` caller for layouts) is `AdminUser`-gated, whose admins read every layout
  anyway. The same `guard.attachment` pattern binds filters in `dashboards_filters.py`; a "binding grants
  read" ruling must be stated for filters too, or the asymmetry will be rediscovered. (Not filed as a
  finding here - that is phase 12's block 4/9 remit, not phase 99's.)
- **Correction 4 - do not merge `AUTZ-003` and `AUTZ-006`.** See Rejected and Merged Findings.
- **Merge candidates:** `AUTZ-001` alone. No other two findings share a root cause.
- **Conflicting evidence:** none. The list-scope test (`TestLayoutsListAccessScope`) and the item's
  single-parent resolution are the two halves of `AUTZ-002`, not a contradiction.
- **Cross-phase conflicts:** none; see Cross-Finding Analysis.

## Rollout Safety

| Finding | What the fix disturbs | What must stay green |
|---|---|---|
| AUTZ-001 | two operations change `200` -> `403` for the last administrator; the admin UI role dropdown and the deactivate switch must render the refusal (the "Deleting the last admin" row at `docs/04-admin/admin-api.md:206` is the documented precedent); the demotion rule must use the post-transition admin count, not self-targeting | no shipped test asserts self/last-admin demotion (`tests/test_admin_user_management.py::TestUpdateUserRole` success cases target `target_user.id`); `tests/test_user_service.py` update-role commit cases |
| AUTZ-002 | a shared layout's `403` becomes `200` for a caller granted on any referencing dashboard; if the binding is constrained, `PUT /dashboards/{id}` starts refusing previously accepted `layout_id` values | `tests/test_layouts.py::{test_get_layout_by_id,test_get_layout_requires_dashboard_access,test_get_layout_orphaned_returns_404,test_get_layout_with_dashboard_access,test_get_layout_admin_can_access_any}`; `tests/test_accessible_dashboard_filter.py::TestLayoutsListAccessScope::test_admin_role_caller_sees_every_layout_including_unbound`; no test binds one layout to two dashboards |
| AUTZ-003 | administrator list rows change `view` -> `admin`; the update response `edit` -> `admin` | `UnmanagedDashboardView` `canEdit` already accepts `admin`; `formSchemas` enum already allows `admin`; no backend test asserts `view` for an administrator |
| AUTZ-004 | a database fault becomes `503`; the SPA interceptor stops treating it as a session expiry and the refresh path runs for the first time | the gate's `401` tests for genuine credential failures; phase 13's `loadIdentity` token-clearing behaviour consumes the change |
| AUTZ-005 | removing the method is a contract change; adding the caller changes the signature | no caller exists, so no shipped test breaks; out-of-tree implementers of `IDashboardService` are the risk |
| AUTZ-006 | `code` values change on the three layout writes and on the admin delete | `403` status unchanged; no shipped test asserts a `code` on those routes (re-verified: none in `tests/test_layouts.py`) |
| AUTZ-007 | document text only | none |

## Appendices

### Appendix A - Coverage ledger

| Block | What was re-derived | Items reached |
|---|---|---|
| 1. Claim re-derived from the executing path | every finding at its anchor, after drift; asserted causes tested separately | 7 findings, 28 anchors: 27 resolve, 1 does not (`AUTZ-001` secondary, `VAL-12-003`); 0 findings refuted |
| 2. Vacuous-control angle and bindings | existence / declared scope / what was examined, per control a claim leans on | 5 declared guards, `_check_admin_deletion_allowed`, the Redis `503` arm, the access sweep test (`tests/test_dashboard_scope_access_sweep.py`). No finding leans on a check that ran green over zero items. One scope-within-a-control defect recorded under `AUTZ-001` (the delete guard exempts a single-user installation). |
| 3. Grade against phase 12's rubric | band per finding against the phase file's taxonomy | 7/7 reproduce; 0 re-grades; 0 empty bands populated |
| 4. Which side moves: code or documentation | load-bearing artefact per finding | 5 code-load-bearing; 1 documentation (`AUTZ-007`); 1 mixed (`AUTZ-002`'s doc clause owned by `AUTZ-007`). 0 dead-code labels to test against the specification corpus. |
| 5. Recommendation carryability | target resolved, dependencies, what fixing breaks, order | 7/7 name resolvable targets (`get_dashboard_ids_for_layout` already exists); 1 needs correction (`AUTZ-001`); 1 needs a policy decision (`AUTZ-002`) |
| 6. Cross-phase conflict, ownership, seam | rival claims across the set; findings outside the input's own Scope | 16 raw + 11 validated sibling reports; 3 deferrals (2 to already-written-out phases, `VAL-12-004`); 1 anchor outside the Scope paragraph (interfaces module); 0 conflicting conclusions |
| 7. Finding-ID namespace | declared, minted, in-source markers, compound form, reuse | 1 prefix (`AUTZ-`); 7 minted; 0 in-source markers; 1 template example; no reuse across phases |
| 8. Shared template as controlled artefact | front matter, per-finding fields, zone rule, empty state, sections | 7 front-matter fields (1 non-resolving); 76/77 per-finding slots; zone rule not applicable; empty state not applicable; required sections present |
| 9. Input rests on its declared blocks | support class per finding; any unnamed angle | 7/7 rest on declared blocks and their own evidence fields; 0 unnamed angles |
| 10. Validated report as artefact | one disposition per finding, tally agreement, identifiers preserved | 7 dispositions; 6 in place + 1 adjusted = 7; no identifier renumbered |
| 11. Shared angles | definitions, bindings, wording drift | 2 angles defined by phase 99; phase 12 binds neither and claims neither; 0 angle defects |

**Unsettled claims:** none. Every finding carries a verdict.

### Appendix B - Commands and outputs used

```text
$ git rev-parse --short HEAD
d7ff8516                        # matches the raw report's code_ref

$ git grep -n "AUTZ-"
.codex/templates/audit-findings.md:72:**Related:** QLT-004, AUTZ-002      # illustrative template line
.kilo/commands/audit/phases/12-audit-authorization.md:161:- Finding-ID prefix: `AUTZ-`

$ git grep -n "get_dashboard_by_name"
src/mkobi/interfaces/service_interfaces.py:224:    async def get_dashboard_by_name(
src/mkobi/services/dashboard_service.py:243:    async def get_dashboard_by_name(
                                # two declarations, no caller in src/, tests/ or frontend/

$ git grep -n "check_dashboard_access(" -- src/mkobi/api/routes
data.py:178 | graphs.py:100,259,348,443 | layouts.py:268     # six route bodies, as the input states
```
*(supports: the namespace ruling, `AUTZ-005`'s "called from nowhere", and the block-2 count)*

```text
src/mkobi/services/user_service.py:72:[async def _check_admin_deletion_allowed(]   # module scope, no indent
src/mkobi/services/user_service.py:344:            await _check_admin_deletion_allowed(db, self.user_repo)
src/mkobi/services/user_service.py:232:    async def update_user_role(
src/mkobi/services/user_service.py:276:    async def update_user_active_status(
src/mkobi/services/user_service.py:317:    async def delete_user(self, user_id: UUID, db: AsyncSession) -> bool:
```
*(supports: `AUTZ-001`'s three paths and one guard, and `VAL-12-003`'s anchor defect)*

```text
src/mkobi/api/deps.py:531:    except RevocationStoreUnavailableError as e:
src/mkobi/api/deps.py:540:    except Exception as e:
src/mkobi/api/deps.py:543:            code=ErrorCode.AUTHENTICATION_FAILED,
src/mkobi/services/auth_service.py:495:            raise ValueError("Admin cannot reset own password")
src/mkobi/db/models/user.py:30:        Index("idx_users_email", "email", unique=True),
src/mkobi/db/models/user.py:31:        Index("idx_users_role", "role"),
```
*(supports: `AUTZ-004`'s arm order, the cited self-refusal, and the two-index / no-constraint claim)*

### Appendix C - Residual limits

- **`AUTZ-004` was not re-executed.** The input's probe needs the Linux test image (`magic`/libmagic).
  On this host `uv run python -` fails at import (`libmagic. Check your installation`), before any gate
  code runs. The mapping is nonetheless established from the executing path: `get_user_by_id` has no
  `except`, the body is one `try`, and the blanket arm maps `Exception` to `AUTHENTICATION_FAILED`
  (401). The input's pasted traceback (`deps.py:478`) matches the same line in this tree.
- **`AUTZ-002`, `AUTZ-003`, `AUTZ-005` were not reproduced over HTTP.** No schema was loaded and no
  test image was run. All three are re-derived from the SQL statements and the service code, which is
  the same limit the input states.
- **The access sweep was read, not executed.** Its module docstring and census were inspected; the
  `processing_configs` operations now resolve the shared `Depends` gates, so the sweep's "expected red
  before TC-1b" note is stale prose, not a live failure. Whether the suite is green is phase 09's
  question and was not measured here.
- **Deployed composition, origins, cookies and client guards** were not exercised; they belong to
  phases 10, 02 and 13, as the input states.
- **No file was modified** except this validated report: no source, test, documentation, `.kilo`,
  `.agents`, `.codex` file, and not the raw findings report.




