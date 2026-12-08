# Refinement Artifact Templates

One accepted shape per artifact. A gate passes only when every required element is present and
consistent with the artifacts it cites; a missing element is a failed attempt, not a warning.
Each section names its gate, and every `Gate checks` set below belongs to exactly that gate in
[the workflow](workflow.md) — no artifact may add a check the gate map does not run. Each
`Gate checks` set here is the complete mechanical definition of its gate, and the workflow's
one-sentence gate condition is the outcome that set decides. `problems only` governs the
audit-style artifacts (conformance, recommendation, validation, ledger, lenses, consolidation,
set validation): a passing check is never listed.

- `RUN` = `.ai/audit-phases-refinement/{YYYY-MM-DD}-{HHMM}/`. On collision the directory
  appends `-{n}` in creation order and the run id carries the same suffix.
- Specs live at `.agents/audit-phases/{NN}-{name}.md`. The legacy tasks under
  `.kilo/commands/audit/phases/` are read-only provenance and are never written.
- A phase's artifact set follows its category:

  | category | artifacts |
  |----------|-----------|
  | refined | `00-source.md`, `01-conformance.md`, `02-recommendation.md`, `03-delta.md`, `04-validation.md` |
  | extended | `extension/00-source.md`, `extension/02-recommendation.md`, `extension/03-delta.md`, `extension/04-validation.md` |
  | created | `02-recommendation.md`, `03-delta.md`, `04-validation.md` |

  The extension set lives at `RUN/phases/{NN}-{name}/extension/`, keyed by decision pass, and
  never overwrites the base set. Every `extend` decision targeting one phase is implemented in
  one extension pass, so a phase refined in this run and then extended holds both sets: the
  refined artifacts at the phase directory and the extension artifacts beneath `extension/`.

- An artifact is amended only by the agent that writes it. The writer table lives in the
  workflow; it is not repeated here.

## `RUN/00-run-plan.md` — G0

```markdown
# Refinement Run Plan

Run id: {YYYY-MM-DD}-{HHMM}
Run directory: `.ai/audit-phases-refinement/{run id}/`
Spec directory: `.agents/audit-phases/`

## Concurrency

The cap on subagents in flight is `agents.max_concurrent_threads_per_session`, resolved at run
start from `.codex/config.toml`. That key is cited here and nowhere else; this skill sets no
budget of its own and records no number, and `.ai/config.json` governs the planner, not this
skill.

## Selection (confirmed order)

| order | phase | source path | sha256 | origin_sha256 drift |
|-------|-------|-------------|--------|---------------------|
| 1 | {NN}-{name} | {resolved phase source} | {64 hex} | {current \| drifted — re-based to the task \| no spec} |

## Selection Amendments

| date | checkpoint | change | reason |
|------|------------|--------|--------|
| {date} | {G0 \| G6} | {phase added, dropped, or order changed} | {the user's reason} |

## Checkpoints

| gate | date | user answer |
|------|------|-------------|
| G0 | {date} | {selection answer} |
| G6 | {date} | {continue, adjust, or stop} |
| G10 | {date} | {decision on the new-phase set, or `not required`} |

## Protected Paths

| path | rule |
|------|------|
| `.kilo/` | read-only provenance, never edited |
| `.agents/skills/**` | read-only, including this skill's own files |
| `.codex/templates/**` | read-only |
| `REGISTRY` | read-only except the tech-lead's own new-phase rows |

## Infrastructure Deviations

- {none, or the deviation and its effect on the run}

## Waves

| wave | phases | accepted |
|------|--------|----------|
| 1 | {NN}, {NN} | {NN accepted} or {NN accepted, NN partial — {name}} |
```

Gate checks (G0):
- the run id equals the run directory name, matches `{YYYY-MM-DD}-{HHMM}` plus the optional
  collision suffix, and the suffix appears in both;
- the selection is in the order the user confirmed, with no gap filled and no phase
  renumbered;
- every source path is the refined spec when one exists and is not stale, and the phase task
  otherwise, exists on disk, and its `sha256` matches the file;
- every phase records its `origin_sha256` drift result against that phase task's current hash,
  and a `drifted` phase is recorded as stale, which makes its phase task its source path, so a
  drifted phase's `sha256` is the task's hash;
- the spec directory reads `.agents/audit-phases/`;
- the concurrency section names `agents.max_concurrent_threads_per_session` in
  `.codex/config.toml` as its only source and states no value, literal or echoed; no
  skill-local budget appears;
- the protected paths include `.kilo/` and `.agents/skills/**`;
- `Selection Amendments` is present even when it states `None.`, and every row names the
  checkpoint that authorised the change;
- `Checkpoints` is present, the `G0` row records the selection answer, and every later row is
  appended when its gate is reached;
- the deviations section is present even when it says none;
- the waves section lists every wave started and every accepted phase exactly once, and each
  `accepted` cell reads `{NN accepted}` or `{NN accepted, NN partial — {name}}` — `REWORK`
  never appears there, because a reworked phase is not accepted.

## `RUN/00-architecture-baseline.md` — G1

```markdown
# Architecture Baseline

## System Shape

{one paragraph: runtime processes, tiers, storage, and the product boundary they serve}

## Surfaces

### {kind}

| id | surface | rule or behaviour | evidence anchor |
|----|---------|-------------------|-----------------|
| S-{nn} | {surface name} | {the rule it enforces or the behaviour it exposes} | `{path}::{symbol}` |

## Contracts and Boundaries

- {contract} — {parties it binds} — `{path}::{symbol}`

## Data Flows

- {flow}: {source} → {transform} → {sink} — `{path}::{symbol}`

## Limits

- {area this run does not verify, and why}
```

Kinds are named by the auditor from the architecture itself. `business-rule` is always one of
them: the product rules that only behaviour can establish — pricing, eligibility, ordering,
idempotency, retention, disclosure. Other kinds typically include `runtime`, `api`, `data`,
`configuration`, and `client`.

Gate checks (G1):
- ids are unique and sequential, because the ledger and every block→surface table cite them;
- every surface sits under a `### {kind}` heading, no kind group is empty, and `business-rule`
  is present with at least one surface whose row names the rule it enforces;
- every surface row, contract, and flow carries a `path::symbol` anchor;
- no count or surface is carried over from prose unverified; each row is checked against the
  code;
- `Limits` names every area the run does not verify, or states `None.` explicitly.

After `G1` the file is append-only: amendments merge at `S3.1`, and no id is ever renumbered or
rewritten.

## `RUN/phases/{NN}-{name}/00-source.md` — G2

```text
RUN/phases/{NN}-{name}/00-source.md            # byte-for-byte copy of the resolved phase source
RUN/phases/{NN}-{name}/extension/00-source.md  # byte-for-byte copy of the destination spec
```

- The base set copies the phase source: the previously refined spec when one exists and is not
  stale, else the phase task. The extension set copies the destination spec —
  `.agents/audit-phases/{NN}-{name}.md` as it stood before the extension pass — and records
  that path and its `sha256` at snapshot time in the extension recommendation's `source` and
  `source_sha256`, because no conformance artifact exists for an extension.
- Taken before Apply and never after it. A source that changes after the snapshot is a new
  run, never a patched snapshot.
- It carries no front matter, header, added newline, or reformatting: any added byte breaks
  equality, so the path and its `sha256` are recorded in the artifacts that cite it — the run
  plan's `sha256`, the conformance front matter, the recommendation front matter, and the
  applied spec's `derived_from` / `derived_from_sha256`.
- Never amended. A refined or extended phase has one; a created phase has none. `S2.1` runs
  only for a refined phase, so an extension's snapshot is verified by `G3` (the
  recommendation's `source_sha256`) and `G5` (`Source compared`).

Gate checks (G2):
- `00-source.md` exists for the phase under this gate when that phase is refined, and for no
  created phase; an extended phase's snapshot is `extension/00-source.md`, verified at `G3`;
- it is byte-identical to the file it copies — the resolved phase source for the base set, the
  destination spec for `extension/00-source.md` — so the hash on disk equals the hash recorded
  for it: the run plan's `sha256` and the `01-conformance.md` `source_sha256` for a refined
  phase, the extension recommendation's `source_sha256` for an extension;
- the snapshot predates that phase's `03-delta.md` and shows no later edit.

## `RUN/phases/{NN}-{name}/01-conformance.md` — G2

Refined phases only; a created phase and an extended phase start at the recommendation — under
`extension/` for an extension.

```markdown
---
phase: {NN}
phase_name: {name}
source_path: {resolved phase source}
source_sha256: {64 hex}
verdict_counts: {KEEP: 0, REWRITE: 0, MERGE: 0, SPLIT: 0, REMOVE: 0}
---

# Conformance Audit — {NN}-{name}

## Architecture Context

{only the baseline surfaces and flows this phase touches, cited by id}

## Block Verdicts

| block | title | verdict | surface | evidence anchor | behavioural evidence | reason |
|-------|-------|---------|---------|-----------------|----------------------|--------|
| b{n} | {title} | {KEEP \| REWRITE \| MERGE \| SPLIT \| REMOVE} | S-{nn}, or `—` for a `REMOVE` whose surface is gone | `{anchor}` | {the behaviour an auditor must observe to answer this block} | {why} |

## Business-Rule Coverage

| surface | rule | covered by | status |
|---------|------|------------|--------|
| S-{nn} | {rule} | {b{n} or `—`} | {covered \| deferred to {NN} b{n}} |

## Block → Surface

| block | surface |
|-------|---------|
| b{n} | S-{nn}, or `—` for the block whose surface is gone |

## ADD

| proposed block | surface | evidence anchor | why no existing block covers it |
|----------------|---------|-----------------|--------------------------------|
| {title} | S-{nn} | `{anchor}` | {reason} |

## DEFER

| item | owner phase | owner block | reason |
|------|-------------|-------------|--------|
| {item} | {NN} | b{n} | {why it belongs there} |

## Baseline Amendments

| surface id | kind | name | evidence anchor | rule or behaviour | why the baseline lacks it |
|------------|------|------|-----------------|-------------------|---------------------------|
| S-{nn} | {kind} | {name} | `{anchor}` | {rule} | {reason} |

## Scope-Boundary Drift

- {claim in the scope paragraph} — {what the architecture shows now} — `{anchor}`

## Problems

1. {concrete problem, tied to a verdict row}
```

The verdict column carries block verdicts only; `ADD` and `DEFER` are surface-level tables.
`verdict_counts` counts the verdict column exactly. Two quality criteria drive `REWRITE`: the
block's question can be answered from a declaration or a docstring rather than from behaviour,
and the block checks a mechanism without the product rule that mechanism serves. `REMOVE`
applies when the surface is gone or the check is obsoleted by the same two tests.
`Baseline Amendments` proposes rows; it never edits `00-architecture-baseline.md`.

Gate checks (G2):
- `source_sha256` equals the on-disk hash of the phase under this gate's `00-source.md` and that
  phase's run plan row — the check is scoped to the phase under the gate and never reaches a
  sibling phase's snapshot;
- `verdict_counts` equals the verdict column's tallies exactly, there is one row per existing
  block in source order, and every verdict is inside the five-value vocabulary;
- every verdict row cites a surface present in the baseline or in `Baseline Amendments`, a
  `path::symbol` anchor, and behavioural evidence; a `REMOVE` row whose surface no longer
  exists may carry `—` as its surface cell, and only then: it carries its source block id and
  the anchor proving the surface is gone, and `—` is accepted for no other verdict;
- `## Block → Surface` carries exactly one row per existing source block, in source order, and
  each row's surface agrees with that block's verdict row;
- every non-`KEEP` row names which quality criterion it fails, or another concrete reason;
- every `business-rule` surface in scope is covered by a block or deferred with an owner phase
  and block;
- every `ADD` row states why no existing block covers the surface and carries an anchor;
  every `DEFER` row names an owner phase and block;
- `Baseline Amendments` lists each missing surface once, with an id that continues the
  baseline sequence, its kind, anchor, and rule; no existing baseline row was edited or
  renumbered and the baseline file itself was not written;
- the drift statement names the claim, the current architecture, and an anchor;
- `Problems` is non-empty whenever a verdict is not `KEEP`.

## `RUN/phases/{NN}-{name}/02-recommendation.md` — G3

```markdown
---
phase: {NN}
source: {resolved phase source path | destination spec path for an extension | new phase}
source_sha256: {64 hex; absent only for a created phase}
origin_sha256: {64 hex | —}
disposition_counts: {keep: 0, modify: 0, add: 0, remove: 0, merge: 0, split: 0}
---

# Refinement Recommendation — {NN}-{name}

## Final Block Set

### b{n} — {title}

- disposition: {keep | modify | add | remove | merge | split}
- surface: S-{nn}, or `—` for a `remove` whose surface is gone from the baseline
- angle: {the behaviour examined, and under which angle}
- product rule: {the rule this block exists to test, or `—` for a block that serves none}
- evidence class: {observed behaviour | reproduced divergence | static proof}
- implements: {the `b{n}` verdict rows of `01-conformance.md` this block consumes — several for a
  `merge`, one row cited by several blocks for a `split` — or the S-{nn} row of
  `RUN/coverage/14-consolidation.md` for an extension or a created phase}
- proposed text: {`### {n}. {title}`, the italic scope paragraph, and the `Evidence:` line}

## Block → Surface

| block | surface |
|-------|---------|
| b{n} | S-{nn}, or `—` for a `remove` block whose surface is gone |

## Spec Scaffolding

{`extension` and `new phase` only; a refined recommendation inherits scaffolding from its
source and may omit this section}

- Purpose: {what the phase audits, in product terms}
- Scope Boundaries: {updated — what this change adds here, and what stays with the other
  phases, named by number and block}
- Severity Taxonomy: {the bands and the effect that triggers each}
- Report Output: findings path `.ai/audit/{NN}-{name}/findings.md`; finding-ID prefix
  `{PREFIX}-`; template `.codex/templates/audit-findings.md`

## Deferred

| item | owner phase | owner block |
|------|-------------|-------------|
| {item} | {NN} | b{n} |

## External Sources

| source | used for | confidence |
|--------|----------|------------|
| {source} | {which block it informs} | {high \| medium \| low} |

## Residual Concerns

- {concern and the block it touches, or none}
```

Gate checks (G3):
- `source` is the resolved phase source path, the destination spec path for an extension, or
  `new phase`; `source_sha256` equals the hash of that phase's `00-source.md` — for an
  extension, `extension/00-source.md`, the destination spec's hash at snapshot time — and is
  absent only for a created phase;
- `origin_sha256` is the hash of the legacy phase task the spec ultimately refines, stated once
  here for every category: a first refinement whose snapshot is that task carries the task's
  hash, a re-refinement carries the previous spec's `origin_sha256` forward unchanged, an
  extension carries the destination spec's `origin_sha256` forward unchanged, and a created
  phase reads `—`;
- every block carries a disposition, a surface, an angle, a product rule, an evidence class,
  and an `implements` list that resolves — one or more conformance verdict rows for a refined
  phase, the consolidation row for an extension or a created phase;
- every angle names a behaviour; a block answerable from a declaration or a docstring, or one
  that checks a mechanism without stating the product rule it serves, is a failed block;
- every block admits behavioural evidence or a static proof, and a static proof names the
  behaviour it establishes;
- `disposition_counts` equals the block dispositions — a `merge` block that consumes three
  verdicts counts once, and a `split` counts once per resulting block — and for a created
  phase `add` equals the block count;
- for a refined phase every conformance verdict row is consumed: a `MERGE` verdict appears in
  the `implements` list of the single block that replaces the merged blocks, a `SPLIT` verdict
  appears in the `implements` list of every block it produced and in no other block, and every
  other verdict appears in exactly one block's `implements` list or in the `Deferred` table;
  every `DEFER` row appears as a deferred entry with an owner phase and block;
- a `remove` block is exempt from the existing-surface check and names the removed baseline id
  or `—`; every other block cites a surface present in the baseline or in `Baseline
  Amendments`;
- every block except `remove` carries proposed text complete enough to apply with no
  invention, and a `keep` block reproduces its source block verbatim;
- blocks are numbered sequentially from 1, and none prescribes an inspected path, module, or
  step;
- `Spec Scaffolding` is present and complete for `extension` and `new phase`: Purpose, Scope
  Boundaries stating what the extension adds, Severity Taxonomy, and Report Output naming the
  findings path, the ID prefix, and `.codex/templates/audit-findings.md`;
- every deferred item names an owner phase and block.

## `.agents/audit-phases/{NN}-{name}.md` — G4

The applied spec, in the legacy phase format.

```markdown
---
name: {NN}-{name}
executor: auditor
problems-only: true
derived_from: {the file `00-source.md` copies | created}
derived_from_sha256: {64 hex | —}
origin_sha256: {64 hex | —}
---

# Phase {NN} — {Name}

## Purpose

{what the phase audits, in product terms}

**Scope Boundaries** — owned here: {…}. Not owned here: {phase and block, per boundary}.

## Audit Blocks

### 1. {block title}

*{scope paragraph: what to examine, under which angle. No inspected path, module, or step.}*
Evidence: {the evidence class, and what it must establish}

## Severity Taxonomy

{the bands and the effect that triggers each}

## Report Output

- Findings path: `.ai/audit/{NN}-{name}/findings.md`
- Template: `.codex/templates/audit-findings.md`
- Finding-ID prefix: `{PREFIX}-`
```

Gate checks (G4):
- the spec is at the conventional path, and its front matter carries `name`,
  `executor: auditor`, `problems-only: true`, `derived_from`, `derived_from_sha256`, and
  `origin_sha256`;
- `derived_from` names the file the phase's `00-source.md` copies — a previously refined spec,
  the legacy phase task, or `created` for a phase with no snapshot — and `derived_from_sha256`
  equals that snapshot's hash; a created phase reads `created` and `—`;
- `origin_sha256` carries the value the rule in `G3` requires for this category, unchanged from
  the recommendation's, and reads `—` only for a created phase;
- Purpose, Scope Boundaries, Audit Blocks, Severity Taxonomy, and Report Output are present,
  and Scope Boundaries names the other phases and blocks;
- `Report Output` names the findings path, the ID prefix, and `.codex/templates/audit-findings.md`
  verbatim — a spec naming any other template is not applied;
- the block set satisfies its category: for a refined and for a created phase the spec block
  set matches the recommendation block for block, with none invented and none dropped, except
  the recommendation's `remove` blocks, which the spec never carries — the next check states
  that no `remove` block survives; for an extension every recommendation block appears exactly
  once in the spec, every block the recommendation does not carry stays byte-identical to the
  spec as it stood before the apply, and the delta lists only the changed blocks;
- no `remove` block survives in any category;
- each block is independently executable, numbered without gaps, names the behaviour and
  evidence class it requires, and prescribes no inspected path, module, or step;
- ownership did not widen beyond the recommendation, and `.kilo/` is untouched.

## `RUN/phases/{NN}-{name}/03-delta.md` — G4

```markdown
# Delta — {NN}-{name}

Spec written: `.agents/audit-phases/{NN}-{name}.md`
Implements: `RUN/phases/{NN}-{name}/02-recommendation.md`, or
`RUN/phases/{NN}-{name}/extension/02-recommendation.md` for an extension

## Changed Blocks

| block | change | why | anchor | recommendation item |
|-------|--------|-----|--------|---------------------|
| b{n} | {created \| reworded \| merged from b2+b3 \| added \| removed \| split from b4} | {reason} | `{anchor}` | {b{n} of the recommendation} |

## Deferral Recheck

| deferred item | owner phase | owner block | resolves | note |
|---------------|-------------|-------------|----------|------|
| {item} | {NN} | b{n} | {yes \| no — reason} | {what changed since the deferral was recorded} |

## Cross-Phase References Updated

| spec | block | reference change | reason |
|------|-------|------------------|--------|
| {NN}-{name} | b{n} | {old citation → new citation} | {what moved} |
```

`Implements:` is always the recommendation, for every category: an extension and a created
phase recommend against a consolidation row, and that row is cited inside the recommendation,
never here. `## Changed Blocks` is written before the phase's `04-validation.md` and is never
revised to match a later verdict. `## Deferral Recheck` and `## Cross-Phase References
Updated` are written or revised at `S2.5`, against the wave as it then stands, and the
wave-close pass repairs them once every phase in the wave is accepted; for an extension both
sections are written at `S3.4`, together with the extension delta, and `G10` verifies its
`Deferral Recheck`. An extension's delta lives at
`RUN/phases/{NN}-{name}/extension/03-delta.md` and lists only the blocks the apply changed:
every other block of the spec stays as it was and is not a row. A created phase records one
row per block, each `created`. No other artifact records cross-phase reference repair.

Gate checks (G4):
- the delta is at the phase directory's `03-delta.md`, or at `extension/03-delta.md` for an
  extension, and `Spec written:` names the phase's conventional path under `.agents/audit-phases/`;
- `Implements:` cites the recommendation and nothing else;
- every block of the applied spec is either a delta row or a block unchanged from the
  recommendation, and no block the apply changed is missing a row; for an extension, every
  block the delta does not list is byte-identical to `extension/00-source.md`; an extension
  delta carries no row for an unchanged block, and when the phase is also refined in this run
  the two deltas never share a path;
- every row names the recommendation item it implements and an anchor that justifies the
  change;
- a created phase has one row per block, each `created`;
- the delta predates its phase's `04-validation.md`.

## `RUN/phases/{NN}-{name}/03-delta.md` — G6

The wave-close pass over the two sections `S2.5` owns, after every phase in the wave is
accepted. It runs before any extension exists: `extension/03-delta.md` is written at `S3.4`,
and `G10` judges it.

Gate checks (G6):
- `Deferral Recheck` names every item the conformance `DEFER` table or the recommendation
  deferred, with its owner phase and block, and says `yes` only where that block now covers
  the item; a `no` states the reason and the gate it blocks; an item whose owner wave has not
  closed is listed as open, not resolved here — it is rechecked when that wave closes, and
  `G10` verifies every deferral resolves; this check covers the deltas `S2.5` writes, and an
  `extension/03-delta.md`, produced later at `S3.4`, falls to the `G10` deferral check, which
  covers every artifact produced after `S2.5`;
- `Cross-Phase References Updated` lists every spec whose text cites a block this phase
  renamed, removed, or renumbered, or states `None.`;
- both sections describe the accepted wave: a section written before a sibling's rename and
  left unrepaired fails;
- `RUN/00-run-plan.md` `## Checkpoints` carries the `G6` row for this wave with gate, date,
  and the user's answer, and `## Waves` lists exactly the phases closed at `G5` — every
  `ACCEPT` phase and every `PARTIAL` phase named as such, never a `REWORK` phase;
- no phase in the wave is left `REWORK`; a `PARTIAL` phase is named in the `G6` checkpoint row
  and in the run summary, and a run containing one cannot be `COMPLETE`.

## `RUN/phases/{NN}-{name}/04-validation.md` — G5

```markdown
---
phase: {NN}
executor: validator
verdict: {ACCEPT | REWORK | PARTIAL}
---

# Validation — {NN}-{name}

Spec validated: `.agents/audit-phases/{NN}-{name}.md`
Source compared: `00-source.md`, `extension/00-source.md`, or `none (new phase)`

## Block Spot Checks

| block | claim checked | anchor | evidence class | result |
|-------|---------------|--------|----------------|--------|
| b{n} | {property the block asserts about the system} | `{anchor}` | {observed \| static} | {holds \| does not hold} |

## Independence and Ownership

- {block} — S-{nn} — {distinct from every other phase \| overlaps {NN} b{n} \| evidence insufficient}

## Format and Content Rules

- front matter `name`, `executor: auditor`, `problems-only: true`, `derived_from`,
  `derived_from_sha256`, `origin_sha256` — {present / missing}
- Purpose, Scope Boundaries, Audit Blocks, Severity Taxonomy, Report Output — {present / missing}
- Report Output names `.codex/templates/audit-findings.md` — {yes / no}
- blocks are independent, numbered without gaps, and free of prescribed paths — {yes / no}
- the applied spec matches `03-delta.md`: every changed block has a row and no row is
  unaccounted for. For an extension the check narrows — every block the delta does not list is
  byte-identical to `extension/00-source.md` — {yes / no}

## `.kilo/` and Scope

- `.kilo/` unchanged: {yes / no}
- only this phase's spec and its recorded cross-references were written: {yes / no}

## Verdict

{ACCEPT — accepted blocks: b1, b2, … | REWORK — numbered fixes | PARTIAL — accepted blocks and
numbered unresolved items}
```

`ACCEPT` lists every block. `REWORK` replaces the accepted list with numbered required fixes,
each naming a block and the anchor that proves the defect; it returns the phase to Apply.
`PARTIAL` carries both the accepted blocks and the unresolved items, is used only after the
rework cap is exhausted, fails `G5`, and is reported as unresolved. A created phase has no
`KEEP` sample to lean on.

Gate checks (G5):
- the front matter and the verdict section agree on one verdict;
- `Source compared` is `00-source.md`, `extension/00-source.md`, or `none (new phase)`, and the
  artifacts on disk match the category of the set under this gate; a phase that is both
  refined and extended is judged set by set, and each set satisfies this gate at its own
  stage; an extension compares its applied spec against `extension/00-source.md`, the
  destination spec as it stood before the apply;
- `Independence and Ownership` records a finding for every block of the applied spec, never a
  sample, and names the competing phase and block when ownership is contested;
- spot checks hold every block whose text, surface, or anchor changed in this run, and every
  block of a created phase; a changed block without a row fails;
- each spot-check row names the anchor read and the evidence class used, and a static row
  names the behaviour the proof establishes;
- `ACCEPT` lists every block, `REWORK` lists at least one numbered fix and no accepted list,
  and `PARTIAL` lists both;
- the `.kilo/` and scope answers are explicit.

## `RUN/coverage/10-ledger.md` — G7

```markdown
# Coverage Ledger

## Amendments Merged

| surface id | kind | source amendment | merged |
|------------|------|------------------|--------|
| S-{nn} | {kind} | `RUN/phases/{NN}-{name}/01-conformance.md` | `00-architecture-baseline.md` |

## Coverage

| surface | kind | evidence source | owner phase | block | coverage | risk |
|---------|------|-----------------|-------------|-------|----------|------|
| S-{nn} {name} | {kind} | `{anchor}` | {NN or `—`} | {b{n} or `—`} | {covered \| partial \| uncovered \| unowned-by-design} | {consequence of the gap} |

## Reconciliation

| baseline surfaces | merged amendments | ledger rows | covered | partial | uncovered | unowned-by-design |
|-------------------|------------------|-------------|---------|---------|-----------|-------------------|
| {n} | {n} | {n} | {n} | {n} | {n} | {n} |

## Provenance

| phase | spec path | derived_from | origin_sha256 match |
|-------|-----------|--------------|---------------------|
| {NN}-{name} | `.agents/audit-phases/{NN}-{name}.md` | {source path or `created`} | {yes \| no} |

## Uncovered Inventory

- S-{nn} {name} — {risk} — `{anchor}`
```

The coverage column keeps its four values, and an `uncovered` row has `—` as owner and block.

Gate checks (G7):
- every `Baseline Amendments` row from every phase audit appears once in
  `00-architecture-baseline.md` under its kind with the same id and anchor; the merge is
  append-only and no existing surface id was renumbered or rewritten;
- exactly one row per amended baseline surface, no duplicates, and no row names a surface
  absent from the baseline plus its merge;
- ownership resolves in the phase's spec, and a block id is read from that spec's `### {n}`
  headings — `S3` guarantees every content phase has one, so the legacy-task fallback is
  removed; a phase outside this run's selection is never required to be refined;
- coverage uses the fixed vocabulary; `unowned-by-design` has no owner and its risk cell names
  the phase that deliberately excludes the surface;
- reconciliation holds arithmetically: baseline surfaces plus merged amendments equals ledger
  rows equals the four coverage totals;
- `Provenance` lists every phase in the run with its spec path, `derived_from`, and whether
  its `origin_sha256` matches its phase task's current hash, never a comparison of
  `derived_from_sha256`; a created phase reads `created` / `—`;
- the uncovered inventory is exactly the `uncovered` rows, no more and no fewer.

## `RUN/coverage/11-lens-domain.md`, `12-lens-operations.md`, `13-lens-client.md` — G8

```markdown
---
lens: {domain | operations | client}
executor: researcher
---

# Coverage Lens — {domain | operations | client}

Inputs seen: `00-architecture-baseline.md`, `10-ledger.md`, and this lens's brief only.

| surface | verdict | justification |
|---------|---------|---------------|
| S-{nn} {name} | `extend {NN} b{n}` | {why that block's specialization already covers the surface class} — `{anchor}` |
```

One row per surface. The three verdict forms are `extend {NN} b{n}`, `new phase {theme}`, and
`no action {reason}`; a surface carries exactly one of them, never two rows.

Gate checks (G8):
- all three lens artifacts exist, each is the only artifact for its lens, and the front matter
  `lens` matches the file name;
- one verdict line per `uncovered` ledger surface and no line for any other coverage value;
- every verdict is one of the three fixed forms with every brace filled;
- `no action` states the reason the surface stays uncovered, and `new phase` states the theme
  and why nothing absorbs it;
- every line carries an anchor that supports the verdict;
- the artifact states the inputs it saw, and they are the baseline, the ledger, and its own
  brief — no other lens's verdicts.

## `RUN/coverage/14-consolidation.md` — G9

```markdown
# Coverage Consolidation

| surface | domain | operations | client | decision | destination | reason |
|---------|--------|------------|--------|----------|-------------|--------|
| S-{nn} {name} | `extend {NN} b{n}` | `extend {NN} b{n}` | `new phase {theme}` | `extend {NN} b{n}` | {NN} b{n} | {why this verdict wins} |

## Rejected Proposals

- {lens verdict rejected} — {reason, naming the failing criterion when one applies}

## New Phase Admission

| theme | surfaces | lens support | absorbed by an existing phase | number | id prefix | reason |
|-------|----------|--------------|---------------------------|--------|-----------|--------|
| {theme} | {S-nn, …} | {2/3 or 3/3} | {no, and why} | {lowest unused, never 99} | {PREFIX-} | {why a new phase is required} |
```

`destination` carries the block for `extend`, the theme with its allocated number for `new
phase`, and `—` for `no action`.

Gate checks (G9):
- one row per ledger `uncovered` surface, each decided exactly once, with `no action` counted
  as a decision;
- every decision reconciles with the lens columns: a decision no lens proposed is explained in
  the rejected proposals, and every lens verdict not adopted appears there with its reason;
- every `extend` names a destination block whose specialization already covers the surface
  class; a destination that would need its scope widened is rejected;
- `no action` is used only when neither other outcome is admissible, names its reason, and
  leaves the surface `uncovered` as an accepted gap;
- every admitted new phase passes each criterion: its surfaces are `uncovered` with an anchor
  and no owning phase, at least two of the three lenses name the theme, no existing phase can
  absorb it without widening a scope boundary, the number is the lowest unused and never
  `99`, and the ID prefix is used by no phase in the registry;
- user approval is `G10`, not an artifact element; a theme failing any criterion appears only
  in the rejected proposals with the failing criterion;
- rejected proposals carry reasons.

## `RUN/coverage/15-set-validation.md` — G10

```markdown
# Set-Level Validation

## User Decision

| gate | date | decision | implemented at |
|------|------|----------|----------------|
| G10 | {date} | {the answer recorded in the run plan checkpoint, or `not required`} | {consolidation decisions, specs, registry rows} |

## Findings

| id | finding | severity | anchor |
|----|---------|----------|--------|
| {SV-n} | {set-level defect} | {CRITICAL \| HIGH \| MEDIUM \| LOW} | `{anchor}` |

## Block Cross-References

| citing spec | block | cites | resolves to |
|-------------|-------|-------|-------------|
| {NN}-{name} | b{n} | {NN} b{n} | {spec and block, or broken} |

## Numbering and Prefixes

| spec | number | number unique | prefix | prefix unique |
|------|--------|---------------|--------|---------------|
| {NN}-{name} | {NN} | {yes / no} | {PREFIX-} | {yes / no} |

## Decision Implementation

| decision | implemented at | evidence |
|----------|----------------|----------|
| {consolidation row} | {spec and block, or registry row} | `{anchor}` |

## Verdict

{ACCEPT | REWORK} — {one line}
```

Gate checks (G10):
- a set that proposes a new phase requires the `User Decision` row, which repeats the `G10`
  answer recorded in `RUN/00-run-plan.md` `## Checkpoints` — same date and same decision; a
  decision with no checkpoint row fails; a set holding only `extend` and `no action` decisions
  writes `not required` in that checkpoint table, repeats `not required` here, and requires no
  answer;
- `Verdict` is `ACCEPT`; `REWORK` fails the gate, returns the set to the owning stage, and
  carries numbered fixes;
- every consolidation decision has an implementation row with evidence — a spec block or a
  registry row — or is explicitly rejected there with a reason, and every `no action` decision
  is implemented by the accepted gap it names;
- every cross-reference resolves to an existing block in the cited spec, and every deferral in
  the run resolves: one whose owner wave has closed reads `yes` in its delta's `Deferral
  Recheck`, and one still open fails the gate; this check covers every artifact produced after
  `S2.5`, including an `extension/03-delta.md` written at `S3.4`, whose `Deferral Recheck`
  `S2.5` never saw;
- no number is duplicated and none is `99`; no prefix is shared between phases;
- a created phase has a registry row only after its validation verdict reached `ACCEPT`, and
  the row matches the spec on disk;
- an extended phase gained exactly its accepted extension blocks, and no block was renumbered
  without its referrers updated;
- an empty findings section is stated explicitly rather than left blank.

## `RUN/run-summary.md` — G11

```markdown
# Run Summary

## Result

{COMPLETE | PARTIAL}
Run id: {YYYY-MM-DD}-{HHMM}
Blocks by disposition: keep {n} · modify {n} · add {n} · remove {n} · merge {n} · split {n}

## Refined Phases

| phase | spec path | verdicts | validation |
|-------|-----------|----------|------------|
| {NN}-{name} | `.agents/audit-phases/{NN}-{name}.md` | KEEP {n} · REWRITE {n} · MERGE {n} · SPLIT {n} · REMOVE {n} | {ACCEPT} |

## Extended Phases

| phase | spec path | extension artifacts | added blocks | consolidation row | validation |
|-------|-----------|---------------------|--------------|-------------------|------------|
| {NN}-{name} | `.agents/audit-phases/{NN}-{name}.md` | `RUN/phases/{NN}-{name}/extension/` | {b{n}…} | {S-{nn} of `14-consolidation.md`} | {ACCEPT} |

## Created Phases

| phase | spec path | number | prefix | registry row | validation |
|-------|-----------|--------|--------|--------------|------------|
| {NN}-{name} | `.agents/audit-phases/{NN}-{name}.md` | {NN} | {PREFIX-} | {row} | {ACCEPT} |

{or the explicit: no new phases}

## Coverage

- baseline surfaces {n} plus merged amendments {n} equals ledger rows {n}
- covered {n} · partial {n} · uncovered {n} · unowned-by-design {n}
- accepted gaps: {S-{nn} name — reason} (or the explicit: none)
- baseline limits: {the `## Limits` entries of `00-architecture-baseline.md`, quoted as the
  evidence bounds of this run}

## Checkpoints

| gate | date | user answer |
|------|------|-------------|

## Rejected Lens Proposals

- {proposal} — {reason}

## Retries and Stalls

- {phase, stage, attempt, outcome}

## Deviations

- {deviation and its effect, matching the run plan}

## Unresolved Items

- {item and the gate it blocks}
```

Gate checks (G11):
- the status is `COMPLETE` or `PARTIAL`, and `PARTIAL` names at least one unresolved item with
  the gate it blocks;
- refined, extended, and created phases are reported in separate sections, each with its spec
  path and validation verdict; an extended phase also names its `RUN/phases/{NN}-{name}/extension/`
  artifact directory; a run with no created phase states `no new phases`;
- the disposition totals equal the sum of the run's recommendations, and the per-phase verdict
  totals equal each conformance tally, `KEEP` included;
- coverage totals equal the ledger's reconciliation row, and every accepted gap names its
  reason;
- the baseline `Limits` are cited as the run's evidence bounds;
- every `G10` decision appears in the checkpoints table with its answer, and every retry names
  its phase, stage, and attempt;
- every rejected proposal appears in `14-consolidation.md`;
- every deviation appears in the run plan or is recorded here as new;
- the final integrity result is run-relative and stated in its three mechanical parts: the run's
  write-set diff — every path this run added or modified, which is the written specs, the
  registry rows of created phases, and the run directory — the artifact count per category,
  which matches the per-phase sections above, and registry-versus-disk agreement, where every
  created phase's registry row matches the spec on disk and no row exists for a phase whose
  verdict is not `ACCEPT`; this run introduced no change under `.agents/skills/**`,
  `.codex/templates/**`, `.kilo/`, source, tests, or docs beyond that write set, and any change
  that predates the run is disclosed as pre-existing rather than attributed to this run.

## Cross-Artifact Consistency

Checked across artifacts, never inside one:

- Verdict-to-disposition mapping, stated once: `KEEP`→`keep`, `REWRITE`→`modify`,
  `MERGE`→`merge`, `SPLIT`→`split`, `REMOVE`→`remove`, `ADD`→`add`, and `DEFER` becomes a
  deferred entry rather than a block. Consumption is proved by the `implements` lists, and
  `disposition_counts` counts blocks, so it neither equals nor is derived from the conformance
  tallies. No other artifact restates this mapping; the workflow refers to it.
- A run summary's `ADD` and `DEFER` totals are the row counts of those two conformance tables;
  they are never block verdicts.
- Source hashes agree along one chain: the run plan's `sha256` for a refined phase =
  `00-source.md` on disk = conformance `source_sha256` = the applied spec's
  `derived_from_sha256`. An extension carries a chain of its own: `extension/00-source.md` on
  disk = the extension recommendation's `source_sha256` = the extended spec's
  `derived_from_sha256`, and that spec's `derived_from` names the destination spec path the
  recommendation's `source` recorded. `origin_sha256` is the field compared with the legacy
  phase task's current hash, never `derived_from_sha256`; a created phase has no snapshot and
  reads `created` / `—` / `—`.
- For a refined or a created phase the delta matches the applied spec block for block: every
  spec block is either a delta row or identical to its recommendation block. For an extension
  the delta lists only the changed blocks, and every block it does not list is byte-identical
  to the pre-apply spec.
- A created phase's delta accounts for every block of its spec, and its registry row exists
  only after its validation verdict is `ACCEPT`.
- Validation verdicts name only blocks that exist in the applied spec.
- Every ledger row reconciles with the block→surface tables of the phases in this run, and the
  coverage totals equal the baseline after its merged amendments.
- Every ledger `uncovered` row appears exactly once in the consolidation — as `extend`, as
  `new phase`, or as `no action` with a reason.
- Every `implements` / `Implements` value resolves in the artifact it names.
