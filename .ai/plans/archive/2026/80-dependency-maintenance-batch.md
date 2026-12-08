# Batch 207–210 — dependency audit, scanning, update proposals, CI

Living execution plan for tasks 207–210. Evidence base: `.ai/tmp/audit-207-210.md` (signed Auditor report,
`be7bb111`); context: `.ai/plans/codex/78-dependency-upgrade-roadmap.md` (M02/M03). "§n" = a section of the
audit, not repeated evidence. Plan number 80 verified free (`.ai/plans/` holds 38–64, 77; `codex/` 23–79).
Note: HEAD advanced from `be7bb111` to `01829821` while this plan was written (a concurrent commit of the
files the audit saw dirty); every implementor must re-read `git status` and `git rev-parse --short HEAD`
before staging, and record the revision it actually built and scanned.

## 1. Batch at a glance

| Task | Wave | Status | Declared deps | Real deps added here | Exit gate |
| --- | --- | --- | --- | --- | --- |
| 207 research | W1 (∥ 208) | **done** — `def36818` (deliverable + 37 evidence files); three review fixes rounds applied | none | none | Codex review of `.ai/research/207-…md` |
| 208 scan command | W1 | **done** — `45b4f314` + refactor `b894c5c9`; move verified; `check` green | none | Docker daemon (present, §3.2); nginx built | baseline (exit 1) + negative run (exit 2) + `check` |
| 209 Renovate config | W2 | **done** — `ae8a0979`, security-path fix `55ed2709`; move verified | none | registry network (§3.4); doc section after 208's file exists (D7) | validator + extraction receipts |
| 210 CI wiring | W3 | **blocked on hosted inputs** | 208, 209 accepted | approved runner, branch, pilot PR and registry (§5) | hosted pilot and release verification |

Validation note (2026-12-03): `.ai/tmp/207-evidence/validator-review.md` confirms the three research slices and
refutes two premises this plan and the audit inherited — project images carry `RepoDigests` here (see D1
correction above), and the frontend lock flips v2→v3 only on full re-resolution, not on any regeneration
(audit §4.6 is overbroad; corrected in the 207 deliverable). It also narrows the Polars string→date break to
the legacy loader and its unit test, because the worker builds `LoaderConfig` without `column_types` and parses
dates via `str.strptime`.

W1 tasks may run concurrently, but 207's probes, 208's image builds and any gate run share one Docker daemon
and serialise (§4.13, 78:71): 208 owns the slot, 207 schedules around it. Batch prohibitions: no dependency
upgrade, no lockfile/manifest version change, no CI provider setup, no automerge, no production deployment.

## 2. Task 207 — research round

**D5 · Execution and evidence standard.** Three read-only subagent reviews in parallel (Python/native;
JavaScript/TypeScript; runtimes/containers), each producing a partial matrix. Every probe runs in a
disposable `git worktree`: `npm run build` writes `frontend/dist` and the ingestion probe needs owned
ports/project names (§3.9). Mandatory probes — record revision, exact versions, command, result:

| ID | Probe | Note |
| --- | --- | --- |
| P1 | current-vs-latest registry comparison for **all 82** direct deps across the three manifests | PyPI/npm/Docker Hub/GHCR + EOL lines (78:26–30) |
| P2 | stock Node 24.15.0 + bundled npm 11.12.1: `npm ci` (root + frontend), build, lint, focused vitest | the baseline; record whether the v2 frontend lock rewrites to v3 (§4.6) |
| P3 | npm version inside the **digest-pinned** `node:20-alpine` | closes 78:13 via `docker run --rm <pinned> npm --version` (§4.1) |
| P4 | TypeScript 7.0.2 in isolation in the scratch tree, against `typescript-eslint` <6.1 peer and the missing JS compiler API | dual-compiler arrangement only if checks stay simple |
| P5 | Polars 2.2 vs stock 1.41.2 through existing ingestion checks + at most one baseline/candidate pair on `_18`/`_19` | needs the serial slot; skip-with-reason otherwise |

Skipped, reason recorded verbatim: Node 26.14 / npm 12.2.3 — no version manager on this host
(`nvm`/`fnm`/`volta` absent, §3.4), the runtime must be downloaded; P5's second pair — one serial slot plus
the foreign `qdrant` container on the same daemon (§4.13). A skipped probe's result is never reported. Trap:
`npm view polars` returns `0.0.1` (name-squat); PyPI is the only valid source (§3.8). Evidence:
`.ai/tmp/207-evidence/` (gitignored, `.gitignore:259`) → deliverable
`.ai/research/207-dependency-and-toolchain-compatibility.md` (**tracked**, the only committed file).

## 3. Task 208 — repeatable dependency and image scan

**D1 · Placement and shape.** New wrapper `.ai/tools/run_dependency_scan.py` (Python) behind a new
`Makefile.ps1` target `scan` forwarding `$Rest` like `Invoke-ApiInventory` (`Makefile.ps1:360-376`). The only
precedent is "one tracked file under `.ai/tools` + a Makefile.ps1 target" (§3.6), and Python is the only
runtime with an existing host-runnable test harness — D3 is a hard acceptance requirement, so a
PowerShell-only wrapper would leave the product (exit semantics) untested. PowerShell stays the thin
dispatch layer; no new `scripts/` dir, no `.gitignore` change (`.ai/tmp/*` already covers reports).

```
.\Makefile.ps1 scan [-Images <ref>[,<ref>...]] [-Severity HIGH,CRITICAL] [-Output <dir>]
                    [-TrivyImage <pinned-ref>] [-Offline] [-AllowStaleDb]
```

- Default targets: the three locks — `uv.lock`, `package-lock.json`, `frontend/package-lock.json`. A missing
  lockfile is a usage error, never a skipped target.
- Images are caller-supplied exact refs, each resolved to an immutable identity first (`docker image inspect`
  → `.Id`, `.RepoDigests`) and recorded; an unresolvable ref exits 2 naming it. Digests work for the untagged
  local `postgres`/`redis` (`postgres@sha256:…` via `RepoDigests`). CORRECTED 2026-12-03 after validation:
  project-built images DO carry `RepoDigests` on this daemon (containerd image store; the digest equals the
  image ID without any push), so the wrapper records the observed value verbatim plus the image ID, git
  revision and worktree state, and states in `identity_gap` why that is not a registry-promoted digest
  (§3.2, §4.3, §4.12; validator F1).
- One `trivy fs <lockfile>` per lock, `--include-dev-deps` for `uv.lock` (§3.3: documented requirement, not
  inference). For npm locks, confirm dev entries appear and assert one known dev-only package per lock from
  `devDependencies` ∩ lock (record the name in the doc); if unsatisfiable, report the gap.
- Reports: `<out>/<target>.json` (raw Trivy JSON), `<out>/summary.json` (scanner version, DB freshness,
  per-target verdict, identities, lock hashes, final verdict), `<out>/summary.md`. Default
  `<out>` = `.ai/tmp/scan/<UTC-stamp>/`; `-Output` lets CI choose an artefact dir.
- Exit codes — the product of this task:

| Code | Meaning | CI reading |
| --- | --- | --- |
| 0 | all targets completed, no findings ≥ `-Severity` | clean |
| 1 | all targets completed, findings ≥ severity | completed scan with findings (not a tool failure) |
| 2 | **unavailable**: docker/trivy image unavailable, DB missing or stale, scan process failed, report missing/unparseable, image or lockfile unresolvable | never clean; blocks approval |
| 3 | usage error (bad/empty arguments) | programmer error |

  Precedence 2 → 1 → 0: one unavailable target makes the run `2` even if others were clean. No path reaches
  `0` without a parsed report carrying DB metadata and a completed per-target status.

**D2 · Trivy pinning and offline behaviour.** Pin a container image, not a downloaded binary: the daemon
already resolves pinned references (§3.2), so no host install, PATH or checksum plumbing is added. One named
constant in the wrapper (rule 19: internal technical constant, one authority):
`ghcr.io/aquasecurity/trivy:0.77.0@sha256:<digest>` — `0.77.0` is current at audit time (§3.3). The
implementor records the digest it actually pulled and the doc repeats both values; `-TrivyImage` exists only
for a documented future bump and is echoed into `summary.json` so every report is attributable. Run shape:
`docker run --rm`, repo read-only at `/scan`, cache at `.ai/tmp/scan/trivy-cache` (`--cache-dir`), Docker
socket mounted for image scans (verify the accepted socket path form and record it; `docker save` + `--input`
is the fallback). Record `trivy --version` and the report's DB block (`Metadata.DB`: version, `UpdatedAt`,
`NextUpdate`, `DownloadAt`); confirm exact key names from the first real report instead of assuming them.

First run is network-bound: one scanner pull plus a DB download/cache warm (§3.3, §4.10). `-Offline` adds
`--skip-db-update` and requires a warm cache, else exit 2 `db_unavailable_offline`; a DB past `NextUpdate` is
reported `stale` and is exit 2 unless `-AllowStaleDb` — findings against a stale DB are not a clean result.

**D3 · Meaningful test.** `tests/test_dependency_scan.py`, pure host test, no services or daemon: load the
wrapper with `importlib.util.spec_from_file_location` (precedent:
`tests/test_agent_entry_documentation.py::_load_inventory_generator`) and inject the single process seam
`(argv) -> (returncode, stdout, stderr)`; every other path stays real. Cases: (1) one HIGH finding →
`findings`, exit 1; (2) zero findings with valid DB metadata → exit 0 only with explicit success evidence;
(3) scanner non-zero → exit 2; (4) exit 0 but no report file → exit 2; (5) truncated JSON → exit 2; (6) report
without DB metadata → exit 2; (7) image inspect failure → exit 2 naming the ref; (8) `-Offline` with empty
cache → exit 2; (9) no lockfile → exit 3; (10) subprocess check:
`sys.executable .ai/tools/run_dependency_scan.py --images ""` → exit 3 (no Docker; proves the process
contract, not just the seam). Assertions cover exit code **and** `summary.json` verdict, so a fake scanner
cannot pass a clean result by returning nothing. Command:
`uv run --no-sync pytest -q --no-cov tests/test_dependency_scan.py` (`test-fast`'s fixed five-file list stays
unchanged).

**Order of work.** (1) wrapper + seam; (2) test red→green; (3) Makefile target, help line, dispatch entry;
(4) doc section (D7); (5) baseline; (6) negative run; (7) `check`. `mkobi/nginx:local` does not exist (§3.2)
and needs a production-profile build pulling `node:20-alpine` + npm packages (network, minutes): build once
inside the slot, and if it fails within the one-hour setup budget run app/worker/postgres/redis and record
nginx as blocked with owner and reason (208's "report any untested scope" clause). Findings are reported,
never waived: the baseline may be red; clearing historical findings is out of scope (208 acceptance 2).

**Verification.** The pytest command above; `.\Makefile.ps1 scan -Images …` baseline with
`summary.json`/`summary.md` in `.ai/tmp/208-evidence/`; one recorded real negative run (offline + empty cache,
and/or a pre-build `-Images mkobi/nginx:local` request) showing exit 2 and `verdict: unavailable`;
`.\Makefile.ps1 test-up` then `.\Makefile.ps1 check` (208 touches `tests/` and `Makefile.ps1`; `check` is the
aggregate gate, `Makefile.ps1:1096-1116`). `scan` is **not** added to `Invoke-Check` — that is 210's decision
and would force a Docker socket into every contributor's gate. Do not widen `Invoke-Lint`/`Invoke-Typecheck`
to `.ai/tools`; run `uv run --no-sync ruff check .ai/tools/run_dependency_scan.py
tests/test_dependency_scan.py` and record it.
## 4. Task 209 — bounded Renovate proposals

**D4 · Validation strategy and policy.** Config at root `renovate.json` (no comments; `$schema` plus per-rule
`description` fields, which the schema supports). Renovate is absent and uncached (§3.4), so the pin is the
*validated CLI version* `45.13.1`, recorded in the doc and used literally as
`npx --yes --package renovate@45.13.1 …`; no `package.json`/lockfile change pins it, because adding a
dependency for a hosted-run tool would drag the root lock into churn.

Provable locally (registries reachable, §3.4, §3.8): (a) `… renovate-config-validator renovate.json` must pass;
(b) `… renovate --platform=local --dry-run=extract --log-level=debug` from the repo root (record the exact
form; if `local` needs an explicit repository argument, record that) → `.ai/tmp/209-evidence/extract.log`,
which must name `pyproject.toml`, `uv.lock`, root `package.json`+lock, `frontend/package.json`+lock,
`docker/Dockerfile`, `docker/Dockerfile.frontend.dev` and the active Compose files; (c) digest handling —
extraction must show `currentDigest` for the digest-pinned `postgres`/`redis`/`nginx`/`node`/`python` refs,
else the limitation is recorded. Reported **unverified**: `github` platform discovery, scheduling,
PR/branch creation, token and branch-protection interaction (§3.4, §5). No token, no repository automation.

Policy: `extends: ["config:recommended"]`; `timezone: "UTC"`; `schedule: ["* 6-8 * * 1"]`;
`prConcurrentLimit: 2`; `prHourlyLimit: 1`; `automerge: false`; `lockFileMaintenance: { enabled: false }`
(largest source of unrelated churn); `dependencyDashboard: true`; `labels: ["dependencies"]`;
`minimumReleaseAge: "3 days"` scoped to `matchDatasources: ["npm", "pypi"]`; security bypass as its own rule
(`osvVulnerabilityAlerts: true` and/or `vulnerabilityAlerts`) with `minimumReleaseAge: null`,
`prPriority: 10`, `labels: ["security"]`, same-working-day triage owner named in the doc (78:43).

Grouping — only what must move together: (a) `typescript` (root + frontend) with `typescript-eslint`
(peer `<6.1`, 78:28); (b) `@mui/*` runtime family. Everything else ungrouped. Containment: `enabled: false`
for base runtime/deployment image tags (`node`, `python`, `postgres`, `redis`, `nginx`) and toolchain majors
(`typescript`, `vite`, `npm`) until 207's matrix decides them — 209 must not pre-empt 207. `pinDigests` stays
off (base images already pinned; project images have no digests, §4.3). The uv `ARG UV_VERSION` +
`ARG UV_INSTALLER_SHA256` pair stays a manual maintenance item: no custom manager, since the pair must move
together and no updater can prove it here.

Demonstrated proposal: exactly one small supported update in an owned scratch checkout, from the root npm
workspace (lock format 3) or a Dockerfile digest, so the frontend v2→v3 rewrite is not provoked (§4.6).
Record the manifest/lock hunk, group, required checks and review path. Never regenerate
`frontend/package-lock.json`; if unavoidable, stop and record the v2→v3 churn as the reason. Verification:
validator pass + extraction receipt + one recorded diff; only `renovate.json` and the doc section change.

## 5. Task 210 — remains blocked

The inspected repository had no workflow files and the queried GitHub workflow list returned
`total_count: 0` (§3.1, §4.2, §4.7). Task 210 remains blocked pending hosted evidence. Start conditions:

1. confirmed provider + workflow permissions + approved runner; `hosted_ci_inputs` closed by the CI maintainer;
2. a runner that can run Docker Compose **and** reach PostgreSQL + Redis (§4.4, §4.5 — backend tests are excluded from `check` by `VAL-08-007`, so CI must call `test-all` against the compose test stack; `testcontainers` is declared but unused);
3. protected target branch with required checks and a mapped pilot PR (task 202's accepted workflow, 78:71);
4. registry access with immutable release tags and digest verification before migration or recreation;
5. a prior qualified digest set for rollback. Qualify a separate baseline for an isolated first-release pilot.

Recorded, not edited here: roadmap line 13's stale Docker claim is now false (§4.1) — another owner's
untracked document.

## 6. D7 · Documentation destination

One home: `docs/10-deployment/dependency-maintenance.md` (new; frontmatter `id: dependency-maintenance`,
`domain: deployment`, `related: [deployment, security-checklist, testing]`) — deployment domain because
everything it describes gates releases. No existing doc mentions Renovate, Trivy or CI (§3.7), so nothing is
duplicated; `docs/00-overview/doc-maintenance-rules.md` rules apply.

| Section | Author | Facts owned there |
| --- | --- | --- |
| `## Scanning` | 208 | command and flags, pinned scanner identity, exit-code table, report layout, DB freshness/offline semantics, baseline-findings policy, dev-dependency coverage |
| `## Update proposals` | 209 | config location, validated CLI version, weekly window, PR limits, age floor, grouping, security bypass, disabled runtime-image classes (pending 207) |
| `## CI and release qualification` | 210, when unblocked | required-check mapping, scheduled jobs and owners, release digests and handoff |

Ordering edge: 209's doc step runs after 208's file exists (doc only; the config work may start immediately).
Cross-links point outward; do not edit `docs/README.md` or `docs/10-deployment/deployment.md` in this batch
(each fact one file, §4.9). Optional one-liner into `docs/10-deployment/security-checklist.md` — Tech Lead call.

## 7. D8 · Commit and evidence boundaries

`git add` only the listed paths, always by name. Never `git add -A`: this is a shared worktree where other
contributors commit concurrently (the audit saw 13 dirty tracked files; by the time this plan was written they
had landed at `01829821`). `.ai/tasks/todo/` stays untracked (§4.8).

| Task | May stage (tracked) | Gitignored scratch | Task move |
| --- | --- | --- | --- |
| 207 | `.ai/research/207-dependency-and-toolchain-compatibility.md` | `.ai/tmp/207-evidence/**`, scratch worktree | `todo/207-…yaml` → `done/207-…_DONE.yaml` |
| 208 | `.ai/tools/run_dependency_scan.py`, `Makefile.ps1`, `tests/test_dependency_scan.py`, `docs/10-deployment/dependency-maintenance.md` | `.ai/tmp/scan/**`, `.ai/tmp/208-evidence/**` | `todo/208-…yaml` → `done/208-…_DONE.yaml` |
| 209 | `renovate.json`, `docs/10-deployment/dependency-maintenance.md` (own section) | `.ai/tmp/209-evidence/**`, scratch checkout | `todo/209-…yaml` → `done/209-…_DONE.yaml` |
| 210 | none | none | none (stays in `todo/`) |

Task moves are filesystem renames, content byte-identical to the `todo/` file; the implementor authors no
review fields. Codex adds `status: done`, `validate_gate: passed` and the `codex_review` block after review
(shape: `.ai/tasks/done/206-…_DONE.yaml`). Moves and task records are not staged unless the `.ai/tasks` owner
commits that tree (§4.8) — report the move, do not stage it.

## 8. Risks

| # | Risk | Task | Mitigation |
| --- | --- | --- | --- |
| R1 | Release identity gap: project images have no digest or revision label (§4.3) | 208, 210 | 208 records image ID + git revision and says so; 210 blocked until the promotion model is decided |
| R2 | First baseline is necessarily red and read as failure | 208 | doc states historical findings do not block adoption; `1` stays distinct from `2` |
| R3 | Exit-code regression turns an unavailable scan green | 208 | D3's ten cases assert `2`/`3`; `0` needs parsed DB metadata |
| R4 | Image builds/ingestion contend on one daemon (§4.13) | 207, 208 | single owned slot, owned project names/ports, 207 probes in a disposable worktree |
| R5 | Shared, concurrently committed worktree; untracked task records | all | §7 staging table; no `-A`; re-read `git status` before every commit |
| R6 | `frontend/package-lock.json` v2→v3 churn looks unrelated (§4.6) | 207, 209 | 207 records it as an expected probe outcome; 209 disables lockfile maintenance and demonstrates on a format-3 lock |
| R7 | Implied offline capability | 208, 209 | both docs state the network requirement |
| R8 | Renovate/CI unverifiable without token or provider (§3.4, §5) | 209, 210 | "unverified" list is a deliverable; 210 stays blocked |

## 9. Open decisions for the Tech Lead

1. Release promotion model (§4.3). **Decided 2026-12-03:** use the existing `IMAGE_TAG` selector with
   registry-immutable tags and verify every pulled digest against the qualification record before applying
   the release. Task 208's local image ID and observed `RepoDigests` establish the scope of its scan.
   Task 210 still needs the CI maintainer's runner, branch, pilot and registry inputs.
2. Whether `scan` ever joins the aggregate `check` gate (settled "no" here; 210 owns CI wiring).
   **Decided:** no. Contributors' `check` stays free of a Docker socket.
3. Whether `.ai/tools` joins lint/typecheck scope (deliberately out of scope here).
   **Decided:** out of scope; the wrapper and its test are ruff-checked by explicit command.
4. Whether `docs/10-deployment/security-checklist.md` gains a cross-link line (optional).
   **Decided:** no edit in this batch; the docs pass adds the linkage from `deployment.md` only, in its own commit.

## 10. Batch close (2026-12-03)

| Task | Commits | Status |
| --- | --- | --- |
| 208 | `45b4f314`, `b894c5c9` | code + tests + `Scanning` doc; task moved `R100` |
| 209 | `ae8a0979`, `db45dfec` (concurrent session), `55ed2709` | config + `Update proposals` doc; security path proven from resolved branch config; task moved `R100` |
| 207 | `def36818`, `70325a9d` | deliverable + 38 evidence files; original task move verified `R100` |
| docs pass | `8b2fcdc7` | three link lines |
| validation follow-ups | `df8f0ccb` | committed 208/209 receipts; containment wording corrected |
| 210 | none | **blocked**, `hosted_ci_inputs` open |

Decisions recorded at close:
- **Evidence in Git.** Plan §2/§7 said the 207 deliverable would be the only committed file. The independent review found every evidence anchor pointed into gitignored `.ai/tmp`, leaving the committed research unfalsifiable (acceptance criterion 1 requires links). The Tech Lead accepted committing the 207 evidence set, then the 208 baseline summary and 209 receipts. Raw Trivy reports and multi-MB Renovate trace logs stay out of Git by design. This is a deliberate deviation from the earlier plan text, not drift.
- **Task records.** Codex verified the original byte-identical moves and stamped `status: done` and `validate_gate: passed` on the three archive records. The ten host scanner tests and Ruff passed in the review. The Renovate validation is accepted on saved dry-run receipts. The independent offline CLI re-run could not install the validator from its local npm cache.
- **Containment.** Keep the image and toolchain holds. Task 236 qualifies the nginx stable base manually before considering a narrow Renovate rule. Node 24 is the next toolchain candidate.
- **Release promotion.** The tag selector and digest verification decision is recorded in §9 and task 210. Hosted inputs remain open with the CI maintainer.
- **Environment leftovers not created by this batch** (left untouched, reported only): the `mkobi-test` compose stack running from worktree `shiny-harbor`, the foreign `oc-probe` container, and the foreign `qdrant`/`buildx` containers on the shared daemon.
- **Pre-existing hygiene, out of scope:** `docs/STRUCT.md` is a tracked 101k-line raw `tree` dump that includes `.env` and `$null` entries.
