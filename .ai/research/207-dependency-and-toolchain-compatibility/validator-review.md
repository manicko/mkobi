# Task 207 — independent validation of the three research slices

Reviewer role: Validator (read-only). Date: **2026-12-03**. Branch `feat/react`.
Repository revision at review time: **`2f5fb848`** (all three slices cite `01829821`; see F4).
Nothing under version control was modified by this review; findings are evidence-only.

Verdict summary:

| Slice | Verdict | Basis |
|---|---|---|
| `matrix-python-native.md` | **Reliable with corrections** | Load-bearing code claims correct; the single "HARD" claim must be scoped to legacy/test reachability (F7). |
| `matrix-js-ts.md` | **Reliable** | Every executable claim I could re-read resolves; only line refs and one Node-scope sentence need correction (F6, F8). Strongest slice. |
| `matrix-runtimes-containers.md` | **Reliable** | All quoted digests match the files byte-for-byte; the `RepoDigests` finding is correct and contradicts the plan/audit (F1). One sub-table (Redis EOL) not independently re-verified (F11). |

Net: the Tech Lead **can** build a committed deliverable from these slices, subject to the corrections and the "must not state as fact" list below.

---

## 1. Spot-check results (evidence)

### 1.1 Python / Polars — confirmed

- `cast(pl.Date)` / `cast(pl.Datetime)` at `src/mkobi/data/loaders/loader.py:571` and `:573`, inside
  `try: ... except Exception as e: logger.warning(...)` at `:589-595`. Confirmed by file read.
- Failing test: **`tests/test_data_csv_loader.py:189-196`** (`test_apply_type_transformations_date`),
  asserts `result["date"].dtype == pl.Date`. (Slice said `192-198`; the config line is 192, the assertion 196 —
  same test, F5.)
- **Reachability correction (F7, material):** the loader cast path is *not* exercised by production ingestion.
  - `src/mkobi/workers/data_worker.py:718-723` builds `CSVLoader(config=LoaderConfig(max_file_size=...))` with **no
    `column_types`** and passes only separator/encoding, so `if self.config.column_types:` at `loader.py:197`
    is false and `_apply_type_transformations` is skipped.
  - `src/mkobi/data/processing/package_batch.py:779-788` likewise builds `LoaderConfig` without `column_types`.
  - The worker parses dates itself with `str.strptime(pl.Date, date_format)` at `data_worker.py:755`
    (legal in Polars 2). So the 2.x "HARD" failure is confined to the legacy `CSVLoader` unit test plus any
    future caller that configures `column_types` through the loader.
- `explode()` at `package_batch.py:249` followed by `.filter(pl.col("header").str.len_chars() > 0)` at `:250`.
  Polars 2.0 sets `empty_as_null=False` (empty list → 0 rows; `null` list → 1 row). The filter drops `null`
  rows in both versions, so per-column counts (`:251-256`) and `distinct_columns` (`:264`) are invariant.
  **The neutralisation analysis is correct.**
- Ingestion entry passes `engine="streaming"` explicitly at `loader.py:284`
  (`source.collect_batches(chunk_size=chunk_rows, engine="streaming")`). Confirmed.
- Bare `.collect()` sites across `src/`: exactly one real call, `loader.py:349` (plus a docstring mention at
  `:318`). `package_batch.py:665` is `raw.lazy()` consumed later through `checked_batches(engine="streaming")`,
  not a `.collect()`. **The "only one default-engine collect" claim holds.** It is live for large uploads:
  `load_csv` routes files above `lazy_threshold_mb` to `_read_csv_via_scan` (`loader.py:175-181`), which ends at
  `:349` — a SILENT-class risk, as the slice classifies it.

### 1.2 Docker / Compose pins — all exact

`docker/Dockerfile:16` node digest, `:37` and `:92` python digest, `:219` nginx digest,
`:74-75` and `:118-119` `UV_VERSION=0.11.16` + `UV_INSTALLER_SHA256=b9f9255…`, `docker-compose.yml:20`
and `docker-compose.test.yml:32` postgres, `docker-compose.yml:235` and `docker-compose.test.yml:70` redis,
`docker/Dockerfile.frontend.dev:7` floating `node:20-alpine` — every quoted string matches the repository.
`docker/docker-compose.b07.override.yml`: `mem_limit == memswap_limit == 5368709120`, `cpus: '4.0'`. Confirmed.

### 1.3 Image identity — the runtimes slice is right, the plan/audit are wrong

- `docker images --digests` on this daemon:
  `mkobi/app:local id=fdc759289612 digests=sha256:fdc759289612231…` (RepoDigest == image ID);
  same for `mkobi/rq-worker`, `mkobi/migrate`, `mkobi/nginx` (`380f11b2d338`).
- `docker info --format '{{.Driver}} {{json .DriverStatus}}'` → `overlayfs [["driver-type","io.containerd.snapshotter.v1"]]`.
- `postgres:<none>` / `redis:<none>` carry digests. `mkobi/nginx:local` exists.
  → **runtimes §8.1 verified; `80-…-batch.md:62-64` and `audit-207-210.md` §4.2/§6 ("no RepoDigests") are wrong
  for this daemon** (F1).

### 1.4 JS / TS — confirmed

- Root `package.json`: 7 devDependencies, **no `scripts`**, no `engines`/`workspaces`. Frontend: 20 deps + 20 dev.
- Locks: root `package-lock.json` `lockfileVersion 3`, **65 keys (64 entries)**; frontend `lockfileVersion 2`,
  **659 keys (658 entries)**, 13,322 lines, 523,719 bytes, **609-entry legacy `dependencies` tree**.
- `typescript-eslint` 8.59.2 installed peer: `typescript: ">=4.8.4 <6.1.0"`, `eslint: "^8.57.0 || ^9 || ^10"`. Confirmed.
- `ts-morph` vendored compiler `node_modules/@ts-morph/common/dist/typescript.js` = **9,143,384 bytes**. Confirmed.
- `Makefile.ps1`: no `ts-morph|ts-node|tsx` matches; npm reached only via `--prefix frontend`
  (`:1083`, `:1087`, `:1101`, `:1905`).
- **Gate environment:** `Invoke-FeLint`/`Invoke-FeTest` run `npm --prefix frontend …` on the **host**
  (no `docker compose`), i.e. Node 24.15.0 / npm 11.12.1. `Invoke-Check` = lint + typecheck + fe-lint +
  fe-test + migration-check; **`tsc -b` is not in `check`** (it is inside `npm run build`). So the TS7
  "green build, red `check`" shape is real, and it was reproduced on the same host toolchain that runs the gate.

### 1.5 Arithmetic — reconciles

`82 = 23 runtime + 12 dev (Python) + 7 root npm + 20 frontend deps + 20 frontend dev`, with the 2 build
requirements (`setuptools`, `wheel`) separate — exactly roadmap 78:7. `uv.lock` = 78 `[[package]]` records,
`revision = 3`. No cross-slice numeric conflict found (`redis` client 8.0.0, `rq` 2.9.1, `asyncpg` 0.31.0,
`uv` 0.11.16, host Node 24.15.0 all agree between slices). No package is present in one slice and silently
absent from another.
**Presentation risk:** the Python slice's own total is "37" (incl. 2 build reqs). A reader can mis-add 37+7+40=84.
The deliverable must print the 35+7+40 decomposition explicitly.

### 1.6 Upstream facts (official sources fetched this review)

| Claim | Source fetched | Result |
|---|---|---|
| nginx 1.27.5 inside 7 quoted CVEs | nginx.org/en/security_advisories.html | **All 7 match** exactly ("Not vulnerable / Vulnerable" ranges). Also stable 1.30.8, mainline 1.31.10. |
| FastAPI 0.165.1: unconditional `opentelemetry-api>=1.44.0`, `starlette>=1.6.0`, `requires_python>=3.11` | pypi.org/pypi/fastapi/json | **Confirmed** (`opentelemetry-api` has no `extra ==` marker). |
| Polars 2: streaming default, `read_csv`→`scan_csv`, string→temporal removed, `explode` `empty_as_null=False`, `is_in` strict, group_by order unspecified | docs.pola.rs/releases/upgrade/2/ | **Confirmed**, each section verbatim. |
| SQLAlchemy 2.1.9 (2026-11-16), greenlet behind `[asyncio]`, psycopg default, autoflush unconditional, `Row`, `filter_by` | docs.sqlalchemy.org/en/21/changelog/migration_21.html | **Confirmed**. |
| Node 20 EOL 2026-04-30; 24 Krypton maint 2026-10-20 / EOL 2028-04-30; 26 Lithium EOL 2029-04-30 | nodejs/Release/schedule.json | **Confirmed** exactly. |
| TS 7.0 no API; `@typescript/typescript6`/`tsc6`; alias recipe; embedded langs unsupported; released 2026-07-08 | devblogs.microsoft.com/…/announcing-typescript-7-0 | **Confirmed** verbatim. |
| npm 12.2.3 latest; engines `^22.22.2 \|\| ^24.15.0 \|\| >=26` | registry.npmjs.org/npm/latest | **Confirmed** (note: excludes Node 20). |
| PG 18.7 EOL 2030-11-14; 19.0 released 2026-11-19, EOL 2031-11-19 | postgresql.org/versions.json | **Confirmed**. |
| asyncpg 0.32.0 (2026-10-06) is first to "Support PostgreSQL 19 (#1379)"; 0.31.0 has no such entry | api.github.com MagicStack/asyncpg/releases | **Confirmed**. |
| Redis 7.4 = RSALv2/SSPLv1; ≥8.0.0 = RSALv2/SSPLv1/AGPLv3; modules integral | redis.io/legal/licenses | **Confirmed** (licence only — see F11 for EOL). |

---

## 2. Findings table

| # | Severity | Slice / doc | Finding | Evidence |
|---|---|---|---|---|
| F1 | **High** | plan 80:62-64, audit 207-210 §4.2/§6 | "Project-built images have no `RepoDigests`" is **false on this daemon**. Runtimes §8.1 correct. Task 208 identity code must not assume empty `RepoDigests`. | `docker images --digests`; `docker info` → containerd snapshotter. |
| F2 | **Medium** | audit §4.6, plan 80 R6 | "Frontend v2 lock rewrites to v3 on first regeneration" is overbroad. JS slice measured rewrite only on full re-resolution (`npm update` / lock-less), not `npm ci`/one-package bump. Structural basis confirmed (609-entry legacy tree). | JS slice §e.1; lock inspection (13,322 lines). |
| F3 | **Medium** | roadmap 78:13 | "Docker daemon rejected base image inspection / npm unverified" is stale. Daemon answers; only the *bundled* npm value stays inferred (P3). | runtimes §7; `docker info` works. |
| F4 | **Low** (process) | all 3 slices | Stale revision `01829821`. HEAD advanced to `2f5fb848` (docs/config + task-208 scan commit). None of the intervening commits touch `loader.py`, `package_batch.py`, `data_worker.py`, `Dockerfile`, `pyproject.toml`, npm manifests or the locks, so the conclusions stand — but the deliverable must state the revision it read or re-pin. | `git log --oneline 01829821..HEAD`; `git diff --stat`. |
| F5 | **Low** | python slice | Line-ref drift: failing test is `189-196` not `192-198`; `strptime` is `data_worker.py:755` not `749-760`; uv ARGs are `:74-77`, `:118-121`. | file reads. |
| F6 | **Low** | js slice | Makefile high-line refs stale by ~21 lines: `npm … ci` is `:1905` (not `:1884`); `:1101` (not `:1100…`). `fe-lint :1083` / `fe-test :1087` are correct. | `Select-String npm` on `Makefile.ps1`. |
| F7 | **Medium** | python slice | The Polars Date-cast "HARD" failure must be stated as **legacy-loader + unit-test only**, not ingestion-breaking. Worker and batch build `LoaderConfig` without `column_types`. | `data_worker.py:718-723`; `package_batch.py:779-788`; `loader.py:197`. |
| F8 | **Medium** | js slice §c | "Vitest 5 drops Node 20, which both frontend images run" mis-scopes the risk: the `fe-test`/`fe-lint` **gate runs on host Node 24.15.0**, not in the image. Node-20 only constrains the build/dev images (and vite 8's `^20.19` is satisfied by 20.20.2). | `Makefile.ps1:1082-1088`; `docker/Dockerfile:16`; vite engines. |
| F9 | **Medium** | python slice b1 f2 | Polars OOC "80% RAM / 64 GB disk" is vendor-blog level (slice itself marks MEDIUM). Do not publish as a fact; confirm with `POLARS_OOC_LOG_METRICS=1` in P-3. | upgrade guide has no OOC-defaults section; slice §(f) item 2. |
| F10 | **Low** | python slice b2 #2 / P-2 | "gzip/file-like is untested-by-doc" is slightly overstated: the 2.0 guide documents "Do not reset seek position when scanning from file-like objects". `gzip.open(...)` starts at position 0, so the change is benign — say *reasoned*, not *undocumented*. | upgrade guide, "file-like objects" section. |
| F11 | **Medium** | runtimes §5.1 | Redis **licence** verified; the Redis **minor EOL table** (7.4 2029-12-01, 8.0 2026-12-01, 8.2 2030-09-01, 8.4 2026-08-10, 8.6 2026-11-25) was **not** independently fetched this review. Re-check the redis.io version-management page before publishing those dates. | only redis.io/legal/licenses fetched. |
| F12 | **Low** | python slice a1 #1 | FastAPI 0.165.1 was uploaded 2026-12-03 — under the repo's own 3-day age floor (roadmap line 41). Either pin 0.165.0 or record the exception. | roadmap 78:29 names 0.165.0. |
| F13 | **Info** | process | JS slice ran `npm install`/builds only in `Temp\opencode\207-lock\*`; **no repository mutation** detected. | `git diff --exit-code` on all 3 locks = 0; lock mtimes 2026-05-20 / 2026-11-26 / 2026-10-23; `frontend/dist` and both `node_modules` mtimes 2026-11-28 (all before 2026-12-03). |

### Not independently re-verified (do not upgrade confidence)
- Polars OOC default values (F9).
- FastAPI per-release breaking changes c4 (0.149.0/0.150.0/0.152.0/0.160.0/0.162.0) — cited but not re-read here.
- Python devguide EOL dates (3.12/3.13/3.14/3.15) — cited, not re-fetched.
- Redis minor EOL dates (F11).
- Bundled npm in `node:20-alpine` = 10.8.2 — inference; P3 required.

---

## 3. Contradictions found (and who is wrong)

1. **RepoDigests.** `80-…-batch.md:62-64` + `audit-207-210.md` §4.2/§6 say project images have none.
   `matrix-runtimes-containers.md` §8.1 says they carry `repo@<image-ID>` under the containerd store.
   **The plan/audit are wrong; the slice is right** (observed on this daemon).
2. **Lock format rewrite.** audit §4.6 / plan R6 say "on first regeneration". JS slice says only under full
   re-resolution. **The audit/plan are overbroad; the slice is right** (structural cause confirmed).
3. **Daemon availability.** roadmap 78:13 says inspection rejected; runtimes §7 and observation show it works.
   **Roadmap is stale.**
4. **FastAPI version.** roadmap 78:29 "0.165.0" vs slices "0.165.1". Not a conflict — 0.165.1 is newer (same day).
5. No contradiction between the three slices' shared numbers (Node/npm/uv/redis/rq/asyncpg all consistent).

---

## 4. Rollout / dependency impact of the corrections

- F1 changes **task 208's contract**, not 207's research: the scanner's identity step must accept a populated
  `RepoDigests` and must not treat it as proof of a registry push. This is a **task-208 requirement**, and the
  plan text must be corrected before 208 is executed.
- F2/F12 change **task 209's** "no broad lock churn" and age-floor expectations: the mitigation must name the
  command, and FastAPI must respect the 3-day floor.
- F4 is harmless for 207 (drift does not touch graded files) but the committed research doc should pin the
  revision it was built from.

## 5. Execution validation

- The probes defined in each slice are correctly anchored to **functions/targets**, not lines, and remain
  applicable at `2f5fb848`. Nothing in the drift invalidates a probe.
- The dependency order is sound: P-1/P-2 (Polars) are independent; P-3 needs the single serial Docker slot
  (roadmap 78:71) and is correctly isolated (disposable worktree, `--frozen`); P-5 (`--dry-run` first) is
  safe; P3 (image npm) is the only input that cannot be settled without a pull.
- **Gating dependency:** the Node-24/26, npm-12 and TS7 recommendations depend on P3 (image-bundled npm) and on
  reproducing the TS7 eslint crash under the image toolchain; if P3 is skipped, those recommendations are
  *unsupported* and must be marked "pending probe", not adopted.

## 6. Claim hygiene — what the deliverable MUST NOT state as fact

1. "Project-built images have no `RepoDigests`." (False here.)
2. "The frontend v2 lock rewrites to v3 on the next write / first regeneration." (Only on full re-resolution.)
3. "Polars 2 breaks ingestion through the string→Date cast." (Legacy loader + one unit test only.)
4. "Polars 2 removes/limits gzip or file-like reads." (It does not; only seek position is no longer reset.)
5. "Polars spills at exactly 80% of container RAM / 64 GB." (Blog-level; label MEDIUM until P-3.)
6. "asyncpg 0.31.0 cannot talk to PostgreSQL 19." (Only that 0.32.0 is the first to *advertise* support.)
7. "Vitest 5 / jsdom 31 are blocked by Node 20" — scope to the *images*; the test gate runs on host Node 24.
8. "FastAPI 0.165.1 is the approved target." (Sub-3-day release; respect the age floor or record the exception.)
9. Any specific TS7 speedup figure (the 4.6–5.2 s `tsc -b` was host-load-dependent; no TS6 baseline measured).
10. Any Redis **EOL date** not re-checked against redis.io's version-management page (F11).

## 7. Process integrity — conclusion

The JS/TS slice's scratch-copy isolation is **genuine**: the three lockfiles are byte-identical to HEAD, and
`frontend/dist`, `frontend/node_modules` and root `node_modules` all have mtimes before the verification date.
No tracked file and no build output in the repository was written by that slice. The measurements are
trustworthy **within that environment**, with the standing caveat (already stated by the slice) that npm
peer-resolution warnings and lock behaviour are npm-11.12.1-specific and must be reproduced under the image
npm (P3) before any npm/Node recommendation hardens.

Signed: Validator
Date: 2026-12-03
