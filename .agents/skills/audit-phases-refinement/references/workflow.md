# Audit Phase Set Refinement — Mandatory Procedure

This is the complete procedure for `audit-phases-refinement`. Every stage and every gate is mandatory; a skipped gate invalidates the run. The coordinator sends paths, briefs, and artifact locations, and never reads production code, phase specs, or documentation to form its own judgement. All paths resolve from the repository root.

## Definitions

- `RUN` = `.ai/audit-phases-refinement/{YYYY-MM-DD}-{HHMM}/`; when that path exists the new run appends `-{n}` to the timestamp (`{YYYY-MM-DD}-{HHMM}-2`, `-3`, …). An existing run is never reused or extended.
- `REGISTRY` = `.codex/audit-phases.md`
- `SPEC_DIR` = `.agents/audit-phases/` — flat, one file per phase, `{NN}-{name}.md`, legacy phase format.
- `LEGACY` = `.kilo/commands/audit/phases/*.md` — read-only.
- `TEMPLATE` = `.codex/templates/audit-findings.md` — verified in `S0` because `G4` requires the spec's Report Output to name it.
- `PHASE_SPEC` = `SPEC_DIR/{NN}-{name}.md`; `PHASE_SOURCE` = that spec when it exists and is not stale, else the phase's `phase_task` under `LEGACY`.
- **Read-only set:** source, tests, `docs/`, `.kilo/`, `.agents/skills/**`, `.codex/templates/**`, the registry (except the tech-lead's own new-phase rows), and every artifact not assigned to the writer in question.
- **Write set:** `SPEC_DIR/**`, `RUN/**`, and `REGISTRY` (new-phase rows only).

| Artifact | Writer |
|---|---|
| `RUN/00-run-plan.md` | tech-lead |
| `RUN/00-architecture-baseline.md` | auditor |
| `RUN/phases/{NN}-{name}/00-source.md` | auditor |
| `RUN/phases/{NN}-{name}/01-conformance.md` | auditor |
| `RUN/phases/{NN}-{name}/02-recommendation.md` | researcher |
| `RUN/phases/{NN}-{name}/03-delta.md` | docs-specialist |
| `RUN/phases/{NN}-{name}/04-validation.md` | validator |
| `RUN/phases/{NN}-{name}/extension/00-source.md` | auditor |
| `RUN/phases/{NN}-{name}/extension/02-recommendation.md` | researcher |
| `RUN/phases/{NN}-{name}/extension/03-delta.md` | docs-specialist |
| `RUN/phases/{NN}-{name}/extension/04-validation.md` | validator |
| `RUN/coverage/10-ledger.md` | auditor |
| `RUN/coverage/11-lens-domain.md` | researcher |
| `RUN/coverage/12-lens-operations.md` | researcher |
| `RUN/coverage/13-lens-client.md` | researcher |
| `RUN/coverage/14-consolidation.md` | validator |
| `RUN/coverage/15-set-validation.md` | validator |
| `RUN/run-summary.md` | tech-lead |

## Phase Categories

- **refined** — an existing phase whose source is audited: `00-source.md`, `01-conformance.md`, `02-recommendation.md`, `03-delta.md`, `04-validation.md`.
- **extended** — an existing phase that gains blocks from an `extend` decision: `extension/00-source.md`, `extension/02-recommendation.md`, `extension/03-delta.md`, `extension/04-validation.md` under `RUN/phases/{NN}-{name}/extension/`; no conformance artifact exists. An extended phase holds the base set only if it was refined in this run: a phase refined and then extended holds both sets, and the extension pass never overwrites the base set. All `extend` decisions targeting one phase are implemented in one extension pass.
- **created** — a phase admitted at `G9`: `02-recommendation.md`, `03-delta.md`, `04-validation.md`.

`00-source.md` is a byte-identical snapshot of the phase source taken before Apply, never edited afterwards.

## 0. Preflight

1. Read `AGENTS.md` for project guidelines, then `.ai/context/commands.md` and use the commands it lists; also list the `docs/` structure. `AGENTS.md` carries no verification commands.
2. Verify each required artifact exists and is readable: `REGISTRY`, `TEMPLATE`, `.ai/context/api-inventory.json`, `.ai/context/config-catalog.json`, `.ai/context/openapi.json`, and `PHASE_SOURCE` for every candidate phase. On a missing or unreadable artifact, present it and ask the user to choose: proceed with a resolvable subset, stop and repair, or continue read-only. Record the choice as an infrastructure deviation. Never invent a phase or silently substitute.
3. Read the content phases from `REGISTRY`, never `# 99`. Present a numbered table of number, name, title, and source; ask for `all` or comma-separated numbers and wait.
4. Record the confirmed selection as `SELECTED_PHASES` in the given order, never filling a gap.
5. Compare each candidate spec's `origin_sha256` with its phase task's current hash and record the result per phase. A drifted phase is stale: for that phase this run takes the phase task as `PHASE_SOURCE`, records `derived_from` as that task, re-bases `origin_sha256` to the task's current hash, and records the superseded spec path in `03-delta.md`.
6. Create `RUN` and write `RUN/00-run-plan.md` with: the selection in order including each source path and `sha256` and each phase's `origin_sha256` drift result; `## Concurrency` — the budget resolved from `.codex/config.toml`, with that file named as the source (`.ai/config.json` governs the planner, not these skills); `## Checkpoints` (gate, date, user answer) opened empty; `## Selection Amendments` opened empty; `## Protected Paths`; `## Waves`; `## Infrastructure Deviations`.

`G0` passes when the run plan exists, every selected phase has a source path and a matching `sha256` and records its `origin_sha256` drift result, the concurrency value names `.codex/config.toml` as its source, the checkpoint and amendment sections are present, and the protected paths name `.kilo/`.

## 1. Architecture Baseline

Delegate to one `auditor`.

- Derive the architecture from `docs/SPEC.md` and `docs/**`, and verify every claim against the code; prose is a hypothesis.
- Cross-check the machine-readable inventories rather than prose: the API operation and path counts must equal `.ai/context/api-inventory.json` and `.ai/context/openapi.json`, and the configuration catalogue, schema and migrations, client routes, and scheduled and background work must match their sources. Quote the counts as read; never carry a constant.
- Produce the surface inventory the coverage ledger later reconciles against: one named surface per row with a unique id, a named kind, and an evidence anchor. Map surfaces, ownership, and seams; do not review implementation detail. Include `business-rule` surfaces — the domain invariants the product asserts — as a kind of their own.
- State in `## Limits` every area the baseline did not verify and why.
- Write `RUN/00-architecture-baseline.md`. Never modify code or any phase file.

`G1` passes when the baseline exists, every surface has a unique id, a named kind and an anchor naming a path and a symbol, no kind group is empty, `business-rule` surfaces are present, and `## Limits` is explicit.

## 2. Phase Refinement Loop

A wave is the next up-to-four phases of the confirmed selection. All four stages (`S2.1`–`S2.4`) run per phase, no more agents in flight than the budget the run plan resolved, and there is never more than one agent per phase. The next wave starts only after `G6`.

### 2.1 Conformance Audit

Delegate to one `auditor`.

- Snapshot `PHASE_SOURCE` to `00-source.md` byte for byte and record its `sha256`; the snapshot is never edited. Compare `PHASE_SOURCE` against the baseline, block by block.
- A phase the run plan marks `drifted` is stale: `PHASE_SOURCE` is that phase's task, so the snapshot is the task, and the superseded spec path is recorded in `03-delta.md` at Apply.
- Emit one verdict per **block**, from `KEEP | REWRITE | MERGE | SPLIT | REMOVE`, each anchored with `path:symbol`, `path:line`, `METHOD /path`, `config key`, or `table.column`. `ADD` and `DEFER` are surface-level rows, never block verdicts.
  - `KEEP` — the block matches the current architecture and satisfies the content rules.
  - `REWRITE` — the surface is still owned here and the formulation is outdated, over-prescriptive, too broad, or too narrow; or the block's question can be answered from a declaration or docstring instead of from behaviour (shallow evidence); or the block checks a mechanism without the product rule the mechanism serves (no business context).
  - `MERGE` — it duplicates another block of the same phase; `SPLIT` — one block owns two unrelated surfaces; `REMOVE` — the surface is gone or the check is obsolete. A `REMOVE` of a surface no longer in the baseline cites `—` in the surface cell, keeps its source block id, and carries the anchor proving the surface is gone.
- Check every `business-rule` surface inside the phase's scope: it is covered by a block, or recorded as a `DEFER` with an owner phase and block. Record the phase's block→surface rows and state the scope-boundary drift.
- Record a missing in-scope surface under `Baseline Amendments` in this artifact, with its anchor and why the baseline lacks it; never edit `00-architecture-baseline.md`, because `S3.1` merges the amendments. Write `RUN/phases/{NN}-{name}/01-conformance.md`. Never modify code or any phase file.

```text
Refine audit phase {NN}-{name}.
Phase source: {PHASE_SOURCE}
Architecture baseline: {RUN}/00-architecture-baseline.md
Task: snapshot the phase source byte for byte to 00-source.md and record its sha256, then
compare it against the baseline block by block. Emit one verdict per block from
KEEP | REWRITE | MERGE | SPLIT | REMOVE, each with an evidence anchor (path:symbol,
path:line, METHOD /path, config key, table.column); ADD and DEFER are surface-level rows,
not block verdicts. A REMOVE whose surface is gone cites — as its surface, keeps its source
block id, and carries the anchor proving the surface is gone. Mark REWRITE on shallow evidence (the question is answerable from a
declaration or docstring) or missing business context (the block checks a mechanism
without the product rule it serves). Record ADD and DEFER rows with owner, surface, anchor
and reason, any surface the baseline lacks under Baseline Amendments, every business-rule
surface in scope, the block->surface rows, and the scope-boundary drift.
Write only: {RUN}/phases/{NN}-{name}/00-source.md and 01-conformance.md
Never modify the baseline, code, any phase spec, or any other artifact.
```

`G2` passes when the `00-source.md` of the phase under this gate matches that phase's run-plan hash byte for byte, every source block has one verdict row in source order from the block vocabulary, every row carries a surface and an anchor — a surface cell of `—` is accepted only for a `REMOVE` whose row carries the anchor proving the surface is gone — every non-`KEEP` verdict names the criterion or concrete reason it fails, every `ADD` row carries an anchor and a reason, every `DEFER` row names its owner phase and block, every `business-rule` surface in scope is a block or a `DEFER` with an owner, the block→surface rows are present, the scope-boundary drift is stated, and every in-scope surface the baseline lacks appears once under `Baseline Amendments` with an id continuing the baseline sequence, an anchor, and a reason, while `00-architecture-baseline.md` itself was not written.

### 2.2 Refinement Design

Delegate to one `researcher`.

- Start from `01-conformance.md` and `PHASE_SOURCE` and consume every conformance verdict, under the verdict-to-disposition mapping stated only in the templates' `## Cross-Artifact Consistency` and the consumption rule stated in `G3` there; every `DEFER` becomes a deferred row with an owner phase and block. Do not re-audit from scratch.
- Give every block a disposition, a surface, an analysis angle, an `implements` list naming the conformance verdict rows or problems it consumes, and a short self-contained formulation. The field is a list because `MERGE` is many-to-one and `SPLIT` is one-to-many.
- Make the evidence behavioural or a static proof of a property, and state the product rule wherever a block serves one.
- Cover every layer the phase's scope requires, including cross-layer seams, and carry the block→surface rows forward. Consult external practice only where it changes a formulation, and disclose the source with a confidence level. Prescribe no files, modules, or steps.
- Write `RUN/phases/{NN}-{name}/02-recommendation.md` with `source:` set to the phase source path and `source_sha256` equal to the hash of `00-source.md`. Never modify code or any phase file.

```text
Design the refined spec for audit phase {NN}-{name}.
Conformance report: {RUN}/phases/{NN}-{name}/01-conformance.md
Phase source: {PHASE_SOURCE}
Source snapshot: {RUN}/phases/{NN}-{name}/00-source.md
Architecture baseline: {RUN}/00-architecture-baseline.md
Task: propose the final block set. Every block carries a disposition
(keep|modify|add|remove|merge|split), a surface, an analysis angle, an implements list
naming the conformance verdict rows or problems it consumes, and a complete self-contained
formulation. Consume every verdict, as the consumption rule in the templates' G3 defines it,
and turn every DEFER into a deferred row with owner phase and block. Evidence must be
behavioural or a static proof of a property, and a block serving a product rule states that
rule. Cover the layers and seams the scope requires, carry the block->surface rows, and
disclose external sources with confidence.
Front matter: source = the phase source path; source_sha256 = the hash of 00-source.md.
Prescribe no files, modules, or steps.
Write only: {RUN}/phases/{NN}-{name}/02-recommendation.md
Never modify code, any phase spec, or any other artifact.
```

`G3` passes when every source verdict is consumed — a `MERGE` verdict appears in the `implements` list of the single block that replaces the merged blocks, a `SPLIT` verdict appears in the `implements` list of every block it produced and in no other block, and every other verdict appears in exactly one block's `implements` list or in the `Deferred` table — `disposition_counts` counts blocks — so a merge yields fewer blocks than verdicts and a split yields more — every block carries a disposition, a surface or `—` for a `remove` whose surface is gone, an angle, and an `implements` list, every surviving block has a formulation complete enough to apply without invention, every deferral names its owner phase and block, every block's evidence is behavioural or a static property proof with its product rule stated where one applies, an extension's `source_sha256` equals the hash its `extension/00-source.md` records for the destination spec, and a recommendation for an extension or a created phase carries `## Spec Scaffolding` complete — Purpose, Scope Boundaries stating what the change adds, Severity Taxonomy, and Report Output naming the findings path, the ID prefix, and `TEMPLATE`.

### 2.3 Apply

Delegate to one `docs-specialist`.

- Write `PHASE_SPEC` in the legacy phase format, migrating the legacy task when no spec exists.
- Keep the phase number, phase name, findings path `.ai/audit/{NN}-{name}/findings.md`, finding-ID prefix, `executor: auditor`, and `problems-only: true`.
- Add the three front-matter provenance fields: `derived_from` — the file `00-source.md` copied (a previous spec, the phase task, or `created`); `derived_from_sha256` — that file's hash, or `—` for a created phase; `origin_sha256` — the hash of the legacy phase task the spec ultimately refines, carried forward unchanged on every re-refinement, or `—` for a created phase.
- Apply these content rules to every block:
  - a block is independent — a separate auditor executes it with no knowledge of the others — and its name and description alone make the analysed surface obvious;
  - the description guides *what* to examine and *under which angle*; it never prescribes files, modules, or step-by-step procedure;
  - concise checklist style, not a methodology; the phase's specialization and original essence are preserved;
  - no duplication of the specification, no system-design prose, no implementation-level noise;
  - evidence is a class (observed behaviour, reproduced divergence, static proof), never a checklist of checks;
  - Scope Boundaries names what other phases own, with phase number and block number; block numbers are an interface between phases;
  - severity is graded by effect and blast radius; an empty band is a valid outcome.
- Report Output names `TEMPLATE`, the findings path, and the ID prefix.
- Do not change the phase's specialization, findings path, or ID prefix, and do not edit another phase: cross-phase citation repair happens once, in `S2.5`.
- Append new blocks in order. Never renumber a block another phase cites.
- Write `RUN/phases/{NN}-{name}/03-delta.md` — at `extension/03-delta.md` for an extension. `## Changed Blocks` is written before validation and records every change with its reason and anchor; `## Deferral Recheck` and `## Cross-Phase References Updated` are written or revised at `S2.5`, so a delta is not frozen at `G5`. An extension delta exists only after `S2.5`, at `S3.4`: its `## Deferral Recheck` is written there together with the extension delta and verified at `G10`, never at `S2.5`. The delta cites `Implements: RUN/phases/{NN}-{name}/02-recommendation.md` and never cites a consolidation decision.

```text
Apply the refined spec for audit phase {NN}-{name}.
Recommendation: {RUN}/phases/{NN}-{name}/02-recommendation.md
Architecture baseline: {RUN}/00-architecture-baseline.md
Task: write {SPEC_DIR}/{NN}-{name}.md in the legacy phase format, keeping the phase
number, name, findings path, ID prefix, executor: auditor, and problems-only: true, and
adding derived_from, derived_from_sha256, and origin_sha256 to the front matter: derived_from
is the file 00-source.md copies, derived_from_sha256 that file's hash, origin_sha256 the hash
of the legacy phase task the spec ultimately refines, carried forward unchanged on every
re-refinement; a created phase reads created and — in all three. Content rules: independent
self-describing blocks; descriptions that guide what to examine under which angle without
prescribing files, modules, or steps; checklist style; preserved specialization; Scope
Boundaries naming other phases by number and block; severity graded by effect and blast
radius; Report Output naming the canonical findings template, findings path, and ID prefix.
When the recommendation is for a created or an extended phase, render its Spec Scaffolding
into Purpose, Scope Boundaries, Severity Taxonomy, and Report Output rather than inventing
them. Append new blocks in order and renumber nothing another phase cites. Record every
change with reason and anchor in 03-delta.md under Changed Blocks, and cite Implements:
{RUN}/phases/{NN}-{name}/02-recommendation.md — never a consolidation.
Write only: {SPEC_DIR}/{NN}-{name}.md and {RUN}/phases/{NN}-{name}/03-delta.md
Never modify another phase spec, code, or any other artifact.
```

`G4` passes when the spec is structurally complete in the legacy phase format, the front matter carries `derived_from`, `derived_from_sha256`, and `origin_sha256`, Report Output names `TEMPLATE` with the findings path and ID prefix, no block description prescribes a file, module, or step, `03-delta.md` cites the recommendation, and block equality is category-specific: for a refined or a created phase the spec's block set matches the recommendation block for block, while for an extension every recommendation block appears exactly once in the spec, every other block stays byte-identical to the pre-apply spec, and the delta lists only the changed blocks.

### 2.4 Phase Validation

Delegate to one `validator`.

- Check ownership, independence, and distinctness for every block: each block is independently executable, no ownership overlaps another phase, the delta matches the applied spec, `.kilo/` is untouched, and the format and content rules hold.
- Verify anchors against the code for every block whose text, surface, or anchor changed in this run and for every block that serves a business rule; sample blocks marked `KEEP`. Do not trust the delta. `ACCEPT` may not rest on an unverified block whose delta is non-trivial.
- For an extension, test the admissibility claim: the destination block's existing specialization must already cover the surface class.
- Emit `ACCEPT | REWORK | PARTIAL` with per-block required fixes.
- `REWORK` returns the phase to `S2.3`. Cap rework at two rounds; a third failure is `PARTIAL`, escalated with its unresolved items, reported at `G6` and in the summary, never hidden.
- Write `RUN/phases/{NN}-{name}/04-validation.md`, at `extension/04-validation.md` for an extension.

`G5` passes when the phase's `04-validation.md` — `extension/04-validation.md` for an extension — exists and records `ACCEPT`.

### 2.5 Wave Close

Serialized, and the wave closes once every phase of the wave holds a `04-validation.md` verdict: a `REWORK` phase never reaches the checkpoint, and a `PARTIAL` phase is named in the `G6` checkpoint row and in the run summary and makes the run `PARTIAL`, so the wave is never declared fully accepted with one in it. One `docs-specialist` repairs cross-phase references:

- Update every spec citing a block this wave renamed, removed, or renumbered. This is the only place a spec outside the phase being applied is edited.
- Recheck the deferrals whose owner phase's wave is closed, and list the deferrals whose owner phase is not yet closed; those are rechecked when their own wave closes, and `G10` verifies every deferral resolves. An extension does not exist yet at this stage: its `Deferral Recheck` is written at `S3.4` with the extension delta, and the `G10` deferral check covers every artifact produced after `S2.5`.
- Record the result in each affected wave phase's `03-delta.md` under `## Cross-Phase References Updated` and `## Deferral Recheck`; a phase with neither states `None.`

The tech-lead then records the wave in `## Waves`, appends the checkpoint to `## Checkpoints`, and asks the user to continue, adjust, or stop. No next wave before the answer.

- **continue** — the next wave of the confirmed selection starts.
- **adjust** — append the added phases to `## Selection Amendments` with source path and `sha256`; completed artifacts stand and no phase is renumbered.
- **stop** — write `run-summary.md` as `PARTIAL` from the gates already green, and skip `S3`.

`G6` passes when every cross-phase citation in the wave resolves, every deferral to a closed wave's owner is rechecked and every deferral to an owner whose wave is not yet closed is listed, and the user's answer is recorded; no extension delta exists at this gate, so nothing such a delta could carry is judged here.

## 3. Coverage Gap Analysis

Entered only when the full content set is current: every content phase in `REGISTRY` (01–16) has a spec whose `origin_sha256` equals its legacy phase task's current hash — the test runs on `origin_sha256`, never on `derived_from_sha256`, so a spec derived from an earlier spec stays current — and a created phase counts as current. Because this entry requires that match, a phase the run plan marked `drifted` must be refined in this run, which re-bases it, before coverage runs.

If any phase lacks a spec or its hash drifted, the run ends after `G6` as `PARTIAL`: the coverage step is not run, and the summary names every missing or drifted phase. A subset run never decides new phases.

### 3.1 Coverage Ledger

Delegate to one `auditor`.

- First merge every `Baseline Amendments` row recorded by the phase audits into `RUN/00-architecture-baseline.md`: append only, never renumber an existing id.
- Build one row per amended baseline surface: `surface | kind | evidence source | owner phase | block | coverage | risk`. Read the block id from the spec's `### {n}` headings; `S3` guarantees every content phase has a spec, so no legacy-task fallback applies.
- Use the coverage vocabulary `covered | partial | uncovered | unowned-by-design`.
- `unowned-by-design` has no owner, and its risk cell names the phase that deliberately excludes the surface.
- Totals must reconcile with the amended baseline. List the uncovered surfaces explicitly.
- Write `RUN/coverage/10-ledger.md`.

`G7` passes when every recorded amendment is merged into the baseline with existing ids unchanged, every amended surface has exactly one ledger row, the totals reconcile with the amended baseline, the uncovered list is explicit, `Provenance` lists every phase in the run with its spec path, its `derived_from`, and whether its `origin_sha256` matches its phase task's current hash — a created phase reading `created` / `—` — and every row's owner, block, and evidence source resolve, except an `unowned-by-design` row, whose risk cell instead names the phase that excludes the surface.

### 3.2 Coverage Review

Delegate to three independent `researcher`s, one per lens. Give each the ledger and the baseline, and none of the others' outputs. Each answers only whether an `uncovered` surface needs a new phase or belongs to an existing one, one verdict per surface: `extend {NN} b{n}`, `new phase {theme}`, or `no action {reason}`. No detailed review of existing phases, and each writes only its own lens artifact under `RUN/coverage/`.

- `domain` — domain workflows, data lifecycle, aggregation and storage semantics, retention and partial-data behavior.
- `operations` — deployment, process topology, configuration and secrets, authentication and authorization boundaries, external integrations, failure and recovery.
- `client` — client tier, API and DTO contracts, presentation contract, cross-layer consistency.

`G8` passes when all three lens artifacts exist, one per `domain`, `operations`, `client`, each carrying one anchored verdict per `uncovered` surface in the fixed vocabulary and no line for any other coverage value.

### 3.3 Consolidation

Delegate to one `validator`.

- Compare the three lens reports, reject any theme that duplicates a surface an existing phase owns, and decide every `uncovered` ledger surface exactly once. Three outcomes are legitimate: `extend {NN} b{n}`, `new phase {theme}`, `no action {reason}`.
- `no action` is used only when neither other outcome is admissible; the surface stays `uncovered` and is reported as an accepted gap.
- An extension is admissible only when the destination block's existing specialization already covers the surface class; name that block. A surface whose extension fails that test at `G5` returns to this stage as `new phase`.
- A new phase is admissible only when the surface is owned by no phase and has an evidence anchor, at least two of the three lenses name the theme, the validator concurs, an unused findings-ID prefix is available, and the number is the lowest unused number and never `99`. The user approves at `S3.4`.
- Write `RUN/coverage/14-consolidation.md` with the decision set, rejected proposals naming the failing criterion, and the admission table.

`G9` passes when every `uncovered` surface has exactly one decision from the three outcomes, every `extend` names a destination block that passes the specialization test, every `new phase` satisfies each admission criterion with its number and prefix, every `no action` states its reason, and every rejected proposal carries the failing criterion.

### 3.4 Decision Implementation

- If the decision set holds only `no action`, record the explicit `no new phases` outcome in the summary citing `14-consolidation.md`; nothing is created and `S3.5` still runs. Ask the user when a decision proposes a new phase, and the tech-lead then appends the `G10` row to `## Checkpoints`; an `extend`-only set needs no approval, and the tech-lead writes `not required` in that same table for it. Create or extend nothing before the answer.
- **new phase** — one `researcher` writes `02-recommendation.md` with `source: new phase`, no `source_sha256`, every block disposed `add` and carrying an `implements` row of `14-consolidation.md`, the theme, surfaces, number, and prefix fixed by that row, and `## Spec Scaffolding`: Purpose, Scope Boundaries, Severity Taxonomy, and Report Output naming the findings path, ID prefix, and `TEMPLATE`.
- **extend** — one `auditor` first snapshots the destination spec to `RUN/phases/{NN}-{name}/extension/00-source.md` and records in it the destination spec path and that spec's `sha256` at snapshot time; then one `researcher` writes `extension/02-recommendation.md` with `source` set to the destination spec path, `source_sha256` equal to that recorded hash — checked at `G3`, because no conformance artifact exists for an extension — every block disposed `add` or `modify`, `implements` citing the consolidation row, the admissibility statement that the destination block's specialization already covers the surface class, and `## Spec Scaffolding` whose Scope Boundaries state what the extension adds. All `extend` decisions targeting one phase are implemented in one extension pass, which writes only the `extension/` set: a phase refined in this run keeps its base set untouched and holds both sets. A refined recommendation inherits its scaffolding from the source.
- The spec and delta are written exactly as in `S2.3` — the delta at `extension/03-delta.md` — and the phase is validated exactly as in `S2.4`, writing `extension/04-validation.md`; `G4` and `G5` apply unchanged, and a `REWORK` returns it under the same two-round cap. An extension that fails the specialization test at `G5` returns to `S3.3` as `new phase`.
- The tech-lead writes the registry row only after that phase reached `ACCEPT`, never before. A refined or extended phase gains no row.
- `S3.4` contributes to `G10`; nothing here is green until `S3.5` passes, and `S3.5` is green only with an `ACCEPT` verdict.

### 3.5 Set-Level Validation

Delegate to one `validator`.

- Confirm the whole set stays consistent: blocks distinct, no duplicated ownership, cross-phase block references resolve, numbering and prefixes correct.
- Confirm every decision in `14-consolidation.md` is implemented or explicitly rejected.
- Write `RUN/coverage/15-set-validation.md`.
- Route a set-level defect that is not a consolidation decision back to the affected phase's `S2.3`/`S2.4` under the same two-round cap.

`G10` passes when every decision is implemented or explicitly rejected, `15-set-validation.md` records the verdict `ACCEPT`, every deferral resolves, and the user decision from `S3.4` is recorded — in `## Checkpoints` when `14-consolidation.md` proposes a new phase, and as `not required` in that same table and in `15-set-validation.md` when the set holds only `extend` and `no action` decisions.

## 4. Final Integrity

The tech-lead verifies, without editing anything:

- `git status` and a content diff show that this run introduced no change outside its write set: no run-authored diff appears under `.agents/skills/`, `.kilo/`, `.codex/templates/`, source, tests, or `docs/`. Developer changes that predate the run are disclosed in the summary and never attributed to it. Line-ending-only changes are not content changes.
- The artifact count per category holds: every refined phase holds all five artifacts, every extended phase holds its four `extension/` artifacts, every created phase holds `02`, `03`, `04` and no conformance artifact.
- The registry agrees with the specs on disk, and no refined or extended phase gained a row.
- Write `RUN/run-summary.md` from section 6.

`G11` passes when the run's write-set diff is clean, the artifact count per category holds, the registry agrees with the specs on disk, and `run-summary.md` is written.

## 5. Stalls, Retries, Stop Rules

- Resume an interrupted session by `sessionID`; never launch a duplicate.
- A session is stalled when it reports no completion and its target artifact does not grow across two checks separated by another completed result, or it exceeds a reasonable wall-clock bound: auditor ~20 min, researcher ~15 min, docs-specialist ~15 min, validator ~25 min.
- On a stall: send one same-session completion request; if there is no progress, start one fresh-session retry; if that fails, escalate with the phase, artifact, and attempts. At most 3 attempts per artifact (original + 2 retries). Do not busy-poll: use completion notifications and a bounded number of explicit artifact checks.
- An artifact is amended only by its writer. Re-run the structural gate on any late write; if it diverges from an already accepted artifact, keep the structurally complete version and record the divergence.
- A phase whose source hash changed after the run plan is invalidated: it stops at its current stage, is never accepted, and the run is reported `PARTIAL` in this section and in the summary.
- Keep completed artifacts. Partial work is reported as `PARTIAL`, never as success.

## 6. Final Result

`RUN/run-summary.md` states:

- refined, extended, and created phases separately, each with its spec path, and every extended phase with its `extension/` artifact path under `RUN/phases/{NN}-{name}/extension/`;
- blocks counted per verdict across the refined phases of the run, `KEEP` included, and the blocks added by extensions and created phases;
- new phases with their numbers, prefixes, and registry rows, or the explicit `no new phases`;
- coverage outcome: the ledger totals per `coverage` value, the surfaces left `uncovered`, and every accepted gap;
- rejected lens proposals with the reason for each;
- retries and stalls, per artifact, and infrastructure deviations from `S0`;
- the baseline's `Limits`, cited as the run's own limits;
- invalidated phases, any phase left `PARTIAL`, and remaining unresolved items.

The run is complete only when every gate `G0`–`G11` is green. A run that stopped early is `PARTIAL` and names the gate it stopped at and the deviation that caused it.
