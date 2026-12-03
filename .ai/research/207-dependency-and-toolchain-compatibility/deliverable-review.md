# Task 207 — independent validation of the deliverable draft

Reviewer role: **Validator** (read-only). Date: **2026-12-03**. Branch `feat/react`.
Repository revision at review: **`d8dcfd72`** (the revision the draft pins for itself, §1.2).
Target: `.ai/tmp/207-evidence/deliverable-draft.md` → `.ai/research/207-dependency-and-toolchain-compatibility.md`.
No tracked file was created or modified by this review; nothing was installed, built or mutated.

## Verdict

**ACCEPT WITH CORRECTIONS.**

The inventory arithmetic is exact, no dependency is missing, no duplicated row and no phantom row exists, every
"resolved now" cell I checked against `uv.lock` / both `package-lock.json` files is byte-correct, every probe
number I re-read in the raw logs matches, the group effort totals reconcile with §8, and the draft does **not**
contradict `docs/10-deployment/dependency-maintenance.md`. The defects are corrections, not a rebuild: one
overstated compatibility verdict, one unresolved age-floor conflict inside G1, one orphaned candidate, one
missing inventory surface, two arithmetic slips, and a links/references gap against acceptance criterion 1.

---

## 1. Verification performed (evidence)

### 1.1 Completeness — arithmetic exact

| Surface | Live count (verified) | Draft claim | Result |
| --- | --- | --- | --- |
| Python runtime (`pyproject.toml:15-39`) | 23 | 23 (`py1`–`py23`) | exact, no omission, no duplicate |
| Python dev (`pyproject.toml:211-225`) | 12 | 12 (`dv1`–`dv12`) | exact |
| Python build (`pyproject.toml:3`) | 2 (`setuptools`, `wheel`) | 2 (`bd1`–`bd2`) | exact |
| Root npm (`package.json:2-9`) | 7 | 7 (`rt1`–`rt7`) | exact |
| Frontend deps + dev (`frontend/package.json:17-60`) | 20 + 20 | 20 + 20 (`fe1`–`fe20`, `fd1`–`fd20`) | exact |
| Locks | `uv.lock` 78 records; root lock v3 / 65 keys (64 entries); FE lock v2 / 659 keys (658 entries) / 609-entry legacy tree | 78 / 64 / 658 / 609 | exact (`roadmap 78:7` agrees) |

`35 + 7 + 40 = 82` and `+2` build requirements are correct. `opentelemetry-api` is genuinely absent from
`uv.lock` (confirmed by full `name = ` enumeration) — the §2.3 "new unconditional requirement" claim rests on a
real absence, not a stale read.

### 1.2 Resolved cells — 25 rows sampled, all correct

`fastapi 0.136.3`, `uvicorn 0.49.0`, `sqlalchemy 2.0.50`, `polars 1.41.2`, `pydantic 2.13.4`,
`pydantic-settings 2.14.1`, `redis 8.0.0`, `rq 2.9.1`, `asyncpg 0.31.0`, `ruff 0.15.17`, `mypy 2.1.0`,
`starlette 1.3.1`, `greenlet 3.5.1`, `croniter 6.2.2`, `narwhals 2.22.1`, `python-dotenv 1.2.2`,
`typing-extensions 4.15.0`, `typing-inspection 0.4.2`, `pydantic-core 2.46.4`, `librt 0.11.0`,
`ast-serialize 0.5.0` — all match `uv.lock`. Root `typescript 6.0.3`, `ts-morph 28.0.0`, `@types/node 25.7.0`.
Frontend `react 19.2.5`, `axios 1.21.1`, `@mui/material 9.0.0`, `@tanstack/react-query 5.101.0`,
`eslint 10.3.0`, `vitest 4.1.7`, `typescript-eslint 8.59.2`, `jsdom 29.1.1`, `pdfmake 0.3.13`.

Container rows: `docker/Dockerfile:16` (`fb4cd12c…`), `:37,92` (`54c85f3c…`), `:74-75`/`:118-119`
(`0.11.16` + `b9f9255…`), `:219` (`65645c7b…`), `docker-compose.yml:20`/`docker-compose.test.yml:32`
(`3725f4e2…`), `docker-compose.yml:235`/`:70` (`858f009f…`), `Dockerfile.frontend.dev:7` (floating) — all
byte-identical to the repository. `fe-lint :1083`, `fe-test :1087`, `npm ci :1905` verified in `Makefile.ps1`.

### 1.3 Probe numbers — every one re-read

`probe-p5-baseline-db.log` → `443 passed in 100.93s`; `probe-p5-candidate-db.log` → `1 failed, 442 passed in
88.43s` with `loader.py:590` warning and `tests/test_data_csv_loader.py::…::test_apply_type_transformations_date`;
`probe-p3-node20-image.log` → `v20.20.2` / `10.8.2`; `probe-p4a-lint.log` → exit-2 text verbatim
(`…shared.js:59:18`, `reading 'Cjs'`); `probe-p4a-tsc-negative.log` → `error TS2322`;
`probe-p4b-lint.log` empty, `probe-p4b-build.log` `built in 9.14s`, `probe-p4b-vitest.log` `1 passed`;
`probe-p2-root-npm-ci.log` → `added 38 packages` / `5 vulnerabilities (1 low, 2 moderate, 2 high)`;
`probe-p2-fe-npm-ci.log` → `added 628 packages` / `25 vulnerabilities (1 low, 13 moderate, 8 high, 3 critical)`,
no `EBADENGINE`; `probe-p2-fe-build.log` → `built in 10.04s`; `probe-p2-fe-lock-noop.log` → `up to date, audited
629 packages in 5s`; `probe-p5-datetime-site.log` → `dtype after: String` + removed-cast text.
`git diff --name-only 01829821..d8dcfd72` over the eleven graded paths returns **nothing** — the §1.2 staleness
argument holds; the 25 intervening files are docs, the task-208 scanner, `Makefile.ps1` and one new test file.

### 1.4 Code anchors — all live

`loader.py:197` (`if self.config.column_types`), `:284` (`engine="streaming"`), `:349` (`scan_csv(...).collect()`),
`:571` `cast(pl.Date)`, `:573` `cast(pl.Datetime)`, `:589-595` `except Exception` + `logger.warning`;
`data_worker.py:718-723` (`CSVLoader` without `column_types`), `:755` `str.strptime(pl.Date, date_format)`,
`:758-764` date branch, `:740-775` has **no** `datetime` branch (confirmed: only date/float/int/str/bool);
`validator.py:171-176` dtype warning; `package_batch.py:780-787`; `tests/test_data_csv_loader.py:189-196`;
`db/session.py:217-219` `postgresql+asyncpg://`; `.gitignore:259` `.ai/tmp/*`.

### 1.5 Contradictions with delivered work (task 208)

None. The draft's §5 image-identity note ("project-built images **do** carry `RepoDigests` on this daemon … not
evidence of a registry push … not a source revision") is the same statement as
`docs/10-deployment/dependency-maintenance.md` §"Image identity and the release-identity gap". The draft says
nothing about scan exit codes, so the 0/1/2/3 contract cannot be contradicted. The baseline policy ("first
baseline is expected to be red; clearing findings is dependency-upgrade work") is compatible with §6/§7.

---

## 2. Findings

| # | Sev | Location | Finding |
| --- | --- | --- | --- |
| V1 | **Med** | §4.1 `G1`, "Compatible now" cell | "a scratch lock … resolved **exactly these**" is false as written. `J a.2`'s measured list is 14 packages (`vite 8.4.1`, `vitest 4.1.12`, `coverage-v8 4.1.12`, `eslint 10.16.0`, `typescript-eslint 8.74.0`, `plugin-react 6.3.1`, `@mui/material 9.6.0`, `react/react-dom 19.3.1`, `plotly.js-dist-min 3.7.0`, `axios 1.22.0`, `jsdom 29.1.1`, `typescript 6.0.3`, `pdfmake 0.3.13`); 12 of G1's 26 (`@mui/icons-material`, `@mui/x-*`, `@types/*`, `tanstack`, `date-fns`, `RHF`, `toast`, `globals`, `jest-dom`, `@testing-library/*`) were never resolved in that scratch lock — their candidates come from registry metadata only. It also cites a measurement (`plotly.js-dist-min 3.7.0`, `jsdom 29.1.1`) for two packages G1 does not contain. |
| V2 | **Med** | §4.1 `G1` vs §2.2 "Age floor" note | Internal conflict: G1's candidate list contains **seven** packages inside the 3-day floor (`@mui/x-data-grid`/`@mui/x-date-pickers 9.19.0`, `axios 1.22.0`, `@vitejs/plugin-react 6.3.1`, `@testing-library/user-event 14.6.14`, `vite 8.4.1`, `globals 17.15.0`) yet G1 is labelled "compatible now" and §8's owner action for order 7 mentions no floor decision. The floor rule is only resolved for FastAPI (§8 order 9). Either G1 must name the preceding release per package or the floor exception must be an explicit open question. |
| V3 | **Med** | §2.2 (whole matrix) vs §1.4 and acceptance criterion 1 | No row covers the **six apt packages declared in the images** (`build-essential`, `libpq-dev`, `libpq5`, `libmagic1`, `curl`, `git`), although `roadmap 78:18` enumerates them and the task's execution scope says "system packages declared in images". They appear only as a §1.4 "unverified" sentence. A matrix row per package (declared: unpinned; blocker: `R G4`) is required for completeness. |
| V4 | **Med** | §2.2 columns / whole document | Acceptance criterion 1 requires **links**. The draft contains **zero** URLs and defers every per-package link to `P`/`J`/`R`/`Q`/`V` — all of which live under `.ai/tmp/`, are gitignored (`.gitignore:259`) and will not be committed with the deliverable. The committed research file would carry no followable source. House style (`.ai/research/203-…md` §11 "References") is a path table; that works for repo artefacts, not for registry facts. |
| V5 | **Low** | §4.1 `G1` / §6 (absent) | `pdfmake 0.3.15` (patch, published 2026-11-20, outside the age floor, exact-pin edit at `generate-managed-pdf-fixture.mjs:10-11`) is a verified candidate that appears in **no** group, is **not** parked, and is **not** a §5 item. Orphan candidate. `@hookform/resolvers 5.9.2` (in-range minor) is in the same position — it is only reachable via the parked 7.x row. |
| V6 | **Low** | §2 preamble | "The date is stated once here rather than repeated in **98** rows" — the matrix has **93** data rows (`23+12+2+7+20+20+9`), not 98. |
| V7 | **Low** | §3 `P2` row | "**PASS** ×5" while the same cell enumerates six results (root `ci`, frontend `ci`, build, lint, focused test, no-op lock) and `probes.md` §5 lists six. Should read ×6. |
| V8 | **Low** | §3 `P4a` / `P4b` rows (evidence base) | The positive `tsc -b --force` exit-0 result has **no preserved log**: `probes.md` §8 indexes `probe-p4a-tsc.log` and `probe-p4b-tsc.log`, but neither file exists in `.ai/tmp/207-evidence/`. Only the negative control (`probe-p4a-tsc-negative.log`) survives. The draft's "tsc 0" therefore rests on an unlogged run. |
| V9 | **Low** | §2.2 `py18` / §1.4 "Advisory-DB freshness" | The committed 208 baseline (`docs/10-deployment/dependency-maintenance.md`, same date) records **CRITICAL CVE-2026-102268 against `pyjwt 2.13.0`, fixed 2.14.0**, and **CRITICAL CVE-2026-63374 against `anyio 4.13.0`, fixed 4.14.2**. `py18` says "Blocker: none" and `anyio` is absent from §2.3. Not a contradiction (2.15.1 > 2.14.0), but a reader will conclude pyjwt is not urgent. The draft also never references the 208 doc it could cite for real advisory evidence. |
| V10 | **Low** | §6 "Redis server 8.x" | "shows several 8.x minors already past end-of-life" asserts a policy fact whose dates the draft elsewhere (§1.4, open question 5) refuses to state. Self-inconsistent hedge: either cite the support-table read as source or drop "already past end-of-life" to "the support table, not the version number, decides". |
| V11 | **Low** | §4.1/§4.2/§5/§8 | `Dockerfile:16`, `Dockerfile:219`, `Dockerfile:37,92`, `Dockerfile.frontend.dev:7` omit the `docker/` directory used correctly in §1.2 and §2.2. Anchor drift across sections of one document. |
| V12 | **Info** | §2.2 `dv7`/`dv9`/`dv10` | The "declared" column drops the lower bounds (`>=2.33.0.20260408`, `>=6.0.12.20260408`, `>=25.1.0.20260508`). Cosmetic, but criterion 1 asks for the current *and* declared state. |
| V13 | **Info** | §2.2 `py1` | "forces … `typing-inspection>=0.4.4`" mis-attributes the floor: FastAPI requires `>=0.4.2`; `>=0.4.4` is pydantic 2.14.4's. Correct in effect inside G7, wrong in the per-row constraint cell. |

### Rejected findings (raised and dismissed)

- *"`98` rows / `×5` / `7–13 h` show the arithmetic is unreliable."* Rejected as a general charge: the three surfaced
  totals that matter (`24–33 / 20–27 / 44–60`, `7.7–12.7 → 7–13`, `35+7+40=82+2`) are arithmetically correct when
  recomputed. Only the two cosmetic counts (V6, V7) are wrong.
- *"The `[asyncio]` declaration change is a code change that belongs in §5."* Rejected: §7 classifies it correctly as
  "blocked by a *declaration* change, not a pin", and G7 owns it. No split needed.
- *"G3 should recommend Node 26."* Rejected: the draft refuses to choose without a probe and asks the Tech Lead
  (open question 4). That is the correct posture given Node 26 was never probed.

### Merged findings

- V1 + V2 merge into one root cause: **G1's evidence class is not distinguished from its inference class.** One fix
  (split the G1 "compatible now" cell into "measured in a scratch lock" vs "registry-derived, unprobed" and resolve
  the floor) closes both.
- V8 + the `probes.md` index gap are one defect: the P4 positive typecheck log was never written.

---

## 3. Rollout analysis

- Ordering in §8 is sound: single Docker-daemon serialisation is respected (`G3/G4/G5/G8`), `G2` correctly follows
  `G3`, and `G7` is correctly last. No circular or hidden dependency found: `G1` needs **no** image build for the
  gate (host Node 24), but §8's G1 owner action says "one frontend image build" in §4.2 — that is a *verification*
  step and does consume the serial build slot, while §8 does not mark G1 as build-slot-consuming. Flag for the
  Tech Lead when scheduling (sequencing risk, not a document defect).
- Rollback is stated for all ten groups and is mechanically real (revert manifest/digest + rebuild/restart; no data
  volume change for G9/G10). `G9`'s "no dump/restore for a patch upgrade" matches PostgreSQL policy and the
  runtime slice; `G7`'s rollback ("revert declarations + lock, rebuild") is correct but the only group where a
  rollback can require a schema-compatible Alembic state — acceptable because `G7` moves no migration.
- No group changes deployment topology, ports, volumes or the API surface except `G7`, which is correctly gated on
  RFC 9457 payload comparison.

## 4. Execution validation

- Targets still exist at `d8dcfd72`: every Dockerfile/compose pin, every Python code anchor, the failing test, the
  `Makefile.ps1` gate lines. Nothing drifted in the graded paths since `01829821`.
- All recommendations are anchored to **functions, files, images and requirement strings**, never to line-only
  insertion points. `loader.py:571,573` is used as a *locator* with the function named in §5 ("`cast(pl.Date)`/
  `cast(pl.Datetime)`") — acceptable.
- The draft is executable as a plan: §4.2 gives, per group, the change, the proving check and the grounding. A
  maintainer can start `G4`, `G5`, `G8`, `G9`, `G10` today without re-deriving a decision.

## 5. Warnings

1. **Acceptance risk (highest):** criterion 1's "links" and "evidence" are satisfied only by pointers into a
   gitignored directory. If the slices are not committed, the committed document is unfalsifiable for its reader.
2. **Age-floor drift:** the floor rule is applied row-by-row in §2.2 but not carried into §4.1/§8, so seven G1
   candidates silently violate the repo's own policy (V2).
3. **Security evidence left on the table:** the repo already contains a completed, signed Trivy baseline for the
   exact locks and images in this matrix, including a CRITICAL `pyjwt` advisory against the pinned version (V9).
   Ignoring it invites a maintainer to deprioritise a fix that 208 has already proven is needed.
4. **Missing pinned tool:** `ghcr.io/aquasecurity/trivy:0.77.0@sha256:6c905f47…` (`.ai/tools/run_dependency_scan.py:55-57`)
   exists at the revision the draft pins but appears in no row and in no exclusion note. If the matrix is the
   inventory of record, it needs a row or a stated scope exclusion.
5. `docs/10-deployment/dependency-maintenance.md` is not referenced anywhere, although §1.4 says advisory freshness
   "is 208" — 208 is already delivered in the same tree.

## 6. Required fixes before commit

1. **§4.1 G1, "Compatible now" cell (V1+V2):** replace "resolved exactly these" with two explicit classes —
   measured-in-scratch-lock (the 14 names in `J a.2`) and registry-derived/unprobed (the other 12); and resolve the
   3-day floor for the seven in-floor candidates by naming the preceding release or raising it as a fourth open
   question with an owner.
2. **§2.2 (V3):** add rows for the six apt packages, `Declared: unpinned`, `Resolved: build-day`, `Blocker: no
   dpkg-query (`R G4`)` — or state the exclusion of OS packages explicitly in §1.4 and §2 preamble. Silent omission
   is not acceptable against `roadmap 78:18`.
3. **Links (V4):** append a `References` section in the `203` style listing the artefacts, **plus** one upstream URL
   per surface family (PyPI project page for the Python set, `registry.npmjs.org` for the npm sets, `nodejs.org`,
   `devguide.python.org`, `postgresql.org`, `redis.io`, `nginx.org`, Docker Hub tag API) so the committed file is
   self-sufficient for criterion 1.
4. **§4.1 (V5):** place `pdfmake 0.3.15` in **G1** (it is a patch and there is no blocker) and say in one clause why
   `@hookform/resolvers 5.9.2` is deliberately not in G1 (to avoid drift with the parked 7.x row).
5. **§2 preamble (V6):** 98 → 93.
6. **§3 P2 (V7):** ×5 → ×6.
7. **§6 Redis (V10):** remove "already past end-of-life" or attribute it to the support-table read with the caveat
   that the dates are unverified here.
8. **Anchors (V11):** add the `docker/` prefix in §4.1/§4.2/§5/§8.

## 7. Advisory recommendations

- Add a short "Already known from task 208" paragraph in §1.4 citing the scan contract and the CRITICAL `pyjwt` /
  `anyio` advisories; it strengthens G6 without changing any recommendation.
- Add a `Verdict / evidence class` tag to every §4.1 row (`measured`, `registry-derived`, `inferred`) instead of the
  single §4 preamble definition; it removes V1-class ambiguity permanently.
- Add a signature line and a `References` path table (house style, `203` §11), which also makes the evidence codes
  in the §0 legend resolvable.
- Record the Trivy pin as either a matrix row or an explicit "scanner tooling belongs to 209" exclusion.

## 8. Three weakest sections, and the minimum to accept

1. **§4.1 Group summary — the "Compatible now" column.** Weakest. It compresses four different evidence classes
   into "yes/no". *Minimum:* split measured from registry-derived in G1 and resolve the age-floor conflict (fix 1).
2. **§2.2 Matrix — surface coverage and sourcing.** No apt rows, no links, no Trivy pin. *Minimum:* fixes 2 and 3.
3. **§3 Probe record — the TS 7 row.** The decisive "typecheck passes under 7.0.2" claim has no surviving log, and the
   P2 tally is miscounted. *Minimum:* fix 6, plus one sentence stating that the positive `tsc` logs are absent and
   that the exit-0 result rests on the tester's record (`probes.md` §3), so a re-run is required before TS 7 is
   unparked.

## 9. What remains unverified and must stay marked as such

These must not be strengthened during the corrections:

- Node **26.14.0 / npm 12.2.3** behaviour — never run; no version manager, no downloaded runtime (`A §3.4`).
- TypeScript 7 under the **image** npm 10.8.2 — P4 ran on host npm 11.12.1 only.
- **Polars OOC / resource envelope** on `_18`/`_19` — the bounded pair was skipped; `POLARS_OOC_LOG_METRICS=1`,
  peak RSS, spilled bytes and the 5 GiB limit were never measured. The "≈80 % RAM / 64 GB disk" figure stays
  vendor-blog-level (MEDIUM).
- **Redis minor EOL dates** — the version-management page was not re-fetched (F11). No date may be asserted.
- **Python EOL dates** — quoted from `P §d`, not re-fetched by `V`.
- **Debian bookworm LTS mechanics** — `wiki.debian.org/LTS` was bot-blocked; only the 2028-06-30 horizon is sourced.
- **Exact Debian package versions in the images** — no `dpkg-query` run; images are not byte-reproducible.
- **nginx advisory applicability** to this config — version arithmetic only; no scanner, no exploitability claim.
- **PostgreSQL 19 from `asyncpg` 0.31.0** — no server started; only "0.32.0 is first to advertise support".
- **FastAPI breaking details beyond the six named versions** — a floor, not a changelog review.
- **Every G2/G3/G4/G6/G7 "compatible now" verdict** — G2 is engine arithmetic on the host only, G3/G4 are
  explicitly unmeasured, G6 is "yes at pin level" with no probe, G7 is a behaviour upgrade with no run.
- **Advisory-DB freshness for any security claim made here** — no scanner ran in this task.
- **The P4 positive `tsc -b` logs** — not in the evidence directory (V8).

---

Signed: Validator
Date: 2026-12-03
