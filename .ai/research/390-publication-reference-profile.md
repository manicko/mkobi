# 390 — Publication reference profile: a fresh publication and an APPEND at corpus scale

- **Task:** `390` (research). **Milestone:** `PERF-02`. **Depends on:** `389` (restores the corpus-scale APPEND).
- **Record name:** the task file's `files` entry calls this record `390-publication-reference-profile.md`; the dispatch names it `390-publication-profile.md`, which is this file.
- **Revision:** source tree `081309ed` for both arms; temporary instrumentation in three source files, reverted before delivery (§8).
- **What this is:** one reference profile of the two publication paths on the recorded eleven-member corpus, under the accepted policy and container envelope: a **fresh** publication (arm A) and an **APPEND of the same corpus onto the dashboard arm A produced** (arm B). It measures the environment as a duty cycle, the staging decode-versus-construction split, the append path's per-row cost and the untimed publication remainder. **It ships nothing and licenses nothing.**
- **Evidence labels:** **[M]** measured in this run set; **[D]** derived by arithmetic, operands shown; **[C]** read from source or from a record cited by path; **[U]** not measurable with these boundaries.

## 0. The profile in one page

1. **Both paths are profiled on the same corpus, policy and envelope** (§3, §4). Fresh: `store_ms` **243,569.8**, publication window (finalizing→finished, DB clock) **246,897.3**, `preparation` 31,553.9, `options_ms` 3,237.9, `overlap_ms` 6.3, T1 **290.908 s**, finalize→terminal wall 292.271 s, peak RSS **348.1 MiB**. APPEND: `store_ms` **490,983.5**, window **684,515.1**, `options_ms` 869.5, `overlap_ms` **192,437.1**, T1 **957.358 s**, wall 956.107 s, peak RSS **468.9 MiB**; revision 2, 677,349 rows, and **every additive leaf exactly doubled per key** against arm A's own values (677,349 keys, 0 mismatches, 0 one-sided).
2. **The staging split is measured directly and the 14–28 % estimate is confirmed** (§5). Polars decode is **2.2–4.6 %** of the staging span and Python record construction **95.4–97.8 %**; the 70 %-decode falsifier does not fire. Construction is **133.7 µs/row** on arm A (90.5 s for 677,349 rows), and staging + construction is **38.5 %** of arm A's `store_ms`, against the split `386` recorded at 37.30 %.
3. **The append path's per-row cost is 2.016× the fresh path's, and it is decomposed** (§6): the stored-row probe is **89,549.8 ms (132.2 µs/row)** and the merge is **168,269.0 ms (248.4 µs/row)**; together they are **104.2 %** of the 247,413.7 ms excess, while the in-place update's `execute` premium is only **+2,351.3 ms (0.95 %)**, the document build and the additive check are slightly *cheaper* on the append, and staging is 7,308.5 ms cheaper. Nothing is assigned by guess.
4. **The untimed publication remainder is small, not large** (§7): `publication_ms − store_ms − options_ms − overlap_ms` is **83.4 ms** on arm A (0.034 % of the window) and **225.0 ms** on arm B (0.033 %). The single commit is **26.8 / 24.5 ms** and `complete_publication`'s CAS **20.3 / 18.8 ms**. `386`'s "~76 s wall gap" is not an untimed publication cost: it is preparation plus queue and settle (§7.4).
5. **The host is not quiet, and the profile says so** (§2): the two brackets lose **26.80 %** and **32.96 %** of wall time to bursts against an identical 2.699/2.700 s floor; their means disagree by **9.25 %**. Every arm figure is reported as measured (the value of record) with a derived duty-cycle-corrected figure beside it (§2.4).
6. **Nothing ships** (§8): the three instrumented files are reverted, `git diff --quiet -- src tests` exits 0, `git status --porcelain -- src tests` is empty, and the delivery's changed paths are this record, the task file and `.ai/tmp/390/`.
7. **The profile licenses nothing** (§9). It admits and refuses later work as tabulated there, corrects three inherited figures, and is the reference `388` must measure the index block against, naming the path.

## 1. Environment manifest

| Item | Recorded value |
|---|---|
| Revision | `081309ed`; both arms ran on the **instrumented image** `sha256:52584a005bd8…`; the stack was restored to the **delivered image** `sha256:96c2e04e…` after the runs |
| Host | same host as `386`/`389`: AMD Ryzen 7 250, 16 logical CPUs, 15,645 MiB RAM |
| Worker cgroup | `NanoCpus=500000000` (0.5 CPU), `Memory=536870912` (512 MiB), `MemorySwap=1073741824` |
| db cgroup | `NanoCpus=1000000000`, `Memory=1073741824` |
| PostgreSQL | 19.0; `shared_buffers=128MB`, `work_mem=4MB`, `effective_cache_size=4GB`, `jit=off`, `max_connections=100`, `log_min_duration_statement=-1` (statement logging off) |
| Corpus | 11 `.csv.gz`, 34,220,706 compressed bytes; all **11** files match `386`'s recorded sha256 manifest (`.ai/tmp/386/d0-corpus-sha256.txt`), 0 mismatches |
| Accepted policy | `max_aggregate_rows` 1,400,000; `max_intermediate_bytes` 134,217,728; `max_total_expanded_bytes` 536,870,912; `max_member_expanded_bytes` 104,857,600; `execution_duration_seconds` 3,600; compressed budgets 536,870,912 / 104,857,600 |
| Instrument | `386`'s frozen instrument **plus** the task's temporary in-process split loggers: the shipped `managed_batch_stage` events, the shipped per-flush `Upserted N aggregates` line, one RSS sampler (`docker stats --no-stream`, 3 s), PostgreSQL statement logging off, no WMI monitor, no per-flush timers — and, declared, three temporary loggers (`write_split` per flush, `staging_split` per generator, `publication_split` once per publication; §5–§7) plus the `389` DEBUG renewal line. Both arms shared the instrument; the logger overhead is microseconds per flush and is **not** corrected for |
| Fresh-dashboard rule | arm A published onto a fresh disposable dashboard after a verified-empty reset (`count=0`, 81,920 B, largest index 16,384 B, `n_dead_tup=0`); arm B published onto **that same dashboard**, no reset between |
| Quiescence | no other timed run, suite or sampler during the arms or the brackets; the only background process was the single RSS sampler |

## 2. The duty cycle (P3)

### 2.1 Method

One long, uninstrumented run of a fixed workload in the worker container at its declared cgroup, **before** the arms (bracket 1) and **after** them (bracket 2): the same fixed workload the `386` window used (a 200-key `json.dumps` loop × 20,000 plus a fixed integer loop × 28,000,000), repeated back to back for 600 s, each repetition timed in-process and logged. The probe imports no `mkobi` code, so it measures available CPU, not the publication path. Why a minimum-of-three probe cannot answer this question is not re-argued here; `386` Phase E criterion E5 and `.ai/research/386-publication-window-protocol.md` §4a establish it.

A *burst* is a repetition whose duration exceeds **1.5 × the floor**; the lost fraction is `1 − floor / mean` (the share of wall time the bursts add), stated with the floor as its denominator.

### 2.2 The two brackets

| | bracket 1 (before the arms) | bracket 2 (after the arms) |
|---|---:|---:|
| repetitions / elapsed | 163 / 601.099 s | 149 / 600.236 s |
| floor (fastest) | **2.699 s** | **2.700 s** |
| median | 3.008 s | 3.594 s |
| mean | 3.687 s | 4.028 s |
| **lost to bursts, denominator = floor** | **26.80 %** | **32.96 %** |
| lost, denominator = median | 18.42 % | 10.77 % |
| correction factor `mean / floor` | **1.366** | **1.492** |
| bursts (> 1.5 × floor) | 57, mean **5.084 s**, **5.69 / min** | 59, mean **5.402 s**, **5.90 / min** |
| windows > 1.2 × floor | 44.2 % | 58.4 % |

**The brackets disagree.** The floor is identical (2.699 vs 2.700 s: the hardware's best); the mean moved **+9.25 %**, the median **+19.5 %**, and the lost fraction 26.80 → 32.96 % (+6.2 pp). The host is episodically stalled with a high interruption rate — the same character `386` §20 measured — and the window moved *between* the brackets. That disagreement is **the uncertainty of any correction drawn from them**: ±9.3 % on the mean, and it is carried beside every corrected figure below.

### 2.3 Measured and corrected, side by side

Every arm figure in §3 and §4 is **measured, uncorrected, and the value of record** (`PERF-R8`). A corrected value is derived beside it and labelled:

`corrected = measured ÷ f`, with `f` the bracket adjacent to that arm (arm A: bracket 1, `f = 1.366`; arm B: bracket 2, `f = 1.492`) and, for a single shared factor, `f = (1.366 + 1.492)/2 = 1.429`.

| figure [M] | measured | corrected, adjacent bracket [D] | corrected, shared factor [D] |
|---|---:|---:|---:|
| arm A `store_ms` | 243,569.8 ms | **178,308 ms** | **170,447 ms** |
| arm B `store_ms` | 490,983.5 ms | **329,076 ms** | **343,584 ms** |
| arm A T1 | 290.908 s | **212.96 s** | **203.58 s** |
| arm B T1 | 957.358 s | **641.66 s** | **669.95 s** |

The corrected numbers are **not** evidence that either path "really" takes that long: they remove exactly one figure — the burst loss the bracket measured — and they carry the bracket disagreement as their uncertainty. The bracket's 6.2 pp spread is **~9 % of the mean**, three orders of magnitude below the 2.016× ratio discussed in §6, so the *ratio* survives the correction; the *absolute* figures do not, and are not compared across the two arms without saying so.

### 2.4 How each comparison in this profile is corrected (or is not)

| comparison | correction applied |
|---|---|
| arm A vs arm B `store_ms` ratio (2.016×) | shared-factor correction leaves it at **2.016**; correcting each arm by its adjacent bracket gives **1.845** (329,076 / 178,308). Reported as **1.85–2.02**, and the internal decomposition in §6 explains the excess without relying on the cross-window ratio at all |
| the in-arm decompositions (P4, P5, P6) | **none**: both sides of each are inside one publication and one duty regime, so the duty cycle is common-mode; the figures are shares of that arm's own span |
| `store_ms` vs `386`'s window | **not comparable**: different windows (this bracket's floor is 2.70 s against `386`'s 2.63–2.69 s characterisation, but its lost fraction is 27–33 % against `386`'s 22.8 %). Only shares are carried across, never absolutes |

## 3. Arm A — the fresh publication (P1, P2 start)

One fresh disposable dashboard, a verified-empty table, the eleven members, one managed batch, one attempt.

| field | measured [M] | denominator / note |
|---|---:|---|
| dashboard | `48b80ed7-66c0-475d-93a6-26866fb7205b` | disposable; arm B's start |
| `preparation` (`preparation_completed.duration_ms`) | 31,553.9 ms | preparation stage only |
| publication window, finalizing→finished (DB clock) | **246,897.3 ms** | P6's denominator |
| `store_ms` | **243,569.8 ms** | inside the publication window |
| `options_ms` | 3,237.9 ms | inside the publication window |
| `overlap_ms` | **6.3 ms** | date probe only: a fresh dashboard has no date overlap, so the segment pass does not run |
| T1 (created→finished, DB clock) | **290.908 s** | batch lifetime |
| finalize→terminal wall | 292.271 s | harness measurement |
| peak worker RSS | **348.1 MiB** | one sampler at 3 s, 82 samples, against the 512 MiB ceiling |
| stored rows / graphs / revision | **677,349** / 8 / **1** | unique-key count |
| table state after | 1,061,634,048 B total, `n_dead_tup` 0 | one commit; `publication_committed` emitted once |

**The internal split of `store_ms` is not re-derived here.** `386` recorded it (`.ai/research/386-publication-architecture.md` §6.3; `.ai/research/386-publication-validation.md` §5.4(a)) and that record stands. What this task adds is §5's decode/construction split, §6's probe/update/merge split and §7's remainder — the three measurements `386` never took — plus the per-flush distribution below.

**Per-flush distribution** (89 flushes, 1,216–8,000 rows, from the temporary `write_split` logger; ms):

| phase | min | median | max |
|---|---:|---:|---:|
| additive check (`validate_additive_metrics` per row) | 65.6 | 220.3 | 693.8 |
| stored-row probe | 0.0 | 0.0 | 0.0 |
| merge | 0.0 | 0.0 | 0.0 |
| document build | 4.8 | 98.0 | 799.9 |
| `execute` (bind + client encode + server) | 59.6 | 785.4 | 1,702.0 |

Arm A's write-side totals over the 89 flushes: additive check 25,148.1 ms, probe 0.2, merge 0.0, build 14,253.8, `execute` 76,557.9 — **115,960.1 ms of the 243,569.8 `store_ms`**. The staging read (§5) is 93,845.2 ms; the two together leave **33,764.5 ms (13.9 %)** of `store_ms` in the store's own untimed part (chunk assembly in the worker between the read and the flush, the 89 lease renewals, the `graphs_empty_at_start` gate, buffering), which this profile does not separate further [U].

## 4. Arm B — the APPEND (P2)

The same eleven members published again onto **arm A's dashboard** (`48b80ed7…`, 677,349 rows at revision 1), no reset in between; two attempts, because the batch is a Level 3 overlap by construction.

| field | measured [M] | denominator / note |
|---|---:|---|
| attempts | 2 | attempt 1 warns and pauses; attempt 2 publishes |
| stop | **`AWAITING_CONFIRMATION`, `level: key_overlap`, digest `f91c9f97…`** | the batch returned generation, warning revision and digest |
| confirmation | `POST …/load` with that generation, warning revision and digest | accepted; publication resumed |
| `preparation` (attempt 1 / attempt 2) | 35,516.6 / 38,549.2 ms | both counted in the wall |
| publication window (attempt 2, finalizing→finished) | **684,515.1 ms** | P6's denominator |
| `store_ms` | **490,983.5 ms** | includes the stored-row probe and the merge |
| `options_ms` | 869.5 ms | |
| `overlap_ms` | **192,437.1 ms** | the segment pass on the confirmed attempt, with the `389` renewal inside it |
| T1 (created→finished) | **957.358 s** | two attempts |
| finalize→terminal wall | 956.107 s | |
| peak worker RSS | **468.9 MiB** | 228 samples, inside 512 MiB |
| terminal / revision / commits | **completed** / **2** (one increment) / one `publication_committed` | `389` criterion 1's shape, traversed |
| stored rows / graphs | **677,349** / 8 | the unique-key count, not doubled |
| table state after | 1,871,495,168 B, `n_dead_tup` **677,349** (pre-vacuum) | every row was updated in place |

**The doubling is against arm A's own per-key values.** A pre-append snapshot of arm A's stored identity and metrics (677,349 rows, ordered by graph name and `dims::text`) was compared with the post-append state under the stated rule — floats at twelve significant decimal digits, strings, nulls, keys and lists exact: **compared 677,349, mismatches 0, one-sided 0**, 8 graphs. Every measure value, observation count and joint count is exactly doubled.

**Substitute states that do not satisfy P2**, named so no later reader substitutes one: the `389` acceptance dashboard (a different run's state), `389`'s slice (80,688 rows), any dashboard built by another route, any dashboard whose revision is not arm A's 1, and a first publication onto an empty dashboard.

## 5. P4 — the staging decode-versus-construction split

### 5.1 Method

`iter_prepared_graph_chunks` was instrumented temporarily (`src/mkobi/data/processing/package_batch.py`, reverted in §8). For each part, the span is split at the generator's own boundary:

- **decode** = `time.perf_counter()` around `next(iterator)` where `iterator = CSVLoader.checked_batches(source, chunk_rows)` — the Polars scan/read, batch decode and the loader's per-batch validation, i.e. everything the lazy boundary materialises;
- **construction** = `time.perf_counter()` around the frame loop (`output.iter_slices(chunk_rows)` → `frame.iter_rows(named=True)` → `aggregate_record(...)` per row), which is where `_stored_coverage`, the coverage model and the record are built per row;
- the generator's `yield` sits **outside** both timers, so the consumer's time is never charged to either side.

The generator was labelled per call site (`store`, `overlap`), and each label logs its totals once the stream is exhausted.

### 5.2 The four determinations

| arm / label | decode | construction | rows | decode share | construction per row |
|---|---:|---:|---:|---:|---:|
| A, store | 3,300.5 ms | **90,544.7 ms** | 677,349 | **3.5 %** | 133.7 µs |
| B, overlap attempt 1 | 2,096.1 ms | 92,196.2 ms | 677,349 | **2.2 %** | 136.1 µs |
| B, overlap attempt 2 | 2,408.3 ms | 105,225.6 ms | 677,349 | **2.2 %** | 155.4 µs |
| B, store | 3,945.2 ms | 82,591.5 ms | 677,349 | **4.6 %** | 121.9 µs |

### 5.3 Verdict

**The 14–28 % record-construction estimate is CONFIRMED, and the 70 %-decode falsifier does not fire.** Construction is **95.4–97.8 %** of the staging span; decode is **2.2–4.6 %**. On arm A, construction alone is **37.2 %** of `store_ms` (90,544.7 / 243,569.8) and staging + construction is **38.5 %** — consistent with the 37.30 % `386` recorded at a different window. The estimate's *quantity* is a per-publication construction cost of ~90 s (133.7 µs/row), not a microbench ratio.

**What this admits and refuses:** a change that removes per-row Pydantic construction is admissible to price — the premise that construction dominates staging is now measured, not bridged. It does **not** price `L3`'s effect (what part of 90 s a replacement would actually remove), and it does not corroborate the `1.686` bridge as an estimator of *staging* — only the construction component lands in the bridged band (133.7 µs/row measured against 98–137 µs/row bridged from 58.2–81 µs/row × 1.686), so the bridge reproduces construction and says nothing about decode.

## 6. P5 — the append path's per-row cost against the fresh path's

### 6.1 The ratio, reproduced

`store_ms` per stored row: arm A **359.6 µs**, arm B **724.9 µs** — **2.016×**, reproducing the 1.96–2.14× `386` recorded at 80,688 rows (`.ai/research/386-publication-optimisation.md` §16). The duty-cycle-corrected ratio is 1.85–2.02 (§2.4); the decomposition below explains the excess without it.

### 6.2 The parts, separated by instrumentation

Temporary timers in `src/mkobi/data/storage/manager.py` (reverted, §8) split every flush: the additive check loop, `_existing_metrics_by_key`, the merge loop, the document build, and `await self.db.execute(...)`.

| phase | arm A (fresh) | arm B (append) | Δ (B − A) | share of Δ |
|---|---:|---:|---:|---:|
| stored-row probe (`_existing_metrics_by_key`) | 0.2 ms | **89,549.8 ms** (132.2 µs/row) | +89,549.6 | **36.2 %** |
| merge (`merge_additive_metrics`, its two additive checks, `_aggregate_key` per row) | 0.0 ms | **168,269.0 ms** (248.4 µs/row) | +168,269.0 | **68.0 %** |
| in-place update premium (`execute` span, update arm vs insert arm) | 76,557.9 ms (113.0 µs/row) | 78,909.2 ms (116.5 µs/row) | +2,351.3 | **0.95 %** |
| document build | 14,253.8 ms | 9,766.3 ms | −4,487.5 | −1.81 % |
| additive check | 25,148.1 ms | 22,567.8 ms | −2,580.3 | −1.04 % |
| staging read, store label | 93,845.2 ms | 86,536.7 ms | −7,308.5 | −2.95 % |
| **store_ms** | **243,569.8 ms** | **490,983.5 ms** | **+247,413.7** | 100 % |
| sum of the rows above | | | +245,793.8 | 99.3 % |

The **1,619.9 ms (0.65 %)** difference between the parts and the total is the store's own untimed part moving between the arms (chunk assembly, renewals, the gate) and is reported as unattributed.

The probe and the merge are therefore **measured, not inferred**: on this corpus the append's excess is the stored-row probe (36.2 %) and the merge (68.0 %), and the in-place update's premium is under 1 %.

### 6.3 What is inseparable, and what would separate it

The **in-place update** cannot be timed apart from the index maintenance and the client-side encode inside the same `execute` call: the statement binds a ~5.5 MB JSON document, `asyncpg` serialises it client-side (`386` §1.3's correction: the `execute` label is not "server time"), and the server then runs the `ON CONFLICT DO UPDATE` arm against seven index relations. The measured premium (+2,351.3 ms, 0.95 % of the excess) is therefore an upper bound on the update's *own* cost at this table state, not that cost. The measurement that would separate them: `EXPLAIN (ANALYZE, BUFFERS)` of one flush's upsert statement, `pg_stat_user_indexes.idx_tup_write` deltas around a single flush, and an explicit client-encode timer around the document serialisation. None was taken here; the boundaries are named rather than guessed.

### 6.4 RSS

Arm A peaked at **348.1 MiB**, arm B at **468.9 MiB** — **+120.8 MiB**, both inside 512 MiB. **Not attributed**: the candidate is the merge path's resident stored-and-merged documents per chunk (the probe returns the stored rows of every key in the chunk, and the merge holds the merged copies beside them) against the fresh path's document-only peak, but this profile did not instrument allocation, so the difference is recorded as unexplained and named for a successor with a memory profile.

## 7. P6 — the untimed publication remainder

### 7.1 The arithmetic

| | arm A (fresh) | arm B (append) |
|---|---:|---:|
| publication window, finalizing→finished [M] | 246,897.3 ms | 684,515.1 ms |
| `store_ms` | 243,569.8 | 490,983.5 |
| `options_ms` | 3,237.9 | 869.5 |
| `overlap_ms` | 6.3 | 192,437.1 |
| **remainder** = window − store − options − overlap | **83.4 ms (0.034 %)** | **225.0 ms (0.033 %)** |

### 7.2 The items, where the boundaries allow

Temporary timers in `publish_prepared` (reverted, §8) around each step inside the transaction [M]:

| item | arm A | arm B |
|---|---:|---:|
| advisory lock + target read (`managed_target(lock=True)`) | 20.0 ms | 17.2 ms |
| heartbeat stop | 0.5 ms | 0.3 ms |
| the renewal after the heartbeat stops | 2.8 ms | 3.7 ms |
| `store_overlap_report` persistence | 43.4 ms | 68.7 ms |
| `enter_publication` CAS | 5.7 ms | 7.8 ms |
| `complete_publication` CAS (stamps `finished_at`) | 20.3 ms | 18.8 ms |
| deadline CAS | 0.8 ms | 1.2 ms |
| `await db.commit()` | 26.8 ms | 24.5 ms |

**The boundary.** `finished_at` is written **inside** `complete_publication`'s UPDATE, so the publication window ends inside that call and the commit (26.8 / 24.5 ms) lies **after** the window. The items that wholly precede the stamp sum to **72.4 ms (A)** and **97.5 ms (B)**; the remainder inside the window is therefore explained to within **11.0 ms** and **127.5 ms** respectively — the pre-stamp part of the `complete_publication` round trip. That is the **unattributed residual**: 11 ms (A, 0.004 % of the window) and 128 ms (B, 0.019 %); the arm-B residual has no identified cause and is recorded as unattributed rather than distributed.

**The commit and its WAL.** The commit is ~25 ms because the WAL is written **streamed during the upserts** (inside `execute`, and therefore inside `store_ms`), not at the commit; the commit fsyncs the tail. This profile did not separate the server-side WAL share of `execute` from the client encode — that separation is named in §6.3 and remains [U].

### 7.3 The wall, decomposed

`finalize → terminal` wall [M] against the parts it contains:

| | arm A | arm B |
|---|---:|---:|
| wall (finalize→terminal) | 292.271 s | 956.107 s |
| preparation (one attempt / both attempts) | 31.554 s | 35.517 + 38.549 s |
| publication window (attempt 2) | 246.897 s | 684.515 s |
| unaccounted by the two above: queue wait + settle + the warning attempt's pass | **13.82 s** | 197.52 s |
| check | 31.554 + 246.897 + 13.82 = 292.27 | 74.066 + 684.515 + 197.52 = 956.10 |

Arm B's 197.52 s is the warning attempt: its own preparation is one of the two counted, and the remainder is its overlap pass (the same ~192–194 s the `389` acceptance measured) plus the confirmation pause.

### 7.4 The correction to `386`'s "~76 s"

`386` inferred the remainder from "the wall exceeded `store_ms` by ~76 s (16 % of the wall)" (`.ai/research/386-publication-validation.md` §5.3). That difference is **not** the untimed publication remainder: it is the finalize→terminal wall minus `store_ms`, which contains **preparation** (31.6 s here), the queue wait and settle (13.8 s here), `options_ms` and `overlap_ms`. The publication remainder proper — the commit, the lock, `enter_publication`, `store_overlap_report`, the deadline CAS and `complete_publication` — is **~0.1–0.2 s**, measured, not tens of seconds. The remainder is therefore *not* the largest hidden first-order cost; the staging read and the per-row Python passes, both already timed, are two orders of magnitude larger.

## 8. P7 — nothing ships

The temporary instrumentation was removed from `src/mkobi/data/processing/package_batch.py`, `src/mkobi/workers/ingestion_batch_worker.py` and `src/mkobi/data/storage/manager.py`, and the delivered tree proved identical to `081309ed`:

```
git diff --quiet -- src tests          → $LASTEXITCODE = 0
git status --porcelain -- src tests    → (empty)
```

The delivered image was rebuilt from that tree (`sha256:96c2e04e…`) and the stack restored to it. The delivery's changed paths are this record, `.ai/tasks/todo/390-profile-fresh-publication-and-append-end-to-end.yaml` and `.ai/tmp/390/`. No source, no test, no migration, no index, no resource value, no stage-event field. Gate run at the delivered tree: `test-select test_batch_publication.py test_batch_stage_timing.py` **82 passed**; `test-select tests/dashboard_packages` **1,922 passed, 5 environment skips, 1 deselected**; `lint` clean (389 files); `typecheck` clean (162 files); `check` passed (lint, typecheck, fe-lint, fe-test, fe-build, migration-check, "No new upgrade operations detected").

## 9. P8 — what each number licenses, and what it refuses

| measurement | admits | refuses |
|---|---|---|
| arm A's `store_ms` 243,569.8 and its split by selection (§3, §5, §7) | any change priced against *this* arm on a fresh dashboard, in a window whose duty cycle is stated | a claim whose denominator is a different window's `store_ms`, or whose window's bracket is not stated |
| **P4**: construction 95.4–97.8 % of staging, 133.7 µs/row | pricing a replacement for per-row Pydantic construction (the `L3` premise) against a measured ~90 s per publication | the "staging is mostly Polars decode" explanation of any future result; the 70 %-decode falsifier did **not** fire |
| **P5**: probe 132.2 µs/row, merge 248.4 µs/row, update premium ≤ 3.5 µs/row | pricing an append-path change against the probe or the merge, each measured; reproducing the 2.0× re-load shape | attributing the append's excess to the in-place update or the index without the §6.3 measurement; pricing a change from the 80,688-row ratio alone |
| **P6**: remainder 83–225 ms; commit ~25 ms; completion CAS ~20 ms | treating the commit, the lock and the CASes as *not* the hidden dominant term | the claim that the untimed remainder is a first-order cost; the "~76 s" reading of `386` is corrected here |
| **P3**: 26.8–33.0 % lost, correction `f` 1.366–1.492 | a later comparison in this window corrected by a *measured* duty cycle | a comparison treated as if the host were quiet; a minimum-of-three probe as the correction |
| **arm B** (revision 2, doubled totals) | measuring the append path's own figures against this record | any "append cannot be measured" premise |

**Corrections this profile makes to figures inherited from `386`:**

1. **The append path's 1.96–2.14× is 2.016× at corpus scale and is decomposed** (probe 36.2 %, merge 68.0 %, update ≤ 0.95 %); the earlier record said "nothing in this set separates" the three — that no longer stands.
2. **The `execute_ms` label.** This profile measured `execute` but did **not** separate the client-side `json.dumps` from server time; `386` §1.3's correction stands (the label is not "server time"), and the separation remains named as the next measurement (§6.3).
3. **The `1.686` host-to-container bridge** reproduces the *construction* component (133.7 µs/row measured vs 98–137 bridged) and says nothing about decode; it is not a staging estimator.
4. **The "~76 s untimed remainder" is corrected to ~0.1–0.2 s** (§7.4); the difference was preparation, queue and settle.

**The no-licence statement.** This profile measures. It does not change, optimise, license or implement anything: no `L3`, no `L4`, no index, no schema, no resource. Any change it would admit must still pass its own pre-registered protocol and spread.

**The reference relationship to `388`.** This record is the reference the index-block decision must be measured against, and **`388` must name the path — fresh or APPEND — on which each of its claims was measured**; a `388` claim that does not name its path is out of contract. `388` may not re-open `386`'s internal split, which stands as recorded.

## 10. What this profile does not measure

- The server-side split of `execute`: client encode vs transfer vs conflict-arm work vs index maintenance (§6.3).
- The WAL volume of the publication transaction and its streamed share of `execute`.
- Allocation inside the merge path (the +120.8 MiB RSS difference, §6.4).
- The store's own 33.8 s (arm A) / 35.4 s (arm B) untimed part — chunk assembly, renewals, the gate — beyond naming it.
- The options rebuild's internals (`options_ms` is timed as a whole).
- The post-publication cleanup and artifact deletion, which follow the terminal settlement.

## 11. Artefacts (`.ai/tmp/390/`)

`duty_cycle.py`, `duty_analysis.py`, `duty-bracket-1.txt`, `duty-bracket-2.txt`, `duty-summary.txt`, `fresh-instrumentation.txt`, `fresh-write-split.txt`, `fresh-rss.txt`, `state-after-fresh.txt`, `append-instrumentation.txt`, `append-write-split.txt`, `append-rss.txt`, `state-after-append.txt`, `append-doubling.txt`, `derived-numbers.txt`, `390-run96-*`, `390-run97-*`, `reset-before-fresh.txt`, and the harness copies. Scratch only; none of it is shipped.
