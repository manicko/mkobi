---
phase: "10"
phase_name: "production-ops"
id_prefix: "OPS"
mode: "problems-only"
report_status: "validated"
executor: "validator"
severity_taxonomy: ".kilo/commands/audit/phases/10-audit-production-ops.md#severity-taxonomy"
code_ref: "d7ff8516"
---

# Audit Findings — Validation Report

## Summary

Thirteen audited findings (`OPS-017`–`OPS-029`) were re-derived from this tree (`d7ff8516`). All
thirteen are confirmed at their audited bands; none is rejected, merged, re-graded, or recorded as
not substantiated. Two carry a recorded adjustment to their supporting text, not their substance:
`OPS-022` overstates the production host's env-file state, and `OPS-026` attributes the migrator's
non-JSON stream to an INFO filter that does not exist; both defects and fixes stand.

Four runtime claims were independently reproduced: `OPS-017`'s missing temporary directory (and its
recovery under `TMPDIR`), `OPS-020`'s Compose subnet mismatch, `OPS-027`'s edge image starting under
`no-new-privileges`, and `OPS-029`'s untracked `.env`. A logging-propagation probe reproduced
`OPS-026`'s plain-text stream but refuted its suppression claim. The resolved production model was
re-read with `docker compose config`: one published port (`80`), no `APP__COOKIE_SECURE`, no `TMPDIR`
on `app`, and `nginx` with neither `security_opt` nor `cap_drop`.

The audit's own output carries three LOW audit-output defects (`VAL-10-101`–`VAL-10-103`): template
and phase paths that do not resolve in this checkpoint, two supporting sub-claims that do not
reproduce, and two `ran` fences that show less than the claim they support. None changes a verdict.

## Scope

**Examined:** every primary anchor and disambiguator of `OPS-017`–`OPS-029`; the base Compose file
merged with `--profile production` and resolved with `docker compose config`; the B07 overlay; the
multi-stage `docker/Dockerfile`; the nginx template and render entrypoint; `Makefile.ps1`
`Invoke-Backup`, `Invoke-Restore`, `Invoke-RehearseRestore`, `Invoke-PruneBackups`, `Assert-DevEnv`,
`Assert-DumpArtefact`; the CI and dependency-maintenance workflows; `alembic.ini` and `alembic/env.py`;
`src/mkobi/config.py`, `core/security.py`, `api/routes/{auth,upload,ingestion_batches}.py`; the
deployment, Docker-guide and security-checklist corpus; the `OPS-` namespace against the fifteen
sibling raw reports and the nine validated reports.

**Tools:** static reading with `read`/`grep`; `docker compose config --format json`; `docker network
inspect`; `docker run` of the built `mkobi/app` and `mkobi/nginx` images; `git ls-files`; a Python
`logging.config.fileConfig` probe replicating `alembic.ini`.

**Not verified:** no browser was driven against a real hostname, so the `Secure`-cookie discard is
established from the platform contract and the project's own documentation, not observed; no stack
was recreated behind the edge, so `OPS-023`'s post-deploy 502 is a static consequence of nginx's
one-time name resolution; `backup`, `restore`, `rehearse-restore` and `prune-backups` were read, not
run; no full `prod`/`frontend-nginx` image build was executed; GitHub branch protection and alert
routing are server-side. No source, test, documentation, `.kilo`/`.agents`/`.codex` file, or raw
findings report was modified.

## Distribution

| Severity | Audited | Confirmed in place | Confirmed with adjustment | Re-graded | Merged | Rejected | Not substantiated | Unsettled |
|---|---|---|---|---|---|---|---|---|
| CRITICAL | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| HIGH | 4 | 4 | 0 | 0 | 0 | 0 | 0 | 0 |
| MEDIUM | 8 | 6 | 2 (`OPS-022`, `OPS-026`) | 0 | 0 | 0 | 0 | 0 |
| LOW | 1 | 1 | 0 | 0 | 0 | 0 | 0 | 0 |
| **Total** | **13** | **11** | **2** | **0** | **0** | **0** | **0** | **0** |

After adjudication the actionable bands are unchanged: HIGH 4 (`OPS-017`–`OPS-020`), MEDIUM 8
(`OPS-021`–`OPS-028`), LOW 1 (`OPS-029`). Validation-level findings are counted separately in the
`VAL-10-` section and are never interleaved with these bands.

## Findings

| ID | Audited band | Disposition | Final band | Anchor resolved |
|---|---|---|---|---|
| OPS-017 | HIGH | confirmed (reproduced) | HIGH | yes |
| OPS-018 | HIGH | confirmed | HIGH | yes |
| OPS-019 | HIGH | confirmed (static; model re-resolved) | HIGH | yes |
| OPS-020 | HIGH | confirmed (reproduced) | HIGH | yes |
| OPS-021 | MEDIUM | confirmed | MEDIUM | yes |
| OPS-022 | MEDIUM | confirmed (premise corrected) | MEDIUM | yes |
| OPS-023 | MEDIUM | confirmed | MEDIUM | yes |
| OPS-024 | MEDIUM | confirmed | MEDIUM | yes |
| OPS-025 | MEDIUM | confirmed | MEDIUM | yes |
| OPS-026 | MEDIUM | confirmed (cause corrected) | MEDIUM | yes |
| OPS-027 | MEDIUM | confirmed (reproduced) | MEDIUM | yes |
| OPS-028 | MEDIUM | confirmed | MEDIUM | yes |
| OPS-029 | LOW | confirmed (reproduced) | LOW | yes |

### OPS-017 — [HIGH] — CONFIRMED (reproduced)

**Anchor:** `docker/docker-compose.yml::app` resolves; the secondary anchors
`docker/docker-compose.b07.override.yml::app.environment.TMPDIR`,
`src/mkobi/api/routes/ingestion_batches.py::upload_member` and
`src/mkobi/api/routes/upload.py::upload_file_endpoint` resolve. **Disambiguator:** `read_only` occurs
inside the `app` service. **Checked:** ran; the container posture and the parser were reproduced.

**Re-derived:** the resolved production model reports `app.read_only = true`, `app.tmpfs = null`,
`app.environment.TMPDIR` empty and `app.environment.UPLOAD__TEMP_DIR = /app/data/tmp_uploads`. The
built image under that posture raises `FileNotFoundError` from `tempfile.gettempdir()`; with
`TMPDIR=/app/data/tmp_uploads` it returns that path. The installed multipart parser is Starlette
`1.3.1` with `MultiPartParser.spool_max_size = 1048576`, so a file part above 1 MiB rolls over to
`tempfile.TemporaryFile` and hits the same failure. `_ensure_upload_dir` creates
`/app/data/tmp_uploads` at startup from `UPLOAD__TEMP_DIR`, so the fix path exists and is writable.

**Band:** HIGH retained. The defect removes the documented import ceiling for every managed upload
above 1 MiB and is invisible to `/health`; it is not CRITICAL because nothing unvetted is admitted,
and not MEDIUM because the advertised 100 MiB ceiling is unreachable in the shipped production
model.

**Limit:** uploads at or below 1 MiB still reach the route, where the legacy path is separately
broken by `TOPO-201` / `ART-201`; this finding is not that defect and does not absorb it.

**Disposition:** confirmed; the input's fix (add `TMPDIR` to the base `app` environment and assert
it beside `test_rq_worker_is_read_only_with_tmpfs_in_both_tiers`) is executable and is exactly the
B07 posture already in the tree.

```text
docker compose -p opsval --profile production --env-file <tmp> -f docker/docker-compose.yml config --format json
app.read_only=True
app.tmpfs=null
app.TMPDIR=
app.UPLOAD__TEMP_DIR=/app/data/tmp_uploads

docker run --rm --read-only -v <vol>:/app/data --entrypoint /app/.venv/bin/python mkobi/app:codex-c01-233-dec05 -c "import tempfile; print(tempfile.gettempdir())"
FileNotFoundError: [Errno 2] No usable temporary directory found in ['/tmp', '/var/tmp', '/usr/tmp', '/app']

docker run --rm --read-only -v <vol>:/app/data -e TMPDIR=/app/data/tmp_uploads --entrypoint /app/.venv/bin/python mkobi/app:codex-c01-233-dec05 -c "import tempfile; print('gettempdir=',tempfile.gettempdir())"
gettempdir= /app/data/tmp_uploads

starlette 1.3.1
spool 1048576
```
*(supports: no writable temp path in the production posture; the parser rolls over past 1 MiB; the B07 `TMPDIR` is the working remedy)*

### OPS-018 — [HIGH] — CONFIRMED

**Anchor:** `Makefile.ps1::Invoke-Backup` and
`Makefile.ps1::"$BackupDir   = Join-Path $CheckoutRoot 'backups'"` both resolve. **Disambiguator:**
`$BackupDir` occurs at the definition and inside the function. **Checked:** static.

**Re-derived:** `Invoke-Backup` writes `bidb-<stamp>.dump`, `bidb-<stamp>.globals.sql` and
`bidb-<stamp>.redis.rdb` under `$CheckoutRoot/backups`; `.gitignore` excludes `backups/`; a
repo-wide search of `Makefile.ps1`, `.github` and `docs` finds no off-host transfer, remote or second
path. The deployment guide names the same three artefacts as the recovery set. `restore`,
`rehearse-restore` and `prune-backups` all read the same `$BackupDir`, so the destination is a
single, checkout-bound root.

**Band:** HIGH retained, under the rubric clause "a protection that does not survive the operation it
exists for". It is not CRITICAL because no admission decision depends on it; it is not MEDIUM
because a host loss leaves no partial protection behind.

**Disposition:** confirmed; the fix is executable, but it must parameterise the destination for the
whole backup family (`backup`, `restore`, `rehearse-restore`, `prune-backups`), not `Invoke-Backup`
alone — see Execution Validation.

```text
Makefile.ps1
205:$BackupDir   = Join-Path $CheckoutRoot 'backups'
2287:    if (-not (Test-Path $BackupDir)) {
2291:    $dest = Join-Path $BackupDir "bidb-$stamp.dump"
2312:    $globalsDest = Join-Path $BackupDir "bidb-$stamp.globals.sql"
2318:    $redisDest = Join-Path $BackupDir "bidb-$stamp.redis.rdb"

.gitignore
258:backups/
```
*(supports: all three recovery artefacts land inside the checkout; no off-host step exists)*

### OPS-019 — [HIGH] — CONFIRMED (static; resolved model re-read)

**Anchor:** `docker/nginx/nginx.conf.template::"listen 80;"`,
`src/mkobi/config.py::AppSettings.cookie_secure` and
`src/mkobi/core/security.py::set_secure_cookie` resolve. **Disambiguator:** `listen 80` occurs inside
the primary token. **Checked:** ran; the production model was re-resolved.

**Re-derived:** the only `ports:` block in the base file is `nginx`'s `"80:80"`; the resolved model
publishes exactly `target: 80, published: "80"`. The `443` server block is entirely commented out, no
certificate path is mounted and no `443` mapping exists. `AppSettings.cookie_secure` defaults to
`True`; the base `app` environment has no `APP__COOKIE_SECURE`; `docker/` contains no `env_file`
directive; `docker/.env.production` carries no cookie key. The only `APP__COOKIE_SECURE` in the tree
is the development override's `"false"`. `set_secure_cookie` passes `secure=config.app.cookie_secure`
with `httponly=True` and `samesite="strict"`.

**Band:** HIGH retained. Every session ends at the access-token boundary for every user while
`/health` and `docker compose ps` stay green; it is not CRITICAL because the failure is closed and no
admission decision is bypassed, and not MEDIUM because the degradation is installation-wide and
silent to the health surface.

**Limit:** the browser's discard of a `Secure` cookie over plain HTTP was not observed; the
conclusion is the platform contract, corroborated by the project's own Docker guide.

**Disposition:** confirmed. The recommendation is substantiated but not executable as one change: it
offers two mutually exclusive remediations (enable TLS in the edge, or declare an external terminator
and lower the cookie requirement). A decision is required before either edit.

```text
docker compose -p opsval --profile production --env-file <tmp> -f docker/docker-compose.yml config --format json
nginx.ports={"mode":"ingress","target":80,"published":"80","protocol":"tcp"}
app.env.has_COOKIE_SECURE=False

src/mkobi/config.py:902-904   cookie_secure: bool = Field(True, ...)
src/mkobi/core/security.py:467-469
        httponly=COOKIE_HTTPONLY,
        secure=config.app.cookie_secure,
        samesite=COOKIE_SAMESITE,
```
*(supports: HTTP is the only published transport; no environment surface can lower the secure-cookie requirement)*

### OPS-020 — [HIGH] — CONFIRMED (reproduced)

**Anchor:** `docker/docker-compose.yml::"FORWARDED_ALLOW_IPS"` and
`src/mkobi/api/routes/auth.py::_rate_limit_keys` resolve. **Disambiguator:** `172.21.0.0/16` occurs
inside the primary token. **Checked:** ran; the Compose subnet was observed, the application was not
started.

**Re-derived:** the base file sets `FORWARDED_ALLOW_IPS: "${FORWARDED_ALLOW_IPS:-172.21.0.0/16}"`, and
`networks.default` declares only `driver: bridge` with no `ipam`. On this host `mkobi_default`
resolves to `172.18.0.0/16`. `uvicorn` is the container command with no `--no-proxy-headers`, so
`ProxyHeadersMiddleware` trusts `X-Forwarded-For` only from the configured set; `_resolve_client_ip`
reads `request.client.host` and `_rate_limit_keys` builds `<site>:<peer>`. The peer bounds are 50
login, 100 refresh and 30 registration per window. A mismatch therefore attributes every
edge-forwarded request to one address.

**Band:** HIGH retained at the band boundary. The effect is a silent, installation-wide collapse of
the per-peer bound on the authentication surface; it is fail-safe with respect to admissions (a
shared bucket is stricter), which is why CRITICAL does not apply, and the report's own reason for not
applying MEDIUM — total rather than path-local — is accepted.

**Limit:** the application was not started, so the resulting key was derived from the executing code
path, not read from a log.

**Disposition:** confirmed; the recommendation offers two concrete paths (explicit `ipam` plus a
shared value, or a production startup guard). The first is the single-source fix.

```text
docker network inspect mkobi_default --format "{{range .IPAM.Config}}{{.Subnet}}{{end}}"
172.18.0.0/16

docker compose ... config --format json
FORWARDED_ALLOW_IPS=172.21.0.0/16

src/mkobi/api/routes/auth.py
108:    resolved_peer = peer if peer else _UNKNOWN_PEER
109:    return f"{site}:{resolved_peer}", f"{site}:id:{identifier}"
135:        return str(ip_address(request.client.host))
```
*(supports: the shipped default does not match the network the edge forwards from; the key is the peer address)*

### OPS-021 — [MEDIUM] — CONFIRMED

**Anchor:** `docs/10-deployment/deployment.md::"because backups run daily"` and
`Makefile.ps1::Invoke-Backup` resolve. **Disambiguator:** the exact phrase occurs at line 710.
**Checked:** ran; the automation surfaces were searched.

**Re-derived:** the guide states "RPO 24 h · RTO 4 h, daily backups … because backups run daily"
(lines 709–710), and the volume table marks `postgres_data` and `redis_data` as backed up **daily**
(lines 583, 585, 894). `.github` contains no `backup` or `restore` reference (search exit 1); its only
`schedule:` block is the dependency-maintenance workflow's two cron entries. No Windows scheduled
task, timer or host cron exists in the tree. `prune-backups` deletes artefacts older than seven days,
but is itself a manual target.

**Band:** MEDIUM retained. The mechanism exists and works when invoked, so an operator has a
workaround; the stated RPO is unsupported and a stopped job is invisible until a restore.

**Limit:** the "retention gradually removes the last good sets" consequence is conditional on an
operator running `prune-backups`; neither the backup nor the prune is scheduled. The primary defect
— the nominal interval is whatever a human types — does not depend on that conditional.

**Disposition:** confirmed; the input's fix (schedule `Invoke-Backup` and observe the age of the
newest complete set against the RPO) is executable, and its dependency on `OPS-022` is correct.

```text
docs/10-deployment/deployment.md
709:**RPO 24 h · RTO 4 h, daily backups.** The recovery-point objective is 24 hours
710:because backups run daily; the recovery-time objective is 4 hours.

rg -n "backup|restore" .github
exit=1
rg -n "cron|schedule:" .github
.github/workflows/dependency-maintenance.yml:33:    - cron: '17 3 * * *'
.github/workflows/dependency-maintenance.yml:34:    - cron: '23 6 * * 1'
```
*(supports: the only automation surface carries no backup job and no retention observer)*

### OPS-022 — [MEDIUM] — CONFIRMED (premise corrected)

**Anchor:** `Makefile.ps1::Invoke-Backup`, `Makefile.ps1::Assert-DevEnv` and
`Makefile.ps1::"$RequiredDevEnv"` resolve. **Disambiguator:** `@DevCompose` occurs inside
`Invoke-Backup`. **Checked:** static.

**Re-derived:** the backup target runs under `$DevCompose` (`-p <dev> --env-file .env -f
docker-compose.yml -f docker-compose.override.yml`), and `backup` is in `$EnvDependentTargets`, so
`Assert-DevEnv` runs first. `$RequiredDevEnv` includes `DATABASE__ADMIN_PASSWORD`. `docker/` contains
no `env_file` directive, so a production invocation that uses only `docker/.env.production` cannot
satisfy the target: that file has four uncommented keys and none of the six the guard requires.

**Adjustment recorded:** the input says "a production host set up as the guide instructs has no
`.env` at all". That is not universally true. The deployment guide's Quick Start tells the operator
to create `.env` from `.env.example` (lines 237–240, 253–257), and `.env.example` contains all six
`$RequiredDevEnv` keys, including `DATABASE__ADMIN_PASSWORD`. On that path the pre-flight passes and
`exec -T db` reaches the running `mkobi-db-1` container. The failure the input describes is real only
on the `docker/.env.production` path (lines 255–257), where `.env` is absent. The underlying defect
stands: the only documented entry point is hard-coded to the development Compose set and the
development credential list, and has no production parameterisation.

**Band:** MEDIUM retained: a documented procedure that is inaccurate on one of its two advertised
paths, with a raw-Compose workaround.

**Disposition:** confirmed; the fix (parameterise Compose set, project and env file; document a
production invocation that bypasses the development credential list) is executable. The raw report's
claim that the guide never tells an operator to create `.env` on a production host is corrected, not
inherited.

```text
Makefile.ps1
200:$DevCompose  = @('-p', $DevProject,  '--env-file', $EnvFile,
201:                 '-f', (Join-Path $CheckoutRoot 'docker/docker-compose.yml'),
202:                 '-f', (Join-Path $CheckoutRoot 'docker/docker-compose.override.yml'))
245:$RequiredDevEnv = @(
246:    'DATABASE__PASSWORD',
247:    'MKOBI_APP_PASSWORD',
248:    'JWT__SECRET_KEY',
249:    'ADMIN_USERNAME',
250:    'ADMIN_PASSWORD',
251:    'DATABASE__ADMIN_PASSWORD'
252:)

docs/10-deployment/deployment.md
239:them. `.env` is **not** committed; create it from `.env.example` and fill the
256:copy `docker/.env.production` and fill it, then pass `--env-file
257:docker/.env.production` instead.
```
*(supports: the entry point is development-bound; the guide offers both `.env` and production-env-file paths)*

### OPS-023 — [MEDIUM] — CONFIRMED

**Anchor:** `docker/nginx/nginx.conf.template::"location /api {"` and
`docker/nginx/nginx.conf.template::"location ~ ^/health(/detailed)?$"` resolve. **Disambiguator:**
`proxy_pass http://app` occurs in both blocks. **Checked:** static.

**Re-derived:** both locations use a literal `proxy_pass http://app:8000;`; the file contains no
`resolver` directive and no variable in the target. `entrypoint-render.sh` only substitutes
`${NGINX_CLIENT_MAX_BODY_SIZE}`; it adds no resolver. The `nginx` service declares `depends_on: app:
condition: service_healthy`, which orders only its own start. The compose deploy path (`up -d`,
`build`) recreates `app` when its image or environment changes; it does not recreate `nginx`, which
retains the address resolved at configuration load.

**Band:** MEDIUM retained: the failure is loud (502) and the workaround is one `restart nginx`, but
it is a routine deploy rather than an incident.

**Limit:** no stack was recreated behind the edge; the 502 is a static consequence of nginx's
one-time name resolution, not an observed response.

**Disposition:** confirmed; both recommended paths (a resolver plus variable target, or recreating the
edge on every `app` recreation) are executable, and the `test_nginx_edge_listener.py` assertions are
the correct regression guard.

```text
docker/nginx/nginx.conf.template
70:        location /api {
71:            proxy_pass http://app:8000;
80:        location ~ ^/health(/detailed)?$ {
81:            proxy_pass http://app:8000;

rg -n "resolver" docker/nginx/nginx.conf.template docker/nginx/entrypoint-render.sh
(no output)
```
*(supports: resolution is fixed at load time; no resolver or variable target exists)*

### OPS-024 — [MEDIUM] — CONFIRMED

**Anchor:** `.github/workflows/ci.yml::"Build the checked-out tools image"` and
`docker/docker-compose.yml::"target: prod"` resolve. **Disambiguator:** `build tools` occurs inside
the anchor step. **Checked:** static.

**Re-derived:** the repository has exactly two workflows (`ci.yml`,
`dependency-maintenance.yml`). `ci.yml` builds `tools` (the override's `dev` stage) at the named
step, and builds `test-migrate` / `test-app` (the `test` stage) twice; neither workflow builds the
`prod` stage or the `frontend-nginx` stage. The compose file declares `target: prod` on `migrate`,
`app` and `rq-worker`, and `target: frontend-nginx` on `nginx`. `fe-build` is a host build, and
`tests/test_nginx_edge_listener.py` starts the pinned base image with a rendered template but does
not build the stage.

**Band:** MEDIUM retained: the artefact the deployment runs is outside every automated control, but
an operator can rebuild locally to discover the break, which is a workaround.

**Disposition:** confirmed; the fix (a no-push CI job building `--target prod` and `--target
frontend-nginx`, or the equivalent Compose build) is executable and names the deployable targets.

```text
.github/workflows/ci.yml
87:      - name: Build the checked-out tools image
91:            build tools
163:        run: docker compose -p mkobi-test -f docker/docker-compose.test.yml build test-migrate test-app
239:        run: docker compose -p mkobi-test -f docker/docker-compose.test.yml build test-app

docker/docker-compose.yml
72:      target: prod
294:      target: prod
461:      target: frontend-nginx
```
*(supports: the gate builds the dev and test stages only; the deployable stages are built by no workflow)*

### OPS-025 — [MEDIUM] — CONFIRMED

**Anchor:** `docs/10-deployment/deployment.md::"Instrumentation gap (filed, not built)."` and
`docker/docker-compose.yml::rq-worker` resolve. **Disambiguator:** `queue depth` occurs inside the
documented gap. **Checked:** static.

**Re-derived:** `pyproject.toml` and `uv.lock` contain no Prometheus, OpenTelemetry, StatsD, Sentry
or Datadog dependency (search exit 1); `src/` exposes no `/metrics` or exporter path. The worker
healthcheck checks registration and heartbeat freshness and states in its own comment that it "does
not verify which queue the worker consumes". The guide records the gap (lines 911–913) and warns that
the queue-depth alert reads zero (lines 938–939).

**Band:** MEDIUM retained: the state is survivable by inspecting Redis by hand, and the documents
record the gap; it is a live blind spot rather than documentation drift.

**Disposition:** confirmed; the fix names the metric and the probe change but not an exporter
library. The mechanism is valid; the execution plan must choose the scrape/push mechanism before it
can be scheduled.

```text
docs/10-deployment/deployment.md
911:**Instrumentation gap (filed, not built).** There is an objective — observing
913:queue depth, pool utilisation and per-tier memory headroom — that **nothing
938:**The queue-depth alert reads zero, and that is a known gap, not a healthy
939:signal.** No component emits a queue-depth metric.

docker/docker-compose.yml
406:      # when the worker is dead, wedged or in a startup retry. This checks that a
408:      # live worker with a fresh heartbeat is registered; it does not verify which
409:      # queue the worker consumes - that agreement is pinned by the shared

rg -n -i "prometheus|opentelemetry|statsd|sentry|datadog" pyproject.toml uv.lock
exit=1
```
*(supports: no metric series exists and the worker probe does not inspect consumption)*

### OPS-026 — [MEDIUM] — CONFIRMED (cause corrected)

**Anchor:** `alembic.ini::"formatter = generic"` and `alembic/env.py::fileConfig` resolve.
**Disambiguator:** `formatter = generic` occurs at line 146. **Checked:** static, plus a
logging-propagation probe of the exact `alembic.ini` tree.

**Re-derived:** `alembic/env.py` calls `fileConfig(config.config_file_name)`, which installs the
`alembic.ini` tree: a single `StreamHandler(sys.stderr)` with `formatter = generic`, root at
`WARNING`, `[logger_alembic]` at `INFO` with an empty handler list. The `migrate` service runs
`alembic upgrade head` and its only logging setup is that call, so its stream is plain text, not the
JSON `app` and `rq-worker` emit. That part of the finding is confirmed.

**Adjustment recorded:** the asserted cause is false. A logger with no handlers propagates to the
root's handlers without re-checking the root logger's level, so `[logger_alembic]`'s `INFO` records
are not filtered by `root = WARNING`. The probe printed
`INFO  [alembic.runtime.migration] Running upgrade abc -> def` through the generic formatter. The
input's impact clause "the successful `Upgrade … done` progress is suppressed entirely" is therefore
wrong; the progress line is emitted, in plain text. The defect that survives is narrower: the
migrator's lines are not structured and carry no timestamp or service field, so a JSON-only collector
loses them.

**Band:** MEDIUM retained. The loss is on the failure path, and an operator reading
`docker compose logs migrate` still sees the text; it is not LOW because the stream is a deployed
path, and not HIGH because the text is not hidden.

**Disposition:** confirmed with the cause corrected. The first recommended fix (call `setup_logging`
and skip `fileConfig`) is clean; the second (add `handlers = console` to `[logger_alembic]`) must also
set `propagate = 0` or it will duplicate every line at the root handler.

```text
alembic.ini
127:[logger_root]
128:level = WARNING
129:handlers = console
137:[logger_alembic]
138:level = INFO
139:handlers =
146:formatter = generic
149:format = %(levelname)-5.5s [%(name)s] %(message)s

probe (same tree via logging.config.fileConfig)
INFO  [alembic.runtime.migration] Running upgrade abc -> def
WARNI [alembic.runtime.migration] a warning line
```
*(supports: the stream is plain text; INFO propagates and is not suppressed by the root level)*

### OPS-027 — [MEDIUM] — CONFIRMED (reproduced)

**Anchor:** `docs/11-guides/docker.md::"would crash the container"` and
`docker/docker-compose.yml::"image: mkobi/nginx:${IMAGE_TAG:-local}"` resolve. **Disambiguator:** the
exact phrase occurs at line 539. **Checked:** ran; the pinned edge image was started under the
option the guide says would crash it.

**Re-derived:** `app`, `rq-worker` and `migrate` each declare
`security_opt: [no-new-privileges:true]`; the `nginx` service declares neither `security_opt` nor
`cap_drop` (the resolved model reports both `null`). The guide's justification — the official image
"uses `setuid` internally … `security_opt: no-new-privileges:true` would crash the container" — is
false. The current edge image (`mkobi/nginx:codex-c01-233-dec05`, nginx 1.30.8) starts its master and
workers under `--security-opt no-new-privileges:true` and stays up. `no_new_privs` denies privilege
gained by `execve` of a setuid binary; it does not deny a root process calling `setuid()` to drop
privileges, which is what nginx does.

**Band:** MEDIUM retained: a hardening gap with a one-line fix on the internet-facing tier, with no
observed privilege path because the filesystem is read-only and no capability expands.

**Disposition:** confirmed; adding `security_opt` to `nginx` is executable. The guide's note should
be rewritten around the real constraint (`cap_drop: ALL` needs `CAP_NET_BIND_SERVICE` for port 80),
not `no-new-privileges`.

```text
docs/11-guides/docker.md
537:> **Note on `no-new-privileges`:** the official `nginx` image uses `setuid`
538:> internally to drop from root to the `nginx` user, so
539:> `security_opt: no-new-privileges:true` would crash the container.

docker run -d --security-opt no-new-privileges:true --entrypoint nginx mkobi/nginx:codex-c01-233-dec05 -g "daemon off;"
... nginx/1.30.8 ... start worker processes ...
opsval_nnp Up 4 seconds
```
*(supports: the shipped edge runs normally under the option the guide says is fatal)*

### OPS-028 — [MEDIUM] — CONFIRMED

**Anchor:** `docker/Dockerfile::"build-essential"` and `docker/Dockerfile::"apt-get install"` resolve.
**Disambiguator:** `build-essential` occurs in the first `apt-get install` block. **Checked:** static.

**Re-derived:** every `FROM` is digest-pinned and the `uv` installer is SHA-256-verified, but three
stages run `apt-get update && apt-get install -y --no-install-recommends …` with no version pins
(lines 60, 109, 179). The Dockerfile itself states the rationale that "a floating tag is not a
reproducible build input". The scheduled scan invokes `run_dependency_scan.py` with `--output` only
(lines 84, 111, 251); the script's `-Images/--images` option is never supplied by a workflow, so only
the lockfiles are scanned. Renovate's `docker` datasource is disabled (`renovate.json` 85–88).

**Band:** MEDIUM retained: the OS layer is neither reproducible nor continuously monitored, but the
base is digest-pinned and APT signatures still enforce integrity, so the effect is bounded.

**Disposition:** confirmed; both recommended paths (pin the APT layer or drop the reproducibility
claim, and add the built image references to the scheduled scan) are executable.

```text
docker/Dockerfile
60:RUN apt-get update && apt-get install -y --no-install-recommends \
109:RUN apt-get update && apt-get install -y --no-install-recommends \
179:RUN apt-get update && apt-get install -y --no-install-recommends \

.github/workflows/dependency-maintenance.yml
251:          python3 .ai/tools/run_dependency_scan.py \
252:            --output "${RUNNER_TEMP}/daily-scan" 2>&1 \

renovate.json
85:      "description": "Base runtime and deployment image tags are disabled ...
88:        "docker"
```
*(supports: the OS package layer floats at build time; the scheduled scan never receives an image reference)*

### OPS-029 — [LOW] — CONFIRMED (reproduced)

**Anchor:** `docs/10-deployment/deployment.md::"git checkout HEAD~1 -- .env"` and
`docs/10-deployment/security-checklist.md::"exec app uv run pytest tests/"` resolve.
**Disambiguator:** `git checkout HEAD~1 -- .env` occurs at line 1041. **Checked:** ran; the `git`
command was reproduced.

**Re-derived:** `.env` is ignored by `.gitignore` (line 159) and tracked by nothing;
`git ls-files --error-unmatch .env` fails with `pathspec '.env' did not match any file(s) known to
git`. The security checklist's first snippet uses `exec app`, while
`docker/docker-compose.test.yml` defines `test-app` (and `test-migrate`, `test-db`, `test-redis`); the
checklist's own second snippet already uses the correct `test-app`.

**Band:** LOW retained: both steps fail immediately and visibly, and each has an obvious substitute;
no runtime consequence today.

**Disposition:** confirmed; documentation-only correction, no code change.

```text
.gitignore
159:.env

git ls-files --error-unmatch .env
error: pathspec '.env' did not match any file(s) known to git
Did you forget to 'git add'?

docs/10-deployment/security-checklist.md
166:docker compose -f docker/docker-compose.test.yml exec app uv run pytest tests/
169:docker compose -f docker/docker-compose.test.yml exec test-app /app/.venv/bin/pytest tests/

docker/docker-compose.test.yml services
test-db, test-redis, test-migrate, test-app
```
*(supports: the rollback step cannot succeed and the checklist names a service the test compose does not define)*

## Validation-Level Findings

### VAL-10-101 — [LOW] Template and phase-output paths in the audit contract do not resolve in this checkpoint

**Observation:** the phase-10 file and the phase-99 output contract name
`.ai/audit/templates/audit-findings.md`; that path does not exist in this tree. The template actually
used, as the task supplied, is `.codex/templates/audit-findings.md`. The template's own
`severity_taxonomy` example points at `.codex/audit-phases.md{NN}-audit-{phase-name}.md`, which also
does not exist; the raw report correctly uses
`.kilo/commands/audit/phases/10-audit-production-ops.md#severity-taxonomy`. The template's phase-99
comment points at `.agents/skills/99-validate/references/workflow.md`, absent in this checkpoint; the
approved legacy `.kilo/commands/audit/phases/99-audit-validate.md` was used instead. This is exactly
the migration seam the task's infrastructure note describes.

**Band:** LOW: metadata that does not resolve, with no remediation consequence today; the report and
this validation both resolved the live paths.

**Disposition:** recorded, not repaired. The template and phase files must not be edited from a
per-phase validation run. A follow-up should reconcile the `.ai` / `.codex` / `.agents` paths once the
migration settles.

### VAL-10-102 — [LOW] Two supporting sub-claims do not reproduce; both primary findings survive

**Observation:** `OPS-022` states that a production host "set up as the guide instructs has no `.env`
at all". The guide tells the operator to create `.env` from `.env.example` (lines 237–240), and that
template carries `DATABASE__ADMIN_PASSWORD`, so the pre-flight passes on that path. `OPS-026` states
that `[logger_alembic]`'s `INFO` level is filtered by `root = WARNING` and that the `Running upgrade`
progress is suppressed; the propagation probe shows the opposite. In both cases the primary defect —
a development-bound backup entry point, and a non-structured migrator stream — is confirmed, and the
band is unchanged.

**Band:** LOW: wording and a false supporting cause with no remediation consequence; no audited
finding is displaced.

**Disposition:** recorded, not repaired. The raw report is not edited; the corrections live in the
`OPS-022` and `OPS-026` adjudications above.

### VAL-10-103 — [LOW] Two `ran` fences show less than the claim they support

**Observation:** the shared template's fourth gate requires every "we ran X" claim to carry its output
in the fence below it. `OPS-017`'s `Repro` step 2 (the `SpooledTemporaryFile` rollover) has no fence,
and `OPS-019`'s `Repro` asserts that `APP__COOKIE_SECURE` appears in no resolved environment while its
only fence shows the published-port fragment. This validation re-derived both claims — the parser's
`spool_max_size = 1048576` and the resolved model's absent `APP__COOKIE_SECURE` — so the defect is
presentational, not substantive.

**Band:** LOW: a template mandate unmet with no remediation consequence.

**Disposition:** recorded, not repaired. If the raw report is reused as evidence, append the
`config --format json` and parser probes to its Appendix.

## Rejected and Merged Findings

**Rejected:** none. **Merged:** none. No two findings share a root cause. `OPS-018`, `OPS-021` and
`OPS-022` are one subsystem but three independent defects (destination, cadence, entry point);
`OPS-024` and `OPS-028` are adjacent image-provenance concerns; `OPS-019` and `OPS-027` are two
edits to one service block with different subjects. The seam check found zero findings outside the
input's own declared scope: all thirteen fall inside the deployed composition, artifact provenance,
controls, restart, health, edge, backup, operator-signal or operational-corpus surfaces the `Scope`
paragraph names.

## Cross-Finding Analysis

- **Namespace ruling (phase 99 block 7).** Phase 10 declares `OPS-` in its own Report Output; the raw
  report mints `OPS-017`–`OPS-029`. The in-source markers are `OPS-002`, `OPS-003`, `OPS-005`–
  `OPS-009` and `OPS-013`–`OPS-016` in `docs/SPEC.md`, `Makefile.ps1`, `docs/03-processing/task-queue.md`,
  `docs/11-guides/task-queue-migration.md`, `tests/test_config.py`, `docker/docker-compose.yml` and
  `docker/Dockerfile`. There is no `OPS-001`, `OPS-004` or `OPS-010`–`OPS-012`; the maximum is
  `OPS-016`, so `OPS-017` is the correct next identifier and there is no collision. The compound form
  is the front-matter phase value `10` paired with `OPS`; the template enumerates no prefixes. Ruling:
  the run reuses the declared namespace and mints no second one. The in-source markers are load-bearing
  provenance (for example `OPS-003` / `VAL-10-006` for the edge-bundle ruling, `OPS-006`–`OPS-016` in
  the configuration tests) to be retained or migrated by a follow-up, not retired here. The `VAL-10-`
  namespace already in source (`VAL-10-003`, `VAL-10-006`) is not reused; this report mints from
  `VAL-10-101`, the block phase 09 used for the same reason.
- **Cross-phase ownership (block 6).** Phase 15 (`SEC-202`) explicitly defers the trusted-proxy value
  to phase 10 (`OPS-020`) and cites it; no conflicting verdict. Phase 11 (`PERF-209`) overlaps the
  missing metrics surface but claims the latency instrument and load profile, not the exporter
  (`OPS-025`); the two reports agree. Phase 08 owns production-code convention; `OPS-026` files the
  deployed-path log consequence block 12 assigns to phase 10, and phase 08 filed no alembic-logging
  finding. Phase 04 recorded the `FORWARDED_ALLOW_IPS` mismatch as accepted and phase 07 recorded it
  as unverified, both because the subnet was not observable on their host; phase 10 observed it
  (`172.18.0.0/16`) and graded the coupling, which is a completion, not a contradiction. `OPS-017` is adjacent to, not the same as,
  `TOPO-201` (phase 01) and `ART-201` (phase 06): those report the per-user `platformdirs` residence,
  this reports the multipart spool. Phase 06 itself states that the backup story belongs to phase 10.
  No two phases reach opposite conclusions about one subject; the seam check found zero out-of-scope
  findings.
- **Shared angles (block 11).** Phase 10 binds the vacuous-control angle in its block 3, in the
  deployed-surface form; the binding still asks the three questions (does the control exist, what
  scope does it declare, what did it examine, and separately did it decide anything). `OPS-025` is the
  clean instance: the worker probe exists, is consumed by Docker, and examines registration/heartbeat
  rather than queue consumption, so it is green over zero work. `OPS-024` and `OPS-021` apply the same
  angle to the build gate and the absent scheduler. Phase 10 does not bind the cross-resource
  side-effect angle by name; `OPS-018` is an instance of it, but no claim is made that the phase owns
  the definition, so the "bound by a phase that does not bind it" defect does not arise.
- **Template conformance (block 8).** All seven front-matter fields are present and honest:
  `report_status` is `draft`, `code_ref` matches HEAD, `id_prefix` is `OPS`, and `severity_taxonomy`
  resolves to the phase-10 file. All thirteen findings carry the per-finding fields (`Anchor`,
  `Disambiguator`, `Checked`, `Why this band`, `Problem`, `Repro` where `Checked: ran`, `Impact`,
  `Root cause`, `Fix`, `Verify`, `Related`); no field is omitted or renamed. The anchor rule is met in
  the `path::Symbol` / `path::"exact token"` form; no locator carries a line number, and all 30
  anchors resolve. The empty-state string is not applicable (thirteen findings). The defects recorded
  are `VAL-10-101` (paths that do not resolve), `VAL-10-102` (two false sub-claims) and `VAL-10-103`
  (two thin fences); none is repaired here.
- **Grade against the rubric (block 3).** All thirteen bands reproduce against phase 10's taxonomy;
  no re-grade is applied. `OPS-017` HIGH (advertised ceiling unreachable, `/health` blind; CRITICAL
  considered and rejected), `OPS-018` HIGH (protection does not survive the loss it exists for),
  `OPS-019` HIGH (installation-wide, health-silent session loss; CRITICAL considered and rejected),
  `OPS-020` HIGH (band boundary: fail-safe globally stricter control, but total auth-surface blast
  radius; MEDIUM considered and rejected), the eight MEDIUMs match "degraded operability with a
  workaround", and `OPS-029` matches "documentation drift with no runtime consequence today". The empty
  CRITICAL band is a valid outcome.
- **Input rests on its declared blocks (block 9).** Every finding maps to a named block: `OPS-017`
  (1, 7), `OPS-018` (10), `OPS-019` (9), `OPS-020` (9), `OPS-021` (10, 13), `OPS-022` (13), `OPS-023`
  (6, 9), `OPS-024` (4), `OPS-025` (12), `OPS-026` (12), `OPS-027` (1), `OPS-028` (2), `OPS-029` (13).
  No finding arises from an angle the declared blocks do not name.

## Fix Order and Roadmap

The input's order is executable and is retained with four corrections.

- **Dependencies:** `OPS-022` before `OPS-021` (scheduling a target that cannot run on the production
  host would fail nightly); `OPS-024` before `OPS-028`'s scan extension (there must be a built image
  for the scan job to name); decide `OPS-019`'s transport strategy before editing either `OPS-019` or
  `OPS-027`, since both touch the same `nginx` service block and guide page.
- **Correction 1 — backup destination is a family parameter.** `OPS-018`'s fix must parameterise the
  destination used by `Invoke-Backup`, `Invoke-Restore`, `Invoke-RehearseRestore` and
  `Invoke-PruneBackups`; all four read `$BackupDir`. "Refuse a destination inside `$CheckoutRoot`"
  also changes the current default `./backups/`, so the help text (lines 385, 389), the rehearsal
  pairing and the docs must change in the same pass.
- **Correction 2 — `OPS-017` is necessary but not sufficient for legacy uploads.** It restores
  managed uploads above 1 MiB; legacy uploads still fail on `get_user_temp_dir` until `TOPO-201`
  (phase 01) / `ART-201` (phase 06) land. Schedule the two against one acceptance run.
- **Correction 3 — `OPS-019` is not one change.** It offers two mutually exclusive remediations.
  Choose "TLS in the edge" or "external terminator plus a declared `APP__COOKIE_SECURE`" before
  dispatching work; the choice determines whether `OPS-027`'s doc correction and the edge healthcheck
  change.
- **Correction 4 — `OPS-020`'s subnet is a maintenance action.** Declaring `ipam` in
  `networks.default` recreates the network and therefore every container on it. Set
  `FORWARDED_ALLOW_IPS` from the same value (or fail production startup on a mismatch) and schedule
  the recreation, not an in-place reload.
- **Merge candidates:** `OPS-018`, `OPS-021`, `OPS-022` are one change set (destination, cadence,
  entry point); `OPS-024` and `OPS-028` are one image-provenance set; `OPS-019` and `OPS-027` are two
  edits to one service block. Confirmed.
- **Conflicting evidence:** none. `OPS-019`'s two alternatives are a product decision, not a conflict
  between findings. `OPS-026`'s false sub-claim is corrected, not carried.
- **Cross-phase conflicts:** none. The ownership notes in Cross-Finding Analysis above are
  cross-references, not conflicts.

## Rollout Safety

| Finding | What the fix disturbs | What must stay green |
|---|---|---|
| OPS-017 | `app` restart; a new `TMPDIR` path under `app_data`; the B07 overlay's identical value | `test_rq_worker_is_read_only_with_tmpfs_in_both_tiers`; `test_app_boundary_is_unchanged`; the new `test_app_service_provides_a_writable_temp_dir` |
| OPS-018 | The default `./backups/` destination; `restore`, `rehearse-restore`, `prune-backups`; help and docs | The new destination test; the rehearsal pairing by stamp; the `prune` retention filter |
| OPS-019 | The published surface and the edge healthcheck; the cookie's `Secure` requirement | `tests/test_nginx_edge_listener.py`; the edge `wget --spider` probe on the announced transport |
| OPS-020 | The Compose network (recreated, all containers); settings startup in production | The configuration-tier tests; the new subnet/trusted-proxy test; `_rate_limit_keys` unit tests |
| OPS-021 | A host scheduler or workflow; a new age check | The new RPO-age test; `backup`/`restore` unchanged |
| OPS-022 | `Invoke-Backup` parameterisation; the isolated-worktree provisioning path | `test_backup_target_runs_against_the_production_compose_set`; the `test_makefile_*` guards on the host |
| OPS-023 | nginx name resolution; the rendered config | `tests/test_nginx_edge_listener.py` (CSP, listeners); the edge healthcheck |
| OPS-024 | CI runtime and build minutes; the Docker layer cache | Every existing PR check; a no-push build of `prod` and `frontend-nginx` |
| OPS-025 | A new exporter dependency and scrape/push path; the worker probe | The health contract tests; the new queue-depth/stall test |
| OPS-026 | `migrate` logging; a second handler if the `alembic.ini` path is chosen | The new structured-log test; the migration gate and `alembic check` |
| OPS-027 | The `nginx` service block; the guide note | `tests/test_nginx_edge_listener.py`; the edge healthcheck; `no-new-privileges` on the other three services |
| OPS-028 | Image build inputs and the scheduled scan's inputs | The dependency-maintenance workflow; the new pin/scan test |
| OPS-029 | Documentation only | None |

## Execution Validation

All thirteen fixes name a target symbol or exact token, and all thirteen `Verify:` values name a new
test. Execution readiness is qualified by four conditions.

- **`OPS-017` is ready now.** The target (`docker/docker-compose.yml::app.environment`) exists, the
  value is the B07 posture, and the assertion belongs beside the existing worker-pairing test. It
  fixes managed uploads above 1 MiB; it does not fix legacy uploads (`TOPO-201` / `ART-201`).
- **`OPS-018` must be dispatched as the backup family, not one function.** The destination parameter
  is read by four targets, and refusing an in-checkout path changes the default `./backups/` and the
  help/docs. Applying it to `Invoke-Backup` alone leaves `restore` and `rehearse-restore` reading the
  old root.
- **`OPS-019` and `OPS-020` each offer alternatives.** `OPS-019` needs a product decision before a
  task is executable; `OPS-020` has a single-source path (explicit `ipam` plus one shared value) that
  is preferable to the startup guard, and its network recreation is disruptive.
- **`OPS-022`, `OPS-025`, `OPS-026`, `OPS-028` need one implementation choice each.** `OPS-022` must
  preserve the isolated-worktree provisioning (`Initialize-EnvFile` runs only when `$Stack.Isolated`)
  and add a production invocation that bypasses `Assert-DevEnv`'s development credential list;
  `OPS-025` must name the exporter mechanism; `OPS-026`'s second option must set `propagate = 0` to
  avoid duplicate lines (the first option is clean); `OPS-028` must choose "pin the APT layer" or
  "drop the reproducibility claim", and add the image references to the scan.
- **Order:** `OPS-022` before `OPS-021`; `OPS-024` before `OPS-028`'s scan extension; the `OPS-019`
  decision before `OPS-019`/`OPS-027` edits.

## Warnings

- `OPS-017`'s remediation restores managed uploads above 1 MiB only. The legacy path remains broken by
  the per-user residence defect reported as `TOPO-201` (phase 01) and `ART-201` (phase 06). An
  acceptance run that fixes only `OPS-017` will still reject legacy imports.
- `OPS-021`'s "retention removes the last good sets" consequence assumes `prune-backups` is run;
  neither the backup nor the prune is scheduled. The primary defect (no nominal interval) does not
  depend on that assumption.
- `OPS-026`'s asserted cause and its "progress is suppressed" impact are false. The migrator's stream
  is plain text, not JSON; do not cite the suppression claim in remediation or release notes.
- `OPS-022`'s premise that a production host has no `.env` is overstated. The guide tells the
  operator to create `.env` from `.env.example`; the failure is limited to the
  `docker/.env.production` path. The fix is still the right one.
- `OPS-019`'s recommendation is substantiated but not executable as a single change; it needs the
  transport decision first.
- `OPS-020` is a band-boundary HIGH: the degeneration is fail-safe with respect to admissions but
  total on the authentication surface. If resource is constrained, it should not be silently demoted.
- The audit contract's template and phase-output paths do not resolve in this checkpoint
  (`VAL-10-101`); the report and this validation used the live paths.
- Changing the backup default destination (`OPS-018`) will break the documented `./backups/` path and
  the `rehearse-restore` stamp pairing unless all four targets and the docs move together.

## Required Fixes

No audited finding requires correction before remediation. The only audit-output defects are
`VAL-10-101` (paths that do not resolve), `VAL-10-102` (two false sub-claims, corrected in the
adjudications above) and `VAL-10-103` (two thin fences). They are recorded, not repaired; the raw
findings report is not edited by this validation. If the raw report is reused as evidence, append the
`docker compose config --format json` and parser probes to its Appendix.

## Advisory Recommendations

- Make the Compose subnet and `FORWARDED_ALLOW_IPS` one derived value (explicit `ipam` plus
  interpolation, or a startup guard), so the two tiers cannot drift again.
- Parameterise the backup destination once and share it across `backup`, `restore`,
  `rehearse-restore` and `prune-backups`; make the off-host transfer part of the same target.
- Choose one TLS strategy and encode it in both the edge template and the Compose environment map;
  if TLS stays external, declare `APP__COOKIE_SECURE` in the base file and state the terminator
  requirement in the deployment guide.
- Add the `prod` and `frontend-nginx` builds to CI before extending the scheduled scan's inputs, so
  the scan names an artefact the gate actually produced.
- Use one structured logging setup for Alembic (skip `fileConfig` and call the application's
  `setup_logging`); avoid the duplicate-handler trap in the alternative.
- Pin the APT layer or drop the reproducibility claim; add the built `mkobi/app`, `mkobi/rq-worker`
  and `mkobi/nginx` references to the scheduled scan.
- Publish queue depth and worker registration as a scraped series, and make the worker probe fail
  when the queue is non-empty and no job has completed within a configured window.
- Correct the two documented command steps in `OPS-029`; the code is correct and the documentation is
  the load-bearing artefact there.

## Appendices

### Appendix A — Reproductions performed by this validation

```text
1. OPS-017 (container posture and parser):
   docker compose -p opsval --profile production --env-file <tmp> -f docker/docker-compose.yml config --format json
   -> app.read_only=True; app.tmpfs=null; app.TMPDIR=; app.UPLOAD__TEMP_DIR=/app/data/tmp_uploads
   docker run --rm --read-only -v <vol>:/app/data --entrypoint /app/.venv/bin/python mkobi/app:codex-c01-233-dec05 -c "import tempfile; print(tempfile.gettempdir())"
   -> FileNotFoundError: [Errno 2] No usable temporary directory found in ['/tmp','/var/tmp','/usr/tmp','/app']
   same with -e TMPDIR=/app/data/tmp_uploads
   -> gettempdir= /app/data/tmp_uploads
   installed parser:
   -> starlette 1.3.1; MultiPartParser.spool_max_size = 1048576

2. OPS-020 (subnet and trusted-proxy default):
   docker network inspect mkobi_default --format "{{range .IPAM.Config}}{{.Subnet}}{{end}}"
   -> 172.18.0.0/16
   docker compose ... config --format json
   -> FORWARDED_ALLOW_IPS = 172.21.0.0/16

3. OPS-027 (edge under no-new-privileges):
   docker run -d --security-opt no-new-privileges:true --entrypoint nginx mkobi/nginx:codex-c01-233-dec05 -g "daemon off;"
   -> nginx/1.30.8; master and workers start; container Up

4. OPS-026 (logging propagation, same tree as alembic.ini):
   logging.config.fileConfig(<ini with root=WARNING/console, alembic=INFO/handlers empty>)
   logger = logging.getLogger('alembic.runtime.migration'); logger.info('Running upgrade abc -> def')
   -> INFO  [alembic.runtime.migration] Running upgrade abc -> def
   -> WARNI [alembic.runtime.migration] a warning line

5. OPS-029 (untracked .env):
   git ls-files --error-unmatch .env
   -> error: pathspec '.env' did not match any file(s) known to git

6. Production model (Appendix A of the raw report):
   docker compose ... config --services
   -> redis, db, migrate, rq-worker, app, nginx
   nginx.ports = {"mode":"ingress","target":80,"published":"80","protocol":"tcp"}
   app.env.has_COOKIE_SECURE = False
   nginx.security_opt = null; nginx.cap_drop = null
```

### Appendix B — Coverage ledger (residual footer)

| Phase-99 block | Items examined | Result |
|---|---|---|
| 1. Claim re-derived from the executing path | 13 findings, 30 anchors, 13 disambiguators | 30/30 anchors resolve; 13/13 claims re-derived; `OPS-022` premise and `OPS-026` cause corrected |
| 2. Vacuous-control angle and bindings | worker probe, CI build gate, backup scheduler, scheduled scan | 4 controls; two green over zero deployable items (CI build gate, worker probe); the binding keeps the three questions |
| 3. Grade against the audited rubric | 13 findings against 4 bands | 13/13 bands reproduce; 0 re-grades; the empty CRITICAL band is valid |
| 4. Which side moves | 13 findings; specification/documentation corpus | 12 code/config/process defects; 1 `DOC-UPDATE` (`OPS-029`); 0 re-typed, 0 merged |
| 5. Recommendation executable | 13 fixes and 13 verify targets | 13/13 targets resolve; `OPS-019` and `OPS-020` need a decision; `OPS-025`, `OPS-026`, `OPS-028` need a mechanism choice |
| 6. Cross-phase conflict, ownership, seam | 13 findings vs 15 raw siblings and 9 validated reports | 0 conflicts; 5 cross-references; 0 seam defects |
| 7. Finding-ID namespace | 1 prefix, 13 IDs, 11 in-source markers, 16 phase prefixes | `OPS-` unique; `OPS-017` follows the maximum `OPS-016`; 0 collision; `VAL-10-101+` avoids the existing `VAL-10-003`/`006` |
| 8. Shared findings template | 7 front-matter fields, 11 per-finding fields x 13, 1 empty-state rule | fields present; 30 anchors, no line-number locators; 3 `VAL-` defects |
| 9. Input rests on its declared blocks | 13 findings | 13/13 map to declared blocks (1, 2, 4, 6, 7, 9, 10, 12, 13); 0 findings from an unnamed angle |
| 10. Validated report as an artefact | 13 verdicts, 1 tally, 13 preserved IDs, 3 `VAL-` items | tally matches the per-finding verdicts; IDs preserved; `OPS-` and `VAL-` kept in separate sections |
| 11. Shared angles | vacuous-control and cross-resource side-effect definitions | vacuous-control bound once by phase 10 in the deployed-surface form; phase 10 makes no binding claim on the side-effect angle |

### Appendix C — Unsettled claims and limits

| Item | Reason | Effect on the verdict |
|---|---|---|
| `OPS-019` browser discard of a `Secure` cookie over HTTP | no browser was driven against a real hostname | none; the platform contract and the project's own guide establish the mechanism |
| `OPS-023` 502 after `app` recreation | no stack was recreated behind the edge | none; nginx's one-time name resolution is the executing path |
| `OPS-021` backup/restore execution | `backup`, `restore`, `rehearse-restore` and `prune-backups` were read, not run | none; the absence of a scheduler is confirmed from `.github` |
| `OPS-018` off-host transfer absence | established by repository search, not a host-inventory audit | none; no transfer exists in the tree the report describes |
| `OPS-020` resulting rate-limit key | the application was not started | none; the subnet was observed and the key path was read |
| `OPS-024` / `OPS-028` image builds | no `prod` / `frontend-nginx` build was executed | none; the workflow and Dockerfile inputs were read |
| `OPS-026` full `migrate` invocation | no stack was started; the logging tree was replicated exactly | none; non-JSON output is confirmed and the suppression claim is refuted |

**Unsettled findings:** 0. **Not substantiated:** 0. **Rejected:** 0. **Merged:** 0.
**Re-graded:** 0. **Confirmed:** 13 (2 with a recorded adjustment: `OPS-022`, `OPS-026`).

### Appendix D — Anchor resolution inventory

| Finding | Anchors | Disambiguator | Resolved |
|---|---|---|---|
| OPS-017 | 4 | `read_only` | yes |
| OPS-018 | 2 | `$BackupDir` | yes |
| OPS-019 | 3 | `listen 80` | yes |
| OPS-020 | 2 | `172.21.0.0/16` | yes |
| OPS-021 | 2 | `because backups run daily` | yes |
| OPS-022 | 3 | `@DevCompose` | yes |
| OPS-023 | 2 | `proxy_pass http://app` | yes |
| OPS-024 | 2 | `build tools` | yes |
| OPS-025 | 2 | `queue depth` | yes |
| OPS-026 | 2 | `formatter = generic` | yes |
| OPS-027 | 2 | `would crash the container` | yes |
| OPS-028 | 2 | `build-essential` | yes |
| OPS-029 | 2 | `git checkout HEAD~1 -- .env` | yes |
| **Total** | **30** | **13** | **30/30** |

