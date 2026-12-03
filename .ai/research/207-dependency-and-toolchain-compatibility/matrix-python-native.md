# 207 research slice — Python packages and native dependencies

Status: **read-only partial matrix.** No probe was executed for this slice (no installs, no builds, no
bounded import). Everything below is either read from the repository at `01829821` or read from a registry
response fetched on **2026-12-03 (UTC)**. Probe work that cannot be settled from documentation is listed in
section (e), with the exact commands the tester inherits.

- Repository revision read: `01829821` (`git rev-parse --short HEAD`); `pyproject.toml` and `uv.lock` are not
  among the modified paths in `git status`, so the lock is the HEAD lock.
- Lock identity: `version = 1`, `revision = 3`, 78 package records incl. `mkobi` (matches roadmap 78:11).
- Registry: PyPI JSON API only, `https://pypi.org/pypi/<name>/json` and
  `https://pypi.org/pypi/<name>/<version>/json`. npm was **not** used: `npm view polars` returns the
  name-squat `0.0.1` (audit §3.8).
- Declared count in this slice: 23 runtime + 12 dev dependencies in `pyproject.toml` (PEP 621
  `project.dependencies` and `dependency-groups.dev`) plus 2 build-system requirements = **37**, of which 35
  have a resolved `uv.lock` entry and 2 (`setuptools`, `wheel`) have none.

Method notes:

- "Resolved" = the `version` field of that package's `[[package]]` record in `uv.lock`, parsed with
  `tomllib`, not copied from roadmap 78.
- "Latest stable" = `info.version` from the PyPI JSON document for the project on 2026-12-03, with the
  upload timestamp of that version's first file. Pre-releases are not used (polars publishes `2.0.0rc1/rc2`,
  which `info.version` correctly skips).
- "Gap" is the semver distance `resolved → latest`. For `0.x` projects the minor digit is where breaking
  changes live, so a `0.x` minor is labelled `minor (0.x)` and must be read like a major.
- Wheel codes: `pure` = `*-none-any.whl` (one file for every interpreter); `cp312+cp314` = per-interpreter
  binary wheels exist for both targets; `abi3` = a stable-ABI wheel (`cp39-abi3`, `cp310-abi3`,
  `cp311-abi3`) that CPython 3.12 **and** 3.14 can both load; `plat` = platform-tagged but
  interpreter-independent. "Image" = `python:3.12-slim-bookworm` (`docker/Dockerfile:37`); "host" =
  CPython 3.14.0 (`.venv`, audit §3.5).

---

## (a) Dependency matrix

### a1. Runtime dependencies (`[project].dependencies`)

| # | Declared requirement | Resolved | Latest stable (release date) | Gap | Wheel 3.12 / 3.14 | Notes |
|---|---|---|---|---|---|---|
| 1 | `fastapi>=0.110.0` | `0.136.3` | **0.165.1** (2026-12-03) | minor (0.x), 0.136→0.165 | pure | Uploaded **hours before this read**; below any 3-day age floor. New hard dependency `opentelemetry-api>=1.44.0` ([PyPI](https://pypi.org/pypi/fastapi/0.165.1/json)). Breaking form/file behaviour in 0.149.0/0.150.0/0.162.0 (see c4). |
| 2 | `uvicorn>=0.29.0` | `0.49.0` | **0.55.0** (2026-11-28) | minor (0.x) | pure | `click>=7.0`, `h11>=0.8` only (no `[standard]` extra declared). ([PyPI](https://pypi.org/pypi/uvicorn/json)) |
| 3 | `pydantic>=2.6.4` | `2.13.4` | **2.14.4** (2026-11-19) | minor | pure | Pins `pydantic-core==2.50.5` exactly and `typing-extensions>=4.16.0`, `typing-inspection>=0.4.4` ([PyPI](https://pypi.org/pypi/pydantic/2.14.4/json)). |
| 4 | `pydantic-settings[yaml]>=2.2.1` | `2.14.1` | **2.16.4** (2026-12-03) | minor | pure | Needs `pydantic>=2.7.0` (OK) and `python-dotenv>=1.2.2`; the lock already resolves `python-dotenv` **1.2.2**, i.e. exactly the floor. ([PyPI](https://pypi.org/pypi/pydantic-settings/2.16.4/json)) |
| 5 | `sqlalchemy>=2.0.29` | `2.0.50` | **2.1.9** (2026-11-16) | minor (2.0→2.1 = new series) | cp312+cp314 (+`py3-none-any`) | **`greenlet` leaves the default dependency set in 2.1**; the `[asyncio]` extra is now required ([migration](https://docs.sqlalchemy.org/en/21/changelog/migration_21.html)). Repo imports `sqlalchemy.ext.asyncio` (`src/mkobi/db/session.py:9`). |
| 6 | `polars>=0.20.16` | `1.41.2` | **2.2.0** (2026-11-24) | **major** | pure + `polars-runtime-32` `abi3` | `polars` 2.2.0 is a pure wheel pinned to `polars-runtime-32==2.2.0`; the runtime ships `cp311-abi3` wheels for win_amd64/win_arm64/manylinux/musllinux/macOS ([files](https://pypi.org/pypi/polars-runtime-32/2.2.0/json)). Section (b). |
| 7 | `plotly>=5.20.0` | `6.8.0` | **7.2.0** (2026-11-24) | **major** | pure | Needs `narwhals>=1.15.1` (lock has 2.22.1). Not inspected further in this slice ([PyPI](https://pypi.org/pypi/plotly/7.2.0/json)). |
| 8 | `bcrypt>=5.0.0` | `5.0.0` | **5.1.0** (2026-12-01) | minor | `abi3` (`cp39-abi3` + `cp314t`) | No source build: `cp39-abi3` covers 3.12/3.14; free-threaded wheels are separate. ([files](https://pypi.org/pypi/bcrypt/5.1.0/json)) |
| 9 | `python-jose>=3.3.0` | `3.5.0` | 3.5.0 (2025-05-28) | none | pure (`py2.py3-none-any`) | Last release over a year old; the project is dormant, not version-behind. |
| 10 | `httpx>=0.28.1` | `0.28.1` | **0.29.0** (2026-11-26) | minor (0.x) | pure | `httpcore==1.*` (lock 1.0.9) OK. Changelog 0.29.0 is small: "Minimum supported Python version is now 3.10", add `FunctionAuth` ([CHANGELOG](https://raw.githubusercontent.com/encode/httpx/master/CHANGELOG.md)). Starlette 1.10.0's `full` extra still caps `httpx<0.29.0`. |
| 11 | `email-validator>=2.3.0` | `2.3.0` | **2.4.0** (2026-11-14) | minor | pure | |
| 12 | `python-multipart>=0.0.26` | `0.0.32` | **0.0.34** (2026-11-16) | patch | pure | Only used through FastAPI's multipart parsing. |
| 13 | `redis>=7.4.0` | `8.0.0` | **8.2.0** (2026-11-23) | minor | pure | No required deps; `pyjwt>=2.15.1` only via the `[jwt]` extra (not used). |
| 14 | `requests>=2.33.1` | `2.34.2` | 2.34.2 (2026-05-14) | none | pure | |
| 15 | `alembic>=1.18.4` | `1.18.4` | **1.20.1** (2026-10-22) | minor | pure | `SQLAlchemy>=2.0` with **no upper bound**, so it does not block SQLAlchemy 2.1; `Mako`, `typing-extensions>=4.12`. |
| 16 | `asyncpg>=0.30.0` | `0.31.0` | **0.32.0** (2026-10-06) | minor (0.x) | cp312+cp314 | DSN is rewritten to `postgresql+asyncpg://` in `src/mkobi/db/session.py:217-219`, so SQLAlchemy 2.1's default-driver switch cannot silently select psycopg. |
| 17 | `asgiref>=3.11.1` | `3.11.1` | **3.13.0** (2026-10-23) | minor | pure | |
| 18 | `pyjwt>=2.12.1` | `2.13.0` | **2.15.1** (2026-09-28) | minor | pure | |
| 19 | `rq>=2.8.0` | `2.9.1` | **3.0.1** (2026-11-28) | **major** | pure | Requires `redis>=5.0.1` (8.2.0 OK), `click>=5`, `croniter` unpinned. RQ 3.x is the job-queue contract owner for this repo (`src/mkobi/core/task_queue.py`); not audited beyond pins in this slice. |
| 20 | `tenacity>=9.1.4` | `9.1.4` | **9.2.1** (2026-10-07) | minor | pure | |
| 21 | `aiofiles>=25.1.0` | `25.1.0` | 25.1.0 (2025-10-09) | none | pure | |
| 22 | `platformdirs>=4.0.0` | `4.10.0` | **4.14.9** (2026-11-27) | minor | pure | |
| 23 | `python-magic>=0.4.27` | `0.4.27` | 0.4.27 (2022-06-07) | none | pure (`py2.py3-none-any`) | Last release 2022; relies on the OS `libmagic1` installed in the image (`docker/Dockerfile:60-64`). |

### a2. Development / test dependencies (`[dependency-groups].dev`)

| # | Declared requirement | Resolved | Latest stable (release date) | Gap | Wheel | Notes |
|---|---|---|---|---|---|---|
| 24 | `pytest>=9.0.0` | `9.1.0` | **9.2.0** (2026-10-27) | minor | pure | `pluggy<2,>=1.6` (lock 1.6.0 OK). |
| 25 | `pytest-asyncio>=1.3.0` | `1.4.0` | **1.5.0** (2026-11-12) | minor | pure | `asyncio_mode = "auto"` and session-scoped loop settings are set in `pyproject.toml:184-195`. |
| 26 | `pytest-mock>=3.15.1` | `3.15.1` | **3.17.0** (2026-10-17) | minor | pure | |
| 27 | `pytest-cov>=5.0.0` | `7.1.0` | 7.1.0 (2026-03-21) | none | pure | |
| 28 | `ruff>=0.15.1` | `0.15.17` | **0.17.6** (2026-11-19) | minor (0.x) ×2 | plat (`py3-none-win_amd64` etc.) | Two 0.x minors of lint-rule churn while `[tool.ruff.lint] select = [E,F,I,B,UP]` and `fix = false` are set (`pyproject.toml:93-133`). Expect new findings, not a mechanical bump. |
| 29 | `mypy>=1.10.0` | `2.1.0` | **2.4.1** (2026-10-28) | minor | cp312+cp314 (+`py3-none-any`) | **Requires `librt>=0.16.0` and `ast-serialize>=0.12.1`**; the lock has `librt 0.11.0` and `ast-serialize 0.5.0` → two transitive bumps. Both candidates ship binary wheels for 3.12 and 3.14 (`librt 0.17.0` explicit cp312/cp314; `ast-serialize 0.13.1` `cp39-abi3` + cp314t), so no Rust toolchain is needed in the 3.12 test image. |
| 30 | `types-requests>=2.33.0.20260408` | `2.33.0.20260518` | **2.33.0.20261030** (2026-10-30) | calver | pure | Stub, dated suffix. |
| 31 | `testcontainers[postgres,redis]>=4.0.0` | `4.14.2` | **4.15.0** (2026-07-24) | minor | pure | Declared but unused (audit/plan §5 item 2). |
| 32 | `types-pyyaml>=6.0.12.20260408` | `6.0.12.20260518` | **6.0.12.20261122** (2026-11-22) | calver | pure | |
| 33 | `types-aiofiles>=25.1.0.20260508` | `25.1.0.20260518` | **25.1.0.20261107** (2026-11-07) | calver | pure | |
| 34 | `pytest-xdist>=3.0.0` | `3.8.0` | 3.8.0 (2025-07-01) | none | pure | |
| 35 | `watchfiles>=1.0.0` | `1.2.0` | **1.3.0** (2026-09-21) | minor | `abi3` (`cp310-abi3` + `cp314t`) | Dev-only; uvicorn is declared without `[standard]`, so the image does not install it. |

### a3. Build requirements with no lock entry

| # | Declared requirement | Resolved | Latest stable (read) | Notes |
|---|---|---|---|---|
| 36 | `setuptools>=61.0` | **none** — build isolation | 84.2.1 (2026-10-20) | `[build-system].requires`; the lock has no record (roadmap 78:12). Unbounded, so every wheel build silently uses whatever is newest at build time. |
| 37 | `wheel>=0.37.1` | **none** — build isolation | 0.48.0 (2026-08-11) | Same. Both are pure wheels, so 3.12/3.14 is irrelevant. |

### a4. Transitive rows that change behaviour or compatibility

| Package | Resolved | Latest (date) | Why it matters |
|---|---|---|---|
| `starlette` | `1.3.1` | **1.10.0** (2026-10-24) | FastAPI 0.165.1 requires `starlette>=1.6.0`, so the FastAPI bump **forces** this transitive bump. `anyio<5,>=4.0.0` (lock 4.13.0 OK). Its `full` extra pins `httpx<0.29.0`. |
| `pydantic-core` | `2.46.4` | **2.50.5** (2026-11-19) | Exact pin from pydantic 2.14.4; not an independent upgrade. |
| `typing-extensions` | `4.15.0` | **4.16.0** (2026-07-02) | Pydantic 2.14.4 / pydantic-core 2.50.5 require `>=4.16.0` → forced. |
| `typing-inspection` | `0.4.2` | **0.4.5** (2026-11-04) | Pydantic 2.14.4 requires `>=0.4.4` → forced. |
| `greenlet` | `3.5.1` | **3.5.6** (2026-09-14) | Currently present only because SQLAlchemy 2.0 installs it by platform marker; SQLAlchemy 2.1 moves it behind `[asyncio]`. |
| `narwhals` | `2.22.1` | **2.30.0** (2026-11-30) | Shared by `plotly`; `plotly 7.2.0` requires `>=1.15.1`, so no blocker. |
| `croniter` | `6.2.2` | **7.0.0** (2026-11-09) | `rq` dependency with no version bound; a 7.x is already available and would ride along with any `rq` resolution. |
| `mako` | `1.3.12` | **1.4.3** (2026-09-22) | `alembic` dependency, unpinned. |
| `docker` | `7.1.0` | **7.2.0** (2026-07-09) | `testcontainers` dependency; dev-only. |

Every row above is `abi3`/`pure`, so **no candidate in this slice forces a source build on either CPython
3.12 or 3.14.** The only binary candidates are `pydantic-core`, `asyncpg`, `sqlalchemy`, `greenlet`,
`mypy`, `bcrypt`, `polars-runtime-32`, `watchfiles`, `librt`; every one publishes a wheel matching both
targets (or an `abi3` wheel that both can load).

---

## (b) Polars 2.x — the migration surface

### b1. Verified API facts (all read from 2.2.0 documentation/source, not from memory)

- PyPI confirms **2.2.0 is the latest stable**, uploaded 2026-11-24T18:15:56Z; the 1.x line ends at
  `1.44.2` (2026-09-09) and `2.0.0` shipped 2026-10-06 ([PyPI project page](https://pypi.org/project/polars/#history)).
- `pl.read_csv` is dispatched to `scan_csv(...).collect()`; `n_threads`, `batch_size`, `sample_size`,
  `rechunk` are gone; `schema_overrides` as a list must cover every column; `columns=[...]` returns the
  requested order ([upgrade guide](https://docs.pola.rs/releases/upgrade/2/#pl-read-csv-is-now-dispatched-to-pl-scan-csv-collect)).
- `read_csv`/`scan_csv` still accept **file-like objects**, and the docstring still promises "Compressed
  files (gzip and zstd) are supported when reading from a path or a file-like object. For file-like
  objects, the stream position may not be updated accordingly after reading."
  ([read_csv 2.2.0](https://docs.pola.rs/api/python/stable/reference/api/polars.read_csv.html))
- `LazyFrame.collect_batches(chunk_size=..., engine='streaming')` still exists with exactly the signature
  the repo calls ([2.2.0 API](https://docs.pola.rs/api/python/stable/reference/lazyframe/api/polars.LazyFrame.collect_batches.html)).
- `LazyFrame.map_batches` still accepts `predicate_pushdown`, `projection_pushdown`, `slice_pushdown`,
  `streamable` — the repo's `_BARRIER` dict stays valid
  ([2.2.0 API](https://docs.pola.rs/api/python/stable/reference/lazyframe/api/polars.LazyFrame.map_batches.html)).
- `pl.concat(items, how='vertical', rechunk=False, parallel=True, strict=None)` — `rechunk` survives;
  `strict` is deprecated **only** for `how='horizontal'`
  ([2.2.0 API](https://docs.pola.rs/api/python/stable/reference/api/polars.concat.html)).
- `pl.Utf8` is still `Utf8 = String` in 2.2.0
  ([`datatypes/classes.py` @ py-2.2.0](https://github.com/pola-rs/polars/blob/py-2.2.0/py-polars/src/polars/datatypes/classes.py)).
- String → `Date`/`Datetime`/`Time` casts are **removed** (raise `InvalidOperationError`; use
  `str.to_date`/`str.to_datetime`/`str.to_time`)
  ([upgrade guide](https://docs.pola.rs/releases/upgrade/2/#remove-casts-from-string-to-temporal-types)).
- `explode()` now defaults `empty_as_null=False` (an empty list produces **zero** rows)
  ([upgrade guide](https://docs.pola.rs/releases/upgrade/2/#set-explode-empty_as_null-false-by-default)).
- The `auto` engine resolves to **streaming** for lazy queries, and "the streaming engine does not
  guarantee row order for operations that don't require it (`unpivot`, `group_by`, joins, ...)"
  ([upgrade guide](https://docs.pola.rs/releases/upgrade/2/#the-lazy-api-defaults-to-the-streaming-engine)).
- **Out-of-core is on by default in 2.x**: spilling starts at ~80 % of available RAM, default disk budget
  64 GB ([2.0 release blog](https://pola.rs/posts/release-polars-2), release notes items
  "Enable OOC by default with 80% of available RAM as threshold (#29741)", "Set default OOC disk budget to
  64 GB (#29734)", "Add POLARS_OOMKILL_THRESHOLD_MB (#29735)"
  ([py-2.0.0 notes](https://github.com/pola-rs/polars/releases/tag/py-2.0.0))). `total_memory()` reads
  **cgroup** limits, so a container is measured as the container
  ([`polars-config/src/lib.rs`](https://raw.githubusercontent.com/pola-rs/polars/main/crates/polars-config/src/lib.rs)).
  2.1 adds out-of-core group-by and a `POLARS_OOMKILL_THRESHOLD_FRACTION` knob
  ([2.1 blog](https://pola.rs/posts/polars-2-1-changelog)).

### b2. Risk table — only behaviour changes that intersect real usage

Legend: **HARD** = raises / fails; **SILENT** = same code, different values/order/schema.

| # | Documented 2.x change | Repository site (file:line) | Class | Analysis |
|---|---|---|---|---|
| 1 | Lazy `collect()` default engine → streaming | `src/mkobi/data/loaders/loader.py:349` — `pl.scan_csv(file_path, **read_kwargs).collect()` (inside `_read_csv_via_scan`) | **SILENT** | The only production `.collect()` without an explicit engine (verified: `grep '\.collect\('` over `src/` returns this plus `package_batch.py:665`'s `raw.lazy()`). Already materialising to a `DataFrame`, so no dtype change, but the plan now runs on the streaming engine; the sibling branch `_read_csv` (`:188`) additionally becomes the *same* reader under 2.0, which removes the historical small/large-file divergence but changes the small-file path's results at the edges. |
| 2 | `read_csv` → `scan_csv` dispatch | `loader.py:541-542` (`gzip.open(...)` handed to `pl.read_csv`), `loader.py:545` (path) | **SILENT** | Same arguments, different reader implementation. Affects dtype inference and the null/blank rules for every sub-threshold file. The gzip branch is the untested-by-doc case: a file-like object under the new dispatcher (section e, probe P-2). |
| 3 | String → `Date`/`Datetime` cast removed | `loader.py:571` (`cast(pl.Date)`), `loader.py:573` (`cast(pl.Datetime)`) | **HARD** (raised), but **swallowed** → **SILENT** in effect | Both casts sit inside `try: ... except Exception as e: logger.warning(...)` (`loader.py:589-595`), so the frame silently keeps `Utf8` instead of becoming `Date`. The live worker does **not** use this path (it parses with `str.strptime(pl.Date, date_format)` at `src/mkobi/workers/data_worker.py:749-760`, which is legal in 2.x), so this is the legacy loader path. It is still asserted by a test: `tests/test_data_csv_loader.py:192-198` (`test_apply_type_transformations_date`) expects `pl.Date` and **will fail** on 2.x. |
| 4 | `explode()` `empty_as_null=False` default | `src/mkobi/data/processing/package_batch.py:249` — `pl.col(_BLANK_LABELS_COLUMN).explode()` | **SILENT, neutralised** | The next statement filters `pl.col("header").str.len_chars() > 0` (`:250-251`), which drops the `null` rows the old default produced. Per-column blank counts (`:252-256`) and `distinct_columns` (`:264`) are therefore unchanged; only the intermediate row count differs. Contract values hold — still worth pinning in the probe. |
| 5 | `is_in()` no longer coerces lossily | `src/mkobi/data/processing/filter_transforms.py:65`; `src/mkobi/dashboard_packages/theiss/preprocessing.py:88` | **HARD if dtypes differ**, else none | `filter_transforms` builds `value` from configuration. A filter that compares a numeric column with string literals previously returned `false` everywhere; it can now raise. `preprocessing.py:88` compares a string column with `["yes","no"]`, so unaffected. |
| 6 | Lazy `group_by` order not guaranteed | `package_batch.py:457-460` (`_group`, takes `pl.LazyFrame`) → `:488` `source.group_by(list(dimensions)).agg(...)` | **SILENT** | Runs through `checked_batches(..., engine="streaming")`, which is already the streaming engine in 1.41.2, so the *engine* is unchanged here; what changes is that 2.x documents the ordering as unspecified and 2.0 rewrote join/group-by scheduling. Values are order-independent sums (`_group` docstring), so the **keys/rows/coverage contract holds**; only the row order inside a written part may differ (`:539 write_parquet`). Any order-sensitive frame comparison (tests) or byte-level part comparison will see the difference. |
| 7 | Strict horizontal concat | — | none | No `how="horizontal"` anywhere in `src/` or `tests/`. `pl.concat(frames, rechunk=False)` (`package_batch.py:157`) and the test-side `pl.concat(...)` calls are vertical; `rechunk` still exists (b1). |
| 8 | `infer_schema_files=10` default | — | none | Only relevant to multi-file/list-of-source scans; the repo scans one path at a time (`loader.py:266`, `:349`). |
| 9 | Headerless auto-names start at `column_0` | `loader.py:335-336`, `:530-531` pass `has_header` through from config | **SILENT (conditional)** | Only if a processing config sets `has_header: false`; then names shift from `column_1…` to `column_0…` and every downstream `required_columns`/`column_types` key breaks. Not exercised by current fixtures that I found — needs a config census (probe P-4). |
| 10 | `missing_utf8_is_empty_string` → `empty_string_is_null` (inverted) | — | none (by default) | The repo never passes either name. Effective defaults are equivalent (old default `False` = "missing becomes null"; new default `True` = "empty becomes null"), so blank-cell semantics are preserved, including for `_blank_flag`, which already treats `null` as blank via `skip_nulls=False` + `fill_null(True)` (`package_batch.py:180-196`). |
| 11 | Map dtype / Parquet `ENUM`→`String` | `package_batch.py:596` (`read_parquet_schema`), `:944` (`scan_parquet`) | none | The parts are written by this application (`:539`) with `String`/`Int64`/`Float64` measures; no ENUM or Map columns exist. |
| 12 | `read_parquet(buf)` no longer seeks | — | none | No file-object parquet reads in `src/`; the only file-object read is the gzip CSV at `loader.py:541`. |
| 13 | OOC on by default (80 % RAM / 64 GB disk) | all `collect_batches(engine="streaming")` paths: `loader.py:284`, `package_batch.py:514` and `:945` | **SILENT / resource** | Nothing in the repo sets `POLARS_OOC_*`. The B07 worker is `mem_limit = memswap_limit = 5368709120` (5 GiB, swap disabled) with 4 CPUs (`docker/docker-compose.b07.override.yml`), so Polars will plan to spill at ≈4 GiB and may use up to a 64 GB disk budget — against a volume whose preflight requires 4 GiB free (`shared_staging.minimum_free_bytes_before_live_run`). The `MANAGED_BATCH__MAX_*` ceilings bound input, not Polars' internal spill. |
| 14 | `collect_batches` object has no `close()`/`stop()` | `loader.py:292` (`getattr(iterator, "close", None)`), `package_batch.py:133`, `:154`, `:566`, `:961` (all `iterator.close()`) | none (unchanged) | Verified in source: 1.41.2 `CollectBatches` **and** 2.2.0 `_CollectBatches` expose only `__iter__`, `__next__`, `__arrow_c_stream__`. The `close()` calls in `package_batch.py` close the **generator** returned by `CSVLoader.checked_batches`, not the Polars object, so they keep working. Pre-existing caveat (the query runs to completion when the generator is closed early) is identical in both versions, not a 2.x risk. |
| 15 | `map_batches` barrier args | `src/mkobi/dashboard_packages/theiss/preprocessing.py:21-26`, used at `:197`, `:224`, `:263`, `:270`, `:284` | none | Signature confirmed unchanged in 2.2.0 (b1). |

### b3. Ingestion contracts that must be re-verified (not changed by this slice)

These are the acceptance-critical behaviours named in task 207; each maps to a code path a probe must
exercise, and none may be "fixed" by changing an assertion.

| Contract | Where it lives | What 2.x can move |
|---|---|---|
| exact keys/rows per chart | `package_batch.py:457-500` (`_group`), `:820` (`merge_parts`), `src/mkobi/services/aggregation_service.py` | values must be identical; **row order** may differ (b2 #6) |
| coverage (member × chart) | `package_batch.py:505-568` (`_write_parts`), `:805-830` (per-template merge) | unchanged, but the "no part" branch depends on `frame.is_empty()` (`:518`) |
| source / eligible / excluded counts | `package_batch.py:126-135` (`_count` over `select(pl.len())`), `:805-812` | unchanged in code; counts must be byte-equal |
| blank diagnostics | `package_batch.py:180-280` (`_blank_flag`, `_blank_evidence`, `_blank_diagnostics`) | b2 #4 (explode) and #10 (blank/null defaults) — verify affected-rows/blank-cells/columns/samples exactly |
| error handling & classification | `loader.py:206-240`, `:272-275`, `:286-289`; `data_worker.py:786-800` | new raise-vs-silent classes; `PanicException` (a `BaseException`) handling must still be reached |
| cancellation | `_Budget.check()` between batches (`package_batch.py:148-151`, `:810`) | only observed between batches; OOC spilling inside one batch is not interruptible |
| atomic publication | `staging.publish_partial(partial, reference)` (`package_batch.py:539-542`) | unchanged by Polars |
| B07 resource limits | `docker/docker-compose.b07.override.yml` | b2 #13 (OOC disk/memory) |

### b4. Expanded-byte limit for the new reader — **not found in vendor documentation**

Task 207 asks to check whether the new reader has a documented expanded-byte limit before proposing any
validation change. I could not find one:

- The 2.2.0 `read_csv`/`scan_csv` API pages document no byte/size ceiling at all (only `low_memory` and
  `infer_schema_length`).
- The upgrade guide has no size-limit section; its only CSV-reader changes are `infer_schema_files`,
  headerless column naming, and name-based `schema` matching.
- The closest real change is PR
  [#25842 "Implement streaming CSV decompression"](https://github.com/pola-rs/polars/pull/25842)
  (merged), which stops `scan_csv` from fully decompressing compressed inputs into memory — i.e. it
  *removes* an implicit full expansion for path inputs rather than adding a limit. A related
  bug report, [#26985](https://github.com/pola-rs/polars/issues/26985), shows compressed multi-file scans
  misbehaving, not a documented cap.

**Conclusion:** the only expanded-byte ceiling in play is the application's own
`_measure_decompressed_size` (`loader.py:424-463`, chunked `gzip.open` read that aborts at
`max_size_bytes`) plus the B07 `MANAGED_BATCH__MAX_*_EXPANDED_BYTES` values. Any recommendation that cites a
"documented expanded-byte limit" in Polars 2.x is unsupported by the 2.2.0 documentation.

---

## (c) Framework family compatibility

### c1. Peer / minimum pins read from each release's metadata

| Package | Latest (date) | `Requires-Python` | Minimum pins that matter here |
|---|---|---|---|
| `fastapi` | 0.165.1 (2026-12-03) | >=3.11 | `starlette>=1.6.0`, `pydantic>=2.9.0`, `anyio>=4.1.0`, `typing-extensions>=4.8.0`, `typing-inspection>=0.4.2`, `annotated-doc>=0.0.2`, **`opentelemetry-api>=1.44.0` (unconditional)** |
| `starlette` | 1.10.0 (2026-10-24) | >=3.11 | `anyio<5,>=4.0.0`; `typing-extensions>=4.10.0` only for `<3.13`; `full` extra: `httpx<0.29.0,>=0.27.0` |
| `pydantic` | 2.14.4 (2026-11-19) | >=3.10 | `pydantic-core==2.50.5`, `typing-extensions>=4.16.0`, `typing-inspection>=0.4.4` |
| `pydantic-core` | 2.50.5 (2026-11-19) | >=3.10 | `typing-extensions>=4.16.0` |
| `pydantic-settings` | 2.16.4 (2026-12-03) | >=3.11 | `pydantic>=2.7.0`, `python-dotenv>=1.2.2`, `typing-inspection>=0.4.0`; `yaml` extra: `pyyaml>=6.0.1` |
| `sqlalchemy` | 2.1.9 (2026-11-16) | >=3.11 | `typing-extensions>=4.6.0`; **`greenlet` only via `asyncio` extra** |
| `alembic` | 1.20.1 (2026-10-22) | >=3.10 | `SQLAlchemy>=2.0` (no upper bound), `Mako`, `typing-extensions>=4.12` |
| `asyncpg` | 0.32.0 (2026-10-06) | >=3.9 | none |
| `rq` | 3.0.1 (2026-11-28) | >=3.10 | `click>=5`, `croniter`, `redis>=5.0.1` |
| `redis` | 8.2.0 (2026-11-23) | >=3.11 | none unconditional (`pyjwt>=2.15.1` only under `[jwt]`) |
| `uvicorn` | 0.55.0 (2026-11-28) | >=3.11 | `click>=7.0`, `h11>=0.8` |
| `httpx` | 0.29.0 (2026-11-26) | >=3.10 | `anyio`, `certifi`, `httpcore==1.*`, `idna` |

Sources: the `<version>/json` documents named in the table rows of (a) — e.g.
[fastapi 0.165.1](https://pypi.org/pypi/fastapi/0.165.1/json),
[starlette 1.10.0](https://pypi.org/pypi/starlette/1.10.0/json),
[pydantic 2.14.4](https://pypi.org/pypi/pydantic/2.14.4/json),
[sqlalchemy 2.1.9](https://pypi.org/pypi/sqlalchemy/2.1.9/json),
[alembic 1.20.1](https://pypi.org/pypi/alembic/1.20.1/json),
[rq 3.0.1](https://pypi.org/pypi/rq/3.0.1/json),
[redis 8.2.0](https://pypi.org/pypi/redis/8.2.0/json),
[uvicorn 0.55.0](https://pypi.org/pypi/uvicorn/0.55.0/json),
[httpx 0.29.0](https://pypi.org/pypi/httpx/0.29.0/json).

### c2. Is the newest set mutually satisfiable? Yes, with four forced companions

A resolution of the newest stable line is satisfiable:

- `fastapi 0.165.1` ← `starlette 1.10.0` (≥1.6.0 ✓), `pydantic 2.14.4` (≥2.9.0 ✓), `anyio 4.16.0`
  (<5 ✓), `typing-inspection 0.4.5` (≥0.4.2 ✓), `annotated-doc 0.0.7` (≥0.0.2 ✓),
  `opentelemetry-api 1.45.3` (new, pure wheel ✓).
- `pydantic 2.14.4` ← `pydantic-core 2.50.5` (exact ✓), `typing-extensions 4.16.0` (≥4.16 ✓),
  `typing-inspection 0.4.5` (≥0.4.4 ✓).
- `alembic 1.20.1` ← `SQLAlchemy 2.1.9` (≥2.0 ✓) ← `greenlet` **only if declared**.
- `rq 3.0.1` ← `redis 8.2.0` (≥5.0.1 ✓).
- `asyncpg 0.32.0` ← SQLAlchemy's asyncpg dialect, no version constraint in 2.1.9 metadata.

Forced companions the lock must move (none of them is optional):

| Forced | From (lock) | To (required by) |
|---|---|---|
| `starlette` | 1.3.1 | `>=1.6.0` by fastapi 0.165.1 |
| `typing-extensions` | 4.15.0 | `>=4.16.0` by pydantic 2.14.4 / pydantic-core 2.50.5 |
| `typing-inspection` | 0.4.2 | `>=0.4.4` by pydantic 2.14.4 |
| `opentelemetry-api` | absent | new unconditional requirement of fastapi 0.165.1 (was not a dependency at 0.136.3) |

### c3. Transitive blockers, separated from direct upgrades

**Direct-only (no transitive blocker):** `uvicorn`, `asyncpg`, `alembic`, `email-validator`,
`python-multipart`, `redis`, `requests`, `asgiref`, `pyjwt`, `tenacity`, `aiofiles`, `platformdirs`,
`python-magic`, `httpx`, `plotly`, `bcrypt`, and all 12 dev tools except `mypy`.

**Blocked or coupled by a transitive change:**

1. `sqlalchemy 2.1.9` — **greenlet disappears from the default dependency set**. The repo declares
   `sqlalchemy>=2.0.29` with no extra and imports `create_async_engine`/`AsyncSession`
   (`src/mkobi/db/session.py:9`). Upgrading without changing the requirement string to
   `sqlalchemy[asyncio]` produces a runtime failure (SQLAlchemy's asyncio layer needs greenlet). The lock
   currently contains `greenlet 3.5.1` only because of 2.0's marker. This is a *direct-declaration*
   change that must ride with the version bump.
2. `fastapi 0.165.1` — pulls `opentelemetry-api` into the runtime image (new package tree) and forces
   `starlette>=1.6.0` + `typing-inspection>=0.4.4`.
3. `mypy 2.4.1` — forces `librt>=0.16.0` (lock 0.11.0) and `ast-serialize>=0.12.1` (lock 0.5.0). Both
   resolve to wheels for 3.12 and 3.14 (a4), so the blocker is lock churn, not build capability.
4. `httpx 0.29.0` — allowed by the project's own `httpx>=0.28.1`, but starlette 1.10.0's `full` extra
   still caps `httpx<0.29.0`. The repo does not install `starlette[full]`; its tests use
   `httpx.ASGITransport`/`AsyncClient` directly (e.g. `tests/dashboard_packages/test_batch_api.py:44-46`),
   so the cap is advisory — but it is evidence the starlette/httpx pairing is untested upstream.
5. `pydantic-settings 2.16.4` — `python-dotenv>=1.2.2` is satisfied by exactly `1.2.2`; there is no
   headroom, so any future pydantic-settings patch that raises that floor moves a transitive.
6. `rq 3.0.1` — `croniter` is unbounded; `croniter 7.0.0` (a major) is already published and would be
   picked up by any re-resolution.

### c4. Behavioural breaking changes inside the FastAPI span (0.136.3 → 0.165.1)

A version bump is not just a pin change: FastAPI's own release notes mark these as **Breaking Changes**,
and two touch uploads/forms that this application uses (`File(...)` upload endpoints at
`src/mkobi/api/routes/upload.py:168` and `src/mkobi/api/routes/ingestion_batches.py:50`):

- **0.149.0** — empty scalar form values are now treated as *missing* (required fields error; defaults
  apply). ([release](https://github.com/fastapi/fastapi/releases/tag/0.149.0))
- **0.150.0** — an unselected file input (empty filename + empty content) is now treated as missing.
  ([release](https://github.com/fastapi/fastapi/releases/tag/0.150.0))
- **0.152.0** — header-parameter validation errors now report the HTTP header name instead of the Python
  field name.
- **0.160.0** — query/header/cookie/form parameter models now apply their `extra` configuration to fields
  declared elsewhere in the same parameter location.
- **0.162.0** — omitted `bool` form fields no longer default to `False`.
- **0.162.6** — Python 3.10 dropped (irrelevant here, `requires-python >=3.12`).

These are contract-level for the upload/form endpoints and RFC 9457 error payloads (the error `loc`
change in 0.152.0 can alter problem details). The API parity tests exist and are the right instrument,
but this is a *behaviour* upgrade, not a routine minor.

### c5. SQLAlchemy 2.1 migration items that could touch this codebase

From [What's New in SQLAlchemy 2.1](https://docs.sqlalchemy.org/en/21/changelog/migration_21.html):

- `Python version compatibility starts at 3.11` (fine).
- `Asyncio "greenlet" dependency no longer installs by default` (c3 #1).
- `Default PostgreSQL driver changed to psycopg (psycopg 3)` — **not** applicable: the DSN is rewritten to
  `postgresql+asyncpg://` (`src/mkobi/db/session.py:217-219`). Any other engine URL built elsewhere without
  an explicit driver would change silently — worth a grep in the probe.
- `Session autoflush behavior simplified to be unconditional`.
- `Row now represents individual column types directly without Tuple` (typing-level).
- `filter_by() now searches across all FROM clause entities`.
- ORM mapped-dataclass default handling changed (`DONT_SET`).

None of these is a pin conflict; each is a targeted test concern (repositories, migrations, advisory locks).

---

## (d) Runtime and tooling findings

| Fact | Evidence | Value |
|---|---|---|
| Python 3.12 status | [devguide versions](https://devguide.python.org/versions/) | **security** support, EOL **2028-10** (first release 2023-10-02) |
| Python 3.13 | same | **security**, EOL 2029-10 |
| Python 3.14 | same | **bugfix** (stable), first release 2025-10-07, EOL 2030-10 |
| Python 3.15 | same | **bugfix** (released 2026-10-09), EOL 2031-10 |
| Python 3.16 | same | feature (main, planned 2027-10-06) |
| Does `requires-python = ">=3.12"` permit a 3.14 image? | `pyproject.toml:14` | **Yes.** There is no upper bound, and the lock already enumerates resolution markers for `>=3.15`, `3.14.*`, `3.13.*`, `<3.13` (`uv.lock:4-9`). Classifiers also claim 3.13 and 3.14 (`pyproject.toml:42-43`). Caveat: `[tool.mypy] python_version = "3.12"` (`pyproject.toml:154`) would keep type-checking against 3.12 while the interpreter is 3.14 — a configuration drift to decide deliberately. |
| `uv` pinned in the image | `docker/Dockerfile:74-78` (base/dev/…) and `:118-122` (prod-base) | `ARG UV_VERSION=0.11.16`, `ARG UV_INSTALLER_SHA256=b9f92550…`, installer fetched from `https://astral.sh/uv/${UV_VERSION}/install.sh` and checksum-verified before execution |
| `uv` latest | [GitHub latest release](https://api.github.com/repos/astral-sh/uv/releases/latest), [PyPI](https://pypi.org/pypi/uv/json) | **0.13.12** (2026-12-01T22:25Z) — two minor lines ahead of 0.11.16; host has 0.11.28 (audit §3.5) |
| Lock identity | `uv.lock:1-2` | `version = 1`, `revision = 3`; `uv lock --check` was green at audit time (audit §3.5). A 0.12/0.13 `uv` may rewrite lock `revision`/format — a probe item, not a documentation fact. |
| Build requirements with no lock entry | `pyproject.toml:1-3`; `uv.lock` has no `setuptools`/`wheel` record | `setuptools>=61.0` (latest **84.2.1**, 2026-10-20), `wheel>=0.37.1` (latest **0.48.0**, 2026-08-11). Unbounded + build-isolated ⇒ the wheel build is not reproducible from the lock; both are pure wheels so either interpreter can build. |
| Image/host binary compatibility | (a1)–(a2) wheel columns | Every direct dependency resolves to a wheel for cp312 **and** cp314 (explicit or `abi3`). No member of the declared set requires a source build on either interpreter. |

---

## (e) What still needs a runtime probe

All of P1–P5 are **not settled by documentation**. P5 is the only one that needs the serial Docker slot.
Commands are written for PowerShell from the repository root; every probe must run in a disposable
`git worktree` and must not touch the shared manifests or lock.

**P-1 — Polars 2.2.0 vs 1.41.2 on the existing unit-level ingestion checks.**
```powershell
git worktree add ..\mkobi-207-polars -b 207-polars-probe 01829821
cd ..\mkobi-207-polars
uv sync --frozen --group dev                       # no manifest/lock change
uv pip install --python .\.venv\Scripts\python.exe "polars==2.2.0"
uv run --no-sync pytest -q --no-cov -p no:randomly `
  tests/test_data_csv_loader.py `
  tests/test_data_validator.py `
  tests/test_data_transformations.py `
  tests/test_aggregation_service.py `
  tests/dashboard_packages/test_batch_preparation.py `
  tests/dashboard_packages/test_batch_blank_diagnostics.py `
  tests/dashboard_packages/test_batch_null_aggregates.py `
  tests/dashboard_packages/test_batch_lazy_loader.py `
  tests/dashboard_packages/test_theiss_preprocessing.py `
  tests/dashboard_packages/test_theiss_numeric_input.py
uv pip install --python .\.venv\Scripts\python.exe "polars==1.41.2"   # baseline, same tree
```
What it settles: b2 #1/#2 (reader dispatch + engine), #3 (the `test_apply_type_transformations_date`
failure at `tests/test_data_csv_loader.py:192`), #4 (blank diagnostics), #5 (`is_in`), #6 (ordering-sensitive
assertions), and the gzip/blank fixtures at `tests/test_data_csv_loader.py:533-726`.

**P-2 — gzip + file-like `read_csv` under the new dispatcher.** Covered by the same test file but called
out separately because the documentation only promises "position may not be updated": run
`tests/test_data_csv_loader.py` alone on both versions and diff the `schema`/`height` of the `.csv.gz`
fixtures; also one direct call
`python -c "import gzip,polars as pl; print(pl.read_csv(gzip.open(r'<fixture>.csv.gz','rb')).schema)"`.

**P-3 — bounded two-member managed import (the resource-bound one).**
Reuse the task-187/200 harness shape: `.ai/tmp/200-local-screen/probe.py --src <corpus> --member <file_18.csv.gz>
--arm baseline --dump <json>` for the `_18`/`_19` pair, once per Polars version, then diff the dumps
(plan 72:174-175, plan 80 §2 P5). Verify exact keys, per-chart row counts, coverage, source counts, blank
diagnostics, float tolerances (`1e-10` relative / `1e-12` absolute) and `MANAGED_BATCH__MAX_*` refusals.
Set `POLARS_OOC_LOG_METRICS=1` and record peak RSS plus spilled bytes, because b2 #13 (OOC) is invisible
otherwise. If the serial slot is unavailable, record the skip verbatim — a skipped probe is not a result.

**P-4 — configuration census for `has_header=false` and `column_types` date/datetime.** Query the
database/seed fixtures for processing settings that carry `has_header: false` (b2 #9) or
`column_types: {…: "date"|"datetime"}` reaching the legacy loader (b2 #3). This is data, not code — the
documentation cannot answer it.

**P-5 — framework-family resolution and contract tests, without touching the lock.**
```powershell
uv venv .ai\tmp\207-evidence\venv-fw
uv pip install --python .ai\tmp\207-evidence\venv-fw\Scripts\python.exe --dry-run `
  "fastapi==0.165.1" "starlette==1.10.0" "pydantic==2.14.4" "pydantic-settings[yaml]==2.16.4" `
  "sqlalchemy[asyncio]==2.1.9" "alembic==1.20.1" "asyncpg==0.32.0" "rq==3.0.1" "redis==8.2.0" `
  "uvicorn==0.55.0" "httpx==0.29.0"
```
Then, if it resolves, install for real in the scratch venv and run the API/DB boundary suites
(`tests/api`, `tests/test_task_queue.py`, the upload endpoints) with `PYTHONPATH=src`. Two specific
questions the probe must answer: (a) does `sqlalchemy[asyncio]` keep `greenlet` installed (c3 #1), and
(b) do the upload/form endpoints still accept the multipart bodies the frontend sends after FastAPI
0.149.0/0.150.0/0.162.0 (c4).

**P-6 — tooling bumps.** `uv pip install ruff==0.17.6` then `uv run --no-sync ruff check .`, and
`mypy==2.4.1` then the existing `typecheck` invocation; record the new-finding counts before deciding
anything. `uv` 0.13.12 against the existing `uv.lock` (`uv lock --check`, then `git diff --stat uv.lock`)
settles whether the lock revision is rewritten.

---

## (f) Gaps and registry facts I could not verify

1. **No documented "expanded-byte limit" in Polars 2.2.0** (b4). Absence of evidence is the finding; do
   not build a validation change on it.
2. **Polars 2.0/2.1 blog claims are the only public statement of the OOC defaults** (80 % RAM, 64 GB disk).
   I verified the PR titles in the 2.0.0 release notes and that `total_memory()` reads cgroup limits from
   the polars config source, but I did **not** find a user-guide page stating the defaults, and the
   `OOC_MEMORY_BUDGET_FRACTION` default constant was not in the grep slice I read. Treat "80 %" as
   vendor-blog-level (MEDIUM) and confirm the effective budget in the probe.
3. **`pl.read_csv`/`scan_csv` doc contradiction:** the 2.2.0 API page still says a user `schema` "must
   match the order of the columns in the CSV being read", while the 2.0 upgrade guide says the schema is
   now matched **by column name**. Not exercised by this repo (no `schema=` on CSV reads), but the two
   vendor pages disagree.
4. **Polars 1.41.2 behaviour I did not establish:** whether 1.41.2 already contains the OOC knobs but
   disabled, and whether `empty_string_is_null` exists at 1.41.2 (the removal table dates the rename to
   1.43). The repo passes neither, so this only affects how the baseline is described.
5. **FastAPI 0.137–0.148 release bodies were not read individually** (I read the 40 most recent release
   bodies and the aggregate "Breaking Changes" lines). The list in c4 is therefore a floor, not a complete
   changelog review.
6. **RQ 3.x semantics not audited.** The major bump (`2.9.1 → 3.0.1`) affects job serialisation, retries
   and death-penalty behaviour, which this repo depends on (`src/mkobi/core/task_queue.py`); that is a
   behavioural review outside this slice's pin-level scope.
7. **`python-jose` 3.5.0 is the latest (2025-05-28)** — no newer release exists to compare against, so
   "no gap" means "no release", not "actively maintained". Same for `python-magic` 0.4.27 (2022-06-07)
   and `aiofiles` 25.1.0.
8. **Wheel availability was checked from the `urls` array of the latest release only**, for
   linux `x86_64`/`aarch64` and `win_amd64` tag families. Multi-arch coverage (ppc64le, s390x, riscv64)
   exists for most but was not needed for this deployment.
9. **No registry gap encountered:** every PyPI JSON request for this slice returned 200. The only
   registry-level trap recorded is the npm `polars` name-squat (audit §3.8).
