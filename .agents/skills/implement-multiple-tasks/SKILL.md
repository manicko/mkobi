---
name: implement-multiple-tasks
description: Execute a bounded, dependency-ordered batch of implementation tasks from a mkobi task folder using a Tech Lead and specialist agents. Use when asked to implement multiple existing task files from a folder. Skip for a single task, planning or review alone, or requests to author tasks or edit this skill.
---

# Implement multiple tasks

Act as Tech Lead. Delegate code investigation, implementation, and validation. Keep at most three active subagents and one Implementor. Follow the [agent and verification contracts](references/contracts.md).

Planning, status and validation rules live in [the development process](../../../docs/00-overview/development-process.md); this skill adds only its own procedure.

**Subagent context management.** Reuse sessions for related work when retained context remains useful; prefer fresh sessions for new or independent tasks. Monitor context usage, treating 30 % as a soft guideline, and relaunch when context growth or approaching compaction threatens quality. Transfer relevant state via absolute file paths.

1. **Select.** Count regular `.yaml` and `.md` task files directly in the user-provided `todo/` folder by filename only. Report the count. For a nonempty folder ask “How many tasks should I implement this session?” and wait for a nonnegative integer. Stop for an empty folder or zero. After confirmation, have the Auditor resolve dependencies from candidate paths and propose a batch no larger than the count. Select in dependency order with prerequisites verified complete or included ahead of dependents. Flag missing or cyclic dependencies and continue independent tasks within the approved batch.
2. **Audit.** Require the signed audit in the contracts before feature work. Treat a false or unverified critical premise as a blocker. If the environment is unready, use an Implementor to prepare it within scope and require fresh readiness evidence. If a blocker survives or required roles or permissions are unavailable, skip affected work and report the blocker.
3. **Plan when warranted.** Use a Planner only for meaningful new tests, complex or high-risk work, or unresolved design. Require one plan under `.ai/plans/` for the whole selected batch; it carries order, decisions and constraints only. The plan follows the [plan contract](../../../docs/00-overview/development-process.md#plan-authoring); it carries no status column, and its milestone row exists before dispatch. Use only justified additional read-only investigations, in parallel within the cap. Use a Validator to resolve conflicting recommendations or review high-risk plans. Make the final decision as Tech Lead.
4. **Implement serially.** Pass each unblocked task through the pre-handoff gate, then send it to one Implementor with its absolute path and relevant report paths. Verify the return against the task acceptance gates. Send specific failures to the same Implementor for correction before accepting the task or releasing dependents. Write no task or milestone status: milestone `status` is read from and written to `.ai/roadmap.yaml` only at a gate, acceptance is not the Implementor's action, and progress, decisions and signed findings belong in the batch plan and `.ai/tmp`. Add a Validator checkpoint after critical or high-risk work when warranted.
5. **Close.** After task attempts, run the batch Validator. Route findings to one Implementor for scoped fixes and commits, then revalidate until passed or concretely blocked. Run the docs-specialist to identify and update affected documentation and have an Implementor commit those changes separately. Verify the docs scope and commit. Report completed and blocked tasks, check results and checks not run, commits, documentation changes, and final roadmap status when present. End when all gates pass or every remaining item has a specific blocker. In an execution batch a member may close `done` on its own evidence, but the parent closes only through integrated acceptance by an independent Validator, and a member's `done` releases nothing outside the batch ([Execution batches](../../../docs/00-overview/development-process.md#execution-batches); the helper's refusals are named in [the contracts](references/contracts.md#batch-closure)).

## Planning handoff

- **Operations.** `PLAN` when the selected batch has no task files to execute; `EXTEND` when it needs work the selected files do not cover.
- **Inputs.** The task folder path, the selected task ids, the batch plan path and the accepted decisions.
- **Output.** Dispatch only the ids and edges the returned `changed_ids` and `dependency_edges` list, and embed the returned `graph` in the batch plan; never derive a task id from plan prose.
- **Permission barrier.** This skill executes existing task files and authors none. A missing or unauthorised batch is reported as a blocked selection, never filled by a task this skill writes.
- **Resume.** A stopped batch records the pending operation, its target and its trigger in the batch plan; a successor re-reads the folder and that plan, never this conversation.
- A link to the procedure is not evidence that it ran; the child trace and the returned state delta are.

## Batch coordination

A selected set may be one execution batch. The contract is [Execution batches](../../../docs/00-overview/development-process.md#execution-batches); this section states only what the Tech Lead does with it.

Its parent is the only entry point: a request that names a member resolves to the parent (`resolve_entry`), the parent is the dispatched unit, and it enters `in-progress` when execution starts rather than when it becomes eligible. The Tech Lead attaches the parent's `batch_context` to every member dispatch, so each subagent receives the objectives, the integrated acceptance, the constraints, the findings, the decisions and the expected evidence once, from one home.

Members run one at a time, in the order their sibling `depends_on` edges give, and a member is never selected or reported as an independent task. Global readiness (`global_readiness`) answers whether the entry may be dispatched; internal readiness (`internal_readiness`) answers which sibling may start inside a batch that already started. Those are different questions: a parent may be externally blocked while its members are internally ready, and a `pending` parent has no internally ready work. Both answers come from `planning_graph` and are never re-derived here.

When two members' findings conflict, the Tech Lead reconciles the conflict before any dependent member is dispatched, records the resolution in the parent's `batch_context.decisions`, and carries it in the next brief. A dependent never runs against the unresolved version, and a conflict is never settled by letting one member proceed and repairing the consequence afterwards.

An interrupted run resumes from the durable record — the parent's `batch_context.updates` sequence and the members' `status` — never from memory or a previous conversation.

The Tech Lead never edits source or tests or runs Git mutations. Preserve unrelated work and original task requirements. Keep scratch and intermediate reports in `.ai/tmp`.

Configuration/contract tasks follow the [project configuration standard](../../../docs/06-backend/configuration-management-standard.md). Verify authoritative settings, derived values, service propagation, safe capabilities/generated contracts, inventory/docs and override checks. Do not invent competing policy constants or expose secrets. A read-only audit authorizes reports only; respect any user-reserved final architecture approval before implementation.

For failing-before evidence, revert a file only in an isolated worktree or through a path-scoped `git stash push -- <paths>` immediately followed by `git stash pop`; never check a path out, never stash the whole tree, never amend a reported commit. See [temporary reverts](references/contracts.md#temporary-reverts-for-failing-before-evidence). For maintainer tests, see [evaluation scenarios](references/evaluation.md).
