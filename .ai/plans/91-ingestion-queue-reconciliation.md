# 91 — Ingestion queue reconciliation with the shipped acceptance record

## Header

| Field | Value |
| --- | --- |
| Plan | 91 (next free number; `.ai/plans/` holds `85`, the two `86-*` plans, `87`, `88`, `89`, `90`) |
| Worktree / revision | `C:\py_dev\mkobi\.worktrees\hidden-wizard` · authored at `4591e2f9`, clean tree |
| Milestone PA-ING-06 | *Ingestion capacity, locks and residence* — **already registered** in `.ai/roadmap.yaml` (`owner: implementor`, `review_by: 2026-12-22`, `plan: .ai/plans/86-ingestion-artifacts-execution-plan.md`). This plan creates no roadmap row and changes no field of the existing one. It does not accept the milestone. |
| Serves | task `293` only. This plan produces no new task and re-scopes none. |
| Inputs (read, not restated) | task `293` and its three `amendments:`; plan 86 `Acceptance record`, `Task index`, `External dependencies and release gates`, `Blocked / external items`; plans 87, 88, 90; `.ai/tasks/done/{259,260,261,262,263,264,265,266,267,268,269,270,271,272,273,274,275,276,277,278,279,280,281,283,284,291,297,318}-*_DONE.yaml`; `docs/00-overview/decision-register.md` row `X-7`; `docs/ROADMAP.md` Now block; `.ai/tools/roadmap.py` (`OPEN_QUEUES`, `MEMBERSHIP_QUEUES`, `done-status`, duplicate-prefix rule) |
| Acceptance evidence | One commit whose `--stat` lists only `.ai/tasks/**`, `.ai/plans/86-ingestion-artifacts-execution-plan.md`, `.ai/plans/{87,88,90}-*.md` and `docs/ROADMAP.md`; `.\Makefile.ps1 roadmap-check` → `verdict: 0 fail, N warn (exit 0)`; the post-move `todo/` listing; `git diff --numstat` per file class; the four protected plan-86 amendment blockquotes byte-identical to `HEAD` |
| Authoring contract | [development-process.md › Plan authoring](../../docs/00-overview/development-process.md#plan-authoring) |

This plan carries no task status, no roadmap table and no milestone state. Task state lives in the task files; milestone state lives only in `.ai/roadmap.yaml`.

The plan serves a milestone that already exists, so contract item 2 is satisfied by confirmation rather than registration. Item 4 is satisfied by §5, which names, per acceptance criterion of task `293`, the artifact that proves it.

---

## 1. Fixed decisions

These are rulings this plan executes. None is reopened during execution.

| # | Ruling | Rejected alternative |
| --- | --- | --- |
| **D1** | **Closure is by queue location.** The 20 owner tasks of accepted blocks keep `status: pending` and gain one appended `acceptance_note:` each (259, 260, 261, 262, 263, 264, 267, 268, 269, 270, 271, 272, 273, 274, 275, 276, 277, 278, 281, 284). The note names the Tech Lead acceptance date 2026-12-09 and the commit(s) plan 86's Acceptance record cites; for B07's six tasks it also names the resolved fixes. No other field of those files is edited. | Normalising `status` to `done` on 20 files: plan 87 D15 (`§4`) reserves that write to a validator or the maintainer at an acceptance gate, and `docs/00-overview/development-process.md` §Task lifecycle records the same reservation. The queue convention is location-based; `.ai/tools/roadmap.py` treats `done/` as finished and emits `done-status` warn-only. |
| **D2** | **283 and 280 are corrected exactly like 279** (`done/279-…_DONE.yaml`): `blocked_by: []`, the old blocker text retained under a labelled `blocker:` history key, and an attributed `record_correction:` note naming the shipped commits and the `X-7` discharge. `status`, `description`, `acceptance_criteria`, `ownership`, `files`, `source_*` are not touched and the implementation is not re-verified. | Leaving the contradiction, or "re-verifying" the shipped blocks: both were accepted by plan 90's batch, whose record is the evidence. |
| **D3** | **Plan 86 is corrected in place only where fact changed.** The `B15b` and `B16` rows of the Acceptance record become `Accepted` with their landing commits and one line of what landed; the `B18` row keeps `Blocked` and loses only the shipped `OPS-017` clause. The `B15` row cell is **not** edited: its "B15b remains blocked … do not deploy this tree" clause is superseded by a **new** attributed amendment placed immediately after the existing B15b-prerequisites amendment. The four protected discharge notes (`External dependencies and release gates` X-7 note, `B15b` prerequisites note, the Acceptance-record B15b note, the Task-index `283` note) stay byte-identical. | Rewriting the B15 row or the four discharge notes: plan 90 §5 protects them as the amendment of record, and the historical text is the record of a decision that was in force. |
| **D4** | **The Task index names reality.** Every row points at the file that exists: `done/<stem>_DONE.yaml` for all done rows, `todo/282-validate-joint-ingestion-release.yaml (blocked: external stack + plan 11 evidence)` for 282, `done/266-repair-legacy-numeric-dimension-data_DONE.yaml (cancelled — amendment)` for 266. The four columns stay `Task \| Block \| Milestone \| Folder`. | Keeping the queue names (`todo`, `cancelled`, `plan (external gate)`): `roadmap.py` has `OPEN_QUEUES = {"todo"}` only, so `cancelled` and `plan` name queues that do not exist. |
| **D5** | **Plans 87, 88, 90 keep their history and gain dated amendments.** Each stale statement named in §3C gets an attributed `2026-12-09` amendment citing this plan; the original sentence stays as the record of what was decided when it was written. | Replacing the stale sentences: it erases the state the batch was planned against and cannot be reviewed against `git log`. |
| **D6** | **`done/291` and `done/297` get a one-line superseding note** recording that task 266 was cancelled on 2026-12-09, mirroring the `supersedes:` note `done/265` already carries. | Editing the description (291) or the `out_of_scope` bullet (297): both are the record of the ruling at the time and are cited elsewhere. |
| **D7** | **Task 293 is repaired and then moved by the same commit**: `files:` repointed to real paths, the superseded `changes:` entry marked, the false 295 attribution corrected, the `status: done` write authorised by this plan, and an `acceptance_note:`. | Moving 293 as-is: its `files:` names `todo/266-…`, which does not exist, so it is un-dispatchable in exactly the F-8 way plan 90 already repaired once. |
| **D8** | **`docs/ROADMAP.md` is regenerated with `.\Makefile.ps1 roadmap-render`** in the same commit, after the 293 move. | Hand-editing the Now block: `roadmap-check` compares the region byte-for-byte against `render` and would FAIL. |
| **D9** | **The `X-7` register row is verified, never invented.** It is `active` because the register vocabulary has no "discharged" value and `active` means "ruling in force". No status value is written. | Adding a `discharged` state to satisfy a reader: the register's closed vocabulary is a maintainer decision, not this plan's. |

**Outside this plan.** `210`, `216`, `252`, `309`, `314`, `315`, `316`; `.ai/tasks/validation/*`; every `.ai/roadmap.yaml` field; `docs/00-overview/development-process.md` (its `plan/` drift at the `Checks` section, and its still-current "2 `done/` files carry `status` other than `done`" sentences in `Current state` and `Task lifecycle`, are **recorded as follow-up observations for the maintainer**, not corrected here).

---

## 2. Execution shape

### 2.1 One implementor, one commit

Everything in §3 is bookkeeping over state that already exists: no source, no test, no behaviour, no acceptance criterion. Task 293's own third `changes:` entry requires the plan index and the regenerated Now block to land *in the same commit* as the closes, so the shape is **one implementor and one commit**.

Sequencing inside that commit is fixed:

```
A  (20 acceptance notes)   ─┐
B  (283/280 + 291/297)     ─┴─>  C  (plans 86, 87, 88, 90)  ──>  D  (293 hygiene + move)  ──>  E  (roadmap render)
```

`A` and `B` are independent and may be done in either order. `C` depends on `A` and `B`: plan 86's rows and plans 87/88/90's amendments must state the post-correction queue, and plan 86's Acceptance record is the source of the commits `A` cites. `D` depends on `C`: 293's `files:` list is refreshed to name the surface `A`–`C` actually write. `E` depends on `D`: the Now block's open-task count for PA-ING-06 changes only when 293 leaves `todo/`.

**Second-commit option, rejected.** A follow-up `docs(roadmap):` commit carrying only the render was considered for traceability and is rejected: the render is a consequence of `D`, so any split leaves an intermediate tree in which `roadmap-check` FAILs on its "Now block differs from render" rule. A single commit is the only shape in which every commit's tree is green, and the region is generated, so its provenance is the generator, not a separate diff.

This plan file itself is the dispatch artifact, not part of the implementor's work: it is committed by the orchestrator when the block is dispatched, so the implementor's `--stat` (§5 criterion 6) never contains `.ai/plans/91-*.md`.

### 2.2 Preconditions verified at `4591e2f9`

Recorded so the implementor does not re-derive them, and as the claim list the validator re-checks:

1. No accepted block has an open owner task: 259–284 (except 282) and 318 are all under `.ai/tasks/done/`; the only PA-ING-06 file in `todo/` other than the reconciliation task 293 itself is 282.
2. Plan 86's Acceptance record still marks `B15b` (283) and `B16` (280) `**Blocked**` with no commit, and the `B15` row still says "B15b remains blocked … do not deploy this tree". The work shipped at `9711de34` + `e448766a` (283, moved at `02164ca4`) and `dd0d87f1` (280, moved at `489668f5`).
3. `roadmap.py` defines `OPEN_QUEUES`/`MEMBERSHIP_QUEUES` as `{"todo"}`, so the index's `cancelled` and `plan (external gate)` cells name queues that do not exist.
4. 283 and 280 are `status: done` and still carry a non-empty `blocked_by` asserting `X-7` / "283 must land first".
5. 282's `blocked_by` is accurate: a live constrained-volume production-shape stack plus the plan 11 capacity-measurement evidence. `OPS-017` has shipped (`upload.spool_dir`, `upload.spool_parser_slots`, `upload.spool_capacity_bytes` and their validators in `src/mkobi/config.py`). `tests/test_container_legacy_upload_residence.py` exists (`0ef5b0da`).
6. 20 done ingestion tasks carry `status: pending` and none carries an `acceptance_note:`; `roadmap-check` exits 0 with 46 warns.
7. Of the 26 rows in plan 86's Task index, 23 name `todo` for files that are in `done/`, 266 names `cancelled`, 282 names `plan (external gate)`, and only 265's row is correct. **Correction to the pre-execution audit's "22 of 27"**: the table has 26 rows and 23 stale `todo` cells. The implementor repairs **every** row against the filesystem, never a count.
8. `docs/ROADMAP.md`'s Now block reports PA-ING-06 with 2 open tasks; closing 293 makes it 1.
9. Register row `X-7` / `ART-201` sits at `docs/00-overview/decision-register.md:153` (not `:152`, which is the preceding `browser-evidence-guide` row) and is discharged in substance.
10. `X-8` ("operations reserve decision") has **no** register row and is not shipped: it stays a maintainer input and may be named as one.

---

## 3. Blocks

Invariants that hold for every block, checked once (§6): no `src/`, `tests/`, `docs/`-product or `.ai/roadmap.yaml` diff; no `git add -A`; no history rewrite; explicit paths only; semantic anchors only, no line-number instructions.

### Block A — Record the landing revision on the 20 accepted owner tasks

**Files** (one `acceptance_note:` appended to each, nothing else):

| Block | Tasks | Commits the note must cite |
| --- | --- | --- |
| B01 | 259, 260 | `ea95c0b2` + `ad32592b` |
| B02 | 261 | `8a1b3f69` |
| B03 | 262 | `b69f8f62` + `6262490d` |
| B04 | 263 | `8b178e90` + `27db1014` |
| B05 | 264 | `595bd0b6` + `05f0dbe0` |
| B07 | 267, 268, 269, 270, 271, 284 | `68a8005b` + `4f8d9c85` + `5dfa62b0` + `19ccbc39`, plus the resolved fixes named below |
| B08 | 272 | `871554e3` |
| B09 | 273 | `37bc3cc6` |
| B10 | 274 | `1f505515` |
| B11 | 275 | `e339fb1e` |
| B12 | 276 | `a79260ef` |
| B13 | 277 | `734a600a` |
| B14 | 278 | `47a93788` |
| B17 | 281 | `9844dab1` |

B06 (265) already records its acceptance through its own `amendments:` block, B15 (279) through its `record_correction:`, and B15b/B16 (283/280) through Block B. Those four are **not** in this block's file set.

**Semantic anchor:** the file's top-level key set, immediately after the last existing top-level key (never a line position). **Template** (identical shape in all 20):

```yaml
acceptance_note: >-
  Accepted by the Tech Lead on 2026-12-09 as part of block <Bnn> of
  .ai/plans/86-ingestion-artifacts-execution-plan.md, whose Acceptance record
  cites <commits>. Closure is by queue location: this file sits in done/ and its
  status field is unchanged (plan 87 D15). Task 293 records this note; it does
  not re-verify the work.
```

For 267, 268, 269, 270, 271 and 284 the note additionally states: "The block was accepted with fixes, all resolved: Compose cohort passthrough, the empty→`None` mapping, timezone-aware validation, and the two-tick survival test."

**Invariants.** Exactly one added key per file; every existing key byte-identical; `status` still `pending` in all 20; YAML parses as a mapping with the same key count plus one.

**Check that proves it.** `git diff --numstat` over the 20 paths reports deletions `0` for every file (a file whose last line lacked a trailing newline may show exactly one deletion, and that line must be byte-identical), and `Select-String -Pattern '^acceptance_note:'` returns exactly 20 hits across the 20 files.

### Block B — Correct the two self-contradicting records and the two stale cross-claims

**B1. `done/283-move-cleanup-sweep-to-configured-residence_DONE.yaml` and `done/280-align-staging-residence-config-and-docs_DONE.yaml`** (D2). For each: replace the multi-line `blocked_by:` block scalar with `blocked_by: []`; retain its exact text under a `blocker:` key with `attributed:` naming the task file before this correction (a `date:` is deliberately omitted: neither file dates the claim, and 279's `date: 2026-12-08` records a claim its own text dates); add:

```yaml
record_correction:
  date: '2026-12-09'
  attributed: 'Tech Lead; plan 91 (D2), .ai/plans/90-residence-sweep-and-config-alignment.md §6.1 (F-10)'
  note: >-
    The prerequisite this record named is satisfied and the block shipped:
    283 at 9711de34 + e448766a (moved at 02164ca4), 280 at dd0d87f1 (moved at
    489668f5). X-7 is discharged at the X-7 row of
    docs/00-overview/decision-register.md, and no file names it as a blocker any
    more. The blocker: block above is retained as the historical statement it
    was, never as current state. status, description, acceptance criteria,
    ownership and files are unchanged; verification of the implementation is the
    batch record's, not this correction's.
```

**B2. `done/291-…_DONE.yaml` and `done/297-…_DONE.yaml`** (D6): append an `amendments:` entry (both files lack the key):

```yaml
amendments:
  - date: '2026-12-09'
    attributed: 'Tech Lead; plan 91 (D6), register row D-05-Q'
    supersedes: >-
      The sentence naming task 266 as the owner of the legacy numeric-dimension
      catalog/repair is void: task 266 was cancelled on 2026-12-09 as not
      applicable — there are no legacy or production dashboards and DP-205 was
      never observed on stored data. Nothing owns that repair, and no work is
      deferred to it.
```

**Invariants.** 283/280: `status: done` unchanged, `description`/`acceptance_criteria`/`ownership`/`files`/`source_*` untouched, `blocked_by` present exactly once and empty. 291/297: `status` unchanged (`done` and `pending` respectively), `description`/`out_of_scope` untouched. 297 already carries the recorded F-01 move exception (plan 87 §Validation record); this addition does not restore `check_task_move.py verify` and that is expected, not a defect.

**Check that proves it.** `git diff --numstat` for the four files: deleted lines appear only inside the old `blocked_by` block (283/280), and the only additions are `blocked_by: []`, the `blocker:` block, `record_correction:` / `amendments:`. `git diff` for 283/280 shows no hunk touching a `status:`, `description:` or `acceptance_criteria:` line.

### Block C — Reconcile plan 86's two tables and correct plans 87, 88, 90

**C1. `.ai/plans/86-ingestion-artifacts-execution-plan.md`** (D3, D4).

- Acceptance record, `B15b` row → `Accepted` | `9711de34` + `e448766a` (moved at `02164ca4`); one line: the sweep resolves from the configured residence plus the guarded flat compat base, never descends into `users`, is regular-file only, creates nothing, makes the single `tests/conftest.py` edit and migrates the ten helper fakes.
- Acceptance record, `B16` row → `Accepted` | `dd0d87f1` (moved at `489668f5`); one line: the ten residence documents corrected, one Compose residence value injected with `queue-metrics` kept distinct, the alias docstring and consumer metadata corrected, catalog regenerated.
- Acceptance record, `B18` row → `Blocked` retained; the `OPS-017` clause is corrected to shipped (`src/mkobi/config.py` spool settings and their validators), and the remaining prerequisites are named as the plan 11 `PERF-208`/`PERF-209` measurement and reserve, plus the `X-8` operations value (no register row; maintainer input).
- The `B15` row cell is **not** edited.
- A **new** attributed amendment is inserted immediately after the existing `> **Amendment — … `B15b` prerequisites cleared …**` blockquote and before the `**Final integration validation:**` paragraph: it supersedes the `B15` row's "do not deploy this tree before B15b/B16/B18" clause and the earlier note's "No block status is changed by this note" position, names the two landing commits, records that the `OPS-017` line of `Blocked / external items` is likewise historical, and states that milestone state is still the registry's.
- Task index: all rows repointed per D4.

**C2. `.ai/plans/87-ingestion-closeout-and-residual-fixes.md`** (D5): one attributed `2026-12-09` amendment immediately after the `### Exclusions and reasons` table, correcting its `252, 280, 282, 283` row — 280 and 283 are delivered by plan 90 and closed in `done/`, 282 is the only open ingestion gate, and 252 remains maintainer-blocked.

**C3. `.ai/plans/88-identity-access-and-client-closeout.md`** (D5): one attributed amendment immediately after the same table, correcting (a) the header's "PA-ING-06 … served by 279 only" cell — the milestone's remaining open task is 282, and 283/280/318/279 are closed; (b) the `283` row — delivered at `9711de34`/`e448766a`, not `X-7`-blocked; (c) the `280` row — delivered at `dd0d87f1`; (d) the `282` row — the container test file exists since `0ef5b0da`, so the remaining inputs are the live stack and the plan 11 evidence only.

**C4. `.ai/plans/90-residence-sweep-and-config-alignment.md`** (D5, D9): two attributed amendments. (i) After the §1.2 table: its `282` row's clause "(iii) `280` must land first, which is itself behind `283`" is void — 280 landed; the remaining inputs are (i) and (ii) alone. (ii) At the end of §6.2: the `X-7` register row is at `docs/00-overview/decision-register.md:153`, not `:152`, and `todo/266` is `done/266-repair-legacy-numeric-dimension-data_DONE.yaml` (cancelled 2026-12-09).

**Invariants.** The four protected plan-86 blockquotes are byte-identical to `HEAD`. No original sentence of plans 87/88/90 is deleted, re-dated or reworded. Inside plan 86's tables only the `B15b`, `B16` and `B18` acceptance-record rows and the Task index's path cells change; the new amendment is additive. Plan 86 gains exactly one `> **Amendment —` block; 87 and 88 gain one each; 90 gains two.

**Check that proves it.** `Select-String -Pattern '^> \*\*Amendment'` over plan 86 returns five hits, of which the first four are byte-identical to `git show HEAD:.ai/plans/86-ingestion-artifacts-execution-plan.md`; every path named in the corrected Task index satisfies `Test-Path`, and no row names `todo/` for a task that is in `done/`.

### Block D — Repair task 293 and move it to `done/`

**File.** `.ai/tasks/todo/293-reconcile-ingestion-queue-with-acceptance-record.yaml` → `.ai/tasks/done/293-reconcile-ingestion-queue-with-acceptance-record_DONE.yaml` (a **move**: the `todo/` path must not survive in any form).

Edits, in this order:

1. `files:` — repoint the 266 entry to `.ai/tasks/done/266-repair-legacy-numeric-dimension-data_DONE.yaml`; keep the 282 entry but state it is a read-only verification target whose `blocked_by` is untouched; keep the `X-7` register entry as a verification target at `docs/00-overview/decision-register.md` row `X-7`; **add** the files Block A writes (the 20 owner tasks) and Block B writes (283, 280, 291, 297), so the list names the surface produced and not only the surface read.
2. `changes:` — prefix the third entry ("Keep B15b (283), B16 (280) and B18 (282) open …") with an inline marker naming it superseded on 2026-12-09 by `amendments[1].scope_correction`, leaving its text intact as the record it was.
3. `out_of_scope:` — correct the false attribution: task 295's commit `873d3343` does not touch 282, so 282's `blocked_by` is verified here and not edited by anyone; the entry says so instead of crediting 295.
4. `status: done` (authorised by D7 of this plan) and an `acceptance_note:` naming the Tech Lead acceptance date 2026-12-09, this plan, the commit of the bookkeeping change, and that 282 stays blocked.

**Invariants.** `id`, `title`, `roadmap_milestone`, `depends_on: ['295']`, `priority`, `acceptance_criteria`, `tests_to_run`, `ownership`, `description`, `goals`, `source_*` and all three `amendments:` entries are unchanged apart from the marker in step 2. The filename is `<stem>_DONE.yaml`. No numeric prefix `293` exists twice under `.ai/tasks/`.

**Check that proves it.** `Get-ChildItem .ai/tasks -Recurse -Filter '293-*.yaml'` returns exactly one file, under `done/`, with the `_DONE` stem; `Test-Path .ai/tasks/todo/293-*` is false; `git status --porcelain` shows the deletion and the addition rather than two copies.

### Block E — Regenerate the roadmap Now block

**File.** `docs/ROADMAP.md`, inside the `<!-- BEGIN:now -->` / `<!-- END:now -->` markers only.

**Sequencing.** Run `.\Makefile.ps1 roadmap-render` **after** the Block D move and before staging. Running it first leaves the PA-ING-06 open-task count at 2 and the subsequent check FAILs.

**Invariant.** The only semantic change inside the region is PA-ING-06's open-task count 2 → 1; its `Next action` cell still names 282; every other milestone row is unchanged. Nothing outside the markers is touched.

**Check that proves it.** `git diff -- docs/ROADMAP.md` shows a hunk confined to the region and, within it, one changed cell; then `.\Makefile.ps1 roadmap-check` exits 0 with `0 fail`.

---

## 4. Required agents

| Agent | Required | Why |
| --- | --- | --- |
| `implementor` | **1, once** | Owns the single bookkeeping commit: Blocks A → E, the checks in §6, and the commit. Stages explicit paths only; never `git reset`/`checkout`/`--amend`. |
| `validator` | **1, after the commit** | Plan completeness (every block delivered as specified), record/queue agreement, `roadmap-check`, unrelated-change review, and confirmation that no acceptance criterion was relaxed. Read-only. |
| `auditor` | not required | The pre-execution audit is complete and its findings are verified preconditions (§2.2). |
| `researcher` | not required | No approach is open: every choice is a file fact or a Tech Lead ruling. |
| `planner` | not required | This document is the plan; the work produces no task. |
| `docs-specialist` | not required | The documentation surface here is queue and plan bookkeeping that must land in the same commit; splitting it into a second lane would break the single-commit invariant. The generated Now block is produced by its generator, not authored. |

Maximum concurrent subagents: two. The implementor never runs in parallel with the validator.

---

## 5. Acceptance criteria of task 293 → the artifact that proves each

| # | Criterion (task 293) | Proof |
| --- | --- | --- |
| 1 | Every accepted block has its owner task closed with the landing revision recorded, or is explicitly re-opened with the missing work named. | **Under D1, "closed" means "in `done/`" and "the landing revision is recorded" means "the task file itself names the commits."** Proof: `.ai/tasks/done/` holds a `_DONE` file for each of the 20 ids in the §3A table, each carrying an `acceptance_note:` that names 2026-12-09 and its block's commit(s) (`Select-String -Pattern '^acceptance_note:'` returns 20 hits over exactly those 20 files); 265 (B06) and 279 (B15) already record theirs; 283 (B15b) and 280 (B16) record theirs in their `record_correction:` note; no accepted block's owner remains in `todo/`. |
| 2 | No task claims a prerequisite that has shipped: 282 and 283 no longer name `OPS-017` spool work or `PERF-205` sweep offload as outstanding. | Quoted post-change `blocked_by` of both files: `283` is `[]` with the old text under `blocker:`; `282`'s text states `OPS-017` has shipped and names only the live stack and the plan 11 evidence. `Select-String -Pattern 'OPS-017\|PERF-205'` over `.ai/tasks/todo/*.yaml` and `.ai/tasks/done/28{0,3}-*` returns hits only inside historical labels and attribution lines, never as a stated outstanding blocker. |
| 3 | The blocked set is exactly the genuinely blocked work; each open blocker is satisfiable by an external action or another task. | Full `Get-ChildItem .ai/tasks/todo` listing: `{210, 216, 252, 282, 309, 314, 315, 316}`. The only PA-ING-06 open task is 282, and 282's `blocked_by` names two external inputs — a live constrained-volume production-shape stack (operator) and the plan 11 capacity measurement (plan 11 producer) — neither of which is a phantom and neither of which any in-repo task can supply. 266 is in `done/` as a cancellation with its maintainer ruling, not as a blocked gate. |
| 4 | No acceptance criterion is relaxed: closing records shipped evidence, an unproven criterion stays open. | `git diff -U0` over the 20 files shows only `+` lines and no line containing `acceptance_criteria`, `goals`, `description` or `ownership`; 282's criteria and `blocked_by` are untouched; 283/280 keep their criteria verbatim; 293's own criteria, `tests_to_run`, `depends_on` and `priority` are unchanged. 282 stays `status: blocked`. |
| 5 | `.\Makefile.ps1 roadmap-check` exits 0, and the plan's task index matches the queue. | `verdict: 0 fail, N warn (exit 0)` from the check, and `Test-Path` on every path named in plan 86's corrected Task index; no row names `todo/` for a task that is in `done/`, and no row names a queue that does not exist. |
| 6 | No production code, test or plan requirement is changed; state only. | `git show --stat` of the commit lists only `.ai/tasks/**`, the four reconciled plan files and `docs/ROADMAP.md`; `git diff --stat -- src/ tests/` is empty; `git diff -- .ai/roadmap.yaml` is empty. |

---

## 6. Verification the implementor must record

Run in this order, and paste the output tails with exit codes into the commit body:

1. `git diff --numstat -- .ai/tasks/done` — deletions `0` for the 20 Block A files; the four Block B files' deletions confined to the superseded block.
2. `Select-String -Pattern '^acceptance_note:'` — 20 hits in Block A's file set.
3. `Select-String -Pattern '^> \*\*Amendment' .ai/plans/86-*.md` — five hits, four byte-identical to `git show HEAD:…` (paste both).
4. `Get-ChildItem .ai/tasks -Recurse -Filter '293-*.yaml'` — one file, in `done/`.
5. `.\Makefile.ps1 roadmap-render`, then `git diff -- docs/ROADMAP.md` — hunk inside the markers, one changed cell.
6. `.\Makefile.ps1 roadmap-check` — `0 fail`, exit 0. Warns stay at their pre-change count (no `status` field is written anywhere, so no `done-status` warn is added or removed); a warn count that *changes* means a `status` field moved and the commit is defective.
7. `git show --stat` — the file set of §5 criterion 6.

The `.ai/roadmap.yaml` row for PA-ING-06 is **read** to confirm it exists and names plan 86; it is not written.

---

## 7. Risks and rollback

| # | Risk | Mitigation / rollback |
| --- | --- | --- |
| R1 | The Now block is stale because `render` ran before the move, or not at all, and `roadmap-check` FAILs on "Now block differs from render". | Run `render` last (§3E). Recovery: re-run `render` and recommit the region; never hand-edit it. |
| R2 | A render produced in a window where another lane changed the queue introduces unrelated churn into the region. | Inspect `git diff -- docs/ROADMAP.md` before staging. A diff beyond PA-ING-06's count → stop and report; the other lane's queue change is not this commit's to publish. |
| R3 | The 46 warn lines (the `done-status` class) are read as failures by the implementor, who then "fixes" `status` on 20 files. | The warns are warn-only and the check exits 0 (D1). Any `status` write is a scope violation the validator rejects; `git diff` showing a changed `status:` line is the detection. |
| R4 | 293 is copied instead of moved, and `roadmap-check` FAILs on "two task files sharing one numeric prefix". | Move, never copy: the `todo/` path must be gone from the same commit. Recovery: delete the `todo/` file in a follow-up rework commit; do not `git mv` over a half-done state. |
| R5 | The moved file loses the `_DONE` stem or gains a second numeric prefix. | Filename is `<stem>_DONE.yaml` with the existing stem unchanged; check 4 in §6 proves it. |
| R6 | A tightened edit rewrites one of plan 86's four protected discharge notes or a historical sentence in plans 87/88/90. | The amendments are additive and byte-comparison with `HEAD` is the gate (§6 item 3). Recovery: restore the note verbatim from `HEAD` and re-apply only the additive block. |
| R7 | Production code, a test, product documentation or `.ai/roadmap.yaml` enters the commit. | Explicit paths only; §5 criterion 6 diff is the gate. Recovery: revert the commit and re-stage — never `--amend` a pushed commit, never rewrite history. |
| R8 | 293's repair overreaches and re-scopes its own acceptance criteria while editing `files:`. | Only the four listed fields move (§3D); the criteria block must be byte-identical. |
| R9 | The register's `X-7` status is "corrected" to a value the vocabulary lacks. | D9: verify only, cite `:153`. A new status value is a register change, and only a maintainer adds a superseding row. |

Rollback for the whole plan is a single `git revert` of the one commit: it restores the previous plan text, queue and Now block together, because nothing outside those files was touched.

---

## 8. Definition of done for this plan

1. Blocks A–E delivered in one commit, in the order of §2.1, with the §6 evidence recorded.
2. Plan 86's Acceptance record reads `Accepted` for `B15b` and `B16` with their landing commits, its `B18` row no longer claims `OPS-017`, its `B15` deploy warning is superseded by a new attributed amendment, and its Task index names the files that exist.
3. Plans 87, 88 and 90 carry the dated amendments and lose no historical text.
4. `done/291` and `done/297` record the 266 cancellation; `done/283` and `done/280` carry `blocked_by: []` with their history retained; 20 owner tasks carry an `acceptance_note:`.
5. Task 293 is in `done/` with `status: done`, an `acceptance_note:`, a repaired `files:` list and no false attribution.
6. `.\Makefile.ps1 roadmap-check` exits 0, `docs/ROADMAP.md` is regenerated rather than edited, and no `src/`, `tests/` or `.ai/roadmap.yaml` byte changed.
7. The validator's report confirms plan completeness, record/queue agreement, the check result and the absence of unrelated changes; the register's `X-7` row is confirmed, not rewritten.

---

## 9. Execution record

Delivered and accepted on 2026-12-09. The plan produced three commits, each green on `roadmap-check` at the certified 46-warn baseline; the split is review history, not a second scope.

| Commit | Content | Why it exists |
| --- | --- | --- |
| `1e176074` | Blocks A–E: 20 `acceptance_note`s, 283/280 corrections, 291/297 cancellation amendments, plan 86 rows and Task index, plans 87/88/90 amendments, 293 repaired and moved, Now block regenerated. | The planned single bookkeeping commit (§2.1). |
| `d1de95f4` | Plan 86: the `B18` blocker set completed (startable production-shape stack), `OPS-017` shipment cited in full, `X-2`/`RG-3`/`PERF-205`/harness rows labelled historical, the `B15b` sweep shape corrected, the stale fixture count noted; 283/280 `blocker.attributed` corrected. | Validator finding F1: one commit stated the `B18` blocker set three ways and plan 86's version omitted the live stack — the exact defect this task exists to remove. |
| `a715ed59` | Plan 86: provenance of the `PERF-205` and `X-7` satisfactions corrected (283 consumed them) and the second stale `B15b` requirement sentence labelled; plan 87: the `X-8` value added to `282`'s inputs. | Validator findings N1–N3 from the rework, same record-precision class. |

**Validation.** Independent validator, two passes plus a confirmation: **PASS** on `9d952973..a715ed59`. All six criteria of task 293 met — criterion 1 under D1 (closure by location, the landing revision in each task's own `acceptance_note`); no criterion relaxed; the four protected plan-86 blockquotes byte-identical to `4591e2f9`; the union of touched paths is the certified 30 and no others; `git diff 4591e2f9..a715ed59 -- src/ tests/ .ai/roadmap.yaml` empty.

**Deviations recorded.** One implementor corrected the message of its own unpushed tip commit with `git commit --amend` after a here-string mistake; the anomaly was verified content-free (same tree, same parent, certified commits unchanged) and the briefs subsequently prohibited it explicitly. The plan's assumption that a new amendment would be the fourth blockquote in file order was wrong (it is the fourth of five by position, the Task-index note becoming fifth); the implementor followed the explicit insertion point and proved the substantive invariant — all four original blockquotes byte-identical.

**Open for the maintainer, not defects.** `todo/282`'s three external inputs (plan 11 `PERF-208`/`PERF-209` measurement and reserve derivation, the `X-8` value, a startable production-shape stack); the 46 `done-status` warns, whose normalisation is an acceptance-gate decision under plan 87 D15; and two document drifts left out of scope by §1 — `docs/00-overview/development-process.md`'s `plan/` queue sentence and its "2 `done/` files carry `status` other than `done`" claim, now understating 46.
