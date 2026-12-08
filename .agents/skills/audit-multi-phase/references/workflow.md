# Multi-Agent Audit Pipeline — Mandatory Procedure

This is the complete procedure. Follow every gate. The coordinator never reads
production code, full documentation, agent roles, or templates; it sends paths.
Paths resolve from the repository root.

## Definitions

- `REGISTRY` = `.codex/audit-phases.md`
- `TEMPLATE` = `.codex/templates/audit-findings.md`
- For a phase `{NN}-{name}`:
  - `TASK_PATH` = `.agents/audit-phases/{NN}-{name}.md` if that file exists on disk, else the
    registry `phase_task`. A registry `Phase task` of `—` means the phase exists only as a
    committed refined spec; an absent spec is then a missing `TASK_PATH`, never a fallback.
  - `OUTPUT_PATH` = `.ai/audit/{NN}-{name}/findings.md`
  - `VALIDATION_PATH` = `.ai/audit/99-validation/{NN}-{name}-validated-findings.md`
- `VALIDATION_TASK` = the registry `99-validate` `phase_task`, with no spec lookup. Phase `99`
  is adjudication and is never refined.
- **Read-only set:** source, tests, docs, `.kilo/`, `.agents/`, `.codex/`, and every raw
  findings report. Never modify them. New output goes only under `.ai/audit/`.
- **Budget:** `agents.max_concurrent_threads_per_session` in `.codex/config.toml`, resolved
  once at preflight and enforced for the run. `.ai/config.json` governs the planner, not this
  skill. Prefer one auditor plus one validator in flight; track slots explicitly and never
  exceed the resolved value.

## 1. Preflight (before any delegation)

1.1 Read `AGENTS.md` for project guidelines. Do not assume it contains commands.

1.2 Read `.ai/context/commands.md`; its header names the canonical SSOT. Use the
verification commands listed there.

1.3 List the `docs/` structure (top-level folders plus `SPEC.md` and `README.md`).

1.4 Read the concurrency value from `.codex/config.toml`.

1.5 Verify each required artifact exists and is readable:
- `REGISTRY`
- `TEMPLATE`
- `VALIDATION_TASK`
- every phase `TASK_PATH` for the phases that may be selected

1.6 Verify each resolved spec is committed (`git ls-files --error-unmatch`). A refined spec
that exists only in the working tree is not a resolved phase definition: ask the user to
commit the refinement before selection. A `—` registry row whose spec is absent fails
preflight; never substitute the legacy task for it.

1.7 If a required artifact is missing or unreadable, do **not** invent phases and do
not proceed as if it were present. Present the missing item(s), the available phase
definitions, and ask the user to choose:
- (a) proceed with the available phase task files (read-only fallback), where a `—` row is
  not involved;
- (b) stop and repair the infrastructure first;
- (c) run only the subset that is fully resolvable.

Record the chosen path as an infrastructure deviation in the final result.

1.8 Read the content phases from `REGISTRY` (exclude `# 99`). Present a numbered table:

| # | Phase | Title | Task |
|---|-------|-------|------|

State per row whether the task is a refined spec or the legacy phase task.

1.9 Ask the user for `all` or comma-separated phase numbers and wait. Use a selection
already supplied by the user. Record `SELECTED_PHASES` in the confirmed order. Do not
fill numbering gaps and do not renumber.

## 2. Base Context (once)

Set:
- `BASE_CONTEXT` = a compact summary of the project stack, the verification commands
  from `.ai/context/commands.md`, the `docs/` structure, and the `AGENTS.md` rules.
- `REPORT_TEMPLATE_PATH` = `TEMPLATE`.

Do not read production code or full documentation here; send paths to subagents.

## 3. Phase Loop (selection order)

Respect the resolved concurrency budget. Prefer one auditor plus one validator
concurrently; never exceed the resolved value. Track which slot each delegation occupies.

### 3.1 Resolve metadata

Resolve `{NN}`, `{name}`, `{TASK_PATH}`, `{OUTPUT_PATH}`, and `{VALIDATION_PATH}` per
Definitions. Confirm `TASK_PATH` exists and is committed; if not, apply Preflight step 1.7
for that phase.

### 3.2 Delegate the auditor

Use the host's native delegation tool with the `auditor` role. Send this task verbatim
with resolved values:

```text
Read and execute the phase task: {TASK_PATH}
Write findings to: {OUTPUT_PATH}
Report template: {REPORT_TEMPLATE_PATH}
Base context: {BASE_CONTEXT}
problems_only = TRUE
The phase file you read is authoritative for the block list, the Severity Taxonomy, the
finding-ID prefix, and the Report Output; set severity_taxonomy in the report front matter
to {TASK_PATH}#severity-taxonomy.
Important: Never change any code files. Do not edit .kilo, .agents, .codex, or any report other than {OUTPUT_PATH}.
```

If the phase task names a different template path, ignore it: `REPORT_TEMPLATE_PATH` is
authoritative.

### 3.3 Structural gate on the auditor output

Do not accept "exists and non-empty" alone. Verify:
- the file exists and is non-empty;
- front matter carries `phase`, `phase_name`, `id_prefix`, `mode`, `report_status`,
  `severity_taxonomy`, and `code_ref`;
- `severity_taxonomy` resolves to `{TASK_PATH}`, and that file carries a
  `## Severity Taxonomy` heading;
- every `Zone` value quotes a block title that exists in `{TASK_PATH}`;
- the required sections exist (Summary, Scope, Distribution, Findings, and the
  template's closing sections/appendices);
- the Findings section contains all findings and the Distribution totals match the
  finding rows;
- every finding has an ID, severity, anchor, and evidence label.

On failure:
- **missing/empty** → one retry in the same session (resume it);
- **present but incomplete/truncated** → one same-session completion request; if still
  incomplete, one fresh-session retry; if still incomplete, stop the phase and escalate
  (phase, attempts, output state).

Never proceed as if the phase succeeded.

### 3.4 Validation gate

Validate when the findings are nontrivial and touch a significant code or architecture
surface. Default rule:
- validate if any finding is `CRITICAL` or `HIGH`;
- validate architectural `MEDIUM` (contracts, ownership, data model, auth, lifecycle,
  cross-phase seam);
- otherwise record `skipped` with the reason.

The coordinator may validate all phases when the user asks, but the default must never
silently skip a `CRITICAL` or `HIGH`.

### 3.5 Delegate the validator

Use the host's native delegation tool with the `validator` role. Send this task verbatim
with resolved values:

```text
Read and execute the validation task: {VALIDATION_TASK}
Validate findings at: {OUTPUT_PATH}
Phase task: {TASK_PATH}
Write the validation report to: {VALIDATION_PATH}
Report template: {REPORT_TEMPLATE_PATH}
Base context: {BASE_CONTEXT}
problems_only = TRUE
The authoritative block list, Severity Taxonomy, finding-ID prefix, and Report Output are in
{TASK_PATH}; the findings-template and phase-99 seam checks depend on it, so check every Zone,
anchor, and block reference against that file and never against memory of a legacy task.
Important: Never change any code files. Do not edit or delete the raw findings report or any report other than {VALIDATION_PATH}.
```

Preserve every audited finding ID and record a disposition for every finding. Rejected,
merged, re-typed, and re-graded findings remain visible in the disposition record;
rejected findings are excluded from the merged actionable set.

### 3.6 Structural gate on the validation output

Do not accept "exists and non-empty" alone. Verify `VALIDATION_PATH`:
- front matter identifies the audited phase and `executor: validator`;
- a disposition for **every** audited finding ID;
- every block and Zone the report cites exists in `{TASK_PATH}`;
- per-finding sections, distribution, cross-finding/roadmap/rollout/fixes, and
  appendices as the template requires;
- the raw report was not edited.

Apply the same missing/empty/incomplete retry and escalation rules as step 3.3.

## 4. Stalls, Interruptions, Session Resume

- If a delegated session is interrupted, resume it by `sessionID`; do not launch a
  duplicate.
- A session is **stalled** when it reports no completion and shows no growth in its
  target output across two checks separated by another completed delegated result, or
  it exceeds a reasonable wall-clock bound (auditor ~20 min, validator ~30 min).
- On a stall: (a) send a same-session completion request; (b) if there is no progress,
  treat the attempt as failed and start one fresh-session retry; (c) if that fails,
  escalate.
- Do not busy-poll. Use completion notifications and a bounded number of explicit
  output checks.
- Re-verify any late write from a resumed or stalled session against the structural
  gate before acceptance. If it diverges from an already accepted artifact, prefer the
  structurally complete version and record the divergence.

## 5. Retry and Stop Rules

- Per phase: at most **three attempts** (original + two retries).
- Missing/empty output: one same-session retry, then escalate.
- Incomplete output: one completion request, then at most one fresh-session retry,
  then escalate.
- Keep completed artifacts and never delete another phase's output.
- Partial completion is reported as `PARTIAL`, never as success.
- Missing delegation is a blocker for independent validation: disclose it and never
  label a same-agent check independent.

## 6. Final Integrity Check

Before the final result:
1. Every selected phase has a raw report; every validated phase has a complete
   validation report.
2. Re-read any artifact that changed after acceptance and re-run the structural gate.
3. Confirm **this run** introduced no change to source, tests, docs, `.kilo/`, `.agents/`,
   or `.codex/` (`git status` plus content diffs; line-ending-only changes are not content
   changes). Changes that predate the run — another skill's refinement, for example — are
   disclosed as pre-existing context and are not counted against this run.
4. Compute counts from the **validated** dispositions: apply re-grades, keep rejected,
   merged, and re-typed findings visible, and distinguish total dispositioned from
   unique actionable.

## 7. Final Result

```text
AUDIT COMPLETE (or PARTIAL if any required phase failed)
Phases completed: {completed}/{selected}
Validated findings: {total dispositioned} ({unique actionable} unique actionable)
CRITICAL: {n}
HIGH: {n}
MEDIUM: {n}
LOW: {n}
```

Include:
- raw and validated report paths, and per phase whether the task was a refined spec or the
  legacy phase task;
- skipped validations with reasons;
- rejected, merged, re-typed, and re-graded dispositions;
- retries and stalls;
- any blocked phase or infrastructure deviation;
- pre-existing working-tree changes from another skill, disclosed as context;
- the evidence limits the reports record.

Count only completed and validated work.
