# Research 480 — Docker storage ownership, native lifecycle mechanisms and working-environment baseline

- **Task:** `480` (`Research Docker storage ownership, native lifecycle mechanisms and layer growth`)
- **Batch parent:** `479` (`Bounded Docker storage and worktree resource lifecycle`)
- **Milestone / objective:** `MAINT-02` / `OBJ-026`
- **Executor:** researcher
- **Date (UTC):** 2026-12-16
- **Tested revision:** `c237c2b0025794e19b4a829c29d50108f65c7ed8` (`chore(476, MAINT-02): start bounded Docker storage batch at dispatch`), branch `worktree/mkobi-calm-squid-b1735ce9`, worktree `C:\py_dev\mkobi\.worktrees\calm-squid`. Primary checkout `C:\py_dev\mkobi` remains at `1d0d7a0cc089fc26751081dbc43975b4dffc1723` (`feat/react`), the planning baseline revision.
- **Scope discipline observed:** no task, plan, source, test, documentation, milestone or Git state was modified. No Docker prune, no image/volume/container/network deletion, no restart or teardown of the active `mkobi` or `mkobi-test-*` stacks was performed. Unmanaged persistent data was excluded from all probes and is not investigated or targeted. All probes were read-only except one ephemeral, read-only `docker run --rm` container used solely to run `/bin/df -Pk /` inside the Docker VM (no retained container/image/volume).
- **Evidence directory:** `.ai/tmp/477/` (this report is the main report; the Implementor places the durable copy at `.ai/research/480-docker-resource-lifecycle.md`; raw outputs and parsed summaries are retained alongside this report).

## 1. Environment and evidence files

### Tools observed

| Tool | Observation |
| --- | --- |
| Docker Engine | client/server `29.10.2`; Docker Desktop `4.103.0`; API `1.57`; linux amd64; kernel `6.6.87.2-microsoft-standard-WSL2`; context `desktop-linux` (current) |
| Docker Compose | `v5.8.1` |
| Buildx / BuildKit | buildx `v0.39.0`; BuildKit `v0.35.2`; builders `default` and `desktop-linux*`, both driver `docker` |
| Git | worktrees present, 16 local branches, 3 remote-tracking refs, 35 `refs/mkobi/integrated/*` refs; current worktree clean |
| Worktrunk | `wt v0.83.0`; `.config/wt.toml` has one `pre-merge.check` hook (`pwsh ... Makefile.ps1 check`) |
| OpenCode | `opencode v2.4.2`; native session store `C:\Users\Om\.local\share\opencode\opencode.db` (read-only query) |
| PowerShell / Python | PowerShell `7.6.11`; project `.venv` Python `3.13.14`, pytest `9.1.0`; global Python 3.14 not used |
| Host disks | C: total 450,479,779,840 B, free 264,539,140,096 B; D: total 537,222,180,864 B, free 247,427,772,416 B |
| Docker WSL VHDX | `CustomWslDistroDir = D:\00-Docker\DockerDesktopWSL`; `disk\docker_data.vhdx` 159,784,108,032 B (148.81 GiB / 159.78 GB), `main\ext4.vhdx` 100,663,296 B |

### Evidence files saved under `.ai/tmp/477/`

`docker-system-df.txt`, `docker-system-df-v.txt` (initial), `docker-system-df-final.txt`, `docker-images.jsonl`, `docker-image-inspect-summary-v3.txt`, `docker-image-inventory.json`, `docker-containers.jsonl`, `docker-ps-final.txt`, `docker-volumes.jsonl`, `docker-networks.jsonl`, `docker-buildx-ls.txt`, `buildx-inspect-default.txt`, `buildx-inspect-desktop-linux.txt`, `buildx-du-desktop-linux.txt`, `buildx-du-verbose-desktop-linux.txt`, `buildx-du-final-tail.txt`, `compose-config-images-dev.txt`, `compose-config-images-dev-ci.txt`, `compose-config-images-test.txt`, `compose-config-images-acceptance.txt`, `compose-config-images-prod.txt`, `compose-down-dryrun-nonexistent.txt`, `compose-prune_test.go`, `history-*.txt`, `layer-analysis.txt`, `inventory-summary.txt`, `opencode-session-summary.txt`, `opencode-env-inventory.txt`, `environment-ephemeral-inventory.json`, `temp-artifacts-current-worktree.json`, `git-worktree-list.txt`, `git-branches.txt`, `git-integration-refs.txt`, `wt-list.json`, `roadmap-check.txt`, `pytest-477-regression.txt`, `host-disks-final.txt`, `vhdx-probe-final.txt`, `docker-vm-df-final.txt`.

## 2. Per-owner Docker storage baseline and historical reconciliation

### Live snapshot at 2026-12-16T15:49:10Z (also matched 15:27Z except transient active test-app run container)

`docker system df` (final):

```text
TYPE            TOTAL     ACTIVE    SIZE      RECLAIMABLE
Images          205       7         75.9GB    59.58GB (78%)
Containers      9         7         1.384MB   1.192MB (86%)
Local Volumes   11        7         3.636GB   49.01MB (1%)
Build Cache     21        0         1.137GB   14.18MB
```

`docker system df -v` gives 205 images (182 with `com.docker.compose.project` label, 23 without), 9 containers, 11 volumes, 13 networks (3 built-in + 2 legacy unlabeled + 8 compose-labeled), and 21 build-cache records (18 `regular` + 3 `source.local`).

- Sum of per-image reported `Size` (not disk usage; shared layers counted once per image): 205 images, 218,870,098,480 B = 203.84 GiB nominal.
- Docker's de-duplicated image storage: 75.9 GB (59.58 GB reclaimable by Docker's count).
- Independent image-group figures below use nominal per-image sums and therefore overstate unique disk consumption where layers are shared.
- Unmanaged persistent data: excluded from all probes; no unmanaged persistent data resource was inspected, listed, or removed.

### Historical plan 108 baseline reconciliation (pinned revision `1d0d7a0c` vs live host)

| Metric | Plan 108 / task 480 recorded baseline at `1d0d7a0c` | Live at tested revision (`c237c2b`, 2026-12-16T15:49Z) | Reconciliation |
| --- | --- | --- | --- |
| Images | 178 | 205 unique image IDs (209 tag rows) | Live count +27; Docker daemon state is not Git-pinned and changes with running builds/tests; plan counts are a historical snapshot, not reproducible exact-match target. Audit 479 independently saw 205/75.9GB before this research. |
| Image storage | 66.64 GB | 75.9 GB (`docker system df`), 59.58 GB reclaimable | Live +9.26 GB; same category definition (`docker system df` Images) consistent with audit/plan. Nominal per-image sum 203.84 GiB is a different measure and must not be compared to 66.64 GB. |
| Reclaimable | 51.71 GB | 59.58 GB | Live +7.87 GB; consistent with historical trend of unreferenced worktree images. |
| Build cache | 1082 records, 78 GB (56.63 GB shared) | 21 records, 1.137 GB (Buildx `du`: shared 1.123 GB, private 14.18 MB, reclaimable 1.137 GB) | Not reproducible: live cache contains one recent test-app build only; old cache records are gone (eviction/GC or prior cleanup outside this research). This is a material live-vs-recorded delta, not a task failure. |
| WSL2 VHDX | "exceeds 160 GB" | `D:\00-Docker\DockerDesktopWSL\disk\docker_data.vhdx` = 159,784,108,032 B = 159.78 GB decimal / 148.81 GiB | Exact live bytes recorded. Just below 160 GB decimal; historical figure not reproduced exactly. VHDX grows dynamically and does not shrink with Docker deletes. |

Conclusion: the historical plan-108 baseline is evidence of the state observed at `1d0d7a0c`; it cannot be pinned by Git. The required reproducible baseline for this research is the live per-owner snapshot at `c237c2b`, reconciled against the historical values above.

### Per-owner image groups

Owner defined by native `com.docker.compose.project` label. Live-worktree matching projects and the exact owner groups:

| Owner/worktree (or class) | Project / class | Images | Nominal size | Notes |
| --- | --- | ---: | ---: | --- |
| Main checkout `C:/py_dev/mkobi` (`feat/react`) | `mkobi` | 12 | 9.47 GiB | app, frontend, migrate, nginx (including side tags), rq-worker (including `pre-242` and `codex-review` tags), tools |
| Main checkout test project | `mkobi-test` | 2 | 2.54 GiB | test-app, test-migrate |
| `calm-squid` | none | 0 | 0 | no Docker images built for this worktree yet |
| `eager-moon` | `mkobi-eager-moon-b15a2c2e` | 5 | 5.46 GiB | |
| `eager-moon` test | `mkobi-test-eager-moon-b15a2c2e` | 2 | 2.43 GiB | |
| `gentle-planet` | `mkobi-gentle-planet-f484d788` | 5 | 5.20 GiB | |
| `gentle-planet` test | `mkobi-test-gentle-planet-f484d788` | 2 | 2.31 GiB | |
| `glowing-knight` test | `mkobi-test-glowing-knight-9f0c1763` | 1 | 1.18 GiB | active test stack; dev project absent |
| `shiny-island`, `amusing-teller` | none | 0 | 0 | |
| **Live-worktree total** | 7 project labels | **29** | **28.58 GiB nominal** | |
| **Stale/unowned-by-live-worktree labeled images** | **87 project labels** | **153** | **164.33 GiB nominal** | mostly abandoned worktree dev/test/tools images and old acceptance; top: `mkobi-neon-pixel-926ae853` (12 imgs, 9.31 GiB), `mkobi-sunny-panda-c04fd528` (5, 5.45), `mkobi-glowing-circuit-fbc63695` (5, 5.21), `mkobi-quick-star-65844d62` (5, 5.20), `mkobi-witty-engine-556382ed` (5, 5.20), `mkobi-playful-tiger-6afbe07a` (5, 5.19), `mkobi-acceptance-cosmic-eagle-97a59c66` (5, 3.01), then older test/project labels such as `mkobi-test-backend-a066e32e` (2, 2.50), `mkobi-test-calm-falcon-cf2b0cb9` (2, 2.50), `mkobi-gate-test` (2, 2.43), etc. |
| **Unlabeled images (no compose project label)** | 23 images | 23 | 10.93 GiB nominal | 5 legacy locally-built images (4.14 GiB) + 18 base/third-party images (6.79 GiB); see §7 |

All live-project containers/volumes/networks observed:

- Containers (9): 6 under project `mkobi` (app, rq-worker, migrate exited, redis, db, frontend exited), 2 under `mkobi-test-glowing-knight-9f0c1763` (test-db, test-redis), 1 builder container `buildx_buildkit_default` (no compose project label). 7 running at final snapshot.
- Volumes (11): 10 compose-labeled:
  - `mkobi_app_data` (3 B; links 2; app + rq-worker)
  - `mkobi_postgres19_data` (2.176 GB; link 1; persistent DB data)
  - `mkobi_redis8_data` (1.176 kB; link 1)
  - `mkobi_frontend_vite_cache` (64.84 MB; link 1; frontend cache)
  - `mkobi-test-glowing-knight-9f0c1763_test_postgres19_data` (65.85 MB; link 1)
  - `mkobi-test-glowing-knight-9f0c1763_test_redis_data` (848 B; link 1)
  - `mkobi-test-mkobi-basecheck-cdafa19d_test_postgres19_data` (49.01 MB; link 0; stale)
  - `mkobi-test-mkobi-basecheck-cdafa19d_test_redis_data` (0 B; link 0; stale)
  - `mkobi-test_test_postgres19_data` (0 B; link 0)
  - `mkobi-nimble-circuit-2caa5836_test_postgres19_data` (0 B; link 0; stale)
  - plus unlabeled `buildx_buildkit_default_state` (1.28 GB; BuildKit builder state, in use, protected from cleanup).
- Networks (13): built-in `bridge`, `host`, `none`; legacy unlabeled `mkobi-b07-d28dc1a3_default` and `mkobi-b07-d28dc1a3-parity_default` (both empty labels, 0 containers, created Nov 14/15); labeled `code_base_default` (foreign project, not mkobi); `mkobi_default`, `mkobi-test_test_network`, `mkobi-test-glowing-knight-9f0c1763_test_network`, `mkobi-test-mkobi-basecheck-cdafa19d_test_network`, `mkobi-nimble-circuit-2caa5836_test_network`, `mkobi-block23-lint_test_network`, `mkobi-status-audit_test_network`.

### Persistence classification for report to 481/482

- **Protected persistent application data** (do not remove via generic finish cleanup without explicit classification/authorisation): PostgreSQL data volumes (`*_postgres*_data`, notably `mkobi_postgres19_data` 2.176 GB), application upload/data volumes (`*_app_data`), Redis/broker state (`*_redis*_data`) for live/main stacks. `backups/` and `data/tmp_uploads/` in checkouts are mutable local data; `backups/` must be protected, and `data/tmp_uploads/` should be treated conservatively as local mutable data.
- **Disposable caches/ephemeral artifacts:** `frontend_vite_cache` / `*_vite_cache` (regenerable), `.ai/tmp/**` scratch, `.venv`/`node_modules` (rebuildable dependency trees), test-stack volumes only when the explicit whole-environment/deletion decision classifies them as disposable, and acceptance staging (external tmpfs/live volume with its own label guard; absent at snapshot).
- **Never a cleanup target here:** `buildx_buildkit_default_state` and the `buildx_buildkit_default` container (BuildKit state; managed by BuildKit/Docker Desktop); unmanaged persistent data excluded entirely.
- Current `Makefile.ps1` `fullclean` passes `down -v --remove-orphans` for dev/test/acceptance, which removes all declared named volumes of those projects, including persistent data volumes. Task 481 must decide/record the persistent-volume protection boundary rather than treating `-v` as safe automatically; task 482 must not let generic cleanup delete protected persistent volumes by default. This is a material constraint, not a blocker to research.

## 3. Actual BuildKit builders, drivers and native GC/configuration

### Observed builders

`docker buildx ls`:

```text
NAME/NODE           DRIVER/ENDPOINT     STATUS    BUILDKIT
default             docker
 \_ default          \_ default         running   v0.35.2
desktop-linux*      docker
 \_ desktop-linux    \_ desktop-linux   running   v0.35.2
```

`docker buildx inspect desktop-linux` and `docker buildx inspect default` show the same worker facts: `Driver: docker`, `BuildKit version: v0.35.2`, executor `containerd`, snapshotter `overlayfs`, namespace `moby`, same containerd UUID; both running. The current context is `desktop-linux`; `docker buildx du --builder default` failed with `ERROR: use docker --context=default buildx to switch to context "default"`, while `--builder desktop-linux` succeeded. A running container `buildx_buildkit_default` (`moby/buildkit:buildx-stable-1`) exists from 2026-12-02 with mount `buildx_buildkit_default_state:/var/lib/buildkit`; it is Docker Desktop/Buildx managed and was not modified.

Observed GC policy printed by `docker buildx inspect` for both builders:

```text
GC Policy rule#0:
 All:            false
 Filters:        type==source.local type==exec.cachemount type==source.git.checkout
 Keep Duration:  48h0m0s
 Max Used Space: 1.382GiB
GC Policy rule#1:
 All:            false
 Keep Duration:  1440h0m0s
 Reserved Space: 10GiB
GC Policy rule#2:
 All:            false
 Reserved Space: 10GiB
GC Policy rule#3:
 All:            true
 Reserved Space: 10GiB
```

`docker buildx du --builder desktop-linux --verbose` at snapshot: 21 records, total 1.137 GB; 3 `source.local` records (14.16 MB private) and 18 `regular` cache records (1.123 GB; largest: apt build-essential 474.6 MB, `uv sync --frozen` 447.9 MB, uv installer 84.62 MB, `apt-get git` 52.53 MB, `COPY tests` 10.89 MB, `COPY src` 5.691 MB, source local 14.16 MB). All records were created by the recent active test build (`2026-12-16 13:27–13:36 UTC`).

### Configurable budgets per driver — verified limitation

Current builders use driver `docker`. Docker's official documentation (`/docker/docs`, BuildKit configure and driver feature matrix) states for the `docker` driver: *"It's not possible to configure which BuildKit version to use, or to pass any additional BuildKit parameters to a builder using the Docker driver. The BuildKit version and parameters are preset by the Docker Engine internally."* The driver feature matrix marks BuildKit configuration unsupported for `docker`; it is supported for `docker-container`, `kubernetes` and managed/external drivers.

BuildKit's native configuration (`buildkitd.toml`, BuildKit v0.35.2 docs) supports GC budgets via `[worker.oci]` or `[worker.containerd]`: `gc = true`, `reservedSpace`, `maxUsedSpace`, `minFreeSpace` (bytes, unit strings e.g. `"30%"`, `"20GB"`, or percentages), and repeated `[[worker.oci.gcpolicy]]` / `[[worker.containerd.gcpolicy]]` rules with `all`, `filters`, `keepDuration`, `reservedSpace`, `maxUsedSpace`, `minFreeSpace`. Buildx applies this via `docker buildx create --driver docker-container --buildkitd-config <file>` (or kubernetes builder). The observed worker executor is `containerd` with overlayfs; a docker-container builder's config must be verified against its actual worker in 482.

**Feasibility conclusion:** native BuildKit GC is active today (observed policy/`buildx du`), and no manual prune is needed or recommended per finish. However the current `docker` driver cannot accept declarative GC budgets. To make budgets configurable from MKOBI configuration, 481/482 must either (a) declare and create a dedicated `docker-container` (or other configurable) builder with a generated `buildkitd.toml` GC policy, accepting the extra builder container/state volume and verifying its driver/worker, or (b) explicitly record that budgets are Docker Engine/Desktop-owned with the observed fixed policy; option (a) is required to satisfy "configurable budgets per actual driver". Do not implement a custom cache manager or run `docker builder prune`/`docker system prune` on finish.

## 4. Feasibility: `docker compose down --rmi local` and explicit tagged removal

### Facts verified from Compose v5.8.1 source and local probes

- Local CLI: `docker compose down --help` documents `--rmi string`: `"local" remove only images that don't have a custom tag ("local"|"all")`; `docker compose build --help` states services build tagged `project-service` by default, unless `image:` is specified.
- Compose v5.8.1 source (`pkg/compose/down.go`, `internal/images/prune.go`) shows actual behavior:
  - `down --rmi local` does **not** call `namedImages`; it lists `ImageList(Filters: label com.docker.compose.project=<project>, dangling=false)`, keeps images whose `com.docker.compose.service` belongs to the project's selected/enabled services (sparing profile-disabled services), and adds fallback `unlabeledLocalImages` only for services with no `image:` field using `<project>-<service>` names. It removes images by `RepoTags[0]` via `ImageRemove` without force; conflicts ("still in use") and not-found are tolerated warnings, not fatal errors.
  - Therefore in this repo, because Compose labels built images with project/service even when a custom `image:` is declared, `down --rmi local` removes **all non-dangling images labeled with the project for enabled services**, including explicit tags and side tags — not only generated build-only image names. Evidence: project `mkobi` images include `mkobi/app:local`, `mkobi/app:pre-242`, `mkobi/codex-review:204205`, `mkobi/rq-worker:pre-242`, `mkobi/nginx:candidate-1.30.8`, `mkobi-tools:latest`, etc., each carrying `com.docker.compose.project=mkobi` and a service label. For a fresh isolated worktree the project label is path-hash-derived and its explicit tags are `local-<devProject>`/`acceptance-<devProject>`, so scope is owner-local; on the protected main project the label set includes hand-created side tags.
  - `down --rmi all` additionally calls `namedImages`, which would remove explicit base/named images (`postgres:*`, `redis:*`, etc.) used by the project's services; **do not use `--rmi all`**.
  - Profile-disabled services are spared even with `--remove-orphans` (`ImageBelongsToKnownService` returns false for `project.DisabledServices`). In this repo: `tools` is profile `ci`; `nginx` and `queue-metrics` are profile `production`. A dev cleanup with base+override files and cleared `COMPOSE_PROFILES` would therefore spare `mkobi-tools:latest` and `mkobi/nginx:*` images unless `--profile ci` / `--profile production` is added or explicit owned-tag removal is used.
- `docker compose config --images` with isolated probe projects (`research477dev`, `research477test`, `research477acc`, `research477prod`; no resources created) confirmed:
  - dev: `research477dev-frontend`, `mkobi/rq-worker:local`, `mkobi/migrate:local`, `mkobi/app:local`, plus pinned `redis:8.2-alpine@...`, `postgres:19-bookworm@...`.
  - dev + `--profile ci`: adds `research477dev-tools`.
  - test: `research477test-test-migrate`, `research477test-test-app`, plus pinned `redis:8.2-alpine@...`, `postgres:19-bookworm@...`.
  - acceptance (both profiles, placeholder env): `mkobi/acceptance-runner:acceptance-research477`, `mkobi/nginx:acceptance-research477`, `mkobi/migrate:acceptance-research477`, `mkobi/app:acceptance-research477` (also reused by queue-metrics), `mkobi/rq-worker:acceptance-research477`, plus pinned base images.
  - base + production: `mkobi/app:local`, `mkobi/rq-worker:local`, `mkobi/migrate:local`, `mkobi/nginx:local`, pinned bases.
- No-op check: `docker compose --dry-run -p research477-nonexistent ... down --rmi local --remove-orphans` exited `0` with no output (no resources). No destructive `down` was executed against any real/active project.

### Verdict

1. **`docker compose down --rmi local` is feasible and owner-scoped** for containers, networks, and project-labeled images, but with these conditions: use explicit project + compose files + clean Compose environment (existing `Invoke-CleanupCompose` pattern); do not use `--rmi all`; know that it removes all project-labeled images for enabled services including explicit/side tags; pass the required profiles (`ci` for `tools`; `production` for `nginx`/`queue-metrics`) or remove those images explicitly by exact owned tag; never rely on it for profile-disabled or legacy unlabeled images; and do not pass `-v` unless persistent-volume disposition is explicitly declared (existing `fullclean` behavior needs the 481 ruling on protected volumes).
2. **Build-only services**:
   - `frontend` (dev override, no profile): generated `<devProject>-frontend:latest`; included in dev project; removed by `down --rmi local` via project label/fallback.
   - `test-migrate`, `test-app` (test compose, no profile): generated `<testProject>-test-migrate` / `-test-app:latest`; removed by test project cleanup with `--rmi local`.
   - `tools` (profile `ci`): generated `<devProject>-tools:latest`; profile-disabled in normal dev cleanup; requires `--profile ci` on cleanup or explicit tag removal. (It is built via `docker compose run tools` without profile, yet disabled when cleanup model is loaded without `--profile ci`, so it is actively accumulated by lint/format/typecheck usage.)
   - `acceptance-runner` (profile `acceptance`) and `nginx`/`queue-metrics` (profile `production`): acceptance teardown already passes both profiles; dev cleanup must not accidentally include production resources on the main project.
3. **Explicit removal of owned tagged images is feasible** as the fallback: resolve exact refs from `docker compose config --images` with the same project identity/profiles, verify `docker image inspect` has the expected `com.docker.compose.project` and service labels (or explicit allowlist for legacy), then `docker image rm <exact ref>` per ref (no force); treat missing as idempotent success and conflict/in-use as preserved-with-warning, and verify absence. This handles profile-disabled service images and side/custom tags where Compose cannot express a filtered name list; for legacy unlabeled resources use the allowlist in §7. Never `docker image prune` / `docker system prune`.
4. **Build cache is never removed by Compose `down --rmi`**; it remains under native BuildKit GC (see §3), and 482 must not add a per-finish cache prune.

## 5. Ownership, working_dir, integration evidence and concurrency necessity

### Observed ownership mechanisms

- Containers carry `com.docker.compose.project`, `com.docker.compose.project.working_dir`, `com.docker.compose.project.config_files`, `com.docker.compose.service`, `com.docker.compose.image`, `com.docker.compose.oneoff`, `com.docker.compose.version`.
- Images carry only `com.docker.compose.project`, `com.docker.compose.service`, `com.docker.compose.version` (no working_dir). Confirmed across the 182 labeled images; explicit side tags carry the same project/service.
- Networks and volumes carry only `com.docker.compose.project`, `config-hash`, `com.docker.compose.volume`/`network`, `version` (no working_dir). Acceptance staging volume additionally carries custom `com.mkobi.acceptance.worktree=<project>` and is label-checked before removal; it is absent at snapshot.
- `Makefile.ps1::Assert-ProjectOwnership` checks every existing container for a project and requires `working_dir` equal to checkout root or `docker/`; if there are no containers it returns true. It documents the measured limitation that networks/volumes carry no working_dir and resource-only collisions are not detected universally. `Assert-AcceptanceStagingVolumeOwnership` closes that gap for the external staging volume only.
- `Get-ComposeProjectResourceState` and `Get-AcceptanceStagingVolumeState` are read-only label/name probes; non-zero Docker exit or exception returns `probe-failed`, never `absent`. `Invoke-ProjectCleanup` refuses and reports failed on probe failure.
- `Get-StackIdentity` derives isolated project names (`mkobi-<slug>-<pathhash>`, `mkobi-test-...`, `mkobi-acceptance-...`) and tags (`local-<devProject>`, `acceptance-<devProject>`) from canonical checkout path; only a normal non-linked/non-nested Git checkout claims `mkobi`/`mkobi-test`. A second unrelated primary clone could claim main names unless namespaced; ownership pre-flight relies on container working_dir in that case.
- `Invoke-WithProvisionLock` implements a cross-process OS file lock under `.ai/tmp/init/<name>.lock` (`FileShare.None`, 10-minute deadline) used for env, host-python, frontend and branch provisioning. `Initialize-RedisSecrets` is per-checkout and writes generated secrets without a lock; `Initialize-EnvFile` is locked. This is an existing minimal mutex pattern, not a persistent registry.
- Worktrunk `wt list --format json` provides native per-worktree branch/head/commit dates/ahead-behind/diff/change/integration classification; `wt step rebase`/`wt step push` are used by `worktree-finish`. `.config/wt.toml` has only `pre-merge.check`; no pre-start/pre-remove hooks.
- Integration evidence: `refs/mkobi/integrated/<sanitized-branch>` + `<primary>/.ai/tmp/worktree-integration/<key>.json`, written atomically via temp file move; `Test-WorktreeIntegrated` requires ref/source_tip match or ancestry into `feat/react`; `Assert-WorktreeCleanupAllowed` refuses dirty/unmerged worktrees before Docker queries unless explicit `--allow-unmerged`; `worktree-purge` re-verifies exact tip and content/tree proof, idempotent when branch already gone.
- `worktree-finish` stages and exit codes verified: precondition 1; rebase 10; check 11; test 12; push 13; evidence 14; fullclean 15 with retry-once instruction; only after successful evidence does it invoke `fullclean --yes --worktree-only`. Failed check/test/push leaves stacks untouched (`fullclean` not called). Resume-only cleanup is available via explicit `fullclean --yes --worktree-only` after success/cancellation, guarded by `Assert-WorktreeCleanupAllowed` and ownership pre-flight; no separate resume target currently exists.
- OpenCode native facts: 1265 sessions in `session_v2`; 2 active sessions at snapshot (`time_busy` set and `time_idle` null: current researcher in `calm-squid`, validator in `glowing-knight`); 1109 sessions in existing worktree directories; 156 sessions in 25 directories not present as Git worktrees; 0 archived. `opencode session list -n ... --format json` exposes native session id/title/directory/created/updated; native DB records also expose busy/idle/suspended state. Active sessions match the two running owned stacks (`mkobi` and `mkobi-test-glowing-knight-9f0c1763`).

### Necessity determination

**No new lease, heartbeat or persistent state registry is necessary.** Evidence:
- Cross-environment ownership is already declared by path-derived project/tag identity plus Compose project/service/working_dir labels; the existing pre-flight probes and refusal paths prevent touching another checkout's containers and (for acceptance external volume) a label-checked volume.
- Native OpenCode session records already carry directory plus busy/idle/suspended/idle_outcome state; active sessions are observable read-only (2 active, matching 2 active stacks). Absence of a directory or old session age does not prove inactivity, so cleanup must check native busy/idle state and Docker running state, not invent a new heartbeat.
- Git worktree state, Worktrunk native status, integration evidence ref/JSON and the existing `worktree-finish` gate already carry completion-vs-cleanup and integration proof; `fullclean --yes --worktree-only` is the existing resume/explicit path.
- Concurrent operations are protected by Docker/Compose conflict semantics (image in use is non-fatal warning; volumes skip/timeout; idempotent removal) and identical-name/image tags are checkout-unique. For serializing two cleanup operations in the same checkout, the existing short-lived per-checkout file-lock idiom (`Invoke-WithProvisionLock`) can be reused; a persistent lease/heartbeat/state registry would duplicate native facts and is rejected by the research-necessity rule.

Remaining guard gaps to record for 481/482: images/networks/volumes lack working_dir (so do not infer ownership from labels alone when a project name could collide or for legacy unlabeled resources); main-named project collisions are possible for another non-isolated primary clone; side tags share project/service labels and `down --rmi local` will remove them; active-session detection must use native OpenCode state rather than filesystem/directory presence; persistent volumes must be classified before any `-v` cleanup.

## 6. Unique-layer growth and cache reuse measurements

Measured from existing images at the tested host (no builds performed), using `docker history`, `docker image inspect RootFS.Layers`, `docker system df -v` and `docker buildx du --verbose`; evidence in `layer-analysis.txt`, `history-*.txt`, `buildx-du-verbose-desktop-linux.txt`.

### Representative image layer breakdown (history sizes rounded by Docker; approximate)

- `main_app_dev` (`mkobi/app:local`, c8060f9b7ae8, 1,192,716,478 B): 15 layers. Source-dependent tail after shared base: `COPY src` 7.07 MB, `RUN uv sync --frozen` 347 MB, `COPY alembic` 0.25 MB, `COPY alembic.ini` 0.02 MB, `RUN mkdir/chown` 7.09 MB ≈ **361 MB unique per source change**. Base layers in this image: apt build-essential 344 MB, uv installer 60.1 MB, Python base 45/14.9/85.3 MB etc.
- `main_migrate_dev` (`mkobi/migrate:local`, 39f30c6e1868): 15/15 layers identical to `main_app_dev` (100% shared); same target dev, same source; two tags share storage.
- `main_fixed_dev` (3bb691ed5441): 9/15 layers shared with main app (60% layer count); its `uv sync` layer was 401 MB → each different worktree source adds a new several-hundred-MB dependency layer under current ordering.
- `main_rqworker_prod` (410908e0e623, 628,562,415 B): 16 layers; source tail: `COPY src` 7.07 MB + `uv sync --frozen --no-dev` 241 MB + `COPY frontend/dist` 12.9 MB + alembic ≈ **261 MB unique per source change**; 10/16 layers shared with another prod worktree image, 5/16 with dev app.
- `glowing_circuit_test_app` (dc46eb5bd699, 1,242,885,347 B) and `glowing_circuit_test_migrate` (f089dee3e960, 1,242,908,726 B): 18 layers each; `uv sync --frozen` 347 MB / 346 MB, `COPY tests` 9 MB, `COPY src` 4.5 MB, apt git 34.6 MB; paired images largely share each other's layers (18/18 in older pairs, repo layer count; see system df unique sizes ~18.6 kB for shared pairs when same build).
- `active_test_app` (7d9cdfd59f3d, 1,266,435,909 B, built 2026-12-16T16:33–16:36 MSK / 13:33–13:36 UTC): 18 layers; only **4/18 layers shared** with older test images; base apt build-essential re-created at 361 MB (old was 344 MB), uv installer 60.1 MB, git 34.6 MB, `COPY src` 4.58 MB, `uv sync` 347 MB, `COPY tests` 9.06 MB, etc. It populated the entire current 1.137 GB build cache in one build because old cache was absent/evicted.
- `mkobi-frontend` dev (`6277a2802301`, 1,426,618,845 B): 8 layers; node base/npm ci 167 MB + 915 MB shared base, `COPY frontend/` 30 MB unique per source change; `mkobi-frontend-dev:node24-q` legacy 1.5 GB is a separate old unlabeled image.
- Multi-image layer overlap across selected 12 representative images: 85 distinct layers over 208 layer instances; 37 layers shared by multiple images. Layer growth is dominated by the source-invalidated dependency layers, not by source copies themselves.

### Cache reuse efficiency at snapshot

- Build cache: 21 records, `1.137 GB` total; Buildx `du` reports `Shared: 1.123 GB`, `Private: 14.18 MB`, `Reclaimable: 1.137 GB` (the private portion is the three `source.local` context snapshots; regular layer records are shared; historical 56.63/78 GB = 72.6% shared is not comparable because old records are gone).
- Image-level reuse: paired `mkobi/app`/`mkobi/migrate` dev layers 100% shared; cross-worktree dev 9/15 (60%); active test vs older test 4/18 (22%) after base-layer cache loss; prod cross-worktree 10/16 (62.5%); frontend dev vs old frontend dev 7/8 (87.5%). Every new worktree/source build pays a new ~240–350 MB `uv sync` layer and 4–9 MB source layer per target image; when base cache is missing, another ~400–500 MB of apt/uv/tool layers is rebuilt and retained.

### Dominant causes and optimisation options (owned by 483)

1. **Ordering in `docker/Dockerfile`:** `COPY src/ ./src/` precedes `RUN uv sync --frozen` in `dev`, `test` and `prod` stages (and `COPY tests/` follows). Any source change invalidates dependency installation, re-creating 241–347 MB per target per worktree. Option: copy `pyproject.toml`/`uv.lock`/`README.md`, run dependency-only sync (e.g. `uv sync --frozen --no-install-project` if verified for uv 0.11.16), then copy source/tests and install the project in a small layer; preserves per-worktree isolation and frozen-lock reproducibility while cutting unique dependency layers. Also consider `--mount=type=cache,target=/root/.cache/uv` for package cache reuse if native BuildKit supports it on the actual driver; cache mounts are not baked into final image and remain under BuildKit GC. Verify with before/after measurements on pinned inputs.
2. **Unpinned apt archive rebuilds:** Dockerfile comments explicitly state three apt blocks resolve the Debian archive at build time; with cache loss or expiry, new apt layers are built (seen: 344 MB old vs 361 MB new) and old base layers remain in old images. Options: pin package versions or Debian snapshot (trade-off: maintenance churn, better reproducibility) or build/reuse a shared base stage via native cache; do not add a custom cache manager. This is the second-largest unique-layer source when cache is cleared.
3. **Duplicate base setup:** `base` and `prod-base` each install uv (60 MB) and repeat apt/user setup; `frontend-builder` and `Dockerfile.frontend.dev` each run `npm ci` with no BuildKit cache mount (docs note 915 MB node_modules layer; frontend-builder is intermediate cache, not in final prod image). With diverse targets/worktrees this duplicates large node/npm layers in cache/images. Options: dependency cache mounts, shared native base image/cache reuse, keeping target isolation; validate no cross-worktree mutable tags.
4. **Accumulated per-worktree tags and images:** 153 images across 87 dead project labels plus 29 live-project images and 5 legacy unlabeled images; cleanup removes old tags/images, reducing image-layer duplication; bounded cache budgets via native BuildKit GC (see §3) prevent cache re-accumulation. Acceptance should be measured unique-layer growth/cache reuse and bounded storage, not absolute cache invariance (e.g. compare repeated builds from same inputs after reorder: dependency layers reused, source-only unique layer measurable).

## 7. Legacy inventory lacking owner labels and safe cleanup route

### Legacy unlabeled resources (allowlist candidates)

| Resource | Exact identifier | Nominal size | Observed labels | Candidate action |
| --- | --- | ---: | --- | --- |
| Image | `mkobi-frontend:node24-q` (`sha256:1e580c2825c27b06c5bbc13db7d03bacffd9ca9b224a54c3d108575ded24c2c6`) | 1,516,968,097 B (~1.41 GiB) | `{}` | Allowlisted one-time remove by exact tag |
| Image | `mkobi-frontend-dev:node24-q` (`sha256:cb79b98beae30797f94d9c6d9f7c9e9acbd7ceebafd8aa9310b372aab105f801`) | 1,496,580,134 B (~1.39 GiB) | `{}` | Allowlisted one-time remove |
| Image | `mkobi/codex-gate:6728938` (`sha256:1e841f582e159b0c77ed08bbfc0ffff52264a8b66ec86438ef2cdc4a6302d9fe`) | 1,191,713,924 B (~1.11 GiB) | `mkobi.revision=6728938...` only | Allowlisted one-time remove |
| Image | `mkobi/nginx:plotly4-q` (`sha256:b6033dbcb0420db42632bd0617b6e73da59fcb1a2c0ff7730d95c1563c3bec73`) | 118,312,757 B (~112.8 MiB) | `maintainer` only | Allowlisted one-time remove |
| Image | `mkobi/nginx:node24-q` (`sha256:35098460f032e12b46c53ee2672761404bb4f6a6733e7f8cf66e5497000d86cd`) | 118,142,142 B (~112.7 MiB) | `maintainer` only | Allowlisted one-time remove |
| Network | `mkobi-b07-d28dc1a3_default` | — | `{}`; 0 containers; created 2026-11-14 | Allowlisted one-time remove |
| Network | `mkobi-b07-d28dc1a3-parity_default` | — | `{}`; 0 containers; created 2026-11-15 | Allowlisted one-time remove |

Legacy built unlabeled total: 5 images, 4,441,717,054 B nominal (~4.14 GiB); reclamation may be lower because layers may be shared with current images (e.g. nginx/frontend bases). Base/third-party unlabeled images (18 images, 6.79 GiB) are not legacy: `renovate`, node, python, postgres, redis, nginx base, uv, trivy, actionlint, alpine, `moby/buildkit:buildx-stable-1`; keep them, and never remove the builder image/state or shared bases without explicit policy. `buildx_buildkit_default` container and `buildx_buildkit_default_state` volume are builder-owned, not legacy. No unlabeled legacy containers or volumes were found; all compose volumes were labeled. Deleting legacy images must not target any `postgres`, `redis`, `buildx`, template/base image, persistent volume, or unmanaged persistent data.

### Safe, allowlisted, idempotent cleanup route for 482/481

1. Put the exact legacy refs/IDs (and networks) in declarative `docker/resource-lifecycle.json` legacy section, not constants in engine code.
2. Preflight per entry, read-only: require exact tag currently resolves and `image inspect` shows no `com.docker.compose.project` label (or expected legacy label set) and matches expected image ID recorded; skip absent entry as already-clean success; if any container references the image (`docker ps -a --filter ancestor=<id>` or inspect container image IDs) or labels changed, do not force-delete; report skipped/blocked. For networks require no labels and zero containers; skip absent; refuse if containers/foreign labels.
3. Execute only exact `docker image rm <tag>` / `docker network rm <name>` per approved entry, no `-f`, no prune; treat "not found" as success, conflict/in-use as preserved-with-warning; verify absence after. Repeat run must produce zero mutations (idempotent).
4. Never call `docker image prune`, `docker volume prune`, `docker builder prune`, `docker system prune`; never include persistent volumes, `backups/`, active-session worktrees, builder state, base images, or unmanaged persistent data. This legacy procedure is separate from per-finish cleanup and runs once (or idempotently when config contains entries) only after explicit operator authorisation.

## 8. Disk free-space observations and VHDX host boundary

### Host-level observations (2026-12-16T15:49Z)

| Scope | Total bytes | Used bytes | Free bytes | Notes |
| --- | ---: | ---: | ---: | --- |
| Physical C: | 450,479,779,840 | 185,940,639,744 | 264,539,140,096 | ~419.54 GiB total, ~173.17 GiB used, ~246.37 GiB free |
| Physical D: | 537,222,180,864 | 289,794,408,448 | 247,427,772,416 | ~500.34 GiB total, ~269.90 GiB used, ~230.43 GiB free; Docker WSL data lives here |
| Docker VM overlay `/` | 1,055,762,868 KiB (1,006.9 GiB) | 80,312,404 KiB (76.6 GiB) | 921,746,992 KiB (879.0 GiB) | `docker run --rm ... alpine:3.20 /bin/df -Pk /`: capacity 8% used |
| Docker WSL data VHDX | file length 159,784,108,032 B (148.81 GiB / 159.78 GB decimal) | — | — | `D:\00-Docker\DockerDesktopWSL\disk\docker_data.vhdx`; mtime updated during active stack writes |

- The Docker data VHDX is on D:, not C: (`CustomWslDistroDir` read from `C:\Users\Om\AppData\Roaming\Docker\settings-store.json`; only settings key names were read; no credentials printed). `main\ext4.vhdx` is 100,663,296 B.
- **Permission-blocked probe recorded:** a combined read-only shell probe of `$env:LOCALAPPDATA\Docker\wsl` (e.g., `Get-ChildItem -LiteralPath (Join-Path $env:LOCALAPPDATA 'Docker\wsl') ...` and a `Get-PSDrive` probe in the same call) was rejected by the shell sandbox with `permission.rejected: Permission denied: shell`; file existence probes under `$env:LOCALAPPDATA\Docker\wsl` reported empty/nonexistent. The approved read-only route was reading the settings-store path and file metadata at `D:\00-Docker\DockerDesktopWSL\disk\docker_data.vhdx`; that value is therefore measured, not blocked/unmeasured. No VHDX contents were mounted/read; only file length/mtime.
- Free-space pressure assessment: both host disks and the Docker VM have ample reported free space at snapshot (C ~246 GiB free, D ~230 GiB free, VM ~879 GiB available); the risk is accumulation (205 images/75.9 GB; VHDX ~149 GiB file even though VM filesystem reports 76.6 GiB used because sparse/deleted blocks are not returned to the host), plus future unmonitored caches/worktrees. 481 must declare separate budgets: VM filesystem available bytes and physical host free bytes (C and D) with refusal thresholds; neither should use unmanaged persistent data.
- **Host VHDX maintenance boundary:** the VHDX is a host file on D: managed outside Docker Compose/containers; compaction/shrinking (releasing unallocated blocks, WSL/Windows disk maintenance) is a separate host-level operation, not part of `worktree-finish`/finish cleanup. It requires its own explicit host maintenance trigger, preflight/free-space check and operator authorization; finish cleanup only observes/reports VHDX size and never compacts/moves/deletes it.

## 9. Unified five-surface working-environment inventory (native facts)

Grouped by environment/owner with native Git/Worktrunk/OpenCode/Docker/filesystem facts at snapshot:

| Environment / worktree | Branch / HEAD (clean unless noted) | OpenCode sessions (active) | Docker resources (project labels / images nominal) | Temporary/local artifacts |
| --- | --- | --- | --- | --- |
| Main `C:/py_dev/mkobi` | `feat/react` `1d0d7a0c` (ahead 558 origin, clean) | 1076 sessions (0 active); many historical sessions in main directory | `mkobi` 12 images 9.47 GiB; containers 6; volumes 4; `mkobi_default` network; active stack | `.ai/tmp` 392 entries 10,880,110,542 B (~10.13 GiB), 241 >14d; largest `worktree-evaluation-84` 3.11 GB, `t24-evidence` 1.94 GB, `203` 1.74 GB; `backups/` 5 files 161,786 B; `data/tmp_uploads/` 48 files 386,821,240 B; `.env`, `.venv`, `frontend/node_modules`, `docker/secrets` present |
| `C:/py_dev/mkobi/.worktrees/calm-squid` (current) | `worktree/mkobi-calm-squid-b1735ce9` `c237c2b` clean | 6 sessions (1 active: researcher task 480) | none for this hash (`mkobi-eager...` no; no project labels for b1735ce9) | `.ai/tmp` 3 entries ~862 KB (477 evidence, audit-476, init); `.env`, `.venv`, `frontend/node_modules` present; no backups/data/secrets |
| `.../.worktrees/eager-moon` | `worktree/mkobi-eager-moon-b15a2c2e` `b1eaf35d` clean | 15 sessions (0 active) | `mkobi-eager-moon-b15a2c2e` 5 imgs 5.46 GiB; `mkobi-test-eager-moon...` 2 imgs 2.43 GiB; no containers/volumes | `.ai/tmp` 28 entries 1,949,795,069 B (~1.82 GiB), `scan` 1.84 GB; env/venv/node_modules present |
| `.../.worktrees/gentle-planet` | `worktree/mkobi-gentle-planet-f484d788` `232a355e` clean | 0 sessions for directory | `mkobi-gentle-planet-f484d788` 5 imgs 5.20 GiB; test 2 imgs 2.31 GiB; no containers/volumes | `.ai/tmp` 6 entries 92,025,505 B (~87.8 MiB); env/venv/node_modules/secrets present |
| `.../.worktrees/glowing-knight` | `worktree/mkobi-glowing-knight-9f0c1763` `ea59a1df` clean | 11 sessions (1 active: validator task 475) | `mkobi-test-glowing-knight-9f0c1763` 1 image 1.18 GiB; 2 running test containers; 2 test volumes; test network | `.ai/tmp` 11 entries 5,573,591 B; env/venv/node_modules/secrets present |
| `.../.worktrees/shiny-island` | `worktree/mkobi-shiny-island-7df7423c` `5e924263` clean | 1 session (0 active) | none | `.ai/tmp` 1 entry `init` 128 B; env/venv/node_modules present |
| `C:/Users/Om/.local/share/kilo/worktree-pool/mkobi-0ca5e751105b/amusing-teller` (detached) | detached HEAD `b18749bb` (same as `main` tip); clean | 0 sessions (pool path) | none | `.ai/tmp` absent; `data/tmp_uploads` present; no env/venv/node_modules |

Additional native orphan facts:
- Git: 7 worktrees (6 branches + 1 detached), 16 local branches; 10 local branches without worktrees (`253-merge-bypass`, `253-merge-fail`, `253-merge-target`, `253-merge-target-r2`, `main` (not checked out; main worktree holds `feat/react`), `worktree/mkobi-gentle-moon-22f4c5e6`, `...-backup`, `worktree/mkobi-lucky-circuit-68f39df0`, `worktree/mkobi-mighty-squid-f6399a2d`, `worktree/mkobi-silent-panda-c390542c`); 3 remote-tracking refs (`origin/HEAD`, `origin/feat/react`, `origin/main`); 35 integration refs; all 7 worktree statuses clean. `wt list` marks several branches/worktrees `integrated` (ancestor) and some `would_conflict`; Worktrunk reports branch_mismatch for linked worktrees and default branch `feat/react`.
- OpenCode: 1265 sessions total; 1109 in existing worktree dirs; 156 in 25 missing/other dirs (e.g. `opencode/worktree/d5504e/shiny-harbor` 29, `nginx-edge` 23, `glowing-moon` 18, `calm-canyon` 15; `.worktrees/pwf-*`, `calm-falcon`, `swift...`, `.ai/tmp/worktree-evaluation-84/*`, `.ai/tmp/247-rollout/*`); 0 archived; 2 active sessions (current and glowing-knight validator). Directory presence alone is not an activity proof.
- Docker: 205 images (182 labeled/94 projects; 29 live-project images, 153 stale-project images across 87 projects; 23 unlabeled = 5 legacy built + 18 base/tool), 9 containers (7 running), 11 volumes (10 labeled + builder state), 13 networks (8 compose labeled incl foreign `code_base`, 2 legacy unlabeled mkobi-b07, 3 built-in), 21 build-cache records (1.137 GB), 2 builders.
- Temporary artifacts by environment: `.ai/tmp` totals ~10.13 GiB main + ~1.82 GiB eager-moon + ~87.8 MiB gentle-planet + ~5.3 MiB glowing-knight + ~0.82 MiB calm-squid; other local-only paths `.env`, `.venv`, `frontend/node_modules`, `.opencode/plugins/worktrunk.ts` (gitignored), `backups/`, `data/tmp_uploads/`, `docker/secrets/`; `.ai/tmp` retention check in current worktree only (`roadmap.py` WARN3) does not see other checkouts' accumulated scratch.
- Orphan classification for the future `audit-worktrees` skill: `KEEP_ACTIVE` (active worktrees main/glowing-knight and active stacks/sessions; protected branches `feat/react`, `main`, `codex/*`, preserved evidence branch; active builder state; base/tool images; persistent volumes); `RETAIN_FOR_PHASE_2` / candidate review (clean integrated worktrees/detached pool; stale-project Docker images; legacy unlabeled images/networks; `.ai/tmp` old scratch; orphan sessions) only after independent validation/operator authorization. No cleanup performed in this research.

## 10. Skill, live reference and check-surface baseline

- Existing skill `.agents/skills/audit-git-stale/SKILL.md` (309 lines) exists. Frontmatter `name: audit-git-stale`; description covers read-only Phase 1 audit of Git branches/worktrees, one-month staleness, subagents, independent validator, confidence, Phase 2 retention; title `# Quick Git Branch and Worktree Audit`. Sections: Goal; Ownership and delegation (tech-lead orchestrates; auditor inventory; researcher; validator; tech-lead consolidation); Safety boundaries (strictly read-only, no delete/prune/fetch/switch/rebase/etc., `GIT_OPTIONAL_LOCKS=0`, no secret exposure, explicit operator approval + fresh preflight); §1 baseline/inventory (branches, remote-tracking vs actual remotes, worktrees, agent session/task records, stash/in-progress); §2 relative staleness (baseline HEAD committer date, signed gap days, one calendar month, `STALE_CANDIDATE`/`NOT_STALE_BY_DATE`/`UNKNOWN`, worktree activity caution); §3 branch triage (`DELETE_BRANCH`, `RETAIN_FOR_PHASE_2`, `KEEP_ACTIVE`); §4 worktree triage (`REMOVE_WORKTREE`, `PRUNE_METADATA`, `RETAIN_FOR_PHASE_2`, `KEEP_ACTIVE`); §5 decide/verify (confidence >=95 for destructive recommendations, evidence, validator approval, preservation, cross-item dependency checks, tech-lead collective safety); §6 report schemas and final recommendation; Completion criteria; Planning handoff (report-only, routes to plan-tasks as RECONCILE/REPLAN evidence, separate approval preflight; link to `../plan-tasks/SKILL.md`).
- Live references found by repository search:
  - **Live skill-link:** `.agents/skills/plan-tasks/SKILL.md:190` links `[audit-git-stale](../audit-git-stale/SKILL.md)` in the delegation composition table; must become `audit-worktrees` link.
  - Historical/planning artifacts mentioning the old path: `.ai/plans/108...`, `.ai/research/configuration/213-deployment-file-ledger.csv` (historical excluded ledger, not a live doc), `.ai/tasks/todo/...` and `.ai/objectives.yaml` planning records; no docs, `.opencode`/`.kilo` rules, or tests reference `audit-git-stale` outside the ledger/planning records.
- Skill directories currently 19 under `.agents/skills/`; no name/frontmatter validator enumerates skill names in tests; the live link checker is `.ai/tools/roadmap.py` check 10: `SKILLS_DIR = Path(".agents/skills")`, `skill_documents()` returns every `*.md` recursively, `_check_skill_links()` resolves every relative link/anchor; invoked by `roadmap.py check`. `.ai/tools/planning_docs.py` also defines `SKILLS_DIR = Path(".agents/skills")` (currently no other use found in code search). `roadmap.py` WARN3 (`_check_tmp_retention`) scans `.ai/tmp` files older than 14 days unreferenced in the *current* root only; current worktree 0 warnings, main worktree scratch not visible from a worktree run.
- Baseline check at tested revision: `.venv\Scripts\python.exe .ai\tools\roadmap.py check` → `verdict: 0 fail, 52 warn (exit 0)` (warnings are pre-existing unrelated schema/closure items; none for skill links). The direct regression pytest set: **106 passed in 196.97s** (see §11).
- Extensions required for `audit-worktrees` (owned by 485; no transformation done here): rename id/name/title/content to `audit-worktrees`, remove `.agents/skills/audit-git-stale/` after move, update `.agents/skills/plan-tasks/SKILL.md` link, preserve the existing read-only safety boundary, tech-lead orchestration, auditor/researcher/validator roles, independent validator check for every destructive recommendation, >=95 confidence threshold and Phase 2 retention; extend inventory/classification to all five surfaces with per-environment grouping by owner/worktree/session, consuming native Git/Worktrunk/OpenCode/Docker facts (no duplicate mechanisms), classifying Docker resources/build cache/legacy resources and temporary artifacts (`.ai/tmp`, project-declared ephemeral paths) with persistent and unmanaged persistent data protection and whole-environment cleanup completeness contract (owned by 481/482/485).

## 11. Checks run, test results and blockers

- `.venv\Scripts\python.exe -m pytest -q --no-cov tests/test_makefile_worktree_finish_gate.py tests/test_makefile_cleanup_isolation.py tests/test_makefile_worktree_isolation.py tests/test_makefile_worktree_provisioning.py tests/test_planning_docs.py` → **106 passed in 196.97s** (exit 0; snippet in `.ai/tmp/477/pytest-477-regression.txt`). This is the `.venv` equivalent of the listed `test-select` regression set; `.\Makefile.ps1 test-select` itself was not run because it provisions a Docker test stack (mutating) under this read-only research scope.
- `.venv\Scripts\python.exe .ai\tools\roadmap.py check` → **0 fail, 52 warn, exit 0** (`.ai/tmp/477/roadmap-check.txt`).
- `.\Makefile.ps1 check` was **not run**: it runs host/frontend Docker builds and migration checks estimated ~30+ minutes and creates Docker build artifacts, outside this read-only research window; no unrun check is reported as passed. Audit 479 recorded the planning baseline green at `91c00c27`; current direct regression and roadmap checks are green at `c237c2b`.
- Read-only Docker/Compose/Buildx/Worktrunk/OpenCode/Git probes listed in §1–§10 were run; no destructive operation, prune, image/volume deletion, or active-stack disruption occurred.
- Blockers: none for research closure. Recorded caveats: historical plan-108 Docker counts are not reproducible against live host state and are explicitly reconciled; VHDX source path access via `%LOCALAPPDATA%\Docker\wsl` was permission-rejected, but the approved settings-store/D: read-only route measured the exact VHDX file size, so it is not unmeasured; `docker buildx du --builder default` is unavailable from the `desktop-linux` context (`--context=default` required), while active builder `desktop-linux` was measured.

## 12. Research verdict and residual items

`research_verdict: go-with-changes`

`residual_items` (one per material finding; delivering task ids per batch mapping):

- `DR-01` — disposition `new task`, owner `implementor`, detail: "Carried by task 482 (depends on 481; evidence research 480). Implement bounded Docker storage ownership accounting/cleanup from the pinned live per-owner baseline at c237c2b (205 images / 75.9 GB unique, 59.58 GB reclaimable; 182 labeled/94 projects: 29 live-project images 28.58 GiB nominal and 153 stale-project images 164.33 GiB nominal across 87 dead projects; 23 unlabeled = 5 legacy built + 18 base/tool; volumes/containers/networks/owners classified). Reconcile historical plan-108 counts rather than treating them as reproducible. Evidence: .ai/tmp/477/report.md §2 and §7."
- `DR-02` — disposition `new task`, owner `implementor`, detail: "Carried by task 482. Extend finish/cleanup in Makefile.ps1 without changing stage/exit-code gate: use scoped Compose `down --rmi local` (never `all`) or explicit owned-tag removal; build-only/profile-disabled services (`tools` ci; `nginx`/`queue-metrics` production) need profile flags or explicit removal; `frontend`, `test-migrate`, `test-app` are generated `<project>-service` images; `down --rmi local` removes all project-labeled images for enabled services including side/custom tags per Compose v5.8.1 source; never per-finish global prune and do not treat failed check/test/push as cleanup authorization. Evidence: §4 and §3 of report."
- `DR-03` — disposition `new task`, owner `tech-lead`, detail: "Carried by task 481 (records decision-register rulings before 482; evidence research 480). Actual builders are `default`/`desktop-linux` driver docker/BuildKit v0.35.2; docker driver cannot accept BuildKit config; configurable GC budgets require a dedicated docker-container builder with buildkitd.toml GC policy (or explicitly engine-owned fixed policy), verified per actual driver; `down --rmi local` feasibility and profile/side-tag limits; existing labels/preflight/Worktrunk/OpenCode busy-idle facts suffice — no new lease/heartbeat/state registry necessary; only reuse existing per-checkout file-lock idiom if serializing cleanup. Evidence: report §3–§5."
- `DR-04` — disposition `new task`, owner `implementor`, detail: "Carried by task 482 (with 481 ruling). One safe idempotent allowlisted legacy cleanup for the inventoried unlabeled built resources: exact images `mkobi-frontend:node24-q`, `mkobi-frontend-dev:node24-q`, `mkobi/codex-gate:6728938`, `mkobi/nginx:plotly4-q`, `mkobi/nginx:node24-q` (4.44 GB nominal) and unlabeled zero-container networks `mkobi-b07-d28dc1a3_default`, `mkobi-b07-d28dc1a3-parity_default`; preflight label/owner/in-use checks, skip absent, no force, no global prune; protect base images, builder state, persistent volumes, backups, and unmanaged persistent data. Evidence: report §7."
- `DR-05` — disposition `new task`, owner `implementor`, detail: "Carried by task 483 (after 482). Measured layer-growth cause: `COPY src/` before `RUN uv sync --frozen` in dev/test/prod makes each source change create ~241–347 MB dependency layers (plus 4–9 MB source); unpinned apt base rebuild adds 344–361 MB + 60 MB uv + 34.6 MB git on cache miss; frontend npm ci 915 MB layer repeated without cache mount. Optimise Dockerfile ordering/dependency layers/cache mounts/shared-base/native BuildKit reuse while preserving per-worktree isolation and frozen-lock reproducibility; measure before/after unique-layer growth and cache reuse (current paired images 60–62% layer sharing cross-worktree, 100% app/migrate; cache 1.137 GB with 1.123 GB shared). Evidence: report §6 and layer-analysis.txt."
- `DR-06` — disposition `new task`, owner `implementor`, detail: "Carried by task 482 (host VHDX boundary recorded by 481). Declared VM filesystem and host physical disk free-space budgets/refusals: VM overlay 1,006.9 GiB total/76.6 GiB used/879.0 GiB free at snapshot via one-shot read-only df; host C ~246.4 GiB free, D ~230.4 GiB free; Docker data VHDX on D 159,784,108,032 B (148.81 GiB) dynamic/sparse and not shrunk by Docker deletes; VHDX compaction/maintenance is a separate host-level operation with own approval boundary, not finish cleanup. Evidence: report §8."
- `DR-07` — disposition `new task`, owner `docs-specialist`, detail: "Carried by task 485 (after 480/481/482/483). Document resulting architecture, declarative config contract, native Compose/BuildKit/Worktrunk/OpenCode boundary, completion-vs-cleanup separation, persistent and unmanaged persistent data protection, disk-pressure/VHDX boundary and unified lifecycle as mandatory engineering rule across worktree/Docker/capacity guides, development-process rule and command references. Evidence: report §3–§9."
- `DR-08` — disposition `new task`, owner `independent-validator`, detail: "Carried by task 484 (after 480/481/482/483/485). Independent pinned verification must measure bounded storage growth/retained cache efficiency across repeated worktree sessions, legacy cleanup idempotency, failed/cancelled/interruption finish semantics, concurrent-session protection, persistent and unmanaged persistent data preservation, VM+host disk-pressure checks, absence of per-finish global prune, unified five-surface read-only audit, whole-environment cleanup completeness with non-zero incomplete outcomes, and transformed skill/link/check updates; reproducible shipped tests and pinned report required. Evidence: report §9–§11 and parent AC7/AC9/AC10/AC11."
- `DR-09` — disposition `new task`, owner `implementor`, detail: "Carried by task 482. Deliver read-only five-surface unified working-environment inventory/audit from native Git/Worktrunk/OpenCode/Docker facts grouped by owner/worktree/session, covering 7 worktrees/16 local branches/35 integration refs, 1265 OpenCode sessions (2 busy/no-idle active; 156 in 25 missing dirs), 205 Docker images/9 containers/11 volumes/13 networks/21 cache records, and `.ai/tmp` 392 entries 10.13 GiB main + 1.82 GiB eager-moon + other checkouts + local-only paths; never rely on directory absence; skill content owned by 485. Evidence: report §9."
- `DR-10` — disposition `new task`, owner `implementor`, detail: "Carried by task 482. Implement explicit operator-authorised whole-environment batch cleanup with preflight/confirmation, active-session and persistent and unmanaged persistent data protection, idempotency and completeness verification across branch, worktree registration/directory, session ownership evidence, Docker containers/networks/volumes/images/build cache and temporary artifacts; incomplete cleanup reports non-zero and never claims success after leaving a surface behind; reuse native Worktrunk/OpenCode/Git/Compose facts; no new lease/heartbeat/registry. Evidence: report §5 and §9."
- `DR-11` — disposition `new task`, owner `docs-specialist`, detail: "Carried by task 485. Transform `.agents/skills/audit-git-stale/SKILL.md` (309 lines; frontmatter name audit-git-stale; branches/worktrees only) to `.agents/skills/audit-worktrees/` with renamed id/name/title/content expanded to all five surfaces, strict read-only/report-only safety, tech-lead orchestration, independent validator for destructive recommendations, >=95 confidence threshold, Phase 2 retention and completeness contract; move/delete old path; update live `.agents/skills/plan-tasks/SKILL.md:190` link; verify roadmap skill-link check (0 fail baseline; 52 pre-existing warnings) and any skill/link checks; historical ledger/planning refs classified non-live. Evidence: report §10."
- `DR-12` — disposition `new task`, owner `tech-lead`, detail: "Carried by task 481 (decision-register ruling before 482). Record the unified working-environment lifecycle contract, native-coordination boundary, read-only audit versus explicit operator-authorised batch-cleanup split, whole-environment cleanup completeness contract and `audit-worktrees` transformation ruling, citing research 480; append active rows without rewriting existing rows; include the docker-driver GC budget limitation, profile/side-tag `down --rmi local` behavior and persistent-volume `-v` boundary. Evidence: report §3–§10 and plan 108."

### Proposed attributable amendments before dependent dispatch (go-with-changes)

- For task `481`: record that current driver `docker` cannot accept BuildKit GC configuration; configurable budgets require a dedicated `docker-container` builder + BuildKit config (or explicitly record engine-owned policy as limitation), and record the verified `down --rmi local` profile/side-tag behavior, legacy allowlist route, persistent-volume protection and no-new-lease/registry ruling.
- For task `482`: implement `down --rmi local` with the required profiles or explicit owned-tag removal for `tools`/`nginx`/`queue-metrics`; avoid `--rmi all` and per-finish prune; protect persistent volumes before any `-v`; implement the exact legacy allowlist; detect active sessions from native OpenCode busy/idle state plus Docker state; reuse existing lock idiom only if needed.
- For task `483`: reorder Dockerfile dependency install before `COPY src/` (verify uv flags/targets) and address apt/base cache churn/frontend cache mounts; measure before/after layer growth and reuse on pinned inputs while preserving isolation/reproducibility.
- For task `485`: apply the skill rename/content/live-link updates and document the declarative config/native boundary/pressure/completeness contracts; no stale live `audit-git-stale` reference remains.

**Signed:** researcher — 2026-12-16
