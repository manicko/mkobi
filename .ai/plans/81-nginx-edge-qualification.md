# Task 236 — qualify a maintained nginx stable image for the existing edge

Living plan. Implementor: DeepSeek; verification: Codex. Task `.ai/tasks/todo/236-qualify-maintained-nginx-edge-image.yaml` (`depends_on: ['207','208']`, both accepted). Evidence base: signed audit `.ai/tmp/audit-236-210.md` (2026-12-03), not re-derived. Written at `592194d8`; plan number 81 verified free (`codex/` holds 23-79, `.ai/plans/` 38-64, 77, 80).

**Scope rule.** Edit **live** references only: `docker/Dockerfile`, `docker/docker-compose.yml`, `docs/10-deployment/deployment.md`, `docs/11-guides/docker.md`, `tests/test_nginx_edge_listener.py`. **Never** edit historical snapshots: `.ai/research/207-*` and its matrices, plan `78` baseline rows, and the receipt tables in `docs/10-deployment/dependency-maintenance.md` (the "Digest handling is extracted" table records what Renovate returned at `55ed2709`; the `mkobi/nginx:local` ID and `80 findings` rows record the `747a374c` adoption scan). Receipts stay true; the new state goes into new receipts (§5). `renovate.json` is untouched. No production deployment.

## 1. Ground truth verified at `592194d8`

- **Current base**: the single `FROM … AS frontend-nginx` = `nginx:1.27-alpine@sha256:65645c7b…`.
- **Candidate**: `nginx:1.30.8-alpine`, index `sha256:8eb04fe3b385090e9aa02961f77398ad09b6bf33ab07f6669a5bb7acce22c0d3`, amd64 `sha256:0616b208…`, `NGINX_VERSION=1.30.8`, `NJS_VERSION=1.0.2`, Alpine 3.24.4 (re-check in step 2).
- **Rollback point**: `mkobi/nginx:local` = `sha256:380f11b2…`, `NGINX_VERSION=1.27.5`, `NJS_VERSION=0.8.10`, Alpine 3.21.3; `image: mkobi/nginx:${IMAGE_TAG:-local}` and `.env` sets no `IMAGE_TAG`, so a default build **overwrites** `:local`.
- **Asset confound**: `git diff --stat 747a374c..HEAD -- frontend/ package-lock.json frontend/package-lock.json` → **empty**, so the 208 baseline carries HEAD's frontend inputs.
- **Environment**: primary `C:\py_dev\mkobi` clean at `592194d8`; this worktree has **no `.env`** and no Trivy cache; port 80 free; `mkobi-app-1` healthy on `mkobi_default`.
- **Scanner**: pinned **tag** absent, pinned **digest** resolves; DB `fresh` to `2026-12-04T13:06Z`, in the primary cache only (no `-CacheDir` flag).
- **Edge tests**: 29 cases — 2 live, 2 provenance cases skip while `MKOBI_CSP_BASELINE_DIR` evidence is absent (absent in both checkouts).

## 2. Order of operations

```powershell
$WF='C:\Users\Om\.local\share\opencode\worktree\d5504e\nginx-edge'; Set-Location $WF; $EV="$WF\.ai\tmp\236-evidence"
New-Item -ItemType Directory -Force $EV | Out-Null; $BASE='mkobi/nginx:edge-baseline-1.27.5'; $CAND='mkobi/nginx:candidate-1.30.8'
$CMP=@('-p','mkobi','--env-file','C:\py_dev\mkobi\.env','-f',"$WF\docker\docker-compose.yml",'--profile','production')
$TRV='ghcr.io/aquasecurity/trivy@sha256:6c905f47039ccead7e05e9c452b9a880e02d5a410d7eb6b70fa71fd9f7f54a36'
$PIN='nginx:1.30.8-alpine@sha256:8eb04fe3b385090e9aa02961f77398ad09b6bf33ab07f6669a5bb7acce22c0d3'
```

1. **Freeze** → `$EV\00-preflight.txt`, `$EV\01-baseline-image.txt`: `git rev-parse HEAD` (`592194d8`), `git status --porcelain=v1` (empty), `uv sync --frozen` (0; this venv is unsynced), `docker ps`, `Get-NetTCPConnection -LocalPort 80 -State Listen` (0), and `docker image inspect mkobi/nginx:local --format '{{.Id}} {{json .Config.Env}}'` (expect `380f11b2…`, 1.27.5). Dirty tree or a busy/foreign edge ⇒ stop and report.
2. **Re-resolve the candidate (gate)**: `docker buildx imagetools inspect nginx:1.30.8-alpine --format '{{.Manifest.Digest}}'` plus `docker manifest inspect --verbose nginx:1.30.8-alpine`; confirm 1.30.8 is still the newest stable 1.30.x. Expect 0. A newer 1.30.x **wins** — record its index digest and use it instead of `$PIN` everywhere. Never `stable-alpine` (moving alias). Registry/network failure ⇒ blocker; do not invent a digest.
3. **Preserve the rollback point**: `docker tag mkobi/nginx:local $BASE`; re-inspect `$BASE` and assert the same ID (`380f11b2…`) and `NGINX_VERSION=1.27.5`. Expect 0. Tag taken by another ID ⇒ stop, the rollback is already ambiguous.
4. **Asset-confound branch**: re-run the §1 diff. **Empty** (today) ⇒ reuse `$BASE` and fingerprint its bundle now (`docker run --rm --entrypoint sha256sum mkobi/nginx:local /usr/share/nginx/html/index.html`) to compare with the candidate at step 8. **Non-empty** ⇒ keep `$BASE` for the 208 rollback *and* build a same-tree baseline before editing (`docker build -f docker/Dockerfile --target frontend-nginx -t mkobi/nginx:edge-baseline-head .`, explicit tag so `:local` survives), then scan that image too. Never compare images from different frontend trees silently.
5. **Warm the scanner cache**: if `.ai\tmp\scan\trivy-cache\db\metadata.json` is absent, copy `C:\py_dev\mkobi\.ai\tmp\scan\trivy-cache` in and re-read `NextUpdate` (expect > now). Stale/uncopyable ⇒ run **online** (drop `-Offline`) and record `mode=online`. `-AllowStaleDb` is not acceptable for the delta.
6. **Emit the source changes** exactly per §4. `git status --porcelain=v1` must list only those paths.
7. **Build the candidate**: `docker compose @CMP build nginx` (0; tags `:local`), then `docker image tag mkobi/nginx:local $CAND`. A pull/`FROM` failure leaves 1.27 intact — report it, do not hand-edit digests.
8. **Identity** → `$EV\02-identity.txt`, for `$BASE`, `$CAND`, `mkobi/nginx:local`: `docker image inspect <ref> --format '{{.Id}} {{.RepoDigests}} {{json .Config.Env}}'`, `docker run --rm --entrypoint nginx <ref> -v`, `docker run --rm --entrypoint cat <ref> /etc/alpine-release`, plus step 2's digests and step 4's `index.html` fingerprints. Assert `:local` and `$CAND` share one image ID.
9. **Host test tier**: `$env:MKOBI_EDGE_BASE_IMAGE = $PIN; uv run --no-sync pytest -q tests/test_nginx_edge_listener.py` → exit 0, **30 collected, 28 passed, 2 skipped** (the provenance pair — genuine, record it). Failure ⇒ contract broken, stop before scanning. Then `Remove-Item Env:MKOBI_EDGE_BASE_IMAGE; uv run --no-sync pytest -q tests/test_nginx_edge_listener.py -k qualified_pin` (0, 1 passed) to prove the Dockerfile-derived default works without the variable.
10. **Scan both images on one database** (the two scans share one invocation, so the delta is base-image-only): `.\Makefile.ps1 scan -Images "$BASE,$CAND" -Output "$EV\scan" -Offline -TrivyImage $TRV` → **exit 1** (`findings`; the three lockfiles are always included and are not part of the nginx delta). Exit 2 = unavailable ⇒ rerun once **online** and record which mode produced the receipt; exit 3 = usage. An exit-2 run is not a result.
11. **Delta**: throwaway `$EV\delta.py` over `$EV\scan\mkobi-nginx-edge-baseline-1-27-5.json` and `mkobi-nginx-candidate-1-30-8.json`, keyed by `(VulnerabilityID, PkgName, InstalledVersion)` — **fixed** = baseline only, **remaining** = both, **newly introduced** = candidate only → `$EV\advisory-delta.json` plus three tables.
12. **Live smoke** (composed; the harness cannot prove assets or proxying): `docker compose @CMP up -d --no-deps --force-recreate nginx` (0; creates only `mkobi-nginx-1` on `mkobi_default` — a "Found orphan containers" warning is expected, never silence it with `--remove-orphans`). Poll `docker inspect --format '{{.State.Health.Status}}' mkobi-nginx-1` until `healthy` (≤90 s). Capture `curl.exe -sS -D $EV\<n>.headers -o $EV\<n>.body -H "Host: localhost" http://127.0.0.1<path>` for: `/`; the first `/assets/*.js` path found in the served index; `/health`; `/api/v1/auth/me`; `/assets/absent-<guid>.js`. Assert: `/` 200 `text/html` with `<div id="root"` and an `/assets/` reference; the asset 200 with a non-empty body **different from the index body**; the absent path returns the index body (SPA fallback, which makes the asset assertion falsifiable); `/health` 200 `application/json`; `/api/v1/auth/me` the app's 401 JSON (not nginx HTML); exactly one `Content-Security-Policy` header equal to the test's `_EXPECTED_CSP`; `Server: nginx/1.30.8`.
13. **Rollback proof, both directions**: `docker tag $BASE mkobi/nginx:local` → recreate → assert `Server: nginx/1.27.5` and the same CSP; then `docker tag $CAND mkobi/nginx:local` → recreate → assert `Server: nginx/1.30.8`. Every command must exit 0; a recreate that still reports the old version means the tag did not move — stop and investigate before restoring. Save both transcripts.
14. **Restore the previous edge**: `docker compose @CMP rm -sf nginx` (0); `docker ps` again lists exactly the seven pre-existing containers and port 80 is free — nginx was never part of the dev stack, so nothing else moved. Recovery after a lost shell: the same `rm -sf nginx` plus `docker tag $CAND mkobi/nginx:local`.
15. **Receipts and commit** per §5/§8; Codex re-runs step 9 and checks §5.

## 3. Test additions (`tests/test_nginx_edge_listener.py`, host-only tier)

- Constants beside `_COMPOSE`: `_DOCKERFILE = _REPO_ROOT / "docker" / "Dockerfile"`, `_EDGE_STAGE = "frontend-nginx"`, `_EDGE_FROM = re.compile(r"^FROM\s+(?P<ref>\S+)\s+AS\s+frontend-nginx\s*$", re.MULTILINE)`, and the literal `_EXPECTED_EDGE_BASE = "nginx:1.30.8-alpine@sha256:8eb04fe3b385090e9aa02961f77398ad09b6bf33ab07f6669a5bb7acce22c0d3"` — the literal *is* the qualification record.
- Helper `_dockerfile_edge_base() -> str`: read `_DOCKERFILE`, return the single `_EDGE_FROM` match, raise `AssertionError` naming the match count when it is not exactly one. Parse **lazily** so a malformed Dockerfile fails the live tier and the new test, not collection of the whole file.
- New `test_edge_base_image_matches_the_qualified_pin()`: exactly one match; `@sha256:` present (still digest-pinned); `stable-alpine` absent; exact equality with `_EXPECTED_EDGE_BASE`. A revert to 1.27, a drift to `1.30.9-alpine`, a silent re-pin or a dropped digest each fail with both values in the message.
- Replace the module constant with `def _edge_base_image() -> str: return os.environ.get("MKOBI_EDGE_BASE_IMAGE") or _dockerfile_edge_base()` and use it at the single `docker run` call site, so the live tier defaults to the Dockerfile's base and can no longer "pass" on the wrong image; the override stays for operator runs.
- Command: `uv run --no-sync pytest -q tests/test_nginx_edge_listener.py` → 28 passed, 2 skipped, exit 0.

## 4. Files

| File | Edit (semantic anchor) |
| --- | --- |
| `docker/Dockerfile` | the `FROM nginx:1.27-alpine@sha256:65645c7b… AS frontend-nginx` line → the re-resolved `$PIN`; the comment above stays accurate, nothing else changes. |
| `docker/docker-compose.yml` | the `nginx:` service comment naming the resolved digest (`resolved from the registry on 2026-10-05`, `nginx:1.27-alpine`) → 1.30.8, the new index digest, the real resolution date. `image:`, `build:`, ports, mounts, healthcheck untouched. |
| `docs/10-deployment/deployment.md` | Dockerfile-targets row `frontend-nginx` → `nginx:1.30.8-alpine`; in "the client bundle ships inside the edge image", "FROM the same pinned `nginx:1.27-alpine` digest" → 1.30.8. |
| `docs/11-guides/docker.md` | Containers table `nginx` row → `nginx:1.30.8-alpine`, keeping the column convention. |
| `tests/test_nginx_edge_listener.py` | §3 only. |
| `.ai/research/236-nginx-edge-qualification/` | new receipts (§5). |

Must not change: `docker/nginx/nginx.conf.template`, `docker/nginx/entrypoint-render.sh`, `renovate.json`, `docker/docker-compose.test.yml`, `pyproject.toml`/`uv.lock`, both `package.json`/locks, `src/**`, and every historical snapshot named in the scope rule.

## 5. Evidence

`$EV` (gitignored): `00-preflight.txt`, `01-baseline-image.txt`, `02-identity.txt`, `scan\summary.{json,md}`, `scan\<target>.json` (raw, not committed), `advisory-delta.json`, `smoke-*.{headers,body}`, `delta.py`. Committed receipts (batch precedent: 207/208/209 evidence dirs) in `.ai/research/236-nginx-edge-qualification/`: `qualification.md` (identity table, upstream index + amd64 digests, `NGINX_VERSION`/`NJS_VERSION`/Alpine per image, git revision with `git_worktree_clean: false` and why, the smoke assertions with captured headers, the rollback commands actually run), `summary.json` + `summary.md` (verbatim from the scan output, so scanner identity and DB metadata stay attributable), `advisory-delta.json` (fixed / remaining / newly introduced per package).

## 6. Risks (audit F1-F13)

| # | Risk → mitigation |
| --- | --- |
| F1 | Scope smaller than the change → live-reference list in §4, snapshots excluded by the scope rule |
| F2 | Build destroys the rollback tag → step 3 retags and verifies the ID before any build |
| F3 | Harness defaults to a floating base → §3 derives the default from the Dockerfile + pinned-literal test |
| F4 | Report carries no server version → step 8 records `Config.Env`, `nginx -v`, `/etc/alpine-release` |
| F5 | Asset confound → step 4 diff gate + `index.html` fingerprints, with a defined non-empty branch |
| F6 | Scanner tag absent, DB expires `2026-12-04T13:06Z` → digest form, step 5 seeding, recorded online fallback, `-AllowStaleDb` refused |
| F7 | Tests cannot prove assets/proxying → step 12 composed smoke with a falsifiable fallback control |
| F8 | `renovate.json` rationale stale → out of scope, untouched |
| F9 | Plan 80's "todo/ untracked" is stale → §8 stages the rename by name against the tracked tree |
| F10 | Worktree behind the acceptance record → resolved: this worktree is at `592194d8` |
| F11 | New module/NJS jump reads as regression → step 11 splits fixed/remaining/newly |
| F12 | Shared-daemon leftovers → only `nginx` is created, `--remove-orphans` forbidden, step 14 restores state |
| F13 | 210's `blocked_by: []` → 210 untouched and still blocked (§9) |

## 7. Acceptance mapping

| Criterion | Satisfied by |
| --- | --- |
| Approved digest resolves to the expected official image; the candidate reports the expected nginx version | step 2 (index + amd64 digests, platforms), step 8 (`nginx -v` 1.30.8, `Config.Env`, Alpine 3.24.4) → `02-identity.txt` → `qualification.md` |
| Edge tests and a live candidate check preserve health, proxy, assets, CSP; genuine skips recorded | step 9 (30/28/2 provenance skips) and step 12 (index + hashed asset + fallback control, `/health`, `/api/v1/auth/me`, exact CSP, `healthy`, `Server: nginx/1.30.8`) |
| Reports identify versions, digests, advisory DB; addressed vs remaining findings; previous image and rollback path | step 10 (one `summary.json` with scanner, DB metadata, both identities), step 11 (`advisory-delta.json`), step 3 (`$BASE` + ID + `NGINX_VERSION`), step 13 (executed rollback) |

## 8. Commit plan (one commit, path-scoped)

```powershell
git add docker/Dockerfile docker/docker-compose.yml docs/10-deployment/deployment.md docs/11-guides/docker.md `
        tests/test_nginx_edge_listener.py .ai/research/236-nginx-edge-qualification
$snap=(Get-FileHash .ai/tasks/todo/236-qualify-maintained-nginx-edge-image.yaml -Algorithm SHA256).Hash   # 2308AC18…360F
git mv .ai/tasks/todo/236-qualify-maintained-nginx-edge-image.yaml .ai/tasks/done/236-qualify-maintained-nginx-edge_DONE.yaml
(Get-FileHash .ai/tasks/done/236-qualify-maintained-nginx-edge_DONE.yaml -Algorithm SHA256).Hash -eq $snap  # True
git diff --cached -M --summary   # rename .ai/tasks/{todo/...yaml => done/..._DONE.yaml} (100%)
```

Message: `feat(deps): qualify nginx 1.30.8 for the production edge`, body naming the index digest, the rollback tag and ID, the delta counts, the test result, and `Refs: task 236. 210 remains blocked.` Never `git add -A`; re-read `git status` before staging. The move is byte-identical (`2815` bytes) — the implementor authors no review fields; Codex adds `status: done`, `validate_gate: passed` and `codex_review` later (shape: `done/208-…_DONE.yaml`).

## 9. Unverified afterwards, and owners

Production rollout of the new edge (operator, separate action); non-amd64 index members (only amd64 built/run); a registry-promoted digest (no registry — containerd `RepoDigests` equal the image ID, so the release-identity gap stands: Tech Lead/210); MEDIUM/LOW deltas (threshold is HIGH,CRITICAL); the full backend suite (unaffected; Codex may run `test-all`); PNG/PDF download inspection in a browser (Codex-owned per the harness docstring); the Node 24 builder and the narrow nginx Renovate rule (next M04 items, gated on 236 + 210).

**210 is blocked.** No code, workflow or file for it is touched; it stays with the CI maintainer and its six missing inputs (provider, Compose runner with PostgreSQL/Redis, protected branch, immutable registry tags, mapped pilot PR, prior qualified digest set).

## 10. Decisions I could not settle from evidence

1. Offline vs online scanning is dictated by the environment, not chosen: this worktree has no Trivy cache and the tool exposes no `-CacheDir`, so §2.5 seeds it from the primary checkout; if that copy is stale the run becomes online and the receipt says so. Either way the delta comes from one run.
2. `docs/11-guides/docker.md` implies `nginx:1.27-alpine` is the service image, though it is `mkobi/nginx:<tag>`. §4 makes the minimal version edit and leaves the wording; rewriting the row is outside 236.
3. Whether the pin later gets a narrow Renovate rule is a Tech Lead decision after 236 passes and 210 can require the edge checks; nothing here depends on it.
