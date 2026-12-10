# 364 — Managed APPEND: duplicate detection, correction semantics and data integrity

- Task: `.ai/tmp/main-specs/364.yaml` (roadmap milestone TRR-01, extracted from `feat/react`)
- Repository: `C:\py_dev\mkobi\.worktrees\playful-tiger`
- Revision under test: `4c6f2c6a04abfbf9cd664f28eb0591a7be3df401` (`4c6f2c6a`)
- Campaign date: 2026-12-10
- Mode: observation and recommendation only. No source, test, documentation, decision-register,
  roadmap or task file was edited; no production data was repaired. The only repository write is
  this report.

> **Revision 2 — 2026-12-10.** Revised in place after the independent validation in
> `.ai/tasks/validation/364-append-integrity.md` (validator HEAD `1430394d`). The verdict direction is
> unchanged (`no-go`); six statements were corrected. Nothing in `src/`, `tests/`, `docs/`, the task
> cards or Git was touched for this revision — the campaign artefacts under `.ai/tmp/364/` were re-read,
> not extended.
>
> | # | Revision 1 said | Revision 2 says |
> |---|---|---|
> | R1 | D1 was "the Level 3 gate does not converge", and "two full loads store different decimals" was the **root cause, measured independently**. | D1 is **one causal chain**: `confirm_load` destroys prepared output and forces re-preparation (`_invalidate_outputs`); `identical` is an exact JSONB comparison of the whole `metrics` document; the digest hashes those counts. It is a **livelock for multi-fact-key batches** and it **converges** for S7B, S6A and the shipped moved-revision test. Non-bit-reproducibility is a measured **symptom**; the summation-order explanation is a **hypothesis** — the campaign did not isolate it (§5.7.1). |
> | R2 | D2 said SPEC 3.57 and `processing-api.md` "say a dimension-changing correction is Level 2", and that TRR-R4 states "the opposite". | Only **TRR-R4** classifies a correction. The two documents state a replacement path and describe Level 2 as an informational top-up. "A dimension" is ambiguous: on the base-dimension reading the register's **level** is right and its **routing** is wrong; on the broad reading the segment case reaches Level 3, which the register does not contemplate. Undecidable item O1. |
> | R3 | D3's per-key numbers (31/32 · 63.45, 50/51 · 39.58, 42/43 · 34.71) were presented as measured. | The arithmetic is right — 42 pre-existing facts plus the same fact a second time = **43 in the group, one fact duplicated** — but those per-key numbers exist in **no persisted artefact** and cannot be re-derived after `fullclean`. Marked unreproducible, with the gap recorded as **A3** (§6.5). |
> | R4 | The scenario matrix implied full coverage of acceptance criterion 1's cells. | §5.14 states every required cell per scenario — either its value or explicitly `not captured` with the reason. |
> | R5 | §5.12 concluded "the second publication serialised behind the first". | The arm ran with a free worker, never contended the publication lock, and is **not** fencing evidence; the fencing claim rests on task 331's tests. |
> | R6 | The verdict led with gate non-convergence. | The verdict leads with **O1** (the correction contract needs an owner ruling) and the Level 2 silent duplication of a corrected fact. The confirmation-binding defect is a bounded code defect that supports `go-with-changes` once O1/O2 are ruled. |

## 0. Summary

**Question.** Does the managed APPEND contract protect a user who re-uploads, retries or corrects data —
and what evidence settles it? (`.ai/tmp/main-specs/364.yaml`.)

**Answer: `no-go`** (§8). The contract cannot be made safe without a contract change that needs an owner
decision, and the deciding findings are about the *correction* contract, not about the gate's liveness:

1. **The correction contract is stated three ways and shipped behaviour matches none of them fully
   (D2, O1).** Only TRR-R4 classifies a dimension-changing correction: Level 2, "routed to RESET + LOAD"
   (`decision-register.md:101`). SPEC 3.57 and `processing-api.md` state RESET + LOAD as the replacement
   path and describe Level 2 as an informational top-up — neither classifies a correction. The shipped
   code makes a base-dimension correction Level 2 (publishes, adds) and a segment-dimension correction
   Level 3 (confirmation). Which text is authoritative is a register decision, not a code fix.
2. **The Level 2 path silently duplicates a corrected fact (D3).** The notice never mentions correction,
   replacement or RESET + LOAD, and the additive merge stores the corrected fact beside the original:
   one row added in every graph, nothing deleted, 42 pre-existing facts plus the same fact a second time
   (43 in the group, one fact duplicated). The persisted snapshots carry the row arithmetic; the
   fact-level probes behind it are unreproducible (A3, §6.5).
3. **The Level 3 confirmation is not a function of `(store, inputs)` (D1) — a bounded code defect, not
   the basis of the verdict.** `identical` is exact whole-document JSONB equality
   (`aggregated_data_repo.py:199-221`), the confirmation digest hashes those counts
   (`ingestion_batch.py:890-899`), and a confirmation always discards the prepared output and forces
   re-preparation (`ingestion_batch_repo.py:488-508 → 426-447`), so the digest can move between the run
   the user saw and the run that validates. For batches whose segment keys aggregate several facts this
   is a livelock (S4: three generations, three digests, never published; S7a: the same on a single file).
   It **converges** for single-fact keys (S7B 6/6, S6A, and the shipped
   `test_moved_revision_forces_reconfirmation_without_adding_values`). It is fixable by a contract choice
   (O2) about what a confirmation binds to; with O1 and O2 ruled, the same evidence supports
   `go-with-changes`.

**What is sound and should be kept.** The additive arithmetic is exact within tolerance, the merge is
atomic, same-batch replay is refused, RESET + LOAD replaces exactly, and the Level 3 gate does stop an
identical small batch and force an explicit decision (S7B).

---

This report is written incrementally. Status of its sections:

| # | Section | State |
|---|---------|-------|
| 1 | Provenance and environment | complete |
| 2 | Contract audit (code, no stack) | complete |
| 3 | Per-task audit 327–332, 337 | complete |
| 4 | Independent source expectations | complete |
| 5 | Scenario matrix | complete (all eight scenarios plus the concurrency arm and the focused suite; per-cell coverage in §5.14, including the cells that were `not captured`) |
| 6 | Triage | complete |
| 7 | Alternatives | complete |
| 8 | Verdict | complete |
| 9 | Evidence, teardown and repository state | complete |
| — | Revision 2 corrections (validator review of 2026-12-10) | complete — see the revision note above and §5.14, §6.5 |

---

## 1. Provenance and environment

### 1.1 Quoted starting observations (quoted, not established)

The task description quotes a Tech Lead investigation of 2026-12-10. Per acceptance criterion 2
these observations are recorded here as **quoted** material. They were not re-read from any live
record during this campaign; every one of them is either confirmed or refuted below from the source
code at `4c6f2c6a`, or, where it describes live production behaviour, explicitly marked as not
reproducible here.

| Id | Quoted observation | Campaign disposition |
|----|--------------------|----------------------|
| Q1 | The managed merge adds the additive primitives of a colliding key instead of replacing them | Confirmed (section 2.1) |
| Q2 | Overlap detection is three-level at the segment-graph grain, with the base graph and G11 excluded from key matching by design | Confirmed (section 2.2) |
| Q3 | A Level 2 date overlap without a segment-key match publishes with a notice and no confirmation, after which the merge adds into the colliding base key | Confirmed (section 2.3) |
| Q4 | Identical rows are counted in the overlap report but never deduplicated | Confirmed (section 2.4) |
| Q5 | Task 330 places cross-batch idempotency out of scope explicitly | Confirmed (section 2.5) |
| Q6 | Task 337 is marked done while its `blockers` entry for a disposable dashboard was open when authored, and the file carries no execution-evidence record | Confirmed (section 3, row 337) |
| Q7 | A second upload of the same eleven files on the live Theiss dashboard ran with `reset_epoch` 0→1 and revisions 1→3, which is RESET + LOAD and therefore not APPEND evidence | Not re-read (production). Structurally consistent with `clear` + publication code, see section 2.6. Marked as quoted only. |

### 1.2 Disposable environment

| Item | Value |
|------|-------|
| Checkout | `C:\py_dev\mkobi\.worktrees\playful-tiger` (isolated worktree stack, compose project `mkobi-playful-tiger-6afbe07a`) |
| Revision | `4c6f2c6a04abfbf9cd664f28eb0591a7be3df401` |
| App image | `mkobi/app:local-mkobi-playful-tiger-6afbe07a`, image id `sha256:95c3b218e4b7db13fadfbad27a2b259d886b8729e850765f952fdacc6d71fc5b` |
| Worker image | `mkobi/rq-worker:local-mkobi-playful-tiger-6afbe07a`, image id `sha256:650b02bb453ae0df6ed4728098928289ed24d909452cf2db01b16b6652360792` |
| Database | `postgres:19-bookworm`, image id `sha256:f8b826440669ad283328d2ac8326682539eddd91867904ad5abf4ec19269d241` |
| Redis | `redis:8.2-alpine`, image id `sha256:7bf99e749e708a74bdd2834487531700d2a5d60c0898bcafcdee48a5e7ad5571` |
| API | `http://localhost:33668` (app), `/health` 200; DB published on 33669 |
| Dashboard | `43cd8752-9a86-4c9b-b420-7412466aadfe`, name `T364 APPEND research 2026-12-10`, Theiss package applied fresh, created by this campaign |
| Effective managed limits (verified from the running containers and from `GET .../ingestion-batches/capabilities`) | members 35, member compressed 16 MiB, total compressed 384 MiB, member expanded 256 MiB, total expanded 5 GiB, intermediate 2 GiB, aggregate rows 20,000,000, job timeout 2400 s, admission 600 s — the repository's documented approved full-import envelope, set for this campaign because the eleven-file fixture expands to 451,412,832 bytes and the dev default refuses 100 MiB |
| How the limits were applied | exported in the shell that invoked `.\Makefile.ps1 up`; the compose file interpolates them (`docker/docker-compose.yml:287-308,488-508,569-575`). **`.env` was not modified** (the workspace refuses edits to it) and no tracked file was changed |
| Production isolation | no production dashboard, dataset or backup path was read or written. The main checkout's compose project `mkobi` was not started, queried or inspected beyond `docker compose ls` (which lists project names only, used to prove this campaign ran on the isolated project) |

Campaign artefacts (scratch, git-ignored under `.ai/tmp/364/`): `expect.py`/`expectations.json`
(independent expectations), `make_inputs.py`/`inputs/` (synthetic scenario files), `drive.py`
(API + psql driver), `evidence/` (every request, response, status sequence and stored-state
snapshot).


---

## 2. Contract audit (source at `4c6f2c6a`)

Method: read the named functions in the repository; no stack. Each quoted observation is confirmed
or refuted by a code location, not by expectation.

Functions audited (all at `4c6f2c6a`):

| Symbol | Location |
|--------|----------|
| `publish_prepared` | `src/mkobi/workers/ingestion_batch_worker.py:378` |
| `detect_append_overlap` | `src/mkobi/workers/ingestion_batch_worker.py:264` |
| `store_prepared` | `src/mkobi/workers/ingestion_batch_worker.py:838` |
| `save_aggregates` | `src/mkobi/data/storage/manager.py:366` |
| `_merge_additive_chunk` | `src/mkobi/data/storage/manager.py:928` |
| `merge_additive_metrics` | `src/mkobi/models/ingestion_batch.py:701` |
| `_merge_coverage` | `src/mkobi/models/ingestion_batch.py:757` |
| `_merge_pair` | `src/mkobi/models/ingestion_batch.py:779` |
| `validate_additive_metrics` | `src/mkobi/models/ingestion_batch.py:692` |
| `IngestionBatchService.clear` | `src/mkobi/services/ingestion_batch_service.py:880` |
| `segment_key_overlap` | `src/mkobi/db/repositories/aggregated_data_repo.py:305` |
| `represented_dates_for_graph` | `src/mkobi/db/repositories/aggregated_data_repo.py:270` |

### 2.1 Q1 — the merge adds into a colliding key instead of replacing it: CONFIRMED

The managed publication path selects the additive policy explicitly and never replaces a colliding
key:

1. `store_prepared` buffers per-graph records and flushes with
   `save_aggregates(..., clear_old=False, merge=AggregateMergePolicy.ADDITIVE)`
   (`ingestion_batch_worker.py:882-887`).
2. `save_aggregates` refuses ADDITIVE on an OVERWRITE (`manager.py:408-409`), and for the
   `clear_old=False` path calls `_bulk_upsert(..., merge=merge)` (`manager.py:471-476`).
3. `_bulk_upsert` → `_write_set_based` (`manager.py:780-805`, `807`), which for
   `merge is ADDITIVE and on_conflict` calls `_merge_additive_chunk` **before** the UPSERT
   (`manager.py:855-856`).
4. `_merge_additive_chunk` reads the stored `metrics` for each incoming key
   (`_existing_metrics_by_key`, `manager.py:963-1010`) and builds
   `merge_additive_metrics(stored, incoming)` for a key that exists; a brand-new key keeps its
   incoming document unchanged (`manager.py:944-952`).
5. `merge_additive_metrics` sums measure values and observation counts under the stated/unstated
   rule (`ingestion_batch.py:733-748`), sums `eligible_facts` and per-measure observations in
   `_merge_coverage` (`757-776`), and sums pair joint counts and pair sums in `_merge_pair`
   (`779-809`). `validate_additive_metrics` refuses a value/observation pair that disagrees
   (`692-698`).
6. The UPSERT then writes the merged document (`set_={"metrics": stmt.excluded.metrics}`,
   `manager.py:907-917`).

Consequence: for a colliding `(dashboard_id, graph_id, dims)` key the stored value becomes
`stored + incoming`, never `incoming`. This is the arithmetic the rest of the campaign tests.

### 2.2 Q2 — three-level detection at the segment grain, base and G11 excluded: CONFIRMED

- The date question is asked of the stored **base** graph only, through
  `represented_dates_for_graph` on the chart whose dimensions equal
  `definition.processing.base_grain` (`ingestion_batch_worker.py:294-304`).
- The key question is asked only of charts with `segment_field is not None`
  (`ingestion_batch_worker.py:305-308`, `336-357`), and the probe is fed only those graph ids
  (`314-332`).
- The classification is `none` / `key_overlap` / `date_overlap` in that order
  (`ingestion_batch_worker.py:358-363`).
- `excluded_chart_ids` is computed as every chart with `segment_field is None`
  (`ingestion_batch_worker.py:371-373`), i.e. the base chart and G11.
- In the shipped Theiss definition the base chart is `annual-brand-volume` (G01–G04 use it as
  `stored_graph`), the six segment charts are G05–G10 with one `segment_field` each, and G11
  `weekly-weight-scatter` declares no `segment_field`
  (`src/mkobi/dashboard_packages/theiss/charts.json:3-14,56-146`). The stored definition therefore
  has 8 graph rows: base + G05…G10 + G11.
- `segment_key_overlap` documents that the base graph and G11 are excluded "by the caller's record
  selection, not by this statement" (`aggregated_data_repo.py:195-196`), matching the caller.

### 2.3 Q3 — Level 2 publishes with a notice and no confirmation: CONFIRMED

`publish_prepared` narrows the gate to
`confirmation_required = overlap.report["level"] == "key_overlap"`
(`ingestion_batch_worker.py:421-422`). The raw default in the detector
(`confirmation_required = bool(overlapping)`, `367`) is deliberately overridden.

For `date_overlap` the code then persists the report
(`repo.store_overlap_report`, `450`), enters publication (`451`) and commits the merge. There is no
user decision in the transaction: the "notice" is the persisted `OverlapReport` with
`confirmation_required: false`, surfaced by the client. A Level 2 batch is not held.

### 2.4 Q4 — identical rows counted but never deduplicated: CONFIRMED

- `_overlap_counts_statement` computes `identical_rows` as
  `func.count().filter(match.c.identical)` (`aggregated_data_repo.py:212-220`); `identical` is
  exact `metrics` JSONB equality including `__mkobi_coverage` (`200-203`).
- That count only populates `GraphKeyOverlap` / the report (`detect_append_overlap`
  `ingestion_batch_worker.py:344-356`); nothing reads it to skip, rewrite or remove a row.
- `store_prepared` writes every prepared record (`ingestion_batch_worker.py:916-928`) and
  `_merge_additive_chunk` merges every incoming row (`manager.py:945-952`).
- `GraphKeyOverlap` states the unit is the stored aggregate row, never a source fact, and that
  `identical` is a signal (`aggregated_data_repo.py:130-138`).

No deduplication exists anywhere on the path. "Identical" is a report field.

### 2.5 Q5 — task 330 places cross-batch idempotency out of scope: CONFIRMED

Task 330 `out_of_scope` (`.ai/tasks/done/330-prove-batch-publication-idempotency_DONE.yaml:71-73`):

> Any claim that additive APPEND is idempotent across different batches; it is not, and Level 3
> confirmation is the only gate.

Task 330 proves at-most-once **for one batch and generation**, not across batches.

### 2.6 Q7 — revision/epoch pair is structurally RESET + LOAD, not APPEND: consistent, quoted only

`IngestionBatchService.clear` sets `published_revision = (previous or 0) + 1` and
`reset_epoch = previous + 1` and deletes every aggregate row
(`ingestion_batch_service.py:913-922`). A publication increments `published_revision` by one
(`publish_prepared`, `ingestion_batch_worker.py:466`) and never touches `reset_epoch`.

A RESET + LOAD therefore moves revisions by +2 and the epoch by +1; an APPEND moves revisions by +1
and the epoch not at all. The quoted live capture (revisions 1→3, epoch 0→1) is exactly the
RESET + LOAD signature. The live numbers themselves were **not** re-read: this campaign never
touched a production dataset or a user's dashboard (task constraint). Section 1.1 keeps Q7 as
quoted.

---

## 3. Per-task audit (327, 328, 329, 330, 331, 332, 337)

All seven cards carry `status: done` and `validate_gate: pending`. "Done" is an administrative state
set by the executor; it is **not** acceptance evidence by itself. The table records what each card
delivered (as shipped in the tree), what the shipped tests actually assert, and whether the card's
own acceptance evidence exists in the repository.

Evidence base: the card files under `.ai/tasks/done/`, the source audited in section 2, and the
focused tests at `tests/dashboard_packages/test_batch_publication.py`,
`test_batch_recovery.py`, `test_batch_repository.py` and `tests/test_storage_manager.py` (names
verified present; the focused selection is run in section 5.13).

| Task | Delivered (shipped behaviour) | What it proves | Evidence sufficiency |
|------|-------------------------------|----------------|----------------------|
| 327 merge additively | `AggregateMergePolicy` (`REPLACE`/`ADDITIVE`) threaded through `save_aggregates` → `_bulk_upsert` → `_write_set_based`; `_merge_additive_chunk`, `merge_additive_metrics`, `_merge_coverage`, `_merge_pair`, `validate_additive_metrics`; managed publication selects `ADDITIVE` | A colliding key's additive primitives are summed, not replaced; derived values never stored; legacy/generic APPEND still replaces | Unit tests exist (`tests/test_storage_manager.py`, `tests/test_storage_set_based_write.py`) and pin the component rules. The card's sequential-append-versus-full-load comparison and the timings/lock durations live in the card text, not in a committed evidence artefact — reproducible only by re-running. **Sufficient for the merge rule**, not for cross-batch duplication, which 330 explicitly excludes. |
| 328 detect at segment grain | `represented_dates_for_graph` (base-only date probe), set-based `segment_key_overlap` join on `uq_aggregated_data_dashboard_graph_dims`, per-graph `incoming/matching/new/identical` counts, nullable `overlap_report` column | Base/G11 excluded from key matching; a base-key collision alone is not a match; counts are aggregate rows, not facts; identical = exact metrics equality incl. coverage | Classification, count and identical-row tests exist (`:638-723`). The pre-registered performance bound and `EXPLAIN (ANALYZE, BUFFERS)`/wall-clock evidence of criteria 5–6 is **not committed** to the repository; only the card claims it. Sufficient behaviourally; the plan-gate evidence is absent from the tree. |
| 329 three-level contract | Typed `OverlapReport`/`GraphOverlap`, `confirmed_report_digest`, gate narrowed to `key_overlap`, `Append anyway` = existing load, stale-digest problem+json with `details.current_report`, local dismissal in the client | Level 2 auto-proceeds with a notice; Level 3 is loadable after one confirmation; no state or guard refuses a matched-key batch | Behaviour is pinned by `test_level_two_base_collision_proceeds_with_a_notice` (`:638`) and `test_level_three_segment_match_is_reported_and_still_gated` (`:668`), plus frontend tests. **Sufficient for the contract as built**, but the "completes after one confirmation" arm is only exercised on tiny fixtures; D1 (§6.1) shows it does not hold for a real batch. The card also does not test what a Level 2 top-up means for a *correction*, which is the open question here. |
| 330 prove publication idempotency | At-most-once proof for **one batch and generation**: redelivery does not re-merge, a rolled-back publication merges exactly once, a completed batch cannot be reclaimed, and a repeated Load with the same `(generation, warning_revision, report_digest)` is refused | The merge commits exactly once per accepted execution; no double-add from a retry of the *same* batch | Tests exist (`test_batch_recovery.py`, `test_batch_publication.py`, `test_batch_repository.py`). **Sufficient for its scope**, and the scope is explicitly stated: cross-batch idempotency is out of scope (`:71-73`). This card is the reason scenario 4 (identical files as a *new* batch) is a product decision, not a regression of 330. |
| 331 fence under the lock | Detection, merge and revision bump inside the single locked publication transaction; revalidation of the report against the current revision; stale confirmation returns to `AWAITING_CONFIRMATION`; reset epoch refusal; rollback of every value on injected failure | Two concurrent publications serialise; a moved revision forces re-confirmation; a reset between confirmation and re-run is refused; no partial commit | Tests exist (`test_package_concurrency.py`, `test_batch_publication.py`, `test_batch_recovery.py`). Lock-scope and timing claims are card text. **Sufficient** for atomicity and concurrency; not a duplication guard. |
| 332 reset/overwrite replacement | `clear` deletes all rows, sets `EMPTY`, bumps revision and `reset_epoch`; OVERWRITE stays `REPLACE`; ADDITIVE refused on OVERWRITE | Reset + Load is exact replacement; a subsequent APPEND adds; OVERWRITE never merges | Tests exist (`test_reset_then_import_replaces_exactly_like_a_fresh_load`, `:1083`). **Sufficient.** Note that the replacement path exists and works; the question is whether users are *routed* to it. |
| 337 verify the path end to end | Nothing shipped; read-only verification card | — | **Insufficient. Administrative closure is not acceptance evidence.** What exists: the card (`status: done`) and its dependency graph. What is absent: every artefact its `acceptance_evidence` names — no captured Level 1/2/3 status sequences, no digests, no request payloads, no stored-value diff around `Append anyway`, no appended-versus-full-load comparison, no redelivery/moved-revision/reset captures, no named dashboard. Its `blockers[0]` (`disposable_dashboard_for_append_evidence`) is still `state: open`, `blocked_by` is empty, and `validate_gate` is `pending`. The card cannot have been executed against a disposable dashboard without closing that blocker; the file records no execution at all. |

Direct answer to the task question on 337: the gate that was supposed to prove "duplicated totals equal a
single full load" and "duplication never permanently blocks" has **no recorded run**. This campaign is
therefore the first execution-level evidence for the APPEND path, not a repetition of 337's.

---

## 4. Independent source expectations

Computed directly from the eleven raw archives at
`C:\py_dev\mkobi\data\tmp_uploads\theiss\data` by `.ai/tmp/364/expect.py` (gzip + `csv`, no
application code). The script applies only the declared package rules: `Competitor` stripped,
lower-cased and compared to `yes`; decimal separator `,`; blank numeric cell = null; the declared
derived `channel` (`tvCompanyName` split at `" ("`) and `prime_status` (`N/A` → `Unknown`).
Output: `.ai/tmp/364/expectations.json`.

| Measure | Independent expectation |
|---------|------------------------|
| Files | 11 |
| Source rows | 1,044,533 |
| Eligible facts (`Competitor == yes`) | 886,198 |
| Excluded rows | 158,335 |
| Sum `RtgPerSum` | 968,711.4712525668 |
| Sum `StandRtgPerSum` | 611,575.2337274494 |
| Sum `SalesRtgPerSum` | 759,028.1533290364 |
| Sum `StandSalesRtgPerSum` | 480,319.0382756338 |
| Observations `RtgPerSum` / `StandRtgPerSum` | 885,696 / 885,696 |
| Observations `SalesRtgPerSum` / `StandSalesRtgPerSum` | 884,133 / 884,133 |
| Distinct dates | 1,070 (2024-01-01 … 2026-12-05) |
| Base-grain keys (base graph rows, and G11 rows) | 35,832 |
| Segment-grain keys G05 / G06 / G07 / G08 / G09 / G10 | 55,272 / 41,823 / 43,986 / 65,496 / 129,216 / 269,892 |
| Projected aggregate rows, all 8 graphs | 677,349 |

The first computation of the key counts was wrong by exactly the three audience values: the archive's
first header cell begins with a UTF-8 BOM (`\ufefftargetAudience`), so a naive `record["targetAudience"]`
lookup is empty and drops audience from the key. The script now strips the BOM
(`.ai/tmp/364/expect.py`), and the corrected counts are the ones above. The sums and observation counts
were never affected by the BOM. This is recorded because it is exactly the class of mistake that makes a
"comparison" against one's own tooling worthless: the first synthetic-input generator had the same
assumption and was checked against the store before use.

**Cross-check against the store (not against the app's response).** The baseline load
(batch `12524b88-c2e3-4c4a-9993-b2cbf87d3a3f`, revision 3, epoch 1) stored, per graph: `RtgPerSum` sum
`968711.471252570…`, `eligible_facts` `886198`, and row counts `35832 / 55272 / 41823 / 43986 / 65496 /
129216 / 269892 / 35832` for base, G05…G11 respectively. Every count is exact and equals the expectation
above. **This is a sanity check on the oracle, not a validation of it**: reading the system under test
back to confirm the oracle would be circular. The oracle's independence rests on what it *reads*
(`gzip` + `csv` over the eleven archives, applying the declared package rules, no application code), and
the BOM correction was justified from the file header, not from the store.

The measure sums agree with the independent float sum within **3.4e-8 absolute** (relative
≈ 5.6e-14; the largest gap is `StandRtgPerSum`), which is the tolerance this report uses for every value
comparison (§4 of plan 91 sets 1e-6). The difference is consistent with accumulation order: the
independent script sums 886,198 decimals in file order, the application reduces them in Polars. Counts
are never tolerated.

**The stored sums are not bit-reproducible.** The first baseline attempt (batch
`dd2f5916…`, same eleven files, same empty dashboard, prepared before the one recorded above) produced
the *same* counts and *different* sums in all eight graphs, by 1.7e-14 to 4.3e-13 absolute (relative
≈ 4e-16). A complete list is in `.ai/tmp/364/evidence/snapshot-B0-first-run.json` versus
`snapshot-B0-post.json`; `probe_two_loads.py` prints the per-graph differences. Two full loads of
identical bytes therefore end at different decimals, and this is not a rounding display artefact: the
stored JSONB numerics differ.

What that measures is the **symptom**, not the cause. The reduction is not bit-reproducible from run to
run; the campaign did not establish why, and §5.7.1 says so. The deterministic alternatives are excluded
by **code**, not by measurement: `members` is built in declaration order (`package_batch.py:855-869`),
`inputs` is assembled `for member in members … for part in graph.parts` in ordinal order (`:877-883`),
and `_write_parts` writes consecutive slices of a fixed frame — so member order, part order and chunk
size cannot change the summation order. What remains is non-determinism inside the Polars
`group_by().agg(sum)` reduction (`package_batch.py:483-528`, with `pl.concat(..., rechunk=False)` at
`:173` feeding the multi-chunk scan at `:603-632`). That is a **hypothesis**, better constrained than in
revision 1 but still unmeasured; `_group`'s docstring invariant ("the result cannot depend on how the
facts were partitioned", `:488-494`) is nevertheless refuted by the recorded data.

Two consequences follow, and only these two:

- an exact-equality signal (`identical`) that compares whole documents cannot be stable at this grain;
- because the Level 3 confirmation is bound to a digest over those counts, the confirmation is bound to
  a value that a re-preparation can change — which is a **liveness** problem for multi-fact-key batches
  (§5.7.1), not a storage-correctness problem. Neither stored document is "wrong"; the *equality
  verdict* between two independently-prepared documents is fragile in its last bits.




Row identity of the source archive itself: 1,044,533 raw rows, **0** duplicate rows (raw and
eligible), i.e. every eligible row is a distinct source record. This matters for the fact-identity
section: a re-upload of these files re-sends the *same 886,198 facts*, and an aggregate-key collision
is the only storage-level signal that it happened.

Per-file counts, hashes and sums are in `.ai/tmp/364/expectations.json` (`per_file`), and are quoted
in the scenario matrix where a single file is used.

---

## 5. Scenario matrix (live, disposable dashboard `43cd8752-9a86-4c9b-b420-7412466aadfe`)

### 5.1 Batch inputs

Real fixture (all eleven archives; used for the baseline, the duplicate re-upload and the
RESET + LOAD control):

| File | sha256 | gzip bytes | source rows | eligible | dates |
|------|--------|-----------:|------------:|---------:|------:|
| data_table_20261210-123821_1.csv.gz | `40755902fde30f943282e0e2837b945a033ca1301dbedd84790b0ea299667eeb` | 3,110,955 | 100,000 | 83,344 | 2024-01-01…2024-03-31 |
| data_table_20261210-123821_2.csv.gz | `06946d99c354d922bc8d8ea7b6b6899982fdf91d3ad5cc1838f0a5720330bdd1` | 3,200,412 | 100,000 | 80,657 | 2024-03-01…2024-08-15 |
| data_table_20261210-123821_3.csv.gz | `6549873022ae8b0948bb12eec3081fef5c3cf75bc26ad9654d9399cf8091a970` | 3,205,779 | 100,000 | 85,465 | 2024-08-01…2024-11-10 |
| data_table_20261210-123821_4.csv.gz | `4f5f8a7d8c7c568fe582b59304bf7c9be8e3d433d1fe34b9ddf07e31ee002046` | 3,304,299 | 100,000 | 83,862 | 2024-11-01…2025-01-31 |
| data_table_20261210-123821_5.csv.gz | `5d9f4ecba49b9f819b8b4d029987bde9b7e7649da612f10b77ffb25a7eb7733f` | 3,377,878 | 100,000 | 84,778 | 2025-01-26…2025-04-30 |
| data_table_20261210-123821_6.csv.gz | `42514699a6cdaf3b23b28ef3d0eafced3f707cf165e308bc04f44db9b8286f40` | 3,118,918 | 100,000 | 85,271 | 2025-04-01…2025-10-15 |
| data_table_20261210-123821_7.csv.gz | `e212d77a5d6f48ffb2694ba6dce882405a67e4da855a705f120a18e5f69e2f85` | 3,290,612 | 100,000 | 87,046 | 2025-10-01…2025-12-31 |
| data_table_20261210-123821_8.csv.gz | `b8562e0c1aa8a212df59a974f16854e5b6fc9f2ae0e21cbb5995a2754addf624` | 3,451,233 | 100,000 | 88,235 | 2025-12-11…2026-02-28 |
| data_table_20261210-123821_9.csv.gz | `3ad1c375e38bc57839dfcfe53c348a9d4725c9a5c79bf915a9375895795dc52b` | 3,362,798 | 100,000 | 82,596 | 2026-02-11…2026-07-25 |
| data_table_20261210-123821_10.csv.gz | `43c0018d62414426517d0e8f506c1636d4a15683b4ad2cfef197eea971efe082` | 3,297,426 | 100,000 | 86,163 | 2026-07-01…2026-10-31 |
| data_table_20261210-123821_11.csv.gz | `0148c2fd93f6d0c3ed723192c52807ffcde0bdb54a3c140bfc8f3424176d7962` | 1,500,396 | 44,533 | 38,781 | 2026-10-21…2026-12-05 |

(The complete, exact per-file figures — bytes, rows, eligible, sums and hashes for all eleven — are in
`.ai/tmp/364/expectations.json`; the rows above cite the ones used in the narrative.)

Synthetic inputs used for the small scenarios are copies of real archived rows with the named fields
changed; their exact bytes are hashed below and their contents are in
`.ai/tmp/364/inputs/<name>` and `.ai/tmp/364/inputs.json`.

| Input | sha256 | rows | change |
|-------|--------|-----:|--------|
| s1-new-dates.csv | `33e76a296ce25aca4ab9913d715c95f7e94206b912584856a9ba0ed45f6934d2` | 10 | `researchDate` 2026-12-06…2026-12-15 (beyond the stored maximum 2026-12-05) |
| s2-same-keys-new-values.csv | `f4483489137986b22ee2b19d6c98c7514b524d5fd15532edcc4e2340a589eebe` | 1 | one stored row, each measure +1.5 (same keys, different values) |
| s5-base-collision-new-segments.csv | `7a335f37db10eee20b4abb55edb4536712771971fa50cec77a30f65338fd5f3c` | 1 | same base dims; duration 9999, ad type/distribution/prime/position/channel replaced with `ZZZ…` |
| s6a-corrected-duration.csv | `d46b0a68c0c1589522f83943e9062f72afb03ce4cc7c9e9525fb1040c23feedb` | 1 | one stored row with `adStandardDuration` changed to 123 |
| s6b-corrected-advertiser.csv | `70774a162ce310b5225db4ddc2dec0d56744c1bf05ae84d678c47f26df2967ee` | 1 | one stored row with `advertiserName_clean` + ` CORRECTED` (base dimension) |
| s7-identical-fact.csv | `a125f92e4ec7f81f24920759be3485ade33f65f73627cd243b48ee100dced9fc` | 1 | one stored row re-sent unchanged (all six segment keys single-fact) |
| cc-a.csv | `e6c2ae888057eef2c9b60bc341a30223a064538cd16f26a99b603bc01dfb6b8a` | 3 | new dates 2026-12-16…18 (concurrency arm) |
| cc-b.csv | `53f082246139f9665a9514a55c81056840731e4162972600d9102bd139aa330e` | 3 | new dates 2026-12-19…21 (concurrency arm) |

(Full hashes are in `.ai/tmp/364/inputs.json` and in each batch's evidence record.)

### 5.2 Method

Every batch is driven through the public managed-batch API only (create → one `PUT` per member →
`finalize` → status polling → `load` when the server requires confirmation → `DELETE /data` for the
reset arm). Evidence for each batch is `.ai/tmp/364/evidence/batch-<label>.json`, containing the create
request and response, every member upload result, the finalize response, the deduplicated status
sequence with elapsed seconds, the persisted `overlap` report (level, counts, digest,
`confirmation_required`), the `result` counts and `published_revision`, and a full stored-state snapshot
taken immediately before finalize and immediately after the batch settles. The snapshot reads
`aggregated_data` directly (`rows`, the four measure sums, `eligible_facts`, the four per-measure
`observed` counts, both pair `joint_observed`/`raw_sum`, and rows without coverage), plus
`published_revision`, `reset_epoch` and the data status from `dashboards.config`, plus three integrity
counters: duplicate `(graph_id, dims)` keys, a value with zero observations, an observation with no
value. Nothing is compared against a previous application *response*; every comparison is against §4 or
against the stored rows. The stored-row comparisons are observations of the system under test, not
independent expectations — only §4 is independent, and §6.5/A3 records where even that fails to be
re-derivable.

### 5.3 Baseline load (control for scenarios 4 and 8, not itself a scenario)

| Field | Value |
|-------|-------|
| Batch | `12524b88-c2e3-4c4a-9993-b2cbf87d3a3f`, generation 1 |
| Status sequence | `queued` → `preparing` → `completed` (no `publishing` was ever observed: see §5.13) |
| Overlap level / confirmation | `none` / false (empty dashboard) |
| Revision / epoch | 2 → 3 / 1 → 1 |
| Counts | source 1,044,533; eligible 886,198; excluded 158,335; aggregate rows 677,349 |
| Stored per graph (all 8) | `RtgPerSum` = 968,711.471252570…, `eligible_facts` = 886,198, `observed(RtgPerSum)` = 885,696 |
| Rows per graph | base 35,832 · G05 55,272 · G06 41,823 · G07 43,986 · G08 65,496 · G09 129,216 · G10 269,892 · G11 35,832 |
| Integrity counters | duplicate keys 0, value-without-observation 0, observation-without-value 0 |
| Independent comparison | counts exact and equal to §4 on every graph; each measure sum within 3.4e-8 absolute (relative 5.6e-14), and **not bit-reproducible**: a second identical load stored different decimals (see §4) |

The base, segment and G11 graphs agree exactly on totals in the expected way: every fact contributes
to one row in each graph, so each graph's measure total and `eligible_facts` total is the same
886,198 / 968,711.47125257. This is the reconciliation control used below.

### 5.4 Scenario 1 — APPEND of a non-overlapping period (`s1-new-dates.csv`, 10 facts, dates 2026-12-06…15)

| Field | Value |
|-------|-------|
| Batch | `45d35c5c-5a67-4091-937d-8cb2db42013e`, generation 1 |
| Status sequence | `queued` → `preparing` → `completed` |
| Overlap report | level `none`, `confirmation_required` false, overlapping dates [] |
| Confirmation/notice shown | none |
| Revision / epoch | 3 → 4 / 1 → 1 |
| Counts | source 10, eligible 10, excluded 0, aggregate rows 80 (10 facts × 8 graphs) |
| Stored increment (identical in all 8 graphs; full cell set in §5.14) | rows +10, four measures +4.880593769 / +3.898793145 / +7.963027328 / +6.981831851, `eligible_facts` +10, four observation counts +10, `pair1_joint` +10, `pair2_joint` +10 |
| Independent expectation | the ten persisted input rows sum to exactly those four measures (`inputs.json`); the stored deltas equal them |
| Integrity | 0 / 0 / 0 |

Level 1 behaves as ruled: silent publish, one additive merge, no confirmation, revision +1, epoch
unchanged.

### 5.5 Scenario 2 — APPEND of facts sharing existing aggregate keys (`s2-same-keys-new-values.csv`)

The file is one real row re-sent with each measure raised by 1.5, so the keys are identical to
existing ones and the values differ. This is the only way to produce "new facts inside an existing
aggregate key" from an aggregate-only store: the same input also *is* a value correction, and the
system has no way to tell the two apart (see §6.4).

| Field | Value |
|-------|-------|
| Batch | `e771ebaa-0d52-426e-8918-fcf9c4ff696b`, generation 1 → 2 after the confirmation |
| Status sequence | `queued` → `awaiting_confirmation` → `queued` → `completed` |
| Overlap report | level `key_overlap`, `confirmation_required` true, matching 6 / new 0 / identical 0 across G05–G10; overlapping date 2024-01-04 |
| Confirmation shown | Level 3 warning; `Append anyway` sent `{generation: 1, warning_revision: 4, report_digest: 488abf99…}`; load returned 202 and re-delivered generation 2 |
| Revision / epoch | 4 → 5 / 1 → 1 |
| Counts | source 1, eligible 1, aggregate rows 8 |
| Stored increment (all 8 graphs; full cell set in §5.14) | rows +0, four measures +1.7184 / +1.7184 / +1.6363 / +1.6363, `eligible_facts` +1, four observation counts +1, `pair1_joint` +1, `pair2_joint` +1 |
| Independent expectation | the row's four sums are 1.7184 / 1.7184 / 1.6363 / 1.6363 (`inputs.json`); matches exactly. A key-level read of the base row (57.677575606 with 65 facts after; 55.959175606 / 64 before) is **unreproducible** — a `psql` probe with no saved output, volume destroyed (§6.5/A3) |
| Integrity | 0 / 0 / 0 |

The merge added into all six segment graphs *and* the base and G11 keys, without creating a row.

### 5.6 Scenario 3 — retry or replay of the same batch

`POST /load` was repeated for batch `e771ebaa…` with the exact `(generation, warning_revision, digest)`
tuple it completed with.

| Field | Value |
|-------|-------|
| Request | `{generation: 2, warning_revision: 4, report_digest: 488abf99…}` (the completed generation) |
| Response | `400 application/problem+json`, `code: INVALID_TRANSITION`, `detail: "Batch state changed or its deadline elapsed"` |
| Stored state before/after | byte-identical graphs; `unchanged: true` |
| Revision / epoch | 5 / 1 unchanged |

Same-batch replay cannot double-add. This is the boundary task 330 proves. A worker redelivery for a
live generation was **not** injected in this campaign (no supported API to force one); that arm rests
on task 330's tests (`test_batch_recovery.py`), not on this evidence.

### 5.7 Scenario 4 — identical source files uploaded as a new batch (all eleven archives, byte-identical)

| Field | Value |
|-------|-------|
| Batch | `02a6f9d0-1304-431b-86d4-cbb4bbf3bb23`, generation 1 → 2 → 3 |
| Inputs | the same eleven files as the baseline, identical sha256 (see §5.1) |
| Status sequence | `queued` → `preparing` → `awaiting_confirmation` (gen 1) → load returns 202 → `queued` → `preparing` → **`awaiting_confirmation` again** (gen 2) → load returns 202 → `queued` → … (gen 3, §5.7.1) |
| Overlap report, generation 1 | level `key_overlap`, `confirmation_required` true, warning revision 8, incoming 605,685 / matching **605,685** / new 0 / identical **522,353**, digest `8daa7199…` |
| Overlap report, generation 2 (same batch, same files, same store) | incoming 605,685 / matching 605,685 / new 0 / identical **522,674**, digest `e10457c3…` |
| Per graph, generation 1 (incoming / matching / identical) | G05 55,272 / 55,272 / 51,400 · G06 41,823 / 41,823 / 39,450 · G07 43,986 / 43,986 / 41,015 · G08 65,496 / 65,496 / 59,922 · G09 129,216 / 129,216 / 109,375 · G10 269,892 / 269,892 / 221,191 |
| Per graph, generation 2 (identical) | 51,528 · 39,411 · 41,143 · 59,985 · 109,364 · 221,243 |
| Confirmation shown | Level 3 warning *"Some incoming rows match data that is already published; Append anyway adds the values. Use Reset + Load for replacement."*; `Append anyway` sent `{generation, warning_revision: 8, report_digest}` |

The detection result alone settles the duplicate question: **every one of the 605,685 incoming segment
aggregate rows collides with a stored row, and 86.2 % are the same metrics document.** The batch is
correctly classified Level 3 and requires an explicit decision. It does **not** show the user "this is
the same eleven files you already loaded"; it shows per-graph counts (aggregate rows, not facts) and
the identical count, and the identical fraction is *not* 100 %.

### 5.7.1 Finding: the overlap report is not reproducible for a large batch

The first `Append anyway` was answered with `202` and a new generation, and the worker re-prepared and
re-detected the **same** batch against the **same** store. The second report is not the first report:
`identical` moved from 522,353 to 522,674 (+321 rows, distributed across every segment graph) and the
digest moved from `8daa7199…` to `e10457c3…`. `matching` and `incoming` did not change.

`publish_prepared` therefore treated the user's confirmation as **stale**
(`batch.confirmed_report_digest != overlap_report_digest(report)`, `ingestion_batch_worker.py:429-435`),
refused to publish and returned the batch to `AWAITING_CONFIRMATION` with the new report — although
nothing in the dashboard, the files or the batch had changed. The user sees the same warning again.

#### The mechanism is one chain, not two

Revision 1 presented the digest refusal and the non-reproducible decimals as separate observations.
They are one chain, and each link is verified in code:

1. **`identical` is exact.** `identical` is `func.count().filter(match.c.identical)` where `identical` is
   `(model.metrics == incoming.c.metrics)` (`aggregated_data_repo.py:199-221`, counted at `:217`).
   `metrics` is `JSONB`, so this is exact decimal equality of *every* numeric field of the whole document,
   including `__mkobi_coverage` — no tolerance, no rounding (`:130-145`).
2. **The digest hashes those counts.** The report carries `aggregate_rows.per_graph[].identical`
   (`ingestion_batch_worker.py:344-356`) and `overlap_report_digest` is a pure SHA-256 over the report
   minus `digest` (`ingestion_batch.py:890-899`). Any movement in `identical` is a digest movement.
3. **The confirmation forces a fresh preparation.** `confirm_load` sets `confirmed_revision` and
   `confirmed_report_digest`, bumps the generation and calls `_invalidate_outputs`, which flips every
   prepared member back to `UPLOADED`, drops `prepared_references` and clears its counts
   (`ingestion_batch_repo.py:488-508` → `:426-447`). The capture shows it happening:
   `uploaded_members: 11, prepared_members: 0` in the generation that follows the confirmation
   (`evidence/batch-S4.json:3814-3817`). The next generation re-derives the document from the raw
   members; the user's decision is validated against a re-derivation, never against what they saw.
4. **The stale branch re-pauses.** The comparison is
   `batch.confirmed_report_digest != overlap_report_digest(report)` (`ingestion_batch_worker.py:429-435`).
   There is **no** token, lease or preparation-version check in that branch (lease renewal sits either
   side of detection, `:399` and `:416`; a lost lease would surface as a failed claim, not a silent
   `await_confirmation`), and the revision arm `confirmed_revision != current_revision` was false
   throughout — `warning_revision` is 8 in every generation (`evidence/batch-S4.json:347`, `:3817`,
   `:7184`) and the store stays at revision 8 (`:9457`; `evidence/snapshot-S4-post.json:5`).

So the digest is not a function of `(store, inputs)`; it is a function of `(store, inputs, run)`, because
step 3 guarantees the validating run is never the confirmed run.

#### What is verified, and what is only a hypothesis

Verified, not inferred: two integer counts from two runs of the same input differ, and the digest changed
accordingly. The campaign did **not** isolate the internal cause, and this is the sentence that governs
every other mention of it in this report: the leading candidate is floating-point summation order inside
the parallel Polars reduction over the concatenated member parts (`merge_parts` → `_group`,
`package_batch.py:603-632,483-528`). §4 shows the reduction is measurably not bit-reproducible; the
deterministic alternatives (member order, part order, chunk size) are excluded by code there, which
strengthens the hypothesis without turning it into a measurement.

Scope of the claim — the part revision 1 overstated:

- For any batch with **at least one key whose stored group sum needs several float additions**, a
  re-prepared document is bit-unstable, the digest moves, the confirmation is discarded, and the next
  confirmation does the same thing. The loop feeds itself.
- For a key backed by a **single fact** the stored document *is* its own value and needs no summation, so
  the report is stable and the confirmation holds. That is why S7B (`identical` 6/6, digest `505c1cae…`)
  and S6A (`matching` 5, `identical` 0) both publish after one confirmation, and why the shipped tests
  pass — their fixtures are one row per key (`tests/dashboard_packages/test_batch_publication.py:660-723`,
  and the moved-revision test at `:882-937`).
- "Never" is not proven. Three failures on two batches is what the campaign has; §5.7.2 states it that
  way.

One nuance revision 1 got wrong: the residual 83,332 non-identical rows in generation 1 are **not** a pure
measure of float drift. S1, S2, S5, S6A and S6B had already merged facts into ~24 segment keys and ~11
base keys between the baseline preparation and this one, and those keys are *legitimately* non-identical.
The 86.2 % figure must therefore not be quoted as "14 % float noise"; it is "at most 14 % drift, plus a
small legitimate residue".

Two consequences are established:

- **`identical` is a noisy signal at this grain.** It cannot be used as an exact-replay detector: an
  exact re-upload shows 86 %, not 100 %.
- **A Level 3 confirmation can be refused as stale without any change** — and, unlike the API-level stale
  path, the refusal is a `202` with no `problem+json`: SPEC 3.57 documents a stale digest as
  `400 INVALID_TRANSITION` with `details.current_report`, which is what the client sees when
  `confirm_load` returns `False` at the API layer. At **publication** time the same word "stale" produces
  a silent re-pause — the batch re-enters `AWAITING_CONFIRMATION`, the client is told its load was
  accepted (`202`), and nothing indicates a decision was declined. Two different refusals share one word
  and only one of them has an error surface (§6.1/D1, §7/A3).


### 5.7.2 Outcome: a livelock for this batch (convergence is the case for stable batches)

A second `Append anyway` (generation 3, digest `e10457c3…`) was also answered with `202`, and again
returned to `AWAITING_CONFIRMATION` with yet another report:

| Detection | `identical` (total) | digest |
|-----------|--------------------:|--------|
| generation 1 | 522,353 | `8daa7199d673f756b278e0eb75f91002dc51b1e267f4ded6af2535681cc52f47` |
| generation 2 | 522,674 | `e10457c3ee69236e98d79ca47454c85e59d18dfaebfd0aba7ca319a4d222b985` |
| generation 3 | 522,105 | `6c5c2c9998efe8b2ba72c30fe027161a0ee83bcc99060cec38fab2521c47328a` |

**Three separate preparations of the same batch over the same store produced three different reports
and three different digests, and each confirmation was refused as stale.** The batch never published:
the store is unchanged (677,444 rows, revision 8, epoch 1) and no fact was added — so the gate is
**safe**. But it is not **live**: for this batch the documented promise *"no level is a permanent block"*
(task 329, task 337 pass criterion, TRR-R4) did not hold in any observed attempt, and the user's only
working alternative was Reset + Load.

Whether an eventual attempt would match is a matter of chance in a count that varies by hundreds of
rows. Three consecutive failures is the evidence this campaign has; it is not a proof that no fourth
attempt would have matched. The campaign did not change any code, data or task file to work around it,
and left the batch in `AWAITING_CONFIRMATION`.

The defect, stated at its true width: **the confirmation binds to a value the confirmation itself
invalidates, for any batch whose keys aggregate more than one fact.** It is a livelock for those batches
and it converges for single-fact-key batches (S7B, S6A, the shipped moved-revision test — §5.7.1). It sits
on the *only* duplication protection the contract has, which is why it is high severity; it is a bounded
code defect, which is why it is not the ground of the `no-go` verdict (§6.1/D1, §8).





### 5.8 Scenario 5 — Level 2 date overlap with base-key collisions and no segment-key collisions (`s5-base-collision-new-segments.csv`)

One real row re-sent with its base dimensions unchanged and all six segment attributes replaced with
new values (`duration 9999`, `ZZZ_TYPE`, `ZZZ_DISTRIBUTION`, `ZZZ_PRIME`, `ZZZ_POSITION`,
`ZZZ CHANNEL`).

| Field | Value |
|-------|-------|
| Batch | `11d0c98f-411c-4f03-9278-65cfa18f1e4c`, generation 1 |
| Status sequence | `queued` → `completed` |
| Overlap report | level `date_overlap`, `confirmation_required` **false**, matching 0 / new 6; overlapping date 2024-01-05 |
| Notice shown | Level 2 informational notice: *"The incoming dates overlap data that is already published; the values will be added."* No decision was requested |
| Revision / epoch | 5 → 6 / 1 → 1 |
| Counts | source 1, eligible 1, aggregate rows 8 |
| Stored increment (full cell set in §5.14) | base +0 rows, G11 +0 rows, G05–G10 +1 row each; **all eight graphs** four measures +1.006212631 / +0.503106315 / +1.006212631 / +0.503106315, `eligible_facts` +1, four observation counts +1, `pair1_joint` +1, `pair2_joint` +1 |
| Key-level evidence (**unreproducible**, A3) | base key (2024-01-05, all 18+, …, ДИКЛОФЕНАК-АКОС) holds 32 facts / 63.453008968 after the batch; the observed +1 fact / +1.006213 increment implies 31 / 62.446796337 before. G05 gained a `9999` bucket with 1 fact alongside its existing `10` (21 facts) and `20` (10 facts). Read live from `aggregated_data` with a `psql` probe whose output was not saved; the volume is destroyed (§6.5/A3) |
| Independent expectation | the row's `RtgPerSum` is 1.006212631; matches. All four sums and the four observation counts are in §5.14 |
| Integrity | 0 / 0 / 0 |

This is the quoted Q3 confirmed live: the base key collides, no segment key does, the batch publishes
with an informational notice and **no confirmation**, and the merge adds into the colliding base and
G11 rows. The base chart and G11 now show one fact's value added to a row that also holds 31 other
facts; the segment charts show it as a new segment of one fact. Totals stay internally consistent;
the *interpretation* of the colliding base key changes.

### 5.9 Scenario 6 — corrective upload with changed dimension values

Two arms, because the classification depends on which dimension changes. Both re-send one stored fact
with one dimension corrected; the measures are unchanged.

**6a — corrected segment dimension (`adStandardDuration` 20 → 123), `s6a-corrected-duration.csv`**

| Field | Value |
|-------|-------|
| Batch | `99e4fdfd-05e8-4b70-bdaa-ffac94337552` |
| Status sequence | `queued` → `awaiting_confirmation` → `queued` → `completed` |
| Overlap report | level **`key_overlap`**, `confirmation_required` true, matching 5 / new 1 / identical 0 — G05 is the only graph without a match; G06–G10 match |
| Confirmation shown | Level 3 warning with counts and digest `7fab1466…`; confirmed with `Append anyway` |
| Revision / epoch | 6 → 7 / 1 → 1 |
| Stored increment (all 8 graphs, last-bit variance only) | base/G11 +0 rows; G05 +1 row (`123`); G06–G10 +0 rows. Four measures +0.036642461 / +0.018321230 / +0.072548649 / +0.036274325; `eligible_facts` +1; four observation counts +1; `pair1_joint` +1 (+0.036642461), `pair2_joint` +1 (+0.072548649) |
| Key-level evidence (**unreproducible**, A3) | base key (2024-01-06, ЭЛЬМУЦИН, all 18+) holds 51 facts / 39.582516391 after the batch; the observed +1 fact / +0.036642 increment implies 50 / 39.545873930 before. G05 now holds `10` (28 facts), `20` (22 facts) and `123` (1 fact) for the same base key. Read live from `aggregated_data`; no probe output saved; volume destroyed (§6.5/A3) |
| Independent expectation | the corrected row's four measures are exactly the increments above, read from the persisted input row (`.ai/tmp/364/inputs.json`, `s6a-corrected-duration.csv`); the stored deltas match exactly. Dimension change is `adStandardDuration` (G05's `duration_seconds` only) |
| Result | the corrected fact is stored **twice**: once in its original duration bucket and once in `123`; the base and G11 values include it twice |

**6b — corrected base dimension (`advertiserName_clean` → `ПРОМОМЕД CORRECTED`), `s6b-corrected-advertiser.csv`**

| Field | Value |
|-------|-------|
| Batch | `bad4d082-d959-48d8-a647-f3d93abf60ba` |
| Status sequence | `queued` → `completed` |
| Overlap report | level **`date_overlap`**, `confirmation_required` false, matching 0 / new 6; overlapping date 2024-01-07 |
| Notice shown | Level 2 informational notice; no decision requested |
| Revision / epoch | 7 → 8 / 1 → 1 |
| Stored increment | +1 row in all 8 graphs; four measures +0.217588354 / +0.108794177 / +0.172247837 / +0.086123919; `eligible_facts` +1; observation counts +1 each; `pair1_joint` +1 (+0.217588354), `pair2_joint` +1 (+0.172247837) |
| Key-level evidence (**unreproducible**, A3) | on 2024-01-07 the same audience/category/brand now has two base rows: `ПРОМОМЕД` 42 facts / 34.713854829 and `ПРОМОМЕД CORRECTED` 1 fact / 0.217588354; the pair totals 43 facts / 34.931443183 — i.e. **42 pre-existing facts plus the same fact a second time = 43 in the group, one fact duplicated**. Read live from `aggregated_data`; no probe output saved; volume destroyed (§6.5/A3) |
| Independent expectation | the corrected row's four measures are exactly the increments above, read from the persisted input row (`.ai/tmp/364/inputs.json`, `s6b-corrected-advertiser.csv`); the stored deltas match exactly. Dimension change is `advertiserName_clean` (in the base grain and therefore in all six segment keys). Corroborated at row level by the persisted snapshots: 677,435 → 677,436 (S6A, +1 row in G05) → 677,444 (S6B, +8 rows), with nothing deleted |
| Result | the corrected fact is counted **twice** in every graph, under two advertiser buckets that both remain visible, with **no confirmation** and no mention of RESET + LOAD |

**How the three documents relate to this pair of arms (corrected in revision 2).** Only TRR-R4
*classifies* a correction: *"a correction that changes a dimension is Level 2 and is routed to RESET +
LOAD"* (`docs/00-overview/decision-register.md:101`). SPEC 3.57 states a **replacement path** —
*"a correction is replaced only by RESET + LOAD (Reset data, then a fresh import)"* — and describes
Level 2 as an *"informational top-up"* (`docs/SPEC.md:261`); `processing-api.md:163-166` says a
correction *"is replaced only by RESET + LOAD … never by appending again"* and `:238-239` repeats it as
*"the only replacement path after a correction"*. **Neither document assigns a correction a level.**

"A dimension" is ambiguous, and the two readings divide the finding:

- **Base-dimension reading.** S6B (advertiser) is Level 2, exactly as the register says. Its *level* is
  right; the register's *routing* sentence does not match shipped behaviour — nothing routes the user to
  RESET + LOAD, and the batch publishes and adds.
- **Any-dimension reading.** S6A (duration is a segment field) is Level 3, which the register does not
  contemplate at all: a *correction* raises the same confirmation as a genuine top-up, for a reason the
  register never describes.

So the register is defective under both readings, but not in the same way, and it is not "the opposite"
of the code. The conflict is real, needs an owner, and is recorded undecided as **O1** in §6.2.

### 5.10 Scenario 7 — confirmed Level 3 APPEND containing identical or partially overlapping data

Two attempts were made, because the first one exposed the defect in §5.7.1:

**7a — one real archive file (`data_table_20261210-123821_11.csv.gz`, 38,781 facts) re-uploaded**

| Field | Value |
|-------|-------|
| Batch | `9bd2cff4-501b-4d09-a53e-5470635f25f4` |
| Report, generation 1 | `key_overlap`, incoming 27,559 / matching 27,559 / new 0 / identical 23,840, digest `5c82095d…` |
| Report, generation 2 (same file, same store) | incoming 27,559 / matching 27,559 / new 0 / identical **23,794** (−46), digest `04001929…` |
| After `Append anyway` | generation 2 returned to `AWAITING_CONFIRMATION`; the batch did not publish |
| Stored state | unchanged (677,444 rows, revision 8) |
| Independent expectation | file 11 as a source: 44,533 rows, 38,781 eligible, sums `RtgPerSum` 36,600.6963101577 / `StandRtgPerSum` 21,984.1650439371 / `SalesRtgPerSum` 27,016.3580881139 / `StandSalesRtgPerSum` 16,346.9125535369, observations 38,781 each (`.ai/tmp/364/expectations.json`, `per_file["…_11.csv.gz"]`). The *aggregate-row* expectation (27,559 incoming keys) is **`not captured`**: `expect.py` emits key counts only for the full eleven-file set, not per file |

This is a second instance of §5.7.1: even a single 44,533-row file produces a report that is not stable
between preparations, so the confirmation is refused. It is strong evidence that the defect is not an
eleven-file edge case.

**7b — one real fact whose six segment keys each have exactly one fact (`s7-identical-fact.csv`)**

The row (2024-01-15, `RtgPerSum` 0.59618622, PRESIDENT) was chosen by scanning the archive for a fact
whose six segment-graph keys are each backed by exactly one source row. A single-fact key's stored
document is its own value with no float summation, so its report is stable.

| Field | Value |
|-------|-------|
| Batch | `449baa7e-e4d6-4b17-839d-a9ed9a9f154f` |
| Status sequence | `queued` → `awaiting_confirmation` → `queued` → `completed` |
| Report | `key_overlap`, incoming 6 / matching 6 / new 0 / **identical 6**, digest `505c1cae…` |
| Confirmation | one `Append anyway` with the digest; 202; generation 2 published |
| Revision / epoch | 8 → 9 / 1 → 1 |
| Stored increment | +1 fact in **all eight** graphs; rows unchanged. Four measures +0.596186220 / +0.298093110 / +0.757378629 / +0.378689315; observation counts +1 each; `pair1_joint` +1 (+0.596186220), `pair2_joint` +1 (+0.757378629) |
| Independent expectation | the source row (`.ai/tmp/364/inputs/s7-identical-fact.csv`, sha256 in §5.1): `0,59618622 / 0,29809311 / 0,757378629 / 0,378689315`, `QuantitySum` 3,0. The stored deltas equal the row's values exactly |
| Result | the identical fact is now stored twice; every graph's totals include it twice |

Scenario 7's shipped behaviour is therefore: identical data is detected, counted as identical, warned
about, and — on confirmation — **added**, exactly as the contract states. The gate is a real gate only
when the report happens to be stable (§5.7.1 is the counter-case).

### 5.11 Scenario 8 — RESET + LOAD as the reference control

Two API calls: `DELETE /api/v1/dashboards/{id}/data`, then a fresh full load of the eleven files.

| Field | Reset | Load |
|-------|-------|------|
| Batch / call | `DELETE …/data` | `2dd1d1fc-09f0-4222-8885-56bb9d0267c7`, generation 1 |
| Status sequence | 200, data status `empty` | `queued` → `preparing` → `completed` |
| Revision / epoch | 9 → 10 / 1 → **2** | 10 → 11 / 2 → 2 |
| Rows after | **0** (all eight graphs) | 677,349 |
| Overlap report | n/a | level `none`, no confirmation |
| Counts | n/a | source 1,044,533 / eligible 886,198 / excluded 158,335 / aggregate 677,349 |

Comparison with the baseline (§5.3), on all eight graphs and every measure:

| Quantity | Baseline | RESET + LOAD | Verdict |
|----------|----------|--------------|---------|
| Rows per graph | 35,832 / 55,272 / 41,823 / 43,986 / 65,496 / 129,216 / 269,892 / 35,832 | identical | exact replacement |
| `eligible_facts`, four observation counts, two pair joint counts | 886,198; 885,696 / 885,696 / 884,133 / 884,133; 885,696 / 884,133 | identical | exact |
| Four measure sums and two pair raw sums | — | differ by at most **5.3e-13 absolute** (relative ≈ 7e-16) | equal within tolerance; the residue is the same accumulation-order noise as §4/§5.7.1 |
| Integrity counters | 0 / 0 / 0 | 0 / 0 / 0 | clean |

RESET + LOAD is exact replacement in every count and within float noise on every value. It is the only
path that removes an earlier fact from the store. The reset also demonstrates the epoch contract: the
epoch moved 1 → 2, so every batch admitted before the reset is fenced by its frozen context (task 331 /
332 behaviour, observed here rather than re-tested).

**Read this table as a control, not as independent verification.** It is application-versus-application:
it proves that replacement happens — which is what RESET + LOAD means — and its independence is
transitive, through §5.3 = §4. The one genuinely independent element is §4's manifest-level computation,
not this comparison.

### 5.12 Concurrent publication

Two Level-1 batches (3 new facts each on disjoint brand-new dates, `cc-a.csv` and `cc-b.csv`) were
admitted and finalized back to back while the worker was **free**:

| Field | Batch A | Batch B |
|-------|---------|---------|
| Batch id | `83afe143-5389-4a08-8ff3-dfde7a9ad192` | `4b9b9ecd-58ad-4b63-baa9-93839ae8f12d` |
| Finalize | 202 | 202 |
| Status sequence | `queued` → `completed` (2.1 s) | `completed` on first poll |
| Overlap | `none` | `none` |
| Counts | 3 source / 3 eligible / 24 aggregate rows | same |
| Measured store increment (all 8 graphs) | see below | see below |
| Published revision | 12 | 13 |

Combined increment: rows +6, `eligible_facts` +6, four observation counts +6 each, `pair1_joint` +6,
`pair2_joint` +6, and four measures +5.351860262 / +5.351860262 / +11.662519926 / +11.662519926
(`evidence/snapshot-CC-pre.json` → `snapshot-CC-post.json`, base graph; the six facts are the three
rows of `cc-a.csv` plus the same three rows re-dated in `cc-b.csv`, whose four-measure sums per file are
2.675930131 / 2.675930131 / 5.831259963 / 5.831259963). Final store: revision 13, epoch 2, 677,397 rows =
677,349 + 6 facts × 8 graphs, integrity 0 / 0 / 0.

**What this arm does and does not show (corrected in revision 2).** It shows a **no-lost-update**
observation: two batches admitted back to back both published, both fact sets are present, revisions
advanced 12 and 13, and nothing double-added. It does **not** show lock fencing under contention. With one
free worker and a 2.1 s first publication, batch B's publication almost certainly began after A had
committed, so the per-dashboard publication lock was never contended and the capture contains no
interleaving to fence. Revision 1's sentence — "the second publication serialised behind the first" — is
withdrawn: the status sequence recorded for B (`completed` on first poll) is equally consistent with "B
started late". The fencing claim rests on task 331's tests (`tests/dashboard_packages/test_package_concurrency.py`),
not on this arm; the matrix cell in §5.14 says so.

### 5.13 Focused test suite, and one observation about the status surface

The task's `tests_to_run` selection was executed on the worktree test stack. The branch HEAD had
advanced to `1430394d` by another session by then, but `src/` and `tests/` are unchanged since
`4c6f2c6a` (§9.3), so the run is at the audited source:

```
tests/dashboard_packages/test_batch_publication.py
tests/dashboard_packages/test_batch_recovery.py
tests/dashboard_packages/test_batch_api.py
tests/dashboard_packages/test_batch_repository.py
tests/test_storage_manager.py
tests/test_storage_set_based_write.py
279 passed in 485.90s (0:08:05)
```

All 279 pass. They do not catch D1 because their fixtures aggregate a handful of facts per key, where
the float sums are exact and the report is stable; the defect needs a batch large enough for
accumulation order to vary. That is a coverage gap in the gate, not a failing test.

Observation (out of scope for a finding, relevant to tasks 349/350): **no batch ever showed
`publishing` in a status poll.** `publish_prepared` narrows the status to `PUBLISHING` inside the
publication transaction and the same transaction commits `COMPLETED`, so an outside reader never sees
the intermediate state. Every captured sequence jumps `preparing` → `completed` (or
`awaiting_confirmation`). This is why §5.3's sequence has no `publishing`.

### 5.14 Coverage matrix against acceptance criterion 1 (revision 2)

Acceptance criterion 1 asks for ten things per scenario. Revision 1 narrated most of them but left the
joint-pair counters, three of the four measure values and three independent expectations unstated, which
implied full coverage. This table states **every cell**: its value, `n/a` where the scenario cannot have
one by construction, or **`not captured`** with the reason. Values are increments between the recorded
pre/post snapshots (`evidence/snapshot-<label>-pre|post.json`), so each is re-derivable from a persisted
artefact.

Measure order in every cell: `RtgPerSum / StandRtgPerSum / SalesRtgPerSum / StandSalesRtgPerSum`.
Counters are stated as `eligible_facts`, then the four observation counts, then `pair1_joint` /
`pair2_joint` (with `pair1_raw` / `pair2_raw` where they move).

| # | Scenario | Status sequence | Rev / epoch | Notice or confirmation | Source counts | Measures | Coverage counters | Base–segment–G11 | Retry / concurrency | Independent expectation |
|---|---|---|---|---|---|---|---|---|---|---|
| B0 | baseline load (control, not a scenario) | `queued→preparing→completed` | 2→3 / 1 | `none` | 1,044,533 rows / 886,198 eligible / 677,349 aggregate rows | 968,711.471252570… and the other three sum totals, per §5.3 | 886,198; 885,696 / 885,696 / 884,133 / 884,133; pairs 885,696 / 884,133 | identical on all 8 | n/a | §4 manifest-level computation; counts exact, sums within 3.4e-8 |
| 1 | non-overlapping APPEND | `queued→preparing→completed` | 3→4 / 1 | `none` | 10 / 10 / 0; 80 rows | +4.880593769 / +3.898793145 / +7.963027328 / +6.981831851 | 886,198→886,208; obs +10 each; pairs +10 / +10; pair raw +4.880593769 / +7.963027328 | all 8 graphs +10 rows, +10 facts | n/a | **filled**: the four sums of the ten persisted input rows (`inputs.json`); equal to the stored deltas exactly |
| 2 | new facts, same keys | `queued→awaiting_confirmation→queued→completed` | 4→5 / 1 | Level 3, digest `488abf99…` | 1 / 1 / 0; 8 rows | +1.7184 / +1.7184 / +1.6363 / +1.6363 | facts +1; obs +1 each; pairs +1 / +1; pair raw +1.7184 / +1.6363 | all 8 graphs +0 rows, +1 fact | n/a | **filled**: the row's four values (`inputs.json`) |
| 3 | retry / replay of the same batch | `400 INVALID_TRANSITION` | 5 / 1 unchanged | n/a | unchanged | unchanged | unchanged | byte-identical graphs | **`not captured`** — worker redelivery for a live generation was not injected (no supported API); rests on task 330's tests | n/a |
| 4 | identical files as a new batch | three generations, all `awaiting_confirmation` | 8 / 1, never published | Level 3, three digests | 605,685 incoming segment rows, 605,685 matching | no increment — nothing was published | store unchanged (677,444 rows); facts / obs / pairs unchanged | `matching` and `incoming` constant across generations | n/a | §5.3 baseline (same eleven files): counts exact |
| 5 | L2 base collisions, no segment match | `queued→completed` | 5→6 / 1 | Level 2 notice, no decision | 1 / 1 / 0; 8 rows | +1.006212631 / +0.503106315 / +1.006212631 / +0.503106315 | facts +1; obs +1 each; pairs +1 / +1; pair raw +1.006212631 / +1.006212631 | base/G11 +0 rows; G05–G10 +1 row | n/a | four sums **filled** from the persisted row; key-level 31/32 · 63.453 **`not captured`** (A3) |
| 6a | segment-dimension correction | `queued→awaiting_confirmation→queued→completed` | 6→7 / 1 | Level 3, digest `7fab1466…` | 1 / 1 / 0; 8 rows | +0.036642461 / +0.018321230 / +0.072548649 / +0.036274325 | facts +1; obs +1 each; pairs +1 / +1 | G05 +1 row; base/G11 +0 | n/a | **filled in this revision**: the row's four values (`inputs.json`); key-level 50/51 · 39.58 **`not captured`** (A3) |
| 6b | base-dimension correction | `queued→completed` | 7→8 / 1 | Level 2 notice, no decision | 1 / 1 / 0; 8 rows | +0.217588354 / +0.108794177 / +0.172247837 / +0.086123919 | facts +1; obs +1 each; pairs +1 / +1 | +1 row in all 8 graphs | n/a | **filled in this revision**: the row's four values (`inputs.json`); key-level 42/43 · 34.71 **`not captured`** (A3) |
| 7a | one archive file re-uploaded | two generations, both `awaiting_confirmation` | 8 / 1, never published | two digests (`5c82095d…`, `04001929…`) | 27,559 incoming / 27,559 matching; identical 23,840 → 23,794 | no increment — nothing was published | store unchanged | n/a | n/a | **filled in this revision**: file 11 source counts and four sums (`expectations.json`); the 27,559 aggregate-row expectation **`not captured`** |
| 7b | single identical fact | `queued→awaiting_confirmation→queued→completed` | 8→9 / 1 | Level 3, 6/6 identical, `505c1cae…` | 1 / 1 / 0; 8 rows | +0.596186220 / +0.298093110 / +0.757378629 / +0.378689315 | facts +1; obs +1 each; pairs +1 / +1; pair raw +0.596186220 / +0.757378629 | all 8 +0 rows, +1 fact | n/a | **filled in this revision**: the source row (`inputs/s7-identical-fact.csv`) |
| 8 | RESET + LOAD control | reset `200` + `queued→preparing→completed` | 9→10→11 / 1→2 | n/a | 677,349 rows after | differ from baseline by ≤ 5.3e-13 | all counters exact | exact | n/a | §4 transitively — a **control**, not an independent verification |
| — | concurrency | `queued→completed` ×2 | 12, 13 / 2 | `none` | 3+3 facts; +48 rows | +5.351860262 / +5.351860262 / +11.662519926 / +11.662519926 | facts +6; obs +6 each; pairs +6 / +6 | all 8 | **`not captured`** — free worker, lock never contended; not fencing evidence (§5.12) | **filled**: the three cc rows per file (`inputs.json`) |

**Cells that remain `not captured`, with the reason**

1. **Per-key decomposition for S5, S6A and S6B** (31/32 · 63.453008968; 50/51 · 39.582516391;
   42/43 · 34.713854829 / 0.217588354). Live `psql` probes, output never written to a file, volume
   destroyed by `fullclean`. This is A3 in §6.5, and it is the one class of evidence that is genuinely
   lost rather than merely unstated.
2. **Worker redelivery for a live generation (S3).** No supported API can force one; the arm rests on
   task 330's `test_batch_recovery.py`.
3. **Aggregate-row expectation for a single archive file (S7a).** `expect.py` emits key counts for the
   full eleven-file set only, so 27,559 incoming keys is an application-side count with no independent
   counterpart.
4. **Lock contention (concurrency arm).** Both batches ran with a free worker; the arm cannot show
   interleaving and therefore cannot show fencing.
5. **A pure float-drift fraction for S4's non-identical rows.** S1/S2/S5/S6A/S6B had already changed
   ~24 segment keys and ~11 base keys before S4 ran, so 83,332 is drift plus a legitimate residue
   (§5.7.1).
6. **The intra-reduction cause of the drift.** Not isolated by measurement; hypothesis and excluded
   alternatives only (§4, §5.7.1).

---

## 6. Triage

Three buckets as the task requires. Every row names the register ruling or the missing ruling.

### 6.1 Confirmed defects

| Id | Defect | Evidence | Contradicts |
|----|--------|----------|-------------|
| **D1** | **A Level 3 confirmation is bound to a digest that the confirmation itself invalidates, for any batch whose keys aggregate more than one fact.** One causal chain, each link verified in code: `identical` is exact whole-document JSONB equality (`aggregated_data_repo.py:199-221`); the report digest is a pure hash over those counts (`ingestion_batch.py:890-899`); `confirm_load` always discards the prepared output and forces re-preparation (`ingestion_batch_repo.py:488-508 → 426-447`); the digest mismatch then re-pauses the batch (`ingestion_batch_worker.py:429-435`, a branch with no token, lease or preparation-version check). Three generations of one batch over an unchanged store gave `identical` 522,353 / 522,674 / 522,105 and three digests, none accepted; a single archive file behaved the same (23,840 → 23,794). **Scope:** a livelock for multi-fact-key batches; it **converges** for S7B (`identical` 6/6, published), S6A (`matching` 5, `identical` 0, published) and the shipped `test_moved_revision_forces_reconfirmation_without_adding_values`. **Cause:** the reduction is measurably not bit-reproducible (§4); the summation-order explanation is a hypothesis the campaign did not isolate (§5.7.1). | §5.7, §5.7.1, §5.7.2, §5.10 (7a), §4; `evidence/batch-S4.json`, `batch-S4-resume1.json`, `batch-S7.json`, `snapshot-B0-first-run.json` / `snapshot-B0-post.json` | Task 329 criterion "the Level 3 batch completing after one confirmation rather than being rejected"; task 337 pass criterion "the Level 3 batch reaches COMPLETED after one confirmation"; TRR-R4 "requires explicit confirmation" — a confirmation that is silently discarded is not one. Secondary: the publication-time refusal is a `202` with no `problem+json`, unlike the API-level stale path (SPEC 3.57: `400 INVALID_TRANSITION` with `details.current_report`), so the client cannot tell that a decision was declined. |
| **D2** | **The correction contract is stated three ways and shipped behaviour matches none of them fully.** Only TRR-R4 *classifies*: "a correction that changes a dimension is Level 2 and is routed to RESET + LOAD" (`decision-register.md:101`). SPEC 3.57 (`docs/SPEC.md:261`) and `processing-api.md:163-166,238-239` state a **replacement path** — "a correction is replaced only by RESET + LOAD" — and describe Level 2 as an informational top-up; neither assigns a correction a level. Shipped: a segment-dimension correction is **Level 3** (S6A, matching 5 / new 1), a base-dimension correction is **Level 2** and publishes (S6B, matching 0 / new 6). On the base-dimension reading of "a dimension" the register's **level** is right and its **routing** is wrong; on the broad reading the segment case reaches a level the register does not contemplate. | §5.9 both arms and its closing analysis; `managedBatchState.ts:773-774` for the copy actually shown; `evidence/batch-S6A.json`, `batch-S6B.json` | TRR-R4 consequence (the routing sentence); SPEC 3.57 and `processing-api.md` as user guidance; task 329's Level 2 informational-top-up copy. The undecidability itself is O1 |
| **D3** | **The Level 2 notice gives a user making a corrective upload no way to interpret the result.** Its text is *"The incoming dates overlap data that is already published; the values will be added."* — no mention of correction, replacement or RESET + LOAD, and no count of what matched. A base-dimension correction therefore publishes silently and duplicates the fact: **42 pre-existing facts plus the same fact a second time = 43 in the group, one fact duplicated**, under two advertiser buckets that both remain visible. The 42/43 split and the two per-key sums are **unreproducible** (live probes, volume destroyed — §6.5/A3); the persisted evidence is the row arithmetic: +1 row in every graph, nothing deleted, 677,436 → 677,444, and +0.217588354 in all eight graphs. | §5.9b; notice text at `managedBatchState.ts:773`; `evidence/snapshot-S5-post.json`, `snapshot-S6A-pre|post.json`, `snapshot-S6B-pre|post.json`, `snapshot-S4-post.json` | SPEC 3.57 and `processing-api.md`, which direct corrections to RESET + LOAD as user guidance; task 329's Level 2 "informational top-up" copy |
| **D4** | **Task 337 is administratively closed without evidence.** `status: done`, `validate_gate: pending`, `blockers[0].state: open`, and no captured status sequences, digests, payloads or value diffs. Plan 91 exit criterion 8 rests on it. | §3 row 337 and Q6 | Plan 91 exit criterion 8; `.\Makefile.ps1`/task-schema convention that `done` follows `validate_gate` |
| **D5** | **Task 328's plan-gate evidence is not in the repository.** No `EXPLAIN (ANALYZE, BUFFERS)` capture and no pre-registered wall-clock bound artefact exists; only the card text. The behaviour is otherwise proven by tests. | §3 row 328 | Task 328 criteria 5–6 |
| **D6** | **`identical` cannot identify an exact re-upload.** Byte-identical files report 86.2 % identical rows (522,353 / 605,685), and the fraction moves with preparation (S7a: 23,840 → 23,794 on one file). Any product behaviour built on "identical means the same upload" would be wrong. | §5.7, §5.10 (7a) | Not a stated requirement, but it is the only signal the report offers for exact replays; recorded because a remediation would otherwise assume it. **Same root cause as D1** — one exact-equality comparison of a float-bearing document used both as a replay signal and as digest input — and it should be fixed by the same remediation, not separately. |

**Which findings decide the verdict.** O1 (the correction contract) and D3 (the silent duplication on the
Level 2 path) decide it: neither can be settled without an owner ruling on what a correction *is*, and no
code change can make three conflicting texts authoritative. D1 is high severity — it sits on the only
duplication gate — but it is a **bounded code defect** with a bounded remediation (§7/A3), which is
`go-with-changes` material once O2 is ruled. D4 and D5 are process defects of the batch under review (they
do not change runtime behaviour, but they are why the defects above reached `main` unnoticed: the
independent gate that was supposed to catch them has no evidence and the detector's plan gate has no
artefact).

### 6.2 Owner decisions — a new or amended register row is needed

| Id | Decision | Why it cannot be decided here | Rows it touches |
|----|----------|-------------------------------|-----------------|
| **O1** | **The correction conflict named by the task — and it is a three-way conflict, not a two-way one.** Only TRR-R4 classifies: a dimension-changing correction is Level 2 and is "routed to RESET + LOAD". SPEC 3.57 and `processing-api.md` state a replacement path ("a correction is replaced only by RESET + LOAD") and describe Level 2 as an informational top-up, but never assign a correction a level. The shipped code classifies a segment-dimension correction Level 3 and a base-dimension correction Level 2, and routes neither. Because "a dimension" is undefined, even the register's own sentence is undecidable: read as a *base* dimension it is a correct level with a wrong routing sentence; read as *any* dimension, the segment case is a level the register does not contemplate. | The three statements cannot all be true, and the owner first has to say what "a dimension" means in TRR-R4. Adopting the documentation requires either enforcing routing (contradicting TRR-R4's rejection of extra confirmation for date-only overlap) or accepting additive corrections (contradicting "a correction is replaced only by RESET + LOAD"). Either choice is a register ruling, not a code fix. | TRR-R4 (consequence), SPEC 3.57, `processing-api.md`, `upload-ui.md` |
| **O2** | **What the confirmation binds to, given non-reproducible reports.** Options: digest only stable fields (level, dates, matching counts), make `identical` tolerant, keep prepared outputs valid across a confirmation, or CAS on `(generation, warning_revision)` alone. | The digest's stated purpose is "identify the exact report the user saw"; changing it changes that guarantee, and changing when a batch re-prepares changes recovery semantics owned by 330/331. | Task 329 contract; task 330/331 recovery design |
| **O3** | **Whether an exact re-upload should be detected and warned about.** Reliable identity is available only at file level today (member sha256, not stored). Requires storing member digests and comparing with prior publications; catches exact replays, not re-exports, partial overlaps or corrections. | It adds storage and a new warning class; no register row covers it. | New row (appendendum to TRR-R4) |
| **O4** | **Whether a base-key collision should raise Level 2 to a confirmation.** It would catch base-dimension corrections and base-key top-ups, at the cost of confirming legitimate segment top-ups like S5. | TRR-R4 explicitly rejected "date-only overlap confirmation" as over-warning; extending the trigger reopens that trade-off. | TRR-R4 |
| **O5** | **Whether ADDITIVE APPEND should ever be idempotent across batches.** Task 330 records that it is not, by design. | It is a contract and storage change (fact identity), explicitly out of scope for 330. | TRR-R4; task 330 out-of-scope |
| **O6** | **Whether the stored additive primitives must be bit-reproducible.** If yes, D1's cause must be fixed at the reduction; if no, every exact-equality consumer (the digest, `identical`) must stop relying on it. | It is a data-contract guarantee question (tolerance vs exactness) that the register does not answer. | New row; ADR-007 territory |

The conflict the task names is **O1**, recorded above **without deciding it**.

### 6.3 Limitations already ruled by the register

These are not defects; each is an announced consequence of TRR-R4 / TRR-R5 (and the task that scoped
it). They remain true after this campaign and are the reason several observations are *not* triaged as
defects.

| Limitation | Ruling / source | Campaign observation |
|------------|-----------------|----------------------|
| APPEND adds into an existing key; a key match is a risk signal, never proof of duplication | TRR-R4; plan 91 §3; task 328 | S2, S5, S6A, S7B all add; the identical facts in S7B double |
| A Level 2 date overlap publishes with a notice and no confirmation | TRR-R4 (rejected date-only confirmation as over-warning); task 329 | S5: published without a decision |
| Cross-batch idempotency does not exist; same-batch replay cannot double-add | Task 330 out_of_scope; tasks 330/331 | S3: replay refused 400; S4/S7/S7B: a new batch of the same data is a new addition |
| No deduplication is performed; `identical` is a report count only | TRR-R4; task 328 | No code path removes or merges rows; S7B proves the add |
| Legacy/generic APPEND still replaces by key | TRR-R5 | Not touched by this campaign (managed path only) |
| Base and G11 keys serve only the date step | Task 328; TRR-R4 | S5: a base-key collision is Level 2 and adds into base and G11 |
| Replacement is RESET + LOAD | TRR-R4; task 332 | S8 (§5.11): exact replacement |
| Corrections are *stated* to use RESET + LOAD | TRR-R4 (consequence) | Works as a user instruction, but the classification claim is D2 and the routing is absent |

### 6.4 Aggregate-key equality is not fact identity (criterion 5)

Everything this report calls "matching", "new" or "identical" is a statement about **stored aggregate
rows**. The store enforces one row per `(dashboard_id, graph_id, dims)` through
`uq_aggregated_data_dashboard_graph_dims`, and the detector joins incoming aggregate keys to that
index (`aggregated_data_repo.py:189-220`). A match therefore means exactly one thing: *this incoming
aggregate row would land on an existing aggregate row of the same graph*. It does **not** mean the
source facts behind the two rows are the same facts.

The campaign contains four cases that make the distinction concrete:

| Case | Aggregate-key observation | What is true of the facts |
|------|---------------------------|---------------------------|
| S2 (same key, values +1.5) | matching 6/6, identical 0/6 | **Unknown.** It could be a new fact whose measure happens to share the key, or the same fact re-sent with a corrected value. The store cannot tell these apart, and neither can the detector. |
| S4 (byte-identical files) | matching, mostly identical | Same facts: the eleven archives are byte-identical (same sha256) and the archive itself has zero duplicate rows, so the second upload re-sends exactly the same 886,198 facts. Here file-level hash equality *is* reliable fact identity. |
| S5 (base collision, new segments) | base/G11 match; six segment keys new | **Different facts**: one new fact that differs in every segment attribute shares only the base key. |
| S6b (corrected advertiser) | no key match at all (new base and segment keys) | **The same fact**, now counted twice, because the corrected key is new while the original row remains. A key-based detector is blind to exactly this duplication. |

Two conclusions follow and constrain every recommendation in §7:

1. **A key match is a risk signal, and a non-match is not evidence of newness.** The matched-key case
   can be a legitimate top-up (the owner's stated reason for not confirming date-only overlaps), and
   the unmatched case can be a correction that silently doubles. The detector cannot separate them
   because the information needed—per-fact identity—is not stored.
2. **Any deduplication proposal must state its fact-identity prerequisite.** Such a proposal needs:
   (a) an identity for a fact that survives transport and re-export (a digest over the declared source
   columns, or a declared natural key); (b) a durable place to record it (a per-fact table, or
   per-publication source digests); (c) a rule that distinguishes "same identity, same values" (a
   replay) from "same identity, changed values" (a correction that should replace); (d) retention and
   cleanup for whatever is recorded. Without (a)–(c), "dedupe" would be guessing which aggregate rows
   to subtract, which is worse than adding.

One weaker but honest identity **is** computable from what the system already receives: the sha256 of
each uploaded member. Comparing an admitted batch's member digests with the digests of the members of
previous published batches would identify an exact re-upload (S4) with certainty, because the bytes are
equal. It would not catch a re-export that changes bytes but not facts, a partial file overlap, or any
correction. It is a file identity, not a fact identity, and must be labelled as such. It is also not
free: `ingestion_batch_members` stores only the filename, staging reference and byte counts
(`src/mkobi/db/models/ingestion_batch.py:123-150`), so a digest column (or an equivalent record) would
have to be added and retained.

---

### 6.5 Evidence limits — A3, the reproducibility gap

Two properties a reader might otherwise assume are present, and that revision 1 did not disclose. Both are
recorded here under the label **A3** because the validation asked for an explicit item; it is an *evidence
limit*, not the remediation option A3 of §7 (which is the fix this gap argues for — the numbering
collision is deliberate and is called out here so nobody conflates the two).

**A3 — the per-key figures are unreproducible.** `31/32 · 63.453008968` (S5), `50/51 · 39.582516391`
(S6A) and `42/43 · 34.713854829 · 0.217588354` (S6B) were read from `aggregated_data` by live `psql`
probes (`probe_keys.py`, `probe_corrected.py`, `probe_s6b.py`). Their output was printed to a console and
never written to a file, and the postgres volume that held the rows was deleted by `fullclean --yes`
(§9.2). **None of those numbers appears anywhere in `.ai/tmp/364/evidence/`.** They are therefore
observations that *cannot be re-derived by anyone*, including the reviewer who has to accept this report —
not measurements that stand forever. The same applies to the derived "before" values (31 / 62.446796337,
50 / 39.545873930) and to the G05 bucket facts-and-sums detail in §5.8 and §5.9a.

What *does* survive is enough to carry the findings without them:

- every stored snapshot (per-graph rows, four measure sums, four observation counts, both pair counters,
  revision, epoch, integrity counters) — so every increment in §5.14 is re-derivable by subtraction;
- every persisted overlap report (level, per-graph `incoming/matching/new/identical`, digest);
- the row-level arithmetic of the duplication: S6B adds one row to each of eight graphs and deletes
  nothing, so the store grows 677,436 → 677,444 with `eligible_facts` +1 in every graph;
- every synthetic input file with its sha256 (`inputs/`, `inputs.json`), so each row's four measures and
  each scenario's expected increment are independently recomputable;
- the manifest-level archive computation (`expectations.json`, §4).

The remedy is mechanical and needs no stack: extend `.ai/tmp/364/expect.py` to emit per-key counts and
sums for the probed keys straight from the archives — integer fact counts will match exactly and sums to
~1e-9, which is the tolerance §4 already uses. Until that is run, D3's fact-level numbers remain
**asserted**, and any acceptance review should treat them that way.

**The campaign is replayable as a procedure, not reproducibly.** §9.4 reproduces the steps and every
input is hashed, so a future auditor can re-run the campaign and re-confirm the defects. They cannot
reproduce the quoted numbers: a replay will produce different `identical` counts, different digests and
different last decimals, and D1 is precisely the reason. That asymmetry is itself the strongest argument
for §7/A3a and A3d.

---

## 7. Alternatives and their trade-offs

Each option names whether it needs fact identity (or any identity at all), and what an owner would have
to decide. None of them was implemented; no task file was authored.

| Option | What it changes | Protects against | Identity prerequisite | Trade-offs / owner decision |
|--------|-----------------|-------------------|-----------------------|------------------------------|
| **A1 — document the shipped classification and correct the Level 2 copy** | TRR-R4 consequence, SPEC 3.57, `processing-api.md`, and the client notice text | Wrong user expectation only | None | Cheapest; changes no server behaviour. Requires the owner to accept that a Level 2 correction adds, and that the routing to RESET + LOAD is an instruction, not a mechanism. Does not protect S6B. |
| **A2 — make a base-key collision require confirmation** | `detect_append_overlap` trigger and the report levels | S6B (silent base-dimension correction) and base-key top-ups | None (storage keys) | Over-warns every legitimate segment top-up that shares a base key (S5), which TRR-R4 explicitly refused. Needs an owner decision (O4). |
| **A3 — stabilise the confirmation binding** | a) digest over stable fields; b) tolerance-based `identical`; c) keep prepared outputs valid across a confirmation; d) deterministic summation | D1: the gate stops refusing confirmations for batches whose keys aggregate several facts (S4, S7a) | None | A3a/A3c change what the confirmation *means* (contract/recovery semantics, owner decision O2); A3b adds comparison cost; A3d is the deepest and touches aggregation, which this task may not change. **Without one of these, the Level 3 path is not live for any batch whose keys aggregate more than one fact**, so no other protection on that path can be exercised there. |
| **A4 — exact replay warning from member digests** | store a sha256 per admitted member; compare a batch's member set with previous published batches; raise a distinct warning | Exact byte-identical re-uploads (S4) with certainty | File identity only (not fact identity) | Needs a schema addition and a retention decision; misses re-exports, partial overlaps, corrections; a new warning class needs a register row (O3). |
| **A5 — fact identity and replace-by-identity** | carry a per-fact digest (or declared natural key) from CSV to storage; replace or count distinct facts | Corrections, exact replays, partial overlaps — the general problem | **Required**: (a) a fact identity that survives transport and re-export, (b) a durable store for it, (c) a rule separating replay from correction, (d) retention | Large ingestion and storage change; changes the additive contract; belongs to the mergeable-state design (ADR-007 / task 338), not to a fix of this path. |
| **A6 — refuse an APPEND whose rows all match** | refusal path | S4 | None | Rejected outright: it contradicts the ruling that duplication never permanently blocks, and would make a legitimate re-import impossible. Recorded only to be dismissed. |

**Recommended order, if the owner wants the path made safe.** A3 first, because until the confirmation
binding is stable the Level 3 path cannot be exercised at all on a batch whose keys aggregate more than
one fact — the two other duplicate batches in this campaign (S4, S7a) never published; then the semantic
decision (A1 or A2, per O1/O4); then A4 only if an exact-replay signal is wanted before fact identity
exists; A5 only inside the mergeable-state design.

**Follow-up implementation tasks described but not created** (by the task's rule and the workspace rule
that a research task authors no task file):

1. *Restore the Level 3 confirmation's liveness* — implement the owner-approved A3 option, with a test
   that two preparations of the same batch yield the same digest, and a replay of the S4 campaign
   (eleven files, second upload) that publishes on one confirmation.
2. *Correct the correction contract* — amend TRR-R4's consequence and SPEC v3.57 / `processing-api.md`
   to the classification the detector actually produces, and add the RESET + LOAD sentence to the
   Level 2 notice (or adopt A2 by ruling).
3. *(Optional) exact-replay warning* — store and compare member digests (A4), with a register row (O3).
4. *(Optional) fact identity* — only under ADR-007 / task 338, with the four prerequisites in §6.4.

---

## 8. Verdict

**`no-go`.** The managed APPEND contract cannot be made safe without a contract change that requires an
owner decision, and one of those decisions is a question about *what a correction is*, not a bug to fix.
The verdict rests on O1 and on the silent duplication in item 2. It does **not** rest on the Level 3
gate's behaviour.

The evidence that settles it:

1. **The correction contract is unresolved and can only be settled by the owner (O1, D2).** Three texts
   describe a dimension-changing correction and no two agree. TRR-R4 alone classifies it — Level 2,
   "routed to RESET + LOAD" (`decision-register.md:101`). SPEC 3.57 and `processing-api.md` state RESET +
   LOAD as the replacement path and describe Level 2 as an informational top-up, without classifying a
   correction. The shipped code makes a segment-dimension correction Level 3 (a confirmation) and a
   base-dimension correction Level 2 (a notice, then an addition). The register's sentence is undecidable
   as written, because "a dimension" is undefined: on the base-dimension reading its *level* is right and
   its *routing* is wrong; on the broad reading the segment case is unclassified. No code change can make
   three conflicting texts authoritative.
2. **The Level 2 path silently duplicates a corrected fact (D3).** A correction that changes a base
   dimension publishes with a notice that mentions neither correction nor replacement nor RESET + LOAD,
   and the additive merge stores the corrected fact beside the original: 42 pre-existing facts plus the
   same fact a second time — 43 facts in the group, **one fact duplicated** — one row added in every
   graph, nothing deleted. The gate cannot catch it: the corrected key is new, so there is no key match to
   warn about. The fact-level split is unreproducible after teardown (A3, §6.5); the row-level and
   measure-level arithmetic of the duplication is persisted.
3. **The Level 3 confirmation is not live for batches whose keys aggregate more than one fact (D1) — a
   bounded code defect, and on its own `go-with-changes` material.** `identical` is exact whole-document
   JSONB equality, the confirmation digest hashes those counts, and `confirm_load` always destroys the
   prepared output and forces re-preparation — so the digest can move between the run the user saw and the
   run that validates, and `publish_prepared` discards the decision. Three generations of a byte-identical
   re-upload over an unchanged store produced three digests and no publication; a single file did the
   same. This contradicts the promise that no level is a permanent block (task 329; task 337 pass
   criterion) and leaves Reset + Load as the working path. **But it converges** for single-fact-key
   batches: S7B published on one confirmation, S6A published on one confirmation, and the shipped
   `test_moved_revision_forces_reconfirmation_without_adding_values` exercises the same path. The
   mechanism is one chain across three code sites, and the internal cause of the last-decimal drift is a
   hypothesis (§5.7.1), not a measurement. A ruling on O2 plus A3a (digest over stable fields) or A3c
   (do not discard the validated preparation) makes this gate live without touching storage, the merge or
   the level contract.
4. **What is right and should be kept:** the additive arithmetic is exact within tolerance, the merge is
   atomic, same-batch replay is refused, RESET + LOAD replaces exactly, and the Level 3 gate is *safe* —
   it refused to add anything in every attempt that was not confirmed (S4: three generations; S7a: two),
   and it turned the S7B addition into an explicit, informed decision. Its defect is **liveness**, not
   safety, and the correction-semantics defects are separate again. Nothing here faults the storage
   arithmetic or the atomicity.

`go-with-changes` was considered and is the right shape for item 3, but it cannot be adopted today. It
requires *one* named remediation with stated prerequisites, and the candidate set does not contain one
that can be named without the owner: A3 splits into four sub-options with materially different
contractual meanings (a digest over stable fields and a retained preparation change what a confirmation
*binds to*; a tolerant `identical` changes what it *compares*; a deterministic reduction changes what the
store *guarantees*), and A1 versus A2 is exactly the O1 question. So the same evidence would support
`go-with-changes` **iff** the owner rules O1 (adopt A1: document the shipped classification and add the
RESET + LOAD sentence to the Level 2 notice) and O2 (choose the confirmation binding). Until then criterion
7's `no-go` condition is met: the contract cannot be made safe without a contract change that requires an
owner decision.

**Scope confirmations required by the task:**

- `git status` shows only this report (see §9.3).
- The disposable dashboard `43cd8752-9a86-4c9b-b420-7412466aadfe` was created for this campaign and torn
  down with its stack; no production dataset and no user's dashboard was read or written (§1.2, §9.2).
- No source, test, documentation, decision-register, roadmap or task file was modified; no task was
  authored; no production data was repaired.

---

## 9. Evidence, teardown and repository state

### 9.1 Evidence index

Everything needed to replay the campaign is in the git-ignored scratch directory `.ai/tmp/364/` (the
report is the only tracked artefact):

| Artefact | Contents |
|----------|----------|
| `expect.py`, `expectations.json` | the independent manifest-level computation (§4): per-file sha256, rows, eligible rows, sums, observed counts, date ranges, key counts, duplicate-row check |
| `make_inputs.py`, `inputs.json`, `inputs/` | the synthetic scenario files and their hashes; each is a copy of a real archived row with the named fields changed |
| `find_single_fact.py` | the scan that found the single-fact row used in S7B |
| `drive.py`, `probe*.py`, `summarize.py` | the API + psql driver and the inspection helpers. **The `probe*.py` scripts write nothing**: their output went to the console and is lost — this is the A3 gap in §6.5 |
| `evidence/batch-<label>.json` | for every batch: dashboard id, batch id, generation, input manifest with hashes, create request/response, every member upload result, finalize response, deduplicated status sequence with elapsed seconds, the persisted overlap report (level, counts, digest, `confirmation_required`), `result.counts`, and the pre/post stored snapshots |
| `evidence/snapshot-<label>.json` | the stored snapshot (per-graph rows, four sums, `eligible_facts`, four observed counts, two pair joint/sum, revision, epoch, status, three integrity counters) |
| `evidence/replay-S2.json` | the same-batch replay refusal and the before/after state |
| `evidence/clear-*.json` | the reset responses and before/after state |
| `evidence/concurrent-CC.json` | the two-batch concurrency arm |
| `evidence/provision.json` | the package apply that created the dashboard |

Two batches were left in `AWAITING_CONFIRMATION` by design when their confirmation loop could not
converge (`02a6f9d0…`, `9bd2cff4…`); they held no published data.

### 9.2 Teardown

The campaign used one disposable dashboard on this worktree's isolated stack. Teardown was
`.\Makefile.ps1 fullclean --yes`, which removed **all** containers, networks and volumes of the two
projects this checkout owns:

- dev project `mkobi-playful-tiger-6afbe07a`: app, rq-worker, frontend, db, redis and the migrate
  container removed; volumes `postgres19_data`, `app_data`, `redis8_data`, `frontend_vite_cache`
  removed; network removed. The postgres volume held the disposable dashboard's `aggregated_data`,
  `ingestion_batches` and `dashboards` rows, so no campaign data survives.
- test project `mkobi-test-playful-tiger-6afbe07a`: test-db and test-redis removed with their volumes
  and network (the stack used for the focused test run; recreated on demand by `test-up`).

The main checkout's compose project `mkobi` (the developer's own stack, which contains the Theiss
dashboard a user depends on) was **not** started, stopped, queried, backed up or modified. It appeared
only in `docker compose ls`, which prints project names and states, before this campaign's stack was
created; nothing in it was read or written. No production dataset, dashboard or backup path was
touched.

### 9.3 Repository state

```
$ git status --short --untracked-files=all
?? .ai/research/364-managed-append-duplicate-detection-and-correction-semantics.md
$ git diff --stat
(empty)
```

Only the research report is added. No source, test, documentation, decision-register, roadmap or task
file is modified, and no task file was authored.

The revision-2 corrections described in the note at the top of this report were made by editing **this
file only**: no source, test, documentation, decision-register, roadmap or task file was touched, and no
campaign artefact under `.ai/tmp/364/` was created or rewritten (they were re-read). The `git status`
block above records the state at the end of the campaign; it is not re-asserted for revision 2, because
another session has been working in this worktree (see the paragraph below).

The branch moved during the campaign because another session committed TRR-02 work to it:
`20804946` (tasks/roadmap) and `1430394d` (research 342), from base `4c6f2c6a` to
`1430394df0885e5298a30c9309333699b4b9c174`. `git diff 4c6f2c6a..HEAD` touches only `.ai/` material, the
TRR-R7 register row, and two one-line TRR-02 documentation edits (`docs/ROADMAP.md`,
`docs/02-dashboards/dashboards-managed-query-api.md`); **no audited file changed** — `src/`, `tests/`,
`docs/SPEC.md`, `docs/03-processing/processing-api.md` and the TRR-R4/R5 rows are identical to the
revision read in §2, so every code citation in this report is valid at HEAD.

### 9.4 Replay recipe

1. `.\Makefile.ps1 up` with `MANAGED_BATCH__MAX_MEMBER_EXPANDED_BYTES=268435456`,
   `MANAGED_BATCH__MAX_TOTAL_EXPANDED_BYTES=5368709120`,
   `MANAGED_BATCH__MAX_INTERMEDIATE_BYTES=2147483648`,
   `MANAGED_BATCH__MAX_AGGREGATE_ROWS=20000000`, `MANAGED_BATCH__JOB_TIMEOUT_SECONDS=2400`,
   `MANAGED_BATCH__ADMISSION_TIMEOUT_SECONDS=600` (and the worker memory/CPU values) exported in the
   invoking shell; `.env` untouched.
2. `python .ai/tmp/364/expect.py` for the independent expectations.
3. `python .ai/tmp/364/make_inputs.py` and `python .ai/tmp/364/find_single_fact.py` for the synthetic
   inputs (hashes must match §5.1).
4. `python .ai/tmp/364/drive.py provision "<name>"`, then `batch` / `resume` / `replay` / `clear` /
   `concurrent` as listed in §5; each writes `evidence/<label>.json`.
5. `.\Makefile.ps1 test-select …` for the focused suite (§5.13), then `.\Makefile.ps1 fullclean --yes`.
