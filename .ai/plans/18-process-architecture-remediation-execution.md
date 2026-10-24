---
audit_phase: 01-process-architecture
source_plan: .ai/audit/99-validation/01-process-architecture-validated-findings.md
code_context: .ai/audit/99-validation/zz-code_context-report.md
code_context_authority: verified at HEAD 22860ba; overrides every stale line anchor in the source plan
source_head: 22860ba
findings_discharged: TOPO-101 … TOPO-114 (14 validated findings, 9 roadmap steps)
blocks: 13
status: planned
---

# Phase 01 — Process Architecture: Remediation Execution Plan

- **Status:** **PLANNED.** No block has been executed. This file is the execution DAG and the per-block
  semantic task skeleton that Planner agents refine during execution.
- **Written:** 2026-10-23 · **Source HEAD:** `22860ba`.
- **Source of truth:** `.ai/audit/99-validation/01-process-architecture-validated-findings.md`
  (§Roadmap, §Rollout Safety, §Cross-Finding Analysis).
- **Verified state:** `.ai/audit/99-validation/zz-code_context-report.md` (per-step current state,
  plan-vs-reality verdicts, discrepancies, blocking owner questions, test-coverage matrix).
- **Read-only inputs:** every file under `.ai/audit/**`, the sibling `01-validate-*` artifacts and the
  code-context report. **No audit file is edited by this phase.** No existing audit phase file is changed.
- **Scope rule:** every target in this plan is a **symbol, module, class, function, method, component,
  route, config key or table — never a line number.** Line numbers appear only inside quoted tool
  diagnostics used as evidence.
- **Not a redesign.** Where the roadmap report already says "executable as filed", that instruction is
  honored verbatim. No speculative refactor is introduced.

---

## (a) Purpose and source-anchor authority

This plan transforms the 9-step remediation Roadmap into atomic, dependency-ordered execution blocks.
Each block carries a goal, a scope expressed as semantic code units, dependencies, risks, required agent
roles and a placeholder task description. The block boundary is chosen to maximize **independent
reviewability and safe rollout sequencing**, not to mirror the conceptual numbering of the roadmap.

Where the code-context report contradicts the source plan (the plan was written at `716c755`; the tree is
now `22860ba`), **the code-context report's verified-at-HEAD result is authoritative** and the source
plan's claim is corrected in place inside the relevant block. The two known drifts are recorded in §(c):

- TOPO-105 is **partially mitigated** by `22860ba` (a `GET /` JSON route was registered before the SPA
  mount; the catch-all and the `/apifoo` bypass persist).
- The ADJUDICATED rulings file moved from `.ai/decisions/` to `.ai/plans/decisions/` (PRF-7 still stands).

The phase discharges **14 `TOPO-*` findings** across **9 roadmap steps** and raises no new finding of its
own. It also respects **VAL-01-001 … VAL-01-004** (audit-transcript defects) by forbidding the two
recommendations those records disqualify as filed (TOPO-102's invented transcript lines; TOPO-106's
non-existent third gate line).

---

## (b) Coupling, co-release and decision gates

Three structural facts constrain the DAG and are encoded as explicit edges:

1. **TOPO-101 ⟷ TOPO-105 are coupled.** Fixed in the wrong order, the edge fix (TOPO-101) makes the
   catch-all defect (TOPO-105) externally observable for the first time. The source report: *"Sequence
   TOPO-105's tightening before or with the edge fix, not after."* They are kept as **two blocks** (two
   surfaces, two reviewers) bound by a **co-release edge**: `RB-2` (TOPO-101) must not ship before `RB-1`
   (TOPO-105) is landed in the same rollout.

2. **TOPO-102 enables TOPO-103.** The worker-logging fix is what makes a queued-but-orphaned upload
   diagnostically visible. `RB-4` (TOPO-103) is sequenced **after** `RB-3` (TOPO-102) for validation, and
   `RB-3` is otherwise independent of every other step.

3. **Three blocks carry a blocking owner decision and one is blocked outright.** These are **flagged,
   not decided** (see §(d) per block and §(g) owner questions):

   | Gate | Block | Nature |
   |---|---|---|
   | TOPO-103 branch (distinct `QUEUED` status vs. persisted job id) | `RB-4` | RESOLVED — Branch A (done: commit 69e0976) |
   | TOPO-104 intent (`get_dashboard_permissions` residue vs. future shape) | `RB-5` | Owner ruling RESOLVED — DELETE (residue) |
   | TOPO-111 intent (wire the per-user tree vs. delete it) | `RB-10` | **RESOLVED — WIRE (F1)**; Redis pair REJECTED, do not touch |
   | TOPO-106 / TOPO-007 byte-identity ruling | `RB-11` | **BLOCKED — do not execute** |

---

## (c) Execution DAG

```
                          ┌──────────────────────────┐
   [no owner gate]        │  RB-1  TOPO-105          │   route-surface integrity
                          │  (coupled head)          │
                          └────────────┬─────────────┘
                                       │ co-release (RB-1 ships with or before RB-2)
                                       ▼
                          ┌──────────────────────────┐
                          │  RB-2  TOPO-101          │   production edge unblock
                          │  (coupled tail)          │
                          └──────────────────────────┘

                          ┌──────────────────────────┐        ┌──────────────────────────┐
                          │  RB-3  TOPO-102          │──soft──▶│  RB-4  TOPO-103         │
                          │  worker logging          │  (diagnosability)  │  status semantics │
                          └──────────────────────────┘        └───────────┬──────────────┘
                                                                         │ owner branch gate
                                                                         ▼
                                                              [schema decision: QUEUED vs id]

   Independent LOW-band blocks (parallel-safe among themselves, serialized on the single implementor):
   ┌──────────────────┐ ┌──────────────────┐ ┌──────────────────┐ ┌──────────────────┐ ┌──────────────────┐
   │ RB-6             │ │ RB-7             │ │ RB-8             │ │ RB-9             │ │ RB-5             │
   │ TOPO-107+114     │ │ TOPO-108         │ │ TOPO-109+110     │ │ TOPO-112+113     │ │ TOPO-104         │
   │ pyproject        │ │ conftest dedup   │ │ entry layering   │ │ doc + dev ready  │ │ dead providers   │
   └──────────────────┘ └──────────────────┘ └──────────────────┘ └──────────────────┘ └────────┬─────────┘
                                                                                                │ owner intent gate
   ┌──────────────────┐                    ┌──────────────────────────┐
   │ RB-10            │                    │ RB-11  TOPO-106          │
   │ TOPO-111         │                    │ BLOCKED — do not execute │  (owner must reopen TOPO-007)
   │ owner intent     │                    └──────────────────────────┘
   └──────────────────┘

   Terminal:
   ┌────────────────────────────────────┐        ┌────────────────────────────────────┐
   │ RB-12  Docs update                 │───────▶│ RB-13  Final validation            │
   │ blocked_by: all executed code      │        │ blocked_by: RB-12                  │
   └────────────────────────────────────┘        └────────────────────────────────────┘
```

**Ordering edges (hard):**

- `RB-2.blocked_by = RB-1` — co-release: the segment-aware guard and SPA allow-list (RB-1) land with or
  before the edge fix (RB-2). Not after.
- `RB-4.blocked_by = RB-3` — worker logging must land first so the TOPO-103 fix is diagnosable and its
  rollout observable.
- `RB-12.blocked_by = {every executed RB-1…RB-10}`.
- `RB-13.blocked_by = RB-12`.

**Ordering edges (soft / gated):**

  - `RB-4.blocked_by += owner TOPO-103 branch ruling` (technical-uncertainty gate; see RB-4) — **RESOLVED: Branch A (QUEUED)**
  - `RB-5.blocked_by += owner TOPO-104 intent ruling` — **RESOLVED (DELETE); RB-5 is executable.**
  - `RB-10.blocked_by += owner TOPO-111 intent ruling` — **RESOLVED (F1 — WIRE); RB-10 is executable.**
  - `RB-11` has **no** execution path — it terminates at the owner gate.

**Parallelism:** blocks `RB-3`, `RB-5…RB-10` have no mutual ordering dependency. Project rule caps
execution at **2 parallel subagents and 1 implementor at a time**, so these are serialized on the
implementor; only Audit/Research/Plan roles may overlap. `RB-1`+`RB-2` are a single release train.

**Drift reconciliation (applied in this plan):**

| # | Source-plan claim | Verified at `22860ba` | Correction |
|---|---|---|---|
| D1 | TOPO-105 catch-all fully open | `GET /` returns JSON `200` (registered before the SPA mount); `/apifoo` and `/nonexistent-route-zzz` still return `200 text/html` | RB-1 scope narrows to the **segment-aware guard + SPA allow-list**; the `/` path is out of scope |
| D2 | ADJUDICATED file at `.ai/decisions/…` | moved to `.ai/plans/decisions/ADJUDICATED-2026-10-03-product-owner-rulings.md` (PRF-7 intact) | RB-9 (TOPO-112) cites the new path |
| D3 | TOPO-104/107/108 all "executable" | TOPO-104 was blocked by `tests/test_deps.py` export-surface test; 107/108 unblocked | RB-5 unblocked by the owner DELETE ruling; the `test_deps.py` edit is specified in `.ai/tasks/RB5-topo-104-delete-dead-providers.yaml`; RB-6/RB-7 executable |

---

## (d) Blocks

### RB-1 — TOPO-105: Segment-aware API guard and SPA-owned-path allow-list

- **Goal.** Stop the catch-all `StaticFiles` mount from answering undeclared paths with `200 text/html`,
  while preserving legitimate SPA deep links. Make `/apifoo` no longer match the API guard.
- **Severity / verdict.** MEDIUM · CORRECTED · partially mitigated since validation (D1).
- **Scope (semantic units only):**
  - `src/mkobi/app.py` — `API_PREFIXES` (frozenset), the `is_api_route` predicate inside the catch-all
    request handler, `SPAStaticFiles` (its `get_response` fallback), and the
    `application.mount("/", SPAStaticFiles(...), name="static")` registration.
  - `src/mkobi/app.py` — the `resolve_frontend_bundle()` / bundle-availability branch that gates the mount.
  - `tests/test_static_bundle.py` — the deep-link assertions, `TestPresenceStatesServed`,
    `TestPresenceStatesRouteTable`, `TestRootEndpoint`.
- **Dependencies.** None hard. **Co-release with RB-2** (must ship with or before RB-2's rollout).
- **Risks.**
  - *Protocol/regression:* any client, test or external probe relying on `200` from a mistyped path starts
    receiving `404`. This is the **one step whose blast radius is uncertain** and must be measured against
    real traffic before rollout — and it becomes externally observable only once RB-2 lands.
  - *Compatibility:* an over-tight allow-list breaks legitimate client-side deep links (SPA history
    routing). An under-tight guard leaves the defect.
  - *Test conflict:* `tests/test_static_bundle.py` currently asserts `200` HTML for a deep link; it will
    need to change in lockstep, which is in-scope test change, not production distortion.
- **Chosen approach — A3 (hybrid): segment-aware API guard + SPA-owned-path allow-list + RFC 7807 `404`.**
  - The segment-aware guard matches `api` as a full `/`-delimited first path segment (not
    `startswith("api/")`), so `/api`, `/api/v1/...` and `/apifoo` are handled correctly: the former
    two hit the API `404`, and `/apifoo` no longer masquerades as an API route.
  - The SPA allow-list enumerates the frontend router's real top-level segments (see inventory below)
    and is consulted **only after** `super().get_response` fails to serve a real file — so built assets
    under `/assets/*` are served from disk first, and the list never needs to mention asset prefixes.
  - Every path that is neither an API segment, nor a servable file, nor an SPA-owned segment raises
    `AppException(code=ErrorCode.NOT_FOUND)` (via `NotFoundException`) → RFC 7807 JSON, replacing the
    current bare `HTTPException(404)` which violates AGENTS.md §4.
  - **Rejected A1 (segment-aware guard only):** leaves `/apifoo` and `/nonexistent-route-zzz` answering
    `200 text/html` via the SPA fallback — does not satisfy TOPO-105's "resolve the fallback only for
    paths the SPA owns."
  - **Rejected A2 (allow-list only, no segment-aware API guard):** if the list is the primary decision it
    must also enumerate `/assets/*`, `/favicon.svg`, … — fragility the audit explicitly warns against
    ("an over-tight allow-list breaks legitimate client-side deep links"). Using the list only
    post-file-lookup works but still needs the API guard to keep `/api/*` routed through the RFC 7807
    handler instead of the static-file path.
  - **Frontend route inventory (evidence, verified at HEAD):**
    - **Routing mode:** `BrowserRouter` (history mode) — `frontend/src/app/providers.tsx:3`, `:28`.
      No hash routing.
    - **Top-level SPA segments:** `login` (`/login`), `register` (`/register`), `dashboards`
      (`/dashboards`), `dashboard` (`/dashboard/:id`), `admin` (`/admin`), `profile` (`/profile`,
      `/profile/change-password`). Source: `frontend/src/app/routes.tsx:62-132`.
    - **Root path `/`:** served by FastAPI `GET /` (JSON API identification, `src/mkobi/app.py:495`)
      — out of scope, already mitigated by commit `22860ba`.
    - **Client-side NotFound:** `path="*"` at `routes.tsx:134` — renders `NotFound`/`ErrorPage`;
      reachable only after the SPA shell loads, so a server-side `404` for unknown top-level segments
      does not remove the client's own 404 page for in-app navigation.
    - **Static assets:** Vite defaults (`vite.config.ts` has no `base` override) → `/assets/*.js`,
      `/assets/*.css`, plus `/favicon.svg` from `index.html:5`. These are served by `StaticFiles` file
      lookup **before** the allow-list is evaluated, so the list stays route-segment-only.
    - **`api` is NOT a legitimate SPA segment:** zero `to="/api…"` or `navigate('/api…')` references
      in the frontend source.
- **Agent requirements.** Auditor (yes) · Planner (yes) · Validator (yes — reproduce `404` for mistyped
  paths + deep-link `200`). Researcher (allow-list & guard semantics) — **complete**; the frontend route
  inventory and option comparison are resolved above. High blast-radius block.
- **Task description (FINALIZED).** Full task definition: `.ai/tasks/RB1-topo-105-spa-guard.yaml`.
  > In `src/mkobi/app.py` function `_setup_static_files`: (1) replace `API_PREFIXES = frozenset({"api/"})`
  > with a segment-aware API check — compute `first_segment = path.split("/", 1)[0]` (Path objects: use
  > `path` as the variant-free string from `get_response`), set `is_api_route = first_segment == "api"`
  > — and add a `SPA_TOP_LEVEL_SEGMENTS = frozenset({"login", "register", "dashboards", "dashboard",
  > "admin", "profile"})` constant (both defined in the enclosing scope of the nested class, matching the
  > current `API_PREFIXES` placement). (2) Rewrite the nested class `SPAStaticFiles.get_response(self, path,
  > scope)` so that: it does **not** branch on `is_api_route` before the file lookup — instead it computes
  > `first_segment = path.split("/", 1)[0]`, then (a) if `first_segment == "api"` → `raise
  > NotFoundException()` (no file lookup; `/apifoo` is **not** an API segment now because the split yields
  > `"apifoo"`), (b) else call `await super().get_response(path, scope)` in a `try` to serve real files
  > (`/assets/*`, `/favicon.svg`); on `HTTPException` with `exc.status_code == 404`, serve
  > `FileResponse(str(index_path))` only when `first_segment in SPA_TOP_LEVEL_SEGMENTS`, otherwise
  > `raise NotFoundException()`; any other `HTTPException` status re-raises unchanged. (3) Add the lazy
  > import `from mkobi.utils.exceptions import NotFoundException` inside `_setup_static_files` (matching the
  > existing lazy-import style at the top of that function) and remove the bare `raise
  > HTTPException(status_code=404, detail="Not found")` fall-through. Keep the local `from
  > starlette.exceptions import HTTPException` import — it is still needed to catch the file-not-found
  > raised by `super()`. **Verified mechanism:** an `AppException` raised inside a `Mount`-ed
  > `StaticFiles.get_response` **does** reach the `AppException` handler registered by
  > `add_exception_handlers` (empirically confirmed against starlette 1.3.1: `Mount.handle` awaits the
  > mounted ASGI app with no intervening handler, so the exception propagates to the app-level
  > `ExceptionMiddleware`); no fallback is required. Update `tests/test_static_bundle.py`: keep
  > `TestPresenceStatesServed.test_deep_link_returns_html` asserting `200 text/html` for `/dashboards/42`;
  > add a regression asserting `/nonexistent-route-zzz` → `404` RFC 7807 JSON (`code == "NOT_FOUND"`,
  > `type == "https://api.mkobi.com/errors/not_found"`); add a regression asserting `/apifoo` → `404`
  > (same RFC 7807 payload, proving it no longer falls through to the SPA shell); add a deep-link
  > regression for the dynamic route `/dashboard/42` → `200 text/html`. `tests/test_static_bundle.py`
  > **must run in-container** (it imports `mkobi.app`, whose import graph reaches
  > `services/file_processing`, which needs `libmagic`).

---

### RB-2 — TOPO-101: Unblock the production edge container

- **Goal.** Make the production `nginx` edge reach a serving state under `read_only: true`.
- **Severity / verdict.** HIGH (only surviving HIGH) · CONFIRMED · executable as filed.
- **Scope (semantic units only):**
  - `docker/docker-compose.yml` — the `nginx` service: `read_only`, the `tmpfs` list (`/tmp`,
    `/var/cache/nginx`, `/var/run`), `entrypoint`, `restart`.
  - `docker/nginx/entrypoint-render.sh` — `set -eu`, the `RENDERED` target path, the `envsubst`
    redirection (only if the alternative path is chosen).
  - `docker/nginx/nginx.conf.template` — proxy locations (unchanged; referenced for context).
  - `docs/10-deployment/deployment.md` — the documented production invocation (citation correction only;
    no behavioural edit required).
- **Dependencies.** `blocked_by = RB-1` (co-release, sequencing only).
- **Risks.**
  - *Rollout:* low — changes only the edge's writable path; no API, schema or client-visible contract
    moves. Revert by removing the tmpfs entry. Failure mode is **loud** (one shell line per restart),
    not silent.
  - *Compatibility:* none expected; the base-image config path is the target.
  - *Doc risk:* the documented invocation is reached via `docs/10-deployment/deployment.md`; the compose
    header's production command omits `--profile production`, so the correction must name the working
    invocation.
- **Chosen approach — B2: render to `/tmp/nginx.conf` and start nginx with `-c /tmp/nginx.conf`.**
  - `/tmp` is already a tmpfs entry on the `nginx` service (`docker/docker-compose.yml:387`); writing the
    rendered config there succeeds under `read_only: true`.
  - `-c /tmp/nginx.conf` (added to the service `command`) points nginx at the rendered config while leaving
    `/etc/nginx/mime.types`, the stock default config, and all other image-layer files on the read-only root
    for reading only — and the rendered template's `access_log /dev/stdout` / `error_log /dev/stderr` means no
    `/var/log/nginx/` write is needed.
  - The official nginx entrypoint (`docker-entrypoint.sh`, verified from the upstream
    `nginx/docker-nginx` source on GitHub) runs the `/docker-entrypoint.d/*.sh` scripts then `exec "$@"`.
    The two shipped scripts handle read-only gracefully: `10-listen-on-ipv6-by-default.sh` does
    `touch "$DEFAULT_CONF_FILE" 2>/dev/null || exit 0`; `20-envsubst-on-templates.sh` does
    `[ -d "$template_dir" ] || return 0` and `[ ! -w "$output_dir" ] && return 0`. Neither writes on a
    read-only filesystem. The entrypoint does **not** run `nginx -t` (verified).
  - **Rejected B1 (add `/etc/nginx` to the tmpfs list):** mounting a tmpfs at `/etc/nginx/` shadows the
    entire image-layer directory, including `/etc/nginx/mime.types`, which the `nginx.conf.template`
    includes at `include /etc/nginx/mime.types;` (template line 6). nginx would fail at startup with
    `open() /etc/nginx/mime.types failed (2: No such file or directory)` — trading the entrypoint-write
    crash for a startup crash. B1 is therefore **not** the "smallest diff"; it only looks so until the
    shadowed `mime.types` (and `fastcgi_params`, `proxy_params`, etc.) are re-supplied, which is more
    changes than B2.
- **Agent requirements.** Auditor (yes) · Planner (yes) · Validator (yes — reproduce start to serving
  state under `read_only`). No Researcher needed.
- **Task description (FINALIZED).** Full task definition: `.ai/tasks/RB2-topo-101-nginx-readonly.yaml`.
  > In `docker/nginx/entrypoint-render.sh`: change `RENDERED=/etc/nginx/nginx.conf` to
  > `RENDERED=/tmp/nginx.conf` (the `TEMPLATE`, `set -eu`, and `envsubst '${NGINX_CLIENT_MAX_BODY_SIZE}'
  > < "$TEMPLATE" > "$RENDERED"` line are unchanged). In `docker/docker-compose.yml` `nginx` service:
  > change `command: ["nginx", "-g", "daemon off;"]` to
  > `command: ["nginx", "-c", "/tmp/nginx.conf", "-g", "daemon off;"]`; the `read_only: true`,
  > `tmpfs` (`/tmp`, `/var/cache/nginx`, `/var/run`), `entrypoint: ["/etc/nginx/entrypoint-render.sh"]`,
  > `profiles: [production]` and `restart: unless-stopped` keys are unchanged. Correct the citation in
  > `docs/10-deployment/deployment.md` (the production invocation with `--profile production` is at `:231`;
  > the block at `:230` is its comment and the compose header at `docker/docker-compose.yml:5` documents the
  > production command **without** `--profile production`, so under that header `nginx` is not created at
  > all — the working invocation is the `:231` one). No shipped test asserts either posture — Validator
  > reproduces manually inside the compose network.

---

### RB-3 — TOPO-102: Call `setup_logging(...)` from `start_rq_worker()`

- **Goal.** Install the application log handler in the background worker so the component that performs all
  data processing emits application records.
- **Severity / verdict.** MEDIUM · CORRECTED · executable as filed (transcript defects VAL-01-001
  disqualify the quoted evidence lines, not the conclusion).
- **Scope (semantic units only):**
  - `src/mkobi/rq_worker_wrapper.py` — `start_rq_worker()`, its import block.
  - `src/mkobi/core/logging_config.py` — `setup_logging` (call it, do not redefine it).
  - `src/mkobi/app.py` — the existing sole call site (the model to mirror; not edited).
  - `src/mkobi/config.py` — `LoggingSettings` accessors on the config object.
- **Dependencies.** None hard. Independent of every other block; sequenced first among operational fixes
  because it enables RB-4.
- **Risks.**
  - *Operator-visible behaviour change:* this adds a stdout stream where there is none **and makes the
    currently-inert `LOGGING__LEVEL` / `LOGGING__JSON_LOGGING` start working**. An operator may want to
    stage this. Call it out in the rollout note.
  - *Regression:* none to job execution; logging is additive.
  - *No shipped test* asserts the worker installs a handler — Validator reproduces inside the live worker.
- **Implementation-path decision (FINALIZED — C1 chosen).**
  - **C1 — call `setup_logging(...)` reading the same `LoggingSettings` the app reads**, before
    `worker.work()` (placed before `check_dependencies` / the connection check; see finalized task
    description). Chosen. Researcher confirmed RQ 2.9.1's `setup_loghandlers` is guarded by
    `_has_effective_handler`, which walks the logger hierarchy up to root — so once `setup_logging`
    installs a root handler, RQ installs nothing of its own on `rq.worker`/`rq.job` (never root/`mkobi.*`),
    `rq.*` records propagate to the JSON root handler, and `work()` passes `logging_level=None`, so RQ
    does not override `rq.*` levels. No idempotence guard is required.
  - **C2 — install a handler only if root has none** (idempotence guard) — rejected: dead defensive code;
    RQ targets `rq.worker`/`rq.job` (never root/`mkobi.*`), and its own `_has_effective_handler` guard
    already defers once a root handler exists.
- **Agent requirements.** Auditor (yes) · Researcher (resolved — rq_bootstrap_ordering_decision in the task YAML) ·
  Planner (yes) · Validator (yes).
- **Task description (FINALIZED).** Full task definition: `.ai/tasks/RB3-topo-102-worker-logging.yaml`.
  > Add a single `setup_logging(...)` call at the top of `start_rq_worker()` — before
  > `check_dependencies(WORKER_REQUIRED_MODULES)` and the Redis connection check, strictly
  > before `worker.work()` / `BaseWorker.bootstrap()` — reading the same `LoggingSettings`
  > the application reads (`config.log_level`, `config.log_file`, `config.logging.json_logging`),
  > mirroring `app.py:44-48` verbatim; add the import
  > `from mkobi.core.logging_config import setup_logging` alongside the existing `mkobi.core`
  > imports (do **not** redefine `setup_logging`); add a host-runnable unit test asserting
  > `setup_logging` is invoked exactly once before `check_redis_connection` with the mirrored
  > kwargs; reproduce inside `mkobi-rq-worker-1` and confirm JSON application records now
  > appear and `LOGGING__LEVEL` / `LOGGING__JSON_LOGGING` take effect; document the
  > operator-visible behaviour change in the rollout note. **RQ-bootstrap ordering resolved:**
  > RQ 2.9.1's `setup_loghandlers` is guarded by `_has_effective_handler`, which walks the
  > logger hierarchy up to root, so once `setup_logging` installs a root handler RQ installs
  > nothing of its own on `rq.worker`/`rq.job` and `rq.*` records unify under the JSON root
  > handler — no idempotence guard is required (C1 chosen over C2).

---

### RB-4 — TOPO-103: Add a `QUEUED` status so an accepted, still-queued upload is not aged into `FAILED`

- **Goal.** Stop the periodic reconciler from reporting an accepted, still-queued upload as `FAILED` on age
  alone.
- **Severity / verdict.** MEDIUM · CONFIRMED · recommendation corrected (its stated key
  `processing_logs.metadata` does not exist). **Branch A (distinct `QUEUED` status, no schema COLUMN
  change) is confirmed by product-owner ruling.** A PostgreSQL ENUM value-add migration is still required
  (the `status` column is a native PG `Enum(ProcessingStatus)`) — this is an enum-value addition, not a
  column/table change, and does not violate the byte-identity ruling (SPEC.md 3.13).
- **Scope (semantic units only):**
  - `src/mkobi/models/enums.py` — `ProcessingStatus` (add `QUEUED = "queued"`); `valid_transitions()`
    (add `QUEUED: {PROCESSING}`; keep `STARTED: {QUEUED, UPLOADED, FAILED}` for backward compatibility).
  - `src/mkobi/db/models/processing_logs.py` — context only; the `status` column's `Enum` type picks up
    the new value from the Python StrEnum automatically; no column DDL change.
  - `src/mkobi/workers/data_worker.py` — `mark_orphaned_uploaded_logs_failed` (unchanged predicate:
    sweeps `UPLOADED` only, excludes `QUEUED`) and the stale-horizon comment correction at line 1548.
  - `src/mkobi/services/file_processing.py` — admission path: `create_log`/`update_status` call site at
    lines 222-223 writes `QUEUED` + updated message; comments at lines 219, 233-234, 239 updated.
  - `src/mkobi/services/data_service.py` — `UploadResponse` construction at line 193 writes `QUEUED` +
    updated message; `get_processing_status` progress ternary unchanged (QUEUED → progress=0 via else).
  - `src/mkobi/services/processing_log_service.py` — context only; `update_to_uploaded` retained (no
    change; STARTED → UPLOADED stays valid).
  - `src/mkobi/api/routes/processing_logs.py` — `status_filter` query param auto-includes `QUEUED` via
    the FastAPI `ProcessingStatus` enum binding (verify no manual description string needs updating).
  - `frontend/src/shared/types/enums.ts` — `ProcessingStatus` const (add `QUEUED: 'queued'`).
  - `frontend/src/shared/types/__tests__/enums.test.ts` — add `QUEUED` assertion, change count 5 → 6.
  - `alembic/versions/` — new revision adding `'queued'` to the `processing_status` PostgreSQL ENUM
    (`ALTER TYPE processing_status ADD VALUE IF NOT EXISTS 'queued' AFTER 'started'`),
    `down_revision = b2c3d4e5f6a7`).
  - `docs/SPEC.md` — new change-log row 3.18.
  - **Not in scope for this block:** `tests/enums.test.ts` cross-tier parity test — it auto-verifies
    backend↔frontend enum alignment by parsing `enums.py` at test time; both files update together.
- **Dependencies.** `blocked_by = RB-3` (diagnosability: worker logging must land first).
- **Risks.**
  - *Status-semantics change:* the client-visible status string changes from `uploaded` to `queued`; the
    frontend enum + `enums.test.ts` must update with it (cross-tier parity test enforces this).
  - *DB enum:* a PostgreSQL `Enum(ProcessingStatus)` value-add requires a migration; `UPLOADED` rows
    older than the horizon must be **reconciled before deploy** or the sweep marks them FAILED.
  - *No regression guard today:* the false-`FAILED` window has no test; add one (QUEUED row survives
    the sweep within the horizon).
- **Chosen approach — Branch A (CONFIRMED by product-owner ruling).** A distinct `QUEUED` status that
  the age sweep excludes and that `get_processing_status` maps to "awaiting processing".
  - `ProcessingStatus.QUEUED = "queued"` is added to the StrEnum between `UPLOADED` and `PROCESSING`.
  - `valid_transitions()`: `STARTED: {QUEUED, UPLOADED, FAILED}`, `QUEUED: {PROCESSING}`, `UPLOADED:
    {PROCESSING, FAILED}` (UPLOADED retained for backward compat), `PROCESSING: {COMPLETED, FAILED}`,
    `COMPLETED: set()`, `FAILED: set()`.
  - The admission path (`file_processing.py`) writes `QUEUED` at commit, before `enqueue_processing_job`.
  - `mark_orphaned_uploaded_logs_failed` keeps its `UPLOADED`-only predicate — `QUEUED` is excluded.
  - Frontend enum + parity test + assertion count updated in lockstep.
  - **Rejected Branch B (persisted job id):** requires an Alembic migration adding a new column; the
    owner ruled Branch A. The `metadata` column variant is **refuted** — no such column exists in
    `processing_logs` and grep over the model + `alembic/versions/` returns nothing.
- **Agent requirements.** Auditor (yes) · Planner (yes) · Validator (yes). Researcher (resolved —
  Branch A confirmed by owner ruling; metadata branch refuted by source). High-risk status/API/schema
  surface.
- **Task description (FINALIZED).** Full task definition: `.ai/tasks/RB4-topo-103-queued-status.yaml`.
  > **Branch A (QUEUED status, owner-confirmed).** Implement the selected path so an
  > accepted-but-queued upload is never aged into `FAILED`: (1) `src/mkobi/models/enums.py` — add
  > `QUEUED = "queued"` to `ProcessingStatus`; extend `valid_transitions()` with `QUEUED: {PROCESSING}`
  > and add `QUEUED` to `STARTED`'s target set, **keeping** `STARTED: {UPLOADED, ...}` for backward
  > compat with `update_to_uploaded` and existing tests; update the docstring. (2)
  > `alembic/versions/<rev>_add_queued_to_processing_status_enum.py` — new forward migration,
  > `down_revision=b2c3d4e5f6a7`, `ALTER TYPE processing_status ADD VALUE IF NOT EXISTS 'queued'`
  > AFTER 'started'; downgrade is a no-op with a comment (PG cannot remove enum values). (3)
  > `src/mkobi/services/file_processing.py` — admission writes `QUEUED` instead of `UPLOADED` at
  > lines 222-223, update message to "File accepted, awaiting processing. mode={mode}", update
  > comments at lines 219/233-234/239 to say QUEUED. (4) `src/mkobi/services/data_service.py` — line 193
  > `UploadResponse.status` → `QUEUED`, line 194 message → "File accepted, processing queued".
  > (5) `src/mkobi/workers/data_worker.py` — correct `mark_orphaned_uploaded_logs_failed`'s
  > docstring (lines 535-536) and the stale-horizon comment at line 1548 to say "a row a consumer is
  > still about to pick up stays QUEUED"; the sweep predicate (UPLOADED only) is UNCHANGED. (6)
  > `frontend/src/shared/types/enums.ts` — add `QUEUED: 'queued'`. (7)
  > `frontend/src/shared/types/__tests__/enums.test.ts` — add `expect(ProcessingStatus.QUEUED).toBe
  > ('queued')`, change length 5→6. (8) Pre-deploy reconciliation SQL: mark UPLOADED rows older than the
  > 30-minute horizon as FAILED before code deploy. (9) `docs/SPEC.md` — new change-log row 3.18. (10)
  > Tests: update `test_e2e_upload.py:151,240` and `test_data_service.py:115,124,126,156,222,227` to expect
  > `QUEUED`; update the existing real-DB guard `test_processing_logs.py::test_marker_shares_the_horizon_and_sweeps_only_its_own_status`
  > to plant a `QUEUED` row (superseding the draft's duplicate `test_queued_row_survives_stale_sweep`);
  > confirm `test_processing_logs.py` flow test (STARTED→UPLOADED→PROCESSING→COMPLETED), `test_file_cleanup.py`
  > terminal-state test, `test_data_worker.py` mock sweep tests, and `test_enum_db_consistency.py` all stay
  > green unmodified. Run `.\Makefile.ps1 test-fresh` then `test-select` for affected suites, `uv run ruff
  > check` + `mypy`, `.\Makefile.ps1 fe-test` + `fe-lint`.
- **Validation addendum (planner, 2026-10-23, read-only against HEAD).** Coherence PASS with corrections,
  now folded into the finalized task YAML:
  - *Sweep posture:* the sweep stays `UPLOADED`-only. The draft's justification ("an enqueue failure raises
    before commit, so no stale-`QUEUED` check is needed") is **false** — `file_processing.py` commits the
    row at `:236` *before* the move (`:244`) and the enqueue (`:263`), so a post-commit failure leaves a
    committed `QUEUED` row with no job. The sweep is nevertheless kept `UPLOADED`-only because age alone
    cannot distinguish a legitimately-queued row from an orphan (the root cause of TOPO-103), so sweeping
    `QUEUED` would re-create the defect. The residual is bounded, operator-visible (the request raises),
    and documented as a known limitation (`R-04-4`).
  - *Existing regression guard:* `test_processing_logs.py::test_marker_shares_the_horizon_and_sweeps_only_its_own_status`
    (`:838`) already plants a stale pre-pickup row and asserts it survives the sweep; the block **updates**
    it to plant `QUEUED` rather than adding the draft's `test_queued_row_survives_stale_sweep`.
  - *Mock-based, not row-based:* `test_data_worker.py`'s `mark_orphaned_uploaded_logs_failed` tests (`:762-847`)
    use a `MagicMock` session and assert the compiled predicate/cutoff — they plant no rows and are
    unaffected (the draft described them as creating `UPLOADED` logs).
  - *Migration head:* confirmed `b2c3d4e5f6a7` via `uv run alembic heads`; the `status` column is a native
    `Enum(ProcessingStatus, name="processing_status")`, so `ALTER TYPE processing_status ADD VALUE` is
    required. Downgrade is a documented no-op.
  - *Route description:* `processing_logs.py:47`'s manual `status_filter` description is stale (omits
    `QUEUED`, lists the non-existent `SUCCESS`); it is corrected in the same change.

---

### RB-5 — TOPO-104: Dead entry-layer dependency providers

- **Goal.** Establish intent for four authorization providers that no route reaches — **owner ruled DELETE
  (residue)** — and remove them with the shipped test in the same change.
- **Severity / verdict.** LOW · CORRECTED · anchors exact; the shipped test is the (now-resolved) blocker.
- **Scope (semantic units only):**
  - `src/mkobi/api/deps.py` — `get_dashboard_permissions`, `require_role_dependency`,
    `require_viewer_role`, `ViewerUser`, and the `__all__` re-exports.
  - `tests/test_deps.py` — `TestExportSurface` (asserts `CurrentUser` / `AdminUser` / `EditorUser` /
    `ViewerUser` are present in `deps.__all__`) — the blocker.
- **Dependencies.** Owner TOPO-104 intent ruling **RESOLVED — DELETE (residue)**. No ordering dependency
  on other blocks. Executable.
- **Risks.**
  - *Intent ambiguity (RESOLVED):* the owner ruled `get_dashboard_permissions` is residue, not the future
    shape; the drift-against-live-usage risk is removed by deleting the divergent copy.
  - *Test coupling (RESOLVED):* `ViewerUser` is asserted by `tests/test_deps.py::TestExportSurface`; the
    exact one-line edit (drop `ViewerUser` from the alias-inventory tuple at `:599-601`) is specified in the
    finalized task YAML. No per-symbol test exists to delete.
  - No runtime failure today — LOW. All four Pydantic dependency parameters are defaulted (`= Depends(...)`),
    so deletion is import-safe.
- **Chosen path — D1 (residue, owner-confirmed).** Delete the four symbols and their `__all__` entries;
  update `tests/test_deps.py` in the same change.
  - **Caller census re-run at HEAD `22860ba`:** the four names occur only at their definitions and the five
    `__all__` entries (`deps.py:70/77/78/86/87`) plus `tests/test_deps.py:599`. `docs/`: zero hits. No
    indirect/string reference; `src/mkobi/api/__init__.py` re-exports `routes` only.
  - **Rejected D2 (wire):** no route has a caller contract for `get_dashboard_permissions`; wiring it would
    invent a surface the specification does not ask for.
- **Agent requirements.** Auditor (yes) · Planner (yes — done) · Validator (yes). No Researcher needed; the
  owner ruling supersedes the residue-vs-future-shape question.
- **Task description (FINALIZED).** Full task definition: `.ai/tasks/RB5-topo-104-delete-dead-providers.yaml`.
  > **D1 (owner-confirmed DELETE).** In `src/mkobi/api/deps.py` delete `get_dashboard_permissions`,
  > `require_role_dependency`, `require_viewer_role`, and the `ViewerUser` alias, and remove the four matching
  > entries from `__all__` (`"require_viewer_role"`, `"require_role_dependency"`, `"ViewerUser"`,
  > `"get_dashboard_permissions"`). Do not touch `require_admin_role`, `require_editor_role`, the three
  > dashboard-access providers, `get_accessible_dashboard_ids`, or the `CurrentUser`/`AdminUser`/`EditorUser`
  > aliases. In `tests/test_deps.py::TestExportSurface.test_all_matches_public_module_surface`, remove
  > `"ViewerUser"` from the alias-inventory tuple and update its comment (the test asserts each name is in
  > `vars(deps)`, not merely that the four are exported). Run `uv run ruff check` + `mypy` on the two files,
  > `test_deps.py` in-container (it imports `mkobi.app` → `libmagic`), and the full suite.

---

### RB-6 — TOPO-107 + TOPO-114: `pyproject.toml` declared-surface cleanup

- **Goal.** Remove the broken console-script entry point and the forbidden-library stubs / unused dev tools
  from the manifest. **Same-file grouping** (`pyproject.toml`) to avoid two sequential agents editing one
  file — the two task specs remain separately reviewable.
- **Severity / verdict.** LOW (TOPO-107 CORRECTED) · LOW (TOPO-114 CONFIRMED) · both executable as filed.
- **Scope (semantic units only):**
  - `pyproject.toml` — `[project.scripts]` (`mko-get-mediascope = "mkobi.app:app"`) → delete; the
    `[dependency-groups] dev` list — remove `pandas-stubs`; optionally remove the six unused tools
    (`black`, `isort`, `twine`, `flake8`, `autopep8`, `libcst`).
  - `AGENTS.md` §3 (toolchain line) — only if the unused linters are **kept** deliberately, so the manifest
    and the documented toolchain stop disagreeing.
- **Dependencies.** None. Independent.
- **Risks.**
  - *Contract mismatch:* `mkobi.app:app` names no module-level `app` (the factory is `create_app()`, the
    ASGI instance is in `mkobi.main`). Removing `[project.scripts]` is correct as filed; **do not** point it
    at `mkobi.app:app`.
  - *Contract ambiguity:* a reader checking whether pandas is banned gets two answers while `pandas-stubs`
    ships. No runtime effect. `pandas-stubs` is pinned in `uv.lock`, so the removal requires an `uv lock`
    refresh or the next `uv sync --frozen` disagrees with the manifest.
  - No shipped test asserts the entry point or the dev group — LOW.
- **Planner decision (Judgment call, owner-delegated).** **Remove all six unused tools** (`black`, `isort`,
  `twine`, `flake8`, `autopep8`, `libcst`). Zero references in `Makefile.ps1`, `docker/`, or `tests/`
  (verified). Removing only `pandas-stubs` would leave the declared-vs-real drift TOPO-114 is *about*, and
  the keep-and-document alternative would force a contradictory `AGENTS.md` §3 edit (it already says the
  toolchain is `uv, ruff, mypy`, and §4 requires Ruff+mypy clean). The residual `[tool.black]` / `[tool.isort]`
  config tables are inert and out of scope.
- **Agent requirements.** Auditor (yes) · Planner (yes — decided) · Validator (yes).
- **Task description (FINALIZED).** Full task definition: `.ai/tasks/RB6-topo-107-114-pyproject-cleanup.yaml`.
  > Delete the `[project.scripts]` table (`mko-get-mediascope = "mkobi.app:app"`); remove `pandas-stubs` from
  > `[dependency-groups] dev`; remove the six unused tools (`black`, `isort`, `twine`, `flake8`, `autopep8`,
  > `libcst`); regenerate the lockfile with `uv lock` (pandas-stubs is pinned in `uv.lock`). Run
  > `uv run ruff check src/ tests/ alembic/env.py`, `uv run mypy src/ alembic/env.py`, `.\Makefile.ps1 check`
  > and `.\Makefile.ps1 test`; confirm `grep` over `src/` shows zero pandas imports and no target depended on
  > a removed tool. No `AGENTS.md` edit is required — the manifest now agrees with §3/§4.

---

### RB-7 — TOPO-108: Reduce the test-harness database drop to one guarded path

- **Goal.** Eliminate the duplicated, unguarded session-end `DROP DATABASE` by routing it through the
  guarded `DatabaseStarter` path.
- **Severity / verdict.** LOW · CORRECTED · executable as filed.
- **Scope (semantic units only):**
  - `tests/conftest.py` — `_drop_test_database_if_owned()`, the module-level `_test_db_created` flag, the
    inline `pg_terminate_backend` / `DROP DATABASE` DDL, the session-end teardown, the database-name
    construction, and the `DatabaseStarterConfig` / `DatabaseStarter.recreate_test_database()` call.
  - `src/mkobi/db/starter.py` — `recreate_test_database`, `assert_safe_test_database_name`,
    `acquire_test_database_recreate_lock` (the single guarded path).
  - `src/mkobi/db/test_database_lock.py` — the advisory-lock helper (context).
- **Dependencies.** None. Independent.
- **Risks.**
  - *Blast radius bounded today:* the name is **constructed** (`bidb_test_<token><worker_id>`) and quoted
    through `identifier_preparer.quote`, so no `MKOBI_TEST_RUN_ID` can address a non-test database.
  - *Test-tier regression:* the change alters session-end teardown; `tests/test_starter.py` covers the
    creation path (guarded) but **not** the teardown path. No test asserts the inline drop's shape, so the
    reduction is safe, but Validator must run the full suite to confirm teardown still drops exactly the
    run's own database.
- **Chosen path (filed direction).** Reduce to the single guarded path: **add** a guarded
  `DatabaseStarter.drop_test_database()` (the starter has no drop today — verified at HEAD) mirroring
  `recreate_test_database`'s guard sequence exactly, and have `_drop_test_database_if_owned` call it.
  Ownership is expressed as the `_test_db_created` flag **plus** the per-name advisory lock. Rejected: importing
  the guard helpers into `conftest.py` and re-implementing the drop there — that keeps a second drop implementation.
- **Agent requirements.** Auditor (yes) · Planner (yes — done) · Validator (yes). No Researcher needed; the
  source report calls the direction "executable as filed" and the guard-reuse question is resolved by reading
  `starter.py` at HEAD.
- **Task description (FINALIZED).** Full task definition: `.ai/tasks/RB7-topo-108-teardown-guarded-drop.yaml`.
  > **Add** `DatabaseStarter.drop_test_database()` to `src/mkobi/db/starter.py`, mirroring
  > `recreate_test_database`'s guard sequence exactly (environment gate → resolve test/admin URLs → name gate
  > `assert_safe_test_database_name` → secondary pattern → admin AUTOCOMMIT engine on `/postgres` → per-name
  > advisory lock → terminate backends → `DROP DATABASE IF EXISTS` with `identifier_preparer.quote` → release
  > lock in `finally` → dispose). It drops only; no create/grant/`_apply_migrations`. Rewrite
  > `tests/conftest.py::_drop_test_database_if_owned()` to build an isolated `DatabaseStarterConfig` for
  > `TEST_DB_NAME` and `asyncio.run(DatabaseStarter(cfg).drop_test_database())` inside the existing
  > best-effort try/except; **delete** the inline `pg_terminate_backend` / `DROP DATABASE` DDL; keep the
  > `_test_db_created` early-return. Run `uv run ruff check` + `mypy` on the two files, `test_starter.py`
  > in-container, then the **full suite** (`.\Makefile.ps1 test`) — the teardown only fires at session end —
  > and probe `pg_database` for leftover `bidb_test_*` rows.

---

### RB-8 — TOPO-109 + TOPO-110: Entry-layer layering moves

- **Goal.** Remove the entry-layer dependency-direction defects: the back-import cycle in the error layer
  and the direct repository query in the current-user dependency. **Same-concern grouping** (entry-layer
  discipline); both task specs remain separately reviewable.
- **Severity / verdict.** LOW (TOPO-109 CONFIRMED) · LOW (TOPO-110 CONFIRMED) · both executable as filed.
- **Scope (semantic units only):**
  - `src/mkobi/app.py` — `build_security_headers`, `SecurityHeadersMiddleware` (definition + registration).
  - `src/mkobi/utils/exceptions.py` — the unhandled-500 handler's local import of `build_security_headers`.
  - `src/mkobi/core/` — the candidate landing location for the security-header policy (new module).
  - `src/mkobi/api/deps.py` — `get_current_user_dependency` and the `UserRepository` lookup inside it;
    `AuthService` provided in the same module.
- **Dependencies.** None. Independent. Note: `core/permissions.py` was recently trimmed (commit `59d18c4`)
  — re-derive the module's current shape before choosing a landing location.
- **Risks.**
  - *Import-cycle regression:* the middleware is registered innermost; the unhandled-500 handler stamps the
    same baseline headers because it skips the middleware. The move must preserve the single definition and
    the header set exactly — a partial move reintroduces either the cycle or a header divergence.
  - *Layering:* `core/` holds no business logic; the moved primitives are cross-stack, so they fit — but the
    target must not import upward.
  - *No runtime failure today* — LOW; the risk is a layout/import regression, tested by import + full suite.
- **Implementation-path decisions (FINALIZED):**
  - **E1 (TOPO-109) — target layer: `core/security_headers.py`.** Chosen over
    `utils/security_headers.py` (would keep utils/ above app/, not changing the cycle direction)
    and inlining in `utils/exceptions.py` (would fragment the single definition). Rationale (HIGH confidence):
    `core/` already owns security primitives (core/security.py, core/redis_client.py); `core/` already
    imports from mkobi.config and mkobi.models.enums (no upward cycle); utils/exceptions.py already
    imports core/logging_config at module level, so replacing the local mkobi.app import with a top-level
    core.security_headers import introduces no new cycle edge; app.py already imports from core/ in its
    preamble (lines 24-31); core/__init__.py is empty (no import-time side effects). The moved code needs
    only stdlib logging, typing.Any, fastapi.Request, starlette BaseHTTPMiddleware, get_config, and
    EnvironmentEnum — all within core/'s dependency envelope. **Full task definition:
    `.ai/tasks/RB8-topo-109-110-entry-layering.yaml`.**
  - **E2 (TOPO-110) — move the fetch behind `AuthService`.** AuthService is already provided in deps.py
    via `get_auth_service` (deps.py:301-317) and `AuthService.get_user_by_id` already exists
    (auth_service.py:325-344), returning `UserRead | None` with the internal `UserRead.model_validate`
    cast. No caching or normalisation rule needs to move with it. **Full task definition:
    `.ai/tasks/RB8-topo-109-110-entry-layering.yaml`.**
- **Agent requirements.** Auditor (yes) · Planner (yes) · Validator (yes). Researcher (complete — TOPO-109
  target layer decided as above; E2 confirmed there is no caching rule to move).
- **Task description (FINALIZED).** **Full task definition: `.ai/tasks/RB8-topo-109-110-entry-layering.yaml`.**
  > **TOPO-109 — create `src/mkobi/core/security_headers.py`** containing `build_security_headers()` (exact
  > copy of app.py:53-69) and `SecurityHeadersMiddleware(BaseHTTPMiddleware)` (exact copy of app.py:72-105),
  > importing only `logging`, `Any`, `Request` (fastapi), `BaseHTTPMiddleware` (starlette), `get_config`
  > (mkobi.config), and `EnvironmentEnum` (mkobi.models.enums). **Remove** both definitions from `app.py`
  > (lines 53-105) and add `from mkobi.core.security_headers import SecurityHeadersMiddleware,
  > build_security_headers` to app.py's import block (alongside the existing core/ imports at lines 24-31);
  > the registration `application.add_middleware(SecurityHeadersMiddleware)` at app.py:358 is unchanged.
  > **TOPO-109 — fix the back-import in `utils/exceptions.py`**: replace the local
  > `from mkobi.app import build_security_headers` (exceptions.py:362) with a module-level
  > `from mkobi.core.security_headers import build_security_headers`; update the explanatory comment at
  > exceptions.py:357-361 to state the cycle is resolved by the move. **TOPO-110 — update
  > `get_current_user_dependency`** (deps.py:531-670): add `auth_service: AuthService =
  > Depends(get_auth_service)` to the signature, replace `repo = UserRepository()` / `user = await
  > repo.get(id=user_id, db=db)` (deps.py:598-599) with `user = await auth_service.get_user_by_id(user_id,
  > db)`, and simplify the return at line 637 from `cast(UserRead, UserRead.model_validate(user))` to
  > `return user` (AuthService.get_user_by_id already returns UserRead). Remove the `UserRepository()`
  > instantiation; verify UserRepository has no other callers in deps.py before removing the import
  > (deps.py:60). **Test update:** `tests/test_security_headers_500.py:73` — change
  > `from mkobi.app import build_security_headers` to
  > `from mkobi.core.security_headers import build_security_headers`. **Tests:** run
  > `test_security_headers_500.py` and `test_deps.py::TestGetCurrentUserDependency` in-container
  > (both import mkobi.app → libmagic); run `uv run ruff check` + `mypy` on changed files; run full
  > suite `.\Makefile.ps1 test`.

---

### RB-9 — TOPO-112 + TOPO-113: Topology documentation and dev-tier readiness

- **Goal.** Correct the `SPEC.md` sentence that misdescribes the worker's Redis configuration, and give the
  dev `frontend` service a healthcheck so `up --wait` can observe it. **Same-concern grouping** ("topology
  documentation plus dev-tier readiness" — the report's own Distribution heading).
- **Severity / verdict.** LOW (TOPO-112 CORRECTED) · LOW (TOPO-113 CORRECTED) · both executable as filed.
- **Scope (semantic units only):**
  - `docs/SPEC.md` — the sentence describing the `rq-worker` Redis target (`--url` claim and "reads no Redis
    configuration" claim) → rewrite to say the worker derives its URL from the same `RedisSettings` via
    `_build_redis_url()`, and that a wrong host leaves the worker silent with a healthy process.
  - `docker/docker-compose.override.yml` — the dev `frontend` service: add a `healthcheck` probing 5173,
    sized to cover the first-run install/startup window.
  - `Makefile.ps1` — `Invoke-Up` (context; `--wait` already present — no change).
- **Dependencies.** None. Independent.
- **Risks.**
  - *Doc accuracy:* the correction must name `_build_redis_url()` and `RedisSettings`; the PRF-7 flag in
    `.ai/plans/decisions/ADJUDICATED-2026-10-03-product-owner-rulings.md` already records this sentence —
    the fix closes it, and the citation must use the **new** ADJUDICATED path (drift D2).
  - *Dev-only config:* the healthcheck affects only the dev tier; no production impact. A too-short probe
    window produces a false unhealthy on first run; size it to the install window.
  - No shipped test asserts the frontend healthcheck.
- **Implementation-path alternatives (FINALIZED):** none material — the source report says
  executable as filed. Probe form is a Planner-level detail:
  - **G1 (chosen) — `wget -q -O /dev/null` probe.** `wget` is provided by busybox in
    `node:20-alpine` (Alpine 3.20 base). Confirmed: the nginx `1.27-alpine` healthcheck at
    `docker/docker-compose.yml:390` already uses `wget --spider`. No additional package install required.
  - **G2 (rejected) — TCP probe via `nc -z`.** `nc` (netcat) is NOT installed by default in Alpine;
    would require an extra `apk add`. Unnecessary.
  - **First-run window:** `start_period: 30s` covers Vite's cold-start dependency install;
    `interval: 10s` / `timeout: 5s` / `retries: 10` gives a 130s total window.
- **Tests already pass at HEAD.** `test_data_service.py` (lines 115, 124, 156, 222, 227) already
  assert `ProcessingStatusEnum.QUEUED`; `data_service.py:193` already returns `QUEUED`;
  `file_processing.py:219-225` already writes `QUEUED` before enqueue. RB-9's scope is documentation
  and dev-config only — no test changes required.
- **Agent requirements.** Planner (yes) · Validator (yes — confirm `up --wait` now blocks on frontend
  and the SPEC.md sentence is corrected). Light Auditor (documentation accuracy / probe-tool
  availability).
- **Task description (FINALIZED).** **Full task definition: `.ai/tasks/RB9-topo-112-113-doc-dev-readiness.yaml`.**
  > **TOPO-112 — rewrite the sentence at `docs/SPEC.md:185`.** Replace the false claim ("rq-worker
  > receives its target from the explicit `--url redis://redis:6379/0` command line, and its worker code
  > reads no Redis configuration") with the accurate description: the worker derives its URL from the same
  > `RedisSettings` as the app via `_build_redis_url()` in `rq_worker_wrapper.py:46-65` (which resolves
  > `config.redis.host/.port/.db/.password`), the entrypoint is `python -m mkobi.rq_worker_wrapper`
  > (`docker-compose.yml:247`), and the failure mode is a `ConnectionError` from `check_redis_connection`
  > (`rq_worker_wrapper.py:112-114`) that leaves the worker silent with a healthy process. Update the
  > PRF-7 reference to note it is closed by this correction. No production file changes. **TOPO-113 — add a
  > `healthcheck` to the dev `frontend` service in `docker/docker-compose.override.yml:102-121`:**
  > ```yaml
  >   healthcheck:
  >     test: ["CMD", "wget", "-q", "-O", "/dev/null", "http://localhost:5173/"]
  >     interval: 10s
  >     timeout: 5s
  >     retries: 10
  >     start_period: 30s
  > ```
  > Inserted before the `# No depends_on - frontend can start independently` comment. `wget` is available
  > via busybox in `node:20-alpine`. No changes to `docker/docker-compose.yml`, `Dockerfile`, or
  > `Dockerfile.frontend.dev`. **Verification:** `.\Makefile.ps1 up` blocks until frontend reports healthy
  > (`docker ps` shows `(healthy)`); `cat docs/SPEC.md | Select-String` confirms no `--url` claim remains;
  > `.\Makefile.ps1 config` validates resolved YAML.

---

### RB-10 — TOPO-111: Unused per-user upload tree (Redis pair REJECTED)

- **Goal.** Resolve the unused `get_user_temp_dir` / `cleanup_temp_dir` per-user upload tree: either wire
  upload admission + the sweep onto it, or delete the helpers and correct `AGENTS.md` §5.
- **Severity / verdict.** LOW · CORRECTED · the `get_redis_client` / `close_redis_client` half is
  **REJECTED as filed — do not touch** (three shipped test modules bind those functions).
- **Scope (semantic units only):**
  - `src/mkobi/utils/file_utils.py` — `get_user_temp_dir`, `cleanup_temp_dir`.
  - `src/mkobi/utils/__init__.py` — the re-exports.
  - `src/mkobi/api/routes/upload.py` — upload admission's temp path.
  - `src/mkobi/services/file_processing.py` — the processing temp path.
  - `src/mkobi/services/file_cleanup.py` — the sweep (globs exactly one directory).
  - `AGENTS.md` §5 — the per-user-tree description (only if the delete branch is chosen).
- **Dependencies.** **Gated** by the owner TOPO-111 intent ruling. No ordering dependency on other blocks.
- **Risks.**
  - *Intent ambiguity:* `AGENTS.md` §5 declares the per-user tree, but nothing calls it and the sweep does
    not cover it. Re-enabling the helper **without widening the sweep** would create an un-swept temp area.
  - *Rejected half:* any attempt to also remove `get_redis_client` / `close_redis_client` breaks
    `tests/conftest.py`, `tests/test_redis_client_sharing.py`, `tests/test_redis_client_bound.py`. **Out of
    scope.**
  - No runtime failure today — LOW.
- **Implementation-path alternatives (FINALIZED):**
  - **F1 (chosen) — wire:** Move upload admission and file processing onto `get_user_temp_dir(user_id)`,
    and widen the `cleanup_stale_temp_files` sweep to enumerate per-user subdirectories under
    `user_cache_dir("mkobi", appauthor=False) / "uploads" / *`. Also sweep the legacy `config.upload_temp_dir`
    during the transition period (no per-user files there yet, but any files committed before the cutover
    must still be reclaimed).
  - **F2 (rejected) — delete:** would remove `get_user_temp_dir` / `cleanup_temp_dir` and correct `AGENTS.md`
    §5. Rejected — the owner's task instructions state "RB-10 = WIRE the per-user tree".
  - **Sweep enumeration (FINALIZED decision):** The sweep enumerates
    `user_cache_dir("mkobi", appauthor=False) / "uploads" / *` subdirectories and globs `*.csv*` in each.
    The same age-based deletion logic is applied. The legacy `config.upload_temp_dir` is swept as well
    (transition). `cleanup_temp_dir()` (shutil.rmtree) is NOT used for the sweep — it removes the entire
    user directory, losing non-stale files. **Full task definition:
    `.ai/tasks/RB10-topo-111-wire-per-user-tree.yaml`.**
- **Agent requirements.** Auditor (yes) · Planner (yes) · Validator (yes). Researcher (complete — intent
  confirmed: F1 wire; Redis pair rejected as filed).
- **Task description (FINALIZED).** **Full task definition: `.ai/tasks/RB10-topo-111-wire-per-user-tree.yaml`.**
  > **TOPO-111 — wire the per-user tree (F1, owner-confirmed):** (1)
  > `src/mkobi/api/routes/upload.py:203` — replace `upload_dir = Path(get_config().upload_temp_dir)` with
  > `upload_dir = get_user_temp_dir(current_user.id)` and add `from mkobi.utils.file_utils import
  > get_user_temp_dir` to the imports (current_user is already an EditorUser dependency at line 143). The
  > explicit `upload_dir.mkdir(parents=True, exist_ok=True)` at line 204 is redundant after the change
  > (get_user_temp_dir creates the dir) but harmless — remove for clarity. (2)
  > `src/mkobi/services/file_processing.py:157` — add `user_id: UUID` as a required parameter to
  > `process_upload_with_session`; at line 199 replace `upload_dir = Path(config.upload_temp_dir)` with
  > `upload_dir = get_user_temp_dir(user_id)` and add the import. The `file_ext` computation at line 219
  > and `final_file_path` at line 242 use `upload_dir` and are unchanged in logic. (3)
  > `src/mkobi/services/data_service.py:177` — forward `user_id=user_id` to the
  > `process_upload_with_session(...)` call (user_id already flows `process_upload` → `_execute_upload`
  > at lines 99/128 and is used for `check_dashboard_access` at line 148). (4)
  > `src/mkobi/services/file_cleanup.py:47-74` — in `cleanup_stale_temp_files`: after the existing sweep
  > of `config.upload_temp_dir`, enumerate `platformdirs.user_cache_dir("mkobi", appauthor=False) /
  > "uploads" / *` subdirectories; for each user directory, glob `*.csv*` and apply the same age-based
  > `stat`/mtime/`unlink` logic with `FileNotFoundError` and `OSError` handling. Factor the per-directory
  > deletion into a helper to avoid duplicating the ~25-line loop. The legacy `config.upload_temp_dir`
  > sweep remains for transition. **Do NOT** touch `core/redis_client.py`'s `get_redis_client` /
  > `close_redis_client` — three test modules bind them (`tests/conftest.py:491`,
  > `tests/test_redis_client_sharing.py`, `tests/test_redis_client_bound.py:20`). (5) **Test updates:**
  > `tests/test_file_cleanup.py` autouse fixture (line 19-47) must also patch `platformdirs.user_cache_dir`
  > to point at a subdirectory of the fixture temp_dir and create user subdirs;
  > `tests/test_data_service.py:243` and `tests/test_e2e_upload.py:132,224,297` must patch
  > `mkobi.services.file_processing.get_user_temp_dir` in their setup to return a path under the test
  > temp dir. **Verification:** `test_file_cleanup.py` passes with per-user enumeration; `test_data_service.py`
  > and `test_e2e_upload.py` pass with patched `get_user_temp_dir`; full suite
  > `.\Makefile.ps1 test`; `uv run ruff check` + `mypy` on changed files.

---

### RB-11 — TOPO-106: Alembic gate coverage — **BLOCKED, DO NOT EXECUTE**

- **Goal.** *Not executable.* `alembic/versions/` is outside both quality gates and carries four auto-fixable
  ruff errors; extending the gates is blocked behind a standing byte-identity ruling.
- **Severity / verdict.** LOW · CORRECTED · re-typed · **NOT executable** without owner intervention.
- **Scope (context only — no edit authorized):**
  - `Makefile.ps1` — the `lint` / `format` / `typecheck` targets (they name `alembic/env.py` individually).
  - `pyproject.toml` — mypy `exclude = ["alembic/"]`.
  - `alembic/versions/` — the 10 migration scripts, incl. the one carrying `UP035` / `UP007`.
  - `docs/SPEC.md` — change-log row 3.13 recording TOPO-007 as a closed, deliberate decision.
- **Dependencies.** **Blocked** on the owner reopening the TOPO-007 byte-identity ruling. No execution path.
- **Risks if executed without reopening the ruling.**
  - *Destructive:* the filed recommendation (`ruff check --fix alembic/`) would rewrite an applied
    migration file, violating the recorded byte-identity ruling. **Forbidden.**
  - The observation is true and the directory is genuinely outside the contract — but it is already
    recorded in `docs/SPEC.md`, so nothing is silently wrong today.
- **Implementation-path alternatives (for the owner's ruling only — not for execution):**
  - **G1 — extend gates to `alembic/versions/` as an explicit path and exclude it from auto-fix**, so an
    applied migration is never rewritten in place.
  - **G2 — leave the directory outside the contract.**
  - (Duplicate of the historical TOPO-007 residual; must not be counted as a new regression.)
- **Agent requirements.** None — no Auditor/Planner/Validator is spawned while blocked. On owner reopening,
  a fresh Auditor pass is required (this block's plan is a placeholder until then).
- **Task description (placeholder).** *Empty by design.* Recorded only to hold the gate. Do not execute.

---

### RB-12 — Documentation update

- **Goal.** Update every affected document after the executable blocks land, in line with
  `docs/00-overview/doc-maintenance-rules.md`.
- **Scope (semantic units only — refined at execution time):**
  - `docs/SPEC.md` (§185 worker-Redis sentence — RB-9; change-log row for this phase's remediation).
  - `docs/10-deployment/deployment.md` (production invocation — RB-2).
  - `AGENTS.md` §5 (per-user tree — RB-10 branch) and §3 (toolchain — RB-6).
  - `docs/06-backend/logging.md` and any worker-logging doc affected by RB-3.
  - `docs/08-security/error-format.md` / `docs/99-reference/error-handling-guide.md` if RB-1/RB-4 change a
    contract (RFC 7807 `404` for undeclared paths; status-string mapping).
- **Dependencies.** `blocked_by = {every executed RB-1…RB-10}`.
- **Risks.** Documentation drift if executed before code lands; `doc-maintenance-rules.md` must be read
  first (project rule). Documentation-only; no runtime contract except where it mirrors RB-1/RB-4/RB-9.
- **Agent requirements.** Planner (yes) · Validator (yes — doc-vs-code consistency). Light Auditor.
- **Task description (placeholder).**
  > Read `docs/00-overview/doc-maintenance-rules.md`; for each landed block, update the affected document;
  > add a change-log row recording the phase's discharge; confirm no doc now contradicts the running surface.

---

### RB-13 — Final validation

- **Goal.** Independently validate the executed roadmap before the phase is declared complete.
- **Scope (semantic units only):**
  - The full quality gates: `.\Makefile.ps1 lint`, `.\Makefile.ps1 typecheck`, `.\Makefile.ps1 check`,
    `.\Makefile.ps1 test`.
  - Reproduction of each block's acceptance evidence (RB-2 edge serving state; RB-3 worker records;
    RB-4 queued-row survival; RB-1 `404` for mistyped paths + deep-link `200`).
  - Per-block regression guards named in §(f).
- **Dependencies.** `blocked_by = RB-12`.
- **Risks.** A gate that was green pre-change can regress; the TOPO-105 blast radius is only measurable
  once RB-2 lands — validation must measure it. TOPO-106 and the gated blocks must be reported as
  `not-executed` / `blocked`, never as `passed`.
- **Agent requirements.** Auditor (yes) · Validator (yes). No Planner.
- **Task description (placeholder).**
  > Run the full gate set; reproduce each block's acceptance evidence; report gated/blocked blocks
  > explicitly; produce a pass/fail per block with the observed evidence, and confirm no non-goal change
  > slipped in.

---

## (e) Rollout safety summary

- **RB-2 (TOPO-101)** — changes only the edge's writable path. No API, schema or client-visible contract
  moves. Revert by removing the tmpfs entry; failure is loud, not silent.
- **RB-1 (TOPO-105)** — changes observable responses: any client, test or external probe relying on `200`
  from a mistyped or undeclared path starts receiving `404`. **The one step whose blast radius is uncertain
  — measure against real traffic before rollout; observable only once RB-2 is fixed.** Ship with or before
  RB-2.
- **RB-4 (TOPO-103)** — changes status semantics and the client-visible string from `uploaded` to
  `queued`; the frontend enum (auto-enforced by the cross-tier parity test) and `enums.test.ts` must update
  with it; rows already older than the horizon must be reconciled before deploy via the rollout SQL.
- **RB-3 (TOPO-102)** — adds a stdout stream where there is none and activates the currently-inert
  `LOGGING__LEVEL` / `LOGGING__JSON_LOGGING`; an operator may want to stage it.
- **RB-11 (TOPO-106)**, **RB-9 (TOPO-112)** — documentation/gate changes with no runtime contract. RB-11 is
  the only item that can rewrite applied migration files, which is why it is blocked behind a ruling rather
  than an ordering constraint.
- **RB-5, RB-10** — no runtime failure today; gated on owner intent.

---

## (f) Test-coverage obligations introduced by this plan

| Block | Required regression guard (none exists today) |
|---|---|
| RB-1 | Undeclared/mistyped path returns RFC 7807 `404`; a real SPA deep link still returns `200` HTML; `/apifoo` no longer matches the API guard |
| RB-2 | Edge reaches a serving state under `read_only: true` (manual, inside the compose network) |
| RB-3 | Worker emits JSON application records and honours `LOGGING__LEVEL` / `LOGGING__JSON_LOGGING` |
| RB-4 | A legitimately-queued `QUEUED` row survives the sweep within the horizon (the false-`FAILED` window); cross-tier enum parity (`QUEUED` present in both `enums.py` and `enums.ts` with matching value); `test_e2e_upload.py` and `test_data_service.py` assertions updated to expect `QUEUED` |
| RB-5 | Removed symbols gone from `deps.__all__` with `tests/test_deps.py::TestExportSurface` updated (see `.ai/tasks/RB5-topo-104-delete-dead-providers.yaml`) |
| RB-7 | Session-end teardown drops exactly the run's own database, leaving nothing behind (see `.ai/tasks/RB7-topo-108-teardown-guarded-drop.yaml`; probe `pg_database` post-suite) |
| RB-9 | `frontend` reports healthy so `up --wait` blocks |
| RB-8 | `test_security_headers_500.py` (header values unchanged after move to `core/security_headers.py`);
  `test_deps.py::TestGetCurrentUserDependency` (AuthService returns UserRead, lookup no longer direct repo query);
  in-container (both import mkobi.app → libmagic). Import cycle verified:
  `python -c "from mkobi.utils.exceptions import AppException, build_security_headers"` succeeds |
| RB-10 | `test_file_cleanup.py` (per-user tree enumeration + legacy sweep); `test_data_service.py:243` and
  `test_e2e_upload.py:132,224,297` (patched `get_user_temp_dir` in setup); Redis pair untouched
  (test_redis_client_sharing.py, test_redis_client_bound.py still pass) |
| RB-9 | `frontend` reports healthy so `up --wait` blocks (TOPO-113); SPEC.md:185 no longer claims
  `--url` (TOPO-112). No new test — documentation/dev-config only. QUEUED tests already green at HEAD
  (test_data_service.py:115,124,156,222,227) |
| RB-6, RB-7 | No new test required beyond the existing suite staying green (import/layering covered by `check`) |

---

## (g) Blocking product-owner questions (flagged, not decided)

1. **RB-1/RB-2 sequencing.** Is the partial `/` mitigation from `22860ba` sufficient, or must the full
   segment-aware guard + allow-list (RB-1) ship before the edge fix (RB-2) is unblocked? This plan assumes
   **co-release** (RB-1 with or before RB-2).
2. **RB-4 direction (TOPO-103).** Branch A (distinct `QUEUED` status; no schema COLUMN change; frontend enum
   update) — **CONFIRMED by product-owner ruling.** A PostgreSQL ENUM value-add migration is required (the
   `status` column is a native `Enum(ProcessingStatus)`), but this is an enum-value addition, not a column
   or table change; it does not violate the byte-identity ruling. The `metadata` column branch is
   refuted (no such column exists). Full task definition: `.ai/tasks/RB4-topo-103-queued-status.yaml`.
3. **RB-11 (TOPO-106 / TOPO-007).** Reopen the byte-identity ruling at `SPEC.md` change-log row 3.13, or
   leave `alembic/versions/` outside the contract? **Blocked until this is answered.**
4. **RB-5 (TOPO-104).** Is `get_dashboard_permissions` the intended future permission-endpoint shape or
   residue? `tests/test_deps.py` blocks removal of `ViewerUser` / `require_viewer_role`. **RESOLVED by owner
   ruling (2026-10-23): residue → DELETE.** Full task definition:
   `.ai/tasks/RB5-topo-104-delete-dead-providers.yaml` (includes the exact `tests/test_deps.py` edit).
5. **RB-10 (TOPO-111).** Wire upload admission + sweep onto `get_user_temp_dir`, or delete the helpers and
    correct `AGENTS.md` §5? The Redis pair (REJECTED) must not be touched. **RESOLVED by owner ruling
    (2026-10-23): WIRE (F1).** The sweep enumerates per-user subdirectories under
    `user_cache_dir("mkobi", appauthor=False) / "uploads" / *` and globs `*.csv*` in each, plus the legacy
    `config.upload_temp_dir` for transition. Full task definition:
    `.ai/tasks/RB10-topo-111-wire-per-user-tree.yaml`.
6. **ADJUDICATED file location.** Confirm the PRF-7 non-ruling stands at the moved path
   `.ai/plans/decisions/ADJUDICATED-2026-10-03-product-owner-rulings.md` and update any stale references.

---

## (h) Non-goals

- No production source change is made by this plan document.
- No existing audit phase file is edited.
- No speculative redesign; no new abstraction beyond what a block's chosen path requires.
- The Redis client pair (`get_redis_client` / `close_redis_client`) is explicitly excluded from RB-10.
- TOPO-106 is not executed (RB-11).
