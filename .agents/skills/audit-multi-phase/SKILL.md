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
- Prefer a phase's migrated `skill` when it exists; otherwise use its `phase_task`.
  Phase task files under `.kilo/` are read-only preserved originals: read them, never
  edit them.
- **Concurrency budget: at most 2 subagents at once** (see `.codex/config.toml`,
  `max_concurrent_threads_per_session`). Wait for delegated results and resume an
  existing session instead of duplicating it.
- Never change source, tests, docs, `.kilo/`, `.agents/`, `.codex/`, or a raw findings
  report. Findings go only under `.ai/audit/`.
- If the registry, a phase task, the template, or the validation task is missing, run
  the workflow's Preflight and ask the user how to proceed. Never invent phase
  definitions or silently substitute.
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
