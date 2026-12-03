# Task 207 — Evidence slice 3: runtimes, images and container infrastructure

**Repository:** `C:\py_dev\mkobi`, branch `feat/react`, HEAD `01829821`
**Verification date:** 2026-12-03 (all registry/doc reads below were made on this date)
**Scope owner:** third parallel research slice of task 207 (`runtimes and containers`)
**Status:** read-only. No repository file was edited, no image was pulled, built, run or removed, no Git mutation was performed.

---

## 0. Scope and method

### 0.1 Surfaces covered

Node/npm, the Python base image, uv, PostgreSQL, Redis, nginx, host/build tooling, image identity. Each surface is reported on three *separate* axes — **installed (host)**, **pinned in repository**, **latest stable upstream** — because the roadmap (`78-dependency-upgrade-roadmap.md:9-18`) already separates them and conflating them is the documented failure mode.

### 0.2 Method

| Evidence class | Source | Used for |
| --- | --- | --- |
| Repository files (read) | `docker/Dockerfile`, `docker/Dockerfile.frontend.dev`, `docker/docker-compose.yml`, `docker/docker-compose.test.yml`, `docker/nginx/nginx.conf.template`, `pyproject.toml`, `uv.lock`, `package.json`, `frontend/package.json`, `docs/10-deployment/deployment.md` | every "pinned in repository" cell |
| Registry metadata (read-only HTTP) | Docker Hub tag API `https://hub.docker.com/v2/repositories/library/<repo>/tags/<tag>`; Docker Registry v2 `HEAD/GET /v2/library/<repo>/manifests/<ref>` and `/blobs/<config>` via `auth.docker.io` token | current tag digest, pinned-digest existence, and the *exact* runtime version baked into each pinned digest (from the image config `Env`, no pull) |
| Registry metadata (Docker CLI, read-only) | `docker manifest inspect`, `docker buildx imagetools inspect`, `docker image inspect`, `docker images --digests`, `docker info` | resolution checks, image identity |
| Tag→version map | `https://raw.githubusercontent.com/docker-library/official-images/master/library/{node,python,postgres,redis,nginx}` | which patch each official tag carries *today*, and whether a tag is still built at all |
| Upstream release/support policy | nodejs.org, `nodejs/Release` `schedule.json`, devguide.python.org, debian.org, postgresql.org, redis.io, nginx.org, GitHub releases API, npm registry, PyPI JSON | "latest stable" and "support status" columns |
| Host measurement | `node --version`, `npm --version`, `uv --version`, `python --version`, `docker version`, `docker compose version`, `$PSVersionTable` | "installed" column |

### 0.3 How versions were extracted from pinned digests without pulling

For a pinned reference `repo:tag@sha256:<index-digest>`:

1. `GET /v2/library/<repo>/manifests/<index-digest>` → OCI image index.
2. Select the `linux/amd64` child manifest → `GET` it → `config.digest`.
3. `GET /v2/library/<repo>/blobs/<config.digest>` → image config JSON.

The config `Env` array carries the authoritative baked version for every official image examined here (`NODE_VERSION`, `PYTHON_VERSION`, `PG_VERSION`, `REDIS_VERSION`, `NGINX_VERSION`). This is a registry read, not a pull. It is why several cells below are marked HIGH confidence without a container run.

### 0.4 Confirmed repository pins (verbatim)

| File:line | Reference |
| --- | --- |
| `docker/Dockerfile:16` | `FROM node:20-alpine@sha256:fb4cd12c85ee03686f6af5362a0b0d56d50c58a04632e6c0fb8363f609372293 AS frontend-builder` |
| `docker/Dockerfile:37` | `FROM python:3.12-slim-bookworm@sha256:54c85f3c47607a77f32adec749d3c81d1348bf25833671f512b26a9b6d778cb3 AS base` |
| `docker/Dockerfile:92` | same python digest, `AS prod-base` |
| `docker/Dockerfile:74-75`, `118-119` | `ARG UV_VERSION=0.11.16`, `ARG UV_INSTALLER_SHA256=b9f925505899533f36a3acfdf8684c661ff2d5c8735f759fca768367b5996123` (identical in both stages) |
| `docker/Dockerfile:219` | `FROM nginx:1.27-alpine@sha256:65645c7bb6a0661892a8b03b89d0743208a18dd2f3f17a54ef4b76fb8e2f2a10 AS frontend-nginx` |
| `docker/Dockerfile.frontend.dev:7` | `FROM node:20-alpine` — **floating, no digest** |
| `docker/docker-compose.yml:20`, `docker/docker-compose.test.yml:32` | `postgres:18-bookworm@sha256:3725f4e2499eef5134592b3b4ab79a543ed7f8e533b05b5b637af926630f6650` |
| `docker/docker-compose.yml:235`, `docker/docker-compose.test.yml:70` | `redis:7.4-alpine@sha256:858f009f9709ce576febc734aa78b8f6d624b82571f9ddb6bda4377c833b3499` |

Project-built images are tag-based, not digest-based: `mkobi/app:${IMAGE_TAG:-local}`, `mkobi/migrate:${IMAGE_TAG:-local}`, `mkobi/rq-worker:${IMAGE_TAG:-local}`, `mkobi/nginx:${IMAGE_TAG:-local}` (`docker/docker-compose.yml:68,127,256,394`).

---

## 1. Node and npm

### 1.1 Matrix

| Axis | Value | Evidence |
| --- | --- | --- |
| **Installed (host, not pinned)** | Node **v24.15.0**, npm **11.12.1** | `node --version`, `npm --version` (2026-12-03). Matches roadmap line 13. |
| **Pinned in repo (production asset builder)** | `node:20-alpine@sha256:fb4cd12c85ee03686f6af5362a0b0d56d50c58a04632e6c0fb8363f609372293` → image config `NODE_VERSION=20.20.2`, `YARN_VERSION=1.22.22`, image `created 2026-04-15T20:46:50Z` | registry config blob; `docker/Dockerfile:16` |
| **Pinned in repo (frontend dev)** | floating `node:20-alpine`, **no digest** → resolves today to the same index digest `sha256:fb4cd12c…` | `docker/Dockerfile.frontend.dev:7`; Docker Hub tag API |
| **Latest stable of supported lines** | 22.23.5 (npm 10.9.9), **24.23.0 (npm 11.21.3)**, **26.14.0 (npm 11.21.3)**; 20.20.2 is the final 20.x | `https://nodejs.org/dist/index.json`; `https://nodejs.org/en/about/previous-releases` |
| **Support status** | Node 20 **EOL** (`end: 2026-04-30`); 22 EOL 2027-04-30; 24 "Krypton" maintenance LTS since 2026-10-20, EOL 2028-04-30; 26 "Lithium" LTS since 2026-10-28, EOL 2029-04-30 | `https://raw.githubusercontent.com/nodejs/Release/main/schedule.json`; `https://nodejs.org/en/about/previous-releases` (v20 row shows `EOL`, last updated Mar 24 2026) |
| **Gap classification** | **EOL toolchain frozen in the build.** Node 20 is past end-of-support and the `20-alpine` tag has not been rebuilt since 2026-04-15 | see 1.2 |

### 1.2 Digest currency — the trap

The pinned digest **is** still the current manifest for the `node:20-alpine` tag:

- Docker Hub tag API: `digest = sha256:fb4cd12c85ee03686f6af5362a0b0d56d50c58a04632e6c0fb8363f609372293`, `last_updated = 2026-04-15T23:38:30Z`.
- Registry `HEAD /v2/library/node/manifests/sha256:fb4cd12c…` → `200`, `Docker-Content-Digest` identical.

So "is the digest current for its tag" answers **yes** while the tag itself is dead: `node` no longer appears with a `20-alpine` entry in `docker-library/official-images` (`library/node` currently lists only 22/24/26/27 directories), which means no further rebuilds, and Node 20 stopped receiving fixes on 2026-04-30. This is exactly the "pinned, current, and still unsafe" conflation the roadmap warns about.

### 1.3 npm inside the image

- npm is **bundled**, not installed by an extra layer. The image build history (config blob `history[].created_by`) contains only `node --version && npm --version` (a logging call) plus the Yarn 1.22.22 install. No `npm install -g npm@…` layer exists → the npm in the image is the one shipped with Node 20.20.2.
- `https://nodejs.org/dist/index.json` records `v20.20.2 → npm 10.8.2`.
- Therefore the expected in-image npm is **10.8.2**, and this is an **inference (MEDIUM)** from the dist index plus build history, not a read of the running binary. **Probe P3 is still required** (§8, P3).
- Candidate builder lines, if the coordinator moves the builder: `node:24-alpine@sha256:da569d43a16b0fb87cfd57abdbf55e8bf7175a19683ebca4328bbddb68061a4c` (2026-12-01, Node 24.23.0 / npm 11.21.3) and `node:26-alpine@sha256:0b8e30cad39525bc7475b098af04fae90f37a981945a51bc129288087ec9129f` (2026-12-01, Node 26.14.0 / npm 11.21.3).
- npm **12.2.3** is the registry `latest` (`https://registry.npmjs.org/npm`, published 2026-11-18). No supported LTS image bundles npm 12; the only image line carrying npm 12.2.3 is the Node 27 alpha (`v27.0.0-alpha.0.2.0` in `dist/index.json`). npm 12 is therefore a **separate, non-image** decision.

### 1.4 Manifest declarations

- Neither `package.json` nor `frontend/package.json` declares `engines` or `packageManager` (grep: no matches). No `.nvmrc`, `.node-version`, `.tool-versions`, or `.python-version` exists anywhere in the tree (glob + recursive scan). Host Node 24.15.0 is unconstrained by the repository.
- Lock formats (unchanged by this slice, recorded for the JS slice): root `package-lock.json` `lockfileVersion: 3`; `frontend/package-lock.json` `lockfileVersion: 2`.

---

## 2. Python base image

### 2.1 Matrix

| Axis | Value | Evidence |
| --- | --- | --- |
| **Installed (host)** | Python **3.14.0** (`python --version`); `requires-python = ">=3.12"` (`pyproject.toml:14`) | host + manifest |
| **Pinned in repo** | `python:3.12-slim-bookworm@sha256:54c85f3c47607a77f32adec749d3c81d1348bf25833671f512b26a9b6d778cb3` (twice) → `PYTHON_VERSION=3.12.15`, image `created 2026-10-01T21:52:44Z` | registry config blob; `docker/Dockerfile:37,92` |
| **Current manifest of the same tag** | `sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64` → `PYTHON_VERSION=3.12.16`, `created 2026-11-24T05:03:04Z` | Docker Hub tag API + registry `HEAD` |
| **Other available lines** | `3.13-slim-bookworm` → 3.13.18 (`sha256:f0fa218d…`); `3.14-slim-bookworm` → 3.14.10 (`sha256:e60ad028…`); `3.15-slim-bookworm` → 3.15.2 (library file) | `library/python` official-images file; Docker Hub |
| **Support status (interpreter)** | 3.12 **security-only**, EOL 2028-10; 3.13 security, EOL 2029-10; 3.14 **bugfix**, EOL 2030-10; 3.15 bugfix, EOL 2031-10 | `https://devguide.python.org/versions/` |
| **Support status (base OS)** | Debian 12 "bookworm": full support **ended 2026-07-11**; now **LTS only until 2028-06-30** (i386/amd64/armhf/arm64/ppc64el) | `https://www.debian.org/releases/bookworm/` |
| **Gap classification** | **Supported but one patch behind, on an OS in LTS.** Image refresh (same 3.12 line) is a bounded change; 3.13/3.14 is an interpreter-major decision | see 2.2 |

### 2.2 Detail

- Pinned digest resolves: registry `HEAD /v2/library/python/manifests/sha256:54c85f3c…` → `200`, digest echoed back. `docker buildx imagetools inspect python:3.12-slim-bookworm@sha256:54c85f3c…` also resolves and reports `Digest: sha256:54c85f3c…`. So the pin is *pullable*; it is simply **stale** (3.12.15 from 2026-10-01 vs 3.12.16 from 2026-11-24, i.e. one CPython patch release plus ~7 weeks of Debian packages).
- Debian package set actually installed (all **unpinned** — no `=version` suffix anywhere):
  - `base` stage (`Dockerfile:60-65`): `build-essential`, `libpq-dev`, `libmagic1`, `curl`.
  - `prod-base` stage (`Dockerfile:109-113`): `libpq5`, `libmagic1`, `curl`.
  - `test` stage (`Dockerfile:179-181`): `git` (documented as test-only for the rollback-conductor contract tests).
  - Each `apt-get install` runs against a **live** `apt-get update` from `deb.debian.org` (`Dockerfile:54-57`, `103-106`). A pinned base digest therefore does **not** make the image byte-reproducible: the apt layer resolves to whatever the archive holds on build day. (Observation, not a defect claim — the Dockerfile states the mirror policy deliberately.)
- Because bookworm is now in LTS, the refresh decision has a second dimension: staying on `-slim-bookworm` means LTS-only security support from Debian (through 2028-06-30), while `-slim-trixie` (Debian 13) would be the fully supported base. **Unverified nuance:** whether the `bookworm-security` suite in `Dockerfile:56` continues to carry all LTS fixes is documented on the Debian wiki (`https://wiki.debian.org/LTS`), which was bot-blocked during this session ("I Challenge Thee"). Treat the LTS mechanism as *not verified here*; only the horizon (2028-06-30) is sourced from debian.org.

---

## 3. uv

### 3.1 Matrix

| Axis | Value | Evidence |
| --- | --- | --- |
| **Installed (host)** | uv **0.11.28** (`ebf0f43d7 2026-07-07 x86_64-pc-windows-msvc`) | `uv --version` |
| **Pinned in repo** | `ARG UV_VERSION=0.11.16` + `ARG UV_INSTALLER_SHA256=b9f925505899533f36a3acfdf8684c661ff2d5c8735f759fca768367b5996123`, in **both** `base` and `prod-base` | `docker/Dockerfile:74-75,118-119` |
| **Latest stable** | **0.13.12** (GitHub `releases/latest`, published 2026-12-01T22:25:48Z) | `https://api.github.com/repos/astral-sh/uv/releases/latest` |
| **Support status** | No LTS model; 0.x minor lines are the upgrade unit (`https://docs.astral.sh/uv/reference/policies/versioning/`) | upstream policy |
| **Gap classification** | **Behind by two minor lines** (0.11 → 0.13); manual, paired pin | see 3.2 |

### 3.2 The pair, verified rather than assumed

The roadmap calls this out as a manual maintenance item because version and checksum must move together. Verified today:

```
GET https://astral.sh/uv/0.11.16/install.sh  → 200, 71233 bytes
sha256                                            b9f925505899533f36a3acfdf8684c661ff2d5c8735f759fca768367b5996123
pinned ARG UV_INSTALLER_SHA256                    b9f925505899533f36a3acfdf8684c661ff2d5c8735f759fca768367b5996123   ← match

GET https://astral.sh/uv/0.13.12/install.sh  → 200, 71308 bytes
sha256                                            7652f135d4710dcc40f4b243598d94a72b4f13bad3115ce560d66240fb6681a5   ← different
```

Consequences, all evidenced:

1. The pinned pair is **coherent right now** (the repo's hash matches the bytes served for 0.11.16), so the integrity check does not currently fail builds.
2. The checksum is **not a published upstream artifact**: uv documents the *versioned installer URL* (`curl -LsSf https://astral.sh/uv/0.13.12/install.sh | sh`, `https://docs.astral.sh/uv/getting-started/installation/`) but publishes no `.sha256` beside it. The repository computes the hash itself, which is why the URL+hash pair is a two-field manual edit — bumping `UV_VERSION` alone aborts the build at `sha256sum -c`.
3. The URL pattern is stable and documented (version-in-path is the documented way to request a specific version), so a bump needs no other structural change.
4. The pinned 0.11.16 is *fetchable* — the installer path has not been retired for that version, so the current Dockerfile is buildable without a bump.
5. Host/image skew: 0.11.28 vs 0.11.16 vs latest 0.13.12 — three different values in play, which is why "uv version" must always name its axis.

---

## 4. PostgreSQL

### 4.1 Matrix

| Axis | Value | Evidence |
| --- | --- | --- |
| **Installed (host)** | none — server runs only in Compose | — |
| **Pinned in repo** | `postgres:18-bookworm@sha256:3725f4e2499eef5134592b3b4ab79a543ed7f8e533b05b5b637af926630f6650` → `PG_VERSION=18.6-1.pgdg12+2`, `GOSU_VERSION=1.19`, image `created 2026-09-19T00:36:23Z` | registry config blob; `docker-compose.yml:20`, `docker-compose.test.yml:32` |
| **Current manifest of the same tag** | `sha256:e742a2668255221388004f3a42b6150a2103f5054ab3a4a93ae9e4f01e551c35` → `PG_VERSION=18.7-1.pgdg12+5`, `GOSU_VERSION=1.20`, `created 2026-11-24T04:30:29Z` | Docker Hub tag API |
| **Latest stable** | 18.x current minor **18.7**; 19.x current minor **19.0** (19.0 released 2026-11-19) | `https://www.postgresql.org/versions.json`; `https://www.postgresql.org/support/versioning/` |
| **Support status** | 18 EOL **2030-11-14**; 19 EOL **2031-11-19**; both `supported: true` | postgresql.org versioning page |
| **Gap classification** | **Supported but one patch behind** (18.6 → 18.7) = image refresh only. **19.x is a data-migration decision, not an image bump** | see 4.2 |

### 4.2 Detail

- The pin is *not* the current manifest for `18-bookworm` (18.6 vs 18.7; the image was rebuilt 2026-11-24). Unlike node/nginx, this is a genuine patch gap: PostgreSQL's policy is that "users always run the current minor release" and that minor upgrades need no dump/restore (`https://www.postgresql.org/support/versioning/`). The prior task-200 observation "the digest reported 18.6" is confirmed as the *pinned* digest; the tag has since moved to 18.7.
- **Client/library compatibility question — concrete, not hypothetical:**
  - `asyncpg` is the only driver in the lock (`asyncpg 0.31.0`, `uv.lock:115-116`); there is **no** `psycopg`/`psycopg-binary` package record (grep of `uv.lock`).
  - `asyncpg` **0.32.0** (2026-10-06) release notes contain `Support PostgreSQL 19 (#1379)` (`https://api.github.com/repos/MagicStack/asyncpg/releases`). `0.31.0` (2025-11-24) has no such entry.
  - Therefore: an **18.6 → 18.7 image refresh needs no client change**; a **18 → 19 major move requires `asyncpg ≥ 0.32.0` first**, plus a data migration (`pg_upgrade` or dump/reload, per the same postgresql.org page). Those are two different decisions and two different rollback stories.
- Compose carries the same digest in the default and test files, so a refresh is a two-file edit (`docker-compose.yml:20`, `docker-compose.test.yml:32`) plus a build of the migrate/app images (they compile against `libpq-dev`/link `libpq5`).

---

## 5. Redis (server image vs Python client — two decisions)

### 5.1 Matrix

| Axis | Value | Evidence |
| --- | --- | --- |
| **Installed (host)** | none — server runs only in Compose | — |
| **Pinned server image** | `redis:7.4-alpine@sha256:858f009f9709ce576febc734aa78b8f6d624b82571f9ddb6bda4377c833b3499` → `REDIS_VERSION=7.4.11`, `created 2026-09-17T21:32:46Z` | registry config blob; `docker-compose.yml:235`, `docker-compose.test.yml:70` |
| **Current manifest of the same tag** | `sha256:7f7d30b7fdd09467bac58198a1f166dd69789d348d4fe859cccb20e0cf287fbe` → `REDIS_VERSION=7.4.12`, `created 2026-11-09T20:09:32Z` | Docker Hub tag API |
| **Latest server release** | **8.12.0** (2026-11-22); 8.x series also 8.10.3 / 8.8.4 / 8.6.8 / 8.4.8 / 8.2.11 | `https://api.github.com/repos/redis/redis/releases/latest`; `library/redis` |
| **Server support status** | 7.4 is an **Extended** release → EOL **2029-12-01**. 8.0 (Standard) EOL **2026-12-01** — already past; 8.2 (Extended) EOL 2030-09-01; 8.4 EOL 2026-08-10 (past); 8.6 EOL 2026-11-25 (past) | `https://redis.io/docs/latest/operate/oss_and_stack/install/version-mgmt/` |
| **License** | 7.4 = **RSALv2 or SSPLv1** (source-available, not OSI). 8.0+ = **RSALv2 or SSPLv1 or AGPLv3** (tri-license) | `https://redis.io/legal/licenses/` |
| **Client library (locked)** | `redis 8.0.0` (`uv.lock:1288-1289`), `rq 2.9.1` (`uv.lock:1312-1313`) | `uv.lock` |
| **Client latest** | `redis` (redis-py) **8.2.0**, `rq` **3.0.1** | `https://pypi.org/pypi/redis/json`, `https://pypi.org/pypi/rq/json` |
| **Gap classification** | **Server image: one patch behind** (7.4.11 → 7.4.12), still supported to 2029. **Server 8.x: separate decision** (license + persistence/RQ semantics). **Client: separate decision** (8.0.0 → 8.2.0) | see 5.2 |

### 5.2 Detail

- The pinned 7.4 image digest resolves (`HEAD` → 200) but is **not** the current `7.4-alpine` manifest (7.4.11 vs 7.4.12; rebuilt 2026-11-09). The `7.4-alpine` tag is still actively rebuilt (`library/redis` lists `7.4.12-alpine`, `7.4-alpine`, `7.4.12-alpine3.22`), so this line is *alive* — unlike node 20 and nginx 1.27.
- **Client ≠ server.** `redis 8.0.0` is the *Python client* version, not the server. A server-image refresh to 7.4.12 changes nothing on the client side. Moving the *server* to 8.x is a different decision with three independent concerns: (a) the licence changes from RSALv2/SSPLv1 to a tri-license that adds AGPLv3 — a compliance question for a distributed product; (b) 8.x bundles modules (RediSearch/RedisJSON/RedisTimeSeries/RedisBloom) as integral components per `https://redis.io/legal/licenses/`; (c) RQ persistence/queue semantics against a new server major (task text, `207-...yaml:58-62`) need a disposable-copy check. None of that is an image-digest edit.
- **Version-selection trap worth flagging to the coordinator:** "just take the latest 8.x minor" is unsafe by Redis' own model — 8.0 (EOL 2026-12-01), 8.4 (EOL 2026-08-10) and 8.6 (EOL 2026-11-25) are already past end-of-life, while only the *Extended* minors (8.2 → 2030-09-01) and the current Standard (8.12) are supported. The support table, not the version number, decides.

---

## 6. nginx

### 6.1 Matrix

| Axis | Value | Evidence |
| --- | --- | --- |
| **Installed (host)** | none | — |
| **Pinned in repo** | `nginx:1.27-alpine@sha256:65645c7bb6a0661892a8b03b89d0743208a18dd2f3f17a54ef4b76fb8e2f2a10` → `NGINX_VERSION=1.27.5`, `NJS_VERSION=0.8.10`, image `created 2025-04-16T14:50:31Z` | registry config blob; `docker/Dockerfile:219` |
| **Current manifest of the same tag** | **identical** digest `sha256:65645c7b…`; Hub `last_updated = 2025-04-16T23:51:11Z` | Docker Hub tag API + registry `HEAD` |
| **Latest stable** | **stable 1.30.8**, **mainline 1.31.10**, legacy 1.28.3 / 1.26.3 | `https://nginx.org/en/download.html`; `library/nginx` (`1.30.8-alpine` = `stable-alpine`, `1.31.10-alpine` = `mainline-alpine`) |
| **Support status** | 1.27 is **absent from both** nginx.org's legacy list and `library/nginx` (which now builds only 1.30/1.31) → the line receives **no further builds**; the image is 19+ months old | as cited |
| **Gap classification** | **EOL and frozen, and inside the vulnerable range of current advisories.** This is the highest-severity runtime finding in this slice | see 6.2 |

### 6.2 Detail — digest currency is misleading here too

The pinned digest **equals** the current `1.27-alpine` manifest, because the tag was frozen on 2025-04-16 and never rebuilt. So the mechanical check "is the pin current for its tag" answers *yes* while the artefact is a 1.27.5 server from April 2025.

**Security evidence (nginx.org's own advisory list, `https://nginx.org/en/security_advisories.html`).** 1.27.5 falls inside the "Vulnerable" range of essentially every 2026 advisory, for example:

| Advisory | Not vulnerable | Vulnerable range (as published) |
| --- | --- | --- |
| CVE-2026-132779 — excessive CPU in TLS 1.3 with `ssl_early_data` | 1.31.10+, 1.30.8+ | 1.21.4–1.31.9 |
| CVE-2026-123634 — use-after-free in resolver response processing | 1.31.9+, 1.30.7+ | 0.6.18–1.31.8 |
| CVE-2026-123007 — memory corruption in HTTP/2 flow control | 1.31.9+, 1.30.7+ | 1.9.5–1.31.8 |
| CVE-2026-118899 — infinite loop reading request body over TLS 1.3 | 1.31.9+, 1.30.7+ | 1.13.0–1.31.8 |
| CVE-2026-42055 — buffer overflow in `ngx_http_proxy_v2_module` / `ngx_http_grpc_module` | 1.31.2+, 1.30.3+ | 1.13.10–1.31.1 |
| CVE-2026-9256 — buffer overflow in `ngx_http_rewrite_module` | 1.31.1+, 1.30.2+ | 0.1.17–1.31.0 |
| CVE-2026-125283 — buffer overflow with `alias` + `try_files` | 1.31.9+, 1.30.7+ | 0.9.6–1.31.8 |

Applicability is per-module and needs a config review — the edge image here is a reverse proxy (`/api`, `/health`) plus static delivery with CSP (`docker/nginx/nginx.conf.template:49-65,70,80,86`), so HTTP/3, mail and stream advisories are likely out of reach while the proxy/rewrite/`alias` ones are in reach. What is **not** in doubt is the version arithmetic: 1.27.5 < 1.30.2 for every row above, so every listed fix is absent from the shipped binary. I did not run a scanner and make no claim about exploitability.

**Risk surface note (as the task requests):** the nginx image serves an **immutable compiled bundle** copied from the `frontend-builder` stage (`Dockerfile:224-226`, with an `index.html` existence gate), so the image's own exposure is static delivery + response headers + the `/api` proxy — no application code, no interpreter, no writable content path. That bounds the blast radius but does not reduce the version gap: the server binary itself is the risk.

---

## 7. Host and build tooling

| Tool | Measured (2026-12-03) | Roadmap claim (`78:18`) | Classification |
| --- | --- | --- | --- |
| Docker CLI / Engine | **29.9.2 / 29.9.2** | 29.9.2 | matches; **host-only** |
| Docker Desktop | **4.98.0 (245422)**, storage driver `overlayfs` with `driver-type: io.containerd.snapshotter.v1`, containerd `b7a25261e029d68978bbf290df0a62fc819b3c51` | 4.98.0 (per prior audit §3.2) | matches; **host-only** |
| Docker Compose | **v5.6.1** | 5.6.1 | matches; **host-only** (client) |
| PowerShell | **7.6.10** | 7.6.9 | **doc drift** (roadmap stale by one patch); host-only |
| Node / npm | **24.15.0 / 11.12.1** | 24.15.0 / 11.12.1 | matches; host-only (build uses image npm) |
| uv | **0.11.28** | 0.11.28 | matches; host-only, but *also* pinned in the build (0.11.16) — see §3 |
| Python | **3.14.0** | 3.14.0 | matches; host-only (image is 3.12.15) |

**Host-only vs pinned-in-build:** Node/npm, PowerShell, Docker/Compose clients and the host Python/uv are **irrelevant to production artefacts** — nothing in the repository constrains them (no `engines`, no `packageManager`, no `.nvmrc`/`.tool-versions`), and the production images carry their own copies. Pinned *in the build*: Node 20.20.2, Python 3.12.15, uv 0.11.16, nginx 1.27.5, PostgreSQL 18.6, Redis 7.4.11. The only host tool that can silently change a build is the **Docker/BuildKit engine itself** (it is not pinned, and it is what resolves `FROM` digests and `apt` mirrors).

Roadmap line 13's claim that "the Docker daemon rejected the base image inspection in this session" is **stale**: `docker version`, `docker info`, `docker image inspect`, `docker manifest inspect` and `docker buildx imagetools inspect` all succeed, and every pinned reference resolves. The audit's §4.1 correction is confirmed. The bundled-npm question that line 13 left open is now answerable by probe (§8, P3) and is *inferred* to be 10.8.2.

---

## 8. Image identity facts the batch depends on

Measured with `docker image inspect` / `docker images --digests` on the shared daemon.

1. **Project-built images carry RepoDigests on *this* daemon** — and the value is the image ID itself, not a registry digest:

   ```
   mkobi/app:local       Id=sha256:fdc759289612…  RepoDigests=["mkobi/app@sha256:fdc759289612231adc9ce07b99d050ed107ef9447d66ec68c9ca59ce9590c4c3"]
   mkobi/rq-worker:local Id=sha256:57228ffdc806…  RepoDigests=["mkobi/rq-worker@sha256:57228ffdc806…"]
   mkobi/migrate:local   Id=sha256:26aaae94f0a6…  RepoDigests=["mkobi/migrate@sha256:26aaae94f0a6…"]
   mkobi/nginx:local     Id=sha256:380f11b2d338…  RepoDigests=["mkobi/nginx@sha256:380f11b2d338…"]
   ```

   **This contradicts `80-dependency-maintenance-batch.md:63`** ("project-built images have no `RepoDigests`, so their image ID is the identity"). The cause is visible in `docker info`: the daemon uses the **containerd image store** (`driver-type: io.containerd.snapshotter.v1`), which populates `RepoDigests` for locally built images with `repo@<manifest-digest>`, and for these unpushed single-arch builds the manifest digest *is* the image ID. Practical consequence for task 208: `.Id` and `.RepoDigests[0]` are the same value here, so either is a valid identity — but the code must not assume `RepoDigests` is empty, nor treat a populated `RepoDigests` as proof of a registry push.

2. **No revision label.** `docker image inspect mkobi/app:local --format '{{json .Config.Labels}}'` → `{"com.docker.compose.project":"mkobi","com.docker.compose.service":"app","com.docker.compose.version":"5.6.1"}` only. `grep '^\s*LABEL|ARG GIT|revision'` over `docker/Dockerfile` and `docker/Dockerfile.frontend.dev` → **no matches**. An image therefore cannot be traced to a source revision from its metadata. (`mkobi/nginx:local` additionally carries the base image's `maintainer` label.)

3. **Pulled third-party images are untagged but digest-identified:**

   ```
   postgres:<none>  Id=3725f4e2499e  RepoTags=["postgres@sha256:3725f4e2…"]  RepoDigests=["postgres@sha256:3725f4e2…"]
   redis:<none>     Id=858f009f9709  RepoTags=["redis@sha256:858f009f…"]     RepoDigests=["redis@sha256:858f009f…"]
   ```

   The digest form is usable as a scan target; the tag form is not.

4. **`mkobi/nginx:local` now exists** (Id `380f11b2d338`, created ~6 minutes before this check), whereas the prior audit recorded it as absent. Any 208 acceptance text that assumes the nginx image must be built first is now stale for *this* working tree; the built image is still unlabelled and revision-less.

5. **Promotion is tag-based, not digest-based** — unchanged, and not challenged here: `docs/10-deployment/deployment.md:851-869` states the compose files name `mkobi/app:${IMAGE_TAG:-local}` (and migrate/rq-worker/nginx likewise), the repository is the **local image store** ("nothing is pushed to a registry"), rollback selects a previously built local tag by setting `IMAGE_TAG`, and `:latest` is deliberately never used. Recorded only as the mechanism the batch must respect.

---

## 9. Deferred runtime probes

These cannot be settled from registry metadata. All of them **pull or run an image**, which this session was forbidden to do; each is written so another owner can execute it verbatim. Every reference is the exact pinned/pinned-candidate string from the repository or from the registry reads above.

### P3 (mandatory, closes roadmap line 13)

```bash
# npm bundled with the digest-pinned Node 20 builder used by the production asset build
docker run --rm node:20-alpine@sha256:fb4cd12c85ee03686f6af5362a0b0d56d50c58a04632e6c0fb8363f609372293 sh -c 'node -v; npm -v'
```

- **Expected signal:** `v20.20.2` and `10.8.2` (the value in `https://nodejs.org/dist/index.json` for v20.20.2, and the value implied by the image build history, which contains no npm-upgrade layer).
- **Interpretation:** any npm value ≠ 10.8.2 falsifies the inference in §1.3 and must be recorded as the actual image npm. This is the *only* number in the Node surface that registry metadata cannot supply.

### Same pattern, for the other pinned images (confirm the config-blob values on the actual binary)

```bash
docker run --rm node:24-alpine@sha256:da569d43a16b0fb87cfd57abdbf55e8bf7175a19683ebca4328bbddb68061a4c sh -c 'node -v; npm -v'   # expect v24.23.0 / 11.21.3
docker run --rm node:26-alpine@sha256:0b8e30cad39525bc7475b098af04fae90f37a981945a51bc129288087ec9129f sh -c 'node -v; npm -v'   # expect v26.14.0 / 11.21.3
docker run --rm python:3.12-slim-bookworm@sha256:54c85f3c47607a77f32adec749d3c81d1348bf25833671f512b26a9b6d778cb3 python -V          # expect 3.12.15
docker run --rm nginx:1.27-alpine@sha256:65645c7bb6a0661892a8b03b89d0743208a18dd2f3f17a54ef4b76fb8e2f2a10 nginx -v                     # expect 1.27.5
docker run --rm redis:7.4-alpine@sha256:858f009f9709ce576febc734aa78b8f6d624b82571f9ddb6bda4377c833b3499 redis-server --version      # expect 7.4.11
docker run --rm postgres:18-bookworm@sha256:3725f4e2499eef5134592b3b4ab79a543ed7f8e533b05b5b637af926630f6650 postgres --version   # expect 18.6
```

### OS-layer probes (the apt layer is unpinned, so only a run can enumerate it)

```bash
# exact Debian package versions actually shipped by the pinned python base
docker run --rm python:3.12-slim-bookworm@sha256:54c85f3c47607a77f32adec749d3c81d1348bf25833671f512b26a9b6d778cb3 \
  sh -c 'dpkg-query -W -f="${Package} ${Version}\n" build-essential libpq-dev libpq5 libmagic1 curl 2>/dev/null; cat /etc/debian_version'

# does the shipped nginx config still load on a candidate base (1.30.8 stable)?
# (needs a build of the frontend-nginx stage against the candidate digest — a build, not a run)
```

- **Expected signal (first):** `build-essential`/`libpq-dev` are absent from `prod-base`-style runs unless the `base` stage is targeted; the point is to record *which* Debian package versions the current image carries, because two builds a week apart differ. `cat /etc/debian_version` should report `12.x`.
- **Interpretation:** if the values differ between two builds of the same pinned digest, that is the empirical proof of the non-reproducible apt layer described in §2.2.

### Checks that inherently require a build (cannot be answered by any registry read)

1. **Node-builder swap:** `npm ci` in the root workspace and in `frontend/` inside a `node:24-alpine`/`node:26-alpine` builder — answers whether the frontend `lockfileVersion: 2` rewrites to 3 (JS slice's P2, but the *image* choice is this slice's).
2. **Python refresh:** rebuild `prod` against `python:3.12-slim-bookworm@sha256:44cf1793…` (3.12.16) and confirm `uv sync --frozen --no-dev` still resolves — no lockfile change expected, but only a build proves it.
3. **nginx bump:** build `frontend-nginx` against `nginx:1.30.8-alpine` (stable) and run the existing edge tests (`tests/test_nginx_edge_listener.py`) — the CSP/`/api` template must still parse on a 1.30 server.
4. **Image scans:** any Trivy run against these images (task 208) requires the images to exist locally; the two third-party images are present untagged (§8.3) and `mkobi/nginx:local` now exists, but `mkobi/app:local`'s base is not cached, so a scan of the *current* base needs a pull.

---

## 10. Explicit gaps and confidence

| # | Gap | Confidence in what *is* stated | What is missing |
| --- | --- | --- | --- |
| G1 | npm version inside the pinned `node:20-alpine` | MEDIUM (inference: dist index + build history) | The binary was never run. P3 settles it. |
| G2 | Whether the `node:20-alpine` tag is *officially* retired vs merely unbuilt | HIGH that it is unbuilt since 2026-04-15 and absent from `library/node`; MEDIUM that this equals "retired" | No Docker Official Images deprecation notice was read for the 20 line. |
| G3 | Debian bookworm LTS *mechanics* (whether `bookworm-security` in `Dockerfile:56` keeps delivering LTS fixes) | HIGH on the horizon (LTS to 2028-06-30, full support ended 2026-07-11) | `https://wiki.debian.org/LTS` was bot-blocked; the archive-path behaviour is unverified. |
| G4 | Exact Debian package versions in the current images | HIGH that they are unpinned and time-dependent | No `dpkg-query` run (needs a container run). |
| G5 | nginx advisory *applicability* to this config | HIGH on version arithmetic (1.27.5 < every fixed version) | Per-module reachability was reasoned from the template, not tested; no scanner run. |
| G6 | Redis 8.x behavioural compatibility with RQ 2.9.1 / persistence semantics | HIGH on versions and licence text | No server 8.x instance was started; no migration/queue test. |
| G7 | `asyncpg` 0.31.0 against a PostgreSQL 19 server | HIGH that 0.32.0 is the first release advertising PG 19 support | No connection attempt to a 19 server. |
| G8 | `docker manifest inspect` reliability on some OCI indexes | HIGH on the raw registry answers (all `200`, digests echoed) | `docker manifest inspect` printed `manifest verification failed for digest` (exit 1) for the pinned python/postgres/redis indexes while `docker buildx imagetools inspect` resolved the same references successfully. Registry-level `HEAD` proves the digests exist; the CLI discrepancy is unexplained and should not be used as a "digest missing" signal by task 208. |
| G9 | Host Docker Desktop patch level vs upstream | HIGH on 4.98.0 (245422) as measured | No upstream release check was performed — irrelevant to production artefacts. |

**No claim above about a version or digest comes from memory.** Each is either read from a repository file or from a registry/document response captured on 2026-12-03; the few inferences are labelled as such (G1, G2, §1.3, §6.2 applicability).

---

## 11. One-line summary per surface (for the coordinator's synthesis; no upgrade plan proposed)

| Surface | Pinned | Latest stable | Verdict in one line |
| --- | --- | --- | --- |
| Node/npm | `node:20-alpine@sha256:fb4cd12c…` (20.20.2, npm 10.8.2 expected) | 22.23.5 / 24.23.0 / 26.14.0; npm 12.2.3 separate | Node 20 **EOL 2026-04-30**, tag frozen since 2026-04-15 — EOL toolchain still building production assets. |
| Python image | `python:3.12-slim-bookworm@sha256:54c85f3c…` (3.12.15) | 3.12.16 on the same tag; 3.13.18 / 3.14.10 available | One patch behind on an OS now in **LTS (to 2028-06-30)**; refresh is bounded, interpreter-major is a separate decision. |
| uv | `0.11.16` + hash `b9f9255…` (pair verified coherent today) | **0.13.12** (hash `7652f13…`) | Two minor lines behind; URL+checksum must move as a pair (hash is repo-computed, not published). |
| PostgreSQL | `18-bookworm@sha256:3725f4e2…` (18.6) | 18.7; 19.0 | Patch refresh only; **19 needs `asyncpg ≥ 0.32.0` plus a data migration**. |
| Redis | `7.4-alpine@sha256:858f009f…` (7.4.11) | 7.4.12; server 8.12.0 | Patch refresh keeps a line supported to **2029-12-01**; server 8.x is a licence + semantics decision, client 8.0.0→8.2.0 is a third. |
| nginx | `1.27-alpine@sha256:65645c7b…` (1.27.5, Apr 2025) | stable **1.30.8**, mainline 1.31.10 | **Frozen, dropped from builds, inside every 2026 advisory's vulnerable range** — highest-severity runtime gap in this slice. |
| Host tooling | n/a (unpinned) | n/a | Roadmap accurate except PowerShell 7.6.10 vs 7.6.9; host tools do not reach production artefacts. |
