# Validation report — session batch, execution batch 512 member 564: on-demand review credentials for normal Codex Desktop and OpenCode sessions (PERF-04, OBJ-033)

- **Agent:** `validator` (independent batch Validator, subagent lane of an `implement-multiple-tasks` session)
- **Date:** 2026-12-27
- **Pinned validation revision:** `c7f6893d7ffb1c3383e1a82d0a06389afc1e5333` (HEAD; `git rev-parse HEAD`), branch `worktree/mkobi-misty-pixel-73a051f6`, `git status --porcelain` empty before and after every check
- **Observed worktree:** `C:\py_dev\mkobi\.worktrees\misty-pixel` (linked worktree; primary checkout `C:/py_dev/mkobi` at `0176c88fe6fbf16af50904408c4dc48fcc83fe7c` on `main`)
- **Revision pins reviewed:** base `0176c88fe6fbf16af50904408c4dc48fcc83fe7c` (`0176c88f`); session plan `4a62e965f069ce93c04391d5859974040480bc4b`; implementation+docs `ea724b0cc4cee6b2caa33c7b8dff74c5d2fec289`; closure `c7f6893d7ffb1c3383e1a82d0a06389afc1e5333`
- **Validated unit:** member `564` of execution batch `512` (dispatched through parent `512`, never as an independent task). Parent `512` stays `in-progress`; sibling `518` stays `pending`. Held/excluded (`210`, `252`, `316`, `362`, `382`, `414`, `435`, `518`, `551`) unchanged.
- **Read-only statement:** this report is **read-only evidence**. No source, test, task record, plan, doc, roadmap, milestone, objective or Git state was modified. The only durable file written is this report. Scratch was limited to `.ai/tmp` (removed after use; `.ai/tmp` is gitignored and `git status --porcelain` stayed empty). No commit, push, merge, dispatch, rule-set/settings change, secret read, or operator `.mkobot` file content read/decryption was performed.
- **Acceptance authority:** milestone/objective acceptance remains the maintainer's (and the Product Owner's for any live publication). This validator accepts or rejects the reviewed implementation batch only; it never accepts or closes a milestone (`PERF-04`) or an objective (`OBJ-033`).

---

## 1. Overall verdict

| Axis | Verdict | Basis |
| --- | --- | --- |
| **Delivery** | **ACCEPTED** | Every AC1–AC5 obligation and acceptance-evidence obligation of 564, and plan 114 E1–E8, is met or recorded unverified with an owner and missing input; closure block is well-formed, truthful and verified by the closure helper; no unrelated change; held/excluded/parent records untouched. |
| **Quality** | **ACCEPTED** | Layered, typed, fail-closed, ending-to-ending provenance of trust before credentials; fixed allowlist; no arbitrary command/repo/host/endpoint; no PR code executed; operation-local credential boundary; write restricted to the `agent-review` check run; no new dependency, service, daemon or workflow. Findings are advisory only. |
| **Evidence** | **ACCEPTED** | All mandatory checks independently re-run at `c7f6893d` (identical code/tests to implementation revision `ea724b0c`); live client proof and live check run are honestly recorded unverified with owner `518`/Product Owner; no unrun check reported passed; secret hygiene verified by code, tests and absence of any secret read in this session. |

### **Overall verdict: `ACCEPTED WITH ADVISORIES`**

Blocking findings: **none** (no `critical`, no `major`). Non-blocking advisories are listed in §6 and carry owners; they do not require rework of 564.

---

## 2. Delivery validation (task 564 requirements, plan 114 exit criteria)

Task record read at `.ai/tasks/done/564-acquire-review-credentials-on-demand_DONE.yaml` (status `done`, `closure.state: done`, `closed_by: implementor`, `closed_at: 2026-12-27`, `revision: ea724b0cc4cee6b2caa33c7b8dff74c5d2fec289`, four `evidence` entries). `closed_by: implementor` for `done` is the permitted closer per [Development Process — Closure](../../../docs/00-overview/development-process.md#closure) ("An implementor closes `done` with the evidence that proves the work; an independent validator or the maintainer closes `accepted`").

| Requirement | Evidence at the pin | Status |
| --- | --- | --- |
| **AC1** — plain `Review PR #N` reaches one trusted command in normal Codex Desktop and OpenCode sessions; no launcher/relaunch/flags/env/secret prompt; run from verified main outside PR checkout; trust before credentials; no PR code; no arbitrary command/repo/endpoint | `.ai/tools/review_command.py` (`resolve_trusted_command` L158-238 refuses foreign copy L177-182, other-checkout cwd L186-193, linked worktree L194-200, off-`main` L201-206, HEAD≠main ref L212-217, missing module L219-225, modified module L226-233; called at L730 before issuer/transport construction). CLI allowlist `build_parser` L680-705; tests `TestTrustedCommandResolution` (5 tests), `TestAllowlistedOperations` (10 parametrised rejections + 2), `test_missing_enrollment_and_linked_worktree_refuse_without_calling_gh`. Live proof of the *client reachability* (the real Codex Desktop chat and OpenCode session) is **not** observed; recorded unverified with owner `518` and missing inputs, which `acceptance_evidence` explicitly allows. | PASS (live client reachability explicitly unverified, owner 518) |
| **AC2** — App `6375994` only; reuse existing verified issuer or one-time DPAPI enrollment; signing material outside repo/config/env; fresh `manicko/mkobi`-only installation token with read scopes + `checks: write`; no contents/admin write; verify App attribution + effective scope at issuer boundary; write restricted to `agent-review`; no PAT/ambient/manual-renewal/new-service fallback | `review_gh.py:28` `APP_ID = 6375994`; `review_credentials.py` `SecureCredentialStore.load/enroll` (DPAPI via `WindowsDpapiProtector` `CryptProtectData`/`CryptUnprotectData` L119-185; key path under `%USERPROFILE%\.mkobot` L188-192; one-time refusal L305-309), `AppIssuer.acquire` L425-442 (`_verify_app` L453-459, `_verify_installation` L462-473, `_verify_minted` L490-511, `_verify_effective_scope` L514-545, `_verify_repository_scope` L548-571), `verify_installation_repositories` L574-601, `verify_token_fresh` L604-610; mint payload `review_gh.py:373-386` (`repositories: ["mkobi"]`, `checks: write`, `contents: read`, `pull_requests: read`); `_ALLOWED_PATHS` `review_gh.py:47-66` allowlists only reads + `POST app/installations/{id}/access_tokens` + `POST repos/manicko/mkobi/check-runs`; tests `TestCredentialNegativeControls` (scope, repo, expiry, wrong App, wrong installation App, empty token, legacy token not a fallback). Reuse of the *pre-existing operator* `.mkobot` file format is unverified without reading its content (advisory ADV-4). | PASS (operator-issuer compatibility unverified; advisory) |
| **AC3** — operation-local `GH_REVIEW_TOKEN`; `GH_TOKEN` only in the approved `gh` child; absent afterwards; secrets out of argv/output/transcripts/history/logs/artifacts/disk caches and parent/User/Machine env; read-only sanitized preflight from `installation/repositories` + selected PR reads; `/user` is not proof; negative paths fail closed without publishing/fallback | `review_command.py:246-300` `CredentialBoundary` (drops ambient `GH_REVIEW_TOKEN`/`GH_TOKEN`/`GITHUB_TOKEN` on entry L260-261, binds only inside the operation L264-273, clears on exit L293-300); `review_gh.py:158-170` `base_child_environment` allowlist; `review_gh.py:272-287` child env adds only `GH_TOKEN`, `GH_HOST=github.com`, `GH_PROMPT_DISABLED`, `NO_COLOR` (comment L277 confirms `GH_REVIEW_TOKEN` absent from child); `run_preflight` L482-548 returns `writes_performed: False`, no token; tests `test_review_token_is_operation_local_and_absent_afterward`, `test_review_token_is_removed_when_the_operation_raises`, `test_gh_child_gets_only_operation_gh_token_and_no_secret_in_argv`, `test_enroll_preflight_and_publish_with_mocked_gh_child` (real Windows `gh.cmd` child, asserts token not in argv, not in stdout, ambient ignored, `GH_REVIEW_TOKEN` absent in child), `test_401_with_ambient_credentials_refuses_without_fallback`; allowlist rejects `GET user` (`test_allowlist_refuses_any_other_command_repo_or_endpoint`). | PASS |
| **AC4** — preserve 560 publication checks; re-read exact head immediately before publish; prove required CI on that SHA; fail closed on moved SHA / failed or missing required checks / unauthorized target; publish only bounded conclusion; verify App `6375994`, name, SHA in result; mocked proof by default; live check run requires PO designation + authorization | `run_publish` L566-641: `_validate_publish_inputs` L551-563 (bounded summary ≤ 2000, no forbidden control chars, conclusion ∈ {success, failure}), `_publication_target` L601 (open, unmerged, base+head repo `manicko/mkobi`, base ref `main`), `_main_ref_sha` L603, `_verify_up_to_date` L604-606, `_verify_required_checks` L607 (eight GitHub Actions contexts + `app.id == 15368` + `head_sha == head_sha` + completed + success), head re-read L608-613 (`HeadMovedError`), `assert_clean` L614, token freshness re-check L615, token-in-summary refusal L593-597 and L616-620, `create_check_run` L621-626, `_verify_created_check_run` L627-474/447-474 (`app.id == 6375994`, name `agent-review`, head SHA, completed, conclusion); tests `test_publish_success_positive_control_preserves_publication_checks`, `test_publish_refuses_moved_head_without_publishing`, `test_publish_refuses_failed_or_missing_required_ci` (9 mutations), `test_publish_refuses_unauthorized_target` (7 cases), `test_publish_refuses_branch_that_is_not_up_to_date`, `test_publish_refuses_a_result_without_app_name_and_sha_proof`. No live check run claimed; PR #7 (merged) not used. | PASS |
| **AC5** — instructions agree on one shared action; one append-only successor to `PERF-R25` for credential transport only; preserve `PERF-R24`; cite official GitHub installation-token and check-run docs | `docs/00-overview/decision-register.md` diff adds **one inserted line** (`PERF-R26`, L149) and deletes nothing; `PERF-R24`/`PERF-R25` rows unchanged (`git diff` shows 1 insertion, 0 deletions); `PERF-R26` cites both GitHub URLs; the eight declared surfaces updated (see §4). | PASS |

### acceptance_evidence and `tests_to_run`

| Obligation | Result |
| --- | --- |
| Focused offline positive and negative controls (process cleanup, scope, expiry, untrusted checkout, moved head, required CI, publish refusal), fake credentials, sanitized assertions only | `tests/test_review_credentials.py` (18 tests) + `tests/test_review_command.py` (91 tests) → **109 passed** at `c7f6893d` (exit 0); fake PEM, fake DPAPI protector, mocked issuer, mocked `gh` child; `TestWindowsCliEndToEnd` executed on Windows (`os.name == "nt"`) and asserts no `FAKE_TOKEN` in any output and no `BEGIN` in the stored key file. |
| Sanitized independently reproducible read-only proof from normal Codex Desktop and OpenCode sessions; actual installed OpenCode mode recorded; unavailable client/enrollment/designated PR recorded with owner/input and live proof kept unverified | **Not performed; recorded unverified with owner `518`, missing input = both normal client sessions and a verified/enrolled App `6375994` issuer; actual OpenCode mode not observed.** Task record closure evidence entry 4 states this explicitly and adds that the existing `%USERPROFILE%\.mkobot` files were observed by name only and not read/decrypted. Matches the task's own allowed boundary. |
| `tests_to_run`: focused tests; `uv run --no-sync pytest -q --no-cov tests/test_planning_docs.py` | Focused 109 passed; `test_planning_docs.py` **33 passed**. |

### Plan 114 exit criteria E1–E8

| Criterion | Evidence at the pin | Status |
| --- | --- | --- |
| **E1** `564` implemented and closed on its own evidence; lifecycle-only mutation; queue move; render + `LIVE_REGION_SHA256` re-pin in same commit; scoped conventional commit naming `564`/`PERF-04`; no unrelated change | Commits `ea724b0c` (13 files: 3 modules, 2 test files, 8 docs/roles) and `c7f6893d` (rename `todo/564-…yaml` → `done/564-…_DONE.yaml`, `docs/ROADMAP.md`, `tests/test_roadmap_render.py` pin `a14eda99… → d3bf1bc5…`); record diff is `status` + `closure` only (protected digest verified); subjects `feat(564, PERF-04): …` and `chore(564, PERF-04): …` with decision + rejected alternative in the body; diff surface contains nothing outside plan/implementation/closure. | MET |
| **E2** mandatory checks pass at the closing revision | Re-run at `c7f6893d`: focused 109 passed; `test_planning_docs.py` 33 passed; `.\Makefile.ps1 roadmap-check` `0 fail, 62 warn (exit 0)`; closure re-render pin verified by `check_task_move verify` and `test_roadmap_render.py` 41 passed; `test_architecture_hygiene.py` 9 passed; `ruff check` + `ruff format --check` clean; neighbouring `test_planning_graph.py` + `test_check_task_move.py` 121 passed. | MET |
| **E3** obeying, held and excluded outcomes reported | `564` dispatched through parent `512` and closed; `210, 252, 316, 362, 382, 414, 435, 518, 551` byte-identical base vs HEAD (hash-equal, §5), none worked; their recorded owners/missing inputs stand in the signed audit and plan 114. (The session report itself is the Tech Lead's deliverable; this report supplies the batch validation record.) | MET |
| **E4** parent and sibling states preserved | `512` `status: in-progress` (`.ai/tasks/todo/512-…yaml`), `518` `status: pending`; both file blobs hash-identical to base; no dependency edge or record changed beyond the `564` closure; no new task id authored. `docs/ROADMAP.md` render shows `512 in progress; next member 518`. | MET |
| **E5** documentation obligations discharged within 564 scope | `PERF-R26` appended once; `PERF-R24`/`PERF-R25` untouched; the Merge gate, Recipe 18, `SKILL.md`, both validate-implementation references and both validator role texts agree on the shared action; no declared surface left on the old mandatory launcher; no drift outside `documentation_impact.affected` (+ the closure-mandated `docs/ROADMAP.md` render and `tests/test_roadmap_render.py` pin). | MET |
| **E6** no milestone or objective state authored | `.ai/roadmap.yaml` and `.ai/objectives.yaml` unchanged; `PERF-04` `status: planned`; rendered `docs/ROADMAP.md` shows `PERF-04 … planned`; `OBJ-033` active/unmodified; no accepted/rejected/deferred/superseded written. | MET |
| **E7** evidence honesty and secret hygiene | No unrun check or live proof claimed passed; live proof recorded unverified with owner/input; no secret/token/`.mkobot` content read, printed, logged, committed or stored in this session (I re-read the code and tests; tests use fake credentials; no `.mkobot` file opened); no remote write/push/merge/dispatch (`git ls-remote --heads origin` unchanged, no new branch, `main` still `0176c88f`); `PERF-R24` and the App `6375994` gate unchanged. | MET |
| **E8** session report complete | This report carries the check run/not-run inventory (§7, §8) and the closure evidence; the Tech Lead's session summary remains its own deliverable. | MET (this report) |

---

## 3. Quality, architecture and security validation

**Files read in full:** `.ai/tools/review_command.py` (805 lines), `.ai/tools/review_credentials.py` (610), `.ai/tools/review_gh.py` (484), `tests/test_review_command.py` (1,674), `tests/test_review_credentials.py` (587).

| Aspect | Verification | Assessment |
| --- | --- | --- |
| Separation of concerns / layering | `review_gh.py` = fixed allowlist + `gh` child transport + `ReviewGitHub` operation surface; `review_credentials.py` = DPAPI store + App JWT signer + scoped issuer; `review_command.py` = trust resolution, `CredentialBoundary`, preflight/publish/enroll operations, CLI. Coupling is through two small Protocols (`GhTransport`, `SecretProtector`) and frozen dataclasses (`TrustedCommand`, `PublicationTarget`, `IssuedToken`, `GhRequest`, `ChildResult`). No circular imports (`review_command → review_credentials → review_gh`). | Good; low coupling, clear seams. |
| Type safety and naming | Full annotations; no `Any` in the three production modules (grep: none); `from __future__ import annotations`; explicit exception taxonomy (`ReviewCommandError` base → `Trust/UnsafeCheckout/Usage/UnauthorizedTarget/HeadMoved/RequiredCheck/UpToDate/PublicationVerification/Forbidden/InvalidCredential/Protocol/Cleanup/ChildTimeout/MissingInput/CredentialStore/WrongApp/ScopeRefused/RepoScope/Enrollment/DpapiUnavailable`). No `print()` or `logging` in production modules; JSON report via `sys.stdout.write` (`_print_json` L708-709). | Good. |
| Trust boundary precedes credentials | `main()` L730 computes `resolve_trusted_command` before constructing `ReviewGitHub`/`AppIssuer`; `run_preflight`/`run_publish` resolve before `CredentialBoundary`; `run_enroll` resolves before reading stdin; tests assert `issuer.acquire_calls == 0` and no transport calls on every trust refusal. Live smoke from this linked worktree: `preflight --pr 12` → `UnsafeCheckoutError` (exit 1) before any credential access. | Strong. |
| No PR code executed; no arbitrary forwarding | Command only runs `git` trust queries (fixed argv, sanitized child env) and `gh api` with fullmatch-allowlisted paths (`validate_request` `review_gh.py:173-197`: rejects `://`, leading `/`, `.`/`..`, whitespace, >200 chars, non-allowlisted path, GET-with-body, POST-without-body); CLI accepts only `preflight --pr`, `publish --pr --conclusion --summary`, `enroll` (no `--repo/--host/--endpoint/--command/--token`, verified by 10 parametrised CLI rejections). `gh` argv is `[*launcher, "api", "--method", method, base_path]` with `-f` pairs only from an allowlisted query and `--input -` JSON on stdin; token never on argv (test asserts). | Strong. |
| App 6375994 attribution / scope / expiry | `_verify_app`, `_verify_installation`, `_verify_effective_scope` (checks:write; all others read/none; required contents:read + pull_requests:read), `_verify_repository_scope` (`repository_selection == "selected"`, repositories == `("manicko/mkobi",)`), `_verify_minted` expiry > now + 60 s, `verify_token_fresh` re-checked before write; `verify_installation_repositories` proves `total_count == len(repositories)` and only `manicko/mkobi`. JWT `iat = now-60s`, `exp = now+480s` (within GitHub's 10-min cap; asserted by test). | Strong. |
| Publication verifies result | `_verify_created_check_run` requires `app.id == 6375994`, `name == agent-review`, `head_sha == verified head`, `status == completed`, `conclusion == requested`; otherwise `PublicationVerificationError`. | Strong. |
| Fail-closed negative paths | Trust refusals, missing/wrong enrollment, invalid key, wrong authenticated App, wrong installation App, scope/repo/expiry failures, 401/403, empty/non-JSON response, child timeout (kill + `CleanupError`), `assert_clean` before and after the write, summary containing the token, moved head, unauthorized target, missing/failed/skipped/cancelled/stale/other-SHA/wrong-app CI — all covered by tests; each returns non-zero and publishes nothing. | Strong. |
| No secrets in outputs / disk / env | `SecretString` redacts `repr`/`str`; `IssuedToken`/`AppSigningCredential` repr redaction tested; `_raise_for_gh_failure` never echoes stderr; error messages do not interpolate the token or key; `enroll` writes only DPAPI-protected blob (hex) + `review-app.json` metadata (`app_id`, `key_file`, `store`); `run_enroll` result has `key_printed: False`; no token cache. | Strong. |
| No overengineering / no new dependency / no service | `python-jose>=3.3.0` already declared at `pyproject.toml:23` and already used in `src/mkobi/core/security.py`; `pyproject.toml` and `uv.lock` unchanged; stdlib otherwise (`ctypes`, `subprocess`, `argparse`, `json`, `hashlib`-free). No workflow, daemon, service or scheduled job added (no `.github/` change). | Good. |
| Maintainability | `run_publish` is a ~75-line ordered orchestration method; a reader can follow the documented order. File sizes 805/610/484 are acceptable for one coherent CLI seam with rich validation; `ruff` clean and formatted. | Good (size note ADV-9; no action required). |

---

## 4. Documentation accuracy validation (parity verified independently)

The eight declared `documentation_impact.affected` surfaces plus the closure render were checked against the implementation:

| Surface | Change | Verified |
| --- | --- | --- |
| `docs/00-overview/decision-register.md` | Exactly one appended row `PERF-R26` (L149), zero deletions; `PERF-R24` (L147) and `PERF-R25` (L148) byte-identical to base; cites GitHub installation-token and check-run docs | `git diff` 1 insertion/0 deletions |
| `docs/00-overview/development-process.md` (Merge gate, L389-426) | Old mandatory-launcher bullet replaced by the shared review action; no stale "starts only through" left in the merge gate; links Recipe 18 for the legacy contract | grep + read L352-441 |
| `docs/99-reference/agent-verification-playbook.md` (Recipe 18, L1363-1860) | New "Shared trusted review command" contract, usage examples, shared fail-closed cases, verification criteria; legacy launcher contract marked optional and its versioned PowerShell block **unchanged** (content identical base vs HEAD) | block comparison + hunk inspection |
| `.agents/skills/validate-implementation/SKILL.md` (section 9, L101-102) | Requires the shared review action; verification routes to offline tests + 518 live proof; launcher optional legacy | read diff |
| `.agents/skills/validate-implementation/references/review-design.md` (L70-77) | Steps 5/6 route through `review_command.py publish` and the DPAPI store; launcher optional legacy | read diff |
| `.agents/skills/validate-implementation/references/pr-review-lane.md` (whole file, 165 lines) | Rewritten to the shared command; gate facts intact; legacy verification criteria gated to "only where explicitly used" | read file |
| `.codex/agents/validator.toml` (L236-253) | Updated review-lane bullets | diff |
| `.opencode/agents/validator.md` (L664-681) | Updated review-lane bullets | diff |
| **No stale mandatory-launcher statement** | `git grep "starts only through"` matches only the historical `PERF-R25` row (kept unchanged by design) and the closed `563` record | grep |

**Independent parity claim check (not trusted from the summary):** a scratch script decoded `.codex/agents/validator.toml` with `tomllib` and compared the `## Pull-request review lane` section against the same section of `.opencode/agents/validator.md`: **17 lines each, identical: `True`**. The two role texts read identically (the diff also normalises the three em-dashes in the first ruleset bullet to ASCII hyphens in both files). `tests/test_planning_docs.py` (33 passed) confirms the new register row, links, anchors and Mermaid structure parse.

**Minor doc nuance (ADV-1):** `docs/06-backend/testing.md:2605-2606` still reads "publishes the SHA-pinned `agent-review` check run … with the process-local `GH_REVIEW_TOKEN`". The shared command still uses an operation-local `GH_REVIEW_TOKEN`, but the phrase now reads as if the legacy launcher supplied it. `testing.md` is outside 564's declared `documentation_impact.affected` list and E5 forbids drift beyond it, so the implementor was right not to touch it; recommend a follow-up phrase alignment (owner tech-lead). The referenced procedure (pr-review-lane + Recipe 18) is current.

**Minor doc nuance (ADV-2):** Recipe 18 purpose line 1379 still says the recipe "adds no helper or dependency" while 564 adds three tracked `.ai/tools` modules; it is true for external dependencies/services (`python-jose` already declared) but the wording could be read as denying the new in-repo modules. Advisory.

---

## 5. Regression, scope and state validation

| Check | Command / evidence | Result |
| --- | --- | --- |
| Diff scope | `git diff --stat 0176c88f..HEAD` | 17 files: plan 114; 3 `.ai/tools` modules; 2 test files; 8 docs/roles; `docs/ROADMAP.md`; `tests/test_roadmap_render.py`; the `564` record rename. No `src/`, `frontend/`, workflow, `Makefile.ps1`, `pyproject.toml`, `uv.lock`, `.github/` change (`git diff --name-only … -- .github` empty). |
| Held/excluded/parent records untouched | `git rev-parse 0176c88f:<path>` == `git rev-parse HEAD:<path>` for `210, 252, 316, 362, 382, 414, 435, 518, 551, 512` | All `unchanged=True`; statuses preserved (`512` `in-progress`, `518` `pending`) |
| Record lifecycle-only mutation | `git diff 0176c88f..HEAD -M -- .ai/tasks/` | Only `status: pending → done` and the added `closure` block; no criterion/target/evidence/out-of-scope edit |
| Closure helper | `uv run --no-sync python .agents/skills/implement-multiple-tasks/scripts/check_task_move.py verify .ai/tasks/todo/564-acquire-review-credentials-on-demand.yaml d635132a3ac299b728c26b1f090d483380199bcc41cb5b7bae72d85a89f28707 75e57671607579c19777aa673fdf88bcbe29971daa353d0e512b7442e52c6114 c7f6893d7ffb1c3383e1a82d0a06389afc1e5333` | `Verified task move in c7f6893d7ffb1c3383e1a82d0a06389afc1e5333`, exit 0 (checks protected digest unchanged, done path only, committed==working blob, terminal status, prerequisite terminal, closure completeness, render pin current within the commit) |
| Roadmap check | `.\Makefile.ps1 roadmap-check` → `verdict: 0 fail, 62 warn (exit 0)` | Same as the implementor's claim. **Audit discrepancy resolved:** a faithful full-corpus rebuild of base `0176c88f` (git archive into `.ai/tmp`, then `roadmap.py check`) also yields `0 fail, 62 warn`, and the 62 warning lines are **identical** base vs HEAD (no warning added or removed). The audit's recorded "63 warn" at base was off by one; "pre-existing warnings unchanged" holds. |
| Rendering / pin | `tests/test_roadmap_render.py` 41 passed; pin `LIVE_REGION_SHA256 = d3bf1bc5…` set in the closure commit; helper `render_pin_findings` passed | Current |
| Remote state | `git ls-remote --heads origin` | No new branch; `main` still `0176c88fe6fbf16af50904408c4dc48fcc83fe7c`; no push/merge/dispatch observed |
| Ruleset / CODEOWNERS / settings | `.github/` unchanged; no workflow edit; no settings change in diff; no `gh` authenticated read performed by this validator | No change from this session; live ruleset facts not re-queried by me (taken from `PERF-R24`/`PERF-R26` and plan 112) |
| Excluded/held records' owners | plan 114 §1.3 and audit §4.2 unchanged | Reported, not worked |

---

## 6. Findings

Severity vocabulary per [Development Process — Validation and rework](../../../docs/00-overview/development-process.md#validation-and-rework).

### Blocking findings

None.

### Advisory findings (non-blocking; carry owners)

| ID | Severity | Finding | Evidence | Owner / disposition |
| --- | --- | --- | --- | --- |
| **ADV-1** | minor | `docs/06-backend/testing.md:2605-2606` still names "the process-local `GH_REVIEW_TOKEN`" as the publication credential; after 564 the shared command mints the token on demand and keeps `GH_REVIEW_TOKEN` operation-local (it is no longer supplied by the legacy launcher). `testing.md` is outside 564's declared `documentation_impact.affected` list, so E5 correctly kept 564 out of it. | `docs/06-backend/testing.md:2605-2606`; `review_command.py:246-300` | tech-lead follow-up (doc alignment). Non-blocking; linked procedure (pr-review-lane + Recipe 18) is current. |
| **ADV-2** | advisory | Recipe 18 purpose line says the recipe "adds no helper or dependency" while 564 adds `.ai/tools/review_command.py`, `review_gh.py`, `review_credentials.py` (in-repo; `python-jose` already declared at `pyproject.toml:23`). Wording could be misread; no external dependency or service was added. | `docs/99-reference/agent-verification-playbook.md:1379`; `pyproject.toml:23`; `git diff 0176c88f..HEAD -- pyproject.toml uv.lock` empty | docs-specialist/tech-lead; advisory wording only. |
| **ADV-3** | advisory | The live issuance path runs `gh api` with the App JWT as `GH_TOKEN` for `GET app`, `GET repos/manicko/mkobi/installation`, `POST app/installations/{id}/access_tokens`. Offline tests prove the child received a real 3-segment JWT (test `token_is_jwt`) but cannot prove GitHub accepts `gh`'s `Authorization: token <jwt>` scheme for App JWTs. If GitHub requires `Bearer` for JWTs, live issuance fails closed with 401 (no fallback, no publish) and the command would need a transport adjustment. | `review_gh.py:272-277`, `review_gh.py:362-386`; `tests/test_review_command.py:1276,1509-1515` | task `518` live proof (missing input: live App `6375994` issuer + normal client sessions + designated open PR). Expectation to verify explicitly in 518 practical proof. |
| **ADV-4** | advisory | Compatibility of the pre-existing operator issuer (`%USERPROFILE%\.mkobot\review-app.json`) is **unverified**: the command requires `review-app.json` to carry an integer `"app_id": 6375994` (`review_credentials.py:268-274`), and `enroll` refuses to overwrite an existing metadata file that does not already name App `6375994` (`review_credentials.py:297-309`). If the operator's existing file uses another shape, both `preflight` and `enroll` fail closed with `WrongAppError`, and the owner must move/remove the stale files before re-enrolling. The implementor correctly did not read the `.mkobot` content (constraint), and the closure records the files as observed by name only. | `review_credentials.py:245-286`, `review_credentials.py:288-322`; task record closure evidence entry 4 | operator/Product Owner + `518` (missing input: operator-verified issuer format/validity, read without printing secret material). Fail-closed, not a security defect; a rollout usability note. |
| **ADV-5** | advisory | The issuer's effective-scope check requires `contents: read` and `pull_requests: read` in addition to `checks: write` (`_verify_effective_scope`, `REQUIRED_EFFECTIVE_PERMISSIONS`). If App `6375994`'s installation is granted only `checks: write` (+ `metadata: read`), every run refuses by design. Live installation permissions were not verified in this session. | `review_credentials.py:45-55, 514-545`; `review_gh.py:373-380` | `518` live proof / operator (missing input: live App installation permission grant). |
| **ADV-6** | minor | `CredentialBoundary.__exit__` (`review_command.py:293-300`) suppresses a `CleanupError` when another exception is already propagating (`if exc_type is None: raise`). The operation still fails closed (original exception propagates, process exits non-zero), but a cleanup failure during an already-failing operation is not surfaced and `GH_REVIEW_TOKEN` may remain set in the soon-to-exit process environment. Not covered by a dedicated test (the cleanup-failure tests exercise the pre-credential `__enter__` path). | `review_command.py:293-300`; `tests/test_review_command.py:1024-1046` (enter-path) | implementor follow-up (optional hardening: chain the cleanup error). Non-blocking; process-local only, no write occurs. |
| **ADV-7** | advisory | `SubprocessGhTransport._launcher_for` builds `(COMSPEC, "/d", "/c", <cmd/bat path>)` for `.cmd`/`.bat` launchers; a path containing spaces was not exercised by a test (the Windows host resolves `gh.exe`, `C:\Program Files\GitHub CLI\gh.exe`, so the cmd branch is only a fallback for shim-style installs). | `review_gh.py:243-248`; `tests/test_review_command.py:1316-1320` (temp path without spaces) | implementor note only; live host uses `.exe`. |
| **ADV-8** | advisory | The pinned "verified `main` revision" is the local `refs/heads/main` commit (`review_command.py:207-217`); it is not compared against `origin/main`. A stale local `main` would be treated as the trusted revision. Acceptable for a local trusted-main pin, but worth knowing. | `review_command.py:201-217` | tech-lead note; optional future hardening (compare to remote ref). |
| **ADV-9** | advisory | Cosmetic: `jwt_token = ""` in `AppIssuer.acquire`'s `finally` (`review_credentials.py:442`) is a no-op for an immutable `str`, and `run_publish` re-resolves trust when `trusted` is not passed even though the caller already resolved it (harmless double git read; the function also deletes `resolved` with `del resolved` at `review_command.py:586`). | `review_credentials.py:441-442`; `review_command.py:581-586` | cosmetic; no action required. |

### Rejected/superseded candidate findings

- *"Roadmap warnings increased/changed (audit baseline 63)"* — **rejected**: a faithful base rebuild gives 62 warnings, identical list to HEAD; the audit's 63 was a count outlier.
- *"PERF-R25 still says a reviewer session starts only through the launcher"* — **rejected as a defect**: `PERF-R25` is an append-only historical row the task explicitly required to preserve untouched; `PERF-R26` is the recorded append-only successor for credential transport, and every operating instruction surface routes to the shared action.
- *"The command cannot run from this worktree"* — **not a defect**: running from a linked worktree is refused by design (the command executes only from the verified main checkout); verified live (`UnsafeCheckoutError`, exit 1).

---

## 7. Checks run inventory (all at `c7f6893d7ffb1c3383e1a82d0a06389afc1e5333`)

Code and tests are byte-identical between implementation revision `ea724b0cc4cee6b2caa33c7b8dff74c5d2fec289` and `c7f6893d` (`git diff --stat ea724b0c..HEAD -- .ai/tools tests/test_review_command.py tests/test_review_credentials.py` is empty); only the closure record, `docs/ROADMAP.md` and the `LIVE_REGION_SHA256` pin differ. Therefore the focused results apply to both revisions.

| # | Command | Result |
| --- | --- | --- |
| 1 | `uv run --no-sync pytest -q --no-cov tests/test_review_credentials.py tests/test_review_command.py` | **109 passed** in 14.47 s (exit 0) — includes the Windows `gh.cmd` child end-to-end test |
| 2 | `uv run --no-sync pytest -q --no-cov tests/test_planning_docs.py` | **33 passed** in 5.08 s (exit 0) |
| 3 | `uv run --no-sync pytest -q --no-cov tests/test_roadmap_render.py` | **41 passed** in 13.74 s (exit 0) |
| 4 | `.\Makefile.ps1 roadmap-check` | `verdict: 0 fail, 62 warn (exit 0)` |
| 5 | `uv run --no-sync python .ai/tools/roadmap.py check` (HEAD and rebuilt base `0176c88f`) | HEAD `0 fail, 62 warn`; base `0 fail, 62 warn`; warning lists identical |
| 6 | `uv run --no-sync ruff check .ai/tools/review_command.py .ai/tools/review_credentials.py .ai/tools/review_gh.py tests/test_review_command.py tests/test_review_credentials.py` | `All checks passed!` (exit 0) |
| 7 | `uv run --no-sync ruff format --check` (same five paths) | `5 files already formatted` (exit 0) |
| 8 | `uv run --no-sync pytest -q --no-cov tests/test_architecture_hygiene.py` | **9 passed** in 2.76 s |
| 9 | `uv run --no-sync pytest -q --no-cov tests/test_planning_graph.py tests/test_check_task_move.py` | **121 passed** in 76.21 s |
| 10 | `check_task_move.py verify … d635132a… 75e57671… c7f6893d…` | `Verified task move in c7f6893d…` (exit 0) |
| 11 | Validator role-text parity (scratch script, `tomllib` decode; review-lane section) | 17 lines each, `identical: True` |
| 12 | `uv run --no-sync python .ai/tools/review_command.py preflight --pr 12` from the linked worktree | `UnsafeCheckoutError: … running from a linked worktree …; run the verified main-checkout command at C:\py_dev\mkobi\.ai\tools\review_command.py` (exit 1, before credential) |
| 13 | `uv run --no-sync python .ai/tools/review_command.py --help` | usage printed (three subcommands) |
| 14 | `git ls-remote --heads origin` | no new branch; `main` = `0176c88f` |
| 15 | Base-vs-HEAD blob equality for `210,252,316,362,382,414,435,518,551,512` records | all unchanged |
| 16 | `git diff --name-only 0176c88f..HEAD -- .github .ai/roadmap.yaml .ai/objectives.yaml pyproject.toml uv.lock` | empty (no workflow/ruleset/CODEOWNERS/registry/dependency change) |
| 17 | Legacy launcher versioned block comparison (base vs HEAD, Recipe 18) | identical (out-of-scope launcher contract untouched) |

---

## 8. Checks not run (with reason/owner)

| Check | Reason | Owner / missing input |
| --- | --- | --- |
| Live `review_command.py preflight/publish` against GitHub with the real App `6375994` issuer | Prohibited in this session: requires operator-enrolled/verified signing credential; no secret content read; no live check run without PO designation and authorization | `518` / operator + Product Owner (missing: verified enrollment, designated open PR) |
| Live read-only proof in an already-open normal Codex Desktop chat and installed OpenCode entry point; actual installed OpenCode mode | Not observed in this session; recorded unverified in the closure | `518` |
| Live `Authorization` scheme acceptance for the App JWT through `gh` (ADV-3) | Offline tests use a mocked `gh` child; no network | `518` |
| Authenticated re-query of the live ruleset `30135882`, `.github/CODEOWNERS` and GitHub settings | Not required by plan 114; no authenticated `gh` call performed; recorded facts taken from `PERF-R24`/`PERF-R26` and plan 112 | Product Owner (settings owner); unchanged by this session |
| `.\Makefile.ps1 test-all`, Docker-backed suites, `npm` frontend suites | Out of scope for this task (no `src/`/`frontend/` change); plan 114 requires focused + planning suites only | tech-lead if full-suite evidence is wanted |
| `roadmap.py render` / any mutation-capable planning command | Read-only validator; the closure render+pin already committed and verified | — |

---

## 9. Rollout and execution validation

- **Dependency order holds:** `560`, `562`, `563` terminal `done/`; `564` closed `done`; `564 → 518` remains the only open in-batch edge; parent `512` still `in-progress` and not closed. No cycle, no hidden dependency.
- **Live proof is post-merge by construction:** the trust check requires `.ai/tools/review_command.py` in the verified main checkout. The primary checkout `C:/py_dev/mkobi` is on `main` at `0176c88f` and does **not** contain the module yet (`Test-Path C:/py_dev/mkobi/.ai/tools/review_command.py` → `False`); running the command from a worktree is refused. Therefore `518`'s live proof must happen after this change reaches `main` (or against a main checkout pinned at a revision containing 564), and not from the PR worktree. This is expected, not a defect; `518` should also record the actual installed OpenCode mode and the observed scope/cleanup booleans.
- **No remote/rollback risk:** no branch pushed, no settings changed, no dependency added; reverting the commits leaves the tree at `0176c88f` with no side effects. The new `.ai/tools` modules are additive and imported only by the new tests and the command itself.
- **Main-checkout observation:** `git -C C:/py_dev/mkobi status --porcelain` shows a pre-existing unrelated modification `.kilo/agent-manager.json`; the trust check only compares the three trusted modules, so it does not affect `564`, but the main checkout is not fully clean.
- **Secret hygiene:** no `.mkobot` file content was read or decrypted in this session; the tests use throwaway fake PEMs/fake protectors; the Windows DPAPI roundtrip tests use `tmp_path`/temp `USERPROFILE`, never the operator store.

---

## 10. Required fixes

None. No blocking finding was identified.

## 11. Advisory recommendations

1. In `518`'s live proof, explicitly verify (a) that `gh api` with the App JWT as `GH_TOKEN` authenticates against `GET /app`, `GET /repos/manicko/mkobi/installation` and `POST /app/installations/<id>/access_tokens` (ADV-3), and (b) the live App `6375994` installation permission grant (`checks: write`, `contents: read`, `pull_requests: read`) (ADV-5).
2. Operator/Product Owner: confirm (without printing secret material) that the existing `%USERPROFILE%\.mkobot\review-app.json` matches the `app_id: 6375994` metadata shape, or plan to move stale files before re-enrolling (ADV-4).
3. tech-lead: align `docs/06-backend/testing.md:2605-2606` to the shared command's operation-local credential (ADV-1); optionally tighten Recipe 18's "adds no helper or dependency" wording (ADV-2).
4. Implementor (optional hardening): chain the cleanup error or fail loudly when `CredentialBoundary.__exit__` cleanup fails during an already-failing operation (ADV-6); add a `cmd`/`bat` launcher path-with-spaces case if the shim fallback is ever relied on (ADV-7).
5. tech-lead: decide whether the trusted-main pin should also compare `refs/heads/main` to `origin/main` (ADV-8).

---

## 12. Signature

- **Agent:** `validator` (independent batch Validator; read-only code and Git access)
- **Date:** 2026-12-27
- **Revision observed:** `c7f6893d7ffb1c3383e1a82d0a06389afc1e5333`, worktree `C:\py_dev\mkobi\.worktrees\misty-pixel`, `git status --porcelain` empty before and after every check
- **Verdict:** `ACCEPTED WITH ADVISORIES` (Delivery: ACCEPTED; Quality: ACCEPTED; Evidence: ACCEPTED; no blocking finding)
- **Scope reminder:** milestone `PERF-04` and objective `OBJ-033` acceptance, and any live publication, remain the maintainer's and Product Owner's decisions; this validator accepts the reviewed `564` batch only and never accepts a milestone or objective.
