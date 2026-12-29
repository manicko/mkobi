# Validation report — execution batch 512 rework members 565 and 566: PR #9 review findings F-PR9-REVIEW-HEAD-SHA-01 and F-PR9-REVIEW-APP-JWT-02 (PERF-04, OBJ-033)

- **Agent:** `validator` (independent batch Validator, subagent lane of an `implement-multiple-tasks` session)
- **Date:** 2026-12-28
- **Pinned validation revision:** `5fb2927e0b52f5fbcaf653a7b16c61d21e7bd0d3` (HEAD; `git rev-parse HEAD`), branch `worktree/mkobi-misty-pixel-73a051f6`, `git status --short` empty before and after every check
- **Observed worktree:** `C:\py_dev\mkobi\.worktrees\misty-pixel` (linked worktree; primary checkout `C:/py_dev/mkobi` at `0176c88fe6fbf16af50904408c4dc48fcc83fe7c` on `main`)
- **Revision pins reviewed:** base / PR #9 head `53d7365c95baeede6fecef73ead718d87da52350`; REPLAN `20866de3241d7d5577e8b862226be98a7faaf295`; implementation 565 `6a131f82da18d8d00b3b8c62717989003d11dfde`; closure 565 `bb026bf58031ff43621022b1cd909b83eadced5f`; implementation 566 `f3bdb609df0d4786010d3345cd6980fbb525b1ec`; closure 566 `5fb2927e0b52f5fbcaf653a7b16c61d21e7bd0d3`
- **Validated unit:** batch-512 members `565` and `566` (dispatched through parent `512`, never as independent tasks). Parent `512` stays `in-progress`; sibling `518` stays `pending`.
- **Read-only statement:** this report is **read-only evidence**. No source, test, task record, plan, doc, roadmap, milestone, objective or Git state was modified. The only durable file written is this report. Scratch was limited to `.ai/tmp` (one temporary parity script, removed after use; `git status --short` stayed empty). No commit, push, merge, dispatch, rule-set/settings change, remote write, or secret / operator `.mkobot` file read or decryption was performed.
- **Acceptance authority:** milestone/objective acceptance remains the maintainer's (and the Product Owner's for any live publication). This validator accepts or rejects the reviewed rework batch only; it never accepts or closes milestone `PERF-04`, objective `OBJ-033`, parent batch `512` or member `518`.

---

## 1. Overall verdict

| Axis | Verdict | Basis |
| --- | --- | --- |
| **Delivery** | **ACCEPTED** | Both P1 findings are demonstrably closed by the delivered code, not by the implementor's summary: mandatory reviewed head SHA binding with a typed fail-closed mismatch, and `Authorization: Bearer` on exactly the three App-JWT requests with the installation-token `gh` transport, operation-local credential, allowlist scheme binding and trusted-module provenance intact. Closure blocks are well-formed and truthful; both closure helpers verify; no unrelated change; parent/sibling/held records preserved. |
| **Quality** | **ACCEPTED** | Layered, typed, fail-closed design. Per-path authorization-scheme binding in the fixed allowlist; fixed host `api.github.com` with default TLS verification, no redirect following, bounded timeout, sanitized error mapping and `finally` connection close; no new dependency, module, service, daemon or workflow; publish remains bound to the reviewed SHA while every PERF-R24/560 check stays in force. Non-blocking advisories only. |
| **Evidence** | **ACCEPTED** | 150 focused tests (118 + 32) re-run and passed at the pin, plus planning docs 33, roadmap render 41, architecture hygiene 9, roadmap-check 0 fail, scoped ruff clean, role-text parity identical. New tests are meaningful positive and negative controls; the four removed assertion lines are replaced by equal-or-stronger assertions; no test deleted. Counts are arithmetically consistent with the recorded baseline (109 → 128 → 150). No live check run, live issuance or live client proof claimed. |

### **Overall verdict: `ACCEPTED WITH ADVISORIES`**

Blocking findings: **none** (`critical`: 0; `major`: 0). Non-blocking items are in §10–§11 and do not require rework of `565` or `566`.

---

## 2. Finding resolution validation (independent of the implementor's summary)

### 2.1 `F-PR9-REVIEW-HEAD-SHA-01` — publish never bound the verdict to the reviewed head SHA

| Required outcome | Evidence at `5fb2927e` | Status |
| --- | --- | --- |
| Mandatory `--head-sha` (40-hex) | `.ai/tools/review_command.py:727` `publish.add_argument("--head-sha", type=_head_sha_argument, required=True)`; `:700-705` `_head_sha_argument` fullmatches `_SHA40 = re.compile(r"[0-9a-f]{40}")` (`:40`), lowercase only | PASS |
| Validated before any credential is acquired | `main()` parses argv (`review_command.py:752-756`) before trust resolution (`:759-761`) and before any transport/issuer construction (`:762-812`); programmatic path: `_validate_publish_inputs` (`:564-582`) validates `head_sha` (`:569-572`, `UsageError`) and runs at `run_publish` `:600` before `resolve_trusted_command` `:601-605` and before `issuer.acquire` `:609`. Tests assert `issuer.acquire_calls == 0` and `transport.calls == []` (`test_publish_refuses_a_missing_or_malformed_head_sha_before_credentials`, `tests/test_review_command.py:1534`; CLI 7-case control `:875`) | PASS |
| PR head read from the API and compared with `--head-sha` | `run_publish` `:621-622`: `target = _publication_target(github.pull_request(token, pr), pr)` then `_verify_reviewed_head(target.head_sha, head_sha)` | PASS |
| Mismatch fails closed, typed refusal naming both SHAs, publishes nothing | `_verify_reviewed_head` `:383-389` raises `HeadShaMismatchError(review_gh.OperationRefusedError)` (`:66-67`) whose message contains both `reviewed_head_sha` and `pull_head_sha` ("restart the review on the current head and publish nothing"); the raise precedes `compare`, `check-runs` reads, the re-read and `create_check_run` (`:623-646`). Tests: `tests/test_review_command.py:1557` (only `installation/repositories` and the PR read; no `POST …/check-runs`; credential absent from env afterwards) and `:1588` (reviewed SHA equal to a prior head while the PR head moved past → same typed refusal, GET-only) | PASS |
| Head that moved **after** review is refused | `test_publish_refuses_a_reviewed_sha_the_pull_request_head_moved_past` (`:1588`) and the Windows CLI end-to-end `test_publish_refuses_a_reviewed_head_mismatch_with_mocked_gh_child` (`:2403`: exit 1, `HeadShaMismatchError`, both SHAs in stderr, stdout empty, no check-run request, store still only the two enrollment files) | PASS |
| Published check run `head_sha` is the reviewed SHA | `create_check_run(token, head_sha=head_sha, …)` `:641-646` (the parameter is the reviewed SHA); result `head_sha` `:656`; `_verify_created_check_run(created, head_sha, conclusion)` `:647`. Positive control `test_publish_binds_the_verdict_to_the_reviewed_head_sha` (`:1479`) uses a distinct `REVIEWED_SHA` and asserts compare URL, check-runs URL, re-read, POST body and result are all bound to `REVIEWED_SHA` | PASS |
| Every PERF-R24/560 publication check stays in force, unweakened | Unchanged in code: `_publication_target` `:365-380`, `_target_problem` `:351-362`, `_main_ref_sha` `:392-401`, `_verify_up_to_date` `:404-417`, `_verify_required_checks` `:427-457` (`REQUIRED_CI_CONTEXTS` from `review_gh.REQUIRED_CI_CONTEXTS` with `app.id == GITHUB_ACTIONS_APP_ID` 15368, `head_sha == head_sha`, completed, success), immediate pre-write re-read `:628-633` (`HeadMovedError`), `assert_clean` `:634`/`:648`, token freshness re-check `:610`/`:635`, token-in-summary refusal `:613-617`/`:636-640`, summary bounds `:574-582`, `_verify_created_check_run` `:460-487` (App 6375994, name, SHA, completed, conclusion). Only ordering change: the head the checks are bound to is now the reviewed SHA proven equal to the API head | PASS |

### 2.2 `F-PR9-REVIEW-APP-JWT-02` — App JWT requests used the `token` scheme through `gh`

| Required outcome | Evidence at `5fb2927e` | Status |
| --- | --- | --- |
| `Authorization: Bearer <jwt>` on the three App-JWT requests | `.ai/tools/review_gh.py:58-62` `AuthScheme(BEARER="Bearer", TOKEN="token")`; `:359-402` `_run_app_jwt` builds headers `:360-365` with `"Authorization": f"{AuthScheme.BEARER.value} {jwt_token}"`, `Accept`, `X-GitHub-Api-Version`, `User-Agent`, `Content-Type` only on the POST with a JSON body; fixed host `GITHUB_API_HOST = "api.github.com"` (`:48`) via `http.client.HTTPSConnection(..., timeout=self._timeout, context=ssl.create_default_context())` (`:352-357`) | PASS |
| Never the `token` scheme, and scheme bound per path | `_APP_JWT_PATHS` (`:87-93`) is exactly `GET app`, `GET repos/manicko/mkobi/installation`, `POST app/installations/[1-9][0-9]*/access_tokens`; `_requires_app_jwt` (`:227-229`); `validate_request` (`:257-264`) raises `ForbiddenOperationError` when `request.auth is not required`; the three methods pass `auth=AuthScheme.BEARER` (`:513-543`); `run()` dispatches `BEARER` to `_run_app_jwt` and everything else to `_run_gh_child` (`:342-350`). Controls: `test_review_allowlist_binds_each_path_to_its_authorization_scheme` (`tests/test_review_command.py:707`, 7 wrong-scheme cases), `test_bearer_request_outside_the_allowlist_or_without_token_is_refused` (`:1740-1750`), header assertions in `TestAppJwtBearerTransport` (`:1752-1830`) | PASS |
| Installation-token ops keep the approved `gh` child transport | `_run_gh_child` (`:404-454`) unchanged: allowlisted path, `--method`, `-f` query pairs only on GET, `--input -` JSON on stdin, `GH_TOKEN` = installation token, `GH_HOST=github.com`, `GH_REVIEW_TOKEN` deliberately absent (`:426`), bounded timeout + kill + `CleanupError` | PASS |
| The App JWT never reaches the `gh` child or argv | `AppIssuer.acquire` (`review_credentials.py:425-442`, untouched) passes the JWT only to `get_authenticated_app` / `get_repository_installation` / `mint_installation_token`, which are `BEARER`; `run` returns before `_run_gh_child` for `BEARER`; the installation token never enters a Bearer header (`installation_repositories` `:545-546` is `TOKEN`). Tests: e2e `tests/test_review_command.py:2265` asserts `all(not call["token_is_jwt"] for call in calls)`, `all(call["path"] not in app_jwt_paths …)`, `all(not call["token_in_argv"] …)`, six Bearer HTTPS calls with JWT shape and no installation token; `test_gh_child_gets_only_operation_gh_token_and_no_secret_in_argv` (`:1668-1705`) asserts the injected HTTPS endpoint receives zero calls | PASS |
| Credential boundary and secret hygiene | JWT exists only in the per-request `headers` dict; no logging (no `print`/logger in the three modules); no disk write; no environment variable; `CredentialBoundary` (`review_command.py:250-304`) untouched. e2e `_assert_no_jwt_or_token_leak` (`tests/test_review_command.py:2239-2244`) asserts no `"eyJ"`, no `"Bearer "` and no `FAKE_TOKEN` in enroll/preflight/publish stdout+stderr, `calls.jsonl`, `https_calls.jsonl`, and both store files | PASS |
| Bounded timeout and sanitized fail-closed mapping | timeout on the connection (`:355`) → `TimeoutError` → `RequestTimeoutError` (`:148-149`, `:388-392`, message "bounded timeout … nothing was published"); other `OSError`/`HTTPException` → `OperationRefusedError` (`:393-397`); non-2xx → `_raise_for_http_status` (`:285-299`: 401 `InvalidCredentialError`, 403 `ForbiddenOperationError`, other `OperationRefusedError`, all "no fallback credential is used", no body echo); `finally: connection.close()` (`:398-399`); empty/non-JSON/non-object bodies are `ProtocolError` (`:502-510`). Tests `:1827-1920` | PASS |
| Trusted command provenance covers every loaded production module | `TRUSTED_MODULES = ("review_command.py", "review_gh.py", "review_credentials.py")` (`review_command.py:31-35`); `resolve_trusted_command` diffs all three against the pinned `main` revision (`:222-237`). No new production module was added (`review_gh.py` includes: `http.client`, `ssl`, `json`, `os`, `re`, `shutil`, `subprocess`, stdlib + `enum`, `typing`, `dataclasses`, `pathlib`). New control `test_modified_transport_module_refuses_before_credentials` (`tests/test_review_command.py:539`) tampers `review_gh.py` and asserts `UnsafeCheckoutError` with zero credential acquire and zero transport calls | PASS |
| No new dependency, service, daemon or workflow | `git diff --name-only 53d7365c..HEAD` contains no `pyproject.toml`, lockfile, requirements, workflow, `.github`, `Makefile.ps1`, manifest or `CODEOWNERS` path (empty match); `git diff --stat 53d7365c..HEAD -- .github` → 0 files. stdlib only (`http.client`, `ssl`) | PASS |
| Design-review items for the new stdlib HTTPS client (allowlist binding, bounded timeout, credential boundary, sanitized errors) | Allowlist binding confirmed above (`fullmatch`, no scheme/host/port in the path, no `://`, no leading `/`, no `..`, no whitespace, ≤200 chars, `:240-252`) — URL is `f"/{request.path}"` over the hardcoded host, so no arbitrary endpoint; redirects are **not** followed by `http.client` (no Authorization forwarding); no proxy is honoured (`http.client` ignores proxy env, consistent with `base_child_environment` dropping them); `ssl.create_default_context()` verifies certificate and hostname. No path found where the JWT reaches a log, exception message, argv, stdout/stdout, report or disk: the only formatted strings are the allowlisted path and the HTTP status integer. No fallback credential exists on any branch | PASS |

---

## 3. Delivery and closure validation

| Item | Evidence | Status |
| --- | --- | --- |
| 565 record `.ai/tasks/done/565-…_DONE.yaml` | `status: done`, `depends_on: ['564']`, `batch_parent: '512'`, `source_findings: [F-PR9-REVIEW-HEAD-SHA-01]`, `closure.state: done`, `closed_by: implementor`, `closed_at: 2026-12-28`, `revision: 6a131f82…`, 5 `evidence` entries (delivered change + rejected alternative, pre-fix red evidence, 128-passed run with new and deliberately updated tests enumerated, checks, doc surfaces) | PASS |
| 566 record `.ai/tasks/done/566-…_DONE.yaml` | `status: done`, `depends_on: ['565']`, `batch_parent: '512'`, `source_findings: [F-PR9-REVIEW-APP-JWT-02]`, `closure.state: done`, `closed_by: implementor`, `closed_at: 2026-12-28`, `revision: f3bdb609…`, 5 `evidence` entries | PASS |
| `closed_by: implementor` for `done` | Permitted closer per [Development Process — Closure](../../../docs/00-overview/development-process.md#closure) L199: "An implementor closes `done` with the evidence that proves the work; an independent validator or the maintainer closes `accepted`." Neither member writes `accepted` | PASS |
| Closure helper 565 | `uv run --no-sync python .agents/skills/implement-multiple-tasks/scripts/check_task_move.py verify .ai/tasks/todo/565-require-the-reviewed-head-sha-for-agent-review-publication.yaml 267bfa2e19817c08a5d2ccbcda2f3806255259be0657b450909f6e7948cd1c7a 531016e7c83b25d0909b2021afd88f5cb6924321540448b8b6fa44a402833186 bb026bf58031ff43621022b1cd909b83eadced5f` → **`Verified task move in bb026bf58031ff43621022b1cd909b83eadced5f`** (exit 0) | PASS |
| Closure helper 566 | `… verify .ai/tasks/todo/566-send-app-jwt-requests-with-the-bearer-authorization-scheme.yaml 95ac5ce34c57799b64a9590d3d08055bea1e13188ae2d79f6569d698108aae1a 452c50d599203e312940e940c00f5eace51ea30f67ddb705c8aee3e84dce6fa4 5fb2927e0b52f5fbcaf653a7b16c61d21e7bd0d3` → **`Verified task move in 5fb2927e0b52f5fbcaf653a7b16c61d21e7bd0d3`** (exit 0). Note: the helper requires **full** 40-hex commit SHAs; the abbreviated `bb026bf5` / `5fb2927e` forms from the dispatch were refused with "Expected a full Git commit hash." (exit 1) and were re-run in full — no defect, just the helper contract | PASS |
| Commit scope — REPLAN `20866de3` | 7 files: plan 112 (append-only REPLAN section), 512 `batch_context.updates` (+42), 518 amendments (+153), new `todo/565`, `todo/566`, `docs/ROADMAP.md`, `tests/test_roadmap_render.py` pin | PASS |
| Commit scope — implementation `6a131f82` | 9 files: `review_command.py` (+44), `tests/test_review_command.py`, and the seven listed documentation/role surfaces | PASS |
| Commit scope — closure `bb026bf5` | rename `todo/565-…yaml` → `done/565-…_DONE.yaml`, `docs/ROADMAP.md`, `tests/test_roadmap_render.py` only | PASS |
| Commit scope — implementation `f3bdb609` | 9 files: `review_gh.py` (+187), `tests/test_review_command.py`, `tests/test_review_credentials.py`, the six listed documentation/role surfaces. `review_command.py`, `review_credentials.py`, decision register untouched in this commit | PASS |
| Commit scope — closure `5fb2927e` | rename `todo/566-…yaml` → `done/566-…_DONE.yaml`, `docs/ROADMAP.md`, `tests/test_roadmap_render.py` only | PASS |
| Cumulative diff `53d7365c..HEAD` | 16 files, all intended (see §5). No unrelated change | PASS |
| Pre-fix red evidence honesty | 565: at 20866de3 the new tests (arithmetically 109 baseline + 19 new = 128) run against the pre-fix `review_command.py` → 47 failed, 81 passed; 47 + 81 = 128 exactly matches the post-fix total. 566: `git show bb026bf5:.ai/tools/review_gh.py | Select-String AuthScheme` → 0 matches at the closure parent, consistent with the claimed collection-time `AttributeError`. Not independently re-run because reproducing the red state requires code from one commit with tests from the next and any checkout would alter the worktree; the counts and the missing symbol are internally and structurally consistent | PASS (recorded, not re-run) |

---

## 4. Tests validation (meaningfulness, no weakening)

Counts: `tests/test_review_command.py` 118 collected, `tests/test_review_credentials.py` 32 collected (`--collect-only`), 150 passed (`-v` targeted run: 35 passed, 83 deselected). Baseline recorded at 53d7365c was 109 → 128 (+19) → 150 (+22); the enumerated new controls add up exactly: 565 adds 1 + 8 + 1 + 1 + 7 + 1 = 19; 566 adds 1 + 1 + 1 + 3 + 1 + 1 + 3 + 1 + 7 + 1 = 20 in `test_review_command.py` plus 2 in `test_review_credentials.py`.

| Area | Verdict on test quality |
| --- | --- |
| Mandatory reviewed head SHA (565) | Positive control uses a **distinct** `REVIEWED_SHA` (`tests/test_review_command.py:1479`) and asserts compare URL, check-runs URL, re-read and POST body all carry it, so a reversion to API-head publication would fail; 8-value malformed control (`:1534`) and 7-argv CLI control (`:875`) prove refusal before credentials; mismatch controls (`:1557`, `:1588`, e2e `:2403`) prove typed refusal naming both SHAs with no check-run POST. Not tautological | GOOD |
| Bearer transport (566) | `TestAppJwtBearerTransport` (`:1752`) records request headers through a fake connection factory: asserts `Bearer <jwt>`, absence of the `token` scheme, `Accept`/`X-GitHub-Api-Version`/`User-Agent`, `Content-Type` and JSON body only on the POST; a real RS256-signed JWT through a fake PEM/protector asserts `exp - iat <= 600`, one JWT across all three headers, installation token never in a header (`:1792`); 401/403/404/500/timeout/OSError/empty/non-JSON/non-object controls assert sanitized messages and one connection close; allowlist wrong-scheme controls (`:707`) and empty-token refusal. `tests/test_review_credentials.py:254` asserts the issuer's three calls are `BEARER` and `installation/repositories` is `TOKEN` with the installation token; `:404` asserts a rejected `GET app` mints nothing. Not tautological | GOOD |
| Trusted provenance | New `test_modified_transport_module_refuses_before_credentials` (`:539`) tampers the transport module specifically, closing the "new module joins `TRUSTED_MODULES`" concern | GOOD |
| Deliberately updated existing tests | Read in the diff: each existing publish test gained the new positional `HEAD_SHA`; CLI argv gained `--head-sha`; the allowlist tests pair each path with its scheme; the two `gh` child failure/timeout tests switched request path from `GET app` (now Bearer) to `GET installation/repositories`; the e2e test moved the three App-JWT rules from `gh` responses to `https_responses` and runs the CLI through a wrapper injecting the fake HTTPS connection | JUSTIFIED |
| Assertion deletions across `tests/` | `git diff 53d7365c..HEAD -- tests/ | Select-String "^-" | Select-String "assert"` returns exactly four lines: one docstring line, and three assertions **replaced** by equal-or-stronger ones (`jwt_calls … token_is_jwt` → `all(not call["token_is_jwt"] …)` + six Bearer HTTPS assertions; `token_calls …` → `all(call["token_matches_installation"] …)` with `assert calls` present at `:2345`; one store-file `FAKE_TOKEN` check → loop over both stored files asserting `FAKE_TOKEN` and `"eyJ"` absent). No test deleted or weakened | PASS |
| No live credentials / no network | Fake PEM, fake DPAPI protector, mocked issuer, mocked `gh` shim, fake HTTPS connection factory; the e2e assertions confirm no `eyJ`/`Bearer `/token in outputs, call logs or store files. My run completed in 18.9 s with no network wait | PASS |

---

## 5. Documentation accuracy and scope integrity

| Surface (565: 7; 566: 6) | Truthfulness at the pin |
| --- | --- |
| `.agents/skills/validate-implementation/references/pr-review-lane.md` | Steps 5–6 carry `--head-sha <reviewed 40-hex SHA>`, the head comparison and the fail-closed mismatch; step 7 credential-boundary paragraph states the three App-JWT requests over HTTPS to `api.github.com` with `Authorization: Bearer <jwt>`, installation-token ops on the `gh` child, JWT never reaching that child; refusal list adds missing/malformed `--head-sha` and mismatching PR head. No `gh`-only claim remains | ACCURATE |
| `.agents/skills/validate-implementation/references/review-design.md` | Step 5 publish bullet (mandatory `--head-sha`, fail-closed mismatch, SHA equal to reviewed SHA); step 6 credential-boundary wording (Bearer on the three fixed paths, allowlist binding) | ACCURATE |
| `.agents/skills/validate-implementation/SKILL.md` | Section 9 publish command signature, reviewed-SHA binding, fail-closed list, transport sentence (Bearer over HTTPS, installation ops on `gh`, allowlist binds the scheme), verification criteria add mocked HTTPS and the Bearer scheme | ACCURATE |
| `docs/99-reference/agent-verification-playbook.md` | Recipe 18 operation-local credential **and transport** bullet, Publication bullet, Proof boundaries, executable block (`--head-sha <reviewed-40-hex-sha>`), fail-closed cases, procedure step 5, verification criteria (1) and (4) all match the delivered code | ACCURATE |
| `docs/00-overview/development-process.md` (565 only) | Merge-gate reviewer publication sentence: publishes only for the reviewed SHA, mandatory `--head-sha`, mismatch fails closed; signature and fail-closed list updated; credential-boundary sentence keeps `GH_TOKEN` to the `gh` child only | ACCURATE |
| `.codex/agents/validator.toml` and `.opencode/agents/validator.md` | Identical publish bullet, transport bullet and verification bullet. Independent parity check (tomllib-decoded `developer_instructions` review-lane section vs the `.md` section): **lane lines 16 16, identical True** | ACCURATE |
| No stale `gh`-only publish claim | `git grep -n 'CLI only'` over the seven surfaces → 0 matches; `git grep -n "publish --pr"` → every reference carries `--head-sha` | CLEAN |
| Register and testing docs untouched | `git diff --stat 53d7365c..HEAD -- docs/00-overview/decision-register.md docs/06-backend/testing.md` → empty. `PERF-R24`/`PERF-R25`/`PERF-R26` rows unchanged; no register append/supersede | PASS |
| Atomicity of code and role text | `6a131f82` changes `review_command.py` and both validator role texts in the same commit; `f3bdb609` changes `review_gh.py` and docs in the same commit, so no intermediate state exists where the command requires `--head-sha` while the instruction text omits it | PASS |

Scope and state integrity:

- Cumulative diff files: 3 skill references, plan 112 (appended REPLAN), 2 new `done/` records, `512` and `518` records, `review_command.py`, `review_gh.py`, both validator role texts, `development-process.md`, playbook, two test files. No `pyproject.toml`, lockfile, workflow, `.github`, `Makefile.ps1`, manifest, `CODEOWNERS`, `docs/ROADMAP.md`/`test_roadmap_render.py` (committed inside closures) change outside scope.
- Closed `564` record untouched (`git log --oneline -1 -- .ai/tasks/done/564-…_DONE.yaml` → `c7f6893d`); records `513`–`563` untouched; `.ai/tasks/validation/564-on-demand-review-credentials-batch.md` untouched.
- Held/excluded tasks `210, 252, 316, 362, 382, 414, 435, 551` are absent from the diff → byte-identical.
- `512` `status: in-progress`; `518` `status: pending`, with `depends_on` and `verifies` gaining `565`/`566`, `source_findings` gaining both findings, one appended `verification_steps` entry, and four `amendments` entries (planner, 2026-12-28) carrying the original lists verbatim in `superseded`. `batch_context.updates` appended on `512` at `53d7365c…`.
- No milestone/objective state file changed (`.ai/roadmap.yaml`, `.ai/objectives.yaml` absent from diff); `docs/ROADMAP.md` re-render and `LIVE_REGION_SHA256` re-pin committed inside both closures; `.\Makefile.ps1 roadmap-check` → `verdict: 0 fail, 63 warn (exit 0)`.
- No remote write: `git branch -a -v --no-abbrev` shows local `worktree/mkobi-misty-pixel-73a051f6` at `5fb2927e [ahead 5]` and `remotes/origin/worktree/mkobi-misty-pixel-73a051f6` at `53d7365c…` (PR #9 head unchanged); `origin/main` and `main` at `0176c88f…`; `git worktree list` shows the same 9 worktrees, none added by this work.
- Observation (not a defect): the `512` batch-context note repeats the preserved batch constraint "the eight documentation/role surfaces stay in lockstep" — that count is 564's original eight (it includes `decision-register.md`); the two rework members collectively touch seven of those eight (register deliberately unchanged), which is consistent with the constraint as carried. The note also names the member paths in `todo/`, which is correct at the note's pinned revision and is the established convention.
- Observation (not a defect): `566` `files` lists `review_credentials.py AppIssuer.acquire` and `review_command.py TRUSTED_MODULES` as declared surfaces; neither needed a change, and the closure states why (no new module, `TRUSTED_MODULES` unchanged).

---

## 6. Evidence honesty

- No live GitHub check run, live issuance, push, merge, dispatch, settings/ruleset/CODEOWNERS change is claimed by either record; both state the live proof stays with `518` and the Product Owner, and `566` adds an explicit "Live proof boundary" entry.
- Pre-fix red evidence is described truthfully: 565 records the 47 failed / 81 passed run at the pre-fix code (consistent with 128 total; not re-run here because the red combination spans two commits and any checkout would mutate the worktree); 566 records the collection-time `AttributeError` for the missing `AuthScheme` (consistent with the symbol being absent at `bb026bf5`, verified) plus a pre-fix `gh`-child probe whose claim is consistent with `GH_TOKEN` → `token`-scheme behaviour.
- Check-run evidence in the closures was independently reproduced at the pin (see §7): 150 / 33 / 41 / 9 / roadmap-check 0 fail / ruff clean / parity identical. The earlier 128-passed figure for 565 was not re-run (same reason), and the 150 count at HEAD is consistent with it plus the 22 enumerated new controls.
- No `.mkobot` file, secret, token or App key was read, decrypted, printed or stored in this session.

---

## 7. Checks run inventory (all at `5fb2927e0b52f5fbcaf653a7b16c61d21e7bd0d3`, tree clean)

| Command | Result |
| --- | --- |
| `git status --short`; `git rev-parse HEAD` | empty; `5fb2927e0b52f5fbcaf653a7b16c61d21e7bd0d3` |
| `uv run --no-sync pytest -q --no-cov tests/test_review_command.py tests/test_review_credentials.py` | **150 passed in 18.94s** (exit 0) |
| `… pytest -q --no-cov tests/test_planning_docs.py tests/test_roadmap_render.py tests/test_architecture_hygiene.py` | **83 passed in 20.28s** (33 + 41 + 9, exit 0) |
| `… pytest -q --no-cov tests/test_review_command.py -k "AppJwtBearerTransport or WindowsCliEndToEnd or head_sha or reviewed_head or reviewed_sha or modified_transport" -v` | **35 passed, 83 deselected**; all new 565/566 controls and the four Windows end-to-end tests executed (not skipped) |
| `… pytest --collect-only` (both test files) | 118 + 32 = 150 collected |
| `uv run --no-sync ruff check .ai/tools/review_command.py .ai/tools/review_gh.py tests/test_review_command.py tests/test_review_credentials.py` | **All checks passed!** (exit 0) |
| `uv run --no-sync ruff format --check` (same four paths) | **4 files already formatted** (exit 0) |
| `.\Makefile.ps1 roadmap-check` | **verdict: 0 fail, 63 warn (exit 0)**; warnings pre-existing |
| `check_task_move.py verify` for 565 (full SHAs) | **Verified task move in bb026bf58031ff43621022b1cd909b83eadced5f** (exit 0) |
| `check_task_move.py verify` for 566 (full SHAs) | **Verified task move in 5fb2927e0b52f5fbcaf653a7b16c61d21e7bd0d3** (exit 0) |
| Role-text parity (tomllib-decoded `.codex/agents/validator.toml` review-lane section vs `.opencode/agents/validator.md`) | lane lines 16 / 16, **identical: True** |
| `git diff --stat 53d7365c..HEAD`, `--name-status`, per-commit `--stat`, `git branch -a -v`, `git worktree list`, `git grep` for stale invocations and `CLI only` | all as reported in §3–§5 |

---

## 8. Checks not run (with reason)

| Check | Reason / owner |
| --- | --- |
| Live GitHub check run, live installation-token issuance, live Codex Desktop / OpenCode client proof | Out of scope by the task records and the review lane; stays with task `518` and the Product Owner (explicit designation + authorization of an open PR). No network write attempted |
| `check_task_move.py snapshot` for 565/566 | Not needed: the closures were verified against the supplied snapshots; no state change performed |
| Re-run of the pre-fix red suites at `20866de3` (565) and `bb026bf5` (566) | Isolating the red combination requires code from one commit with tests from the next; any `checkout`/`worktree add` would mutate Git state. Substitute: symbol-absence check (`AuthScheme` absent at `bb026bf5`) and count arithmetic (47 + 81 = 128; 109 + 19 = 128; 128 + 22 = 150) |
| Full repository test suite | Not required by the two records or the rework scope; the focused suites, planning docs, roadmap render, architecture hygiene and roadmap-check were run instead |
| `mypy` on `.ai/tools/*.py` | Explicitly out of scope per both records ("the pre-existing `mypy` finding set … is not a gate of this rework") |
| Non-Windows test host | Current host is Windows, so `TestWindowsCliEndToEnd` ran (the stronger case). Other-OS parity not exercised |

---

## 9. Rollout and execution validation

- Ordering `564 → 565 → 566 → 518` is correct: the two members share `tests/test_review_command.py` and the same doc/role surfaces, so serialization is required and respected; `565` and `566` each keep their own oracle (the CLI head binding vs the credential transport), so keeping them separate was right.
- Rollback: each member is a self-contained commit pair with no schema, data or workflow migration; `212` risk is low. The `--head-sha` argument is a breaking CLI change but is delivered atomically with every instruction surface and no other caller exists in the repository (`git grep run_publish` shows only `review_command.py`, tests and task records; no script or Makefile target invokes `publish`).
- `518` is correctly gated on both members being terminal (`depends_on` includes `565`, `566`) and its verification steps now require both remediations including offline positive/negative controls; the live proof boundary is preserved.
- No hidden dependency: the HTTPS path needs `api.github.com:443` reachability from the host at live time, which the live proof in `518` will observe; the installation-token operations still need the approved `gh` CLI on `PATH`, unchanged from 564.

---

## 10. Findings

No `critical` and no `major` findings.

| ID | Severity | Finding | Evidence | Owner / effect |
| --- | --- | --- | --- | --- |
| F1 | minor | The production HTTPS connection factory is not covered offline: `_default_https_connection` (host `api.github.com`, `ssl.create_default_context()`, `timeout=self._timeout`) at `.ai/tools/review_gh.py:352-357` is bypassed by every test through the injected `https_connection_factory`; a future change to the host constant or to the SSL context would pass all 150 offline tests | `tests/test_review_command.py:412`, `:1683`, `:2226` all inject a factory; `grep -c "_default_https_connection" tests/` → 0 | Live proof (`518`) partially covers it. Recommend adding one offline test that patches `http.client.HTTPSConnection` and asserts host `api.github.com`, a verifying default context and the configured timeout. Non-blocking |
| F2 | minor | `connection = factory()` at `.ai/tools/review_gh.py:377` sits outside the `try/finally`: an exception while constructing the connection (e.g. CA-store / SSL-context failure in the default factory) escapes as a non-`ReviewCommandError`, so `main()` will not map it to the sanitized exit-1 form and `finally: connection.close()` does not run (no connection exists yet; no secret in such a message) | `.ai/tools/review_gh.py:377-399`; `review_command.py:828-830` catches only `review_gh.ReviewCommandError` | Optional hardening: move the factory call into the guarded block or wrap it as `OperationRefusedError`. Non-blocking |

## 11. Advisory recommendations (optional; no rework gate)

| ID | Recommendation | Rationale |
| --- | --- | --- |
| ADV-A | Add the F1 offline host/TLS/timeout pin and the F2 guarded-factory tidy in a small follow-up (or fold into `518`'s verification evidence) | Closes the only two untested/ungearded production edges of the new transport without changing behaviour |
| ADV-B | Consider a test asserting the `gh` child is never started for a `BEARER` request (e.g. launcher executable that would write a marker file, or asserting `transport._process is None` after a Bearer call) | Current tests prove the HTTPS path carries the Bearer header and that a token operation never touches the HTTPS endpoint, but not directly that a Bearer operation never spawns the child |
| ADV-C | `SubprocessGhTransport` / `ChildResult` names and the `run(self, request, token)` signature now cover two transports; the docstrings explain it, but a rename to a transport-neutral name (e.g. `ReviewTransport`) when convenient would keep the class name honest | Cosmetic maintainability only; the current docstrings are accurate (`review_gh.py:302-309`, `162-168`) |
| ADV-D | `response.close()` is never called in `_run_app_jwt` (`review_gh.py:385-399`); `connection.close()` in `finally` drops the socket, so this is harmless today | Cosmetic; closing the response would make the resource ownership explicit |

---

## 12. Signature

- **Validator:** `validator` (independent batch Validator for execution batch `512`, members `565` and `566`)
- **Date:** 2026-12-28
- **Pinned revision validated:** `5fb2927e0b52f5fbcaf653a7b16c61d21e7bd0d3`
- **Verdict:** `ACCEPTED WITH ADVISORIES` — no blocking findings; `566` closure and `565` closure verified; both P1 PR #9 findings resolved at the pin.
- **Not accepted here:** milestone `PERF-04`, objective `OBJ-033`, parent batch `512` (`in-progress`) and member `518` (`pending`) remain for the maintainer's integrated acceptance and the Product Owner's live-publication decision.
