# Plan 28 — F1–F11 remediation batch (tasks 028–041)

Owner: Tech Lead (execution) — Implementor makes all code commits.
Audit input: `.ai/tmp/audit-028-041.md` (Signed: Auditor, 2026-11-08).
Provenance: `.ai/plans/_code-context/theiss-post-implementation-audit-2026-11-08.md` findings F1–F11.
Task files remain the SSOT — this roadmap is a ledger and does not rewrite requirements.

## Rules for every task in this batch

- One Implementor at a time (repo rule). No background agents.
- Meaningful behavior/integration tests first; no tests of internals or stubbed boundaries that hide the defect (known false-green traps: 031 stubbed `createPdf`, 030 assert-before-fix, 041 built-in exception fakes).
- Python harness tasks (030/033/034/035/039/040/041) run in-container: `.\Makefile.ps1 test-select <module> -q` (host lacks `libmagic`).
- Frontend tasks (031/032/036/038): `npm --prefix frontend run test -- --run <selector> --coverage.enabled=false`, `npm --prefix frontend run lint`, `npm --prefix frontend run build`.
- Stage only task-related files, including the task move `todo/*.yaml` → `done/*_DONE.yaml`. One conventional commit per task. No `git add -A/.`, no reset/checkout/restore, no history rewrite, no push. Do not pop stashes. The dirty working tree contains Tech-Lead-owned changes — leave them alone.
- Do not fix unrelated defects; report them in the Implementation final message.

## Dependency DAG

```
028  (G-SIZING)                                  -> BLOCKED, out of batch
030 -> 035 -> 039
031 -> 032 -> 038
033 -> 034 -> 040 -> 041
036  (independent)
037  (independent)
```

## Waves (serialised by cluster; no shared file within a wave)

| Wave | Tasks | Cluster | Gate reason |
|---|---|---|---|
| 0 | 037, 030 | docs, packaging | low risk, independent |
| 1 | 035, 036, 031 | packaging, policy, PDF | 035←030 |
| 2 | 039, 032, 033 | packaging, PDF, probe | 039←035, 032←031 |
| 3 | 038, 034 | PDF, probe | 038←032, 034←033 |
| 4 | 040, 041 | probe | 040←034, 041←040 |

## Status ledger

| id | title | wave | status | planner | agent notes | commit |
|---|---|---|---|---|---|---|
| 028 | Apply approved import bounds | — | BLOCKED (G-SIZING) | — | Auditor §1g/§9: no approved manifest, no B07 override path. Must not be invented. | — |
| 030 | Fix wheel package discovery | 0 | pending | inline | `namespaces = true`; rename the intentionally-red test to a positive contract; sync `docs/06`, `docs/10`. Validate a clean `uv build --offline --wheel` member list. | — |
| 031 | Fix pdfmake page node | 1 | pending | inline | Page node `{stack: [...]}`; preserve snapshot `info`; real-encoder regression test. | — |
| 032 | Measure and render the same PDF content | 2 | blocked←031 | Planner applied | Measured title/context/captions; keep 9 pt floor, A3 geometry, ≤2 charts/page, typed fit failure. | — |
| 033 | Bind probe to authorized dashboard + publication | 2 | pending | Planner applied | Digest check before network; apply by owned UUID; confirmation only on overlap; public BatchStatus. | — |
| 034 | Independent budgets vs separately configured API | 3 | blocked←033 | Planner applied | Second isolated origin env contract; constant filter context; read-only secondary phase. | — |
| 035 | Offline installed release check | 1 | blocked←030 | inline | Explicit non-default real build/install invocation; fails closed offline. | — |
| 036 | Extract batch observation policy | 1 | pending | inline | Behaviour-preserving extraction to `managedBatchObservationPolicy.ts`; no React dependency. | — |
| 037 | Align managed API error docs | 0 | pending | inline | Central page becomes RFC 9457 first, then 3 references + inventory link. | — |
| 038 | Separate screen and PDF typography | 3 | blocked←032 | Planner applied | Restore 11–12 px screen tokens; explicit PDF typography profile through the offscreen figure path. | — |
| 039 | API/worker artifact parity check | 2 | blocked←035 | Planner applied | Sanitized role-evidence per image, no checkout mount; reject source-shadowed roles. | — |
| 040 | Validate probe option pages | 4 | blocked←034 | inline | Offsets, counts, unique IDs, options, literal search; reject duplicate/reordered/missing pages. | — |
| 041 | Normalize live probe transport failures | 4 | blocked←040 | inline | Normalize installed HTTPX exception classes; disable redirects/proxies; sanitized evidence. | — |

## Meaningful test requirements

- **030** — wheel membership (handlers present, all Theiss JSON resources), installed import works; negative: a wheel with zero packages fails the contract.
- **031** — encode with the real pinned pdfmake encoder (not stubbed `createPdf`) producing ≥2 planned pages; assert PDF bytes and page breaks; keep injected-loader refusal tests.
- **032** — 11 positions + unavailable chart + long context/captions: page count equals the plan, content inside page bounds, no clipped lines, snapshot metadata survives; typed failure when it cannot fit.
- **033** — mismatched digest, no-overlap completion after finalize, wrong apply target, missing result, unexpected overlap, failed batch, deadline; assert no unauthorized writes / no Load calls.
- **034** — aliased origin refused before writes; token+generation bound per origin; empty successful-looking scoped response rejected; combined request differs only by output limit.
- **035** — default suite performs no network call; explicit invocation fails closed without a wheel.
- **036** — existing observation/admission/authority tests pass unchanged; policy callable headless.
- **037** — docs only; verify links resolve; no runtime test change.
- **038** — screen/PNG tokens match approved design; PDF adapter uses its own profile through the same builder; 11-chart PDF passes the 9 pt floor and 032 geometry; impossible placement refuses.
- **039** — reject source-shadowed role and mismatched artifact/processor/queue/migration/staging; report contains no credentials/source paths.
- **040** — duplicated/reordered/missing/wrong-context pages rejected; correct two-page fixture admitted.
- **041** — real `httpx.ConnectError`/`ReadTimeout` through the public adapter; redirect/proxy disabled; sanitized verdict; injected cases still pass.

## Quality gates per task and for the batch

Per task: targeted tests + `.\Makefile.ps1 lint` + `.\Makefile.ps1 typecheck` for Python, or frontend `lint`/`build` for TS.
Batch end: `.\Makefile.ps1 test`, `npm --prefix frontend run test`, then Validator acceptance, then docs-specialist pass, then those docs committed by the Implementor.

## Risks (from Auditor §9)

1. 028 must stay blocked.
2. Host `libmagic` forces in-container Python tests.
3. False-green traps listed above — acceptance requires the real runtime boundary.
4. Shared-file clusters stay serialised.
5. Dirty working tree is Tech-Lead-owned; stage per task only.

Signed: Tech Lead, 2026-11-08
