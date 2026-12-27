# Pull-request delivery for the worktree lifecycle (MNT-02, OBJ-034)

Milestone `MNT-02` (Hosted CI verification on the integrated branch, track `mnt`), objective `OBJ-034`
(`kind: maintenance`). Authored by `plan-tasks` `PLAN` on 2026-12-24 for the admission request the Product
Owner confirmed on 2026-12-24; the run stopped at a model usage limit after writing these files and was resumed
on 2026-12-25 to verify the state, re-render and return the contract, with no record rewritten. Evidence was
read at revision `0d85c9ec9864fcbc1d87939393b239417b8140e3`; every
file the audit listed equals `main` at `23d467306a594689bdc7bd148333e7bef2ee9044`. Nothing was executed for
the audit: every statement below about current behaviour comes from reading the files.

Reconciled by `plan-tasks` on 2026-12-25 against the independent audit
`.ai/tmp/audit-pr-flow/auditor-report.md` (findings `AUD-01` to `AUD-32`, observed at
`0d85c9ec9864fcbc1d87939393b239417b8140e3` with this plan's drafts uncommitted). `EXTEND` authored the
disposing audit record `552` (register row `DISP-1`) and `RECONCILE` amended the planning tasks - numbered
547 to 551 then, now 553, 554 and 549 to 551, see the renumbering reconciliation note below - the
design points and every section the audit corrected; the task records are the contract and the `residual_items`
of `552` are the authoritative disposition record. The audit's own verdict on the plan was that its findings
are confirmed in substance and that five items needed reconciliation: the disposing audit record, the `C2`
wording against design point D4, the `C4` protected-branch contradiction, the unresolvable
`refs/remotes/origin/HEAD` selection, and the `DRL-9` clash; all five are resolved here and in the task
records, and the audit's open risks are resolved as design points D5 to D8.

**Renumbering reconciliation (2026-12-25, after merge `ccbfb7d6`).** The merge of batch 512's branch brought
the closed batch 512 records `547`
(`.ai/tasks/done/547-derive-recovery-delivery-timeouts-through-the-shared-conversion_DONE.yaml`) and `548`
(`.ai/tasks/done/548-document-the-independent-pr-review-lane-merge-gate-and-reviewer-launcher_DONE.yaml`)
into this tree, colliding with the two planning drafts this plan had authored under those ids. `RECONCILE`
renumbered only the unstarted OBJ-034 planning records: `547 -> 553` and `548 -> 554`, each with `former_id`
and a `record_correction` note. The closed batch 512 records keep their ids and are not edited; the other
four planning tasks keep `549` to `552`; every live reference in this plan and in the tasks names the new
ids (`depends_on`, `verifies`, the `source_section` of `554`, the text of `549` to `552`, the disposition
table, the obligations and the graph below). Task `512`, task `518` and the batch 512 plan are untouched;
their dependencies on `547` and `548` resolve to the closed batch 512 records. The old ids 547 and 548 are
not retired - they belong to the closed batch 512 tasks, and the removed OBJ-034 strings `547`/`548` are
recorded only in the two `record_correction` notes and in the appended `amendments` entries that name the
mapping.

Follow [plan authoring](../../docs/00-overview/development-process.md#plan-authoring), the
[objective lifecycle](../../docs/00-overview/development-process.md#objective-lifecycle) and
[plan-tasks](../../.agents/skills/plan-tasks/SKILL.md). This plan carries no task status, no milestone state
and no roadmap table; those live in the task files and in `.ai/roadmap.yaml`.

## Admission

- **Statement (verbatim).** "Work from a worktree reaches `main` only through a pull request on GitHub. The
  `finish` command and the whole branch development process are rebuilt on that delivery, and the worktree,
  its branch and its resources are removed only after that pull request has merged."
- **Owner** `tech-lead`. **Milestone** `MNT-02`, confirmed present in `.ai/roadmap.yaml` with `review_by`
  `2027-01-15`. **Kind** `maintenance`, justified by the ruleset of 2026-12-23 that rejects direct pushes to
  `main` and thereby invalidated the local fast-forward integration the worktree lifecycle was built on; no
  product behaviour changes.
- **Criteria.** `C1` preparation moves no local branch; `C2` a second explicit step closes after the pull
  request merged; `C3` remote ancestry is integration proof for `fullclean` and `worktree-purge`; `C4` a local
  non-default target keeps working; `C5` every broken or misleading artifact is corrected or left with a
  recorded reason, a superseding register row for `D-17-1` is added and tests pin the stages, the proof and
  the exit codes; `C6` one end-to-end demonstration with evidence. The admitted text is in
  `.ai/objectives.yaml` and is not restated here.
- **Sources.** The audit `.ai/tmp/audit-pr-flow/report.md`, findings `APF-01` to `APF-25` (observed at
  `0d85c9ec9864fcbc1d87939393b239417b8140e3`), the independent audit
  `.ai/tmp/audit-pr-flow/auditor-report.md`, findings `AUD-01` to `AUD-32` (observed at
  `0d85c9ec9864fcbc1d87939393b239417b8140e3` with this plan's drafts uncommitted), and the Product Owner
  decisions of 2026-12-23 and 2026-12-24 recorded in the first report's summary. Both reports are scratch and
  go with the milestone, so every disposition is recorded on task `552`'s `residual_items` (register row
  `DISP-1`, the record the acceptance gate reads) and repeated in this plan's narrative tables.
- **Scope the work may not absorb.** Product code under `src/` and `frontend/` (no behaviour change); the
  composition of CI gates and the files under `.github/workflows/` (owned by batch 512 and its decisions);
  GitHub repository settings and the ruleset (Product Owner-owned); the reviewer verdict lane (delivered
  separately: pull request #5 and the batch 512 member for finding `R512-REVIEW-LANE-01`); the other batch 512
  findings; new dependencies or services (not justified); Docker cleanup semantics other than the integration
  proof (ruled by `DRL-1` to `DRL-14`).

## Binding decisions and constraints

The plan may not reopen these; each task that touches one cites it.

1. **Ruleset facts.** A change reaches `main` only through a pull request merged on GitHub. Merges are merge
   commits only, so a merged source tip stays an ancestor of `main`. The branch must be up to date before it
   merges (strict up-to-date policy). There are no bypass actors.
2. **The principle of `D-17-1`.** A target never moves onto an unverified integration. With a pull request,
   the hosted required checks on the merge result are that verification. Only the mechanism of `D-17-1` (the
   local fast-forward) is superseded, by a new register row.
3. **`DRL-7`, `DRL-9`, `DRL-10`, `DRL-11`, `DRL-14`.** Native Git, Worktrunk and OpenCode mechanisms stay
   authoritative and are not duplicated. Task completion and cleanup completion stay separate gates: the
   unchanged `worktree-finish` stages keep their names, exit codes and gate on the local-target path, and
   cleanup is authorised only after success is recorded or the work is explicitly abandoned; on the
   default-branch path the stage set and the cleanup authority are superseded by `D-17-2` (binding decision
   8), where success means the gate passed and containment in the fetched remote default branch is proven.
   Branch, worktree, session, Docker resources and temporary artifacts stay one working environment. The
   audit stays read-only and report-only and performs no fetch. Docker cleanup semantics are unchanged
   except for the integration proof.
4. **Agents never push, dispatch or rerun.** The Product Owner pushes the branch, opens and merges the pull
   request, and performs every other remote write. Agents read hosted evidence only through the read-only
   protocol of task 521 (`PERF-R15`).
5. **Repository rules in `AGENTS.md`.** English only, follow existing patterns, no new abstraction without
   justification, typed constants where a closed vocabulary is introduced, documentation kept current.
6. **Dispositions are read from a research or audit record (register row `DISP-1`).**
   `planning_acceptance.undisposed_findings` reads a disposition only from a `research` or `audit` record's
   `residual_items` that has a recorded `research_verdict`; this plan's prose is not read. Task `552` is
   that record for both reports: `research_verdict: go` and one residual item per material finding, with
   the disposition, owner and carrier. A disposition that evidence overturns is corrected through
   `plan-tasks`, never edited in place.
7. **`C2` and design point D4 are reconciled without rewriting the admitted criterion.** `C2` says the
   closing step deletes the remote branch; D4 and `554` AC8 print the Product Owner's command instead,
   because binding decision 4 keeps every remote write with the Product Owner. `554` and `551` state that
   the Product Owner executes the printed deletion command; the exact clarifying amendment for `C2` is
   returned with this plan as a pending decision for `product-owner`, and until it is recorded nobody edits
   the admitted text.
8. **`DRL-9` is superseded where the contract changed it, and the supersession is visible.** The register
   row `D-17-2` appended by `549` cites the Product Owner confirmation of 2026-12-24 recorded in this
   plan's Admission as its authority and states which clauses of `DRL-9` it supersedes - the mandatory
   stage enumeration (`push 13`, `fullclean 15` on the default-branch path become `fetch 16`,
   `merge-proof 17` and `handoff`, with `rebase`, `check` and `test` kept) and the cleanup authority
   "recorded success through integration evidence", which becomes success plus containment in the fetched
   remote default branch. The rest of `DRL-9` (separation of task completion and cleanup completion, the
   retry-once rule, native concurrency and active-session protections, no new lease or registry) and
   `DRL-7`, `DRL-10`, `DRL-11`, `DRL-14` stand. Only the status cells of `D-17-1` and `DRL-9` are marked
   partly superseded by `D-17-2` in both registers; no other cell of an existing row is rewritten.

## Evidence at the planning revision

The seam is the worktree lifecycle in `Makefile.ps1`: `Invoke-WorktreeFinish`, `Test-WorktreeIntegrated`,
`Assert-WorktreeCleanupAllowed`, `Invoke-WorktreePurge`, the script constant `IntegrationBranch`
(`feat/react`) and the help text printed by `Show-Help`.

- `Invoke-WorktreeFinish` requires an existing local target, rebases the source onto it, runs `check` and the
  full `test` on the rebased tip, fast-forwards the target with `git-wt step push`, records integration
  evidence (`refs/mkobi/integrated/<key>` and a JSON record), then runs `fullclean --yes --worktree-only`.
  Its exit codes are 1 precondition, 10 rebase, 11 check, 12 test, 13 push, 14 evidence, 15 fullclean.
- `Test-WorktreeIntegrated` answers true only for a matching recorded evidence ref or ancestry in the local
  `refs/heads/feat/react`. `Assert-WorktreeCleanupAllowed` and `Invoke-WorktreePurge` rely on those two
  proofs; `--allow-unmerged` is the abandonment override.
- `Get-GitNativeInventory` in `.ai/tools/docker_resource_lifecycle.ps1` computes `Integrated` from the same
  two local facts, and `Set-LifecycleEnvironmentClassification` builds the cleanup candidate
  `clean-integrated-inactive-candidate` on it.
- `git-wt step rebase` accepts a branch, a tag or a commit as its target, so a remote-tracking ref is a valid
  rebase base. `test-shadow` already prefers `origin/main` as a base and reads the remote-tracking ref without
  fetching.
- No agent permission table holds a rule for `git fetch`; `git push` is denied or asks for every role. Several
  Makefile targets already reach the network when an agent runs them (`uv-sync`, `fe-install`, `init`).
- `.ai/context/commands.md` documents the same `worktree-finish` entries as `.kilo/rules/commands.md`. The
  audit lists only the second; both are in scope because they mirror each other.
- Not examined by the audit and not relied on here: runtime behaviour of any target, the contents of the
  tests beyond the lines the audit listed, and checkouts other than the primary one.

**Auditor corrections at the same revision** (independent audit, `AUD-01` to `AUD-32`; every finding
confirmed in substance): `Invoke-WorktreeFinish` spans Makefile.ps1 5015-5183 (not 5175), its precondition
is 5042-5046, the target read is 5053 and the rebase 5080-5081 while 5076 is the already-integrated
message; `Invoke-WorktreePurge` spans 5201-5293; the guard refusal is 4941-4942; the cleanup and lifecycle
tests create `feat/react` and recorded evidence only; the finish-gate test module
(`tests/test_makefile_worktree_finish_gate.py`) runs on a repository with no remote (fixture at 177,
`_run_finish` at 235 defaults to `main`) and asserts a local `main` fast-forward; `feat/react` protection
is declared in `Makefile.ps1`, `docker/resource-lifecycle.json` and `tests/test_docker_resource_lifecycle.py`
and contradicts a refusal of "every protected branch"; the worktree guide's Ownership and cleanup section
(401-437) and the evidence table (619-631) were not in the original list; `docs/06-backend/testing.md`
967-969 hard-codes the host-contract counts; `docs/11-guides/docker.md` 278-280 claims the stage names and
exit codes `0/1/10-15` are preserved, which the new target and codes 16/17 falsify; `.ai/context/commands.md`
319, 351 mirrors `.kilo/rules/commands.md`; three further stale "no branch protection or ruleset"
statements sit at `ci.yml` 25-28 (also 916-918, 1082-1084, 1150), `docs/06-backend/testing.md` 2564-2567
and `docs/10-deployment/dependency-maintenance.md` 346; live todo task `435` waits for a hosted run whose
trigger does not exist; `planning_acceptance.undisposed_findings` reads dispositions only from a
`research`/`audit` record's `residual_items` (`DISP-1`); the readiness evidence is missing from the
enumerated protected-evidence lists; the primary checkout's local `main` is 4cec23eb, 51 commits behind
`origin/main` 23d46730, with one uncommitted change; and no agent permission table carries a `git fetch`
rule.

## Design points resolved by this plan

The admission request left four questions open (D1 to D4). The independent audit added three open risks
and one selection ambiguity, resolved here as D5 to D8. Each is resolved below from an admitted criterion
or a binding decision, with the alternative it rejects, so no task has to choose a ruling. The Tech Lead
may overrule any of them with a `REPLAN` before dispatch; no task is authored against an unanswered
question.

| # | Question | Resolution | Authority | Rejected alternative |
| --- | --- | --- | --- | --- |
| D1 | Does the local gate (`check` and the full `test`, about 30 minutes) stay mandatory before the pull request, now that the hosted required checks run on the merge result? | It stays mandatory and has no skip flag: the preparation step always runs both on the rebased tip. The hosted checks remain the verification that lets `main` move. | Criterion `C1` (Product Owner-confirmed statement of 2026-12-24) and the principle of `D-17-1`. | An optional gate, which would contradict `C1`; making it optional is a criterion amendment under the authority policy, not a plan choice. |
| D2 | May the Makefile run `git fetch` itself, or does it require an already fetched remote branch? | The preparation step (default-branch path) and the closing step each run `git fetch origin` first, which updates remote-tracking refs only. A failed fetch stops the step with a named refusal and nothing else runs. The proof itself only reads the local remote-tracking ref, and the lifecycle audit never fetches. | `DRL-7` (native Git is the mechanism); no permission rule denies a fetch; `C2` requires the proof to follow a fetch. | Requiring an already fetched branch: a stale remote-tracking ref cannot be detected without a fetch, so the preparation would spend the gate on a stale base that the strict up-to-date policy then refuses, and the closing step would report a merged branch as unmerged. An opt-out flag was rejected because `C2` requires a fetch before the proof. |
| D3 | Which names and exit codes do the new stages get? | Unchanged stages keep their names and codes. New: stage `fetch` exits 16, stage `merge-proof` exits 17, stage `handoff` is the success marker of each step. The new target is `worktree-close`. | `DRL-9` for the unchanged local-target names and codes, whose default-branch stage enumeration is superseded by `D-17-2` (binding decision 8); naming follows the existing `worktree-<verb>` pattern. | Reusing `push` (13) or `fullclean` (15) for a different meaning, or a second exit-code range for the closing step, which would break the single code-to-stage mapping of the `/finish` command. |
| D4 | The closing step must "delete the remote branch" (`C2`), yet agents never push. Who deletes it? | The closing step performs no remote write. After a successful cleanup it prints the Product Owner's command that deletes the remote branch, exactly as the preparation step prints the push and pull-request commands, or reports that the remote branch is already gone; the Product Owner executes that printed deletion command, and `C2` is satisfied in that reading (binding decision 7; a clarifying amendment of `C2` is returned to the Product Owner with this plan). | Binding decision 4 (agents never push; the Product Owner performs every remote write); the print pattern of `C1`. | Running `git push --delete` from the Makefile: an agent invoking the step would push through a wrapper and bypass the permission tables. Enabling GitHub's automatic head-branch deletion is a repository setting the Product Owner may choose; it is outside this objective and not required. |
| D5 | The Makefile-initiated `git fetch` is ungated: no agent permission table has a `git fetch` rule, so a step invoked through `pwsh ./Makefile.ps1 ...` updates remote-tracking refs without the `git push *` prompt. Is that accepted, or does a permission rule change? | **Decided by the Product Owner on 2026-12-25, approving the Tech Lead's recommendation.** Explicit `git fetch` rows are recorded in every permission surface: allow a direct `git fetch` for analyst, implementor, planner, researcher, tech-lead and validator; deny it for auditor (the `DRL-11` reason is stated: an audit is strictly read-only and never fetches), docs-specialist and test-engineer (test-engineer is deny by default today; the explicit row keeps the surfaces uniform). The rows govern only a `git fetch` command an agent runs directly: they do not gate the `git fetch` that `worktree-finish` and `worktree-close` run as a child process of a Makefile invocation, which remains governed by the permission on the Makefile command. Task `555` carries the change in `.codex/agent-permissions.md`, `.opencode/agents/<role>.md` and `.kilo/agents/<role>.md` for the nine roles, plus the boundary note in `docs/11-guides/worktree-development.md`; the objective's scope was amended to name the permission surfaces, and `549` documents that both steps fetch `origin`. | Product Owner approval of the Tech Lead recommendation, 2026-12-25 (D5 decision); `DRL-11` for the auditor denial; `DRL-7` (native Git); binding decision 4 constrains pushes, not direct reads. | Leaving `git fetch` bound only by the generic allow: rejected - it binds every role to allow, conflicts with `DRL-11` for the auditor and leaves each role's shell policy unstated. Banning the fetch and requiring a manual fetch before each step: rejected with D2, a stale remote-tracking ref cannot be detected. |
| D6 | `worktree-close` cannot run offline, because D2 rejected an opt-out fetch. | Accepted consequence of `C2`: the closing step always fetches first; on a host with no network it fails at the `fetch` stage (exit 16) and changes nothing, and the operator fetches or retries from a host with network. No offline skip flag is added. | `C2` (the proof follows a fetch); binding decision 2. | An offline flag: it would let an unrefreshed remote-tracking ref pass a "proof" and is a `C2` amendment, not a plan choice; re-entry is a `C2` amendment if the Product Owner wants offline closing. |
| D7 | The remote-ancestry proof widens "integrated": a worktree branch created at `origin/main` with no commits is already contained and therefore integrated. | Accepted: such a branch has nothing to integrate, so containment is the correct reading, and it widens the cleanup candidate classification to empty worktrees - harmless for data, noisy for the audit. No "at least one commit" threshold is added because it would be a second definition of integration. Recorded in `553` AC9 and in the guide sentence `549` writes. | `C3` and the ancestry rule of `APF-05`; `DRL-7`. | A second rule requiring at least one commit ahead: two definitions of integration that can disagree. Excluding empty branches from the lifecycle classification: a second reader of the same fact, outside the proof. |
| D8 | Which path does a bare `main` target select when `refs/remotes/origin/HEAD` cannot be resolved, without declaring `main` a second time? | The default-branch path is selected only when the target names the remote default branch exactly as `refs/remotes/origin/HEAD` resolves it: its short branch name, its remote-tracking ref `refs/remotes/origin/<name>`, or the `origin/<name>` shorthand. Any other existing local branch takes the local-target path, which refuses the default branch and every protected branch other than the integration branch `feat/react`. When `refs/remotes/origin/HEAD` cannot be resolved, `worktree-finish` refuses at the `precondition` stage (exit 1) for every target and names `git remote set-head origin --auto`; neither path is selected and no branch is moved. `C4` therefore keeps working wherever the remote default branch is resolvable, which is a normal clone. | `C4`; the admitted "declared nowhere a second time" rule of the remote default branch; `APF-05`/`AUD-05`. | Hard-coding `main` as a fallback: a second declaration of the default branch, which the plan forbids and which breaks a repository whose default branch is not `main`. Letting a bare `main` fall to the local-target path when the symbolic ref is missing: it could move the default branch, the one thing the contract forbids. |

A fifth execution choice is left to the Tech Lead when the demonstration is dispatched: the one real pull
request of `C6` may be the pull request that delivers this objective's own change (recommended, because the
new targets then exist in the worktree that runs them) or a small dedicated change started from an
up-to-date `origin/main` after this objective has merged. Either satisfies `C6`.

## The delivered contract

This is the contract every task implements, documents or verifies. A task that cannot keep one line of it
stops and reports the deviation instead of choosing a different contract.

### Remote default branch

- The remote default branch is a Git fact. It is read from the symbolic ref `refs/remotes/origin/HEAD` and
  is declared nowhere a second time.
- A target names the remote default branch exactly as the symbolic ref resolves it: its short branch name
  (for example `main`), its remote-tracking ref `refs/remotes/origin/<name>`, or the `origin/<name>`
  shorthand. No branch name is hard-coded.
- When it cannot be resolved, `worktree-finish` refuses at the `precondition` stage (exit 1) for every
  target and names the command that sets the symbolic ref (`git remote set-head origin --auto`), and the
  remote ancestry proof is not granted. Neither falls back to a local branch or to a guessed name (design
  point D8).

### Step 1: preparation, `Makefile.ps1 worktree-finish <default-branch>`

- **Path selection.** A target that names the remote default branch as the symbolic ref resolves it selects
  the pull-request path. Any other existing local branch - including the integration branch `feat/react`,
  which is a declared protected branch and the `C4` example - keeps the local-target path of `C4`. The
  local-target path refuses the default branch and every protected branch other than the integration
  branch `feat/react` as its target, because the local default branch is never moved, never used as a base
  and never deleted by this target; `feat/react` stays protected for purge and for the lifecycle engine.
  When `refs/remotes/origin/HEAD` cannot be resolved, every target is refused at the `precondition` stage
  and neither path is selected (design point D8).
- **Stages.** `precondition` (1), `fetch` (16), `rebase` (10), `check` (11), `test` (12), `evidence` (14),
  `handoff` (0). `push` (13) and `fullclean` (15) never run on this path and keep their meaning on the
  local-target path.
- **Behaviour.** Fetch the remote. Rebase the source onto the fetched remote default branch without hooks.
  Run `check` and then the full `test` on the rebased tip; a cut-off run is not a pass. Re-read HEAD and
  refuse to record anything if it no longer equals the verified tip (stage `evidence`, exit 14). Record
  readiness evidence outside the worktree under its own identity: ref `refs/mkobi/ready/<sanitized-branch>`
  and a JSON record under the primary checkout in a location the declared protected temporary-artifact
  patterns already cover, for example `.ai/tmp/worktree-readiness-evidence/`. The record names the source
  branch, the verified source tip, the base ref and its tip, the gate results and the time.
- **Readiness is not integration.** A readiness ref or record never satisfies `Test-WorktreeIntegrated`,
  the resume-only `fullclean --yes --worktree-only`, `Invoke-WorktreePurge` or the lifecycle engine's
  integration-evidence reader. It lives outside `refs/mkobi/integrated/`.
- **Keeps the environment.** The step moves, creates and deletes no local branch, runs no `fullclean`,
  removes nothing and keeps the worktree and its stacks, because review findings may need them again.
- **Handoff.** The step prints the Product Owner's push command for the source branch and a pull-request
  creation command for it (the compare URL may be printed beside it), and names the verified tip. It
  performs no remote write itself and adds no tool dependency.
- **Already contained.** When the source tip is already contained in the fetched remote default branch,
  nothing is prepared: the gate and the readiness record are skipped and the step reports that the pull
  request has merged and names the closing step.

### Step 2: closing, `Makefile.ps1 worktree-close`

- **Stages.** `precondition` (1), `fetch` (16), `merge-proof` (17), `fullclean` (15, with the existing
  retry-once rule), `handoff` (0).
- **Behaviour.** Require a linked worktree with an attached source branch and a clean tree. Fetch the
  remote. Prove containment: the source tip must be an ancestor of the fetched remote default branch. A
  "not contained" answer or an ancestry error both fail the `merge-proof` stage (exit 17), and nothing is
  cleaned, removed or deleted; a branch whose pull request was closed without merging keeps its environment
  and the abandonment path remains its only route. Only after the proof does the step run
  `fullclean --yes --worktree-only`, whose own guard passes through the same proof.
- **Handoff.** The step reports that worktree removal and branch purge are now allowed. It does not remove
  the worktree and does not purge the branch: removal stays a native OpenCode action and purge stays
  `Makefile.ps1 worktree-purge <source-branch>`. It then prints the Product Owner's command that deletes
  the remote branch, which the Product Owner executes (design point D4 and binding decision 7), or reports
  that the remote branch is already gone, and performs no remote write.

### Integration proof (unchanged abandonment)

`Test-WorktreeIntegrated`, `Assert-WorktreeCleanupAllowed`, `Invoke-WorktreePurge` and `Get-GitNativeInventory`
accept "the tip is contained in the fetched remote default branch" beside the two existing local proofs.
`--allow-unmerged` keeps its behaviour, stays reserved for abandonment and never writes integration evidence.
A stale remote-tracking ref can only make the proof refuse: ancestry in an older tip of the default branch
implies ancestry in the current one, so the proof never passes on stale data. A source tip equal to the
fetched remote default branch tip is contained and therefore integrated; a branch created at `origin/main`
with no commit beyond it has nothing to integrate and no "at least one commit" threshold is added (design
point D7). The refusal message of `Assert-WorktreeCleanupAllowed` names the closing step and the
`--allow-unmerged` override instead of a local fast-forward, and names `worktree-close` from task `554` on.
The new readiness evidence (`refs/mkobi/ready/*`, `.ai/tmp/worktree-readiness-evidence/`) is listed among
the protected completion evidence beside `refs/mkobi/integrated/*` and `.ai/tmp/worktree-integration/` in
every enumerated list (task `553` for `.agents/skills/audit-worktrees/SKILL.md`, task `549` for the
documents).

### Exit codes

| Code | Meaning |
| --- | --- |
| 0 | success (`handoff` reached) |
| 1 | precondition refusal |
| 2 | unknown argument (`fullclean`, unchanged) |
| 10, 11, 12 | `rebase`, `check`, `test` failed (unchanged) |
| 13 | `push` refused or failed (local-target path only) |
| 14 | `evidence` recording failed |
| 15 | `fullclean` failed; retry once, then stop (unchanged) |
| 16 | `fetch` failed (new) |
| 17 | `merge-proof` failed (new) |

## Decomposition and split rationale

The work is a set of independent tasks with one verification task and one disposing audit record, not an
execution batch: no decision remains open inside it. The decision (pull-request delivery) was taken by the
Product Owner before planning, the audit supplied the findings, and this plan fixed the design points, so
there is no decision cycle that would have to be decided together and accepted as one batch outcome.

| Unit | Type | Executor | Depends on | Split rationale |
| --- | --- | --- | --- | --- |
| `553` | `implementation` | DeepSeek | none | Independently executable unit with its own oracle (the proof and its readers). Split for risk containment and independent reviewability: it lets deletion guards accept a new proof, so it is reviewed alone, is useful on its own (a branch merged through a pull request stops being reported as unmerged) and survives a rework of the flow. |
| `554` | `implementation` | DeepSeek | `553` | Independently executable unit with its own oracle (stage order, exit codes and refusals of both steps). The two steps share one stage contract, one help text and one test module, so splitting preparation from closing would divide one contract. Serialized after `553` because both edit `Makefile.ps1` and the closing step consumes the proof of `553`. |
| `549` | `documentation` | DeepSeek | `554` | Independently executable unit with its own oracle: every live description matches the delivered contract. Placed after `554` because the documents describe the stage names and exit codes the code fixes. Shares `docs/11-guides/worktree-development.md` with `553`, so it is serialized after both. |
| `550` | `verification` | Codex | `553`, `554`, `549` | Separate verification task: the change crosses the Makefile, the lifecycle engine, a command, six documents and the register, hits the risk signals (lifecycle, exit-code vocabulary, tests that pin the behaviour, operator-observable output) and produces a report nobody else checks. |
| `551` | `operational` | DeepSeek | `550`, Product Owner action | Separate task: it needs a live environment, a real pull request and a Product Owner action, and its oracle is the recorded end-to-end evidence of `C6`. |
| `552` | `audit` | DeepSeek | `553`, `554`, `549` | The disposing audit record register row `DISP-1` requires: one `residual_items` entry per material finding of both reports (57 entries) with a recorded `research_verdict`, disposed `new task`, `verified_no_change` or `pending_decision`. Separate because a delivering implementation task cannot discharge a source finding and the gate reads dispositions only from such a record; serialized after `553` to `549` because its closure confirms the carriers at the delivered revision, and it is terminal before the MNT-02 purge. |
| `555` | `implementation` | DeepSeek | none | Independently executable unit with its own oracle: the three permission surfaces agree role by role (matrix row, opencode entry, kilo entry) and the guide note states the boundary. It changes no lifecycle code or test, so it is independent of the delivery chain `553 -> 554 -> 549`; the Product Owner's D5 decision of 2026-12-25 authorises it and the objective's scope was amended for the permission surfaces. |

Risk signals hit by `553` and `554` (lifecycle, exit-code vocabulary, existing tests pin the behaviour,
operator-observable output) are contained by the split, by tests that pin every refusal and by the
independent verification of `550` before the demonstration. No research task precedes dispatch: the audit
report is the research input and the design points are resolved above.

`APF-17` (the tests that pin the old contract) is carried by both code tasks because the oracle must change
in the same commit as the behaviour it pins: `553` owns the removal-guard, purge and lifecycle-engine tests
(`tests/test_makefile_worktree_isolation.py` in its guard and purge cases,
`tests/test_makefile_cleanup_isolation.py`, `tests/test_docker_resource_lifecycle.py`); `554` owns the finish
and closing-step tests (`tests/test_makefile_worktree_finish_gate.py` and the finish cases of
`tests/test_makefile_worktree_isolation.py`). `tests/test_makefile_worktree_provisioning.py` and
`tests/test_migration_index_policy.py` are re-run by both tasks and changed only where a pinned string moves.

`552` is the disposing audit record: it carries `research_verdict: go`, the two source reports with the
revision each was observed at, and one `residual_items` entry per material finding of both reports
(`APF-01` to `APF-25` and `AUD-01` to `AUD-32`, 57 entries), each with the disposition, the owner and the
carrier or the reason. It is not a decision cycle and gates nothing; it exists because
`planning_acceptance.undisposed_findings` reads dispositions only from a `research` or `audit` record's
`residual_items` (register row `DISP-1`). Its remaining work is the confirmation at the delivered revision
and the closure evidence, which is why it follows the three carriers and ends before the purge.

`555` carries the decided design point D5 (Product Owner approval of 2026-12-25): the explicit `git fetch`
permission rows in `.codex/agent-permissions.md`, `.opencode/agents/<role>.md` and `.kilo/agents/<role>.md`
for the nine roles, and the boundary note in `docs/11-guides/worktree-development.md`. It changes no
lifecycle code, test or document of the delivery chain, so it depends on nothing; its oracle is the
role-by-role agreement of the three surfaces and the note.

```mermaid
flowchart LR
    T553["553 · DeepSeek · pending"]
    T554["554 · DeepSeek · pending"]
    T549["549 · DeepSeek · pending"]
    T550["550 · Codex · pending"]
    T551["551 · DeepSeek · pending"]
    T552["552 · DeepSeek · pending"]
    T555["555 · DeepSeek · pending"]
    PO["Product Owner push, pull request and merge · product-owner · external"]
    T553 --> T554
    T554 --> T549
    T553 --> T550
    T554 --> T550
    T549 --> T550
    T550 --> T551
    T553 --> T552
    T554 --> T552
    T549 --> T552
    PO -.-> T551
    classDef task fill:#cfe8ff,stroke:#2f6f9f,stroke-width:1px,color:#000000
    classDef gate fill:#ffffff,stroke:#2f6f9f,stroke-width:1px,stroke-dasharray:4 3,color:#000000
    class T553,T554,T549,T550,T551,T552,T555 task
    class PO gate
```

Solid arrows are `depends_on` edges and run from prerequisite to dependent. The dashed arrow is an external
input that is not a task. Filled nodes are tasks and the outlined node is that external gate.

## Finding dispositions

**Task `552`'s `residual_items` is the authoritative disposition record** (register row `DISP-1`): the
acceptance gate reads dispositions only from a `research` or `audit` record, so the tables below are the
narrative copy and `552` is what the gate reads. `APF-01` to `APF-25` come from
`.ai/tmp/audit-pr-flow/report.md`, section 2, observed at `0d85c9ec9864fcbc1d87939393b239417b8140e3`;
`AUD-01` to `AUD-32` come from `.ai/tmp/audit-pr-flow/auditor-report.md`, section 2, observed at the same
revision with this plan's drafts uncommitted.

### `APF-01` to `APF-25`

| Finding | Disposition | Carrier or evidence |
| --- | --- | --- |
| `APF-01` | `new task` | `554`: the default-branch path of `Invoke-WorktreeFinish` (5015-5183). |
| `APF-02` | `new task` | `554`: no stage moves the local default branch; the local-target path refuses it as a target. |
| `APF-03` | `new task` | `554`: rebase base is the fetched remote default branch (design point D2). |
| `APF-04` | `new task` | `554`: readiness evidence under its own identity, never an integration proof. |
| `APF-05` | `new task` | `553`: `Test-WorktreeIntegrated` accepts remote ancestry. |
| `APF-06` | `new task` | `553`: `Assert-WorktreeCleanupAllowed` passes on the remote proof; message updated; `--allow-unmerged` unchanged; `554` AC10 names `worktree-close`. |
| `APF-07` | `new task` | `553`: `Invoke-WorktreePurge` (5201-5293) accepts the remote proof. |
| `APF-08` | `new task` | `554`: `fullclean` leaves the default-branch preparation path and runs in the closing step after the merge proof. |
| `APF-09` | `new task` | `549`: `/finish` describes the two steps. |
| `APF-10` | `new task` | `554`: the help text of `Show-Help`. |
| `APF-11` | `new task` | `549`: the worktree guide lifecycle, including the starting ref, Ownership and cleanup (401-437) and the evidence table (619-631); `553` for the guard wording. |
| `APF-12` | `new task` | `549`: the integration sentence in the development process. |
| `APF-13` | `new task` | `549`: register row `D-17-2` in both registers. |
| `APF-14` | `new task` | `549`: the finish-gate description, the test-module map and the host-contract counts (967-969) in the testing guide. |
| `APF-15` | `new task` | `549`: both command references, including `.ai/context/commands.md` (319, 351), which the audit did not list. |
| `APF-16` | `new task` | `549`: the preservation sentence at `docker.md` 278-280 and the wording in the Docker guides and the capacity guide. |
| `APF-17` | `new task` | `553` and `554`: the oracle changes with the code, per test module as stated in the split rationale. |
| `APF-18` | `new task` | `553`: `Get-GitNativeInventory` uses the same proof. |
| `APF-19` | `new task` | `553`: the `audit-worktrees` skill is re-verified after `APF-18` and its protected-evidence list gains the readiness evidence. |
| `APF-20` | `pending_decision` | Owner `product-owner`. The primary checkout's local `main` is 4cec23eb, 51 commits behind `origin/main` 23d46730, and carries one uncommitted change. The Product Owner synchronizes it. It unblocks a current primary checkout as the destination of `551` step 4 and the MNT-02 acceptance gate; it blocks no task of this plan, because the guide instructs an explicit `origin/main` start. |
| `APF-21` | `verified_no_change` | Workflow triggers assume no push to `main`; evidence in the report, same revision. |
| `APF-22` | `verified_no_change` | Renovate proposes through pull requests with `automerge: false`; evidence in the report. |
| `APF-23` | `verified_no_change` | "Integrated" in the planning tools means batch acceptance and is unrelated; evidence in the report. |
| `APF-24` | `verified_no_change` | `git push` is `ask` for most roles and `deny` only for test-engineer, consistent with "agents never push" as prose; no permission table held a `git fetch` rule at the observed revision (design point D5, decided by the Product Owner on 2026-12-25 and carried by task `555`); evidence in the report. |
| `APF-25` | `verified_no_change` | `test-shadow` already prefers `origin/main` as a base; it is the precedent for design point D2 and the remote base. |

### `AUD-01` to `AUD-32`

| Finding | Disposition | Carrier or evidence |
| --- | --- | --- |
| `AUD-01` | `new task` | `554`: `worktree-finish` accepts the remote default branch as a target without a local branch. |
| `AUD-02` | `new task` | `554`: rebase base is the fetched remote default branch (D2). |
| `AUD-03` | `new task` | `554`: the delivery path moves no local branch. |
| `AUD-04` | `new task` | `554`: readiness evidence under its own identity, never an integration proof. |
| `AUD-05` | `new task` | `554`: cleanup runs in the explicit post-merge closing step. |
| `AUD-06` | `new task` | `553`: `Test-WorktreeIntegrated` also accepts ancestry in the fetched remote default branch. |
| `AUD-07` | `new task` | `553`: the guard refusal names the closing step and `--allow-unmerged`; `554` AC10 names `worktree-close`. |
| `AUD-08` | `new task` | `553`: `worktree-purge` accepts the remote-ancestry proof. |
| `AUD-09` | `new task` | `554`: `Show-Help` rewritten for both paths, `worktree-close` and exit codes 16/17. |
| `AUD-10` | `new task` | `554` AC9 and the path selection: the local-target refusal is the default branch and protected branches other than the integration branch `feat/react`, so the `C4` example works; `feat/react` stays protected for purge. |
| `AUD-11` | `new task` | `549`: `/finish` describes preparation and post-merge closing as two explicit steps. |
| `AUD-12` | `new task` | `549`: guide rewrite, including Ownership and cleanup (401-437) and 570-635; `553` for the guard wording. |
| `AUD-13` | `new task` | `549`: `development-process.md:306` states pull-request delivery with merge commits. |
| `AUD-14` | `new task` | `549`: superseding row `D-17-2` in both registers; `D-17-1` principle stands. |
| `AUD-15` | `new task` | `549`: `D-17-2` states which clauses of `DRL-9` it supersedes and the status cells of `DRL-9` in both registers are marked partly superseded by `D-17-2` (binding decision 8). |
| `AUD-16` | `new task` | `549`: `testing.md` 125, 949-952, 962 and the host-contract counts at 967-969. |
| `AUD-17` | `new task` | `549`: `testing.md:2564-2567` corrected to the 2026-12-23 ruleset. |
| `AUD-18` | `new task` | `549`: `dependency-maintenance.md:346` corrected to the protection rules and required checks. |
| `AUD-19` | `pending_decision` | Owner `tech-lead`. The stale "no branch protection or ruleset" comments in `.github/workflows/ci.yml` (25-28, 916-918, 1082-1084, 1150) are batch 512 scope and outside this objective; decide whether batch 512 corrects them or records a reason. It unblocks the MNT-02 acceptance gate; no task of this objective. |
| `AUD-20` | `new task` | `549`: `docker.md:278-280` preservation sentence reworded (existing names and codes 0/1/10-15 preserved; `worktree-close` and 16/17 added). |
| `AUD-21` | `new task` | `549`: both command mirrors (`.kilo/rules/commands.md` 218, 254 and `.ai/context/commands.md` 319, 351) updated. |
| `AUD-22` | `new task` | `554`: `tests/test_makefile_worktree_finish_gate.py` rebuilt with a local bare remote; fixture 177 and `_run_finish` 235 pinned to the new contract. |
| `AUD-23` | `new task` | `554`: finish cases of `tests/test_makefile_worktree_isolation.py` (221, 517-537, 580) move to the default-branch path; local-target cases kept. |
| `AUD-24` | `new task` | `553`: classification tests of `test_docker_resource_lifecycle.py` and `test_makefile_cleanup_isolation.py` add the remote-proof cases. |
| `AUD-25` | `new task` | `553`: `Get-GitNativeInventory` computes `Integrated` with the remote-ancestry proof; the helper stays read-only. |
| `AUD-26` | `new task` | `553` (skill classification wording and protected-evidence list) and `549` (the lists in `/finish`, `docker.md`, the guide) gain the readiness evidence. |
| `AUD-27` | `pending_decision` | Owner `tech-lead`. Live MNT-02 todo `435` waits for a hosted run triggered by a push to `feat/react`, which no trigger produces (`ci.yml:37-39` is `pull_request` and `workflow_dispatch`); `435` is outside this objective. Decide whether to re-own it to the pull-request flow or to batch 512 and the Product Owner. It unblocks `435` readiness and the MNT-02 acceptance gate. |
| `AUD-28` | `pending_decision` | Owner `product-owner`. Same condition as `APF-20`; the decision request and what it unblocks are consolidated there. |
| `AUD-29` | `verified_no_change` | "lifecycle" in `test_check_task_move.py` is task lifecycle; provisioning calls `fullclean --worktree-only` on a non-linked checkout; the policy list names `fullclean`; observed at `0d85c9ec`. |
| `AUD-30` | `verified_no_change` | Triggers are `pull_request`, `schedule` and `workflow_dispatch`; CODEOWNERS states the reviewer approves and the Product Owner merges; `automerge: false`; observed at `0d85c9ec`. |
| `AUD-31` | `verified_no_change` | No branch model in `AGENTS.md`; no `git fetch` rule at the observed revision; `git push` is `ask` for tech-lead and `deny` for test-engineer; the fetch question is design point D5, decided by the Product Owner on 2026-12-25 and carried by task `555`; observed at `0d85c9ec`. |
| `AUD-32` | `verified_no_change` | "integrated" in `.ai/tools/planning_*.py` means batch acceptance; unrelated to branch integration; observed at `0d85c9ec`. |

## Documentation obligations

The objective-level obligation is declared once here and repeated per task.

- **Mandatory, process source of truth:** `docs/11-guides/worktree-development.md` (`553` for the proof
  sentences and the guard wording in "Ownership and cleanup" 401-437 and the evidence table 619-631, `549`
  for the lifecycle), `.opencode/commands/finish.md` (`549`),
  `docs/00-overview/development-process.md` (`549`), `docs/00-overview/decision-register.md` and
  `docs/00-overview/decision-register.ru.md` (`549`, one appended row `D-17-2` each; no existing row is
  rewritten except the status cells of `D-17-1` and `DRL-9`, both marked partly superseded by `D-17-2`).
- **Mandatory, command references that mirror each other:** `.kilo/rules/commands.md` and
  `.ai/context/commands.md` (`549`).
- **Mandatory, descriptions of the gate, the counts, the stale ruleset statements and the cleanup
  targets:** `docs/06-backend/testing.md` (the finish-gate description, the module map, the host-contract
  counts at 967-969, the ruleset statement at 2564-2567), `docs/10-deployment/dependency-maintenance.md`
  (the branch-protection row at 346), `docs/11-guides/docker.md` (the preservation sentence at 278-280 and
  the protected-evidence list at 489-492), `docs/11-guides/docker-capacity.md` (`549`).
- **Mandatory, protected-evidence lists:** the new readiness evidence (`refs/mkobi/ready/*`,
  `.ai/tmp/worktree-readiness-evidence/`) is added beside `refs/mkobi/integrated/*` and
  `.ai/tmp/worktree-integration/` in `.opencode/commands/finish.md` 150-152, `docs/11-guides/docker.md`
  489-492, the worktree guide 410-414 and 658 (`549`), and `.agents/skills/audit-worktrees/SKILL.md`
  (`553`).
- **Operator-facing text inside code:** the help text of `Show-Help` in `Makefile.ps1` (`554`).
- **Skill:** `.agents/skills/audit-worktrees/SKILL.md` (`553`, re-verified after the engine change; its
  classification wording and protected-evidence list).
- **Agent permission surfaces and the guide note (decision D5 of 2026-12-25, `555`):**
  `.codex/agent-permissions.md` (the `bash: git fetch*` row and the `DRL-11` reason beside it),
  `.opencode/agents/<role>.md` and `.kilo/agents/<role>.md` for the nine roles (the `git fetch` entry), and
  the short note in `docs/11-guides/worktree-development.md` beside the sentence that states the lifecycle
  commands fetch the remote.
- **Deliberately left, with the reason recorded:** the "Required PR assurance gates" section of
  `docs/00-overview/development-process.md` (361-363) and the comments in `.github/workflows/ci.yml`
  (25-28, 916-918, 1082-1084, 1150) still say that `main` has no branch protection or ruleset. Both
  describe the CI gate composition batch 512 owns and are outside this objective; the workflow comment is
  finding `AUD-19`, a pending decision for the Tech Lead. The Russian register mirror trails the English
  register at the planning revision (148 rows against 161); `549` adds its one row and the two status
  cells to both and repairs none of the existing drift.
- **No documentation change:** `550`, `551` and `552` return any gap they find to the task that owns the
  document.

## Verification and acceptance

- **`C3`** is proven by `553`: the host-contract tests of the guard, the purge and the lifecycle engine, run
  on a scratch repository with a local remote.
- **`C1`, `C2` and `C4`** are proven by `554`: the finish-gate and worktree-isolation tests pin the stage
  order, the exit codes 16 and 17, the untouched local branches, the readiness record that never counts as
  integration, the kept worktree and stacks, the unchanged local-target path, the reconciled readings of
  `C4` (the integration branch `feat/react` accepted as a local target, every other protected branch
  refused) and of the symbolic-ref selection (design point D8), and `C2`'s remote-branch deletion as the
  Product Owner executing the printed command (binding decision 7).
- **`C5`** is proven by the three tasks together: `553` and `554` for the tests and the help text, `549` for
  every document, both command references and the register rows, and `550` for the independent check that
  each artifact both audits named is corrected or carries a recorded reason.
- **`C6`** is proven by `551` on one real worktree and one real pull request, after the Product Owner has
  pushed, opened and merged it.
- **D5 (agent permission rows)** is proven by `555`: the three permission surfaces agree role by role
  (`allow` for analyst, implementor, planner, researcher, tech-lead and validator; `deny` for auditor,
  docs-specialist and test-engineer), the `DRL-11` reason is stated for the auditor, and the guide note
  records the boundary (a direct command only; the Makefile fetch remains governed by the permission on the
  Makefile command).
- **Dispositions.** `552` carries one `residual_items` entry per material finding of both reports with a
  recorded `research_verdict`, so `planning_acceptance.undisposed_findings` reads a disposition for each
  (register row `DISP-1`). At the planning revision the gate still reports four `undisposed-finding`
  blockers owned outside the task set: `APF-20` and `AUD-28` (`product-owner`), `AUD-19` and `AUD-27`
  (`tech-lead`); each is a pending decision that stays visible until its owner rules.
- **Independent verification.** `550` runs at a pinned revision before any pull request is opened and
  records one report under `.ai/tasks/validation/`. A failing item returns the responsible task to rework.
- **External gate.** `551` waits for the Product Owner's push, pull request and merge. The agent never
  pushes, merges or deletes a remote branch; it prepares, proves and cleans, and the Product Owner executes
  the printed deletion command.
- **Acceptance.** The objective and the milestone are accepted only by an independent validator or the
  maintainer at a gate, on evidence at a pinned revision. Task completion is not an objective transition.

## Milestone-row proposal for the maintainer

The registry row is the maintainer's to record; this plan writes no milestone state. The proposal below was
recorded by the maintainer on 2026-12-25 (commit `464758e4`): `MNT-02`'s `accepts_when` now carries six
additional claims for the admitted objective `OBJ-034`, each referencing one criterion of the objective
bound to the same milestone, with these handles:

- `C1 · OBJ-034/C1 - prepare the worktree without moving a ref`
- `C2 · OBJ-034/C2 - closing waits for a proven merge`
- `C3 · OBJ-034/C3 - remote containment accepted as proof`
- `C4 · OBJ-034/C4 - side targets keep their behaviour`
- `C5 · OBJ-034/C5 - artifacts, ruling and pins aligned`
- `C6 · OBJ-034/C6 - live rehearsal with recorded outputs`

The planner proposed handles worded so that no handle is a substring of its criterion or shares a run of
five words with it: `C1 · OBJ-034/C1 - prepare the pull request without moving a local branch`,
`C2 · OBJ-034/C2 - close only after the merge is proven`,
`C3 · OBJ-034/C3 - remote ancestry accepted as integration proof`,
`C4 · OBJ-034/C4 - local non-default target keeps working`,
`C5 · OBJ-034/C5 - artifacts, register row and tests follow the code`,
`C6 · OBJ-034/C6 - end-to-end flow demonstration with evidence`. The recorded wording is the maintainer's;
both sets reference the same criteria.

The registry `plan` pointer of `MNT-02` names one path and stays on plan 104, which serves `OBJ-020`; this
plan is cited by its tasks instead. No change to `id`, `title`, `track`, `owner`, `review_by` or `status` is
proposed. At this planning revision the gate's `undisposed-finding` blockers are the four pending decisions
of task `552` (`APF-20`, `AUD-28` owned by `product-owner`; `AUD-19`, `AUD-27` owned by `tech-lead`) and the
pre-existing `F61` of `OBJ-020`.

## Planning handoff

This planning state (2026-12-25: the audit reconciliation, the id renumbering after merge `ccbfb7d6`, and
the `EXTEND` that authored task `555` for decision D5) was written, and nothing else:

| Path | Action |
| --- | --- |
| `.ai/objectives.yaml` | `OBJ-034`: the auditor-report source with `AUD-01` to `AUD-32`, the `field: scope` amendment naming `.agents/skills/audit-worktrees/SKILL.md`, the Product Owner's approved `C2` replacement (its recorded scalar repaired to the approved wording: backticks restored, no control character), the appended `field: scope` renumbering mapping note, and the appended `field: scope` amendment of 2026-12-25 naming the three agent permission surfaces for the D5 rows; admitted fields untouched. |
| `.ai/plans/113-pull-request-delivery-worktree-lifecycle.md` | This plan, reconciled (binding decisions 6 to 8, design points D5 to D8, contract, disposition tables, obligations, verification), renumbered (`547 -> 553`, `548 -> 554`), and extended: D5 recorded as decided by the Product Owner on 2026-12-25, task `555` in the decomposition table, graph, obligations and verification. |
| `.ai/tasks/todo/553-accept-remote-default-branch-ancestry-as-integration-proof.yaml` | Former `547`: renamed and re-identified (`former_id`, `record_correction`), references name `554`; the audit amendments stand. |
| `.ai/tasks/todo/554-rebuild-worktree-finish-and-add-worktree-close-for-pull-request-delivery.yaml` | Former `548`: renamed and re-identified (`former_id`, `record_correction`), `depends_on` `553`, `source_section` names `553` and `554`, references name `553`; the audit amendments stand; the D5 clause and an `amendments` entry now name task `555` and the boundary. |
| `.ai/tasks/todo/549-document-pull-request-delivery-in-the-finish-command-and-process-documents.yaml` | `depends_on` `554`; live references name `553` and `554`; appended `amendments` entry for the renumbering. |
| `.ai/tasks/todo/550-independently-verify-pull-request-delivery-worktree-lifecycle.yaml` | `depends_on` and `verifies` `553`, `554`, `549`; references updated; appended `amendments` entry. |
| `.ai/tasks/todo/551-demonstrate-pull-request-delivery-on-one-worktree-and-pull-request.yaml` | Reference names `553`, `554` and `549` to `550`; appended `amendments` entry. |
| `.ai/tasks/todo/552-dispose-the-pull-request-delivery-audit-findings.yaml` | `depends_on` `553`, `554`, `549`; the carrier ids in `residual_items` are `553` and `554`; appended `amendments` entries for the renumbering and for the decided D5 (carried by task `555`); dispositions, owners, findings and `research_verdict: go` unchanged. |
| `.ai/tasks/todo/555-record-explicit-git-fetch-permission-rows-in-the-agent-permission-surfaces.yaml` | New (`EXTEND`): the task for decision D5 - explicit `git fetch` rows in `.codex/agent-permissions.md`, `.opencode/agents/<role>.md` and `.kilo/agents/<role>.md` for the nine roles, and the boundary note in `docs/11-guides/worktree-development.md`; `depends_on: []`. |
| `docs/ROADMAP.md` | Regenerated by `roadmap.py render`; never edited by hand. |

- **Validation.** `uv run --no-sync python .ai/tools/roadmap.py render` exits 0; a second render reports the
  `Now` block and the milestone tree already current and leaves the file byte-identical.
  `uv run --no-sync python .ai/tools/roadmap.py check` reports `0 fail, 61 warn (exit 0)`, the same class
  counts as before (21 closure-state, 9 done-status, 8 continuity, 7 milestone-continuation, 7 review-by,
  5 dependency, 4 schema-missing-field), and no warning names `OBJ-034`, `MNT-02` or a task of this plan.
  The collision failures (`task-prefix` and `schema-duplicate-id` for 547 and 548, plus the stale `Now`
  block and `roadmap-tree` region) are cleared; the two `dependency` warnings that appeared while the ids
  collided (task `518` reading its batch 512 prerequisites `547`/`548` as outside batch 512) are gone
  because those ids now resolve to the closed batch 512 records. `milestone accept-check MNT-02` still
  exits non-zero on the two active objectives, the unproven criteria, the pre-existing `F61` of `OBJ-020`
  and the four pending decisions of task `552` (`APF-20`, `AUD-28`, `AUD-19`, `AUD-27`); the 25 `APF`
  findings remain disposed and the renumbering changed no disposition. Adding task `555` and the D5 scope
  amendment changed no verdict: the same `0 fail, 61 warn (exit 0)`, with no warning naming `555`,
  `OBJ-034` or `MNT-02`.
- **Render pin, first action of the commit that lands this state.** Adding task `555` and the D5 scope
  amendment moved the live `roadmap-tree` region of `docs/ROADMAP.md` (region between
  `<!-- BEGIN:roadmap-tree -->` and `<!-- END:roadmap-tree -->`, markers included, lines joined with `\n`);
  its SHA-256 changed from `63aca611c68da7dc9f9a0d09d5d8d5e712fb341378e6a260cb8b4fd045dd22a6` to
  `f76c60f4ce64132aeb1c823d91a0b3ce780d838fd46d6d447fc24ddccf9c2dee`. `LIVE_REGION_SHA256` in
  `tests/test_roadmap_render.py` (currently the first value, committed at `464758e4`) must be re-pinned to
  the second value in the same commit, as the closure clause of the development process requires. The
  planning session may not edit a `.py` file, so the value is recorded here instead and the re-pin is the
  Tech Lead's in that commit. Until it lands, two tests fail on purpose and name the stale pin:
  `tests/test_roadmap_render.py::test_live_region_bytes_are_pinned_to_the_baseline` and
  `tests/test_check_task_move.py::test_the_guard_uses_the_renderers_markers_and_the_controls_pin`, while
  `tests/test_roadmap_render.py::test_live_region_is_current_and_idempotent` passes, which proves the
  region equals a fresh render.
- **Open owner actions and pending decisions.** The maintainer's six `MNT-02` claims for `OBJ-034` are
  recorded (2026-12-25, commit `464758e4`). The
  Product Owner's clarifying amendment of `C2` is recorded and approved; the Product Owner still performs
  the remote writes of the demonstration (blocks `551`) and synchronizes the primary checkout (`APF-20`,
  `AUD-28`; it blocks no task). Decision D5 is decided by the Product Owner on 2026-12-25 and carried by
  task `555` (blocks nothing else). The Tech Lead routes the stale
  `.github/workflows/ci.yml` comment (`AUD-19`) and live task `435` (`AUD-27`). Each of the four pending
  decisions on task `552` blocks the MNT-02 acceptance gate until its owner rules; the record is corrected
  through `plan-tasks`.
- **Objective continuation.** `OBJ-034` records the same planned stage whose trigger is `550`: after
  independent verification, demonstrate the flow on one real worktree and one pull request.

## REPLAN from the 550 verification report (2026-12-26)

The independent verification task `550` ran at the pinned revision
`9143ddf8ed6f82bec263ec070faffd27b26dc90f`; its report,
`.ai/tasks/validation/550-pull-request-delivery-worktree-lifecycle.md` (preserved by commit
`dac94b48507f1e8ddfb49a358d867320f3966dcf`), returned `VERIFICATION_FAILED` with one blocking finding and
one pre-existing residual. The Tech Lead re-entered `plan-tasks` as `REPLAN` with those two findings; this
section records the disposition, the carriers, the edges and the preserved decisions of that run. Every
section above stays inspectable and is not rewritten; `550` remains pending and open; no closed record
(`553`, `554`, `549`, `552`, `555`) and not the validation report was edited. Evidence for this run was
read at `dac94b48507f1e8ddfb49a358d867320f3966dcf`.

### Findings and dispositions

| Finding | Source | Severity | Disposition | Carrier | Evidence and re-entry |
| --- | --- | --- | --- | --- | --- |
| `F-1` | `550` report, section 3 (blocking) | high (`SPEC-DEVIATION`) | `reopen 554` - the closed task is cited as lineage by a new task | `556` | At `9143ddf8`, with remote default branch `trunk` and an existing local `trunk`, `worktree-finish TRUNK` selects the local-target path, moves local `refs/heads/trunk`, records integration evidence and runs `fullclean` with no merge proof: `Invoke-WorktreeFinish` compares the target with the resolved remote default branch case-sensitively, the local-target refusal asks only `Test-WorktreeProtectedBranch` (the configured protected list), and Git on a case-insensitive filesystem resolves `refs/heads/TRUNK` to `refs/heads/trunk`. It violates this plan's "Path selection", design point D8, register row `D-17-2`, `554` AC9 and `550` step 4, and fails `550` AC2. Reproduced by the report with `.ai/tmp/550-scratch/case_variant_probe.py` (fake wrapper and real `git-wt` v0.83.0). `550` re-verifies at the new pinned revision after `556` lands. |
| `F-2` | `550` report, section 3 | medium (`BEST-PRACTICE`, pre-existing) | `new task` | `557` | At `9143ddf8`, `tests/test_planning_acceptance.py::test_the_live_evidence_tables_carry_the_amended_criteria` fails with `Extra items in the left set: ('OBJ-034', 'C2')`: the Product Owner-approved `C2` replacement recorded in `.ai/objectives.yaml` at planning commit `5e27a210` is not in the replacement set the test pins (last changed at `c6e8a64b`). `.\Makefile.ps1 test-all` exits 1 with that single failure. Repaired by naming the approved replacement in the live expectation, per `docs/00-overview/development-process.md` (Classes assigned to this lane, the live-test rule); no ledger state is edited. Verified by `550` re-entry; the objective's scope gained an appended `field: scope` amendment for the test module. |

`F-1` is the only finding that fails a pass criterion of `550`; `F-2` reddens the full suite and is
disposed as its own task because a reviewer accepts or rejects the test-pin repair on its own evidence.

### Decomposition added by this replan

| Unit | Type | Executor | Depends on | Split rationale |
| --- | --- | --- | --- | --- |
| `556` | `implementation` | DeepSeek | none | Rework carrier for `F-1`; independently executable unit with its own oracle (the refusal behaviour and a regression test). Split for risk containment and independent reviewability: the risky lifecycle fix lands, is reviewed and can be reworked alone. It cites closed `554` as lineage and changes no closed record. |
| `557` | `implementation` | DeepSeek | none | Rework carrier for `F-2`; independently executable unit with its own oracle (the focused test, its module and `test-all`). Split for independent reviewability and parallel execution: it touches only `tests/test_planning_acceptance.py`, a file set disjoint from `556`, and either carrier can be accepted or rejected alone. |

Neither is a decision cycle: the contract is unchanged and each has its own oracle, so they stay
independent tasks rather than a batch. No finding is merged: `F-1` and `F-2` differ in carrier, file and
oracle.

### Ordering and edges

- `556` and `557` are ready now; neither depends on the other.
- `550` (`depends_on` and `verifies`) now names `556` and `557` beside `553`, `554` and `549`: `550` is
  re-entered at the new pinned revision after both rework carriers land and re-verifies them. Its
  requirement fields (executor, verification owner, verification steps, pass criteria, acceptance evidence,
  tests) are unchanged; `550` stays pending and open.
- `551` gains no edge: it already depends on `550` and stays blocked behind `550`'s pass and the Product
  Owner's push, pull request and merge.
- Closed `554` is cited by `556` as lineage only and is not a live prerequisite; no closed task is
  reopened.

```mermaid
flowchart LR
    T556["556 · DeepSeek · ready"]
    T557["557 · DeepSeek · ready"]
    T550["550 · Codex · pending"]
    T551["551 · DeepSeek · pending"]
    PO["Product Owner push, pull request and merge · product-owner · external"]
    T556 --> T550
    T557 --> T550
    T550 --> T551
    PO -.-> T551
    classDef task fill:#cfe8ff,stroke:#2f6f9f,stroke-width:1px,color:#000000
    classDef gate fill:#ffffff,stroke:#2f6f9f,stroke-width:1px,stroke-dasharray:4 3,color:#000000
    class T556,T557,T550,T551 task
    class PO gate
```

Solid arrows are `depends_on` edges and run from prerequisite to dependent; the dashed arrow is the external
Product Owner input that is not a task. Tasks `553`, `554`, `549`, `552` and `555` are closed and leave the
active view. Legend: solid = task dependency, dashed = external gate, filled = task, outlined = gate.

### Preserved decisions and unchanged contract

- Binding decisions 1 to 8, design points D2 to D8 and "The delivered contract" stand and are not reopened.
  Path selection stays as D8 states (the exact spellings `<name>`, `origin/<name>` and
  `refs/remotes/origin/<name>` only, resolved from `refs/remotes/origin/HEAD`); the rework enforces the
  contract line already written for the local-target path - it refuses the default branch and every
  protected branch other than `feat/react`, because the local default branch is never moved, never used as
  a base and never deleted.
- `556` reports any code-versus-document deviation it finds instead of rewriting documents: the guide and
  the `/finish` command ("Local-target path") and this plan's contract already state the refusal, so only
  the help text of `Show-Help` inside `Makefile.ps1` changes with the code. `557` changes one test module
  only.
- Closed records `553`, `554`, `549`, `552` and `555`, and the validation report
  `.ai/tasks/validation/550-pull-request-delivery-worktree-lifecycle.md`, are not edited. Task `552`'s 57
  `residual_items` are unchanged; `F-1` and `F-2` come from the validation report, not from the two audit
  reports, and no objective source was added, so the acceptance gate reads the same dispositions as before
  (`APF-20`, `AUD-28`, `AUD-19`, `AUD-27`, and the pre-existing `F61` of `OBJ-020`).
- `OBJ-034` keeps its statement, criteria, sources and continuation; one appended `field: scope` amendment
  (2026-12-26) records that the `tests/test_planning_acceptance.py` expectation repair (`557`) is inside the
  objective's scope for that repair only.

### Documentation obligations added by this replan

- `556`: no document changes (`no_impact_reason`); the only operator-facing prose it changes is the
  `Show-Help` text inside `Makefile.ps1`, part of the code it changes, and the guide, the `/finish` command
  and this plan already state the local-target refusal.
- `557`: no document changes (`no_impact_reason`); the rule it follows is already stated in the
  development process, and no document describes the expected replacement set.
- The objective-level documentation obligation declared earlier in this plan is unchanged; no new
  obligation arises.

### Verification and re-entry

- `550` re-verifies at the new pinned revision: the host-contract lane (now including the `trunk`
  case-variant regression), the `550` scratch recipes, `.\Makefile.ps1 check` and `.\Makefile.ps1 test-all`,
  which must exit 0 with the `F-2` pin repaired. At `9143ddf8` `AC2` was `FAIL` with `F-1`; `AC1` passed
  except for the case-variant sub-case recorded as `F-1`; `AC3` to `AC6` passed.
- Task `550` stays pending and open and is re-entered after `556` and `557` land. `551` remains blocked
  behind `550` and the Product Owner's remote writes.

### Planning handoff (this replan)

| Path | Action |
| --- | --- |
| `.ai/tasks/todo/556-refuse-the-default-branch-on-the-local-target-path-of-worktree-finish.yaml` | New (`REPLAN`): rework carrier for `F-1`; cites closed `554` as lineage; targets `Invoke-WorktreeFinish`, `Test-WorktreeProtectedBranch`, `Show-Help` and the finish-gate contract; `depends_on: []`. |
| `.ai/tasks/todo/557-repair-the-live-replacement-amendment-expectation-for-obj-034-c2.yaml` | New (`REPLAN`): rework carrier for `F-2`; targets `tests/test_planning_acceptance.py::test_the_live_evidence_tables_carry_the_amended_criteria`; `depends_on: []`. |
| `.ai/tasks/todo/550-independently-verify-pull-request-delivery-worktree-lifecycle.yaml` | `depends_on` and `verifies` gain `556` and `557`; two appended attributed `amendments` entries; every requirement field unchanged; status pending. |
| `.ai/objectives.yaml` | `OBJ-034`: one appended `field: scope` amendment (2026-12-26) naming the `tests/test_planning_acceptance.py` expectation repair (`557`); admitted fields, criteria, sources and continuation unchanged. |
| `.ai/plans/113-pull-request-delivery-worktree-lifecycle.md` | This appended `REPLAN` section; earlier sections unchanged. |
| `docs/ROADMAP.md` | Regenerated by `roadmap.py render`; never edited by hand. |

- **Validation.** `uv run --no-sync python .ai/tools/roadmap.py render` exits 0 and a second render leaves
  the file byte-identical; `uv run --no-sync python .ai/tools/roadmap.py check` reports `0 fail, 61 warn
  (exit 0)`, the same class counts as before, with no warning naming `550`, `556`, `557`, `OBJ-034` or
  `MNT-02`.
- **Render pin owed by the Implementor in the immediate follow-up commit.** Adding the two tasks moved the
  live `roadmap-tree` region of `docs/ROADMAP.md` (markers included, lines joined with `\n`); its SHA-256
  changed from `a23930178b0fca84d462a4796fdd096fccef6a3e895e54f23fcbc571c2e91f8b` to
  `87ba242bf21b1adcad99c729363dd0a3899c807981d00adc7f04607aafaa7673`. `LIVE_REGION_SHA256` in
  `tests/test_roadmap_render.py` must be re-pinned to the second value in the same commit. Until then
  `tests/test_roadmap_render.py::test_live_region_bytes_are_pinned_to_the_baseline` and
  `tests/test_check_task_move.py::test_the_guard_uses_the_renderers_markers_and_the_controls_pin` fail
  naming the stale pin, while `tests/test_roadmap_render.py::test_live_region_is_current_and_idempotent`
  passes and proves the region equals a fresh render.
- **Open owner actions.** Unchanged from the section above: the Product Owner performs the remote writes of
  the demonstration (blocks `551`) and synchronizes the primary checkout (`APF-20`, `AUD-28`); the Tech
  Lead routes `AUD-19` and `AUD-27`; the four `552` pending decisions block the `MNT-02` acceptance gate
  until their owner rules.

## REPLAN from the closure evidence of task 556 (2026-12-26)

The closure evidence of task `556` (commit `9cdb1ba3406f0ca3dc6216268fb8ee2b2c314e48`, done) reports a
documentation drift it deliberately did not fix: `docs/06-backend/testing.md` still records the Windows
host-contract split as `21 (cleanup) / 16 (dev-env guard) / 24 (shadow) / 42 (finish gate) / 46 (worktree
isolation) / 15 (provisioning), 164 in total`, while the regression test `556` added to
`tests/test_makefile_worktree_finish_gate.py` makes that module 43 and the total 165. The Tech Lead
re-entered `plan-tasks` as `REPLAN` with that finding (`F-556-DOC-COUNTS-01`); this section records the
disposition, the carrier, the edges and the preserved decisions of that run. Every section above stays
inspectable and is not rewritten; `550` remains pending and open; no closed record (`553`, `554`, `549`,
`552`, `555`, `556`, `557`) and not the validation report was edited. Evidence for this run was read at
`9cdb1ba3406f0ca3dc6216268fb8ee2b2c314e48`, and the six module counts were re-verified there with
`uv run --no-sync pytest <module> -q --no-cov --collect-only`: 21, 16, 24, 43, 46, 15 (165 in total). The
CI job `ci-host-contracts` computes its expected count from `--collect-only` at run time and hard-codes no
number, so only the guide is stale.

### Finding and disposition

| Finding | Source | Severity | Disposition | Carrier | Evidence and re-entry |
| --- | --- | --- | --- | --- | --- |
| `F-556-DOC-COUNTS-01` | `556` closure evidence, commit `9cdb1ba3` (reported, not fixed) | low (documentation drift, blocking `550` AC3 at re-verification) | `reopen 556` - the closed task is cited as lineage by a new task | `558` | At `9cdb1ba3`, `docs/06-backend/testing.md:979-980` (section "Windows host-contract lane") states `42 (finish gate)` and `164 in total`; the finish-gate module collects 43 cases and the six modules 165, because `556` added `tests/test_makefile_worktree_finish_gate.py::test_local_target_path_refuses_case_variant_of_remote_default_branch`. `549` wrote the sentence from the pre-556 counts and is closed; `556` reported the drift rather than editing a document, as its out-of-scope clause required. `558` corrects the one sentence after re-verifying the counts with `--collect-only`. `550` re-verifies at the new pinned revision. |

`F-556-DOC-COUNTS-01` is carried by one documentation task because the repair is two numbers in one
sentence with its own oracle (a fresh `--collect-only` collection); no item is merged or split.

### Decomposition added by this replan

| Unit | Type | Executor | Depends on | Split rationale |
| --- | --- | --- | --- | --- |
| `558` | `documentation` | `docs-specialist` | none | Documentation-drift carrier for `F-556-DOC-COUNTS-01`; independently executable unit with its own oracle (the corrected count sentence equals a fresh `--collect-only` collection of the six host-native modules). Split for independent reviewability and low risk containment: it touches only `docs/06-backend/testing.md`, cites closed `556` as lineage and changes no test, code or closed record. |

It is not a decision cycle: the contract is unchanged and the unit has its own oracle, so it stays an
independent task rather than a batch.

### Ordering and edges

- `558` is ready now; it depends on nothing, because `556` and `557` are closed and the drift is already
  observable at `9cdb1ba3`.
- `550` (`depends_on` and `verifies`) now names `558` beside `553`, `554`, `549`, `556` and `557`: `550` is
  re-entered at the new pinned revision after `558` lands and re-verifies it, including that the corrected
  counts match a fresh collection and that no other sentence of the guide went stale. Its requirement
  fields (executor, verification owner, verification steps, pass criteria, acceptance evidence, tests) are
  unchanged; `550` stays pending and open.
- `551` gains no edge: it already depends on `550` and stays blocked behind `550`'s pass and the Product
  Owner's push, pull request and merge.
- Closed `556` is cited by `558` as lineage only and is not a live prerequisite; no closed task is
  reopened.

```mermaid
flowchart LR
    T558["558 · docs-specialist · ready"]
    T550["550 · Codex · pending"]
    T551["551 · DeepSeek · pending"]
    PO["Product Owner push, pull request and merge · product-owner · external"]
    T558 --> T550
    T550 --> T551
    PO -.-> T551
    classDef task fill:#cfe8ff,stroke:#2f6f9f,stroke-width:1px,color:#000000
    classDef gate fill:#ffffff,stroke:#2f6f9f,stroke-width:1px,stroke-dasharray:4 3,color:#000000
    class T558,T550,T551 task
    class PO gate
```

Solid arrows are `depends_on` edges and run from prerequisite to dependent; the dashed arrow is the
external Product Owner input that is not a task. Tasks `553`, `554`, `549`, `552`, `555`, `556` and `557`
are closed and leave the active view. Legend: solid = task dependency, dashed = external gate,
filled = task, outlined = gate.

### Preserved decisions and unchanged contract

- Binding decisions 1 to 8, design points D2 to D8 and "The delivered contract" stand and are not
  reopened; `556`'s default-branch refusal on the local-target path is the delivered contract and stays.
- Closed records `553`, `554`, `549`, `552`, `555`, `556` and `557`, and the validation report
  `.ai/tasks/validation/550-pull-request-delivery-worktree-lifecycle.md`, are not edited. Task `552`'s 57
  `residual_items` are unchanged; `F-556-DOC-COUNTS-01` comes from the `556` closure evidence, not from
  the two audit reports, and no objective source was added, so the acceptance gate reads the same
  dispositions as before (`APF-20`, `AUD-28`, `AUD-19`, `AUD-27`, and the pre-existing `F61` of
  `OBJ-020`).
- `OBJ-034` keeps its statement, criteria, sources and continuation and gains no amendment: the
  `docs/06-backend/testing.md` host-contract counts are already inside its admitted scope and the plan's
  objective-level documentation obligation, which `549` carried; the ledger is unchanged by this replan.
- The threshold and policy decisions, the pending decisions of task `552` and the ordering `551` after
  `550` and the Product Owner's remote writes are unchanged.

### Documentation obligations added by this replan

- `558`: `affected` - `docs/06-backend/testing.md`, the baseline count sentence of the "Windows
  host-contract lane" section, corrected to a fresh `--collect-only` collection of the six host-native
  modules (43 finish gate and 165 in total at `9cdb1ba3`). No other line changes.
- The objective-level documentation obligation declared earlier in this plan is unchanged; no new
  obligation arises.

### Verification and re-entry

- `550` re-verifies at the new pinned revision: beside the host-contract lane and `.\Makefile.ps1
  test-all`, it confirms that the counts the testing guide records equal a fresh `--collect-only`
  collection of the six modules, and re-checks `AC3` against the corrected document.
- Task `550` stays pending and open and is re-entered after `558` lands. `551` remains blocked behind `550`
  and the Product Owner's remote writes.

### Planning handoff (this replan)

| Path | Action |
| --- | --- |
| `.ai/tasks/todo/558-correct-the-windows-host-contract-counts-in-the-testing-guide.yaml` | New (`REPLAN`): documentation-drift carrier for `F-556-DOC-COUNTS-01`; cites closed `556` as lineage; targets `docs/06-backend/testing.md` section "Windows host-contract lane" and its baseline count sentence; `depends_on: []`. |
| `.ai/tasks/todo/550-independently-verify-pull-request-delivery-worktree-lifecycle.yaml` | `depends_on` and `verifies` gain `558`; two appended attributed `amendments` entries; every requirement field unchanged; status pending. |
| `.ai/plans/113-pull-request-delivery-worktree-lifecycle.md` | This appended `REPLAN` section; earlier sections unchanged. |
| `docs/ROADMAP.md` | Regenerated by `roadmap.py render`; never edited by hand. |

- **Validation.** `uv run --no-sync python .ai/tools/roadmap.py render` exits 0 and a second render leaves
  the file byte-identical; `uv run --no-sync python .ai/tools/roadmap.py check` reports `0 fail, 61 warn
  (exit 0)`, the same class counts as before, with no warning naming `550`, `558`, `OBJ-034` or `MNT-02`.
- **Render pin owed by the Implementor in the immediate follow-up commit.** Adding task `558`, amending
  `550` and appending this section moved the live `roadmap-tree` region of `docs/ROADMAP.md` (markers
  included, lines joined with `\n`); its SHA-256 changed from
  `a23930178b0fca84d462a4796fdd096fccef6a3e895e54f23fcbc571c2e91f8b` to
  `309155f9098bfed032138d984098f83027c343197b55e580dce0c372357c8deb`. `LIVE_REGION_SHA256` in
  `tests/test_roadmap_render.py` must be re-pinned to the second value in the same commit. Until then
  `tests/test_roadmap_render.py::test_live_region_bytes_are_pinned_to_the_baseline` and
  `tests/test_check_task_move.py::test_the_guard_uses_the_renderers_markers_and_the_controls_pin` fail
  naming the stale pin, while `tests/test_roadmap_render.py::test_live_region_is_current_and_idempotent`
  passes and proves the region equals a fresh render.
- **Open owner actions.** Unchanged from the section above: the Product Owner performs the remote writes of
  the demonstration (blocks `551`) and synchronizes the primary checkout (`APF-20`, `AUD-28`); the Tech
  Lead routes `AUD-19` and `AUD-27`; the four `552` pending decisions block the `MNT-02` acceptance gate
  until their owner rules.

## REPLAN from the hosted PR #6 `ci-host-contracts` failure (2026-12-26)

The hosted required check `ci-host-contracts` of pull request #6 (`https://github.com/manicko/mkobi/pull/6`,
head `d8ad83a3fba65ea8dc6ef694ceed3fd055d03d38`) failed in workflow `ci.yml` run `51945983356` (event
`pull_request`), job `160606946787`, step "Run the host contract modules": `1 failed, 164 passed in
321.61s`. The failing test is
`tests/test_makefile_worktree_isolation.py::test_worktree_purge_refuses_branch_not_contained_in_remote_default_branch`
at line 996, `assert "not contained in the fetched remote default branch" in normalized`. The output the
hosted Windows runner captured carries PowerShell's coloured error rendering - escape sequences
(`\x1b[31;1m`, `\x1b[36;1m`, `\x1b[0m`) inserted at the wrap points of the long refusal thrown by
`Invoke-WorktreePurge` - so the contiguous-substring assertion fails after
`normalized = " ".join(output.split()).replace(" | ", " ")`; line 995 (`"no recorded integration
evidence"`) passed because its phrase sits before an inserted sequence. The same test passed on the local
Windows host (module 46 passed, task `553` closure evidence, and the `553`/`550` evidence chain), where
the child's redirected output carried no escape sequences. The Tech Lead read the hosted evidence through
the read-only protocol of task `521` (captured output at `.ai/tmp/521/pr6-host.log`, scratch) and
re-entered `plan-tasks` as `REPLAN` with finding `F-PR6-HOST-CONTRACTS-01`, because the hosted result
invalidates the delivered hosted-CI verdict: pull request #6 cannot merge until the required
`ci-host-contracts` check passes. This section records the disposition, the carrier, the edges and the
preserved decisions of that run. Every section above stays inspectable and is not rewritten; no closed
record (`553`, `554`, `549`, `552`, `555`, `556`, `557`, `558`, `550`) and not the validation report was
edited; `551` stays pending and `550` stays closed `done`. Evidence for this run was read at
`d8ad83a3fba65ea8dc6ef694ceed3fd055d03d38`.

### Finding and disposition

| Finding | Source | Severity | Disposition | Carrier | Evidence and re-entry |
| --- | --- | --- | --- | --- | --- |
| `F-PR6-HOST-CONTRACTS-01` | hosted workflow `ci.yml` run `51945983356`, job `160606946787` (PR #6 head `d8ad83a3`, read through the read-only protocol of task `521`) | high (blocking the required check and the PR #6 merge) | `reopen 553` - the closed task is cited as lineage by a new task | `559` | At `d8ad83a3`, `tests/test_makefile_worktree_isolation.py::test_worktree_purge_refuses_branch_not_contained_in_remote_default_branch` (delivered by `553`, commit `fcd6268d`) normalizes the child output with `" ".join(output.split()).replace(" | ", " ")` and asserts the contiguous phrase `not contained in the fetched remote default branch` at line 996. The hosted output contains `\x1b[31;1mException: \x1b[0m...\x1b[31;1mremote default branch 'refs/remotes/origin/main'.\x1b[0m`: the assertion fails although the refusal message is correct; local Windows host runs carry no escape sequences. `559` makes the normalization ANSI-proof while keeping the fragments, the return-code and `_branch_exists` assertions strict; the hosted check on the updated PR #6 head, after the Product Owner re-push, is its verification gate. |

`F-PR6-HOST-CONTRACTS-01` is carried by one implementation task because the repair is a test-side
normalization with its own oracle (the hosted `ci-host-contracts` check on the updated PR #6 head plus
the local module); no item is merged or split.

### Decomposition added by this replan

| Unit | Type | Executor | Depends on | Split rationale |
| --- | --- | --- | --- | --- |
| `559` | `implementation` | `DeepSeek` | none | Rework carrier for `F-PR6-HOST-CONTRACTS-01`; independently executable unit with its own oracle (the ANSI-proof normalization and the local module, then the hosted `ci-host-contracts` check on the updated PR #6 head). Split for risk containment and independent reviewability: it touches only `tests/test_makefile_worktree_isolation.py`, changes no product message, `Makefile.ps1`, workflow or document, cites closed `553` as lineage and changes no closed record. |

It is not a decision cycle: the contract is unchanged and the unit has its own oracle, so it stays an
independent task rather than a batch.

### Ordering and edges

- `559` is ready now; it depends on nothing, because the refusal message and the test exist at
  `d8ad83a3` and the failure is observable in the hosted run.
- `551` (`depends_on`) now names `559` beside `550` (closed): the demonstration runs on the PR #6 head
  that includes `559`, and pull request #6 merges only after the hosted required check passes on that
  head. Its requirement fields (title, description, acceptance criteria, evidence, out_of_scope) are
  unchanged; `551` stays pending and open and gains one appended attributed `amendments` entry.
- Closed `550` is not edited: it closed at `d8ad83a3` with `VERIFICATION_PASSED` on the local evidence,
  and its result is insufficient only in the hosted respect recorded here. Closed `553` (the carrier of
  the test and its normalization) is cited by `559` as lineage only; no closed task is reopened.
- The hosted `ci-host-contracts` check on the updated PR #6 head is `559`'s external verification gate,
  triggered by the Product Owner's re-push; no agent pushes, dispatches or reruns (binding decision 4),
  and hosted evidence is read only through the read-only protocol of task `521`. The reviewer approval of
  PR #6 follows the green required checks on that head.

```mermaid
flowchart LR
    T559["559 · DeepSeek · ready"]
    T551["551 · DeepSeek · pending"]
    PO["Product Owner re-push, hosted checks and merge · product-owner · external"]
    T559 --> T551
    PO -.-> T551
    classDef task fill:#cfe8ff,stroke:#2f6f9f,stroke-width:1px,color:#000000
    classDef gate fill:#ffffff,stroke:#2f6f9f,stroke-width:1px,stroke-dasharray:4 3,color:#000000
    class T559,T551 task
    class PO gate
```

Solid arrows are `depends_on` edges and run from prerequisite to dependent; the dashed arrow is the
external Product Owner input that is not a task (the re-push that reruns the hosted check, the merge and
the other remote writes). Tasks `553`, `554`, `549`, `552`, `555`, `556`, `557`, `558` and `550` are
closed and leave the active view. Legend: solid = task dependency, dashed = external gate, filled = task,
outlined = gate.

### Preserved decisions and unchanged contract

- Binding decisions 1 to 8, design points D2 to D8 and "The delivered contract" stand and are not
  reopened. The refusal message of `Invoke-WorktreePurge` ("Refusing to purge '<branch>': no recorded
  integration evidence and the branch tip is not contained in the fetched remote default branch
  '<ref>'.") is the delivered contract; production code is king, so the test side adapts and no message,
  threshold, policy or scope changes.
- Closed records `553`, `554`, `549`, `552`, `555`, `556`, `557`, `558` and `550`, and the validation
  report `.ai/tasks/validation/550-pull-request-delivery-worktree-lifecycle.md`, are not edited. Task
  `552`'s 57 `residual_items` are unchanged; `F-PR6-HOST-CONTRACTS-01` comes from the hosted run, not
  from the two audit reports, and no objective source was added, so the acceptance gate reads the same
  dispositions as before (`APF-20`, `AUD-28`, `AUD-19`, `AUD-27`, and the pre-existing `F61` of
  `OBJ-020`).
- `OBJ-034` keeps its statement, criteria, sources and continuation and gains no amendment: the
  host-contract tests that pin the lifecycle are already inside its admitted scope and the plan's
  objective-level obligation. The ledger is unchanged by this replan.
- The threshold and policy decisions, the pending decisions of task `552`, the ordering of `551` after
  `550` and `559` and the Product Owner's remote writes are unchanged.

### Documentation obligations added by this replan

- `559`: no document changes (`no_impact_reason`); no document describes the normalization of the
  worktree-isolation test output, the refusal message and the documented behaviour of `worktree-purge`
  are unchanged, and no collected case is added or removed, so the six host-native module counts stay
  165 and the baseline count sentence of `docs/06-backend/testing.md` (corrected by `558`) stays true.
- The objective-level documentation obligation declared earlier in this plan is unchanged; no new
  obligation arises.

### Verification and re-entry

- `559` is proven by the local module and focused test and by the hosted `ci-host-contracts` check on the
  updated PR #6 head after the Product Owner re-push: 165 collected, 165 passed, no skip, read through
  the read-only protocol of task `521`.
- `551` remains blocked behind the green required checks on the updated PR #6 head, the Product Owner's
  merge, and the demonstration's own recorded evidence.
- No closed task is re-entered; `550`'s local `VERIFICATION_PASSED` verdict at `d8ad83a3` stands for the
  local evidence and is not rewritten.

### Planning handoff (this replan)

| Path | Action |
| --- | --- |
| `.ai/tasks/todo/559-make-the-worktree-purge-refusal-assertions-robust-to-ansi-escapes.yaml` | New (`REPLAN`): rework carrier for `F-PR6-HOST-CONTRACTS-01`; cites closed `553` as lineage; targets `tests/test_makefile_worktree_isolation.py::test_worktree_purge_refuses_branch_not_contained_in_remote_default_branch` and the module's output normalization; `depends_on: []`. |
| `.ai/tasks/todo/551-demonstrate-pull-request-delivery-on-one-worktree-and-pull-request.yaml` | `depends_on` gains `559`; one appended attributed `amendments` entry; every requirement field unchanged; status pending. |
| `.ai/plans/113-pull-request-delivery-worktree-lifecycle.md` | This appended `REPLAN` section; earlier sections unchanged. |
| `docs/ROADMAP.md` | Regenerated by `roadmap.py render`; never edited by hand. |

- **Validation.** `uv run --no-sync python .ai/tools/roadmap.py render` exits 0 and a second render
  leaves the file byte-identical; `uv run --no-sync python .ai/tools/roadmap.py check` reports
  `0 fail, 62 warn (exit 0)` - one more `continuity` warning than the `61` recorded earlier in this plan,
  the pre-existing `OBJ-034` continuation warning whose `planned_stage` trigger `550` is met (owner
  `tech-lead`; present before this run and not introduced by it) - with no warning naming `559`, `551`
  or `MNT-02`, and no class count moved by this run.
- **Render pin owed by the Implementor in the immediate follow-up commit.** Adding task `559`, amending
  `551` and appending this section moved the live `roadmap-tree` region of `docs/ROADMAP.md` (markers
  included, lines joined with `\n`); its SHA-256 changed from
  `d3bf1bc5095021b21b1c3c47726029588f667decb123f449ecb4a6a43e60e79d` to
  `cd201fcd570b83eeb8b4c156c8542d684c3d0d287bef36c80934af1eda213d93`. `LIVE_REGION_SHA256` in
  `tests/test_roadmap_render.py` must be re-pinned to the second value in the same commit. Until then
  `tests/test_roadmap_render.py::test_live_region_bytes_are_pinned_to_the_baseline` and
  `tests/test_check_task_move.py::test_the_guard_uses_the_renderers_markers_and_the_controls_pin` fail
  naming the stale pin, while `tests/test_roadmap_render.py::test_live_region_is_current_and_idempotent`
  passes and proves the region equals a fresh render.
- **Open owner actions.** The Product Owner re-pushes the PR #6 branch with the fix commit and then,
  on green required checks and reviewer approval, merges PR #6; the Product Owner also performs the
  remote writes of the demonstration (blocks `551`) and synchronizes the primary checkout (`APF-20`,
  `AUD-28`); the Tech Lead routes `AUD-19` and `AUD-27` and replaces the stale `OBJ-034` continuation
  placeholder its trigger `550` has met; the four `552` pending decisions block the `MNT-02` acceptance
  gate until their owner rules.

## REPLAN from the PR #6 review finding on the `worktree-close` remote-branch query (2026-12-27)

The independent reviewer `mkobot` returned `CHANGES_REQUESTED` on pull request #6
(`https://github.com/manicko/mkobi/pull/6`) in review `#pullrequestreview-6519764235` (submitted 2026-12-27,
head `96eecb3c4453ba5001dba53bd7eec0e40a034492`). Its item 2 (finding
`F-PR6-REVIEW-REMOTE-BRANCH-01`) is the only finding of this replan; item 1 (the merge gate, task `560` of
batch 512) is outside this objective and is not absorbed. The Tech Lead re-entered `plan-tasks` as `REPLAN`
with that finding; this section records the disposition, the carrier, the edges, the exit-code extension and
the preserved decisions of that run. Every section above stays inspectable and is not rewritten; no closed
record (`553`, `554`, `549`, `552`, `555`, `556`, `557`, `558`, `559`, `550`) and not the validation report
was edited; `551` stays pending and `550` stays closed `done`. Evidence for this run was read at
`96eecb3c4453ba5001dba53bd7eec0e40a034492`.

### Finding and disposition

| Finding | Source | Severity | Disposition | Carrier | Evidence and re-entry |
| --- | --- | --- | --- | --- | --- |
| `F-PR6-REVIEW-REMOTE-BRANCH-01` | independent PR #6 review `#pullrequestreview-6519764235` by `mkobot` (state `CHANGES_REQUESTED`, 2026-12-27, head `96eecb3c4453ba5001dba53bd7eec0e40a034492`), item 2 (P2) | medium (reviewer P2; blocks the PR #6 approval, the required checks and the merge) | `reopen 554` - the closed task is cited as lineage by a new task | `561` | At `96eecb3c`, the `handoff` block of `Invoke-WorktreeClose` in `Makefile.ps1` (current lines 5528-5539, semantic anchor the `handoff` stage after the `fullclean` stage) runs `$remoteHeads = & git -C $CheckoutRoot ls-remote --heads origin "refs/heads/$branch" 2>$null`, reads `$lsRemoteExit = $LASTEXITCODE` and computes `$remoteBranchExists = ($lsRemoteExit -eq 0 -and @($remoteHeads | Where-Object { ([string]$_).Trim() }).Count -gt 0)`. A nonzero `ls-remote` exit makes `$remoteBranchExists` false, so the `else` branch runs: it prints `The remote branch 'origin/$branch' is already gone; nothing to delete.` and then `Write-WorktreeFinishStageResult -Tool 'worktree-close' -Stage 'handoff' -Result 'passed' -ExitCode 0` with exit 0. The reviewer reproduced this at the pinned function with `git ls-remote` returning 128 after a successful fetch, ancestry proof and `fullclean`, and observed the `already gone` sentence and `worktree-close stage=handoff result=passed exit=0`. An empty successful response (exit 0, no matching refs) and a failed query (nonzero exit) are different facts and must not collapse into one absence claim. Closed `554` (code and the finish-gate tests) and closed `549` (the documents that name the exit-code set) are cited as lineage; neither is edited. `561` makes the failed query a typed `handoff` failure with exit 18 and a host-contract regression case; the updated PR #6 head, its hosted `ci-host-contracts` check and the independent reviewer re-review are the verification gates. |

`F-PR6-REVIEW-REMOTE-BRANCH-01` is carried by one implementation task because the repair is one fail-closed
branch in one function with its oracle (the new host-contract case plus the existing success and
already-gone cases) and the documents that enumerate the code it adds; no item is merged or split.

### Exit-code extension resolved by this replan (design point D9)

The finding requires a typed `handoff` failure with an explicit nonzero exit code; plan design point D3
defined `handoff` only as the success marker and the exit table above stops at 17. This replan resolves the
extension once, so no task chooses a ruling:

| # | Question | Resolution | Authority | Rejected alternative |
| --- | --- | --- | --- | --- |
| D9 | Which exit code and stage name does a failed remote-branch query at the `handoff` stage of `worktree-close` use? | The `handoff` stage fails closed with the new exit code `18` (`handoff` failed): the stage line is `worktree-close stage=handoff result=failed exit=18`, emitted through the existing `Write-WorktreeFinishStageResult` helper with a message that names the remote-branch state as undetermined and the nonzero `git ls-remote` exit code, prints no absence claim and no handoff success line, and returns before the removal-allowed, purge and deletion-command success lines. Exit 0 with a non-empty matching head keeps the printed `git push origin --delete <branch>` deletion command; exit 0 with an empty response keeps the `already gone` sentence; only a nonzero query exit selects 18. Codes 0, 1, 2 and 10-17 stay unchanged and none is renumbered or reused; the addendum row below appends to the "Exit codes" table above without rewriting it. | The reviewer requirement of PR #6 review `6519764235` item 2; plan design point D3's own resolution that each new stage receives its own code and the single code-to-stage mapping of the `/finish` command; criterion `C5` (every broken or misleading artifact is corrected or left with a recorded reason and tests pin the stages, the proof and the exit codes). Recorded by the Tech Lead `REPLAN` of 2026-12-27: it extends D3 and reopens no admitted criterion, binding decision or ruling. | Treating any nonzero `ls-remote` exit as absence and reporting `handoff` passed exit 0: the false absence claim the review reproduced. Reusing `fetch` (16) or `merge-proof` (17) for a handoff failure: two stages would share a code and break the single code-to-stage mapping. A second exit-code range: rejected by D3 already. |

**Exit-code table addendum (this replan).** The table in "The delivered contract" gains one row:

| Code | Meaning |
| --- | --- |
| 18 | `handoff` failed: the remote-branch query (`git ls-remote`) failed; no absence is claimed, no handoff success line is emitted, nothing was removed, purged or deleted (new, design point D9) |

### Decomposition added by this replan

| Unit | Type | Executor | Depends on | Split rationale |
| --- | --- | --- | --- | --- |
| `561` | `implementation` | `DeepSeek` | none | Rework carrier for `F-PR6-REVIEW-REMOTE-BRANCH-01`; independently executable unit with its own oracle (the `handoff` stage contract and the new host-contract regression case). Split for risk containment and independent reviewability: the lifecycle exit-code fix lands with its test and the four documents that name the code, is reviewed alone and can be reworked alone. It cites closed `554` and `549` as lineage and changes no closed record. |

It is not a decision cycle: the reviewer requirement, `C5` and design point D9 fix the contract, and the unit
has its own oracle, so it stays an independent task rather than a batch. No independent verification task is
authored: as for `559`, the hosted required check `ci-host-contracts` on the updated PR #6 head (read through
the read-only protocol of task `521`) and the independent reviewer's re-review on that head are the external
verification gates, and the task carries `verification_owner: Codex`; `550` is closed and only the hosted
result was insufficient and is replaced by the same external gates.

### Ordering and edges

- `561` is ready now; it depends on nothing, because the defect is observable at `96eecb3c` and the functions
  it changes exist.
- `551` (`depends_on`) now names `561` beside `550` and `559`: the live demonstration records the closing
  step in AC3, and this fix makes a failed remote-branch query a failed `handoff` instead of a false
  `handoff` success, so the demonstration cannot run before the fix is terminal. `551` gains no `verifies`
  edge: it is `type: operational`, not a verification task, so a verifier relation would be an invalid
  edge. Its requirement fields (title, description, acceptance criteria, evidence, out_of_scope) are
  unchanged; `551` stays pending and open and gains one appended attributed `amendments` entry.
- Closed `550` is not edited (closed `VERIFICATION_PASSED` on the local evidence at `d8ad83a3`), and closed
  `554` and `549` are cited by `561` as lineage only; no closed task is reopened.
- The batch 512 merge-gate finding (`F-PR6-REVIEW-MERGE-GATE-01`, task `560`, plan 112) is a different
  target, milestone and owner and is untouched by this run.
- The hosted `ci-host-contracts` check on the updated PR #6 head is `561`'s external verification gate,
  triggered by the Product Owner's re-push; no agent pushes, dispatches or reruns (binding decision 4).

```mermaid
flowchart LR
    T561["561 · DeepSeek · ready"]
    T551["551 · DeepSeek · pending"]
    PO["Product Owner re-push, hosted checks and merge · product-owner · external"]
    T561 --> T551
    PO -.-> T551
    classDef task fill:#cfe8ff,stroke:#2f6f9f,stroke-width:1px,color:#000000
    classDef gate fill:#ffffff,stroke:#2f6f9f,stroke-width:1px,stroke-dasharray:4 3,color:#000000
    class T561,T551 task
    class PO gate
```

Solid arrows are `depends_on` edges and run from prerequisite to dependent; the dashed arrow is the external
Product Owner input that is not a task (the re-push that reruns the hosted check, the merge and the other
remote writes). Tasks `553`, `554`, `549`, `552`, `555`, `556`, `557`, `558`, `559` and `550` are closed and
leave the active view. Legend: solid = task dependency, dashed = external gate, filled = task, outlined =
gate.

### Preserved decisions and unchanged contract

- Binding decisions 1 to 8, design points D1 to D8 (D9 is added above), criteria `C1` to `C6` and "The
  delivered contract" stand, except that the `handoff` stage of `worktree-close` now distinguishes an empty
  successful `git ls-remote` response from a failed query as D9 states. `worktree-close` still never
  performs a remote write: the Product Owner executes the printed deletion command (design point D4 and
  binding decision 7), and `C2`'s closing step keeps its reading.
- `worktree-close` keeps exit 0 with a non-empty matching head printing `git push origin --delete <branch>`,
  exit 0 with an empty successful response printing `already gone`, and all existing success messages; the
  `precondition` (1), `fetch` (16), `merge-proof` (17) and `fullclean` (15, retry-once) stages, their
  messages and exit codes, `--allow-unmerged`, `Test-WorktreeIntegrated`,
  `Assert-WorktreeCleanupAllowed`, `Invoke-WorktreePurge` and both `worktree-finish` paths are unchanged;
  `worktree-close` still removes no worktree, purges no branch and performs no remote write.
- Closed records `553`, `554`, `549`, `552`, `555`, `556`, `557`, `558`, `559` and `550`, and the validation
  report `.ai/tasks/validation/550-pull-request-delivery-worktree-lifecycle.md`, are not edited. Task
  `552`'s 57 `residual_items` are unchanged; `F-PR6-REVIEW-REMOTE-BRANCH-01` comes from the independent
  review, not from the two audit reports, and no objective source was added, so the acceptance gate reads
  the same dispositions as before (`APF-20`, `AUD-28`, `AUD-19`, `AUD-27`, and the pre-existing `F61` of
  `OBJ-020`).
- `OBJ-034` keeps its statement, criteria, sources and continuation and gains no amendment: the lifecycle,
  its host-contract tests and the documents that name its exit codes are already inside its admitted scope
  and the plan's objective-level documentation obligation. The ledger is unchanged by this replan.
- No GitHub setting, ruleset, CODEOWNERS entry, workflow file or dependency changes; batch 512 and task
  `560` are not absorbed.

### Documentation obligations added by this replan

- `561`: `affected` - `docs/11-guides/worktree-development.md` (the step 2 `handoff` bullet, the
  task-completion and cleanup note and the workflow summary), `.opencode/commands/finish.md` (the
  `handoff` stage bullet and the exit-code list), `docs/06-backend/testing.md` (the "Windows host-contract
  lane" baseline counts become `44 (finish gate)` and `166 in total`, and the `worktree-close` sentence in
  the `check`/`test` gate description names the `handoff` failure exit `18`), and `docs/11-guides/docker.md`
  (the preservation sentence adds exit `18` (`handoff`)).
- Inspected and unchanged, with the reason: `.kilo/rules/commands.md` and `.ai/context/commands.md` name
  only the unchanged `worktree-close` stage chain and no exit-code set; `docs/11-guides/docker-capacity.md`
  names `worktree-close` only as a command that does not invoke `disk-budget`; the decision registers
  (`D-17-2`, `DRL-9`) and the objective ledger are not edited.
- The objective-level documentation obligation declared earlier in this plan is unchanged; no new
  obligation arises.

### Verification and re-entry

- `561` is proven locally by `tests/test_makefile_worktree_finish_gate.py` (44 passed, including the new
  failed-query regression case and the preserved success, already-gone and help cases),
  `tests/test_makefile_worktree_isolation.py` (46 passed) and the six-module `--collect-only` count (44
  finish gate, 166 in total); the hosted `ci-host-contracts` check on the updated PR #6 head (166
  collected, 166 passed, no skip), after the Product Owner re-push and read through the read-only protocol
  of task `521`, and the independent reviewer re-review on that head are the external verification gates.
- `551` remains blocked behind the green required checks on the updated PR #6 head, the Product Owner's
  merge, and the demonstration's own recorded evidence; its AC3 records `worktree-close` stage lines ending
  at `handoff` with exit 0, which a failed remote-branch query can no longer produce falsely.
- No closed task is re-entered; `550`'s local `VERIFICATION_PASSED` verdict at `d8ad83a3` stands for the
  local evidence and is not rewritten.

### Planning handoff (this replan)

| Path | Action |
| --- | --- |
| `.ai/tasks/todo/561-fail-worktree-close-handoff-when-the-remote-branch-query-fails.yaml` | New (`REPLAN`): rework carrier for `F-PR6-REVIEW-REMOTE-BRANCH-01`; cites closed `554` and `549` as lineage; targets `Invoke-WorktreeClose`, `Show-Help`, `Write-WorktreeFinishStageResult` and `tests/test_makefile_worktree_finish_gate.py`; `depends_on: []`. |
| `.ai/tasks/todo/551-demonstrate-pull-request-delivery-on-one-worktree-and-pull-request.yaml` | `depends_on` gains `561`; one appended attributed `amendments` entry; every requirement field unchanged; status pending. |
| `.ai/plans/113-pull-request-delivery-worktree-lifecycle.md` | This appended `REPLAN` section; earlier sections unchanged. |
| `docs/ROADMAP.md` | Regenerated by `roadmap.py render`; never edited by hand. |

- **Validation.** `uv run --no-sync python .ai/tools/roadmap.py render` exits 0 and a second render leaves
  the file byte-identical; `uv run --no-sync python .ai/tools/roadmap.py check` reports `0 fail, 62 warn
  (exit 0)`, the same class counts and warnings as at `96eecb3c` - including the pre-existing `OBJ-034`
  stale `planned_stage` continuity warning whose trigger `550` is met and whose quoted stage text names
  `551` (owner `tech-lead`; present before this run and not introduced by it) - with no new warning and no
  warning naming `561` or `MNT-02`.
- **Render pin owed by the Implementor in the immediate follow-up commit.** Adding task `561`, amending
  `551` and appending this section moved the live `roadmap-tree` region of `docs/ROADMAP.md` (markers
  included, lines joined with `\n`); its SHA-256 changed from
  `09c8d514da9b1660c8555beeb590fea86f5a0af0ccb3d175ff8b5b7a338a89bd` (the region committed by `3fb35a6b`,
  whose own re-pin from `d3bf1bc5095021b21b1c3c47726029588f667decb123f449ecb4a6a43e60e79d` was still owed)
  to `b4b234e5b09f4d01eabc95d6b6b68501362c6b3d582a3fccb985dde2a9943608`. `LIVE_REGION_SHA256` in `tests/test_roadmap_render.py` (still
  `d3bf1bc5095021b21b1c3c47726029588f667decb123f449ecb4a6a43e60e79d`) must be re-pinned to the new value
  in the same commit. Until then
  `tests/test_roadmap_render.py::test_live_region_bytes_are_pinned_to_the_baseline` and
  `tests/test_check_task_move.py::test_the_guard_uses_the_renderers_markers_and_the_controls_pin` fail
  naming the stale pin, while `tests/test_roadmap_render.py::test_live_region_is_current_and_idempotent`
  passes and proves the region equals a fresh render.
- **Open owner actions.** Unchanged from the section above: the Product Owner re-pushes the PR #6 branch
  with the fix commits (this `561` fix and the batch 512 merge-gate fix `560`) and then, on green required
  checks and reviewer approval, merges PR #6; the Product Owner also performs the remote writes of the
  demonstration (blocks `551`) and synchronizes the primary checkout (`APF-20`, `AUD-28`); the Tech Lead
  routes `AUD-19` and `AUD-27` and replaces the stale `OBJ-034` continuation placeholder its trigger `550`
  has met; the four `552` pending decisions block the `MNT-02` acceptance gate until their owner rules.
