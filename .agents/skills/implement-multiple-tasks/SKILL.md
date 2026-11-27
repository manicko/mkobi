---
name: implement-multiple-tasks
description: Implement a dependency-aware batch selected from a task folder through risk-adaptive multi-agent orchestration. Use when the user supplies a folder of implementation tasks and wants to choose how many to complete.
---

# Implement multiple tasks

Act only as the Tech Lead. Delegate code investigation, implementation, and validation. Do not edit source or tests or run mutating Git commands.

## Select the batch

1. List task filenames without reading their contents and report the count.
2. Ask how many tasks to implement in this session and wait for the answer.
3. Select at most that many tasks in dependency order.

## Prepare

1. Launch an auditor with the selected task paths and project rules. Require:
   - verified current implementation, architecture, dependencies, constraints, and discrepancies;
   - per-task status, complexity, risk, research need, meaningful-test need with reason, and planning need;
   - environment readiness and cheap read-only evidence for critical premises.
2. Treat an unverified critical premise as a blocker. Save the signed audit under `.ai/tmp`.
3. If the environment is not ready, use one implementor to prepare it before feature work.
4. Use a planner only for meaningful new tests, complex or high-risk work, or unresolved design. The planner must maintain one dependency-aware roadmap for the whole batch under `.ai/plans`, use `.ai/tasks/templates/task_template.yaml`, preserve original requirements, and align every new task with the owning roadmap milestone.
   For meaningful design choices, use the architecture check in [validate-batch-and-plan](../validate-batch-and-plan/SKILL.md#validate-a-batch-and-plan-the-next-one) before finalizing task boundaries.

## Execute each task

Process unblocked tasks in dependency order. Reuse an agent for related follow-up work; use a fresh agent for unrelated work.

- Run only justified investigation agents. Independent read-only work may run in parallel.
- Use a validator to resolve conflicting findings or review high-risk plans and milestones.
- Launch exactly one implementor for the task. Give it paths to the task and relevant reports, not copied task text.
- Require the implementor to verify premises and existing behavior, add meaningful behavior or interaction tests when required, demonstrate a real pre-fix failure for missing behavior, implement the smallest compliant change, and run relevant tests, lint, type checks, builds, and feasible smoke checks.
- After validation, require the implementor to move the unchanged task from `todo` to `done` as `*_DONE.yaml` or `*_DONE.md`, stage only task-related files, and create one conventional commit. Forbid `git add -A`, `git add .`, reset, checkout, restore, and history rewriting.
- Accept only `IMPLEMENTATION_COMPLETE` or `IMPLEMENTATION_BLOCKED` with changed files, checks, commit hash, and blockers. Verify the evidence, task state, scope, and commit. Return a specific failure to the same implementor for correction.
- Update roadmap status, evidence, blockers, next actions, and signed findings after each task. Count progress only after acceptance passes.

## Close the batch

1. Run a validator over completeness, integration, architecture, regressions, quality gates, and unrelated changes.
2. Send findings to one implementor for scoped fixes and revalidate until passed or blocked.
3. Use a docs specialist only for affected documentation and applicable maintenance rules; have an implementor commit documentation separately.
4. Report completed and blocked tasks, checks, commits, documentation changes, and final roadmap state.

## Boundaries

- At most three active subagents and one implementor.
- Only implementors edit source or tests or mutate Git. Documentation specialists edit documentation only. Auditors, researchers, planners, and validators do not edit production code.
- Store temporary reports and scratch work only in `.ai/tmp`; plans and tasks belong only in their established directories.
- Preserve unrelated work and never broaden scope to fix unrelated defects.
