---
id: deployment
domain: deployment
tags:
  - deployment
  - docker
  - production
  - nginx
  - health-checks
  - migrations
  - dash-migration
  - rollback
related:
  - backend-architecture
  - configuration
  - health-api
  - security-overview
---

# Deployment

## Overview

This guide covers deployment options for the mkobi BI Dashboard system, from local development to production. The application consists of a FastAPI backend, React 18 frontend, PostgreSQL database, and optional Redis for task queues.

**Related documentation:**
- [Backend Architecture](../06-backend/architecture.md) — System architecture and layer responsibilities
- [Configuration](../06-backend/configuration.md) — Config sources, secrets, and environment variables
- [Security Overview](../08-security/security-overview.md) — Production credential enforcement
- [Health API](../05-health/health-api.md) — Health check endpoints for monitoring

---

## Development Deployment

### Prerequisites

- Python 3.12+
- Node.js 24 LTS (the image and toolchain pins are in
  [Dependency Maintenance](dependency-maintenance.md#verified-discovery))
- uv (Python package manager)
- PostgreSQL 18+ (local or Docker)

### Local Setup

1. **Clone and configure:**
    ```bash
    git clone <repository-url>
    cd mkobi
    cp .env.example .env
    # Edit .env with your local settings
    ```

2. **Backend:**
    ```bash
    uv sync
    uv run uvicorn src.mkobi.main:app --reload --port 8000
    ```

3. **Frontend (separate terminal):**
    ```bash
    cd frontend
    npm install
    npm run dev
    # Server runs at http://localhost:5173 (Vite default)
    ```

4. **Database:**
```bash
docker compose -p mkobi --env-file .env -f docker/docker-compose.yml -f docker/docker-compose.override.yml up -d db
uv run alembic upgrade head
```

The base compose file requires **five** variables through `${VAR:?}` (`DATABASE__PASSWORD`, `MKOBI_APP_PASSWORD`, `JWT__SECRET_KEY`, `ADMIN_USERNAME`, `ADMIN_PASSWORD`), so every `docker compose` invocation against it **must pass `--env-file .env`**. Without the env file Compose aborts interpolation and starts nothing — not `db`, not `app`, not even a read-only `config`. The Makefile wraps this: its `DevCompose` argument list resolves to `-p mkobi --env-file .env -f docker/docker-compose.yml -f docker/docker-compose.override.yml`, so `.\Makefile.ps1 up` (and every other target) supplies the file for you. An explicit command line must supply it itself.

The React dev server runs on port 5173 (Vite) and proxies API requests to FastAPI (container port 8000; the dev overlay publishes the app on host port 8010 by default). Hot reload is enabled for both servers. CORS is configured to allow cross-origin requests between the dev servers.

### Environment Configuration

Development uses `.env` files for convenience (lowest priority in the config source hierarchy). See [Configuration](../06-backend/configuration.md) for the full priority chain.

---

## Production Deployment

### Production Principals

- **No overengineering:** Use proven, simple deployment patterns. The application does not require Kubernetes or complex orchestration for typical workloads.
- **Single responsibility:** Each container serves one purpose — app, database, or cache.
- **Security by default:** No default secrets, non-root containers, secrets via environment or Docker secrets.

### Option A — FastAPI Serves Static Files (Recommended)

FastAPI serves the built React static files directly. This is the simplest production deployment with a single entry point.

```
Client → FastAPI (port 8000)
            ├── /api/*    → REST API handlers
            ├── real bundle files (for example /assets/*, /favicon.svg) → frontend/dist/
            ├── /{login|register|dashboards|dashboard|admin|profile}[/*] → React SPA index.html
            ├── known /api path, unsupported method → RFC 9457 405 with Allow
            └── unknown or unowned paths → RFC 9457 404 NotFoundException
```

**Steps:**

1. **Build frontend:**
    ```bash
    cd frontend
    npm run build
    # Output: frontend/dist/
    ```

2. **FastAPI configuration:**

    The backend serves `frontend/dist/` through a **post-routing fallback**
    installed on `application.router.default`, not a catch-all mount. Real bundle
    files are served from disk first, and only the SPA-owned top-level segments —
    `login`, `register`, `dashboards`, `dashboard`, `admin`, `profile` (see
    `src/mkobi/app.py::SPA_TOP_LEVEL_SEGMENTS`) — fall through to the React
    `index.html` for client-side routing. Because the fallback runs only after the
    router has dispatched every real route and every partial method match, a known
    `/api` path called with an unsupported method answers RFC 9457 `405` with the
    framework `Allow` header, and every unknown or unowned path answers RFC 9457
    `404 NotFoundException` rather than a fallback HTML page.

3. **Environment variables required:**
    ```
    ENV=production
    DATABASE__HOST=<production-db-host>
    DATABASE__PASSWORD=<strong-password>      # postgres superuser: db, migrate
    MKOBI_APP_PASSWORD=<strong-password>      # mkobi_app role: app, rq-worker
    JWT__SECRET_KEY=<random-256-bit-secret>
    CORS_ORIGINS=["https://app.example.org"]
    LOGGING__LEVEL=WARNING
    ```

    The two password names address **different roles**, and neither name says
    which: under the base compose file `DATABASE__PASSWORD` is the `postgres`
    superuser password (`db` and `migrate`), and `MKOBI_APP_PASSWORD` is the
    least-privilege `mkobi_app` password, which Compose maps onto
    `DATABASE__PASSWORD` for `app` and `rq-worker`. Outside Compose there is no
    second name — `DATABASE__PASSWORD` is simply the password for whichever
    role `DATABASE__USER` names. See
    [Required Production Variables](#required-production-variables).

    `https://your-domain.com` is one of the four **placeholder origins** the production or
    staging tier refuses, so setting it aborts startup instead of producing a permissive
    policy. Replace it with your real domain(s). The refused set, and why the refusal
    also surfaces on `migrate` and `rq-worker`, which serve no HTTP, is documented in
    [Security Checklist](security-checklist.md#required-production-and-staging-variables) and
    [Docker Guide](../11-guides/docker.md#cors_origins-is-required-in-practice).

### Option B — Nginx Reverse Proxy

Nginx proxies API requests to FastAPI and serves the React SPA static files. This adds a layer of control (SSL termination, caching, load balancing) at the cost of additional complexity.

```
Client → Nginx (port 80/443)
            ├── /api/*  → FastAPI (port 8000)
            └── /*      → React SPA static (frontend/dist/)
```

**nginx.conf snippet:**
```nginx
server {
    listen 80;
    server_name your-domain.com;

    location /api/ {
        proxy_pass http://app:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
    }

    location / {
        root /usr/share/nginx/html;
        try_files $uri $uri/ /index.html;
    }
}
```

To enable, start the nginx service from `docker-compose.yml`:
```bash
docker compose -p mkobi --env-file .env -f docker/docker-compose.yml --profile production up -d
```

The `nginx` service is the production edge. Its client bundle **ships inside the
image**: the service builds the `frontend-nginx` stage of `docker/Dockerfile`,
which copies the SPA out of the same `frontend-builder` stage the app image
uses, into `/usr/share/nginx/html`. There is no host `../frontend/dist` bind
mount — that directory is git-ignored twice (`frontend/.gitignore` and a root
`dist/` rule) and unversioned, so it was never a sound production carrier. What
the edge serves is therefore determined by the image build, not by whatever
happens to be on the host. See [B6](#the-client-bundle-ships-inside-the-edge-image).

The nginx service runs with `read_only: true` against a templated config: the
entrypoint renders `${NGINX_CLIENT_MAX_BODY_SIZE}` into `/tmp/nginx.conf` (a
tmpfs) at container start and starts nginx with `-c /tmp/nginx.conf`, because the
image-layer config path is not writable on the immutable root filesystem. Both
logs stream to stdout/stderr via the standard streams, not to files. The edge
value defaults to `512m` and exists only to stop a grossly oversized body before
it is proxied — the application is authoritative for the upload ceiling
(`UPLOAD__MAX_FILE_SIZE_MB`).

### TLS at the production edge (OPS-019)

The `nginx` production edge **terminates TLS**. It serves the SPA and proxies the
API over HTTPS on `443`, and answers plaintext `80` with a permanent redirect to
the configured public host:

```
Client ──HTTPS 443──> nginx ──/api, /health──> app:8000
                     └──/ (SPA)──> image bundle
Client ──HTTP 80───> nginx ──redirect 308──> https://<NGINX_PUBLIC_HOST><path>
                     └──/health──> app:8000   (kept on plain HTTP for the probe)
```

There is **no HTTP session entry point in production**. Refresh cookies are
`Secure` because `APP__COOKIE_SECURE` defaults `True` at the production tier
(`src/mkobi/config.py`); the development override sets it `false` because
development serves plain HTTP and runs no nginx. `GET /health` (and
`/health/detailed`, admin-gated at the application layer) stay off the redirect
and are proxied to the application on plain HTTP, so the container health probe
needs no TLS trust store.

Three inputs drive the edge and are read at container start:

| Variable | Compose default | Meaning |
| --- | --- | --- |
| `NGINX_PUBLIC_HOST` | `localhost` | The FQDN clients reach; used as `server_name` and the redirect target. Set the real domain before cutover. |
| `NGINX_TLS_CERTIFICATE_HOST_PATH` | `./nginx/tls/cert.pem` | Host path of the certificate PEM, mounted read-only at `/etc/nginx/tls/cert.pem`. |
| `NGINX_TLS_CERTIFICATE_KEY_HOST_PATH` | `./nginx/tls/key.pem` | Host path of the private-key PEM, mounted read-only at `/etc/nginx/tls/key.pem`. |

`NGINX_TLS_ENABLED` is pinned `true` in the base file; the entrypoint refuses any
other value, because a plaintext production ingress is not a supported mode.
Development runs the `app` directly and never starts nginx, so its HTTP path is
unaffected.

**Certificate and key delivery.** The edge never generates or stores a
certificate. The deployment owner supplies the certificate and private key —
including renewal — as files mounted read-only. `docker/nginx/tls/` is
git-ignored, so a certificate or key dropped in the working tree cannot be
committed, and the tracked example env file documents the two host-path names.
Only the paths are rendered into the config; certificate and key contents are
never logged.

**Fail-fast startup.** `docker/nginx/entrypoint-render.sh` renders the
configuration before nginx parses it and aborts with an actionable, secret-free
diagnostic when TLS is enabled and either file is absent or unreadable, for
example:

```
edge startup refused: NGINX_TLS_CERTIFICATE path /etc/nginx/tls/cert.pem is absent; mount it read-only as a regular file
```

The message names the missing container path and never reads or echoes
certificate or key material. A broken delivery therefore fails at deploy instead
of serving a half-working edge.

**Validation.** `docker/nginx/nginx.conf.template` declares the `443` listener
(IPv4 and IPv6) with HSTS, the shared resolver and variable upstream, and the
existing proxy locations; `tests/test_nginx_edge_listener.py` pins the TLS
listener matrix, the HTTP→HTTPS redirect, the fail-fast contract and (with a
Docker daemon and `openssl`) a real TLS handshake against a freshly minted
**test-only** self-signed certificate. The CI `ci-deployable-images` lane mints
the same throwaway certificate, runs `nginx -t`, and starts the edge read-only to
prove the TLS handshake and the redirect. No certificate or key is committed.

**Rollout and recreation.** A certificate replacement is a file swap plus a
recreate so nginx loads the new material; recreate only the edge:

```bash
docker compose -p mkobi --env-file docker/.env.production \
  -f docker/docker-compose.yml --profile production \
  up -d --force-recreate --no-deps nginx
```

`docker compose config` is only a static projection of the tracked files; confirm
it renders (`.ai/tools/verify_deployment_config.py rendered`) before the recreate,
then verify the live handshake and redirect (`curl -I http://<host>/` returns
`308`; `openssl s_client -connect <host>:443 -servername <host>` completes).

**Rollback.** Restore the prior image tag **and** configuration together, and
restore the previous certificate files if the failure is the new material:

```bash
IMAGE_TAG=<previous> docker compose -p mkobi --env-file docker/.env.production \
  -f docker/docker-compose.yml --profile production \
  up -d --force-recreate --no-deps nginx
```

If the failure is a network change (`EDGE_SUBNET`/`NGINX_EDGE_IP`), recreate
`nginx` and `app` together on the prior definition — see
[Operator gate: creating and recreating the `edge` network](#operator-gate-creating-and-recreating-the-edge-network).
The edge and app share one trust boundary, so they roll forward and back as a
pair.

**Operator gate: public cutover.** Activation is **operator-gated**. This change
ships the code, template and CI smoke, and validates TLS with a test-only
certificate; it does **not** expose the edge publicly. Before public cutover the
deployment owner must supply the real FQDN and the certificate/private-key
delivery and renewal paths, confirm the `edge` subnet does not overlap a host
route, and rehearse a **staging TLS login + refresh** with rendered listener
evidence and the expected `Secure` refresh-cookie attributes.

### Where the API-documentation surface is protected in production

The production control for the documentation surface is **nginx's `location`
set, not the application**. The `location /api/` block proxies the API and the
two health paths are routed explicitly; `/docs`, `/redoc` and `/openapi.json`
are **not** among the proxied paths, so they fall through to `location /` and
the React SPA is returned for them. Nginx therefore never asks the application
for those paths.

The application additionally sets `docs_url`, `redoc_url` and `openapi_url` to
`None` when `ENV=production` (`src/mkobi/app.py::create_app`), so if the
application is ever reached directly — outside the shipped nginx topology — all
three document URLs return `404` rather than serving the schema. That is
**defence in depth only**: in the deployed topology it is nginx that keeps the
schema surface unreachable, and the application gate changes nothing an external
caller can observe. The unreachable-path seam (nginx declares no `location` for
these paths) is tracked as hand-over `HO-4`, owned by phase 12 for the
`docker/nginx/nginx.conf.template` file and phase 10 for the deployed composition.

**This is scoped to the documentation surface, not to every URL nginx does not
name.** Where a path *is* proxied (`location /api/`), nginx applies no rewriting
of its own, so the application's behaviour is the control there. The four
collection paths are the case in point: nginx proxies them unchanged, and the
application's `redirect_slashes=False` (`app.py::create_app`) is what makes a
no-slash request answer `404` instead of an anonymous `307`. That flag is the
control for those paths, not defence in depth — see
[Swagger UI Guide](../99-reference/swagger.md#collection-paths).

---

## Docker Deployment

The project uses a multi-stage Dockerfile supporting dev, test, and prod targets. See [Docker Guide](../11-guides/docker.md) for the full Docker specification.

### Quick Start

Every command below passes `--env-file .env`, because the base compose file
requires five variables through `${VAR:?}` and aborts interpolation without
them. `.env` is **not** committed; create it from `.env.example` and fill the
five names (see [Required Production Variables](#required-production-variables)).

```bash
# Production (default services only; does NOT start the nginx service or the exporter)
docker compose -p mkobi --env-file .env -f docker/docker-compose.yml up -d

# Production with the production profile (nginx edge + queue-metrics; rq-worker starts either way)
docker compose -p mkobi --env-file .env -f docker/docker-compose.yml --profile production up -d

# Development with hot reload and frontend dev server
docker compose -p mkobi --env-file .env -f docker/docker-compose.yml -f docker/docker-compose.override.yml up -d
```

A base-only `up` still **declares and creates** the `edge` bridge, with `app` as
its only member: `app` joins `edge` in the base file, while only `nginx` and
`queue-metrics` are profile-gated. The network therefore exists without an nginx
container on it — and because `edge` carries a fixed subnet, that creation is
subject to the same host-route check described in
[Operator gate: creating and recreating the `edge` network](#operator-gate-creating-and-recreating-the-edge-network).

The Makefile targets (`.\Makefile.ps1 up`, `down`, `logs`, `psql`, …) already
pass `--env-file .env` and both `-f` files; an explicit command line must repeat
them. Production additionally reads its own values from a production env file —
copy the tracked `docker/.env.production.example` to the git-ignored live
`docker/.env.production` and fill in the real values there, then pass `--env-file
docker/.env.production` instead.

> **Upgrading an existing install.** `docker/.env.production` used to be tracked.
> Before checking out this revision, move your filled live file to a private
> location (`mv docker/.env.production /secure/location/env.production`). After
> the checkout, copy the new `docker/.env.production.example` to the ignored
> `docker/.env.production` and restore the values you moved (or keep pointing
> `--env-file` at your retained external copy). Never commit the filled file:
> only the example is version-controlled, and a plain `git status` should not
> list the live env file.

**Note:** Development mode includes the frontend service running on port 5173 (Vite dev server with hot reload). Access the application at http://localhost:5173.

### Dockerfile Targets

| Target | Base | Dependencies | Workers | Use Case |
|--------|------|-------------|---------|----------|
| `base` | python:3.12-slim-bookworm | System + build tools | — | Shared base for dev/test |
| `prod-base` | python:3.12-slim-bookworm | Runtime only (libpq5, libmagic1) | — | Minimal base for prod |
| `dev` | base | All (incl. dev) | 1 (--reload) | Local dev |
| `test` | base | All (incl. dev) + git (test-only) | 1 (pytest) | CI/CD |
| `prod` | prod-base | Production only | 1 (no `--workers` fan-out) | Production |
| `frontend-nginx` | nginx:1.30.8-alpine | The built SPA only | — | Production edge (see [The client bundle ships inside the edge image](#the-client-bundle-ships-inside-the-edge-image)) |

The acceptance lane (`.\Makefile.ps1 test-acceptance`) consumes `prod` (and
`frontend-nginx`) for the services it starts and `test` for its one-shot runner,
so a production-equivalent run grades exactly the images the deployment starts.
The `prod` build is completed before the acceptance stack starts: the build
(apt-get, `uv sync`, `npm ci`, `vite build`) and a running production profile do
not fit in the remaining memory of a small Docker VM together. The first run pays
the one missing base image and a cold `prod` build — a scheduling cost, not a
defect.

### The client bundle ships inside the edge image

The production edge serves its client bundle **from the image, not from the
host**. `docker/Dockerfile`'s `frontend-nginx` stage is `FROM` the same pinned
`nginx:1.30.8-alpine` digest the compose file used and copies the SPA out of the
`frontend-builder` stage into `/usr/share/nginx/html`; the `nginx` service builds
that stage and declares `image: mkobi/nginx:${IMAGE_TAG:-local}`. The host
`../frontend/dist` bind mount is **gone**: that directory is git-ignored twice
(`frontend/.gitignore`, and a root `dist/` rule that matches at any depth) and
is never committed, so it was never a versioned carrier. A failed frontend build
leaves no `index.html`, and the stage's `RUN test -f …/index.html` aborts the
image rather than shipping an empty bundle.

The application-side post-routing SPA fallback
(`src/mkobi/app.py::_setup_static_files`, gated by the shared
`resolve_frontend_bundle`) is **kept**, but it is not the production edge path.
It serves the SPA app-side when the configured `FRONTEND__DIST_DIR` exists and
carries an `index.html`, for the dev tier and for the single-entry Option A
deployment this guide documents. In the shipped production topology nginx
proxies only `/api` and the health paths to the app and serves `/` from the
image, so the app-side fallback is never consulted for the SPA there.

### Production Profiles

Two services are gated by `profiles: [production]`. Neither is started by
default; pass `--profile production` to include both:

- **nginx** — Reverse proxy serving React SPA (from its own image) and proxying API requests to FastAPI.
- **queue-metrics** — Internal Prometheus-format queue exporter on container port `9101`. It publishes no host port and nginx has no route to it, so a scraper must run inside the Compose network (see [Capacity Register](#capacity-register)).

`redis` and `rq-worker` are **not** profile-gated. They start with the base file whether
or not a profile is passed:

- **rq-worker** — Redis Queue worker for background task processing. Runs `/app/.venv/bin/python -m mkobi.rq_worker_wrapper` — the wrapper module invoked through the virtualenv interpreter directly. The retired `rqworker` console script does **not** exist in the current manifest (`pyproject.toml` declares no such entry point), so any row naming `/app/.venv/bin/rqworker` describes a symbol that is not installed. Shares `app_data` volume with the app service.

See [Docker Guide](../11-guides/docker.md#rq-worker) for its dependencies, environment and mounts.

The **acceptance lane** renders this same profile without touching the deployed
project: it starts the base file plus `docker/docker-compose.acceptance.yml`
under a worktree-derived `mkobi-acceptance-<suffix>` project, with the production
profile, the `prod` and `frontend-nginx` target images, generated credentials and
test-only TLS. Two production settings are parameterised by the base file and
supplied by the lane instead of the deployment values, by design:

- `EDGE_SUBNET` / `NGINX_EDGE_IP` become `172.31.<seed % 250>.0/24` and
  `172.31.<seed % 250>.10`, derived from the checkout path. `FORWARDED_ALLOW_IPS`
  reads the same `NGINX_EDGE_IP`, so the trusted peer stays exactly nginx's
  address — never a broader range. A preflight refuses a subnet that overlaps an
  existing Docker network.
- The edge's host ports are Docker-assigned (`127.0.0.1::80`, `127.0.0.1::443`)
  rather than the fixed `80:80` / `443:443` the deployment publishes, so the lane
  cannot displace the deployed edge or a sibling checkout.

Everything else — `ENV: production`, read-only root filesystems, non-root `app`,
resource limits, TLS termination, service versions — is inherited unchanged.

### B07 managed-import profile

The `THEISS-B07` managed-import deployment is a **compose overlay**, not a
separate profile. `docker/docker-compose.b07.override.yml` layers measured and
approved values onto the base production stack — the managed member and aggregate
bounds, the API multipart spool, the worker CPU/memory limits, the database
CPU/memory limits, the edge body-size allowance and the 2400 s managed deadline
on both `app` and `rq-worker`. Every value it does not name (the nginx production
profile, lease, heartbeat, database timeouts and every other service) is
inherited unchanged from the base file. Layer it explicitly when starting
production, from the repository root, and pass the project name and env file the
rest of this guide uses — the base file requires them through `${VAR:?}` and
aborts interpolation without them:

```powershell
docker compose -p mkobi --env-file .env -f docker/docker-compose.yml -f docker/docker-compose.b07.override.yml --profile production up -d --wait
```

Before a live managed import, verify the operational preflight the overlay
cannot express: the disk-backed `app_data` volume needs **at least 4 GiB free**
(`minimum_free_bytes_before_live_run = 4294967296`). That figure is the sizing
target for the approved full import. What admission enforces is the staging
reserve together with the aggregate artefact-and-log budget (see
[Artefact and log volume budget](#artefact-and-log-volume-budget)): with
`UPLOAD__DATA_VOLUME_RESERVE_BYTES` (`upload.data_volume_reserve_bytes`,
default `4294967296`, i.e. 4 GiB; a deployed tier refuses `0`) positive, every managed
member and the managed worker refuse any write that would
consume the reserve, answering the retryable `503` `UPLOAD_STORAGE_UNAVAILABLE`
problem with a finite `Retry-After` and leaving no partial, accepted row or
accepted member. Capacity refusal is owned by plan 06 (the ingestion-artifacts
worktree); the volume sizing and the reserve's derivation remain plan 10's volume
budget. The final production reserve number remains gated on plan 06 (artifact
ceiling) and plan 11 (measured amplification).

The overlay keeps the manifest's approved `infrastructure_overrides.api.tmpdir`
(`/app/data/tmp_uploads`) as the app `TMPDIR`, so this profile spools request
bodies onto the disk-backed `app_data` volume and binds `UPLOAD__SPOOL_DIR` to
the same path. The base file's isolated spool tmpfs at
`/run/mkobi-upload-spool` is still mounted but unused under this overlay, and the
startup capacity check grades the declared spool the overlay names. Note that the
4 GiB free-space preflight is an **admission floor on that filesystem**, not a
guard on the spool write: Starlette has already written a spooled body to
`TMPDIR` before the route runs (see [the spool note](#multipart-spool-and-request-body-temp-files)
and [Capacity → Free-space preflight](../11-guides/docker-capacity.md#free-space-preflight)).

The B07 deadline numbers appear in three places that must stay distinct:

- **The sizing manifest is immutable.**
  `.ai/plans/codex/29-theiss-b07-approved-bounds.json` still records
  `job_timeout_seconds: 1800`; it is historical sizing evidence and is not
  edited.
- **The operating amendment is the overlay.** The overlay's 2400 s is the
  current operating deadline for this deployment; RQ delivery asks for 2460 s and
  the monitor threshold is **2520 s** (2460 s `job_timeout` plus the monitor's own
  60 s grace). The client observation hint is `job_timeout_seconds` + 300 s, so
  **2700 s** under `THEISS-B07`: it deliberately exceeds the 2520 s kill so the
  server can roll back and record the terminal settlement the hint conveys, and it
  never promises observation past the kill. See
  [Backend Architecture → Job timeout](../06-backend/architecture.md#worker-topology-and-throughput-ceiling-prf-7).
- **The tracked settings default is unchanged.** `900 s` remains the default
  when no overlay is applied.

**Database query capacity.** Under this overlay only, `db` is raised from the base
1 CPU / 1 GiB to **2 CPUs and 2 GiB with no swap** (`mem_limit` =
`memswap_limit` = 2147483648 bytes, no PostgreSQL setting changed). The base
1-CPU / 1-GiB envelope, and 2 CPUs with 1 GiB, still exceeded the 30 s managed
query budget on the concurrent normal scopes, including after `ANALYZE`; 2 CPUs /
2 GiB served them in 24.88 s and 25.95 s together with all eleven cards and the
PNG/PDF downloads. This is a **measured operating profile**, not a throughput SLA
or a universal sizing claim — see
[the measured B07 query-capacity approval](../../.ai/tasks/done/154-apply-approved-b07-query-capacity_DONE.yaml).

**Index operator procedure.** A populated deployment must build the audience
expression index out of band before the revision that depends on it runs; the
revision refuses a populated table without the index, and an interrupted
concurrent build leaves an INVALID index that needs a retry. The full procedure
is [Migration Index-DDL Policy → the audience expression index](../09-database/migration-index-policy.md#5-the-audience-expression-index-operator-path-and-retry).

**Export CSP ownership.** The SPA document's `Content-Security-Policy` — including
the two export-only `blob:` allowances for the PNG image and the pdfmake worker
— is set by **nginx** (`docker/nginx/nginx.conf.template`). The FastAPI security
headers middleware sets only the baseline `default-src 'self'` for API
responses; it does not own the export policy.

This section records the operating contract; it does not assert that this
document was produced by a production deployment.

### Start Order and Readiness

Services are started in a fixed order, and every edge names a *condition*
rather than a mere "container started":

```
db (healthy), redis (healthy)
  └─> migrate (service_completed_successfully)
        └─> app (with redis healthy)
              └─> nginx (service_healthy, production profile only)
```

| Order | Service | Waits for | Condition |
| --- | --- | --- | --- |
| 1 | `db`, `redis` | - | `pg_isready` and authenticated Redis `PONG` healthchecks |
| 2 | `migrate` | `db`, `redis` | `service_healthy`, `service_healthy` |
| 3 | `app` | `migrate`, `db`, `redis` | `service_completed_successfully`, `service_healthy`, `service_healthy` |
| 4 | `nginx` | `app` | `service_healthy` |

The test stack mirrors this: `test-migrate` waits for healthy `test-db` and
`test-redis`. `migrate` carries the existing `REDIS__*` settings and password
secret because the revision `000000000014` template-cutover queue fence observes
the broker when job-bearing rows exist; an empty database does not contact Redis.

Two of these edges are load-bearing and should not be relaxed:

- **`nginx` waits on the application's health.** It used to declare only
  `depends_on: [app]`, so the reverse proxy could begin serving while the
  application was still booting. It is now keyed on
  `app: {condition: service_healthy}`, gated by the app healthcheck
  (`curl -f http://localhost:8000/health`, which performs a real database
  round-trip). An operator now sees an absent proxy at startup rather than a
  `502` at request time — the failure is meant to happen once, during deploy,
  not on every request afterwards.
- **`app` waits on `redis` for startup ordering only.** The stale-processing
  reconciler lease fails open: the application boots and sweeps even when Redis
  is unreachable. The wait exists so the app does not spend the first seconds of
  a slow Redis boot in the fail-open state; it is not a correctness dependency,
  and removing it would not break the sweep.

The development tier has the same readiness signal. The development override no
longer disables the `app` healthcheck, so `docker compose ... up -d --wait` —
which is what `.\Makefile.ps1 up` runs — returns only after `/health` answers.
`up` is consequently slower than it used to be and now fails loudly on a
half-started stack instead of returning early.

See [Docker Guide](../11-guides/docker.md#readiness-and-start-order) for the
Compose-level view, including the development-specific differences.

### Failed start / terminal restart policy

The production `app` service declares `restart: "no"`. A failed startup is a
**terminal failed deployment**, not a crash loop: Compose leaves the container in
`Exited (1)` so the failure is visible once, at deploy time.

- **What the process does.** On a startup failure the lifespan handler marks the
  failure, runs its fail-isolated teardown — database engine, Redis client,
  reconciler lease and database starter are each released even when an earlier
  step failed — and only then terminates with a non-zero status
  (`src/mkobi/app.py::_terminate_process`). Uvicorn would already treat an
  uncaught lifespan failure as terminal at one worker with reload disabled; the
  explicit exit takes the same path after the teardown has completed.
- **Why `restart: "no"`.** The production image runs a single Uvicorn process
  (no `--workers`), so respawning a process whose configuration is rejected only
  repeats the same failure. The operator sees the failed deployment, corrects the
  configuration, and starts it again.
- **Recovery.** Fix the value in the env file that the failing invocation used,
  then re-run the **same** `up -d --wait` command (add the B07 overlay if that is
  the deployment in use). `restart` alone does not help: a Compose-projected
  variable is fixed at container creation, so the service must be recreated, and
  `up -d --wait` blocks until `/health` answers or reports the crash.
- **The development override is unchanged.** It re-declares
  `restart: unless-stopped` alongside uvicorn `--reload`, so a developer edit
  still restarts the dev `app`; the production value cannot leak into the dev
  tier. `migrate` is one-shot with `restart: "no"` in both tiers.

### Test Environment Port Configuration

The standalone test Docker Compose (`docker/docker-compose.test.yml`) uses shifted, **configurable** host ports to enable parallel dev+test execution and parallel checkouts on one machine:

| Service | Host Port (default) | Env override | Container Port |
|---------|---------------------|--------------|----------------|
| `test-db` | **15434** | `TEST_DB_HOST_PORT` | 5432 |
| `test-redis` | **6381** | `TEST_REDIS_HOST_PORT` | 6379 |
| `test-app` | **8001** | `TEST_APP_HOST_PORT` | 8000 |

The dev `app`, `frontend` and `db` services (`docker-compose.override.yml`) publish `${APP_HOST_PORT:-8010}` to container port 8000, `${FRONTEND_HOST_PORT:-5173}` to container port 5173 and `${DEV_DB_HOST_PORT:-15432}` to container port 5432, each bound to `127.0.0.1`, reading them by Compose interpolation from the dev invocation's `--env-file`, so `.env` supplies them. The three test host ports are consumed only by `docker/docker-compose.test.yml`, which runs **without** `--env-file`, so a value in `.env` is never read for them — supply an override by exporting `TEST_DB_HOST_PORT`, `TEST_REDIS_HOST_PORT` or `TEST_APP_HOST_PORT` in the shell before running the test target. The production stack publishes **no** database port.

The test-stack ports are bound to `0.0.0.0` (Docker default). Security risk is **LOW** — the test database contains no production data and uses default test passwords.

**Rationale:** Native test execution from the host terminal is a documented workflow. Running `pytest` directly (not via `docker compose exec`) is faster for iterative development. The shifted ports enable running dev and test environments simultaneously without conflicts. Ports only are interpolated from the environment — all test credentials remain literal literals in the compose file, so ambient environment variables cannot leak into the test stack.

`tests/conftest.py` resolves the host test port from `TEST_DB_HOST_PORT` (default `15434`), so one setting drives both the published test port and a host-native pytest run:
- Inside Docker: environment variables set by Docker Compose (port 5432 internal)
- From host: `TEST_DB_HOST_PORT` when exported, otherwise `localhost:15434`; an explicit `DATABASE__PORT` always wins

> **Security note:** On shared machines, consider binding to `127.0.0.1` instead of the default `0.0.0.0` to prevent cross-talk between developers. For CI/CD environments, running tests inside the container (`.\Makefile.ps1 test`) avoids exposing ports entirely.

### Required Production Variables

The base compose file requires these names through `${VAR:?}`, so Compose aborts
interpolation when any one of them is absent and **nothing starts** — not `db`, not
`app`, and not even a read-only `config` invocation. There are **five**, not two:

| Variable | Description |
| --- | --- |
| `DATABASE__PASSWORD` | PostgreSQL **superuser** password, used by `db` and `migrate` |
| `MKOBI_APP_PASSWORD` | Password of the least-privilege application role (`mkobi_app`), mapped onto `DATABASE__PASSWORD` for `app` and `rq-worker` |
| `JWT__SECRET_KEY` | JWT signing secret |
| `ADMIN_USERNAME` | Initial admin username (must be a valid email) |
| `ADMIN_PASSWORD` | Initial admin password |

```
DATABASE__PASSWORD=<production-password>
MKOBI_APP_PASSWORD=<app-role-password>
JWT__SECRET_KEY=<production-secret>
ADMIN_USERNAME=admin@your-domain.com
ADMIN_PASSWORD=<production-password>
```

`${VAR:?}` enforces presence only, not strength — credential strength is checked by the
application at startup and refuses weak, placeholder and empty values in the production
or staging tier. See [Security Checklist](security-checklist.md#required-production-and-staging-variables) for
the per-variable detail and the names that carry a default but are still required in
practice.

### Trusted Proxy Addresses (`FORWARDED_ALLOW_IPS`)

Rate limiting keys on the client IP that uvicorn puts in the ASGI scope. In production
only `nginx` publishes a port and proxies to `app:8000`, so without a trusted-proxy
declaration every external request arrives with the nginx container's address and the
entire internet shares one `login:` bucket.

OPS-020 ties that trust to a **dedicated network** instead of the whole compose subnet.
The base compose file creates an `edge` bridge and attaches **only** `app` and `nginx`
to it. On `edge`, `nginx` holds a fixed address and `app` trusts exactly that address:

```yaml
networks:
  edge:
    driver: bridge
    ipam:
      config:
        - subnet: ${EDGE_SUBNET:-172.30.0.0/24}

services:
  nginx:
    networks:
      edge:
        ipv4_address: ${NGINX_EDGE_IP:-172.30.0.10}
  app:
    networks:
      default:
      edge:
    environment:
      FORWARDED_ALLOW_IPS: "${NGINX_EDGE_IP:-172.30.0.10}"
```

Both values are operator-configurable and the trusted address derives from the
**same** variable nginx's declared address uses, so the two cannot drift:

| Variable | Default | Meaning |
| --- | --- | --- |
| `EDGE_SUBNET` | `172.30.0.0/24` | The `edge` bridge subnet; must not overlap a host route. |
| `NGINX_EDGE_IP` | `172.30.0.10` | nginx's fixed address on `edge`; the single trusted peer. |

`nginx` joins **`edge` only**. It deliberately does not also join `default`: when
the edge was dual-homed, Docker DNS returned the app's address on both networks
and nginx round-robined its upstream connections, so some proxied requests
reached the app over `default` with a source address that is not in
`FORWARDED_ALLOW_IPS` and client attribution was intermittent. An edge-only
nginx has a single route to the app, so the observed peer is always the trusted
address. It needs no `default` connectivity because it proxies only `app` (on
`edge`) and serves its own image bundle.

`app` stays on **`default` plus `edge`**: `default` keeps the existing db/redis
DNS and connectivity, while `edge` is where it trusts nginx. `db`, `redis`,
`rq-worker`, `migrate`, `queue-metrics` and every other service stay on `default`
only, so no utility container sits on the forwarded-header trust path.

uvicorn's `ProxyHeadersMiddleware` consults `X-Forwarded-For` only when the direct peer
is in this trusted set; when it is, uvicorn walks the forwarded chain in reverse and
returns the first host **not** in the set — the correct, non-attacker-controlled
behaviour. The value is passed via the environment (not a `CMD` argument), so it is
tier-scoped in compose and overridable without an image rebuild.

- The trusted value names **one address**, not a subnet. An operator who moves nginx on
  `edge` changes `NGINX_EDGE_IP` (and, if needed, `EDGE_SUBNET`) and recreates the two
  members together; they stay in lockstep because they read the same variable.
- The `docker-compose.override.yml` development tier sets `FORWARDED_ALLOW_IPS:
  "127.0.0.1"`, i.e. trust nothing: no dev ingress path sets a forwarding header. The
  dev app also stays on `default` alone (`networks: !override`) because development runs
  no nginx, so the fixed `edge` subnet is never created on a developer machine.
- **A mismatched value fails safe.** If the value does not match the peer's actual
  address, no peer is trusted, `X-Forwarded-For` is never consulted, and behaviour
  degrades to the single-bucket state — no bypass. There is **no diagnostic signal**:
  uvicorn's `proxy_headers` module does not log, so a mismatch produces zero output.
- **Never set this to `*`.** Wildcard trust returns the left-most,
  fully client-controlled forwarded entry with no untrusted-hop walk, converting this
  availability defect into a brute-force bypass at internet scale.
- The `default` network is deliberately **left unchanged** (no `ipam`); only `edge`
  carries a fixed subnet, so unrelated services do not depend on a pinned range.

#### Operator gate: creating and recreating the `edge` network

The `edge` bridge carries an explicit subnet, so Docker **refuses to create it when that
subnet is already routed on the host** (a common collision is a corporate VPN that
routes `172.30.0.0/24`). Before the rollout that first creates the network — or any
change to `EDGE_SUBNET`/`NGINX_EDGE_IP` — confirm the host route table is free:

```bash
# Windows host: nothing may cover 172.30.0.0/24
route print | findstr "172.30.0.0"
# Linux host: nothing may resolve to that subnet
ip route | grep "172.30.0.0/24"
```

If the default overlaps a host route, set a different non-overlapping `EDGE_SUBNET` (and
a `NGINX_EDGE_IP` inside it) in the operator env file before recreating.

Compose creates `edge` on the first `up`. After that, a **subnet or address change**
requires recreating the network, because Compose reuses an existing network that still
has the old definition. Only `app` and `nginx` join `edge`, so stop those two, drop the
stale project network (`<project>_edge`, i.e. `mkobi_edge`), then start them again on the
new definition:

```bash
# First rollout (edge does not exist yet): the network is created here.
docker compose -p mkobi --env-file .env -f docker/docker-compose.yml --profile production up -d

# Later subnet/address change: detach the two members, drop the stale bridge,
# then bring the same two back on the new definition.
docker compose -p mkobi --env-file .env -f docker/docker-compose.yml --profile production stop nginx app
docker network rm mkobi_edge
docker compose -p mkobi --env-file .env -f docker/docker-compose.yml --profile production up -d --force-recreate nginx app
```

This block establishes the **rendered contract** and this procedure; the production
cutover (and any subnet change) stays **operator-gated** on confirming the host route
table and rehearsing the recreation.

### Database Migrations

- `AUTO_MIGRATE` — **off by default**, and off everywhere in the shipped Compose files. The `auto_migrate` field defaults to `false` in `Settings.auto_migrate`, and the packaged `src/mkobi/settings/app.yaml` declares no `auto_migrate` key, so no file source supplies one. `AUTO_MIGRATE=true` makes the **application process** run `alembic upgrade head` during startup (`DatabaseStarter.startup`). It therefore takes effect only where a process actually receives the variable, and in the base compose file none does: `app` is not given `AUTO_MIGRATE` at all, and `rq-worker` receives a literal `AUTO_MIGRATE: "false"`. Setting `AUTO_MIGRATE=true` in an env file changes nothing — use the `migrate` service below.
- **Migration advisory lock** — In multi-instance deployments (K8s replicas, multiple Gunicorn workers), parallel migrations can corrupt the schema. The lock is taken in `alembic/env.py` (not by `_apply_migrations()`): a session-scoped `pg_try_advisory_lock` with a **bounded** retry of 30 attempts at 10 s, and **every refusal is logged**. A lock that cannot be acquired within that window **stops the migration** — the process exits non-zero rather than proceeding without exclusion. The lock is released after completion, even on failure.
- **Migration job pattern** — For production Docker Compose deployments, a dedicated `migrate` service runs `alembic upgrade head` before the app service starts. The app service depends on the migration service completing successfully (`depends_on: migrate: condition: service_completed_successfully`). This separates migration concerns from application startup and allows `AUTO_MIGRATE=false` in the app config. A rollback of `000000000006` is effectively one-way once any admission carries a policy snapshot; see [Migration Index-DDL Policy → the one-way consequence](../09-database/migration-index-policy.md#63-the-one-way-consequence).
- **Migrator logging** — The `migrate` service sets `MKOBI_MIGRATE_STRUCTURED_LOGGING: "true"`, the explicit opt-in `alembic/env.py` reads. With it, the run emits one JSON record per Alembic and `alembic/env.py` event on **stderr** (`timestamp`, `logger`, `level`, `message`, `"service": "migrate"`), governed by `LOGGING__LEVEL` and `LOGGING__JSON_LOGGING`; the CLI reads those two values directly and never constructs full app settings. Without the marker a host `alembic` invocation keeps `alembic.ini` logging, and the app's in-process migration path never sets it. The rendered SQL of `alembic upgrade head --sql` stays on **stdout**, unmixed with log records. See [Logging](../06-backend/logging.md#migrator-logging).
- **Schema drift check** — `.\Makefile.ps1 migration-check` runs `alembic check` as a one-shot inside the hermetic test compose (`docker compose -p mkobi-test -f docker/docker-compose.test.yml run --rm test-migrate alembic check`), against `bidb_test`. It reports "No new upgrade operations detected." when the model layer and the migrated database agree, and exits non-zero with the differing operations when they do not. Three properties of the check are load-bearing and easy to misread: it **can only be trusted against an already-migrated database** (with no version table present, `alembic check` creates `alembic_version` itself and then falsely reports no drift); it **also takes the migration advisory lock**, because `alembic check` runs `env.py` online, so a blocked run fails with *"refusing to migrate"* — a lock verdict, not a drift verdict; and the target is deliberately bound to `bidb_test` because a bare host `alembic check` resolves through `alembic.ini`'s commented-out `sqlalchemy.url` to the app config's `DATABASE_URL`, i.e. the shared dev database (`bidb` on `localhost:5432`). Two drift classes are **not** detected and must be checked by hand: a changed server default (`compare_server_default` is never enabled) and a changed native-enum label (Alembic has no enum comparator; `DashboardAccess.permission`'s `dashboard_permission_level` enum is the concrete blind spot). `alembic check` must **never** be added to the one-shot `migrate` service, which has to remain able to run against a drifted database in order to repair it.
- Manual migration:
```bash
# The prod image runs as the non-root `app` user, for which `uv` is not
# executable (uv is installed under /root/.local/bin and `app` cannot read it:
# `uv run` fails with `uv: Permission denied`). Invoke the venv binary directly.
docker compose -p mkobi --env-file .env -f docker/docker-compose.yml exec app /app/.venv/bin/alembic upgrade head
# Check status:
docker compose -p mkobi --env-file .env -f docker/docker-compose.yml exec app /app/.venv/bin/alembic current
```

### Dashboard Template Release Cutover (`000000000014`)

Revision `000000000014` installs the immutable `dashboard_template_releases`
projection, adds the required `dashboards.template_release_id` FK, and runs a
fail-closed preflight before any DDL or DML. The normative rules are in
[ADR-009](../90-adr/adr-009-dashboard-template-package.md#delivered-release-projection-and-first-write-enforcement-task-491).
Operator sequence for one coordinated deployment:

1. **Quiesce writers and drain/cancel jobs** (maintenance window): pending legacy
   uploads, non-terminal managed batches, unfinished batch cleanup and
   queued/running RQ deliveries all block the migration.
2. **Record the disposable replacement precondition**: if the target database has
   exactly one dashboard, obtain the operator's out-of-band attestation of that
   exact UUID for that database. Zero dashboards need no attestation; more than
   one dashboard refuses with no bypass. Name, seed shape and previous Generic or
   Managed mode are never identity.
3. **Run the migration online once** (offline `--sql` renders only and performs no
   preflight or broker check). The migrate service command applies migrations
   and then reconciles the runtime role's release-catalog grants; the attested
   form runs that same sequence inside the service:
   ```bash
   # Empty database (no attestation needed, service default command):
   docker compose -p mkobi --env-file .env -f docker/docker-compose.yml --profile production \
     run --rm migrate

   # Exactly one retained disposable dashboard, operator-attested out of band:
   docker compose -p mkobi --env-file .env -f docker/docker-compose.yml --profile production \
     run --rm migrate sh -c \
     "alembic -x attested_dashboard_id=<exact-uuid> upgrade head && python -m mkobi.db.starter --reconcile-release-grants mkobi_app"
   ```
   The migration deletes only the attested dashboard id; global Filter/Layout and
   other global rows survive, and no backfill or Generic compatibility route
   exists. Every allowed path leaves zero dashboards after the cutover.
   Re-applying `docker/init-scripts/shared/app-role-grants.sql` or restoring the
   cluster-globals export is also idempotent: the guarded release block preserves
   `SELECT` and refuses runtime DML on the catalog.
4. **Deploy API and worker from the same revision** with no mixed-version window.
   Package apply binds the trusted release from the first dashboard INSERT; the
   retired `POST /dashboards/` creation path is no longer registered (the
   surviving collection path answers `405` for POST). Create dashboards only
   through package apply.
5. **Provision and smoke**: in development/test the `Demo` dashboard is provisioned
   by `ensure_demo_dashboard` through package apply and managed publication
   (re-runs are idempotent and preserve data); the legacy `test_media_dash` entry
   point only delegates to it. In production/staging Demo's registered scope
   refuses it, so the cutover leaves zero dashboards; smoke the empty release
   reference check, the package catalog/apply path, the retired collection POST
   refusal (`405`), and `.\Makefile.ps1 migration-check`.

If the database carries any legacy upload or managed batch row, Redis must be
reachable from the migrate service during step 3; otherwise the queue delivery
fence refuses. The residual is that an orphan RQ job with no corresponding
database row is not inspected.

### Database Role (Least-Privilege)

The application uses a dedicated database role (`mkobi_app`) with limited privileges instead of the superuser `postgres` role:

| Role | Purpose | Privileges |
| --- | --- | --- |
| `postgres` | Migrations and release reconciliation (DDL/DCL) | Superuser |
| `mkobi_app` | Runtime operations | `CONNECT`, `SELECT`, `INSERT`, `UPDATE`, `DELETE` on application tables; `SELECT` only on `dashboard_template_releases`; `USAGE` on sequences |

This follows the least-privilege principle: any SQL injection or application bug is limited to the `mkobi_app` role's permissions and cannot execute superuser operations. The `postgres` role is used only for migrations that require DDL and for the idempotent release-catalog grant reconciliation. The migrate service runs `alembic upgrade head && python -m mkobi.db.starter --reconcile-release-grants mkobi_app`, so fresh, upgraded, restored and already-migrated databases all give the runtime role `SELECT` and deny `INSERT`, `UPDATE`, `DELETE` and `TRUNCATE` on the release catalog before the application starts; startup fails closed if that reconciliation has not happened. The same guarded block appears after the broad grants in `docker/init-scripts/shared/app-role-grants.sql` and in `Makefile.ps1`'s `Export-ClusterGlobals`, and is a no-op before revision `000000000014` creates the table.

The role is created via an initialization SQL script mounted to `/docker-entrypoint-initdb.d/` in the PostgreSQL container. The application's `DATABASE__USER` and `DATABASE__PASSWORD` point to the `mkobi_app` role.

> **Behaviour change (CFG-103).** A deployment that omits `DATABASE__USER` now resolves the
> code default `DatabaseSettings.user` (`mkobi_app`, the least-privileged role). The shipped
> `settings/app.yaml` previously supplied `database.user: postgres`, which outranked that
> default; the override has been removed, so the fallback is least-privilege rather than
> superuser. An environment that relied on the old `postgres` fallback will begin connecting
> as `mkobi_app` and fail with an authentication error until it either sets `DATABASE__USER`
> explicitly or grants the `mkobi_app` role the credentials it is already expected to have.
> This is the intended direction. The shipped base Compose file pins `DATABASE__USER` per
> service (`app`/`rq-worker` as `mkobi_app`; `db`/`migrate` as `postgres`), so a Compose
> deployment is unaffected; only a bare/host run relying on the YAML fallback is.

> **Behaviour change (CFG-106).** The production and staging tiers now refuse
> `DATABASE__ADMIN_PASSWORD` at boot when it is an exact weak value (for example
> `postgres`), carries the `change_me` prefix, is empty, or is shorter than 8
> characters — the same predicate a sibling password field has always carried. A
> deployment that sets this field to such a value will refuse at boot after the upgrade.
> This is the intended direction: it is the **only** remediation in this programme that
> can make a currently accepted configuration refuse at startup. The shipped Compose
> files set no `DATABASE__ADMIN_*` key on the `app` service, so no shipped deployment is
> affected; only an operator who added the field is. To upgrade cleanly, set
> `DATABASE__ADMIN_PASSWORD` to a strong value of at least 8 characters.

The role definition and all of its grants live in **one referenced artefact**: `docker/init-scripts/shared/app-role-grants.sql`. The init script `docker/init-scripts/01-create-app-role.sh` only supplies the psql variables (`app_password`, `dbname`) and loads it, so the artefact is the single definition and the two cannot drift. The artefact is idempotent: it creates the role only when absent and re-applies credentials and grants on every run.

The schema-level privilege in that artefact is `USAGE` on schema `public`. The test-tier recreation path (`src/mkobi/db/starter.py::recreate_test_database`) grants `USAGE, CREATE` instead. **This difference is deliberate and per-tier**, not drift: the persistent database's migrations run as the `postgres` superuser, which owns every object, so the application role never needs `CREATE` there, while the ephemeral test tier builds its schema under conditions that allow it. The rationale is recorded in the artefact's header. Do not harmonise the two.

Roles are **cluster-global, not part of a database dump**. A `pg_dump` of `bidb` does not contain `mkobi_app`, and `pg_restore` of that dump will not recreate it. When restoring onto a fresh cluster, the role must be created and granted first — the backup workflow exports cluster globals separately (see `Makefile.ps1`'s `Export-ClusterGlobals`/`Invoke-Load-Globals`) and loads them after the restore's drop phase.

If a restore reports **failed grants** (`role "mkobi_app" does not exist`, or `GRANT ... TO mkobi_app` errors), the role was absent when the grants ran. The remedy is to load the referenced artefact against the restored database, then re-run the grants:

```bash
psql -v ON_ERROR_STOP=1 \
     -v app_password="$MKOBI_APP_PASSWORD" \
     -v dbname=bidb \
     --username "$POSTGRES_USER" --dbname bidb \
     --file docker/init-scripts/shared/app-role-grants.sql
```

Roles are never created by an Alembic migration: a per-database migration cannot describe a cluster-global object, and a role created by a migration would break the per-environment grant model. No `GRANT`, `REVOKE`, `CREATE ROLE` or `ALTER DEFAULT PRIVILEGES` appears under `alembic/`.

### PostgreSQL Locale Configuration

The PostgreSQL container uses the `builtin` locale provider with `C.UTF-8` collation:

```yaml
POSTGRES_INITDB_ARGS: "--locale-provider=builtin --locale=C.UTF-8"
```

The builtin provider gives an **immutable collation version** (fixed at `1`), eliminating collation mismatch errors that occur with the default `libc` provider when the Docker image's base OS changes. `C.UTF-8` supports both Latin and Cyrillic characters.

This is configured in both `docker/docker-compose.yml` and `docker/docker-compose.test.yml`.

### Volumes

| Volume | Container Path | Purpose | Backup | Retention | Budget |
|--------|---------------|---------|--------|-----------|--------|
| `postgres_data` (production) / `postgres19_data` (dev) | `/var/lib/postgresql` | Database persistence | Yes — `pg_dump` + cluster globals inside a verified recovery set, **daily** (`.\Makefile.ps1 backup --target production --offhost <mount>`; omit `--target` in development) | per `prune-backups` (7 days, newest verified set always kept) | bounded by the database, not the 50 GiB artefact budget |
| `app_data` | `/app/data` | Uploads, logs, temp files | No (scratch; see the note below) | temp files **24 h**; processing logs **90 days** | **50 GiB** artefact-and-log budget, **enforced at admission** alongside a configurable **4 GiB** free-space reserve (`UPLOAD__DATA_VOLUME_RESERVE_BYTES`); see [Artefact and log volume budget](#artefact-and-log-volume-budget) |
| `redis_data` | `/data` | Task queue + reconciler lease (production broker) | Yes — `BGSAVE` snapshot inside the same verified recovery set (`.\Makefile.ps1 backup --target production --offhost <mount>`) | per `prune-backups` (7 days, newest verified set always kept) | small; RQ registries and the lease marker |
| `redis8_data` | `/data` | Task queue + reconciler lease (dev broker, task 242) | No (dev scratch) | n/a | small; recreated on a dev reset |

`app_data` holds **two** classes with different lifecycles and **no** backup:
uploads are scratch — `process_csv` unlinks the accepted artefact once the job
reaches a terminal state, and a hard kill leaves it to the stale-age sweep
(`STALE_FILE_THRESHOLD_HOURS`, default 24 h) — so they are not a backup target.
Processing logs are retained 90 days. The production `postgres_data` and
`redis_data` volumes are the durability targets; the [Backup and Restore](#backup-and-restore)
section below describes the paired artefacts and the rehearsed restore.

#### Multipart spool and request-body temp files

The `app` service runs with `read_only: true`. Its only writable paths are the
`app_data` volume at `/app/data` and a bounded tmpfs at
`/run/mkobi-upload-spool`, which the base file also exports as `TMPDIR`.
Starlette spills a multipart part that outgrows its in-memory threshold to a
temp file, and that file must not land on the artefact volume: an abandoned
body would then compete with the 50 GiB artefact-and-log budget. The mount is
256 MiB (`size=${SPOOL_TMPFS_SIZE_BYTES:-268435456}`), owned by the app
uid/gid (`uid=100,gid=101,mode=0700`, plus `noexec,nosuid,nodev`) and is a
**distinct path** from `UPLOAD__TEMP_DIR` (`/app/data/tmp_uploads`); a tmpfs
mounted over that path would mask the volume.

The **mount size and the declared capacity are separate settings.**
`SPOOL_TMPFS_SIZE_BYTES` sizes the physical tmpfs (256 MiB default);
`UPLOAD__SPOOL_CAPACITY_BYTES` is the ceiling the application declares for the
spool it grades at startup and does **not** resize the base mount. The B07
overlay sets the declared capacity to 50 GiB (`53687091200`) because it spools
on the disk-backed `app_data` volume instead (see
[B07 managed-import profile](#b07-managed-import-profile)); it declares no tmpfs
of its own, so the inherited base mount keeps its 256 MiB size and exporting the
B07 value does not grow it.

`UPLOAD__SPOOL_DIR` names the same path so the application can check the
declared envelope at startup: `UPLOAD__SPOOL_CAPACITY_BYTES` must cover
`UPLOAD__SPOOL_PARSER_SLOTS` (default `2`) parts at `UPLOAD__MAX_FILE_SIZE_MB`
plus 1 MiB of multipart framing per slot — 202 MiB for the shipped 100 MiB
per-file ceiling, inside the 256 MiB mount. For a spool that *is* the base
tmpfs, raise `SPOOL_TMPFS_SIZE_BYTES` and `UPLOAD__SPOOL_CAPACITY_BYTES`
together; raising `UPLOAD__MAX_FILE_SIZE_MB` alone fails
startup with a message naming the required byte count. The spool is unset
outside the app (the migrator, the worker and the test harness never parse a
multipart body), and an unset spool is valid.

tmpfs pages are charged to the container's memory cgroup, so the 256 MiB spool
is part of the app's declared 1 GiB limit, not extra headroom: a filled spool
leaves roughly 768 MiB for the process. Sizing that limit is a separate capacity
decision; the spool's own ceiling is what keeps the worst case bounded.

**Parser slots are enforced; the per-body byte ceiling is not.** The managed
ingestion-batch member upload route takes one of
`UPLOAD__SPOOL_PARSER_SLOTS` (default `2`) parser slots before
the body is read and refuses the extra concurrent admission with the retryable
`UPLOAD_STORAGE_UNAVAILABLE` problem (HTTP 503 with `Retry-After`), so the mount
is never asked to spool more parts at once than the startup check proved
sufficient. The legacy upload route was retired. The streamed pre-parse ceiling for a *single* request belongs to plan
10 and is not implemented here: nginx accepts up to `512m` at the edge, so one
oversized stream can still fail mid-request with `ENOSPC` rather than an early
`413`.

### Development broker: Redis 8.2

The **development** broker (`redis`, selected by
`docker/docker-compose.override.yml`) and the isolated test broker (`test-redis`)
use Redis 8.2. The base `docker/docker-compose.yml` is the production deployment
file and keeps `redis:7.4-alpine@sha256:858f009f…` on `redis_data`; the 8.2 pin
lives only in the dev override and the standalone test compose.

- `redis:8.2-alpine@sha256:7bf99e749e708a74bdd2834487531700d2a5d60c0898bcafcdee48a5e7ad5571`
- Index digest measured **2026-12-05** with
  `docker buildx imagetools inspect redis:8.2-alpine --format '{{.Manifest.Digest}}'`;
  the amd64 manifest is
  `sha256:eb6bc52cd87093a2f3bf5eeb612db2b68852a81cb5cdb6a8d01afb23212e87a9`
  and the image reports **`REDIS_VERSION=8.2.12`**.

**Why 8.2.** This is a **deliberate Extended-line pin**, not the newest Redis:
8.2 is GA and Extended (EOL **2030-09-01**), while 8.4/8.6/8.8/8.10/8.12 are
Standard lines and 8.0 is already EOL. The tag is retained for human
readability; the digest is the build input.

**Endpoint.** The dev API is published at `http://localhost:8010` (`/health`
performs a database round-trip); the broker itself is reachable only inside the
Compose network at `redis:6379` and publishes no host port. The test broker
publishes `${TEST_REDIS_HOST_PORT:-6381}` (the test stack is reached from the
host as `localhost:6381`).

**Persistence and authentication (observed on the candidate).** The `redis`
service starts from the generated per-stack server config
(`docker/secrets/redis.conf`, mounted read-only at
`/usr/local/etc/redis/redis.conf`), which supplies `dir /data` and
`requirepass`; the raw password is mounted separately for every consumer. With
no other command arguments, the remaining image defaults apply to the dev
`redis8_data` volume mounted at `/data` (`test_redis_data` and `test-redis.conf`
for the test stack). The dev override replaces the base volume list with `volumes: !override`,
so the old `redis_data` is never reused for the 8.2 dev broker. Observed on 8.2.12:
`save 3600 1 300 100 60 10000`, `appendonly no`, `appendfsync everysec`,
`dir /data`, `dbfilename dump.rdb`, `maxmemory 0`,
`maxmemory-policy noeviction`, `stop-writes-on-bgsave-error yes`. A `BGSAVE`
wrote `/data/dump.rdb`; a container restart reloaded it and a marker key
survived. The image also loads the bundled modules (`search` 80213, `bf`
80216, `timeseries` 80214, `ReJSON` 80209, `vectorset` 1).

**License (distribution note only).** Redis Open Source 8 and later is
**tri-licensed** under RSALv2, SSPLv1 or AGPLv3 (7.4.x–7.8.x is dual
RSALv2/SSPLv1; ≤7.2 is BSD-3-Clause). The official image advertises no license
label and bundles no license file; the deployer selects the option, and AGPLv3
is the only OSI-approved option. The choice is a product/compliance decision
and is not made by this task.

**Rollback on an empty broker.** The prior broker is
`redis:7.4-alpine@sha256:858f009f9709ce576febc734aa78b8f6d624b82571f9ddb6bda4377c833b3499`
(7.4.11), which the **base** file already pins for production. To roll the
**dev** broker back, remove the `redis` block from
`docker/docker-compose.override.yml` (restoring the base 7.4 selection) on an
empty broker, stop `app`, `rq-worker` and `redis`, remove the `redis` container
and **only** the dev `redis8_data` volume, then `up -d redis`, wait for healthy,
and `up -d app rq-worker`. Verify `INFO server` reports 7.4.11 and `/health` is
green before using the queue. The test stack returns by restoring the 7.4 pin in
`docker/docker-compose.test.yml` on its own fresh volume. Existing dev queues,
snapshots and volumes are outside the switch's scope.

**Production is unchanged.** `docker compose -f docker/docker-compose.yml
--profile production` resolves `redis:7.4-alpine@sha256:858f009f…` on
`redis_data`; that is the production/current broker selection.

**Provision the credential before `up`.** Redis authentication is wired through
the local stack: the server reads `requirepass` from the generated config and the
app, worker, migration jobs and test migration job read the same secret through
`REDIS__PASSWORD_FILE`, as do the backup/restore helpers. The generated files (`docker/secrets/redis_password`,
`docker/secrets/redis.conf`, and the `test_` variants) must exist **before** a
raw `docker compose ... up`; `.\Makefile.ps1` generates them on start, and a
missing secret file makes the affected path fail closed — Redis rejects the
unauthenticated command — rather than run unauthenticated.

**Shipped: one issuer process per container.** The production image's `CMD`
(`docker/Dockerfile`) starts `uvicorn` with `--host` and `--port` only, with no
`--workers` fan-out, so a deployed container is single-issuer by construction.
That is current fact, not a pending release. Issuer locality nonetheless stays a
**hard deployment gate, not a runtime setting**: delegated credential issuance
must not be enabled in a deployment that runs more than one API issuer process —
additional Uvicorn workers, replicas, or a second contending container — because
a handle minted by one process is unreadable by another.

**Pending release work (not delivered here).** The coordinated **production**
Redis credential cutover (plan 15 step 3) and the multi-issuer design that would
lift the gate remain pending. The legacy credential `GET` route is no longer
part of that backlog: it was retired together with its OpenAPI entry and its
compatibility test (task 287), leaving the POST with the handle in the request
body as the only retrieval path. Do not read this page as evidence that the
cutover and the multi-issuer design have shipped.

### Development database: PostgreSQL 19

The dev database is PostgreSQL 19 on a dedicated fresh volume. The base
`docker/docker-compose.yml` is the production deployment file and **keeps
PostgreSQL 18 on `postgres_data`**; the dev selection lives only in
`docker/docker-compose.override.yml` (production runs the base file with
`--profile production` and never applies the override).

- **Image:** `postgres:19-bookworm@sha256:f8b826440669ad283328d2ac8326682539eddd91867904ad5abf4ec19269d241`
  — index digest measured **2026-12-05**; amd64 manifest
  `sha256:c5cd2e9e92b375f6d9742e496e2755579681c00921081cd701cf74e82e8d67ac`;
  the image reports `PG_VERSION=19.0-2.pgdg12+1` and server `19.0`.
- **Driver:** `asyncpg 0.32.0` is the first release that advertises PostgreSQL
  support *"9.5 to 19"* (0.31.0 states *"9.5 to 18"*). It was qualified against
  the PG 18 cluster first, then against 19.
- **Production-parity evidence:** the `ci-postgresql18-parity` job runs the
  Alembic chain and a bounded asyncpg smoke against the **production** digest
  (`postgres:18-bookworm@sha256:3725f4e2…`) with `max_connections=100` and
  `superuser_reserved_connections=3`, on a disposable tmpfs cluster. The primary
  suite still runs on PostgreSQL 19. The lane changes no pin: `asyncpg` stays at
  the `uv.lock` resolution, and changing the driver or image pin remains gated on
  plan 09's scoped smoke. See [Testing → PostgreSQL 18 production-parity
  lane](../06-backend/testing.md#postgresql-18-production-parity-lane).
- **Volume (F1 guard):** the dev `db` mounts **`postgres19_data`**
  (`mkobi_postgres19_data`) at `/var/lib/postgresql`; PostgreSQL 19 stores its
  cluster at the version-scoped `/var/lib/postgresql/19/docker`. Reusing the old
  PG 18 `postgres_data` would silently initialise an empty 19 cluster beside the
  18 data (and a pin rollback would resurrect the old one), so the override
  replaces the volume list with Compose's `!override`. The isolated test stack
  uses `test_postgres19_data` on the same image.
- **Endpoint:** the dev API is `http://localhost:8010` (`/health` performs a
  database round-trip); PostgreSQL is published on
  `127.0.0.1:${DEV_DB_HOST_PORT:-15432}` and reached inside Compose as
  `db:5432`. The test database publishes `${TEST_DB_HOST_PORT:-15434}`.
- **Bootstrap:** the init scripts create the least-privilege `mkobi_app` role;
  the `migrate` service runs `alembic upgrade head` from an empty cluster to
  `000000000008` (the current single head; `000000000004` stays reserved);
  `migration-check` reports no drift.
- **Cleanup status:** the owner-authorised `fullclean` of `mkobi` and
  `mkobi-test` was executed. The old PG 18 containers and the
  `mkobi_postgres_data` / `mkobi-test_test_postgres_data` volumes are gone; the
  populated Theiss dashboard fixture was destroyed by design.
  `mkobi_app_data` was retained because an unrelated `oc-probe` container still
  holds it (out of scope). The Theiss **source** inventory is on the host at
  `data/tmp_uploads/theiss/data/` (35 gzip files) and survives the reset.
- **Rollback:** the prior configuration is a *version rollback for a fresh
  cluster*: remove the `db` block from `docker/docker-compose.override.yml`
  (restoring `postgres:18-bookworm@sha256:3725f4e2…` and `postgres_data`), stop
  and recreate `db` on a fresh `postgres_data` volume, then `up` the stack. The
  old data is not recoverable (destroyed by design); the application images
  (asyncpg 0.32) support both majors.

### Backup and Restore

#### The recovery set

A backup run produces **one recovery set**: a directory named `bidb-<stamp>`
holding every artefact a restore needs plus the manifest that proves the set is
complete.

| File in `bidb-<stamp>/` | Content |
|---|---|
| `bidb-<stamp>.dump` | Custom-format `pg_dump` of the `bidb` database |
| `bidb-<stamp>.globals.sql` | Cluster globals (the `mkobi_app` role and its grants); separate because roles are cluster-global |
| `bidb-<stamp>.redis.rdb` | Consistent Redis snapshot (`BGSAVE`) carrying the RQ registries and the reconciler lease |
| `manifest.json` | Schema version, run stamp, producing target, and one `sha256` + byte count per artefact |
| `COMPLETE` | Completion marker written only after the destination checksums verify |

The manifest is the authority for the set: it is schema version `1` and lists all
three artefacts with a checksum and length. A set with a missing artefact, a
missing manifest entry, a checksum mismatch or a missing `COMPLETE` marker is
**not** a verified set, and restore, prune and the RPO age check refuse to treat
it as one.

**Publish is atomic.** The run stages the set in a private temporary directory,
writes the manifest, transfers the files to `<destination>/.incoming/bidb-<stamp>/`,
re-verifies every checksum at the destination, writes `COMPLETE` last, and then
renames the incoming directory to `bidb-<stamp>` on the same filesystem. A
partial or failed run leaves no visible `bidb-<stamp>` directory and exits
non-zero, so a scheduler or alert receiver can act on it. The last good set is
never modified by a failed run.

**Run one production backup at a time.** The command deliberately takes **no
cross-host lock**: a lock owned by one host cannot exclude a run started from
another, and a stale lock file would block every later run. Serialisation is an
operational rule for the scheduler, not a repository guarantee. Two overlapping
runs against the same destination can collide on the shared
`.incoming/bidb-<stamp>/` staging path when their run stamps (second precision)
coincide, and `Publish-BackupSet` clears that path before transferring. The
serial requirement is inexpensive because a partial run is safe: every artefact
is produced in a private temporary directory and only a fully checked, renamed
directory becomes a visible set, so an interrupted or failed run can never be
mistaken for a good one.

#### Destination: local in development, off-host in production

The backup family (`backup`, `restore`, `restore-redis`, `prune-backups`,
`backup-age-check`) defaults to the development stack: the root `.env`,
`docker/docker-compose.yml` plus `docker/docker-compose.override.yml`, project
`mkobi`, and the local `./backups/` store. That keeps the existing developer
invocation unchanged; development still produces a verified set with a manifest.

A **production** backup must publish to an ops-provisioned, encrypted, off-host
filesystem: the destination root is supplied explicitly with `--offhost <mount>`
or `MKOBI_BACKUP_OFFHOST_ROOT`. There is **no local fallback**: if the mount is
absent or not a directory, the run fails before it touches Compose. The mount must
be a distinct failure domain from the host that serves the database; that
property is an operator input, not something the command can verify.

```powershell
# Development: local ./backups/, verified set
.\Makefile.ps1 backup

# Production: publish to the mounted off-host root (required)
.\Makefile.ps1 backup --target production --offhost /mnt/mkobi-backups

# Restore and Redis restore consume a verified set (directory or a file inside it)
.\Makefile.ps1 restore backups/bidb-<stamp>/bidb-<stamp>.dump --target production
.\Makefile.ps1 restore-redis yes backups/bidb-<stamp> --target production

# Prune verified sets only; the newest known-good set is always kept
.\Makefile.ps1 prune-backups --target production --offhost /mnt/mkobi-backups
```

The production target uses the base `docker/docker-compose.yml` under the
`production` profile (never the development override) and the private,
git-ignored `docker/.env.production` created from
`docker/.env.production.example`. Its pre-flight requires only the five base
variables (`DATABASE__PASSWORD`, `MKOBI_APP_PASSWORD`, `JWT__SECRET_KEY`,
`ADMIN_USERNAME`, `ADMIN_PASSWORD`); the development-only
`DATABASE__ADMIN_PASSWORD` is not required, and no root `.env` is needed.

Restore and `restore-redis` verify the set against its manifest before using any
artefact. An unverified or legacy flat artefact is refused; run a new `backup` to
produce a verified set. Cross-tier restore order is **Redis first, then the
database**: the reconciler lease and the RQ queue live in Redis, so restoring the
database against a stale store is the worse failure. The Redis restore refuses
while `redis` runs, because an RDB is loaded only at startup.

#### Prune policy

`prune-backups` deletes **only verified sets** whose run stamp is older than the
retention window (7 days). It always keeps the most recent known-good set even
when that set is older than the window, so a broken schedule cannot empty the
store. A directory that is not a verified set is reported and left in place for
an operator to inspect; the command never guesses that an unverified directory is
safe to delete.

#### RPO coverage and the age check

The recovery-point objective is **24 hours** and the recovery-time objective is
**4 hours** (`DP-10-13`). Coverage is bounded by what the set actually contains:

- Covered: the persisted `bidb` database at dump time, the cluster roles and
  grants, and the Redis snapshot (RQ registries and the reconciler lease).
- Not covered: artefacts on `app_data` (uploads are scratch with a 24-hour stale
  sweep and are not a backup target), processing logs, and any side effect of an
  RQ job that was still executing. The DB dump and the Redis snapshot are taken
  sequentially within one run, not as a distributed transaction, so state written
  between them is at the set's boundary rather than inside one atomic snapshot.

`backup-age-check` inspects the newest **complete, verified** set in the resolved
destination and compares its run stamp against the 24-hour objective:

```powershell
.\Makefile.ps1 backup-age-check --target production --offhost /mnt/mkobi-backups
.\Makefile.ps1 backup-age-check --offhost C:\temp\backups --max-age-hours 24
```

It prints a stable `RPO_CHECK=OK|STALE` line and exits `0` when the newest
verified set is fresh, or non-zero when the set is missing or older than the
limit. That non-zero status is the signal the operator's alert receiver wires
to. The check reads only the filesystem, so CI can point it at a temporary
directory and exercise both the fresh and stale cases without a real mount.

#### Rehearsal

`rehearse-restore` is deliberately **not** targetable: it always sources from the
hermetic test stack and refuses `--target production`, so a rehearsal never reads
or writes the served production database. It is the acceptance gate for the
restore path and should be run after any change to the recovery code and before
the unattended production schedule is enabled.

`.\Makefile.ps1 rehearse-restore yes [set-directory|file.dump]` verifies and
restores a published set into a uniquely-named scratch database on the test
cluster, reads `alembic_version` **from the restored database**, and drops the
scratch database on every exit path. With no argument it sources a fresh dump and
its paired globals from the test cluster into a private temporary directory, so a
fresh rehearsal never deposits an unverified artefact in the store. It never reads
or writes the dev database `bidb` and never restores into a `bidb_test*` database.
RPO is not exercised by the rehearsal (it is a policy, not a mechanism); RTO's
restore path is.

#### Schedule, rollback and the activation gate

The intended production cadence is a **daily** unattended `backup` into the
off-host root plus a more frequent `backup-age-check` that alerts on failure or
staleness. **This repository ships the commands, not the installed job.** The
unattended backup is **operator-gated** and is not claimed active until all of the
following exist:

1. **Mount** — the encrypted off-host filesystem is provisioned at a fixed path,
   is outside the serving host's failure domain, and is mounted before the job
   runs.
2. **Service identity** — a restricted account owns the scheduled task and has
   read access to the compose files and `docker/.env.production` and write access
   to the mount, and nothing broader.
3. **Alert receiver** — a monitor runs `backup-age-check` and wires its non-zero
   status (and a failed `backup` exit) to the on-call alert path. Until it does,
   a stale set produces no notification.
4. **Host scheduler** — the deployment host installs the daily job in its own
   scheduler (Windows Task Scheduler or cron) and records the invocation. The
   scheduler is a host concern; the Makefile target is the unit it calls.

Run a successful recovery rehearsal from the off-host set before enabling
the schedule. **Rollback** does not restore configuration from Git: recover the
private env file `docker/.env.production` from the operator's trusted copy, stop
the stack, restore Redis from the verified set first and the database second
(`.\Makefile.ps1 restore-redis` then `.\Makefile.ps1 restore`), then start the
stack and confirm the restored `alembic_version` before re-enabling traffic.

### Artefact and log volume budget

The `app_data` artefact-and-log volume carries a **50 GiB** operating budget, and
it is now **enforced at upload admission** (`DP-10-7-v2`). Admission evaluates
`counter + R * C_attempt + L + required <= B` inside the existing cross-process
volume lock, in addition to the configurable staging reserve
(`UPLOAD__DATA_VOLUME_RESERVE_BYTES`, default **4 GiB**; `0` disables the
reserve) and the aggregate budget (`UPLOAD__DATA_VOLUME_BUDGET_BYTES`, default
**53 687 091 200** = 50 GiB; `0` disables it and is accepted only outside a guarded
tier). Retention is **temporary files 24 hours** and **processing logs 90 days**
(the `logs_retention_days` setting, purged at startup). The figure is ruled
(`DP-10-7` / `DP-11-H`, Product Owner, 2026-10-03); the enforcement is
`DP-10-7-v2`. The derivation, published beside it:

- **The optional rotating file-log family (0 MB by default).** This term is
  distinct from the 90-day `processing_logs` rows, which live on
  `postgres_data` and are bounded by `LOGS_RETENTION_DAYS` (purged at startup).
  A rotating **file** handler is installed only when an operator explicitly
  enables a path; no compose service projects `LOGGING__LOG_FILE`, so the
  **default deployment installs zero rotating file handlers** and this
  `app_data` term is **0 MB**. When enabled, each process owns one handler whose
  family ceiling is `LOGGING__FILE_MAX_BYTES * (LOGGING__FILE_BACKUP_COUNT + 1)`
  — 60 MiB at the defaults plus at most one in-flight record. That family is
  **reserved** as `L` in the aggregate budget and is defined for one writer per
  path; two processes on one file exceed it by up to one family and are a
  deployment error, not a supported shape.
- **Upload scratch (24-hour retention).** Uploads are admitted at up to
  `UPLOAD__MAX_FILE_SIZE_MB` (100 MiB default) and removed at a terminal job
  state or by the 24-hour stale sweep; the live set is bounded by the 24-hour
  horizon times the observed accept rate, and the aggregate budget caps the sum.
- **Loader expansion.** A `.csv.gz` that passes the compressed-size check
  expands **5.14× in frame memory** and **14.6–15.2× in peak RSS** relative to
  its on-disk (compressed) size (measured; see
  `docs/06-backend/architecture.md`), but that is **residency**, not
  `app_data` bytes — the compressed artefact is what sits on the volume until
  the job terminalises it. The expansion bounds the worker's 512 MiB ceiling,
  not the disk budget.
- **Headroom.** The 50 GiB figure remains a conservative operating budget with
  headroom above the retained terms as configured today; the derived per-batch
  ceiling (`512 MiB originals + 3 × 128 MiB generations = 896 MiB`) clears it 57×.

**Volume sizing is `B + reserve + spool`.** The 50 GiB is the *retained* term:
size the volume above `50 GiB + 4 GiB + 202 MiB (~54.2 GiB)`. The parser spool
is 256 MiB of tmpfs in the base topology; under the B07 overlay it spools onto
`app_data` instead and is covered by the reserve, not the budget. Container
stdout is bounded separately by the compose `logging:` block (`local` driver,
10 MiB × 3 files per service); nginx's own tmpfs mounts (`/tmp`,
`/var/cache/nginx`, `/var/run`) are an **external bound** owned by the kernel and
the container cgroup and are deliberately not resized here.

**Two separate statements must not be conflated.** (1) The 50 GiB artefact-and-log
budget **is** summed and enforced at admission as
`counter + R * C_attempt + L + required <= B`, with the counter shared under the
volume lock and corrected by a bounded walk; a declaration-only budget is rejected
(`DP-10-7-v2`). (2) *Admission against free space* **is** enforced: the same guard
probes the staging volume and refuses any managed member or worker intermediate that would consume the `UPLOAD__DATA_VOLUME_RESERVE_BYTES` reserve
(default `4294967296` bytes, i.e. 4 GiB; `0` disables it), under the cross-process
lock, with the retryable `503` `UPLOAD_STORAGE_UNAVAILABLE` problem and a finite
`Retry-After`. The check runs at **route admission** — after FastAPI/Starlette has
parsed and spooled the multipart body to `TMPDIR`, and before the accepted file is
admitted into the upload directory — so it is an application admission floor, not
a guard on the body spool. The residue on a killed preparation is
`total_retained <= B + W * C_attempt` with `W <= 1` in the shipped single-worker
topology, closed at the next complete walk. The reserve *value* and the final
volume sizing remain plan 10's (`C06-04`); the final production reserve is gated on
plan 06 (artifact ceiling) and plan 11 (measured amplification).

**Upgrade note.** `UPLOAD__DATA_VOLUME_BUDGET_BYTES` is positive by default, so the
aggregate guard becomes **enforced** on the day this release lands. A volume already
retaining more than `B`, or holding only <24 h artefacts that the eligible-only rule
forbids evicting, will start refusing uploads. There is **no supported disable switch**
in production or staging (`0` is refused by the guarded-tier validator); the only
mitigation is raising `B` and recreating **both** `app` and `rq-worker` (the compose
pair carries the same key and default).

**Cold-start note.** The baseline walk runs in `lifespan` before readiness, outside the
volume lock after a locked baseline read, with a 60 s ceiling and a derived entry budget
(≈1.4 M entries at the defaults, ≈2.8 M under B07). It is fail-open and cannot abort
startup, but a cold large tree can delay readiness by up to the ceiling; G-361 measures
the real latency on a disposable stack.

### Package artefact (installed release gate)

The Theiss dashboard definition is a packaged resource under
`src/mkobi/dashboard_packages/theiss/` (`manifest.json` version `2.0.0` with the
`entity_scope_v2` capability, plus `charts.json`, `filters.json`, `layout.json`,
`processing.json`, `metrics.json`). Its processor is `theiss_v1` at
`processor_version` `2`: a blank declared numeric cell is stored as `null` (a
missing observation) rather than rejected, while a supplied `0` stays a real
observation. Version `1` of the same processor still rejects a blank declared
numeric cell. It is loaded from the installed package with
no checkout on the import path, so a distribution built with `pip wheel` or
`uv build` must actually contain those files.

**Upgrading across the processor version is data-invalidating.** The
`data_contract_fingerprint` folds the processor version, so moving
`processor_version` between `1` and `2` — in either direction, including a
rollback — makes the retained aggregates incompatible with the activated
definition even when the resource `version` does not change. On a bound
dashboard the apply is **refused with `422`** unless it is sent with
`acknowledge_data_invalidation: true`; an acknowledged apply increments
`reset_epoch` and sets the data state to `reupload_required`; and a managed read
issued before the data is re-imported returns `409 DASHBOARD_PACKAGE_DATA_INCOMPATIBLE`.
Recovery is the documented reset and re-import: `DELETE /api/v1/dashboards/{id}/data`,
then a fresh managed ingestion batch. The full operator sequence, including
preview, is in
[Managed Dashboard Query API → Operational consequence of a data-invalidating upgrade](../02-dashboards/dashboards-managed-query-api.md#operational-consequence-of-a-data-invalidating-upgrade).
The processor version is one instance of the rule: **any** definition change that
moves `data_contract_fingerprint` — for example the stored-grain `source_channel`
drop of [ADR-008](../90-adr/adr-008-theiss-row-reduction-grain-and-collapse.md) —
invalidates retained data in exactly the same way. Plan a re-import window for any
release that changes `data_contract_fingerprint`, of which `processor_version` is
the most common cause.

**It does.** At the time of measurement, `uv build --offline --wheel` produced
`mkobi-1.0.8-py3-none-any.whl` with 154 members, including the runtime entry
points `mkobi/app.py`, `mkobi/main.py` and
`mkobi/workers/ingestion_batch_worker.py`, the Theiss processor
`mkobi/dashboard_packages/theiss/preprocessing.py`, and all six Theiss JSON
resources. The member count is an **observation, not a contract** — it depends
on the tree at the time of measurement and may drift. The release verifier
asserts package and resource **membership** (the runtime entry points, the
processor and every declared resource), not member counts. Until the packaging
finder was corrected the wheel was a 3.9 KB metadata-only artefact; the cause,
the fix and the observed result are recorded once in
[Testing → Closed defect — the built wheel ships the package](../06-backend/testing.md#closed-defect--the-built-wheel-ships-the-package);
this section records the deployment consequence and the gate that keeps it true.

- **Runtime path unchanged.** The dev, test, and production images install the
  project **editable** from `src/` (`uv sync --frozen`), not from a built wheel,
  so the application and the packaged resource resolve from the source tree. That
  editable build remains the documented image behaviour and is not replaced by a
  wheel install.
- **Installed release gate.** Any path that consumes a built artefact — an
  installed wheel, a `pip install` of a release, or the installed-release
  acceptance check `tests/dashboard_packages/theiss_installed_release_check.py` —
  depends on the wheel carrying the package. The harness builds the wheel from a
  copy of the candidate, installs it into a fresh virtual environment outside the
  checkout, and proves the loader, the processor and every declared resource
  resolve from the installed distribution. Missing runtime prerequisites surface
  as a failed stage, never as a silent pass. Run it before publishing a release:

  ```powershell
  .\Makefile.ps1 test-select tests/dashboard_packages/test_theiss_installed_release_check.py -q
  ```

  A successful run is the installed-wheel evidence `G-INSTALLED` requires.
- **API and worker role parity.** The isolated-wheel stages prove the artefact
  carries its resources; they cannot prove the deployed API and worker images run
  the same candidate. That is a separate invocation of the same harness:
  `collect_role_evidence` runs one sanitised, `--network none`, no-checkout-mount
  probe inside each candidate image and reports the artefact identity, package and
  processor identity, declared and observed queue, Alembic head and a disposable
  staging-root handshake — never a credential or a source path.
  `compare_role_reports` then rejects a source-shadowed role and a disagreeing
  artefact, processor, queue, migration head or staging handshake. The live
  image run is operator-owned; the harness ships the ready commands and the
  parity logic unit-tested on synthetic reports.
- **Do not "fix" it by changing the image.** The artefact contract belongs in
  `pyproject.toml` (namespace discovery) and in the wheel membership tests, not in
  an image build step.

### Configuration Verification (Read-Only)

Before and after a deployment, `.ai/tools/verify_deployment_config.py` verifies
configuration across four layers and never writes to one. Precede each command
with `uv run --no-sync python`:

- `... local` — are the selected inputs valid, is the schema target current, does
  the delivery grace cover the statement timeout?
- `... rendered` — do base, base+dev and base+production project the same
  API/worker policy? A render is **not** deployed proof.
- `... guarded` — do production and staging resolve the real settings projection
  and does the application factory accept a sanitized strong configuration while
  refusing empty origins and weak credentials? It needs libmagic and reports `2`,
  never a pass, when it is absent.
- `... runtime -Project <owned> -AppReplicas <n> -WorkerReplicas <n>` — does the
  running topology's full connection budget (steady pools plus overflow, work
  horses, starter and migration connections, operator headroom) fit the store's
  `max_connections` minus `superuser_reserved_connections`? Both server settings
  are read from the container unless `-ReservedConnections` overrides the read.

Exit codes are the shared contract: `0` clean, `1` finding, `2` unavailable
(never clean, including a skipped runtime lane), `3` usage. `runtime` runs on the
host only, refuses the shared `mkobi`/`mkobi-test` projects and is never run in
the `tools` container, which has no Docker socket. The guarded lane constructs
synthetic settings in isolated subprocesses and records only each decision; no
credential or resolved value appears. `local`/`rendered` compare only
`MANAGED_BATCH__*`, `DATA__*` and the six `DATABASE__` connection controls, so no
secret and no RAM-ratio capacity appears. See
[Import Capacity and Container Resources](../11-guides/docker-capacity.md#verify-configuration-across-deployment-layers-read-only).

Configuration and client-contract drift use a separate read-only lane, `.\Makefile.ps1 config-check`
(`--offline` on the host, `--contracts` in the pinned image, `--guarded` for the
settings-resolution matrix); see [Configuration](../06-backend/configuration.md#configuration-and-contract-checks).

### Capacity Register

One place that carries the deployment's capacity figures and where each is
sourced. Every entry names its source; ceilings are **referenced** from Backend
Architecture rather than restated, so the register cannot drift from them.

| Figure | Value | Source |
| --- | --- | --- |
| Connection budget | `max_connections=100` with `superuser_reserved_connections=3` declared on `db`; shipped 1 app + 1 worker topology requires **72** and leaves **25** spare of **97** application capacity | **By reference** — [Connection-Pool Budget](../06-backend/architecture.md#connection-pool-budget) (owns the engine census) and [Store Connection Ceiling](../06-backend/architecture.md#store-connection-ceiling-prf-9) (owns the declared ceiling). Enforced by `.ai/tools/verify_deployment_config.py` |
| Loader ceiling (memory) | `.csv.gz` peak ~192–195 MB at 400,000 × 6; worker ceiling 512 MiB | [Loader Memory Ceiling](../06-backend/architecture.md#loader-memory-ceiling-and-csvgz-expansion-prf-8) (`PRF-8`) |
| Worker ceiling | one replica, 512 MiB / 0.5 CPU; no job timeout / result TTL / burst; throughput unbounded | [Worker Topology](../06-backend/architecture.md#worker-topology-and-throughput-ceiling-prf-7) (`PRF-7`) |
| Artefact-and-log budget | **50 GiB** operating budget, **enforced at admission** together with a configurable **4 GiB** free-space reserve; retention temp files **24 h**, processing logs **90 days** (purged at startup) | [Artefact and log volume budget](#artefact-and-log-volume-budget) above (`PRF-11` derivation beside it) |
| Application staging reserve | `UPLOAD__DATA_VOLUME_RESERVE_BYTES`, default `4294967296` (4 GiB); `0` disables. A positive value refuses any write that would consume it with `503` `UPLOAD_STORAGE_UNAVAILABLE` + finite `Retry-After` | Refusal owned by plan 06 (`ART-204`); value and volume sizing owned by plan 10's volume budget |
| Managed intermediates | Bounded by the frozen `MAX_INTERMEDIATE_BYTES` per admitted batch, preflighted against the same reserve before preparation | Bound snapshotted per batch ([Import capacity](#b07-managed-import-profile)); refusal owned by plan 06, sizing by plan 10 |
| Parser spool | a **256 MiB** tmpfs (`SPOOL_TMPFS_SIZE_BYTES`, default `268435456`) verified at startup against `spool_parser_slots × (max_file_size_mb + framing)`; the B07 overlay spools onto `app_data` instead | `docker/docker-compose.yml`, `UploadSettings.validate_spool_capacity` |
| Database durability | RPO **24 h** / RTO **4 h**, daily verified off-host set; rehearsed restore is the gate and `backup-age-check` alarms on staleness | [Backup and Restore](#backup-and-restore) above |

**Per-tier memory and CPU limits** (`deploy.resources`, from
`docker/docker-compose.yml`):

| Service | Memory limit | CPU limit | Memory reservation |
| --- | --- | --- | --- |
| `db` | 1 GiB | 1.0 | 512 MiB |
| `app` | 1 GiB | 1.0 | 512 MiB |
| `rq-worker` | 512 MiB | 0.5 | 256 MiB |
| `redis` | 256 MiB | 0.5 | 128 MiB |
| `queue-metrics` | 128 MiB | 0.25 | 64 MiB |
| `nginx` | 128 MiB | — | 64 MiB |

`migrate` declares no `deploy.resources` limits (it is a one-shot job). The
`db` service's 1 GiB / 1.0 CPU limit is stated here because it is the service
holding the largest index and is named by no other document.

#### Measured operating envelope (first-stage reference)

The initial hosted first-stage reference is published in
[`qualification-first-stage.reference.json`](../../tests/dashboard_packages/fixtures/qualification-first-stage.reference.json)
(`reference_status: completed`, `measured_reference.capacity_claim: none`). It is a
single-run initial reference on a bounded synthetic fixture — never a capacity
claim, SLA, speedup or comparison baseline.

**Hosted evidence.** GitHub Actions workflow `performance-qualification`, run
[`50674529338` attempt 2](https://github.com/manicko/mkobi/actions/runs/50674529338),
at revision `20d87c24c1514b983c980ddde2b84096f77176e6`, is the only source of
measured values. The run concluded `success`; `result.json` reports
`status: passed`, exit `0`, empty failures/blockers and cleanup passed, with all
five cells passing exact-oracle and cleanup checks. The sanitized artifact
`performance-qualification-first-stage-50674529338-2` (id `17411017977`, API
digest `sha256:8a82df1989231e35715d07dd993efc1047f00a4d3e12862c379e60b49dcaebf7`,
36,629 bytes, 7-day expiry) carries `dispatch.json` SHA-256
`0ab40d9e9da2e4ff8d1746c09a6b6e291f3d82747c4121ce77d59ecd3be9d4f9`,
`result.json` SHA-256
`e38b9a628848233294c26eb340743fd7ca455fe8e3bbe3718d968cf5ba25bf84` and
`suitability.json` SHA-256
`caa815afffd8148ba109129ae35727aaa934621dacc2d1421bb0a40dbbe5d5e4`. The manifest
`tests/dashboard_packages/fixtures/qualification-first-stage.manifest.yml` has
SHA-256 `780cab456193016d1084627ff6e116cf24db6fb099616da36d18fc99eaaac91b` and the
recipe `theiss-first-stage-synthetic-v1` has SHA-256
`6152abea9430d3004ab086fd8bc02cab5024addc23074ceb038a863465767af6`.
Same-run attempt 1 (artifact `17387216440`, result SHA-256
`3400f63c51f7932b7f09468ecc62608c90a515c1447d0f5cba3625c1348fb857`) failed at
`read_3x` `stack:up_app` (`app/rq-worker failed to become healthy`); its other four
cells passed. It is recorded only as a residual hosted-harness transient caveat:
no attempt-1 value is used and no root cause is asserted.

**Runner and environment.** Standard GitHub-hosted `ubuntu-24.04`
(`environment: github-hosted`, `arch: X64`, image `20261129.29.1`), 4 CPUs,
16,759,283,712 B total / 15,493,382,144 B available memory, 154,894,188,544 B total
and 90,401,644,544 B free scratch/Docker filesystem at suitability, Python 3.12.3,
Docker 28.0.4, Compose v2.38.2, uv 0.11.16 and git 2.56.1. The runner is shared
and is not assumed quiet.

**Production parity.** The scenario started `db redis migrate app rq-worker` only —
never `nginx` or `queue-metrics`. It used the production-pinned PostgreSQL 18.6
(`version_num 180006`) and Redis 7.4 images, production-target `app`/`rq-worker`
images, the production CPU/memory limits (`app` 1.0 CPU / 1 GiB, `db` 1.0 / 1 GiB,
`redis` 0.5 / 256 MiB, `rq-worker` 0.5 / 512 MiB), `max_connections=100` and
`superuser_reserved_connections=3`. Stock `DATABASE__DBNAME=bidb` and RQ queue
`default` are used inside the isolated Compose project; runner context names are not
wired into production compose. Edge/TLS and queue-exporter telemetry are therefore
not measured.

**Observed bounded workload.** Fixtures are 2,880 facts / 23,040 stored rows at 1x,
8,640 facts / 69,120 stored rows at 3x (row/fact volume at fixed distinct
cardinality — not 10x) and 34,560 stored rows after append (4,320/graph). Latency is
client-side request wall time; p95 is nearest-rank `ceil(0.95n)` and is reported
only when `n >= 15`.

| Cell | State / shape | n | Median ms | p95 ms | Publication / window |
| --- | --- | --- | --- | --- | --- |
| `baseline_1x` | `fresh_1x` full dashboard | 30 | 151.091 | 253.972 | fresh publish 8,858.079 ms |
| `baseline_1x` | `fresh_1x` options-only | 30 | 30.855 | 32.967 | — |
| `read_3x` | `read_3x` full dashboard | 30 | 272.832 | 369.070 | 3x publish 27,051.603 ms |
| `read_3x` | `read_3x` options-only | 30 | 41.324 | 46.356 | — |
| `fresh` | `fresh_1x` full dashboard | 1 | 320.956 | not computed | fresh publish 9,465.018 ms |
| `fresh` | `fresh_1x` options-only | 1 | 38.907 | not computed | — |
| `append` | `post_append` full dashboard | 1 | 183.251 | not computed | fresh 9,454.582 ms + append 5,074.549 ms |
| `append` | `post_append` options-only | 1 | 49.273 | not computed | — |
| `concurrent_load` | `post_append` aggregate (4 clients, mixed shapes) | 34 | 258.843 | 766.930 | 7.503 s, 4.531 req/s, 452.059 rows/s |

Setup was measured separately: `baseline_1x` paid the cold production image build
(101,900.646 ms) and migration (7,705.373 ms); later cells reused the image
(`image_build_ms` 363.831–391.962 ms), with `migrate_ms` 7,557.497–7,751.198 ms and
`stack_ready_ms` 25,987.5–27,077.807 ms. Publication stage bounds are create
33.176–44.805 ms, upload 72.357–122.682 ms and finalize 38.450–705.328 ms (the
higher bounds are the concurrent append upload/finalize); queue wait is a
client-observed poll approximation (1,023.040–27,051.602 ms). The concurrent
window served revisions `1` (3 responses) and `2` (31 responses), with zero errors
and no mixed generation; per-client `n` was 8–9, so no per-client p95 was reported.

**Resources, storage, queue and SQL counters.** Across all five cells, 5 s
`docker stats --no-stream` background sampling recorded memory peaks below
declared limits (`app` 133.8 MiB / 1 GiB, `db` 223.5 MiB / 1 GiB, `rq-worker`
279.2 MiB / 512 MiB, `redis` 4.5 MiB / 256 MiB; zero unavailable samples) and
raw Docker CPU percentages of `app` 36.99%, `db` 65.44%, `rq-worker` 54.27%
and `redis` 6.29%. Docker reports CPU relative to one host core; the worker's
54.27% sample is above its nominal 0.5 CPU (50%) point, so these one-shot
samples do not prove CPU headroom or absence of throttling and the
configured/inspected quotas remain unchanged. Database size after publication
was 43,136,703–43,235,007 B (fresh 1x), 100,497,087 B
(3x, 69,120 rows) and 57,816,767–57,882,303 B (post-append, 34,560 rows). Peak
owned scratch was 807,034 B against
the 3 GiB scratch budget, and minimum free disk was 87,799,021,568 B against the
6 GiB reserve. Every sampled queue depth was `0`; oldest-job wait is typed
`unavailable` (`oldest_job_read_unavailable`) in all cells. Live SQL statement counts
are typed `unavailable`; the reference records each cell's PostgreSQL
`pg_stat_database` delta (for example `tup_fetched` 104,934–2,401,905) and response
structural counts instead. Full per-cell resources, storage samples, queue and SQL
deltas are in the reference.

**Noise.** Under the 519 five-percent rule, `baseline_1x`, `read_3x`, `fresh` and
`append` are recorded `noise.status: rejected` (A/A or host duty-cycle drift above
0.05), while `concurrent_load` is `stable`; `comparison_permitted` is `false` in
every cell. Rejection is recorded as uncertainty only and does not affect
exact-oracle cell correctness.

**Targets and limits.** DIA 200 ms p95 is `met` **on this bounded fixture only**
(options-only 30-sample p95 32.967 ms in `baseline_1x`, 46.356 ms in `read_3x`); it
is not comparable to the documented 269,892-row shape and is never a capacity claim.
OBJ-011/C1 (10x full-dashboard read within 30 s) and OBJ-011/C2 exact cardinality
refusal remain `unmeasured`: the fixture stays below unchanged production caps
(`max_rows_per_graph=2000`, `max_rows_total=20000`, `max_graphs_per_dashboard=50`,
30 s query timeout, 3.0 s teardown grace; no cap relaxed). Task 362 remains
`blocked`. Distinct-cardinality/period growth, overlap confirmation, repeated APPEND,
soak/sustained load, export/render/Apply and the full Cartesian matrix are
unmeasured; **no capacity extrapolation is permitted**, queue depth is not a queue
capacity proof, and future revision comparison belongs to task 515 under the
declared noise rule. The safe operator lifecycle is the existing deployment and
readiness procedure above; the reproduction pointer is the
[first-stage implementation](../06-backend/testing.md#first-stage-implementation-task-510)
(local reproduction output is never hosted evidence). Historical evidence stays
labeled.

#### Scheduled and release performance qualification (task 522)

The approved recurring and pre-release performance qualification runs through
the existing Product Owner-owned workflow
[`performance-qualification.yml`](../../.github/workflows/performance-qualification.yml)
under Product Owner decision `R513-SCHEDULE-AUTHORITY` (final decision
2026-12-21). Triggers are the approved weekly schedule every Monday **06:17
UTC** (cron `17 6 * * 1`; the 17-minute offset avoids the GitHub Actions
top-of-hour load warning) and a manual `workflow_dispatch` on an approved
revision as the pre-release check. The lane covers only the five previously
approved first-stage scenarios (`baseline_1x`, `read_3x`, `fresh`, `append`,
`concurrent_load`) on the approved manifest and protected reference, on the
standard `ubuntu-24.04` hosted runner, with a **120-minute** workflow timeout
and the measurement itself at most **90 minutes** (5400 s manifest budget).
Heavyweight runs serialize on one concurrency group with no cancellation,
permissions are `contents: read`, checkouts persist no credentials, resources
are cleaned up on every exit path, and there is **no deploy side effect** — a
release qualification never auto-deploys or mutates production. It consumes
the same callable runner and reference as the bounded PR lane; no separate
periodic-testing framework, matrix expansion or automatic baseline update
exists. GitHub automatically disables a schedule after 60 days of repository
inactivity on public repositories; this repository is public.

**Outcome and evidence.** For `first-stage` the workflow runs the shared 515
comparison on both arms: the candidate is the validated dispatched revision
(`revision_sha` equal to `GITHUB_SHA`), and the base arm is the immutable
qualified baseline revision read from the verified protected reference
provenance and checked out into its own disposable origin. No workflow input
selects the base. The binding verifies and records the protected reference
identity/digest and recorded provenance, base/candidate/workflow SHAs, lane,
event and ref, manifest path+digest and run/attempt; any missing, malformed or
mismatched identity, manifest or arm result fails closed, never substitutes a
guess or skips the comparison. `mode=smoke` remains the single-revision
suitability smoke with no comparison. Results retain per-cell `metrics.targets`,
exact oracles, noise/uncertainty and cleanup proof in
`qualification_evidence`, and produce separate report-level
`regression_verdict` and `target_verdict` (with per-read absolute outcomes and
`capacity_claim: none`); they report unmeasured axes and product target misses
separately. The bounded `PERF-R18` fixed-reference advisory stays non-gating
only while the protected reference is initial/not comparison-permitted
(`comparison_permitted: false`) and restores automatic gating after a reviewed
reseed; a genuine regression, cleanup failure, missing authority/budget or
inconclusive mandatory comparison cannot pass. Small sanitized reports
(`dispatch.json`, `reference-binding.json`, `suitability.json`, `result.json`,
`cleanup*.json`) are retained **30 days** on this scheduled/release lane;
bulky artifacts stay within the **7-day** cap (the approved lane produces no
bulky artifact today), and the PR lane's 7-day retention is unchanged. The
50674529338 evidence recorded above predates this retention change and expired
after its historical 7-day window. Agents read hosted evidence read-only
through the 521 protocol, binding repository, workflow, event, exact SHA, run
ID, attempt, conclusion and artifact digest. A missed, queued, skipped, failed,
cancelled, unavailable or wrong-SHA run is **never a pass**. Hosted
schedule/manual runs exist only after the Product Owner merges the reviewed
workflow to the default branch and acts on `R513-HOSTED-ACTIONS`; until then
the missing hosted evidence is a visible blocker and is never replaced by local
tests.

**Owner, notification and operator responsibility.** The owner is the
**Maintainer**, with verification that failure notifications are actually
received; an unverified or missed notification is an owned gap, not a pass.
Both triggers use the same verified protected-reference binding: the schedule
runs `first-stage` Monday 06:17 UTC from `refs/heads/main`; manual
`workflow_dispatch` qualifies the explicitly validated revision as candidate
and compares it against the immutable qualified baseline from the protected
reference provenance (not an operator-selected base). An operator re-enters a
failed periodic or manual run by investigating the exact revision/attempt and
triggering a manual `workflow_dispatch` on an approved revision (exact
`revision_sha`, `mode` and `manifest_path`), then reading the resulting hosted
evidence read-only. Any identity/reference/manifest/arm binding mismatch, an
out-of-envelope or exhausted budget, failed cleanup, missing required evidence
or inconclusive mandatory comparison is a typed non-pass and never a
successful qualification. See
[Hosted performance qualification lane](../06-backend/testing.md#hosted-performance-qualification-lane)
for the full workflow contract.

#### Queue telemetry (collected internally; alerting operator-gated)

The
`queue-metrics` service runs `python -m mkobi.queue_exporter` from the
`mkobi/app` image. It reads the same `RedisSettings` and configured RQ queue name
as the producer and worker, and serves the Prometheus text format on container
port `9101` (`/healthz` reports listener liveness). The service publishes **no
host port**, and nginx has **no route** to it, so a scraper must run inside the
Compose network. A production profile that starts this service must also
provision that scraper; nothing in this tree scrapes it.

| Metric | Meaning |
| --- | --- |
| `mkobi_metrics_scrape_up` | `1` when the scrape reached Redis, `0` when it did not |
| `mkobi_metrics_scrape_duration_seconds` | Wall-clock duration of the Redis probe |
| `mkobi_rq_queue_depth{queue}` | Jobs waiting in the configured queue |
| `mkobi_rq_queue_oldest_job_age_seconds{queue}` | Age of the oldest waiting job; absent when the queue is empty or the job hash is gone |
| `mkobi_rq_queue_live_subscribers{queue}` | Workers in `rq:workers:<queue>` with a fresh heartbeat |
| `mkobi_rq_queue_admission_permits{queue}` | Live admission permits (`ZCOUNT` from the scrape instant; an expired-but-unpruned permit is excluded) |
| `mkobi_rq_queue_admission_limit{queue}` | The derived admission depth for the live config |
| `mkobi_rq_queue_admission_refusals_total{queue}` | Cumulative intake refusals by the admission gate (monotone across restarts) |

**Deployment identity and headroom on the exporter.** The same `/metrics`
payload carries `mkobi_build_info{revision="…"} 1` (the configured
`APP__REVISION`, defaulted by Compose from `IMAGE_TAG`) and the shared
`mkobi_container_*` memory/CPU cgroup gauges where the container cgroup is
available. An unavailable cgroup reading omits its series - absent, never zero.
The process-level request/stage metrics are exposed by the `app` and
`rq-worker` containers on the same bounded internal listener implementation at
container port `9102` (`/metrics`, `/healthz`): route-template request-duration
histograms and status-class counters, `managed_batch_stage`-derived stage
durations, the same build-info gauge and the same cgroup gauges. Neither port
has a host publishing or an nginx route; only in-network scrapers reach them.
No observability stack, receiver or dependency is added.

**Oldest-job age reconciliation.** The 510 hosted cells recorded
`oldest_job_read_unavailable` because the qualification scenario did not start
`queue-metrics` and typed the reading unavailable; it was not proof that the
managed job hash is unreadable. Probing RQ 3.0.1's enqueue layout found and
fixed a real defect in the exporter: RQ pushes with `RPUSH` and dequeues with
`LPOP`, so the oldest waiting job is the list head (index `0`), while the
exporter had been reading the tail (newest job). The exporter now reads the
head and its `enqueued_at`. An empty queue, a missing head hash or an
unreadable timestamp leaves the series absent - never zero and never a newer
job's age.

**Admission envelope.** The gate refuses iff
`waiting (depth) + live admission permits >= admission limit`, so the admitted
state is `waiting + admission permits <= admission limit`, where the limit is
derived as
`max(1, floor(QUEUE__WAITING_BUDGET_SECONDS / MANAGED_BATCH__JOB_TIMEOUT_SECONDS))`
(shipped defaults `3600 / 900 => 4`). A job that has already been dequeued is in
neither term, and the decision script cannot observe it, so the single active
worker may additionally hold one running job: at most `admission limit + 1` units
of admitted work exist, and the derived worst case is
`(admission limit + 1) * MANAGED_BATCH__JOB_TIMEOUT_SECONDS` of wall clock (the
shipped defaults admit four waiting-or-permit-holding units plus that one running
job). `mkobi_rq_queue_depth` keeps its exact
"jobs waiting" meaning: permits and the running job are never folded into
it, so the operator reads the envelope from the three series. Ungated recovery
(the reconciler redelivering already-admitted work) can transiently exceed the
envelope by one unit per recovering batch; the envelope is an intake bound, not a
hard ceiling. A refused `finalize` is retryable only inside
`MANAGED_BATCH__ADMISSION_TIMEOUT_SECONDS`, so the shipped relation keeps at
least three retries in that window
(`QUEUE__RETRY_AFTER_SECONDS * 3 <= MANAGED_BATCH__ADMISSION_TIMEOUT_SECONDS`).

**Reading the series.** On a failed scrape the exporter emits
`mkobi_metrics_scrape_up 0` and **no queue series**: an absent depth is not a
zero. A healthy empty queue is `scrape_up 1` with depth `0` and a live-subscriber
count. Only the oldest job id is fetched, never the whole queue, and every Redis
round-trip is bounded, so a wedged socket cannot hold a scrape open. The
exporter collects; it ships **no alert rule and no receiver**. Alerting is
**operator-gated**: the deployment owner wires the scrape job and alerts on
`mkobi_metrics_scrape_up == 0` (source unavailable) and on the queue depth or
oldest-job age thresholds agreed for the environment.

**Capacity observation.** The staging-capacity signal is a **pull surface, not a
scraped series**: it is readable per process on `GET /health/detailed` under the
`stale_processing_reconciler` component (see [Health API → The capacity
observation](../05-health/health-api.md#the-capacity-observation)). Pool
utilisation and per-tier memory headroom remain measured-at-a-point values or
configured limits rather than exported series; no exporter in this tree
publishes them.

### Health Checks

- **db**: `pg_isready` — verifies PostgreSQL is accepting connections
- **app**: HTTP GET `/health` — verifies the application responds; this is the
  readiness gate `nginx` starts behind (see [Start Order and
  Readiness](#start-order-and-readiness))
- **redis**: authenticated `redis-cli ping` — the probe reads
  `REDISCLI_AUTH` from the mounted stack secret (`/run/secrets/redis_password`)
  inside the container and requires the exact `PONG` reply, so it verifies an
  authenticated Redis and never exposes the credential in argv or output
- **queue-metrics**: HTTP GET `/healthz` — verifies the exporter listener is
  alive; Redis reachability is the `mkobi_metrics_scrape_up` series, not the
  container health, so an outage does not restart a correctly-reporting exporter

The detailed component breakdown, including the reconciler-lease component on
`/health/detailed` and the reason `/health` is deliberately left narrow, is in
[Health API](../05-health/health-api.md).

### Monitoring gaps

**The queue-depth alert is no longer blind.** `queue-metrics` exports the RQ
queue depth, oldest-job age and live-subscriber count as scraped series, with
`mkobi_metrics_scrape_up` separating a healthy empty queue from an unavailable
Redis. A zero depth with `scrape_up 1` is an idle queue; `scrape_up 0` (and the
absence of every queue series) is an unavailable source. This closes the
previous flat-zero instrumentation gap.

**Bounded in-process metrics are collected but not shipped.** The `app` and
`rq-worker` expose the bounded route-template request histogram, status-class
counters, stage durations, build-info gauge and cgroup headroom gauges on
internal container port `9102`; `queue-metrics` keeps port `9101`. There is
still no scrape job, dashboard or alert receiver in this tree - an operator
provisions them under the deployment's monitoring gate. The process listener
is not bound in `ENV=test` and neither port has a host mapping or nginx route.
An unavailable cgroup (for example Windows/non-cgroup) renders no headroom
series, never zero.

**Honestly unmeasured axes.** T2 live query cost is **typed unmeasured**: no
live per-statement counter exists and `pg_stat_statements` is not installed or
enabled; re-entry is a deployment decision enabling the extension or an
approved bounded counter, owner the maintainer (`manicko`). Database
connection-pool utilisation also has no exported runtime series (only the
declared connection budget exists). Frontend performance is **unmeasured in
517**: the supported boundary remains the
bounded `POST /api/v1/client-errors` report; frontend performance regression
checks belong to 515/516 with the existing browser tooling and no new frontend
telemetry dependency is added. Stage and throughput signals are trends only;
no threshold is derived from the noise-rejected 510 reference.

The worker's own registry liveness **is** observable: the `rq-worker` healthcheck
reads the per-queue worker registry (`rq:workers:<queue>`) and the
`last_heartbeat` age rather than pinging Redis, so a dead, wedged, still-retrying
or wrong-queue worker is reported unhealthy.

### Operational alerts: owner, thresholds and runbook

**Authority and ownership.** The threshold set was approved by the Product
Owner on 2026-12-21 (`R513-TELEMETRY-THRESHOLDS`); no threshold is derived from
observed noise or the noise-rejected reference. The alert/escalation owner is
the maintainer (`manicko`); the Tech Lead owns this runbook and the reproducible
diagnostic command. Alert receiver provisioning stays operator-gated until real
deployment. These thresholds never trigger automatic limits, stops or restarts.

| Rule / class | Approved threshold | Severity |
| --- | --- | --- |
| `missing_data` | `mkobi_metrics_scrape_up` 0 or absent; a required series absent for more than 5 minutes; health `unavailable`/`unknown`/`disconnected`/`stale`/absent; any typed unavailable reading. Missing is never zero and never a pass. | critical |
| `capacity_refusal` | Any typed 503 storage/queue refusal (`UPLOAD_STORAGE_UNAVAILABLE`, `UPLOAD_QUEUE_UNAVAILABLE`) with finite `Retry-After` in a 5-minute window; admission refusal > 0 in 5 minutes; storage budget refusal > 0. Normal refusals at configured limits are capacity, not critical correctness failures. | warning |
| `correctness_failure` | Any non-refusal 5xx or failed settled batch in 5 minutes; `unhealthy` health state; typed 503 refusal without its finite retry contract. Owns attribution before SLO regression. | critical |
| `slo_regression` (options/filter) | Options/filter p95 > 200 ms over 5 minutes when telemetry is healthy and no correctness failure takes precedence. | warning |
| `queue` | Admission depth (`depth + permits >= admission_limit`, shipped limit `4`) sustained 5 minutes; oldest job age > 4500 s worst-case wall; admission refusal > 0 in 5 minutes. | warning |
| `storage` | Free headroom below the 4 GiB reserve (`UPLOAD__DATA_VOLUME_RESERVE_BYTES`), or budget refusal > 0. | warning |
| `resources` | Service memory > **80 %** of the declared container limit or CPU throttling > **25 %**, sustained 5 minutes. **Preliminary warning thresholds, calibratable from real operation.** | warning |
| `stage` / `throughput` | Trends only; no threshold derived from the noise-rejected reference. | trend |

Precedence: missing telemetry first, capacity refusal as its own class,
correctness failure before SLO regression. `passed` requires no firing alert,
no missing signal and healthy telemetry; an absent series is never synthesized
as zero.

**Diagnostic command (Tech Lead-owned).** Evaluate the provider-neutral alert
contract over a snapshot JSON document (schema fields are the
`OperationalSnapshot` fields; `--snapshot -` reads standard input):

```powershell
# Normal: exit 0. Firing or missing telemetry: exit 1 (never a pass). Bad input: exit 3.
uv run --no-sync python -m mkobi.core.operational_alerts --snapshot .ai/tmp/window.json
```

Live evidence collection inside the isolated Compose network (no host port is
published): scrape `http://app:9102/metrics` and
`http://rq-worker:9102/metrics` for the process metrics and
`http://queue-metrics:9101/metrics` for the queue metrics, and read admin
`GET /health/detailed` for the deployed `revision`. `jq` over the structured
logs can produce the same window inputs (`deployed_revision` is on every JSON
record; `request_duration` carries the route template; `managed_batch_stage`
carries stage and `duration_ms`). The staged/synthetic exercise and the
low-overhead measurement are reproducible local commands:

```powershell
uv run --no-sync python tests/operational_alert_recovery_exercise.py
uv run --no-sync python tests/operational_metrics_overhead.py
```

**Runbook and recovery.**

1. **Missing data first.** If `mkobi_metrics_scrape_up` is 0 or a required
   series is absent, check the scrape target and the internal listener
   (`queue-metrics:9101`, `app:9102`, `rq-worker:9102`) before reading any
   other value; do not treat an absent series as zero or as a pass. A
   `/health/detailed` 401/403 is an authorization failure, and its 503 during a
   Redis outage is the documented admin-gate consequence - monitor anonymous
   `/health` or authenticate.
2. **Capacity refusal.** A typed 503 `UPLOAD_STORAGE_UNAVAILABLE` /
   `UPLOAD_QUEUE_UNAVAILABLE` is capacity pressure, not a correctness crash.
   Confirm `queue-metrics` admission series (`depth`, `permits`, `limit`,
   `refusals_total`) and the staging `capacity` record; free space or let the
   queue drain and honour `Retry-After`. The isolated staging exercise expects
   recovery to normal after the refusal clears.
3. **Correctness failure.** A non-refusal 5xx or failed settled batch is a
   correctness failure; inspect the batch `error_code` and structured logs for
   the affected stage/batch identity and the deployed revision. Do not read an
   SLO latency breach as the cause while correctness is failing.
4. **SLO regression.** With healthy telemetry and no correctness failure, an
   options/filter p95 > 200 ms or a queue/storage/resource warning is a
   performance or headroom regression. Correlate the route template or stage
   with `deployed_revision`; if a rollback is chosen, select the previous
   `IMAGE_TAG` (which also changes `APP__REVISION`) and follow the rollback
   procedure below. Memory 80 % and CPU throttling 25 % warnings are
   preliminary and explicitly calibratable from real operation.
5. **Recovery confirmation.** Re-evaluate the alert contract over a fresh
   window; recovery means no firing alert, no missing signal and healthy
   telemetry. Stage/throughput trends are reported, not alerted on.

**Staged/synthetic versus production.** The alert/recovery evidence in this
task is a deterministic staged/synthetic exercise over in-memory snapshots
(`tests/operational_alert_recovery_exercise.py`), explicitly labelled
STAGED/SYNTHETIC. It is **not** production telemetry and does not claim that a
receiver, scrape job or dashboard exists in production; those remain
operator-provisioned after real deployment. The local low-overhead numbers
(`tests/operational_metrics_overhead.py`) are synthetic host timings and never
a hosted or production capacity claim.

### Common Operations

```bash
# View logs
docker compose -p mkobi --env-file .env -f docker/docker-compose.yml logs -f app

# Open shell
docker compose -p mkobi --env-file .env -f docker/docker-compose.yml exec app /bin/bash

# Run tests (the test image runs as the non-root app user, for whom `uv` is not
# executable; call the venv binary directly, as the Makefile's test targets do)
docker compose -p mkobi-test -f docker/docker-compose.test.yml exec test-app /app/.venv/bin/pytest tests/ -v

# Stop and remove everything (including volumes)
docker compose -p mkobi --env-file .env -f docker/docker-compose.yml down -v

# Rebuild after code changes
docker compose -p mkobi --env-file .env -f docker/docker-compose.yml up -d --build
```

---

## Rollback Procedures

When a deployment fails or introduces critical bugs, use these procedures to safely roll back to a previous stable state.

Roll back in this order, because each step depends on the one before it:

1. **Image** — select the earlier `IMAGE_TAG` (below). `migrate`, `app`,
   `rq-worker` and `nginx` all read it, so one value moves the whole deployment.
2. **Configuration and private environment** — restore the live
   `docker/.env.production` from the operator's trusted copy. It is git-ignored,
   so Git cannot restore it; only the placeholder
   `docker/.env.production.example` is tracked.
3. **Network** — if the failure came from an `edge` subnet or address change,
   recreate `nginx` and `app` together on the prior definition; they share one
   trust boundary. See
   [Operator gate: creating and recreating the `edge` network](#operator-gate-creating-and-recreating-the-edge-network).
4. **Data** — if the rollback crosses a schema or queue-state change, restore the
   verified recovery set Redis-first and database-second, then confirm the
   restored `alembic_version` before re-enabling traffic. See
   [Schedule, rollback and the activation gate](#schedule-rollback-and-the-activation-gate).

### Docker Image Rollback

The image coordinate is a real tag, not a floating `latest`: the base compose
file names `mkobi/app:${IMAGE_TAG:-local}` (and `mkobi/migrate`, `mkobi/rq-worker`,
`mkobi/nginx` likewise), and a build tags the service with exactly that string.
The repository is the **local image store** — nothing is pushed to a registry —
so a rollback selects a previously built local tag by setting `IMAGE_TAG` in the
env file. It is **not** a `docker pull`: there is no registry to pull from.

```bash
# List locally-built application images and their tags
docker images mkobi/app

# Select a previously built tag (a real tag, never :latest) by editing
# IMAGE_TAG in .env, then recreate the services at that coordinate
docker compose -p mkobi --env-file .env -f docker/docker-compose.yml up -d
```

`IMAGE_TAG` is read by `migrate`, `app`, `rq-worker` and `nginx` alike, so one
value moves the whole deployment to an earlier build. `:latest` is deliberately
never used: it is not a selectable rollback target.

**Managed accepted batches are forward-only across this rollback.** An image
built before task 220 cannot read a `version: 2` accepted-execution policy and
refuses those batches as corrupt. Let every accepted `version: 2` batch reach a
terminal state (or cancel it) before selecting a pre-220 image. The rule and its
consequence are owned by
[Import capacity → Frozen per batch vs live](../11-guides/docker-capacity.md#frozen-per-batch-vs-live).

### Database Migration Rollback

Use Alembic to revert schema changes. **Warning:** Downgrading may cause data loss if the migration included column drops or data removal.

**The chain's rollback floor is `000000000001` while any `graphs.type = 'scatter'` row exists.** PostgreSQL cannot remove the enum label in place, so a downgrade that crosses `000000000001` exits non-zero with `IncompatibleDowngradeRefused` and changes nothing. A single-step `alembic downgrade -1` from the current head remains valid because it does not cross `000000000001`; resetting below that revision requires deleting or retyping the scatter graphs first, which is a deliberate data decision taken outside the migration.

**Revision `000000000014` also refuses downgrade while any dashboard exists.** The template-release reference is the authoritative integrity constraint, so `alembic downgrade -1` from `000000000014` exits non-zero with `IncompatibleDowngradeRefused` and changes nothing while `dashboards` holds a row; an empty-schema downgrade drops the release projection and reference cleanly. A cutover that deleted the one operator-attested disposable row cannot be undone by downgrade: restore that row from the verified backup recovery set if needed.

```bash
# Revert the last migration
docker compose -p mkobi --env-file .env -f docker/docker-compose.yml exec app /app/.venv/bin/alembic downgrade -1

# Revert to a specific revision
docker compose -p mkobi --env-file .env -f docker/docker-compose.yml exec app /app/.venv/bin/alembic downgrade <revision>

# Check current revision before rollback
docker compose -p mkobi --env-file .env -f docker/docker-compose.yml exec app /app/.venv/bin/alembic current

# View migration history
docker compose -p mkobi --env-file .env -f docker/docker-compose.yml exec app /app/.venv/bin/alembic history
```

**Important considerations:**
- Always backup your database before running downgrade
- Test rollback procedures in staging first
- Some migrations may not be reversible — check revision scripts in `alembic/versions/`

### Configuration Rollback

Production configuration is **not version-controlled**. The live environment
file is the git-ignored `docker/.env.production`, and the repository carries only
the tracked placeholder `docker/.env.production.example`. Restore the live file
from the operator's trusted copy; `git checkout` cannot restore an untracked
file.

```bash
# Production: restore the private environment file from the operator's copy
cp /secure/location/env.production docker/.env.production

# Development only: the root .env is likewise git-ignored
cp .env.backup .env

# Recreate the services so they read the restored environment
docker compose -p mkobi --env-file docker/.env.production \
  -f docker/docker-compose.yml --profile production up -d
```

`restart` is not enough: a Compose-projected variable is fixed at container
creation, so the services must be recreated. If the trusted copy lives outside
the checkout, point `--env-file` at that copy instead and leave
`docker/.env.production` absent.

For production environments using Docker secrets or mounted config files, restore
the host-side files that the `*_FILE` variables and compose secret sources point
at from the operator's backup before recreating the services. Never move a secret
into a tracked file.

---

## Design Principles

This project intentionally avoids overengineering. The following decisions reflect that philosophy:

- **No Redux/Zustand:** TanStack Query handles all server state. React local state (`useState`, `useReducer`) handles UI state.
- **No unnecessary abstraction layers:** API calls go through a thin Axios instance (with JWT interceptors). No additional service wrappers or API gateway abstractions.
- **No duplicated logic:** Pydantic models from the backend are the single source of truth for data shapes. Frontend types are derived from the OpenAPI spec.
- **No premature scaling:** A single Uvicorn process (no `--workers` fan-out) handles typical BI workloads. Scale horizontally only when metrics justify it. The connection arithmetic that bounds this figure — and against the store's declared `max_connections` — is the [Connection-Pool Budget](../06-backend/architecture.md#connection-pool-budget) in Backend Architecture; that section owns the ceiling and is not restated here. The declared ceiling is `max_connections=100` with `superuser_reserved_connections=3`, and the shipped one-app/one-worker topology requires **72** connections with **25** spare of the **97** available to application roles; `.ai/tools/verify_deployment_config.py` rejects a topology that exceeds it.
- **No framework churn:** The stack (FastAPI, React, PostgreSQL, Polars) is stable and well-supported. Avoid adding new frameworks without strong operational justification.

---

## Dash Migration Path

The system may need to coexist with an existing Dash application during migration. Two strategies are supported:

### Strategy 1 — iframe Fallback (Gradual Migration)

Embed existing Dash charts within the React SPA via `<iframe>`. This allows incremental migration of individual dashboards without a full rewrite.

```tsx
// React component wrapping a Dash chart
<DashEmbed url="http://dash-server:8050/chart-name" />
```

**Pros:** Zero risk to existing Dash dashboards. Teams can migrate one chart at a time.
**Cons:** iframe isolation limits interactivity. Two runtimes to maintain.

### Strategy 2 — Full Replacement (Preferred)

Replace Dash charts with Plotly.js React components. The backend API serves the same aggregated data format to both frontends during the transition period.

```tsx
// Plotly.js React chart
import Plot from 'react-plotly.js';
<Plot data={chartData} layout={layout} />
```

**Pros:** Single runtime, full interactivity, consistent UX, no iframe limitations.
**Cons:** Requires rewriting each Dash chart as a React component.

### Recommendation

Use Strategy 1 for complex, stable charts that rarely change. Use Strategy 2 for new development and charts that need tight integration with the React SPA. Over time, migrate all charts to Strategy 2.

---

## Cross-References

- [Backend Architecture](../06-backend/architecture.md) — System architecture and startup lifecycle
- [Configuration](../06-backend/configuration.md) — Config sources, secrets, and environment variables
- [Security Overview](../08-security/security-overview.md) — Production credential enforcement and security constraints
- [Security Checklist](security-checklist.md) — Production security verification checklist
- [Health API](../05-health/health-api.md) — Health check endpoints for load balancers and Kubernetes
- [Task Queue](../03-processing/task-queue.md) — Redis/RQ migration for production background processing
- [Logging](../06-backend/logging.md) — Structured JSON logging in production
- [Dependency Maintenance](dependency-maintenance.md) — Vulnerability scanning of locks and release images, the scan exit contract, and Renovate update proposals