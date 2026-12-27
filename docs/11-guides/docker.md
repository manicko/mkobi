---
id: docker-guide
domain: guides
tags:
  - docker
  - deployment
  - devops
related:
  - run-guide
  - deployment
  - task-queue-migration
  - file-cleanup
  - processing-api
  - docker-capacity
---

# Docker Guide for mkobi BI Dashboard System

## Purpose

This document describes the containerised state of mkobi BI Dashboard: the two
Compose projects, the services in each, published host ports, profiles, build
stages and health checks. It also explains the failure modes seen most often in
development.

`.\Makefile.ps1` is the canonical entry point for developer commands. This
document describes the *state* those commands act on; the raw `docker compose`
invocations are given for reference and diagnosis, not as the normal path.

## Architecture Overview

### Compose Projects

The primary checkout uses the two Compose projects below. In a linked Git
worktree, `Makefile.ps1` passes separate project names, host ports and image tags
to Compose. See the [worktree setup](worktree-development.md) for provisioning
and scoped cleanup.

| Project | `name:` declared in | Files | Used for |
|---------|--------------------|-------|----------|
| `mkobi` | `docker/docker-compose.yml` | `docker-compose.yml`, plus `docker-compose.override.yml` in development | Development and production |
| `mkobi-test` | `docker/docker-compose.test.yml` | `docker-compose.test.yml` | Test suite |

`docker-compose.override.yml` deliberately declares **no** `name:`. With
multiple `-f` files the last one would win, and development and production are
the same stack — so the name belongs in the base file only.

No compose file sets `container_name:`. Those keys are daemon-global, they
prevent a second concurrent stack, and `docker compose run` discards them
silently.

In a linked worktree `Makefile.ps1` uses derived project names and image tags
(`local-<dev-project>`, `acceptance-<dev-project>`) rather than the primary
`mkobi` names; the acceptance lane adds a third project. The primary/isolated
project templates, tag patterns and Compose ownership labels are declared in
`docker/resource-lifecycle.json` (see
[Declarative resource lifecycle configuration](#declarative-resource-lifecycle-configuration)).
Owned cleanup uses the explicit project, compose files and clean Compose
environment with `docker compose down --rmi local --remove-orphans`, which
removes project-labeled non-dangling images for enabled services including
explicit and side/custom tags that share the project and service label. It never
uses `--rmi all` (that would remove explicit base/named images such as postgres
and redis), never removes build cache, and never runs a global prune. Services
disabled by a cleanup profile are out of `down --rmi local` scope: `tools` is
profile `ci`, `nginx` and `queue-metrics` are profile `production`, so cleanup
passes the declared profiles or removes those exact owned tags through the
explicit owned-tag fallback; `frontend`, `test-migrate` and `test-app` use
generated `<project>-service` image names.

### Service Sets

The service set depends on which files and profiles are supplied. Verify any of
these locally with `docker compose ... config --services`.

| Invocation | `config --services` |
|------------|---------------------|
| Base file only | `db`, `migrate`, `app`, `redis`, `rq-worker` |
| Base + `docker-compose.override.yml` (development) | `db`, `migrate`, `app`, `frontend`, `redis`, `rq-worker` |
| Base + `--profile production` | `db`, `migrate`, `app`, `nginx`, `queue-metrics`, `redis`, `rq-worker` |
| Base + `--profile ci` (+ dev override) | `db`, `migrate`, `app`, `frontend`, `redis`, `rq-worker`, `tools` |
| `docker-compose.test.yml` | `test-db`, `test-migrate`, `test-app`, `test-redis` |

Two consequences cause most of the confusion in this area:

- **`frontend` is defined only in the development override.** A base-file-only
  invocation never starts it, because no profile enables it — there is no
  `frontend` profile. Add `-f docker/docker-compose.override.yml` to reach it.
- **Profile-gated services: `nginx` and `queue-metrics` (`production`), and
  `tools` (`ci`).**
  `redis`, `rq-worker`, `app`, `migrate` and `db` are unconditional and start with
  the base file whether or not a profile is passed. `tools` is a one-shot runner
  (lint / format / typecheck); keeping it on a `ci` profile stops `docker compose
  up --wait` from blocking on a container that exits immediately and has no
  healthcheck. It remains reachable via `docker compose run --rm --no-deps tools …`,
  which the Makefile gates use.

`migrate` is a one-shot (`restart: "no"`): it runs `alembic upgrade head` and
exits 0. `app` depends on it with `condition: service_completed_successfully`.

### Containers

| Service | Image / build target | Purpose | Profile |
|---------|----------------------|---------|---------|
| `db` | `postgres:18-bookworm` (production base) / `postgres:19-bookworm` (dev override) | PostgreSQL database | - |
| `migrate` | `docker/Dockerfile` (`prod`, `dev` in override) | One-shot Alembic migration | — |
| `app` | `docker/Dockerfile` (`${DOCKER_TARGET:-prod}`, `dev` in override) | FastAPI backend | — |
| `redis` | `redis:7.4-alpine` (production base) / `redis:8.2-alpine` (dev override and test) | Rate limiting, token revocation, RQ broker | — |
| `rq-worker` | `docker/Dockerfile` (`prod`) | Background processing: uploads, aggregation | — |
| `frontend` | `docker/Dockerfile.frontend.dev` | Vite dev server with HMR | — (override only) |
| `tools` | `docker/Dockerfile` (`dev`) | Credential-free lint / format / typecheck runner | `ci` |
| `queue-metrics` | `mkobi/app:${IMAGE_TAG:-local}` | Internal Prometheus-format queue exporter (`python -m mkobi.queue_exporter`), container port `9101`, no published port | `production` |
| `nginx` | `mkobi/nginx:${IMAGE_TAG:-local}` (built from the `frontend-nginx` stage over `nginx:1.30.8-alpine`) | Production reverse proxy terminating TLS and serving the SPA bundle from its image | `production` |

The test project mirrors this with a `test-` prefix on the same images: `test-db`,
`test-redis`, `test-migrate`, `test-app`. Which pin each file selects is owned by
[Deployment → Development broker](../10-deployment/deployment.md#development-broker-redis-82)
and [Development database](../10-deployment/deployment.md#development-database-postgresql-19);
this table is the per-service index.

### Published Host Ports

Container-internal ports are fixed. Only the **host** side is configurable, so
several checkouts can run side by side without editing committed files. The dev
stack reads its host port by Compose interpolation; the test stack has no
`--env-file` and reads its host ports from the shell environment instead.

| Service | Variable | Host default | Container port |
|---------|----------|--------------|----------------|
| `app` (dev) | `APP_HOST_PORT` | `8010`, bound to `127.0.0.1` | `8000` |
| `frontend` (dev) | `FRONTEND_HOST_PORT` | `5173`, bound to `127.0.0.1` | `5173` |
| `db` (dev) | `DEV_DB_HOST_PORT` | `15432`, bound to `127.0.0.1` | `5432` |
| `test-db` | `TEST_DB_HOST_PORT` | `15434` | `5432` |
| `test-redis` | `TEST_REDIS_HOST_PORT` | `6381` | `6379` |
| `test-app` | `TEST_APP_HOST_PORT` | `8001` | `8000` |

The production acceptance lane publishes the edge on **Docker-assigned loopback
ports** instead of a fixed allocation: `127.0.0.1::80` and `127.0.0.1::443` in
`docker/docker-compose.acceptance.yml`. Docker picks two free ephemeral ports and
`.\Makefile.ps1 test-acceptance` reads them back with `docker compose port
nginx 443` / `nginx 80`. They are not part of any checkout's fixed block, so a
sibling worktree, the main checkout and live production cannot be displaced, and
the assigned numbers change per start and are never committed.

`APP_HOST_PORT`, `FRONTEND_HOST_PORT` and `DEV_DB_HOST_PORT` are read by the
development compose files through `${APP_HOST_PORT:-8010}`,
`${FRONTEND_HOST_PORT:-5173}` and `${DEV_DB_HOST_PORT:-15432}`, so a value in
`.env` (which the dev invocation passes with `--env-file .env`) takes effect. The
three `TEST_*_HOST_PORT` names are read **only** by
`docker/docker-compose.test.yml`, which `.\Makefile.ps1` invokes **without**
`--env-file`; a value in `.env` or `.env.example` is therefore never read. To
override a test host port, export it in the shell before running the test target.

The **host** connection strings are therefore: development
`postgresql://mkobi_app@127.0.0.1:15432/bidb` and test
`postgresql://mkobi_app@127.0.0.1:15434/bidb_test`, each following its variable.
Container-internal clients keep `db:5432` / `test-db:5432`.

Ports are part of a container's configuration, so changing one needs a recreate.
A port-only recreate preserves the named volumes:

```powershell
.\Makefile.ps1 down          # keeps postgres19_data / test_postgres19_data / redis8_data
$env:TEST_DB_HOST_PORT = '15434'
.\Makefile.ps1 test-up
```

Because the internal ports never move, everything addressing a service over the
Compose network is unaffected by the host-port variables:
`frontend/vite.config.ts` proxies to `http://app:8000`, the `app` healthcheck
calls `http://localhost:8000/health`, and nginx proxies to `app:8000`.

The development stack binds every published host port (`frontend`, `app`, `db`)
to `127.0.0.1` deliberately. The loopback bind limits exposure to the local
machine only, and it keeps Docker Desktop on Windows from creating the IPv6
`[::1]` relay listener that `localhost` reaches first and whose relay stalls
reused HTTP connections. `http://localhost:<port>` still reaches them through
the IPv4 loopback fallback; `http://127.0.0.1:<port>` is the explicit form. Do
not change any of them to `0.0.0.0` — that would expose PostgreSQL, the API and
the dev server to the network.

### Volumes

| Compose key | Host volume (`mkobi` project) | Mount point | Scope |
|-------------|-------------------------------|-------------|-------|
| `postgres_data` | `mkobi_postgres_data` | `/var/lib/postgresql` (PG18+ requirement) | base (production) |
| `postgres19_data` | `mkobi_postgres19_data` | `/var/lib/postgresql` (PG19 PGDATA at `/var/lib/postgresql/19/docker`) | dev override |
| `app_data` | `mkobi_app_data` | `/app/data` | base |
| `redis_data` | `mkobi_redis_data` | `/data` | base (production) |
| `redis8_data` | `mkobi_redis8_data` | `/data` | dev override |
| `frontend_vite_cache` | `mkobi_frontend_vite_cache` | `/app/node_modules/.vite` | dev override |

The test project owns `mkobi-test_test_postgres19_data` and
`mkobi-test_test_redis_data` (PostgreSQL 19 on its own fresh volume). `node_modules` is **not** a volume: the frontend
dev image installs it at build time, which is also what avoids the Windows
SIGBUS fault described under Troubleshooting.

Volume cleanup is declarative, not implied by `-v`. `docker/resource-lifecycle.json`
declares the disposition per scope in `persistent_data.scope_volume_dispositions`.
In primary/default scope it protects `*_postgres*_data`, `*postgres*`, `*_app_data`,
`*_redis*_data`, `buildx_buildkit_*_state` and any unclassified volume; the
shipped disposable patterns are `*_vite_cache` and `*_acceptance_live_staging`.
In isolated scope (linked, nested or derived checkout) all declared project
volume patterns are environment-owned disposable resources for that checkout's
unique dev/test/acceptance projects, because those volumes cannot belong to a
live primary stack; each removal still verifies the volume's
`com.docker.compose.project` label. Foreign, unlabelled and unclassified volumes
remain protected in every scope. `clean` passes no `-v` and keeps every volume;
`fullclean` also omits `-v`. The external acceptance staging volume is removed
only by its `com.mkobi.acceptance.worktree` label guard. Persistent data of the
primary checkout and unmanaged foreign persistent data are preserved (rulings
`DRL-1` and `DRL-14`).

### Networks

- `mkobi` project: `mkobi_default` (bridge) for the application services (the
  `ci`-profile `tools` runner uses `network_mode: none`), plus `mkobi_edge`
  (bridge, fixed subnet `172.30.0.0/24` by default) for the forwarded-header
  trust boundary. Only `app` and the production `nginx` join `edge`; the
  development override pins the dev `app` to `default` only, so the fixed edge
  subnet is not created on a developer machine.
- `mkobi-test` project: `test_network` (bridge), isolated from the dev stack

### Readiness and Start Order

Compose resolves `depends_on` before it starts anything, so the stack has a
strict order. Each edge names a *condition*, not merely a start:

| Order | Service | Waits for | Condition |
|-------|---------|-----------|-----------|
| 1 | `db`, `redis` | - | `pg_isready` / authenticated Redis `PONG` healthchecks turn them green |
| 2 | `migrate` | `db`, `redis` | `service_healthy`, `service_healthy`; it is one-shot and exits `0` |
| 3 | `app` | `migrate`, `db`, `redis` | `service_completed_successfully`, `service_healthy`, `service_healthy` |
| 4 | `nginx` | `app` | `service_healthy` |

`test-migrate` mirrors the database/Redis dependency on `test-db` and
`test-redis`. Three edges deserve their reason stated, because they are easy to
undo by accident:

- **`nginx` waits on the application's health, not its start.** `nginx`
  previously declared only `depends_on: [app]`, which meant "the application
  container was created" — the proxy could begin serving while the application
  was still booting, turning a slow start into a window of `502`s. It is now
  `depends_on: {app: {condition: service_healthy}}`. The gate is the base
  `app` healthcheck, `curl -f http://localhost:8000/health`, which performs a
  real database round-trip; its `interval` / `timeout` / `retries` /
  `start_period` (`30s` / `10s` / `3` / `40s`) are unchanged and bound the wait.
  The intended failure mode is now *no proxy at all* rather than a proxy that
  serves errors. `profiles: [production]` is preserved, so the development
  stack gains no proxy.
- **`app` waits on `redis` for ordering only, not for correctness.** The
  reconciler lease fails open, so the application boots and sweeps even with
  Redis unreachable. Waiting for a healthy `redis` merely avoids starting in the
  fail-open state for the first seconds of a slow Redis boot.
- **`migrate` waits on `redis` for the template-cutover queue fence.** Revision
  `000000000014` inspects pending legacy/batch RQ deliveries before mutating
  anything; the migrate services carry the existing `REDIS__*` settings and
  password secret so those deliveries are observable when job-bearing rows exist.
  An empty database does not contact Redis, so a fresh install does not depend on
  broker state.

**The development tier has a readiness signal.** `docker-compose.override.yml`
used to disable the `app` healthcheck, leaving `up --wait` with nothing to wait
for. That `healthcheck: disable: true` is removed, so the dev `app` inherits the
base `/health` probe. The visible consequence: **`.\Makefile.ps1 up` is slower
and fails loudly on a half-started stack** instead of returning as soon as the
containers exist. That is the intended effect, not a regression.

## Resource Lifecycle and Declarative Policy

### Generic mechanism and native-coordination boundary

The reusable development-process mechanism is
`.ai/tools/docker_resource_lifecycle.ps1`, dot-sourced by `Makefile.ps1`; it
contains no MKOBI project names, paths, tag patterns or budget literals. MKOBI's
resource, ownership, retention and budget declarations live in
`docker/resource-lifecycle.json`. The declarations are consumed by `clean`,
`fullclean`, `worktree-finish`, `worktree-close`, `test-acceptance`, the Docker
build targets and the additive `docker-lifecycle` command surface; the existing
target names and exit codes `0/1/10–15` are preserved, with `worktree-close`
and exit codes `16` (`fetch`), `17` (`merge-proof`) and `18` (`handoff`) added
for pull-request delivery (rulings `DRL-6`, `DRL-7` and `D-17-2`).

Native mechanisms stay authoritative and are coordinated, not duplicated:
Compose project/service/working-directory labels, project and tag identity,
`docker compose config --images` and `docker compose down --rmi local`; BuildKit
builders and native GC; Git worktree/branch state and integration evidence;
Worktrunk `wt list --format json`; and native OpenCode session records with
`busy` and `suspended` active and `idle` inactive. The mechanism adds no custom
cache manager,
scheduler, lease, heartbeat, session tracker, environment registry or worktree
manager. It never calls `docker system prune`, `docker builder prune`,
`docker image prune` or `docker volume prune`, never uses `docker compose down
--rmi all`, and never removes build cache through Compose cleanup. Unmanaged
persistent data is excluded from the entire lifecycle: it is not investigated,
listed as a target, measured against budgets or deleted.

The single read-only five-surface audit implementation is
`.\Makefile.ps1 docker-lifecycle audit [--json]` (callable
`Get-WorkingEnvironmentAudit`), consumed by the
[`audit-worktrees`](../../.agents/skills/audit-worktrees/SKILL.md) skill for
inventory and classification across branches, worktrees, agent sessions, Docker
resources and temporary artifacts, grouped by owner/worktree/session. It never
mutates. Whole-environment batch cleanup is a separate explicit
operator-authorised action with preflight, confirmation, active-session and
persistent-data protection, idempotency and completeness verification across the
environment-owned surfaces (branch, worktree, session ownership evidence, Docker
containers/networks/volumes/images and temporary artifacts); incomplete removal
is reported non-zero (rulings `DRL-10`, `DRL-11`, `DRL-12`). The shared BuildKit
build cache is reported with its structured disposition (`Ownership: shared`,
`Manager: native-buildkit-gc`, `Disposition: native-gc-managed-retained`,
`Retained: true`, `Removed: false`, `GlobalPrune: false`), never removed or
verified as removed by batch cleanup, and cleanup's `Completeness` declares
`Scope: environment-owned-surfaces` with `SharedBuildCacheRetained: true` and
`SharedBuildCacheDisposition: native-gc-managed-retained`.

### Declarative resource lifecycle configuration

`docker/resource-lifecycle.json` is the single MKOBI-specific declaration file;
its shipped `schema_version` is `1`. The values below are the shipped defaults
and units; a future project supplies its own declaration with the same schema.

**Composition, ownership and native tools**

| Key | Shipped value / default | Meaning |
| --- | --- | --- |
| `compose.env_file` | `.env.example` | Tracked env template for env-independent cleanup rendering |
| `compose.files` | dev: `docker/docker-compose.yml`, `docker/docker-compose.override.yml`; test: `docker/docker-compose.test.yml`; acceptance: `docker/docker-compose.yml`, `docker/docker-compose.acceptance.yml`; production: `docker/docker-compose.yml` | Explicit Compose file set per project kind |
| `compose.cleanup_profiles` | dev: `[ci]`; test: `[]`; acceptance: `[production, acceptance]`; production: `[production]` | Profiles passed to scoped cleanup; profile-disabled services require their profile or explicit owned-tag fallback |
| `compose.cleanup_services` | dev: `[app, migrate, rq-worker, frontend, db, redis, tools]`; test: `[test-app, test-migrate, test-db, test-redis]`; acceptance: `[app, migrate, rq-worker, queue-metrics, nginx, acceptance-runner, db, redis]`; production: `[app, migrate, rq-worker, queue-metrics, nginx, db, redis]` | Allowed service labels for the explicit owned-tag removal fallback |
| `compose.build_only_services` | dev: `[frontend, tools]`; test: `[test-migrate, test-app]`; acceptance: `[]` | Build-only services whose image names Compose may generate as `<project>-<service>` |
| `compose.image_tag_patterns` | `[local-*, acceptance-*]` | Checkout-derived owned tag patterns |
| `compose.project_name_templates` | primary: `mkobi`, `mkobi-test`, `mkobi-acceptance`; isolated: `mkobi-{leaf_slug}-{path_hash8}`, `mkobi-test-{leaf_slug}-{path_hash8}`, `mkobi-acceptance-{leaf_slug}-{path_hash8}` | Project-name identity per scope (`primary` or `isolated`) and kind |
| `ownership.project_label` / `working_dir_label` / `service_label` | `com.docker.compose.project` / `com.docker.compose.project.working_dir` / `com.docker.compose.service` | Native Compose ownership labels (containers carry `working_dir`; images/networks/volumes do not) |
| `ownership.integration_ref_prefix` | `refs/mkobi/integrated/` | Durable integration-evidence ref prefix |
| `ownership.integration_evidence_dir` | `.ai/tmp/worktree-integration` | Protected integration JSON directory under the primary checkout |
| `ownership.integration_target_branch` | `feat/react` | Integration target branch |
| `ownership.protected_branches` | `[feat/react, main, codex/*]` | Branches never deleted by cleanup or purge |
| `native_tools` | `git: git`; `docker: docker`; `python: python`; `worktrunk: [wt, list, --format, json]` | Native command bindings |
| `opencode.database_path` | `C:\Users\Om\.local\share\opencode\opencode.db` | Native OpenCode session store read read-only |
| `opencode.sessions_query` | read-only query over `session_v2` selecting id, directory, title, state, created and updated state; `state` is `busy` when `time_busy` is set and `time_idle` is null, `suspended` when `time_suspended` is set, else `idle` | Native session facts used for grouping and active-session protection: `busy` and `suspended` are active, `idle` is inactive; directory presence is not activity proof |
| `opencode.delete_command` | `[opencode, session, delete]` | Native delete command used only by an authorised whole-environment cleanup for a candidate environment |
| `image_classes` | `base_and_builder` (`protected`: `moby/buildkit:*`, `postgres:*`, `redis:*`, `nginx:*`, `node:*`, `python:*`, `uv:*`, `trivy:*`, `actionlint:*`, `alpine:*`); `renovate` (`protected`: `renovate/*`); `legacy_build` (`legacy`: the five legacy image refs in the lifecycle policy) | First-match image disposition; `protected` never removed by scoped fallback; unclassified project images are project-owned ephemeral |
| `concurrency.lock_directory` / `lock_timeout_seconds` | `.ai/tmp/init` / `600` | Existing per-checkout OS file-lock location and timeout for cleanup serialisation |

**BuildKit, disk, persistent data and temporary artifacts**

| Key | Shipped value / default | Meaning |
| --- | --- | --- |
| `buildkit.builder.name` / `driver` / `use` | `mkobi-lifecycle` / `docker-container` / `false` | Dedicated configurable builder; builds materialise and select it through `BUILDX_BUILDER` |
| `buildkit.builder.config_path` | `.ai/tmp/buildkit/mkobi-buildkitd.toml` | Generated BuildKit GC policy path |
| `buildkit.budgets` | worker `oci`; `gc: true`; `reserved_space: 10GiB`; `max_used_space: 30GiB`; `min_free_space: 5GiB`; `keep_duration: 1440h`; policy rules below | Native BuildKit GC budgets; byte strings accept byte or percentage forms such as `10GiB` |
| `buildkit.budgets.policy` | `[0]` `all: false`, filters `type==source.local`, `type==exec.cachemount`, `type==source.git.checkout`, `keep_duration: 48h`, `max_used_space: 1GiB`; `[1]` `all: false`, `keep_duration: 1440h`, `reserved_space: 10GiB`; `[2]` `all: true`, `reserved_space: 10GiB`, `max_used_space: 30GiB`, `min_free_space: 5GiB` | Generated `[[worker.oci.gcpolicy]]` rules |
| `disk.docker_vm.minimum_free` | `{value: 10, unit: GiB}` | Refusal threshold for Docker VM filesystem free bytes; below it reports `refusal: disk-pressure:docker-vm` |
| `disk.docker_vm.probe_image` / `probe_command` | `alpine:3.20` / `[/bin/df, -Pk, /]` | Read-only Docker VM probe (`docker run --rm --network none ...`) |
| `disk.host.minimum_free` | `{value: 20, unit: GiB}` | Refusal threshold for each configured physical host drive's free bytes |
| `disk.host.drives` | `[C, D]` | Host drives checked separately; below budget reports `refusal: disk-pressure:host:<drive>` |
| `disk.vhdx.path` / `maintenance` | `D:\00-Docker\DockerDesktopWSL\disk\docker_data.vhdx` / `separate-host-operation` | Configurable host VHDX path; size reported separately from free-space thresholds and maintenance stays outside cleanup |
| `disk.observations` | `revision: c237c2b0025794e19b4a829c29d50108f65c7ed8`; `docker_vm_free_gib: 879.0`; `host_c_free_gib: 246.37`; `host_d_free_gib: 230.43`; `docker_data_vhdx_bytes: 159784108032` | Provenance observations recorded from research baseline, not thresholds |
| `persistent_data.scope_volume_dispositions` | `primary: pattern-classification`; `isolated: declared-project-volumes-disposable` | Scope-based project-volume disposition: primary uses the protected/disposable patterns below; isolated terminal cleanup removes declared project-owned volumes after project-label verification |
| `persistent_data.protected_volume_patterns` | `[*_postgres*_data, *postgres*, *_app_data, *_redis*_data, buildx_buildkit_*_state]` | Primary/default scope volumes preserved by default; unclassified volumes are protected in every scope |
| `persistent_data.disposable_volume_patterns` | `[*_vite_cache, *_acceptance_live_staging]` | Primary/default disposable patterns; in isolated scope both pattern lists are environment-owned disposable after project-label verification |
| `persistent_data.protected_paths` | `[backups, data/tmp_uploads, docker/secrets]` | Checkout paths that block whole-environment cleanup and are preserved |
| `temporary_artifacts.roots` | `[.ai/tmp]` | Declared temporary-artifact roots inventoried per environment |
| `temporary_artifacts.ephemeral_paths` | `.venv` (`rebuildable`), `frontend/node_modules` (`rebuildable`), `frontend/dist` (`rebuildable`), `.env` (`protected`), `.opencode/plugins/worktrunk.ts` (`protected`), `docker/secrets` (`protected`) | Declared ephemeral disposition per checkout |
| `temporary_artifacts.protected_patterns` | `.ai/tmp/worktree-integration/**`, `.ai/tmp/audit-*`, `.ai/tmp/validator-*`, `.ai/tmp/research-*`, `.ai/tmp/*-amendments*`, `.ai/tmp/*-evidence/**`, `.ai/tmp/*/report.md`, `.ai/tmp/*/evidence/**`, `.ai/tmp/[0-9][0-9][0-9]/**`, `.ai/tmp/[0-9][0-9][0-9]-*` | Protected completion, in-flight, audit, research and validation evidence; never deleted by temporary-artifact cleanup |
| `legacy_cleanup.images` | `mkobi-frontend:node24-q` (id `sha256:1e580c2825c27b06c5bbc13db7d03bacffd9ca9b224a54c3d108575ded24c2c6`, labels `{}`, `keys`); `mkobi-frontend-dev:node24-q` (id `sha256:cb79b98beae30797f94d9c6d9f7c9e9acbd7ceebafd8aa9310b372aab105f801`, labels `{}`, `keys`); `mkobi/codex-gate:6728938` (id `sha256:1e841f582e159b0c77ed08bbfc0ffff52264a8b66ec86438ef2cdc4a6302d9fe`, `mkobi.revision`, `prefix`); `mkobi/nginx:plotly4-q` (id `sha256:b6033dbcb0420db42632bd0617b6e73da59fcb1a2c0ff7730d95c1563c3bec73`, `maintainer`, `keys`); `mkobi/nginx:node24-q` (id `sha256:35098460f032e12b46c53ee2672761404bb4f6a6733e7f8cf66e5497000d86cd`, `maintainer`, `keys`) | Exact one-time legacy image allowlist with recorded IDs and label expectations |
| `legacy_cleanup.networks` | `mkobi-b07-d28dc1a3_default` (`{}`), `mkobi-b07-d28dc1a3-parity_default` (`{}`) | Exact unlabeled zero-container network allowlist |

### Validation and refusals

`Read-DockerResourceLifecycleConfig` refuses an absent file as
`refusal: config-missing: '<path>'`, an unreadable file as
`refusal: config-read-failed`, invalid JSON as `refusal: config-invalid-json`, a
missing engine as `refusal: lifecycle-engine-missing`, and any schema defect as
`refusal: config-schema: <field>: <detail>`. The schema requires
`schema_version: 1`; all eleven top-level sections (`compose`, `ownership`,
`native_tools`, `opencode`, `image_classes`, `buildkit`, `disk`,
`persistent_data`, `temporary_artifacts`, `concurrency`, `legacy_cleanup`);
`dev`/`test`/`acceptance` declarations for compose files, cleanup profiles,
cleanup services and build-only services; non-empty strings and arrays; valid
project-template scopes (`primary`, `isolated`); volume scope dispositions
(`primary: pattern-classification`, `isolated: declared-project-volumes-disposable`);
image dispositions (`protected`, `ephemeral`, `legacy`); ephemeral dispositions
(`rebuildable`, `protected`);
legacy `label_match` values (`keys`, `exact`, `prefix`); boolean `gc`,
`builder.use`, policy `all` and numeric positive budgets; positive lock timeout;
and supported byte-budget units. Disk `{value, unit}` budgets accept positive
numbers with `B`, `KiB`, `MiB`, `GiB`, `TiB`, `PiB` (binary) or `KB`, `MB`,
`GB`, `TB`, `PB` (decimal), case-insensitively. BuildKit size strings must match
a byte or percentage form such as `10GiB`; durations use BuildKit duration
strings such as `1440h`. Every validation refusal happens before any mutation.
Runtime probes and actions likewise refuse with named outcomes
(`refusal: disk-pressure:docker-vm`,
`refusal: disk-pressure:host:<drive>`,
`refusal: disk-probe-failed:<scope>`, `refusal: cleanup-lock-timeout`,
`refusal: confirmation-required`, `refusal: environment-selection-required`,
`refusal: protected-current-checkout`, `refusal: protected-primary-environment`,
`refusal: active-session`, `refusal: active-container`,
`refusal: environment-not-confirmed-orphan`,
`refusal: persistent-data-protected: <path>`,
`refusal: buildkit-builder-create-failed`,
`refusal: buildkit-builder-inspect-failed`,
`refusal: buildkit-driver-mismatch`) and never treat a failed probe as absent
success.

### Native BuildKit cache and build efficiency

At the recorded baseline the observed builders `default` and `desktop-linux`
were both driver `docker` (BuildKit `v0.35.2`, containerd executor, overlayfs
snapshotter). The `docker` driver presets BuildKit parameters and cannot accept
additional configuration, so configurable GC budgets require the declared
dedicated `docker-container` builder with the generated `buildkitd.toml` policy;
a fixed-policy limitation is not an accepted substitute for configurable budgets
and would be a maintainer `pending_decision`, never a passing substitute
(rulings `DRL-3` and `DRL-13`). `build`, `rebuild` and `test-acceptance` call
`Enable-DockerLifecycleBuildKitBuilder`, materialise the policy and select the
declared builder through `BUILDX_BUILDER`; `docker-lifecycle buildkit-bootstrap`
does the same explicitly and refuses on driver mismatch. For an existing builder
the engine writes the generated policy path and checks the driver only; it does
not compare or recreate a running builder when configured budget policy changes,
so a changed policy requires recreating the builder (a recorded limitation
verified at the pinned revision). No custom cache manager
is added, and no `docker builder prune`, `docker system prune` or build-cache
removal runs on finish or on successful integration; `docker compose down --rmi`
never removes build cache. Acceptance is bounded cache growth with retained
build efficiency, not byte-for-byte cache invariance.

The task 483 measurement pinned at revision
`0d87ef5b4b8a199a06c3136ef33112bd9dea24d3` recorded these before/after results
with the same source change and builder policy (all values measured, not
estimated): source-only new unique image layers dev `353.4 -> 6.5 MB`, test
`359.3 -> 12.4 MB`, prod `257.2 -> 16.3 MB`, frontend-dev `6.03 -> 6.03 MB` and
frontend-nginx `0 -> 0 MB` (100% reused); reuse share dev `0.6159 -> 0.9928`,
test `0.6260 -> 0.9869`, prod `0.4596 -> 0.9653`, frontend-dev
`0.9945 -> 0.9935`. Cold image sizes changed dev `1,205,621,870 -> 1,195,168,776 B`,
test `1,264,287,395 -> 1,253,847,776 B`, prod `623,232,694 -> 614,757,231 B`,
frontend-dev `1,397,844,639 -> 1,097,779,080 B` (`-21.5%`) and frontend-nginx
`118,375,654 -> 118,375,651 B`. Cache state at the end of each fresh-builder phase
was `5,903.6 MB -> 4,643.9 MB` (`-21.3%`), with immutable regular layer records
`5,890.4 -> 3,354.1 MB` (`-43.1%`) and `1,276.6 MB` of native mutable
`exec.cachemount` records (node_modules, uv, npm, apt) under the declared 30GiB
budget. The dependency ordering (lock files copied, dependency sync with native
cache mount, then `COPY src`, then project sync), shared `python-common` stage,
apt cache mounts, frontend npm/node_modules cache mounts and `.dockerignore`
exclusions are the applied build-input changes; the remaining frontend-dev
`node_modules` layer and floating apt archive recipe are recorded residuals, and
no absolute cache invariance is claimed. BuildKit cache budgets are enforced by
native BuildKit GC under the generated policy; the audit reports only the
structured shared-cache disposition (`Ownership: shared`, `Manager:
native-buildkit-gc`, `Disposition: native-gc-managed-retained`, `Retained:
true`, `Removed: false`, declared builder/driver, `GlobalPrune: false`), not
observed cache usage, and no manual cache prune runs. Observed cache usage or
policy state is an operator read-only check with native `docker buildx du` /
`docker buildx inspect`. The Docker
VM/host disk budgets and VHDX boundary are documented in
[Import Capacity and Container Resources](docker-capacity.md#docker-vm-host-and-vhdx-disk-budgets).

### Cleanup and audit commands

| Task | Command |
| --- | --- |
| Read-only five-surface working-environment audit | `.\Makefile.ps1 docker-lifecycle audit [--json]` |
| Whole-environment cleanup preflight | `.\Makefile.ps1 docker-lifecycle cleanup-environments --environment <key> --preflight` |
| Whole-environment confirmed cleanup | `.\Makefile.ps1 docker-lifecycle cleanup-environments --environment <key> --yes` |
| One-time allowlisted legacy cleanup preflight | `.\Makefile.ps1 docker-lifecycle legacy-cleanup --preflight` |
| One-time allowlisted legacy cleanup confirmed | `.\Makefile.ps1 docker-lifecycle legacy-cleanup --yes` |
| Materialise/verify declared BuildKit builder and policy | `.\Makefile.ps1 docker-lifecycle buildkit-bootstrap` |
| Declared Docker VM/host free-space report (VHDX size separate) | `.\Makefile.ps1 docker-lifecycle disk-budget [--json]` |
| Remove containers/networks, keep volumes | `.\Makefile.ps1 clean` |
| Remove scoped images and project-owned volumes (prompts) | `.\Makefile.ps1 fullclean` |

`clean` and `fullclean` are env-independent and scoped to the checkout's
development, test and acceptance projects only. `clean` removes containers and
networks and keeps every volume (including the external acceptance staging
volume). `fullclean` uses the scoped plan (`down --rmi local --remove-orphans`
with declared profiles, no `-v`), removes project-labeled images through the
explicit owned-tag fallback (exact refs from `docker compose config --images`,
project/service label verification, exact `docker image rm`, no force, absent as
idempotent success, in-use preserved with a warning), removes project-owned
volumes according to the scope disposition after ownership verification (all
declared project volumes of an isolated checkout; only disposable patterns in
primary/default scope), and removes the external acceptance staging volume under
its label guard. Neither target runs a daemon-global prune, so resources of other
Compose projects stay untouched.
Cleanup is serialised by the existing per-checkout file lock; no new lease,
heartbeat or registry exists. The finish/cleanup separation, resume-only cleanup
(`fullclean --yes --worktree-only`) and explicit cancellation
(`--allow-unmerged`) contracts are in
[Worktree development](worktree-development.md#ownership-and-cleanup) and
`.opencode/commands/finish.md`. Protected completion evidence
(`<primary>/.ai/tmp/worktree-integration/<key>.json`, `refs/mkobi/integrated/*`,
readiness evidence `<primary>/.ai/tmp/worktree-readiness-evidence/<key>.json` and
`refs/mkobi/ready/*`, active task/session evidence and research/validation
evidence under `.ai/tmp`) is not removable temporary-artifact cleanup.

Whole-environment batch cleanup requires explicit operator authorisation with
preflight and confirmation, refuses current/primary environments, active sessions
(native OpenCode `busy` or `suspended`), running containers, non-candidate
classifications and present protected persistent-data paths, protects reuse/active
environments and persistent data, is idempotent (absent resources are success),
and verifies complete removal across the environment-owned surfaces: branch,
worktree registration/directory, session ownership evidence, Docker
containers/networks/volumes/images for the environment's declared projects
(including all declared project-owned volumes of a confirmed orphaned isolated
environment after project-label verification, while primary/shared, foreign,
unlabelled and unmanaged persistent volumes stay protected) and temporary
artifacts. The shared BuildKit build cache is reported with its
structured disposition (`Ownership: shared`, `Manager: native-buildkit-gc`,
`Disposition: native-gc-managed-retained`, `Retained: true`, `Removed: false`,
`GlobalPrune: false`) and cleanup `Completeness` (`Scope:
environment-owned-surfaces`, `SharedBuildCacheRetained: true`,
`SharedBuildCacheDisposition: native-gc-managed-retained`); batch cleanup neither
removes it nor treats its retention as a residual or a false completeness claim,
because it is not an environment-owned surface. Incomplete cleanup or any
residual environment-owned surface is reported non-zero, never as success. The audit remains strictly
read-only and report-only; the `audit-worktrees` skill consumes this single audit
mechanism and invokes no cleanup.

### One-time legacy cleanup procedure

The legacy procedure is separate from per-finish cleanup and runs only with
explicit operator authorisation from `docker/resource-lifecycle.json`'s declared
allowlist: images `mkobi-frontend:node24-q`, `mkobi-frontend-dev:node24-q`,
`mkobi/codex-gate:6728938`, `mkobi/nginx:plotly4-q`, `mkobi/nginx:node24-q` and
unlabeled zero-container networks `mkobi-b07-d28dc1a3_default` and
`mkobi-b07-d28dc1a3-parity_default`. Preflight is read-only per entry: it
verifies the recorded image ID, the expected legacy label set, absence of a
Compose project label and no referencing container (or foreign labels/attached
containers for networks); absent entries are `already-clean` idempotent success,
and changed labels or in-use resources are blocked/preserved. Execution is only
exact `docker image rm <tag>` or `docker network rm <name>` without force,
followed by an absence verification; a second run performs zero mutations. Base
and third-party images, BuildKit builder state, persistent volumes, `backups/`,
active-session environments and unmanaged persistent data are never candidates;
no global prune is called (ruling `DRL-2`).

## Prerequisites

- Docker Engine 20.10+
- Docker Compose v5.8.1 — the `docker compose` plugin, not the legacy
  `docker-compose` binary. The dev Compose Watch rules in
  `docker/docker-compose.override.yml` use `develop.watch.*.initial_sync: true`,
  which Compose v5.8.1 accepts; older releases (including the hosted runner's
  default v2.x plugin) reject `initial_sync` as an additional property.
- PowerShell 7+ — `.\Makefile.ps1` refuses to run on Windows PowerShell 5.1
- uv — host-native Python work only

> **CI Compose pin:** every PR CI job in `.github/workflows/ci.yml` that invokes
> `docker compose` (`ci-static-and-frontend`, `ci-backend-tests`,
> `ci-postgresql18-parity`, `ci-config`, `ci-deployable-images` and
> `ci-assurance-performance`) downloads the official Docker Compose v5.8.1
> Linux x86-64 release binary from
> `https://github.com/docker/compose/releases/download/v5.8.1/docker-compose-linux-x86_64`,
> verifies its pinned SHA-256 before use (`COMPOSE_VERSION` and
> `COMPOSE_LINUX_X86_64_SHA256` in the workflow's top-level `env`), installs it
> into the Docker CLI user plugin directory (`~/.docker/cli-plugins`, which
> takes precedence over the runner's system plugin), and asserts
> `docker compose version` reports v5.8.1 before its first compose invocation.
> A missing download, checksum mismatch or unexpected version fails the job
> closed. The hosted runner's older default Compose is therefore not used by
> those pinned CI jobs. `ci-assurance-static` and `ci-host-contracts` do not
> invoke Compose and do not install it.

## Quick Start

`.\Makefile.ps1` wraps `docker compose` with the correct project name, file
list and `--env-file` for each stack. Run it from the repository root: relative
paths such as `--env-file .env` resolve against the current directory.

### Development

```powershell
# Start the dev stack and block until healthy
.\Makefile.ps1 up

# Stop the dev stack
.\Makefile.ps1 down
```

The raw invocations the task runner performs, for reference:

```bash
# Development stack: 6 services, no nginx
docker compose -p mkobi --env-file .env \
  -f docker/docker-compose.yml \
  -f docker/docker-compose.override.yml up -d

# Any command that mentions frontend must include the override file,
# because no profile makes it start
docker compose -p mkobi --env-file .env \
  -f docker/docker-compose.yml \
  -f docker/docker-compose.override.yml logs -f frontend
```

- Frontend dev server: <http://localhost:5173> (Vite, HMR)
- Backend API: <http://localhost:8010> on the host, container port `8000`.
  Override the host port with `APP_HOST_PORT` when `8010` is taken.

> **Note on `--env-file .env`:** a base-file-only `config` or
> `config --services` **requires** `--env-file .env`. The base compose still
> uses `${VAR:?}` for `DATABASE__PASSWORD`, `MKOBI_APP_PASSWORD`,
> `JWT__SECRET_KEY`, `ADMIN_USERNAME` and `ADMIN_PASSWORD`; without the env file
> interpolation aborts and no config is printed. Every `docker compose
> -f docker/docker-compose.yml` command needs the flag.

> **Note on Cookie Security:** the `AppSettings.cookie_secure` setting defaults
> to `true`, which requires HTTPS for cookies to be sent. Development runs over
> HTTP, so `docker-compose.override.yml` sets `APP__COOKIE_SECURE=false` to allow
> authentication cookies to work. Do not use `false` in production — the default
> is the secure value.

> **Note on the Development Entry Point:** the dev `app` on host port `8010`
> also serves the production React build, which uses secure cookies and
> memory-only token storage and therefore cannot authenticate over HTTP. **The
> intended entry point in development is <http://localhost:5173>**, the Vite dev
> server, which proxies `/api` to `http://app:8000` over the Docker network.

### Testing

Tests run in a separate Compose project, `mkobi-test`, with its own volumes and
network. Credentials there are hard-coded literals; only the ports are
interpolated, so ambient environment variables cannot leak into the stack.

```powershell
# Start test-db + test-redis and wait for them to be healthy
.\Makefile.ps1 test-up

# Run the full suite (default gate)
.\Makefile.ps1 test

# Full suite with the live coverage gate
.\Makefile.ps1 test-all

# Wipe the test volumes, recreate the schema, run the full suite
.\Makefile.ps1 test-fresh

# Forward arguments to pytest verbatim
.\Makefile.ps1 test-select -k some_test -v

# Stop the test stack
.\Makefile.ps1 test-down

# Destroy the test volumes and recreate a clean test database
.\Makefile.ps1 test-reset
```

Run `.\Makefile.ps1 help` for the full target list; that is the single source of
truth for the command surface, so it is not reproduced here.

Note that `test-migrate` is declared in the compose file but the runner never
starts it: the test targets bring up `test-db` and `test-redis` only and then
run pytest with `--no-deps`, because `tests/conftest.py` recreates and migrates
the test database itself (`setup_test_database`).

#### Test Stack Memory

`test-app` runs the single-process gate with **1536 MiB** of memory (the 512 MiB
reservation is unchanged). The value follows the gate's measured peak, not the
other way round: the covered gate on 2026-12-14 peaked at **976,441,344 B
(931 MiB)**, read from the run container's cgroup `memory.peak`
(`docker exec <container> cat /sys/fs/cgroup/memory.peak`, sampled every 30 s
alongside `memory.current`), for the run that finally completed -
`5050 passed, 139 skipped, 1 deselected` in 32 min 23 s, exit 0, coverage
**87.75 %** against the 65 % floor. 1536 MiB is that peak plus about 65 %.

The 1 GiB value this replaced did not fail for want of working set. A test module
raised `UPLOAD__DATA_VOLUME_BUDGET_BYTES` to its guarded-tier value with a raw
`os.environ` write that outlived the module, so every later test's reconciler
took the *budgeted* sweep call while `TestReconcilerLoop`'s stubs still accepted
only the unbudgeted signature. The sweep raised `TypeError` on every tick: 85,513
logged tracebacks in 10.5 minutes, 575 MB of anonymous growth, and the cgroup OOM
at a limit the suite does not actually need. Both halves are fixed in the test
layer (`tests/test_config.py` restores the env through `monkeypatch`;
`tests/test_data_worker.py` accepts `budget_bytes`, `staged`, `entry_budget` and
`seconds_budget`), and with the storm gone the same suite peaks at 931 MiB.

**This is a test-harness limit approved by the maintainer. It is not a product
envelope and it is not a `PERF-R3` precedent**: `PERF-R3` keeps its full force -
no performance finding may be closed by spending more CPU, memory, timeouts, caps
or budgets - and no production or development limit moves with this value. A
ceiling raised to pay for a leak is the mistake this section records; the value
here is derived from a gate that completes.

#### The Test Stack Runs the Working Tree

`test-app` bind-mounts `../src:/app/src`, `../tests:/app/tests` and
`../docker:/app/docker` over the copies the `test` image stage baked in at build
time. The gate therefore grades the files in the working tree, not the image: a
test-side edit is measured without an image rebuild, and the run is no longer
indistinguishable from a rebuild. `../docker` is mounted because
`tests/test_config.py` resolves that directory as
`Path(__file__).resolve().parent.parent / "docker"`; without the mount the suite
would keep asserting against the image's baked copy of the compose files.
`test-migrate` bind-mounts `../alembic:/app/alembic` for the same reason —
`alembic.ini` resolves `script_location` as `%(here)s/alembic`, so a newly
authored migration was otherwise invisible to it.

Two consequences follow from those mounts being writes-through to the host:

- Any stray artefact a test leaves behind in `src/` or `tests/` can appear in the
  working tree. The mounts are world-writable and writes go straight through to
  the host; only `__pycache__/` is not a concern, because
  `PYTHONDONTWRITEBYTECODE=1` is set in the image.
- The test targets invoke pytest with `-o cache_dir=/tmp/pytest_cache`. `/app` is
  `root:root 755` and unwritable by the container's non-root `app` user, so
  pytest's default `.pytest_cache` write fails with `Errno 13`. The same class of
  problem is already solved for the linters by `RUFF_CACHE_DIR` and
  `MYPY_CACHE_DIR` in `docker-compose.override.yml`.

See [Testing](../06-backend/testing.md) for what the fixtures guarantee, and what
they do not.

#### Production acceptance lane

`test-acceptance` is the reusable production-equivalent lane. It runs the
authoritative base file under the production profile and executes a selected
module through the Dockerfile `test` stage against those services:

```powershell
.\Makefile.ps1 test-acceptance tests/test_staging_capacity.py
.\Makefile.ps1 test-acceptance tests/test_auth_service.py::TestAuthService::test_case
.\Makefile.ps1 test-acceptance --scenario edge-tls      # nginx + TLS smoke
```

- **Composition.** `-p mkobi-acceptance-<suffix>`, the generated
  `docker/secrets/acceptance.env`, `-f docker/docker-compose.yml -f
  docker/docker-compose.acceptance.yml --profile production`. The base file is
  the authority; the override layers only isolation (project, image tag,
  credentials, test-only TLS, dynamic loopback ports) and adds the
  `acceptance-runner` (`test` stage, `profiles: [acceptance]`).
- **Fidelity.** `ENV: production`, `read_only: true`, non-root `USER app`, the
  `prod` / `frontend-nginx` targets, PostgreSQL 18, Redis 7.4, the resource
  limits and `FORWARDED_ALLOW_IPS`. The lane pins `build.target: prod` for `app`
  so an inherited `DOCKER_TARGET=dev` cannot weaken the build.
- **Selection.** Arguments are forwarded to pytest verbatim — a module path or a
  node id. No marker is introduced (`--strict-markers` is on and only `release`
  is registered). `--scenario edge-tls` runs the built-in smoke instead: one
  request to `https://nginx/health` in-network (verified with the run's own
  certificate) plus the operator path on the assigned loopback port.
- **Prerequisites (preflight, measured).** Docker VM memory, the declared-limits
  and reservation sums plus the runner, the live container working set, free host
  disk, the one missing base image and the five external build inputs (apt,
  PyPI, npm, uv installer, Docker Hub). An unavailable input refuses with a named
  message before the build starts. The images are built **before** the stack
  starts, because the build and a running 3-service production profile do not fit
  in a small VM's remaining headroom together. The first run pays the base-image
  pull and a cold `prod` build.
- **Isolation.** Worktree-derived project, distinct image tag, derived edge
  subnet with a collision preflight, Docker-assigned loopback ports, acceptance-
  scoped Redis secret files and a per-run self-signed certificate minted by the
  Git-bundled `openssl.exe` (absolute path — `openssl` is not on `PATH`). The
  material lives under the git-ignored `docker/secrets/` tree.
- **Cleanup and evidence.** The acceptance lane's own ephemeral project teardown
  runs `down -v --remove-orphans` after every run, green or failed, through the
  env-independent teardown (both `--profile production` and `--profile
  acceptance`, derived non-secret staging coordinates and fixed dummy
  credentials; never `docker/secrets/acceptance.env`). `clean` and `fullclean`
  also remove that project with the acceptance ownership protection: `clean`
  keeps every volume including the external staging volume, while `fullclean`
  uses the scoped plan without `-v`, removes project-owned volumes according to
  the scope disposition (isolated scope treats declared project volumes as
  disposable; primary scope preserves declared protected persistent volumes), and
  removes the external staging volume under its
  `com.mkobi.acceptance.worktree` label guard.
  Keep the printed preflight, the `docker compose config` render and the
  `docker inspect` output as the run's evidence; nothing is written into the
  repository.
- **What it cannot carry.** A module that patches configuration in process or
  mocks a filesystem probe (`tests/test_staging_capacity.py` replaces
  `shutil.disk_usage`) does not become live-service evidence by running here: the
  lane supplies the production-shaped services, and the module still decides what
  it exercises. The joint scenarios are not out of scope: the lane runs
  `tests/test_live_joint_upload_acceptance.py` in its two registered scenarios,
  `joint-ingestion` and `joint-ingestion-constrained` (see
  [Joint upload acceptance](#joint-upload-acceptance-live-and-constrained)), and
  the constrained-volume procedure is task 458, which extends this override by
  mounting its bounded filesystem at `UPLOAD__TEMP_DIR`. What stays task 282's is
  the joint release gate: the lane runs the scenarios, the gate assembles their
  evidence and owns the verdict.

See [Testing](../06-backend/testing.md) for what the fixtures guarantee, and what
they do not.

#### Constrained-volume acceptance (staging)

`tests/test_constrained_volume_acceptance.py` is the reusable procedure for a
genuinely size-bounded staging filesystem shared by `app` and `rq-worker`. It
runs through the lane above; there is no second entry point:

```powershell
# The whole procedure (provision, verify, execute both refusals, clean up)
.\Makefile.ps1 test-acceptance tests/test_constrained_volume_acceptance.py

# The same run with the module's live observations and counts as the transcript
.\Makefile.ps1 test-acceptance tests/test_constrained_volume_acceptance.py `
    -o log_cli=true --log-cli-level=INFO
```

- **Mechanism (recorded per run).** A size-capped `tmpfs` named volume (the
  `local` driver with `type=tmpfs`, `device=tmpfs`,
  `o=size=<bound>,uid=100,gid=101,mode=0700`), declared `external: true` under
  a name derived from the checkout identity (`<project>-acceptance-staging`,
  truncated to Compose's 63 characters). The *bound* is a measured decision:
  the highest power-of-two MiB between 32 and 128 that fits the memory headroom
  above the lane's start floor, printed by the preflight and written into
  `docker/secrets/acceptance.env`. The *reserve* is one quarter of it — always
  positive and strictly below the bound. The documented alternative for a bound
  above ~512 MiB, or when staging must survive a full stop, is a loopback ext4
  image (`truncate` → `losetup` → `mkfs.ext4` → `nsenter -t 1 -m -- mount`,
  cleaned by `umount` → `losetup -d`); this lane does not implement it, so a
  bound that large is out of its reach.
- **Mount point.** `/app/data/tmp_uploads` — the bucket `UPLOAD__TEMP_DIR` — as
  a nested mount under `app_data:/app/data` in `app`, `rq-worker` and the
  runner, never at `/app/data`. `staging_capacity.available_bytes()` measures
  `UploadSettings.temp_dir`, so the bound must sit exactly there; a bound at the
  data root would neither constrain the staging reserve nor keep `batches/`,
  `users/` and the log family out of the small filesystem.
- **External-volume guard.** `external: true` is a safety guard: if the
  provisioning step did not run, Compose refuses to start with
  `external volume "<name>" not found` (exit 1) instead of silently mounting an
  unbounded empty directory at the staging path.
- **Two refusals, never one.** With a positive reserve the application's
  `503 UPLOAD_STORAGE_UNAVAILABLE` + `Retry-After` necessarily precedes the
  filesystem's `ENOSPC` for any app-mediated write, so "a managed upload yields
  `ENOSPC`" can never happen. The lane therefore produces the filesystem's
  refusal with a direct, non-preflighting write **inside the `app` container**,
  and the module asserts, separately, that a managed member upload is refused by
  the reserve preflight with `503` + `Retry-After` and that no accepted aggregate
  or retained partial is left behind (the declared member stays undeclared).
  Freeing space alone restores the managed member path; no manual repair is
  needed.
- **Ordering.** Provision: create the labelled volume → attach it (the tmpfs
  root is already `uid=100,gid=101,mode=0700`). Clean up: `compose down -v` →
  `docker volume rm`, with the volume's `com.mkobi.acceptance.worktree` label
  asserted before removal. The order is not cosmetic: `down -v` does not remove
  an external volume, `Assert-ProjectOwnership` covers containers only (measured
  on Compose v5.8.1: images, networks and volumes carry no
  `com.docker.compose.project.working_dir` label, so ownership attributes
  collisions only via containers, not universally from resources), and the
  loopback variant's mount survives `compose down` (its `docker volume rm` then
  fails "volume is in use"). `docker volume prune` is never used. When the
  derived staging volume exists but its label is absent/different or inspection
  fails, the volume is preserved and the acceptance project reports failure
  naming the volume and label.
- **Isolation and persistence.** Only the acceptance project's containers,
  networks and volumes and the one labelled external volume are created and
  removed, on success and after a failed run; sibling worktrees, the main
  checkout and unrelated Docker volumes are never addressed. `clean` and
  `fullclean` carry the same acceptance ownership pre-flight as the lane, and a
  foreign-labelled staging volume is never removed (it is preserved and reported
  as an acceptance failure on `fullclean`). `tmpfs` contents are lost when the
  last consumer exits and neither `tmpfs` nor the loopback mount was measured
  across a Docker Desktop restart, so the procedure assumes no persistence of
  the bounded staging area.
- **Resource prerequisite.** The preflight prints the bound and refuses before
  building when the VM cannot hold the lane's start floor plus at least 32 MiB
  of bound, naming the owner and the missing memory. The bound is memory the
  scenario makes resident, so it is evaluated with the same live working set
  the rest of the lane uses.
- **Permitted usage.** `--no-build` reuses the tagged images, but the acceptance
  runner bakes `tests/` at build time: a changed module needs the default
  (building) invocation. Selection is forwarded to pytest verbatim, so a node id
  or `-k` expression may narrow the module's five steps; a narrowed run that
  skips the fill will fail its own preconditions rather than pass vacuously.
- **Retained evidence.**
  `docker/secrets/acceptance-staging-probe.json` (git-ignored, beside the run's
  TLS material) records the mechanism, the declared bound, the positive
  reserve, both services' `statvfs` facts and device identities and the in-app
  `ENOSPC` refusal. Keep it with the printed preflight, the verification
  transcript and the module's live log; nothing is written into the repository.
- **What the mocked cases cannot do.** `tests/test_staging_capacity.py` replaces
  `shutil.disk_usage` with a fixed value, so its cases prove byte arithmetic
  only and cannot stand in for a real refusal (audit F1b). That the real `app`
  and `rq-worker` accept the mount under `read_only: true` and their non-root
  user is this procedure's own acceptance, not an inherited premise.

#### Joint upload acceptance (live and constrained)

`tests/test_live_joint_upload_acceptance.py` is the reusable live instrument for
task 282's verification step 2 and pass criterion 5. It reaches the API only
through the real nginx/TLS ingress (in-network `https://nginx`, verified against
the run's own certificate). It runs through the lane; there is no second entry
point. The scenarios are split across **two staging configurations**, selected by
scenario name (and the module's explicit node ids), never by a hidden flag:

```powershell
# live: default app_data staging, base 4 GiB reserve
.\Makefile.ps1 test-acceptance --scenario joint-ingestion

# constrained: the task 458 bounded tmpfs
.\Makefile.ps1 test-acceptance --scenario joint-ingestion-constrained

# a module-path run of the joint module defaults to live
.\Makefile.ps1 test-acceptance tests/test_live_joint_upload_acceptance.py `
    -o log_cli=true --log-cli-level=INFO
```

- **Why two configurations.** `managed_batch.max_intermediate_bytes` (128 MiB)
  plus the reserve cannot fit a small bound: the managed worker reserves that
  cap above the free-space reserve, so a *successful* managed batch cannot run
  on the bounded volume. No criterion asks it to - a refused upload never reaches
  the worker. Raising the bound until the worker fits (~512 MiB of VM RAM on a
  3.83 GiB VM) was rejected: it would distort the measured constrained volume
  rather than change the production budget.
- **live (`joint-ingestion`).** Managed member uploads carry a payload below and
  above the multipart rollover threshold the shipped parser applies (read from
  `MultiPartParser.spool_max_size`, never hardcoded); each is followed through
  the real worker to a terminal completed state with one completed
  batch/member and the uploaded CSV's persisted dashboard data. It also proves
  parser-slot saturation and the clean-baseline occupancy guard: the first read
  is an offset, every later read is non-decreasing, and the refusal/peak deltas
  equal the module's own ledger. The burst stops when the published record shows
  `peak_in_use == slots` and an excess admission was refused with the same
  retryable `503 UPLOAD_STORAGE_UNAVAILABLE` + `Retry-After` problem,
  distinguished by the slot reason. Slots and temporary resources must return to
  the baseline after success, refusal and a cancelled request.
- **constrained (`joint-ingestion-constrained`).** Only the refusal scenarios
  run. The known-size refusal is decided before a partial exists
  (`ingestion_batch_service.py::_preflight_member_capacity`); the mid-write
  refusal is decided while the body is written block by block
  (`_write_admitted_member_block`): the volume is given just enough headroom for
  both up-front preflights to pass, then two real concurrent managed member
  uploads contend for it. A genuinely length-less part is not producible through
  the buffering edge, so the recorded discriminator is the seam (the refused
  block size), and the module says so rather than faking a transport. After each
  rejection no aggregate, partial or leaked reserve remains and the declared
  member stays undeclared; freeing only the module's own `.acceptance/` filler
  restores managed member admission with no restart, and the module's `statvfs`
  reading tracks the app's published `capacity.observed_free_bytes` with the
  mount total equal to the declared bound and app/worker sharing it.
- **What it does not do.** It is the instrument, not the acceptance: task 282
  runs the joint gate and owns the verdict. It does not derive the production
  reserve (`X-3`), does not choose the maintainer's operations reserve value
  (`X-8`), and does not restate the lane, the observable or the bounded volume.
  The run's measured facts - slots, threshold, payload sizes, attempts, peak,
  refusal counts, bound and reserve - live in the run transcript, not here.

> **Test Port Security Note:** host ports are intentionally exposed so the
> suite can be run natively from a host terminal during development.
> - **Risk is LOW** — the test database holds no production data and uses
>   default test passwords.
> - **Shifted defaults** — `15434`, `6381`, `8001` avoid the ports a dev or
>   production stack already uses, so both can run at once.
> - **For shared machines:** consider binding to `127.0.0.1` instead of the
>   default `0.0.0.0` to prevent cross-talk between developers.
> - **For CI/CD:** run inside the container
>   (`docker compose -p mkobi-test -f docker/docker-compose.test.yml exec test-app uv run pytest`)
>   to avoid exposing ports at all.

### Production

```powershell
# Add the production reverse proxy on top of the base stack
docker compose -p mkobi --env-file .env \
  -f docker/docker-compose.yml --profile production up -d
```

The `production` profile adds two services, `nginx` and `queue-metrics`. `redis`
and `rq-worker` are not profile-gated and are already part of the base stack.

The `app` service build target is `${DOCKER_TARGET:-prod}`. Set `DOCKER_TARGET` in the
shell environment to build a different stage — the shell wins over `--env-file`:

```bash
# DOCKER_TARGET is interpolated into build.target; it is not a declared build arg
DOCKER_TARGET=dev docker compose -p mkobi --env-file .env \
  -f docker/docker-compose.yml build app
```

Passing `--build-arg DOCKER_TARGET=...` instead would have no effect: `docker/Dockerfile`
declares only `DEBIAN_MIRROR` and `UV_VERSION` as build args. The variable selects a
Dockerfile **stage**, which `build.target` does, so no build arg is involved.

## Daily Operations

`.\Makefile.ps1` covers the daily loop. The equivalent raw commands are listed
for diagnosis; they carry the same project name, file list and `--env-file` the
runner uses.

| Task | Task runner | Raw command basis |
|------|-------------|-------------------|
| Start | `.\Makefile.ps1 up` | `up -d --wait` on the dev pair |
| Stop | `.\Makefile.ps1 down` | `down --remove-orphans` on the dev pair |
| Status | `.\Makefile.ps1 ps` | `ps` on the dev pair |
| Logs | `.\Makefile.ps1 logs [service]` | `logs -f --tail=200 [service]` |
| Shell | `.\Makefile.ps1 shell` | `run --rm --no-deps app bash` |
| Command in `app` | `.\Makefile.ps1 exec <cmd>` | `exec app <cmd>` |
| Rebuild | `.\Makefile.ps1 build` / `rebuild` | `build` / `build --no-cache` |

A few operations are intentionally not wrapped, because they destroy data or
print secrets. Run them deliberately:

```bash
# Raw destructive dev teardown: this DOES remove declared protected volumes and
# is not the normal cleanup path. Use .\Makefile.ps1 clean / fullclean instead.
docker compose -p mkobi --env-file .env \
  -f docker/docker-compose.yml -f docker/docker-compose.override.yml down -v

# Resolved configuration — prints interpolated secrets, do not paste it
docker compose -p mkobi --env-file .env \
  -f docker/docker-compose.yml -f docker/docker-compose.override.yml config
```

`.\Makefile.ps1 clean` and `fullclean` cover the scoped cleanup across the
checkout's development, test and acceptance projects (`mkobi`, `mkobi-test` and
`mkobi-acceptance` in the primary checkout, with derived names elsewhere).
`clean` removes containers and networks and keeps every volume (including the
external acceptance staging volume); `fullclean` prompts, uses `down --rmi local
--remove-orphans` without `-v` plus the explicit owned-tag fallback, removes
project-owned volumes according to the scope disposition (all declared project
volumes for an isolated checkout; declared disposable patterns only in
primary/default scope, which keeps protected persistent volumes), and removes the
labelled acceptance staging volume under its
`com.mkobi.acceptance.worktree` guard. Neither target runs a daemon-global
prune, so images and volumes belonging to other Compose projects on
the same daemon are left untouched, and neither removes build cache (the shared
build cache is managed by native BuildKit GC). Cleanup is
env-independent: it renders with the tracked `.env.example` (dev/test) and
derived non-secret placeholders plus dummy credentials (acceptance), so a
missing or corrupt `.env` / `docker/secrets/acceptance.env` never blocks
teardown and is never modified. The additive lifecycle/audit commands are in
[Cleanup and audit commands](#cleanup-and-audit-commands).

## Development Workflow

### Hot Reload

- **Backend:** uvicorn `--reload` with `--reload-exclude /app/tests/`. On
  Windows, Docker Desktop's gRPC-FUSE bind mounts deliver no inotify events, so
  the dev `app` service also sets `WATCHFILES_FORCE_POLLING=true` and
  `WATCHFILES_POLL_DELAY_MS=400`; without those, reload never fires.
- **Frontend:** Vite dev server with hot module replacement. Native Docker
  Compose Watch is the single file-synchronisation source:
  `docker/docker-compose.override.yml` declares `services.frontend.develop.watch`
  as narrow `sync` rules for `src`, `public`, `index.html`, `tsconfig*.json` and
  `eslint.config.js`, `sync+restart` for `vite.config.ts`, and `rebuild` rules
  for `package.json` and `package-lock.json`. Each sync rule uses
  `initial_sync: true` (Compose v5.8.1; older releases reject the key), the
  directory rules ignore `**/coverage/**`,
  `**/dist/**` and `**/.ai/**`, and no broad `../frontend` initial sync is
  declared. The eight host source bind mounts are removed so synced files land
  on the container filesystem (the copied image tree), where kernel inotify
  works; only the `frontend_vite_cache` volume remains, and `node_modules` stays
  built into the image. Polling is removed: the dev Compose environment declares
  neither `CHOKIDAR_USEPOLLING` nor `WATCHPACK_POLLING` (and no bounded switch),
  `docker/Dockerfile.frontend.dev` declares no polling `ENV`, and
  `frontend/vite.config.ts` `server.watch` declares no polling timers; it keeps
  only the `server.watch.ignored` exclusions (`**/coverage/**`, `**/dist/**`,
  `**/.ai/**`) so non-reactive artifacts stay out of the watched surface while
  configuration files and Vite inputs stay watched. `Makefile.ps1` starts the
  hidden detached native `docker compose watch --no-up frontend` client after a
  healthy `up`, keeps `restart` re-creating it, stops both the `docker.exe`
  wrapper and `docker-compose.exe` child on
  `down`/`clean`/`fullclean`/`worktree-finish`/`worktree-close`, and runs `dev-watch` attached
  with `up --remove-orphans --watch`.

### Frontend Development

- Dev server: <http://localhost:5173>
- Proxies `/api` to the container address `http://app:8000`; the host port
  (`8010` by default) is irrelevant to the browser
- React 18 + TypeScript, TanStack Query
- `npm` lives in the frontend images only — see Docker Internals below

### Backend Development

- FastAPI with automatic reload
- PostgreSQL with hot reload support
- Shared `app_data` volume for temp files

### Cookie Configuration

`AppSettings.cookie_secure` controls cookie security:

- `true` (default) — requires HTTPS, use in production
- `false` — works over HTTP, set by the development override

## Testing

For the isolated test environment, its volumes, its network and the runner
targets, see [Quick Start](#quick-start). The essentials:

- Standalone compose, no merge with the dev or production stack
- Separate services (`test-db`, `test-redis`, `test-migrate`, `test-app`),
  volumes (`test_postgres19_data`, `test_redis_data`) and network (`test_network`)
- Configurable host ports: `TEST_DB_HOST_PORT` (`15434`), `TEST_REDIS_HOST_PORT`
  (`6381`), `TEST_APP_HOST_PORT` (`8001`) — read only by this compose file, which
  runs without `--env-file`, so override them by shell export
- Hard-coded credentials, so no ambient variable can change them
- No port or volume conflicts with the dev stack, because the two stacks are
  separate Compose projects
- Production-equivalent conditions come from a third lane, not from this stack:
  `.\Makefile.ps1 test-acceptance <module|--scenario edge-tls>` runs the base
  production compose under its own worktree-derived project (see
  [Production acceptance lane](#production-acceptance-lane))

`tests/conftest.py` applies `os.environ.setdefault` for the database **connection**, so
Compose values win inside the container while native host runs keep working defaults.
The two database **names** are the exception: `DATABASE__DBNAME` and
`DATABASE__TEST_DBNAME` are assigned unconditionally, overriding the `bidb_test` that
`docker/docker-compose.test.yml` hardcodes on `test-app`, because every run must own a
database no other run targets. The schema is created and migrated by `conftest`, not by
`test-migrate` — see [Testing](../06-backend/testing.md) for the per-run naming.

## Production Deployment

### RQ Worker

Runs the Redis Queue worker for background task processing (CSV uploads, data
aggregation). It is part of the base stack, not a production-only service.

- **Command:** `["/app/.venv/bin/python", "-m", "mkobi.rq_worker_wrapper"]` —
  identical in both the base file and the dev override
- **Depends on:** `redis` (healthy), `migrate` (completed successfully)
- **Environment:** as `app`, plus `AUTO_MIGRATE: "false"` — migrations belong to
  the `migrate` service
- **Shares volume:** `app_data`, so it sees the same upload and temp files as
  the app
- **Mounts** `alembic/` and `alembic.ini` read-only, for migration rollback
- **Redis target:** both tiers set `REDIS__HOST`, `REDIS__PORT` and `REDIS__DB`
  in the service environment; the worker derives its connection from those
  settings, the same settings the producer uses.
- **Redis authentication:** the worker and the app read the stack credential
  through `REDIS__PASSWORD_FILE=/run/secrets/redis_password`, backed by a
  generated, git-ignored file (`docker/secrets/redis_password`). The Redis
  server reads `requirepass` from the matching generated config
  (`docker/secrets/redis.conf`). One secret per stack: the test stack uses
  `docker/secrets/test_redis_password` / `test-redis.conf`. The value is never a
  command argument, a Compose interpolation, a logged URL or healthcheck output.
  **These files must exist before `up`**: `.\Makefile.ps1` generates or reuses
  them on each start, so a raw `docker compose ... up` requires a prior
  `.\Makefile.ps1 up`, `test`, or an equivalent provisioning step. A missing
  secret fails the affected path closed — Redis rejects the unauthenticated
  command — instead of silently running without authentication. The coordinated
  **production** cutover (plan 15 step 3) is still pending, and so is the
  multi-issuer design that would lift the issuer-locality gate. The topology
  itself is not pending: the image `CMD` starts one `uvicorn` process with no
  `--workers` (`docker/Dockerfile`), and the dev override runs `--reload` with no
  worker fan-out, so both stacks run a single issuer. The legacy credential `GET`
  route was retired (task 287), leaving the POST with the handle in the body as
  the only retrieval path.

> **Note:** the RQ worker is the only execution path for background work. There
> is no in-process fallback queue; `core/task_queue.py` is an RQ submission seam
> that enqueues onto Redis. See
> [Task Queue Migration](./task-queue-migration.md) for the historical plan.

#### Switching the RQ version on a clean queue

The producer (`app`) and the consumer (`rq-worker`) must run the same RQ
version; a 2.9 producer with a 3.0 worker (or the reverse) is not supported.
The switch is a lock and image change only, so the queue must be empty first.

1. Confirm no jobs are pending:

   ```powershell
   docker compose -p mkobi --env-file .env -f docker/docker-compose.yml -f docker/docker-compose.override.yml exec redis sh -c 'REDISCLI_AUTH="$(cat /run/secrets/redis_password)" exec redis-cli LLEN rq:queue:default'
   ```

   The credential is read from the mounted secret inside the container, so it
   never appears in the command line or the output. Let the worker drain any
   non-zero length before switching.

2. Rebuild both Python services from the current `uv.lock` and recreate them:

   ```powershell
   docker compose -p mkobi --env-file .env -f docker/docker-compose.yml -f docker/docker-compose.override.yml build app rq-worker
   docker compose -p mkobi --env-file .env -f docker/docker-compose.yml -f docker/docker-compose.override.yml up -d app rq-worker
   ```

   The `rq-worker` healthcheck must report a registered worker with a fresh
   heartbeat before the queue is used again. `migrate` runs `alembic upgrade
   head`; its template-cutover queue fence imports the sealed RQ classification
   seam only when job-bearing rows exist, so an empty database remains unaffected
   by queue state.

3. **Rollback to rq 2.9.1** is the same procedure with the previous lock:
   restore the `uv.lock` revision that pins `rq 2.9.1`, rebuild `app` and
   `rq-worker`, and recreate them on an empty queue. No job data is migrated.

### Nginx Reverse Proxy

Optional production reverse proxy, and one of the two services gated by the
`production` profile (the other is `queue-metrics`). Serves the React SPA static
files and proxies API requests to FastAPI at `app:8000`.

- **Depends on:** `app`, on condition `service_healthy` — the proxy does not start
  until the application's `/health` probe passes. See
  [Readiness and Start Order](#readiness-and-start-order)
- **Ports:** `80:80` and `443:443` — `443` terminates TLS; `80` answers with a
  permanent redirect to the configured public host, except the plain-HTTP
  `/health` probe route
- **Networks:** `edge` only, with the fixed address `${NGINX_EDGE_IP:-172.30.0.10}`.
  It does not join `default`; see
  [`FORWARDED_ALLOW_IPS`](#forwarded_allow_ips-trusted-proxy-address)
- **TLS inputs:** `NGINX_PUBLIC_HOST` and the operator-supplied certificate/key,
  whose host paths are `NGINX_TLS_CERTIFICATE_HOST_PATH` /
  `NGINX_TLS_CERTIFICATE_KEY_HOST_PATH` and which are mounted read-only at
  `/etc/nginx/tls/cert.pem` and `/etc/nginx/tls/key.pem`.
  `NGINX_TLS_ENABLED` is pinned `true`; the entrypoint refuses to start when a
  TLS file is absent or unreadable
- **Volumes:** nginx config template and render entrypoint mounted read-only; the
  entrypoint renders `${NGINX_CLIENT_MAX_BODY_SIZE}` and the TLS placeholders
  into `/tmp/nginx.conf` (tmpfs) and starts nginx with `-c /tmp/nginx.conf` under
  `read_only: true`
- **Ships the built SPA bundle** — the bundle is baked into the edge image at
  build time by `COPY --from=frontend-builder /app/frontend/dist
  /usr/share/nginx/html`, the same stage the app image uses. No host
  `frontend/dist` directory is mounted, and the build fails when the bundle
  carries no `index.html`.
- **Security hardening:**
  - `read_only: true` — immutable root filesystem
  - `tmpfs` for runtime-writable paths: `/tmp`, `/var/cache/nginx`, `/var/run`
    (nginx writes cache and PID files there). `/var/log/nginx` is intentionally
    absent — both logs stream to stdout/stderr, so the directory is not written
    and needs no `tmpfs` entry.
  - `security_opt: no-new-privileges:true` — the same privilege-escalation
    guard `app`, `rq-worker` and `migrate` carry
  - All volumes mounted read-only (`:ro`)
  - Healthcheck verifies an HTTP response, not just config syntax

> **Note on `no-new-privileges`:** the option is safe under this image's
> shipped posture. `no_new_privs` denies privilege *gained* through `execve` of
> a setuid binary; it does not deny nginx's root master calling `setuid()` to
> drop to the `nginx` user, and workers are forked rather than exec'd. The edge
> therefore keeps the guard without losing the user drop.
>
> **Note on capabilities:** the edge deliberately does not set `cap_drop`. nginx
> binds the privileged ports `80` and `443`, which need `CAP_NET_BIND_SERVICE`;
> dropping all capabilities would require retaining that one (for example
> `cap_drop: ALL` with `cap_add: [NET_BIND_SERVICE]`) or moving the listeners to
> unprivileged ports.

See [Deployment](../10-deployment/deployment.md) for the nginx configuration,
including [TLS at the production edge and the operator cutover
gate](../10-deployment/deployment.md#tls-at-the-production-edge-ops-019).
For how a failed `app` start behaves behind this dependency, see
[Failed start / terminal restart policy](../10-deployment/deployment.md#failed-start--terminal-restart-policy).

## Environment Configuration

Managed-import admission capacity (`MANAGED_BATCH__*`) and the `rq-worker`/`db`
resource variables (`WORKER_*`, `DB_*`) are optional and documented in
[Import capacity and container resources](docker-capacity.md).

### Which .env File to Use

| File | Purpose | Values |
|------|---------|--------|
| `.env` (repository root) | Development — ready to use | Working development values |
| `docker/.env.development` | Development template | `CHANGE_ME` placeholders — must be copied |
| `docker/.env.production.example` | Production template (tracked) | Placeholder-only example — copy to the ignored live file before deployment |
| `docker/.env.production` | Production deployment (git-ignored) | Fill-in target — never committed |

```bash
# Development with the root .env (no setup needed)
docker compose -p mkobi --env-file .env \
  -f docker/docker-compose.yml \
  -f docker/docker-compose.override.yml up -d

# Or with a copied template
cp docker/.env.development docker/.env    # then replace CHANGE_ME values
docker compose -p mkobi --env-file docker/.env \
  -f docker/docker-compose.yml \
  -f docker/docker-compose.override.yml up -d

# Production: copy the tracked example to the git-ignored live file and fill it
cp docker/.env.production.example docker/.env.production   # then set real values
docker compose -p mkobi --env-file docker/.env.production \
  -f docker/docker-compose.yml --profile production up -d
```

> **Makefile backup targeting:** `backup`, `restore`, `restore-redis`,
> `prune-backups` and `backup-age-check` default to the development stack (root
> `.env` plus the override) and accept `--target production` to run against the
> production compose set and `docker/.env.production` instead. The production
> pre-flight requires the five base variables only and does **not** require the
> development-only `DATABASE__ADMIN_PASSWORD`. A backup publishes one verified
> recovery set — a `bidb-<stamp>/` directory with `manifest.json` and a
> `COMPLETE` marker — into the local `./backups/` store in development. A
> production backup **requires** an explicit off-host root (`--offhost <mount>`
> or `MKOBI_BACKUP_OFFHOST_ROOT`) and never falls back to a local path; restore,
> prune and the age check only consume verified sets. `rehearse-restore` always
> uses the test stack and refuses a production target. See
> [Backup and Restore](../10-deployment/deployment.md#backup-and-restore).

> **Note on Development Credentials:** in development, weak passwords are allowed
> for `ADMIN_USERNAME` and `ADMIN_PASSWORD`, so the `CHANGE_ME_*` values in
> `docker/.env.development` start the stack as they are — replace them for anything
> beyond a local scratch stack, and never carry them to production.

### Required Variables

The base compose file uses `${VAR:?}`, so these must be present or Compose
aborts before it will print a config or start anything:

| Variable | Description |
|----------|-------------|
| `DATABASE__PASSWORD` | PostgreSQL superuser password |
| `MKOBI_APP_PASSWORD` | Application database role password |
| `JWT__SECRET_KEY` | JWT signing secret |
| `ADMIN_USERNAME` | Initial admin email address (must be a valid email; local provisioning writes `admin@example.com`) |
| `ADMIN_PASSWORD` | Initial admin password |

The development override adds `DATABASE__ADMIN_PASSWORD` to the same list.

Those five are enough to get past interpolation — **not** enough to get a running
stack. One more name is required in practice: `CORS_ORIGINS`.

#### `CORS_ORIGINS` Is Required in Practice

The base compose file supplies `${CORS_ORIGINS:-["http://localhost:5173"]}` to all
four Python services (`migrate`, `app`, `rq-worker` and `queue-metrics`), so
interpolation never aborts on this name. A `:-` default keeps the stack
*starting* only when the defaulted value is itself acceptable, and this default
is a **placeholder origin** that the production or staging tier — which the base
file pins for all four services — refuses while `Settings` is being constructed.
A production or staging operator must therefore set `CORS_ORIGINS` explicitly,
to real domains.

The refused origins, the exact error message, the services it surfaces on, the
`docker/.env.production.example` template note and a worked example are documented once, in
the [Security Checklist](../10-deployment/security-checklist.md), under *Required in
Practice but Carrying a Default*. No YAML layer supplies origins: a non-Compose run
with no `CORS_ORIGINS` resolves to the field default of an empty list, not to any
shipped origin. The development override is unaffected: it defaults to
`["http://localhost:3000"]` and runs at the `development` tier, where placeholders
are allowed.

> **Security Note:** `${VAR:?}` enforces presence only, not strength; strength is
> checked by the production- and staging-gated predicates in `Settings` at startup. The base
> compose file pins `ENV: production` as a literal, so `ENV=staging` in an env file
> no longer downgrades the tier — only the development override sets otherwise.
> `ADMIN_PASSWORD` is the sharpest case: presence is all Compose checks, so a
> password shorter than 8 characters starts the stack and is then refused by the
> application. See [Configuration](../06-backend/configuration.md#admin-credentials).

### Key Variables

| Variable | Description |
|----------|-------------|
| `ENV` | Environment tier. A literal `production` in the base compose file — not interpolated, so an env file cannot change it. The development override declares `development` for `migrate`, `app` and `rq-worker` |
| `DOCKER_TARGET` | Build target for `app` (default `prod`). `migrate` and `rq-worker` are pinned to `prod` in the base file, and the development override hard-codes `dev` for `migrate` and `app` — so this variable changes the `app` image only |
| `DATABASE__HOST` | Database host |
| `LOGGING__LEVEL` | Logging level (`DEBUG`/`INFO`/`WARNING`/`ERROR`). Governs `app`, `rq-worker` and the `migrate` service |
| `MKOBI_MIGRATE_STRUCTURED_LOGGING` | Set to `"true"` on the base `migrate` service only. The explicit opt-in `alembic/env.py` reads before routing migration events through structured logging on stderr; unset keeps host `alembic` invocations on `alembic.ini` logging |
| `RECREATE_TEST_DB` | Recreate the test database on startup. Supplied only by the test compose (`test-app`); the base and dev stacks leave it at `false`. See the note below |
| `APP__COOKIE_SECURE` | Cookie `Secure` attribute. Defaults to `true`; the dev override sets `false` |
| `REDIS__HOST`, `REDIS__PORT` | Redis address. Must be `redis` inside a container, since the default `localhost` resolves to the container itself |
| `FORWARDED_ALLOW_IPS` | uvicorn trusted-proxy set for `X-Forwarded-For`. Base `app` trusts the **single edge address** `${NGINX_EDGE_IP:-172.30.0.10}` — the fixed address `nginx` holds on the dedicated `edge` bridge; the dev override sets `127.0.0.1` (trust nothing). Never a subnet and operator-overridable; a mismatch fails safe with no log output. **Never `*`** — see the note below |
| `APP_HOST_PORT` | Host port for the dev `app` (default `8010`, bound to `127.0.0.1`); read by the development compose via `${APP_HOST_PORT:-8010}` |
| `FRONTEND_HOST_PORT` | Host port for the dev `frontend` (default `5173`, bound to `127.0.0.1`); read by the development compose via `${FRONTEND_HOST_PORT:-5173}` |
| `TEST_DB_HOST_PORT`, `TEST_REDIS_HOST_PORT`, `TEST_APP_HOST_PORT` | Host ports for the test stack (defaults `15434`, `6381`, `8001`). Read only by `docker/docker-compose.test.yml`, which runs without `--env-file`, so they are supplied by shell export, not from `.env`. See [Published Host Ports](#published-host-ports) |
| `CORS_ORIGINS` | Allowed origins. Defaults to `["http://localhost:5173"]` in the base file, `["http://localhost:3000"]` in the dev override. No YAML layer supplies origins; the base default is a placeholder the production and staging tiers refuse — see [Required Variables](#cors_origins-is-required-in-practice) |
| `MANAGED_BATCH__*`, `WORKER_*`, `DB_*` | Optional managed-import capacity and container resources with conservative defaults; see [Import capacity and container resources](docker-capacity.md) |

> **`RECREATE_TEST_DB=true` now fails in the production-pinned base stack.** Since
> the least-privilege change, `app` and `rq-worker` run as `mkobi_app` and no longer
> receive `DATABASE__ADMIN_USER` / `DATABASE__ADMIN_PASSWORD`, so the recreation
> path cannot build its admin URL and startup raises `Admin database URL is required
> for test database recreation`. It previously worked there. This is fail-closed and
> unreachable in every shipped compose file — only the test compose sets the flag,
> and it also supplies the admin credentials — but it is a behaviour change if you
> had set the variable by hand.

#### `FORWARDED_ALLOW_IPS` (trusted proxy address)

The base `app` service declares
`FORWARDED_ALLOW_IPS: "${NGINX_EDGE_IP:-172.30.0.10}"`, the **single fixed
address** `nginx` holds on the dedicated `edge` bridge
(`ipv4_address: ${NGINX_EDGE_IP:-172.30.0.10}`, subnet
`${EDGE_SUBNET:-172.30.0.0/24}`). The development override sets `127.0.0.1`.
uvicorn's `ProxyHeadersMiddleware` consults `X-Forwarded-For` only when the
direct peer is exactly this address; when it is, uvicorn walks the forwarded
chain in reverse and returns the first host **not** in the set — not the
client-supplied left-most entry.

- **Trust one edge address, not a subnet.** Both sides derive from the same
  `NGINX_EDGE_IP` value, so the trusted address and nginx's declared address
  cannot drift. An operator who moves nginx changes that variable (and
  `EDGE_SUBNET` if needed) and recreates `app` and `nginx` together. Nothing else
  on `default` can spoof a forwarding header, because only the edge address is
  trusted.
- **nginx is edge-only.** `app` joins `default` plus `edge`; `nginx` joins
  `edge` only and has a single route to the app. A dual-homed edge made Docker
  DNS return both app addresses and upstream connections round-robin over
  `default`, where nginx's source address is not trusted, so client attribution
  was intermittent. Edge-only membership makes the observed peer deterministic.
- **The value is tier-scoped in compose, not baked into the image.** It is an
  environment value on the service, so an operator can override it without an
  image rebuild. The Dockerfile is unchanged.
- **A mismatch fails safe but silently.** If the value does not match the peer's
  actual address, no peer is trusted, the forwarded header is never read, and
  behaviour reverts to the single-bucket state. uvicorn's `proxy_headers` module
  does not log, so there is **no diagnostic output** for a mismatch.
- **The development tier trusts nothing, explicitly.** No dev ingress path sets
  a forwarding header: the Vite proxy has no `xfwd` option and there is no
  `nginx` container in the dev stack. `127.0.0.1` states this so the tier
  difference is visible and cannot drift silently. The dev `app` also stays on
  `default` alone (`networks: !override`), so the fixed `edge` subnet is never
  created on a developer machine.
- **Never use `*`.** Wildcard trust returns the left-most, client-controlled
  forwarded entry with no untrusted-hop walk, turning this availability defect
  into a brute-force bypass. Do not write it, not even in a comment.

This setting depends on `docker/nginx/nginx.conf.template` continuing to emit
`X-Forwarded-For` on the proxied `location /api` path, and on the edge holding
that fixed `edge` address. The template is the shipped production config; a
`docker network rm mkobi_edge` or recreate on a changed subnet is described in
[Deployment](../10-deployment/deployment.md#operator-gate-creating-and-recreating-the-edge-network).

## Docker Internals

### Multi-Stage Build Architecture

`docker/Dockerfile` defines the following stages:

| Stage | Description |
|-------|-------------|
| `frontend-builder` | Builds the React SPA (intermediate stage) |
| `python-common` | Shared pinned Python/uv/user base for `base` and `prod-base` |
| `base` | Common base with system dependencies |
| `prod-base` | Minimal runtime base for production |
| `dev` | Development environment with hot reload |
| `test` | Environment for running tests |
| `frontend-nginx` | Production edge carrying the built SPA bundle |
| `prod` (default) | Production image with one Uvicorn process |

**python-common**
- Pinned `python:3.12-slim-bookworm` digest, Debian mirror configuration,
  checksum-verified `uv` installer, non-root `app` user and `/app` workdir
- Shared by `base` and `prod-base` so the common base layers are built once

**base**
- Extends `python-common`; system dependencies `build-essential`, `libpq-dev`,
  `libmagic1` (required for server-side MIME detection in the upload pipeline),
  `curl` inherited from `python-common`
- Apt archive and package-list installs use native BuildKit cache mounts

**frontend-builder**
- Node 24 LTS Alpine pinned by digest
- `npm ci` then `npm run build` with native BuildKit cache mounts for
  `/root/.npm` and `sharing=locked` `/app/frontend/node_modules`; the old
  ~915 MB immutable `node_modules` layer is eliminated
- Output: `frontend/dist/`

**dev**, **test** and **prod** dependency ordering
- Each copies `pyproject.toml`, `uv.lock` and `README.md`, then runs
  `uv sync --frozen [--no-dev] --no-install-project` with a native
  `/root/.cache/uv` cache mount **before** `COPY src/`; the project is then
  installed with a second frozen `uv sync`. A source edit reuses the dependency
  and project layers instead of re-creating the 241–347 MB dependency layer.
- `dev` runs with `--reload` and copies alembic files after the project install.
- `test` adds the test-only `git` package (the rollback conductor contract tests
  build a real scratch Git repository), copies tests/source/alembic and the
  compose files needed by tests, sets `ENV=test` and runs pytest by default. The
  copies are a fallback only: at run time `test-app` bind-mounts `src/`, `tests/`
  and `docker/` over them, so the suite reads the working tree (see
  [The Test Stack Runs the Working Tree](#the-test-stack-runs-the-working-tree)).
  The `tests/test_makefile_test_shadow.py` skip gate is coupled to this image: its
  cases skip when `pwsh` or `git` is missing, so dropping `git` from this stage
  would silently turn 24 tests back into skips. Those cases are not executed in
  the image today regardless — the image also lacks `pwsh`.
- `prod` installs production dependencies only (`--no-dev`), copies the frontend
  build artifacts from `frontend-builder`, runs one Uvicorn process (no
  `--workers` fan-out) matching the connection-pool budget, and includes a
  `HEALTHCHECK` directive (curl `/health`). Scale horizontally by adding replicas.

**prod-base**
- Extends `python-common`; runtime dependencies only `libpq5`, `libmagic1` and
  inherited `curl`; no build tools
- Git-free: `git` is installed in the `test` stage only, so `prod-base` and
  `prod` carry no VCS binary. The boundary is verified with `command -v git ||
  echo no-git` in the built image, which prints `no-git`

**frontend-nginx**
- Extends the pinned `nginx:1.30.8-alpine` digest; copies `frontend/dist` from
  `frontend-builder` and fails when `index.html` is absent.

**frontend dev image (`docker/Dockerfile.frontend.dev`)**
- A single unnamed stage from the pinned `node:24-alpine` digest, not a named
  Dockerfile stage; copies package files, runs `npm ci` with a native
  `/root/.npm` cache mount, then copies `frontend/` and starts Vite. It declares
  no polling `ENV`, and the dev Compose service declares no polling variable
  either: the Compose Watch rules live in `docker/docker-compose.override.yml`
  and `frontend/vite.config.ts` `server.watch` keeps only the ignored
  non-reactive artifact exclusions with no polling timers.

> **Layer cache contract.** The build-efficiency regression
> (`tests/test_docker_build_efficiency.py`) pins the stage contracts, pinned
> digests, non-root user, healthcheck/build commands, dependency-before-source
> ordering, cache mounts, shared base and `.dockerignore` hygiene. The measured
> before/after layer and BuildKit cache results are in
> [Native BuildKit cache and build efficiency](#native-buildkit-cache-and-build-efficiency).

> **`npm` is not in the backend images.** It exists only in `frontend-builder`
> (a Node image) and in the separate `docker/Dockerfile.frontend.dev` used by
> the `frontend` service. The `app` container is a Python image, so a frontend
> build cannot be executed inside it. Build the bundle from the `frontend`
> service or on the host.

### Build Examples

```bash
# Build a specific target
docker build -f docker/Dockerfile --target dev -t mkobi:dev .
docker build -f docker/Dockerfile --target prod -t mkobi:prod .
docker build -f docker/Dockerfile --target test -t mkobi:test .

# Force a full rebuild
docker build -f docker/Dockerfile --no-cache --target prod -t mkobi:prod .
```

Layer caching is preserved by copying `pyproject.toml`, `uv.lock` and
`README.md` before `COPY src/`, installing locked dependencies with
`--no-install-project` and native cache mounts before the project sync, sharing
the `python-common` stage, keeping the frontend build in its own stage with npm
and `node_modules` cache mounts, and applying the repository-root `.dockerignore`
to the build context. Every service that builds declares `context: ..`, so that
one root file is the build context for all of them; there is no
`docker/.dockerignore`. The `docker compose ... build`/`rebuild` targets select the
declared `mkobi-lifecycle` builder through `BUILDX_BUILDER`; raw `docker build`
commands above use the current default builder unless `BUILDX_BUILDER` is set.

## Health Checks

| Service | Method | Notes |
|---------|--------|-------|
| `db` | `pg_isready -U postgres -d bidb` | |
| `app` | `curl -f http://localhost:8000/health` | `start_period: 40s`; inherited by the dev override, so `up --wait` gates on it in development too |
| `redis` | `test "$(REDISCLI_AUTH="$(cat /run/secrets/redis_password)" redis-cli ping 2>/dev/null)" = "PONG"` | Authenticated PING: the credential is read from the mounted secret inside the container and never appears in argv (`-a`) or the probe output. Because redis-cli exits 0 even on `NOAUTH`, the probe requires the exact `PONG` reply, so a wrong or missing credential fails closed. The command substitution is escaped as `$$(cat ...)` in Compose so the literal `$(cat ...)` reaches the shell. |
| `rq-worker` | Python one-liner: `from mkobi.rq_worker_wrapper import main; main()` | A per-queue registry probe against `rq:workers:default` with a fresh-heartbeat check, not a broker ping; window `interval 10s / timeout 10s / retries 3 / start_period 60s`. The timeout accommodates the full `mkobi` package import (~6.5s). Kept identically in the dev override — the override disables nothing. |
| `queue-metrics` | `/app/.venv/bin/python -c "…urlopen('http://127.0.0.1:9101/healthz')"` | Listener liveness only (production profile). Redis reachability is the scraped `mkobi_metrics_scrape_up` series, so a Redis outage does not restart a correctly-reporting exporter |
| `nginx` | `wget -q -O /dev/null http://127.0.0.1/health` | GET of the plain-HTTP `/health` route, which stays off the HTTPS redirect and is proxied to the app, so the probe needs no TLS trust store and still exercises the edge→app path. The IPv4 literal is deliberate: `localhost` resolves to `::1` first inside the image, so the probe would pass on the IPv6 socket while IPv4 was refused, and an IPv6-only regression would never fail readiness |

The dev override no longer disables the `app` healthcheck, so
`.\Makefile.ps1 up` (which runs `up -d --wait`) waits for `/health` to answer
before returning. See [Readiness and Start Order](#readiness-and-start-order).

> **Note on the `rq-worker` probe:** it observes the worker registry, not the
> broker. A Redis `ping` is green even when the worker is dead, wedged or in a
> startup retry; the registry probe instead requires a live worker with a fresh
> heartbeat **subscribed to the configured queue** (`rq:workers:<queue>`), so a
> fresh worker consuming a different queue is correctly unhealthy. The heartbeat
> parser and TTL are shared with the queue exporter in `core/rq_registry`.

## PostgreSQL Locale Configuration

PostgreSQL 18 (production base) and PostgreSQL 19 (dev override / test) use
the `builtin` locale provider with `C.UTF-8` collation, configured via
`POSTGRES_INITDB_ARGS`:

```yaml
POSTGRES_INITDB_ARGS: "--locale-provider=builtin --locale=C.UTF-8"
```

This provides:

- **Immutable collation version** (fixed at `1`) — no collation mismatch errors
  on image updates
- **Full UTF-8 support** for both Latin and Cyrillic characters
- **No index corruption risk** from OS locale changes

The `-bookworm` Debian tag is used for stability. When upgrading to `-trixie` in
the future, no collation refresh is needed — the builtin provider is immutable.

## Troubleshooting

### Database connection issues

```bash
# Is the database ready?
docker compose -p mkobi --env-file .env \
  -f docker/docker-compose.yml \
  -f docker/docker-compose.override.yml exec db pg_isready -U postgres

# Or, with the task runner:
.\Makefile.ps1 exec pg_isready -U postgres
```

Database logs: `.\Makefile.ps1 logs db`.

### Migration issues

```powershell
# Apply migrations
.\Makefile.ps1 migrate

# Show current vs head
.\Makefile.ps1 migration-status

# Detect model/schema drift (alembic check, hermetic test DB)
.\Makefile.ps1 migration-check
```

`migration-check` runs `alembic check` as a one-shot in the **test** compose
against `bidb_test` — not the dev database. It requires an already-migrated test
database: against an unmigrated one, `alembic check` creates `alembic_version`
and then falsely reports no drift. Like `migrate` and `migration-status`, it
takes the migration advisory lock, so a blocked run fails with
*"refusing to migrate"* (a lock verdict, not a drift verdict). It cannot detect a
changed server default or a changed native-enum label.

### SIGBUS Error in the Frontend Container (Windows)

```
npm error signal SIGBUS
npm error command sh -c vite --host 0.0.0.0
```

**Root cause:** cross-OS filesystem incompatibility. Mounts from Windows NTFS to
Linux containers through gRPC FUSE or SMB layers cause memory-alignment issues
when Node.js/Vite accesses files.

**Fix already in place:** the `frontend` service builds from a dedicated image,
`docker/Dockerfile.frontend.dev`, which installs `node_modules` inside the image
at build time. The host source bind mounts are removed: Compose Watch syncs
changed files into the container filesystem (where kernel inotify delivers
events) instead of mounting Windows source paths, and a `node_modules` volume is
not used. Vite file polling is removed as well, so neither the container nor the
watcher polls the host filesystem.

If the symptom persists, clear the Vite cache volume:

```powershell
docker volume rm mkobi_frontend_vite_cache
```

### Frontend not loading

```bash
# Rebuild the frontend service — the only place a bundle can be built
docker compose -p mkobi --env-file .env \
  -f docker/docker-compose.yml \
  -f docker/docker-compose.override.yml up -d --build frontend

# Frontend container logs
docker compose -p mkobi --env-file .env \
  -f docker/docker-compose.yml \
  -f docker/docker-compose.override.yml logs -f frontend

# Backend logs, if the API is what fails
.\Makefile.ps1 logs app
```

Remember that the base file alone does not define `frontend`; the override is
required.

On Windows, a blank page or `Failed to fetch dynamically imported module` on a
`localhost` URL can come from a stale Docker Desktop IPv6 relay listener on
`[::1]:5173` rather than from Vite. The dev stack binds its published ports to
`127.0.0.1`; check with `netstat -ano | findstr :5173` that no `[::1]` listener
remains.

### PostgreSQL 18/19 Collation Version Error

When starting PostgreSQL 18 or 19 containers you may see repeated log messages like:

```
ERROR:  syntax error at or near "COLLATION_VERSION"
LINE:  ALTER DATABASE template1 REFRESH COLLATION_VERSION
```

**Why this is harmless:** a known incompatibility between the Debian
`postgresql-common` package (used in the postgres image) and PostgreSQL 18's
stricter parser. `REFRESH COLLATION_VERSION` was valid in PG16/17, but
PostgreSQL 18 and later require `REFRESH COLLATION VERSION`.

**Why it does not affect this project:** the `builtin` locale provider creates an
immutable collation version (always `1`), so this refresh is never needed. The
database starts and operates correctly despite the log lines. These messages
are cosmetic and require no action.

### "required variable X is missing a value" error

Compose cannot interpolate a variable the compose file requires with
`${VAR:?}`. Ensure you:

1. Have a `.env` file in the repository root
2. Pass `--env-file .env` with every base-file command — without it,
   `DATABASE__PASSWORD`, `MKOBI_APP_PASSWORD`, `JWT__SECRET_KEY`,
   `ADMIN_USERNAME` and `ADMIN_PASSWORD` are all missing and the command aborts
   before producing any output

This affects read-only commands too: a base-file `config` or `config --services`
without `--env-file .env` fails in exactly the same way.

`.\Makefile.ps1` now runs a pre-flight check (`Assert-DevEnv`) before any target
whose compose invocation reads `.env`. It reads `.env` itself and stops with a
message that names the exact problem — a missing file, a missing variable, an
empty or whitespace-only value, or a `CHANGE_ME` placeholder (a warning only, the
dev tier still starts). Because the check runs first, a broken `.env` is reported
as the variable that is wrong instead of as a compose interpolation error followed
by the misleading "did not become healthy within 180 seconds" message.

An environment/interpolation failure is reported before the stack is started.
Any other `up -d --wait` failure prints the project container status
(`docker compose ps -a`) and distinguishes a startup crash from a genuinely slow
start. A service that has `Exited` with a non-zero code or is `Restarting`
crashed at startup, so raising `--wait-timeout` will not help; read the cause with
`.\Makefile.ps1 logs <service>`. A stack whose containers are running but not yet
healthy is reported as a genuinely slow start, with the timeout advice; if the
status cannot be read (for example the Docker daemon is unreachable), that is
reported instead. For example, an out-of-envelope value such as
`MANAGED_BATCH__MAX_MEMBERS=700` (above the 657 declaration ceiling) crashes
`app` and `rq-worker` at startup while `Settings()` is constructed. Teardown targets (`down`, `clean`, `fullclean`) are
deliberately not gated and render env-independently (`.env.example` for dev/test,
fixed non-secret placeholders for acceptance), so a stack can still be removed
while `.env` or `docker/secrets/acceptance.env` is missing, partial or corrupt;
cleanup never reads those files and leaves them unchanged.

## Security

1. **Non-root user:** the application runs as `app` (not root)
2. **Read-only filesystem:** `nginx` uses `read_only: true` with explicit `tmpfs`
   mounts for the cache, PID and rendered-config paths
3. **No privilege escalation:** `app`, `rq-worker`, `migrate` and `nginx` use
   `security_opt: no-new-privileges:true`, blocking privilege escalation through
   `setuid`/`setgid` binaries
4. **Minimal capabilities:** `app`, `rq-worker` and `migrate` drop all Linux
   capabilities via `cap_drop: ALL` — they bind no privileged port. The edge is
   the exception: it binds port 80, which needs `CAP_NET_BIND_SERVICE`, so it
   keeps its capabilities and relies on the read-only filesystem and the
   `no-new-privileges` guard instead
5. **Secrets:** use Docker secrets or environment variables; the script never
   mutates `COMPOSE_PROJECT_NAME`, which would leak into unrelated invocations
6. **`.env` is never committed** to version control
7. **Production:** change all default passwords and the JWT secret
8. **Base images are pinned by digest** in the Dockerfile and the compose files,
   so every build resolves the same bytes; the `uv` installer is verified
   against a pinned SHA-256 before it runs
9. **Image scanning is not wired.** The former `docker/scripts/scan-images.ps1`
   had no schedule, no target and no CI path, so it was deleted rather than kept
   as a control that reads as one. Add a real scanner to CI before claiming CVE
   coverage.

> **Important:** the dev override sets `read_only: false` on `app` and
> `rq-worker`, because both stream files into the configured staging root
> `/app/data/tmp_uploads` (`UPLOAD__TEMP_DIR`) and write the per-user residence
> `<UploadSettings.temp_dir>/users/<uuid>` beneath it, and share the `app_data`
> volume. Production keeps `read_only: true`.

### Volume vs tmpfs for Data Directories

`app_data` is used for `/app/data` rather than tmpfs mounts, with one deliberate
exception: the multipart spool.

- **Why the volume for data:** the `app_data` named volume inherits the
  ownership set in the Dockerfile (`chown -R app:app /app/data`), so the
  non-root `app` process (uid 100, gid 101) can write it, and the worker reads
  the same bytes from the same mount.
- **Why not tmpfs for data:** a tmpfs is ephemeral and memory-backed, and a
  worker in a different container cannot see the app's mount.

#### Multipart spool tmpfs

- **The mount:** `docker/docker-compose.yml` mounts a bounded tmpfs at
  `/run/mkobi-upload-spool` and sets `TMPDIR` to it. It is a distinct path from
  `/app/data/tmp_uploads`: a tmpfs over that path would mask the `app_data`
  volume and hide the file the app admitted.
- **Why it is not the artefact volume:** Starlette spills a multipart part that
  outgrows its in-memory threshold to a temporary file. On `app_data` an
  abandoned body would compete with the 50 GiB artefact-and-log budget, so the
  spool is isolated from the artefacts.
- **Non-root writability:** tmpfs mounts are root-owned by default, so this one
  carries `uid=100,gid=101,mode=0700` — the `app` user the Dockerfile creates —
  plus `noexec,nosuid,nodev`, because the spool only ever holds request bytes.
- **The cap:** `size=` is `${SPOOL_TMPFS_SIZE_BYTES:-268435456}` (256 MiB). The
  mount size is independent of `UPLOAD__SPOOL_CAPACITY_BYTES`, which is the
  ceiling the application declares and grades at startup: the B07 overlay sets
  it to 50 GiB for its disk-backed spool on the `app_data` volume and does not
  resize this mount. `UPLOAD__SPOOL_DIR`, `UPLOAD__SPOOL_CAPACITY_BYTES` and
  `UPLOAD__SPOOL_PARSER_SLOTS` (default 2) let `Settings` refuse at startup a
  spool smaller than `slots x (UPLOAD__MAX_FILE_SIZE_MB + 1 MiB of multipart
  framing)`, i.e. 202 MiB at the shipped 100 MiB per-file ceiling. Raise
  `SPOOL_TMPFS_SIZE_BYTES` and the declared capacity together for a spool that
  is this tmpfs. tmpfs pages are charged to the
  container's memory cgroup, so the spool ceiling is inside the app's declared
  memory limit rather than extra headroom.
- **Parser slots are enforced; the per-body byte ceiling is not:** the managed
  ingestion-batch member upload route takes one of `UPLOAD__SPOOL_PARSER_SLOTS`
  (default 2) parser slots before the body is read and refuses the extra
  concurrent admission with the retryable `UPLOAD_STORAGE_UNAVAILABLE` problem,
  so the mount can never be asked to spool more parts at once than the startup
  check proved sufficient. The legacy upload route was retired.
  The streamed pre-parse body ceiling for a *single* request is still unimplemented
  and belongs to plan 10: nginx accepts up to `512m` at the edge, so one oversized
  stream can still fail mid-request with `ENOSPC` instead of an early `413`.

## Performance Tips

1. **Use layer caching:** order Dockerfile commands from least to most frequently
   changing
2. **Multi-stage builds:** exclude build dependencies from the final image
3. **uv:** faster than pip for dependency installation
4. **`--no-dev`:** excludes development dependencies in production

## File Structure

```
.
├── .dockerignore                   # Build context exclusions (applies to every `context: ..` build)
├── .env                            # Environment variables (gitignored, required for --env-file)
├── .env.example                    # Template for .env
├── Makefile.ps1                    # Developer task runner (PowerShell 7+)
├── docker/
│   ├── docker-compose.yml            # Base compose: db, migrate, app, redis, rq-worker (+ nginx profile)
│   ├── docker-compose.override.yml   # Development overrides, incl. frontend
│   ├── docker-compose.test.yml       # Standalone test environment
│   ├── Dockerfile                    # Multi-stage backend build (+ frontend-builder)
│   ├── Dockerfile.frontend.dev       # Frontend dev image (avoids Windows SIGBUS)
│   ├── init-scripts/
│   │   └── 01-create-app-role.sh     # DB initialization (creates mkobi_app role)
│   ├── nginx/
│   │   ├── nginx.conf.template       # Nginx edge config template (production profile)
│   │   └── entrypoint-render.sh      # Renders config + TLS placeholders, fail-fast checks
└── frontend/
    ├── dist/                         # Built frontend (generated)
    └── ...
```

## Migration from Old Setup

If migrating from a single-stage Dockerfile:

1. Review the multi-stage `docker/Dockerfile`
2. Update the compose file to specify the build target
3. Test each environment (dev, test, production)
4. Update CI/CD pipelines to use the new targets

## Application Data Directories

### Temporary and Upload Folders

The application uses several directories for file processing, managed through
the `app_data` volume. This volume-based approach (instead of tmpfs) ensures
correct ownership for the non-root `app` user.

| Directory | Path (Docker) | Purpose | Lifecycle |
|-----------|---------------|---------|-----------|
| `tmp_uploads` | `/app/data/tmp_uploads` (the configured root, `UPLOAD__TEMP_DIR`) | Shared staging volume: the capacity preflight measures it, the cross-process volume lock is keyed by it, and it is the flat compatibility sweep base | Files left directly in it are reclaimed by the lease-guarded periodic reconciler tick (`STALE_PROCESSING_CLEANUP_INTERVAL_SECONDS`, default 300 s); its `users/` subdirectories hold the residences below |
| `uploads` (per-user) | `/app/data/tmp_uploads/users/<user_id>` (under `UPLOAD__TEMP_DIR`) | Per-user residence: the route streams the accepted upload into it and the committed artefact is renamed to its admitted name in the same directory; the worker reads from here | The worker deletes the artefact after processing completes (success or failure); stale `*.csv*` files are reclaimed by the periodic sweep, which never removes the user directories |
| `logs` | `/app/data/logs` | Application log files only when `LOGGING__LOG_FILE` points here — the base compose file does not project that path key and the dev override blanks it, so a `.env` value does not reach the container | Rotated by `LOGGING__FILE_MAX_BYTES` x (`LOGGING__FILE_BACKUP_COUNT` + 1) plus one in-flight record; `LOGS_RETENTION_DAYS` is the database-row retention, never a file age |

### Upload Temp Directories

There is one configured staging root, `UPLOAD__TEMP_DIR` (defaults to
`platformdirs.user_data_dir("mkobi", "ZOO") / "tmp_uploads"`; overridden in
Docker to `/app/data/tmp_uploads`). Two sweep bases derive from it, and
`cleanup_stale_temp_files()` sweeps both:

- **Owned per-user residence** - `<UploadSettings.temp_dir>/users/<uuid>`, i.e.
  `/app/data/tmp_uploads/users/<user_id>` in Docker. `get_user_temp_dir`
  creates it; the managed member upload route streams the incoming bytes into it
  (`get_user_temp_dir(current_user.id)`), and the accepting transaction renames
  the streamed file to `<log_id><extension>` in that same directory. The worker
  reads the admitted path from there. The periodic sweep enters each UUID-named
  directory exactly one level and leaves both the `users` segment and the user
  directories themselves in place.
- **Flat compatibility base** — the configured root itself. It is kept for the
  pre-279 layout: the sweep's single-level `*.csv*` pass reclaims any file left
  directly in it and never descends into the `users` segment above. The root is
  also the volume the capacity preflight measures and the one the cross-process
  volume lock is keyed by; the route writes no upload bytes to it directly.

**Lifecycle:**
1. Initial temp file created with prefix `upload_{uuid4}` during streaming,
   inside `get_user_temp_dir(user_id)` (the per-user residence)
2. Before that partial exists, the declared size is preflighted against the
   configured root's free-space reserve and the aggregate artefact-and-log budget;
   every write block is re-admitted under that root's volume lock
3. On commit, the streamed file is renamed to `<log_id><extension>` in the same
   directory and the processing job is enqueued with that admitted path
4. The worker reads the admitted path and deletes the artefact after processing
   completes (success or failure)
5. If processing fails before the rename, the route's `finally` unlinks the
   partial it streamed; after a successful rename there is no second copy to
   remove
6. Orphaned files (24h or older) reclaimed by `cleanup_stale_temp_files()`, on the
   lease-guarded periodic reconciler tick (`STALE_PROCESSING_CLEANUP_INTERVAL_SECONDS`,
   default 300 s) — not at startup

### Cleanup Configuration

| Variable | Description | Default |
|----------|-------------|---------|
| `STALE_FILE_THRESHOLD_HOURS` | Age threshold for stale temp files; a budget pressure pass reclaims only files already past it and never shortens it | 24 |
| `LOGS_RETENTION_DAYS` | Retention of terminal `processing_logs` rows, purged at startup by `DatabaseStarter.cleanup_old_logs` on `postgres_data` (outside the `app_data` budget) | 90 |

The optional rotating file log is bounded separately by
`LOGGING__FILE_MAX_BYTES` x (`LOGGING__FILE_BACKUP_COUNT` + 1) — 60 MiB at the
defaults, and reserved as `L` in the aggregate storage budget; see
[Logging](../06-backend/logging.md#log-output). The 50 GiB artefact-and-log
budget, its charge order and its refusal path are in
[Temp File Cleanup → The Aggregate Budget](../03-processing/file-cleanup.md#the-aggregate-budget-dp-10-7-v2).

See [Temp File Cleanup](../03-processing/file-cleanup.md) for the complete
cleanup architecture.

## Cross-References

- [Run Guide](../99-reference/run-guide.md) — complete application run
  instructions
- [Deployment](../10-deployment/deployment.md) — production deployment
  strategies
- [Task Queue Migration](./task-queue-migration.md) — background task processing
  setup
- [Temp File Cleanup](../03-processing/file-cleanup.md) — file cleanup
  architecture
- `.\Makefile.ps1 help` — authoritative list of task-runner targets

## Reference

### Docker Image Versions

The per-service image and its base/override selection are listed under
[Containers](#containers). Digest pins for those images are recorded in
[Dependency Maintenance → Verified discovery](../10-deployment/dependency-maintenance.md#verified-discovery).
The frontend builder and development base are Node 24 LTS; see
[Multi-Stage Build Architecture](#multi-stage-build-architecture). To update an
image, check Docker Hub for the latest tag and change the compose files.

## License

MIT
