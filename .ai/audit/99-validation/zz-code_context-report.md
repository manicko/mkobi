# `{code_context}` Report: Process-Architecture Audit Validation

**Plan file:** `.ai/audit/99-validation/01-process-architecture-validated-findings.md` (962 lines)
**Validated findings:** `TOPO-101 … TOPO-114` (14 findings, 5 CONFIRMED, 9 CORRECTED)
**Roadmap:** lines 838–856 (9 remediation steps)
**Rollout Safety:** lines 858–875
**Investigation date:** 2026-10-23
**Current HEAD:** `22860ba` (feat: add root API identification endpoint)
**Scope:** Read-only verification of the 9-step remediation roadmap against current source. No code or docs modified.

---

## 1. Per-Roadmap-Step Current State

### Step 1 — TOPO-101: Unblock the production edge

**Validation verdict:** CONFIRMED · HIGH · executable as filed

**Current state — matches validation report exactly:**

- `docker/docker-compose.yml:375` — `entrypoint: ["/etc/nginx/entrypoint-render.sh"]`  (exact)
- `docker/docker-compose.yml:385` — `read_only: true`; tmpfs at `:386-389` (`/tmp`, `/var/cache/nginx`, `/var/run`)  (exact)
- `docker/nginx/entrypoint-render.sh:9` — `set -eu`; `:12` `RENDERED=/etc/nginx/nginx.conf`; `:14` — `envsubst '${NGINX_CLIENT_MAX_BODY_SIZE}' < "$TEMPLATE" > "$RENDERED"`  (exact)
- `docker/nginx/entrypoint-render.sh` is mounted read-only at `:378-379`; `/etc/nginx/nginx.conf` is a regular file in the `nginx:1.27-alpine` image layer and is **not** covered by any of the three tmpfs mounts.
- `docker/docker-compose.yml:380` — `restart: unless-stopped`; `:395-396` — `profiles: [production]`; `:365-366` — `"80:80"`; `:362-364` — `depends_on: app: condition: service_healthy`.
- `docker/nginx/nginx.conf.template:57` — `location /api`; `:73` — `location /`  (exact, unchanged).

**No code change has occurred** for TOPO-101 since the validation report. The entry point still redirects to a read-only path under `read_only: true`.

**Documentation corrections noted by validation (both remain true):**
- The documented production invocation is `docs/10-deployment/deployment.md:231` (line 230 is its comment), not `:230`.
- `docker/docker-compose.yml:5` documents the production command **without** `--profile production`, so under that documented header `nginx` is not created at all; the exposure is reached through the `deployment.md` command.

**No shipped test** asserts either posture.

---

### Step 2 — TOPO-105: Segment-aware API guard and SPA allow-list

**Validation verdict:** CORRECTED · MEDIUM · executable as filed · **PARTIALLY MITIGATED since validation**

**Current state — core defect persists, `/` endpoint partially resolved:**

The `SPAStaticFiles` catch-all is still registered at `app.py:603-607`:
```python
application.mount(
    "/",
    SPAStaticFiles(directory=str(static_dir), html=True),
    name="static",
)
```
The `is_api_route` guard is still the literal prefix test at `app.py:589`:
```python
is_api_route = any(path.startswith(prefix) for prefix in API_PREFIXES)
```
where `API_PREFIXES = frozenset({"api/"})` at `app.py:565`. The `/apifoo` bypass still exists — `/apifoo` falls through to the SPA index with `200 text/html`.

**Change since the validation report (commit `22860ba`, 2026-10-23):**
A new `GET /` route was registered **before** the SPA mount at `app.py:495-510`:
```python
@application.get("/", tags=["health"])
async def root() -> dict[str, str]:
    return {
        "message": "BI Dashboard API",
        "status": "active",
        "version": config.app.version,
    }
```
This overrides the exact `/` path — it now returns JSON `200` instead of the SPA index, **regardless of bundle presence** (confirmed by `tests/test_static_bundle.py:207-227`: `test_root_returns_api_info_when_bundle_absent` and `test_root_returns_api_info_when_bundle_wrong` both assert 200 JSON).

**What is NOT resolved:**
- `/nonexistent-route-zzz` and `/apifoo` still return `200 text/html` with the SPA index (deep-link fallback).
- `/docs/oauth2-redirect` remains among the non-`/api/v1` routes (route count was 65 at validation; the `/` route adds one more, but it is a `Route` not an `APIRoute`).
- The validation report's blast-radius correction still holds: the `app` service has **no** `ports:` host mapping in `docker/docker-compose.yml`; the only host mapping is in the dev override at `docker-compose.override.yml:199` (`${APP_HOST_PORT:-8010}:8000`), and in that tier the mount is not registered (no bundle in dev image). The external-observability claim is still bounded by TOPO-101.

**Tests updated (commit `22860ba`):** `tests/test_static_bundle.py` now has `TestRootEndpoint` (lines 232–257) with `test_root_returns_api_identification` and `test_root_version_matches_config`, plus `TestPresenceStatesServed.test_root_returns_api_info` (line 189). Deep-link fallback is still asserted as 200 HTML at `test_deep_link_returns_html` (line 200).

**Verdict for roadmap:** The `/` path is mitigated. The catch-all tightening (segment-aware guard, SPA-owned-path allow-list) is **not yet done**. Step 2 is partially complete.

---

### Step 3 — TOPO-102: Call `setup_logging(...)` from `start_rq_worker()`

**Validation verdict:** CORRECTED · MEDIUM · executable as filed

**Current state — DEFECT STILL PRESENT (unchanged since validation):**

- `src/mkobi/core/logging_config.py:72` — `def setup_logging(log_level, log_file, json_logging)`  (definition, exact)
- `src/mkobi/app.py:24` — import; `app.py:44-48` — the **sole** call site:
  ```python
  setup_logging(
      log_level=config.log_level,
      log_file=config.log_file,
      json_logging=config.logging.json_logging,
  )
  ```
- `src/mkobi/rq_worker_wrapper.py:205-238` (`start_rq_worker`) — **no** `setup_logging` call. The path from `:205` to `worker.work()` at `:238` installs no handler, no `basicConfig`, no `dictConfig`.
- `src/mkobi/rq_worker_wrapper.py` does **not** import `setup_logging` at all. Its imports are `get_config` (line 20), `DEFAULT_QUEUE_NAME` (line 21), `WORKER_REQUIRED_MODULES, check_dependencies` (line 22).
- `rq_worker_wrapper.py:238` — `worker.work()`  (no `with_scheduler=True`; that transcript line never existed — confirmed by `git log -S`).
- `config.py:736-737` — `stale_processing_timeout_minutes: int = Field(default=30, ...)`. Note: validation corrected `config.py:741` → `:737`.
- `LOGGING__LEVEL: DEBUG` at `docker/docker-compose.override.yml:253`; `LOGGING__LOG_FILE: ""` at `:253` (intentionally not set, per the comment at `:249-252`).
- `LOGGING__JSON_LOGGING` at `docker/docker-compose.yml:288` — `LOGGING__JSON_LOGGING: ${LOGGING__JSON_LOGGING:-true}`.
- Worker replica count: `docker/docker-compose.yml:246-247` (base file) declares no `replicas` and no scale target — single worker.

**No code change has occurred** for TOPO-102 since the validation report. The `setup_logging` gap in the worker is unchanged.

**No shipped test** asserts the worker installs a logging handler.

---

### Step 4 — TOPO-103: Determine `QUEUED` status vs. persisted job id

**Validation verdict:** CONFIRMED · MEDIUM · recommendation's stated key (`processing_logs.metadata`) does not exist

**Current state — DEFECT STILL PRESENT (unchanged since validation):**

Two branches on the table; the validation report confirmed the `metadata` column does not exist, so the "persist job id" branch requires a schema change:

**Branch A (distinct `QUEUED` status) — chosen direction in plan:**
- `src/mkobi/models/enums.py:58-65` — `ProcessingStatus` has **no** `QUEUED` member:
  ```python
  class ProcessingStatus(StrEnum):
      STARTED = "started"
      UPLOADED = "uploaded"
      PROCESSING = "processing"
      COMPLETED = "completed"
      FAILED = "failed"
      ...
      @classmethod
      def valid_transitions(cls) -> ...:
          return {
              cls.STARTED: {cls.UPLOADED, cls.FAILED},
              cls.UPLOADED: {cls.PROCESSING, cls.FAILED},
              cls.PROCESSING: {cls.COMPLETED, cls.FAILED},
              ...
          }
  ```
- `src/mkobi/db/models/processing_logs.py` — **no** `metadata` column confirmed (columns: `id`, `dashboard_id`, `status`, `message`, `started_at`, `finished_at`, `error_code`; `__table_args__` at `:74-81`). The `status` column at `:43-50` is a SQLAlchemy `Enum(ProcessingStatus)` with `values_callable=lambda enum: [e.value for e in enum]` — adding `QUEUED` requires the enum to be extended; the column itself is a `String`-backed PostgreSQL enum.
- `src/mkobi/services/file_processing.py:236` — `await db.commit()` after the `UPLOADED` row is written; `:263-269` — `enqueue_processing_job(...)` is called **after** the commit. The `queue_job_id` at `:263` is a **local variable**, used only in the log line at `:275-277`, never persisted.
- `src/mkobi/workers/data_worker.py:530-607` — `mark_orphaned_uploaded_logs_failed`; the production UPDATE predicate at `:568-578`:
  ```python
  update(ProcessingLog)
  .where(
      ProcessingLog.status == ProcessingStatus.UPLOADED,
      ProcessingLog.started_at < cutoff,
  )
  .values(
      status=ProcessingStatus.FAILED,
      message="Worker restart: orphaned UPLOADED entry detected",
      finished_at=datetime.now(UTC),
  )
  ```
  The signature at `:532-533` takes only `timeout_minutes` and `session` — no queue handle.
- `src/mkobi/db/repositories/processing_log_repo.py:56` — `"started_at": datetime.now(UTC)` set at row creation (confirmed).
- `src/mkobi/services/data_service.py:445-480` — `get_processing_status` returns `log.status` directly at `:474` with no `QUEUED` mapping. The `progress` field at `:475` maps only `PROCESSING` (50) and `COMPLETED` (100); `UPLOADED` returns `progress=0` but is described as "awaiting processing" only in the docstring comment at `:469-471`.
- `src/mkobi/api/routes/upload.py:294-321` — `get_status_endpoint` returns the raw `ProcessingStatusResponse`, which carries `status=log.status` (no `QUEUED` → "awaiting processing" translation yet).
- `src/mkobi/config.py:736-737` — `stale_processing_timeout_minutes: int = Field(default=30, ...)`; wired into the sweep at `app.py:203-204` (confirmed at validation).
- Frontend `ProcessingStatus` (`frontend/src/shared/types/enums.ts:56-62`) — **no** `QUEUED` value. `tests/enums.test.ts:185-191` asserts the five shipped values only.
- Frontend status polling: `frontend/src/features/upload/api/uploadApi.ts:53` (confirmed at validation).

**No code change has occurred** for TOPO-103 since the validation report. No `QUEUED` status exists; no `processing_logs.metadata` column exists; `queue_job_id` is still a local variable.

**Tests:** `tests/test_processing_status.py` exists but I did not find a test asserting that `UPLOADED` rows survive the stale sweep. The sweep is partially tested via `tests/test_data_worker.py` (orphan sweep behavior), but the false-`FAILED`-on-`UPLOADED` window has **no regression guard**.

---

### Step 5 — TOPO-106: Blocked on product owner reopening TOPO-007 byte-identity ruling

**Validation verdict:** CORRECTED · LOW · re-typed · **NOT EXECUTABLE** without owner intervention

**Current state — BLOCKED as filed (unchanged):**

- `docs/SPEC.md:216` (change-log row 3.13) records TOPO-007 as a closed, deliberate decision:
  > "`Makefile.ps1` lint, format and typecheck now name that file individually rather than the `alembic/` directory, **whose applied migration must stay byte-identical**"
  > "**Also still open:** `alembic/versions/` stays outside both gates"

- `Makefile.ps1:262` — `ruff check src/ tests/ alembic/env.py`  (exact)
- `Makefile.ps1:266` — `ruff check --fix src/ tests/ alembic/env.py`  (exact)
- `Makefile.ps1:270` — `mypy src/ alembic/env.py`  (exact)
- `pyproject.toml:169` — `exclude = ["alembic/"]`  (exact)
- `alembic/versions/` contains exactly **10** migration scripts.
- `uv run ruff check alembic/ --output-format concise` → **4 errors**, all in `alembic/versions/82739c97fde1_add_error_code_column_to_processing_.py`:
  - `UP035` at `:8:1` — `from typing import Sequence, Union` (should be `collections.abc`)
  - `UP007` at `:16:16`, `:17:16`, `:18:13` — `Union[str, Sequence[str], None]` (should be `str | ...`)
- `uv run ruff check src/ tests/ alembic/env.py` → `All checks passed!`  (declared gate passes)
- `uv run mypy alembic/env.py --no-incremental` → `Success: no issues found in 1 source file`  (confirmed)

**No `[project.scripts]` change has occurred.** The broken shim `mko-get-mediascope = "mkobi.app:app"` is still at `pyproject.toml:54-55`.

**The ADJUDICATED file was moved** in commit `22860ba` from `.ai/decisions/ADJUDICATED-2026-10-03-product-owner-rulings.md` to `.ai/plans/decisions/ADJUDICATED-2026-10-03-product-owner-rulings.md`. It still contains the **PRF-7** flag at line 462:
> "must **not** assert the worker receives…"  (verbatim text preserved; the finding is known and unmade)

The old path `.ai/decisions/ADJUDICATED-2026-10-03-product-owner-rulings.md` referenced by the validation report no longer exists; the file lives at the new path.

**Step 5 is BLOCKED.** No recommendation should be executed until the owner reopens the TOPO-007 byte-identity decision. The four ruff errors are style-only, the directory is outside the gate by design, and auto-fixing would rewrite applied migrations — forbidden by the standing ruling.

---

### Step 6 — TOPO-104, TOPO-107, TOPO-108: Establish intent, then delete or wire

**Validation verdict:** CORRECTED · LOW (TOPO-104) · CORRECTED · LOW (TOPO-107) · CORRECTED · LOW (TOPO-108)

#### TOPO-104 — Dead-code entry-layer providers (deps.py)

**Current state — DEFECT STILL PRESENT (unchanged since validation):**

Four authorization providers declared and re-exported in `__all__`, with no route binding them:

| Symbol | Declared | Re-exported | Callers (re-derived) |
|---|---|---|---|
| `get_dashboard_permissions` | `deps.py:982` | `deps.py:87` | none |
| `require_role_dependency` | `deps.py:751` | `deps.py:78` | none — only its own docstring example at `:770` |
| `require_viewer_role` | `deps.py:733` | `deps.py:77` | only `ViewerUser` at `:979` |
| `ViewerUser` | `deps.py:979` | `deps.py:86` | none |

- `get_dashboard_permissions` is a real resolver: `deps.py:1009`, `:1015`, `:1021` issue `check_dashboard_access` calls returning `can_read` / `can_write` / `can_admin`. It could drift from the live `check_dashboard_access` usage at `deps.py:823`, `:867`, `:911`.
- **Undeclared blocker:** `tests/test_deps.py:599-601` asserts `("CurrentUser", "AdminUser", "EditorUser", "ViewerUser")` are in `deps.__all__`:
  ```python
  for name in ("CurrentUser", "AdminUser", "EditorUser", "ViewerUser"):
      assert name in vars(deps), f"expected alias {name!r} to be defined"
      public_defined.add(name)
  ```
  This test will fail if any of those four aliases (including `ViewerUser`) are removed without updating the test. `require_viewer_role` and `ViewerUser` cannot be removed without that test changing.
- `docs/` contains no reference to any of the four symbols (confirmed: zero hits).

**No code change has occurred** for TOPO-104 since the validation report.

#### TOPO-107 — Broken console-script shim

**Current state — DEFECT STILL PRESENT (unchanged since validation):**

- `pyproject.toml:54-55`:
  ```toml
  [project.scripts]
  mko-get-mediascope = "mkobi.app:app"
  ```
- `src/mkobi/app.py` exposes **no** module-level `app` — the factory is `create_app()` at `app.py:302` (validation cited `:302`-area; original finding cited `main.py:29` which corrected to `main.py:17`).
- `src/mkobi/main.py:17` — `app = create_app()` (exact, as corrected by validation).
- `mkobi.app has app attr: False` / `ImportError: cannot import name 'app' from 'mkobi.app'` — confirmed unreproducible only by the fact that nothing invokes the shim.
- `/app/.venv/bin/mko-get-mediascope` exists in the shipped image, with contents calling `from mkobi.app import app` then `app()` — a shim that cannot import.
- `mko-get-mediascope` matches no module in this repository.
- **No shipped test** asserts the entry point.

**No code change has occurred** for TOPO-107 since the validation report.

#### TOPO-108 — Duplicated test-database drop without guards

**Current state — DEFECT STILL PRESENT (unchanged since validation):**

Two code paths drop a test database:

**Creation** (guarded) — `tests/conftest.py:626-632`:
```python
starter_config = DatabaseStarterConfig(
    ...
    recreate_test_db=True,
)
await DatabaseStarter(starter_config).recreate_test_database()
_test_db_created = True   # conftest.py:634 (validation cited :633)
```

**Teardown** (unguarded) — `tests/conftest.py:169-230`:
- `:93` — `_test_db_created = False` (module-level flag)
- `:182-183` — `if not _test_db_created: return`
- `:203-205` — `SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = :name AND pid <> pg_backend_pid()`
- `:216-221` — `DDL("DROP DATABASE IF EXISTS %(name)s", context={"name": quoted_db_name})`
- `:43-47` — `MKOBI_TEST_RUN_ID` warning; `:49-51` — `f"bidb_test_{run_token}{worker_id}"`

**Guarded path** (never called in tests/):
- `assert_safe_test_database_name` — defined `src/mkobi/db/starter.py:87`, called only at `src/mkobi/db/starter.py:321` (one call)
- `acquire_test_database_recreate_lock` — defined `src/mkobi/db/starter.py:70` (validation cited `:370`), called only at `src/mkobi/db/starter.py:370` (one call)
- `src/mkobi/db/test_database_lock.py:93-144` — matches validation citation (single-statement `pg_advisory_lock` at `:130`, bounded by transaction-scoped `lock_timeout`)

**Citation correction (validation): all `starter.py` anchors were stale by 100–300 lines.** The audit cited `:397-620` for `recreate_test_database` — actual `def` at **`:276`**.

**Blast radius bounded:** database name is constructed (`bidb_test_<token><worker_id>`), bound through `conn.dialect.identifier_preparer.quote`, so no `MKOBI_TEST_RUN_ID` value can address a non-test database. Reaching another run's data requires token reuse, which is forbidden by both the code's warning and `.kilo/rules/commands.md`.

**No code change has occurred** for TOPO-108 since the validation report.

---

### Step 7 — TOPO-112: Correct `docs/SPEC.md:185`

**Validation verdict:** CORRECTED · LOW · documentation-only

**Current state — DEFECT STILL PRESENT (unchanged since validation):**

- `docs/SPEC.md:185` contains the sentence **verbatim** (confirmed by direct read):
  > The `rq-worker` service does not need these variables — it receives its target from the explicit `--url redis://redis:6379/0` command line, and its worker code reads no Redis configuration.

- **No `--url` on the command line:** `docker/docker-compose.yml:247` — `command: ["/app/.venv/bin/python", "-m", "mkobi.rq_worker_wrapper"]`  (validation corrected `:250` → `:247`; exact)
- **The worker does read Redis configuration:** `src/mkobi/rq_worker_wrapper.py:218-219` — `if redis_url is None: redis_url = _build_redis_url()`; `_build_redis_url()` at `:45-24` resolves `get_config().redis.host / .port / .db / .password`. `RedisSettings` is at `src/mkobi/config.py:419` (validation corrected `:639-650` → `:419`; exact).
- The quoted `RuntimeError` at `:226-228` does **not** exist — the actual failure is the `ConnectionError` raised by `check_redis_connection` at `:111-113`.
- The base compose supplies `REDIS__HOST` / `REDIS__PORT` / `REDIS__DB` to the worker at `docker/docker-compose.yml:281-283` (validation corrected `:277-280` → `:281-283`; exact).

**The ADJUDICATED file** (`.ai/plans/decisions/ADJUDICATED-2026-10-03-product-owner-rulings.md:462`) still flags this sentence as **PRF-7** — known and unmade.

**No code or docs change** has occurred for TOPO-112 since the validation report.

---

### Step 8 — TOPO-113: Add the dev `frontend` healthcheck

**Validation verdict:** CORRECTED · LOW · executable as filed

**Current state — DEFECT STILL PRESENT (unchanged since validation):**

- `docker/docker-compose.override.yml:102-121` — `frontend` service declares **no** `healthcheck`. It is the only dev-tier long-lived component without one.
- Healthchecks exist at:
  - `docker/docker-compose.yml:37-46` — `db` (`pg_isready`)
  - `docker/docker-compose.yml:200-206` — `app` (`curl /health`)
  - `docker/docker-compose.yml:222-227` — `redis` (`redis-cli ping`)
  - `docker/docker-compose.yml:268-273` — `rq-worker` (registry probe)
  - `docker/docker-compose.yml:390-394` — `nginx` (`wget --spider`)
- `Invoke-Up` is defined at `Makefile.ps1:138-149` (validation corrected `:397-400` → `:138-149`; exact):
  ```
  docker compose @DevCompose rm -sf migrate
  docker compose @DevCompose up -d --wait --wait-timeout $UpTimeout
  ```
  The `--wait` flag is present, so `--wait` blocks until healthy — but `frontend` has no healthcheck to observe.
- `docker/Dockerfile.frontend.dev:28` — `CMD ["npm", "run", "dev", "--", "--host", "0.0.0.0"]`  (exact)
- `docker/Dockerfile.frontend.dev:21` — `EXPOSE 5173`  (exact)
- `docker/docker-compose.override.yml:107` — `"5173:5173"` port mapping  (exact)
- Live confirmation (from validation): `docker ps` showed `mkobi-frontend-1 Up …` with no health status.

**No code or config change** has occurred for TOPO-113 since the validation report.

---

### Step 9 — TOPO-109, TOPO-110, TOPO-111, TOPO-114: Layering moves and dead-surface decisions (no ordering dependencies)

#### TOPO-109 — Import cycle: error layer imports back into entry module

**Validation verdict:** CONFIRMED · LOW · executable as filed

**Current state — DEFECT STILL PRESENT (unchanged since validation):**

- `src/mkobi/utils/exceptions.py:357-362` — matches the quoted block **character for character** (confirmed by read):
  ```python
  # This handler builds its own JSONResponse and therefore never traverses
  # SecurityHeadersMiddleware (which is registered innermost). Stamp the
  # same baseline headers here so an unhandled 500 is not served without
  # them. The single definition lives in mkobi.app (SECB-3); the import is
  # local because mkobi.app imports this module.
  from mkobi.app import build_security_headers
  ```
- `src/mkobi/app.py:491-493` (validation corrected `:492-493` → `:491-493`):
  ```python
  # Register exception handlers before static files
  from mkobi.utils.exceptions import add_exception_handlers
  add_exception_handlers(application)
  ```
- `src/mkobi/main.py:14` — the only forward import of `mkobi.app`. A repository-wide search for `from mkobi.api` / `import mkobi.api` outside `api/` returns **no** matches — confirming this is the only back-import into the entry layer.
- `build_security_headers` is defined at `app.py:53-69` (validation cited `:53`; original finding cited `:72-76` for `SecurityHeadersMiddleware`).
- `SecurityHeadersMiddleware` is defined at `app.py:72`, registered at `app.py:358`.

**No code change has occurred** for TOPO-109 since the validation report.

#### TOPO-110 — Entry layer performs a repository query directly

**Validation verdict:** CONFIRMED (one citation corrected) · LOW · executable as filed

**Current state — DEFECT STILL PRESENT (unchanged since validation):**

- `src/mkobi/api/deps.py:602` — `repo = UserRepository()`  (exact; original finding cited `deps.py:602-603`)
- `src/mkobi/api/deps.py:603` — `user = await repo.get(id=user_id, db=db)`  (validation corrected the stale quoted call `repo.get(str(current_user.id), db)` → actual `repo.get(id=user_id, db=db)`)
- `get_current_user_dependency` is defined at `deps.py:535` (validation corrected `:539-546` → `:535`; exact)
- `check_dashboard_access` calls at `deps.py:823`, `:867`, `:911`  (exact)
- `get_dashboard_permissions` `can_read` / `can_write` / `can_admin` triple at `deps.py:1009`, `:1015`, `:1021`  (exact)

**No code change has occurred** for TOPO-110 since the validation report.

> **Adjacent code movement (context only):** Commit `59d18c4` (2026-10-05, "refactor(permissions): remove the unreachable identity resolver") deleted `get_current_user` and `_get_current_user_with_session` from `core/permissions.py` (122 lines removed), along with `_decode_token_cached`. This resolves the SPEC.md:3.24 note that `core/permissions.py::_get_current_user_with_session` had zero production callers and was planned for deletion. The module is now **223 lines** (validation cited 353; the trim removed the unreachable identity resolver). `check_dashboard_access` remains at `core/permissions.py:118`. This is **not** part of the TOPO-109/110/111/114 set but confirms the layering cleanup direction is active.

#### TOPO-111 — Unused per-user upload tree (Redis-pair half REJECTED)

**Validation verdict:** CORRECTED · LOW · **REJECTED** the `get_redis_client` / `close_redis_client` half

**Current state — per-user tree DEFECT STILL PRESENT; Redis pair REJECTED (unchanged):**

**Surviving half (CONFIRMED):**
- `src/mkobi/utils/file_utils.py:18` — `def get_user_temp_dir(user_id: UUID | str) -> Path:`  (exact)
- `src/mkobi/utils/file_utils.py:27` — `cache_dir = Path(platformdirs.user_cache_dir("mkobi", appauthor=False))`  (exact)
- `src/mkobi/utils/file_utils.py:28` — `temp_dir = cache_dir / "uploads" / str(user_id)`  (exact)
- `src/mkobi/utils/file_utils.py:29` — `temp_dir.mkdir(parents=True, exist_ok=True)`  (exact)
- `src/mkobi/utils/file_utils.py:34` — `def cleanup_temp_dir(temp_dir: Path) -> None:`  (exact)
- Re-exported at `src/mkobi/utils/__init__.py:9`, `:13`, `:14`  (exact)
- **No caller anywhere.** `user_cache_dir` occurs only inside `get_user_temp_dir` itself.
- Upload admission uses the other path: `src/mkobi/api/routes/upload.py:203` and `src/mkobi/services/file_processing.py:199`, both `Path(get_config().upload_temp_dir)`.
- The sweep globs exactly one directory: `src/mkobi/services/file_cleanup.py:73-74` (`/app/data/tmp_uploads` with `*.csv*` pattern). A tree under `user_cache_dir` would fall outside every sweep.
- `AGENTS.md` §5 names both locations explicitly.

**Rejected half (get_redis_client / close_redis_client):**
- `src/mkobi/core/redis_client.py` — no callers in `src/`, but it is a **tested public surface**:
  - `tests/conftest.py:491` — `import get_redis_client as _REAL_SYNC_REDIS_FACTORY`; `:503` — documentation; `:522` — monkeypatch.
  - `tests/test_redis_client_sharing.py:21,23,52,82,233,238` — imports and calls both functions; module docstring at `:3` names the defect they pin.
  - `tests/test_redis_client_bound.py:20` — imports `get_redis_client`.
- Three shipped test modules bind both functions. Deleting them would break tests.

**No code change has occurred** for TOPO-111 since the validation report.

#### TOPO-114 — Dev toolchain ships forbidden library stubs

**Validation verdict:** CONFIRMED · LOW · executable as filed

**Current state — DEFECT STILL PRESENT (unchanged since validation):**

- `pyproject.toml:210-231` is the `[dependency-groups] dev` list.
- `pyproject.toml:219` — `"pandas-stubs==3.0.0.260204",`  (exact)
- Six unused tools:
  - `:212` — `black`
  - `:213` — `isort`
  - `:222` — `twine`
  - `:224` — `flake8`
  - `:226` — `autopep8`
  - `:228` — `libcst`
- `Makefile.ps1:262-270` holds the only three quality targets — `lint` (ruff), `format` (ruff), `typecheck` (mypy). All are `ruff` / `mypy`. No target invokes `black`, `isort`, `twine`, `flake8`, `autopep8`, or `libcst`.
- A repository-wide search for `^\s*(import pandas|from pandas)` over `src/` returns zero matches.
- `AGENTS.md` §3 lists pandas under **Запрещено** and names Polars as the only dataframe library.

**Additional context (commit `22860ba`):** The commit also reorganized stale `.ai/` audit/plan files into `.ai/plans/decisions/` and added `.agents/` skill definitions and `.codex/` agent configuration. This is governance/tooling scaffolding, not a code change to TOPO-114's targets.

**No code or dependency change** has occurred for TOPO-114 since the validation report.

---

## 2. Plan vs Reality Verdict Per Step

| Step | Finding(s) | Verdict | Plan claims hold? | Notes |
|---|---|---|---|---|
| 1 | TOPO-101 | CONFIRMED · HIGH | **MATCH** — defect persists, fully executable as filed | No code/config change since validation |
| 2 | TOPO-105 | CORRECTED · MEDIUM | **PARTIALLY DRIFTED** — `/` endpoint added (app.py:495), but catch-all + `/apifoo` bypass still exist | Commit `22860ba` partially mitigates; tightening not done |
| 3 | TOPO-102 | CORRECTED · MEDIUM | **MATCH** — no `setup_logging` in worker; sole call at app.py:44 | No code change since validation |
| 4 | TOPO-103 | CONFIRMED · MEDIUM | **MATCH** — no `QUEUED` member, no `metadata` column, `queue_job_id` is local | Original finding's premise (persist job id via `metadata`) refuted; two branches still valid |
| 5 | TOPO-106 | CORRECTED · LOW | **BLOCKED** — requires opening TOPO-007 byte-identity ruling (SPEC.md:216, PRF-7) | 4 ruff errors confirmed at HEAD; not executable without owner action |
| 6 | TOPO-104/107/108 | CORRECTED · LOW | **MATCH** — all three defects persist; test_deps.py:599-601 is blocker for 104 | No code change since validation |
| 7 | TOPO-112 | CORRECTED · LOW | **MATCH** — SPEC.md:185 still verbatim-false | No docs change since validation; PRF-7 still flags it |
| 8 | TOPO-113 | CORRECTED · LOW | **MATCH** — frontend still has no healthcheck | No config change since validation |
| 9 | TOPO-109/110/111/114 | CONFIRMED/CORRECTED · LOW | **MATCH** — all defects persist; TOPO-111 Redis half correctly rejected | Adjacent cleanup: `59d18c4` removed dead `get_current_user` from permissions.py |

---

## 3. Architecture & Constraints

**Layering (AGENTS.md §5):** `utils/` → `core/` → `services/` → `api/` → `db/` (downward-only dependency direction). `core/` holds no business logic, only cross-stack primitives. `SecurityHeadersMiddleware` and `build_security_headers` currently live in `app.py` (highest layer) — TOPO-109 recommends moving them to `core/`.

**Error handling (AGENTS.md §3):** RFC 7807 Problem Details. `ErrorCode` StrEnum at `src/mkobi/models/enums.py:235-288`. `AppException` in `src/mkobi/utils/exceptions.py`. Never raise `HTTPException` directly in services. Register via `add_exception_handlers(app)`.

**Data flow (AGENTS.md §5):** Upload → staging via `platformdirs` (`UploadSettings.temp_dir` = `user_data_dir("mkobi", "ZOO") / "tmp_uploads"`) → validate → parse (Polars) → transform + aggregate → `aggregated_data` table → frontend via `/data/aggregated`.

**Test isolation (docs/06-backend/testing.md, `.kilo/rules/commands.md`):** Each pytest run gets its own `bidb_test_<token>` database; `tests/conftest.py:49-51` constructs the name; session-end teardown drops it. `setup_test_database` is not autouse.

**Migration rule (SPEC.md:216, change-log row 3.13):** Applied migrations must stay byte-identical; `Makefile.ps1` names `alembic/env.py` individually, not `alembic/`.

**StrEnum rule (AGENTS.md §4):** All fixed values via `Enum`/`StrEnum`. A new `QUEUED` status must go in `src/mkobi/models/enums.py` and be mirrored in `frontend/src/shared/types/enums.ts` (+ test at `tests/enums.test.ts:185-192`).

**No `print()` / no pandas / no f-string SQL / English-only** in all comments, logs, docstrings.

---

## 4. Discrepancies & Risks

### A. TOPO-105 partially resolved between validation and HEAD

Commit `22860ba` (`22860ba35d9f89ee4f447deb7319eb557cc1da2b`) added a `GET /` route at `app.py:495-510` returning JSON API identification, registered **before** the SPA mount. The test file `tests/test_static_bundle.py` was updated to assert `GET /` returns `200` JSON (lines 189–227, 240–257). This **narrows the blast radius** but does not eliminate TOPO-105: `/nonexistent-route-zzz` and `/apifoo` still return `200 text/html` + SPA index via the `SPAStaticFiles.get_response` fallback at `app.py:577-601`. The route count increased from 65 to 66 (the new `/` is a `Route`, not an `APIRoute`).

### B. TOPO-102 still unmitigated — worker silently drops all application logs

The `rq-worker` component performs all data processing (`workers/data_worker.py:530-607`, `mark_orphaned_uploaded_logs_failed`; `_process_csv_file_async` at `:236+`) and emits **zero** JSON application records. The validation reproduced this live: `docker logs mkobi-rq-worker-1` shows only RQ's own logger lines. The `LOGGING__LEVEL` / `LOGGING__JSON_LOGGING` environment variables declared at `docker/docker-compose.yml:275,288` and `docker/docker-compose.override.yml:253` are **inert** for this service — they are never read because `setup_logging` is not called. This is the single highest-impact remaining operational gap: a wedged or crashing job is indistinguishable from an idle queue (single worker replica, no scale target at `docker-compose.yml:246-247`).

### C. TOPO-103 — two remediation branches, one blocked by schema decision

The recommendation's original "persist job id in `processing_logs.metadata`" branch is **not executable** — no `metadata` column exists (`db/models/processing_logs.py` columns: `id`, `dashboard_id`, `status`, `message`, `started_at`, `finished_at`, `error_code`). Only the `QUEUED` branch (Branch A) is viable without a schema change: it requires adding `QUEUED` to `ProcessingStatus` (a `StrEnum` change that also affects the PostgreSQL `Enum` at `processing_logs.py:43-50`) and updating the frontend `ProcessingStatus` const at `enums.ts:56-62` + `tests/enums.test.ts:185-191`. Rollout must drain/reconcile existing `UPLOADED` rows older than the horizon before deploy (30 min default, `config.py:736-737`).

### D. TOPO-106 is a no-op until the owner reopens TOPO-007

The 4 ruff errors in `alembic/versions/82739c97fde1_add_error_code_column_to_processing_.py` (UP035 at `:8:1`; UP007 at `:16:16`, `:17:16`, `:18:13`) are style-only and were already measured by `VAL-14-002` in `.ai/plans/_code-context/14-schema-migrations-code-context.md:318`. Auto-fixing them would rewrite an applied migration, violating the standing ruling at `SPEC.md:216`. The `tools` service gained `profiles: ["ci"]` in commit `b660baf` (dev override) — this prevents `up --wait` from timing out on the one-shot `tools` container but does **not** change the alembic exclusion.

### E. ADJUDICATED file relocated

Commit `22860ba` moved `.ai/decisions/ADJUDICATED-2026-10-03-product-owner-rulings.md` → `.ai/plans/decisions/ADJUDICATED-2026-10-03-product-owner-rulings.md`. The validation report's path reference (`.ai/decisions/...`) is now **stale**. The file still contains the **PRF-7** flag at line 462. Any tooling or human following the old path will not find it.

### F. Adjacent cleanup already executed (not part of TOPO roadmap)

Commit `59d18c4` ("refactor(permissions): remove the unreachable identity resolver") deleted `get_current_user` and `_get_current_user_with_session` from `core/permissions.py` (122 lines removed). This resolves the SPEC.md:3.24 note that those symbols had zero production callers and were planned for deletion. The module dropped from 353 to 223 lines. This is the **only** substantive code change since the validation report that touches a finding's domain — and it was not one of the 14 TOPO findings' targets.

---

## 5. Blocking Product-Owner Questions

These are **not** engineering decisions — they require owner judgment and gate further action:

1. **[TOPO-101 vs TOPO-105 sequencing]** The validation report notes TOPO-101 removes the external path to TOPO-105's observable behaviour. Is the owner satisfied with the partial `/` mitigation (commit `22860ba`), or does the full segment-aware allow-list still need to ship before TOPO-101 is unblocked? The two findings are coupled: fixing TOPO-101 makes TOPO-105's catch-all observable from the edge.

2. **[TOPO-103 direction]** Which branch — `QUEUED` status (no schema change, frontend enum update needed) or persist `queue_job_id` (requires an Alembic migration adding a column to `processing_logs`)? The `metadata` branch in the original recommendation is non-viable (no such column exists). This decision gates the Alembic work in step 5's domain.

3. **[TOPO-106 / TOPO-007]** Reopen the byte-identity ruling at `SPEC.md:216`? The four ruff errors in `alembic/versions/82739c97fde1_...` are auto-fixable style, but any fix to applied migrations must preserve byte-identity. Owner must decide: extend gates to `alembic/` (as an explicit path, never `--fix` in place) or leave the directory outside the contract.

4. **[TOPO-104 intent]** Is `get_dashboard_permissions` (deps.py:982-1027) intended as the future permission endpoint shape, or residue? `tests/test_deps.py:599-601` blocks removal of `ViewerUser` and `require_viewer_role`. Owner must declare intent before any deletion.

5. **[TOPO-111 intent]** Same question for `get_user_temp_dir` / `cleanup_temp_dir` (file_utils.py). Either wire upload admission and the sweep onto them, or delete them and correct `AGENTS.md` §5. The rejection of the `get_redis_client` half is final — three test modules bind those functions.

6. **[ADJUDICATED file location]** The file moved in `22860ba` from `.ai/decisions/` to `.ai/plans/decisions/`. Update any external references (the validation report cites the old path) and confirm the PRF-7 non-ruling stands.

---

## 6. Relevant Existing Test Coverage

| Test file | What it asserts | Coverage gap |
|---|---|---|
| `tests/test_static_bundle.py:144-167` | `TestPresenceStatesRouteTable` — mount verdict for absent/wrong/correct bundles | Does **not** assert `/nonexistent-route-zzz` or `/apifoo` returns 404 — still asserts 200 HTML for deep links (`:200-206`) |
| `tests/test_static_bundle.py:232-257` | `TestRootEndpoint` — `GET /` returns 200 JSON, version matches config | Only the `/` path; does not cover the catch-all bypass |
| `tests/test_deps.py:553-611` | `TestExportSurface` — `__all__` matches the public module surface; asserts `CurrentUser`/`AdminUser`/`EditorUser`/`ViewerUser` are defined (599-601) | **Blocker** for TOPO-104 deletion — no test asserts the four dead-code symbols can be removed |
| `tests/test_deps.py` (overall) | No test asserts `get_dashboard_permissions`, `require_role_dependency`, `require_viewer_role`, `ViewerUser` have any callers | These four are untested dead code |
| `tests/test_data_worker.py` | Tests the orphan sweep behavior of `mark_orphaned_uploaded_logs_failed` | Does **not** test that a legitimately-queued `UPLOADED` row survives the sweep within the horizon — the false-`FAILED` window has no guard |
| `tests/test_redis_client_sharing.py:1-3`, `:21,23,52,82,233,238` | Exercises `get_redis_client` / `close_redis_client` against real and fake Redis | Confirms the TOPO-111 Redis half is **intentional, tested surface** — cannot be deleted |
| `tests/test_redis_client_bound.py:20` | Imports `get_redis_client` | Same confirmation |
| `tests/test_starter.py` | `recreate_test_database` grant transactionality assertion | Covers the **creation** path (guarded) but **not** the teardown path in `conftest.py:169-230` (unguarded) — no test asserts the inline `DROP` shape |
| `tests/enums.test.ts:185-192` | `ProcessingStatus` has the 5 shipped values | Would need updating if `QUEUED` is added (TOPO-103, Branch A) |
| `tests/test_config.py` | Asserts credential key names for the `tools` service | Unrelated to TOPO-106's alembic gate; no test asserts the gate covers `alembic/versions/` |

---

## 7. Summary: What Was Done

The validation phase (lines 1–837 of the report file) **independently reproduced all 14 findings** from source: TOPO-101 (nginx read-only entrypoint), TOPO-102 (worker logging gap), TOPO-103 (stale sweep false-FAILED), TOPO-104 (dead-code providers), TOPO-105 (SPA catch-all), TOPO-106 (alembic gates), TOPO-107 (broken shim), TOPO-108 (duplicated test-db drop), TOPO-109 (import cycle), TOPO-110 (deps.py repository query), TOPO-111 (unused upload tree + rejected Redis pair), TOPO-112 (stale SPEC.md:185), TOPO-113 (frontend no healthcheck), TOPO-114 (pandas-stubs). It **re-derived all stale line anchors**, **corrected 16 citation errors**, **refuted 4 sub-claims** (VAL-01-001 through VAL-01-004), and **produced a 9-step remediation roadmap** (lines 838–856).

The two commits since the validation report (`59d18c4` and `22860ba`) executed **one adjacent cleanup** (removing dead identity resolvers from `core/permissions.py`, resolving the SPEC.md:3.24 note) and **one partial TOPO-105 mitigation** (adding `GET /` JSON endpoint at app.py:495). Neither addressed the HIGH-severity TOPO-101 (production edge crash-loop) or the MEDIUM TOPO-102 (worker silent on all logs).

All 14 findings remain actionable. Steps 1, 3, 4, 5 (blocker), 6, 7, 8, 9 are **unchanged**. Step 2 is **partially complete**. Step 5 requires owner intervention (open TOPO-007). Steps 3, 4, 104 need no owner decision.
