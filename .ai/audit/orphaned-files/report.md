# Orphaned / Unused Files Audit

## Metadata

- **Date:** 2026-12-19
- **Scope:** Repository working tree `C:\py_dev\mkobi` (tracked files + visible untracked artifacts; ignored local caches/artifacts inspected but treated as local-machine residue unless tracked)
- **Method (multi-signal, no deletions performed):** `git ls-files` / `git status --short`; filesystem inventory (`Get-ChildItem`); reference search with PowerShell `Select-String` across `src/`, `tests/`, `alembic/`, `docker/`, `docs/`, `.github/`, `Makefile.ps1`, `pyproject.toml`, `.ai/` (note: `rg` not installed in this shell; Select-String used instead); `git log --follow` for creation/last-modification; `git check-ignore -v` for ignore rules; targeted inspection of Docker/Makefile/CI/seed wiring. No vulture/deptry dead-code run (not confirmed installed); no runtime tracing.
- **Planning handoff:** none requested/executed. This is a findings-only report. No files deleted.

## Protected / Excluded Categories (not removal candidates)

| Category | Examples / evidence | Why excluded |
|---|---|---|
| Active source, tests, migrations | `src/**`, `tests/**` (incl. `tests/template_release_support.py`, `tests/dashboard_packages/*`), `alembic/versions/*` | Required by application/tests/migrations; references confirmed. |
| Entrypoints / runtime wiring | `src/mkobi/app.py`, `src/mkobi/main.py`, `src/mkobi/startup.py`, Docker/Makefile/CI entrypoints | Reachable/runtime-required. |
| Config / tooling / CI | `.env.example`, `pyproject.toml`, `uv.lock`, `package.json`, `package-lock.json`, `renovate.json`, `.dockerignore`, `.github/workflows/*`, `Makefile.ps1`, `alembic.ini`, `.config/wt.toml` | Required by build/test/tooling; `package.json`/`package-lock.json` are referenced by docs (`docs/06-backend/testing.md`, `docs/10-deployment/dependency-maintenance.md`) and `.ai/tools/run_dependency_scan.py`. `.config/wt.toml` is tracked and referenced by `docs/11-guides/worktree-development.md` / worktree workflow. |
| Docker/runtime infra | `docker/Dockerfile*`, `docker/docker-compose.yml`, `docker-compose.override.yml`, `docker-compose.test.yml`, `docker/init-scripts/**`, `docker/nginx/**`, `docker/resource-lifecycle.json`, `docker/secrets/*` (local, ignored) | Required by compose/build/init; secrets are local sensitive material. |
| Documentation / AI governance / audit records | `docs/**`, `AGENTS.md`, `README.md`, `.ai/context/**`, `.ai/plans/**`, `.ai/tasks/**`, `.ai/research/**`, `.ai/audit/**` (except this report path) | Intentional project records. |
| Active worktrees / VCS metadata | `.worktrees/calm-squid`, `eager-moon`, `gentle-planet`, `shiny-island`, `stellar-lagoon` (git worktrees per `git worktree list`) | Active development worktrees; not orphan files. |
| Generated/vendor caches (local) | `frontend/node_modules/`, `frontend/dist/`, `frontend/coverage/`, `.mypy_cache/`, `.ruff_cache/`, `.pytest_cache/`, `.venv/` | Tool-generated; ignored/protected. |
| Legacy-but-referenced shim | `src/mkobi/db/seeders/test_media_dash.py` + export in `src/mkobi/db/seeders/__init__.py` | Still imported by `tests/dashboard_packages/test_template_compliance.py` (`ensure_test_media_dash`); not orphaned (name is legacy but code path is referenced). |

## Table 1 — File-level Findings

Sorted by folder path (alphabetical), then file path. Untracked local artifacts are grouped where they are clearly the same class.

| Folder | File Path | Extension | Created | Last Modified | Confidence | Why Considered Unused | Evidence / Checks | Action |
|---|---|---|---|---|---|---|---|---|
| `.ai/plans/` | `.ai/plans/problems/` (empty dir) | (dir) | n/a (untracked) | 2026-10-23 (FS) | Medium | Empty directory, no tracked contents, no code/tooling reference found. | `Get-ChildItem` shows 0 items; `git ls-files -- .ai/plans/problems/*` empty; no `Select-String` refs outside incidental path matches. | Review/Delete |
| `.ai/` | `.ai/workspace/` (empty dir) | (dir) | n/a (untracked) | 2026-11-09 (FS) | Medium | Empty directory, no tracked contents, no code/tooling reference found. | 0 items; not tracked; no refs found. | Review/Delete |
| `.cache/` | `.cache/uv/` (cache tree, 6 files) | (dir) | n/a (untracked) | 2026-10-27 (FS) | High | Local uv cache; generated tool artifact, not project source. | `git check-ignore -v` matches `.gitignore:45 .cache`; no repo references required; contains uv lock/cache metadata only. | Delete/Keep local cache |
| `.worktrees/` | `.worktrees/_253-ui-marker.txt` | .txt | n/a (untracked) | 2026-12-05 (FS) | Medium | Stray marker file at worktrees root; content is `peer-marker`; not part of any registered git worktree. | Content inspected (`peer-marker`); `git worktree list` shows only named worktrees (`calm-squid`, `eager-moon`, `gentle-planet`, `shiny-island`, `stellar-lagoon`, etc.), none named `_253-ui-marker.txt`; no refs found by search. | Review/Delete |
| `backups/` | `backups/bidb-20260930_*.dump` + `*.globals.sql` (5 files, ~0.15 MB total) | .dump/.sql | n/a (untracked) | 2026-09-30..2026-10-05 (FS) | High | Local database backup dumps; stale operational leftovers, not source/config. | `git check-ignore -v` matches `.gitignore:272 backups/`; not tracked; no code refs; old timestamps. | Archive/Delete local copies |
| `build/` | `build/` (150 files, setuptools bdist/lib output) | (dir; .py etc.) | n/a (untracked) | 2026-11-08 (FS) | High | Generated packaging/build output; duplicates source under `build/lib/mkobi`. | Ignored by `.gitignore:11 build/`; contains compiled build artifacts (`build/lib/mkobi/app.py` etc.); not tracked. | Delete |
| `data/test/` | `data/test/test_data.csv.gz` | .csv.gz | 2026-06-02 (git A) | 2026-06-02 (git), 2026-12-07 (FS mtime) | Medium | Tracked large data file (20,064,821 bytes) with no code/test/docker/Makefile/CI/docs reference found. | `git ls-files` tracks it; `git log --follow` shows only initial add (2026-06-02, `tasks done`); `Select-String` for `test_data.csv.gz`/`data/test/test_data.csv.gz` across src/tests/docker/docs/.github/Makefile/pyproject/.ai found no references. Manual-use possibility cannot be disproved. | Review/Archive |
| `data/tmp_uploads/` | `data/tmp_uploads/theiss/` dataset/replay payloads (48 files, ~368.9 MB) | .csv.gz/.pdf/.zip | n/a (untracked) | 2026-10-23..2026-12-10 (FS) | Medium | Large local upload fixtures/replay dumps under ignored tmp uploads path; stale and environment-specific. | `git ls-files -- data/tmp_uploads/*` returns none; ignored by `.gitignore:249 data/tmp_uploads/*`; includes old `data_old` (35 files, 2026-10-23) and replay zip; no runtime code reference to these concrete files. May be intentionally retained locally for manual testing. | Review/Delete local copies |
| `data/` | `data/seed_test_media_dash.py` | .py | 2026-06-03 (git A) | 2026-12-18 (git) | Medium | Tracked manual-seed script with stale/misleading name and no executable references; content now seeds Demo dashboard, not `test_media_dash`. Recently modified, so not an accidental untouched leftover. | `git log --follow` shows created 2026-06-03 and last modified 2026-12-18 (`953fe150 feat(491, MD-01): enforce a trusted template release on every dashboard row`); file content imports/calls `ensure_demo_dashboard` but filename/docstring still say `test_media_dash`; no references found in `src/`, `tests/`, `docker/`, `Makefile.ps1`, `.github/`, `docs/`; only historical mentions in `.ai/plans/110-managed-template-cutover-batch-execution.md` and `.ai/research/487-template-cutover-preflight.md`. | Review (rename/replace/remove after confirming no manual workflow depends on path) |
| `dist/` | `dist/mkobi-1.0.8-py3-none-any.whl` | .whl | n/a (untracked) | 2026-11-08 (FS) | High | Built wheel artifact; generated package output. | Ignored by `.gitignore:13 dist/`; not tracked; no source reference needed. | Delete |
| `dist/` | `dist/.gitignore` | (dotfile) | n/a (untracked) | 2026-11-08 (FS) | Medium | Local-only ignore file inside ignored `dist/`; redundant with root ignore and not tracked. | File contains `*`; `git ls-files -- dist/.gitignore` empty; `git check-ignore` shows `dist/` ignored by root rule. | Review/Delete |
| `docker/alembic/` | `docker/alembic/` (empty dir) | (dir) | n/a (untracked) | 2026-10-02 (FS) | High | Empty accidental directory; no files, no compose/Dockerfile/Makefile reference. | 0 items recursive; not tracked; no `docker/alembic` refs found in `docker/docker-compose*.yml`, `docker/Dockerfile`, `Makefile.ps1`. | Delete |
| `docker/alembic.ini/` | `docker/alembic.ini/` (empty dir, name looks like file) | (dir) | n/a (untracked) | 2026-10-02 (FS) | High | Empty accidental directory with misleading name; real config is `alembic.ini` at repo root and `docker/alembic.ini` is not referenced. | Directory (not file), 0 items; no refs found in compose/Dockerfile/Makefile. | Delete |
| `docker/data/` | `docker/data/tmp_uploads/` (empty dir) | (dir) | n/a (untracked) | 2026-09-30 (FS) | High | Empty local dir under docker data; no tracked content and no reference. | 0 items; not tracked; no compose/Dockerfile refs. | Delete |
| `docker/src/` | `docker/src/` (empty dir) | (dir) | n/a (untracked) | 2026-10-02 (FS) | High | Empty accidental directory; no source mount/reference. | 0 items; not tracked; no refs found in docker compose/Dockerfile/Makefile. | Delete |
| `docker/tests/` | `docker/tests/` (empty dir) | (dir) | n/a (untracked) | 2026-10-02 (FS) | High | Empty accidental directory; no source mount/reference. | 0 items; not tracked; no refs found in docker compose/Dockerfile/Makefile. | Delete |
| `docker/` | `docker/docker-compose.acceptance.yml` | .yml | 2026-12-14 (git) | 2026-12-15 (FS), tracked | Low | No Makefile/CI/docs/src/tests reference found; could be operator/manual compose file. | Tracked (`git ls-files`); recent history (`84655212 fix(planning)...`, 2026-12-14); no `Select-String` refs in Makefile/.github/docs/src/tests. Recent + plausible manual use => low confidence. | Keep (review only if owners confirm unused) |
| `docker/` | `docker/docker-compose.b07.override.yml` | .yml | 2026-11-21 (git) | 2026-12-07 (FS), tracked | Low | No Makefile/CI/docs/src/tests reference found; name suggests benchmark/load overlay used manually. | Tracked; history includes B07/perf fixes (`56bf0cb3`, 2026-12-07); no repo refs found. Possible manual operational file. | Keep (review only with owner confirmation) |
| `docker/` | `docker/docker-compose.parity.yml` | .yml | 2026-12-07 (git) | 2026-12-07 (FS), tracked | Low | No Makefile/CI/docs/src/tests reference found; name suggests manual parity lane. | Tracked; recent history (`1639b4f94 ci: add a disposable PostgreSQL 18 parity lane` commit message exists in history, but current CI/Makefile do not reference file); no refs found by search. | Keep (review only with owner confirmation) |
| `frontend/.ai/` | `frontend/.ai/tmp/` (empty dir) | (dir) | n/a (untracked) | 2026-11-26 (FS) | High | Empty local temp dir; no tracked contents. | 0 items; untracked; no refs. | Delete |
| `frontend/src/features/dashboards/ui/managed/` | `frontend/src/features/dashboards/ui/managed/__tests__/` (empty dir) | (dir) | n/a (untracked) | 2026-11-08 (FS) | Medium | Empty `__tests__` directory with no tests/files; may have been created accidentally. | 0 items; untracked; adjacent real tests live elsewhere (`*.test.ts(x)` near components). No code reference expected for empty dir. | Review/Delete |
| `tests/` | `tests/evidence192/` (empty dir) | (dir) | n/a (untracked) | 2026-12-02 (FS) | High | Empty stale evidence directory; no tracked content. | 0 items; untracked; no refs. | Delete |
| `tests/` | `tests/evidence194/` (empty dir) | (dir) | n/a (untracked) | 2026-12-02 (FS) | High | Empty stale evidence directory; no tracked content. | 0 items; untracked; no refs. | Delete |
| `tests/` | `tests/evidence195/` (empty dir) | (dir) | n/a (untracked) | 2026-12-02 (FS) | High | Empty stale evidence directory; no tracked content. | 0 items; untracked; no refs. | Delete |
| `tests/` | `tests/evidence196/` (empty dir) | (dir) | n/a (untracked) | 2026-12-02 (FS) | High | Empty stale evidence directory; no tracked content. | 0 items; untracked; no refs. | Delete |

## Table 2 — Extension Summary

| Extension | Candidate Files | High Confidence | Medium Confidence | Low Confidence | Common Reasons |
|---|---:|---:|---:|---:|---|
| (directory) | 14 | 9 | 5 | 0 | Empty accidental dirs; generated build/cache/output trees; local upload-data tree. |
| `.csv.gz` | 2 (grouped findings: tracked fixture + local tmp uploads bulk) | 0 | 2 | 0 | Large data fixtures/dumps with no executable references; may be manual/local only. |
| `.dump/.sql` (local backups) | 5 | 5 | 0 | 0 | Stale local DB backups; ignored, not source. |
| `.py` | 1 | 0 | 1 | 0 | Stale/misnamed tracked manual script; recently touched but unreferenced by executable code paths. |
| `.txt` | 1 | 0 | 1 | 0 | Stray untracked marker file in worktrees root. |
| `.whl` | 1 | 1 | 0 | 0 | Generated package artifact. |
| `.yml` | 3 | 0 | 0 | 3 | Tracked compose overlays with no in-repo references found; likely manual/operational. |
| (dotfile) | 1 | 0 | 1 | 0 | Local redundant `.gitignore` inside ignored build output. |
| `.zip/.pdf` (within local tmp uploads) | included in tmp uploads group | 0 | 1 (grouped) | 0 | Local replay/input artifacts under ignored tmp uploads. |

## Recommended Next Step for Each High-Confidence Candidate

| Candidate | Recommendation | Notes |
|---|---|---|
| `.cache/uv/` | delete (safe local cache) | Re-creatable by uv; ignored. |
| `backups/bidb-20260930_*.dump` + `.globals.sql` | archive/delete local copies | Confirm no operational need before deleting local backups. |
| `build/` | delete | Regenerable build artifact; ignored. |
| `dist/mkobi-1.0.8-py3-none-any.whl` | delete | Regenerable package artifact. |
| `docker/alembic/` | delete | Empty stray dir. |
| `docker/alembic.ini/` (dir) | delete | Empty stray dir; name collides confusingly with real `alembic.ini` file. |
| `docker/data/tmp_uploads/` | delete | Empty stray dir. |
| `docker/src/` | delete | Empty stray dir. |
| `docker/tests/` | delete | Empty stray dir. |
| `frontend/.ai/tmp/` | delete | Empty temp dir. |
| `tests/evidence192/194/195/196/` | delete | Empty stale evidence dirs. |

## Borderline Cases Requiring Human Review

- `data/seed_test_media_dash.py` — **tracked and recently modified (2026-12-18, 953fe150)**, but filename/purpose drifted (now seeds Demo). No executable references found; only historical `.ai` plan/research mentions. Decide whether to rename to a demo-oriented script path, keep as compatibility/manual entry point, or remove.
- `data/test/test_data.csv.gz` — tracked 20 MB fixture-like file with no discoverable references. Confirm whether any manual QA/runbook depends on it before archive/removal.
- `data/tmp_uploads/theiss/**` (~369 MB, ignored) — likely local manual datasets/replays. Safe to clean locally if not needed, but confirm ownership/value (contains large historical Theiss CSV payloads).
- `.worktrees/_253-ui-marker.txt` — unknown marker (`peer-marker`) outside registered worktrees; likely leftover but confirm no local tooling expects it.
- `docker/docker-compose.acceptance.yml`, `docker/docker-compose.b07.override.yml`, `docker/docker-compose.parity.yml` — tracked, recent, no in-repo references found. They may be intentional manual/operator compose files; do not delete without owner confirmation.
- `.ai/plans/problems/`, `.ai/workspace/`, `frontend/src/features/dashboards/ui/managed/__tests__/`, `dist/.gitignore` — empty/local-only; low-risk but confirm no workflow expects their presence.

## Limitations

- No `rg` binary available; reference search used PowerShell `Select-String` (textual) plus targeted file inspection. Text search can miss dynamic/runtime path construction and can produce false negatives/positives.
- No Python dead-code analyzer (`vulture`/`deptry`) was executed; analysis is reachability-by-reference + git/history + convention based.
- Did not inspect ignored massive local dirs deeply beyond representative samples (`.cache/uv`, `build`, `data/tmp_uploads`) to avoid noisy output; `frontend/node_modules` and active `.worktrees/*` were treated as protected/operational.
- A file with no in-repo references may still be invoked manually by an operator (especially scripts/compose overlays/data fixtures). Such cases were kept at Medium/Low confidence.
- No files were deleted or moved.

## Evidence / Checks (summary)

- Inventory: `git ls-files`, `git status --short`, `Get-ChildItem` (root and targeted dirs), empty-dir scan.
- References: `Select-String` across `src/`, `tests/`, `alembic/`, `docker/`, `docs/`, `.github/`, `.ai/`, `Makefile.ps1`, `pyproject.toml`, `package.json`.
- History: `git log --follow --format="%ad %h %s" --date=short -- <path>` for candidates.
- Ignore/protection: `git check-ignore -v` for build/dist/backups/cache/data tmp uploads/.coverage/.env/docker secrets/worktrees.
- Runtime wiring checks: inspected `src/mkobi/app.py` (temp password store wiring), `src/mkobi/db/seeders/__init__.py`, `src/mkobi/db/seeders/test_media_dash.py`, `data/seed_test_media_dash.py`, Docker compose/Dockerfile/init scripts, `alembic/versions/000000000014_add_dashboard_template_release_projection.py`, `tests/dashboard_packages/test_template_compliance.py`.
