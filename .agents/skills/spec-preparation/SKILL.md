---
name: spec-preparation
description: Analyze a product request, resolve ambiguities, coordinate research and
  produce a development-ready specification.
---

# spec-preparation

Use this Skill for the process described in its description. This migrates `.kilo/commands/plan/spec-preparation.md`; the original remains unchanged.

## Execution Contract

- Executor/coordinator: **analyst**. This is routing guidance, not a hard dependency for tasks whose source permits other executors.
- Treat text, paths, selections and plan context supplied with this skill as task input. Bind the workflow's `{variables}` to the supplied input and generated artifacts. Request only required missing input; preserve user selections and pending approval gates.
- Read `AGENTS.md` for project rules. Respect the two-subagent and single-implementor budgets (max two parallel subagents, one implementor at a time), wait for delegated results, and preserve `.kilo/`.
- Before doing the task, read [the complete workflow](references/workflow.md) in full. It is mandatory procedure, including every stage, branch, report format, retry and stop condition. Paths in that document resolve from the repository root.
- Preserve partial artifacts on errors. Never report a missing output, blocked required approval, unverified behavior, or incomplete independent review as success.

## Execution Notes

Input is the problem description, decision context, or file path after invocation. Reuse supplied context rather than asking for it again. Use analyst for business synthesis and researcher for every significant technical investigation. Recheck weak research until actionable; unresolved business decisions remain blockers, not assumptions.

## Planning handoff

- **Before approval.** This skill produces an admission request only — the verbatim statement, owner, scope, criteria and sources — and mutates no task, objective or plan.
- **After approval.** It invokes [plan-tasks](../plan-tasks/SKILL.md) as `PLAN`, passing the admission request, the approved specification path and the Product Owner decisions.
- **Output.** Consume the returned `changed_ids`, `documentation_obligations` and `blockers` verbatim; the specification is never re-read as a task list.
- **Permission barrier.** The Product Owner's approval of the specification lifts it. Without that approval the run returns the admission request and stops.
- **Resume.** A stopped run records the pending approval or the pending `PLAN` in the specification's open questions; a successor reads that file.
- A link to the procedure is not evidence that it ran; the child trace and the returned state delta are.

## Workflow Outline

- Step 0. Request the problem context
- Step 1. Summarize goal, scope, constraints, assumptions
- Step 2. Decompose into independent conceptual tasks
- Step 3. Identify gray areas
- Step 4. Ask the Product Owner only business questions
- Step 5. Create Researcher tasks for every significant investigation
- Step 6. Review research until actionable
- Step 7. Produce and save the analytical specification
