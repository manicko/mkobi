# Validation — Theiss implementation wave (2026-12-09)

**Validator:** DeepSeek V4.1 Flash · **Worktree:** `C:\py_dev\mkobi\.worktrees\playful-cabin`
**Revision:** `95002d80` (clean tree) · **Lane report:** `.ai/tmp/validate-impl/theiss-wave/report.md`
**Mode:** read-only; no source/test/config/task/milestone file changed. Milestone status unchanged.

Scope: commits `9e556395` (302), `593e59e0` (306), `6d975915` (308), `2df44756` (310), `ba8635f2` (317), `0da6116c` (F-02).

---

## Approved Findings

| Task | Commit | Verdict | Basis |
| --- | --- | --- | --- |
| 302 — neighbour-aware series colours (P14) | `9e556395` | **ACCEPTED** | Figure-object tests cover the reported pair in all palettes and both legend variants, every touching pair, sparse adjacency, prefix/PDF parity, overflow, and purity; exactly one existing pin re-derived (the `OTHERS` tail → slot 0), and its expected array stays `entitySeriesStyle`-derived so a second re-slot fails. Code matches register `P14` (`assignment walks server order`, touching-only predecessor chain from `result.rows`, `palette.others` reserved, literal `OTHERS` a brand, deterministic HSL overflow with no new marker key). |
| 306 — immediate profile-year commit | `593e59e0` | **ACCEPTED WITH ADVISORIES** | `commitProfileYear` copies `applied` (never `draft`), rejects during restore, treats `null` as “no explicit year”, writes the record only with an applied audience; `buildManagedV2ChartRequest` carries `profile_year` only for the structure scope, so one structure read / no market read. All model cases and the four named view pins are present and green. Advisory: `docs/07-frontend/architecture.md` is now stale, and the `applyValidity` applied-year prune branch is untested. |
| 308 — ISO-date access path | `6d975915` | **ACCEPTED** | Revision `000000000009` (parent `000000000008`, 0003 guard, offline emit, typed refusal) + model declaration; migration landing/no-op/downgrade/refusal tests; ISO precondition; 8-shape 1e-6 row-set parity; malformed-date raises; literal-key vs bound-key; generic-plan EXPLAIN reaches the Index Cond with the same count as the bound control. Docs census 47 → 48 consistent. |
| 310 — week-start dates on G04 | `2df44756` | **ACCEPTED** | 130-week counts 65/44/26/33/26/7 with independently-derived clearance and pinned `[-0.5,N-0.5]`; `tickangle:-90` both typographies; true ISO Monday from `week_start` (never `effective_start`) with a pure-UTC fallback (`2026-W53 → 28/12/2026`, TZ run green); bars/hover/prior keyed by ISO key; 92/127 band, 458 minimum, 318 plot; totals on their own budget; three export suites green. |
| 317 — admitted-duration truncation | `ba8635f2` | **ACCEPTED** | `_deliver` now uses `max(1, math.ceil(deadline - now_mono))`; regression pins `time.monotonic`, proves the old `int()` yields 2399, and requires 2400; clamp/floor/live-independence unchanged; ruff clean. |
| F-02 — parser-slot comment | `0da6116c` | **ACCEPTED (DOC-UPDATE correct)** | Comment now matches `docs/06-backend/configuration.md:255-285` (admission limiter owns enforcement; capacity is the startup check). |

---

## Rejected Findings

- **“306 changed `applyValidity` beyond scope.”** Rejected: `unblocked.handoff.state_boundary` (“the existing `applyValidity` prune clears the applied year in the same update”) and `record_guard` authorise the prune + record rewrite.
- **“308 is a migration-only change that will drift.”** Rejected: the same index is declared in `AggregatedData.__table_args__`; `migration-check` reports “No new upgrade operations detected.”
- **“302 re-derived more than the one pin.”** Rejected: `git show` changes exactly one existing assertion; the rest of `solid V2 bar fills` is untouched and green.
- **“310 PDF `pageCount 12` vs `renders 11` is inconsistent.”** Rejected: `renders` counts the 11 chart frames; `pageCount` counts document pages (a title/text-only page is legitimate). Suite green.
- **“310 materially weakened the 168 tests.”** Rejected as blocking: two equalities became inequalities, but this follows the intentional two-budget reversal and the wide-vs-narrow relationship remains pinned; recorded as advisory only.

---

## Merged Findings

None — no two findings share a root cause.

---

## Rollout Analysis

- **Ordering:** 302 → 310 share `managedChartV2Figure.ts`; 302 (`9e556395`) lands before 310 (`2df44756`). 308 depends on 307; 306 on 301/312; 317 independent. No circular/hidden dependency.
- **Migration (308):** `000000000009` is idempotent, refuses a populated table without the out-of-band build, and rejects an INVALID index. On the production-populated corpus the operator must run the policy-§5 `CREATE INDEX CONCURRENTLY` first; the revision then lands as a state no-op. Downgrade removes exactly the new member.
- **Compatibility:** 302/310 presentation-only; 306 preserves the market request body byte-for-byte; 308’s text bounds are non-narrowing (implied) so no row set changes; 317 keeps the persisted clamp and `>=1` floor.

---

## Execution Validation

All task targets exist and are anchored on functions/classes/methods/suites, not lines. Plans are not stale, dependencies valid, all gates green at HEAD. Execution is ready to accept.

Gate results (validator-run):
`fe-test-fast` 4f/242 (listed selection), 6f/356 (incl. `ManagedDashboardView`), TZ 3f/221, exports 3f/36; `fe-lint` clean; `npm run build` success; `roadmap-check` exit 0 (39 done-status WARNs); `config-check --offline` clean; `migration-check` clean; container 39 passed + 4 (`-k admitted_duration`) + 119 (generic_plan/calculations) + 136 (coverage/comparable/structure/filter-values) + 1 (G11) ; host DP-205 `tests/test_storage_manager.py` 70 passed; `ruff` clean on the 7 touched Python files.

---

## Warnings

1. **DOC drift (306):** `docs/07-frontend/architecture.md:364-365,370-373,377` still state “record written only on Apply/restore”, “an edit cannot dispatch a request”, and omit `commitProfileYear` from the controller method list — false at HEAD.
2. **Untested branch (306):** `applyValidity` applied-year prune + record rewrite has no direct test; it keys off the draft removal set, not the applied value.
3. **Overflow text colour (302):** `insideTextColor` only parses hex, so `hsl()` overflow fills get white in-bar text (possible low contrast at 50 % lightness).
4. **310 pin relaxation:** two `annotations.length` equalities became inequalities; the strict “one total per drawn tick” invariant is no longer asserted.
5. **Deployment (308):** production must build the index out-of-band before applying `000000000009` on a populated table.

---

## Required Fixes

- **R1 (DOC-UPDATE, minor):** update `docs/07-frontend/architecture.md` to include the immediate profile-year commit, its structure read, and its no-Apply record write (and add `commitProfileYear` to the controller list).

---

## Advisory Recommendations

- **A1:** add a model-level test for the `applyValidity` applied-year prune (clears applied in the same update, rewrites the record once); consider keying the prune off the applied value.
- **A2:** make `insideTextColor` understand `hsl()` or clamp overflow lightness for legible in-bar text.
- **A3:** annotate the two relaxed 310 pins to state that totals are a strided subset of drawn ticks by design.

---

Signed: Validator (DeepSeek V4.1 Flash), 2026-12-09, revision 95002d80; evidence: `git show 9e556395 593e59e0 6d975915 2df44756 ba8635f2 0da6116c`; task cards 302/306/308/310/317 and audits 302/306/308/310; register `P14`; `.ai/tmp/validate-impl/theiss-wave/report.md`; `.ai/tmp/validate-impl/probe_compile.py`; gates listed above.
