# 383 — Verify the canonical planning model, tooling seams and migration basis

- **Task:** `.ai/tasks/todo/383-research-canonical-planning-model.yaml` (research gate, milestone
  `PWF-01`, objective `OBJ-001`).
- **Pinned baseline:** `22e288e7505d529766348dcd0e21f64bae12551d`, branch
  `worktree/mkobi-gentle-falcon-2da92fff`, worktree `C:\py_dev\mkobi\.worktrees\gentle-falcon`.
- **Working tree at research time:** the bootstrap delta of the milestone itself (`.ai/roadmap.yaml`
  and `docs/ROADMAP.md` modified; `.ai/objectives.yaml`, plan 97, tasks 383–396 and
  `docs/roadmap/r-06-planning-workflow.md` untracked). No tracked file was written by this task; the
  only durable write is this report. Probes landed under the ignored `.ai/tmp/pwf01-383/`.
- **Role:** Researcher. No code, no task file, no milestone state, no Git mutation.

## 1. Verdict

**`go-with-changes`** — the fixed model can carry R01–R10, but three adjustments must be written into
the named task descriptions (and, for A3, into the plan's "Decisions already fixed" section) before
those tasks dispatch, because without them the model cannot produce the evidence its own acceptance
depends on.

| # | Adjustment | Written into | Why it cannot wait |
|---|---|---|---|
| A1 | Add the **mutating** acceptance apply to the existing acceptance module and CLI: guarded append of the milestone archive row and its receipts block, purge preflight over the deletion set, idempotent retry and interruption recovery through 387's journal. Delete the two sentences that currently leave it unowned: 391 `out_of_scope` ("the append belongs to 395's retention work") and 395 `out_of_scope` ("That is the acceptance gate's job after 396"). | **391** (+ the reciprocal sentence in 395). Plan decision 2 already fixes the receipt shape in the archive, and Phase 0 Q2 assumes "the acceptance pass" writes it; naming 391 as that pass leaves both texts consistent. | All three tasks decline it (391, 395, 396), so R09's activation half has no home; scenario A36 ("interruption between archive row and deletion") and A37's lifecycle step "milestone acceptance, cleanup" cannot be executed at all. See F36–F38. |
| A2 | In 386: (a) `milestone_next_action` must return the **explicit blocker/decision/acceptance action** whenever open work exists but none is ready, never the silent `-`; (b) add `docs/ROADMAP.md` to `files` and `render` to `tests_to_run`, because changing the ordering changes the generated Now cell and criterion 7 (baseline verdict) is otherwise unsatisfiable; (c) close the priority weight table over the vocabulary the corpus actually uses (`high`, `medium`, `normal`, absent) with a named fallback. | **386** | Measured: with readiness applied, `PA-ING-06` renders `-` while it has one open task and `TRR-02` switches `216` → `359` (`probe_now.py`). `roadmap.py:943-956` compares the Now region byte for byte, so the same commit must re-render, and R08 §4 forbids exactly the silent `-` that would appear first. |
| A3 | Replace "the single/one record that closed earlier under the legacy rule" with the set the plan's own dispatch rule produces: **383–388 certainly (six records), 389 too unless it closes under its own contract (seven)**, and state that the cutover therefore classifies **68 or 69** `done-status` records, not 62. | **395** (+ plan 97 "Temporary compatibility policy" end condition and "Decisions already fixed" item 11; + 389's description, which also says "383") | The plan binds the contract to "every task dispatched after 389 lands, from 390 onward" (plan `:66`). 384–388 dispatch and close in waves 2–4, before 389 lands, so they close under the byte-identical rule and each adds a `done-status` warning. 395's 62-row table and its "zero `done-status` warning left" criterion cannot both hold. See F54. |

Everything else in the fixed model survives scrutiny; the remaining findings are dispositions, not
model changes (§3). The corrected baseline figures this report uses are **17 broken anchors = 7
genuinely broken + 10 slug false positives** over **1023** relative links at HEAD; the Researcher's
"0 broken links" (§6, Q6) is wrong and is not used (§3 F03).

## 2. Model decision and rejected alternative

**The fixed model.** Five layers, each with one owner:

1. **Strict YAML loader** — a `yaml.SafeLoader` subclass that calls `flatten_mapping` first (a naive
   override breaks merge keys) and then refuses a repeated mapping key; a multi-document stream is
   refused for a record file. `SafeLoader` already rejects unknown and Python-object tags.
2. **Pydantic v2 records** — `ConfigDict(extra="forbid", strict=True)` at every level, dispatched from a
   `SCHEMA_VERSIONS` table, plus a third, post-load **uniqueness pass** (a parser that has already
   collapsed a duplicate key cannot be validated into finding it).
3. **Append-only archive receipts** — one fenced block per accepted milestone in
   `docs/roadmap/archive/<year>.md` (`milestone`, `satisfied_at`, `{id, outcome, replaced_by}`), which
   is also the retired-ID ledger.
4. **Locked and journaled writes** — OS-held single-writer lock, per-file old/new SHA guard,
   write-ahead journal with idempotent replay, `os.replace` on a temp file beside the target.
5. **Flat sibling modules** — `planning_state`, `planning_graph`, `planning_write`, `planning_render`,
   `planning_docs`, `planning_acceptance`, `planning_migrate` in `.ai/tools/`, with `roadmap.py` the only
   CLI, the only writer and the only renderer; one-way imports; no module imports `roadmap.py`.

**What it buys.** One home per fact becomes mechanical instead of promised: membership is derived from
`objective:`, receipts resolve retired ids, readiness has one implementation, and the projection is a
render of the same loader the check uses. It needs **no new dependency** (Pydantic 2.13.4 and PyYAML
6.0.3 are already installed and Pydantic is declared; `jsonschema` and `ruamel` are absent —
`probe_env.py`). It makes four currently inert facts (`depends_on`, `verifies`, task `blocked_by`,
`priority`) executable, and it makes a multi-file state change survivable without a database.

**What it costs.** Seven new modules and eight new test modules; a second schema layer whose
`strict=True` must model YAML 1.1 coercion (dates, `yes`, `0123`); a write protocol with a bounded
retry on this host; a compatibility window that keeps every new class at `WARN` until 395's cutover;
and **no static safety**, because `.ai/tools` is outside `ruff` and `mypy`
(`Makefile.ps1:2182,2194` scope is `src/`, `tests/`, `alembic/`) — the host-only tests are the only net.
`roadmap.py` is 1318 lines today and stays the only entry point (`probe_env.py`).

**The strongest alternative it beat.** The maximal-reuse, no-new-module option: keep everything inside
`roadmap.py`, validate with the strict loader plus **hand-written field checks** instead of Pydantic
models, store dependency receipts as a `satisfied_tasks` list **on the objective record**, and use
**git commits** as the interruption-recovery mechanism. It is genuinely attractive — zero new files,
zero new schema surface, and the loader research shows a loader-only design is workable.

It loses on four measured points, not on taste:

1. **Hand checks drift by hand.** The template already disagrees with 132 of 133 live files and 47 live
   fields are undocumented (Audit §3). A hand list drifts the same way and gives no `loc`-structured
   error, no machine-readable schema, no per-version dispatch. Pydantic's marginal cost is near zero
   because it is already a declared dependency.
2. **An objective-side receipt list is the forbidden inverse list.** `depends_on` targets are *task*
   ids; R02 explicitly forbids `satisfied_tasks`-style inverse membership, it duplicates terminal task
   state in a second home (the defect class R02 exists to remove), and it cannot cover a task with no
   objective. The archive block holds the same information in a home that already exists.
3. **Git checkpoints cannot make a working-tree write atomic** and require Git mutations the role model
   denies the planner/tech-lead; recovery would additionally depend on git being installed and the tree
   being clean.
4. **A monolith has no mechanical "one readiness implementation".** Extraction is what makes "no second
   `next_action`, no second renderer" checkable in review rather than promised in prose.

The receipts alternative's *home* survived; only its shape died. That is why the model keeps the archive
block and rejects the objective field.

## 3. Finding disposition table

Dispositions use exactly five values: `implemented by <task>`, `accepted bound`, `authorised rejection`,
`bounded deferral`, `explicit unknown`. Owners are the task or role that must act. Every quantitative
claim names its command. `probe_anchor.py` / `probe_anchor_head.py` / `probe_import.py` /
`probe_state.py` / `probe_now.py` / `probe_env.py` are the probes this task ran, all read-only, all
under `.ai/tmp/pwf01-383/`.

| # | Finding | Source | Disposition | Owner | Reason |
|---|---|---|---|---|---|
| F01 | `slugify` strips `_` (`roadmap.py:693-697`), so 10 anchors GitHub resolves are reported broken; GitHub's rule keeps `_` and adds `-1` suffixes for repeats | TL §6.1; re-measured (`probe_anchor.py`) | `implemented by 393` | 393 | The fix ships in the same task that widens the gate to `docs/**`, so the gate starts green instead of with 10 self-inflicted failures. |
| F02 | 7 anchors are genuinely broken under every algorithm: `SPEC.md#14-api-responsibilities-fastapi` ×4, `processing-api.md#data-models`, the deployment queue-telemetry anchor, `dashboards-api.md#filter-value-source` | TL §6.2; Audit §8; re-measured (`probe_anchor.py` → 7) | `implemented by 394` | 394 | 393 carries them as seven `KNOWN_BROKEN_ANCHORS` WARN rows with owner 394; 394 corrects the prose; 395 empties the list at cutover. |
| F03 | **Researcher §6 / Q6 was wrong: measured 17 broken anchors (7 genuine + 10 slug false positives), not 0, over 1023 relative links at HEAD (`probe_anchor_head.py`) and 1033 in the working tree (`probe_anchor.py`; +10 from the bootstrap's new track document and regenerated Now block)** | Researcher §6, Q6; corrected here | `accepted bound` | 396 | The milestone accepts 7 + 10 as the baseline bound. 393's declared list and 394's fix use these figures; the "clean baseline" claim is deleted rather than carried forward. |
| F04 | No docs-wide link/anchor gate: checks 7 and 10 cover only `docs/ROADMAP.md`, `docs/roadmap/**`, `.agents/skills/**` | Audit §8; Researcher Q6 | `implemented by 393` | 393 | Same reader, new scope, after F01. |
| F05 | No frontmatter check; `docs/README.md` and `docs/SPEC.md` carry none | Audit §8 | `implemented by 393` | 393 | Two documented exemptions (`FRONTMATTER_EXEMPTIONS`); 394 writes the inventory the class reads. |
| F06 | No offline Mermaid parser or renderer: `find_spec('mermaid'/'pymermaid'/'pydot'/'graphviz')` all `False`, no `frontend/node_modules/mermaid`, no `mmdc` | Audit §8; Researcher Q5; re-measured (`probe_env.py`) | `explicit unknown` | 392/396 | Render validity of the 20 existing blocks cannot be established here. Reported BLOCKED with owner and re-run steps, never passed (§4 L1). |
| F07 | Mermaid syntax in `docs/ROADMAP.md:49-58` is unverified and hand-written outside any marker | Researcher Q5 risk | `implemented by 392` | 392 | The Gates diagram is replaced only once the generated dependency graph provably covers it (392 `out_of_scope`), and 393 adds the structural validator. |
| F08 | No scheduler; `review_by` is only a WARN, so a review cadence cannot fail | Audit §8/S11; Researcher Q7 | `implemented by 393` | 393 | Local due record + mandatory report + overdue FAIL; hosted execution reported unproven (§4 L2). |
| F09 | Track documents are hand mirrors and have drifted: `r-03` says IA-01 `planned`, registry says `in-progress`; `r-04` says 5 conditions, registry has 6 | Audit §10.4 | `implemented by 394` | 394 | 394 converts them to navigation without divergent state; 395 reconciles the live rows. |
| F10 | Duplicate plan numeric prefixes `86`, `91`, `94`, `95` plus `codex/29` | Audit §3, §10.5 | `authorised rejection` | maintainer | `.ai/plans/` is a working artifact class deleted at acceptance; renaming eight files and their cross-references buys no requirement, and numbering restarts at 97 so no new duplicate is created. Covered by the plan's cosmetic-hygiene non-goal. |
| F11 | No YAML schema validation; `yaml.safe_load` silently keeps the last duplicate key | Audit §8; Researcher Q1 | `implemented by 384` | 384 | Strict loader + typed records + uniqueness pass; proven by the duplicate-key and merge-key tests. |
| F12 | YAML 1.1 coercion: `yes`→`True`, `0123`→`83`, `1:20`→`80`, `review_by`→`date` | Researcher Q1 | `implemented by 384` | 384 | `review_by` modelled as a date-accepting field; ids modelled as quoted strings with a pattern. |
| F13 | Template drift: 47 live fields absent from the template, 132 of 133 files would fail a strict template validator | Audit §3 | `implemented by 384` | 384 | `LEGACY_TASK_FIELDS` accepts the live set by name under `WARN`; 385 gives the template the real field set. |
| F14 | `blocked_by` is `list` (9) or `str` (5) — no typed union | Audit §3 | `implemented by 384` | 384 | Modelled explicitly, with one test per shape. |
| F15 | `task_template.yaml` is a two-document stream; a loader treats it as one mapping or throws | Audit §3; Researcher Q1 | `implemented by 384` | 384 | Read as a fixture of N documents; `templates/` stays excluded from the task scan. |
| F16 | 2 files lack `type` (`106`, `154`), `216` lacks `source_reference`, `291` lacks `priority` | Audit §12.7; re-measured (`probe_state.py`) | `implemented by 384` | 384/395 | Warned by the schema, dispositioned per record by 395. |
| F17 | `accepts_when`, `plan`, `depends_on`, `verifies`, task `blocked_by`, `priority`, `type` have zero code readers | Audit §6 | `implemented by 384, 386` | 384/386 | 384 parses them; 386 makes readiness and acceptance consume them. |
| F18 | `next_action` = lowest numeric prefix; TRR-02 advertises `216`, whose prerequisites `214`/`215` do not exist | Audit §6, §10.8 | `implemented by 386` | 386 | Readiness + priority ordering replace the prefix sort; the live cell changes (see F56). |
| F19 | No cycle, dangling, self, ambiguous or cancelled/superseded-prerequisite check exists | Audit §6 | `implemented by 386` | 386 | One integrity class with the ids and the required action. |
| F20 | 7 dangling `depends_on` references across 6 tasks (`210→234`, `216→214,215`, `028→098`, `106→105`, `154→153`, `187→186`) | Audit §10.6; re-measured (`probe_state.py` → 7 refs / 6 tasks) | `implemented by 386, 395` | 386/395 | 386 reports them as one WARN class; 395 resolves each as a receipt, a repaired reference with reason, or a visible blocker. |
| F21 | 62 `done/` files whose status is not `done` — structural, because `contracts.md:32` forbids editing the file and nothing else writes `status` | Audit §5 #14, §10.1 | `implemented by 389, 395` | 389/395 | 389 makes closure state-bearing with a protected digest; 395 classifies each record from git evidence. |
| F22 | `cancelled` is in `TERMINAL_TASK_STATUSES` but no file uses it and no procedure produces it | Audit §6 | `implemented by 389` | 389 | The closure contract supplies cancellation with authority, reason and date. |
| F23 | `check_task_move.py` has no tests | Audit §7 | `implemented by 389` | 389 | New host-only `tests/test_check_task_move.py`. |
| F24 | `check_task_move.py` compares the whole-file digest, so an authorised amendment is indistinguishable from tampering (312, 313) | Audit §7 | `implemented by 389` | 389 | Two digests: protected projection + whole record, with `LIFECYCLE_FIELDS` as the only permitted delta. |
| F25 | No acceptance, archive-append, reference-preflight or purge tooling exists; acceptance is a manual procedure | Audit §6/S8 | `implemented by 391` | 391 | **Becomes true only through A1**: without it the append is declined by 391, 395 and 396 alike (F36). |
| F26 | `write_document` uses `path.write_bytes` (truncate-then-write); no lock, journal or revision guard | Researcher Q3 | `implemented by 387, 392` | 387/392 | One write protocol; the renderer is its first mutating client. |
| F27 | On this host `os.replace` fails with `PermissionError` while a reader holds the target | Researcher Q3 | `accepted bound` | 387 | Temp file beside the target, writer lock, bounded retry, and `check` treating a transient unreadable file as environment (exit 2), never as clean. |
| F28 | No native skill-to-skill call exists; `plan-tasks` is invoked only by `validate-implementation`; `implement-plan-multiagent:21` implies authoring without it; the planner heuristics exist in five files | Audit §5, §7; Researcher Q4 | `implemented by 388, 390` | 388/390 | One procedure, callers state caller/mode/inputs/output/permission barrier, duplicated copies deleted, composition proven by a child trace plus a state delta. |
| F29 | `.opencode/agents/tech-lead.md` carries a broad `edit: *` allow, contradicting "the Tech Lead writes no task" | Audit §5 #12 | `implemented by 390` | 390 | Only the planning-contract lines are in scope; the wider permission matrix is runtime-tree consolidation (plan non-goal). |
| F30 | Prose drift in `development-process.md`: 2 vs 62 non-`done` files, the `.ai/tasks/plan/` scan claim, a `done/` rule the ritual makes unsatisfiable | Audit §8, §12.8 | `implemented by 385` | 385 | 385 corrects the three claims and states the one closure contract. |
| F31 | No documented inventory, owner per category, review cadence or ROADMAP legend | Audit §8/S11 | `implemented by 394` | 394 | Inventory and ownership published once in the existing overview document. |
| F32 | The historical `279↔283` cycle is resolved; the `282→318` edge is present | Audit §10.7 | `accepted bound` | 396 | Verified no-change; recorded here so it is not rediscovered as new work and re-checked at acceptance. |
| F33 | A02's premise that two live reports use `O3` is not instantiated | Audit §10.9 | `accepted bound` | 396 | The audit's live check stands; the finding is corrected, not inherited, and the correction is carried into the acceptance report. |
| F34 | Reused local finding ids (`VAL-04` in 7 artifacts; `O3`/`OI-3`/`OI-5`; `DP-10*` vs `DP-11*`) with no namespace | Audit §10.9 | `implemented by 384` | 384 | Source-qualified finding ids with per-source uniqueness in the objective `sources[]` record. |
| F35 | `THEISS-03` has no task, register row or acceptance gate; plan 92's "covered by delivered tasks" is an uncited assertion | Audit §11 H1 | `implemented by 395` | 395 | 395 backfills an objective with evidence or an explicit unknown (F48), so the residual is not closed by omission. |
| F36 | The acceptance **apply** is unowned: 391 says the append is "395's retention work"; 395 says it is "the acceptance gate's job after 396"; 396 says appending is out of scope | 391:139-141, 395:218-219, 396:207-209 (read here) | `implemented by 391` **after A1** | 391 | Currently no task writes the archive row, so C9 and A35/A36/A37 have no executing home. A1 names 391 as the acceptance pass the plan already assumes. |
| F37 | Scenario A36 ("interruption between archive row and deletion") and A37's "milestone acceptance, cleanup" step are listed for execution but have no implementation to exercise | Plan `:184-185`; 396:110-114 | `implemented by 391` **after A1** | 391/396 | 396 must not fabricate the mechanism it reviews; A1 gives it one. |
| F38 | The "receipts written only by the acceptance pass" assumption (Phase 0 Q2; plan decision 2 fixes the shape but names no writer) refers to an actor no task is | Plan `:45`; Researcher Q2 | `implemented by 391` **after A1** | 391 | The block shape is fixed and correct; only its writer is missing. 395's `write_receipts` covers migration-time receipts, not acceptance. |
| F39 | 24 unresolvable `source_reference` values: 20 into deleted `.ai/tmp` scratch, 1 at a non-existent audit phase, 2 at absent reports, 1 that is three paths in one string | Audit §9; re-measured (`probe_state.py` → 24) | `implemented by 395` | 395 | Recorded with the original value and an unresolved disposition; never rewritten to a plausible path. |
| F40 | Research reports with no owning task and reports with no live citation (211–213, 214, 247, 249, 254–257, 357, five 207 sub-artifacts, the review) | Audit §9 | `implemented by 395` | 395 | A33's live-inventory reconciliation; a report with no home gets an objective or a recorded disposition. |
| F41 | `.ai/problems/` is an intake class used as a source by five tasks with no artifact-table row, no owner and no retention rule | Audit §10.12 | `bounded deferral` | maintainer | Home: the artifact table in `docs/00-overview/development-process.md` (owned by 385). Absorbing it means a one-row scope addition 385's acceptance does not name, so this milestone records it instead of silently widening scope. Bound: the next revision of that table. |
| F42 | `order_template.yaml` is an orphan of the retired `.kilo` command | Audit §2, §10.12 | `authorised rejection` | maintainer | Named in the plan's cosmetic-hygiene non-goal; deleting it is a `.kilo`-retirement action, not a planning-workflow action. |
| F43 | `AGENTS.md` violates its own rule 1 (Russian frontmatter description) and rules 11/18 still reference Django/bot inputs | Audit §10.10 | `authorised rejection` | maintainer | Explicitly named in the plan's non-goals. It is prose hygiene with no planning-behaviour effect, and 385's editorial authority covers `docs/`, not `AGENTS.md`. |
| F44 | `contracts.md:13` points at the dead path `mko_bazuna/docs/00-overview/doc-maintenance-rules.md` | Audit §10.11 | `authorised rejection` | maintainer | Named in the plan's non-goals. 390 rewrites the planning lines of the same file but is not authorised to repair this path. |
| F45 | `.ai/context/commands.md:5` declares the SSOT to be the absolute host path `C:\py_dev\mkobi\.kilo\rules\commands.md`, a retired tree that exists only in the primary checkout | Audit §10.11 | `authorised rejection` | maintainer | Named in the plan's non-goals; the duplicate is resolved by a separate commands-reference decision, not by a parity checker. |
| F46 | `.kilo/` is still cross-referenced and `.opencode/agents/*` still carry `*.kilo/*` allowances | Audit §2, §5, §10.11 | `authorised rejection` | maintainer | Runtime-tree consolidation beyond the planning-contract lines is the plan's stated non-goal. |
| F47 | `.ai/config.json` is read by no skill as configuration | Audit §2 | `bounded deferral` | maintainer | Older-harness knob file; boundary: the next runtime-tree consolidation, not this milestone. |
| F48 | `THEISS-03`'s original residual list and 304/305's withdrawn bodies are not present in the live tree | Audit §11 H1 | `explicit unknown` | 395 | 304/305 are recoverable from git history (`4ae624f1` per the audit) but were not recovered here; the residual list lives in an orphan report. 395 records what is missing and who must supply it. |
| F49 | `O3` has no task, no register row, no gate | Audit §11 H3 | `implemented by 395` | 395 | 366's `out_of_scope` line is deleted with TRR-01 acceptance; 395 backfills the objective before that trace disappears. |
| F50 | `O4` has no explicit disposition anywhere | Audit §11 H3 | `explicit unknown` | 395 | No artifact states the ruling; 395 records it as unknown rather than inferring one from `TRR-R8`. |
| F51 | `O5` waits on ADR-007 ("Proposed, awaiting the owner ruling") and task 338, which claims a milestone while denying it | Audit §11 H3 | `implemented by 395` | 395 | 395 gives it an objective and a continuation (pending decision, owner, trigger); the ruling itself stays with the maintainer. |
| F52 | 22 tasks claim a milestone while stating they are outside milestones (open: 309, 338, 339) | Audit §10.3 | `implemented by 395` | 395 | Each is decided from evidence: the claim or the prose is right, never both. |
| F53 | 2 in-progress milestones with zero open tasks (PA-ING-05, IA-01), rendered `0 / -` | Audit §4, §10.2 | `implemented by 386, 392, 395` | 386/392/395 | 386 gives each a continuity finding, 392 renders the acceptance/decision/blocker action instead of `-`, 395 classifies the record. |
| F54 | The plan's "single record that closed earlier under the legacy rule" is wrong: the plan's own dispatch rule makes 383–388 six legacy closures (389 too unless it closes under its own contract), so the cutover sees 68–69 `done-status` records, not 62 | Plan `:66`, `:77`; 389:29-31; 395:32-35; computed here from the dispatch order | `implemented by 395` **after A3** (plan corrected) | 395 | 62 + 383 + 384 + 385 + 386 + 387 + 388 = 68; +389 = 69. Without A3, 395's 62-row criterion and its zero-warning cutover criterion contradict each other. |
| F55 | 395 states "6 dangling references" and a "table of 28" although there are 7 references across 6 tasks | 395:135,174-176; `probe_state.py` | `implemented by 395` | 395 | The 216 row must resolve two references; the table is 22 + 6 task rows, 7 references. Precision matters because the count is acceptance evidence. |
| F56 | Applying readiness to the live Now block changes at least two cells: `PA-ING-06` 282 → `-` (its only open task is blocked) and `TRR-02` 216 → 359; `docs/ROADMAP.md` is not in 386's file list and `-` is the silent dash R08 forbids | `probe_now.py`; `roadmap.py:943-956`; 386 `files`/`tests_to_run` | `implemented by 386` **after A2** | 386 | 386's criterion 7 requires the baseline verdict to survive, which needs a re-render in the same commit; the `-` needs the explicit blocker action instead. |
| F57 | Live open priorities are `high` (36), `medium` (8), `normal` (1); 386's weight table names `critical`/`major`/`high` and a default for a missing field | `probe_now.py`; 386:98-103 | `implemented by 386` **after A2** | 386 | An unlisted live value silently becomes "default" and the deterministic order stops being deterministic in intent. A2(c) closes the vocabulary. |
| F58 | `OBJ-001.sources[0].section` cites "the eight claims PWF-01 is accepted against" while the plan heading, the registry and the claim table all carry ten | `.ai/objectives.yaml:120`; plan `:111`; `roadmap.yaml` PWF-01 | `bounded deferral` | tech-lead (bootstrap author) | One stale locator in an untracked bootstrap file; the normative count (ten) is consistent everywhere else. Bound: corrected before 384 validates the ledger. |
| F59 | Task 343 sits in `done/` with `status: blocked` and `blocked_by: 342` (which is `done`) | Audit §10.1 | `implemented by 395` | 395 | Classified from git evidence; if the evidence is absent it keeps a visible non-terminal marker. |
| F60 | `.ai/tools` is outside `ruff` and `mypy`; `.ai/tools` is not a package (`__init__.py` absent) | Researcher Q8; re-measured (`probe_env.py`) | `accepted bound` | 396 | The plan refuses to widen the gates; host-only negative tests are the safety net, and `.ai/tools` stays package-free. |
| F61 | Hosted CI status at the baseline revision is not observable here | This task | `explicit unknown` | 396 | `ci.yml` is read, not run (§4 L5). |
| F62 | `.codex` and `.opencode` runtime liveness (which agent set a session actually loads) is not observable here | This task; Audit §14 | `explicit unknown` | 390/396 | Liveness was inferred from config files only (§4 L3). |
| F63 | Docker- and service-backed lanes (`lint` via compose, `config-check --contracts`, the container suite) were not executed here | This task | `explicit unknown` | 396 | Host-side execution only (§4 L4). |
| F64 | The content of the 20 deleted `.ai/tmp/theiss-row-reduction/*` sources is gone: the paths do not resolve (`probe_state.py`) and `.ai/tmp` is gitignored, so no revision holds them | Audit §9 | `explicit unknown` | 395 | Recorded as unresolved evidence; nothing is reconstructed from a plausible path. |
| F65 | Whether PA-ING-05 or IA-01 is "awaiting acceptance" or "forgotten" is not derivable from the repository | Audit §4 | `explicit unknown` | 395 | This is precisely R04's defect: both are indistinguishable today, and 395 must record which evidence, if any, separates them. |

Row count: **65**. Rows with disposition `explicit unknown`: **8** — F06, F48, F50, F61, F62, F63, F64,
F65. No row is empty and no row says "TBD". The render, scheduling, liveness, Docker and hosted-CI
claims that no row can settle are additionally carried as limits in §4 rather than as passed items.

## 4. Evidence limits

Each statement below is a **limit**, never a capability claim. None of them counts as passed.

- **L1 — Mermaid render.** No renderer or parser exists offline: `find_spec('mermaid'/'pymermaid'/
  'pydot'/'graphviz')` → `False`, `frontend/node_modules/mermaid` absent, no root `node_modules`, no
  `mmdc` (`probe_env.py`). Mermaid was **not rendered** by this task and no render validity is claimed.
  A structural pass means "inside the grammar we emit", not "GitHub rendered it". Task 392 and 396
  record the sub-item BLOCKED with owner and re-run steps.
- **L2 — Hosted scheduling.** No verified runtime: the only `schedule:` workflow is
  `dependency-maintenance.yml`, and nothing proves it fires. The local due record plus overdue FAIL is
  the fallback; hosted execution is **unproven**, and no "it will run later" claim may be made.
- **L3 — Runtime liveness.** `.codex/` and `.opencode/` liveness was inferred from their configuration
  files, not observed. Which agents and skills a session loads on another machine is **unverified**.
  Composition evidence must be a child trace plus a state delta plus a negative control; a link is not
  evidence.
- **L4 — Docker and service-backed tests.** No Docker, service, container suite, `Makefile.ps1 lint`
  (compose-based) or `config-check --contracts` run was executed by this task. Every runtime claim here
  comes from reading code and configuration.
- **L5 — Hosted CI.** `ci.yml` was read, not run. The current hosted verdict at the pinned revision is
  **unobserved**.
- **L6 — Scope of this task.** No file outside this report was written; no `roadmap render` was run
  (it mutates `docs/ROADMAP.md`); no Git mutation was performed. `roadmap.py check` was run read-only.

## Amendment recorded 2026-12-11

| # | Adjustment as reported | Where it was written | Status |
|---|---|---|---|
| 1 | Acceptance/retention/cleanup half of R09 had no executing owner | **New task 397** `implement-milestone-acceptance-apply-and-retention` (planning_retention.py + `roadmap.py milestone accept-apply`), depends on 391 and 392, and 395/396 now depend on it | adopted, broader than proposed |
| 2 | 386's readiness reorder makes the generated Now block stale and its own criterion unsatisfiable | Task 386 now owns `docs/ROADMAP.md` + `render`, the milestone no-ready fallback (PA-ING-06, TRR-02 named), and the closed priority table over `high`/`medium`/`normal`/absent | adopted |
| 3 | The `62` count was inconsistent with the plan's own legacy-closure boundary | Plan compatibility policy and tasks 389/395 now enumerate the pre-389 closures (383–388, plus 389 if it cannot apply its own contract) and state `62 + N` measured at cutover; corpus count corrected to 148 (133 pinned + 15 authored) | adopted |

The independent Validator's Phase 0 review independently reached the same two conclusions (its
`VI-PWF0-01` and `VI-PWF0-03`, recorded at `.ai/tmp/pwf-01/phase0-plan-review.md`), so the gate and the
research agree by separate evidence rather than by citation.

## 5. Handoff to the implementing tasks

### 5.1 Entry point

One CLI, one writer, one renderer. Nothing else becomes a command.

```
uv run --no-sync python .ai/tools/roadmap.py check      # read-only, exit 0/1/2
uv run --no-sync python .ai/tools/roadmap.py render     # the only mutating view command
```

Wrapped by `.\Makefile.ps1 roadmap-check` / `roadmap-render` (`Makefile.ps1:1482,1500,4277-4278`).
New subcommands added by tasks stay on this parser: `objective <verb>` (387),
`milestone accept-check` and the A1 apply (391).

Measured now: `uv run --no-sync python .ai/tools/roadmap.py check` → `verdict: 0 fail, 62 warn
(exit 0)`, every warning `done-status`. That is the pre-change baseline every task must preserve.
Because the Now block is compared byte for byte (`roadmap.py:943-956`), **every authorised state
mutation re-renders in the same commit** — including a task's own closure move, which changes the
`Open tasks` count and the next-action cell of its milestone.

### 5.2 Module boundary per task

| Task | Module(s) it creates or owns | Test module |
|---|---|---|
| 384 | `.ai/tools/planning_state.py` — strict loader, records, `SCHEMA_VERSIONS`, `LEGACY_TASK_FIELDS` | `tests/test_planning_state.py` |
| 386 | `.ai/tools/planning_graph.py` — graph, one `readiness()`, ordering, integrity, continuity | `tests/test_planning_graph.py` |
| 387 | `.ai/tools/planning_write.py` (lock/journal/replace) + `planning_acceptance.py` (objective lifecycle half) | `tests/test_planning_write.py`, `tests/test_planning_acceptance.py` |
| 389 | `.agents/skills/implement-multiple-tasks/scripts/check_task_move.py` + `roadmap.py` check class | `tests/test_check_task_move.py` |
| 391 | `planning_acceptance.py` (milestone half) + `roadmap.py milestone` — **and, after A1, the mutating apply** | `tests/test_planning_acceptance.py` |
| 392 | `.ai/tools/planning_render.py` + generated regions in `docs/ROADMAP.md` | `tests/test_roadmap_render.py` |
| 393 | `.ai/tools/planning_docs.py` — GitHub slug rule, docs-wide links, frontmatter, inventory, freshness, Mermaid structure, cadence | `tests/test_planning_docs.py` |
| 395 | `.ai/tools/planning_migrate.py` — dry run, apply, rollback, classification, receipts, cutover | `tests/test_planning_migrate.py` |
| 388, 390, 394 | no `.py`; `.agents/skills/**`, caller contracts, `docs/**` | — |

**Import direction is one-way and mechanical:** `roadmap.py → planning_graph → planning_state`;
`roadmap.py → planning_write`; `roadmap.py → planning_render | planning_docs | planning_acceptance |
planning_migrate`. No module imports `roadmap.py`; no second `readiness()`, no second `render_region`,
no second `slugify`. `.ai/tools` stays package-free (no `__init__.py`; `probe_env.py`), and sibling
imports work from a script because `sys.path[0]` is the script's directory (measured in Phase 0 §Q8;
not re-run here).

### 5.3 Host-only test recipe (measured)

```python
import importlib.util, sys
spec = importlib.util.spec_from_file_location("planning_state", TOOL_PATH)
module = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = module          # REQUIRED before exec_module
spec.loader.exec_module(module)
```

**Measured, not theoretical** (`probe_import.py`):

```
register=False: AttributeError: 'NoneType' object has no attribute '__dict__'
register=True: OK, slug=ab
mini register=False: AttributeError: 'NoneType' object has no attribute '__dict__'
mini register=True: OK -> Record(identifier='x')
```

The same requirement is already recorded in the repository at `tests/test_renovate_report.py:47-48`
("Dataclasses resolve their module by name; register it before executing"). Any new test module that
loads a dataclass-bearing module without it fails at collection, not at assertion.

- Build miniature repositories under `tmp_path` (`roadmap.yaml`, `objectives.yaml`, `todo/`, `done/`,
  `docs/ROADMAP.md` with markers, `docs/roadmap/archive/<year>.md`); never the live tree.
- **Import no application module.** `import magic` fails on this host with
  `ImportError: failed to find libmagic.  Check your installation` (`probe_env.py` +
  `python -c "import magic"`), and `tests/test_agent_entry_documentation.py:51-58` documents that the
  app import graph reaches `libmagic` through `file_processing.py`. The host-only lane must stay free
  of it.
- Run: `uv run --no-sync pytest tests/test_planning_state.py -q --no-cov`. Proven pattern:
  `uv run --no-sync pytest tests/test_renovate_report.py -q --no-cov` → **12 passed in 1.70s**.
- Host facts: Python 3.13.14, Pydantic 2.13.4, PyYAML 6.0.3 with `CSafeLoader` (`probe_env.py`). Keep
  the code 3.12-valid, because CI pins 3.12.

### 5.4 Commands run, with output

| Command | Output |
|---|---|
| `git rev-parse HEAD` | `22e288e7505d529766348dcd0e21f64bae12551d` |
| `uv run --no-sync python .ai/tools/roadmap.py check` | `verdict: 0 fail, 62 warn (exit 0)`, all `done-status` |
| `uv run --no-sync python .ai/tmp/pwf01-383/probe_anchor.py` | 67 docs files, **1033** relative links, **17** broken with the tool's slugify, **7** with GitHub's, **10** tool-only false positives |
| `uv run --no-sync python .ai/tmp/pwf01-383/probe_anchor_head.py` | 66 docs files at HEAD, **1023** relative links (confirms the Tech Lead's figure; the +10 are the bootstrap's own) |
| `uv run --no-sync python .ai/tmp/pwf01-383/probe_import.py` | `AttributeError: 'NoneType' object has no attribute '__dict__'` without registration; `OK` with it, for `roadmap.py` and for a minimal dataclass |
| `uv run --no-sync python .ai/tmp/pwf01-383/probe_state.py` | 147 task records, **24** unresolvable `source_reference`, **7** dangling refs across **6** tasks, `216` no `source_reference`, `106/154` no `type`, `291` no `priority` |
| `uv run --no-sync python .ai/tmp/pwf01-383/probe_now.py` | open priorities `high 36 / medium 8 / normal 1`; `PA-ING-06` ready → `-`; `TRR-02` ready → `359`; `M03` (blocked row) and `TRR-01` unchanged |
| `uv run --no-sync python .ai/tmp/pwf01-383/probe_env.py` | `3.13.14`, pydantic `2.13.4`, pyyaml `6.0.3`, no mermaid/graphviz/pydot/jsonschema/ruamel, no `frontend/node_modules/mermaid`, `.ai/tools/__init__.py` absent, `roadmap.py` 1318 lines |
| `uv run --no-sync pytest tests/test_renovate_report.py -q --no-cov` | `12 passed in 1.70s` |
| `python -c "import magic"` | `ImportError: failed to find libmagic` |

Nothing else was executed: no `render`, no Docker, no npm, no network, no Git mutation.
