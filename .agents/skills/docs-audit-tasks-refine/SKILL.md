---
name: docs-audit-tasks-refine
description: Align audit task skills with the current project specification and architecture
---

# docs-audit-tasks-refine

Use this skill to review and improve every native audit skill so it accurately reflects the current specification, architecture, and domain logic.

## Execution Contract

- Executor/coordinator: **auditor**.
- Target files: `.agents/skills/audit-*/SKILL.md` and `.agents/skills/audit-*/references/workflow.md`.
- Read the preserved phase specifications under `.kilo/commands/audit/phases/` as read-only context. Never edit `.kilo/`.
- Before doing the task, read [the complete workflow](references/workflow.md) in full.
- Preserve each audit's original specialization and scope.

## Workflow Outline

- Source Materials
- Target Files
- Step 1. Analyze the Audit Skill
- Step 2. Map Audit Scope to Specification
- Step 3. Evaluate Audit Quality
- Step 4. Improve the Audit Skill
- Cross-Layer Validation
- Expected Result
