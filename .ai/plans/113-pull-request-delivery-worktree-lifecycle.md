# Pull-request delivery for the worktree lifecycle (MNT-02, OBJ-034)

Milestone `MNT-02` (Hosted CI verification on the integrated branch, track `mnt`), objective `OBJ-034`
(`kind: maintenance`). Authored by `plan-tasks` `PLAN` on 2026-12-24 for the admission request the Product
Owner confirmed on 2026-12-24; the run stopped at a model usage limit after writing these files and was resumed
on 2026-12-25 to verify the state, re-render and return the contract, with no record rewritten. Evidence was
read at revision `0d85c9ec9864fcbc1d87939393b239417b8140e3`; every
file the audit listed equals `main` at `23d467306a594689bdc7bd148333e7bef2ee9044`. Nothing was executed for
the audit: every statement below about current behaviour comes from reading the files.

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
- **Sources.** The audit `.ai/tmp/audit-pr-flow/report.md`, findings `APF-01` to `APF-25`, and the Product
  Owner decisions of 2026-12-23 and 2026-12-24 recorded in that report's summary. The audit report is scratch
  and goes with the milestone, so every disposition is repeated in this plan and in the task records.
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
   unchanged `worktree-finish` stages keep their names, exit codes and gate, and cleanup is authorised only
   after success is recorded or the work is explicitly abandoned. Branch, worktree, session, Docker resources
   and temporary artifacts stay one working environment. The audit stays read-only and report-only and
   performs no fetch. Docker cleanup semantics are unchanged except for the integration proof.
4. **Agents never push, dispatch or rerun.** The Product Owner pushes the branch, opens and merges the pull
   request, and performs every other remote write. Agents read hosted evidence only through the read-only
   protocol of task 521 (`PERF-R15`).
5. **Repository rules in `AGENTS.md`.** English only, follow existing patterns, no new abstraction without
   justification, typed constants where a closed vocabulary is introduced, documentation kept current.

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

## Design points resolved by this plan

The admission request left four questions open. Each is resolved below from an admitted criterion or a
binding decision, with the alternative it rejects, so no task has to choose a ruling. The Tech Lead may
overrule any of them with a `REPLAN` before dispatch; no task is authored against an unanswered question.

| # | Question | Resolution | Authority | Rejected alternative |
| --- | --- | --- | --- | --- |
| D1 | Does the local gate (`check` and the full `test`, about 30 minutes) stay mandatory before the pull request, now that the hosted required checks run on the merge result? | It stays mandatory and has no skip flag: the preparation step always runs both on the rebased tip. The hosted checks remain the verification that lets `main` move. | Criterion `C1` (Product Owner-confirmed statement of 2026-12-24) and the principle of `D-17-1`. | An optional gate, which would contradict `C1`; making it optional is a criterion amendment under the authority policy, not a plan choice. |
| D2 | May the Makefile run `git fetch` itself, or does it require an already fetched remote branch? | The preparation step (default-branch path) and the closing step each run `git fetch origin` first, which updates remote-tracking refs only. A failed fetch stops the step with a named refusal and nothing else runs. The proof itself only reads the local remote-tracking ref, and the lifecycle audit never fetches. | `DRL-7` (native Git is the mechanism); no permission rule denies a fetch; `C2` requires the proof to follow a fetch. | Requiring an already fetched branch: a stale remote-tracking ref cannot be detected without a fetch, so the preparation would spend the gate on a stale base that the strict up-to-date policy then refuses, and the closing step would report a merged branch as unmerged. An opt-out flag was rejected because `C2` requires a fetch before the proof. |
| D3 | Which names and exit codes do the new stages get? | Unchanged stages keep their names and codes. New: stage `fetch` exits 16, stage `merge-proof` exits 17, stage `handoff` is the success marker of each step. The new target is `worktree-close`. | `DRL-9` (existing names, codes and gate are kept); naming follows the existing `worktree-<verb>` pattern. | Reusing `push` (13) or `fullclean` (15) for a different meaning, or a second exit-code range for the closing step, which would break the single code-to-stage mapping of the `/finish` command. |
| D4 | The closing step must "delete the remote branch" (`C2`), yet agents never push. Who deletes it? | The closing step performs no remote write. After a successful cleanup it prints the Product Owner's command that deletes the remote branch, exactly as the preparation step prints the push and pull-request commands, or reports that the remote branch is already gone. | Binding decision 4 (agents never push; the Product Owner performs every remote write); the print pattern of `C1`. | Running `git push --delete` from the Makefile: an agent invoking the step would push through a wrapper and bypass the permission tables. Enabling GitHub's automatic head-branch deletion is a repository setting the Product Owner may choose; it is outside this objective and not required. |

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
- When it cannot be resolved, the default-branch path refuses at the `precondition` stage and the remote
  ancestry proof is not granted. Neither falls back to a local branch or to a guessed name.

### Step 1: preparation, `Makefile.ps1 worktree-finish <default-branch>`

- **Path selection.** A target equal to the remote default branch selects the pull-request path. Any other
  existing local branch keeps the local-target path of `C4`. The local-target path refuses the default
  branch and every protected branch as its target, because the local default branch is never moved, never
  used as a base and never deleted by this target.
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
  the remote branch, or reports that the remote branch is already gone, and performs no remote write.

### Integration proof (unchanged abandonment)

`Test-WorktreeIntegrated`, `Assert-WorktreeCleanupAllowed`, `Invoke-WorktreePurge` and `Get-GitNativeInventory`
accept "the tip is contained in the fetched remote default branch" beside the two existing local proofs.
`--allow-unmerged` keeps its behaviour, stays reserved for abandonment and never writes integration evidence.
A stale remote-tracking ref can only make the proof refuse: ancestry in an older tip of the default branch
implies ancestry in the current one, so the proof never passes on stale data.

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

The work is a set of independent tasks with one verification task, not an execution batch: no decision
remains open inside it. The decision (pull-request delivery) was taken by the Product Owner before planning,
the audit supplied the findings, and this plan fixed the design points, so there is no decision cycle that
would have to be decided together and accepted as one batch outcome.

| Unit | Type | Executor | Depends on | Split rationale |
| --- | --- | --- | --- | --- |
| `547` | `implementation` | DeepSeek | none | Independently executable unit with its own oracle (the proof and its readers). Split for risk containment and independent reviewability: it lets deletion guards accept a new proof, so it is reviewed alone, is useful on its own (a branch merged through a pull request stops being reported as unmerged) and survives a rework of the flow. |
| `548` | `implementation` | DeepSeek | `547` | Independently executable unit with its own oracle (stage order, exit codes and refusals of both steps). The two steps share one stage contract, one help text and one test module, so splitting preparation from closing would divide one contract. Serialized after `547` because both edit `Makefile.ps1` and the closing step consumes the proof of `547`. |
| `549` | `documentation` | DeepSeek | `548` | Independently executable unit with its own oracle: every live description matches the delivered contract. Placed after `548` because the documents describe the stage names and exit codes the code fixes. Shares `docs/11-guides/worktree-development.md` with `547`, so it is serialized after both. |
| `550` | `verification` | Codex | `547`, `548`, `549` | Separate verification task: the change crosses the Makefile, the lifecycle engine, a command, six documents and the register, hits the risk signals (lifecycle, exit-code vocabulary, tests that pin the behaviour, operator-observable output) and produces a report nobody else checks. |
| `551` | `operational` | DeepSeek | `550`, Product Owner action | Separate task: it needs a live environment, a real pull request and a Product Owner action, and its oracle is the recorded end-to-end evidence of `C6`. |

Risk signals hit by `547` and `548` (lifecycle, exit-code vocabulary, existing tests pin the behaviour,
operator-observable output) are contained by the split, by tests that pin every refusal and by the
independent verification of `550` before the demonstration. No research task precedes dispatch: the audit
report is the research input and the design points are resolved above.

`APF-17` (the tests that pin the old contract) is carried by both code tasks because the oracle must change
in the same commit as the behaviour it pins: `547` owns the removal-guard, purge and lifecycle-engine tests
(`tests/test_makefile_worktree_isolation.py` in its guard and purge cases,
`tests/test_makefile_cleanup_isolation.py`, `tests/test_docker_resource_lifecycle.py`); `548` owns the finish
and closing-step tests (`tests/test_makefile_worktree_finish_gate.py` and the finish cases of
`tests/test_makefile_worktree_isolation.py`). `tests/test_makefile_worktree_provisioning.py` and
`tests/test_migration_index_policy.py` are re-run by both tasks and changed only where a pinned string moves.

```mermaid
flowchart LR
    T547["547 · DeepSeek · pending"]
    T548["548 · DeepSeek · pending"]
    T549["549 · DeepSeek · pending"]
    T550["550 · Codex · pending"]
    T551["551 · DeepSeek · pending"]
    PO["Product Owner push, pull request and merge · product-owner · external"]
    T547 --> T548
    T548 --> T549
    T547 --> T550
    T548 --> T550
    T549 --> T550
    T550 --> T551
    PO -.-> T551
    classDef task fill:#cfe8ff,stroke:#2f6f9f,stroke-width:1px,color:#000000
    classDef gate fill:#ffffff,stroke:#2f6f9f,stroke-width:1px,stroke-dasharray:4 3,color:#000000
    class T547,T548,T549,T550,T551 task
    class PO gate
```

Solid arrows are `depends_on` edges and run from prerequisite to dependent. The dashed arrow is an external
input that is not a task. Filled nodes are tasks and the outlined node is that external gate.

## Finding dispositions

Source for every row: `.ai/tmp/audit-pr-flow/report.md`, section 2, observed at
`0d85c9ec9864fcbc1d87939393b239417b8140e3`.

| Finding | Disposition | Carrier or evidence |
| --- | --- | --- |
| `APF-01` | `new task` | `548`: the default-branch path of `Invoke-WorktreeFinish`. |
| `APF-02` | `new task` | `548`: no stage moves the local default branch; the local-target path refuses it as a target. |
| `APF-03` | `new task` | `548`: rebase base is the fetched remote default branch (design point D2). |
| `APF-04` | `new task` | `548`: readiness evidence under its own identity, never an integration proof. |
| `APF-05` | `new task` | `547`: `Test-WorktreeIntegrated` accepts remote ancestry. |
| `APF-06` | `new task` | `547`: `Assert-WorktreeCleanupAllowed` passes on the remote proof; message updated; `--allow-unmerged` unchanged. |
| `APF-07` | `new task` | `547`: `Invoke-WorktreePurge` accepts the remote proof. |
| `APF-08` | `new task` | `548`: `fullclean` leaves the default-branch preparation path and runs in the closing step after the merge proof. |
| `APF-09` | `new task` | `549`: `/finish` describes the two steps. |
| `APF-10` | `new task` | `548`: the help text of `Show-Help`. |
| `APF-11` | `new task` | `549`: the worktree guide lifecycle, including the starting ref. |
| `APF-12` | `new task` | `549`: the integration sentence in the development process. |
| `APF-13` | `new task` | `549`: register row `D-17-2` in both registers. |
| `APF-14` | `new task` | `549`: the finish-gate description and the test-module map in the testing guide. |
| `APF-15` | `new task` | `549`: both command references, including `.ai/context/commands.md`, which the audit did not list. |
| `APF-16` | `new task` | `549`: wording in the Docker guides and the capacity guide. |
| `APF-17` | `new task` | `547` and `548`: the oracle changes with the code, per test module as stated in the split rationale. |
| `APF-18` | `new task` | `547`: `Get-GitNativeInventory` uses the same proof. |
| `APF-19` | `new task` | `547`: the `audit-worktrees` skill is re-verified after `APF-18`. |
| `APF-20` | `pending_decision` | Owner `product-owner`. The primary checkout's local `main` is behind `origin/main` and carries one uncommitted change. The Product Owner synchronizes it. It unblocks worktrees that start from the primary checkout and makes it a current destination for the closing step's session move; it blocks no task of this objective, because the guide instructs an explicit `origin/main` start. |
| `APF-21` | `verified_no_change` | Workflow triggers assume no push to `main`; evidence in the report, same revision. |
| `APF-22` | `verified_no_change` | Renovate proposes through pull requests with `automerge: false`; evidence in the report. |
| `APF-23` | `verified_no_change` | "Integrated" in the planning tools means batch acceptance and is unrelated; evidence in the report. |
| `APF-24` | `verified_no_change` | `git push` is denied or asks for every role, consistent with "agents never push"; evidence in the report. |
| `APF-25` | `verified_no_change` | `test-shadow` already prefers `origin/main` as a base; it is the precedent for design point D2 and the remote base. |

## Documentation obligations

The objective-level obligation is declared once here and repeated per task.

- **Mandatory, process source of truth:** `docs/11-guides/worktree-development.md` (`547` for the proof
  sentences, `549` for the lifecycle), `.opencode/commands/finish.md` (`549`),
  `docs/00-overview/development-process.md` (`549`), `docs/00-overview/decision-register.md` and
  `docs/00-overview/decision-register.ru.md` (`549`, one appended row each; no existing row is rewritten
  except the status cell of `D-17-1`).
- **Mandatory, command references that mirror each other:** `.kilo/rules/commands.md` and
  `.ai/context/commands.md` (`549`).
- **Mandatory, descriptions of the gate and the cleanup targets:** `docs/06-backend/testing.md`,
  `docs/11-guides/docker.md`, `docs/11-guides/docker-capacity.md` (`549`).
- **Operator-facing text inside code:** the help text of `Show-Help` in `Makefile.ps1` (`548`).
- **Skill:** `.agents/skills/audit-worktrees/SKILL.md` (`547`, re-verified after the engine change).
- **Deliberately left, with the reason recorded:** in `docs/00-overview/development-process.md` the
  "Required PR assurance gates" section still says that `main` has no branch protection or ruleset. That
  sentence belongs to batch 512, which owns that section and the CI gates it describes; it is not corrected
  here. The Russian register mirror trails the English register at the planning revision (148 rows against
  161); `549` adds its one row to both and repairs none of the existing drift.
- **No documentation change:** `550` and `551` return any gap they find to the task that owns the document.

## Verification and acceptance

- **`C3`** is proven by `547`: the host-contract tests of the guard, the purge and the lifecycle engine, run
  on a scratch repository with a local remote.
- **`C1`, `C2` and `C4`** are proven by `548`: the finish-gate and worktree-isolation tests pin the stage
  order, the exit codes 16 and 17, the untouched local branches, the readiness record that never counts as
  integration, the kept worktree and stacks, and the unchanged local-target path.
- **`C5`** is proven by the three tasks together: `547` and `548` for the tests and the help text, `549` for
  every document, both command references and the register row, and `550` for the independent check that
  each artifact the audit named is corrected or carries a recorded reason.
- **`C6`** is proven by `551` on one real worktree and one real pull request, after the Product Owner has
  pushed, opened and merged it.
- **Independent verification.** `550` runs at a pinned revision before any pull request is opened and
  records one report under `.ai/tasks/validation/`. A failing item returns the responsible task to rework.
- **External gate.** `551` waits for the Product Owner's push, pull request and merge. The agent never
  pushes, merges or deletes a remote branch; it prepares, proves and cleans.
- **Acceptance.** The objective and the milestone are accepted only by an independent validator or the
  maintainer at a gate, on evidence at a pinned revision. Task completion is not an objective transition.

## Milestone-row proposal for the maintainer

The registry row is the maintainer's to record; this plan writes no milestone state. `MNT-02` currently
claims only `OBJ-020/C1` and `OBJ-020/C2`, so its acceptance contract does not mention the new objective.
Proposed additions to `accepts_when`, each a reference to one criterion of the objective bound to the same
milestone, worded so that no handle is a substring of its criterion or shares a run of five words with it:

- `C1 · OBJ-034/C1 - prepare the pull request without moving a local branch`
- `C2 · OBJ-034/C2 - close only after the merge is proven`
- `C3 · OBJ-034/C3 - remote ancestry accepted as integration proof`
- `C4 · OBJ-034/C4 - local non-default target keeps working`
- `C5 · OBJ-034/C5 - artifacts, register row and tests follow the code`
- `C6 · OBJ-034/C6 - end-to-end flow demonstration with evidence`

The registry `plan` pointer of `MNT-02` names one path and stays on plan 104, which serves `OBJ-020`; this
plan is cited by its tasks instead. No change to `id`, `title`, `track`, `owner`, `review_by` or `status` is
proposed.

## Planning handoff

What this run wrote, and nothing else:

| Path | Action |
| --- | --- |
| `.ai/objectives.yaml` | `OBJ-034` appended as `active`; the earlier objectives are untouched. |
| `.ai/plans/113-pull-request-delivery-worktree-lifecycle.md` | This plan. |
| `.ai/tasks/todo/547-accept-remote-default-branch-ancestry-as-integration-proof.yaml` | Task `547`. |
| `.ai/tasks/todo/548-rebuild-worktree-finish-and-add-worktree-close-for-pull-request-delivery.yaml` | Task `548`. |
| `.ai/tasks/todo/549-document-pull-request-delivery-in-the-finish-command-and-process-documents.yaml` | Task `549`. |
| `.ai/tasks/todo/550-independently-verify-pull-request-delivery-worktree-lifecycle.yaml` | Task `550`. |
| `.ai/tasks/todo/551-demonstrate-pull-request-delivery-on-one-worktree-and-pull-request.yaml` | Task `551`. |
| `docs/ROADMAP.md` | Regenerated by `roadmap.py render`, never edited by hand. |

- **Validation.** `uv run --no-sync python .ai/tools/roadmap.py render` exits 0; a second render reports the
  `Now` block and the milestone tree already current and leaves the file byte-identical.
  `uv run --no-sync python .ai/tools/roadmap.py check` reports `0 fail, 61 warn (exit 0)`, and no warning
  names `OBJ-034` or a task of this plan. On 2026-12-24 the same run reported `0 fail, 57 warn`; the four
  extra warnings on 2026-12-25 are date-driven and pre-existing: the `OBJ-012` continuation and the `review_by`
  dates of `TRR-01`, `TRR-02` and `PERF-02` elapsed on 2026-12-24. The date rollover is also why `render`
  had to run again when the interrupted run was resumed on 2026-12-25: the generated `Now` block reflects
  overdue dates and had gone stale without any record changing. `render` was never hand-edited.
- **Render pin, first action of the commit that lands this state.** The new tasks moved the live
  `roadmap-tree` region of `docs/ROADMAP.md` (region between `<!-- BEGIN:roadmap-tree -->` and
  `<!-- END:roadmap-tree -->`, markers included, lines joined with `\n`); its SHA-256 changed from
  `9e3b65be5d207fe457ed166963c0adc444de560fb70b422ef95b8a469c02728f` to
  `8644741fc2b59c97134d45723c0905ac55e3dadba771bee767554677452123c0`. `LIVE_REGION_SHA256` in
  `tests/test_roadmap_render.py` must be re-pinned to the second value in that commit, as the closure
  clause of the development process requires. The planning session may not edit a `.py` file, so the value
  is recorded here instead and the re-pin is the Tech Lead's in the same commit as this state. Until the
  re-pin lands, two tests fail on purpose and name the stale pin:
  `tests/test_roadmap_render.py::test_live_region_bytes_are_pinned_to_the_baseline` and
  `tests/test_check_task_move.py::test_the_guard_uses_the_renderers_markers_and_the_controls_pin`, while
  `tests/test_roadmap_render.py::test_live_region_is_current_and_idempotent` passes, which proves the region
  equals a fresh render.
- **Open owner actions.** The maintainer records the six claims above (blocks the acceptance gate of
  `MNT-02`). The Product Owner performs the remote writes of the demonstration (blocks `551`) and
  synchronizes the primary checkout (`APF-20`, blocks nothing).
- **Objective continuation.** `OBJ-034` records a planned stage whose trigger is `550`: after independent
  verification, demonstrate the flow on one real worktree and one pull request.
