---
name: audit-refine
description: Execute full multi-agent audit pipeline using orchestrator coordination,
  executor subagents, and validator subagents with retry logic
---

# audit-refine

Use this Skill for the process described in its description. This migrates `.kilo/commands/audit/audit-refine.md`; the original remains unchanged.

## Execution Contract

- Executor/coordinator: **Main agent or tech-lead**. This is routing guidance, not a hard dependency for tasks whose source permits other executors.
- Treat text, paths, selections and debug/plan context after `$audit-refine` as task input. There is no Kilo slash-command or automatic positional-variable expansion. Bind the workflow's `{variables}` to the supplied input and generated artifacts. Request only required missing input; preserve user selections and pending approval gates.
- Read `AGENTS.md`; use its verification commands. Follow its two-subagent and single-implementor budgets, wait for delegated results, and respect `.kilo/` preservation.
- Before doing the task, read [the complete workflow](references/workflow.md) in full. It is mandatory procedure, including every stage, branch, report format, retry and stop condition. Paths in that document resolve from the repository root.
- For audit phases, use the phase metadata below and `.codex/templates/audit-findings.md`. Static proof is admissible where the phase permits it; label it accurately and do not claim a runtime observation. Treat historical implementation statements as hypotheses to verify.
- Preserve partial artifacts on errors. Never report a missing output, blocked required approval, unverified behavior, or incomplete independent review as success.

## Codex Adaptation

Process each existing validated report, preserve structure and link research to each affected finding. Do not rerun technical investigations unnecessarily. Use native researcher delegation and wait for its result. Preserve unresolved findings explicitly.

## Workflow Outline

- Workflow
- Gather Base Layer Context (once)
- For each {file_path} in {AUDIT_FILES}
- Output Rules
- Completion

## Planning handoff

This skill is **report-only**: it refines recommendations inside existing validated reports under `.ai/audit/99-validation/` and produces no new numbered finding set, no task and no plan.

- **Route:** the refined findings keep their ids; a caller that wants them turned into work hands them to [plan-tasks](../plan-tasks/SKILL.md) under its own writing authorisation.
- **Inputs that caller passes:** the report paths, the finding ids left unresolved and the revision.
- **Output consumed verbatim:** the returned `dispositions`; a clarified recommendation in the report is not a disposition.
- **Permission barrier:** the run edits only the audit files it was given and never touches planning state.
- **Resume:** an interrupted run leaves the processed-file list and the remaining files in its summary; a successor resumes from there.
- A link to the procedure is not evidence that it ran; the child trace and the state delta are.
