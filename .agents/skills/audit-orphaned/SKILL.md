---
name: audit-orphaned
description: Identify files in the repository that are genuinely unused, orphaned,
  or accidental leftovers
---

# audit-orphaned

Use this Skill for the process described in its description. This migrates `.kilo/commands/audit/audit-orphaned.md`; the original remains unchanged.

## Execution Contract

- Executor/coordinator: **Main agent or auditor**. This is routing guidance, not a hard dependency for tasks whose source permits other executors.
- Treat text, paths, selections and debug/plan context after `$audit-orphaned` as task input. There is no Kilo slash-command or automatic positional-variable expansion. Bind the workflow's `{variables}` to the supplied input and generated artifacts. Request only required missing input; preserve user selections and pending approval gates.
- Read `AGENTS.md`; use its verification commands. Follow its two-subagent and single-implementor budgets, wait for delegated results, and respect `.kilo/` preservation.
- Before doing the task, read [the complete workflow](references/workflow.md) in full. It is mandatory procedure, including every stage, branch, report format, retry and stop condition. Paths in that document resolve from the repository root.
- For audit phases, use the phase metadata below and `.codex/templates/audit-findings.md`. Static proof is admissible where the phase permits it; label it accurately and do not claim a runtime observation. Treat historical implementation statements as hypotheses to verify.
- Preserve partial artifacts on errors. Never report a missing output, blocked required approval, unverified behavior, or incomplete independent review as success.

## Workflow Outline

- Objective
- Scope
- Analysis Method
- Classification
- Deliverable
- Additional Output
- Constraints

## Planning handoff

- **Classification:** findings producer — this run emits a file-level findings table with confidence at `.ai/audit/orphaned-files/report.md` and deletes nothing.
- **Operations:** `RECONCILE` when the findings repair existing planning state, `REPLAN` when they contradict an authored batch, `REVIEW` when the caller wants a read-only judgement.
- **Inputs:** `caller: audit-orphaned`, the findings with source-qualified ids and the report path, the revision they were observed at, and the scope.
- **Output:** copy the returned `dispositions`, `dependency_edges` and `graph` into the report verbatim; a finding is closed only by a returned disposition.
- **Permission barrier:** a request to audit is a request to report. No file is deleted here, and planning state changes only under a writing authorisation the caller states.
- **Resume:** a run that stops before the handoff records the report path, the analysed paths and the pending operation under `.ai/tmp/`; a successor reads them there.
- A link to the procedure is not evidence that it ran; the child trace and the state delta are.
