---
phase: "10"
phase_name: "production-ops"
id_prefix: "OPS"
mode: "problems-only"
report_status: "draft"
severity_taxonomy: ".kilo/commands/audit/phases/10-audit-production-ops.md#severity-taxonomy"
code_ref: "d7ff8516"
---

# Audit Findings — Production Operations

## Summary

Thirteen findings, four of them HIGH. The most consequential are that a documented
production deployment cannot accept an uploaded file larger than one megabyte, that
the daily backup the recovery objective depends on is neither scheduled nor stored
anywhere the loss it guards against would spare, and that the edge serves no
encrypted transport while the session credential is configured to require one. In
each case the deployed system keeps reporting itself healthy while a primary user
journey is unavailable, and nothing an operator watches distinguishes that state
from an idle one.

## Scope

**Examined:** the merged Compose definition (base, development overlay and the B07
overlay), resolved with `docker compose config`; the multi-stage Dockerfile and its
external build inputs; the nginx edge configuration and render entrypoint; the
container healthchecks and the `/health` and `/health/detailed` contract; the Redis
key families (revocation markers, rate-limit counters, reconciler lease, RQ
registry) and their lifetimes; the backup, restore, rehearsal and prune targets in
`Makefile.ps1`; the CI and dependency-maintenance workflows; the deployment,
health, Docker-guide and security-checklist corpus.

**Tools:** `docker compose config`, `docker network inspect`, `docker run` inside the
built application and edge images, `rg`, `git ls-files`, `Get-Content`.

**Not verified:** no production stack was started, so no HTTP request was executed
against a deployed upload, refresh or probe path; the browser behaviour of a
`Secure` cookie over plain HTTP is established statically and from the project's own
documentation, not observed in a browser; `backup`, `restore`, `rehearse-restore`
and `prune-backups` were read, not run, because each writes into this checkout or a
shared stack; GitHub branch protection and repository settings are server-side and
are not visible in this tree; alerts and notification channels outside the
repository could not be inspected. Identifier space: `OPS-002` … `OPS-016` are
already referenced by shipped source, tests and documents (see Appendix C), so
numbering here continues at `OPS-017` rather than restarting at `OPS-001`.

## Findings

| ID | Severity | Anchor | Title |
|---|---|---|---|
| OPS-017 | HIGH | `docker/docker-compose.yml::app` | Production API container has no writable temp directory; uploads above 1 MiB fail in the parser |
| OPS-018 | HIGH | `Makefile.ps1::Invoke-Backup` | Backup artefacts are written inside the checkout, so the loss they exist for destroys them |
| OPS-019 | HIGH | `docker/nginx/nginx.conf.template::"listen 80;"` | Edge serves no TLS while the refresh credential is `Secure` by default in production |
| OPS-020 | HIGH | `docker/docker-compose.yml::"FORWARDED_ALLOW_IPS"` | Trusted-proxy default does not match the Compose network; per-peer limits collapse into one global bucket |
| OPS-021 | MEDIUM | `docs/10-deployment/deployment.md::"because backups run daily"` | Nothing schedules the backup; a stopped job is indistinguishable from a healthy one |
| OPS-022 | MEDIUM | `Makefile.ps1::Invoke-Backup` | Documented production backup entry point is bound to the development stack and its env pre-flight |
| OPS-023 | MEDIUM | `docker/nginx/nginx.conf.template::"location /api {"` | Edge caches the application address and never re-resolves it after a deploy |
| OPS-024 | MEDIUM | `.github/workflows/ci.yml::"Build the checked-out tools image"` | No automated gate builds the production or edge image |
| OPS-025 | MEDIUM | `docs/10-deployment/deployment.md::"Instrumentation gap (filed, not built)."` | No metrics surface; queue depth and worker throughput are unobservable |
| OPS-026 | MEDIUM | `alembic.ini::"formatter = generic"` | Migrator log stream bypasses the structured formatter |
| OPS-027 | MEDIUM | `docs/11-guides/docker.md::"would crash the container"` | Edge omits `no-new-privileges` on the strength of a claim that is false |
| OPS-028 | MEDIUM | `docker/Dockerfile::"build-essential"` | Image OS layer floats at build time and is outside the scheduled scan |
| OPS-029 | LOW | `docs/10-deployment/deployment.md::"git checkout HEAD~1 -- .env"` | Two documented procedure steps fail as written |

#### OPS-017 — [HIGH] Production API container has no writable temp directory; uploads above 1 MiB fail in the parser

**Anchor:** `docker/docker-compose.yml::app`
**Anchor:** `docker/docker-compose.b07.override.yml::app.environment.TMPDIR`
**Anchor:** `src/mkobi/api/routes/ingestion_batches.py::upload_member`
**Anchor:** `src/mkobi/api/routes/upload.py::upload_file_endpoint`
**Disambiguator:** `read_only`
**Checked:** ran
**Why this band:** the shipped production definition cannot accept a single managed member or legacy upload above 1 MiB — the whole import capability, for every user — so the effect is total rather than partial. It is not CRITICAL because nothing is admitted that should be refused; it is not MEDIUM because no request in that size range succeeds, only those that fit in memory.
**Problem:** the `app` service runs with `read_only: true`, no `tmpfs`, and no `TMPDIR`, so the only writable path is the `app_data` volume at `/app/data`. The built image has no usable temporary directory (Python probes `/tmp`, `/var/tmp`, `/usr/tmp`, then the read-only working directory `/app`). FastAPI's `UploadFile` parameters are parsed by Starlette's multipart reader, which wraps every file part in `SpooledTemporaryFile(max_size=1 MiB)` and rolls over to a real temporary file past that size; the rollover raises `FileNotFoundError`. The B07 overlay sets `TMPDIR` for exactly this reason, so the approved managed-import deployment works, while the base "production" composition — the one the compose header and the deployment guide call production — does not.
**Repro:**
1. `docker run --rm --read-only -v opsaudit_appdata:/app/data --entrypoint /app/.venv/bin/python mkobi/app:codex-c01-233-dec05 -c "import tempfile; print(tempfile.gettempdir())"` → `FileNotFoundError: [Errno 2] No usable temporary directory found in ['/tmp', '/var/tmp', '/usr/tmp', '/app']`.
2. Same container posture, `SpooledTemporaryFile(max_size=1024)` then `write(b'x'*4096)` → rollover raises the same error from `tempfile.TemporaryFile`.
3. Same container with `-e TMPDIR=/app/data/tmp_uploads` → `gettempdir = /app/data/tmp_uploads` (the B07 posture).
**Impact:** in the base production stack every managed member upload and every legacy upload larger than 1 MiB fails before the route runs — an unhandled `FileNotFoundError` surfacing on the application's internal-error path — while a 100 MiB ceiling is advertised by `UPLOAD__MAX_FILE_SIZE_MB`, by the edge's `512m` body limit and by the documentation, and none of it is reachable. `/health` never exercises the parser, so the container reports healthy throughout.
**Root cause:** a filesystem restriction added to the `app` service without the writable-temp path that the same restriction requires for the multipart parser; the sibling `rq-worker` service carries both the restriction and `tmpfs: /tmp`, and the shipped test asserts that pairing for the worker only.
**Fix:** give the base `app` service the same writable temp path the B07 overlay already uses — `TMPDIR: /app/data/tmp_uploads` under `docker/docker-compose.yml::app.environment` — and assert it in `tests/test_config.py` alongside `test_rq_worker_is_read_only_with_tmpfs_in_both_tiers`.
**Verify:** new test needed: test_app_service_provides_a_writable_temp_dir
**Related:** OPS-022, OPS-028

**Evidence — `docker run … tempfile.gettempdir()` inside the built production image under the base posture** *(supports: "no usable temporary directory")*:
```text
Traceback (most recent call last):
  File "<string>", line 1, in <module>
  File "/usr/local/lib/python3.12/tempfile.py", line 315, in gettempdir
    return _os.fsdecode(_gettempdir())
  File "/usr/local/lib/python3.12/tempfile.py", line 223, in _get_default_tempdir
    raise FileNotFoundError(_errno.ENOENT,
FileNotFoundError: [Errno 2] No usable temporary directory found in ['/tmp', '/var/tmp', '/usr/tmp', '/app']
```

**Evidence — the same image with `TMPDIR` set, and the parser's spool size** *(supports: "the overlay is the only thing that makes the rollover work")*:
```text
gettempdir= /app/data/tmp_uploads
starlette 1.3.1
from tempfile import SpooledTemporaryFile
    spool_max_size = 1024 * 1024  # 1MB
            tempfile = SpooledTemporaryFile(max_size=self.spool_max_size)
```

#### OPS-018 — [HIGH] Backup artefacts are written inside the checkout, so the loss they exist for destroys them

**Anchor:** `Makefile.ps1::Invoke-Backup`
**Anchor:** `Makefile.ps1::"$BackupDir   = Join-Path $CheckoutRoot 'backups'"`
**Disambiguator:** `$BackupDir`
**Checked:** static
**Why this band:** the protection does not survive the operation it exists for — the phrase the phase's HIGH band names — because the only copy of every artefact lands on the same workstation and the same filesystem as the source tree. It is not CRITICAL because no admission decision depends on it; it is not MEDIUM because there is no partial protection left after a host loss.
**Problem:** `Invoke-Backup` writes the database dump, the cluster globals and the Redis snapshot into `$CheckoutRoot/backups`, which `.gitignore` excludes and nothing copies anywhere else. No target, workflow or documented step transfers the set off the host: the repository contains no remote, no object store, no second path. The three artefacts are the entire recovery set named by the deployment guide's RPO/RTO statement.
**Impact:** a lost laptop, a failed disk, a stolen machine or ransomware takes the database, the volumes and the backups in one event; the RPO of 24 h and the RTO of 4 h then describe data that no longer exists anywhere. The operator discovers this only at restore time, when the directory they were told to use is on the disk they were told it protects them from.
**Root cause:** the backup destination is a fixed child of the checkout root with no configurability and no off-host step, so the only place a copy is ever written is the machine being protected.
**Fix:** make the destination configurable in `Invoke-Backup` (a parameter or environment path) and refuse — not warn — a destination that resolves inside `$CheckoutRoot`; document the off-host transfer as part of the same target.
**Verify:** new test needed: test_backup_destination_outside_the_checkout
**Related:** OPS-021, OPS-022

**Evidence — the destination, and every artefact written into it** *(supports: "all three artefacts land under the checkout")*:
```text
$ rg -n "BackupDir" Makefile.ps1
205:$BackupDir   = Join-Path $CheckoutRoot 'backups'
2287:    if (-not (Test-Path $BackupDir)) {
2288:        New-Item -ItemType Directory -Path $BackupDir | Out-Null
2291:    $dest = Join-Path $BackupDir "bidb-$stamp.dump"
2312:    $globalsDest = Join-Path $BackupDir "bidb-$stamp.globals.sql"
2318:    $redisDest = Join-Path $BackupDir "bidb-$stamp.redis.rdb"
```
```text
$ rg -n "^backups/" .gitignore
258:backups/
```

#### OPS-019 — [HIGH] Edge serves no TLS while the refresh credential is `Secure` by default in production

**Anchor:** `docker/nginx/nginx.conf.template::"listen 80;"`
**Anchor:** `src/mkobi/config.py::AppSettings.cookie_secure`
**Anchor:** `src/mkobi/core/security.py::set_secure_cookie`
**Disambiguator:** `listen 80`
**Checked:** ran
**Why this band:** a configuration declares a transport requirement stricter than the only transport the deployed topology offers, and the credential that requires it never returns, so every session ends at the access token's lifetime — a continuous, installation-wide degradation of the primary flow rather than one path. It is not CRITICAL because the failure is closed (no session is accepted that should be refused) and no admission decision is bypassed; it is not MEDIUM because the loss is not confined to a path an operator would have to know to look for — it ends every session, for every user, on a schedule.
**Problem:** the only service that publishes a port is `nginx`, and it publishes `80` only. Its template listens on `listen 80;` and `listen [::]:80;`; the HTTPS server block is entirely commented out, no certificate path is mounted anywhere, and no port `443` mapping exists. `AppSettings.cookie_secure` defaults to `True`, the base compose file does not override it, and it is not in the `environment:` map, so the project `--env-file` cannot supply `false` to the container. The refresh token is an `httpOnly` + `Secure` + `SameSite=Strict` cookie and is the only carrier of the refresh credential, so over the shipped transport a browser discards it and `/api/v1/auth/refresh` never receives it.
**Repro:** `docker compose -p ops-audit --profile production --env-file <tmp> -f docker/docker-compose.yml config` resolves the production model to a single published port (`target: 80`, `published: "80"`); `APP__COOKIE_SECURE` appears in no resolved environment. Browsers do not observe the result here because no browser was driven against a real hostname (see Scope).
**Impact:** deploying the documented production topology on a real hostname over HTTP leaves every user signed out at the 15-minute access-token boundary — the ADR that introduced the cookie calls a 15-minute re-login "unacceptable UX". `/health` stays green, `docker compose ps` shows every container healthy, and the only evidence is a stream of ordinary `401`s on the refresh route.
**Root cause:** transport termination was left as a commented template block and a documentation aspiration ("port 80/443", "SSL termination") while the application-side requirement it depends on (`Secure` cookies) was fixed at the secure default; nothing couples the two, and the production environment surface cannot lower the requirement.
**Fix:** ship a transport the cookie requirement can be met on — a certificate mount plus an enabled `443` server block in `docker/nginx/nginx.conf.template`, with HSTS — or, if TLS is to stay external, declare `APP__COOKIE_SECURE` in `docker/docker-compose.yml::app.environment` and state in `docs/10-deployment/deployment.md` that the stack must sit behind a TLS terminator.
**Verify:** new test needed: test_production_edge_offers_a_transport_matching_cookie_secure
**Related:** OPS-027, OPS-029

**Evidence — resolved production model: one published port, no cookie override** *(supports: "HTTP is the only transport; the requirement cannot be lowered from the env file")*:
```text
C:\Users\Om\AppData\Local\Temp\opencode\ops-audit\prod-config.yml:232:    ports:
C:\Users\Om\AppData\Local\Temp\opencode\ops-audit\prod-config.yml:233:      - mode: ingress
C:\Users\Om\AppData\Local\Temp\opencode\ops-audit\prod-config.yml:234:        target: 80
C:\Users\Om\AppData\Local\Temp\opencode\ops-audit\prod-config.yml:235:        published: "80"
C:\Users\Om\AppData\Local\Temp\opencode\ops-audit\prod-config.yml:236:        protocol: tcp
```

#### OPS-020 — [HIGH] Trusted-proxy default does not match the Compose network; per-peer limits collapse into one global bucket

**Anchor:** `docker/docker-compose.yml::"FORWARDED_ALLOW_IPS"`
**Anchor:** `src/mkobi/api/routes/auth.py::_rate_limit_keys`
**Disambiguator:** `172.21.0.0/16`
**Checked:** ran
**Why this band:** the per-peer rate-limit control does not survive the deployment: with the shipped default, every request through the edge is attributed to the proxy's address, so the "per-peer" bound becomes one global counter that any anonymous traffic can exhaust for every user at once. It is not CRITICAL because the degeneration is fail-safe with respect to admissions (a shared bucket is stricter, not looser); it is not MEDIUM because the effect on the authentication surface is total rather than a degraded path an operator would know to look for.
**Problem:** the `app` service sets `FORWARDED_ALLOW_IPS: "${FORWARDED_ALLOW_IPS:-172.21.0.0/16}"` and the compose file declares `networks: default: driver: bridge` with no `ipam` block, so the subnet is chosen by the daemon, not by the file. uvicorn's `ProxyHeadersMiddleware` consults `X-Forwarded-For` only when the direct peer is inside that set; the edge forwards from the Compose network. The shipped default does not match this host's `mkobi_default` network (`172.18.0.0/16`), and the code's own comment says the value "must be the compose network's subnet". The only coupling between the two tiers is that comment: nothing derives, asserts or reports the subnet.
**Repro:** `docker network inspect mkobi_default --format "{{range .IPAM.Config}}{{.Subnet}}{{end}}"` → `172.18.0.0/16` on the reference host, against the shipped `172.21.0.0/16`. The application is not started here, so the resulting key is derived from the code path (`_rate_limit_keys` uses `request.client.host`, which the proxy-headers middleware rewrites only for a trusted peer) rather than observed in a log.
**Impact:** with a mismatched value every login lands in `login:172.18.0.x`, every refresh in `refresh:172.18.0.x` and every registration in `register-request:172.18.0.x`: 50 logins, 100 refreshes and 30 registration requests per window *for the whole installation*, not per peer. Ordinary traffic can therefore lock the login or refresh surface for everyone, and the access log records the proxy address for every client, so both the rate-limit audit trail and the request-origin forensics are gone. No component logs the mismatch, by design of `proxy_headers`.
**Root cause:** a security-relevant value is fixed as a literal default for a topology-dependent fact (the Compose subnet) and is neither derived from the network definition nor validated at startup or deploy time.
**Fix:** declare an explicit `ipam` subnet in `docker/docker-compose.yml::networks.default` and set `FORWARDED_ALLOW_IPS` from the same value, or have the application fail its startup settings validation when `ENV=production` and the value is the shipped literal; the assertion belongs beside the existing production-tier guards in `src/mkobi/config.py`.
**Verify:** new test needed: test_production_forwarded_allow_ips_matches_the_compose_network
**Related:** OPS-019

**Evidence — the Compose network actually in use on the reference host vs the shipped default** *(supports: "the default does not match the network the edge forwards from")*:
```text
mkobi-b07-d28dc1a3-parity_default => 172.22.0.0/16
mkobi-b07-d28dc1a3_default => 172.21.0.0/16
mkobi-status-audit_test_network => 172.20.0.0/16
mkobi-test-playful-mountain-12c65f0a_test_network => 172.24.0.0/16
mkobi-test_test_network => 172.23.0.0/16
mkobi_default => 172.18.0.0/16
```

#### OPS-021 — [MEDIUM] Nothing schedules the backup; a stopped job is indistinguishable from a healthy one

**Anchor:** `docs/10-deployment/deployment.md::"because backups run daily"`
**Anchor:** `Makefile.ps1::Invoke-Backup`
**Disambiguator:** `because backups run daily`
**Checked:** ran
**Why this band:** the effective interval is whatever a human happens to type — not the nominal 24 h the recovery objective is derived from — and a backup that stops produces no signal at all. It is not HIGH because the mechanism exists and works when invoked, so an operator has a usable workaround; it is not LOW because the stated RPO is unsupported by anything in the tree and the gap is invisible until a restore is needed.
**Problem:** the deployment guide states "RPO 24 h · RTO 4 h, daily backups … because backups run daily" and the volume table marks `postgres_data` and `redis_data` as backed up **daily**. The only entry point is the manual target `.\Makefile.ps1 backup`; there is no cron, scheduled workflow, Windows scheduled task or timer anywhere in the repository that invokes it, and no target observes whether a run happened or failed. Retention compounds the same silence: `prune-backups` deletes every artefact older than seven days, so a backup that silently stops is followed by the gradual removal of the last good sets.
**Repro:** `rg -n "backup|restore" .github` returns no match (exit 1); `rg -n "cron|schedule:" .github` returns only the dependency-scan and Renovate entries.
**Impact:** the nominal RPO of 24 h is whatever the interval between two manual runs happens to be; after a week of nobody noticing, the retention rule has removed every artefact and the deployment has no backup at all — while every document still reports a daily one.
**Root cause:** a recovery objective was stated as a property of the system while the only mechanism behind it is a human remembering to run a command; nothing measures the age of the newest complete artefact set.
**Fix:** schedule `Invoke-Backup` outside the application (host scheduler or a workflow) and add a check that fails when the newest complete `<stamp>` set in the destination is older than the declared RPO.
**Verify:** new test needed: test_backup_age_is_observed_against_the_declared_rpo
**Related:** OPS-018, OPS-022

**Evidence — no backup automation in the only automation surface** *(supports: "nothing schedules it")*:
```text
--- backup/restore references under .github ---
exit=1
--- schedule/cron under .github ---
.github\workflows\dependency-maintenance.yml:33:    - cron: '17 3 * * *' # daily dependency scan
.github\workflows\dependency-maintenance.yml:34:    - cron: '23 6 * * 1' # weekly Renovate extraction report (Monday)
```

#### OPS-022 — [MEDIUM] Documented production backup entry point is bound to the development stack and its env pre-flight

**Anchor:** `Makefile.ps1::Invoke-Backup`
**Anchor:** `Makefile.ps1::Assert-DevEnv`
**Anchor:** `Makefile.ps1::"$RequiredDevEnv"`
**Disambiguator:** `@DevCompose`
**Checked:** static
**Why this band:** the procedure an operator is told to follow does not run as written on the host it would run on, but the same work can be done by typing the raw compose command, so it is a workaround-level defect rather than a lost capability.
**Problem:** the deployment guide's backup procedure is `.\Makefile.ps1 backup`, and that target runs under `$DevCompose` — base file **plus** `docker-compose.override.yml`, project `mkobi`, `--env-file .env` — and is gated by `Assert-DevEnv` against `$RequiredDevEnv`, which requires `DATABASE__ADMIN_PASSWORD`. A production host set up as the guide instructs has no `.env` at all (production values live in `docker/.env.production`, passed with `--env-file`), and that file does not define `DATABASE__ADMIN_PASSWORD`. So the documented command stops at the pre-flight — "Pre-flight failed: .env does not exist" or, with a copied file, a missing-variable failure — before any `pg_dump` runs. Nothing in the guide tells the operator to create a development env file on a production host.
**Impact:** the operator following the documented recovery-preparation procedure gets a red pre-flight instead of a backup, at the moment they are preparing for or responding to an incident; if they work around it by copying the production env file to `.env`, they are then running the development override against the production project.
**Root cause:** one entry point serves two tiers with two different env contracts, and the production path was never given its own target or parameterisation.
**Fix:** parameterise `Invoke-Backup` (compose file set, project and env file) and document a production invocation that does not pass through `Assert-DevEnv`'s development credential list.
**Verify:** new test needed: test_backup_target_runs_against_the_production_compose_set
**Related:** OPS-018, OPS-021

**Evidence — the pre-flight a production host cannot satisfy** *(supports: "the entry point requires development-only credentials")*:
```text
$RequiredDevEnv = @(
    'DATABASE__PASSWORD',
    'MKOBI_APP_PASSWORD',
    'JWT__SECRET_KEY',
    'ADMIN_USERNAME',
    'ADMIN_PASSWORD',
    'DATABASE__ADMIN_PASSWORD'
)
```

#### OPS-023 — [MEDIUM] Edge caches the application address and never re-resolves it after a deploy

**Anchor:** `docker/nginx/nginx.conf.template::"location /api {"`
**Anchor:** `docker/nginx/nginx.conf.template::"location ~ ^/health(/detailed)?$"`
**Disambiguator:** `proxy_pass http://app`
**Checked:** static
**Why this band:** after any deploy that recreates the `app` container — the normal outcome of `up -d` following a rebuild — the edge keeps forwarding to the address it resolved at start, so the site answers 502 until the edge is restarted. It is not HIGH because the failure is loud and the workaround is a single `restart nginx`; it is not LOW because it is a routine deploy, not an incident.
**Problem:** `location /api` (and the health location) use a literal `proxy_pass http://app:8000;` with no `resolver` directive and no variable in the target. nginx resolves the upstream name once, at configuration load, and caches the address for the worker's lifetime. Compose's `depends_on: app: condition: service_healthy` only orders the edge's own start; when `docker compose up -d` recreates `app` (new image, changed environment, `rebuild`), it does not recreate the edge, which is still holding the old container's address.
**Impact:** the deploy appears to succeed — `app` and its healthcheck are green — while every request through the edge is a 502 until someone restarts `nginx`. For a managed import, this lands in the middle of the window an operator has just opened.
**Root cause:** a proxy that resolves once, in a topology whose upstream address is expected to change on every deploy.
**Fix:** either declare a resolver and a variable target (`resolver 127.0.0.11 valid=10s;` with `set $app app:8000;` and `proxy_pass http://$app;`) or make the deploy path recreate the edge whenever `app` is recreated.
**Verify:** new test needed: test_edge_re_resolves_the_application_address_after_recreation
**Related:** OPS-019, OPS-027

#### OPS-024 — [MEDIUM] No automated gate builds the production or edge image

**Anchor:** `.github/workflows/ci.yml::"Build the checked-out tools image"`
**Anchor:** `docker/docker-compose.yml::"target: prod"`
**Disambiguator:** `build tools`
**Checked:** static
**Why this band:** the artefact the deployment runs is outside every automated control, so a change that makes it unbuildable reaches the deployment branch with every check green and is discovered at deploy time; the operator can rebuild locally to find out, which is the workaround.
**Problem:** CI builds exactly two kinds of image: the `tools` service (Dockerfile `dev` stage) in `ci-static-and-frontend`, and `test-app` / `test-migrate` (Dockerfile `test` stage) in `ci-backend-tests` and `ci-config`. The `prod` stage — which `migrate`, `app` and `rq-worker` build from — and the `frontend-nginx` stage — which packages the only copy of the client bundle in production — are built by no workflow. `fe-build` covers the host frontend build, and `tests/test_nginx_edge_listener.py` starts the pinned base image with the rendered template, but neither builds the stages the deployment actually ships. The deployment guide's own instruction is to build them with `docker compose … build`, an operator action.
**Impact:** a Dockerfile or Compose edit that breaks `prod` (a changed `COPY` path, a removed system library, a broken `uv sync --frozen --no-dev`) or `frontend-nginx` (the `index.html` guard, the bundle copy) passes every PR check and fails first on the host that is deploying. The gap also means the shipped image is never produced from the tested tree, so "the gate ran" and "the artefact was built" are different facts.
**Root cause:** the PR workflow was written around the test and lint toolchain and never given a build target for the deployable stages.
**Fix:** add a CI job that runs `docker build --target prod` and `--target frontend-nginx` (or `docker compose build migrate app rq-worker nginx`) on the tested tree, with no push.
**Verify:** new test needed: test_ci_workflow_builds_the_deployable_stages
**Related:** OPS-028, OPS-019

**Evidence — the only image builds in the PR workflow, against the deployable targets** *(supports: "prod and frontend-nginx are never built by a gate")*:
```text
$ rg -n "build tools|build test-migrate test-app|build test-app|target: prod|target: frontend-nginx" .github/workflows/ci.yml docker/docker-compose.yml
docker/docker-compose.yml:72:      target: prod
docker/docker-compose.yml:294:      target: prod
docker/docker-compose.yml:461:      target: frontend-nginx
.github/workflows/ci.yml:91:            build tools
.github/workflows/ci.yml:163:        run: docker compose -p mkobi-test -f docker/docker-compose.test.yml build test-migrate test-app
.github/workflows/ci.yml:239:        run: docker compose -p mkobi-test -f docker/docker-compose.test.yml build test-app
```

#### OPS-025 — [MEDIUM] No metrics surface; queue depth and worker throughput are unobservable

**Anchor:** `docs/10-deployment/deployment.md::"Instrumentation gap (filed, not built)."`
**Anchor:** `docker/docker-compose.yml::rq-worker`
**Disambiguator:** `queue depth`
**Checked:** static
**Why this band:** a condition that matters operationally — a queue that grows because the worker is dead, wedged or consuming nothing — has no signal, and the one liveness probe the worker has deliberately does not check consumption. It is not HIGH because the state is survivable by inspecting Redis by hand and the documents record the gap; it is not LOW because the absence is a live blind spot, not documentation drift.
**Problem:** no component emits a metric series: no exporter dependency, no scrape endpoint, no push client. The worker healthcheck verifies registration and heartbeat freshness and states in its own comment that it "does not verify which queue the worker consumes". Job failures are recorded in RQ's failed registry and in `processing_logs`, both of which are only read by a human. The deployment guide files the gap ("filed, not built") and warns that the queue-depth alert reads zero, but nothing in the deployed composition produces the value the warning is about.
**Impact:** a worker that stays registered but stops completing jobs — a wedged child, an exhausted `app_data`, a job that always fails — leaves the API reporting healthy, the worker reporting healthy, the edge serving, and the import queue growing with no signal until a user reports a stuck batch. The same blindness applies to the queue depth an operator would use to decide whether to wait or restart.
**Root cause:** observability was specified as an objective and deferred indefinitely; the only health signals that exist measure the process, not the work.
**Fix:** publish at least queue depth (`rq:queue:default` length) and worker registration count as a scraped series, and have the worker probe additionally fail when the queue is non-empty and no job has completed within a configured window.
**Verify:** new test needed: test_queue_depth_is_exported_and_observed
**Related:** OPS-019, OPS-026

**Evidence — the gap as recorded, and the probe scope as written** *(supports: "no series exists and the probe does not inspect consumption")*:
```text
docs/10-deployment/deployment.md:911:**Instrumentation gap (filed, not built).** There is an objective — observing
docs/10-deployment/deployment.md:913:queue depth, pool utilisation and per-tier memory headroom — that **nothing
docs/10-deployment/deployment.md:938:**The queue-depth alert reads zero, and that is a known gap, not a healthy
docker/docker-compose.yml:406:      # Observe the worker registry, not the broker: a Redis ping is green even
docker/docker-compose.yml:407:      # when the worker is dead, wedged or in a startup retry. This checks that a
docker/docker-compose.yml:408:      # live worker with a fresh heartbeat is registered; it does not verify which
docker/docker-compose.yml:409:      # queue the worker consumes - that agreement is pinned by the shared
$ rg -n -i "prometheus|opentelemetry|statsd|sentry|datadog" pyproject.toml
exit=1
```

#### OPS-026 — [MEDIUM] Migrator log stream bypasses the structured formatter

**Anchor:** `alembic.ini::"formatter = generic"`
**Anchor:** `alembic/env.py::fileConfig`
**Disambiguator:** `formatter = generic`
**Checked:** static
**Why this band:** the one service whose failure aborts a deployment is the only deployed path whose output is not the structured format every other service emits, so a collector configured for JSON loses the line that explains a failed deploy. It is not HIGH because an operator reading `docker compose logs migrate` still sees the text; it is not LOW because the loss is on the failure path, not a cosmetic difference.
**Problem:** `alembic/env.py` calls `fileConfig(config.config_file_name)`, which installs the `alembic.ini` logging tree: a single `StreamHandler(sys.stderr)` with `formatter = generic` (`%(levelname)-5.5s [%(name)s] %(message)s`), root at `WARNING`, and `[logger_alembic]` with `handlers =` empty so its `INFO` level is filtered by the root. The `migrate` service therefore emits neither JSON nor alembic's own `Running upgrade …` progress line, while `app` and `rq-worker` both call `setup_logging(json_logging=…)` and honour `LOGGING__JSON_LOGGING`.
**Impact:** a deployment that fails in `migrate` produces plain-text lines with no timestamp, no service field and no level field beyond a five-character prefix, in a stream where every other line is a JSON document; a log pipeline that filters or alerts on the structured fields sees nothing from the step that blocked the deploy, and the successful `Upgrade … done` progress is suppressed entirely.
**Root cause:** Alembic's default logging configuration was adopted unchanged and never reconciled with the application's single logging setup.
**Fix:** call the application's `setup_logging` from `alembic/env.py` and skip `fileConfig` (or give `alembic.ini` a JSON formatter and `handlers = console` on `[logger_alembic]`).
**Verify:** new test needed: test_migrate_log_stream_is_structured
**Related:** OPS-025

**Evidence — the migrator's logging tree, verbatim** *(supports: "non-JSON handler, INFO progress filtered")*:
```text
[loggers]
keys = root,sqlalchemy,alembic

[handlers]
keys = console

[formatters]
keys = generic

[logger_root]
level = WARNING
handlers = console
qualname =

[logger_sqlalchemy]
level = WARNING
handlers =
qualname = sqlalchemy.engine

[logger_alembic]
level = INFO
handlers =
qualname = alembic

[handler_console]
class = StreamHandler
args = (sys.stderr,)
level = NOTSET
formatter = generic

[formatter_generic]
format = %(levelname)-5.5s [%(name)s] %(message)s
datefmt = %H:%M:%S
```

#### OPS-027 — [MEDIUM] Edge omits `no-new-privileges` on the strength of a claim that is false

**Anchor:** `docs/11-guides/docker.md::"would crash the container"`
**Anchor:** `docker/docker-compose.yml::"image: mkobi/nginx:${IMAGE_TAG:-local}"`
**Disambiguator:** `would crash the container`
**Checked:** ran
**Why this band:** the internet-facing tier is the only long-lived service without the privilege-escalation guard its three siblings carry, and the stated reason for the omission does not hold — a hardening gap with a one-line fix, on the tier that parses untrusted input. It is not HIGH because no capability expands and the filesystem is read-only, so there is no observed privilege path; it is not LOW because the omission is a live choice, not documentation drift.
**Problem:** `app`, `rq-worker` and `migrate` each declare `security_opt: [no-new-privileges:true]`. The `nginx` service declares none, and `docs/11-guides/docker.md` justifies that: "the official nginx image uses `setuid` internally to drop from root to the `nginx` user, so `security_opt: no-new-privileges:true` would crash the container". The pinned edge image is started under exactly that option here and serves normally. (`cap_drop: ALL` is a different matter — the edge binds port 80, which needs `CAP_NET_BIND_SERVICE` — so the missing capability drop has a real reason; the missing `no-new-privileges` does not.)
**Repro:** `docker run --rm --entrypoint nginx --security-opt no-new-privileges:true mkobi/nginx:plotly4-q -g "daemon off;"` → master starts, workers start, service runs until stopped.
**Impact:** the fronting tier, which is exposed to unauthenticated traffic and to the `client_errors` intake, keeps the ability to gain privileges through a setuid binary if one is ever present or mounted; the guard that would deny it is applied everywhere else by default and is omitted here on a false premise, so a future reviewer will keep the omission.
**Root cause:** a hardening decision was recorded against an assumption that was never tested against the pinned image, and the test that would settle it does not exist.
**Fix:** add `security_opt: [no-new-privileges:true]` to the `nginx` service in `docker/docker-compose.yml` and correct the note in `docs/11-guides/docker.md` to describe `cap_drop` (the real constraint) instead of `no-new-privileges`.
**Verify:** new test needed: test_edge_runs_with_no_new_privileges
**Related:** OPS-019, OPS-023

**Evidence — the pinned edge image under the option the guide says would crash it** *(supports: "the claim is false on the shipped image")*:
```text
2026/12/06 00:48:14 [notice] 1#1: using the "epoll" event method
2026/12/06 00:48:14 [notice] 1#1: nginx/1.30.8
2026/12/06 00:48:14 [notice] 1#1: start worker processes
2026/12/06 00:48:14 [notice] 1#1: start worker process 7
2026/12/06 00:48:14 [notice] 1#1: start worker process 8
ops-nnp-probe Up 49 seconds
```

#### OPS-028 — [MEDIUM] Image OS layer floats at build time and is outside the scheduled scan

**Anchor:** `docker/Dockerfile::"build-essential"`
**Anchor:** `docker/Dockerfile::"apt-get install"`
**Disambiguator:** `build-essential`
**Checked:** static
**Why this band:** the image's content is decided by whatever Debian publishes on the day of the build — unpinned, with no updater covering the class and no scheduled scan of the image — so two builds of one commit are different artefacts and a security update enters silently on the next rebuild. It is not HIGH because integrity is still enforced by APT's signatures and the base is digest-pinned; it is not LOW because it defeats the reproducibility the Dockerfile itself claims.
**Problem:** every base image is pinned by digest and the `uv` installer is checksum-verified, and the Dockerfile states the rationale: "A floating tag is not a reproducible build input: the same Dockerfile would resolve to a different image tomorrow and a rollback would not reproduce." Three stages then run `apt-get update && apt-get install -y --no-install-recommends …` with no version pins, so the same Dockerfile does resolve to a different image tomorrow. No automated scan covers the result: the scheduled lane runs `run_dependency_scan.py` with no `-Images`, so it scans the three lockfiles only, and Renovate's `docker` datasource is disabled, so no class of image input has an updater.
**Impact:** the deployed OS layer (and the `curl` the healthcheck depends on, `libmagic1`, `libpq5`) is neither reproducible nor continuously monitored: a package that gains a CVE between two builds is invisible, and two hosts that "run the same tag" can carry different package versions. The claimed property the digest pins exist to provide is only true of the base layers.
**Root cause:** pinning stopped at the `FROM` line, and the scan's image coverage is opt-in rather than part of the scheduled job.
**Fix:** either pin the APT layer (a snapshot archive or explicit `=version` pins recorded next to the digests) or drop the reproducibility claim; and add the built `mkobi/app`, `mkobi/rq-worker` and `mkobi/nginx` references to the scheduled scan's `-Images` input.
**Verify:** new test needed: test_image_build_inputs_are_pinned_or_scanned
**Related:** OPS-024, OPS-017

**Evidence — the unpinned package layer in all three stages** *(supports: "the OS layer floats")*:
```text
$ rg -n "apt-get install" docker/Dockerfile
60:RUN apt-get update && apt-get install -y --no-install-recommends \
109:RUN apt-get update && apt-get install -y --no-install-recommends \
179:RUN apt-get update && apt-get install -y --no-install-recommends \
```

#### OPS-029 — [LOW] Two documented procedure steps fail as written

**Anchor:** `docs/10-deployment/deployment.md::"git checkout HEAD~1 -- .env"`
**Anchor:** `docs/10-deployment/security-checklist.md::"exec app uv run pytest tests/"`
**Disambiguator:** `git checkout HEAD~1 -- .env`
**Checked:** ran
**Why this band:** both steps fail immediately and visibly with an unambiguous message, and each has an obvious substitute, so there is no silent consequence today — documentation drift only.
**Problem:** the Configuration Rollback procedure offers `git checkout HEAD~1 -- .env`, but `.env` is ignored by `.gitignore` and tracked by nothing, so git answers `pathspec '.env' did not match any file(s) known to git`. The security checklist's CI guidance offers `docker compose -f docker/docker-compose.test.yml exec app uv run pytest tests/`, but the test compose defines `test-app`, not `app`.
**Repro:** `git ls-files --error-unmatch .env` → `error: pathspec '.env' did not match any file(s) known to git`.
**Impact:** a responder following the rollback document during an incident gets a failing step where the document promised a restore, and may conclude the configuration was rolled back when it was not; the checklist snippet fails with "no such service: app".
**Root cause:** procedures written against an assumed file layout and service naming that the tree does not have.
**Fix:** replace the rollback line with the real mechanism (restore the env file from wherever the operator keeps it; `.env` is untracked by design) and correct the service name to `test-app` in the checklist.
**Verify:** new test needed: test_documented_operational_commands_reference_existing_targets
**Related:** OPS-019

**Evidence — `.env` is not tracked** *(supports: "the rollback step cannot succeed")*:
```text
$ rg -n "^\.env|^backups/" .gitignore
159:.env
168:.envrc
258:backups/
```
```text
$ git ls-files --error-unmatch .env
error: pathspec '.env' did not match any file(s) known to git
Did you forget to 'git add'?
```

## Fix Order

- **Dependencies:** OPS-022 must land before OPS-021 — scheduling a target that cannot run on the production host would only fail nightly. OPS-024 should land before OPS-028's scan extension, so there is a built artefact for the scan job to name. OPS-019 and OPS-027 touch the same `nginx` service block and the same guide page; decide OPS-019's remediation (TLS in the edge, or a declared external terminator) before editing either.
- **Merge candidates:** OPS-018, OPS-021 and OPS-022 are one decision about the backup subsystem (destination, cadence, entry point) and should ship as one change set. OPS-024 and OPS-028 both concern what the shipped image is and whether anything inspects it. OPS-019 and OPS-027 are two edits to one service definition.
- **Conflicting evidence:** none between findings. OPS-019 states two mutually exclusive remediations (terminate TLS in the edge, or declare the external terminator and lower the cookie requirement); exactly one should be applied, and the chosen one changes the correct fix for OPS-020's trusted-proxy derivation not at all.
- **Cross-phase conflicts:** OPS-020's value also decides the rate-limit keys phase 15 owns and the origin policy phase 02 owns; this report claims only the deployment-side coupling between the two tiers. OPS-026's formatter sits at the edge of phase 08's convention ownership; the deployed-path consequence is filed here as block 12 directs. OPS-025 overlaps phase 11's measured-latency work only in that both would be served by an exporter; this finding claims the absent surface, not any measurement.
- **Rollout risk:** OPS-017 changes a container's environment (no restart hazard beyond the app) and must keep `test_rq_worker_is_read_only_with_tmpfs_in_both_tiers` and the `read_only` assertions green. OPS-019 changes the published surface and can break the edge healthcheck if a certificate is absent — the `wget --spider` probe must stay green on the announced transport. OPS-020 requires a network subnet change, which recreates the network and therefore every container on it. OPS-023 changes name resolution inside the edge and must keep `tests/test_nginx_edge_listener.py`'s CSP and listener assertions green. OPS-027 must keep the edge healthcheck and the `test_nginx_edge_listener` live tier green. OPS-018/021/022 change `Makefile.ps1` targets that no shipped test exercises as a unit.

## Appendices

### Appendix A — the resolved production model this report describes

```text
docker compose -p ops-audit --profile production --env-file <tmp>/audit.env \
  -f docker/docker-compose.yml config --services
db
migrate
redis
app
nginx
rq-worker
exit=0
```

*(supports: "the production service set is db, migrate, redis, app, nginx, rq-worker; without `--profile production` the edge is absent and no service publishes a port")*

### Appendix B — the `app` service posture as resolved, and where the parser is entered

```text
    image: mkobi/app:local
    read_only: true
    security_opt:
      - no-new-privileges:true
    volumes:
      - type: volume
        source: app_data
        target: /app/data
        volume: {}
    healthcheck:
      test: [CMD, curl, -f, http://localhost:8000/health]
src/mkobi/api/routes/upload.py:168:    file: UploadFile = File(...),
src/mkobi/api/routes/ingestion_batches.py:169:    file: UploadFile = File(...),
```

*(supports: OPS-017 — no `tmpfs`, no `TMPDIR`, and both upload endpoints are multipart `UploadFile` parameters)*

### Appendix C — identifier space (collision check before minting `OPS-017`)

```text
rg -o "OPS-\d+" -g '!*.lock' . | Sort-Object -Unique
.\docker\docker-compose.yml:OPS-003
.\docker\Dockerfile:OPS-003
.\docs\03-processing\task-queue.md:OPS-002
.\docs\11-guides\task-queue-migration.md:OPS-002
.\docs\SPEC.md:OPS-002
.\Makefile.ps1:OPS-005
.\tests\test_config.py:OPS-006
.\tests\test_config.py:OPS-007
.\tests\test_config.py:OPS-008
.\tests\test_config.py:OPS-009
.\tests\test_config.py:OPS-013
.\tests\test_config.py:OPS-014
.\tests\test_config.py:OPS-015
.\tests\test_config.py:OPS-016
```

*(supports: "a prior `OPS-` series up to `OPS-016` exists in shipped artefacts, so this pass starts at `OPS-017`; no findings file for `10-production-ops` exists in this checkpoint to reconcile against")*

### Appendix D — what could not be verified here

```text
- No production stack was started: every HTTP-level consequence (upload 500, refresh 401,
  502 after recreation, probe responses) is derived from the resolved configuration, the
  shipped image and the code path, not observed on a running deployment.
- The Secure-cookie-over-HTTP behaviour was not exercised in a browser; the mechanism is
  taken from the ADRs and the project's own Docker guide, which state it directly.
- backup / restore / rehearse-restore / prune-backups were read, not executed: each writes
  into this checkout or attaches to a shared stack (a test stack is running under project
  mkobi-test-playful-mountain-12c65f0a and was left untouched).
- GitHub branch protection, required-check status and any alert routing outside the
  repository are server-side facts that this tree does not carry.
- The compose network subnet observed (172.18.0.0/16) is this host's allocation; a clean
  host would get a different one, which is the finding, not a refutation of it.
```

### Appendix E — severity distribution

| Band | Count | IDs |
|---|---|---|
| CRITICAL | 0 | — |
| HIGH | 4 | OPS-017, OPS-018, OPS-019, OPS-020 |
| MEDIUM | 8 | OPS-021 … OPS-028 |
| LOW | 1 | OPS-029 |

*(supports: "the empty CRITICAL band is a valid outcome; no finding here admits an unvetted subject")*
