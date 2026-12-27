# 114 - On-demand review credentials dispatch (batch 512 member 564, selected non-Codex session set)

This session plan serves the selected non-Codex session batch - the eleven candidate records the user selected from
`.ai/tasks/todo/`, of which exactly one unit is dispatchable: implementation member `564` of execution batch `512`.
It fixes the dispatch entry, the dependency edges the work must respect, the choices already fixed by the signed
audit, plan 112, the closed research 562 report, the decision register and the task record, the limits the work must
respect and the criteria that end the session. Lifecycle, retention, closure and task-schema rules stay with
[Development Process - Plan authoring](../../docs/00-overview/development-process.md#plan-authoring),
[Execution batches](../../docs/00-overview/development-process.md#execution-batches) and
[Closure](../../docs/00-overview/development-process.md#closure); this document carries no task status, no roadmap
table, no milestone state and no status column. This plan owns **dispatch only**: the design authority stays with
plan 112's `R512-REVIEWER-ON-DEMAND-01` replan, the closed research 562 report
[`.ai/research/562-codex-desktop-reviewer-launcher.md`](../research/562-codex-desktop-reviewer-launcher.md),
decision register rows
[`PERF-R24` and `PERF-R25`](../../docs/00-overview/decision-register.md#performance-and-single-pass-processing) and
the task record
[`.ai/tasks/todo/564-acquire-review-credentials-on-demand.yaml`](../tasks/todo/564-acquire-review-credentials-on-demand.yaml).
None of them is rewritten or superseded here.

- **Milestone:** `PERF-04`, registered in [`.ai/roadmap.yaml`](../roadmap.yaml) with `status: planned`,
  `accepts_when` `C1`-`C5` and `review_by: 2027-01-15`. The milestone's registered `plan:` pointer names
  [112-continuous-architecture-performance-assurance.md](112-continuous-architecture-performance-assurance.md);
  this session plan is an **additional dispatch plan** for the batch members it dispatches, not the milestone's
  registered plan. No milestone row is quoted or changed here.
- **Objective:** `OBJ-033`.
- **Execution batch:** `512` (parent
  [`.ai/tasks/todo/512-continuous-architecture-performance-assurance.yaml`](../tasks/todo/512-continuous-architecture-performance-assurance.yaml),
  `type: batch`, executor `DeepSeek`, verification owner `Codex`).
- **Unit under dispatch:** member `564`, "Acquire review credentials on demand in normal Codex and OpenCode
  sessions", `type: implementation`, executor `DeepSeek`, verification owner `Codex`, `batch_parent: '512'`. It is
  dispatched **through its parent `512`** and is never reported as an independent task.
- **Source and evidence base:** the signed read-only audit
  [`.ai/tmp/audit-implement-multiple-tasks-2026-12-27.md`](../tmp/audit-implement-multiple-tasks-2026-12-27.md),
  which records the engine facts at `0176c88fe6fbf16af50904408c4dc48fcc83fe7c`: batch parent `512` is
  `in-progress`, `internal_ready_tasks(graph, "512") = (564,)`, `internal_readiness(564) = ready`,
  `internal_readiness(518) = pending ('waits on 564')`, `resolve_entry(564) -> 512 (batch_parent)`,
  `global_readiness(551) = ready` but completion requires Product Owner remote writes, and `252`, `210`, `362`,
  `414`, `435` are blocked. The per-candidate premises are not re-derived here.
- **Date and revision:** 2026-12-27 at `0176c88fe6fbf16af50904408c4dc48fcc83fe7c` (branch
  `worktree/mkobi-misty-pixel-73a051f6`, `git status --porcelain` empty).
- **Write scope of this plan:** this file only; see §6.

## 1. Selected set, order and dependencies

### 1.1 Selected set and dispatch order

Eleven candidate records were considered from the selected non-Codex set: `210`, `252`, `316`, `362`, `382`, `414`,
`435`, `512`, `518`, `551` and `564`. Exactly **one dispatchable unit** exists this session, in the order below. One
Implementor lane runs at a time; no other record is dispatched, and no two writers share the tree. A table row
carries order and reason only - no status column and no per-row state.

| Order | Unit | What the work is | Why this position |
| --- | --- | --- | --- |
| 1 | **Batch `512` -> member `564`** | One trusted local review command outside the PR checkout, scoped on-demand GitHub App `6375994` installation-token preflight, mocked-issuer and mocked-`gh` focused tests, and the documentation/role-instruction surfaces named in the record's `documentation_impact`. | The only internally ready member of the executing parent `512` (`internal_ready_tasks(512) = (564,)`, `internal_readiness(564) = ready`). Its three prerequisites `560`, `562` and `563` are terminal; sibling `518` follows it. |

- **Terminal prerequisites of `564`:** `560` (record the active merge gate and the SHA-pinned `agent-review`
  publication procedure), `562` (determine the Codex Desktop reviewer launcher environment mechanism) and `563`
  (add a Codex Desktop mode to the reviewer launcher contract and verification criteria) are all closed records under
  `.ai/tasks/done/`; none is reopened, edited or amended here.
- **Next sibling after `564`:** `518` (independently verify continuous assurance and regression controls) waits on
  `564`; it is `executor: Codex`, so it is excluded from this session and stays open.
- **Parent `512`:** stays `in-progress`; parent closure is integrated acceptance by an independent Validator and is
  never this session's action.

### 1.2 Dependency edges

Edges are taken from the task records (`depends_on`) and verified in the audit at `0176c88f`:

- **Member `564`:** `depends_on: ['560', '562', '563']` - all three resolve to terminal `done/` records; no
  unmet prerequisite and no external `blocked_by` entry.
- **Sibling `518`:** `batch_parent: '512'`, `depends_on` includes `564` (the only unmet prerequisite, together with
  `560`, `562`, `563`); `verifies` includes `564`.
- **Membership is not a dependency.** Parent `512` -> member `564` and `512` -> `518` are orchestration edges and
  are drawn as no edge here, per [Execution batches](../../docs/00-overview/development-process.md#execution-batches).
  Parent `512` itself has `depends_on: ['505']`, which is terminal and satisfied.
- **No edge connects this unit to any held or excluded record** (`210`, `252`, `316`, `362`, `382`, `414`, `435`,
  `551`).

```mermaid
flowchart LR
    T560["560 - merge gate record - docs-specialist"]
    T562["562 - launcher environment research - DeepSeek"]
    T563["563 - launcher Desktop mode - DeepSeek"]
    T564["564 - on-demand review credentials - DeepSeek"]
    T518["518 - independent verification - Codex - excluded"]
    B512["512 - batch parent - DeepSeek"]

    T560 --> T564
    T562 --> T564
    T563 --> T564
    T564 --> T518

    classDef task fill:#cfe8ff,stroke:#2f6f9f,stroke-width:1px,color:#000000
    classDef excluded fill:#ffffff,stroke:#999999,stroke-width:1px,stroke-dasharray:4 3,color:#000000
    classDef held fill:#ffffff,stroke:#2f6f9f,stroke-width:1px,color:#000000

    class T560,T562,T563,T564 task
    class T518 excluded
    class B512 held
```

Legend: solid arrow = task dependency (`depends_on`); dashed node outline = excluded record; filled = the selected
dispatch unit and its prerequisite records; outlined = parent or excluded record. Membership (parent `512` -> its
members) is orchestration and carries no edge. No node carries a readiness, status or state label beyond the record's
own declared executor or the user's non-Codex exclusion.

### 1.3 Held and excluded set (no dispatch)

| Record(s) | Owner / reason recorded | What removes the hold |
| --- | --- | --- |
| **`210`, `316`, `362`, `382`, `414`, `435`, `518`** | Excluded by the user's non-Codex executor filter (`executor: Codex`). For `518` the audit also records the internal readiness reason `waits on 564` and the Product Owner / Maintainer inputs for its live proof. | A later session whose filter includes Codex-executed records; none is edited, dispatched or status-changed here. `518` additionally needs `564` closed by this session's implementing lane. |
| **`252`** | Blocked record: milestone `M03` is blocked; prerequisite `210` is blocked; recorded blocker `release_registry_and_rollback` owned by `Repository maintainer` (exact missing inputs in the audit §4.2). | The maintainer supplies the registry namespace with enforced immutable tags, the approved publish/pull identity and the isolated previously qualified digest set or rollback baseline, and `210` is accepted; `252` stays blocked and is not worked here. |
| **`551`** | Engine-ready, DeepSeek lane, but completion needs Product Owner remote writes: push the prepared source branch, open the pull request, merge it; the Tech Lead chooses the one real PR; the record declares no `verification_owner`. | The Product Owner pushes, opens and merges the designated PR; only then do the closing steps run. Not dispatched this session. |
| **`512`** | Parent batch record, `in-progress`; the sole dispatch entry for its members. Parent closure is integrated acceptance by an independent Validator (never this session) and requires every member terminal, a durable validation report and member dispositions; member `518` is Codex-excluded and stays open. | All members terminal, independent Validator acceptance, a durable validation report under `.ai/tasks/validation/` and member dispositions. `512` remains `in-progress` at session end. |

**What this plan does not change.** No dependency edge is created, removed or reordered; no task record, research
report, plan, milestone row or objective is edited, amended or re-statused; no task id is authored. The record state,
readiness and milestone state observed by the audit stay exactly as the engine holds them.

## 2. Fixed decisions

Conditions on the work, settled by the signed audit, plan 112 `R512-REVIEWER-ON-DEMAND-01`, the closed research 562
report, the decision register and task record `564`; none is reopened by this session.

| ID | Decision | Where it binds |
| --- | --- | --- |
| **F1** | **Dispatch ownership only; design authority stays elsewhere.** This plan fixes entry, order, fixed constraints and exit criteria. Design authority remains plan 112 `R512-REVIEWER-ON-DEMAND-01`, the closed research 562 report, register rows `PERF-R24`/`PERF-R25` and task record `564`; a conflict is resolved by those sources, not by this document. | Header, §1, §4 |
| **F2** | **Selected scope is exactly batch `512` member `564` (DeepSeek lane).** Codex-designated records (`210`, `316`, `362`, `382`, `414`, `435`, `518`) are excluded by the user's non-Codex filter and are never edited, dispatched or amended; held records (`252`, `551`) are reported, not worked; no new task is authored and no task requirement is changed. | §1.1, §1.3, §4, §5 |
| **F3** | **One Implementor lane, serialized; dispatch enters through parent `512`.** A single writer executes `564`; dispatch carries the parent's `batch_context`, the parent stays `in-progress` and is not closed this session, and a member closure releases nothing outside the batch. No member is reported as an independent task. | §1.1, §4, §5 |
| **F4** | **`564` closes `done` on its own evidence through the closure helper, with lifecycle-only mutation.** The only written record fields are `status`, `closure` and - if needed - an appended `amendments` entry (`actor`, `date`, `rationale`, `field`); the rest of the record must stay byte-identical (no criterion, target, evidence line or out-of-scope edit). The queue move is `todo/` -> `done/564-acquire-review-credentials-on-demand_DONE.yaml`; the `roadmap-tree` region is re-rendered and `LIVE_REGION_SHA256` in [tests/test_roadmap_render.py](../../tests/test_roadmap_render.py) is re-pinned to the renderer's digest in the **same commit**; one conventional commit names task `564` and milestone `PERF-04`, and its body states the decision or rejected alternative. Protected fields are never edited and no Git command outside the allowed lifecycle set is used. | §3, §5 `E1` |
| **F5** | **Live-proof boundary is explicit and owned by `518`.** The implementation and focused offline tests (mocked issuer, mocked `gh` child, fake credentials and sanitized assertions) are delivered locally. A live check run requires the Product Owner's explicit designation and authorization of an open PR and is not performed by `564`; a merged PR or a PAT `/user` probe is not publication proof. Live sanitized read-only proof from an already-open normal Codex Desktop chat and the normal installed OpenCode entry point is recorded with its exact missing owner/input where unavailable and is never invented. `518` owns the independent live and negative evidence; `563`/`562` historical records are not reopened; `PERF-R24` and the SHA-pinned App `6375994` merge gate are preserved unchanged. | §3, §4, §5 `E7` |
| **F6** | **Documentation obligations are part of `564`'s implementation, not a follow-up.** Discharged in the same work against the record's own `documentation_impact.affected`: one append-only successor to `PERF-R25` for credential transport (preserving `PERF-R24`) in [docs/00-overview/decision-register.md](../../docs/00-overview/decision-register.md#performance-and-single-pass-processing); the [development-process merge gate](../../docs/00-overview/development-process.md#merge-gate); [Recipe 18](../../docs/99-reference/agent-verification-playbook.md#recipe-18--revision-pinned-pr-review-with-the-process-local-gh_review_token); [`.agents/skills/validate-implementation/SKILL.md`](../../.agents/skills/validate-implementation/SKILL.md), its [review-design reference](../../.agents/skills/validate-implementation/references/review-design.md) and [PR review lane reference](../../.agents/skills/validate-implementation/references/pr-review-lane.md); and [`.codex/agents/validator.toml`](../../.codex/agents/validator.toml) and [`.opencode/agents/validator.md`](../../.opencode/agents/validator.md), which read identically around the one shared review action. | §3, §5 `E5` |
| **F7** | **Evidence is truthful at a pinned revision and secrets stay out of every recorded surface.** No check is reported passed unless executed at the stated revision; environment or authorization gaps are named with owner and missing input, never worked around in production or tests. No secret, token, credential content or `.mkobot` file content is read, printed, logged, committed or stored; no remote write, no dispatch, no branch push, no merge is performed by this session. | §3, §4, §5 `E7` |
| **F8** | **No milestone or objective state is authored.** No `achieved`, `accepted`, `rejected`, `deferred` or `superseded` state is written on `PERF-04`, `OBJ-033`, `OBJ-034`, `OBJ-014`, `OBJ-020`, `OBJ-005` or any other objective or milestone; state remains what the registry and lifecycle owners hold. | §5 `E6` |

## 3. Per-task fixed constraints for `564`

The constraints below bind the implementor of `564` in addition to the record's own `AC1`-`AC5`, the plan 112
`R512-REVIEWER-ON-DEMAND-01` replan boundary and the closed research 562 report. They introduce no requirement beyond
those sources and the signed audit.

**Review entry and trust boundary**

- **One trusted local review command, independent of client launch.** A plain "Review PR #N" request reaches the
  same reviewer command from an already-open normal local Windows Codex Desktop chat and from a session started from
  the normal installed OpenCode entry point, with no `Start-Review.ps1` invocation by the operator, no relaunch, no
  flags, no environment editing and no per-review secret prompt. The old launcher remains optional for explicitly
  requested legacy compatibility only; its contract is not otherwise changed.
- **Trusted command code outside the PR checkout.** Resolve the trusted installed or verified-main command path and
  pin or verify its revision **before** acquiring credentials. The credentialed path executes no PR code and accepts
  no arbitrary command, repository or endpoint forwarding.
- **No client-inherited credential.** The single narrow operation is: plain review request -> trusted local command
  -> verified App issuer -> repository-scoped short-lived credential -> allowed GitHub calls. Credential delivery no
  longer depends on client process inheritance, and both clients share one protected credential source.

**Issuer, App and credential boundary**

- **GitHub App `6375994` only.** Reuse an existing verified issuer if one is available; otherwise allow one-time
  owner enrollment of the App signing credential into one current-user Windows secure store shared by both clients,
  using the existing DPAPI conventions and an established platform or library signing API. Keep signing material
  outside the repository, configuration and shell environment. **The audit observed that `%USERPROFILE%\.mkobot`
  already lists `Publish-AgentReview.ps1`, `review-app-key.dpapi`, `review-app.json`, `review-token.dpapi` and
  `Start-Review.ps1` (names only; contents not read).** "Reuse an existing verified issuer if available" is therefore
  a design question the implementor must verify read-only - whether that issuer is valid, App `6375994`-attributed
  and scoped as required - never an assumption and never a reason to read, decrypt or print the credential content.
- **Fresh installation token on demand.** Mint a fresh installation token for `manicko/mkobi` only, with the read
  scopes needed for PR/head/CI inspection plus `checks: write` for the published verdict; require no `contents` or
  administration write. Verify App attribution and effective scope at the issuer boundary. The local command
  restricts writes to the `agent-review` check run (repository-level GitHub Checks permission is not scoped to a
  check name).
- **No fallback identity.** No fallback to the `mkobot` PAT, ambient GitHub identity, manual hourly renewal or a new
  service/daemon.
- **Operation-local token lifetime and hygiene.** `GH_REVIEW_TOKEN` is present only inside the authorized operation
  while it runs; `GH_TOKEN` is provided to the approved `gh` child only; both are absent afterward. Keep secrets out
  of argv, output, transcripts, history, logs, artifacts, disk token caches, and parent, User or Machine environment.

**Preflight, negative paths and publication**

- **Read-only preflight.** Preflight is read-only on the repository and reports sanitized readiness and identity
  from authenticated installation/repositories reads and selected PR reads. A user-login probe is not proof of
  installation access.
- **Negative paths fail closed without publishing or falling back.** Cover missing input, unsuccessful issuance,
  wrong App/repo/permissions, invalid or expired token, unsafe checkout and failed cleanup.
- **Preserve the 560 publication checks and merge rules.** Re-read the exact PR head immediately before publication,
  prove required CI on that SHA, and fail closed for a moved SHA, failed or missing required checks, or an
  unauthorized target. Publish only the bounded conclusion and verify App `6375994`, the `agent-review` check name
  and the SHA in the result. The write path is proven with mocked GitHub responses by default; a live check run
  requires explicit Product Owner designation and authorization of an open PR.
- **Historical evidence stays historical.** The closed research 562 report and the `563` launcher records are
  referenced, not reopened; record any unavailable client session, App enrollment or designated PR as the exact
  missing owner/input and leave the affected live proof unverified. The actual installed OpenCode mode is recorded
  when it is observed.

**Required checks for closure**

- The focused new review-command tests with a mocked issuer and a mocked `gh` child, run in an isolated Windows
  shell (fake credentials and sanitized assertions only).
- `uv run --no-sync pytest -q --no-cov tests/test_planning_docs.py` (baseline observed by the audit at `0176c88f`:
  33 passed; the planning-docs check also refuses a corpus `FAIL` and a drifted link/anchor).
- `.\Makefile.ps1 roadmap-check` (baseline observed by the audit at `0176c88f`: `0 fail`, 63 pre-existing warnings,
  exit 0; the pre-existing warnings are not claimed as repaired).
- `uv run --no-sync python .ai/tools/roadmap.py render` for the closure re-render of the `roadmap-tree` region, with
  the matching `LIVE_REGION_SHA256` re-pin in [tests/test_roadmap_render.py](../../tests/test_roadmap_render.py) in
  the same commit (the closure helper refuses a stale pin with `RENDER-PIN-STALE`).
- Existing suites must not regress (the review command and its tests are new; no existing test is weakened or
  deleted to pass).

**Closure-step obligations**

- Append one new register row as an **append-only successor to `PERF-R25`** for credential transport in both clients;
  do not edit the existing `PERF-R24` or `PERF-R25` rows; cite the official GitHub installation-token and check-run
  documentation from the plan.
- Keep the eight affected documentation/role surfaces in agreement around the one normal review action: the
  decision register row above, the development-process merge gate text that currently still requires the mandatory
  special launch, Recipe 18, the validate-implementation `SKILL.md` and both references, and both validator role
  texts (`.codex/agents/validator.toml` and `.opencode/agents/validator.md`, reading identically).
- Close `564` through the closure helper with an evidence-backed `closure` block (`state`, `closed_by`, `closed_at`,
  `revision`, `evidence`), the lifecycle-only record mutation, the queue move to
  `.ai/tasks/done/564-acquire-review-credentials-on-demand_DONE.yaml`, the re-render and the re-pin in one commit, and
  a conventional commit subject naming task `564` and milestone `PERF-04` with the decision or rejected alternative in
  the body.

## 4. Environment, evidence and session constraints

1. **Host and toolchain (read-only audit observations at `0176c88f`).** Windows PowerShell host, `.venv` Python
   3.13.14, `uv 0.11.28`; host entry points `codex`, `opencode` and `gh` present; `GH_REVIEW_TOKEN` absent in the
   process and at User scope; Docker daemon up but not needed by this task's focused offline tests.
2. **The new seam does not exist yet.** `.ai/tools` has no tracked review-command, credential or issuer file and no
   review-command test exists at `0176c88f`; `564` creates them. Test names and paths stay within the record's
   declared `files` targets (`.ai/tools`, `tests`).
3. **Live proof is not this session's evidence.** The audit records that live read-only proof in an already-open
   normal Codex Desktop chat and via the normal installed OpenCode entry point is owned by `518`, and any hosted
   publication needs a Product Owner-designated open PR (merged PR #7 is explicitly not a control). `564` records
   the exact missing owner/input where such proof is unavailable and never claims it passed.
4. **Check integrity.** Each mandatory check in §3 runs at the pinned revision; a check that cannot run is reported
   with its reason and owner, never as passed by omission. `tests/test_planning_docs.py` is read-only, and the
   closure-time `render` is the only mutation-capable planning command the closure step needs.

## 5. Exit criteria for the session

The session ends when all of the following hold at one pinned revision, and no earlier.

- **E1 - `564` is implemented and closed on its own evidence.** The review command, its mocked-issuer and mocked-`gh`
  focused tests, and the eight documentation/role updates are delivered; `564` carries the closure block, the
  lifecycle-only record mutation and the queue move `todo/` -> `done/564-acquire-review-credentials-on-demand_DONE.yaml`;
  the `roadmap-tree` re-render and the `LIVE_REGION_SHA256` re-pin are in the same commit; one scoped conventional
  commit names task `564` and milestone `PERF-04`; the diff contains no unrelated record or source change.
- **E2 - every mandatory check passes or its failure is named.** The focused new review-command tests in an isolated
  Windows shell, `uv run --no-sync pytest -q --no-cov tests/test_planning_docs.py`, `.\Makefile.ps1 roadmap-check`
  (`0 fail` at the closing revision, pre-existing warnings unchanged) and the closure re-render all pass at the
  closing revision, or a failure/unrun check is named with its reason and owner; existing suites do not regress.
- **E3 - obeying, held and excluded outcomes are reported.** The session report states that batch `512` member `564`
  was dispatched through parent `512` and closed; held `252` and `551` and excluded `210`, `316`, `362`, `382`,
  `414`, `435`, `518` are reported with their owner and missing input or exclusion reason, not worked.
- **E4 - parent and sibling states are preserved.** `512` remains `in-progress` and is not closed; `518` remains
  `open` (pending) and undischarged; no member closure is reported as releasing anything outside the batch; no
  dependency edge, task record or milestone state changes beyond `564`'s lifecycle-only closure; no new task id is
  authored.
- **E5 - documentation obligations are discharged within `564`'s scope.** The append-only `PERF-R25` successor for
  credential transport exists with `PERF-R24` and the existing rows untouched; the development-process merge gate,
  Recipe 18, the validate-implementation `SKILL.md` and both references, and both validator role texts agree on the
  one shared review action; no documentation drifts beyond `564`'s declared `documentation_impact.affected` list.
- **E6 - no milestone or objective state is authored.** `PERF-04` remains `planned`; `OBJ-033` and every other
  objective remain what their owners hold; no accepted, rejected, deferred or superseded state is written.
- **E7 - evidence honesty and secret hygiene hold.** No unrun check or live proof is reported passed; unavailable live
  proof carries the exact missing owner/input; no secret, token, credential content or `.mkobot` file content is read,
  printed, logged, committed or stored; no remote write, dispatch, push or merge occurred; `PERF-R24` and the
  SHA-pinned App `6375994` merge gate are unchanged.
- **E8 - the session report is complete.** The report lists every check run and not run with its revision, the
  commit and closure evidence for `564`, the held/excluded outcomes, and the exact missing inputs for anything left
  unverified.

## 6. Write scope of this plan

This plan writes **this file only**: `.ai/plans/114-acquire-review-credentials-on-demand-execution.md`. `.ai/tasks/`,
`.ai/roadmap.yaml`, `.ai/objectives.yaml`, `.ai/research/`, `.ai/plans/112-*.md` and the other plans, `src/`, `tests/`,
`frontend/`, `docs/`, `.agents/`, `.codex/`, `.opencode/` and Git state are outside this planning write. No
`plan-tasks` `PLAN` or `EXTEND` operation ran for this file: the task records exist and cover the work, so no task id
was authored, no task was amended and no dependency edge was created. No commit was made.
