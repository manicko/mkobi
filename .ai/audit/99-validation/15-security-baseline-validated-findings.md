---
phase: "15"
phase_name: "security-baseline"
id_prefix: "SEC"
mode: "problems-only"
report_status: "validated"
executor: "validator"
severity_taxonomy: ".kilo/commands/audit/phases/15-audit-security-baseline.md#severity-taxonomy"
code_ref: "d7ff8516"
---

# Audit Findings — Validation Report

## Summary

Three audited findings (`SEC-201`–`SEC-203`) were re-derived from this tree at `d7ff8516`, the commit
the input names; the working tree differs from that commit only in two configuration documents that no
finding touches, so the audit's `code_ref` is honest. None is rejected, merged, re-typed, recorded as
not substantiated or left unsettled. Two are confirmed at the band the input gave them (`SEC-202`
HIGH, `SEC-203` LOW); one is re-graded upward (`SEC-201` HIGH → CRITICAL) because the reason the input
gave for stopping at HIGH is refuted by its own reproduction, and the phase rubric's CRITICAL clause
applies to the shipped deployment as it stands today.

The two confirmed findings are substantive on their own terms: the password-change route is the one
credential-verifying surface with no attempt bound while every sibling has one, and a development build
still derives token storage from the bundler's mode rather than the named opt-in flag the project
itself ruled must exist. The re-graded finding is the one that matters most operationally: a temporary
password is written in cleartext into a Redis instance that neither shipped Compose definition
authenticates, so any co-resident process can read a working account password, repeatedly, for up to a
day, and the theft is invisible to the administrator who caused it to exist.

The input's supporting prose carries two claims that were corrected rather than confirmed: a sentence
claiming the security overview is silent about the credential resting in the cache (the document names
Redis as the store and publishes the TTL), and a band paragraph asserting the store is not
caller-reachable (two admin endpoints reach it). Neither correction changes a finding. The input's own
output carries three validation-level defects (`VAL-15-001`–`VAL-15-003`), all LOW.

## Scope

**Examined:** all eleven anchors and three disambiguators of `SEC-201`–`SEC-203`; `TempPasswordStore`
(`store`, `retrieve`) and both issuance paths in `AuthService` (`reset_password_admin`,
`approve_registration_request`); the five credential-handling routes in `api/routes/auth.py` and every
`_enforce_dual_rate_limit` and `AsyncRateLimiter.check_rate_limit` call site in `src/`;
`ChangePasswordRequest` and the password policy in `core/security.py` / `utils/validators.py`;
`core/security_headers.py`; `api/routes/client_errors.py` with its bounds in `models/data.py`;
`api/routes/upload.py`; `frontend/src/shared/auth/tokenStore.ts` and `frontend/src/shared/api/axiosInstance.ts`;
`docker/Dockerfile.frontend.dev`, `docker/Dockerfile`, the `redis` and `nginx` services of
`docker/docker-compose.yml`, `docker/docker-compose.override.yml` and `docker/docker-compose.test.yml`;
`docs/08-security/security-overview.md` and `docs/07-frontend/frontend-security.md`;
`docs/05-health/health-api.md` (the `D-15-*` markers); `.ai/plans/decisions/ADJUDICATED-2026-10-03-product-owner-rulings.md`
(`D-15-C`/`D-15-D`, `D-15-N`); the three cited shipped tests plus the frontend token-store suite; the
phase-15 phase file and its rubric; the shared `.codex/templates/audit-findings.md`; and the sibling
reports named as owners (`04`, `07`, `10`, `12`, `13`, `14`, `11` — the last two for the template
contract — and `16` by subject grep).

**Tools:** static reading with `read`/`grep`/`rg`; `git rev-parse`, `git status --porcelain`,
`git ls-files`; `Get-Content`/`Get-ChildItem`.

**Not verified:** no live application instance, database or Redis was started, and no `docker` probe
was repeated, so every runtime figure the input reports (a `redis-cli GET` returning the plaintext at
`TTL 86396`, twelve `422` attempts at ~185 ms each, one 50 MiB body answered in 659 ms, the `404` on
the second API retrieval, "22 passed") is the auditor's observation and is not re-derived here. The
defects themselves are settled from the executing path: what is written, what is bounded, what lifts
the storage decision, and what each of those depends on are all readable statically. No pytest,
Vitest, `ruff`, `mypy` or `.\Makefile.ps1` target was run. This report is the only artefact written;
no source, test, documentation, `.kilo`/`.codex`/`.agents` file and no raw findings report was
modified.

## Distribution

| Severity | Audited | Confirmed in place | Confirmed with adjustment | Re-graded | Merged | Rejected | Not substantiated | Unsettled |
|---|---|---|---|---|---|---|---|---|
| CRITICAL | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| HIGH | 2 | 1 (`SEC-202`) | 0 | 1 (`SEC-201` → CRITICAL) | 0 | 0 | 0 | 0 |
| MEDIUM | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| LOW | 1 | 0 | 1 (`SEC-203`, band boundary recorded) | 0 | 0 | 0 | 0 | 0 |
| **Total** | **3** | **1** | **1** | **1** | **0** | **0** | **0** | **0** |

After adjudication the actionable bands are CRITICAL 1 (`SEC-201`), HIGH 1 (`SEC-202`) and LOW 1
(`SEC-203`). The MEDIUM band is empty because no audited item sits there, not by omission. The
validation-level defects (`VAL-15-001`–`VAL-15-003`) are counted in their own section and never
interleaved with these bands.

## Findings

| ID | Audited band | Disposition | Final band | Anchors resolved |
|---|---|---|---|---|
| SEC-201 | HIGH | re-graded (HIGH → CRITICAL) | CRITICAL | yes (4/4) |
| SEC-202 | HIGH | confirmed in place | HIGH | yes (4/4) |
| SEC-203 | LOW | confirmed (band boundary recorded) | LOW | yes (3/3) |

### SEC-201 — [HIGH → CRITICAL] — RE-GRADED

**Anchor:** all four resolve: `src/mkobi/core/temp_password_store.py::TempPasswordStore.store` (line
91), `…::TempPasswordStore.retrieve` (line 125), `src/mkobi/services/auth_service.py::AuthService.reset_password_admin`
(line 461), `…::AuthService.approve_registration_request` (line 548).
**Disambiguator:** `"ex=self._ttl"` occurs at line 114, inside the primary anchor `store`.
**Checked:** static, re-derived here; the input's runtime fences were not re-executed (see Scope).

**Re-derived:** `store` computes `key = f"{_KEY_PREFIX}{token}"` and executes
`await self._redis.set(key, password, ex=self._ttl)` — the value written is the caller's password
argument, not a handle. `retrieve` returns `results[0]` of a `GET`+`DELETE` pipeline verbatim.
`AuthService.reset_password_admin` generates a temp password, validates it, hashes it into
`users.password_hash`, commits, and then calls `temp_password_store.store(retrieval_token, temp_password)`.
`AuthService.approve_registration_request` does the same after its single commit. The value in the
cache and the value hashed into the database are therefore the same string, one as a `$2b$…` hash and
one as the secret.

```text
src/mkobi/core/temp_password_store.py:114:            await self._redis.set(key, password, ex=self._ttl)
src/mkobi/services/auth_service.py:519:        if self.temp_password_store is not None:
src/mkobi/services/auth_service.py:520:            credential_stored = await self.temp_password_store.store(
src/mkobi/services/auth_service.py:521:                retrieval_token, temp_password
src/mkobi/core/temp_password_store.py:147:                results = await pipe.execute()
src/mkobi/core/temp_password_store.py:148:            password: str | None = results[0]
```
*(supports: the stored form is the credential; the two issuance paths pass the plaintext; the read path returns it verbatim)*

**Band:** re-graded upward to CRITICAL. The phase rubric's CRITICAL clause — "a stored credential
another identity can read more than once" — is satisfied by the shipped state: the credential sits in
a Redis instance that **no** shipped Compose definition authenticates (`docker/docker-compose.yml`
lines 266–280 declare the `redis:7.4-alpine` service with no `command`, no `requirepass` and no
environment; the override and test definitions likewise), so every process on the compose network
reads it with a **non-destructive** `GET`, as often as it likes, for up to `TEMP_PASSWORD_TTL_SECONDS`
(86400 s by default; `config.py::temp_password_ttl_seconds`).

The input stops at HIGH on the premise that "the value is handed out at most once (the first
successful `GET`+`DELETE` consumes it, so no second identity can read it again)". That is true of
`POST /api/v1/admin/temp-passwords` and false of the sink the finding itself names: its own Repro step
4 reads the key with `redis-cli GET`, which deletes nothing, and step 6's `404` is the *API* consuming
the handle, not the cache being spent. The band paragraph also asserts "the store is also not
caller-reachable"; two admin endpoints reach it (`POST /admin/users/{id}/reset-password`,
`POST /admin/temp-passwords`), so that sentence is wrong as written even where the reach is
admin-only. Graded on effect and blast radius as the rubric requires: a live account password, every
co-resident process, every account that receives a temporary credential, and a theft the issuing
administrator cannot observe. Not HIGH: the clause the input used ("a real secret reaches a sink that
persists it") is the weaker description of the same fact. The MEDIUM delegated-credential clause ("a
delegated credential is readable within its stated lifetime but its retrieval path is wider than the
issuance that created it") is also exceeded rather than met.

**Limit of the re-grade:** if a reader adopts the narrower reading that "read more than once" means
only through the application's own retrieval path, the band returns to HIGH. The single-use pipeline
is real and is pinned by `tests/core/test_temp_password_store.py::TestTempPasswordStore.test_retrieve_deletes_password`
and `…::test_retrieve_concurrent_claimants_single_winner`. The re-grade rests on the sink's read path,
which is the path the finding's own Problem and Impact describe; it is recorded here, not applied
silently.

**Corrections to the supporting prose (the finding does not depend on them):** the Cross-Finding
Analysis says `security-overview.md` "is silent on the credential at rest in the cache". It is not:
line 346 states "the backend stores passwords in Redis and returns a `retrieval_token`", and line 356
publishes the TTL with "Auto-expiring entries prevent indefinite Redis growth". What the document is
silent about is the *exposure*, not the mechanism. The same paragraph's claim that the rate-limit
table carries a row for `/upload/:dashboard_id/process` that no longer exists **does** reproduce:
`docs/08-security/security-overview.md:49` documents it and `api/routes/upload.py` declares only
`POST /{dashboard_id}`, `GET /status/{task_id}` and `GET /result/{task_id}` — no `process` segment.

**Disposition:** re-graded; the at-rest form is phase 15's own block 2 (the phase file assigns "what
credential material the store holds" to 15, key composition and marker lifetime to 10, and what a
revocation marker must express to 04). The remedy is executable and already ruled: `D-15-C`/`D-15-D`
= B holds "the credential itself **never enters Redis**", retrieval routed to the issuing process,
with authenticated Redis landing as one commit across app, worker and healthcheck and the loss window
stated numerically in the release note. The remediation blocker is correctly named — the shipped test
asserts the plaintext round-trip:

```text
tests/core/test_temp_password_store.py:158:    async def test_store_and_retrieve_password(self) -> None:
tests/core/test_temp_password_store.py:166:        await store.store(token, password)
tests/core/test_temp_password_store.py:169:        assert result == password
```
*(supports: a shipped regression pins the behaviour the fix removes; it is a blocker, not a gate)*

### SEC-202 — [HIGH] — CONFIRMED IN PLACE

**Anchor:** all four resolve: `src/mkobi/api/routes/auth.py::change_password` (line 648),
`…::_enforce_dual_rate_limit` (line 141), `src/mkobi/models/auth.py::ChangePasswordRequest` (line 196),
`src/mkobi/services/auth_service.py::AuthService.change_password` (line 390).
**Disambiguator:** `"await auth_service.change_password("` occurs at line 676, inside the primary anchor.
**Checked:** static, re-derived here; the input's twelve-attempt and 50 MiB probes were not re-executed.

**Re-derived:** the auth module has exactly five credential-handling routes. Four cross a bound —
`_handle_login` (serving `POST /login` and `POST /login/form`, 5/5 min per identifier and 50/5 min per
peer), `refresh` (10/5 min per cookie digest, 100/5 min per peer, and only when a cookie is presented)
and `register_request` (3/hour per email, 30/hour per peer). `change_password` at line 648 calls
neither `_enforce_dual_rate_limit` nor `AsyncRateLimiter`; no rate-limiter reference occurs anywhere between
lines 648 and 740, and `redis_client` is injected solely for the post-commit revocation write. Every
request therefore reaches `AuthService.change_password`, which executes
`verify_password(current_password, user_obj.password_hash)` — a bcrypt comparison at `SALT_ROUNDS = 12`
— before any refusal. `ChangePasswordRequest.current_password` is a bare `str` (line 199); the two
validators on the model police `new_password` and the confirmation only, so nothing bounds the
pre-hash body inside the application.

```text
141:async def _enforce_dual_rate_limit(
168:        allowed, retry_after = await rate_limiter.check_rate_limit(
205:    await _enforce_dual_rate_limit(
439:    await _enforce_dual_rate_limit(
648:async def change_password(
676:        await auth_service.change_password(
792:    await _enforce_dual_rate_limit(
```
*(supports: four of the five auth surfaces are bounded; the fifth, at 648, is not)*

```text
src/mkobi/models/auth.py:196:class ChangePasswordRequest(BaseModel):
src/mkobi/models/auth.py:199:    current_password: str
src/mkobi/core/security.py:222:    salt = bcrypt.gensalt(rounds=SALT_ROUNDS)
src/mkobi/services/auth_service.py:419:        if not verify_password(current_password, user_obj.password_hash):
```
*(supports: the verified field is unbounded and the comparison it feeds is cost-12)*

**Band:** HIGH retained. The rubric's HIGH clause — "a control that is present, configured and deciding
nothing stands exactly where a decision was required, so the property it names is unprotected" —
describes this precisely: the dual-bound control is present in the module, configured at four sibling
surfaces, and decides nothing at the fifth. Not CRITICAL: the CRITICAL clause is "an authentication
surface drivable without limit"; `change_password` requires a valid access token
(`Depends(get_current_user_dependency)`), so it is not an entry point and nothing here is reachable
without a session. Not MEDIUM: every MEDIUM trigger presupposes a bound that exists and is
mis-scoped; this surface has none.

The input's own comparison ("the sixth login attempt for one identifier and the 51st for one peer")
reproduces from the code: `max_attempts=5` with `peer_max_attempts=50` at lines 210–211. The 512 MB
ceiling it names reproduces as the shipped default (`docker/docker-compose.yml:476`,
`NGINX_CLIENT_MAX_BODY_SIZE: ${NGINX_CLIENT_MAX_BODY_SIZE:-512m}`), and the wrong-current-password
mapping it relies on is pinned in code: `ValueError` from the service becomes
`AppException(ErrorCode.VALIDATION_ERROR)` (422), not 401.

**Limit:** the twelve-attempt timings, the 50 MiB acceptance and the statement that the comparison was
reached on each attempt are the auditor's observations. What is re-derived is that no refusal path
exists before the comparison and that no body bound exists in the process.

**Disposition:** confirmed in place. The remedy is executable and names its targets: call
`_enforce_dual_rate_limit` from `change_password` before `AuthService.change_password` (the endpoint
already injects `redis_client`, and `AsyncRateLimiter` is constructed per request at the sibling
sites), and bound `current_password` by UTF-8 bytes at `MAX_PASSWORD_LENGTH` (`core/security.py:38`,
`= 72`) so the pre-hash body cannot exceed what the hasher represents. The rollout note is accurate:
turning the Nth failure from `422` into `429` leaves
`tests/test_auth_api.py::TestRegistrationApprovalForcePasswordChange::test_password_change_wrong_current_password_returns_422`
(line 634) green because that test sends a single attempt, and the SPA interceptor handles `429` as a
retryable limit rather than a dead session (`shared/api/axiosInstance.ts`: `401` triggers refresh at
line 112; `429` is excluded from the error toast at line 128). The amplifier deferrals are valid —
`EXT-011` (HIGH) and `EXT-013` (MEDIUM) in phase 07's validated report, `OPS-020` (HIGH) in phase 10's —
and none of them is required for the finding to stand.

### SEC-203 — [LOW] — CONFIRMED (band boundary recorded)

**Anchor:** all three resolve: `frontend/src/shared/auth/tokenStore.ts::storeToken` (line 193),
`…::"USE_MEMORY_STORAGE"` (declared line 127), `docker/Dockerfile.frontend.dev::"npm run dev"` (line 33).
**Disambiguator:** `"sessionStorage.setItem(TOKEN_KEY, token)"` occurs at line 197, inside `storeToken`.
**Checked:** static, re-derived here; no browser was launched and no development build was served.

**Re-derived:** `const USE_MEMORY_STORAGE = import.meta.env.PROD` and
`let useDevelopmentStorage = !USE_MEMORY_STORAGE && isBrowser`, so the branch is selected by the
bundler's mode alone. `storeToken` writes `sessionStorage.setItem(TOKEN_KEY, token)` whenever that flag
is true, which is every build that is not Vite's production mode. The shipped development tier is one
of them (`docker/Dockerfile.frontend.dev:33` runs `npm run dev`). No `vite build --mode` other than the
default is shipped anywhere (`docker/Dockerfile:28` runs `npm run build`, i.e. `tsc -b && vite build`),
so no production artefact persists the token.

```text
127:const USE_MEMORY_STORAGE = import.meta.env.PROD
128:let useDevelopmentStorage = !USE_MEMORY_STORAGE && isBrowser
195:  if (useDevelopmentStorage) {
197:      sessionStorage.setItem(TOKEN_KEY, token)
```
*(supports: the storage decision is derived from the build mode, not from a security setting)*

**Band:** LOW retained, with the boundary recorded. The rubric enumerates no band for a client-side
store, and block 3 forbids treating an unenumerated mechanism as a lower band, so the band rests on
effect and blast radius as the phase requires: what persists is a developer's own 15-minute token, in
a store only that developer's page can reach, in a tier no production user runs. The phase's own
documentation rates the same behaviour Medium (`docs/07-frontend/frontend-security.md:38`), and the
rubric's HIGH clause ("a real secret reaches a sink that persists it") would apply literally to any
non-production build; the finding is held at LOW because nothing in present state outside the
development tier persists the token. If a shared non-production tier is ever served to users, this
band is too low and the finding must be re-graded.

**Correction to the evidence fence (not to the finding):** the pasted rows 37–38 of
`docs/07-frontend/frontend-security.md` reproduce the table verbatim except that the document uses a
hyphen ("**Low** - not accessible…") where the fence prints an em dash. The line numbers, the Medium
rating and the `sessionStorage` key all reproduce.

**Disposition:** confirmed in place. The remedy names its targets (`useDevelopmentStorage` behind a
named `VITE_*` constant defaulting to off, plus the storage table in
`docs/07-frontend/frontend-security.md`), which is what `D-15-N` = A requires: "The development branch
is retained behind an explicit, named opt-in flag, not deleted." The finding's corroboration is honest
about being a premise test, not a gate: the shipped suite
`frontend/src/shared/auth/__tests__/tokenStore.test.ts` carries 22 test cases and states the premise in
its own comment ("In test environment (DEV), USE_MEMORY_STORAGE is false, so sessionStorage is used");
a green suite over that premise substantiates nothing about the production property, and the finding
does not claim it does.

## Validation-Level Findings

| ID | Severity | Anchor | Title |
|---|---|---|---|
| VAL-15-001 | LOW | `.ai/audit/15-security-baseline/findings.md::"severity_taxonomy:"` | The front-matter taxonomy path does not resolve |
| VAL-15-002 | LOW | `.ai/audit/15-security-baseline/findings.md::"SECB-1"` | The collision check overstates the surviving marker range |
| VAL-15-003 | LOW | `.ai/audit/15-security-baseline/findings.md::"phase 07 measured the same"` | A cross-phase measurement is attributed to a sibling report that does not contain it |

### VAL-15-001 — [LOW] The front-matter taxonomy path does not resolve

**Observation:** the input sets
`severity_taxonomy: ".codex/audit-phases.md15-audit-security-baseline.md#severity-taxonomy"`. No file
matches that path (`.codex/audit-phases.md15-audit-security-baseline.md` → absent; the `.codex`
directory holds `config.toml`, `agent-permissions.md`, `agents/` and `templates/audit-findings.md`),
so the rubric-of-record the front matter names cannot be opened. The content it stands for does exist
at `.kilo/commands/audit/phases/15-audit-security-baseline.md#severity-taxonomy`, which is the file
this validation graded against.

**Band:** LOW — template metadata that does not resolve, with no consequence for any verdict. The
input followed the shared template literally: `.codex/templates/audit-findings.md` line 7 prescribes
`.codex/audit-phases.md{NN}-audit-{phase-name}.md#severity-taxonomy`, a path shape no file in this
checkpoint satisfies. The same defect is recorded per-phase as `VAL-12-001` and `VAL-FE-001` (phase
13), and set-wide as `VAL-11-010`; this identifier records the phase-15 instance only.

**Disposition:** recorded, not repaired. Neither the raw report, the template nor the phase file is
edited from this run.

```text
$ Test-Path ".codex/audit-phases.md15-audit-security-baseline.md"
False
$ Test-Path ".kilo/commands/audit/phases/15-audit-security-baseline.md"
True
```
*(supports: the declared path does not resolve; the phase file that carries the rubric does)*

### VAL-15-002 — [LOW] The collision check overstates the surviving marker range

**Observation:** the input's "Identifier collision check" says the `SECB-N` series "survives in code
comments and tests (`SECB-1` … `SECB-13`)". The series is real and its markers are load-bearing
provenance, but only `SECB-1`–`SECB-10` are present in the working tree; `SECB-11`, `SECB-12` and
`SECB-13` occur nowhere in `src/`, `tests/`, `docs/`, `frontend/` or `docker/`.

**Band:** LOW — a provenance claim that cannot be reproduced as written, with no consequence for the
ruling it supports. The ruling itself survives: `SEC-20x` is unused anywhere in the tree, so minting
`SEC-201`–`SEC-203` collides with nothing, and the `SECB-` mirror cannot collide with a `SEC-`
identifier.

**Disposition:** recorded, not repaired. The correct statement is "`SECB-1`…`SECB-10` are present;
`11`–`13` are named by the adjudication but carry no marker in this tree". A migration of those markers
is a separate, optional decision.

```text
$ rg -n "SECB-1[1-3]" src tests docs frontend docker
(no output; exit code 1)
$ rg -n "SECB-1[0-3]|SECB-[0-9]+" src tests docs -g "*" -o | Select-Object -Unique
# (one line per distinct marker, quoted from that output)
tests\test_validation_password_echo.py:3:SECB-1
tests\conftest.py:629:SECB-2
src\mkobi\core\security_headers.py:28:SECB-3
tests\test_health.py:5:SECB-4
tests\test_request_boundary_extra_forbid.py:27:SECB-5
tests\test_task_queue.py:366:SECB-6
tests\test_admin_user_management.py:993:SECB-7
tests\test_data_worker.py:1013:SECB-8
tests\test_config.py:2185:SECB-9
tests\test_validators.py:190:SECB-10
```
*(supports: the upper three of the claimed range are absent; the lower ten are present)*

### VAL-15-003 — [LOW] A cross-phase measurement is attributed to a sibling report that does not contain it

**Observation:** the input's "Not verified" paragraph says "The outbound integration telemetry path does
not exist in this tree (phase 07 measured the same)". The first half reproduces — no module under
`src/mkobi/` emits outbound integration telemetry — but the second half does not: neither
`.ai/audit/07-external-boundary/findings.md` nor its validated report mentions telemetry, so the
attribution cannot be inherited.

**Band:** LOW — a claim about a sibling's evidence that cannot be reproduced, with no consequence for a
finding. The scope limit itself stands on this tree; only its provenance is wrong. Had the missing
surface been load-bearing for a finding, this would be MEDIUM under block 7.

**Disposition:** recorded, not repaired. The correct statement is "no outbound integration telemetry
path exists in this tree; phase 07's report does not address it". Nothing in the audits is edited.

```text
$ rg -in "telemetry" .ai/audit/07-external-boundary/findings.md .ai/audit/99-validation/07-external-boundary-validated-findings.md
(no output; exit code 1)
$ rg -in "telemetry|sentry|analytics" src/mkobi -g "*.py"
(no outbound telemetry emitter; matches are SPA route-segment constants and a package model field)
```
*(supports: the absence is true of this tree; the attribution to phase 07 is not)*

## Rejected and Merged Findings

**Rejected:** none. Each of the three audited claims reproduces from the executing path at `d7ff8516`.
**Merged:** none. Candidates considered and declined:

- `SEC-201` and `SEC-202` both touch `AuthService` and both are "the login path's properties not
  applied next door". They are different credentials (a delegated plaintext password at rest vs an
  unbounded verification of a caller's own password), different failure modes and different fixes;
  merging would lose both anchors.
- `SEC-201` and phase 04's `AUTH-012` share the store but not the root cause: `AUTH-012` is that a
  failed store write leaves an approval unrecoverable by the documented route (documentation-side),
  `SEC-201` is that the store holds the credential at all. Cross-reference, not duplicate.
- `SEC-203` and phase 13 (client tier) are adjacent by subject only. Phase 13's validated report
  mentions `shared/auth/tokenStore.ts` in its scope list and files no finding about the storage
  decision, so there is no rival claim and nothing to merge.

## Cross-Finding Analysis

- **Namespace ruling (block 7).** Phase 15 declares `SEC-` in its own `Report Output`. The input mints
  `SEC-201`, `SEC-202`, `SEC-203`; no `SEC-20x` identifier exists anywhere in the tree before this run,
  so the mint is collision-free and reusing `SEC-001` was correctly refused. The stated collision —
  `SEC-004` as a reference in the adjudication register — reproduces
  (`ADJUDICATED-2026-10-03-product-owner-rulings.md:304`). The `SECB-N` markers reproduce as
  `SECB-1`–`SECB-10` and are **load-bearing provenance, not drift**: they are cited from sixteen test
  modules, three source modules (`core/security_headers.py`, `models/user.py`,
  `utils/exceptions.py`), three documents (`docs/SPEC.md`, `docs/05-health/health-api.md`,
  `docs/06-backend/testing.md`) and one Compose override (`docker/docker-compose.override.yml`), each
  beside the behaviour it pins. The ruling is therefore: keep minting from `SEC-20x` for a new
  baseline; treat the `SECB-` markers as a prior generation to be reconciled by a follow-up decision,
  not silently retired. `VAL-15-002` records the one part of the provenance claim that does not
  reproduce.
- **Sibling state.** The input is raw. Raw reports exist for `16`; validated reports exist for `01`–`14`.
  Compared directly: phase `04` (`AUTH-011`, `AUTH-012` confirmed), `07` (`EXT-011` HIGH, `EXT-013`
  MEDIUM confirmed), `10` (`OPS-020` HIGH confirmed), `12` and `13` (no `change_password`,
  `TempPasswordStore` or `tokenStore` finding), `11` and `14` (template contract), `16` by subject grep
  (no overlap). No sibling makes a rival claim about any `SEC-` subject, and no sibling uses the `SEC-`
  prefix.
- **Deferral references are valid.** Every identifier the input defers to exists and is confirmed in
  its own validated report; none of them is re-filed here, and none is required for a finding to stand.
  The one scope limit that does not corroborate is the attribution of the absent outbound telemetry
  path to phase 07: no `src/` module emits outbound integration telemetry (the substance holds), but
  neither phase 07's raw nor its validated report mentions telemetry at all, so "phase 07 measured the
  same" is an inherited claim that does not reproduce (`VAL-15-003`).
- **Seam check (this phase's own obligation).** Every finding falls inside the input's declared Scope
  paragraph: `SEC-201` in "the temporary-credential store and both issuance paths", `SEC-202` in "the
  attempt-bound inventory across all thirteen registered route modules" (thirteen reproduce —
  `app.py:320–332`), `SEC-203` in "the browser-resident credential store". Zero findings filed outside
  the declared scope.
- **Ownership.** `SEC-201` is phase 15's by its own scope paragraph ("what credential material the
  store holds" is 15's) even though key composition is 10's and issuance is 04's — the input records the
  split correctly. `SEC-202` is phase 15's under block 4 ("whether a surface is rate-bounded at all is
  this block's"), and phase 04's validated report files no competing bound finding. `SEC-203` is phase
  15's under block 1 (the browser-resident tier); block 3's "browser-side sink is 13's" covers log
  sinks, not storage, so it does not move the finding.
- **Does the input rest on its own declared blocks (block 9).** Yes. All three findings arise from
  blocks the phase file names — 1 (`SEC-203`), 2 (`SEC-201`), 4 (`SEC-202`) — and each is supported by
  its own anchored evidence plus a reproduced observation, not by the report's declared block list
  alone. No finding arrives from an angle the blocks do not name. The input's own pre-pass does not
  state the mechanism that produced any finding as expected and then find it; the closest case is
  block 2, which names the cleartext-at-rest shape as a finding trigger and then reports it.
- **Vacuous-control angle (block 2), applied.** Controls the findings lean on: the `rg` read of
  `TempPasswordStore.store` (exists; examines the one write site; a hit decides); the shipped Redis
  configuration (exists in three Compose files; none authenticates; the absence decides); the rate-limit
  call-site inventory in `auth.py` (exists; five credential routes enumerated, four bounded; the
  omission decides); the body-bound search (`ChangePasswordRequest`; one model, two validators, neither
  on `current_password`; decides); the header builder (`core/security_headers.py`; three universal
  headers plus a production-only pair; decides the block-8 pass); the `client-errors` bounds (two named
  constants, four capped fields, one declared-length refusal; decides the block-5 pass). No claim
  in this input rests on a control that examined zero items. The narrowest is block 3's runtime-log
  count — three `grep -c` zeros over one instance's log for one probe sequence — which is corroborated
  by a static sink reading (the retrieval handle logged as `token[:8]`, the durable message a fixed
  sentence, `UserRead` carrying no hash), so the green does not carry any finding on its own. The one
  control that is green while deciding nothing is the shipped frontend suite: it passes against the
  development premise; the input says so and does not use it as proof.
- **Shared angles (block 11).** The vacuous-control angle is bound by name in phases 09 and 10, and
  explicitly disclaimed as 99's in 02 and 08; phase 15 does not bind it by name, and its block 2 and
  block 4 ask the same three questions in their own words ("what it is stored as, for how long, what a
  read does to it"; "derive, do not assume, the inventory … whether any bound is applied"). No phase
  claims an angle it does not bind, and no angle is cited with no definition. The cross-resource
  side-effect angle is present in phase 15's own words where `TempPasswordStore.store` is a
  non-transactional side effect that runs after the database commit, with `AuthService`'s docstrings
  naming the ordering; the live instance belongs to 03/04 and is deferred, as the input states.
- **Template contract.** Phase 15's `Report Output` names `.ai/audit/templates/audit-findings.md`,
  which does not exist (`Test-Path` → `False`); the template actually used is
  `.codex/templates/audit-findings.md`, and phase 99's block-8 description of it (six front-matter
  fields, six per-finding fields, a `Zone` field quoted verbatim) matches neither — the resolving
  template carries seven front-matter fields and eleven per-finding fields with no `Zone`. That is the
  same root cause already recorded as `VAL-11-010` in the phase-11 validated report and `VAL-10-101`
  for the path, so no duplicate identifier is minted here. Against the resolving template the input is
  compliant: seven front-matter fields present (one not resolving, `VAL-15-001`), eleven per-finding
  fields present for each of three findings (33/33 slots), no line number used as a locator, no
  passing check dressed as a finding, an empty-state string correctly omitted because findings exist,
  and every `Checked: ran` claim carrying a pasted fence.
- **Absence of a rival reading for `SEC-201`'s band.** No sibling report grades the cleartext
  credential in the cache; phase 04's `AUTH-012` is the documentation half of the same store and does
  not grade its contents. The re-grade therefore conflicts with nothing in the set.

## Fix Order and Roadmap

- **Dependencies:** `SEC-201` first, and alone: it changes the store's write and read contract
  (`TempPasswordStore.store` no longer receives the credential; retrieval is routed to the issuing
  process), so any later change to the retrieval API would have to be made twice. `SEC-202` and
  `SEC-203` are independent of it and of each other; either can land first.
- **`SEC-201` shape.** Per `D-15-C`/`D-15-D` = B: keep a token-to-handle entry only, keep the
  credential in the issuing process, and land authenticated Redis as one commit across app, worker and
  healthcheck. `AuthService.reset_password_admin` and `AuthService.approve_registration_request` stop
  passing the password into the store. The loss window must be stated as a number derived from the
  current TTL in the release note, and approved-but-unclaimed registrations must be named there.
- **`SEC-202` shape.** Enroll `change_password` in `_enforce_dual_rate_limit` before
  `AuthService.change_password`, keyed on the authenticated user id and the peer; bound
  `ChangePasswordRequest.current_password` at `MAX_PASSWORD_LENGTH` bytes and refuse rather than
  truncate. Both targets exist and neither is under a concurrent change.
- **`SEC-203` shape.** Introduce one named `VITE_*` constant that defaults to off and gate
  `useDevelopmentStorage` on it, then name the flag in the storage table of
  `docs/07-frontend/frontend-security.md` so the document and the code agree.
- **Documentation pass (independent, one edit each):** the stale rate-limit row for
  `/upload/:dashboard_id/process` in `docs/08-security/security-overview.md` and the absent
  `change-password` row belong to whichever phase owns documentation accuracy; `SEC-202`'s own fix
  makes the second row true again.
- **Merge/conflict summary:** no two findings share a root cause; no conflicting evidence; the only
  cross-phase conflicts are the amplifiers already owned elsewhere (`EXT-011`, `EXT-013`, `OPS-020`) and
  the store's key composition (`10`) — none re-filed.

## Rollout Safety

- **`SEC-201` — the contract change loses live handles.** A token minted before the deploy is not
  readable after it; the ruling accepts a bounded window and requires the number to be derived from
  `TEMP_PASSWORD_TTL_SECONDS` (86400 s) and printed in the release note. The retrieval contract must
  keep the three behaviours `tests/api/test_temp_password_retrieval.py` pins — single use
  (`test_retrieve_temp_password_single_use`, line 124), admin-only
  (`test_retrieve_temp_password_non_admin_forbidden`, line 174) and store-fault `503`
  (`test_retrieve_temp_password_store_fault_returns_503`, line 248) — and
  `tests/core/test_temp_password_store.py::TestTempPasswordStore.test_store_and_retrieve_password`
  (line 158) must be replaced in the same commit, because it asserts the plaintext round-trip that the
  fix removes.
- **`SEC-201` — authenticated Redis is not a temp-store-only change.** The decision couples one commit
  across app, worker and healthcheck because the same Redis instance also holds the rate-limit counters
  and the revocation markers. Deploying the credential change without the authentication change, or
  the reverse, turns every Redis-backed path into a fault: the rate limiter answers per
  `rate_limiter_fail_closed`, and the revocation reads raise `RevocationStoreUnavailableError` → `503`.
  The release order is therefore Redis and all consumers together, and the window must be announced,
  not discovered.
- **`SEC-202` turns the Nth failure from `422` into `429`.** `test_auth_api.py` line 634 stays green
  because it sends one attempt; the SPA treats `429` as a retryable limit (`axiosInstance.ts:128`), so
  no client change ships with it. Adding a byte bound can refuse a client that pads the field; no
  shipped caller does, and `MAX_PASSWORD_LENGTH` is already the mint-side rule, so the bound makes the
  verify path match the mint path rather than introducing a new one.
- **`SEC-203` changes nothing on the wire.** With the flag off in a development build a reload loses
  the in-memory token; the silent-refresh path (`shared/api/refreshHandler.ts`, reached from the `401`
  arm at `axiosInstance.ts:112`) is what restores the session. That restoration was not exercised
  here; it is the one behavioural assumption in this finding that a reviewer should re-check in a
  browser before shipping the flag.
- **`VAL-15-001`/`-002`/`-003`** change no runtime behaviour. They are corrected in whatever follow-up
  touches the audit artefacts, never by editing the raw report.

## Execution Validation

| Finding | Target resolved | Remedy executable | Dependencies / order | What executing it disturbs |
|---|---|---|---|---|
| SEC-201 | yes (`TempPasswordStore.store`/`retrieve`, both `AuthService` issuance paths, the Compose `redis` service) | yes — ruled as `D-15-C`/`D-15-D` = B | first and alone; authenticated Redis lands as one commit across app, worker, healthcheck | the store contract and one shipped test; a bounded window of unreadable pre-deploy handles; every Redis consumer during the auth switchover |
| SEC-202 | yes (`change_password`, `_enforce_dual_rate_limit`, `ChangePasswordRequest.current_password`) | yes — both halves name existing symbols | independent; can land first | the Nth failure's status code (`422` → `429`); a padded `current_password` is now refused |
| SEC-203 | yes (`useDevelopmentStorage`, `docs/07-frontend/frontend-security.md` storage table) | yes — one `VITE_*` constant defaulting off | independent | a development reload without the flag relies on the refresh path |
| VAL-15-001 | yes (front-matter field in the next report under the same template) | yes — repoint to the phase file's anchor, or fix the template once | after the template ruling (`VAL-11-010`) | nothing at runtime |
| VAL-15-002 | yes (the collision-check sentence) | yes — state the observed range | follow-up with `VAL-15-001` | nothing |
| VAL-15-003 | yes (the "Not verified" attribution) | yes — drop the sibling attribution, keep the scope limit | follow-up with `VAL-15-001` | nothing |

No recommendation in the input is a bare "be more careful": each names a symbol, a file or a document.
`SEC-201` is the only remedy that changes a stored contract, and it is the one the project has already
adjudicated.

## Warnings

- **The re-grade changes priority, not the defect count.** `SEC-201` is now the only CRITICAL item in
  this phase and should lead its remediation queue; leaving it in the HIGH band would place a plaintext
  working credential behind items with a smaller blast radius.
- **The remediation for `SEC-201` starts from a shipped test that asserts the defect.** Replacing
  `test_store_and_retrieve_password` is part of the fix, not a later cleanup; a fix that keeps it green
  has not changed the stored value.
- **Authenticated Redis is a cross-process coupling, not a store-local flag.** Treating it as part of
  the store change without the worker and healthcheck in the same commit produces `503` on revocation
  reads and rate-limit behaviour that follows `rate_limiter_fail_closed`.
- **`SEC-203`'s band depends on the deployment surface staying as it is today.** The rubric's HIGH
  clause for "a real secret reaches a sink that persists it" would apply to any non-production build
  that serves users; if a staging tier is introduced, the finding must be re-graded, not re-described.
- **Documentation is behind in two places, both named by the input and neither filed.** The
  rate-limit table in `docs/08-security/security-overview.md` documents `/upload/:dashboard_id/process`,
  which no route serves (`api/routes/upload.py` declares no such path), and omits `change-password`,
  which has no bound to document until `SEC-202` lands. Line 226's "never plaintext" is true of the
  stored *record* and line 346's "stores passwords in Redis" is true of the *credential*; read together
  they are correct, which is why the input's "silent on the credential at rest" phrasing was corrected
  rather than treated as a documentation defect.
- **The store's own docstring will be stale after the fix.** `TempPasswordStore`'s "Accepted risk"
  section argues the absolute-TTL-only window under `D-06-G` and states "the token is never persisted";
  after `D-15-C`/`D-15-D` lands, the class must also state that no credential enters the store. Until
  then the docstring is accurate.
- **Runtime figures are the auditor's.** No measurement in this input was re-executed; the findings
  survive on the executing path, but any plan that quotes "~185 ms", "659 ms" or "TTL 86396" as its own
  measurement must re-measure.

## Required Fixes

1. Record `SEC-201` at CRITICAL in the roadmap that consumes this set; do not edit the raw report.
2. When `SEC-201` is carried into a plan, drop the two sentences this report refuted (single-read
   because of the pipeline; the store "not caller-reachable") and keep the finding.
3. Replace `tests/core/test_temp_password_store.py::TestTempPasswordStore.test_store_and_retrieve_password`
   in the same commit that removes the plaintext from the store.
4. Enroll `change_password` in the dual bound and bound `ChangePasswordRequest.current_password` at 72
   UTF-8 bytes (`SEC-202`).
5. Gate `useDevelopmentStorage` behind a named `VITE_*` constant that defaults to off (`SEC-203`,
   `D-15-N` = A).
6. Correct the front-matter taxonomy path in the next report written under this template
   (`VAL-15-001`), state the observed `SECB-` range (`VAL-15-002`), and drop the phase-07 attribution
   of the absent telemetry path (`VAL-15-003`) — all in a follow-up that touches the audit artefacts,
   never by editing the raw report.

## Advisory Recommendations

- Land Redis authentication with an explicit password sourced from settings and referenced by the
  worker and healthcheck in the same commit, and add one regression that reads the key directly
  (`test_store_holds_no_credential_material`) so the property is pinned by a test, not by the store's
  shape.
- Give `TempPasswordStore` a docstring statement of what it may hold, and keep the existing
  write/read asymmetry (fail-open write, fail-loud read) — it is a deliberate and tested contract.
- When a non-production tier is next designed, derive token storage from an explicit setting rather
  than from the bundler's mode, so `SEC-203`'s class cannot return under a different build flag.
- Hand the two documentation rows to the documentation owner in one edit; do not fold them into
  `SEC-202`'s code change.

## Appendices

### Appendix A — Reproductions performed by this validation

```text
$ git rev-parse --short HEAD
d7ff8516
$ git status --porcelain
 M docs/06-backend/configuration.md
 M docs/99-reference/configuration-reference.md
?? .ai/audit/
```
*(supports: the input's `code_ref` is HEAD; nothing the findings cite is modified)*

```text
$ rg -n "verify_password\(" src/mkobi -g "*.py"
src/mkobi/services/auth_service.py:215:            verify_password(password, _DUMMY_PASSWORD_HASH)
src/mkobi/services/auth_service.py:218:        if not verify_password(password, user_obj.password_hash):
src/mkobi/services/auth_service.py:419:        if not verify_password(current_password, user_obj.password_hash):
src/mkobi/core/security.py:228:def verify_password(password: str, hashed_password: str) -> bool:
```
*(supports `SEC-202`: three comparison call sites, all in `AuthService` — the equal-cost dummy at 215,
the login comparison at 218 and the change comparison at 419; the login route is bounded, the change
route is not)*

```text
$ rg -n -A12 "^\s*redis:" docker/docker-compose.yml
266:  redis:
267-    # Pinned by digest (resolved from the registry on 2026-10-05 …
269-    image: redis:7.4-alpine@sha256:858f009f9709ce576febc734aa78b8f6d624b82571f9ddb6bda4377c833b3499
270-    volumes:
271-      - redis_data:/data
272-    restart: unless-stopped
273-    healthcheck:
274-      test: ["CMD", "redis-cli", "ping"]
```
*(supports `SEC-201`: no `command`, `requirepass` or environment on the production Redis service; the same holds in the override and test definitions, which declare only image, volume and healthcheck)*

```text
$ rg -n "client_max_body_size" docker/nginx/nginx.conf.template
47:        client_max_body_size ${NGINX_CLIENT_MAX_BODY_SIZE};
$ rg -n "NGINX_CLIENT_MAX_BODY_SIZE:" docker/docker-compose.yml
476:      NGINX_CLIENT_MAX_BODY_SIZE: ${NGINX_CLIENT_MAX_BODY_SIZE:-512m}
```
*(supports `SEC-202`'s "only the edge's 512 MB ceiling caps it")*

```text
$ rg -n "MAX_CLIENT_ERROR_FIELD_LENGTH =|MAX_CLIENT_ERROR_BODY_BYTES =" src/mkobi/models/data.py
55:MAX_CLIENT_ERROR_FIELD_LENGTH = 32768
61:MAX_CLIENT_ERROR_BODY_BYTES = 262144
$ rg -n "max_attempts=" src/mkobi/api/routes/client_errors.py src/mkobi/api/routes/upload.py
src\mkobi\api\routes\client_errors.py:108:    allowed, retry_after = await rate_limiter.check_rate_limit(rate_limit_key, max_attempts=100, ttl=3600)
src\mkobi\api\routes\upload.py:208:            max_attempts=100,
```
*(supports the block-5 pass the input reports for the anonymous client-error surface; no finding hidden there)*

```text
$ rg -n "nosniff|mode=block|Referrer-Policy|Strict-Transport-Security|Content-Security-Policy" src/mkobi/core/security_headers.py
34:        "X-Content-Type-Options": "nosniff",
35:        "X-XSS-Protection": "1; mode=block",
36:        "Referrer-Policy": "strict-origin-when-cross-origin",
50:    - Strict-Transport-Security: Enforces HTTPS connections (HSTS) - production only
51:    - Content-Security-Policy: Prevents XSS and injection attacks (CSP) - production only
76:            response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
77:            response.headers["Content-Security-Policy"] = "default-src 'self'"
```
*(supports the block-8 pass: three universal headers, the production-only pair gated on `EnvironmentEnum.PRODUCTION`)*

```text
$ rg -n "^status|status ===" frontend/src/shared/api/axiosInstance.ts
112:    if (status === 401) {
128:    if (status && status !== 429 && !config?.skipErrorToast && …) {
$ rg -c "^\s*(it|test)(\.each)?\(" frontend/src/shared/auth/__tests__/tokenStore.test.ts
22
```
*(supports `SEC-202`'s rollout note and `SEC-203`'s corroboration count; the suite was not executed)*

### Appendix B — Coverage ledger (residual footer)

| Block examined | Item count reached | Outcome |
|---|---|---|
| 1. Claim re-derived from the executing path | 3 findings · 11 anchors · 3 disambiguators | 11/11 anchors resolve; 3/3 disambiguators found inside their primary anchor; 3 claims tested on their own terms; 2 supporting sentences corrected (both in `SEC-201`) |
| 2. Vacuous-control angle and its bindings | 6 controls · 2 angle definitions | all six controls the findings lean on exist, declare a scope and examined at least one item; 0 green over zero items; the one control that is green while deciding nothing is the shipped frontend suite, which the input discloses as a premise test rather than a gate |
| 3. Grade against the audited phase's rubric | 3 findings | 2 retained (`SEC-202` HIGH, `SEC-203` LOW) · 1 re-graded (`SEC-201` HIGH → CRITICAL) · 0 graded below the rubric without correction |
| 4. Which side moves | 3 findings | 3 code-load-bearing · 0 documentation-load-bearing · 0 re-typed · 0 merged · 0 not substantiated |
| 5. Whether the recommendation can be carried out | 3 recommendations + 1 remediation blocker | 3 executable, each naming an existing symbol; 0 unusable; `SEC-201` depends on the `D-15-C`/`D-15-D` shape and on one commit spanning app/worker/healthcheck |
| 6. Cross-phase conflict, ownership, seam | 3 findings · 7 sibling reports · 1 seam check | 0 filed outside the input's declared scope; 0 rival claims; 3 adjacent-owner cross-references (`04`, `07`, `10`) accepted as written; 1 inherited sibling claim not reproducible (`VAL-15-003`) |
| 7. Finding-ID namespace | 1 prefix · 3 minted · 1 prior reference · 10 in-source markers | no collision; 1 provenance claim not reproducible (`VAL-15-002`); ruling: continue `SEC-20x`, keep `SECB-` markers as provenance |
| 8. Shared findings template | 7 front-matter fields · 11 per-finding fields × 3 · 1 empty-state rule | 6/7 front-matter fields honest (`severity_taxonomy` does not resolve, `VAL-15-001`); 33/33 per-finding slots present; no line number used as a locator; empty-state rule correctly not used; `Zone` field mandated nowhere in the resolving template |
| 9. Does the input rest on its own declared blocks | 3 findings | 3/3 rest on blocks the phase file names (1, 2, 4) plus anchored evidence; 0 from an unnamed angle |
| 10. Validated report as an artefact | this report | every audited ID preserved and carrying a disposition; tally 3 = 1 + 1 + 1; audited and validation identifiers in separate tables |
| 11. Shared angles defined once | 2 angles · 4 binding phases (09, 10 bind; 02, 08 disclaim) | no drifted binding; phase 15 asks both questions in its own words without binding either by name; no angle cited with no definition |

**Not settled here, and why:** every runtime observation the input reports is un-re-derived because no
application instance, Redis, database or browser was started and no test runner was invoked — the
`redis-cli` plaintext read and `TTL 86396` (`SEC-201`), the twelve `422` attempts and the 50 MiB body
(`SEC-202`), the second-retrieval `404`, the `22 passed` frontend run (`SEC-203`), the block-3 log
counts, the block-5 live `/openapi.json` enumeration and the block-8 live header classes. The
defects themselves were settled from the executing path, and the config-derived facts that stand in
for the measurements are quoted in Appendix A. One behavioural assumption is left untested: that the
silent-refresh path restores a session after a reload in a development build with the flag off.

### Appendix C — Finding-ID namespace record

```text
declared prefix (phase 15 Report Output):   SEC-
minted by this input:                       SEC-201, SEC-202, SEC-203
SEC-20x occurrences before this run:        none (rg over the whole tree)
prior-generation reference:                 SEC-004 — ADJUDICATED-2026-10-03-product-owner-rulings.md:304
in-source markers:                          SECB-1 … SECB-10 (16 test modules, 3 source modules,
                                            3 documents, 1 Compose override)
claimed but absent:                         SECB-11, SECB-12, SECB-13
validation-level identifiers minted:        VAL-15-001, VAL-15-002, VAL-15-003
                                            (separate namespace, separate scale)
collisions:                                 none
```
*(supports the block-7 ruling; the `VAL-` identifiers join the set-wide namespace used by phases 01–14)*

### Appendix D — Anchor resolution inventory

```text
SEC-201  src/mkobi/core/temp_password_store.py::TempPasswordStore.store                       ok (91)
SEC-201  src/mkobi/core/temp_password_store.py::TempPasswordStore.retrieve                    ok (125)
SEC-201  src/mkobi/services/auth_service.py::AuthService.reset_password_admin                  ok (461)
SEC-201  src/mkobi/services/auth_service.py::AuthService.approve_registration_request          ok (548)
SEC-202  src/mkobi/api/routes/auth.py::change_password                                        ok (648)
SEC-202  src/mkobi/api/routes/auth.py::_enforce_dual_rate_limit                               ok (141)
SEC-202  src/mkobi/models/auth.py::ChangePasswordRequest                                      ok (196)
SEC-202  src/mkobi/services/auth_service.py::AuthService.change_password                       ok (390)
SEC-203  frontend/src/shared/auth/tokenStore.ts::storeToken                                   ok (193)
SEC-203  frontend/src/shared/auth/tokenStore.ts::"USE_MEMORY_STORAGE"                         ok (127)
SEC-203  docker/Dockerfile.frontend.dev::"npm run dev"                                        ok (33)
```
*(supports: every anchor the input cites resolves at the commit it names; line numbers are quoted from
tool output here and are not used as locators anywhere above)*

