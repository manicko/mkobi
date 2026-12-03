# Task 207 — dependency and toolchain compatibility

**Status: research only.** No dependency, manifest, lockfile, image or source file was changed by this
task. Nothing below is an upgrade that has happened; every candidate is a proposal with a stated blocker.
Deliverable target: `.ai/research/207-dependency-and-toolchain-compatibility.md` (tracked).
Evidence set: `.ai/research/207-dependency-and-toolchain-compatibility/` (tracked with this commit).

| Item | Value |
| --- | --- |
| Repository / branch | `C:\py_dev\mkobi`, `feat/react` |
| Evidence codes | `P` = `matrix-python-native.md`, `J` = `matrix-js-ts.md`, `R` = `matrix-runtimes-containers.md`, `V` = `validator-review.md`, `Q` = `probes.md`, `W` = `deliverable-review.md` — all in `.ai/research/207-dependency-and-toolchain-compatibility/`; `A` = the signed Auditor report `.ai/tmp/audit-207-210.md` (gitignored, **not** shipped; cited for provenance only) |
| Registry verification date | **2026-12-03** for every row of §2 (P1) |
| Probe date | 2026-12-03 (TS 7 typecheck pair re-run on the same date, `55ed2709`) |

---

## 1. Scope, method and limitations

### 1.1 What was reviewed

Three independent read-only reviews, one independent validator, one independent deliverable review, and
one measured probe programme:

| Layer | Coverage | Artefact |
| --- | --- | --- |
| Python packages and native wheels | 23 runtime + 12 dev + 2 build requirements; Polars 2 migration surface; framework-family pins | `P` |
| JavaScript / TypeScript | 7 root npm + 40 frontend packages; TypeScript 7; both locks; workspace hygiene | `J` |
| Runtimes and containers | Node/npm, Python base, uv, PostgreSQL, Redis, nginx, Docker/Compose, image identity | `R` |
| Independent validation | Re-read of every load-bearing code claim, re-fetch of 10 upstream facts, claim-hygiene list | `V` |
| Deliverable review | Completeness arithmetic, resolved-cell sampling, probe re-reads, gap list applied here | `W` |
| Measured probes | P2 stock npm baseline, P3 image npm, P4 TS7 (naive and dual), P5 Polars 2.2 | `Q` |
| Baseline documents | Task 207 acceptance criteria; plan 80 §2; roadmap 78; audit `A`; task-208 scan baseline | — |

### 1.2 Revision ledger (deliberately not one clean revision)

HEAD moved several times during the session, by other agents, not by this research. The revisions
below are what each artefact actually saw; none of them is "the" revision for the whole task.

| Artefact | Revision | Note |
| --- | --- | --- |
| Registry matrices `P` / `J` / `R` (P1) | `01829821` | all three slices cite this; `V` F4 flags it as stale-but-harmless |
| Independent validation `V` | `2f5fb848` | validator's own read revision |
| Deliverable review `W` | `d8dcfd72` | reviewer pinned the draft's own revision |
| Probes `Q` (P2–P5) | `b894c5c9` | detached worktree `Temp\opencode\mkobi-207-probe` |
| TS 7 typecheck pair re-run (`probe-p4a-tsc*.log`, `probe-p4b-tsc.log`, P4b build/lint/vitest) | `55ed2709` | regenerated 2026-12-03 in a fresh disposable worktree to close `W` V8; `git diff --name-only b894c5c9..55ed2709` over `frontend/`, both npm manifests/locks and `Makefile.ps1` is empty, so the tree under test is identical |
| This document, code re-reads | `d8dcfd72` | `loader.py:571/573/589-595`, `tests/test_data_csv_loader.py:189-196`, `data_worker.py:718-723/738-777/791-801`, `package_batch.py:780-786` |

`git diff --name-only 01829821..d8dcfd72` over `src/mkobi/data/loaders/loader.py`,
`src/mkobi/data/processing/package_batch.py`, `src/mkobi/workers/data_worker.py`, `docker/`,
`pyproject.toml`, `uv.lock`, both npm manifests, both npm locks and `tests/test_data_csv_loader.py`
returns **nothing**. The intervening commits add the task-208 scanner, `Makefile.ps1 scan`,
`docs/10-deployment/dependency-maintenance.md` and documentation edits only. The matrices and probes
therefore remain valid at `d8dcfd72` and at `55ed2709`.

### 1.3 Inventory arithmetic (print this, do not re-add)

**35 Python runtime+dev + 7 root npm + 40 frontend = 82 direct dependencies**, plus **2** Python build
requirements (`setuptools`, `wheel`) that have no lock record. `uv.lock` holds 78 `[[package]]` records
including `mkobi` (`revision = 3`); the root npm lock holds 64 entries (`lockfileVersion 3`); the
frontend lock holds 658 entries (`lockfileVersion 2`). A reader who adds the Python slice's own total
(37, build requirements included) to 7 and 40 will over-count by two (`V` §1.5).

The six apt packages in §2.2 are a separate surface: they have no manifest declaration, no registry
version and no lock record, so they are counted on their own (six rows, `os1`–`os6`).

### 1.4 Not verified — do not read these as facts

| Unverified item | Why | Consequence |
| --- | --- | --- |
| Node 26.14.0 / npm 12.2.3 behaviour | probe skipped: no version manager on the host (`A` §3.4), runtime would have to be downloaded | no Node-26 or npm-12 recommendation is made (Decision 3 keeps Node 26 parked) |
| TypeScript 7 under the **image** npm 10.8.2 | P4 ran on host npm 11.12.1 only, including the 2026-12-03 re-run at `55ed2709` | TS7 stays parked (§6) |
| Bounded two-member import on `_18`/`_19` | P5 candidate failed a unit check, so the pair was skipped (`Q` §4.7) | no Polars OOC / resource-envelope evidence |
| Polars out-of-core defaults (≈80 % RAM, 64 GB disk) | vendor-blog level only (`V` F9) | labelled MEDIUM; never cited as a fact |
| Redis minor EOL dates | licence page re-fetched, version-management page was not (`V` F11) | no Redis EOL date is stated here |
| Advisory-DB freshness for the security claims | no Trivy run in this task (that is 208) | the nginx claim is *version arithmetic* against nginx.org advisories, not a scan result |
| FastAPI per-release breaking details beyond the 6 named versions | `P` §f5 read 40 release bodies, not all | list is a floor, not a changelog review |
| Python EOL dates | cited from devguide.python.org, not re-fetched by `V` | quoted as read by `P` §d |
| Debian bookworm LTS *mechanics* | `wiki.debian.org/LTS` bot-blocked (`R` G3) | only the horizon (2028-06-30) is sourced |
| Exact Debian package versions in the images | apt layer unpinned, needs a container run (`R` G4) | images are not byte-reproducible; no version claim (the rows in §2.2 say `build-day`) |
| nginx advisory *applicability* to this config | reasoned from the template, no scanner (`R` G5) | version arithmetic only |
| PostgreSQL 19 connection from `asyncpg` 0.31.0 | no server started (`R` G7) | only "0.32.0 is first to advertise support" is claimed |
| Secret scan of the shipped probe logs | a case-insensitive scan for credential-like strings found only the false positive `ChangePasswordPage` (a build-artefact name) | nothing was redacted because nothing credential-like was present |

**Already known from task 208.** `docs/10-deployment/dependency-maintenance.md`, delivered the same day,
records a completed Trivy baseline against these exact locks and images. Two CRITICAL advisories touch
rows in this matrix: **CVE-2026-102268** against `pyjwt 2.13.0` (fixed in 2.14.0) and **CVE-2026-63374**
against `anyio 4.13.0` (fixed in 4.14.2). The G6 candidate `pyjwt 2.15.1` clears the first; the second is
recorded as a transitive row in §2.3. Neither finding changes a group here, and this task ran no scanner
of its own.

---

## 2. Dependency matrix

Every row verified **2026-12-03** (P1). The date is stated once here rather than repeated in 99 rows
(93 dependency/infrastructure rows plus 6 OS-package rows); the probe table (§3) carries the same date.
Status vocabulary: `current` / `patch` / `minor` / `major` / `floating` / `calver` (dated stub) / `EOL`.
For `0.x` packages a minor is labelled `minor (0.x)` and must be read like a major.
Per-package registry reads are recorded in the slice tables (`P` a1/a2/a3, `J` a.1/a.2, `R` §1–6), which
are committed beside this file; `## References` carries one upstream source per surface family.

### 2.1 Host vs image, and the two npm workspaces

| Axis | Host (unpinned, not used for artefacts) | Image / pinned (used for artefacts) | Consequence |
| --- | --- | --- | --- |
| Node / npm | **24.15.0 / 11.12.1** | **20.20.2 / 10.8.2** (P3 measured, not inferred) | `fe-lint`/`fe-test` run on the **host** (`Makefile.ps1:1083,:1087`); `npm run build` runs in the **image** — the gate and the artefact use different npm generations |
| Python | **3.14.0** (host), worktree venv resolved **3.13.14** | **3.12.15** (`python:3.12-slim-bookworm@sha256:54c85f3c…`) | `requires-python = ">=3.12"` permits all three; `[tool.mypy] python_version = "3.12"` keeps type-checking at 3.12 |
| uv | 0.11.28 | 0.11.16 + installer sha `b9f9255…` | three values in play (0.11.28 / 0.11.16 / 0.13.12 latest) |
| TypeScript (root workspace) | 6.0.3, declared `^6.0.3` | — (root tree never enters an image) | root compiler is inert: no `scripts`, no Makefile call, no image copy (`J` a.1) |
| TypeScript (frontend workspace) | 6.0.3, declared `~6.0.2` (tilde caps 6.x) | same 6.0.3 inside `frontend-builder` | two independent locks, no hoisting: 38 packages root vs 628 frontend |
| npm lock format | root `lockfileVersion 3` (64 entries) | frontend `lockfileVersion 2` (658 entries, 609-entry legacy tree) | see §3 P2 and the lock rule below |

### 2.2 Matrix

| # | Surface (declared) | Resolved now | Latest stable (date) | Exact candidate | Status | Compatibility constraint | Ev. | Blocker |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| py1 | `fastapi>=0.110.0` | 0.136.3 | 0.165.1 (12-03) | **0.165.0** (Decision 1; clears the age floor) | minor (0.x) | floors measured on 0.165.1: `starlette>=1.6.0`, `typing-inspection>=0.4.2` (pydantic 2.14.4 then forces `>=0.4.4`), **new unconditional `opentelemetry-api>=1.44.0`**; form/file semantics change in 0.149/0.150/0.162; confirm the floors on 0.165.0 at implementation | P a1/1 | behaviour review |
| py2 | `uvicorn>=0.29.0` | 0.49.0 | 0.55.0 (11-28) | 0.55.0 | minor (0.x) | `click>=7`, `h11>=0.8` only; no `[standard]` extra declared | P a1/2 | none |
| py3 | `pydantic>=2.6.4` | 2.13.4 | 2.14.4 (11-19) | 2.14.4 | minor | exact `pydantic-core==2.50.5`; `typing-extensions>=4.16.0`; `typing-inspection>=0.4.4` | P a1/3 | none (forces 2 transitives) |
| py4 | `pydantic-settings[yaml]>=2.2.1` | 2.14.1 | 2.16.4 (12-03) | 2.16.4 | minor | `python-dotenv>=1.2.2` — lock is at exactly 1.2.2, zero headroom | P a1/4 | age floor |
| py5 | `sqlalchemy>=2.0.29` | 2.0.50 | 2.1.9 (11-16) | 2.1.9 | minor (new series) | **`greenlet` leaves the default set → requirement must become `sqlalchemy[asyncio]`**; default driver psycopg (DSN pins `postgresql+asyncpg://`, `db/session.py:217-219`); autoflush, `Row`, `filter_by` changes | P a1/5 | declaration change rides with bump |
| py6 | `polars>=0.20.16` | 1.41.2 | 2.2.0 (11-24) | 2.2.0 | **major** | string→`Date`/`Datetime` casts removed; lazy default engine streaming; `read_csv`→`scan_csv`; `explode` `empty_as_null=False` | P a1/6, Q §4.6 | **fails `tests/test_data_csv_loader.py:196`** |
| py7 | `plotly>=5.20.0` | 6.8.0 | 7.2.0 (11-24) | 7.2.0 | major | needs `narwhals>=1.15.1` (lock 2.22.1) | P a1/7 | behaviour not inspected |
| py8 | `bcrypt>=5.0.0` | 5.0.0 | 5.1.0 (12-01) | 5.1.0 | minor | `abi3` (`cp39-abi3`) covers 3.12 and 3.14; no source build | P a1/8 | age floor |
| py9 | `python-jose>=3.3.0` | 3.5.0 | 3.5.0 (2025-05-28) | 3.5.0 | current | dormant upstream — "no gap" means "no release" | P a1/9 | none |
| py10 | `httpx>=0.28.1` | 0.28.1 | 0.29.0 (11-26) | 0.29.0 | minor (0.x) | `httpcore==1.*` (1.0.9) OK; starlette 1.10.0 `[full]` still caps `httpx<0.29.0` (extra not installed) | P a1/10 | advisory only |
| py11 | `email-validator>=2.3.0` | 2.3.0 | 2.4.0 (11-14) | 2.4.0 | minor | pure | P a1/11 | none |
| py12 | `python-multipart>=0.0.26` | 0.0.32 | 0.0.34 (11-16) | 0.0.34 | patch | used only via FastAPI multipart | P a1/12 | none |
| py13 | `redis>=7.4.0` | 8.0.0 | 8.2.0 (11-23) | 8.2.0 | minor | no unconditional deps (`pyjwt` only under `[jwt]`) | P a1/13 | none |
| py14 | `requests>=2.33.1` | 2.34.2 | 2.34.2 (05-14) | 2.34.2 | current | pure | P a1/14 | none |
| py15 | `alembic>=1.18.4` | 1.18.4 | 1.20.1 (10-22) | 1.20.1 | minor | `SQLAlchemy>=2.0` with no upper bound → does not block 2.1 | P a1/15 | none |
| py16 | `asyncpg>=0.30.0` | 0.31.0 | 0.32.0 (10-06) | 0.32.0 | minor (0.x) | 0.32.0 is the first release advertising PostgreSQL 19 support | P a1/16 | none for PG 18 |
| py17 | `asgiref>=3.11.1` | 3.11.1 | 3.13.0 (10-23) | 3.13.0 | minor | pure | P a1/17 | none |
| py18 | `pyjwt>=2.12.1` | 2.13.0 | 2.15.1 (09-28) | 2.15.1 | minor | pure; 2.15.1 also clears the CRITICAL CVE-2026-102268 fixed in 2.14.0 (task-208 baseline, `docs/10-deployment/dependency-maintenance.md`) | P a1/18 | none |
| py19 | `rq>=2.8.0` | 2.9.1 | 3.0.1 (11-28) | 3.0.1 | **major** | `redis>=5.0.1`; `croniter` unbounded → 7.0.0 rides along | P a1/19 | job semantics unaudited |
| py20 | `tenacity>=9.1.4` | 9.1.4 | 9.2.1 (10-07) | 9.2.1 | minor | pure | P a1/20 | none |
| py21 | `aiofiles>=25.1.0` | 25.1.0 | 25.1.0 (2025-10-09) | 25.1.0 | current | pure | P a1/21 | none |
| py22 | `platformdirs>=4.0.0` | 4.10.0 | 4.14.9 (11-27) | 4.14.9 | minor | pure | P a1/22 | none |
| py23 | `python-magic>=0.4.27` | 0.4.27 | 0.4.27 (2022-06-07) | 0.4.27 | current | needs OS `libmagic1` (`docker/Dockerfile:60-64`) | P a1/23 | none |
| dv1 | `pytest>=9.0.0` | 9.1.0 | 9.2.0 (10-27) | 9.2.0 | minor | `pluggy<2,>=1.6` (1.6.0) | P a2/24 | none |
| dv2 | `pytest-asyncio>=1.3.0` | 1.4.0 | 1.5.0 (11-12) | 1.5.0 | minor | `asyncio_mode=auto`, session-scoped loop (`pyproject.toml:184-195`) | P a2/25 | none |
| dv3 | `pytest-mock>=3.15.1` | 3.15.1 | 3.17.0 (10-17) | 3.17.0 | minor | pure | P a2/26 | none |
| dv4 | `pytest-cov>=5.0.0` | 7.1.0 | 7.1.0 (03-21) | 7.1.0 | current | pure | P a2/27 | none |
| dv5 | `ruff>=0.15.1` | 0.15.17 | 0.17.6 (11-19) | 0.17.6 | minor (0.x) ×2 | `select=[E,F,I,B,UP]`, `fix=false` → expect new findings | P a2/28 | needs a findings count |
| dv6 | `mypy>=1.10.0` | 2.1.0 | 2.4.1 (10-28) | 2.4.1 | minor | forces `librt>=0.16.0` (0.11.0) and `ast-serialize>=0.12.1` (0.5.0); both ship 3.12/3.14 wheels | P a2/29 | two transitive bumps |
| dv7 | `types-requests>=2.33.0.20260408` | 2.33.0.20260518 | 2.33.0.20261030 | 2.33.0.20261030 | calver | stub | P a2/30 | none |
| dv8 | `testcontainers[postgres,redis]>=4.0.0` | 4.14.2 | 4.15.0 (07-24) | 4.15.0 | minor | **declared but unused** (0 matches under `tests/`, `A` §3.10) | P a2/31 | declare-or-delete decision |
| dv9 | `types-pyyaml>=6.0.12.20260408` | 6.0.12.20260518 | 6.0.12.20261122 | 6.0.12.20261122 | calver | stub | P a2/32 | none |
| dv10 | `types-aiofiles>=25.1.0.20260508` | 25.1.0.20260518 | 25.1.0.20261107 | 25.1.0.20261107 | calver | stub | P a2/33 | none |
| dv11 | `pytest-xdist>=3.0.0` | 3.8.0 | 3.8.0 (2025-07-01) | 3.8.0 | current | pure | P a2/34 | none |
| dv12 | `watchfiles>=1.0.0` | 1.2.0 | 1.3.0 (09-21) | 1.3.0 | minor | `abi3`; dev-only (uvicorn declared without `[standard]`) | P a2/35 | none |
| bd1 | `setuptools>=61.0` (build) | none — build isolation | 84.2.1 (10-20) | 84.2.1 | **floating** | unbounded + isolated ⇒ wheel build not reproducible from the lock | P a3/36 | design decision |
| bd2 | `wheel>=0.37.1` (build) | none — build isolation | 0.48.0 (08-11) | 0.48.0 | **floating** | same | P a3/37 | design decision |
| rt1 | `@types/js-yaml ^4.0.9` | 4.0.9 | 4.0.9 (2023-11-07) | 4.0.9 | current | unexercised by the repo | J a.1 | none |
| rt2 | `@types/node ^25.7.0` | 25.7.0 | 26.6.11 (11-25) | 25.9.12 (in range) | major available | unexercised | J a.1 | none |
| rt3 | `js-yaml ^4.1.1` | 4.1.1 | 5.5.0 (08-26) | 4.3.2 (in range) | major available | unexercised | J a.1 | none |
| rt4 | `ts-morph ^28.0.0` | 28.0.0 | 28.0.0 (04-12) | 28.0.0 | current | **no `typescript` dep and no peer**; vendors compiler 6.0.2 (9.1 MB) | J b.3 | none |
| rt5 | `ts-node ^10.9.2` | 10.9.2 | 10.9.2 (2023-12-08) | 10.9.2 | current | peer `typescript >=2.7` accepts 7.0.2 then fails at runtime; unexercised | J b.3 | none |
| rt6 | `tsx ^4.21.0` | 4.21.0 | 4.23.15 (09-20) | 4.23.15 | minor | unexercised | J a.1 | none |
| rt7 | `typescript ^6.0.3` | 6.0.3 | 7.0.2 (07-08) | 6.0.3 (last 6.x; no 6.1) | major available | root tree never reaches build/lint/test | J a.1 | none |
| fe1 | `@emotion/react ^11.14.0` | 11.14.0 | 11.14.0 (2024-12-09) | 11.14.0 | current | optional peer of `@mui/material` | J a.2 | none |
| fe2 | `@emotion/styled ^11.14.1` | 11.14.1 | 11.14.1 (2025-06-26) | 11.14.1 | current | same | J a.2 | none |
| fe3 | `@hookform/resolvers ^5.2.2` | 5.2.2 | 7.0.10 (11-30) | 5.9.2 (in range) | major available | 7.x peers `react-hook-form ^7.55`, `zod ^3.25\|\|^4` | J d | forms layer |
| fe4 | `@mui/icons-material ^9.0.0` | 9.0.0 | 9.6.0 (11-23) | 9.6.0 | minor | peer **`@mui/material ^9.6.0`** → hard pair with fe5 | J d | must move with fe5 |
| fe5 | `@mui/material ^9.0.0` | 9.0.0 | 9.6.0 (11-23) | 9.6.0 | minor | peers `react ^17\|^18\|^19`, `@emotion/* ^11` | J d | none |
| fe6 | `@mui/x-data-grid ^9.0.4` | 9.0.4 | 9.19.0 (12-03) | 9.19.0 | minor | peers `@mui/material ^7.3\|\|^9`, `react ^17\|^18\|^19` | J d | age floor |
| fe7 | `@mui/x-date-pickers ^9.0.4` | 9.0.4 | 9.19.0 (12-03) | 9.19.0 | minor | same + `date-fns ^2.25\|^3.2\|^4` | J d | age floor |
| fe8 | `@tanstack/react-query ^5.100.9` | 5.101.0 | 5.108.4 (11-23) | 5.108.4 | minor | peer `react ^18\|^19` | J d | none |
| fe9 | `axios ^1.20.0` | 1.21.1 | 1.22.0 (12-02) | 1.22.0 | patch | **no 2.x line exists** (`dist-tags`: `latest 1.22.0`) | J d | age floor |
| fe10 | `date-fns ^4.1.0` | 4.1.0 | 4.4.0 (05-29) | 4.4.0 | minor | no peers | J d | none |
| fe11 | `pdfmake 0.3.13` (**exact**) | 0.3.13 | 0.3.15 (11-20) | 0.3.15 | patch | `engines.node >=20.19.0`; exact pin is deliberate (`generate-managed-pdf-fixture.mjs:10-11`) | J d | pin edit, not a float |
| fe12 | `plotly.js-dist-min ^3.5.1` | 3.5.1 | 4.3.1 (11-27) | 3.7.0 (in range) | major available | no peers/engines declared | J d | 4.x plausibly reaches `ChartRenderer` |
| fe13 | `react ^19.2.5` | 19.2.5 | 19.3.1 (10-14) | 19.3.1 | minor | `react-dom@19.3.1` peer `react ^19.3.1` → pair with fe14 | J d | must move with fe14 |
| fe14 | `react-dom ^19.2.5` | 19.2.5 | 19.3.1 (10-14) | 19.3.1 | minor | as above | J d | none |
| fe15 | `react-dropzone ^15.0.0` | 15.0.0 | 20.2.1 (11-19) | 15.0.0 (no 15.x refresh) | major available | 20.2.1 `engines.node >=22`, peer `react >=18` | J d | every `useDropzone` site |
| fe16 | `react-hook-form ^7.75.0` | 7.75.0 | 7.92.0 (11-11) | 7.92.0 | minor | no peers | J d | none |
| fe17 | `react-hot-toast ^2.6.0` | 2.6.0 | 2.6.1 (09-16) | 2.6.1 | patch | none | J d | none |
| fe18 | `react-plotly.js ^2.6.0` | 2.6.0 | 4.1.0 (07-29) | 2.6.0 (2.x closed) | major available | 4.1.0 peers `react ^18\|^19`, `plotly.js >=3.0.0` | J d | wrapper API |
| fe19 | `react-router-dom ^7.18.2` | 7.18.7 | 7.18.7 (11-24) | 7.18.7 | current | — | J d | none |
| fe20 | `zod ^4.6.6` | 4.6.7 | 4.6.7 (10-12) | 4.6.7 | current | — | J d | none |
| fd1 | `@eslint/js ^10.0.1` | 10.0.1 | 10.0.1 (02-06) | 10.0.1 | current | **decoupled from `eslint`** — no 10.1+ publish exists | J c | none |
| fd2 | `@tanstack/react-query-devtools ^5.100.9` | 5.101.0 | 5.108.4 (11-23) | 5.108.4 | minor | must track fe8 | J a.2 | none |
| fd3 | `@testing-library/jest-dom ^6.9.1` | 6.9.1 | 8.0.0 (11-19) | 6.10.0 (in range) | major available | 8.0.0: `engines.node >=22`, peer `vitest >=5 <6` | J c | Node ≥22 |
| fd4 | `@testing-library/react ^16.3.2` | 16.3.2 | 16.3.3 (08-27) | 16.3.3 | patch | peers `react ^18\|^19`, `@testing-library/dom ^10` | J c | none |
| fd5 | `@testing-library/user-event ^14.6.1` | 14.6.1 | 14.6.14 (12-02) | 14.6.14 | patch | — | J c | age floor |
| fd6 | `@types/node ^24.12.2` | 24.12.2 | 26.6.11 (11-25) | 24.19.4 (in range) | major available | must track the image Node line | J a.2 | none |
| fd7 | `@types/plotly.js ^3.0.10` | 3.0.10 | 3.0.15 (10-07) | 3.0.15 | patch | must match the **plotly.js** major | J d | none |
| fd8 | `@types/react ^19.2.14` | 19.2.14 | 19.3.3 (11-25) | 19.3.3 | minor | must follow fe13 | J a.2 | none |
| fd9 | `@types/react-dom ^19.2.3` | 19.2.3 | 19.3.0 (09-09) | 19.3.0 | minor | must follow fe14 | J a.2 | none |
| fd10 | `@vitejs/plugin-react ^6.0.1` | 6.0.1 | 6.3.1 (12-02) | 6.3.1 | minor | peer `vite ^8.0.0`; 3 new peers all `optional: true` | J c | age floor |
| fd11 | `@vitest/coverage-v8 ^4.1.7` | 4.1.7 | 5.1.2 (11-25) | 4.1.12 (in range) | major available | peer `vitest` is an **exact** version → lockstep with fd19 | J c | must equal fd19 |
| fd12 | `eslint ^10.2.1` | 10.3.0 | 10.16.0 (11-27) | 10.16.0 | minor | `engines.node ^20.19\|^22.13\|>=24`; peer `jiti *` | J c | none |
| fd13 | `eslint-plugin-react-hooks ^7.1.1` | 7.1.1 | 7.1.1 (04-17) | 7.1.1 | current | peer `eslint ^3…^10` | J c | none |
| fd14 | `eslint-plugin-react-refresh ^0.5.2` | 0.5.2 | 0.5.8 (11-15) | 0.5.8 | minor (0.x) | peer `eslint ^9\|^10` | J c | 0.x → treat as breaking |
| fd15 | `globals ^17.5.0` | 17.6.0 | 17.15.0 (12-01) | 17.15.0 | minor | — | J c | age floor |
| fd16 | `jsdom ^29.1.1` | 29.1.1 | 31.0.1 (11-13) | 29.1.1 (29.x closed) | **major** | 31.0.1 `engines.node ^22.22.2\|^24.15.0\|>=26`; canvas peer changes name to `@napi-rs/canvas` | J c | Node ≥22 in every consumer |
| fd17 | `typescript ~6.0.2` | 6.0.3 | 7.0.2 (07-08) | 6.0.3 | major available | tilde caps 6.x; `typescript-eslint` peer `<6.1.0` | J b.3 | §6 |
| fd18 | `typescript-eslint ^8.58.2` | 8.59.2 | 8.74.0 (11-23) | 8.74.0 | minor | peer `typescript >=4.8.4 <6.1.0` — **unchanged in 8.74.0** | J c | none |
| fd19 | `vitest ^4.1.6` | 4.1.7 | 5.1.2 (11-25) | 4.1.12 (in range) | major available | 5.x `engines.node ^22.12\|^24\|>=26` — drops Node 20 | J c | Node ≥22 |
| fd20 | `vite ^8.0.10` | 8.0.10 | 8.4.1 (12-02) | 8.4.1 | patch | `engines.node ^20.19\|>=22.12` — satisfied by image 20.20.2 | J c | age floor |
| inf1 | Node builder `node:20-alpine@sha256:fb4cd12c…` | **20.20.2 / npm 10.8.2** | 22.23.5 / **24.23.0** / 26.14.0 | `node:24-alpine@sha256:da569d43…` (24.23.0 / npm 11.21.3) | **EOL** | Node 20 ended 2026-04-30; tag not rebuilt since 2026-04-15 | R §1.1, Q §2 | image probe not run |
| inf2 | frontend dev `node:20-alpine` (**floating**) | resolves to the same digest today | as above | pin to the same digest as inf1's replacement | floating | no digest; drifts silently | R §1.1 | pin first, then move |
| inf3 | `python:3.12-slim-bookworm@sha256:54c85f3c…` | **3.12.15** | same tag now 3.12.16 | `sha256:44cf1793…` (3.12.16) | patch | Debian bookworm full support ended 2026-07-11; LTS to 2028-06-30 (Decision 4) | R §2.1 | rebuild + `uv sync --frozen` |
| inf4 | uv `ARG UV_VERSION=0.11.16` + sha `b9f9255…` | 0.11.16 (pair coherent) | **0.13.12** (12-01) | 0.13.12 + sha `7652f135…` | minor ×2 | hash is repo-computed, not published; must move as a pair | R §3.2 | lock `revision` rewrite unprobed |
| inf5 | `postgres:18-bookworm@sha256:3725f4e2…` | **18.6** | 18.7 / 19.0 (11-19) | `sha256:e742a266…` (18.7) | patch | 19 needs `asyncpg>=0.32.0` + data migration | R §4.1 | two compose files + image rebuild |
| inf6 | `redis:7.4-alpine@sha256:858f009f…` | **7.4.11** | 7.4.12 / server 8.12.0 | `sha256:7f7d30b7…` (7.4.12) | patch | 8.x = tri-licence (+AGPLv3) + RQ semantics; minor EOL dates **unverified** | R §5.1 | two compose files |
| inf7 | `nginx:1.27-alpine@sha256:65645c7b…` | **1.27.5** (created 2025-04-16) | stable **1.30.8**, mainline 1.31.10 | `nginx:1.30.8-alpine` — digest pending probe | **EOL** | line dropped from builds; inside the vulnerable range of 7 published 2026 advisories | R §6.2, V §1.6 | digest + config load on 1.30 |
| inf8 | Host Node/npm (unpinned) | 24.15.0 / 11.12.1 | 24.23.0 / npm 12.2.3 separate | none | current | no `engines`, no `packageManager`, no `.nvmrc` | R §1.4 | host-only |
| inf9 | Host Python / uv / Docker / Compose | 3.14.0 / 0.11.28 / 29.9.2 / v5.6.1 | — | — | current | host-only; PowerShell is 7.6.10 vs roadmap 7.6.9 | R §7 | doc drift only |
| os1 | `build-essential` — `Declared: unpinned` (`docker/Dockerfile:60-64`, base stage) | build-day | n/a | n/a | floating | apt resolves from `deb.debian.org` on build day; the pinned base digest does not pin the apt layer | R §2.2, G4 | no `dpkg-query` (`R` G4) |
| os2 | `libpq-dev` — `Declared: unpinned` (`docker/Dockerfile:60-64`, base stage) | build-day | n/a | n/a | floating | build-only; same apt behaviour | R §2.2, G4 | no `dpkg-query` (`R` G4) |
| os3 | `libpq5` — `Declared: unpinned` (`docker/Dockerfile:108-112`, prod stage) | build-day | n/a | n/a | floating | runtime PostgreSQL client; same apt behaviour | R §2.2, G4 | no `dpkg-query` (`R` G4) |
| os4 | `libmagic1` — `Declared: unpinned` (`docker/Dockerfile:63`, `:111`) | build-day | n/a | n/a | floating | required by `python-magic` (py23) in base and prod stages | R §2.2, G4 | no `dpkg-query` (`R` G4) |
| os5 | `curl` — `Declared: unpinned` (`docker/Dockerfile:64`, `:112`) | build-day | n/a | n/a | floating | used for the uv installer download and the container healthcheck | R §2.2, G4 | no `dpkg-query` (`R` G4) |
| os6 | `git` — `Declared: unpinned` (`docker/Dockerfile:179-181`, test stage only) | build-day | n/a | n/a | floating | test-only, for the rollback-conductor contract tests; prod stays git-free | R §2.2, G4 | no `dpkg-query` (`R` G4) |

The OS-package rows carry `Declared: unpinned`, `Resolved: build-day` and the `no dpkg-query` blocker
exactly as the runtime slice records it (`R` G4). No Debian version is claimed for any of them.

**Deliberately excluded surface.** Scanner tooling is not in this matrix.
`ghcr.io/aquasecurity/trivy:0.77.0@sha256:6c905f47…` is pinned in `.ai/tools/run_dependency_scan.py`
and is task 208's inventory of record; it is neither a build nor a runtime dependency of mkobi, and
bumping it is 208/209 work. It is an explicit exclusion, not a missing row.

**Age floor.** Roadmap 78:41 sets a 3-day floor for routine npm/PyPI releases. Ten rows were published on
or after 2026-12-01 and were still inside it at the verification date: `fastapi 0.165.1`,
`pydantic-settings 2.16.4`, `bcrypt 5.1.0`, `@mui/x-data-grid` / `@mui/x-date-pickers 9.19.0`,
`axios 1.22.0`, `@vitejs/plugin-react 6.3.1`, `@testing-library/user-event 14.6.14`, `vite 8.4.1`,
`globals 17.15.0`. **Decision 1 fixes FastAPI at `0.165.0`**, the roadmap-named release, which clears the
floor. For the other nine candidates, an implementation either waits until the floor elapses or takes the
preceding release **resolved at implementation time**; no preceding version number is guessed here.
Seven of them sit in G1 and are recorded with the Tech Lead as owner in `## Decisions`.

**Lock rule (measured, `Q` §1.3 / `J` e.1).** `npm ci` and a no-op `npm install --package-lock-only` both
leave `frontend/package-lock.json` **byte-identical at `lockfileVersion: 2`**. Only a full re-resolution
(`npm update`, or resolving with no lock present) flips it to v3 and removes the 609-entry legacy tree
(≈7,000 deleted lines). A one-package bump keeps v2 but rewrites ≈830 lines because v2 maintains both
trees. Any recommendation below assumes "edit ranges → `npm install --package-lock-only`", never
`npm update`.

### 2.3 Transitive rows that change behaviour or compatibility

| Package | Lock | Candidate | Why it matters |
| --- | --- | --- | --- |
| `starlette` | 1.3.1 | 1.10.0 | `fastapi 0.165.x` requires `>=1.6.0` → forced |
| `opentelemetry-api` | **absent** | 1.45.3 | new **unconditional** FastAPI requirement (was not a dependency at 0.136.3) |
| `typing-extensions` / `typing-inspection` | 4.15.0 / 0.4.2 | 4.16.0 / 0.4.5 | forced by pydantic 2.14.4 |
| `pydantic-core` | 2.46.4 | 2.50.5 | exact pin from pydantic 2.14.4 |
| `greenlet` | 3.5.1 | 3.5.6 | present only via SQLAlchemy 2.0 markers; 2.1 moves it behind `[asyncio]` |
| `librt` / `ast-serialize` | 0.11.0 / 0.5.0 | 0.17.0 / 0.13.1 | forced by mypy 2.4.1; wheels exist for 3.12 and 3.14 |
| `croniter` | 6.2.2 | 7.0.0 | unbounded RQ dependency; rides along with any `rq` resolution |
| `narwhals` | 2.22.1 | 2.30.0 | `plotly 7.2.0` needs `>=1.15.1`; no blocker |
| `python-dotenv` | 1.2.2 | 1.2.2 | exactly the floor `pydantic-settings 2.16.4` requires — zero headroom |
| `anyio` | 4.13.0 | 4.14.2 | Starlette/FastAPI dependency; `4.14.2` fixes CRITICAL CVE-2026-63374 recorded by the task-208 baseline; moves with G7 |

---

## 3. Probe record

| Probe | Revision | Exact versions | Command (abbreviated) | Result | Skipped / notes |
| --- | --- | --- | --- | --- | --- |
| **P1** registry matrix | `01829821` | PyPI / npm / Docker Hub / nodejs.org as read | PyPI JSON, `npm view`, Hub tag API, registry manifests | 82 direct deps + 2 build reqs + 6 OS packages + 9 infra surfaces classified; no installs | no probe needed; npm `polars` is a name-squat (`0.0.1`) — PyPI only |
| **P2** stock npm baseline | `b894c5c9` | node 24.15.0, npm 11.12.1, typescript 6.0.3, vite 8.0.10, eslint 10.3.0, vitest 4.1.7 | `npm ci` (root, frontend); `npm run build`; `npm run lint`; focused `vitest run`; no-op `npm install --package-lock-only` | **PASS** ×6: root 38 pkgs / 5 vulns; frontend 628 pkgs / 25 vulns (3 critical); build 10.04 s; lint 0; 1 file/1 test; lock byte-identical, still v2, no `EBADENGINE` | host npm only — not an image result |
| **P3** image npm | `b894c5c9` | `node:20-alpine@sha256:fb4cd12c…` | `docker run --rm <pinned> sh -c 'node --version; npm --version'` | **PASS** — `v20.20.2`, `10.8.2`; closes roadmap 78:13 | image cached untagged on purpose (208's base) |
| **P4a** TS 7 naive | `55ed2709` (tsc + negative control) / `b894c5c9` (build, lint, vitest) | typescript 7.0.2, eslint 10.3.0, typescript-eslint 8.59.2 | `npm install --no-save typescript@7.0.2` then `tsc -b --force`, negative control, `npm run build`, `npm run lint`, `vitest run` | **PARTIAL** — tsc 0 (`probe-p4a-tsc.log`); negative control exit 1 `TS2322` and exit 0 after removal (`probe-p4a-tsc-negative.log`); build 0; **lint 2** `TypeError: Cannot read properties of undefined (reading 'Cjs')` at `typescript-estree/…/shared.js:59`; vitest 0 | no repo file changed (`frontend/package.json` / lock hashes unchanged); `require('typescript')` exposes only `['version','versionMajorMinor']` |
| **P4b** TS 7 dual | `55ed2709` | `typescript`→6.0.2 (`tsc6` 6.0.3), `@typescript/native`→7.0.2 | Microsoft alias recipe via `npm install --no-save`, then the same four checks | **PASS** — tsc 0 (`probe-p4b-tsc.log`), build 0 (`probe-p4b-build.log`, `built in 9.22s`), **lint 0**, vitest 0; zero manifest/config/lock edits | a real adoption must add the two alias entries and regenerate the frontend lock |
| **P5a** Polars baseline | `b894c5c9` | polars 1.41.2 / runtime 1.41.2, CPython 3.13.14 | `uv sync --frozen`; `uv run --no-sync pytest -q --no-cov -p no:randomly <10 modules>` | **PASS** — 443 passed, exit 0 (100.93 s) | owned compose project `mkobi-207-probe`, ports 25434/26379 |
| **P5b** Polars candidate | `b894c5c9` | polars 2.2.0 / runtime 2.2.0 | `uv pip install --python .venv polars==2.2.0`; same pytest command | **FAIL (the finding)** — 1 failed / 442 passed, exit 1 (88.43 s) | `tests/test_data_csv_loader.py:196`: `assert String == Date`; log `loader.py:590` "casting from string to date is not supported. It was removed in Polars 2.0. Use `str.to_date()` instead." |
| P5c `_18`/`_19` bounded pair | — | — | `.ai/tmp/200-local-screen/probe.py` shape | **SKIPPED** | candidate did not clear the unit-level checks (`Q` §4.7); `POLARS_OOC_LOG_METRICS=1`, peak RSS, spilled bytes and the 5 GiB envelope were therefore never measured |
| Node 26.14 / npm 12.2.3 | — | — | — | **SKIPPED** | no `nvm`/`fnm`/`volta`; runtime would have to be downloaded (plan 80 §2) |
| TS7 under image npm 10.8.2 | — | — | — | **SKIPPED** | peer-resolution warnings and lock behaviour are npm-version specific |
| P-4 config census (`has_header=false`, `column_types` date/datetime) | — | — | SQL/seed query | **SKIPPED** | data question, not answerable from code; see §6 |
| P-6 tooling bumps (ruff, mypy, uv 0.13.12) | — | — | — | **SKIPPED** | needs new-finding counts before any decision |
| Full backend suite / reverse-version pass | — | — | — | **SKIPPED** | outside the focused probe list |

The two positive TypeScript typecheck logs (`probe-p4a-tsc.log`, `probe-p4b-tsc.log`) were regenerated on
2026-12-03 at `55ed2709` to close the missing-log gap (`W` V8); both reproduce the draft's exit-0 result
and the `TS2322` negative control. The P4a lint/build/vitest logs are the original `b894c5c9` run, whose
tree is identical for these paths.

**Probe-verified claims worth carrying** (each contradicts or corrects an inherited premise):

1. Image npm is **10.8.2**, not the host 11.12.1 (P3) — so the P2 lock findings are host-specific.
2. The v2 frontend lock is **not** rewritten by `npm ci` or a no-op lock refresh; only full re-resolution
   flips it (P2, `J` e.1).
3. Single TS 7 gives a **green build and a red `check`**: `tsc -b` is not in `Invoke-Check`, it lives in
   `npm run build` (`V` §1.4).
4. Polars 2.2.0 fails exactly one test, through the removed string→`Date` cast at `loader.py:571`,
   swallowed by `except Exception` at `:589`. The `Datetime` site at `:573` fails identically and has
   **no test** (`Q` §4.6).
5. The blast radius is the legacy loader: the worker's `CSVLoader` is built without `column_types`
   (`data_worker.py:718-723`), so `loader.py:197` is false and `_apply_type_transformations` is never
   entered; the worker parses dates itself with `str.strptime(pl.Date, date_format)` at `:755` and skips
   the cast entirely when no `date_format` is configured (`:758-764`). The second `LoaderConfig`
   (`:791-801`) carries `column_types` but is consumed by `DataValidator` only, which emits a *warning*
   for a dtype mismatch (`validator.py:171-176`), not a cast.

---

## 4. Recommendations — independently releasable groups

All effort figures are person-hours for this repository (implementation / verification). "Compatible now"
means "resolvable and exercisable with existing checks", not "measured in this task" unless a probe is
cited. Every group row carries its evidence class: `measured` (observed here), `registry-derived`
(upstream metadata) or `inferred` (reasoning over read facts).

### 4.1 Group summary

| Group | What moves | Compatible now | Evidence class | Effort impl/ver | Rollback | Downtime |
| --- | --- | --- | --- | --- | --- | --- |
| **G1** Frontend in-range refresh | 27 frontend packages: 26 within declared ranges — vite 8.4.1, vitest 4.1.12, coverage-v8 4.1.12, eslint 10.16.0, typescript-eslint 8.74.0, plugin-react 6.3.1, @mui/material+icons 9.6.0, x-data-grid+x-date-pickers 9.19.0, react+react-dom 19.3.1, @types/react(-dom) 19.3.x, @types/node 24.19.4, @types/plotly.js 3.0.15, tanstack query+devtools 5.108.4, axios 1.22.0, date-fns 4.4.0, RHF 7.92.0, toast 2.6.1, globals 17.15.0, jest-dom 6.10.0, testing-library react 16.3.3 / user-event 14.6.14 — plus the exact-pin patch `pdfmake 0.3.13 → 0.3.15`. One further package, `eslint-plugin-react-refresh` 0.5.8, is 0.x and belongs in its own commit. | **Resolution-level yes; runtime unprobed.** *Measured in a scratch lock (`J` a.2, 14 names):* 10 of the 27 candidates — vite 8.4.1, vitest 4.1.12, coverage-v8 4.1.12, eslint 10.16.0, typescript-eslint 8.74.0, plugin-react 6.3.1, @mui/material 9.6.0, react 19.3.1, react-dom 19.3.1, axios 1.22.0. (The same lock also fixed `plotly.js-dist-min 3.7.0` and `jsdom 29.1.1`, which are **not** G1 candidates, plus `typescript 6.0.3` and `pdfmake 0.3.13` at current values, not at the candidates.) *Registry-derived, unprobed:* the other 17 candidates; no resolution was observed name-by-name and no build, lint or test ran against the refreshed graph. **Age floor:** seven candidates were still inside the 3-day floor at verification (x-data-grid/x-date-pickers 9.19.0, axios 1.22.0, plugin-react 6.3.1, user-event 14.6.14, vite 8.4.1, globals 17.15.0); their implementation either waits for the floor or takes the preceding release **resolved at implementation time** (Tech Lead owner). G1 is therefore not fully implementable on 2026-12-03. | mixed — measured (resolution) + registry-derived | 2–3 / 1–2 | revert manifest + lock, `npm ci` | none (deploy needs an image rebuild) |
| **G2** Frontend majors needing Node ≥22 | vitest 5.1.2, @vitest/coverage-v8 5.1.2, jsdom 31.0.1, @testing-library/jest-dom 8.0.0 | **host yes, image no** — gate runs on host Node 24.15.0, images are Node 20.20.2 | inferred | 4–6 / 3–4 | revert 4 entries + lock | none |
| **G3** Node LTS builder refresh | `node:24-alpine@sha256:da569d43…` in `docker/Dockerfile:16`; pin + refresh `docker/Dockerfile.frontend.dev:7` | **not measured** — needs a build probe | registry-derived (unprobed) | 3–4 / 2–3 | revert two `FROM` lines, rebuild | none (rebuild + recreate) |
| **G4** nginx image refresh | `nginx:1.30.8-alpine` (+ digest) for `docker/Dockerfile:219` | **not measured** — config load on 1.30 unproven | registry-derived | 2–3 / 2–3 | revert `FROM`, keep previous image tag | seconds (container recreate) |
| **G5** Python base patch | `python:3.12-slim-bookworm@sha256:44cf1793…` (3.12.16) in `docker/Dockerfile:37,:92` | **likely** — same interpreter line, `uv sync --frozen` unproven on the new digest | inferred | 1 / 1 | revert digest, rebuild | none |
| **G6** Python minor/patch set (no framework majors) | pydantic 2.14.4, pydantic-settings 2.16.4, uvicorn 0.55.0, httpx 0.29.0, redis 8.2.0, alembic 1.20.1, asyncpg 0.32.0, email-validator 2.4.0, python-multipart 0.0.34, asgiref 3.13.0, pyjwt 2.15.1, tenacity 9.2.1, platformdirs 4.14.9, bcrypt 5.1.0; dev: pytest 9.2.0, pytest-asyncio 1.5.0, pytest-mock 3.17.0, types-* calver; mypy 2.4.1 (+librt, ast-serialize) | **yes at pin level**; no probe | registry-derived (no probe) | 3–5 / 2–3 | revert `pyproject.toml`, `uv lock`, rebuild | none |
| **G7** SQLAlchemy 2.1 + FastAPI family | sqlalchemy 2.1.9 **as `sqlalchemy[asyncio]`**, fastapi **0.165.0** (Decision 1), starlette 1.10.0, opentelemetry-api (new), alembic already ≥; asyncpg 0.32.0; anyio 4.14.2 | **not measured** — behaviour upgrade | inferred | 6–8 / 6–8 | revert declarations + lock, rebuild | none |
| **G8** uv installer pair | `UV_VERSION=0.13.12`, `UV_INSTALLER_SHA256=7652f135…` (`docker/Dockerfile:74-75,:118-119`) | **pair verified upstream**, effect on `uv.lock` revision unproven | registry-derived | 1 / 1 | revert two ARGs | none |
| **G9** PostgreSQL 18.7 | `postgres:18-bookworm@sha256:e742a266…` (`docker/docker-compose.yml:20`, `docker/docker-compose.test.yml:32`) | **yes** — PostgreSQL minor upgrades need no dump/restore; no client change | registry-derived | 1 / 1 | revert digest, restart (data volume unchanged) | seconds–minutes (container restart) |
| **G10** Redis 7.4.12 | `redis:7.4-alpine@sha256:7f7d30b7…` (`docker/docker-compose.yml:235`, `docker/docker-compose.test.yml:70`) | **yes** — same server minor line, client untouched | registry-derived | 1 / 1 | revert digest, restart | seconds |

G1 deliberately excludes `@hookform/resolvers 5.9.2` (an in-range minor): the package is already queued
for a 7.x major review in §6, so refreshing the 5.x line now would only add lock churn and drift from the
parked row's peer facts.

**Total: ≈ 24–33 h implementation, 20–27 h verification (≈ 44–60 person-hours)**, dominated by G7, and
excluding the §5 code changes (7–13 h).

### 4.2 Group detail

| Group | Required changes | Compatibility check that proves it | Grounding |
| --- | --- | --- | --- |
| **G1** | edit 26 ranges in `frontend/package.json`; edit the exact `pdfmake` pin to `0.3.15`; `npm install --package-lock-only`; keep v2; expect ~800–900 changed lock lines (v2 maintains two trees) | `npm ci`, `npm run build`, `npm run lint`, `npm run test`, `.\Makefile.ps1 check`; then one frontend image build | `J` a.2 (scratch lock for 10 of the 27 candidates), `J` e.1, `Q` §1.2–1.3 |
| **G2** | 4 entries + the `frontend/vite.config.ts:52-92` test block review; jsdom canvas peer rename | `fe-test` on host Node 24; `fe-test` is the only consumer; confirm `npm ci` in the Node 24 image prints no `EBADENGINE` | `J` c (engines/peers), `V` F8 (gate runs on host), `V` §6.7 |
| **G3** | `FROM` swap ×2; add a digest to `docker/Dockerfile.frontend.dev:7`; align frontend `@types/node` (fd6) and `engines` if added | image build; `npm ci` in **both** workspaces in-image; `npm run build`; then `check`; record whether the v2 lock is rewritten by npm 11.21.3 | `R` §1.1–1.2 (Node 20 EOL 2026-04-30, tag frozen 2026-04-15), `Q` §2, `J` b.5 |
| **G4** | `FROM nginx:1.30.8-alpine@<digest>` in `docker/Dockerfile:219`; verify the CSP/`/api` template parses | `tests/test_nginx_edge_listener.py`; image build; manual header check | `R` §6.2 (7 advisories, 1.27.5 < every fixed version), `V` §1.6 (all 7 re-verified on nginx.org) |
| **G5** | two digest updates (same value in both stages, `docker/Dockerfile:37,:92`) | `docker build` of `prod`; `uv sync --frozen --no-dev` inside; `migration-check` | `R` §2.1–2.2 (3.12.15 → 3.12.16 on the same tag) |
| **G6** | `pyproject.toml` lower bounds + `uv lock`; resolve floor-compliant versions for `pydantic-settings` / `bcrypt` (§2.2 age-floor note); **do not** move polars, rq, plotly, ruff here | `uv lock --check`; `test-all` against the compose test stack; `check`; `test-fast` | `P` a2 (all pure/abi3, no source build), `P` c2–c3 |
| **G7** | requirement string → `sqlalchemy[asyncio]>=2.1.9`; fastapi 0.165.0 / starlette / pydantic family; accept the new `opentelemetry-api` tree in the runtime image | `uv lock --check`; `test-all` (API/DB boundary, upload endpoints, task queue); RFC 9457 payload comparison; explicit multipart tests | `P` c3–c5, `V` §1.6 (FastAPI metadata and SQLAlchemy migration page confirmed) |
| **G8** | two ARGs in both stages (`docker/Dockerfile:74-75,:118-119`), moved together | image build (the `sha256sum -c` gate is the test); `uv lock --check`; `git diff --stat uv.lock` must be empty | `R` §3.2 (pair coherent today; 0.13.12 hash differs) |
| **G9** | two compose digests (`docker/docker-compose.yml:20`, `docker/docker-compose.test.yml:32`) | `test-up`, `migration-check`, `test-all`; confirm `PG_VERSION=18.7` in the running container | `R` §4.2, `V` §1.6 (18.7 EOL 2030-11-14) |
| **G10** | two compose digests (`docker/docker-compose.yml:235`, `docker/docker-compose.test.yml:70`) | `test-up`, `test-all` (RQ round-trip); confirm `REDIS_VERSION=7.4.12` | `R` §5.2 (tag still actively rebuilt) |

---

## 5. Targeted code and configuration changes worth doing anyway

Independent of any version bump; each closes a defect the audit exposed.

| Change | Why | Effort | Risk |
| --- | --- | --- | --- |
| Narrow the silent `except Exception` around type casts (`loader.py:589-595`) | A failed cast currently degrades the frame to `Utf8` and logs a warning; under Polars 2 that is exactly what happens, and only a unit test notices. Log at `error` and/or re-raise a typed loader error. | 1–2 h | low–medium: some configs may rely on silent fallback; needs a decision on the error contract |
| Add the missing `Datetime` cast test next to `test_apply_type_transformations_date` | `loader.py:573` has no test at all; the 2.x break is proven only by a direct probe (`Q` §4.6). | 0.5 h | none |
| Migrate `cast(pl.Date)` / `cast(pl.Datetime)` to `str.to_date` / `str.to_datetime` (`loader.py:571,573`) | Prerequisite for Polars 2 (§6). | 2–4 h | medium: format inference vs the configured `date_format`; needs a fixture per accepted format |
| Give the worker a `datetime` branch (`data_worker.py:740-775` has `date`, `float`, `int`, `str`, `bool` only) | A `datetime` column type is currently silently uncast and only warned about by the validator; also keeps the loader's `Datetime` site unreachable. | 1–2 h | low: additive branch, mirror the `date` shape |
| Declare `engines` and `packageManager` in both manifests | Nothing can *fail* on a Node/npm mismatch today (`J` a.3); the EOL builder was invisible for that reason. | 1 h | low: `engines` is advisory without `engine-strict`; `packageManager` needs corepack |
| Label built images with the git revision (`ARG GIT_REVISION` + `LABEL`) | Images cannot be traced to a source revision (`R` §8.2). Note: project-built images **do** carry `RepoDigests` on this daemon (containerd store; the digest equals the image ID), so a digest is not evidence of a registry push — and it is not a source revision either. Cheapest enabler for 208/209/210 receipts. | 1–2 h | none |
| Pin `docker/Dockerfile.frontend.dev:7` to the same digest as the builder | It is the only floating base in the tree (`R` §1.1) and drifts silently. | 0.2 h | none |
| Decide `testcontainers[postgres,redis]` — use it or delete it | Declared but referenced 0 times under `tests/` (`A` §3.10); it misleads CI planning. | 0.5 h | low |
| Bound or record `setuptools` / `wheel` | Unbounded + build-isolated ⇒ the wheel build is not reproducible from the lock (`P` a3). | 0.5 h | low |

---

## 6. Parked candidates

| Candidate | Why parked | Precondition to unblock |
| --- | --- | --- |
| **TypeScript 7 as a shared bump** | Naive 7.0.2 gives a green build and a red `check` (`TypeError …'Cjs'`); the dual arrangement is measured green on all four commands with zero config edits, but it adds a second compiler to the toolchain and renames what `npx tsc` means. Both sides are real: dual is *simplifying* for this repo (no config edits) yet adds a 6.0.2 API shim, a `tsc6` convention nobody has documented, and `--omit=optional` fragility (7.0 delivers the compiler through 20 optional platform packages). The positive `tsc -b` logs now exist at `55ed2709`; the park rests on toolchain cost and the unrun image-npm probe, not on missing evidence. **Recommendation: park.** Keep 6.0.3; revisit when `typescript-eslint` publishes a 7.x-capable peer or TS 7.1 ships the new API. | `@typescript-eslint/typescript-estree` peer accepting 7.x (its optional native-7 peer is gated on **7.1**), or a documented `tsc6` convention; plus a P4 run under the image npm |
| **Polars 2.2.0** | One unit test fails through the removed string→`Date` cast; the `Datetime` site fails untested; OOC defaults unmeasured and the `_18`/`_19` pair was skipped. | Fix `loader.py:571,573` + add the `Datetime` test (§5), then re-run P5 and the bounded pair with `POLARS_OOC_LOG_METRICS=1` |
| **Polars 1.44.2** (last 1.x, 2026-09-09) | A no-migration refresh that keeps the casts; not probed at all. | One P5-style baseline run on 1.44.2 |
| **Node 26.14.0 / npm 12.2.3** | No probe: no version manager, no download attempted; npm 12 `engines` excludes Node 20 and no LTS image bundles it (`R` §1.3). Decision 3 selects Node 24, so 26 stays parked. | A probe on a downloaded or containerised Node 26 with npm 12, including `npm ci` in both workspaces |
| **Redis server 8.x** | Licence changes from RSALv2/SSPLv1 to a tri-licence adding **AGPLv3**; modules become integral; RQ 2.9.1 persistence semantics untested. Which 8.x minors are still supported is decided by the upstream support table, which this review did **not** re-fetch; no EOL date is asserted here. Owner: product/compliance (Decision 5). | A compliance decision on AGPLv3 + a disposable-copy RQ/persistence test on a currently supported *Extended* minor (re-checked on redis.io first) |
| **PostgreSQL 19.0** | Data migration (`pg_upgrade` or dump/reload) plus `asyncpg >= 0.32.0` first; a 19 connection was never attempted. | A separately owned migration plan with tested recovery on a disposable copy |
| **RQ 3.0.1** | Job serialisation, retries and death-penalty behaviour are the contract owner for `core/task_queue.py` and were not audited. | A behavioural review of the 3.x changelog + `tests/test_task_queue.py` on a candidate install |
| **plotly 7.2.0 / plotly.js 4.3.1 + react-plotly.js 4.1.0** | Major; behaviour not inspected; 4.x plausibly reaches `ChartRenderer`, `plotlyChartTheme` and the `vite.config.ts:44` chunk rule. | Migration-guide read + a rendered-chart smoke test |
| **react-dropzone 20.2.1 / @hookform/resolvers 7.0.10** | Majors touching the upload lane and the forms layer; only peer/engine facts verified. | Per-package migration read + the upload/form tests |
| **ruff 0.17.6 / mypy 2.4.1** | Two 0.x minors of lint churn and two forced transitive bumps; no new-finding count. | P-6 run recording new findings before deciding |
| **Debian trixie base** | bookworm is LTS-only (full support ended 2026-07-11) and the LTS mechanics for `bookworm-security` were bot-blocked (`R` G3). **Decided 2026-12-03: stay on bookworm LTS to 2028-06-30**; a trixie move is a separate future decision. | A trixie build with the apt layer re-verified |
| **Legacy `CSVLoader.column_types` date/datetime support** | P-4 (config census) was skipped: whether any live configuration supplies `column_types: date/datetime` is unknown. If none does, the feature and its test can be retired instead of migrated. | The P-4 census against the database/seed fixtures (owner: Tech Lead, Decision 5) |

---

## 7. Direct upgrades vs transitive blockers

| Class | Items | Effect |
| --- | --- | --- |
| **Direct only — no transitive blocker** | uvicorn, asyncpg, alembic, email-validator, python-multipart, redis client, requests, asgiref, pyjwt, tenacity, aiofiles, platformdirs, python-magic, bcrypt, plotly (pin-level), the other 11 dev tools (ruff still needs a findings pass, §6); every root npm row; all frontend rows except the pairs below | a pin bump is the whole change |
| **Blocked by a transitive change** | fastapi → starlette ≥1.6.0 + `typing-inspection` ≥0.4.2 (pydantic then forces ≥0.4.4) + **new `opentelemetry-api`**; pydantic → pydantic-core / typing-extensions; mypy → librt / ast-serialize; rq → croniter 7 | the lock must move companions, none optional |
| **Blocked by a *declaration* change, not a pin** | `sqlalchemy 2.1.9` — `greenlet` leaves the default set; the requirement string must become `sqlalchemy[asyncio]` or the asyncio layer fails at runtime | version bump and manifest edit are one change |
| **Advisory-only constraint** | `httpx 0.29.0` — starlette 1.10.0's `full` extra still caps `<0.29.0`, but the extra is not installed and tests use `httpx.ASGITransport` directly | proceed, record the upstream gap |
| **Exact-peer lockstep** | `@vitest/coverage-v8` ↔ `vitest` (exact version peer); `@mui/icons-material` ↔ `@mui/material ^9.6.0`; `react-dom` ↔ `react`; `@types/react(-dom)` ↔ `react` minor; `@tanstack/react-query-devtools` ↔ `react-query` | these pairs must move in one commit or the install errors |
| **Blocked by the runtime, not the registry** | vitest 5, jsdom 31, jest-dom 8 (Node ≥22); react-dropzone 20 (`engines.node >=22`); TS 7 (`typescript-eslint` `<6.1.0`) | fix the runtime/tool first (G3) or stay put |
| **No transitive blocker but a review cost** | every frontend bump: the v2 lock rewrites ~830 lines per package because it maintains a second tree | review by `git diff` on `package.json`, not on the lock |

---

## 8. Execution order and owner actions

| Order | Group | Effort impl/ver | Owner action needed |
| --- | --- | --- | --- |
| 1 | **G4** nginx 1.30.8 | 2–3 / 2–3 | Tech Lead approves the edge-image change; implementor resolves the 1.30.8 digest and runs the edge test; one Docker build slot |
| 2 | **G5** Python base 3.12.16 | 1 / 1 | implementor edits two digests; build slot |
| 3 | **G10** Redis 7.4.12 | 1 / 1 | implementor edits two compose digests; no data migration |
| 4 | **G9** PostgreSQL 18.7 | 1 / 1 | implementor edits two compose digests; operator restarts the stack |
| 5 | **G8** uv pair 0.13.12 | 1 / 1 | implementor edits both ARG pairs; build slot; verify `uv.lock` unchanged |
| 6 | **G3** Node 24 builder | 3–4 / 2–3 | Node 24 is chosen (Decision 3); implementor builds and records in-image `npm ci`; build slot |
| 7 | **G1** frontend in-range | 2–3 / 1–2 | implementor edits ranges and the `pdfmake` pin, never `npm update`; the seven in-floor candidates follow the Tech Lead's implementation-time resolution; reviewer reads `package.json` only; one frontend image build (build slot) |
| 8 | **G6** Python minor set | 3–5 / 2–3 | implementor edits `pyproject.toml` + `uv lock`; backend test stack required |
| 9 | **G7** SQLAlchemy 2.1 + FastAPI family | 6–8 / 6–8 | FastAPI target is fixed at 0.165.0 (Decision 1) and the `[asyncio]` declaration is accepted; backend test stack + multipart/RFC 9457 checks |
| 10 | **G2** frontend majors (after G3) | 4–6 / 3–4 | Tech Lead confirms the Node line is ≥22 everywhere; implementor reviews the vitest test block |
| — | §5 code changes | 7–13 h total | Tech Lead sequences them independently of the groups; they are the precondition for Polars 2 |
| — | **not scheduled** | — | Polars 2, TS 7, Node 26 / npm 12, Redis 8, PostgreSQL 19, RQ 3, plotly 7, Debian trixie — see §6 |

All Docker work serialises on one daemon (plan 80 §1, roadmap 78:71): G3/G4/G5/G8 each need a build and
must not overlap 208's image builds; G1's single frontend image build is a verification step and takes the
same slot (a sequencing note, not a topology change). Only G7 can change observable API behaviour (form/file
validation and error `loc` names), and it is gated on the RFC 9457 comparison; no group changes deployment
topology or data volumes, and none needs downtime beyond a container recreate.

---

## References

**Repo artefacts** (paths relative to the repository root):

| Code | Path |
| --- | --- |
| `P` | `.ai/research/207-dependency-and-toolchain-compatibility/matrix-python-native.md` |
| `J` | `.ai/research/207-dependency-and-toolchain-compatibility/matrix-js-ts.md` |
| `R` | `.ai/research/207-dependency-and-toolchain-compatibility/matrix-runtimes-containers.md` |
| `V` | `.ai/research/207-dependency-and-toolchain-compatibility/validator-review.md` |
| `W` | `.ai/research/207-dependency-and-toolchain-compatibility/deliverable-review.md` |
| `Q` | `.ai/research/207-dependency-and-toolchain-compatibility/probes.md` |
| probe logs | `.ai/research/207-dependency-and-toolchain-compatibility/probe-*.log` |
| `A` | `.ai/tmp/audit-207-210.md` (signed Auditor report; gitignored and not shipped) |
| Task record | `.ai/tasks/done/207-audit-dependency-and-toolchain-upgrades_DONE.yaml` |
| Plan / roadmap | `.ai/plans/80-dependency-maintenance-batch.md`, `.ai/plans/codex/78-dependency-upgrade-roadmap.md` |
| Task-208 baseline | `docs/10-deployment/dependency-maintenance.md` |
| Manifests / locks | `pyproject.toml`, `uv.lock`, `package.json`, `package-lock.json`, `frontend/package.json`, `frontend/package-lock.json` |
| Images / compose | `docker/Dockerfile`, `docker/Dockerfile.frontend.dev`, `docker/docker-compose.yml`, `docker/docker-compose.test.yml` |

**Upstream sources — one per surface family.** Registry reads are dated 2026-12-03; a later reader must
re-fetch rather than trust a stale row.

| Surface family | Upstream source |
| --- | --- |
| Python packages (PyPI) | `https://pypi.org/project/<name>/`; JSON API `https://pypi.org/pypi/<name>/json` and `https://pypi.org/pypi/<name>/<version>/json` (e.g. `https://pypi.org/pypi/fastapi/0.165.1/json`) |
| Python lifecycle | `https://devguide.python.org/versions/` |
| npm packages | `https://registry.npmjs.org/<name>` (the document `npm view` reads); human page `https://www.npmjs.com/package/<name>` |
| npm lockfile / engines | `https://docs.npmjs.com/cli/v11/configuring-npm/package-lock-json`, `https://docs.npmjs.com/cli/v11/configuring-npm/package-json#engines` |
| TypeScript 7 and the dual compiler | `https://devblogs.microsoft.com/typescript/announcing-typescript-7-0/`; `https://registry.npmjs.org/@typescript%2Ftypescript6` |
| Vite / Vitest | `https://vitest.dev/guide/migration`; `https://registry.npmjs.org/vitest` |
| Node.js releases | `https://nodejs.org/dist/index.json`, `https://nodejs.org/en/about/previous-releases`, `https://raw.githubusercontent.com/nodejs/Release/main/schedule.json` |
| Docker images | Docker Hub tag API `https://hub.docker.com/v2/repositories/library/<repo>/tags/<tag>`; `https://raw.githubusercontent.com/docker-library/official-images/master/library/<repo>` |
| PostgreSQL | `https://www.postgresql.org/support/versioning/`, `https://www.postgresql.org/versions.json` |
| Redis | `https://redis.io/legal/licenses/`, `https://redis.io/docs/latest/operate/oss_and_stack/install/version-mgmt/` |
| nginx | `https://nginx.org/en/security_advisories.html`, `https://nginx.org/en/download.html` |
| Debian base | `https://www.debian.org/releases/bookworm/`; `https://wiki.debian.org/LTS` (bot-blocked in this session — mechanism unverified) |
| uv | `https://api.github.com/repos/astral-sh/uv/releases/latest`, `https://docs.astral.sh/uv/getting-started/installation/` |
| Scanner / updater docs (excluded surface, §2.2) | `https://trivy.dev/latest/docs/`, `https://docs.renovatebot.com/configuration-options/#minimumreleaseage` |

---

## Open questions for the Tech Lead

1. **FastAPI target** — *resolved 2026-12-03*: `0.165.0`, the roadmap-named release, which also clears the
   three-day floor (Decision 1).
2. **Legacy `column_types` date/datetime path** — *open*. Is it a supported feature to migrate (Polars 2
   route) or dead code to retire with its test? P-4 was skipped, so the answer is not in the evidence.
   Owner: Tech Lead with the P-4 data question (Decision 5).
3. **Frontend lock format** — *resolved 2026-12-03*: one deliberate `lockfileVersion` v2→v3 flip is
   authorised as a standalone commit after G1, with no dependency changes (Decision 2).
4. **Node line** — *resolved 2026-12-03*: Node 24 (Decision 3).
5. **Redis 8 licence** — *open*. Does the AGPLv3 option satisfy the product's distribution model? Owner:
   product/compliance (Decision 5). Gates the only path off the 7.4 line, whose own support horizon must be
   re-checked on redis.io before it is relied on.
6. **Debian base** — *resolved 2026-12-03*: stay on bookworm LTS to 2028-06-30 (Decision 4).

## Decisions (Tech Lead, 2026-12-03)

1. **FastAPI target: `0.165.0`.** The roadmap-named release, which also clears the three-day age floor.
2. **Frontend lock format.** One deliberate `lockfileVersion` v2→v3 flip is authorised as a **standalone
   commit after G1**, containing no dependency changes, with `npm ci`, `npm run build`, `npm run lint` and
   the frontend tests proving it. It must not be bundled with a dependency bump.
3. **Node line: Node 24.** It matches the host 24.15.0 and `@types/node` 24.x and satisfies the
   vitest/jsdom floors. Node 26 stays parked because it is unprobed.
4. **Debian base: stay on bookworm LTS to 2028-06-30.** A trixie move is a separate future decision.
5. **Kept open with named owners:**
   - legacy `column_types` census — Tech Lead, together with the P-4 data question;
   - Redis 8 licence — product/compliance owner;
   - the seven in-floor G1 candidates — implementation-time resolution, Tech Lead.

## Provenance

Produced by: **DeepSeek V4.1 Flash (Implementor)** — 2026-12-03.
Research slices: Python/native reviewer, JavaScript/TypeScript reviewer, runtimes/containers reviewer
(`P` / `J` / `R`), 2026-12-03. Probe programme: DeepSeek tester (`Q`), 2026-12-03.
Independently reviewed by: **Validator** (`V`, 2026-12-03) and the **deliverable reviewer** (`W`,
2026-12-03); all required corrections from `W` §6 were applied before commit.
Acceptance: **Codex** (verification owner, task 207).
