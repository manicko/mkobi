---
id: dependency-maintenance
domain: deployment
tags:
  - security
  - dependencies
  - deployment
related:
  - deployment
  - security-checklist
  - testing
---

## Purpose

This document is the home for repeatable dependency and release-image maintenance. It records how to reproduce a vulnerability scan, what the reports contain, and how to read the result without confusing a completed scan with an operational failure. Update proposals and CI qualification are separate sections added by later tasks; this section owns scanning only.

Related documentation:

- [Deployment](deployment.md) - release images, `IMAGE_TAG` and rollback.
- [Security checklist](security-checklist.md) - production security gates.
- [Testing](../06-backend/testing.md) - host and container test entry points.
- [Docker guide](../11-guides/docker.md) - local Compose conventions.

## Scanning

`.\Makefile.ps1 scan` runs a pinned Trivy container against the three tracked lockfiles and any caller-supplied image references. It writes machine-readable and human-readable reports, and its exit code is the product: an unavailable scan can never look clean.

### Command

```powershell
.\Makefile.ps1 scan [-Images <ref>[,<ref>...]] [-Severity HIGH,CRITICAL] [-Output <dir>]
                    [-TrivyImage <pinned-ref>] [-Offline] [-AllowStaleDb]
```

| Flag | Default | Meaning |
| --- | --- | --- |
| `-Images` | none | Comma-separated exact image references. Each is resolved with `docker image inspect` before scanning. An unresolvable reference exits `2` and names it. |
| `-Severity` | `HIGH,CRITICAL` | Comma-separated severity floor. Only findings at or above the floor affect the verdict. |
| `-Output` | `.ai/tmp/scan/<UTC-stamp>/` | Report directory. CI may choose its own artefact directory. |
| `-TrivyImage` | the pinned constant | Override for a documented future scanner bump. The effective value is echoed into `summary.json`. |
| `-Offline` | off | Adds `--skip-db-update` and requires a warm advisory-database cache. |
| `-AllowStaleDb` | off | Permits a database past `NextUpdate`; the result is recorded as `stale_allowed`, never hidden. |

The default lock targets are `uv.lock`, `package-lock.json` and `frontend/package-lock.json`. A missing lockfile is a usage error (exit `3`), never a skipped target: scanning two of three locks must not look clean.

The wrapper is `.ai/tools/run_dependency_scan.py`; the Makefile target is a thin dispatch over `uv run --no-sync python`. `scan` is deliberately not part of `check`. Wiring it into a hosted gate is a separate CI decision.

### Pinned scanner

The scanner is a container image, not a host binary, so no PATH, version manager or checksum plumbing is added:

```
ghcr.io/aquasecurity/trivy:0.77.0@sha256:6c905f47039ccead7e05e9c452b9a880e02d5a410d7eb6b70fa71fd9f7f54a36
```

The digest is the multi-platform index digest; the Docker daemon selects the platform manifest. The resolved `linux/amd64` manifest is `sha256:2549d88efbca87517ad102cbd43e741624b5ecd04cb86fa17798774f5a80844c`. The image tag is Trivy `0.77.0`. The effective reference is recorded in every `summary.json`.

The first run is network-bound: it pulls the scanner and downloads the advisory database. Offline operation requires both artefacts to be cached first.

### Exit contract

| Code | Meaning | CI reading |
| --- | --- | --- |
| `0` | Every target completed and no finding reached `-Severity`. | clean |
| `1` | Every target completed and at least one finding reached `-Severity`. | completed scan with findings, not a tool failure |
| `2` | Unavailable: scanner, database, report, image or lockfile problem. | never clean; blocks approval |
| `3` | Usage error: bad, empty or missing arguments. | programmer error |

Precedence is `2 -> 1 -> 0`. One unavailable target makes the whole run `2` even when the other targets were clean. No path reaches `0` without a parsed report and usable database metadata; an empty scanner result is not evidence of a clean scan.

### Reports

| File | Content |
| --- | --- |
| `<out>/<target>.json` | Raw Trivy JSON for one target. The raw report is authoritative for every finding. |
| `<out>/summary.json` | Scanner identity, database freshness, per-target verdicts, image identities, lockfile hashes, development-dependency evidence and the final verdict. |
| `<out>/summary.md` | The same result rendered for review: target table, identities, coverage and findings with advisory, affected version and fix availability. |

Reports default to `.ai/tmp/scan/<UTC-stamp>/`, which is already ignored by `.gitignore`. Raw reports do not enter Git. A report carries the exposure surface in its target column: the lockfile or image where the vulnerable package is installed.

### Advisory database and offline behaviour

Trivy `0.77.0` does not put the database block into the JSON report: `Metadata` is absent for filesystem scans and `Metadata.DB` is null for image scans. Freshness is therefore read from the cache file the scanner writes, `<cache>/db/metadata.json`, with keys `Version`, `UpdatedAt`, `NextUpdate` and `DownloadedAt`. `summary.json` records those values verbatim rather than assuming key names.

- `-Offline` adds `--skip-db-update`. If `<cache>/db/metadata.json` or `<cache>/db/trivy.db` is absent, the run exits `2` with `db.status: offline_unavailable` before any scanner invocation.
- A database past `NextUpdate` is `stale`. The run exits `2` unless `-AllowStaleDb` is given; with the override the status is `stale_allowed`. Findings against a stale database are never reported as clean.
- A missing or unreadable database block after an online run is `db.status: missing`, which also exits `2`.

The cache lives at `.ai/tmp/scan/trivy-cache` and is reused across runs.

### Development-dependency coverage

Development dependencies are in scope. `--include-dev-deps` is passed for every lockfile: it is a documented requirement for `uv.lock` and an explicit guarantee for the npm locks. The wrapper proves coverage from the manifest, not from the report:

- `uv.lock` -> the `[dependency-groups].dev` entries in `pyproject.toml`.
- `package-lock.json` -> `devDependencies` minus `dependencies` in the root `package.json`.
- `frontend/package-lock.json` -> the same rule in `frontend/package.json`.

For each lockfile the summary records one declared development-only package and whether it appears in the scanner's package inventory. If no candidate is detected, `dev_dependency.detected` is `false` and the gap is visible; it is not reported as coverage.

### Image identity and the release-identity gap

Each image reference is resolved with `docker image inspect` before scanning and the observed identity is recorded in `summary.json`:

- A digest-pinned reference is identified by its requested digest, for example `postgres@sha256:...` and `redis@sha256:...`.
- A project-built image (`mkobi/app:local`, `mkobi/rq-worker:local`, `mkobi/nginx:local`) records its image ID, the observed `RepoDigests` when present, the git revision the scan ran at, and whether the working tree was clean at scan time.

This host's Docker daemon uses the containerd image store (`Storage Driver: overlayfs`, `driver-type: io.containerd.snapshotter.v1`). On that store a locally built image can carry a `RepoDigests` entry identical to its image ID without ever being pushed. That digest is an observation, not a registry-promoted manifest digest: it does not by itself satisfy a release handoff based on exact qualified image digests. The summary records the daemon driver and states the gap explicitly with `identity_gap` and `release_identity_note`.

The project build path does not label images with a source revision and does not push them, so an audit trail of "which image did we scan" is only as strong as the recorded image ID plus the git revision and worktree state. Changing the promotion model is out of scope for scanning.

`mkobi/nginx:local` was built once for the adoption baseline with:

```powershell
docker compose --env-file .env -f docker/docker-compose.yml --profile production build nginx
```

Its recorded image ID was `sha256:380f11b2d33885a953c55215f14d6cb30edda2181b03718a4e459ff2fd5ef7c1`.

### Baseline findings policy

The first baseline is expected to be red. Adopting the scanner does not require clearing historical findings:

- Exit `1` means the scan completed and found issues. It is distinct from exit `2`, which means the scan could not be trusted.
- Findings are reported, not waived. Unfixed findings remain visible with `Fixed: not fixed`; fixed findings name the first fixed version.
- Clearing findings is dependency-upgrade work, outside this document's scope.

At adoption (`2026-12-03`, revision `747a374c`) the baseline scanned the three locks and five images and exited `1`. The scan ran with this task's files uncommitted, so `summary.json` records `git_worktree_clean: false`; the recorded revision is the base commit the worktree was built on. Findings per target:

| Target | Findings at `HIGH,CRITICAL` |
| --- | --- |
| `uv.lock` | 22 |
| `package-lock.json` | 8 |
| `frontend/package-lock.json` | 25 |
| `mkobi/app:local` | 436 |
| `mkobi/rq-worker:local` | 141 |
| `postgres@sha256:3725...f6650` | 165 |
| `redis@sha256:858f...b3499` | 8 |
| `mkobi/nginx:local` | 80 |

Representative findings, showing advisory, affected version and fix availability:

| Target | Severity | Advisory | Package | Installed | Fixed |
| --- | --- | --- | --- | --- | --- |
| `uv.lock` | CRITICAL | CVE-2026-102268 | `pyjwt` | 2.13.0 | 2.14.0 |
| `uv.lock` | CRITICAL | CVE-2026-63374 | `anyio` | 4.13.0 | 4.14.2 |
| `frontend/package-lock.json` | CRITICAL | CVE-2026-137199 | `cross-spawn` | 7.0.6 | 7.1.0 |
| `frontend/package-lock.json` | CRITICAL | CVE-2026-85061 | `maplibre-gl` | 4.7.1 | 6.4.1 |
| `mkobi/app:local` | CRITICAL | CVE-2023-45853 | `zlib1g` | 1.2.13.dfsg-1 | not fixed |
| `mkobi/app:local` | CRITICAL | CVE-2025-7458 | `libsqlite3-0` | 3.40.1-2+deb12u2 | not fixed |
| `redis@sha256:858f...b3499` | HIGH | CVE-2026-107891 | `musl` | 1.2.5-r11 | 1.2.5-r12 |
| `mkobi/nginx:local` | CRITICAL | CVE-2026-31789 | `libcrypto3` | 3.3.3-r0 | 3.3.7-r0 |

Counts are a point-in-time snapshot; rerun the command to refresh them. The evidence directory for this baseline is `.ai/tmp/208-evidence/`, which is not committed.

A controlled unavailable run is reproducible by clearing the cache and running `.\Makefile.ps1 scan -Offline`: it exits `2` with `verdict: unavailable` and `db.status: offline_unavailable` before any scanner invocation.

### Scope and verification

Scanning does not change dependency versions, manifests, lockfiles, application code or release images. It does not configure a CI provider, enable automerge or deploy to production.

The wrapper's contract is covered on the host by:

```powershell
uv run --no-sync pytest -q --no-cov tests/test_dependency_scan.py
```

The ten cases assert the exit code and, for scan outcomes, the `summary.json` verdict for clean, findings and unavailable paths; the final case proves the usage-error process contract. One case covers a scanner that returns success without writing a report.
