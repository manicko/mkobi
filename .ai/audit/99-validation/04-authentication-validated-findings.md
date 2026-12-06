---
phase: "04"
phase_name: "authentication"
id_prefix: "AUTH"
mode: "problems-only"
report_status: "validated"
executor: "validator"
severity_taxonomy: ".kilo/commands/audit/phases/04-audit-authentication.md#severity-taxonomy"
code_ref: "d7ff8516"
---

# Audit Findings — Validation Report

## Summary

Seven audited findings; all seven were re-derived from the executing paths in this tree and
confirmed. None was rejected, re-typed, merged away or re-graded. Two carry a recorded
adjustment: `AUTH-007`'s asserted root cause and its secondary remediation clause are
corrected, and `AUTH-013`'s comparison to "the two admin writers" is corrected (those writers
answer `500` with a partial-state message, not `503`). One runtime claim was re-executed: the
reactivation and retrieval selection re-runs green and reproduces the audited output. Six
audit-output defects are recorded separately under `VAL-04-…`: two unresolvable pointers, one
partially unreproducible identifier-provenance note, one factually wrong remediation
alternative, one recommendation that offers two live directions with no chosen one, one
disambiguator-gate ambiguity, and the stale code comment the `AUTH-013` re-derivation exposed.
The highest band remains `AUTH-007` (HIGH): reactivation deletes the withdrawal marker and
re-admits every credential issued before the suspension.

## Scope

**Examined:** `AUTH-007`–`AUTH-013`; every primary and secondary anchor and each primary
anchor's disambiguator; each `Checked:`/`Repro:`/evidence fence; each band against
`.kilo/commands/audit/phases/04-audit-authentication.md`; each `Fix:` and `Verify:` target;
the `AUTH-` namespace and the in-tree `AUTH-00x` markers; the report's front matter and
per-finding fields against `.codex/templates/audit-findings.md`; the phase file's own Report
Output contract; and the seams against the sibling reports under `.ai/audit/`. Files read on
the executing paths: `src/mkobi/api/routes/admin.py`, `api/routes/auth.py`,
`services/auth_service.py`, `core/security.py`, `db/repositories/user_repo.py`,
`db/repositories/registration_request_repo.py`, `db/models/user.py`, `db/starter.py`,
`models/auth.py`, `config.py`, `core/logging_config.py`, `utils/exceptions.py`,
`docker/nginx/nginx.conf.template`, `Makefile.ps1`, `tests/conftest.py`,
`tests/test_admin_user_management.py`, `tests/api/test_temp_password_retrieval.py`,
`docs/01-auth/auth-api.md`, `docs/04-admin/admin-api.md`, `docs/06-backend/architecture.md`,
`docs/08-security/security-overview.md`, `docs/11-guides/{docker,worktree-development}.md`,
`docs/99-reference/run-guide.md`, `docs/90-adr/adr-004-cookie-refresh-tokens.md`,
`docs/SPEC.md`.

**Tools:** static reading with `read`/`rg`; `uv run python` probes against the shipped request
models and token factory; `.\Makefile.ps1 test-select` (Docker test tier) for the audited
selection; `git ls-files --error-unmatch` for the path gate; `git rev-parse` for the tree.

**Not verified:** no live nginx access log and no induced Redis outage were exercised — the
test tier substitutes an in-process `MockRedis` for the revocation, rate-limit and
temp-password stores (`tests/conftest.py::_auto_mock_redis`), so the store-fault conclusions
remain static proofs. `POST /auth/login/form` was not exercised over HTTP; its acceptance of a
non-address identity follows from `OAuth2PasswordRequestForm.username` being a plain `str`
reaching the same `_handle_login`. The previous phase-04 validated report is not present in the
working tree, so the `AUTH-001`…`AUTH-006` provenance is reproduced only from `docs/` (see
`VAL-04-006`). The production `FORWARDED_ALLOW_IPS` subnet was not observed.

## Distribution

| Severity | Audited | Confirmed | Rejected | Adjusted |
|---|---|---|---|---|
| CRITICAL | 0 | 0 | 0 | 0 |
| HIGH | 1 | 1 | 0 | 1 |
| MEDIUM | 5 | 5 | 0 | 0 |
| LOW | 1 | 1 | 0 | 1 |
| **Total** | **7** | **7** | **0** | **2** |

`Adjusted` is a subset of `Confirmed`: the defect and its band stand, and one sub-claim is
corrected in place. No severity band was re-graded. Validation-level findings are counted
separately in the `VAL-04-` section and never in this table.

## Findings

| ID | Audited band | Disposition | Anchor resolved | Re-derived by |
|---|---|---|---|---|
| AUTH-007 | HIGH | confirmed (cause + secondary remediation adjusted) | yes | static + re-run selection |
| AUTH-008 | MEDIUM | confirmed | yes | static + model probe |
| AUTH-009 | MEDIUM | confirmed | yes | static + model probe |
| AUTH-010 | MEDIUM | confirmed | yes | static + factory probe |
| AUTH-011 | MEDIUM | confirmed | yes | static (edge not exercised) |
| AUTH-012 | MEDIUM | confirmed | yes | static |
| AUTH-013 | LOW | confirmed (comparison adjusted) | yes | static |

### AUTH-007 — [HIGH] — CONFIRMED (cause and secondary remediation adjusted)

**Anchor:** `src/mkobi/api/routes/admin.py::update_user_active_admin_endpoint` — resolves
(definition at line 160; reactivation branch at 214–240 calls `clear_user_tokens_revocation`).
Secondaries `core/security.py::clear_user_tokens_revocation` (line 708) and the two documentation
tokens resolve; the test anchor resolves to `TestReactivateUser`. Disambiguator
`clear_user_tokens_revocation` occurs inside the primary endpoint body (line 222).
**Checked:** ran (re-executed; Appendix C).
**Problem re-derived:** deactivation writes `user_tokens_revoked:{user_id}` with an epoch-ms
value (`security.py::revoke_all_user_tokens`, line 685–695); the same endpoint's `else` branch
deletes that key on reactivation (`security.py` line 728–729). Both readers then find no marker:
the protected gate (`api/deps.py` line 463 via `are_tokens_revoked`) and `POST /auth/refresh`
(`api/routes/auth.py` line 503). A credential issued before the deactivation is therefore
admissible again on both gates. The helper's only importer is `admin.py` line 34.
**Repro re-derived:** the shipped test logs in, deactivates, reactivates and asserts `GET
/auth/me` with the **pre-deactivation** bearer token answers `200`
(`tests/test_admin_user_management.py::TestReactivateUser.test_reactivation_restores_authentication`,
lines 695–755). The re-run selection `tests/test_admin_user_management.py::TestReactivateUser
tests/api/test_temp_password_retrieval.py -q` reports `11 passed` with
`tests/test_admin_user_management.py ..` — the audited behaviour is the pinned one.
**Impact:** confirmed. The four documents (`docs/08-security/security-overview.md` 277–279,
`docs/06-backend/architecture.md` 244–249, `docs/01-auth/auth-api.md` 380, `docs/SPEC.md`
176/225) state that no marker clearing is needed or that the branch never clears; the shipped
branch does clear. A captured refresh cookie survives a suspend/resolve cycle for its remaining
lifetime.
**Root cause:** confirmed in substance, corrected in one clause. The deletion was added for a
symptom the **timestamped comparison does not fix**: a pre-marker token is still refused after
reactivation, because `iat <= marker` (no database backstop on this path). What timestamping
fixes is that a *fresh* login after reactivation is newer than the marker and is admitted
without clearing — which is exactly why the primary remediation is safe. The report's sentence
"a symptom … that the timestamped comparison had already fixed" therefore overstates the
timestamping; the defect and the recommendation do not depend on it.
**Why this band:** HIGH retained. The rubric's HIGH clause "a revocation marker that does not
withdraw what it claims to withdraw" applies directly. Not CRITICAL: no session is bound to an
identity other than the verified one, and no cleartext leaves its delivery boundary. Recorded
tension: the CRITICAL clause "a credential still both retrievable and re-usable after a guard
should have refused it" is adjacent — the guard (the marker) is not bypassed but deleted by a
legitimate operation; the auditor's reasoning is accepted and the band is not re-graded.
**Recommendation:** the primary clause is executable: remove the `clear_user_tokens_revocation`
call (the `else` branch becomes empty and can go), delete the helper (single importer), correct
the four documents, and replace the two shipped tests, which assert the behaviour being removed.
The secondary clause — "write a *new* marker dated at the reactivation instant" to achieve
re-admission — is **not** executable for that goal: a marker at the reactivation instant revokes
credentials dated at or before it, i.e. exactly the pre-reactivation ones, so it cannot re-admit
what the clause says it re-admits (`VAL-04-007`).
**Verify target:** `tests/test_admin_user_management.py::TestReactivateUser` (both shipped tests
are remediation blockers); proposed
`test_reactivation_does_not_readmit_pre_deactivation_token` is the right shape.
**Related:** AUTH-010, AUTH-013.

### AUTH-008 — [MEDIUM] — CONFIRMED

**Anchor:** `src/mkobi/api/routes/auth.py::login` — resolves (line 257; validates
`LoginRequest`). Secondaries `db/starter.py::DatabaseStarter.ensure_admin_user` (line 627),
`Makefile.ps1::"admin@mkobi.local"` (line 516) and
`docs/99-reference/run-guide.md::"admin@example.com"` (line 94) resolve. Disambiguator
`LoginRequest` occurs inside the primary endpoint's signature/body (line 260).
**Checked:** static + model probe (Appendix C).
**Problem re-derived:** `LoginRequest.email` is `EmailStr` (`models/auth.py` line 13); the probe
reproduces `REJECT admin@mkobi.local` with "special-use or reserved name" and `ACCEPT
admin@example.com`. `POST /auth/login/form` takes `OAuth2PasswordRequestForm.username` as a
plain `str` (line 288) and passes it to the same `_handle_login` (line 180), which looks the raw
string up through `AuthService.login_user`. `Get-EnvProvisioningDefaults` provisions
`admin@mkobi.local` (`Makefile.ps1` 509–516); `DatabaseStarter.ensure_admin_user` inserts
`ADMIN_USERNAME` unvalidated (line 647, 676–686). The only guard is `is_weak_admin_username`
(`config.py` 152–172, applied at 1833–1842), which rejects only known-weak, placeholder or
empty values — never a non-address. The SPA posts `/auth/login`
(`frontend/src/features/auth/api/authApi.ts`, the `login` helper's `axiosInstance.post`).
**Impact:** confirmed. A fresh `.\Makefile.ps1 up` provisions a privileged row the primary login
operation cannot express; `docs/99-reference/run-guide.md` names a third value that nothing
provisions, and `docs/11-guides/docker.md` line 590 states `ADMIN_USERNAME` "must be a valid
email" although no such validation exists.
**Root cause:** confirmed: the identity is a free-form string at issuance and an RFC-constrained
address on one consumption side.
**Why this band:** MEDIUM retained. Recorded tension: the effect in the shipped default is a
total lockout of the only privileged account from the SPA, which a reviewer might read as HIGH;
it is not HIGH on this rubric because no gate admits an account state another refuses, no
privilege is escalated and no unverified identity is bound — the failure is an availability
defect with a documented recovery (set an address, restart). Not LOW because it defeats the
documented first-run path.
**Recommendation:** substantiated but **unusable as written** — the fix offers two live
directions with materially different blast radii (tighten `Settings.admin_username` to the
address predicate, vs loosen `LoginRequest.email` to a plain string) and names no chosen one
(`VAL-04-008`). Every target it names resolves (`Settings.admin_username` at `config.py` 1705,
`Get-EnvProvisioningDefaults`, `run-guide.md`).
**Verify target:** `new test needed: test_admin_username_is_accepted_by_every_login_operation`.
**Related:** AUTH-009.

### AUTH-009 — [MEDIUM] — CONFIRMED

**Anchor:** `src/mkobi/db/repositories/user_repo.py::UserRepository.get_by_email` — resolves
(line 74; filter at 86). Secondaries `get_by_email_with_hash` (line 97; filter at 109) and
`db/models/user.py::User` (line 25) resolve. Disambiguator `get_by_email` occurs inside the
primary anchor.
**Checked:** static + model probe (Appendix C).
**Problem re-derived:** the probe reproduces `'User@Example.com' -> 'User@Example.com'` (domain
lower-cased only) and `'OPS@example.com' -> 'OPS@example.com'`. The uniqueness rule is a raw
index on `email` (`user.py` line 30), and both the user pre-check (`user_repo.py` 86/109) and
the registration-request pre-check (`registration_request_repo.py` line 76) compare the column
exactly. `auth_service.py` line 331 lower-cases only the domain and only for the blocklist. An
unauthenticated `POST /auth/register-request` (`auth.py` line 744) therefore accepts a
case-variant request, and the admin approval inserts the second row.
**Impact:** confirmed: two identities differing only in the local part's case; the second
authenticates only with its own casing and the refusal is the uniform `401 Invalid credentials`.
**Root cause:** confirmed: normalization exists only in the validator's domain rule; no canonical
form is written, indexed or looked up.
**Why this band:** MEDIUM retained. The rubric has no direct clause; by effect and blast radius
the collision is public-reachable (via a registration request and an admin approval) and produces
a look-alike account, but nothing crosses identities, privileges or sessions. Not HIGH; not LOW
because the uniqueness premise is defeated and the refusal is indistinguishable from a wrong
password.
**Recommendation:** executable for every named target: canonicalize in the identity-accepting
request models, persist the canonical form in `User.email`, replace the raw unique index with a
functional unique index, and canonicalize in both repository lookups. Ordering: the data rewrite
and index replacement are a migration (phase 14's artefact class) and must land before the
lookup change; the report's dependency on `AUTH-008` is credible but not verified as a hard
order.
**Verify target:** `new test needed: test_registration_request_rejects_case_variant_of_existing_identity`.
**Related:** AUTH-008.

### AUTH-010 — [MEDIUM] — CONFIRMED

**Anchor:** `src/mkobi/api/routes/auth.py::refresh` — resolves (rotated cookie built at
546–554). Secondary `core/security.py::create_refresh_token` (line 321) resolves. Disambiguator
`rotated_refresh_token` occurs inside the primary anchor (line 546).
**Checked:** static + factory probe (Appendix C).
**Problem re-derived:** `create_refresh_token` sets `exp = now + refresh_token_expire_minutes`
and a fresh `iat`/`jti` every call (`security.py` 348–357); `refresh` calls it again after a
successful check and sets the cookie with a full `max_age` (line 553). The presented `jti` is
deliberately not revoked (comment 539–545; no `revoke_refresh_token` call on this path). The
probe reproduces two tokens 1.2 s apart with `exp` one second apart and distinct `jti`. No
`session_started_at` or absolute cap exists anywhere in the credential.
**Impact:** confirmed: one captured refresh cookie renews indefinitely at one use per window and
the old cookie stays usable for its own window. `docs/01-auth/auth-api.md` lines 87, 429, 566 and
`adr-004` line 57 state a seven-day lifetime, which is true of each token and false of the
session.
**Root cause:** confirmed: rotation is re-issuance; the session's origin is not part of the
credential.
**Why this band:** MEDIUM retained; the rubric's MEDIUM clause "a bearer credential with no
binding to the client that obtained it" applies. Not HIGH: no identity is bound without
verification. Not LOW: the only documented bound does not bound the session.
**Recommendation:** executable as a single path: carry `session_started_at` from the presented
token (defaulting to now on fresh login) and refuse a rotation past an absolute cap; state the
sliding window in `auth-api.md` and `adr-004`. The offered alternative (revoke the presented
`jti` and add reuse detection) is already pre-refuted by `docs/SPEC.md` row 3.22, which records
reuse detection as deliberately not implemented for the concurrent-tab case; it is therefore not
a live second direction. Rollout: make the new claim optional for one release so tokens already
in browsers are not invalidated.
**Verify target:** `new test needed: test_rotated_refresh_token_preserves_absolute_session_expiry`.
**Related:** AUTH-007, AUTH-013.

### AUTH-011 — [MEDIUM] — CONFIRMED

**Anchor:** `src/mkobi/api/routes/admin.py::retrieve_temp_password_admin_endpoint` — resolves
(line 556; route declared at 543). Secondaries `docker/nginx/nginx.conf.template::"mkobi_redacted"`
(line 21) and the retrieval test resolve. Disambiguator `_retrieve_temp_password` occurs inside
the primary endpoint (line 566).
**Checked:** static (edge not exercised; Appendix D).
**Problem re-derived:** the deprecated operation is registered on
`/temp-passwords/{retrieval_token}` and passes the path segment to the read; the edge logs
`"$request_method $uri $server_protocol"` to stdout (`nginx.conf.template` 21–25), so the handle
is in the access record. The application's own access logger is uvicorn's, enabled at INFO with a
console handler (`core/logging_config.py` 175–179), so the same path is recorded there.
`security-overview.md` line 449 still states the template "declares no `log_format`" and writes
the default `combined` format — contradicted by the template; the code's own comment records the
gap as `C04-5` (`admin.py` line 525). The shipped test keeps the operation callable
(`test_legacy_get_route_still_serves_during_window`).
**Impact:** confirmed: a log reader holds a live, non-revocable handle for up to
`TEMP_PASSWORD_TTL_SECONDS` (default 86400 s, `temp_password_store.py` line 114); together with
any admin bearer token it yields the cleartext temporary password. The cleartext itself never
reaches the log.
**Root cause:** confirmed: a deprecated credential-carrying operation retained for one release;
the query-string hardening did not reach the path segment.
**Why this band:** MEDIUM retained. Recorded tension: the rubric's CRITICAL clause "a credential's
cleartext reaching a surface outside its delivery boundary" is adjacent — the exposed value is
the retrieval handle, not the temporary password, and the read still requires an administrator's
bearer token, so the exposure is compound rather than single-condition. The auditor's reasoning
is accepted; no re-grade.
**Recommendation:** two executable targets: remove the GET operation and its legacy test now (the
`POST` replacement exists and shares `_retrieve_temp_password`), or redact the
`/admin/temp-passwords/` segment before `$uri` is written. The doc correction is mandatory in
either case. Ordering: the same `location /api` block is touched by phase 10's `OPS-023`
(upstream re-resolution), so one owner should land both; phase 15's `SEC-201` (the plaintext
credential in the store) would remove the value of the exposed handle but not the exposure.
**Verify target:** `tests/api/test_temp_password_retrieval.py::TestTempPasswordRetrievalEndpoint.test_legacy_get_route_still_serves_during_window`
(asserts the behaviour being removed — remediation blocker); proposed
`test_retrieval_handle_never_appears_in_access_log_format`.
**Related:** AUTH-012.

### AUTH-012 — [MEDIUM] — CONFIRMED

**Anchor:** `docs/01-auth/auth-api.md::"the approval must be repeated"` — resolves (line 555).
Secondaries `services/auth_service.py::AuthService.approve_registration_request` (line 548) and
`api/routes/admin.py::approve_registration_request_admin_endpoint` (line 388) resolve.
Disambiguator `approve_registration_request` occurs inside the secondary code anchor, not inside
the primary documentation token (`VAL-04-009`).
**Checked:** static.
**Problem re-derived:** the service checks `status != PENDING` (line 590), creates the user and
sets `force_password_change` (606), writes `APPROVED` (608–613), commits once (615) and only then
calls `temp_password_store.store` (619–624). The endpoint refuses any non-`PENDING` row with
`DUPLICATE_RESOURCE` (admin.py 408–417) and the service returns `None` for the same case
(590–594), mapped again to `DUPLICATE_RESOURCE` (425–432). `docs/01-auth/auth-api.md` line 555
says a `credential_stored: false` means "the approval must be repeated"; the parallel reset text
in `docs/04-admin/admin-api.md` line 259 ("a second reset is required") is correct.
**Impact:** confirmed: the documented recovery is refused, and the account exists with a bcrypt
hash nobody can read and `force_password_change` set; the working recovery (admin reset on the
returned `user_id`) is not written down.
**Root cause:** confirmed: the recovery sentence was written for the reset operation, whose
state machine allows repetition, and copied to the approval operation, whose does not.
**Why this band:** MEDIUM retained. Recorded tension: the rubric's LOW "unhelpful diagnostic text
on a refusal path" is adjacent; by effect and blast radius an operator following the guide
concludes the account is unrecoverable and may delete and re-provision it, which is more than
diagnostic text. No re-grade.
**Recommendation:** executable and doc-only: replace the sentence with the reset route and the
`user_id` from the same response, matching `04-admin/admin-api.md`. The optional recovery hint
in the response is additional, not required.
**Verify target:** `new test needed: test_approval_credential_store_failure_recovery_is_reachable`.
**Related:** AUTH-011.

### AUTH-013 — [LOW] — CONFIRMED (comparison adjusted)

**Anchor:** `src/mkobi/api/routes/auth.py::logout` — resolves (line 593; writes at 623/634,
cookie deletion at 636). Disambiguator `delete_secure_cookie` occurs inside the primary anchor
(line 636).
**Checked:** static (no induced store fault).
**Problem re-derived:** both `revoke_refresh_token` and `revoke_token` are awaited bare; neither
is inside a `try`, and `delete_secure_cookie(response, COOKIE_NAME)` is the last statement.
`revoke_refresh_token` performs a bare `setex` (`security.py` 517–518) and raises the driver
error. The generic handler answers `500` with title/detail "Internal server error"
(`utils/exceptions.py` 422–430). The cookie is untouched and the refresh `jti` was never written,
so the next `POST /auth/refresh` succeeds.
**Impact:** confirmed: logout reports a server error while the session stays live; a retry
succeeds; the message names neither the outage nor the surviving session.
**Root cause:** confirmed: the two oldest revocation writers predate the typed
`RevocationStoreUnavailableError` contract honoured by `refresh` (two sites) and
`change_password`. **Adjusted:** the Problem's clause "the mapping that `change_password` and the
two admin writers use" is wrong for the admin writers — `admin.py` 200–212, 226–239 and 316–328
catch broad `Exception` and raise `INTERNAL_ERROR` (500) with a partial-state detail; only
`change_password` (`auth.py` 726) and the two refresh readers use the typed `503` mapping. The
defect and the fix target (`change_password`'s pattern) are unaffected. `VAL-04-010` records the
stale comment at `auth.py` 716–718 that repeats the wrong claim.
**Why this band:** LOW retained; the rubric's LOW "unhelpful diagnostic text on a refusal path"
matches. Not MEDIUM: the failure is loud and retryable, and the marker's unavailability does not
silently disable a bound. Not HIGH: no privilege is gained.
**Recommendation:** executable: wrap both writes in
`except RevocationStoreUnavailableError` → `SERVICE_UNAVAILABLE`, and clear the cookie before the
writes or in a `finally`, so a store fault cannot leave the browser holding a live session. No
contract change beyond `500` → `503` for this path.
**Verify target:** `new test needed: test_logout_clears_cookie_when_revocation_store_is_unavailable`.
**Related:** AUTH-007, AUTH-010.

## Validation-Level Findings

These are defects in the audit output or its tooling, graded on the phase-99 scale (effect and
blast radius of the report), and kept in a separate table from the audited `AUTH` bands. The
prefix continues the previous phase-04 validation range: `VAL-04-002` and `VAL-04-004` are cited
in `docs/SPEC.md` row 3.18, so `VAL-04-001`…`004` are treated as taken and this pass starts at
`VAL-04-005` rather than re-minting a number.

| ID | Severity | Anchor | Title |
|---|---|---|---|
| VAL-04-005 | LOW | `.codex/templates/audit-findings.md::"severity_taxonomy"` | Two mandated pointers resolve to nothing |
| VAL-04-006 | LOW | `.ai/audit/04-authentication/findings.md::"Identifier collision check"` | Identifier provenance is only partly reproducible |
| VAL-04-007 | LOW | `.ai/audit/04-authentication/findings.md::"If re-admission is genuinely wanted"` | AUTH-007's secondary remediation cannot do what it says |
| VAL-04-008 | LOW | `.ai/audit/04-authentication/findings.md::"either the same address predicate"` | AUTH-008's fix offers two live directions and chooses neither |
| VAL-04-009 | LOW | `.ai/audit/04-authentication/findings.md::"Disambiguator:"` (AUTH-012) | Disambiguator gate cannot be satisfied for a documentation-token primary anchor |
| VAL-04-010 | LOW | `src/mkobi/api/routes/auth.py::change_password` | A code comment asserts the admin writers reuse the 503 mapping; they do not |

### VAL-04-005 — [LOW] Two mandated pointers resolve to nothing

**Anchor:** `.codex/templates/audit-findings.md::"severity_taxonomy"` (line 7) and the phase
file's `- Template:` line.
**Problem:** the phase declares the template at `.ai/audit/templates/audit-findings.md`; that
path is absent (the resolving artefact is `.codex/templates/audit-findings.md`). The front matter
value the template mandates, `.codex/audit-phases.md{NN}-audit-{phase-name}.md#severity-taxonomy`,
renders as `.codex/audit-phases.md04-audit-authentication.md#severity-taxonomy`; `.codex` holds no
`audit-phases.md`, and the phase file lives at
`.kilo/commands/audit/phases/04-audit-authentication.md`. The same two defects are recorded by
the phase-02 and phase-03 validations; this row records them for phase 04 rather than repairing
the template from inside a per-phase run.
**Impact:** a reader following either pointer finds nothing; the rubric of record is reachable
only by knowing the `.kilo` path. No remediation consequence for the findings themselves.
**Fix:** repoint the template's `severity_taxonomy` example and the phase's `- Template:` line at
the paths that resolve, or add the declared files; this is a template/phase-file edit for the
owning tooling phase, not this report.
**Verify:** `new test needed: test_audit_template_and_rubric_pointers_resolve` (or a doc-link
check).

### VAL-04-006 — [LOW] Identifier provenance is only partly reproducible

**Anchor:** `.ai/audit/04-authentication/findings.md::"Identifier collision check"`.
**Problem:** the note asserts `AUTH-001`…`AUTH-006` are "recorded in `docs/SPEC.md` (row 3.18) and
`.ai/plans/decisions/`". Re-derived against the working tree: row 3.18 names `AUTH-001`,
`AUTH-002`, `AUTH-005`, `AUTH-006`; `docs/01-auth/auth-api.md` line 564 names `AUTH-003`;
`AUTH-004` appears nowhere outside this report's provenance note. `.ai/plans/decisions/` holds
exactly one hit (`AUTH-001`, `ADJUDICATED-2026-10-03-product-owner-rulings.md` line 701), and the
previous phase-04 validated report and its execution plan are not present under `.ai/`. The claim
is therefore substantially true but not fully reproducible as stated.
**Impact:** the ruling is unaffected — `AUTH-007` is a safe start, and a tree-wide search for
`AUTH-007`…`AUTH-013` outside `.ai/audit` returns nothing, so no collision exists. The defect is
the over-broad provenance sentence, not the namespace.
**Fix:** restate the provenance with the sources that reproduce (SPEC 3.18, auth-api line 564,
the decisions row) and drop the unreproducible `AUTH-004` half until its source is located.
**Verify:** `new test needed: test_audit_identifier_provenance_resolves`.

### VAL-04-007 — [LOW] AUTH-007's secondary remediation cannot do what it says

**Anchor:** `.ai/audit/04-authentication/findings.md::"If re-admission is genuinely wanted"`.
**Problem:** the clause offers "write a *new* marker dated at the reactivation instant" as the
way to re-admit credentials. A marker dated at instant T revokes every credential whose `iat` is
at or before T (`security.py::_user_marker_is_revoked`, line 595), so a marker written at
reactivation revokes exactly the pre-reactivation credentials the clause intends to re-admit; it
is equivalent to leaving the original marker in place (with a refreshed TTL), not to clearing it.
**Impact:** the primary remediation is correct and unaffected; only the alternative branch is
wrong, and a reader who chooses it would believe re-admission had been provided.
**Fix:** delete the secondary clause, or replace it with an explicit product decision (restore the
pre-suspension session, or not) and a mechanism that can express it.
**Verify:** `new test needed: test_reactivation_marker_semantics_match_documentation`.

### VAL-04-008 — [LOW] AUTH-008's fix offers two live directions and chooses neither

**Anchor:** `.ai/audit/04-authentication/findings.md::"either the same address predicate"`.
**Problem:** the fix names two mutually exclusive changes with different blast radii: enforce the
address predicate on `Settings.admin_username` (every non-address deployment refuses to start,
and existing value must be changed), or replace `LoginRequest.email` with a plain string (the
API stops validating the address on the primary login surface). Each has a different migration,
rollout and test consequence, and the report states no chosen one. Under the phase-99
recommendation test this is "substantiated but unusable", a distinct outcome from rejection.
`AUTH-010`'s alternative is not counted here: `docs/SPEC.md` row 3.22 pre-refutes reuse detection,
so only one live direction remains there.
**Impact:** the work cannot start without a product/architecture ruling; nothing about the defect
is wrong.
**Fix:** select one direction (the address predicate is the smaller blast radius if the provisioned
value is also changed) and record the other as a rejected alternative with its consequence.
**Verify:** not applicable (audit-output defect).

### VAL-04-009 — [LOW] Disambiguator gate cannot be satisfied for a documentation-token primary anchor

**Anchor:** `.ai/audit/04-authentication/findings.md::"Disambiguator:"` (`AUTH-012`).
**Problem:** the template's gate 2 requires the disambiguator to occur inside the **primary**
anchor. `AUTH-012`'s primary anchor is the documentation token
`docs/01-auth/auth-api.md::"the approval must be repeated"`; its disambiguator
`approve_registration_request` occurs only in the secondary code anchor. The same shape appears
wherever a non-code target is primary, so the defect is in the template's gate as much as in the
report. All seven primary anchors themselves resolve; `AUTH-012`'s code anchors resolve and the
token exists.
**Impact:** none on the finding; the gate cannot be applied as written to doc-token anchors.
**Fix:** in the template, require the disambiguator to occur inside the primary **code** anchor
when one exists, or state the rule for non-code primaries; do not renumber or re-anchor
`AUTH-012` from this report.
**Verify:** not applicable (template contract).

### VAL-04-010 — [LOW] A code comment asserts the admin writers reuse the 503 mapping; they do not

**Anchor:** `src/mkobi/api/routes/auth.py::change_password` (comment at lines 714–718).
**Problem:** discovered while re-deriving `AUTH-013`. The comment says the guard "mirrors the admin
siblings in `admin.py` and reuses the 503 mapping the three revocation readers already use". The
three admin revocation sites (`admin.py` 200–212 deactivation, 226–239 reactivation clear,
316–328 reset) catch broad `Exception` and raise `INTERNAL_ERROR` (500) with a partial-state
detail; none catches `RevocationStoreUnavailableError` and none answers 503. The three sites that
do use the typed mapping are `auth.py` 466, 506 and 726. This is a comment contradicting the
executing path — the class phase 04 exists to find — surfaced by validation rather than filed by
the audit, whose `AUTH-013` repeated the comment's claim (recorded as an adjustment there).
**Impact:** low: no behaviour changes; the comment misleads the next writer deciding which
contract to mirror.
**Fix:** correct the comment to name `change_password`'s own pattern, or (if the admin writers
should answer 503) change them in the owning auth admin task; do not couple that decision to this
report.
**Verify:** `new test needed: test_admin_revocation_store_fault_response_matches_documented_contract`.

## Cross-Finding Analysis

The audited clusters hold on re-derivation. **One withdrawal model, no owner** — `AUTH-007`
(deletes the marker), `AUTH-010` (never ends the session it rotates) and `AUTH-013` (fails before
it writes or clears) are three views of one gap: three key shapes, one deleter, no enumerator.
**One identity boundary, two rules** — `AUTH-008` (format) and `AUTH-009` (case) both arise
because the identity is free-form at issuance and normalized only on one consumption path. The
report's "documentation as the load-bearing artefact" is accurate: five of seven findings are
visible only because a document states a property the code does not hold (`AUTH-007`, `AUTH-008`,
`AUTH-010`, `AUTH-011`, `AUTH-012`); the two exceptions are `AUTH-009` and `AUTH-013`. The
compounding pair (`AUTH-007` + `AUTH-010`) is real: the re-admitted cookie also renews itself.
No two audited findings contradict each other.

## Roadmap

1. **Now:** `AUTH-007` (remove the clear and the helper, replace the two blocking tests, correct
   four documents). `AUTH-013` (typed handler plus cookie cleared before the writes).
2. **Then:** `AUTH-010` (carry the session origin, optional for one release, then refuse past the
   cap). `AUTH-011` (remove the deprecated GET and its test, or redact the path; correct
   `security-overview.md`).
3. **Then:** `AUTH-009` (canonical identity plus migration and functional index).
4. **Then:** `AUTH-008` after the identity-format ruling `VAL-04-008` requires, with `AUTH-009`'s
   canonical form already landed.
5. **Any time:** `AUTH-012` (documentation-only replacement sentence).

## Rollout Safety

- **AUTH-007:** the two shipped `TestReactivateUser` tests assert the removed behaviour and are
  the remediation blocker; they must be replaced in the same change, and the admin reactivation
  message must tell the user to sign in again. No schema change.
- **AUTH-008:** enforcing the address predicate makes a host whose `ADMIN_USERNAME` is not an
  address refuse to start; intended, and needs a release note and a provisioning default that
  passes the predicate. If the loosening direction is chosen instead, the login body contract
  widens without a migration.
- **AUTH-009:** rewrites `users.email` values and replaces a unique index; the rewrite and the
  lookup change must land together, and the frontend must send the form the user typed until it
  does. Depends on phase 14's migration lane.
- **AUTH-010:** adding a required claim would invalidate refresh tokens already in browsers;
  carry it optionally for one release. State the sliding window where the flat seven-day value
  is documented.
- **AUTH-011:** removing the deprecated operation breaks any external caller still using it, and
  `test_legacy_get_route_still_serves_during_window` must go with it. The same `location /api`
  block is phase 10's `OPS-023` surface and phase 11's `PERF-209` reads the same `log_format`;
  one owner should land the edge change.
- **AUTH-012:** documentation-only; no runtime effect.
- **AUTH-013:** no contract change for the success path; a store fault becomes `503` instead of
  `500`, which the SPA's interceptor already treats as retryable rather than as a session expiry.

## Warnings

- **Architectural:** the withdrawal model has no enumerator of writers and readers; fixing one
  site leaves the next one to be found the same way (`AUTH-007`, `AUTH-010`, `AUTH-013`).
- **Reliability:** the reactivation path's post-commit Redis failure raises `INTERNAL_ERROR` with
  a committed change; the partial-state message is honest but the status code family differs from
  `change_password`'s (`VAL-04-010`).
- **Maintainability:** a code comment can assert a cross-module contract that does not exist and
  then be repeated as fact by an audit (`AUTH-013`, `VAL-04-010`).
- **Documentation:** four documents and two guides disagree with the code on revocation and
  provisioning; each is an independent future misreading (`AUTH-007`, `AUTH-008`, `AUTH-011`).
- **Cross-phase:** `AUTH-009`'s migration, `AUTH-011`'s edge block and `AUTH-013`'s fault mapping
  touch phases 14, 10 and 07 respectively; none is a duplicate filing.

## Required Fixes

1. Correct the two unresolvable pointers (`VAL-04-005`) before the next phase run inherits them.
2. Restate the identifier provenance to its reproducible sources (`VAL-04-006`); do not renumber.
3. Remove or replace `AUTH-007`'s secondary remediation clause (`VAL-04-007`) and choose one
   direction for `AUTH-008` (`VAL-04-008`).
4. Correct the stale `change_password` comment or the admin writers' fault contract, whichever
   the owning task decides (`VAL-04-010`); this is a system edit, never made by this report.

## Advisory Recommendations

- Add one enumeration owner for the withdrawal model (a single module that writes, deletes and
  reads the marker and exposes the per-token blacklists through one contract), so `AUTH-007`,
  `AUTH-010` and `AUTH-013` cannot drift again.
- Make the admin revocation sites answer the typed `503` contract as `change_password` does, so
  every writer of the same dependency reports the same partial state.
- Add a documentation check that the provisioning default satisfies the login predicate, so
  `AUTH-008` cannot regress silently.

## Appendices

### Appendix A — Finding-ID namespace ruling

The phase declares `AUTH-` in its Report Output. This run mints `AUTH-007`–`AUTH-013`.
Re-derived provenance for the earlier range: `docs/SPEC.md` row 3.18 names `AUTH-001`, `AUTH-002`,
`AUTH-005`, `AUTH-006`; `docs/01-auth/auth-api.md` line 564 names `AUTH-003`;
`.ai/plans/decisions/ADJUDICATED-2026-10-03-product-owner-rulings.md` line 701 names `AUTH-001`;
`AUTH-004` is not reproducible from the working tree (`VAL-04-006`). No previous phase-04
validated report is present under `.ai/audit/99-validation/`. A tree-wide search for
`AUTH-007`…`AUTH-013` outside `.ai/audit` returns no hit, so the mint does not collide. The
compound form is `AUTH-007` (declared prefix + minted integer); the sibling phases use `TOPO-`,
`CFG-`, `TXN-`, `DP-`, `ART-`, `EXT-`, `QLT-`, `TST-`, `OPS-`, `PERF-`, `AUTZ-`, `FE-`, `MIG-`
and `SEC-`, so no namespace is shared. **Ruling:** the declared namespace is reused and continued
at 007; no second namespace is minted; the in-source `AUTH-00x` markers in `docs/SPEC.md` and
`docs/01-auth/auth-api.md` are load-bearing remediation provenance and are retained, not retired
as drift. The unreproducible `AUTH-004` half is an audit-output defect, not a reason to renumber.

### Appendix B — Template contract

The resolving template is `.codex/templates/audit-findings.md`; the phase's declared
`.ai/audit/templates/audit-findings.md` is absent (`VAL-04-005`). Front matter: `phase`,
`phase_name`, `id_prefix`, `mode`, `report_status`, `executor`, `severity_taxonomy` and
`code_ref` are present; `code_ref` matches HEAD `d7ff8516`; the `severity_taxonomy` value does
not resolve (`VAL-04-005`). Per finding, all eleven mandated fields (Anchor, Disambiguator,
Checked, Why this band, Problem, Repro, Impact, Root cause, Fix, Verify, Related) are present for
7/7; `AUTH-011` and `AUTH-012` carry `Checked: static` consistently with no runtime fence.
Anchors: 7/7 primary anchors resolve, 14/14 secondary anchors resolve, and no `:<digits>` locator
occurs in any locator field (line numbers appear only inside evidence fences). One anchor cannot
satisfy the disambiguator gate because its primary is a documentation token (`AUTH-012`,
`VAL-04-009`). The empty-state string is not applicable (seven findings). Required sections are
present; distribution, cross-finding analysis and rollout risk are carried in the reports'
established shape. The resolving template defines no `zone` field, so the phase-99 zone rule
cannot be adjudicated against it; the seam check was performed against the input's declared Scope
and found no violation (all cited paths fall inside the declared surfaces, including
`docker/nginx/nginx.conf.template` and `Makefile.ps1`).

### Appendix C — Evidence re-derived

```text
$ uv run python -c "... LoginRequest / RegistrationRequestCreate probe ..."
REJECT admin@mkobi.local value is not a valid email address: The part after the @-sign is a special-use or reserved name that cannot be used with email.
ACCEPT admin@example.com
'User@Example.com' -> 'User@Example.com' | reg: 'User@Example.com'
'OPS@example.com' -> 'OPS@example.com' | reg: 'OPS@example.com'
```
*(supports `AUTH-008`: the provisioned default is rejected by the body model that `/auth/login`
validates and accepted by a plain-string surface; supports `AUTH-009`: the local part's case
survives both request models)*

```text
$ uv run python -c "... create_refresh_token twice, 1.2 s apart ..."
exp1 1797129189 exp2 1797129190 delta 1
iat1 1796524389374 iat2 1796524390575
different jti True
```
*(supports `AUTH-010`: each rotation restarts a full lifetime rather than shortening it; the
audited absolute values are from the audit's own run, the delta reproduces)*

```text
$ .\Makefile.ps1 test-select tests/test_admin_user_management.py::TestReactivateUser tests/api/test_temp_password_retrieval.py -q
platform linux -- Python 3.12.15, pytest-9.1.0, pluggy-1.6.0
rootdir: /app
collected 11 items
tests/test_admin_user_management.py ..
tests/api/test_temp_password_retrieval.py .........
============================== 11 passed in 6.12s ==============================
```
*(supports `AUTH-007`'s `Checked: ran` and the audit's Appendix A, which this run reproduces; the
audit's Repro step 1 names only the two reactivation tests, a subset this selection includes — that
exact two-test invocation was not separately run)*

```text
$ docker/nginx/nginx.conf.template:21-25
    log_format mkobi_redacted '$remote_addr - $remote_user [$time_local] '
                              '"$request_method $uri $server_protocol" '
                              '$status $body_bytes_sent "$http_referer" '
                              '"$http_user_agent"';
    access_log /dev/stdout mkobi_redacted;
```
*(supports `AUTH-011`: `$uri` is the request path, so a path segment carrying the handle is
logged; the query string is the only thing excluded)*

```text
docs/08-security/security-overview.md:279: clearing is needed** — including on the reactivate path, which never clears the marker.
docs/06-backend/architecture.md:244:    — so what remains is narrower and honest. (i) The **reactivate branch never clears the Redis
docs/01-auth/auth-api.md:380: ... No marker clearing is ever required.
docs/SPEC.md:176: ... no marker clearing is ever required.
docs/SPEC.md:225: ... **no marker clearing is needed** ...
docs/01-auth/auth-api.md:555: ... A `credential_stored` of `false` means the token will not work and the approval must be repeated.
docs/04-admin/admin-api.md:259: ... a second reset is required ...
docs/11-guides/docker.md:590: | `ADMIN_USERNAME` | Initial admin username (must be a valid email) |
```
*(supports `AUTH-007`'s four-document claim and `AUTH-012`'s copied recovery sentence; the
`ADMIN_USERNAME` row supports `AUTH-008`'s claim that the guide promises a validity the code does
not enforce. Abridged: sentence heads/tails elided at the `...` marks)*

```text
src/mkobi/api/routes/admin.py:222:                await clear_user_tokens_revocation(
src/mkobi/core/security.py:708:async def clear_user_tokens_revocation(
src/mkobi/core/security.py:728:    key = f"user_tokens_revoked:{user_id}"
src/mkobi/core/security.py:729:    await redis_client.delete(key)
src/mkobi/api/routes/auth.py:636:    delete_secure_cookie(response, COOKIE_NAME)
src/mkobi/utils/exceptions.py:422:    @app.exception_handler(Exception)
```
*(supports `AUTH-007` (the reactivation branch deletes the marker) and `AUTH-013` (the cookie
deletion is the last statement and the generic handler answers 500); the typed 503 mapping exists
only at `auth.py` 466/506/726, refuting the "two admin writers" comparison)*

### Appendix D — Coverage ledger and residual footer

| Validation block | Reached | Items re-derived |
|---|---|---|
| 1. Claim re-derived from the executing path | yes | 7/7 findings; 7/7 primary and 14/14 secondary anchors; causes tested separately for 7 (2 corrected: AUTH-007, AUTH-013) |
| 2. Vacuous-control angle and bindings | yes | 2 shipped controls ran and decided (11 tests); both decide in favour of the reported defects and are correctly labelled remediation blockers, not passes. Phase 04 does not bind either shared angle by name |
| 3. Grade against the phase rubric | yes | 7 bands; 0 re-graded; tensions recorded for AUTH-007 and AUTH-011 (CRITICAL adjacency), AUTH-008 (availability effect vs HIGH), AUTH-012 (LOW adjacency) |
| 4. Which side moves | yes | 6 code-load-bearing; 1 documentation-loaded (AUTH-012). No dead-code label to test. AUTH-007/AUTH-008/AUTH-010/AUTH-011 carry mandatory doc corrections |
| 5. Recommendation executable | yes | 6 executable (AUTH-007 primary only, AUTH-009, AUTH-010, AUTH-011, AUTH-012, AUTH-013 via the `change_password` pattern); AUTH-007's secondary clause is wrong (VAL-04-007); AUTH-008 is unusable until one direction is chosen (VAL-04-008) |
| 6. Cross-phase conflict, ownership, merge, seam | yes | siblings 01–03 raw + validated and 05–16 raw compared; 0 contested claims, 0 seam violations; 5 cross-references (10 OPS-023, 11 PERF-209, 15 SEC-201, 13 FE-009, 12 AUTZ-001); 0 merges across phases |
| 7. Finding-ID namespace | yes | 7 identifiers minted; 0 collisions; 5 in-source `AUTH-00x` markers reproduced; 1 unreproducible (AUTH-004, VAL-04-006); ruling in Appendix A |
| 8. Shared template contract | yes | 8 front-matter fields present (7 mandated + executor); 11 per-finding fields for 7/7; 1 gate ambiguity (VAL-04-009); 2 unresolvable pointers (VAL-04-005); no zone field in the resolving template |
| 9. Input rests on its own blocks | yes | 7/7 map to declared blocks (1, 5, 8); every finding also rests on an independent observation or probe; no finding arrived from an angle the declared blocks do not name |
| 10. Report as artefact | yes | tally 7 = 7 confirmed; IDs preserved; `VAL-04-` table separate from the `AUTH` table; 6 VAL rows; no finding left without a verdict |
| 11. Shared angles defined once | yes | neither angle is bound by name in phase 04; phase 04 binds the cross-resource question in its own words (block 1's "whether the account change is committed when the storage cannot accept the value"), with AUTH-012 the live instance; no drifted binding, no phase citing an undefined angle |

Not settled in this environment: a live nginx access record carrying a real handle (`AUTH-011`
is a static proof from the format string and route declaration); an induced Redis fault on logout
or on the approval store (`AUTH-012`, `AUTH-013` are static; the test tier uses an in-process
`MockRedis`); `POST /auth/login/form` over HTTP (`AUTH-008`'s acceptance follows from a plain
`str` reaching `_handle_login`); the exact two-test invocation in `AUTH-007`'s Repro step 1 (the
combined selection that includes it was re-run); the previous phase-04 validated report and its
execution plan (absent from the tree, so `AUTH-004` provenance stays unreproduced); a production
host's `FORWARDED_ALLOW_IPS` subnet (out of scope for the findings reported here). None of these
is recorded as confirmed behaviour beyond the static proof stated above.
