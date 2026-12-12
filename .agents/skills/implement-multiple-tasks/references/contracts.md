# Agent and verification contracts

## Role boundaries

| Role | Responsibility and write scope |
| --- | --- |
| Tech Lead | Orchestrate, verify with read-only Git, and record milestone `status` in `.ai/roadmap.yaml` only at a gate. Write no task status and accept no milestone. |
| Auditor | Inspect candidate tasks, code, dependencies, and environment. Save a signed `.ai/tmp/audit-<id>.md`. |
| Researcher | Compare credible approaches and trade-offs. Independent researchers may cover different options. Save signed findings in `.ai/tmp`. |
| Planner | Runs [plan-tasks](../../plan-tasks/SKILL.md) when this skill requests `PLAN` or `EXTEND`; that procedure owns the task schema, the authoring rules and original preservation. |
| Validator | Independently review decisions, milestones, and final integration. Save signed findings in `.ai/tmp`. |
| Implementor | Prepare the environment when needed. Sole role allowed to edit source/tests or perform authorized Git mutations. |
| docs-specialist | Edit affected documentation only. Follow repo documentation rules, including `mko_bazuna/docs/00-overview/doc-maintenance-rules.md` when present. Leave commits to the Implementor. |

Auditor, Researcher, Validator, and Planner use read-only code and Git access. Keep scratch files in `.ai/tmp`. Pass paths to original tasks and relevant reports instead of copying their contents.

## Audit and roadmap

The Auditor reports current behavior, architecture, constraints, dependencies, and discrepancies. For each selected task record `done / blocked / pending`, complexity `simple / complex`, risk `low / high`, research need, meaningful test need with reason, and whether planning is needed. Check Docker, services, dependencies, tools, and commands as applicable. Record cheap read-only evidence for critical premises, such as image identity or digest, named code seams, and the actual test execution mode. Signed reports identify the agent and evidence.

The Planner writes the batch plan under `.ai/plans/<next-number>-<name>.md` to the [plan contract](../../../../docs/00-overview/development-process.md#plan-authoring): order, dependencies, decisions and constraints only. For complex work it names the required agents and why, sequences the semantic code units and defines the behavior or integration tests. Investigate uncertain seams with the Auditor, credible alternatives with the Researcher, and disputed or high-risk decisions with the Validator.

## Implementor handoff and acceptance

Before assigning a task, the Tech Lead snapshots the original task bytes and checks the intended destination and Git index read-only. A failed snapshot or an existing destination blocks handoff until resolved. Preserve unrelated staged entries and proceed only if the commit can be isolated. If the destination appears later, the Implementor stops before moving the file.

Send the absolute task path, project rules, and paths to its audit, research, and roadmap entries. Require the Implementor to follow these gates in order.

1. Read the dependencies and acceptance criteria. Verify critical premises before coding. If behavior already exists, verify it and finalize without duplicating it.
2. For missing or broken behavior that requires tests, write meaningful behavior or interaction tests first. Record the expected failure against the real pre-fix artifact. Investigate unexpected passes or failures for unrelated reasons before implementing. Exercise public behavior and layer interactions.
3. Make the smallest compliant change. Run the relevant tests, lint, type checks, and build checks. For runtime-sensitive work, run a live smoke check when feasible and record the reason if skipped. Fix only introduced failures. Preserve architecture and report unrelated defects separately. A required check without passing evidence blocks completion.
4. When the checks pass and the required evidence is recorded, close the task under [Closure](../../../../docs/00-overview/development-process.md#closure): record the terminal `status` and the `closure` block — `state`, `closed_by`, `closed_at`, `revision` and one `evidence` entry per proof — as the authorised lifecycle-only mutation, and move the record from `todo/` to `done/` as `*_DONE.yaml` or `*_DONE.md`. A move between queues also re-renders the `roadmap-tree` region and re-pins `LIVE_REGION_SHA256` in the same commit; the closure helper refuses a stale pin with `RENDER-PIN-STALE`, and the rule itself is stated once in that clause. A queue move is not a closure: the move alone accepts no milestone and never changes `status` in `.ai/roadmap.yaml`, which only a validator or the maintainer sets at an acceptance gate. Every other field stays byte-identical, and a research or audit task also records `research_verdict` and one `residual_items` entry per material finding. Check for an existing destination before moving. Stage only explicit task paths, including the move, and make one conventional commit. Its subject names the task id and the milestone id, and its body states the decision or the rejected alternative when the change encodes one; a subject that names only files and a verb is not acceptable. That commit is the only trace of the work once acceptance deletes the plan, research and task files, so the body carries the reasoning a later reader will not find elsewhere — see [the development process](../../../../docs/00-overview/development-process.md). Preserve pre-existing changes and inspect the index before committing. Stop if the commit cannot be isolated safely. Never use `git add -A`, `git add .`, `git reset`, `git restore`, `git checkout` in any form, `git switch`, `git commit --amend`, rebase, or any other history rewriting. For temporarily reverting a file to record failing-before evidence, follow [Temporary reverts](#temporary-reverts-for-failing-before-evidence) instead.
5. Return `IMPLEMENTATION_COMPLETE` or `IMPLEMENTATION_BLOCKED` with changed paths, check commands and results, the commit hash if created, and blockers.

The Tech Lead verifies the returned evidence, the closure block, and the commit diff against approved paths before counting a task complete. The read-only helper below proves that every protected field is unchanged, that the difference is confined to `status`, `closure`, `research_verdict`, `residual_items` and `amendments`, and that the specified commit contains the moved file and omits its original path. Review the commit scope and check evidence separately. Run from the repository root, substituting the absolute path to the bundled script.

```text
python <skill-dir>/scripts/check_task_move.py snapshot .ai/tasks/todo/<task>.yaml
python <skill-dir>/scripts/check_task_move.py verify .ai/tasks/todo/<task>.yaml <record-digest> <protected-digest> <commit>
```

If Python 3.11+ is unavailable, check for a destination collision, compare the protected projection of the record before and after, and confirm the committed blob omits the todo path.

## Batch closure

A batch member closes `done` on its own evidence and its own oracle. Its parent closes nothing: the parent's `done` is the integrated acceptance of the whole set, written by an independent Validator at a pinned revision, and a member's completion releases no dependent outside the batch ([Execution batches](../../../../docs/00-overview/development-process.md#execution-batches), [Closure](../../../../docs/00-overview/development-process.md#closure)).

The closure helper every task move runs is the only writer-side gate, and it refuses a parent until eight conditions hold, one stable code each: `BATCH-MEMBER-OPEN`, `BATCH-CRITERION-UNMAPPED`, `BATCH-SELF-ACCEPTANCE`, `BATCH-VALIDATION-ARTEFACT-MISSING`, `BATCH-MEMBER-UNDISPOSED`, `BATCH-VERIFIER-NOT-INDEPENDENT`, `BATCH-CANCELLED-UNAMENDED` and `BATCH-MEMBER-REOPENED`. The conditions themselves are stated once in the process clause; the Tech Lead reads the code a refusal returns, sends it to the owner it names, and never records a parent's `done` around the helper.

## Temporary reverts for failing-before evidence

Proving "fails before the fix" tempts an agent to revert a tracked file in place and re-run. Do it in an isolated copy or through a **path-scoped** stash; never by checking a path out.

**Preferred — isolated worktree.** Create a throwaway worktree at the base revision, place the new test there, run it, then remove the worktree:

```text
git worktree add .ai/tmp/<task>-prefix <base-revision>
# copy the new test file into the worktree, run the focused command there
git worktree remove --force .ai/tmp/<task>-prefix
```

The shared tree is never touched, so no other agent's work is at risk.

**Acceptable when a worktree is impractical — path-scoped stash:**

```text
git status --porcelain > .ai/tmp/<task>/tree-before.txt
git stash push -m "task-<id> pre-fix" -- <explicit paths>
# run the pre-fix command, record the failure
git stash pop
```

Then prove restoration: the stash list has the same entries it had before, `git status --porcelain` matches `tree-before.txt`, and the restored files hash identically to their pre-stash state. If `pop` conflicts, stop and report — do not resolve it by reverting.

**Forbidden, and why:**

- `git checkout -- <path>`, `git checkout <rev> -- <path>`, `git restore`, `git checkout .`, `git reset --hard` — a working-tree overwrite is unrecoverable: there is no reflog and no object to restore from.
- `git switch` or `git checkout <branch>` — moves the shared HEAD under every other agent.
- A `git stash` without `-- <paths>` — it captures concurrent agents' uncommitted work into your stash and leaves them with a reverted tree.
- `git commit --amend` after a commit has been reported — the reviewer has already validated the replaced object. Corrections are new, additional commits.

Multiple agents share this worktree. Any command whose blast radius is "the tree" rather than "named paths" is out of bounds.

## Final validation

The batch Validator checks completeness, integration, architecture, regressions, checks, and unrelated changes across all scoped commits. A failed gate needs a specific finding and a follow-up on the resulting commit. Continue while an in-scope correction can advance the gate. Record any unresolved gate as blocked. The docs-specialist reports affected paths or that no documentation change is needed. Verify any docs commit contains only those affected paths.
