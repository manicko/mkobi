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

This document is the home for repeatable dependency and release-image maintenance. It records how to reproduce a vulnerability scan, what the reports contain, and how to read the result without confusing a completed scan with an operational failure. Update proposals are a separate section of this document; the `Scanning` section owns scanning only. Qualifying either path in CI is task 210 and belongs to the CI maintainer, not to this document.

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

Counts are a point-in-time snapshot; rerun the command to refresh them. The attribution records for this baseline are committed as `.ai/research/208-scan-baseline/summary.md` and `summary.json`.

A controlled unavailable run is reproducible by clearing the cache and running `.\Makefile.ps1 scan -Offline`: it exits `2` with `verdict: unavailable` and `db.status: offline_unavailable` before any scanner invocation.

### Scope and verification

Scanning does not change dependency versions, manifests, lockfiles, application code or release images. It does not configure a CI provider, enable automerge or deploy to production.

The wrapper's contract is covered on the host by:

```powershell
uv run --no-sync pytest -q --no-cov tests/test_dependency_scan.py
```

The ten cases assert the exit code and, for scan outcomes, the `summary.json` verdict for clean, findings and unavailable paths; the final case proves the usage-error process contract. One case covers a scanner that returns success without writing a report.

## Update proposals

Renovate proposes dependency, toolchain and image updates as pull requests for manual review. It never merges, never deploys and never receives a repository token from this configuration. The policy lives in `renovate.json` at the repository root, which is the only file this section describes.

### Toolchain version and invocation

The tool is not a project dependency: there is no Renovate entry in `package.json` and no change to either lockfile. Adding one would pull the root lock into churn for a tool that runs outside the application. The pin is the validated CLI version `45.13.1`, used literally:

```powershell
npx --yes --package renovate@45.13.1 renovate-config-validator
npx --yes --package renovate@45.13.1 renovate --platform=local --dry-run=extract
npx --yes --package renovate@45.13.1 renovate --platform=local --dry-run=lookup
```

Renovate `45.13.1` declares `engines.node` `^24.22.3 || ^26.13.1`. On host Node `24.15.0` the validator passes, while an extraction run exits `1` with `ERROR: Unsupported node environment detected. Please update your node version.` The receipts below were produced with Node `24.23.0`. A hosted runner must satisfy the declared range.

The version is a validated toolchain version, not a lockfile pin. Nothing in the repository resolves it.

### Routine window and limits

| Option | Value | Effect |
| --- | --- | --- |
| `extends` | `config:recommended` | Upstream baseline rules; every project decision below overrides it. |
| `timezone` | `UTC` | The schedule is read in UTC. |
| `schedule` | `* 6-8 * * 1` | One weekly window, Monday 06:00-08:59 UTC. No routine proposal outside it; the security path overrides this. |
| `prConcurrentLimit` | `2` | At most two open routine proposals. |
| `prHourlyLimit` | `1` | At most one routine proposal per hour. |
| `automerge` | `false` | Every proposal needs a human merge. |
| `dependencyDashboard` | `{ "enabled": true }` | Held and disabled updates stay visible instead of disappearing. Written in the object form because the validator migrates the legacy boolean form to it. |
| `labels` | `dependencies` | Routine proposals carry one label. |
| `lockFileMaintenance` | `false` | Lockfile maintenance is the largest source of unrelated churn and is not a dependency update. |
| `pinDigests` | `false` | Base images are already digest-pinned; project images are not registry-promoted (see `Scanning`), so adding digests would create churn without a promotion path. |
| `ignorePaths` | `**/.ai/**` | Archived benchmark artefacts under `.ai/` match the Dockerfile and Compose managers but are not deployable inputs; without this they produce failing lookups for a private image. |

### Age floor

`minimumReleaseAge: "3 days"` applies through a package rule scoped with `matchDatasources: [ "npm", "pypi" ]`. A release published less than three days ago is not proposed; Renovate marks the held version with a `renovate/stability-days` pending status until it passes. The floor needs a release timestamp, which npm and PyPI publish. Container images and other datasources are not covered by it.

### Security path

Vulnerability-driven updates are configured separately and are exempt from the age floor and from the routine window:

| Setting | Value | Effect |
| --- | --- | --- |
| `osvVulnerabilityAlerts` | `true` | Advisory fixes are detected from OSV for direct npm and PyPI dependencies without a platform token. |
| `vulnerabilityAlerts.enabled` | `true` | Platform alerts are accepted too. |
| `vulnerabilityAlerts.minimumReleaseAge` | `null` | A fix is not held by the three-day floor. |
| `vulnerabilityAlerts.schedule` | `["at any time"]` | A fix is not held by the weekly routine window: it is proposed on the next run, whatever the day. |
| `vulnerabilityAlerts.labels` | `dependencies`, `security` | Security proposals are identifiable in review queues. |
| `prPriority` via a package rule with `matchJsonata: ["isVulnerabilityAlert = true"]` | `10` | Security proposals are ordered ahead of routine ones. `prPriority` cannot be set inside `vulnerabilityAlerts`, so it is a package rule on the resolved vulnerability flag. |

These are resolved values, not only configured ones. In the pinned CLI's trace output for a generated branch (`LOG_LEVEL=trace npx --yes --package renovate@45.13.1 renovate --platform=local --dry-run=lookup`, entry `generateBranchConfig`), `renovate/pypi-pyjwt-vulnerability` and `renovate/npm-js-yaml-vulnerability` both resolve `isVulnerabilityAlert: true`, `minimumReleaseAge: null`, `schedule: ["at any time"]`, `labels: ["dependencies", "security"]`, `prPriority: 10` and `prConcurrentLimit: 0`, while the routine branch `renovate/axios-1.x-lockfile` resolves `minimumReleaseAge: "3 days"`, `schedule: ["* 6-8 * * 1"]` and `prConcurrentLimit: 2`. The extracted lines are committed as `.ai/research/209-renovate-policy/security-precedence.log`.

Security proposals also do not consume the routine budget. The pinned CLI counts them in a separate bucket (`VulnerabilityConcurrentPRs` instead of `PullRequests`) and reads the limit from the vulnerability configuration, whose default is `prConcurrentLimit: 0` - no cap. The two-open routine limit therefore cannot block a fix. Upstream statement: [Renovate configuration options - `vulnerabilityAlerts`](https://docs.renovatebot.com/configuration-options/#vulnerabilityalerts), "Vulnerability fixes get their own budget, they do not take a share of the repository-wide one". The bound on security work is human triage, not a queue.

Owner and path: the Tech Lead/CI maintainer role triages `security`-labelled proposals on the same working day, confirms the advisory reference and the fixed version, and merges through the ordinary review path. That role is the named owner; no individual is named here.

### Grouping

Only packages that must move together share a proposal. Everything else is proposed individually.

| Group | Members | Why they must move together |
| --- | --- | --- |
| `typescript toolchain` | `typescript`, `typescript-eslint` (minor and patch) | `typescript-eslint` declares a peer range of `typescript <6.1.0`; split proposals can produce an unsatisfiable peer range. |
| `mui runtime` | `@mui/*` | The MUI packages and MUI X peer-depend on the same `@mui/material` major. |
| everything else | - | Ungrouped, one proposal per package. |

The dry run produces these as `renovate/typescript-toolchain` and `renovate/mui-runtime`.

### Containment

Task 207 owns the runtime and toolchain compatibility decision, and its matrix is accepted (a Tech Lead decision, subject to the Codex verification gate); the evidence is `.ai/research/207-dependency-and-toolchain-compatibility.md`. The holds below remain in place for `node`, `python`, `postgres`, `redis` and `nginx`, and for the toolchain majors; the nginx **base image** was manually qualified and adopted by task 236 (evidence: `.ai/research/236-nginx-edge-qualification/qualification.md`), which means the next nginx refresh is a deliberate manual decision, not that the hold was lifted. Only a Tech Lead-approved upgrade task changes the holds, and the Tech Lead owns that decision:

| Held | Rule | Until |
| --- | --- | --- |
| `node`, `python`, `postgres`, `redis`, `nginx` image tags (`matchDatasources: [ "docker" ]`) | `enabled: false` | A Tech Lead-approved upgrade task changes the runtime decision; owner: Tech Lead. |
| Major `typescript`, `vite` and `npm` updates (`matchDatasources: [ "npm" ]`, `matchUpdateTypes: [ "major" ]`) | `enabled: false` | A Tech Lead-approved upgrade task changes the toolchain decision; owner: Tech Lead. |

Disabling is applied before the registry lookup: the lookup receipt shows `skipReason: disabled` for every held dependency, its lookup statistics contain no `docker` datasource entries because those lookups never ran, and exactly the two `typescript` major updates are removed while minor and patch updates continue through the rules above.

The uv installer pair stays a manual maintenance item. `ARG UV_VERSION` and `ARG UV_INSTALLER_SHA256` in `docker/Dockerfile` are two independent values that must change together, and the checksum is computed for the specific release: no updater here can prove both move in step, so no custom manager is configured. Bumping uv means choosing the version, obtaining its release checksum, and editing both arguments in one commit.

### Verified discovery

Validation is local only. Renovate's `local` platform reads the current directory as the repository and lists files through git, so an uncommitted `renovate.json` is invisible: without it in the index the run reports the repository as not onboarded and ignores the configuration. Place the file in the index before running these commands.

| Command | Result |
| --- | --- |
| `… renovate-config-validator` | `INFO: Validating renovate.json` and `INFO: Config validated successfully against 1 file(s)`, exit `0`. `--strict` and the explicit-filename form (reported as global config) also pass. |
| `… renovate --platform=local --dry-run=extract` | Exit `0`; 9 package files and 144 dependencies from four managers. The recorded run predates `docker/docker-compose.parity.yml`; see the note under *Discovery covers exactly the expected inputs*. |
| `… renovate --platform=local --dry-run=lookup` | Exit `0`; `Filtered out 2 disabled update(s). 49 update(s) remaining.` and `Returning 40 branch(es)`. |

Discovery covers exactly the expected inputs:

| Manager | Package files | Dependencies |
| --- | --- | --- |
| `docker-compose` | `docker/docker-compose.yml`, `docker/docker-compose.test.yml`, `docker/docker-compose.override.yml`, `docker/docker-compose.b07.override.yml`, `docker/docker-compose.parity.yml` | 4 |
| `dockerfile` | `docker/Dockerfile`, `docker/Dockerfile.frontend.dev` | 13 |
| `npm` | `package.json` with `package-lock.json`, `frontend/package.json` with `frontend/package-lock.json` | 47 |
| `pep621` | `pyproject.toml` with `uv.lock` | 80 |

`docker/docker-compose.parity.yml` is the disposable PostgreSQL 18 parity lane.
It was added after the recorded extraction run and is tracked, so the
compose manager's default file pattern matches it as a fifth package file. It
pins the **same** `postgres:18-bookworm` digest as `docker/docker-compose.yml`, so
it adds a package file but no distinct dependency; the compose dependency count
stays four. The two override files (`b07` and dev) contain no image references or
only references already present in the base/test files, which is why the unique
dependencies are attributed to those files. Re-run the extract command to refresh
the totals; the table is the current input list, not a claim that the 2026-12-03
receipt already counted the parity file.

`uv.lock` is not a separate manager: the `pep621` manager reports each dependency with `depType: uv.lock`, so the locked version is the one that moves. The npm manager logs the lockfile it pairs with each manifest, which is why the two workspaces stay separate.

Digest handling is extracted, not inferred. Every digest-pinned reference carries `currentDigest` and a `replaceString` that preserves the tag and digest form. The table starts from the extraction accepted at `55ed2709` and records the `currentDigest` for each tracked pin; it is a digest ledger, not the version-selection policy. Which image the base file and which the development override select is owned by [Deployment → Development broker](deployment.md#development-broker-redis-82) and [Development database](deployment.md#development-database-postgresql-19).

| File | Reference | `currentDigest` |
| --- | --- | --- |
| `docker/docker-compose.yml` | `postgres:18-bookworm` | `sha256:3725f4e2499eef5134592b3b4ab79a543ed7f8e533b05b5b637af926630f6650` |
| `docker/docker-compose.parity.yml` | `postgres:18-bookworm` | `sha256:3725f4e2499eef5134592b3b4ab79a543ed7f8e533b05b5b637af926630f6650` |
| `docker/docker-compose.override.yml` | `postgres:19-bookworm` | `sha256:f8b826440669ad283328d2ac8326682539eddd91867904ad5abf4ec19269d241` |
| `docker/docker-compose.test.yml` | `postgres:19-bookworm` | `sha256:f8b826440669ad283328d2ac8326682539eddd91867904ad5abf4ec19269d241` |
| `docker/docker-compose.yml` | `redis:7.4-alpine` | `sha256:858f009f9709ce576febc734aa78b8f6d624b82571f9ddb6bda4377c833b3499` |
| `docker/docker-compose.override.yml` | `redis:8.2-alpine` | `sha256:7bf99e749e708a74bdd2834487531700d2a5d60c0898bcafcdee48a5e7ad5571` |
| `docker/docker-compose.test.yml` | `redis:8.2-alpine` | `sha256:7bf99e749e708a74bdd2834487531700d2a5d60c0898bcafcdee48a5e7ad5571` |
| `docker/Dockerfile` | `node:24-alpine` | `sha256:c20202e30389495313c0525dea9595a486ff2b09dda6bdf40bf95706e2498a54` |
| `docker/Dockerfile` | `python:3.12-slim-bookworm` | `sha256:54c85f3c47607a77f32adec749d3c81d1348bf25833671f512b26a9b6d778cb3` |
| `docker/Dockerfile` | `nginx:1.30.8-alpine` | `sha256:8eb04fe3b385090e9aa02961f77398ad09b6bf33ab07f6669a5bb7acce22c0d3` |

`docker/Dockerfile.frontend.dev` pins the same `node:24-alpine` base by digest (`sha256:c20202e30389495313c0525dea9595a486ff2b09dda6bdf40bf95706e2498a54`); it is extracted with that `currentDigest` and is disabled by the same rule.

### Demonstrated proposal

One update was reproduced end to end in a disposable copy of the root workspace outside the repository. The frontend workspace and its `lockfileVersion: 2` lock were not copied, so they cannot be regenerated by this demonstration.

Root devDependency `js-yaml` moves from `4.1.1` to `4.3.2`. The branch is `renovate/npm-js-yaml-vulnerability`: this is the security path, not a version group, so it is a single ungrouped proposal. Four advisories affect `4.1.1` (`GHSA-2883-xcg3-v3hh`, `GHSA-52cp-r559-cp3m`, `GHSA-5p4m-2wfm-xmqj`, `GHSA-h67p-54hq-rp68`); the highest fixed version is `4.3.2`.

```diff
     "node_modules/js-yaml": {
-      "version": "4.1.1",
-      "resolved": "https://registry.npmjs.org/js-yaml/-/js-yaml-4.1.1.tgz",
-      "integrity": "sha512-qQKT4zQxXl8lLwBtHMWwaTcGfFOZviOJet3Oy/xmGk2gZH677CJM9EvtfdSkgWcATZhj/55JZ0rmy3myCT5lsA==",
-      "dev": true,
+      "version": "4.3.2",
+      "resolved": "https://registry.npmjs.org/js-yaml/-/js-yaml-4.3.2.tgz",
+      "integrity": "sha512-SFNOvSJ+Dgf/9An904Yx+CgSlIPCkIpao4qo51lpee25TIRejdH3rhR4EZMGoNx3/TP3O+wzWuiTFl4sqbltzA==",
+      "dev": true,
+      "funding": [
+        {
+          "type": "github",
+          "url": "https://github.com/sponsors/puzrin"
+        },
+        {
+          "type": "github",
+          "url": "https://github.com/sponsors/nodeca"
+        }
+      ],
       "license": "MIT",
       "dependencies": {
         "argparse": "^2.0.1"
```

The diff is 14 insertions and 4 deletions in `package-lock.json` only; `package.json` is byte-identical because the range `^4.1.1` already allows `4.3.2`. It was produced with `npm update js-yaml --package-lock-only --ignore-scripts`. Required checks: `npm ci --ignore-scripts` on the root workspace, which installed 38 packages and resolved `js-yaml` `4.3.2`. The repository gate does not execute the root workspace, so `.\Makefile.ps1 check` is unaffected, and the frontend lock is untouched. No tracked source imports `js-yaml`; it is declared for root-level tooling. Review path: `security`-labelled proposal, same-day triage by the Tech Lead/CI maintainer, ordinary review, merge.

Transitive closure can widen a proposal. The same workspace's `tsx` `4.21.0` -> `4.23.15` update also moves `esbuild` `0.27.7` -> `0.28.2` across its platform-specific packages and drops two helpers: 112 insertions. Reviewers should expect the dependency's own requirement change inside a lockfile proposal and not read it as unrelated churn.

### Gaps and unverified behaviour

| Item | State | Owner |
| --- | --- | --- |
| Node range for the CLI | `45.13.1` needs `^24.22.3 || ^26.13.1`; this host has `24.15.0`, so extraction exits `1` until a supported Node is used. | Tech Lead/CI maintainer, with task 207's runtime decision |
| apt packages in `docker/Dockerfile` | Nine packages are extracted with `skipReason: unspecified-version`; the Dockerfile pins no version, so no proposal is possible. Base-image and OS patching stay with task 207. | Tech Lead (207) |
| uv installer pair | No manager; manual, as described under `Containment`. | Tech Lead (manual maintenance) |
| `github` platform discovery | Needs a token; the unauthenticated GitHub API returned a rate-limit warning during the lookup run. | CI maintainer (task 210) |
| Scheduling, PR and branch creation | Not exercisable locally; the `local` platform cannot create branches or pull requests. | CI maintainer (210) |
| Token scope and branch protection | No token exists; `main` is protected by the ruleset of 2026-12-23 (pull request only, required checks, strict up-to-date); interaction with required checks is untested. | CI maintainer (210) |
| Per-proposal label and priority application | The configuration resolves correctly, but label application happens at PR creation and is not observable locally. | CI maintainer (210) |
| Age-floor exemption for a fix released inside the window | The precedence is proven from the resolved branch configuration (`minimumReleaseAge: null` on security branches), but no current advisory fix is new enough to observe the timing itself: the newest fix in the receipt is weeks old. | CI maintainer (210) |

This policy changes no dependency version, no lockfile, no image digest, no CI provider setting and no deployment. The receipts for the numbers above are committed under `.ai/research/209-renovate-policy/`: `validator.txt`, `validator-strict.txt`, `validator-repoconfig.txt`, `security-precedence.log` and `extract-receipt.md`. Raw Trivy reports (the multi-megabyte artefacts) and the large Renovate trace logs stay uncommitted by design.

## Hosted continuous integration

The pull request checks live in `.github/workflows/ci.yml`. The workflow is a repository artefact only: the maintainer publishes it and runs the hosted pilot (task 210). This section records what the workflow does, which commands were exercised locally, and which behaviour can only be confirmed on the hosted runner.

### Workflow and triggers

- **Trigger:** `pull_request` for code under test, plus `workflow_dispatch` for the maintainer's manual pilot. There is no `push` trigger and, deliberately, no workflow-wide `paths:` filter; a filtered workflow leaves a required check pending on pull requests that skip it.
- **Permissions:** one workflow-level `permissions: contents: read`. There are no write scopes, no secrets, no `GH_READ_TOKEN`, and every checkout sets `persist-credentials: false`.
- **Concurrency:** one group per workflow and pull request (or ref for a manual run); in-progress pull request runs are cancelled when a newer commit arrives.
- **Runner:** a disposable GitHub-hosted `ubuntu-24.04` x64 runner. All three jobs assume the standard runner image (`pwsh` 7.x, Docker engine and Compose plugin, Python 3.12 in the toolcache).
- **Locks:** `uv sync --frozen` and `npm ci` run against the committed `uv.lock` and `frontend/package-lock.json`; the Compose builds use the locked Dockerfile stages. Only package caches are cached (`~/.cache/uv` and the npm tarball cache); `.venv` and `frontend/node_modules` are never cached because the Makefile init stamps are content hashes.

### Runner and toolchain contract

The workflow declares the qualified toolchain in top-level `env` and asserts it in the first step after the setup actions, so a drift fails the job before any gate runs:

| Variable | Value | Asserted by |
| --- | --- | --- |
| `UV_VERSION` | `0.11.16` | `test "$(uv --version \| awk '{print $2}')" = "$UV_VERSION"` |
| `NODE_VERSION` | `24.23.0` | `test "$(node --version)" = "v$NODE_VERSION"` |
| `NPM_VERSION` | `11.21.3` | `test "$(npm --version)" = "$NPM_VERSION"` |
| `PYTHON_VERSION` | `3.12` (family, not patch) | `python3 -c "... sys.version_info[:2] ..."` |
| `UV_PYTHON` | `3.12` | keeps `uv sync` off any accidental 3.13/3.14 interpreter |
| `pwsh` | `>= 7` | `pwsh -NoProfile -Command '... PSVersion.Major -lt 7 ...'` |

`PYTHON_VERSION` pins the 3.12 family only: the runner image ships a 3.12 patch build and the repository has no `.python-version`. The authoritative product interpreter remains the pinned `python:3.12-slim-bookworm` image.

Actions are pinned to commit SHAs with a version comment:

- `actions/checkout@fbc6f3992d24b796d5a048ff273f7fcc4a7b6c09` (`v5.1.0`)
- `astral-sh/setup-uv@36300bab3f61b84e19f32b6bd26b7897f3c7e951` (`v10.4.2`; this action has **no `v10` major tag**, so the exact-version tag is required)
- `actions/setup-node@8fccf151e3ba8038c300f83b40c8fd1e94f9c5ce` (`v7.2.0`)

### Check names and required outcomes

The job `name:` values are fixed and stable:

| Job id | Job `name:` | Rendered check run |
| --- | --- | --- |
| `ci-static-and-frontend` | `ci-static-and-frontend` | `ci / ci-static-and-frontend` |
| `ci-backend-tests` | `ci-backend-tests` | `ci / ci-backend-tests` |
| `ci-config` | `ci-config` | `ci / ci-config` |
| `ci-deployable-images` | `ci-deployable-images` | `ci / ci-deployable-images` |

GitHub renders a check as `<workflow name> / <job name>`; the workflow is named `ci`. The maintainer records the exact rendered names observed in pilot 210 and applies those to the target branch after the pilot. Do not rename the workflow or the jobs casually: the rendered names are the branch-protection handles. The third job `ci-config` was added by task 234; `ci-deployable-images` implements OPS-024. The original two names must not change.

- `ci-static-and-frontend` provisions `.env` from `.env.example`, installs the locked Python environment (`uv-sync`) and frontend dependencies (`fe-install` / `npm ci`), then runs `lint`, `typecheck`, `fe-lint`, `fe-test` and `fe-build`. The frontend gates run even when an earlier gate fails (`if: always()`), so one run surfaces every broken static/frontend gate.
- `ci-backend-tests` pulls the pinned test-service images, starts the isolated test stack (`test-up`), builds the checked-out `test-migrate` and `test-app` images, runs `test-migrate` to upgrade the test database to head **before** `migration-check`, then runs an explicit `test-all` step. The `check` target deliberately omits the backend suite, so `test-all` is its own always-visible step rather than being folded into `check`.
- `ci-config` runs the two configuration lanes (`config-check --offline` and `config-check --contracts`), the rendered deployment configuration check and the guarded settings-resolution check; details are in [Configuration and contract lanes](#configuration-and-contract-lanes).
- `ci-deployable-images` builds the two Dockerfile targets the deployment actually runs (`prod` and `frontend-nginx`) from the checkout and smokes them without publishing anything. It renders the edge template through the image entrypoint and runs `nginx -t`, starts the edge image read-only and confirms it serves the SPA bundle, then starts a disposable `mkobi-image-smoke` Compose project (`db`, `redis`, `migrate`, `app`, `nginx`) from a synthetic env file with `up --wait`, proves `nginx` serves the SPA and proxies `/health`, and tears the project down with `down -v`. It is the only job that grades the deployable stages rather than the `dev`/`test`/`tools` stages.
- A failed command fails its job and therefore its check run; there is no `continue-on-error` on the gates.

### Compose stacks, image builds and teardown

- A CI clone is a normal checkout, so the Makefile reports `Isolated = false` and uses the documented project names `mkobi` (development/tools) and `mkobi-test` (test stack). The workflow passes those project names explicitly; it does not invent a CI-only project.
- `ci-static-and-frontend` provisions `.env`, runs `uv-sync` and the npm frontend gates on the host, and runs `lint`/`typecheck` in short-lived `docker compose run --rm --no-deps tools` containers on the `mkobi` project after an explicit `build tools` step. The tools containers are short-lived, but the job still ends with an `if: always()` teardown of `mkobi` (`down -v --remove-orphans`) that runs on failure.
- The test stack builds `test-app` and `test-migrate` from the checked-out tree, so the gates grade the candidate revision, not a prebuilt image.
- `ci-deployable-images` builds `prod` and `frontend-nginx` with plain `docker build` into the local daemon (`mkobi/app:local`, `mkobi/migrate:local`, `mkobi/rq-worker:local`, `mkobi/nginx:local`). Nothing is pushed, exported or logged in to a registry. It starts its disposable stack under the `mkobi-image-smoke` project name with a synthetic env file and a generated override that resets the edge's published host port, so the job cannot collide with a host listener; the stack is always torn down with `down -v --remove-orphans`.
- `migration-check` runs `alembic check`; on a non-isolated clone that does not migrate `bidb_test`, which is why the explicit `test-migrate` upgrade step precedes it. A lock refusal surfaces as a migration verdict, not a drift verdict.
- The backend job starts the Compose test stack and tears down `mkobi-test`; it ends with an `if: always()` teardown using `down -v --remove-orphans`, including on failure.

### Local evidence and hosted-pilot criteria

Local validation was performed in an isolated worktree using only its derived Compose projects and ports (the shared `mkobi`/`mkobi-test` stack was never touched). Every result below is **local**, not hosted:

| Check | Command | Result |
| --- | --- | --- |
| Workflow lint | `docker run --rm -v "$PWD:/repo" -w /repo rhysd/actionlint:1.7.12` | exit 0 (all workflows, including `ci-deployable-images` and the image-scan daily job) |
| JSON schema | `uvx check-jsonschema --schemafile https://json.schemastore.org/github-workflow.json .github/workflows/ci.yml .github/workflows/dependency-maintenance.yml` | `ok -- validation done` |
| YAML parse | `uv run --no-sync python -c "import yaml,sys; ..."` | exit 0 |
| Test Compose model | `docker compose -f docker/docker-compose.test.yml config --quiet` | exit 0 |
| Dev Compose model | `docker compose -f docker/docker-compose.yml -f docker/docker-compose.override.yml --env-file .env config --quiet` | exit 0 |
| `uv-sync` | `pwsh -NoProfile -File ./Makefile.ps1 uv-sync` | exit 0 |
| `fe-install` | `pwsh -NoProfile -File ./Makefile.ps1 fe-install` | exit 0 |
| `lint` | `pwsh -NoProfile -File ./Makefile.ps1 lint` | exit 0 |
| `typecheck` | `pwsh -NoProfile -File ./Makefile.ps1 typecheck` | exit 0 |
| `fe-lint` | `pwsh -NoProfile -File ./Makefile.ps1 fe-lint` | exit 0 |
| `fe-test` | `pwsh -NoProfile -File ./Makefile.ps1 fe-test` | exit 0 |
| `fe-build` | `pwsh -NoProfile -File ./Makefile.ps1 fe-build` | exit 0 |
| `migration-check` (after explicit `test-migrate`) | `docker compose ... run --rm test-migrate` then `pwsh -NoProfile -File ./Makefile.ps1 migration-check` | exit 0; no new upgrade operations |
| `test-all` | `pwsh -NoProfile -File ./Makefile.ps1 test-all` | 3844 passed, 89 skipped, 1 deselected in 23:29 (local container) |
| Teardown | `docker compose ... down -v --remove-orphans` | exit 0 |

The deployable-image lane was exercised locally on the same worktree; the receipt is under [Deployable image build and smoke](#deployable-image-build-and-smoke).

Hosted-only behaviour that the local evidence cannot prove, and which the maintainer should expect on the first pilot:

- Linux path, bind-mount and file-ownership semantics of `Makefile.ps1` (containers run as a non-root user; writable paths are redirected to `/tmp`).
- `setup-uv` and `setup-node` cache restore and the exact Node `24.23.0` download (the runner toolcache carries `24.22.3`).
- Action tag/SHA resolution against GitHub and check-run name rendering in branch protection.
- `up -d --wait` timing versus pulling `postgres:19-bookworm` and `redis:8.2-alpine` on a cold runner, and the deployable stack's own cold pull of `postgres:18-bookworm` and `redis:7.4-alpine`.
- Full backend-suite duration and coverage on a cold, serial runner. The local run took 23:29 inside `test-app`; the job allows 60 minutes and the coverage floor is never lowered.
- Wall-clock cost of building `prod` and `frontend-nginx` on a cold hosted runner; the job allows 35 minutes.

**Hosted passing pilot (210):** open a pull request that changes only a trivial, non-lock file. All four checks (`ci / ci-static-and-frontend`, `ci / ci-backend-tests`, `ci / ci-config` and `ci / ci-deployable-images`) must appear and turn green, the teardown steps must run, and the maintainer records the exact rendered check names. Record the backend suite duration as a finding.

**Hosted deliberate-failing pilot (210):** on a scratch branch, introduce one deliberate failure in the static/frontend lane (for example a lint violation) and, separately, one in the backend lane (for example a failing test or a temporary drift), and confirm the corresponding check turns red while the teardown step still runs. A cancelled or never-started check is not a failure; the red check must be observed. Revert the scratch commits after the pilot. The failure modes of `ci-config` and `ci-deployable-images` have their own pilots [below](#configuration-and-contract-lanes) and [here](#deployable-image-build-and-smoke).

### Configuration and contract lanes

The third job, `ci-config`, makes the configuration and contract checks visible required outcomes. It runs on the same disposable `ubuntu-24.04` runner with the same `contents: read` workflow permission, unpersisted checkout credentials, toolchain assertion and no path filter as the other jobs. Its rendered check is `ci / ci-config`.

- **Prerequisites.** The job provisions `.env` and installs the locked Python environment (`uv-sync`); the contracts lane additionally needs the locked frontend dependencies (`fe-install` / `npm ci`) and a candidate `test-app` image built explicitly under `mkobi-test` from the checkout. Without `frontend/node_modules` the contracts lane reports `contracts.typescript-projection` unavailable and exits `2`; it is never clean.
- **Two mutually exclusive `config_check.py` lanes.** `config-check --offline` and `config-check --contracts` are separate steps because the tool rejects combining them; "two lanes" refers only to these two, while the rendered deployment check and the guarded settings check are separate `verify_deployment_config.py` steps. The offline lane runs first on the host; the contracts lane, the rendered check and the guarded check all run with `if: always()` so their outcome is reported even when an earlier step failed. There is no `continue-on-error` and no `|| true` on any lane.
- **Exit contract.** `0` clean, `1` drift, `2` unavailable, `3` usage, with precedence `2 → 1 → 0`. Any non-zero exit fails the step and therefore `ci / ci-config`; a missing engine, missing image or missing frontend dependencies surfaces as exit `2`, never as a green step.
- **Rendered deployment configuration.** `verify_deployment_config.py rendered` renders the base, base+dev and base+production Compose forms with synthetic inputs and writes its sanitized report under the runner's temporary directory; it runs `docker compose config` only and starts no containers.
- **Guarded settings resolution.** `verify_deployment_config.py guarded` runs in the built `test-app` image, where libmagic (a hard application import) is present. It constructs the real `Settings` object and the application factory for production and staging in clean subprocesses with synthetic credentials, explicit origins and temporary upload directories; positive cases must be accepted, intentional negative cases must be refused, and the report records only decisions. Missing the dependency is exit `2`, never a pass.
- **Teardown.** The job always tears down the `mkobi-test` project it used (`down -v --remove-orphans || true`). The `mkobi-config-verify` project name used by the rendered check creates no resources, so no extra teardown is needed.

**Hosted pilot for this check (210).** Publish both 248 and 234, open a pull request, and confirm `ci / ci-config` appears and turns green. On a scratch branch, demonstrate the failure modes: a guarded projection change makes the offline lane exit `1`; removing `frontend/node_modules` (or the candidate image) makes the contracts lane report `typescript-projection` unavailable and exit `2`. Either red step fails `ci / ci-config`, and the teardown still runs. Revert the scratch commits after the pilot. The maintainer owns publication and dispatch.

### Deployable image build and smoke

`ci-deployable-images` closes OPS-024: before it existed, no job built the two Dockerfile targets the deployment runs (`prod`, `frontend-nginx`), so the deployment image was never the artefact under test. Its rendered check is `ci / ci-deployable-images`.

- **Build only, never publish.** Both targets are built with plain `docker build` from the checkout into the local daemon (`mkobi/app:local`, `mkobi/nginx:local`; the prod image is also tagged `mkobi/migrate:local` and `mkobi/rq-worker:local` so the Compose project can start it). There is no registry login, no `docker push`, no image export, and `persist-credentials: false` on the checkout.
- **Edge configuration.** The job renders `docker/nginx/nginx.conf.template` through the image's own entrypoint (`/etc/nginx/entrypoint-render.sh`) with the compose mounts, the read-only root filesystem and the same tmpfs paths, then runs `nginx -t -c /tmp/nginx.conf`. It also asserts `/usr/share/nginx/html/index.html` exists, so an empty SPA bundle fails the smoke instead of shipping.
- **Read-only startup.** The edge image is started detached under the same renders/mounts and read-only posture; the job polls `wget http://127.0.0.1/` for 30 seconds and asserts the served document carries the SPA root element. The container is removed afterwards.
- **Disposable production stack.** A synthetic env file supplies strong, unique throwaway credentials (`DATABASE__PASSWORD`, `MKOBI_APP_PASSWORD`, `JWT__SECRET_KEY`, `ADMIN_PASSWORD`) and a non-placeholder CORS origin, so the production guard set resolves. A generated override resets the edge's published host port (`ports: !reset []`) because the smoke execs into the container and must not depend on a free host listener. The job runs `docker compose --profile production up --detach --wait --wait-timeout 300 --no-build db redis migrate app nginx` under the `mkobi-image-smoke` project, then asserts the edge serves the SPA and proxies `/health` to the application. `--no-build` means the Compose run grades the images built above, not a fresh build.
- **Bounded and leak-free.** The job has a 35-minute timeout; the stack is torn down with `down -v --remove-orphans` inside the smoke step and again in an `if: always()` teardown step that only runs when the generated env and override files exist.

Local evidence (this worktree, Docker daemon available; the build used a `verify` tag so no existing `:local` artefact was overwritten):

| Check | Result |
| --- | --- |
| `docker build --target prod` | exit 0; `frontend-builder`, `prod-base` and `uv sync` layers built |
| `docker build --target frontend-nginx` | exit 0; reused the `frontend-builder` cache from the prod build |
| Render through `/etc/nginx/entrypoint-render.sh`, then `nginx -t -c /tmp/nginx.conf` (read-only, compose tmpfs) | `syntax is ok`, `test is successful`, exit 0; `index.html` present |
| Read-only detached edge | HTTP answered on the first poll; document contains `<div id="root">` |
| Disposable `up --detach --wait --wait-timeout 300 --no-build db redis migrate app nginx` | exit 0; `migrate` `Exited (0)`, `db`/`redis`/`app`/`nginx` healthy |
| Edge SPA + `/health` via `compose exec -T nginx wget` | exit 0; `{"status":"healthy","database":"connected"}` |
| `run_dependency_scan.py --images mkobi/app:verify,mkobi/nginx:verify` | exit 1 (findings, report-only); both image rows present in `summary.json` |
| `run_dependency_scan.py --images mkobi/does-not-exist:verify --offline` | exit 2; an unbuilt image is `unavailable`, never clean |
| Teardown | `down -v --remove-orphans`, exit 0; project networks and volumes removed |

The developer host already routes `172.30.0.0/24`, so the local stack run overrode `EDGE_SUBNET` and `NGINX_EDGE_IP` in its synthetic env file. The workflow uses the compose defaults (`172.30.0.0/24`, `172.30.0.10`), which a fresh hosted runner allocates freely; a runner that already routes that subnet fails `up --wait` visibly instead of passing.

**Hosted pilot for this check (210).** Publish the workflow, open a pull request and confirm `ci / ci-deployable-images` appears and turns green. On a scratch branch, break the edge (for example change `client_max_body_size ${NGINX_CLIENT_MAX_BODY_SIZE};` to a token that fails `nginx -t`) and confirm the check turns red while the teardown step still runs. Revert the scratch commit after the pilot.

### Read-only dependency maintenance

`.github/workflows/dependency-maintenance.yml` is a separate, advisory workflow. It reuses the pinned scanner `.ai/tools/run_dependency_scan.py` (Trivy `ghcr.io/aquasecurity/trivy:0.77.0`) and the `renovate.json` policy; it never edits `ci.yml`, never creates pull requests and never mutates the repository. The workflow is a repository artefact: the maintainer publishes it and enables the hosted schedules.

#### Advisory status and the required-check trap

The workflow is deliberately **not** a required branch-protection check. Its `pull_request` trigger is filtered to the three lockfiles, the Python and npm manifests, `renovate.json`, the scanner and the workflow itself. A path-filtered workflow does not start on pull requests that skip those paths, so a required check would remain `Expected` forever and block the merge. If the maintainer ever wants it required, the `paths:` filter must be removed so the comparison runs on every pull request; until then, a red `dependency-maintenance / candidate-vs-base` is advisory and does not block.

The workflow is read-only by construction:

- one workflow-level `permissions: contents: read`;
- `persist-credentials: false` on every checkout;
- no `secrets.*`, no `GH_READ_TOKEN`, no `RENOVATE_TOKEN`, no `GITHUB_TOKEN` in any `env:`;
- no `gh` CLI, no pull-request or issue mutation, no `docker push`, no `pull_request_target`;
- Renovate runs with `--platform=local --dry-run=lookup` against a read-only mount, which cannot call a platform API or create a branch.

#### Jobs and check names

| Job id | Job `name:` | Rendered check | Runs when |
| --- | --- | --- | --- |
| `candidate-vs-base` | `candidate-vs-base` | `dependency-maintenance / candidate-vs-base` | `pull_request` on a filtered path |
| `daily-scan` | `daily-scan` | `dependency-maintenance / daily-scan` | daily cron (`17 3 * * *`) and `workflow_dispatch` |
| `renovate-report` | `renovate-report` | `dependency-maintenance / renovate-report` | weekly cron (`23 6 * * 1`) and `workflow_dispatch` |

The workflow is named `dependency-maintenance`, so GitHub renders each check as `<workflow name> / <job name>`.

#### Candidate-versus-base comparison

`candidate-vs-base` makes two read-only shallow checkouts: the candidate is the pull request merge ref under `candidate/`, and the base is `github.event.pull_request.base.sha` under `base/`. The scanner derives its repository root from its own location, so each tree is scanned by its own copy of the script.

1. The candidate scan runs online into `$RUNNER_TEMP/candidate-scan` and downloads the advisory database once.
2. The candidate Trivy cache (`candidate/.ai/tmp/scan/trivy-cache`) is copied into the base tree (`base/.ai/tmp/scan/trivy-cache`), so both scans grade against the **same** advisory database.
3. The base scan runs with `--offline` into `$RUNNER_TEMP/base-scan`; a broken cache copy yields verdict `unavailable` and exit `2`, never a clean comparison.
4. An inline Python step loads both `summary.json` files, keys findings by `(target, vulnerability_id, package, installed_version)`, and computes candidate-minus-base.

Exit handling follows the scanner contract (`0` clean, `1` findings, `2` unavailable, `3` usage). The job fails on exit `2` or `3` from either scan, and fails when the candidate introduces at least one finding the base does not have. Findings already present in the base are accepted baseline findings and pass. Both summaries are uploaded as `dependency-scan-pr-<number>` with `if: always()` and `if-no-files-found: error`.

#### Daily scan

`daily-scan` builds the two deployable image targets from the checkout (`docker build --target prod` and `--target frontend-nginx`) into the local daemon, then scans the three lockfiles plus those exact local references:

```
--images mkobi/app:local,mkobi/nginx:local
```

The build precedes the scan, so a build failure fails the job before any scanner runs, and the scanner resolves each reference with `docker image inspect`; an unbuilt or missing image is exit `2` and fails the job. Both references and the observed image IDs are written to the run summary, and the report's image rows name the same references. The scan is report-only for findings: exit `0` (clean) and exit `1` (completed with findings) pass, with a `::warning::` annotation naming the per-target counts. Exit `2` (scanner, database, report or image unavailable) and exit `3` (usage) fail the job, because an unavailable scan is never a clean result. The summary is uploaded as `dependency-scan-daily-<run-id>` with `if: always()` and `if-no-files-found: error`.

#### Weekly Renovate report

`renovate-report` runs in the digest-pinned official image `renovate/renovate:45.13.1@sha256:5a2c3aa9…` because the runner's Node toolchain is below Renovate `45.13.1`'s `^24.22.3` floor. The image already contains the pinned release, so the weekly run is not gated on an npm download, and the digest fixes the bytes that produce the report.

The run is read-only by construction:

- `RENOVATE_PLATFORM=local` never calls a platform API and cannot open a pull request or create a branch;
- `RENOVATE_DRY_RUN=lookup` resolves every extracted dependency's available versions without writing a branch;
- the checkout is mounted at `/repo` with the `:ro` flag, so the lookup cannot modify the working tree;
- no token, endpoint or credential is supplied; the writable locations are the runner's temporary report directory (mounted at `/out`) and the container's own `HOME=/tmp` and `RENOVATE_CACHE_DIR=/tmp/renovate-cache`.

Renovate writes a structured report (`RENOVATE_REPORT_TYPE=file`, `RENOVATE_REPORT_PATH=/out/renovate-report.json`) whose dependency records carry `currentValue`, `currentVersion`, `updates[]` and `warnings[]`. The job asserts that the file exists and is non-empty before classifying it, because a failed report write only logs a warning and still exits `0`.

`.ai/tools/renovate_report.py` turns that report into one verdict under the scanner's exit contract:

| Exit | Verdict | Meaning |
| --- | --- | --- |
| `0` | `zero_updates` | every dependency was looked up and none has an update |
| `1` | `candidates` | every dependency was looked up and at least one actionable candidate exists |
| `2` | `report_missing`, `config_error`, `not_extracted`, `lookup_skipped`, `unavailable` | the report is missing or unparseable, Renovate reported a config problem, nothing was extracted, a dependency carries no `updates` key (an extract-mode artifact), or a lookup failed |
| `3` | — | usage error |

This classification is what separates an unavailable lookup from a zero-update week: Renovate exits `0` for a resolved candidate, for zero updates and for a failed lookup alike, and an extract-mode report lists packages without any `updates` key at all. A report that contains candidates *and* a failed lookup prints the candidates and still exits `2`, because a partially failed lookup is never clean.

Exit `0` and exit `1` pass — the proposal report is advisory — with a `::warning::` annotation for candidates. Exit `1` is accepted only when the verdict artifact records `candidates`, so a classifier that crashes before writing its verdict cannot pass as an advisory run. Exit `2` and exit `3` fail the job with `::error::`. The run summary names the state and lists the actionable candidates in a table: dependency, current version, candidate version, update type, and manager with package file. Every failed lookup is listed under it.

The raw log is redirected to a file and sanitized with `sed` (URL userinfo and `token`/`password`/`secret`/`authorization` values are redacted). The sanitized log, the structured report, the classified summary and the verdict JSON are uploaded as `renovate-report-<run-id>` (`if: always()`, `if-no-files-found: error`).

#### Schedules, ownership and hosted receipts

The cron expressions are UTC, and GitHub runs scheduled workflows only from the default branch. Scheduled workflows are disabled after 60 days without repository activity, and GitHub may delay them under load. `workflow_dispatch` is the maintainer's manual path and runs both scheduled jobs.

- **Ownership:** the repository maintainer publishes the workflow and enables the schedules. The Tech Lead/CI maintainer owns the advisory outcomes and the Renovate policy; task 210 owns the hosted pilot.
- **Local versus hosted evidence:** the commands below were exercised locally. Schedule firing, fork pull-request `base.sha` checkout, artifact quotas and `$GITHUB_STEP_SUMMARY` rendering can only be confirmed on the hosted runner.

Local receipts (this worktree, no shared stack):

| Check | Command | Result |
| --- | --- | --- |
| Cold-cache unavailable | `pwsh -NoProfile -File ./Makefile.ps1 scan --output .ai/tmp/scan/cold --offline` with `.ai/tmp/scan/trivy-cache` moved aside | exit `2`, verdict `unavailable`, `db.status = offline_unavailable` |
| Attributable baseline | `pwsh -NoProfile -File ./Makefile.ps1 scan --output .ai/tmp/scan/baseline` | exit `1`, verdict `findings`, `db.status = fresh`; `uv.lock` 22, `package-lock.json` 8, `frontend/package-lock.json` 30 findings |
| Comparison logic | embedded comparison against two synthetic `summary.json` fixtures | base-only finding exit `0`; introduced finding exit `1`; either side unavailable exit `2` |
| Renovate lookup, candidate | `docker run --rm --user "$(id -u):$(id -g)" -e HOME=/tmp -e RENOVATE_PLATFORM=local -e RENOVATE_DRY_RUN=lookup -e RENOVATE_REPORT_TYPE=file -e RENOVATE_REPORT_PATH=/out/renovate-report.json -v "$PWD:/repo:ro" -v "$out:/out" -w /repo renovate/renovate:45.13.1@sha256:5a2c3aa9…` on a bounded `npm` fixture pinned to `lodash 4.17.20` | Renovate exit `0`; `.ai/tools/renovate_report.py` exit `1`, verdict `candidates`: `lodash 4.17.20 → 4.18.1` (`minor`, `npm`/`package.json`) |
| Renovate lookup, zero updates | the same command with the fixture pinned to `lodash 4.18.1` | Renovate exit `0`; classifier exit `0`, verdict `zero_updates` |
| Renovate lookup, unavailable | the same command with the fixture dependency `definitely-not-a-real-package-mkobi-xyz@1.0.0` | Renovate exit `0`; classifier exit `2`, verdict `unavailable`, `1 lookup(s) failed` naming the `Failed to look up …` message |
| Workflow lint | `docker run --rm -v "${PWD}:/repo" -w /repo rhysd/actionlint:1.7.12` | exit `0` |
| JSON schema | `uvx check-jsonschema --schemafile https://json.schemastore.org/github-workflow.json .github/workflows/dependency-maintenance.yml` | `ok -- validation done` |
| YAML parse | `uv run --no-sync python -c "import yaml; yaml.safe_load(open('.github/workflows/dependency-maintenance.yml'))"` | exit `0` |

Those lookup receipts ran against a bounded single-dependency fixture in a disposable directory, so their file and dependency counts are not a CI expectation; the fixture stayed clean because the mount is `:ro`. The third receipt is the point of the classifier: Renovate itself exited `0` for a failed lookup, and only the report distinguishes it from the clean week in the second receipt. Hosted-only behaviour remains: schedule firing, disabled-after-60-days status, fork base checkout, artifact retention quotas and step-summary rendering.

Hosted receipt commands for the maintainer (run outside the workflow; the workflow itself never uses `gh`):

```bash
gh workflow run dependency-maintenance.yml --ref main
gh run list --workflow dependency-maintenance.yml --limit 10
gh run watch <run-id>
gh run view <run-id> --log
gh run download <run-id> --name dependency-scan-daily-<run-id>
```

A pull request that changes only `uv.lock`, `package-lock.json` or `frontend/package-lock.json` produces `dependency-maintenance / candidate-vs-base`; `gh run download <run-id> --name dependency-scan-pr-<number>` retrieves both summaries. A manual dispatch produces both `dependency-maintenance / daily-scan` and `dependency-maintenance / renovate-report`.

#### Image coverage

Image coverage no longer depends on an approved digest set or registry read access: the workflow builds the images it scans from the same checkout. `daily-scan` runs two `docker build` steps (`prod` and `frontend-nginx`) and passes the resulting local references to the scanner:

| Target | Local reference | Built from |
| --- | --- | --- |
| `prod` | `mkobi/app:local` | `docker/Dockerfile` stage `prod` |
| `frontend-nginx` | `mkobi/nginx:local` | `docker/Dockerfile` stage `frontend-nginx` |

The build happens in the same job before the scan, so an image row in `summary.json` always describes bytes this run produced; the summary records each image ID, the observed `RepoDigests` when present, the git revision and the worktree state. The two references and their image IDs are also written to the run summary by a dedicated step.

Where the reports live:

- `$RUNNER_TEMP/daily-scan/summary.json` and `summary.md` are uploaded as the `dependency-scan-daily-<run-id>` artefact (`if: always()`, retention 14 days). The scan runs every day at `17 3 * * *` and on `workflow_dispatch`.
- Raw per-target Trivy JSON stays in the runner's temporary report directory and does not enter Git, matching the host behaviour described under [Reports](#reports).

`candidate-vs-base` on pull requests still compares the three lockfiles only. Building and scanning two images per pull request would double the advisory noise for a change the candidate-versus-base diff cannot attribute cleanly; the daily and dispatched run is the image-coverage path. There is no image-coverage gap left in the schedule; the residual limitation is that a locally built image is not registry-promoted, which is stated under [Image identity and the release-identity gap](#image-identity-and-the-release-identity-gap).
