---
name: audit-phases-refinement
description: Keep the audit phase set verified against the current architecture, refine every phase with evidence in waves, then prove set-level coverage and add a phase only where no phase owns a surface.
---

# audit-phases-refinement

Keeps the audit phase set true to the architecture it audits. It refines every selected
phase into an evidence-backed spec under `.agents/audit-phases/` in the legacy phase
format, proves set-level coverage with three independent lenses, and creates a new phase —
with its registry row — only on evidence and user approval. It never runs the audit itself
and never edits `.kilo/`.

## Execution Contract

- **Coordinator: tech-lead.** It delegates all analysis and all writes to `auditor`,
  `researcher`, `docs-specialist`, and `validator`. It writes only
  `RUN/00-run-plan.md`, the registry rows for new phases, and `RUN/run-summary.md`.
- Read `AGENTS.md` for project guidelines. Verification commands are **not** in
  `AGENTS.md`; they are in `.ai/context/commands.md`.
- Before acting, read [the complete workflow](references/workflow.md) in full: stages,
  gates, retry and stop rules. Read
  [artifact templates](references/artifact-templates.md) for the required shape of every
  artifact before briefing a subagent.
- `.codex/audit-phases.md` is the only phase list. Never invent a phase or a selection.
- Refined specs live at the conventional path `.agents/audit-phases/{NN}-{name}.md`;
  refining an existing phase needs no registry change. The tech-lead is the only registry
  writer, and only for a new phase.
- Concurrency is resolved from `.codex/config.toml` by the run plan, which records only the
  configured key and its source, and states no number; no literal budget appears here. Never
  exceed the resolved value, and never more than one agent per phase. A wave is the next
  phases of the confirmed selection, at most the resolved concurrency.
- Write scope: `.agents/audit-phases/**`, the run directory
  `.ai/audit-phases-refinement/{YYYY-MM-DD}-{HHMM}/` (suffixed `-{n}` when that path
  already exists), and the registry. Source, tests, `docs/`, `.kilo/`,
  `.agents/skills/**`, `.codex/templates/**`, and every unassigned artifact are read-only.
- `.kilo/` is preserved untouched.
- A stalled session is resumed by `sessionID`, never duplicated; at most 3 attempts per
  artifact.
- Partial work is `PARTIAL`, never success. Never report a missing output, an unapproved
  new phase, or an incomplete validation as success.

## Workflow Outline

- **S0 Preflight** — verify infrastructure, take the selection, open the run plan. `G0`.
- **S1 Architecture Baseline** — auditor maps surfaces, kinds, and business rules. `G1`.
- **S2.1 Conformance Audit** — auditor snapshots the source and verdicts every block. `G2`.
- **S2.2 Refinement Design** — researcher proposes the final block set. `G3`.
- **S2.3 Apply** — docs-specialist writes the spec and the delta. `G4`.
- **S2.4 Phase Validation** — validator accepts, reworks, or partials the phase. `G5`.
- **S2.5 Wave Close** — cross-phase reference repair, then the user checkpoint. `G6`.
- **S3.1 Coverage Ledger** — auditor merges the baseline amendments and builds the
  ledger. `G7`.
- **S3.2 Coverage Review** — three researchers, lenses `domain`, `operations`, `client`.
  `G8`.
- **S3.3 Consolidation** — validator decides every uncovered surface. `G9`.
- **S3.4 Decision Implementation** — researcher, docs-specialist, and validator implement
  every decision; part of `G10`.
- **S3.5 Set-Level Validation** — validator proves the set clean. `G10`.
- **S4 Final Integrity** — consistency checks and the run summary. `G11`.

## Phase Categories

- **refined** — `00-source.md`, `01-conformance.md`, `02-recommendation.md`, `03-delta.md`,
  `04-validation.md`.
- **extended** — the `extension/` set: `extension/00-source.md`,
  `extension/02-recommendation.md`, `extension/03-delta.md`, `extension/04-validation.md`
  under `RUN/phases/{NN}-{name}/extension/`. One extension pass per phase, never overwriting
  the base set, so a phase refined and then extended holds both sets.
- **created** — `02-recommendation.md`, `03-delta.md`, `04-validation.md`.

## Coverage Entry

`S3` runs only when every content phase `01`–`16` has a spec whose `origin_sha256` equals its
legacy phase task's current hash (a created phase counts as current); otherwise the run ends
`PARTIAL` after `G6`, the coverage step is not run, and a subset run never decides new phases.

## Planning handoff

This skill is **report-only** for planning: its deliverable is refined phase specs, a coverage ledger and a run summary, and it emits no numbered work findings, task or plan. Its writes are confined to `.agents/audit-phases/**`, the phase registry and its run directory.

- **Route:** none. A coverage decision that becomes product work goes to the caller that owns the finding, which then hands it to [plan-tasks](../plan-tasks/SKILL.md) under its own writing authorisation.
- **Inputs that caller passes:** the coverage ledger path, the decision id and the revision.
- **Output consumed verbatim:** the returned `changed_ids` and `dispositions`; a phase spec is not a task.
- **Permission barrier:** the tech-lead writes only the run plan, new registry rows and the run summary; planning state and source stay read-only.
- **Resume:** a stalled session resumes by `sessionID` from the run plan and the run summary, never by duplicating it.
- A link to the procedure is not evidence that it ran; the child trace and the state delta are.
