---
name: audit-multi-phase
description: Execute the multi-phase audit pipeline with auditor/validator subagents, a registry-driven phase set, structural output gates, and bounded retries.
---

# audit-multi-phase

Runs the full multi-agent audit pipeline: select phases, gather base context once,
execute each phase with an `auditor`, then independently validate nontrivial findings
with a `validator`. Migrated from `.kilo/commands/audit/audit-multi-phase.md`; the
original remains unchanged.

## Execution Contract

- **Coordinator:** main agent or tech-lead. Do not implement production code.
- Read `AGENTS.md` for project guidelines. Verification commands are **not** in
  `AGENTS.md`; they are in `.ai/context/commands.md`, whose header names the canonical
  SSOT.
- Before starting, read [the complete workflow](references/workflow.md) in full. It is
  mandatory: preflight, phase loop, structural gates, validation, stalls, retries, and
  the final result.
- **Phase metadata comes from `.codex/audit-phases.md`** (the registry), not from this
  file. The report template is always **`.codex/templates/audit-findings.md`**; override
  any template path named inside a phase task.
- Resolve a phase's `TASK_PATH` spec-first: `.agents/audit-phases/{NN}-{name}.md` when
  that file exists, else the registry `phase_task`. A registry `Phase task` of `—` means
  the phase exists only as a refined spec, so an absent spec is a preflight failure and
  never a reason to invent a definition. Phase task files under `.kilo/` are read-only
  preserved originals: read them, never edit them.
- **A refinement must be committed before an audit run.** The pipeline audits committed
  phase definitions: a spec that exists only in the working tree is not a resolved phase,
  because no `code_ref` can pin it. Ask the user to commit the refinement, then proceed.
- The findings front matter's `severity_taxonomy` resolves to the phase file the auditor
  received as `TASK_PATH`: a refined spec's Severity Taxonomy is authoritative, and that
  file must carry a `## Severity Taxonomy` heading.
- **Concurrency** is the value of `agents.max_concurrent_threads_per_session` in
  `.codex/config.toml`, resolved at run start and never a literal; `.ai/config.json`
  governs the planner, not this skill. Wait for delegated results and resume an existing
  session instead of duplicating it.
- This run introduces no change to source, tests, docs, `.kilo/`, `.agents/`, or `.codex/`,
  and never rewrites a raw findings report. Findings go only under `.ai/audit/`.
  Working-tree changes already present from another skill — an unfinished refinement, for
  example — are pre-existing context: disclose them, never attribute them to this run and
  never revert them.
- If the registry, a phase task, a refined spec, the template, or the validation task is
  missing, run the workflow's Preflight and ask the user how to proceed. Never invent
  phase definitions or silently substitute.
- Static proof is admissible where the phase permits; label evidence type and never
  claim a runtime observation. Treat historical implementation statements as
  hypotheses to verify.
- Preserve partial artifacts. Never report a missing output, blocked approval,
  unverified behavior, or incomplete validation as success.

## Workflow Outline

1. Preflight and phase selection
2. Base context (once)
3. Phase loop: resolve → audit → structural gate → conditional validation → validation structural gate
4. Stalls, interruptions, session resume
5. Retries and stop rules
6. Final integrity check
7. Final result

## Planning handoff

- **Classification:** findings producer — this run emits numbered findings under `.ai/audit/{NN}-{name}/findings.md` and validated findings under `.ai/audit/99-validation/`; it writes no task.
- **Operations:** `RECONCILE` when the findings repair existing planning state, `REPLAN` when they contradict an authored batch, `REVIEW` when the caller wants a read-only judgement.
- **Inputs:** `caller: audit-multi-phase`, the findings with source-qualified ids and the findings report paths, the revision the phases ran at, and the scope.
- **Output:** copy the returned `dispositions`, `dependency_edges` and `graph` into the final result verbatim; a finding is closed only by a returned disposition.
- **Permission barrier:** the run writes only under `.ai/audit/`; source, tests, docs, `.kilo/`, `.agents/` and `.codex/` stay read-only, and planning state changes only under a writing authorisation the caller states.
- **Resume:** a stalled run resumes by `sessionID` from its recorded phase position; the pending operation and its trigger are recorded with the findings.
- A link to the procedure is not evidence that it ran; the child trace and the state delta are.
