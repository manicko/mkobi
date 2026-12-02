# Tech-lead handoff — Task 2 (performance investigation)

**Status: investigation concluded.** Read `.ai/audit/pipeline_report_02.md` §27–§30 for the result, the pair, the conclusions and the roadmap. The work below is historical context for resuming or auditing.


## 1. Where the work stands

| Step | State |
|---|---|
| T2.0 prerequisites | accepted (READY-WITH-CONDITIONS) |
| T2.1 research + audit | complete (20 audit findings; seeds H1–H11, P1–P9) |
| T2.2 plan | v4 + Amendment 1 (capacity-bound measurement), being amended per R1–R11 |
| T2.3 validation | plan cleared; Amendment 1 ACCEPT-WITH-CHANGES |
| T2.4 harness | built and proven; probe overhead −4.4 % median (paired, corrected protocol) |
| T2.5 baseline | **not passed.** U8/U9/U10 = 1,562 / 1,890 / 2,097 s, δ 28.28 %, content-identity settled |
| T2.6 G1 | **FAILED once** on the original criteria; awaiting re-decision against amended criteria |
| T2.7 attribution | B1 instrumented run in flight |
| T2.8–T2.19 | not started |

## 2. Decisions already made (do not relitigate without new evidence)

1. **δ = 28 % is capacity, not work.** Identical output/bytes/counters; worker CPU-seconds +33 %. Full-tier confirmation of effects below ~70 % is impossible here. Do not pick a friendlier statistic to make a hypothesis pass.
2. **Within-run shares are valid; cross-run comparisons of shares are not.**
3. **Baseline is a distribution**, never a point estimate.
4. **No envelope raise** (2,400 s). A timeout is a data point.
5. **VM memory ceiling (7.40 GiB) stays unchanged** — the reference ran under it, so changing it breaks comparability.
6. **Reference dashboard untouched**; read-only checks only, verified identical before/after.
7. **Probe delivered by named volume**, never a host bind; `S00b` shows 240× for host `9p`.
8. **Two-sided p-values**; no magnitude-based outlier trimming; exclusion only on pre-registered signatures.
9. **Workload tiers (Amendment 2).** Baseline stays **35 files, n = 6** as the production anchor. All A/B and component campaigns run **15 files (≈43 %)**, selected evenly across the 35 with a distribution proof. Retention-sensitive hypotheses (HYP-01, HYP-P1, HYP-10) run 15 files **plus ballast to 7.1 M retained rows** — file count must not be allowed to change the mechanism under test. Final PoC confirmation uses 35 files, 1–2 runs. No new 35-file A/B is bought. Every number carries its tier (`T35`/`T15`/`T15+ballast`/`component`).
10. **Delivery mode (Amendment 2b).** The broad 56 h campaign is **cancelled**. Work proceeds as an **iterative improve-measure loop**: P1 hoist `metrics_definition` (24.3 % share), P2 consolidate preparation passes (23.7 %), P3 index/write path (30.9 %). Target **10–12 h**. Each candidate is a minimal patch in a candidate image (`FROM mkobi/codex-review:182` + `COPY src/`), **never merged or deployed**, verified first at component level and then by paired `T15+ballast` runs with full oracles, and adopted as a recommendation only if business output is identical.

## 3. Standing traps in this environment (each cost hours)

- Host bind mounts distort per-op I/O by ~240×. Any measured path must be local.
- `log_min_duration_statement=0` costs ~6 % of the run. Arms must declare and verify their state.
- A gate that returns `ok:false` must abort; one run proceeded anyway.
- `typeperf` writes invariant decimals against a comma locale — an earlier "quiet host" PASS was on zero parsed samples.
- `docker exec … psql` can orphan a child to PID 1 and **crash the postmaster**; psql runs in its own container.
- `tests/` is absent from the production image; the probe must be self-contained.
- Machine-local variance: identical work varied 33 % in CPU-seconds. Always pair within a session.

## 4. Next actions, in order

1. B1: confirm the exclusive-time partition reconciles (residual per level) and report the F18 verdict.
2. Planner: close R1–R11; re-validate Amendment 1.
3. G1 re-decision against the amended criteria — by the validator, then accepted or rejected by the tech lead. **Do not pass G1 on a distribution that would also pass for a bad baseline**; G1-d2 must not consume the spread as a point.
4. T2.7 attribution → T2.8 (researcher + auditor, parallel, offline) → T2.9/T2.10.
5. G2 only when dominant costs are quantified and causal claims have interventions.

## 5. Reporting rules for this task

- Never quote a number without its arm state, run count, spread and content-identity status.
- Distinguish measured, derived and estimated; label `[DERIVED]` explicitly.
- Report failures, voids and timeouts plainly; never substitute a run silently.
- When a validator contradicts the tech lead, the validator's evidence wins unless rebutted with new measurement.
