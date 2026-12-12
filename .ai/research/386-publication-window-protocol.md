# 386 — Phase D measurement window: pre-registered protocol

- **Task:** `386`, Phase D.
- **Status:** **closed, set not run.** Pre-registered before any number existed; the gate was then exercised, failed, and is withdrawn here as a defective instrument (see §4a). No timed run of the set was taken, so this file contains no result — it contains the reason there is none.
- **Owner of the protocol:** tech lead (the judge), not the implementor who runs it. `386` §4 requires the same separation for the presence gate: a gate authored by the change's proponent is not a gate.
- **Governs:** the adjudication of `L1` (commit `3f81f492`) and `L2` (commit to be named), and the drift control required by §7.3.

---

## 1. Why a second window exists at all

`L1` was implemented and measured in four runs. Its correctness oracle passed; its **timing set is inadmissible** under the protocol that would judge it:

| Fact | Value | Why it disqualifies the set |
|---|---|---|
| runs per side | **2** | `386` §7.3 requires `n ≥ 3` before and after. |
| spread between the two pre-change runs (`store_ms`) | **26.6 %** (257,486.6 / 189,013.7 ms) | The same code, the same corpus, the same envelope. That is not measurement noise, it is a window that moved. |
| spread between the two guarded runs | **18.7 %** (217,398.6 / 180,295.4 ms) | Same conclusion. |
| `preparation` drift, untouched code | **23.0 – 47.3 s** | Preparation was not changed by `L1`; a 2× drift there is host load, not code. |
| ordering | `pre` , `guarded` , `guarded` , `pre` | Two adjacent pairs with a gap between them; drift between pairs is not controlled. |

`386` §7.1 states the rule that settles this: *"A run taken while another lane's suite executes is not run, not a slow run."* Under that rule those four runs are **not a measurement**, so §7.3's revert clause — which is conditioned on an admissible comparison set — does not fire either. `L1` is **undecided**, not rejected and not accepted. This file defines the set that decides it.

It also states the constraint honestly: the host's ambient load (Defender, `svchost`, the agent process itself) is **not** inside our control, and D0 measured foreign processes above 25 % CPU in 51 % of its samples while still producing a 0.51 % spread. A quiet window is achievable; it is not guaranteed. The protocol below is designed so that a failed window **costs no import** beyond the runs already taken, and so that a partially noisy window still yields a paired estimate rather than an unusable one.

## 2. What is compared

One comparison per licensed change, and one control, in **one** calendar window:

| Variant | Revision | Meaning |
|---|---|---|
| **V0** | `42016391` | Unchanged baseline. Also serves as the §7.3 drift control: it is measured in the same window as every variant, interleaved with them, so no cross-window inference is made anywhere in this set. |
| **V1** | `3f81f492` | `L1` — the empty-map guard in `_merge_additive_chunk`. |
| **V2** | `L1 + L2` | `L2` — the dict-level additive check with all six refusals. *Corrected 2026-12-12: this row said "four"; the store boundary's surface is six arms (see the §1.2 correction in the validation record). Nothing else in this protocol changes.* |

`L3` and `L4` are **not** in this set (not implemented; `L4` deferred on RSS headroom). They require their own pre-registered window.

Comparisons: **V0 → V1** adjudicates `L1`; **V1 → V2** adjudicates `L2`. `V0 → V2` is reported as the cumulative effect but is **not** used to adjudicate either change alone.

## 3. Design

- **3 replicates per variant, 9 runs, rotational order** so that no variant occupies a fixed position:

  | Replicate | Order |
  |---|---|
  | 1 | V0, V1, V2 |
  | 2 | V1, V2, V0 |
  | 3 | V2, V0, V1 |

  The rotation makes "measured first" and "measured last" equally likely for every variant, which is the only defence available against an unknown monotone drift we cannot remove.
- **Per run, verbatim from the accepted protocol:** a fresh disposable `theiss` dashboard; the eleven members declared `extension: "csv.gz"`, uploaded sequentially to one managed batch, finalized, polled to terminal; one process, one attempt; the same images per variant; the accepted policy byte-identical; the container envelope re-read and recorded.
- **Table state is reset and proven before every run:** delete the previous dashboard, then `TRUNCATE aggregated_data, dashboard_filter_values` + `VACUUM (ANALYZE)`, then **assert** `count(*) = 0`, `pg_total_relation_size ≤ 2 MB`, largest index `≤ 16 kB`, `n_dead_tup = 0`. The assertion throws; a non-empty start can never pass silently. Post-run state is recorded for every run and must be identical across the set (`677,349` rows), or the runs are not the same unit.
- **Instrumentation frozen (D0's manifest, unchanged):** shipped `managed_batch_stage` events inside the worker; **one** RSS sampler (`docker stats --no-stream`, 3 s); PostgreSQL statement logging **off** (`log_min_duration_statement = -1`); no WMI host monitor; no per-flush timers (route 3 stays reverted).
- **Quiescence:** during the timed set, no other agent work is dispatched and no additional shell loops run. The only background processes are the driver and the single RSS sampler. This is a named variable, not an assumption — D0's own protocol ran with a WMI monitor and statement logging on for half its runs, and that cost 41.2 s.
- **No code change of any kind between the first and last run of the set.** The variants are pre-built images; switching variants is an image switch, nothing else.

## 4. Admissibility, decided per run and per pair

**Calibration probe.** Immediately before each run, inside the worker container (same 0.5-CPU quota), run a **variant-independent** fixed workload three times: a pure-stdlib loop with a fixed input and a fixed output (`json.dumps` over a fixed 200-key dictionary, 20,000 iterations, plus a fixed integer loop), 3 s each. Record the three wall times and their **minimum**. The probe imports no `mkobi` code, so it measures available CPU, not the change under test.

- A run is **admissible** only if: calibration minimum recorded, reset proof passed, one `published_revision` increment, one commit, `677,349` stored rows, peak worker RSS inside 512 MiB, terminal status reached.
- A **pair** is admissible only if the calibrations of its two runs differ by **≤ 5 %** and both runs are admissible. Drift inside a pair is what a paired estimator cannot tolerate; drift between pairs is what the rotation is for.
- **Window-stability indicator, reported not enforced:** the spread of `preparation` across the nine runs (untouched code) must be **≤ 10 %**; if it is not, the set is reported as a busy window and every conclusion drawn from it is labelled as such.

**Replacement rule.** A run that fails admissibility is discarded with its reason and replaced by a run for the same variant at the same position in the rotation. Replacement is attempted **twice** per variant. If a variant cannot obtain three admissible runs after two replacements, that variant's comparison is **not decidable in this window** and §5.4 applies to it — reported as such, with every discarded run and its reason.

## 5. Estimator and decision rule

For a comparison `V_a → V_b`, with the three admissible replicates paired by replicate index:

```
d_i = store_ms(V_a, i) − store_ms(V_b, i)          # positive means V_b is faster
```

Reported: each `d_i`, the **median** `d`, `min d`, `max d`, and the raw per-side `store_ms` spreads (§7.3's statistic, `(max − min) / median`).

**A change is ACCEPTED** when **all three `d_i > 0`** and at least one of:

- **R1 — §7.3 verbatim:** `median d > max(spread_a, spread_b)`.
- **R2 — paired design with independent corroboration:** `median d ≥ 3 × (max d − min d)` **and** the independently measured component span `S` of the removed work satisfies `0.7 ≤ median d / S ≤ 1.3`. `S` is measured by the change's own oracle (a call counter plus cumulative `perf_counter` around the removed span, or the differential timing of the replaced function), never by the phase timer. R2 exists because two independent estimators agreeing in magnitude is stronger evidence than one noisy estimator, and it is stated here, before the numbers, so it cannot be invented afterwards.

**Otherwise the change is REVERTED** and recorded as *mechanism confirmed, effect not demonstrated* (§7.3): the mechanism evidence is kept in the record, the code is not.

**Reported for every accepted change, without exception:**

- the T1 effect **absolutely (seconds)** and **as a percentage with its denominator named** (`store_ms`, the `finalize → terminal` wall, or PERF-01's T1 — never mixed, §1.4);
- the peak RSS of every run against the 512 MiB ceiling;
- the falsifier named for that change in §5.2, evaluated explicitly, not assumed.

**Not licensed by acceptance.** An accepted change is accepted only for what it measured. A fresh-dashboard publication is not a re-publication (`W-4`): the append path's timings, `detect_append_overlap`'s second staging read and `_existing_metrics_by_key`'s `dims::text` join remain unmeasured by any conclusion in this file.

## 5a. Pre-window inputs: the independently measured spans

`S` is data, not a rule; it is recorded here **before** the set runs so that `R2` cannot be bent afterwards.

| Change | `S` (removed work per publication) | How measured | Spread of `S` |
|---|---:|---|---|
| `L1` | **10,908.6 ms** (16.10 µs/row) | sum of 85 per-chunk `perf_counter` intervals around `_aggregate_key` over all 677,349 stored rows, 8,000-row chunks, 0.5-CPU worker container | one determination; chunk min 32.9 / max 294.0 ms |
| `L2` | **5,049.7 – 5,747.5 ms** (7.46 – 8.49 µs/row) | the **differential** cost of `validate_additive_metrics` (pre-change minus shipped) over the corpus's own 677,349 stored metrics documents, same chunking, same container | **~13 %** across two determinations |

`L2`'s span is a correction, and it matters. The licence priced `L2` at `addval_ms = 23,192.8` (9.0–9.7 % of `store_ms`) from a microbench ratio of 15.0–20.8×. The direct differential says the whole check is 25.8 µs/row today and 17.3 µs/row after the change: **a 1.49× ratio, not 15×**, because all six arms still have to be enforced over the document and only the Pydantic construction is removed. `L2`'s effect is therefore **2.6–3.2 %** of this window's `store_ms`, not 9 %. The licence's §5.4(2) arithmetic ("the smallest licensed effect") is corrected accordingly, and the record must carry the correction rather than the original figure.

**Consequence for `L3`, stated before it is implemented.** The licence prices `L3` at 14–28 % of `store_ms` using the same construction: a host microbench (58.2–81 µs/row) multiplied by a 1.686 host→container bridge, against a 126.5 µs/row staging span. `L2` has now shown that this bridge overestimates by 3–4×. `L3` is therefore **not implemented** until `D-4`'s falsifier — the decode-versus-construction split inside staging — is measured directly, by the same differential method used here. If construction is not the share the licence assumes, `L3` is priced before any code is written, not after.

## 4a. Correction: the gate was defective, and the corrected reading still refuses the window

The gate in §4 was exercised and failed at **12.02 %** (six 2.7 s minima, five of six within 0.86 %, one 0.32 s stall; **no import spent**). It was defective in **both** directions, and the correction is recorded here rather than applied silently.

**False rejection.** The threshold was a percentage applied to a **2.7 s** probe, with no normalisation to the duration of the runs it certifies. A stall of duration `Δ` displaces a 2.7 s probe by `Δ/2.7` and a 200 s run by `Δ/200` — a factor of **74**. The 12.02 % reading corresponds to **0.16 %** on a 200 s run.

**False negative, which is the more serious half.** The probe reports the **minimum of three** repetitions, so it estimates peak capacity and discards the duty cycle by construction. Over 40 invocations / 120 repetitions the same host gave: floor 2.630 s, median 2.744 s, **mean 3.433 s**, max 5.392 s, **35 % of repetitions above 3.5 s**, and **96.3 s of excess over a 422.9 s wall — 22.8 % of wall time lost**. The five agreeing minima therefore certified a host that was simultaneously losing nearly a quarter of its wall time.

**Which estimator is right.** For the question the gate exists to answer — *what will a run cost, and how much will it vary* — the duty cycle is the estimator of expected cost: a run here takes **≈1.30×** what the same run costs at peak. The minima model (0.05 % of a 200 s run) estimates peak capacity and answers a different question. Both are in the record; the first is the one that governs.

**The corrected reading still refuses the window, and this is the part that matters.** The host is not "episodically stalled" in the benign sense: it is at **~77 % of its own peak throughput on average**, with bursts. That inflation is a *level*, which a paired design handles; what kills the set is the **variance**, which is not stationary at the scale of a nine-run set — it is at the scale of minutes, and it is exactly the 18.7–26.6 % spread observed across two pairs of identical code in the `L1` window. A gate of any shape cannot certify a 70-minute set against non-stationarity of that period; the pair rule can only detect it after the imports are spent.

**Decision.** The gate is withdrawn, the set is **not run**, and no replacement gate is invented. A host that loses ~23 % of wall time with minute-scale bursts cannot resolve a 2.6–3.2 % effect, which is what `L2` is worth (`§5a`). The licensed scope is unspendable **on this host**, and §5.4 governs the outcome.

**What a successor window needs, stated so it is not rediscovered.** Either a host whose duty-cycle loss is bounded below a few percent (measured by a long uninstrumented run of a fixed workload, not by a minimum-of-three probe), or a protocol whose comparison unit is short enough that the bursts are common-mode. Neither exists in this window, and neither is obtained by raising a threshold.

## 6. What this protocol cannot buy

- **`L4`'s band** depends on `L3`'s result and is out of scope here.
- **The untimed publication remainder** — the single `await db.commit()`, its WAL flush of ~677 k rows against seven indexes plus the heap, the advisory lock, `enter_publication`, `store_overlap_report`, the deadline CAS, `complete_publication` — sits **outside** `store_ms` by construction and is measured by nothing in this file. In D0 the wall exceeded `store_ms` by ~76 s (16 % of the wall). It is the largest named unknown of the phase and it is a successor's measurement, not this window's.
- **The arbiter question** (1.68 GB unique btree: width or bloat) is task `388`'s, and its `pgstattuple` / `avg(octet_length(dims::text))` pair is cheap and belongs there.

## 7. Order of operations

1. `L1`'s oracle (c) — the second publication onto an already-published dashboard — completed and recorded. **Correctness, not timing; independent of this window.** (In progress.)
2. `L2` implemented and reviewed; its differential oracle green; one `perf(PERF-02):` commit. No timing claim yet.
3. The three variant images built and pinned by image ID in the run record.
4. The 9-run set executed in one window by one driver, with the calibration probe and the reset assertion above.
5. This file updated with the results and the decision, committed as `research(PERF-02):`. If a change is reverted, its revert is a `perf(PERF-02):` commit in the same delivery.
