---
name: audit-tests-failures
description: Analyze failing tests, determine whether failures indicate outdated tests
  or real implementation defects, and produce an actionable remediation plan
---

# audit-tests-failures

Use this Skill for the process described in its description. This migrates `.kilo/commands/audit/tests/audit-tests-failures.md`; the original remains unchanged.

## Execution Contract

- Executor/coordinator: **tech-lead**. This is routing guidance, not a hard dependency for tasks whose source permits other executors.
- Treat text, paths, selections and debug/plan context after `$audit-tests-failures` as task input. There is no Kilo slash-command or automatic positional-variable expansion. Bind the workflow's `{variables}` to the supplied input and generated artifacts. Request only required missing input; preserve user selections and pending approval gates.
- Read `AGENTS.md`; use its verification commands. Follow its two-subagent and single-implementor budgets, wait for delegated results, and respect `.kilo/` preservation.
- Before doing the task, read [the complete workflow](references/workflow.md) in full. It is mandatory procedure, including every stage, branch, report format, retry and stop condition. Paths in that document resolve from the repository root.
- For audit phases, use the phase metadata below and `.codex/templates/audit-findings.md`. Static proof is admissible where the phase permits it; label it accurately and do not claim a runtime observation. Treat historical implementation statements as hypotheses to verify.
- Preserve partial artifacts on errors. Never report a missing output, blocked required approval, unverified behavior, or incomplete independent review as success.

## Workflow Outline

- Goal
- Step 1. Analyze the Failing Tests
- Step 2. Investigate Root Causes
- Step 3. Classify the Failures
- Step 4. Create the Remediation Plan

## Planning handoff

- **Classification:** findings producer — this run emits numbered failure findings and a remediation plan under `.ai/plans/`; it writes no task and edits no test.
- **Operations:** `RECONCILE` when the findings repair existing planning state, `REPLAN` when they contradict an authored batch, `REVIEW` when the caller wants a read-only judgement.
- **Inputs:** `caller: audit-tests-failures`, the findings with source-qualified ids and the report path, the revision the failures were observed at, and the scope.
- **Output:** copy the returned `dispositions`, `dependency_edges` and `graph` into the report verbatim; a finding is closed only by a returned disposition.
- **Permission barrier:** a request to audit is a request to report. Planning state changes only when the caller states a writing authorisation; a read-only request returns the report and a durable handoff.
- **Resume:** a run that stops before the handoff records the report path, the failing revision and the pending operation under `.ai/tmp/`; a successor reads them there.
- A link to the procedure is not evidence that it ran; the child trace and the state delta are.
