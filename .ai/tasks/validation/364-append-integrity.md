# Validation — task 364 research verdict (managed APPEND integrity)

- Repository: `C:\py_dev\mkobi\.worktrees\playful-tiger`
- HEAD at review: `1430394d` (report compiled at `4c6f2c6a`; `src/` and `tests/` verified unchanged between the two)
- Report under review: `.ai/research/364-managed-append-duplicate-detection-and-correction-semantics.md` (911 lines)
- Spec: `.ai/tasks/todo/364-research-managed-append-duplicate-detection-and-correction-semantics.yaml` (identical to `.ai/tmp/main-specs/364.yaml` — `git diff --no-index` shows no content difference, line endings only)
- Mode: read-only. No source, test, docs, task or Git mutation. At the start of the review `git status --short --untracked-files=all` showed `?? .ai/research/364-…md` only and `git diff --stat` was empty. **Before this review finished, another session began editing the same worktree** (`343…_DONE.yaml`, `docs/02-dashboards/dashboards-managed-query-api.md`, `frontend/…/managedDashboardPdfPlan.test.ts`, `src/mkobi/services/dashboard_query_service.py`, `tests/…/test_dashboard_query_coverage.py`); those edits are not mine and are outside this subject (`src/mkobi/services/dashboard_query_service.py` is the read path, not the ingestion/append path). The only file this review wrote is `.ai/tasks/validation/364-append-integrity.md`.
- Method: code first, then the recorded campaign artefacts under `.ai/tmp/364/` (still present after teardown), then the documents. Report prose was treated as a claim.

---

## 0. Verdict

**`sound-with-conditions`.**

The four findings that decide the verdict are substantiated at code level, and the load-bearing artefacts exist and are internally consistent:

- `identical` **is** an exact numeric comparison of the whole `metrics` document (`aggregated_data_repo.py:200-203`, counted at `:217`) — so the varying counts are a real, code-explained effect, not a reporting artefact.
- The stale refusal **is** the digest branch of `publish_prepared` (`ingestion_batch_worker.py:429-449`), and the digest is a pure hash of the whole report including the per-graph `identical` counts (`ingestion_batch.py:890-899`).
- A confirmation **unconditionally destroys prepared output and forces re-preparation** (`ingestion_batch_repo.py:480-508` → `_invalidate_outputs` `:426-447`), so the confirmation is always compared against a freshly re-derived document.
- The three reports are recorded (`evidence/batch-S4-resume1.json`, `evidence/batch-S4.json`), the store did not change between them, and the independence of `matching`/`incoming` (constant at 605,685) isolates the variance to the incoming documents.

But the report is not acceptable as written for four reasons, each of which changes how a product owner would act on it:

1. **D1's headline is over-scoped.** "The Level 3 gate does not converge" is a property of one specific binding defect, not of the gate. It is fixable without touching the merge, and it **does converge** for stable batches — S7B and S6A both publish after one confirmation, and the shipped test `test_moved_revision_forces_reconfirmation_without_adding_values` (`tests/dashboard_packages/test_batch_publication.py:882-937`) exercises exactly that path.
2. **D2 mis-attributes the level claim.** Only TRR-R4 says a dimension-changing correction "is Level 2". `docs/SPEC.md:261` and `docs/03-processing/processing-api.md:163-166,238-239` say a correction is *replaced* by RESET + LOAD and describe Level 2 as an informational top-up; they never state a level for a correction. The finding survives — TRR-R4 is wrong under *either* reading of "a dimension" — but the sentence "SPEC 3.57 and `processing-api.md` say a dimension-changing correction is Level 2" is false, and it is repeated in the verdict.
3. **D3's closing sentence is a trap.** The stored arithmetic is 42 pre-existing facts plus the same fact stored a second time = **43 in the group**, i.e. one duplicated fact, not forty-three. `§8`'s "43 facts where the same fact sits in two advertiser buckets" can be read as 43 duplicated facts. The number 42 is also in no persisted artefact.
4. **Three per-key evidence cells are no longer verifiable.** The 31/32/63.45 (S5), 50/51/39.58 (S6A) and 42/1/43 (S6B) figures came from `probe_corrected.py` / `probe_s6b.py` / `probe_keys.py`, whose **output was never saved**, and the postgres volume holding the rows was destroyed by `fullclean --yes`. These are the numbers that carry D3 and half of D2.

None of this reverses the direction. **`no-go` remains the correct verdict**, but it must be re-grounded: the only ground that genuinely requires an owner decision is the correction contract (O1), not the gate liveness, which is a bounded defect with a bounded fix.

---

## 1. Claim D1 — "the Level 3 gate does not converge" — **BLOCKING (re-scope required)**

### 1.1 What `identical` compares — answered from code

`identical` is `func.count().filter(match.c.identical)` where `identical` is
`(model.metrics == incoming.c.metrics)` joined by exact `(dashboard_id, graph_id, (dims)::text)`
(`src/mkobi/db/repositories/aggregated_data_repo.py:199-221`). `metrics` is `JSONB`; `jsonb` compares
numbers by numeric value, not by text, so this is **exact decimal equality of every numeric field
including `__mkobi_coverage`** — no tolerance, no rounding. The docstring says so explicitly
(`:130-145`), and task 328 pinned it (`…_DONE.yaml:104-106`).

Therefore "exact comparison of floating-point aggregates" is **confirmed**. Given `matching` and
`incoming` are constant at 605,685 across all three generations (`evidence/batch-S4-resume1.json:3566-3570`,
`evidence/batch-S4.json:3566-3570` and `:9336-9340`), a changing `identical` **proves the incoming
documents changed between preparations**: a changing count over a fixed stored set can only come from a
changing incoming set.

### 1.2 Is "two full loads store different decimals" a mis-attribution?

**No — but the report overstates what it measured.** `evidence/snapshot-B0-first-run.json:12` and
`evidence/snapshot-B0-post.json:12` record the same 886,198 facts, the same rows and the same counts,
with `RtgPerSum` `968711.471252570000555043` vs `968711.471252570000475913` (Δ ≈ 7.9e-14). That is a
measured **symptom**: the reduction is not bit-reproducible across runs. It is *not* a measured
**cause**, and §5.7.1 says so ("The campaign did **not** isolate the internal cause"), while §6.1/D1 and
§8 say "Root cause, measured independently". Those two statements cannot both stand.

I can narrow the candidate space further than the report does: the alternative deterministic causes are
excluded by code. `members` is built in declaration order (`package_batch.py:855-869`), `inputs` is
assembled `for member in members … for part in graph.parts` in ordinal order (`:877-883`), and
`_write_parts` writes consecutive slices of a fixed frame, so **member order, part order and chunk size
cannot change the summation order**. What remains is non-determinism inside the Polars `group_by().agg(sum)`
reduction (`package_batch.py:483-528`, `pl.concat(..., rechunk=False)` at `:173` feeding a multi-chunk
scan at `:628-632`). So the report's leading hypothesis is well-founded — better founded than the report
itself claims — but it is a hypothesis, not a measurement, and `_group`'s docstring invariant ("the
result cannot depend on how the facts were partitioned", `:488-494`) is refuted by the recorded data.

**Verdict on the sub-question: `identical` is exact; therefore preparation non-determinism alone explains
the varying counts and digests; therefore "two full loads store different decimals" is evidence of the
same mechanism, not a mis-attribution — but calling it the measured root cause is wrong.**

### 1.3 Is "refused as stale" caused by that inequality?

**Yes — the digest branch, not freshness, not token expiry, not a preparation-version check.**

```python
stale_confirmation = batch.confirmed_revision is not None and (
    batch.confirmed_revision != current_revision
    or (batch.confirmed_report_digest is not None
        and batch.confirmed_report_digest != overlap_report_digest(report))
)
```
(`src/mkobi/workers/ingestion_batch_worker.py:429-435`)

- The `confirmed_revision != current_revision` arm is **false** in the capture: `warning_revision` is `8`
  in every generation and the store stays at revision 8 (`evidence/batch-S4.json:3817`, `:9457`;
  `evidence/snapshot-S4-post.json:5`).
- `overlap_report_digest` hashes the entire report minus `digest` (`ingestion_batch.py:890-899`), and the
  report carries `aggregate_rows.per_graph[].identical` (`ingestion_batch_worker.py:344-356`), which is
  the field that moves.
- There is **no** token, lease or deadline check in this branch. `renew_publication` runs before and after
  detection (`:399`, `:416`). Token expiry would surface as a failed claim, not as a silent
  `await_confirmation`.
- The enabling mechanism is `confirm_load`: it sets `confirmed_report_digest`, bumps the generation and
  calls `_invalidate_outputs`, which flips every prepared member back to `UPLOADED` and drops
  `prepared_references` (`ingestion_batch_repo.py:488-508`, `:426-447`). So a confirmation **always**
  discards the prepared output and re-prepares from the raw members. The confirmation can therefore never
  revalidate against "the report the user saw"; it revalidates against a re-derivation.

**Answer: the stale refusal is a direct consequence of the `identical` inequality, propagated through the
digest. It is one chain, not two independent problems.**

### 1.4 Non-convergent in principle, or a narrower defect?

**A narrower defect, correctly reported as an effect.** Precisely:

> The confirmation binds to `overlap_report_digest(report)`, whose input includes per-graph counts of an
> exact JSONB comparison between a *freshly prepared* document and a *stored* document, while the
> confirmation itself forces a fresh preparation. The binding is therefore not a function of
> `(store, inputs)`; it is a function of `(store, inputs, run)`.

Consequences that follow strictly:

- For any batch with at least one key whose stored group sum needs several float additions, a re-prepared
  document is bit-unstable, the digest moves, the confirmation is discarded, and the next confirmation
  does the same thing. The loop feeds itself — this **is** a livelock, and the report is right that the
  user has no path forward except Reset + Load.
- It is **not** universal: S7B (`identical` 6/6, digest `505c1cae…`, revision 8→9, `completed`) and S6A
  (`matching` 5, `identical` 0, revision 6→7, `completed`) both converge, because a single-fact key's
  document is its own value and needs no summation. That is also why the shipped tests pass: their
  fixtures are one row per key (`tests/dashboard_packages/test_batch_publication.py:668-723`).
- "Never" is not proven: three failures are the evidence. The report says this honestly in §5.7.2, but
  §6.1/D1 and §8 restate it as a property of the gate. Those two paragraphs must be brought back to what
  §5.7.2 says.

So: **D1 is a real, high-severity liveness defect on the only duplication gate; it is narrower than the
report's headline, and it is a code defect, not a harness artefact.**

### 1.5 An artefact nuance neither side should miss

At generation 1 the stored comparison set is not purely "the baseline preparation": S1, S2, S5, S6A and
S6B had already merged facts into ~24 segment keys and 11 base keys between the baseline and S4. Those
keys are *legitimately* non-identical. The report attributes the whole residual "83,332 non-identical
rows" to float noise (§5.7.1). Immaterial to the conclusion, but it means the 14 % figure must not be
quoted as a pure measure of float drift. **Advisory.**

---

## 2. Claim D2 — correction classification — **BLOCKING (re-word required; finding survives)**

### 2.1 Exact register sentence

`docs/00-overview/decision-register.md:101`, TRR-R4, Consequence column:

> The managed batch merges additively inside one publication transaction; a matching segment-graph key
> warns of a double-counting risk and requires explicit confirmation, while the base and G11 keys serve
> only for the date step; **a correction that changes a dimension is Level 2 and is routed to RESET + LOAD.**

### 2.2 Exact code branch

```python
if not overlapping:
    level = "none"
elif totals["matching"]:
    level = "key_overlap"
else:
    level = "date_overlap"
```
(`src/mkobi/workers/ingestion_batch_worker.py:358-363`)

`matching` is computed **only** over charts with `segment_field is not None` (`:305-308`), and
`excluded_chart_ids` is exactly the charts with `segment_field is None`, i.e. the base chart and G11
(`:371-373`). `confirmation_required` is then narrowed to `level == "key_overlap"` (`:421-422`). The
package snapshot confirms the geometry: `base_grain = [date, audience, category, advertiser, brand]`,
G05–G10 each add one segment field, G11 has none (`evidence/provision.json:161-177,229-576`).

Therefore:

| Correction arm | Changed field | Present in | Level | Confirmed |
|---|---|---|---|---|
| S6A `adStandardDuration` 20→123 | `duration_seconds` (G05 only) | G05 key only | **`key_overlap`** — the other five segment graphs still match (`evidence/batch-S6A.json:131,139-142`) | yes, one `Append anyway` |
| S6B `advertiserName_clean` → `ПРОМЕД CORRECTED` | `advertiser` (base grain, in all six segment keys) | every segment key | **`date_overlap`**, `confirmation_required: false` (`evidence/batch-S6B.json:108,113,121-124`) | none |

### 2.3 Is it "the opposite", and does "a dimension" mean the segment dimension?

This is the wording technicality the brief anticipated, and the report does not address it.

- **Reading A — "a dimension" = any dimension (including a segment dimension).** S6A contradicts the
  register: shipped Level 3, register says Level 2. The report's claim is correct.
- **Reading B — "a dimension" = a base dimension.** Then S6B is Level 2 exactly as the register says, and
  the segment case is *unaddressed* rather than contradicted. The report's claim is **overstated**.
- **Under both readings the row is defective**: under A the level is wrong; under B the routing sentence
  is wrong (nothing routes — the Level 2 notice is informational and names no alternative), and the
  register is silent about the segment case that produces a Level 3 pause for a *correction*, i.e. a
  confirmation offered for the wrong reason.

Reading B is the more plausible authorial intent: the row already draws the base/segment distinction in
the same sentence, and "changes a dimension" reads as "changes a key dimension", which is what makes a
correction land in a new bucket. That makes the report's framing ("the live evidence refutes half of it
and contradicts the other half") directionally right but imprecise: the evidence shows the *sentence is
undecidable*, which is a stronger and more useful finding than "the register is opposite".

### 2.4 The document attribution is factually wrong

- `docs/SPEC.md:261` (revision 3.57) says: *"a correction is replaced only by **RESET + LOAD** (Reset data,
  then a fresh import) … Level 2 informational top-up"*. It states a **replacement path**, never a level
  for a correction.
- `docs/03-processing/processing-api.md:163-166`: *"A **correction** is replaced only by **RESET + LOAD**
  (Reset data, then a fresh import), never by appending again"*. `:238-239` repeats it as "the only
  replacement path after a correction". `:335` describes `date_overlap` as informational. Again: an
  instruction, never a classification.

So the correct statement of D2 is: **TRR-R4 alone classifies a dimension-changing correction as Level 2
and routes it; SPEC 3.57 and `processing-api.md` instruct the user to use RESET + LOAD and describe Level 2
as an informational top-up; the shipped code classifies a segment-dimension correction as Level 3 and
lets a base-dimension correction publish silently and add.** The conflict is real and needs an owner
(O1), but the report's D2 row and §8 item 2 misquote two of the three documents.

**Required fix: restate D2, quote the three documents precisely, record the "a dimension" ambiguity, and
remove "SPEC 3.57 … say a dimension-changing correction is Level 2" from the verdict.**

---

## 3. Claim D3 — Level 2 double-count — **BLOCKING (evidence gap); arithmetic interpretation correct**

### 3.1 What the payloads actually prove

- The S6B input is **one real stored row re-sent** with `advertiserName_clean` changed
  (`.ai/tmp/364/inputs/s6b-corrected-advertiser.csv`: `RtgPerSum` `0,217588354`, advertiser
  `ПРОМОМЕД CORRECTED`) — identity is known **by construction**, not inferred from key equality. The
  report handles this correctly and says so (§6.4).
- The batch is Level 2, publishes with no decision, and adds `+1` row in all eight graphs and
  `+1` `eligible_facts` in all eight (§5.9b). Since the merge is additive and never deletes
  (`manager.py:928-953`, `merge_additive_metrics` `ingestion_batch.py:701-754`, `_merge_coverage`
  `:757-769` sums `eligible_facts`), the pre-existing `ПРОМОМЕД` row necessarily survives.
- Cross-checked against the row arithmetic that *is* persisted: store row totals go 677,435 (after S5)
  → 677,436 (S6A, +1 row in G05) → **677,444** (S6B, +8 rows), and
  `evidence/snapshot-S4-post.json` sums to exactly 677,444 at revision 8 — consistent with "+1 row in
  every graph" and with no deletion.

### 3.2 Is it additive duplication of one fact, or two facts that legitimately differ?

**Additive duplication of one fact.** The stored rows prove a new key was inserted and nothing was
removed; they do not, by themselves, prove the two buckets describe the same source row — that comes from
the input being a byte-level copy of one stored row with one field changed. Both halves are in the report
and both are sound.

### 3.3 Is the 43 the sum or the count of affected facts?

**The sum of both buckets.** 42 (pre-existing `ПРОМОМЕД`) + 1 (the re-sent fact under `ПРОМОМЕД
CORRECTED`) = 43, where 42 is the correct answer. §5.9b's table is unambiguous. §8's sentence — "43 facts
where the same fact sits in two advertiser buckets" — is not: it can be read as 43 duplicated facts. **The
verdict text must be reworded to "42 pre-existing facts plus the same fact a second time (43 in the group,
one fact duplicated)".**

### 3.4 The evidence gap

Neither `42`, `43`, `34.713854829`, `0.217588354`, `39.582516391`, `63.453008968`, `62.446796337` nor
`1.0062126` appears anywhere in `.ai/tmp/364/evidence/`. They were printed by `probe_s6b.py`,
`probe_corrected.py` and `probe_keys.py`, which run live `psql` and write nothing. The database is gone
(`fullclean --yes`, §9.2). So three acceptance-critical cells cannot be re-verified by anyone, including
the Tech Lead who has to accept this report.

This is fixable without the stack: extend `expect.py` to emit per-key counts and sums for the four probe
keys straight from the archives (integer fact counts will match exactly; sums will match to ~1e-9). The
report already proved that machinery works (§4). Until then, those cells are **asserted, not measured**.

---

## 4. Claim D6 — `identical` unusable as a replay signal — **SOUND**

Both arms are **demonstrated, not asserted**:

| Arm | Evidence |
|---|---|
| Failure | S4: 522,353 / 605,685 (86.2 %) at generation 1, then 522,674 and 522,105 at generations 2 and 3 — `evidence/batch-S4-resume1.json:3566-3570`, `evidence/batch-S4.json:3566-3570`, `:9336-9340`. S7: 23,840 at generation 1 vs **23,794** at generation 2 on a *single* 44,533-row file — `evidence/batch-S7.json:247-250` and `:555-558` (the report cites only the digest move; the count also moved, −46). |
| Success | S7B: `incoming 6 / matching 6 / identical 6`, digest `505c1cae…`, one `Append anyway`, status sequence `queued → awaiting_confirmation → queued → completed`, revision 8→9 — `evidence/batch-S7B.json:96-124,131-142,250,276`. Generation 2's report is also 6/6, which is why the digest matched and publication happened. |

So "identical cannot identify an exact re-upload" is proven, and "the gate does work when the report is
stable" is proven. The only word to police is "never": §5.7.2 gets it right; §6.1/D1 and §8 do not.

One correction to the report's categorisation: **D6 and D1 are the same root cause** (exact equality of a
float-bearing document is used as an identity), and D6 is not an independent defect. Merging them removes
a duplicate finding and makes the causal chain clearer.

---

## 5. Task 337 audit — **SOUND (verified directly)**

`.ai/tasks/done/337-verify-managed-append-path_DONE.yaml`:

- `status: done` (`:7`), `validate_gate: pending` (`:8`).
- `blockers:` with `id: disposable_dashboard_for_append_evidence`, **`state: open`** (`:12-20`).
- `blocked_by: []` (`:11`) — the blocker exists but does not gate the card.
- **No execution record anywhere in the file.** It has `acceptance_evidence` (`:83-87`) listing four
  artefacts that should exist, and no `evidence`, `result`, `run` or appended capture. Every artefact it
  names (status captures, digests, payloads, stored-value diff, appended-vs-full-load comparison,
  redelivery/moved-revision/reset captures) is absent from the card and from the tree.

The report's D4 is correct, and correct to call it out as a process finding: the gate that was supposed
to prove "duplicated totals equal a single full load" and "duplication never permanently blocks" has no
recorded run, and its second pass criterion (`:76`) is exactly the property D1 refutes. Two consequences
outlive this task:

1. `done` without `validate_gate` and with an open blocker is not acceptance evidence, and plan 91 exit
   criterion 8 rests on this card.
2. **The report should also have noted the observability gap in 337's criterion 6** (`:78`): a stale
   digest is documented to return `problem+json` with `details.current_report`. That is true of the API
   layer (`confirm_load` → `False`). The *publication-time* staleness in D1 returns **202 and nothing
   else** — the batch silently re-enters `AWAITING_CONFIRMATION`, so the user sees the warning again with
   no error, no `problem+json` and no indication that anything was declined. The report calls both
   "refused as stale" without distinguishing them. **Advisory, but it changes the UI remediation.**

Task 328 (D5) is also verified: `acceptance_criteria:108-113` demands captured `EXPLAIN (ANALYZE,
BUFFERS)`, a pre-registered bound and the measured shape; `acceptance_evidence:124-125` says so; the card
carries no capture and there is no `.ai/tmp/328/` and no committed plan artefact. Correct as a process
finding; correctly *not* a behaviour finding, because the behaviour is pinned by tests.

---

## 6. Scenario coverage — the matrix is almost complete, and three cells are asserted

Required per scenario: status sequence, revisions/epochs, confirmation or notice, source counts, metric
values, `__mkobi_coverage` counters (eligible / per-measure observations / **joint pairs**), base–segment–
G11 reconciliation, retry/concurrency, and an independent expectation.

| # | Scenario | Status seq | Rev/epoch | Notice/confirm | Counts | Measures | Coverage | B/S/G11 | Retry/conc | Independent | State |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | non-overlapping APPEND | ✅ `queued→preparing→completed` | 3→4 / 1 | `none` | ✅ 10/10/0, 80 rows | RtgPerSum only | eligible +10, obs +10; **joint pairs absent** | ✅ all 8 identical increments | n/a | ✅ 4.880593769 | measured |
| 2 | new facts, same keys | ✅ incl. `awaiting_confirmation` | 4→5 / 1 | ✅ digest `488abf99…` | ✅ 1 fact, 8 rows | four sums (expectation only) | eligible/obs; **joint pairs absent** | ✅ all 8 | n/a | ✅ four sums + key arithmetic | measured (+unpersisted key values) |
| 3 | retry/replay | ✅ 400 `INVALID_TRANSITION` | 5 / 1 unchanged | n/a | ✅ unchanged | ✅ unchanged | — | ✅ byte-identical | **worker redelivery arm NOT injected** | n/a | partly measured, partly carried from task 330 |
| 4 | identical files, new batch | ✅ 3 generations | never published; 8 / 1 | ✅ three digests | ✅ 605,685 segment rows | RtgPerSum only | **joint pairs absent** | ✅ matching/incoming constant | n/a | §4 baseline | measured |
| 5 | L2 base collisions, no segment match | ✅ `queued→completed` | 5→6 / 1 | ✅ Level 2 notice, no decision | ✅ 1 fact, 8 rows | RtgPerSum | eligible/obs, **no pairs** | ✅ all 8 +1 | n/a | ✅ 1.006212631 | measured (+unpersisted key values) |
| 6a | segment-dimension correction | ✅ confirm→complete | 6→7 / 1 | ✅ Level 3, `7fab1466…` | ✅ 5/1/0 | **no per-measure values** | **no counters** | ✅ (+1 row G05) | n/a | ❌ none stated | measured, **expectation cell missing** |
| 6b | base-dimension correction | ✅ `queued→completed` | 7→8 / 1 | ✅ Level 2 notice | ✅ +1 row ×8 | **none** | **none** | ✅ all 8 | n/a | ❌ none stated | measured, **expectation cell missing** |
| 7a | one archive file re-uploaded | ✅ refused again | never published | ✅ two digests | ✅ 27,559 matching | — | — | — | n/a | ❌ none | measured |
| 7b | single identical fact | ✅ confirm→complete | 8→9 / 1 | ✅ 6/6, `505c1cae…` | ✅ 6 rows | +0.596186 | eligible obs | ✅ all 8 | n/a | ✅ source row value | measured |
| 8 | RESET + LOAD control | ✅ reset 200 + load | 9→10→11 / 1→2 | n/a | ✅ 677,349 | ✅ within 5.3e-13 | ✅ all counters | ✅ exact | n/a | §4, transitively | measured |
| — | concurrency | ✅ | 12, 13 | `none` | ✅ 3+3, +48 rows | ✅ | ✅ | ✅ 677,397 | **see §6.2** | ✅ source 3 rows | **weak** |

### 6.1 Missing cells

- **Joint pair counters per scenario.** The snapshots carry `pair1_joint`/`pair1_raw`/`pair2_joint`/
  `pair2_raw` (`evidence/snapshot-B0-post.json:21-24`), but the matrix never states them for S1, S4, S5,
  S6A, S6B or S7B, and never states the increment. Criterion 1 names them explicitly. The data exists in
  the artefacts, so this is a presentation gap, not a measurement gap.
- **Four measure values per scenario.** Only `RtgPerSum` is narrated for S1, S5 and S7B. The expectation
  for S2 lists four sums; the *stored* increments list one. Same for `observed` counts.
- **Independent expectation for S6A, S6B, S7A.** No manifest-level expectation is stated. For S6A/S6B
  the report says "the measures are unchanged" — that is an argument, not a calculation.
- Scenario 3's worker-redelivery arm is explicitly carried from task 330's tests, not measured. Correctly
  disclosed; must stay disclosed.

### 6.2 The concurrency arm is not a contention test

§5.12 admits "while the worker was free", then concludes "the second publication serialised behind the
first". With one free worker and a 2.1 s first publication, the second batch's publication most likely
started **after** the first committed, so the dashboard row lock was never contended. The capture proves
that two batches admitted back to back both land with revision 12 and 13 and six facts total — a useful
no-lost-update observation, but **not** evidence of lock fencing under contention. Task 331's tests carry
that claim; the matrix cell should say so instead of asserting serialisation. **Advisory (positive
evidence under-tested, not over-claimed).**

---

## 7. Independence of the "independent expectation" — **mostly sound, one circular sentence**

- `expect.py` reads the eleven raw `.csv.gz` archives with `gzip`+`csv` and applies the declared package
  rules from `processing.json`; it does not read the application or its store. That **is** the
  independence the spec demands (§4, `evidence`/`expectations.json`).
- The corrected key counts were **self-validated against the store** ("Cross-check against the store (not
  against the app's response)", §4). Checking your oracle against the system under test is circular, and
  §4 says as much about the earlier generator ("the first synthetic-input generator had the same
  assumption and was checked against the store before use"). The BOM correction is nonetheless defensible
  because its source is the file header (`\ufefftargetAudience`), not the store. **Advisory: label the
  store cross-check as a sanity check, not as validation of the oracle.**
- The per-key figures in §5.5, §5.8 and §5.9 are `psql` reads of `aggregated_data` — **application output**,
  not an independent expectation. They are legitimate observations of stored state, but the report's §5.2
  claim that "Nothing is compared against a previous application *response*" is satisfied only
  literally: it compares against the application's *store*.
- §5.11's baseline-vs-RESET+LOAD table is app-vs-app. It is a valid **control** (it proves replacement,
  not addition) and its independence comes transitively via §5.3 = §4. Label it a control, not an
  independent verification, to avoid the appearance of exactly what the spec forbids.

---

## 8. Scope — **verified**

| Check | Result |
|---|---|
| `git status --short --untracked-files=all` at review start | `?? .ai/research/364-…md` only |
| `git status --short --untracked-files=all` at review end | the report, this verdict, **and five concurrent edits by another session** (listed in the header). Not mine; verified to be TRR-02 read-path/card work, not the append path |
| `git diff --stat` at review start | empty |
| `git diff --stat 4c6f2c6a..HEAD` | 11 files: `.ai/` tasks/roadmap/research + `docs/00-overview/decision-register.md` (the **TRR-R7** row), `docs/ROADMAP.md` (task count 2→3), `docs/02-dashboards/dashboards-managed-query-api.md` (task number 364→365) |
| `src/`, `tests/`, `docs/SPEC.md`, `docs/03-processing/processing-api.md`, TRR-R4/R5 rows | untouched — the report's §9.3 claim is exact |
| Decision register | the changed row is TRR-R7, not R4/R5 — verified by reading the diff |
| Dashboard provenance | `evidence/provision.json` shows the dashboard created fresh (`"action": "create"`, `data_state.published_revision: null`, `reset_epoch: 0`, `status: empty`) with the 8 graph runtime ids and the base grain the report cites |
| Production data | **asserted, not verifiable.** No artefact of `docker compose ls` was retained; the main checkout's stack is not inspectable from this worktree. The report's §1.2/§9.2 statements cannot be checked by anyone after `fullclean`. |

### 8.1 Teardown and replayability

`fullclean --yes` destroyed the postgres volume, so:

- The dashboard `43cd8752-9a86-4c9b-b420-7412466aadfe` and its publication are **no longer inspectable**;
  only the captured JSON survives.
- **The captured JSON is substantial and enough to replay the campaign from scratch** — eleven file
  hashes, eight synthetic inputs with hashes, every create/finalize/status/load response, every per-graph
  snapshot, a replay recipe (§9.4) with the exact environment variables, and the driver scripts still on
  disk. That satisfies "the campaign can be replayed".
- **It does not satisfy "replayable with the same result"**, and the report's own D1 proves why: a replayed
  campaign will produce *different* `identical` counts and digests, so a future auditor can confirm the
  defects but cannot reproduce the quoted numbers. The report should say this out loud, because it is the
  strongest argument for its own A3 recommendation.
- The per-key probe outputs are the one class of evidence that is genuinely lost (§3.4).

**Advisory hygiene:** `.ai/tmp/364/state.json:2` holds a live bearer JWT in plaintext. It is git-ignored
and the stack is gone, so the token is expired and worthless, but the report's "everything needed to
replay is in `.ai/tmp/364/`" should not become the habit of shipping session tokens in evidence bundles.

---

## 9. Rejected findings and rejected reasoning

Nothing in D1–D6 is rejected wholesale. These specific statements are rejected:

| Rejected statement | Why |
|---|---|
| "SPEC 3.57 and `processing-api.md` … say a dimension-changing correction is Level 2" (§6.1/D2, §8.2) | Neither document states a level for a correction. They state the replacement path. Only TRR-R4 classifies. |
| "`identical` … is the exact comparison of floating-point aggregates, **and** two full loads storing different decimals is the measured root cause" (§4, §6.1, §8.1) | The first half is right. The second is the measured *symptom*; §5.7.1 itself says the internal cause was not isolated. Pick one. |
| "`go-with-changes` was considered and rejected: it requires *one* named remediation … and here at least two independent owner decisions are needed" (§8) | Criterion 7 does not disqualify an option because two decisions are needed. The valid objection is different: **A3 is four sub-options with different contractual meanings** (A3a/A3b/A3c change what the confirmation binds to; A3d changes aggregation), so the report cannot name *one* remediation without an owner choosing. Reject the stated reason, keep the conclusion. |
| "TRR-R4 … states the opposite" (§8.2) | "Opposite" is true only under the "any dimension" reading. Under the "base dimension" reading the register is silent on the segment case and the defect is the routing. The undecidability is the finding. |
| "the store is unchanged (677,444 rows, revision 8, epoch 1) and no fact was added — so the gate did prevent the duplicate upload" as evidence the gate **works** (§5.7.2) | Correct as stated, but the report then says the gate "fails". Both are true on different axes (safety vs liveness) and the verdict conflates them. Say "the gate is safe but not live". |

---

## 10. Merged findings (same root cause, reported separately)

1. **D1 + D6** — one cause: an exact JSONB equality of a float-bearing document (`identical`) is used both
   as the replay signal and as digest input. Merge into one defect with two consequences (noisy signal;
   non-live confirmation).
2. **D2 + D3** — one cause: the correction contract is under-specified. Two arms (classification; notice
   content). Merge into one finding with an owner decision attached (O1), not two "defects".
3. **D4 + D5** — one cause: administrative closure of a gate without the evidence its own card demands.
   Two instances (337 execution record; 328 plan capture). Merge into one process finding.
4. **O2 + O6** — one owner question: is bit-reproducibility a data-contract guarantee? O2 (what the
   confirmation binds to) follows from O6's answer. Present O2 and O6 as one decision with two branches.

---

## 11. Warnings (architectural, maintainability, rollout)

- **W-1 `identical` is a trap for every future consumer.** It reads like an identity and is an exact float
  comparison. Nothing in `GraphKeyOverlap` (`aggregated_data_repo.py:130-145`) warns a caller that the
  value is unstable; the docstring even promotes it as a "signal". Either the field gets a tolerance or it
  gets a name that cannot be mistaken for identity.
- **W-2 A confirmation discards the work it just validated.** `confirm_load` → `_invalidate_outputs`
  guarantees a full re-preparation of up to 11 files (451 MB expanded, 605,685 segment rows) on every
  `Append anyway`. That is both the D1 mechanism and a cost/latency problem, and it means a confirmation
  can never be validated against what the user actually saw.
- **W-3 The invariant in `_group` is asserted, not enforced.** "The result cannot depend on how the facts
  were partitioned" (`package_batch.py:488-494`) is contradicted by `snapshot-B0-first-run` vs
  `snapshot-B0-post`. An invariant that is stated in a docstring and false in production is worse than an
  unstated assumption, because it suppresses exactly this investigation.
- **W-4 Two different "stale" concepts share one word.** API-level (`problem+json` + `details.current_report`)
  and publication-level (silent re-pause). The UI has to render both, and today the second looks like
  nothing happened. Any A3 work must fix both or the user still cannot tell why the load did not happen.
- **W-5 Rollout ordering.** If an owner adopts A3a (digest over stable fields) alone, the confirmation
  becomes live again but `identical` stays unstable; if they adopt A3d (deterministic reduction) alone, the
  digest becomes reproducible but the contract still binds a signal whose *meaning* is float-fragile. A3a
  and A3d must be sequenced with A3b (tolerance) ruled on, or the next report will re-find this.
- **W-6 Task 337 must be reopened, not merely re-labelled.** Its pass criterion 4 is falsified by this
  campaign, and `validate_gate: pending` with `blockers[0].state: open` means it never passed. Whatever the
  fix, 337 has to be re-executed against it, and its stale-digest criterion 6 needs splitting into the two
  layers above.

---

## 12. Required fixes to the report (blocking)

1. **Re-scope D1** to the confirmation-binding defect ("the digest is not a function of `(store, inputs)`
   because `identical` is an exact float comparison and the confirmation forces re-preparation"). Move the
   three-attempt capture from the headline into the support. Drop "does not converge" from §6.1 and §8 in
   favour of §5.7.2's own wording, and state explicitly that S7B/S6A/`test_moved_revision…` converge.
2. **Downgrade "root cause, measured independently"** to "the reduction is not bit-reproducible
   (measured); the internal cause was not isolated (hypothesis: parallel reduction order)". If desired, add
   the code argument in §1.2 above that excludes member/part/chunk ordering, which strengthens the
   hypothesis without claiming a measurement.
3. **Restate D2** with the exact three documents quoted, record the "a dimension" ambiguity, and delete the
   claim that SPEC/`processing-api.md` classify a correction as Level 2.
4. **Reword D3/§8** to "42 pre-existing facts plus the same fact a second time = 43 in the group; one fact
   duplicated", and either persist or independently recompute the 42/31/51 key counts (`expect.py` can do
   it from the archives) before the report is accepted.
5. **Add the missing matrix cells**: joint pair counters and all four measure values/increments per
   scenario; an independent expectation for S6A, S6B and S7A; a "not measured" marker on S3's worker-redelivery
   arm.
6. **Soften §5.12** from "the second publication serialised behind the first" to what was captured, and
   attribute the fencing claim to task 331's tests.

## 13. Advisory recommendations

- Merge D1/D6, D2/D3 and D4/D5 (§10) so the report's finding count matches its root-cause count.
- Re-ground the verdict: lead with O1 (owner decision, no code-only fix), present D1 as a confirmed
  liveness defect with a bounded remediation, and say plainly that `go-with-changes` becomes available
  **iff** the owner rules A1 + A3a.
- Add the sentence §8.1 needs: the campaign is replayable *as a procedure*, not *reproducibly*, and that is
  itself evidence for A3d/A3a.
- Label the store cross-check (§4) and the baseline-vs-reset table (§5.11) as sanity checks / controls, not
  as independent verification.
- Record §9's production-isolation claim as an assertion, since no artefact of `docker compose ls` was kept.
- Add the publication-level stale-gap (W-4) to the D1 remediation scope; it is a separate UI defect that
  will survive a digest fix if the digest happens to match.

---

## 14. Checks I could not run

| Check | Why not |
|---|---|
| Replay the campaign and re-derive the status sequences, counts and snapshots | The stack was destroyed by `fullclean --yes`; standing up an isolated stack is a mutation of the environment and outside my read-only mandate |
| Re-derive the per-key numbers (42/43, 31/32, 50/51) from the archives | `expect.py` is per-file, not per-key; extending it would be a write into `.ai/tmp/364/`. This is the concrete first step for the researcher |
| Reproduce the float divergence (two loads, same bytes) | Needs a live Postgres + worker; also cannot prove determinism in one attempt anyway |
| Re-run the 279-test selection (§5.13) | Needs the `test-app` image / test stack; no artefact of the run was retained |
| Verify "no production dataset was read or written" | Nothing retained from `docker compose ls`; unverifiable from the tree |
| Verify the S6A/S6B/S5 stored key rows, the `+1` fact claims at key level, and the `prohibited` 63.45/39.58 sums | Rows were in the destroyed postgres volume; probe output never persisted |
| Confirm the `identical` drift is caused by parallel reduction rather than some other non-determinism | Would need instrumentation of a live preparation; the report did not isolate it either |
| Independently verify the S4 report's `605,685` incoming segment rows | Would require a full re-aggregation of the archives; the number is consistent with §4's projected 677,349 and with the per-graph records |

---

## 15. Most overstated claim, and whether `no-go` is right

**Most likely to be overstated: D1's "the Level 3 gate does not converge" — carried into §6.1 and §8 as
"the only duplication gate fails for realistic batches" and "leaves the user with Reset + Load as the only
working path".**

It is overstated on three counts: it is one narrow, fixable binding defect rather than a property of the
gate; convergence is demonstrated for stable batches (S7B 6/6, S6A 5/6, and the shipped
confirm-and-publish test); and "every confirmation" is three attempts on two batches, not a proof of
impossibility. The report's own §5.7.2 already says this better than its verdict does.

**Is `no-go` the correct verdict? Yes — but on the narrower ground, not the one the report leads with.**

- The gate defect is a *code* defect. An owner ruling on what the confirmation binds to (O2), plus A3a
  (digest over stable fields) or A3c (do not discard the validated preparation), makes it live without
  touching storage, the merge or the level contract. That is `go-with-changes` material.
- The correction contract is not. TRR-R4 is wrong under every reading of "a dimension", the Level 2 notice
  does not route anywhere, and resolving it requires either amending a register row or enforcing a routing
  that TRR-R4 explicitly refused. That is an owner decision by definition, and criterion 7's `no-go`
  condition ("cannot be made safe without a contract or storage change that requires an owner decision") is
  met by this finding alone.

So: **no-go stands; the report should change its lead, not its conclusion.** If the owner rules A1
(document the shipped classification, add the RESET + LOAD sentence to the Level 2 notice) and A3a
(stabilise the confirmation binding), the same evidence supports `go-with-changes` on a bounded remediation
with no fact-identity prerequisite — which is the outcome the product actually needs, and which the report
currently argues itself out of.

---

Signed: **Validator** (adversarial review, read-only), 2026-12-10, HEAD `1430394d`.
Evidence examined: `src/mkobi/workers/ingestion_batch_worker.py` (`detect_append_overlap` 264-375,
`publish_prepared` 378-498, `store_prepared` 838-928); `src/mkobi/db/repositories/aggregated_data_repo.py`
(130-337); `src/mkobi/db/repositories/ingestion_batch_repo.py` (426-508); `src/mkobi/models/ingestion_batch.py`
(692-809, 890-912); `src/mkobi/data/processing/package_batch.py` (173, 483-528, 603-642, 840-909);
`src/mkobi/data/storage/manager.py` (928-961); `frontend/src/features/upload/model/managedBatchState.ts`
(771-778); `docs/00-overview/decision-register.md:101-102`; `docs/SPEC.md:261`;
`docs/03-processing/processing-api.md:155-179,230-239,335`; `.ai/tasks/done/328…yaml`, `330…yaml`, `337…yaml`;
`tests/dashboard_packages/test_batch_publication.py` (285, 660-723, 882-937); and the whole of
`.ai/tmp/364/` (`state.json`, `evidence/*`, `probe_*.py`, `draft.md`).
