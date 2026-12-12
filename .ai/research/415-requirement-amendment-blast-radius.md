**Verdict:** `go` — the amendment blast radius is mapped as 53 consumer units, the R08 pair is recovered from Git history, and the two contested designs (amendment record shape, evidence binding) are specified with their validation rules. The mapping finds that the milestone's own premise is under-measured: the live registry carries **40** verbatim criterion duplicates, not the two the plan names, and **15** claims that are not text at all, so `AMD-01`'s own acceptance gate currently refuses its own claims as `item-N`. Nothing here blocks the milestone, but five of its ten tasks are under-scoped or need an added refusal as authored (`417`, `419`, `420`, `421`, `423`), and the loader refusal that would make a non-text claim visible has no task at all.

**Dispositions:** 15 material findings. Eleven carry 12 `new task`/`reopen` dispositions naming the 8 task ids that own them; only one of those ids is a task that does not yet exist (`425`, the loader refusal). `F10` and `F15` are `verified_no_change`; `F12` and `F13` are `bounded_deferred`. Vocabulary is the residual-disposition set of [plan-tasks §Residual disposition](../../.agents/skills/plan-tasks/SKILL.md#residual-disposition): `new task <id>` records that the finding becomes work and names the id that owns it — whether that task is already authored and merely covers the finding, or must be authored — and `reopen <task id>` records that an **open** task's scope must be amended before it can deliver.

# 415 — Requirement-amendment blast radius across every consumer, and the recovered R08 wording

| Item | Value |
| --- | --- |
| Task | `.ai/tasks/todo/415-audit-the-requirement-amendment-blast-radius-and-recover-r08.yaml` |
| Milestone | `AMD-01` |
| Objective | `OBJ-015` |
| Pinned revision | `253edc92a8c78b9930b2038686174e905a400f8b` (`253edc92`), branch `worktree/mkobi-gentle-falcon-2da92fff`, worktree `C:\py_dev\mkobi\.worktrees\gentle-falcon` |
| Working tree | The `AMD-01` planning write is **uncommitted** at the time of this audit: `.ai/objectives.yaml`, `.ai/roadmap.yaml`, `.ai/plans/98-execution-batch.md`, `docs/00-overview/decision-register.md`, `docs/ROADMAP.md`, `docs/roadmap/r-06-planning-workflow.md` modified; plan `99` and tasks `415`–`424` untracked. `.ai/tools/**` and `tests/**` are **unmodified**, so every line number in §2 is valid at both the pinned commit and the working tree. |
| Baseline command | `uv run --no-sync python .ai/tools/roadmap.py check` → `0 fail, 29 warn (exit 0)`, run at this session |
| Binding ruling | `AM-1` in [`decision-register.md:179`](../../docs/00-overview/decision-register.md); `EB-1` in [`decision-register.md:180](../..//docs/00-overview/decision-register.md) is the authority for the R08 change itself |
| Mode | Read-only. No tool, test, document, registry, ledger, decision record or task was edited. `roadmap.py check` and `roadmap.py milestone accept-check` (both read-only) were run; `roadmap.py render` was **not** run because it writes the generated region. |

---

## 1. Pinned baseline and method

### 1.1 Method

1. Read the binding documents first: `.ai/plans/99-requirement-amendments.md` (318 lines), `.ai/plans/98-execution-batch.md` §5 `R08 amendment, applied 2026-12-12` (lines 247–267) and §Authority (lines 17–70), the `AM-1` and `EB-1` register rows, and the ten authored task files `415`–`424`.
2. Read each consumer at **file/symbol** granularity, not by directory: `.ai/tools/planning_state.py`, `planning_acceptance.py`, `planning_lifecycle.py`, `planning_render.py`, `planning_retention.py`, `roadmap.py`; the `plan-tasks`, `implement-multiple-tasks` and `validate-implementation` skills; `.ai/tasks/templates/task_template.yaml`; `docs/00-overview/development-process.md`; `docs/00-overview/decision-register.md`.
3. Recovered the R08 pair from `git show 472886e8 -- .ai/roadmap.yaml` and confirmed provenance with `git log -S "hierarchy amended to include an optional batch parent" -- .ai/roadmap.yaml`, which returns exactly one commit.
4. **Measured** the corpus instead of trusting the plan: `git show 253edc92:.ai/{objectives,roadmap}.yaml` and a walk of `.ai/tasks/{todo,done}`, parsed with `yaml.safe_load` in an inline read-only script.
5. **Measured the live gate**, not just the model: `roadmap.py milestone accept-check PWF-01` and `… AMD-01` were run to capture what the acceptance gate actually prints today.
6. Confirmed the baseline verdict by running `roadmap.py check` and classifying its 29 warnings.

### 1.2 Limits — what this lane could not observe

| Unobserved thing | Owner | Exact re-run step |
| --- | --- | --- |
| What `roadmap render` would emit for an amended claim | `421` | Run `uv run --no-sync python .ai/tools/roadmap.py render` on a fixture checkout with one amended criterion, then diff the region. This lane did not run it: `render` writes `docs/ROADMAP.md`. |
| A gate verdict for a milestone whose objectives are all `achieved` | `418`, `424` | The live corpus has **0** achieved objectives and **0** evidence entries (§12.1), so *no* acceptance path today reaches the evidence table with a `PROVEN` row except on a fixture. |
| The real authority of the 472886e8 write | `maintainer` | The commit carries no `authority`, `classification` or approval field; only the author line and the ledger entry added in the same commit. §11.3 states what is recovered and what is reconstruction. |
| Whether a `clarifies` classification can be distinguished from a mislabelled `weakens` mechanically | `416`, `418`, `424` | Classification is declared, not derived. Only the report's side-by-side text makes a mislabel visible to a reader. No test can prove a semantic weakening without a text-difference rule that does not exist. |

---

## 2. Consumer inventory

**Consumer count: 53 consumer units** — 44 symbol-level units across the 6 planning modules (`planning_state` 9, `planning_acceptance` 14, `planning_lifecycle` 6, `planning_render` 5, `planning_retention` 6, `roadmap.py` 4), 3 skills, and 6 document/artifact surfaces.

Every row was observed at revision `253edc92` (tools identical in the working tree). "Current behaviour" is what the pinned code does; "Required change" is the minimal change that makes an amendment representable, authorised, revalidated and visible **without editing admitted text**; "Must NOT change" is the compatibility floor the live corpus depends on.

### 2.1 `planning_state.py` (9 units)

| # | Symbol (line @253edc92) | Call site / consumer chain | Current behaviour | Required change | Must NOT change | Owner | Proving test |
| --- | --- | --- | --- | --- | --- | --- | --- |
| S1 | `AmendmentRecord` (749–755) | `ObjectiveRecord.amendments` (782) → `_read_objectives` (1316) → `Corpus` (1975) → gate, renderer, retention | Four fields only: `actor`, `date`, `rationale`, `field` (all required). `_Record` is `extra="forbid", strict=True, frozen=True` (626–629), so an unknown key is a validation error, not a warning. There is **no** replacement, criterion, classification, authority or approval field, and `field` is unconditionally required. | Add the replacement kind (§4.2): `kind`, `state`, `criterion`, `replacement`, `classification`, `authority`, `approved_by`, `approved_at`, all `str \| None = None`; move `field` to `str \| None = None` with a kind-conditioned validator. | `extra="forbid"`; `strict=True`; `frozen=True`; `actor`/`date`/`rationale` stay required for every kind; a legacy four-field entry must validate **and render byte-identically** (see S2 and L1). | 416 | `tests/test_planning_state.py`: the two live amendment shapes verbatim; a replacement missing each of the six facts; a replacement carrying `field`. |
| S2 | `ObjectiveRecord` (758–865): `_check_shape` (787), `_check_admission` (795), `_check_lifecycle` (822), `_check_result` (845) | `_read_objectives:1337`; `planning_lifecycle._locate`; `planning_acceptance._check_result`-equivalent; renderer | The shape pass refuses: no criteria, a `requires_discovery` criterion without `resolution_action`, `achieved` without `result`, `result` on any other state, a non-active state without `disposition`, evidence naming an undeclared criterion, and a mandatory criterion with no evidence **by criterion id only**. It has no notion of a criterion revision, so an amended criterion's evidence still satisfies it. | Extend `_check_admission` with the amendment's referential integrity (`criterion` names a declared criterion) and the one-`field`-one-meaning rule. `_check_result` must stay presence-only for shape (see §5.4) and must **not** gain a staleness refusal, so a stale row is a gate refusal and a `check` warning rather than an unloadable objective. | `_check_lifecycle`'s five-state matrix; `_check_admission`'s existing refusals; the `achieved ⇔ result` and `non-active ⇔ disposition` invariants; the `requires_discovery` rule. | 416 (+417 for the evidence edge) | `tests/test_planning_state.py`: an amendment naming an undeclared criterion; an achieved objective with a stale-evidence row still **loads**; the 13 active + 1 rejected live objectives unchanged. |
| S3 | `CriterionRecord` (678–685) | `ObjectiveRecord.criteria`; `_check_unique_ids:1758`; `_evidence_row:940`; `planning_render._objective_label` | `id`, `statement`, `mandatory`, `requires_discovery`, `resolution_action`. `statement` is the **only** text and it is immutable in practice because there is no writer for it. | Unchanged in shape. It becomes the *admitted* text: `effective_criterion(criterion, amendments)` (§3.2) is the only reader of `statement` that may apply a replacement. | `id` pattern `_CRITERION_ID`; `mandatory`/`requires_discovery`/`resolution_action` are **not** replaceable by an amendment — an amendment replaces `statement` only, so "weaken by flipping `mandatory: false`" is structurally impossible. | 416 | `tests/test_planning_state.py`: a replacement whose payload tries to carry `mandatory` is refused; `statement` unchanged after an approved replacement. |
| S4 | `EvidenceRecord` (688–694) | `ResultRecord.evidence` (701) → `ObjectiveRecord._check_result`; `planning_acceptance._evidence_index`; `planning_retention._objective_refusals`/`_retained_inventory` | `criterion`, `path`, `revision`, `observed`. `revision` is a **repository** revision (a commit), not a criterion revision; there is no fingerprint. `extra="forbid"` means a new key on an existing row is a hard error. | Add `criterion_fingerprint: str \| None = None` (§5.2). Nothing else. | The four existing fields stay required (they are the "unpinned evidence" refusal of `_evidence_row:849`); an absent fingerprint must be tolerated for an unchanged criterion. | 417 | `tests/test_planning_state.py`: legacy row without a fingerprint validates; `revision` and `path` stay required. |
| S5 | `MilestoneRecord` (875–893) + `Registry` (896–902) | `_read_registry:1265`; `planning_graph.build_graph`; `planning_acceptance.criterion_evidence_table:918`; `planning_render` | `accepts_when: Texts = ()` — a tuple of **strings only**, typed as `tuple[str, ...]` with no item-level validation. A milestone row is `extra="forbid"`, so it cannot carry an approximation of an amendment. | No new field. `accepts_when` stays a text tuple; the *form* of each item becomes a validated grammar (§7.2) enforced by the resolver that `419` adds, not by this model. | `extra="forbid"` on the milestone row — the reason the amendment home is the objective ledger (`G4`, §11.4). No `accepts_when` item may be rewritten by the loader. | 419 | `tests/test_planning_acceptance.py`: a claim whose reference is dangling, malformed or ambiguous; a milestone row carrying `amendments` still refused. |
| S6 | `_check_unique_ids` (1722–1767) | `check_corpus:2062` → `roadmap.py check` | Criterion ids are unique **inside one objective** (`f"{OBJECTIVES_PATH}#{objective.id}"`, 1761). Across objectives they collide by design, and nothing reports a qualified id. | Add the qualified identity `OBJ-NNN/Cn` as the join the reference resolver and the evidence index use, and refuse two criteria with the same qualified id. | Per-objective uniqueness and its finding text; the objective/task/milestone id checks; `retired` reuse. | 419 | `tests/test_planning_state.py`: two objectives may both declare `C1` (live: TRR-01 four times); a qualified id is unique by construction. |
| S7 | `_as_texts` (606–612) + `Texts` (615) | `MilestoneRecord.accepts_when`; every `Texts` field | A list is coerced with `tuple(str(item) for item in value)`. A YAML mapping therefore becomes its **Python `repr`** and is accepted silently: `"{'C1 · …': 'the effective-derivation fixture …'}"`. `check` stays green. | Refuse a non-scalar item with a named finding class instead of stringifying it. Recommended class `schema-record-shape` (or a new `claim-shape`) as a **FAIL**, because a destroyed requirement is not a warning. | Coercion of a genuine string list/scalar; the other four `Texts` consumers (`DocumentationImpact` is a different field); `_as_tuple`/`References` untouched. | **none — `new task 425`** (§14 F1) | New: a claim written as a mapping is refused, naming the milestone and the index. |
| S8 | `Corpus` (1975–2033), `check_corpus` (2062) | `roadmap.run_checks`; `milestone_accept_check`; `purge_scope` | Reports `schema-*`, `objective-shape`, task, batch, dependency and archive findings. No class exists for a stale evidence row, a dangling claim reference or a criterion that lost its proof. | Add the classes the resolver and the binding need — `stale-evidence`, `claim-reference` — as at least WARN, so a hand-edited corpus is visible in the one lane a maintainer runs. | The 29 current warnings and their classes; the `0 fail` verdict on the untouched corpus. | 417 (evidence), 419 (reference) | `tests/test_planning_state.py`: one fixture per new class; the untouched corpus produces none. |
| S9 | `SCHEMA_VERSIONS` (1086), `_record_version` (470) | `load_record:493`, `_read_objectives:1321`, `_read_registry` | Version `1` for registry/objectives/tasks. An unknown version is `schema-unknown-version`; adding fields does **not** require a version bump. | **No change.** State it, so no task bumps the version and refuses the whole ledger. | `SCHEMA_VERSION = 1`; the version gate itself. | none | `tests/test_planning_state.py`: the existing unknown-version test; the live ledger still loads at version 1. |

### 2.2 `planning_acceptance.py` (14 units)

| # | Symbol (line) | Call site / consumer chain | Current behaviour | Required change | Must NOT change | Owner | Proving test |
| --- | --- | --- | --- | --- | --- | --- | --- |
| A1 | `AMENDMENT_SCOPE_FIELDS` (208) | `scope_amendment:490`; `_objective_blockers:976`; `_finding_blockers` | `{"criteria", "scope", "accepts_when"}`. Any amendment whose `field` is in this set is a **scope authorisation**. It is the set that makes `field` mean "authorisation to reduce scope". | Keep the set; add a positive guard that an entry is a scope authorisation only when its kind is `scope`/`waiver` (§4.2). Do **not** add a `replacement` value. | The three values; `scope_amendment`'s requirement-substring narrowing (493). | 418 | `tests/test_planning_acceptance.py`: a replacement amendment never clears a deferred objective. |
| A2 | `ScopeAmendment` (317–332) | `MilestoneAcceptance.amendments` (393); `report():403` | States `requirement`, `actor`, `authority`, `rationale`; `authority` is *fabricated* as `f"{date} amendment to {field}"` (498) — there is no authority field to read. | Add `classification` and `authority` only when reading a replacement, and quote the **recorded** authority instead of synthesising `"{date} amendment to {field}"`. | The verbatim `quote` shape for scope amendments (the live test asserts the rationale substring, `test_planning_acceptance.py:439`); `requirement`/`actor`/`rationale`. | 418 | `tests/test_planning_acceptance.py`: an authority string is printed as recorded; an absent authority is refused, never invented. |
| A3 | `scope_amendment` (477–501) | `_objective_blockers:976`; `milestone_accept_check:1307,1312` | Returns the **first** amendment whose `field` is in A1 and (optionally) whose rationale contains the requirement id. It does not read `criterion`, so it cannot tell which criterion was authorised. | Skip a replacement; when a requirement is named, require the amendment to name **that criterion** (the ruling: "a scope authorisation names the specific criterion it covers"). | First-match-by-ledger-order; the optional requirement narrowing; the empty actor fallback `"<unattributed>"`. | 418 | `tests/test_planning_acceptance.py`: a generic `field: criteria` amendment with no criterion no longer clears a deferral (the ruling's explicit requirement). |
| A4 | `_requirement_label` (435–449) | `criterion_evidence_table:919`; `EVIDENCE_HEADER` consumers | Regex `^([A-Z]\d{1,3})\b` then strips leading separators. No match → **derived** `item-<order>`; the label is never stored. `item-N` maps to no criterion, so the row is `NOT RUN` (441). | Keep the derivation as the *only* legacy fallback and add the reference grammar before it (§7.2). A reference must resolve; an unresolvable label is `NOT RUN` with the reason, never `PROVEN`. | `item-N` never being stored; the `NOT RUN` semantics; the label regex. | 419 | `tests/test_planning_acceptance.py`: `item-3` on a legacy row is `NOT RUN`; a reference row resolves. |
| A5 | `resolve_claim_reference` (**new**) | `criterion_evidence_table`; the renderer (`421`) | Does not exist. | One function: parse a claim into `(label, kind, objective_id, criterion_id)` and return the **effective** text by calling `planning_state.effective_criterion`. Refuse a dangling/malformed/ambiguous reference with the offending row named. | — | 419 | `tests/test_planning_acceptance.py`: the broken-reference fixture (dangling, malformed, ambiguous). |
| A6 | `_evidence_index` (795–805) | `criterion_evidence_table:911`; `_evidence_row:838` | `dict[criterion_id, EvidenceRecord]` built with `setdefault` — **first** row wins — and the key is the **bare** criterion id. Two objectives that both declare `C1` collide silently (live: TRR-01 has `C1` four times, TRR-02 three, §12.2). | Key by `(objective_id, criterion_id)` and match the row's fingerprint against the current effective text (§5.3). A stale row must not shadow a revalidation, and a revalidation must not hide a stale row. | Reading evidence from `result.evidence` only, never from task status; the "one row per mandatory criterion" precondition. | 417 | `tests/test_planning_acceptance.py`: two objectives sharing `C1` in one milestone; a stale row plus a valid row. |
| A7 | `_criterion_ids` (808–814) | `_evidence_row:828` | A **set of bare ids** over all objectives bound to the milestone. `label not in criteria` is therefore true or false across four objectives at once for TRR-01. | Return the qualified set and test membership against the qualification the claim carries. | Being derived from the ledger, never from a task. | 417 | Same fixture as A6. |
| A8 | `_evidence_row` (817–896) | `criterion_evidence_table:920,936`; `_evidence_blockers:1044` | Four verdicts: `NOT RUN` (no such criterion), `BLOCKED` (no row / missing path·revision·observed / path missing), `PROVEN`. Text is never compared. | Add the fifth verdict: `BLOCKED` with code `stale-evidence` when the row's fingerprint does not match the effective text or is absent after an amendment (§5.3). | `NOT RUN` ≠ `BLOCKED` (the distinction is what tells "nothing could run" from "it ran and failed"); the three unpinned checks; the six cells. | 417 | `tests/test_planning_acceptance.py`: stale row → `BLOCKED`/`stale-evidence`; unchanged criterion with a fingerprint-less row → `PROVEN`. |
| A9 | `criterion_evidence_table` (899–948) | `milestone_accept_check:1285` | Emits **one row per `accepts_when` item and one per mandatory criterion** — measured on PWF-01: 10 claims + 10 criteria = **20 rows for 10 requirements**, and 20 blockers. When the claim and the criterion differ (R08 since 2026-12-12) the report prints two different texts for one requirement with no marker. | One row per requirement: a reference claim row **adopts** the criterion row instead of duplicating it; when admitted and effective text differ, both are printed with the authority and revision (a new column pair or a sub-line, either way inside `EVIDENCE_HEADER`'s contract — the header is fixed at six cells and is quoted by task 396). | Six columns; deterministic order (claims in registry order, then criteria in ledger order); one row per mandatory criterion. | 418 | `tests/test_planning_acceptance.py`: a reference claim yields exactly one row per requirement; the admitted/effective pair is printed once. |
| A10 | `_objective_blockers` (956–993) | `milestone_accept_check:1296` | Refuses an `active` objective; clears a `deferred`/`rejected` one when **any** scope amendment exists (A3), and names every mandatory criterion when none does. | Clear only on an amendment that is a scope authorisation **and** names the criterion(s) it covers; refuse a `rejected` objective whose *replacement* removed an obligation without a maintainer authority. | The `MANDATORY_OBJECTIVE` code and its reason text; the active path. | 418 | `tests/test_planning_acceptance.py`: generic amendment refused; criterion-named amendment accepted. |
| A11 | `_evidence_blockers` (1034–1053) | `milestone_accept_check:1298` | One blocker per non-`PROVEN` row, owner = milestone owner. | Carry the new `stale-evidence` code through unchanged; add the amendment's authority to the reason so the owner knows what invalidated the proof. | One blocker per row; code passthrough; owner attribution. | 418 | `tests/test_planning_acceptance.py`: the stale blocker names the amendment and the missing revalidation. |
| A12 | `milestone_accept_check` (1251–1321) | `roadmap.py milestone accept-check`; `accept-apply` preflight; the validator skill | Read-only. Loads corpus → graph → objectives bound by `objective.milestone == milestone.id`, builds the table, findings, docs drift, review gate, batch refusals, then the six blocker families. It never evaluates a criterion's text and never reads an amendment's authority. | Add the effective-text evaluation, the authority refusal and the superseded-requirement refusal; keep this the **only** gate. | Read-only by construction (no lock, no journal, no write); the six blocker families and their order; `permitted` is a permission, never an acceptance. | 418 | `tests/test_planning_acceptance.py`: the unchanged-corpus verdict identical before/after; the three new refusals. |
| A13 | `EvidenceRow` (285–314), `EVIDENCE_HEADER` (223–230) | `report():410`; task 396's embedded copy of the header; `validate-implementation` references | Six fixed cells. There is nowhere to print a second text, an authority or a revision of the *criterion*. | Add the admitted/effective pair and the approving authority **without changing the six-cell header** (e.g. a `↳ effective (authority, rev)` sub-line under the row) — or extend the header and update every quoted copy in one change. | The header order, quoted verbatim by task 396's report contract; `_cell` pipe-escaping and whitespace collapse. | 418 | `tests/test_planning_acceptance.py`: the six header cells intact; the sub-line present only when the texts differ. |
| A14 | **Authority policy** (new export) | `milestone_accept_check`; `planning_lifecycle.amend_objective` (420); `roadmap.py` | Does not exist. `DECIDER_ROLES = {"validator","maintainer"}` (planning_lifecycle:78) is the only role vocabulary and it is used for state transitions, not amendments. | One exported mapping `{(classification, change_class): allowed approver roles}` plus one `may_approve(...) -> str \| None` returning the refusal reason. `clarifies`/`strengthens` inside approved scope → `validator` or `maintainer`; `weakens`, product-intent change, mandatory-scope expansion, obligation removal → `maintainer` only. | `DECIDER_ROLES`; `_acceptor`'s self-acceptance refusal; the refusal-code style (`code` + `detail` + `action`). | 418 (export), 420 (consume) | `tests/test_planning_acceptance.py`: the role × classification matrix; `tests/test_planning_lifecycle.py`: the CLI calls it and does not restate it. |

### 2.3 `planning_lifecycle.py` (6 units)

| # | Symbol (line) | Call site / consumer chain | Current behaviour | Required change | Must NOT change | Owner | Proving test |
| --- | --- | --- | --- | --- | --- | --- | --- |
| L1 | `amend_objective` (921–985) | `roadmap.py _objective_transition:2096` → `apply_transition` | Requires `actor`, `rationale`, `field`; `field` must be a **model field name** (948). It already accepts a `replacement` kwarg **in order to refuse it** as `protected-field` (954–964). Idempotency is a hand-built dict `{"actor","date","rationale","field"}` compared against `record.amendments` dumps (973–975). | Accept a replacement: `field` optional when `kind` is a replacement, `criterion`/`replacement`/`classification`/`authority` required, `state` propose→approve. Rebuild the idempotency key from the **candidate record's dump** (a hand-built dict with `field: None` never matches a dumped entry and would append a duplicate). | `replacement` on a **protected** field still refused as `protected-field`; the no-op semantics; the diff-by-default behaviour; the append-only write. | 420 | `tests/test_planning_lifecycle.py`: propose then approve; a repeat propose is a no-op; a replacement of `statement` still refused. |
| L2 | `PROTECTED_FIELDS` (81–91) | `amend_objective:961` (message wording only) | Nine fields including `criteria`. The set only changes the refusal **sentence**; it does not gate the write — the write is blocked by the unconditional `replacement is not None` refusal. | Keep the nine. Add the criterion **statement** to the protected notion so a proposal that targets `statement` through `field` is refused, while the same text change through a replacement amendment is the sanctioned path. | The nine names; that `criteria` remains protected against in-place rewrite. | 420 | `tests/test_planning_lifecycle.py`: `field: statement` with `replacement` refused; the replacement kind accepted. |
| L3 | `REFUSAL_CODES` (95–126), `TransitionRefusal` (212–223) | `roadmap.py _refusal_line:2117` | 24 stable codes; `action` texts. There is no code for "the classification needs a higher authority", "the criterion does not exist", "the proposal is not yours to approve". | Add `unauthorised-amendment`, `unknown-criterion` (exists, 117 — reuse), `self-approval`, `replacement-noop`. Keep every existing code and its text. | Every existing code string (callers branch on it); the `[code] detail` + `next:` output shape. | 420 | `tests/test_planning_lifecycle.py`: one assertion per new code; every existing code unchanged. |
| L4 | `achieve_objective` (580–643), `_evidence_document` (643–684) | `roadmap.py objective achieve`; `ObjectiveRecord._check_result` | Writes one `EvidenceRecord` per mandatory criterion at achievement. It reads `criterion.id` only; the text never enters. | Stamp `criterion_fingerprint` from the **effective** criterion at the moment of achievement, through the same derivation (never a local re-derivation). | The one-entry-per-mandatory-criterion refusal (`missing-evidence`); `unknown-criterion`; the decider rules. | 417 | `tests/test_planning_lifecycle.py`: achievement stamps the effective fingerprint; achievement of an amended criterion does not stamp the admitted text's fingerprint. |
| L5 | `DECIDER_ROLES` (78), `_authorised_role` (255), `_acceptor` (267) | `defer/reject/supersede/achieve` | `{"validator","maintainer"}`; self-acceptance refused when `decided_by == record.owner`. **`amend_objective` calls none of these** — any actor string is accepted (measured: only `_require`). | Route the replacement path through the exported authority policy (A14). A `write` of a replacement with `classification: weakens` from a non-maintainer must be refused at the CLI, not only at the gate. | `DECIDER_ROLES` for state transitions; `_acceptor`'s message and condition. | 420 (writes) + 418 (policy) | `tests/test_planning_lifecycle.py`: the role matrix on the write path; a `tech-lead` weakening refused. |
| L6 | `_objective_document` (329), `_render` (337–353) | `_transition` (356) → every write | `record.model_dump(exclude_none=True)` then `yaml.safe_dump`. A defaulted **non-None** field therefore appears in the file on the next write, and the whole ledger is re-serialised, not patched. | Keep every new field `str \| None = None` so `exclude_none=True` leaves the two live amendment entries byte-identical. Do **not** give `kind` a non-None default. | The comment header; `sort_keys=False`; the date rendering (`datetime.date` → `2026-12-12`); that an unrelated objective's text is not rewritten. | 416 (shape) + 420 (writer) | `tests/test_planning_lifecycle.py`: an amend write on a fixture leaves the other objectives' bytes unchanged; a legacy amendment re-renders identically. |

### 2.4 `planning_render.py` (5 units)

| # | Symbol (line) | Call site / consumer chain | Current behaviour | Required change | Must NOT change | Owner | Proving test |
| --- | --- | --- | --- | --- | --- | --- | --- |
| R1 | `_milestone_cell` (460–466) | `render_summary:555` | Renders `[ID](track#slug)`. It reads `id`, `track`, `title` — **no claim text at all**. | *None.* This symbol cannot carry an amendment marker; `421`'s naming of it is a spec deviation (§14 F8). | The anchor slug rule `_slug` (453). | 421 (re-target) | `tests/test_roadmap_render.py`: the summary cell unchanged. |
| R2 | `render_milestone_hierarchy` (972–1018) | `render_hierarchies:1028` → `render_regions:1265` | One Mermaid panel per milestone (or per objective above `MAX_PANEL_TASKS`). Node labels: `OBJ-NNN · state` (`_objective_label:398`) and the **statement** in the panel heading (1004). Criteria never appear. | If a claim/criterion is to be visible, this is one candidate site (the panel heading already prints an objective's statement); the marker must name the authority and the revision, and must be emitted only when admitted ≠ effective. | Two renders byte-identical; the panel split rule; `MAX_PANEL_TASKS`; the Mermaid subset validated by `validate_mermaid_structure`. | 421 | `tests/test_roadmap_render.py`: amended/unamended pair; two-render digest equality; non-amended milestone identical to baseline. |
| R3 | `render_dependency_graphs` (1052–…) | `render_regions:1266` | Task nodes and prerequisite arrows only. No objective-level or claim-level node exists. | *None* — this symbol renders scheduling, not requirements. Naming it in `421` is the same spec deviation as R1. | Every edge class and the dashed external gate; the deterministic node order. | 421 (re-target) | `tests/test_roadmap_render.py`: graph unchanged by an amendment. |
| R4 | `render_regions` (1249–1274), `validate_region` (1295), `mermaid_diagrams` (1277) | `roadmap.py command_render:1593`, `_check_generated_freshness` consumer at `roadmap.py:1093` | `render_regions` returns the whole `roadmap-tree` region and refuses to return it if `validate_region` fails. `roadmap.py:1097-1108` compares the region **line by line** and raises a `roadmap-tree` **FAIL** on the first difference. | Any rendered marker must keep the region structurally valid and deterministic; the same commit must regenerate `docs/ROADMAP.md`. | The marker lines `BEGIN_MARKER`/`END_MARKER`; the generated comment; the deterministic ordering of every section. | 421 | `uv run --no-sync python .ai/tools/roadmap.py check` → still `0 fail`; `tests/test_roadmap_render.py` digests. |
| R5 | `_objective_label` (398), `_objective_state_cell` (491) | Hierarchy nodes; summary table | `OBJ-NNN · state`; counts by state. No amendment signal. | *None required*; if a marker is added it must not enter `_objective_label` (it feeds Mermaid node ids, which `node_id` sanitises and `validate_mermaid_structure` re-validates). | Node id sanitisation `node_id` (235); the state vocabulary order. | 421 | `tests/test_roadmap_render.py`: node ids unchanged. |

### 2.5 `planning_retention.py` (6 units)

| # | Symbol (line) | Call site / consumer chain | Current behaviour | Required change | Must NOT change | Owner | Proving test |
| --- | --- | --- | --- | --- | --- | --- | --- |
| T1 | `purge_scope` (450–487) | `roadmap.py milestone accept-apply` → `_plan:1308` | Collects plan, cited research, `done/` records, validation/lane/audit reports, scratch; asserts no retained artifact entered the scope. | No structural change: the amendment history is **already** retained because `.ai/objectives.yaml` is an exact retained path (`_assert_retained_absent:676`). The task is to *prove* it and to classify any artifact an amendment cites. | `OBJECTIVES_PATH` in the exact guard; `DISPOSABLE_CLASSES`; the prefix guards. | 422 | `tests/test_planning_retention.py`: a purge of a milestone whose objective carries an amendment keeps the ledger and the history. |
| T2 | `cleanup_preflight` (701), `_live_refusals`, `_decision_refusals` | `accept-apply` preflight | Seven refusal families. None reads an amendment. | Refuse a cleanup that would delete the only carrier of an artifact an **amendment** depends on — reachable only if an amendment gains an evidence/path field (§5.5); otherwise this is a no-op and must be reported as one. | The seven families and their owner attribution; a no-amendment preflight byte-identical. | 422 | `tests/test_planning_retention.py`: the existing seven `preflight_refuses_*` tests still pass; a no-amendment fixture identical. |
| T3 | `accept_apply` (1448), `_apply_locked` (1497), `_manifest` (1558) | `accept-apply` | Archive write → journal → deletions → recovery; idempotent. | Unchanged order. `_assert_retained_absent` already refuses `.ai/objectives.yaml`. | Archive-then-delete order; interrupted recovery; double-apply no-op; no milestone status write. | 422 | `tests/test_planning_retention.py`: interrupt-and-retry; double apply. |
| T4 | `_objective_refusals` (861–904) | `cleanup_preflight` | Refuses an artifact that is `result.evidence` of an achieved objective (`sole-evidence`) or cited by an open objective (`open-objective`). An **amendment's** cited artifact is invisible — but no amendment can cite a path today. | If 417 adds an amendment evidence path, protect it here; otherwise state the absence. | The two refusal codes and their messages; the `durable` exception for batch validation reports. | 422 | `tests/test_planning_retention.py`: the two existing refusals unchanged. |
| T5 | `_retained_inventory` (633–671) | `purge_scope:483` → the printed inventory | Retains `OBJECTIVES_PATH` as `objective-record`, the archive, the decision register, ADRs, and each `result.evidence` path that exists. | No change: the history is inside the objective record. Add an inventory line only if an amendment acquires a path. | The class vocabulary `RETAINED_CLASSES`; the dedupe. | 422 | `tests/test_planning_retention.py`: the inventory lists the ledger; no second store appears. |
| T6 | `_objective_cites` (1035–1040) | `_objective_refusals:894` | Substring test over `criterion.statement` **only** (`any(path in criterion.statement …)`, 1040). A replacement that names a new path, or an amendment rationale that cites a report, is invisible. | If a replacement may introduce a path reference, read the effective text here too — through the one derivation, never a local join. | Substring semantics; that a *source* citation is also checked. | 422 | `tests/test_planning_retention.py`: an artifact named only in an amendment is refused (or the absence is documented). |

### 2.6 `roadmap.py` (4 units)

| # | Symbol (line) | Call site | Current behaviour | Required change | Must NOT change | Owner | Proving test |
| --- | --- | --- | --- | --- | --- | --- | --- |
| D1 | `OBJECTIVE_VERB_HELP` (1777–1785) | `add_objective_parser:2335` | Seven verbs: `admit, achieve, defer, reject, supersede, reopen, amend`. `amend` = "Append an attributed amendment, attaching findings if named." | Add the propose/approve capability **inside** `amend` (as a flag or a second verb — 420 decides) and extend the one-line help. | Seven existing verbs and their help lines; `roadmap objective <verb> --help` shape. | 420 | `tests/test_planning_lifecycle.py` or the CLI test: `--help` lists the new switch; the seven verbs unchanged. |
| D2 | `_add_objective_arguments` (1804–1921) | `add_objective_parser` | `amend` takes `--actor`, `--rationale`, `--field` (required), `--finding`; plus shared `--apply`/`--date`/`--root`. No `--replacement`, `--criterion`, `--classification`, `--authority`, `--approve`. | Add them; make `--field` optional only when a replacement is requested. | `--apply` diff-by-default; `--date`; `-Root/--root` suppression behaviour (1788–1801). | 420 | CLI fixture: without `--apply` the diff prints and no file changes. |
| D3 | `_objective_transition` (2096–2105) | `command_objective:2140` | Forwards `actor/rationale/field/findings/date`; never passes `replacement` (the kwarg exists only to be refused). | Forward the new facts and the approval. | The refusal print path `_refusal_line`; the no-op line `_noop_line`. | 420 | `tests/test_planning_lifecycle.py`: the CLI reaches the new path; a refusal exits 1 with its code. |
| D4 | `check` / `render`: `run_checks`, `command_render` (1593), region compare (1093–1108) | `roadmap.py check`; `roadmap.py render`; the next-status/next-action text | `check` compares the generated region and FAILs on a stale one (`roadmap-tree`); it never reads `accepts_when`. `render` writes only the generated regions, and only when changed. | `check` stays claim-blind (§7.4 explains why that is what keeps it green); if a claim-shape check is added it must be a new class, not a rewrite of `roadmap-tree`. | `0 fail, 29 warn` on the untouched corpus; the write-nothing-when-unchanged behaviour; the `roadmap-tree` comparison. | 419 / 421 | `uv run --no-sync python .ai/tools/roadmap.py check` before/after. |

### 2.7 Skills (3 units)

| # | Symbol (file:line) | Call site | Current behaviour | Required change | Must NOT change | Owner | Proving test |
| --- | --- | --- | --- | --- | --- | --- | --- |
| K1 | `plan-tasks/SKILL.md` — modes table (54–55), "never rewritten" rule (73), residual dispositions (129–144); `references/decomposition-rules.md` (58–60) | The only task-authoring procedure; `EXTEND` (55) currently says "an appended `sources` or `amendments` entry … never a rewritten statement" | The amendment rule is stated as "a change is an appended, attributed amendment" with **no** replacement kind, no classification, no authority, and no impact-analysis/REPLAN trigger. | State the replacement contract, the classification vocabulary, the authority barrier, and the mandatory impact analysis + `REPLAN` after an approved amendment (claim C6). | The seven modes; the disposition table; the duplicate rule; "never rewritten". | 423 | The documented field list equals `AmendmentRecord.model_fields` (a doc↔schema assertion). |
| K2 | `implement-multiple-tasks`: `references/contracts.md:35,48`; `scripts/check_task_move.py` `_valid_amendment` (314–329), `_unamended_dependents` (332–365) | Every task closure; the batch closure branch | `_valid_amendment` accepts an amendment carrying only `actor`, `date`, `rationale`, `field`. A task-level amendment and an **objective**-level amendment are different records, and the helper only reads task records. | *No change required.* State the boundary: the helper validates task amendments; an objective replacement is validated by `planning_state` and the gate, never by the closure helper. | The five lifecycle fields; the protected digest; the `GO-WITH-CHANGES-UNAMED`/`BATCH-*` codes. | none (§14 F10 `verified_no_change`) | `tests/test_check_task_move.py`: the existing amendment tests; a task record with a replacement-shaped amendment is still accepted as attribution. |
| K3 | `validate-implementation/SKILL.md:44`; `references/findings-and-tasks.md:56,58,74` | Independent acceptance of every milestone and batch | Acceptance is judged "at the pinned revision" and a cancelled member needs an owner amendment. Nothing says the verdict is rendered against the **effective** criterion, or that a claim reference is resolved. | Add: accept against the effective criterion, quote the admitted/effective pair when they differ, refuse a superseded requirement, and send a requirement change to `plan-tasks` as a REPLAN. | The three review axes; the five verdicts; one verdict per batch. | **none — `reopen 423`** (§14 F9) | A doc↔gate assertion: every refusal code the skill names exists in `planning_acceptance`. |

### 2.8 Document and artifact surfaces (6 units)

| # | Symbol / surface | Current behaviour | Required change | Must NOT change | Owner | Proving test |
| --- | --- | --- | --- | --- | --- | --- |
| P1 | `.ai/tasks/templates/task_template.yaml:186` (`amendments: appended, attributed changes to the task`) | One comment line; the template is a two-document fixture and the loader validates neither document. | State the amendment fields and the impact/REPLAN expectation. | The two-document structure; the "fields in use beyond this template" list (178–192). | 423 | A docs assertion that the template's field list matches the model. |
| P2 | `docs/00-overview/development-process.md` — Objective lifecycle (82–106), Retention (241) | Lists the five states and their required `result`/`disposition` facts; the objective exemption survives cleanup. No amendment model, no effective text, no authority. | Add the amendment contract in the section that already owns the lifecycle. | The five-state table; the retention exemption wording; the receipts table. | 423 | A docs test/check that the section's field list matches `ObjectiveRecord`. |
| P3 | `docs/00-overview/decision-register.md:179` (`AM-1`), `:180` (`EB-1`) | Both rows are **present and active**. `AM-1` states the whole contract; `EB-1` states `The roadmap hierarchy becomes Milestone → Objective → [Optional Batch Parent] → Task`. | Cite, never rewrite. | Both rows verbatim. | 423 | — |
| P4 | `.ai/roadmap.yaml` (9 milestone rows, 67 claims @253edc92; 10 rows / 75 claims in the working tree) | Claims are free text; 40 duplicate a criterion verbatim with no id; 7 are YAML mappings that the loader stringifies (§12.2). | Migrate the duplicates to `OBJ-NNN/Cn`, give the rest stable ids, and **quote** every claim so a colon cannot turn it into a mapping. | Every non-duplicated row's text; the `C1 · …` label format the requirement regex understands; the 10-row count. | 419 (+425 for the loader refusal) | The registry inventory and `check`. |
| P5 | `.ai/objectives.yaml` (14 objectives @253edc92; 15 in the working tree; 2 amendments, both legacy four-field) | `OBJ-001.amendments[0]` is the attributed `field: accepts_when` record written in 472886e8. `OBJ-014.amendments[0]` is `field: criteria`. Neither carries a criterion, a replacement, a classification or an authority. | Append the reconstructed R08 replacement to `OBJ-001` (§11). Do not edit either existing entry. | Both existing entries byte-identical; `OBJ-001.statement` and all 80 criteria. | 419 | `tests/test_planning_lifecycle.py` / a diff assertion: admitted text unchanged after the append. |
| P6 | `docs/roadmap/r-06-planning-workflow.md:77` (`## AMD-01`) | The anchor exists, so the link the `AMD-01` row points at resolves and `check` reports no link failure (measured: `0 fail`). | No change by this milestone; the plan's declared caveat is already discharged. | The heading text. | docs lane | `check`. |

---

## 3. Admitted text, effective text and derivation

### 3.1 The three texts, named once

| Name | Definition | Live instance |
| --- | --- | --- |
| **Admitted text** | `CriterionRecord.statement` — written at admission, never rewritten. | `OBJ-001/C8` ends `…with hand prose preserved.` |
| **Effective text** | `effective_criterion(criterion, amendments)` — the admitted text when no approved replacement exists, otherwise the last approved replacement's text. | After the R08 reconstruction: the same sentence with the batch clause inserted (§11.2). |
| **Claim text** | The registry string under `milestone.accepts_when`. A claim either **references** a criterion (`C8 — OBJ-001/C8`) or **states** a milestone-wide criterion. A claim is never the home of an abundance requirement. | `PWF-01`'s `C8` currently carries the effective text inline (the inline edit). |

### 3.2 The one derivation

```python
# planning_state.py — the ONLY implementation of the derived text
def effective_criterion(
    criterion: CriterionRecord,
    amendments: Sequence[AmendmentRecord],
) -> str:
    """Return the effective statement: the last approved replacement, else the admitted text."""
    text = criterion.statement
    for amendment in amendments:                       # ledger order, never date order
        if amendment.kind != "replacement":
            continue
        if amendment.state != "approved":
            continue
        if amendment.criterion != criterion.id:
            continue
        text = amendment.replacement                    # non-null: the model requires it
    return text
```

Rules that make it single and deterministic:

- **Ledger order, not date order.** Two amendments may share a date (the live corpus already has two dated 2026-12-12), so ordering on `date` is not stable. The ledger is append-only, so position is the order.
- **Approved only.** A `proposed` replacement never moves the text (claim C1 + 420's "recorded but not effective until an authorised approval exists").
- **Whole text, not a patch.** A replacement is the complete statement; no diff, no anchored insertion, so no consumer has to interpret a patch language.
- **Pure.** No clock, no filesystem, no ledger revision, no environment. The same `(criterion, amendments)` always returns the same string.

Consumers that **must call it** and must not re-derive: `planning_acceptance._evidence_row` (A8), `planning_acceptance.resolve_claim_reference` (A5), `planning_render` (R2/421), `planning_retention._objective_cites` (T6, if it reads the effective text), `planning_lifecycle` (L1/L4, to validate and to stamp the fingerprint).

### 3.3 Proof that no consumer derives its own text today

The full-text search for a second implementation is negative because **no implementation exists**: `grep -rn "effective" .ai/tools/` finds no derivation, and the two places that touch criterion text today do something else entirely:

| Site | What it does with text | Why it is not a derivation |
| --- | --- | --- |
| `_requirement_label` (435–449) | Strips a `Cn` label prefix and a leading separator. | Normalisation of a claim's label, not a text substitution. |
| `_objective_cites` (1035–1040) | `path in criterion.statement` substring test. | Path discovery, not text derivation. |

Everything else reads `criterion.statement` verbatim (`_evidence_row:940`, `_objective_label`, panel heading `:1004`). The risk the plan names — "a consumer derives its own effective criterion text" — is therefore **structural, not present**: it becomes possible only after `416` adds a second text, which is why the derivation must land in the same task, in `planning_state`, and be the sole export.

---

## 4. Amendment schema and replacement kind (design 1)

### 4.1 Requirements the shape must satisfy

1. `AM-1`: the amendment names `criterion`, `replacement`, `classification`, `authority`, actor, date, rationale.
2. `AM-1` rejected alternative: replacing a criterion is **not** a value of `field`, and `field` keeps exactly one meaning.
3. `420`'s criterion: a proposal is recorded but not effective until an authorised approval exists.
4. Plan 99's compatibility policy: the two live amendments must validate **and render** unchanged; no migration.
5. `extra="forbid", strict=True, frozen=True` stays.

### 4.2 The record

```python
AMENDMENT_KINDS = frozenset({"scope", "replacement", "waiver"})
AMENDMENT_STATES = frozenset({"proposed", "approved"})
CLASSIFICATIONS = ("clarifies", "strengthens", "weakens")

class AmendmentRecord(_Record):
    """One attributed, append-only amendment to an admitted objective."""

    # — unchanged, required for every kind —
    actor: str = Field(min_length=1)
    date: Dates
    rationale: str = Field(min_length=1)

    # — legacy scope authorisation (the only kind the corpus carries today) —
    field: str | None = None

    # — the replacement kind —
    kind: Literal["scope", "replacement", "waiver"] | None = None
    state: Literal["proposed", "approved"] | None = None
    criterion: str | None = Field(default=None, pattern=_CRITERION_ID)
    replacement: str | None = Field(default=None, min_length=1)
    classification: Literal["clarifies", "strengthens", "weakens"] | None = None
    authority: str | None = Field(default=None, min_length=1)

    # — the approval act, distinct from the recorded authority —
    approved_by: str | None = None
    approved_at: Dates | None = None

    @model_validator(mode="after")
    def _check_kind(self) -> AmendmentRecord:
        """Refuse a record that mixes the two meanings of an amendment."""
        replace = self.kind == "replacement"
        if replace:
            if self.field is not None:
                raise ValueError(
                    "'field' must be absent on a replacement: it means "
                    "'authorisation to reduce scope' and carries one meaning only"
                )
            missing = [
                name
                for name, value in (
                    ("state", self.state),
                    ("criterion", self.criterion),
                    ("replacement", self.replacement),
                    ("classification", self.classification),
                    ("authority", self.authority),
                )
                if not value
            ]
            if missing:
                raise ValueError(
                    "'kind: replacement' requires " + ", ".join(missing)
                )
            if self.state == "approved" and not (self.approved_by and self.approved_at):
                raise ValueError(
                    "an approved replacement requires 'approved_by' and 'approved_at'"
                )
            if self.state == "proposed" and (self.approved_by or self.approved_at):
                raise ValueError("a proposed replacement carries no approval")
        else:
            if not self.field:
                raise ValueError("a scope/waiver amendment requires 'field'")
            if any(
                value is not None
                for value in (
                    self.criterion,
                    self.replacement,
                    self.classification,
                    self.authority,
                    self.approved_by,
                    self.approved_at,
                )
            ):
                raise ValueError(
                    "the replacement fields belong only to 'kind: replacement'"
                )
        return self

    @property
    def is_replacement(self) -> bool:
        """Return whether this entry is a criterion replacement."""
        return self.kind == "replacement"
```

Validation rules, stated as rules rather than prose:

| Rule | Refusal |
| --- | --- |
| `kind` absent ⇒ `scope` (legacy) | — (no materialised default; see 4.3) |
| `kind == "replacement"` ⇒ `field is None` | `ValueError`: one field, one meaning |
| `kind == "replacement"` ⇒ `state`, `criterion`, `replacement`, `classification`, `authority` all present | `ValueError` naming each missing fact |
| `state == "approved"` ⇒ `approved_by`, `approved_at` present | `ValueError` |
| `state == "proposed"` ⇒ no approval facts | `ValueError` |
| `kind != "replacement"` ⇒ `field` present, replacement fields absent | `ValueError` |
| `classification == "weakens"` ⇒ the **approver** must be `maintainer` | Not the model's rule — the authority policy (`A14`), because 416 must not grow a second authority implementation |
| `criterion` names a declared criterion of the owning objective | `ObjectiveRecord._check_admission` (S2), mirroring `_check_result`'s `unknown-criterion` |
| `replacement` must differ from the admitted text | `ObjectiveRecord._check_admission`: a replacement that changes nothing is a no-op, refused so history does not accumulate empty entries |
| `approved_by` must not be the same **role** as `actor` when `actor == "planner"` | `A14` (`self-approval` code), not the model — the R08 reconstruction is approved by the role that made the ruling (§11.3) |

### 4.3 Why legacy amendments stay valid without migration

- **Every new field defaults to `None`, and none is materialised.** `L6` re-serialises the whole ledger with `model_dump(exclude_none=True)` on the next write, so a non-`None` default (`kind: str = "scope"`) would rewrite the two live entries the first time anyone runs `roadmap objective amend`, producing a spurious ledger diff and breaking the "no existing objective changes shape" policy. `None` keeps both entries byte-identical.
- **`field` becomes optional only in type, not in effect.** A legacy entry carries `field`, so the else-branch validator accepts it unchanged; the two live entries (`field: accepts_when`, `field: criteria`) pass by construction.
- **`is_replacement` is a property, not a stored flag.** A legacy entry is read as a scope authorisation without writing anything, exactly as `scope_amendment` reads it today.
- **No schema-version bump.** S9 stays at 1: adding optional fields is backward compatible, and a bump would refuse the entire ledger (`schema-unknown-version`).
- **The legacy interpretation is unchanged.** `field: criteria` keeps its scope-reduction reading (`AM-1`: "never silently treated as a replacement"). The type change cannot reinterpret it because the replacement branch requires `kind`, which no legacy entry has.

### 4.4 The derivation's ordering guarantee, restated as a test

| Input | Expected effective text |
| --- | --- |
| No amendments | admitted text |
| One `proposed` replacement | admitted text |
| One `approved` replacement | its `replacement` |
| Two approved replacements, listed in ledger order | the second |
| Two approved replacements with the **same date**, listed in ledger order | the second |
| An approved replacement of a different criterion | admitted text |
| An approved `scope` amendment for the criterion | admitted text |

---

## 5. Evidence binding surface (design 2)

### 5.1 The two candidates

| | Revision counter | Deterministic content fingerprint |
| --- | --- | --- |
| What it stores | `criterion_revision: int` on the criterion and on the evidence row | `criterion_fingerprint: str` = `sha256` of the effective text |
| What makes it move | The writer increments the counter on approval | The text changes; the value is a pure function of the text |
| Hand-edited ledger | Diverges silently: the counter is state, not a fact | Cannot diverge: the value is recomputable from the file |
| Branch / worktree merge | Two counters both "2" mean different texts | Identical texts give identical values across worktrees |
| A bypassed inline edit | Invisible | **Detected** — the fingerprint of the effective text no longer matches |
| Migration | Existing rows have no revision ⇒ a default must be chosen, and the default is unfalsifiable | Existing rows have no fingerprint; its absence is meaningful (§5.3) |
| Second store | Introduces a mutable derived fact into an append-only record | Introduces nothing mutable |

### 5.2 Recommendation: the fingerprint

`planning_state.criterion_fingerprint(text: str) -> str`:

```python
def criterion_fingerprint(text: str) -> str:
    """Return a deterministic fingerprint of one effective criterion text."""
    normalised = " ".join(unicodedata.normalize("NFC", text).split())
    return hashlib.sha256(normalised.encode("utf-8")).hexdigest()
```

Why the fingerprint wins here:

1. **It is the only candidate that detects the defect this milestone exists to repair.** `G4` was an inline text edit that bypassed every record. A counter would have been blind to it; a fingerprint recomputed from the text is not.
2. **The ledger is hand-editable and is edited by agents.** Any bookkeeping integer will eventually disagree with the text. A pure function cannot.
3. **It needs no migration and no second store.** `EvidenceRecord` gains one optional field (S4); a legacy row stays valid.
4. **The existing `revision` field is already taken.** It means "the repository revision the proof was observed at" (`688–694`), the axis the acceptance report already prints. Reusing the name for a criterion counter would overload one field with two meanings — the exact defect `AM-1` refuses for `field`.
5. **It is decidable at the boundary.** `_evidence_row` can answer "does this proof belong to the current text" without a clock, a history walk or a lock.

Cost, stated honestly: a *cosmetic* whitespace change to a criterion invalidates evidence. That is acceptable because the text is append-only through a writer that renders it (`L6`) and the normaliser collapses whitespace; and it errs toward refusal, never toward a false `PROVEN`.

### 5.3 What a legacy evidence entry does when its criterion has been amended

| Row state | Criterion state | Verdict | Code |
| --- | --- | --- | --- |
| `criterion_fingerprint is None` | no approved replacement for that criterion | `PROVEN` (today's behaviour) | — |
| `criterion_fingerprint is None` | ≥1 approved replacement (before **or** after the row was written) | `BLOCKED` | `stale-evidence` |
| fingerprint equals the current effective text | any | `PROVEN` | — |
| fingerprint differs | any | `BLOCKED` | `stale-evidence` |
| row names a criterion the objective no longer declares | — | `BLOCKED` | `unknown-criterion` (existing refusal) |

Three consequences that must be stated rather than discovered later:

- **"Amended before or after" is the same answer.** A fingerprint-less row is unprovable against an amended criterion regardless of when it was written, because the row carries no evidence of *which* text it proved. That is the conservative direction and it is the one `AM-1` asks for ("prior evidence never satisfies an amended criterion").
- **A revalidation appends, it does not rewrite.** The sanctioned path is a new `EvidenceRecord` with the current fingerprint. That means `_evidence_index` must not be first-wins (A6): a stale first row would shadow a valid second one. Rule: a criterion is `PROVEN` when at least one row matches the current fingerprint; the presence of a stale row is reported as a finding (S8, WARN) but does not by itself block a revalidated criterion. This choice is deliberate: blocking on any stale row would make a revalidation impossible without deleting history, and deleting history is what this milestone forbids.
- **The live corpus cannot regress.** Measured: `0` objectives carry a `result` and `0` evidence entries exist at `253edc92` (§12.1). The binding's entire negative control is the empty set plus the fixtures. This is also the reason 417's risk is "unproven", not "dangerous" — see §14.

### 5.4 Where staleness is refused, and where it is reported

| Layer | Behaviour | Why |
| --- | --- | --- |
| `ObjectiveRecord._check_result` (S2) | presence of one entry per mandatory criterion by id — **no** staleness | A loader refusal on a stale row would make an achieved objective unloadable, i.e. one stale proof would FAIL the whole corpus. Shape ≠ proof. |
| `planning_acceptance._evidence_row` (A8) | refuses a stale row with `stale-evidence` | The gate is where "may this close" is answered. |
| `check` (S8) | WARN `stale-evidence` naming the objective, the criterion and the missing revalidation | Visible in the one lane a maintainer runs, without converting 0 fail into a fail on a corpus that has no stale rows today. |

### 5.5 The gap you must not skip: evidence has no home on an active objective

`_check_lifecycle` (822–843) refuses `result` on any state except `achieved`, and requires `result` when `achieved`. `EvidenceRecord` exists only inside `ResultRecord`. Therefore:

- an **active** objective (13 of the 14 live) has nowhere to record evidence;
- an **achieved** objective can be amended afterwards, and its `result.evidence` is then stale but structurally valid;
- an amendment that requires revalidation of a live, active objective has no place to put the revalidation until the objective is achieved.

Two honest readings, and the task must pick one:

1. **Achievement-time only** (recommended): evidence is a closure fact, so a replacement on an active criterion simply means "when you achieve, prove the new text". The gate's `NOT RUN`/`BLOCKED` rows already say this. No schema change beyond the fingerprint.
2. **A criterion-level evidence block** on `ObjectiveRecord` — a second evidence home, refused by `AM-1`'s "no second state store" and by plan 99's non-goals.

Recommendation 1, with one added rule: an approved replacement on an **achieved** objective must be refused unless the same transition also revalidates the affected criterion's evidence, because otherwise the accepted objective stays `achieved` on a stale proof. That refusal belongs to `planning_lifecycle` (`L1`, 420) with the gate as the second line of defence (`A12`, 418). Measured: no live objective is `achieved`, so this rule costs nothing today and prevents the first real false acceptance.

---

## 6. Acceptance gate and authority surface

### 6.1 What the gate refuses today (measured, not inferred)

`roadmap.py milestone accept-check PWF-01` at this session: `verdict: refused (exit 1)`, with

- 1 × `mandatory-objective` (`OBJ-001` still active),
- 39 × `undisposed-finding` (task 383's residual items carry prose dispositions outside the documented vocabulary — unrelated to this milestone but it is what the report prints),
- 20 × `unproven-criterion` — **10 for the claim rows and 10 for the criterion rows of the same 10 requirements**,
- and the evidence table prints **20 rows** for 10 requirements.

`roadmap.py milestone accept-check AMD-01`: 8 × `unproven-criterion`, each subject `item-1 … item-8`, reason *"no objective criterion carries 'item-N', so nothing could be run"*, and the criterion cell prints the **Python `repr` of a dict** (§12.2). The milestone that mandates `OBJ-NNN/Cn` references currently fails its own gate on its own claims.

### 6.2 The contradictions the gate would accept today, mapped to the task that must refuse them

| Contradiction | Where it is accepted now | Task |
| --- | --- | --- |
| An acceptance resting on a criterion weakened without maintainer authority | nowhere checks the authority of an amendment; `amend` accepts any actor (L5) | 418 (gate) + 420 (write) |
| A replacement stored as a scope reduction | `scope_amendment` returns any entry with `field ∈ A1`, so a replacement carrying `field` would clear a deferral | 416 (schema refuses `field` on a replacement) + 418 (positive guard) |
| A generic scope authorisation that names no criterion | `_objective_blockers:976` calls `scope_amendment(objective.amendments)` with **no** requirement, so any amendment clears a deferred/rejected objective | 418 |
| Acceptance against a superseded requirement | the evidence table compares text never; a pre-amendment proof stays `PROVEN` | 417 + 418 |
| Stale evidence reused silently | `_evidence_index` is id-blind and text-blind | 417 |
| One objective's evidence proving another's criterion | bare-id keys collide in TRR-01/TRR-02 | 417 |
| Acceptance against a claim that is not text at all | `_as_texts` stringifies a mapping; the row degrades to `NOT RUN` but the corruption is invisible in `check` | 425 (loader) |
| An obligation removed by flipping `mandatory` | not reachable — an amendment replaces `statement` only (S3) | 416 (keep it that way) |

### 6.3 The authority policy, stated once

| Classification | Change class | Approver |
| --- | --- | --- |
| `clarifies` | inside approved scope | `validator` or `maintainer` |
| `strengthens` | inside approved scope | `validator` or `maintainer` |
| `weakens` | any | `maintainer` only |
| any | product-intent change | `maintainer` only |
| any | mandatory-scope expansion | `maintainer` only |
| any | removal of an obligation | `maintainer` only |

One exported implementation (A14) consumed by the gate (`A12`) and the CLI (`L1`/`L5`); 420 must call it and must not restate the matrix (418's own acceptance criterion).

---

## 7. Registry claim and reference surface

### 7.1 What the registry carries today, precisely

| Measure | @`253edc92` | Working tree (with `AMD-01`) |
| --- | --- | --- |
| Milestones | 9 | 10 |
| Milestones with `accepts_when` | 9 | 10 |
| Total claims | **67** | **75** |
| Claims carrying a `Cn` label | 20 | 20 |
| Claims with **no** label (⇒ the gate derives `item-N`) | **47** (40 string + 7 mapping) | **55** (40 string + 15 mapping) |
| Claims that are not strings at all (YAML mappings, silently stringified) | **7** | **15** |
| Claims that duplicate an objective criterion **verbatim** | **40** | **40** |

The 40 verbatim duplicates are exactly the 40 unlabelled string claims, so the two properties coincide: **every claim that copies a criterion's text has also lost its id**, which is why the gate reports them as `item-N`/`NOT RUN` rather than as proved requirements. Named by milestone:

| Milestone | Duplicated claims | Bound objective |
| --- | --- | --- |
| `PA-ING-05` | 8 (`item-1 … item-8`) | `OBJ-002` |
| `PA-ING-06` | 9 (`item-1 … item-9`) | `OBJ-003` |
| `IA-01` | 2 (`item-1`, `item-5`) + 3 mapping-parsed (`item-2 … item-4`) | `OBJ-004` |
| `M03` | 3 (`item-1 … item-3`) | `OBJ-005` |
| `TRR-01` | 7 (`item-1 … item-7`) + 1 mapping-parsed (`item-8`) | `OBJ-006`, `OBJ-009`, `OBJ-010`, `OBJ-013` |
| `TRR-02` | 4 (`item-2 … item-5`) + 2 mapping-parsed (`item-1`, `item-6`) | `OBJ-007`, `OBJ-011`, `OBJ-012` |
| `DAI-01` | 7 (`item-1 … item-3`, `item-5 … item-8`) + 1 mapping-parsed (`item-4`) | `OBJ-008` |
| `PWF-01` | 0 (`C1 … C10` labelled) | `OBJ-001` |
| `EB-01` | 0 (`C1 … C10` labelled) | `OBJ-014` |
| `AMD-01` | 0 labels resolvable — 8 mapping-parsed | `OBJ-015` |

`419`'s premise — "*`PWF-01` and `EB-01` are the known duplicate rows*" (its description) and "*every other row is checked and kept valid*" — is measured false: those two rows are the **only** labelled-and-not-duplicated rows. `419`'s own acceptance criterion already requires the stronger thing ("Every remaining milestone claim carries a stable id; no row uses a positional `item-N`"), which cannot be satisfied by migrating two rows. See §14 F2.

### 7.2 The accepted claim forms

```
CLAIM_REFERENCE  = r"^(?P<label>[A-Z]\d{1,3})\s*[·—–-]\s*(?P<objective>OBJ-\d{3})/(?P<criterion>[A-Za-z][A-Za-z0-9_.-]*)$"
CLAIM_WIDE       = r"^(?P<label>[A-Z]\d{1,3})\s*[·—–-]\s*(?P<text>.+)$"   # text is not a bare reference
```

| Form | Example | Meaning | Gate row | Acceptance effect |
| --- | --- | --- | --- | --- |
| **A. Reference** | `C8 — OBJ-001/C8` | This claim *is* an objective criterion; the text is derived, never copied | One row, qualified `OBJ-001/C8`; the criterion row is **adopted**, not duplicated | Proof = the criterion's evidence at the **effective** text |
| **B. Milestone-wide** | `C4 · The release gate runs on every pull request` | A genuine milestone-level obligation with a stable id | One row keyed `MILESTONE/C4` | Must still be proved; see 7.5 for the evidence home |
| **C. Legacy positional** | any claim whose first token is not `Cn` | Pre-rule text; the id is derived as `item-N` and **never stored** | One row keyed `item-N` | `NOT RUN` — "nothing could be run" — because no criterion carries that id |

Validation rules for form A:

- The reference must resolve to an objective **bound to the same milestone** (`objective.milestone == milestone.id`); otherwise the gate's objective slice cannot contain it and the row would be `NOT RUN`. Refusal: `claim-reference` naming the row, the objective and the milestone.
- The criterion must exist on that objective. Refusal: `claim-reference` naming the missing `Cn`.
- The row's label (`C8`) and the referenced criterion id (`C8`) must agree; a mismatch is refused as **ambiguous** rather than silently keyed twice (otherwise one requirement appears under two ids).
- The effective text comes from `effective_criterion`, never from the claim string.

### 7.3 How a legacy positional `item-N` is handled so `check` stays green

`check` never reads `accepts_when` content — `_read_registry` only asks the model for a tuple of strings, and `roadmap.py check` compares the generated region and the schema. Therefore:

- **`check` is already green for all 55 claims that yield a derived `item-N`, 15 of which are mappings.** Nothing in the loader rejects them, and the lazy stringification is exactly what hides the mapping defect.
- The transition rule is therefore *not* "migrate or check fails"; it is: **`item-N` remains a derived, unsupported identifier in the gate, and is migrated to a stable id or a reference by `419`.** A row left as `item-N` after 419 is an inventory defect reported by the gate (`NOT RUN`) and by an optional new `check` WARN (`claim-reference`), never by rewriting the loader's tolerance.
- When the claim-shape refusal lands (S7/425), the 15 mapping claims become **FAIL** findings and `check` goes from `0 fail` to `15 fail` until `419` quotes them. That is why 425 must land *after* or *with* the 419 rewrite, and why the two must be sequenced deliberately (§14).

### 7.4 What the acceptance gate does with each form

| Form | Rows emitted | Blocker when unproven | Notes |
| --- | --- | --- | --- |
| A | 1 (qualified) | `unproven-criterion` or `stale-evidence` | The criterion's own mandatory row is suppressed, so 10 claims + 10 criteria become 10 rows, not 20 (fixes A9's measured duplication) |
| B | 1 (`MILESTONE/Cn`) | `unproven-criterion` unless an evidence home exists (§7.5) | Never `NOT RUN` — the id exists, the proof does not |
| C | 1 (`item-N`) | `unproven-criterion` with the `NOT RUN` detail (today's behaviour, unchanged) | The row count and wording must not change, so the 419 migration is visibly a reduction |

### 7.5 The unresolved sub-question 419 must answer

Form B has **no evidence home**: `_evidence_index` reads `objective.result.evidence` only, and an `EvidenceRecord.criterion` must match a declared criterion of an objective. So a milestone-wide claim either

- (i) is unprovable (always `BLOCKED`) — honest, but makes form B unusable; or
- (ii) is admissible only as a **reading** of referenced criteria, in which case it must not emit a row at all and must not be counted as a requirement; or
- (iii) is promoted to a real objective criterion (a new or existing objective), which the ruling permits but `419` must not do silently.

Recommendation: (i) until a milestone-wide claim is actually needed, because `AM-1` says genuine milestone-wide criteria "live in the registry with stable ids" — an id that cannot be proved is at least not a false `PROVEN`. State it as the rule in the process document (423) and as the reason form B currently has no live instance (measured: all 67 claims are intended as criteria; 40 copy one verbatim).

---

## 8. Lifecycle amend CLI surface

| Question | Answer at `253edc92` |
| --- | --- |
| Is there an amend write path? | Yes — `roadmap objective amend --actor --rationale --field [--finding] [--date] [--apply]`. |
| Can it change text? | No. `replacement` is an accepted kwarg whose only purpose is the `protected-field` refusal (954–964); the CLI never passes it. |
| Who may amend? | **Anyone.** `amend_objective` calls only `_require` on `actor`; `_authorised_role`/`_acceptor` are not used. Measured. |
| Can it propose without approving? | No such state exists. |
| Is it idempotent? | Yes, by a hand-built dict equality (973–975) — and that comparison **breaks** as soon as a field is optional or nested, because a hand-built `{"field": None}` never equals a dumped entry. |
| What does it write? | The whole ledger, re-rendered (`_render`), excluding `None` — so a materialised default on a new field rewrites unrelated entries. |
| Does it regenerate the views after apply? | Yes — `command_objective` regenerates through the renderer after `--apply` (2146). |

Required shape for 420, as symbols not prose:

```python
def amend_objective(
    root: Path,
    identifier: str,
    *,
    actor: str | None,
    rationale: str | None,
    field: str | None = None,             # optional: required only for scope/waiver
    findings: Sequence[tuple[str, str]] = (),
    kind: str | None = None,              # "scope" (default) | "replacement" | "waiver"
    criterion: str | None = None,
    replacement: str | None = None,
    classification: str | None = None,    # "clarifies" | "strengthens" | "weakens"
    authority: str | None = None,
    approve: bool = False,                # False = propose, True = approve
    decided_at: date | str | None = None,
) -> Transition: ...
```

Rules:

1. `kind` absent ⇒ today's scope path, byte-for-byte (including the `protected-field` refusal of a `replacement` on a protected field).
2. `kind == "replacement"` and `approve is False` ⇒ append `state: "proposed"`; the derivation ignores it; the diff is printed unless `--apply`.
3. `approve is True` ⇒ append a **second** entry recording the approval act (`approved_by`, `approved_at`) for the proposal it approves, or flip the proposal in place? **Append**, because the record is append-only (`protected-field`'s doctrine). The derivation reads the last approved entry, so an approval entry must itself carry the replacement payload, or point at the proposal by index. **Recommendation:** the approval appends a complete `state: "approved"` entry with the same payload; the proposal stays as history. Simpler to derive, impossible to rewrite, at the cost of a duplicated text in the file. State the alternative (an integer `proposal` reference) as rejected: an index is positional state, the very thing `AM-1` refuses for `item-N`.
4. Idempotency key = `_objective_document(candidate)` for the target objective, compared with the record — never a hand-built dict.
5. Authority: `planning_acceptance.may_approve(classification, change_class, approved_by)` whenever `approve is True`; refuse `self-approval` when `actor == "planner"` and `approved_by == actor`.
6. `unknown-criterion` when `criterion` is not declared by the objective; `replacement-noop` when the text equals the effective text.
7. An approved replacement on an `achieved` objective without concurrent revalidation of the affected criterion ⇒ refused (§5.5 recommendation 1).

---

## 9. Renderer, retention and generated-view surface

### 9.1 Renderer

- **Nothing in the renderer reads a criterion, a claim or an amendment today.** The objective node label is `OBJ-NNN · state` (398); the panel heading prints the objective's **statement** (1004); the dependency graphs are task-level. So "resolve and mark the effective criterion in generated views" has **no existing call site**, and `421`'s three named targets (`_milestone_cell`, `render_milestone_hierarchy`, `render_dependency_graphs`) contain exactly one plausible site (`render_milestone_hierarchy`'s panel heading) and two that cannot carry it.
- **The regression is mechanical, not subtle.** `roadmap.py:1091-1108` compares the generated region line by line and raises `roadmap-tree` **FAIL** on the first difference. Any renderer change that is not followed by `roadmap render` in the same commit turns `0 fail` into `≥1 fail`.
- **The marker must not enter Mermaid node ids.** `node_id` (235) sanitises and `validate_mermaid_structure` re-validates; a marker with `(` or `/` in a label is safe inside a quoted label, but an authority string with `|` or a newline is not. `_one_line`/`_short` (209–222) already exist for that.
- **`render_integrity_findings` prints check findings into the document**, so a new `stale-evidence` WARN also changes the generated region. 417's new class and 421's renderer change must therefore land in an order that keeps the region regenerated once.

### 9.2 Retention

The amendment history is **already retained**: `.ai/objectives.yaml` is an exact path in `_assert_retained_absent` (676) and `_retained_inventory` lists it as `objective-record` (646–647). So the milestone's risk is not "the purge deletes the history" — that is structurally impossible — it is the two inverse defects:

1. **A cleanup that keeps the record but not the evidence an amendment depends on.** Only reachable if an amendment gains a path field; `_objective_refusals`/`_objective_cites` read `result.evidence` and `criterion.statement` only.
2. **A widened `_objective_cites` that starts refusing live purges.** If T6 is extended to the effective text without care, a substring that appears only in a replacement could start refusing a legitimate cleanup — measured: `PWF-01`'s purge is already refused for other reasons (no accepted milestone exists), so no live impact today, but the fixture must prove the no-amendment path is byte-identical.

### 9.3 Generated views and the acceptance report

- The **acceptance report** is stdout, not a file, so it is not a generated region; A13's change affects only what is printed. But task 396's published table embeds `EVIDENCE_HEADER` verbatim ("the order is fixed here once and quoted rather than re-invented there", 221–223), so changing the six columns is a cross-task break.
- `docs/ROADMAP.md` is the only generated document; `check_generated_freshness` and the `roadmap-tree` comparison both police it.

---

## 10. Documentation and skill surface

| Document | State | Required |
| --- | --- | --- |
| `docs/00-overview/decision-register.md` | `AM-1` (179) and `EB-1` (180) both present, active, and together sufficient as authority | cite only |
| `docs/00-overview/development-process.md` | Objective lifecycle table (82–106) and retention exemption (241) state the state facts and the survival rule; **no amendment model** | add the amendment contract, the classification vocabulary, the authority barrier, the evidence binding rule and the reference forms |
| `.ai/tasks/templates/task_template.yaml` | one comment line for `amendments` (186) | the fields, the impact/REPLAN expectation |
| `.agents/skills/plan-tasks/**` | "appended, attributed amendment" with no replacement kind, no classification, no authority, no impact analysis (73, 54–55, 129–144) | the replacement contract + the mandatory impact analysis/REPLAN (claim C6) |
| `.agents/skills/validate-implementation/**` | acceptance at a pinned revision; no effective-text rule | accept against the effective criterion; refuse a superseded requirement (claim C6/C7) |
| `.agents/skills/implement-multiple-tasks/**` | closure helper validates **task** amendments | no change; state the boundary |
| `docs/roadmap/r-06-planning-workflow.md` | `## AMD-01` present at line 77 | no change |

One authoritative home per rule: the **contract** in the process document (423), the **procedure** in the skills, the **data** in the ledger and registry. `423`'s file list covers only `plan-tasks` and the process document, which leaves the validator skill (K3) unowned — §14 F9.

---

## 11. Recovered R08 wording and the authorised amendment

### 11.1 Recovered evidence — verbatim, from commit `472886e8`

Commit: `472886e898c316ccd00ddff7286af5ce77bdeff1`, `plan(EB-01): register execution batches and their task set`, author `Mko Bazuna <agent@mko-bazuna.local>`, date `Sat Dec 12 14:57:48 2026 +0300`. Provenance: `git log -S "hierarchy amended to include an optional batch parent" -- .ai/roadmap.yaml` returns **only** this commit, so the clause was introduced once and never touched again.

**Admitted text (the `-` line, `PWF-01` · `C8`, 402 characters):**

```
C8 · docs/ROADMAP.md renders a global map of every current milestone and, per current milestone, one top-down Milestone to Objective to Task hierarchy that includes retained done and cancelled tasks with task type, id and state labels, plus separate dependency graphs with prerequisite-to-dependent arrows and dashed external gates, and a second render is byte-identical with hand prose preserved (R08)
```

**Effective text (the `+` line, same claim, 499 characters):**

```
C8 · docs/ROADMAP.md renders a global map of every current milestone and, per current milestone, one top-down Milestone to Objective to Task hierarchy that includes retained done and cancelled tasks with task type, id and state labels, plus separate dependency graphs with prerequisite-to-dependent arrows and dashed external gates, and a second render is byte-identical with hand prose preserved (R08; hierarchy amended to include an optional batch parent by the Product Owner ruling of 2026-12-12)
```

**The difference is a pure insertion of 97 characters**, inside the existing `(R08)` parenthetical, before its closing `)`: `; hierarchy amended to include an optional batch parent by the Product Owner ruling of 2026-12-12`. Nothing else changed — verified by re-composing the admitted text with the insertion and comparing byte-for-byte. No later commit touched the claim (`git log --oneline -3 472886e8 -- .ai/roadmap.yaml` shows only this commit after `b3eff308`).

### 11.2 The amendment that should have been recorded

| Fact | Value | Status |
| --- | --- | --- |
| `criterion` | `C8` (of `OBJ-001`, the objective bound to `PWF-01`) | **recovered** — the claim's label is `C8` and `OBJ-001/C8` is the criterion the claim maps to; the two texts differ only by the claim's `C8 · ` label, its `(R08)` provenance marker and a trailing period in the criterion |
| `replacement` | `docs/ROADMAP.md renders a global map of every current milestone and, per current milestone, one top-down Milestone to Objective to Task hierarchy that includes retained done and cancelled tasks with task type, id and state labels, plus separate dependency graphs with prerequisite-to-dependent arrows and dashed external gates, and a second render is byte-identical with hand prose preserved; hierarchy amended to include an optional batch parent by the Product Owner ruling of 2026-12-12.` | **reconstruction** — the recovered insertion applied to `OBJ-001/C8`'s own statement form (which carries neither the label nor the `(R08)` marker and ends with a period). The alternative is to record the claim reading verbatim, which would import the label and the `(R08)` provenance token into a criterion that never had them. Labelled reconstruction, not invention: the inserted string is the recovered one, unchanged |
| `classification` | `clarifies` | **reconstruction of the classification**, justified in 11.3 |
| `authority` | `EB-1`: "The roadmap hierarchy becomes `Milestone → Objective → [Optional Batch Parent] → Task`." (decision register, row `EB-1`, Product Owner's binding decision of 2026-12-12), quoted in plan 98 §Authority as "R08 is amended to `Milestone -> Objective -> [Optional Batch Parent] -> Task`" | **recovered** from the register and plan 98, which cite the same ruling. The commit itself carries no authority field |
| `actor` | `product-owner` | **recovered from the ledger entry written in the same commit** (`actor: product-owner`). The commit's author line is the maintainer's agent identity; it records who executed the write, not who made the decision — and AM-1's `actor` is the deciding role, as the two live entries (`product-owner`, `planner`) show |
| `date` | `2026-12-12` | **recovered twice and consistent**: the ledger entry `date: 2026-12-12` and the commit date |
| `rationale` | `R08 (PWF-01 C8) amended by the Product Owner ruling of 2026-12-12, delegated to the execution-batch planning lane: the rendered hierarchy reads Milestone -> Objective -> [Optional Batch Parent] -> Task, and membership, orchestration and scheduling dependencies are visibly distinct.` (the tail of the existing `OBJ-001` amendment entry) | **recovered** — the existing entry's rationale already names the ruling and the new reading; the replacement amendment's rationale should restate this and add why a *text* change was needed (the model gap), which the existing entry's final sentence does |
| `state` | `approved` | **inferred by construction**: the change is live in the corpus and was applied under a ruling. No proposal record exists, because the mechanism did not exist |
| `approved_by` / `approved_at` | `product-owner` / `2026-12-12` | **reconstruction**: no approval field was ever written; the ruling is the approval |

### 11.3 Why `clarifies`, not `strengthens`

The test the ruling gives is whether the change *broadens the description* or *adds an obligation*:

- **Broadens:** the admitted text named a three-level hierarchy; the effective text admits an **optional** fourth level. A milestone with no batch renders exactly as before, so no existing obligation moves.
- **Adds nothing on its face:** the word is "optional", and the sentence asserts what the renderer *includes when a batch exists*, which the renderer already had to do for any task set.
- **The added verification demand lives elsewhere:** "membership, orchestration and scheduling dependencies are visibly distinct" is `EB-01`'s `C10`, a *different* claim in a *different* milestone. Attributing it to R08 would move a requirement into a row that never carried it.

If a reviewer reads the batch-parent rendering as a new obligation **on R08**, the correct classification is `strengthens`, and it is still authorisable — a validator inside approved scope, or the maintainer who in fact ruled. What is **not** defensible is `weakens`: no obligation was removed, no scope narrowed, no criterion dropped. Note that `419`'s authored change description independently says "classification `clarifies`", which agrees with this reading.

### 11.4 What the commit did *not* record, and why it matters

The commit recorded the change in two places, neither of which is an amendment with a replacement:

1. the claim text itself, edited in place — the `G4` defect: the admitted promise is no longer recoverable from the registry alone (only from Git);
2. an `OBJ-001` amendment with `field: accepts_when` and **no** `criterion`, **no** replacement, **no** classification, **no** authority — which `scope_amendment` reads as a *scope authorisation*, not as a text change.

`472886e8`'s own message states the reason, and its 13-word summary of the gap is the evidence 405's `G4` already recorded: "The registry row cannot carry an amendment (`extra="forbid"`), so the amendment lives on the claim text and on OBJ-001".

---

## 12. Compatibility surface for existing objectives and tasks (measured)

### 12.1 Counts

Measured with `git show 253edc92:.ai/…` and `git ls-tree` — not remembered, not copied from the plan:

| Measure | @`253edc92` (pinned) | Working tree (`AMD-01` write uncommitted) |
| --- | --- | --- |
| Objectives | **14** | 15 |
| … carrying `amendments` | **2** (`OBJ-001` `field: accepts_when`; `OBJ-014` `field: criteria`) | 2 |
| … carrying the new amendment fields (`kind`/`criterion`/`replacement`/`classification`/`authority`) | **0** | 0 |
| Objectives by state | 13 `active`, 1 `rejected` (`OBJ-013`) | 14 `active`, 1 `rejected` |
| Criteria | 80 | 88 |
| Objectives with `result` | **0** | 0 |
| `result.evidence` entries | **0** | 0 |
| Milestones | 9 | 10 |
| Milestones with `accepts_when` | 9 | 10 |
| Claims | 67 | 75 |
| Task records | **165** (40 `todo/` + 125 `done/`) | 175 (50 + 125) |
| `roadmap.py check` | `0 fail, 29 warn (exit 0)` | `0 fail, 29 warn (exit 0)` |

The plan's compatibility numbers (14 objectives, 165 tasks) are **confirmed at the pinned commit** and are exactly the working tree minus the `AMD-01` planning write (`OBJ-015` + ten task files + one milestone row). The `OBJ-015` criterion text itself says "the unchanged 14-objective and 165-task corpus", which is true of the corpus the milestone did not author.

### 12.2 The two measured defects inside that corpus

**Defect A — 15 claims are not text.** `_as_texts` (S7) stringifies a YAML mapping, so these 15 claims are stored as Python `repr` strings. The gate prints them as the criterion cell and degrades each to `item-N`/`NOT RUN`:

| Milestone | Claim index | Parsed shape |
| --- | --- | --- |
| `IA-01` | 2, 3, 4 | single-key mapping ("Authentication remediation lands" / "Authorization remediation lands" / "Security baseline remediation lands") |
| `TRR-01` | 8 | "The APPEND path is verified end to end" |
| `TRR-02` | 1, 6 | "The Theiss read and filter path is verified on a populated fixture" / "Completeness is verified on both read branches" |
| `DAI-01` | 4 | "Apply availability follows established selection validity …" |
| `AMD-01` | 1–8 | `C1 · OBJ-015/C1 …` with an inner `evidence: …`, so the colon creates the mapping |

**Defect B — criterion ids collide across objectives bound to one milestone.** `_evidence_index` keys on the bare id and `setdefault` keeps the first:

| Milestone | Objectives | Shared ids |
| --- | --- | --- |
| `TRR-01` | `OBJ-006`, `OBJ-009`, `OBJ-010`, `OBJ-013` | `C1`×4, `C2`×4, `C3`×2, `C4`×2, `C5`×2 |
| `TRR-02` | `OBJ-007`, `OBJ-011`, `OBJ-012` | `C1`×3, `C2`×3 |

With 0 evidence entries today this is latent; the moment `TRR-01`/`TRR-02` objectives achieve, one objective's proof can satisfy another's identically named criterion. `AM-1`'s `OBJ-NNN/Cn` reference is precisely the qualified identity that fixes it, which is why A6/A7 must change with 417 and not after.

### 12.3 Per-consumer compatibility statement

| Consumer | Behaviour that must be identical for the 14 objectives and 165 tasks |
| --- | --- |
| S1/S2/L6 `AmendmentRecord`/`ObjectiveRecord`/`_render` | Both live amendments validate; `_render` emits them byte-identically (no materialised defaults) |
| S3 `CriterionRecord` | 80 criteria unchanged; `mandatory`/`requires_discovery`/`resolution_action` semantics unchanged |
| S4/A6/A8 evidence | 0 live rows ⇒ no verdict changes; a fingerprint-less row on an unchanged criterion stays `PROVEN` (the fixture is the only proof) |
| S5/A4 claims | 67 claims keep their current rows and verdicts; `item-N` derivation unchanged |
| A1/A3/A10 scope amendments | The 2 live scope amendments keep clearing their objectives exactly as today; no replacement is visible to `scope_amendment` |
| A9/A13 report | 6 columns; one row per claim and per mandatory criterion (until 419's reference form collapses the duplication, which is a deliberate, reviewed change) |
| R* renderer | `docs/ROADMAP.md` structure, node ids, panel split and the two-render digest unchanged |
| T* retention | `.ai/objectives.yaml` retained; every preflight family unchanged; a no-amendment purge byte-identical |
| D* CLI | Seven verbs, `--apply` diff-by-default, refusal codes and exit codes unchanged |
| L3 refusal codes | All 24 existing codes and their `action` texts unchanged |
| S9 schema | Version stays `1` |
| K2 closure helper | Task amendments still validated by `_valid_amendment`'s four fields |

---

## 13. Blast-radius map with claim coverage (C1–C8)

| Claim | Reading (plan 99 §The eight claims) | Consumer rows | Coverage |
| --- | --- | --- | --- |
| `C1` | Admitted text and stable id immutable; authorised replacement append-only; effective derived | S1, S2, S3, §3.2 derivation, A12, R2 | **covered** — one derivation, five consumers |
| `C2` | Replacement is its own kind; records the six facts; `field` one meaning | S1, S2, L1, L2, A1, A2, A3 | **covered** — the "no `field` on a replacement" rule makes the separation structural |
| `C3` | Planner proposes; validator approves inside scope; maintainer for weakening; authorisation names the criterion | L5, A3, A10, A14, D1–D3 | **covered on the write path only after 420** — today no authority check exists on `amend` (§14 F6) |
| `C4` | Evidence binds to revision/fingerprint; prior evidence never satisfies an amended criterion | S4, S2, A6, A7, A8, A11, L4, §5 | **covered**, with the active-objective evidence-home gap (§5.5) as the open edge |
| `C5` | Claims reference `OBJ-NNN/Cn`; stable ids; generated views resolve the effective text | S5, S6, S7, A4, A5, R2, R4, P4 | **partially covered** — the resolver is tasked (419), but 40 rows need migration, 15 rows are not text, and 421's named render targets cannot carry the marker (§14 F2, F3, F8) |
| `C6` | Approved amendment triggers impact analysis across objectives/tasks/batches/deps/docs/verification; REPLAN; superseded acceptance refused | K1, K3, A10, A12 | **partially covered** — the refusal is tasked (418) and the REPLAN rule is tasked to 423, but only for `plan-tasks`; `validate-implementation` is unowned (§14 F9) |
| `C7` | Report shows admitted and effective text with authority, revision and evidence; history survives cleanup | A13, A9, A11, A12, T1–T5 | **covered** — T1–T5 confirm the history is *already* retained; the report is the work |
| `C8` | Existing records compatible; claims/references migrated; R08 recovered and reconstructed without fabricated evidence | S6, S7, S9, P4, P5, T6, §11, §12 | **partially covered** — the recovery is complete (§11), the migration's scope is under-measured (§14 F2) |

A claim with no consumer would be reported as a coverage gap. None is unowned; three are under-scoped, and the under-scoping is in the task files, not in the architecture.

`G4` (405's model gap, the defect that produced `AM-1`) is closed by this mapping: the amendment home is the objective ledger (P5), the replacement kind is representable (S1), the derivation is single (§3.2), and the R08 repair is a reconstruction through the mechanism rather than a second hand edit (§11).

---

## 14. Risk table — regression in the live corpus (29 warnings) and the negative test each task must ship first

| Task | Concrete regression it could cause now | Negative test that must exist **before** the change |
| --- | --- | --- |
| **416** | A required new field on `AmendmentRecord` makes `OBJ-001`'s and `OBJ-014`'s entries fail validation (`extra="forbid"`, `strict=True`), each becomes a `schema-*` **FAIL**, and the objective is **dropped from the ledger** — after which every task naming it is an unknown-objective finding. `0 fail` → `≥2 fail` plus a cascade. A non-`None` default (`kind="scope"`) instead rewrites both entries on the next `amend` write (`_render` + `exclude_none=True`). | `tests/test_planning_state.py`: the two live amendment entries, copied verbatim, validate; and a lifecycle write on a fixture leaves every other objective's bytes unchanged. |
| **417** | Two ways: (a) a bare-id evidence index lets `OBJ-006/C1`'s proof satisfy `OBJ-009/C1` in `TRR-01` (silent false `PROVEN`); (b) `_check_result` made staleness-aware makes an achieved objective with a stale row **unloadable**, i.e. one stale proof FAILs the corpus. | `tests/test_planning_acceptance.py`: two objectives sharing `C1` in one milestone resolve to two distinct rows; a fingerprint-less row on an unchanged criterion is `PROVEN` and the objective loads. |
| **418** | Changing `EVIDENCE_HEADER`'s six columns breaks task 396's published contract; changing `_objective_blockers`' requirement-narrowing changes which deferred/rejected objectives clear, and `OBJ-013` is `rejected` today (it carries no amendment, so the live verdict does not move — but a fixture must prove it). | `tests/test_planning_acceptance.py`: the header cells unchanged; the full-corpus acceptance verdict for `PWF-01` and `AMD-01` identical before/after (same blocker multiset) for criteria that never moved. |
| **419** | Three ways: (a) migrating 2 rows leaves 40 duplicates and 40 positional ids, so its own acceptance criterion is unmeetable; (b) rewriting claims without `roadmap render` in the same commit ⇒ `roadmap-tree` **FAIL**; (c) editing a claim that a task references changes `docs/ROADMAP.md` only — but a *typo* in an `OBJ-NNN/Cn` reference makes the row `NOT RUN`, silently reducing what acceptance asks for. | `tests/test_planning_acceptance.py`: a dangling/malformed/ambiguous reference is refused; and a corpus diff assertion that every non-migrated claim is byte-identical. |
| **420** | Three ways: (a) the hand-built idempotency dict (`973–975`) with `field: None` never matches a dumped entry ⇒ a repeated `--apply` appends a duplicate amendment, and the derivation then reads the duplicate as the last approved one; (b) an unvalidated `--authority` string lets a planner self-approve a weakening; (c) passing `replacement` on a protected field must still be refused `protected-field`. | `tests/test_planning_lifecycle.py`: propose twice ⇒ one entry; a planner's proposal approved by the planner ⇒ `self-approval`; `field: statement` + replacement ⇒ `protected-field`. |
| **421** | A renderer change without regeneration ⇒ `roadmap-tree` **FAIL** on `docs/ROADMAP.md`; a non-deterministic marker (set iteration, dict order, a raw authority string with a pipe or newline) breaks the two-render digest; a marker inside a Mermaid node id breaks `validate_mermaid_structure`. | `tests/test_roadmap_render.py`: two renders byte-identical; the non-amended milestone's region identical to the pinned baseline; the structural validator passes. |
| **422** | Extending `_objective_cites` to the effective text can start refusing a legitimate cleanup (a substring that appears only in a replacement); the inverse — an amendment-cited artifact deleted — needs an amendment path field that does not exist, so the risk is a *fabricated* protection with no carrier. | `tests/test_planning_retention.py`: a no-amendment objective is retained exactly as today; a purge fixture keeps the history; the seven existing preflight refusals still fire. |
| **423** | Documenting a field, a refusal code or a vocabulary the code does not have (or omitting one it does) — the document becomes the second source of truth this milestone exists to prevent. | A doc↔schema assertion: every field and refusal code the contract names exists in `planning_state`/`planning_lifecycle`/`planning_acceptance`, and vice versa. |
| **424** | Reporting a green suite as acceptance; restating 416–423's tests instead of executing the negative halves (no second derivation, no consumer re-derivation, a real REPLAN trace). | The negative fixtures themselves (two sequential replacements, a weakening without authority, a stale-evidence acceptance, a superseded-requirement acceptance, a duplicated claim, a cleanup that would drop the history) executed at a pinned revision, each failing before and passing after. |
| **425** (new) | Non-string claims stay silently stringified: the milestone's own gate prints a dict `repr` as a requirement and calls it `NOT RUN`, and `check` reports `0 fail`. | A claim written as a mapping is refused with the milestone and the index named; the other four `Texts` consumers still coerce a string list. |

### 14.1 The three highest risks

1. **416 drops two live amendment records and their objectives.** The loader is `extra="forbid"` and non-coercing; every new field must be `| None = None`, and the derivation must accept the legacy four-field entry. This is the single change that can turn the compatibility control (14 objectives, `0 fail`) into a cascade, and it is a one-line mistake (a default instead of `None`).
2. **421 changes the only generated document without regenerating it.** `roadmap.py:1093-1108` compares the region line by line; a stale region is a hard `FAIL`. The renderer must also stay byte-deterministic, and the marker must not enter a Mermaid node id.
3. **417/418 leave the evidence key unqualified.** `TRR-01` binds four objectives that all declare `C1` and `C2`; the bare-id index proves one objective's criterion with another's evidence. There is no evidence in the corpus today, so no test will fail — which is exactly why the fixture must exist before the code does.

---

## 15. Findings and dispositions

| # | Finding | Severity | What it would accept or lose | Disposition | Target |
| --- | --- | --- | --- | --- | --- |
| F1 | `_as_texts` (S7) silently stringifies a YAML mapping, so 15 claims (7 at the pinned revision, 8 of them `AMD-01`'s own) are stored as Python `repr` and the gate prints them as requirement text | **critical** | A requirement is destroyed at load; `AMD-01` cannot pass its own gate; `check` reports `0 fail`, so nothing tells anyone | `new task` **425** — add the claim-shape refusal (FAIL) and the fixture | 425 |
| F2 | 40 claims across 7 milestones duplicate an objective criterion verbatim and carry no `Cn` id; `419`'s premise names two rows (`PWF-01`, `EB-01`), which are the only non-duplicated rows | **critical** | `419`'s own acceptance criterion ("no row uses a positional `item-N`") is unmeetable as scoped; the milestone closes with 40 `NOT RUN` rows | `reopen 419` — widen the migration set to the 40 named rows (with `425`'s quoting fix) | 419 |
| F3 | The `AMD-01` registry row's 8 claims are unquoted text containing `evidence: …`, so each parses as a mapping | **major** | The milestone that mandates references ships the defect it forbids | `reopen 419` — quote every claim in the rows it rewrites, `AMD-01` included | 419 |
| F4 | `_evidence_index`/`_criterion_ids` key on the bare criterion id; `TRR-01` declares `C1` four times and `TRR-02` three | **critical** | A false `PROVEN`: one objective's evidence satisfies another's identically named criterion | `reopen 417` — qualify the key and add the two-objective fixture | 417 |
| F5 | Evidence exists only inside an achieved objective's `result`; an approved replacement on an achieved objective leaves a stale proof structurally valid | **major** | An accepted objective stays `achieved` on evidence that no longer proves its criterion | `reopen 417` (binding + `_check_result` boundary) and `reopen 420` (refuse the amendment without revalidation) | 417, 420 |
| F6 | `amend_objective` performs **no** role check: `actor` is any non-empty string, and any entry with `field ∈ AMENDMENT_SCOPE_FIELDS` clears a deferred/rejected objective at the gate | **critical** | An unauthorised planner writes a scope authorisation that a later acceptance quotes as the owner's | `new task` **420** — the authority policy is 418's export, consumed on the write path | 420 |
| F7 | A replacement carrying `field` would be read as a scope authorisation by `scope_amendment` | **major** | The rejected alternative of `AM-1` re-enters through the back door: one field, two meanings | `new task` **416** — refuse `field` on a replacement, and add the positive kind guard in 418 | 416 |
| F8 | `421` names `_milestone_cell`, `render_milestone_hierarchy` and `render_dependency_graphs` as the sites to "mark the effective criterion", but the first and third render no claim text and the second prints an objective's **statement**, not a criterion | **major** | The marker has no call site, so the claim is delivered by a test that proves nothing about the view | `reopen 421` — re-target to the one site that carries requirement text (or add a claims section) and keep the two-render digest | 421 |
| F9 | `validate-implementation` (K3) owns "acceptance against a superseded requirement is refused" and is not in any task's `files:` block | **major** | The rule ships undocumented in the procedure that actually performs acceptance; the gate refuses while the verdict still passes | `reopen 423` — add the skill's SKILL.md and `references/findings-and-tasks.md` | 423 |
| F10 | `check_task_move._valid_amendment` validates task amendments with the legacy four fields only | minor | Nothing: task and objective amendments are different records, and the helper reads task records only | `verified_no_change` — evidence: `check_task_move.py:314-329`, schema fields, `planning_state.AmendmentRecord` | — |
| F11 | A non-`None` default on any new amendment field rewrites the two live entries on the next write (`_render` + `exclude_none=True`) | **major** | The compatibility control (no existing objective changes shape) is broken by a one-word default | `new task` **416** — every new field `str \| None = None`, with the byte-identical re-render test | 416 |
| F12 | The renderer prints check findings into the generated region (`render_integrity_findings`), so 417's new `stale-evidence` WARN also changes `docs/ROADMAP.md` | minor | Two tasks each regenerate the same region and neither owns the final bytes | `bounded_deferred` — sequence 417 before 421 and regenerate once, in 421's commit; re-entry: the first `stale-evidence` class lands | 421 |
| F13 | `_objective_cites` reads `criterion.statement` only, so an amendment that names a path is invisible to the purge | minor | A cleanup could delete an artifact an amendment cites — only if an amendment gains a path field, which it does not today | `bounded_deferred` — 422 states the absence; re-entry: an amendment path field is introduced | 422 |
| F14 | `_objective_blockers` clears a deferral on **any** scope amendment, naming no criterion | **major** | The ruling's "a scope authorisation names the specific criterion" is not enforced anywhere | `new task` **418** — require the criterion in `scope_amendment` | 418 |
| F15 | The `AMD-01` plan declares one `check` link failure until the docs lane adds the heading; the heading is already present (`r-06:77`) and `check` is `0 fail` | advisory | Nothing — the caveat is discharged | `verified_no_change` — evidence: `roadmap.py check` → `0 fail, 29 warn`; `docs/roadmap/r-06-planning-workflow.md:77` | — |

**Count:** 15 material findings. 11 of them carry 12 `new task`/`reopen` dispositions across 8 owning tasks (F5 has two targets: 417 and 420); F10 and F15 are `verified_no_change`; F12 and F13 are `bounded_deferred`. §16 adds 8 advisory recommendations.

---

## 16. Recommendations (advisory)

| # | Recommendation | Why it matters | Effort | Priority |
| --- | --- | --- | --- | --- |
| R1 | `[BEST-PRACTICE]` Make the claim grammar **data**, not a regex in a gate: one `CLAIM_FORMS` table in `planning_state` with the two forms, and one parser used by the gate, the renderer and `check`. | Three consumers will otherwise each grow a regex, and the first divergence is a requirement nobody sees. | small | recommended |
| R2 | `[SPEC-DEVIATION]` 421's targets vs the code (F8). | A task naming a symbol that cannot carry its change is delivered by a test of nothing. | trivial | recommended |
| R3 | `[DOC-UPDATE]` State in the process document that **evidence is a closure fact** (achievement-time), so a live objective's amendment means "prove the new text at achievement", not "a new evidence block". | Prevents the second evidence store `AM-1` forbids from being invented later. | small | recommended |
| R4 | `[BEST-PRACTICE]` Make the fingerprint function part of the public `planning_state` surface and assert it in a golden test (`sha256` of a known sentence), so a refactor cannot silently change the binding. | An evidence binding whose function drifts invalidates every proof at once, silently. | trivial | recommended |
| R5 | `[BEST-PRACTICE]` Add a `check` WARN for a claim with no label (form C) after the 419 migration, so a future author learns the rule from the tool instead of a doc. | The 40 duplicates were authored by four different lanes over months; the tool is the only teacher that scales. | small | recommended |
| R6 | `[DOC-UPDATE]` Record the R08 reconstruction's exact strings (admitted, effective, replacement) in the process document or the amendment rationale, not only in this report — the report is deleted when `AMD-01` is accepted. | This report is a milestone artifact and is purged at acceptance (process doc, Retention); the recovered pair would vanish with it. | small | **recommended, high** |
| R7 | `[BEST-PRACTICE]` Prefer reusing `REFUSAL_CODES`/`BLOCKER_CODES` codes over new prose in the acceptance report, and test that every code the skills name exists. | The report is read by agents that branch on codes; a code that exists only in a document is a dead branch. | small | recommended |
| R8 | `[SPEC-DEVIATION]` The plan's "two known claim rows" and `OBJ-015`'s "unchanged 14-objective and 165-task corpus" are consistent with the pinned commit but not with the registry's real claim inventory; `OBJ-015/C8` should be read as "the corpus that existed before this milestone", not "the corpus as it will be when 419 finishes". | A compatibility claim that quietly excludes 40 rows is the kind of statement this milestone exists to stop. | trivial | recommended |

---

## 17. One-line answers

| Question | Answer |
| --- | --- |
| Consumer count | **53** — 40 symbol-level units over 6 modules, 3 skills, 6 document/artifact surfaces |
| The one derivation | `planning_state.effective_criterion(criterion, amendments)`; five consumers call it, none re-derives |
| Amendment record shape | Existing four fields unchanged; `kind`/`state`/`criterion`/`replacement`/`classification`/`authority`/`approved_by`/`approved_at`, all `str \| None = None`, with a kind validator that forbids `field` on a replacement |
| Legacy amendments | Valid with no migration because every new field is `None` and the writer excludes `None`; the two live entries are byte-identical after any write |
| Evidence binding | **Fingerprint** — `sha256` of the NFC-normalised, whitespace-collapsed effective text; it is the only candidate that detects the inline edit this milestone repairs |
| Legacy evidence on an amended criterion | `BLOCKED`/`stale-evidence`, regardless of when it was written; revalidation appends a row and the index matches by fingerprint, not by first-wins |
| Claim forms | `C8 — OBJ-001/C8` (reference), `C4 · <text>` (milestone-wide, stable id), and legacy `item-N` derived and never stored |
| `item-N` and `check` | `check` never reads claims, so it is already green; `item-N` stays a gate-level `NOT RUN` until 419 migrates the row |
| Why `clarifies` | The change admits an **optional** level and moves no obligation; the distinction/visibility demand is `EB-01`'s `C10`, not `R08` |
| R08 pair source | `472886e8`, `git show 472886e8 -- .ai/roadmap.yaml`, admitted 402 chars / effective 499 chars, a pure 97-char insertion before the closing parenthesis of `(R08)` |
| Measured corpus @`253edc92` | 14 objectives / 2 amendments / 80 criteria / 0 evidence / 9 milestones / 67 claims / 165 tasks / `0 fail, 29 warn` |
| Measured registry defects | 40 verbatim duplicates (7 rows), 15 non-string claims (7 pinned), 20 labelled / 55 derived ids, `TRR-01` `C1`×4 |
| Highest risk | 416 dropping the two live amendment records and their objectives; second, a renderer change without regeneration; third, an unqualified evidence key |
