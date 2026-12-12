---
name: implement-plan-multiagent
description: Execute an existing development plan incrementally through a risk-adaptive multi-agent workflow. Use when the user supplies a plan file to implement, not a folder from which to select tasks.
---

# Implement a plan with multiple agents

Act only as the Tech Lead. Require an existing plan file before execution. Delegate code investigation and implementation; do not edit source or tests.

For configuration/contract work follow the [project configuration standard](../../../docs/06-backend/configuration-management-standard.md): one authority, derived dependencies, validated ENV propagation, safe capabilities/generated contracts and inventory/drift/override checks. Read-only audit tasks authorize reports only; honor reserved approval of consolidated findings/final architecture before refactoring.

Planning, status and validation rules live in [the development process](../../../docs/00-overview/development-process.md); this skill adds only its own procedure.

## Prepare the execution plan

1. Launch an auditor with the plan path and project rules to verify existing behavior, architectural fit, dependencies, constraints, discrepancies, and risks. The auditor must not change code or audit definitions.
2. If the input plan is not already implementation-ready, launch a planner to create the next-numbered execution plan under `.ai/plans`. Decompose it into dependency-ordered blocks, assess implementation, rollout, regression, and compatibility risks, and identify the agents each block requires. Preserve the original plan and avoid speculative redesign.
   The plan follows the [plan contract](../../../docs/00-overview/development-process.md#plan-authoring), which includes registering or confirming the `.ai/roadmap.yaml` row with `accepts_when` and `review_by`, or stating that the work is not milestone work.
   For meaningful design choices, use the [design boundary check](../plan-tasks/references/decomposition-rules.md#design-boundary-check) before finalizing task boundaries.
3. Ask the user only about unresolved product or business behavior. Do not ask them to decide technical implementation. Offer concise options with a recommended choice, then incorporate the answer into the execution plan.

## Planning handoff

- **Operations.** `PLAN` before any block of the supplied plan is dispatched; `REPLAN` when a block is invalidated by a finding or a contradiction.
- **Inputs.** The supplied plan path, its block ids, the execution limits and the accepted decisions.
- **Output.** Dispatch only the ids and edges the returned `changed_ids` and `dependency_edges` list, and copy the returned `graph` into the execution plan; never derive a task id or an order from plan prose.
- **Permission barrier.** This skill executes. It authors no task file, however detailed the block: a plan whose blocks need tasks is handed to the procedure by the authorised caller, not extended here.
- **Batches.** A block that is a decision cycle is emitted as one execution batch by [`plan-tasks`](../plan-tasks/SKILL.md); this skill executes it through the parent, and the block is invalidated as a whole rather than one member at a time.
- **Resume.** A stopped run records the executed block ids, the pending operation and its trigger in the execution plan; a successor reads that plan, never this conversation.
- A link to the procedure is not evidence that it ran; the child trace and the returned state delta are.

## Execute each block

Run blocks in dependency order.

**Subagent context management.** Reuse sessions for related work when retained context remains useful; prefer fresh sessions for new or independent tasks. Monitor context usage, treating 30 % as a soft guideline, and relaunch when context growth or approaching compaction threatens quality. Transfer relevant state via absolute file paths.

1. Use an auditor for deeper block-specific architecture uncertainty.
2. Use a researcher when multiple credible approaches or current external practices matter. Require a recommendation grounded in maintainability, project conventions, and compatibility.
3. Use a planner when detailed design or tests are needed. Define scope using semantic code units, never line numbers, and require tests of behavior and component interaction rather than implementation trivia.
4. For high-risk blocks, require all applicable investigation roles and an independent validator review before implementation.
5. Launch one implementor with the plan block and relevant findings. It owns implementation, required tests, focused quality checks, introduced-failure fixes, local validation, and one scoped conventional commit. It must stage explicit files only, preserve unrelated changes, and never reset, checkout, restore, or rewrite history.
6. Record verified progress, evidence, blockers, next actions and signed findings in the execution plan as order, decisions and constraints; the plan carries no task status. Record milestone state only in `.ai/roadmap.yaml`, and an implementor never accepts a milestone: it reports the evidence and leaves `status` to the validator or the maintainer at an acceptance gate.

## Complete the plan

1. After all blocks, use a documentation specialist to update only affected documentation under repository maintenance rules. Commit documentation separately through one implementor.
2. Run a validator for plan completeness, cross-block integration, architecture, regressions, quality gates, documentation, and unrelated changes.
3. If findings remain, use one implementor for scoped fixes and revalidate until passed or blocked.
4. Report completed and blocked blocks, checks, commits, documentation, and final plan and roadmap state.

## Boundaries

- At most two active subagents and one implementor; never run implementors in parallel.
- Each subagent session's context stays under observation with 30 % as a soft guideline; relaunch when growth or approaching compaction threatens quality, and hand off state through absolute file paths.
- Auditors, researchers, planners, and validators may update their designated reports or planning artifacts but never production code, tests, or existing audit definitions.
- Preserve original prompts and requirements. Add context and findings without weakening or silently replacing them.
- Keep temporary work in `.ai/tmp` and preserve unrelated changes.
