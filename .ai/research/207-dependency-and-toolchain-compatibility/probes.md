# Task 207 — probe results (P2–P5)

Probe tester record. Evidence-only round: no commit, no tracked file edited, no manifest/lock/`.env`
change. Every command below ran in one disposable worktree outside the repository, except the
post-run integrity checks in the producing checkout.

| Item | Value |
| --- | --- |
| Repository | `C:\py_dev\mkobi`, branch `feat/react` |
| Revision at probe start (main checkout) | **`b894c5c9`** (`git rev-parse --short HEAD`) |
| Revision probed (worktree) | **`b894c5c9`**, detached |
| Worktree | `C:\Users\Om\AppData\Local\Temp\opencode\mkobi-207-probe` (`git worktree add --detach … b894c5c9`) |
| Probe date | 2026-12-03 |
| Host runtime | Node **v24.15.0**, npm **11.12.1**, uv **0.11.28** (`ebf0f43d7 2026-07-07`), Python **3.14.0**, Docker **29.9.2 / 29.9.2**, Docker Compose **v5.6.1** |
| Main checkout status before probe | `?? .ai/plans/80-dependency-maintenance-batch.md` only (another agent's untracked plan; not mine) |
| Pre-existing containers | `mkobi-app-1` (**unhealthy** at start; healthy when checked later, restarted by another session, not by this probe), `mkobi-db-1`, `mkobi-redis-1`, `mkobi-rq-worker-1`, `mkobi-frontend-1`, plus foreign `buildx_buildkit_default` and a foreign service |

Locked inputs at `b894c5c9` (sha256 of the Windows/CRLF checkout files; hashes are comparable only within
this checkout, not against the LF blob in Git):

| File | sha256 |
| --- | --- |
| `frontend/package-lock.json` | `254FE00FDE6851454245B98A869E47333D7739BE47270F9650D8A13BB0B6296E` (537,040 bytes, `"lockfileVersion": 2`) |
| `package-lock.json` | `4834790F0C73D2837067477844BDFBAFC6808BD9574FB9241A12FEECFFC2F298` (`"lockfileVersion": 3`) |
| `frontend/package.json` | `A21BF824FA80B5E2308EA5DE885B73AD7151BB64CE6C97F447B1A35D3D614B55` |
| `package.json` | `F523254EAB43CDFC5E1C43B354AF68151097C66200E2F46236F7196816267F75` |
| `uv.lock` | `9D77DDADA3FE45A65829E05A64CFEBC99FEEDC7962467884AE5C2162651C616B` |
| `pyproject.toml` | `FCDEF23C8CD3704367653C7F94E421F3D53118ABD537AB1B0C36D1DBA7FB7F64` |

None of the six files changed during the whole probe session (each hash re-read at the end; see §7).
The committed blob of `frontend/package-lock.json` is `523,719` bytes (`git cat-file -s`); the checkout
file is `537,040` bytes because Git checks it out with CRLF.

---

## 1. P2 — stock Node 24.15.0 / npm 11.12.1 baseline

Commands ran in the worktree. `node --version` → `v24.15.0`; `npm --version` → `11.12.1`.

### 1.1 Root workspace

```
npm ci
  → exit 0
    added 38 packages, and audited 39 packages in 4s
    5 vulnerabilities (1 low, 2 moderate, 2 high)
```

`package-lock.json` sha256 before = after (`4834790F…C2F298`). Log: `probe-p2-root-npm-ci.log`.

### 1.2 Frontend workspace (`frontend/`)

| Step | Command | Exit | `frontend/package-lock.json` sha256 after | Notes |
| --- | --- | --- | --- | --- |
| install | `npm ci` | **0** | `254FE00F…B6296E` (unchanged) | `added 628 packages, and audited 629 packages in 1m`; `25 vulnerabilities (1 low, 13 moderate, 8 high, 3 critical)`; no `EBADENGINE` warning; still `"lockfileVersion": 2` |
| typecheck+bundle | `npm run build` (`tsc -b && vite build`) | **0** | unchanged | `✓ built in 10.04s` |
| lint | `npm run lint` (`eslint .`) | **0** | unchanged | no output |
| focused test | `npx vitest run --coverage.enabled=false src/features/auth/model/__tests__/errorMessages.test.ts` | **0** | unchanged | `Test Files 1 passed (1)` / `Tests 1 passed (1)`, 2.83 s, vitest 4.1.7 |

A second pristine pass (`npm ci` → build → lint → vitest, sampling the hash after **each** command)
produced `254FE00F…B6296E` at every boundary and `require('typescript/package.json').version === '6.0.3'`.
Logs: `probe-p2-fe-npm-ci.log`, `probe-p2-fe-build.log`, `probe-p2-fe-build-pristine.log`,
`probe-p2-fe-lint.log`, `probe-p2-fe-vitest.log`, `-pristine` variants.

### 1.3 Lockfile-format question (explicit answer)

* **`npm ci` left the `lockfileVersion: 2` lock byte-identical.** Before = after =
  `254FE00F…B6296E`, still `"lockfileVersion": 2`, still 537,040 bytes (CRLF checkout).
  No v2→v3 rewrite, no `EBADENGINE`.
* **A no-op `npm install --package-lock-only` does not touch the version field.** It printed
  `up to date, audited 629 packages in 5s`, exit 0, and left the file **byte-identical**
  (`254FE00F…B6296E`, 537,040 bytes, still `"lockfileVersion": 2`). Log: `probe-p2-fe-lock-noop.log`.
* Therefore the audit §4.6 / plan-80 R6 wording "rewrites to v3 on first regeneration" is **not
  reproduced for `npm ci`, the build, lint, vitest, or a no-op lock refresh**. Only full
  re-resolution (`npm update`, or resolving with no lock present) flips the format — the JS slice's
  measurement, not contradicted here.

---

## 2. P3 — npm inside the digest-pinned builder (closes roadmap 78:13)

Reference, verbatim from `docker/Dockerfile:16`:

```
node:20-alpine@sha256:fb4cd12c85ee03686f6af5362a0b0d56d50c58a04632e6c0fb8363f609372293
```

```
docker run --rm node:20-alpine@sha256:fb4cd12c…293 sh -c 'node --version; npm --version'
  → v20.20.2
    10.8.2
    exit 0
```

**Result:** the image carries Node **v20.20.2** and npm **10.8.2**. This matches the runtimes slice's
*inference* (`nodejs/dist/index.json` + build history) exactly, so that row moves from MEDIUM inference
to measurement. The image was pulled by this probe and is now cached in the shared store as
`node@sha256:fb4cd12c…` (untagged; deliberately not removed, it is the base the 208 image build needs).
Log: `probe-p3-node20-image.log`.

Consequence worth carrying into the matrix: the image npm is **10.8.2**, i.e. different from the host
gate npm (11.12.1); the P2 lock findings above are therefore host-npm-specific unless re-run in-image.

---

## 3. P4 — TypeScript 7 in isolation

Baseline in the worktree before any TS change: `frontend` lock resolves **typescript 6.0.3**
(root lock too), `npm run build`/`lint`/vitest all exit 0 (§1.2).

### 3.1 (a) Naive single bump

```
npm install --no-save typescript@7.0.2
  → exit 0
    npm warn ERESOLVE overriding peer dependency
    npm warn   peer typescript@">=4.8.4 <6.1.0" from @typescript-eslint/eslint-plugin@8.59.2
    added 10 packages, removed 9 packages, changed 1 package, and audited 630 packages in 8s
```

`--no-save` left `frontend/package.json` and `frontend/package-lock.json` **byte-identical**
(same sha256 as §0). Module probe:

```
node -e "const ts=require('typescript'); console.log(Object.keys(ts), ts.version, ts.Extension)"
  → [ 'version', 'versionMajorMinor' ] 7.0.2 undefined
npx tsc --version → Version 7.0.2
```

| Check | Command | Exit | Result |
| --- | --- | --- | --- |
| typecheck | `npx tsc -b --force` | **0** | no output |
| typecheck negative control | inject `export const probeValue: number = 'not a number';` in `src/__probe_typecheck.ts`, `npx tsc -b --force`, remove file | **1** | `src/__probe_typecheck.ts(1,14): error TS2322: Type 'string' is not assignable to type 'number'.` — proves the check really ran; restored run exit 0 |
| build | `npm run build` | **0** | `✓ built in 9.24s` |
| lint | `npm run lint` | **2** | see verbatim failure below |
| focused test | `npx vitest run …errorMessages.test.ts` | **0** | 1 file / 1 test passed |

Verbatim lint failure (`probe-p4a-lint.log`):

```
Oops! Something went wrong! :(

ESLint: 10.3.0

TypeError: Cannot read properties of undefined (reading 'Cjs')
    at Object.<anonymous> (…\frontend\node_modules\typescript-eslint\node_modules\@typescript-eslint\typescript-estree\dist\create-program\shared.js:59:18)
```

### 3.2 (b) Microsoft dual arrangement

```
npm install --no-save "typescript@npm:@typescript/typescript6@^6.0.2" "@typescript/native@npm:typescript@^7.0.2"
  → exit 0
    added 11 packages, removed 9 packages, changed 1 package, and audited 632 packages in 7s
```

```
require('typescript/package.json').version      → 6.0.2
require('@typescript/native/package.json').version → 7.0.2
node_modules/.bin: tsc, tsc6
npx tsc  --version → Version 7.0.2
npx tsc6 --version → Version 6.0.3
```

| Check | Command | Exit | Result |
| --- | --- | --- | --- |
| typecheck | `npx tsc -b --force` | **0** | no output |
| build | `npm run build` | **0** | `✓ built in 9.14s` |
| lint | `npm run lint` | **0** | no output |
| focused test | `npx vitest run …errorMessages.test.ts` | **0** | 1 file / 1 test passed |

**Files changed for (b): none.** `frontend/package.json`, `frontend/package-lock.json`,
`tsconfig*.json`, `vite.config.ts`, `eslint.config.js` and `Makefile.ps1` were never edited; both
hashes are unchanged from §0. Only `node_modules/` state differed (`--no-save`). A real adoption would
of course have to add the two alias entries to `frontend/package.json` (and regenerate that lock); the
probe applied **no** manifest diff, therefore `git diff` in the worktree was empty.
Logs: `probe-p4a-*`, `probe-p4b-*`.

Not probed: the same two arrangements under the **image** npm 10.8.2 (P3 value). The gate
(`fe-lint`/`fe-test`) runs on the host toolchain measured here; the in-image variant remains open.

---

## 4. P5 — Polars 2.2.0 against the stock 1.41.2 baseline

### 4.1 Baseline environment

```
uv sync --frozen          → exit 0
uv run --no-sync python -c "import polars, sys; …"
  → python 3.13.14
    polars 1.41.2
```

Note: `uv sync --frozen` selected **CPython 3.13.14** for the worktree venv (not the host's 3.14.0),
consistent with `requires-python = ">=3.12"`. The image is 3.12.15, so neither host value equals the
image interpreter. `polars-runtime-32` resolved to `1.41.2`. `uv.lock` untouched
(`9D77DDAD…1C616B` before and after).

### 4.2 Services used

Host tests need PostgreSQL + Redis (`tests/conftest.py` defaults to `localhost:15434`, DB `bidb_test`,
`RECREATE_TEST_DB=true`). An **owned** stack was started from `docker/docker-compose.test.yml` with a
dedicated project name and non-default ports; the shared dev stack was not touched:

```
docker compose -p mkobi-207-probe -f docker/docker-compose.test.yml up -d test-db test-redis
  (TEST_DB_HOST_PORT=25434, TEST_REDIS_HOST_PORT=26379)
→ postgres 18.6 (Debian 18.6-1.pgdg12+2), redis-server v=7.4.11, both healthy
```

Receipt for both versions: `probe-server-versions.log` — the same digest pins from `docker/docker-compose.yml`
run directly with `postgres --version` and `redis-server --version` (resolved from the local store, no pull,
shared stacks untouched).

Fixture gap recorded and worked around, not hidden: the host has **no `libmagic`**, so
`import magic` fails (`ImportError: failed to find libmagic`) and two modules could not even collect.
A probe-local copy was used without installing into the project venv:
`uv pip install --target C:\…\Temp\opencode\207-magic-bin python-magic-bin` (0.4.14), then
`MAGIC=<…>\magic\libmagic\magic.mgc` and `libmagic.dll` copied to the worktree root.
`magic.from_buffer(b'%PDF-1.4', mime=True)` → `application/pdf`.

### 4.3 Modules run, and why

| Module | Why it is in the set |
| --- | --- |
| `tests/test_data_csv_loader.py` | the named minimum: CSV/gzip reader, `column_types` → `Date`/`Datetime` casts, blank handling, scan/lazy dispatch |
| `tests/test_data_validator.py` | input validation around the reader (blank/format classification) |
| `tests/test_data_transformations.py` | transformation layer used by ingestion, incl. stored aggregate values |
| `tests/test_aggregation_service.py` | aggregation consumers of loaded frames |
| `tests/dashboard_packages/test_batch_preparation.py` | `prepare_batch` entry, source/eligible/excluded counts, blank flags |
| `tests/dashboard_packages/test_batch_blank_diagnostics.py` | blank diagnostics contract (affected rows/blank cells/columns/samples) |
| `tests/dashboard_packages/test_batch_null_aggregates.py` | null aggregates + coverage object publication |
| `tests/dashboard_packages/test_batch_lazy_loader.py` | lazy/streaming batch reader path |
| `tests/dashboard_packages/test_theiss_preprocessing.py` | `map_batches` barrier args, strict `is_in` surface |
| `tests/dashboard_packages/test_theiss_numeric_input.py` | numeric coercion / numeric-input contract |

Command (identical for both versions; cwd = worktree root):

```
uv run --no-sync pytest -q --no-cov -p no:randomly <the ten modules above>
```

### 4.4 Baseline (polars 1.41.2) — **443 passed, 0 failed, exit 0** (100.93 s)

```
collected 443 items
… 443 passed in 100.93s (0:01:40)
```

Intermediate state without the owned services is recorded too, because it explains the fixture
environment and shows every error was a connection error, never an assertion: `393 passed, 6 errors`
(8-module run; `ConnectionRefusedError [WinError 1225]`) and `33 passed, 11 errors` (the two blank/null
modules; same error), with 2 collection errors (`ImportError: failed to find libmagic`) before the
magic workaround. Logs: `probe-p5-baseline.log`, `probe-p5-baseline-partial.log`,
`probe-p5-baseline-blank-null.log`, `probe-p5-baseline-db.log`.

### 4.5 Candidate install (no lock change)

```
uv pip install --python .\.venv\Scripts\python.exe "polars==2.2.0"
  → exit 0
    Uninstalled 2 packages: polars==1.41.2, polars-runtime-32==1.41.2
    Installed   2 packages: polars==2.2.0,   polars-runtime-32==2.2.0   (polars-runtime-32 48.9 MiB)
uv run --no-sync python -c "import polars; print(polars.__version__)" → 2.2.0
```

`uv.lock` sha256 before = after (`9D77DDAD…1C616B`); `pyproject.toml` untouched.
Log: `probe-p5-polars-install.log`.

### 4.6 Candidate (polars 2.2.0) — **1 failed, 442 passed, exit 1** (88.43 s)

Single failure, exactly the predicted one (`probe-p5-candidate-db.log`):

```
____ TestCSVLoaderTypeTransformations.test_apply_type_transformations_date ____

    def test_apply_type_transformations_date(self):
        """Test date type transformation."""
        df = pl.DataFrame({"date": ["2023-01-01", "2023-01-02"]})
        config = LoaderConfig(column_types={"date": "date"})
        loader = CSVLoader(config=config)

        result = loader._apply_type_transformations(df)
>       assert result["date"].dtype == pl.Date
E       assert String == Date
E        +  where String = shape: (2,)\nSeries: 'date' [str]\n[\n\t"2023-01-01"\n\t"2023-01-02"\n].dtype
E        +  and   Date = pl.Date

tests/test_data_csv_loader.py:196: AssertionError
------------------------------ Captured log call ------------------------------
WARNING  mkobi.data.loaders.loader:loader.py:590 Failed to transform column 'date' to type 'date': casting from string to date is not supported.
It was removed in Polars 2.0. Use `str.to_date()` instead.

This error occurred in the following expression:
	col("date").strict_cast(Date)
```

**Prediction confirmed at the loader sites and the cited test line.**

* `src/mkobi/data/loaders/loader.py:571` → `df.with_columns(pl.col(column_name).cast(pl.Date))` raises;
  swallowed by `except Exception` at `:589` (log line `:590`), so the column stays `Utf8`.
* `src/mkobi/data/loaders/loader.py:573` → `cast(pl.Datetime)` behaves identically but has **no test**.
  Direct probe under 2.2.0 (no code edit, `_apply_type_transformations` called with
  `{"dt": "datetime"}`) → `dtype after: String` and
  `Failed to transform column 'dt' to type 'datetime': casting from string to datetime is not supported. It was removed in Polars 2.0. Use str.to_datetime() instead.`
  Log: `probe-p5-datetime-site.log`.
* The failing test is `tests/test_data_csv_loader.py:189-196` (assertion at `:196`), not `:192-198`;
  the Validator's F5 correction is right.

Everything else in the set is green under 2.2.0, including the blank-diagnostics and null-aggregate
contract modules (with the owned DB) and the **9 gzip-related loader tests** (all passed; the gzip
file-like dispatch is therefore working, not broken). That matches the Validator's F7 scoping: this is
a legacy `CSVLoader`/unit-test failure, not an ingestion-wide failure — production `LoaderConfig`
call sites do not pass `column_types` (verified in the slices, not re-run here).

### 4.7 Bounded two-member import (`_18`/`_19`) — **skipped**

Reason, verbatim in effect: the assignment allows the pair only if "the candidate clears the unit-level
checks". The candidate does **not** clear them — it fails
`tests/test_data_csv_loader.py::TestCSVLoaderTypeTransformations::test_apply_type_transformations_date`
(§4.6). A failure is the finding; the pair is therefore skipped rather than run on a failing candidate.
Consequently `POLARS_OOC_LOG_METRICS=1`, peak RSS, spilled bytes and the 5 GiB/no-swap envelope were
**not** measured, and no OOC-default claim (vendor-blog-level, Validator F9) is confirmed or refuted here.
A Tech Lead may still authorize the pair with the known one-test failure as context; it was not run.

Also not run: the second (reverse-version) pass, `ruff`/`mypy` bumps and P-5 framework-family probes —
outside this round's probe list.

---

## 5. Result table

| Probe | Result | Observed versions |
| --- | --- | --- |
| P2 root `npm ci` | **PASS** — exit 0, 38 packages, root lock byte-identical | node v24.15.0 / npm 11.12.1 |
| P2 frontend `npm ci` | **PASS** — exit 0, 628 packages, v2 lock byte-identical, no `EBADENGINE` | 25 vulns (1 low, 13 mod, 8 high, 3 crit) |
| P2 `npm run build` | **PASS** — exit 0, `✓ built in 10.04s` | typescript 6.0.3, vite 8.0.10 |
| P2 `npm run lint` | **PASS** — exit 0 | eslint 10.3.0 |
| P2 focused vitest | **PASS** — 1 file / 1 test | vitest 4.1.7 |
| P2 no-op `npm install --package-lock-only` | **PASS** — exit 0, lock byte-identical, still `lockfileVersion: 2` | npm 11.12.1 |
| P3 pinned builder npm | **PASS (closes 78:13)** | node **v20.20.2**, npm **10.8.2** |
| P4a single TS 7.0.2 | **PARTIAL** — tsc 0, build 0, vitest 0, **lint 2** (`TypeError … 'Cjs'`), no repo files changed | typescript 7.0.2 |
| P4b dual compiler | **PASS** — tsc 0, build 0, **lint 0**, vitest 0, **zero file changes** | `typescript` 6.0.2 (`tsc6` 6.0.3), `@typescript/native` 7.0.2 |
| P5 baseline polars | **PASS** — 443 passed, exit 0 | polars 1.41.2 / runtime 1.41.2, CPython 3.13.14 |
| P5 candidate polars | **FAIL (finding)** — 1 failed / 442 passed, exit 1 | polars 2.2.0 / runtime 2.2.0 |
| P5 bounded `_18`/`_19` pair | **SKIPPED** — candidate did not clear the unit-level checks | — |

---

## 6. Claims from the research slices: confirmed / refuted

**Confirmed by measurement**

1. Image-bundled npm is **10.8.2** with Node **20.20.2** (runtimes §1.3 inference → fact; roadmap 78:13 closed).
2. `npm ci` does not rewrite the frontend v2 lock; a no-op `npm install --package-lock-only` does not
   either (JS slice §e.1; Validator F2). Audit §4.6 / plan R6 wording stays overbroad.
3. Single TS 7.0.2 gives **green build, red `check`**: `tsc -b` exit 0 (negative control exit 1 with
   `TS2322`), `vite build` exit 0, `eslint` exit 2 with
   `TypeError: Cannot read properties of undefined (reading 'Cjs')` from
   `@typescript-eslint/typescript-estree`. `require('typescript')` exposes only
   `['version','versionMajorMinor']` (JS slice §b.5).
4. Dual arrangement is green on all four commands with **no config or manifest edits**, `tsc` 7.0.2,
   `tsc6` 6.0.3, and the 6.0.x API restored under `require('typescript')` (6.0.2) (JS slice §b.5).
5. Polars 2.2.0 fails exactly `tests/test_data_csv_loader.py:196` through the removed string→`Date`
   cast at `loader.py:571`, silently swallowed by the `except Exception` at `:589`; the `Datetime` site
   at `:573` fails identically and has no test (Python slice b2 #3; Validator F5/F7 scoping).
6. The other named ingestion/blank/null modules pass under 2.2.0, so the blast radius is the legacy
   loader path, not package-batch ingestion (Validator F7, F10: gzip/file-like reads still work —
   9 gzip loader tests passed).

**Refuted / needs restating**

7. "Frontend lock rewrites v2→v3 on first regeneration" — not reproduced for `npm ci`, build, lint,
   vitest or a no-op lock refresh (§1.3). It is a full-re-resolution behaviour.
8. "Node/npm baseline must be validated in the image to say anything" — the P2 baseline above is a
   **host** baseline (npm 11.12.1); the image runs npm 10.8.2, so lock/peer behaviour in-image remains
   untested. Do not present P2 as an image result.
9. Any claim that Polars 2.2.0 breaks ingestion wholesale — refuted for the 10-module set: exactly one
   failure, in a legacy loader unit test.

**Not settled here (still open)**

10. TS 7 eslint behaviour under the image npm 10.8.2.
11. Polars OOC defaults / resource envelope on `_18`/`_19` (pair skipped).
12. Peer-resolution warning behaviour of npm 12 / Node 26 (out of this round's probe list).

---

## 7. Cleanup and integrity

```
docker compose -p mkobi-207-probe -f docker/docker-compose.test.yml down -v
  → containers mkobi-207-probe-test-db-1 / -test-redis-1 Removed
    volumes  mkobi-207-probe_test_postgres_data / _test_redis_data Removed
    network  mkobi-207-probe_test_network Removed
docker ps -a --filter name=mkobi-207-probe   → (empty)
docker volume ls --filter name=mkobi-207-probe → (empty)
docker network ls --filter name=mkobi-207-probe → (empty)

git worktree remove --force C:\Users\Om\AppData\Local\Temp\opencode\mkobi-207-probe  → exit 0, path gone
Remove-Item C:\…\Temp\opencode\207-magic-bin  → removed
```

Left in place deliberately: the pulled `node@sha256:fb4cd12c…` image in the shared store (P3 artefact and
the base the 208 image build needs). No container, network or volume from this probe remains.

Worktree tracked state before removal: `git status --porcelain=v1 -uno` → **empty** (no tracked file
modified; prompt-created `libmagic.dll` was the only untracked file). All six manifest/lock hashes in §0
are identical before and after the whole session.

Producing checkout after the probe: HEAD advanced `b894c5c9` → `d8dcfd72` by other agents while this
probe ran (not by me); `git status --porcelain` shows only
`?? .ai/research/configuration/consolidated-configuration-inventory.csv`, an untracked file owned by
another session. My evidence lives only in the gitignored `.ai/tmp/207-evidence/`.

## 8. Evidence index

| File | Content |
| --- | --- |
| `probes.md` | this report |
| `probe-p2-root-npm-ci.log` | root `npm ci` |
| `probe-p2-fe-npm-ci.log` | frontend `npm ci` |
| `probe-p2-fe-build.log`, `probe-p2-fe-build-pristine.log` | baseline build |
| `probe-p2-fe-lint.log`, `probe-p2-fe-lint-pristine.log` | baseline lint |
| `probe-p2-fe-vitest.log`, `probe-p2-fe-vitest-pristine.log` | baseline focused vitest |
| `probe-p2-fe-lock-noop.log` | no-op `npm install --package-lock-only` |
| `probe-p3-node20-image.log` | pinned builder node/npm |
| `probe-p4a-install.log`, `probe-p4a-tsc.log`, `probe-p4a-tsc-negative.log`, `probe-p4a-build.log`, `probe-p4a-lint.log`, `probe-p4a-vitest.log` | single TS 7.0.2 |
| `probe-p4b-install.log`, `probe-p4b-tsc.log`, `probe-p4b-build.log`, `probe-p4b-lint.log`, `probe-p4b-vitest.log` | dual compiler |
| `probe-p5-uv-sync.log`, `probe-p5-stack-up.log` | baseline environment / owned services |
| `probe-p5-baseline.log`, `probe-p5-baseline-partial.log`, `probe-p5-baseline-blank-null.log`, `probe-p5-baseline-db.log` | baseline runs (no-DB and DB) |
| `probe-p5-polars-install.log` | candidate install |
| `probe-p5-candidate-db.log` | candidate run with DB |
| `probe-p5-datetime-site.log` | direct `Datetime` cast probe |
| `probe-cleanup.log` | compose teardown |
