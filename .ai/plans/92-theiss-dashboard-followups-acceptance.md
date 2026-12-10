# 92 — Theiss dashboard follow-ups: acceptance batch

## Header

| Field | Value |
| --- | --- |
| Plan | 92 (next free number; `.ai/plans/` holds 85–91) |
| Milestone | `TRR-02` — *Theiss dashboard follow-ups* · `track: trr` · owner `tech-lead` · `review_by: 2026-12-24` |
| Track document | [r-04 Theiss row reduction › TRR-02](../../docs/roadmap/r-04-theiss-row-reduction.md#trr-02) |
| Scope owner | Tech Lead (this batch); each gate's verdict stays with its `verification_owner` |
| Inputs (read, not restated) | `.ai/problems/04_theiss_dashboard_followup_problems.md` · `.ai/tasks/todo/{216,309,314,315,316}-*.yaml` · `.ai/plans/87-ingestion-closeout-and-residual-fixes.md` §9 · `.ai/plans/89-codex-verification-remediation-and-evidence.md` · `.ai/tasks/validation/codex-verification-prep-2026-12-09.md` · `.ai/research/{216,307,311,312,313}-*.md` |
| Authoring contract | [development-process.md › Plan authoring](../../docs/00-overview/development-process.md#plan-authoring) |

This plan carries no task status and no milestone state. Task state lives only in the task files; milestone
state only in `.ai/roadmap.yaml`. Where this plan and a task file disagree, the task file wins on what must
be proven and the registry wins on what the milestone accepts.

## 0. What this batch is, and is not

**Is.** Five verification gates over work that has already shipped. Each gate re-derives its evidence
independently at a pinned revision and either accepts the shipped change or returns its owner task to
rework. The gates are the last step before `TRR-02` can be accepted, and they exist because the changes
they verify were delivered without an independent verifier: the row-reduction batch (`TRR-01`) was
verified, the dashboard presentation and read-path fixes were not.

**Is not.**

- **No production code, and no acceptance, is produced here.** A gate that finds a defect returns its owner
  task to rework with a minimal failing fixture; it never patches the defect it found, and it never
  restates an acceptance criterion.
- **No new findings are absorbed.** The six numbered findings of the source report are routed exactly once:
  `THEISS-02 → 314`, `THEISS-04 → 315`, `THEISS-05 → 309`, `THEISS-06 → 316`; `THEISS-01` and `THEISS-03` are
  covered by delivered tasks and are re-opened only through the gates below if a gate fails.
- **Not the `TRR-01` batch.** The stored-grain reduction, the collapsed graphs and the managed additive
  APPEND were accepted within `TRR-01`. `309` verifies that batch's date index; it does not re-open its
  ruling, and `TRR-01` is not folded into it.

## 1. Gates in the batch

| Gate | Verifies | Finding | Prerequisite (delivered) | Evidence it must produce |
| --- | --- | --- | --- | --- |
| `216` | `215` | `THEISS-01` rollout (read and filter) | `214`, `215` (accepted at `f60425aa`) | request counts per interaction sequence, multi-select and audience states, matched three-sample timing, export and summary consistency |
| `309` | `308` | `THEISS-05` | `307`, `308` | matched arms with the index dropped and restored, chart parity, row counts, storage bytes, paired timing statistics, rollback and recovery |
| `314` | `302` | `THEISS-02` | `311`, `302` | neighbour-distinct fills and legend swatches for every supported palette, screen plus export of the same snapshot, a second category, totals preserved |
| `315` | `306` | `THEISS-04` | `312`, `306` | year switch against a dirty draft, Apply and Discard request counts, invalid year and stale-response behaviour, `structure_year` and visible-versus-export scatter equality for V2 G11 |
| `316` | `310` | `THEISS-06` | `313`, `310` | 130-week and short-range tick counts at the reference and narrow widths, overlap and overflow measurements, ISO-Monday and week-53 cases, export ticks |

## 2. Order and dependencies

The five gates are leaves: no gate depends on another, and no finding is proven twice. Two serialization
constraints come from the source report and are binding:

1. **Shared-stack work is sequential.** Uploads, publication and every upload-dependent measurement run one
   at a time on the same stack; a gate that needs a rebuilt or disposable fixture owns the stack for its
   window and records when it held it.
2. **Read-only and frontend work is concurrent.** `314`, `315` and `316` read an existing published revision
   and may run alongside each other; `216` and `309` take a measurement slot each.

Comparisons are made on one fixture, one runtime and one revision. A gate that has to change any of the three
records the divergence and the reason rather than presenting the pair as comparable.

## 3. Fixed choices

- **A failing gate returns its owner task, never the gate's author.** `216 → 215`, `309 → 308`,
  `314 → 302`, `315 → 306`, `316 → 310`, each with the failing contract case or the measured regression.
- **The pre-`215` "before" arm does not exist at HEAD** and must not be reconstructed: `214`'s timings are
  historical context and are labelled as such wherever they appear.
- **`316`'s 130-week range is not obtainable from the live fixture** (the populated dashboard supplies a
  shorter span). Host-rendered captures are labelled `host-rendered`; no capture claims a live-dashboard
  source it does not have.
- **Blocked scenarios are reported, never assumed.** `216` already names the scenarios it cannot satisfy on
  the available fixture (single-audience with no saved selection, saved valid/invalid selection, empty
  publication, screenshot record); they are carried forward as reported blocks, not silently closed.
- **Prepared evidence is an input, not an acceptance.** The lane evidence recorded under
  `.ai/tasks/validation/codex-verification-prep-2026-12-09.md` and the `.ai/tmp` artefacts it indexes are
  re-used where they are still current at the gate's revision and re-captured where they are not; a verifier
  never accepts on the strength of a prepared artefact alone.

## 4. Limits

- **One shared live stack.** The development dashboard, its database and the browser surfaces are shared
  with every other lane; the login attempt limit, the vocabulary namespace and the ENTITY_SCOPE_V2 field
  rules recorded in `216` are facts the gates must respect, not obstacles to route around.
- **No source change, so no source gate.** The batch adds no code, no migration and no configuration. The
  gates it runs are the ones each task names in `tests_to_run`.
- **Scratch does not outlive the milestone.** Captures, plans and measurement logs live under `.ai/tmp/` and
  are deleted with the milestone; nothing durable is kept only there, and no `docs/` page links to them.
- **No acceptance criterion of the five gates is changed by this plan.** Where the text is silent, this plan
  adds context only.

## 5. Exit criteria

`TRR-02` is accepted when all of the following hold, each proven in one consolidated validation report at a
pinned revision:

- The Theiss read and filter path is verified on a populated fixture: request counts per interaction,
  multi-select controls, saved and empty audience states, and a matched timing campaign, with every blocked
  scenario reported rather than assumed.
- Neighbouring chart series are distinguishable on the rendered and exported surfaces, with deterministic
  styles for identical ordered data.
- A profile-year switch applies immediately inside the last applied main filter scope, leaves unrelated
  draft edits on Apply, and V2 G11 follows the selected `profile_year` intersected with the applied date
  interval.
- The weekly axis labels the start date of each week at the accepted density and geometry, with exact ISO
  alignment across the long and the short range.
- The verified aggregate path changes no chart value at the documented tolerance and its measured cost is
  recorded, or the gate reports that it does not.
- `roadmap-check` is clean at the delivery revision, and every gate's evidence names the file, revision and
  comparison it rests on.

## 6. Evidence the batch must produce

Per gate: the revision and fixture identity, the commands run with their output line, the captures or plans
the criterion needs, and one explicit verdict. The five verdicts are carried into a single consolidated
report under `.ai/tasks/validation/` at a pinned revision; that report is what the acceptance gate reads, and
it is deleted with the milestone. Task statuses are never written here — they move in the task files.

## Split rationale

The milestone exists for one reason: five open verification gates had no registered milestone, so the
roadmap could not show them and no acceptance pass could own them. It is not a new work package — every task
in it was authored earlier and three of the five already carry prepared evidence.

The set is not merged into `TRR-01` because `TRR-01` accepts the stored-grain reduction and the managed
additive APPEND; three of these five gates verify presentation and read-scope changes that touch no grain
field, and folding them in would make `TRR-01` wait on unrelated presentation work — exactly the coupling the
row-reduction batch avoided when it recorded that `309` and `308` must not be folded into its registration.

The set is not split further, one milestone per gate, because the five gates share the same owner, the same
live stack, the same review window and the same exit shape (verify, or return the owner task to rework). A
milestone each would add five rows that move together, and the roadmap would gain structure without gaining
visible state.

`338` and `339` are attached to `TRR-01` rather than here because both are closures of that batch: `338`
carries the generic-merge design that `321` left Proposed, and `339` closes the `TRR-13` index advisory the
row reduction opened. Neither verifies a presentation change, and neither belongs to the dashboard
follow-ups.

Within the batch, no gate is split: each verifies one delivered task under one finding, so each keeps exactly
one acceptance a reviewer can accept or reject. `216` is the only gate whose objective spans more than one
symptom (filter behaviour plus read timings), and it does not split because both arms were delivered by the
single task `215` and a verifier cannot accept one without the other.

## Task graph

Node labels carry the id and the owner only; task status is read from the task files and is never copied
here. Solid arrows are `depends_on` edges between the batch's own tasks (there are none — the gates are
independent leaves). Dashed arrows are prerequisites outside the batch: already-delivered tasks whose result
each gate verifies.

```mermaid
flowchart LR
    P215["215 · accepted · read and filter fix"] -.-> T216["216 · Codex"]
    P308["308 · accepted · aggregate optimization"] -.-> T309["309 · Codex"]
    P302["302 · accepted · series colours"] -.-> T314["314 · Codex"]
    P306["306 · accepted · profile-year switch"] -.-> T315["315 · Codex"]
    P310["310 · accepted · weekly axis labels"] -.-> T316["316 · Codex"]
    classDef task fill:#cfe8ff,stroke:#2f6f9f,stroke-width:1px,color:#000000
    classDef gate fill:#ffffff,stroke:#2f6f9f,stroke-width:1px,stroke-dasharray:4 3,color:#000000
    class T216,T309,T314,T315,T316 task
    class P215,P308,P302,P306,P310 gate
```

Legend: `task` = filled light blue, `gate` = white dashed outline; dashed = a prerequisite that is not a node
of this batch. No edge joins two batch nodes, so the five gates dispatch in parallel subject to the
shared-stack serialization in §2.
