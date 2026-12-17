# Task 236 — nginx edge image qualification (1.27.5 → 1.30.8)

- Task: `.ai/tasks/done/236-qualify-maintained-nginx-edge-image_DONE.yaml`
- Plan: `.ai/plans/81-nginx-edge-qualification.md`
- Implementation revision: `592194d8b43a52a51add6e071a1afce634f82fc9` (`codex/236-nginx-edge`)
- `git_worktree_clean: false` at scan/qualification time — the five edited files
  below were the uncommitted change under test. The worktree was clean at
  `592194d8` before the edit and the only other paths were the approved plan and
  this evidence directory.
- Qualification date: 2026-12-03/04 (local), no production deployment.

## Candidate resolution (gate step 2)

| Item | Value |
| --- | --- |
| Tag | `nginx:1.30.8-alpine` |
| Index digest (OCI image index) | `sha256:8eb04fe3b385090e9aa02961f77398ad09b6bf33ab07f6669a5bb7acce22c0d3` |
| amd64 manifest digest | `sha256:0616b208d25086f7a903e993626c56193787307fec4423bf7d3ce77194d2b1c5` |
| Source | Index digest from `docker buildx imagetools inspect nginx:1.30.8-alpine --format '{{.Manifest.Digest}}'`; the amd64 descriptor from a `docker manifest inspect --verbose nginx:1.30.8-alpine` read on 2026-12-03 taken before the rate limit. A later platform-list `docker manifest inspect` re-query returned `429 Too Many Requests` (kept in `02-manifest.err`); no data is used from that failed call. |
| Newer 1.30.x? | No — nginx.org/en/download.html listed stable **1.30.8** (mainline 1.31.10) on 2026-12-03 |
| `stable-alpine` | Not used; it is a floating alias that resolves to the same index digest today |

Docker Hub answered `429 Too Many Requests` to the anonymous pull during this
qualification (registry rate limit, not a missing image), and to later
`docker manifest inspect` re-queries. The identical index digest was pulled from
`mirror.gcr.io/library/nginx` (reported digest `sha256:8eb04fe3…`) and tagged
locally as `nginx:1.30.8-alpine`; the Dockerfile pin and every recorded digest
are the official `docker.io` values from the registry metadata above. No digest
was hand-edited or invented.

## Image identity (gate step 8)

| Reference | Image ID | RepoDigests | `NGINX_VERSION` | `NJS_VERSION` | Alpine | `index.html` sha256 |
| --- | --- | --- | --- | --- | --- | --- |
| `mkobi/nginx:edge-baseline-1.27.5` | `sha256:380f11b2d33885a953c55215f14d6cb30edda2181b03718a4e459ff2fd5ef7c1` | `mkobi/nginx@sha256:380f11b2…` (= ID) | 1.27.5 | 0.8.10 | 3.21.3 | `8c6f6124a26e0ad80895a89d1cf81447edba666dff2e3eb2427a7aa1458bb5e8` |
| `mkobi/nginx:candidate-1.30.8` | `sha256:adc35767432a01cfadd5d0587acb557532f0c30c90ca5a5799c693ab4c4fddc4` | `mkobi/nginx@sha256:adc35767…` (= ID) | 1.30.8 | 1.0.2 | 3.24.4 | `8c6f6124a26e0ad80895a89d1cf81447edba666dff2e3eb2427a7aa1458bb5e8` |
| `mkobi/nginx:local` (final) | `sha256:adc35767432a01cfadd5d0587acb557532f0c30c90ca5a5799c693ab4c4fddc4` | same as candidate | 1.30.8 | 1.0.2 | 3.24.4 | same |

`mkobi/nginx:local` and `mkobi/nginx:candidate-1.30.8` share one image ID. The
candidate also carries `ACME_VERSION=0.4.2` (new upstream module). The identical
`index.html` fingerprint proves both images were built from the same frontend
inputs (`git diff --stat 747a374c..HEAD -- frontend/ package-lock.json
frontend/package-lock.json` was empty), so the comparison is base-image only.

The observed `RepoDigests` repeat the image ID because these are local builds on
the containerd store — not registry-promoted manifest digests. Release handoff by
exact digest remains the 210/Tech Lead gap.

## Rollback point (gate step 3)

Before any build: `docker tag mkobi/nginx:local mkobi/nginx:edge-baseline-1.27.5`.
Verified the tag did not exist (`TAG_ABSENT`), and after tagging the ID was still
`sha256:380f11b2…`, `NGINX_VERSION=1.27.5`. Both tags are retained as artefacts.

## Source edits (gate step 6)

Only these paths changed:

- `docker/Dockerfile` — `frontend-nginx` `FROM` → `nginx:1.30.8-alpine@sha256:8eb04fe3…`.
- `docker/docker-compose.yml` — the `nginx:` base-image comment: 1.30.8, index
  digest, resolution date 2026-12-03. `image:`, `build:`, ports, mounts and
  healthcheck untouched.
- `docs/10-deployment/deployment.md` — Dockerfile-targets row and the
  "client bundle ships inside the edge image" paragraph.
- `docs/11-guides/docker.md` — Containers table `nginx` row, plus the second
  live "Docker Image Versions" reference row (`1.30-alpine`) that otherwise
  still named 1.27.
- `tests/test_nginx_edge_listener.py` — Dockerfile-derived base default and the
  pinned-literal regression test.

`renovate.json`, nginx config/template/entrypoint, compose service definition,
manifests, locks, and all historical snapshots were not touched.

## Host test tier (gate step 9)

```
$env:MKOBI_EDGE_BASE_IMAGE = nginx:1.30.8-alpine@sha256:8eb04fe3…; \
  uv run --no-sync pytest -q tests/test_nginx_edge_listener.py
→ 30 collected, 28 passed, 2 skipped, exit 0

uv run --no-sync pytest -q tests/test_nginx_edge_listener.py -k qualified_pin
→ 1 passed, exit 0

uv run --no-sync pytest -q tests/test_nginx_edge_listener.py -k live_entrypoint   (no variable)
→ 2 passed, exit 0   (the live tier derives its base from the Dockerfile pin)
```

The two skips are the genuine provenance pair: the recorded CSP evidence under
`.ai/tmp/codex-b07-c796de11/` is operator-local and absent in this worktree, so
`test_baseline_refused_the_png_blob` and
`test_baseline_image_only_allowance_still_refused_the_worker` skip by design.

## Image scan (gate steps 10–11)

- Command: `.\Makefile.ps1 scan -Images mkobi/nginx:edge-baseline-1.27.5,mkobi/nginx:candidate-1.30.8 -Output .ai/tmp/236-evidence/scan -Offline -TrivyImage ghcr.io/aquasecurity/trivy@sha256:6c905f47…`
- Mode: **offline**, one invocation, both images on one advisory database.
- Scanner: `ghcr.io/aquasecurity/trivy@sha256:6c905f47039ccead7e05e9c452b9a880e02d5a410d7eb6b70fa71fd9f7f54a36`.
- Advisory DB: status `fresh`, updated `2026-12-03T13:06:23Z`, next update `2026-12-04T13:06:23Z`.
- Exit: **1** (`findings`, expected; the three lockfiles are always included).
- Severity threshold: HIGH, CRITICAL.

| Target | Findings |
| --- | --- |
| `mkobi/nginx:edge-baseline-1.27.5` | **80** |
| `mkobi/nginx:candidate-1.30.8` | **13** |

Delta keyed by `(VulnerabilityID, PkgName, InstalledVersion)`:

- **fixed:** 80 (all 80 baseline rows were on package versions absent from the candidate)
- **remaining:** 0 (no identical advisory/package/version pair survives; this is a
  delta bucket only — it does **not** mean the candidate has zero findings)
- **newly introduced:** 13 candidate-only rows = 9 distinct advisories; 7 already
  appeared in the baseline on older versions (libxml2, busybox), and 2
  (CVE-2026-107494, CVE-2026-124709 — OpenSSL QUIC) are advisories not in the
  baseline report at all, against OpenSSL 3.5.9.
- `carried_over_advisories` (same advisory ID on both images, any version): 7 —
  `CVE-2026-11979`, `CVE-2026-140044`, `CVE-2026-86138`, `CVE-2026-86139`,
  `CVE-2026-86140`, `CVE-2026-86142`, `CVE-2026-86143`.

None of the 13 candidate rows is unfixed: `advisory-delta.json` records a
`FixedVersion` for every one, and the pinned `nginx:1.30.8-alpine` digest
predates the Alpine/OpenSSL rebuilds that carry those fixes. The candidate is
ahead of the baseline on every grouped package (Alpine 3.21 → 3.24, OpenSSL
3.3 → 3.5, libxml2 2.13.4 → 2.13.9), so these are not fresh regressions; but
clearing them requires a newer upstream `nginx:1.30.8-alpine` digest (or a later
stable), which is a follow-up owned by the Tech Lead/release process through the
next dependency-maintenance cycle. The raw reports and full tables are in
`summary.{json,md}` and `advisory-delta.json`.

### Fix availability for the 13 candidate findings

Every one of the 13 rows has a non-null `FixedVersion`; none is "not fixed".

| Advisory | Package(s) | Installed | Fixed | Fix available |
| --- | --- | --- | --- | --- |
| CVE-2026-140044 | `busybox`, `busybox-binsh`, `ssl_client` | 1.37.0-r31 | 1.37.0-r32 | yes |
| CVE-2026-11979 | `libxml2` | 2.13.9-r3 | 2.13.9-r5 | yes |
| CVE-2026-86138, CVE-2026-86139, CVE-2026-86140, CVE-2026-86142, CVE-2026-86143 | `libxml2` | 2.13.9-r3 | 2.13.9-r4 | yes |
| CVE-2026-124709 | `libcrypto3`, `libssl3` | 3.5.9-r1 | 3.5.9-r2 | yes |
| CVE-2026-107494 | `libcrypto3`, `libssl3` | 3.5.9-r1 | 3.5.10-r0 | yes |

The two genuinely new disclosures, `CVE-2026-107494` and `CVE-2026-124709`
(OpenSSL QUIC), were published after the baseline image's Alpine 3.21 / OpenSSL
3.3.3 build, so they do not appear in the baseline report at all; both also have
fixes (`3.5.10-r0` and `3.5.9-r2` respectively) that the pinned image predates.

The 13 open candidate rows (9 distinct advisories) therefore have upstream fixes
but no automatic path back to this image: Renovate keeps `nginx` disabled in
`renovate.json` and that hold is deliberate, so the next nginx refresh is a
manual Tech Lead/release decision that re-resolves the digest at that time.

## Live composed smoke (gate step 12)

`docker compose -p mkobi --env-file C:\py_dev\mkobi\.env -f docker/docker-compose.yml --profile production up -d --no-deps --force-recreate nginx`
(exit 0; created only `mkobi-nginx-1`; the "Found orphan containers
(mkobi-frontend-1)" warning was left as-is — `--remove-orphans` was never used).
`mkobi-nginx-1` reached `healthy` in ~20 s.

| Request (Host: localhost, `http://127.0.0.1`) | Observed |
| --- | --- |
| `/` | `200 OK`, `Content-Type: text/html`, body contains `<div id="root"></div>` and `/assets/index-Ciwajx1W.js`; exactly one CSP header equal to the expected policy; `Server: nginx/1.30.8` |
| `/assets/index-Ciwajx1W.js` | `200 OK`, `Content-Type: application/javascript`, `Content-Length: 24468` (24,468-byte body; 24,466 characters after UTF-8 decoding), body ≠ index body |
| `/assets/absent-b6128b60-d67b-4968-a78b-2f9740a393c5.js` | `200 OK`, `text/html`, body **equal to** the index body (SPA fallback) — the falsifiable negative control |
| `/health` | `200 OK`, `Content-Type: application/json`, `{"status":"healthy","database":"connected"}` |
| `/api/v1/auth/me` | `401 Unauthorized`, `Content-Type: application/problem+json`, `{"type":"https://api.mkobi.com/errors/authentication_failed",…,"code":"AUTHENTICATION_FAILED"}` — the app's RFC 9457 JSON, not nginx HTML |
| Health | `docker inspect … .State.Health.Status` = `healthy` |

Expected CSP (exact, single header):

```
default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; worker-src 'self' blob:; font-src 'self'; connect-src 'self'; frame-ancestors 'none'
```

## Rollback proof (gate step 13) — both directions executed

Direction 1 — baseline → `:local`:

```
docker tag mkobi/nginx:edge-baseline-1.27.5 mkobi/nginx:local     → exit 0
docker image inspect mkobi/nginx:local --format '{{.Id}}'         → sha256:380f11b2d338… (1.27.5)
docker compose … up -d --no-deps --force-recreate nginx           → exit 0, healthy
GET / → Server: nginx/1.27.5; Content-Security-Policy: <exact expected policy>
```

Direction 2 — candidate → `:local`:

```
docker tag mkobi/nginx:candidate-1.30.8 mkobi/nginx:local         → exit 0
docker image inspect mkobi/nginx:local --format '{{.Id}}'         → sha256:adc35767… (1.30.8)
docker compose … up -d --no-deps --force-recreate nginx           → exit 0, healthy
GET / → Server: nginx/1.30.8; Content-Security-Policy: <exact expected policy>
```

The tag moved in both directions and each recreate reported the corresponding
`Server` version, so the baseline is a real rollback artefact.

## Restore (gate step 14)

`docker compose -p mkobi … rm -sf nginx` → exit 0. `mkobi-nginx-1` removed; port
80 free; `docker ps` lists only pre-existing containers (`mkobi-app-1`,
`mkobi-db-1`, `mkobi-redis-1`, `mkobi-rq-worker-1`, `mkobi-frontend-1`,
`buildx_buildkit_default` and a foreign service) plus a `mkobi-test` stack owned by another
session, which was left untouched. `mkobi/nginx:local` now points at the
candidate; `mkobi/nginx:edge-baseline-1.27.5` and
`mkobi/nginx:candidate-1.30.8` are retained.

## Untested boundaries and owners

| Boundary | Owner |
| --- | --- |
| Production rollout of the new edge | Operator (separate action) |
| Non-amd64 index members (arm/v6, arm/v7, arm64, 386, ppc64le, riscv64, s390x) | Tech Lead / release process — only amd64 built and run here |
| Registry-promoted digest / release identity (local `RepoDigests` equal the image ID) | Tech Lead / task 210 |
| MEDIUM/LOW advisory delta (threshold is HIGH,CRITICAL) | Next dependency-maintenance cycle |
| Full backend suite (unaffected; not run) | Codex (`test-all`) |
| PNG/PDF download inspection in a browser | Codex (harness docstring) |
| Node 24 builder and narrow nginx Renovate rule | Next M04 items, gated on 236 + 210 |
