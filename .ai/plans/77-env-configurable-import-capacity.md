# Plan 77 — Env-configurable managed import capacity (204) → safe expanded-limit detail (205)

Owner: Tech Lead. Author: `planner` subagent (writes only this file). Repo `C:\py_dev\mkobi`, branch `fe/react`, HEAD `27d8aae2`.
Purpose: sequence the two B07 development-recovery tasks as one serial, single-implementor batch; turn the revised 204 audit's insertion points and the 205 audit's seam map into executable semantic units with explicit verification gates, frozen-fixture controls and stop conditions. Nothing here reopens an audit conclusion unless a ruling below says so.

## 0. Canonical inputs (authoritative; never edited by this batch)

- [204 — configure managed import limits and container resources through env](../tasks/todo/204-configure-managed-import-capacity-through-env.yaml) — SHA-256 `8ba193f3…2313c4a2` (matches the pre-handoff snapshot). Supersedes the withdrawn `up-b07`/`config-b07` draft.
- [205 — show the effective expanded-data limit](../tasks/todo/205-preserve-safe-managed-expanded-limit-failures.yaml) — SHA-256 `56162168…f9320f` (matches the pre-handoff snapshot).
- Fresh audit for revised 204 (primary technical source for wiring, insertion points, verification design): `.ai/tmp/audit-204-env.md`. Verdict: implementable, no blocker; complexity **complex**, risk **high**; meaningful-test need **high**; planning need **no** (this plan exists because the batch needs sequencing, not because the audit demanded it).
- Audit for 205 (seam map, harness modes): `.ai/tmp/audit-205.md`. Verdict: accurate as written; complexity **simple**, risk **low**.
- Plan context (incident + approved values + env decision): `.ai/plans/codex/76-theiss-development-import-limits.md`.
- Batch scratch roadmap (decisions 1–7): `.ai/tmp/roadmap-204-205.md`.
- Repo rules: `AGENTS.md` (rules 1, 2, 7, 9, 13, 14, 17), `docs/00-overview/doc-maintenance-rules.md` (frontmatter, SSOT, 800/1000-line thresholds), `.ai/context/commands.md` (§Tests).
- Frozen acceptance fixtures, never edited: `docker/docker-compose.b07.override.yml` (SHA-256 `998a8cd9…bccd7f`), `.ai/plans/codex/29-theiss-b07-approved-bounds.json` (SHA-256 `0dd51b11…cd5b5d`; equals the digest in the overlay header).

Status legend: `pending` · `in_progress` · `done` · `blocked` (evidence returned, task stays in `todo/`) · `deferred`.
Owners: **Implementor** (edits + focused evidence), **docs-specialist** (prose), **Validator** (batch acceptance), **Tech Lead** (scope of record), **Codex** (external verification owner; never claimed here).

**Batch order is 204 → 205, serial, one implementor.** The tasks are technically independent (204 has no upstream dependency; 205 does not depend on 204) and file-disjoint, so the order is a risk decision, not a dependency: 204 is the high-risk deployment-wiring change and must reach a green host-native + `test` gate before any worker/exception edit starts, so a 205 failure can never be confused with a Compose regression. No parallel implementation.

## 1. Rulings and task/audit disagreements (scope of record)

**D‑1 — "locate `mem_limit`/`memswap_limit`" has no referent; they must be added.** Task 204's architecture says to bind `mem_limit` and `deploy.resources.limits.memory` "wherever both are declared"; the audit proves neither `rq-worker` nor `db` declares a top-level `mem_limit`/`memswap_limit` today (only `deploy.resources`). Resolution: **add** the service-level pair and bind it to the same variable as `deploy.resources.limits.memory`. Compose itself rejects divergent values, so this is not optional styling.

**D‑2 — `docker/docker-compose.override.yml` is listed as a file but must not be edited.** The audit's render evidence (base 20→dev 29 keys; worker 21→23; 0 lost) proves mapping merge by key, so base entries reach dev unmasked. Any literal in the override would *create* the masking the task forbids. Resolution: **zero edits** to the override; the invariant is enforced by a test assertion (base render == base+dev render for all nine keys).

**D‑3 — `Makefile.ps1` must end byte-identical to HEAD.** The withdrawn launcher work is already fully retired (tree clean at audit end; `tests/test_makefile_full_import_profile.py` absent; no `$RequiredDevEnv` additions). Resolution: **no edit at all**, and the nine capacity keys plus six resource names must never join `$RequiredDevEnv`/`$EnvDependentTargets` (they are optional with defaults). Verification is a `git diff --exit-code -- Makefile.ps1` style check plus the existing `tests/test_makefile_dev_env_guard.py`.

**D‑4 — explicit `mem_limit`/`memswap_limit` with today's numbers is behaviour-preserving, not a limit change.** Live `docker inspect` shows worker `Memory=536870912 / MemorySwap=1073741824 / NanoCpus=500000000` and db `1073741824 / 2147483648 / 1000000000`, i.e. Docker's implicit 2× swap. Resolution: default `WORKER_MEMORY_SWAP_BYTES=1073741824` and `DB_MEMORY_SWAP_BYTES=2147483648` reproduce current runtime exactly. No reservation, `app`-resource, port, mount, health-check or image change.

**D‑5 — no nested interpolation for the swap default.** Audit option (a) is chosen: keep flat `${KEY:-default}` and document "set memory and swap together; combined ≥ memory". Nested `${A:-${B:-…}}` works on Compose v5.6.1 but exceeds the documented Compose 2.0+ floor. The "raise only memory" trap is a documented operator error plus a test assertion, never a silent auto-raise.

**D‑6 — `CHUNK_ROWS=2000` in the approved example is a no-op that still belongs there.** It equals the model default and is absent from the B07 overlay; it is retained to exercise the key path. Docs must not claim it changes the shipped value.

**D‑7 — docs split is mandatory and adds one file.** `docs/11-guides/docker.md` is 1044 lines against the 1000-line hard threshold, so capacity/resource material goes to a **new** `docs/11-guides/docker-capacity.md` (frontmatter per `doc-maintenance-rules.md`) with links from `docker.md` and `create-dashboard.md`. The B07 numeric table stays in `docs/10-deployment/deployment.md` §B07 and is **cross-linked, not copied**. `docker.md` receives link-level edits only (it is already over the threshold; splitting it is a follow-up, not this task — see §8).

**D‑8 — template policy.** Both tracked templates carry the nine + six names as **commented** entries (so "unset" keeps the shipped conservative defaults as the single literal source, avoiding a fourth copy of the numbers, audit F6) plus one delimited, clearly named full-import example block with the approved values and provenance (plan 76 / manifest). Never a real credential.

**D‑9 — verification modes are part of the delivery, not an excuse.** The canonical `test-app` gate has **no docker CLI** (`shutil.which("docker") is None` in the image), so the render tests `skip` there. Host-native render runs are therefore the required evidence, recorded in `.ai/tmp/204/`; the canonical gate still proves the repo is not broken. No test may be relocated to make a claim it cannot prove.

**D‑10 — 205 accepts every audit conclusion unchanged.** Typed exception with a single positive `limit_bytes`; positive allow-list in the worker (never `code == FILE_TOO_LARGE`, never pass loader text through); publication/worker test runs **only** through `test-app` (host fails on `libmagic`); "cleanup is owned" is asserted as terminal status + `execution_token is None` + `lease_deadline is None`, never `cleanup_status == COMPLETED`; frontend coverage parameterises the existing member-failure case instead of cloning it.

**D‑11 — out of scope, deliberately deferred.** F14 stale SECB-9 comment/test premise; F13 argv-forwarding guard; F10 sibling dev templates (`docker/.env.example`, `docker/.env.development`); F12 `docs/06-backend/configuration.md` settings table; the pre-existing `docker.md` over-length split; production `--env-file` examples in `docs/10-deployment/deployment.md` (F9). See §8.

## 2. Roadmap (both tasks)

| Task | Status | Depends on | Complexity / risk | Required agents | Verification gates | Doc scope |
|---|---|---|---|---|---|---|
| **204** — env-configurable capacity + container resources | `pending` | none (upstream) | complex / high | Implementor (DeepSeek per YAML), docs-specialist, Validator | G204‑A host pytest (new render tests + managed settings + env guard), G204‑B disposable container smoke (real `Memory`/`MemorySwap`/`NanoCpus` + `Settings`), G204‑C canonical `test` (render file skips, records the skip), G204‑V validator | new `docs/11-guides/docker-capacity.md`; link edits in `docker.md`, `create-dashboard.md`; cross-link `deployment.md` §B07 |
| **205** — typed expanded-limit refusal detail | `pending` | none functionally; **scheduled after 204** (§0 order) | simple / low | Implementor, Validator | G205‑A host prep/lazy-loader pytest, G205‑B container publication/repository test (`test-up` + `test-select`), G205‑C frontend `BatchProgress` file, G205‑D lint/typecheck, G205‑V validator | `docs/07-frontend/upload-ui.md` bounded-error bullet |
| **batch validator gate** | `pending` | 204 + 205 `done` | — | Validator | re-run G204‑A/G204‑C + G205‑A…D + full `.\Makefile.ps1 test`, confirm frozen digests and `Makefile.ps1` byte-identity | docs link/line-count/frontmatter audit |
| **B07 · Codex live acceptance** (not claimed here) | `pending` | 204 + 205 accepted | — | Codex | one recovery flow: resolved capacity from the env file, safe refusal under a small controlled limit, then a 35-member re-transfer with the approved bounds | — |

## 3. Task 204 — semantic units (execution order)

**U204‑1 — base Compose forwards the nine capacity keys to `app` and `rq-worker`.**
File: `docker/docker-compose.yml`, both `environment:` maps (map form, established style; the file deliberately avoids YAML anchors).
Anchors: `app` — insert after `LOGGING__JSON_LOGGING: ${LOGGING__JSON_LOGGING:-true}` and before the `AUTO_MIGRATE removed` comment that precedes `volumes:` (audit ref: base line 187). `rq-worker` — insert after `AUTO_MIGRATE: "false"` and before `volumes:` (audit ref: base line 289).
Change: nine entries, **byte-identical text in both services**, each `${KEY:-default}` with the Compose-side default equal to the Pydantic default (table below). Add one short comment naming the block as managed admission capacity shared by API and worker.
Invariants: `migrate`, `redis`, `nginx`, `db` and every dev-only service (`tools`, `frontend`) get none of these keys; no `env_file:` anywhere; no other key reordered or reworded; no `MANAGED_BATCH__*` added to `$RequiredDevEnv`; the dev override is untouched (D‑2).
DoD: `docker compose -f docker/docker-compose.yml config` and the base+dev form both render and show all nine keys in `app` and `rq-worker` with equal values.

| Env key | Compose default (`${KEY:-…}`) | `ManagedBatchSettings` field | Model default |
|---|---:|---|---:|
| `MANAGED_BATCH__MAX_MEMBERS` | 64 | `max_members` (`ge=1, le=64`) | 64 |
| `MANAGED_BATCH__MAX_MEMBER_COMPRESSED_BYTES` | 104857600 | `max_member_compressed_bytes` | 104857600 |
| `MANAGED_BATCH__MAX_TOTAL_COMPRESSED_BYTES` | 536870912 | `max_total_compressed_bytes` | 536870912 |
| `MANAGED_BATCH__MAX_MEMBER_EXPANDED_BYTES` | 104857600 | `max_member_expanded_bytes` | 104857600 |
| `MANAGED_BATCH__MAX_TOTAL_EXPANDED_BYTES` | 104857600 | `max_total_expanded_bytes` | 104857600 |
| `MANAGED_BATCH__MAX_INTERMEDIATE_BYTES` | 134217728 | `max_intermediate_bytes` | 134217728 |
| `MANAGED_BATCH__MAX_AGGREGATE_ROWS` | 250000 | `max_aggregate_rows` | 250000 |
| `MANAGED_BATCH__CHUNK_ROWS` | 2000 | `chunk_rows` | 2000 |
| `MANAGED_BATCH__JOB_TIMEOUT_SECONDS` | 900 | `job_timeout_seconds` | 900 |

**U204‑2 — base Compose binds `rq-worker` and `db` resource limits to the six variables.**
File: `docker/docker-compose.yml`.
Anchors: `rq-worker` — the `deploy:` block that currently holds `limits.memory: 512M`, `limits.cpus: '0.5'`, `reservations.memory: 256M` (audit ref: lines 337‑343); insert the service-level pair immediately before `deploy:` (or immediately after `restart: unless-stopped`). `db` — the `deploy:` block with `1G` / `'1.0'` / reservation `512M` (audit ref: lines 44‑50); same placement rule.
Change: `mem_limit` and `memswap_limit` at service level; `deploy.resources.limits.memory` and `.cpus` become quoted interpolations. `mem_limit` and `deploy…memory` must carry the **same expression text** (Compose rejects distinct values; a bare literal int in `deploy…memory` is rejected as "must be a string").
Invariants: `reservations` unchanged (`rq-worker` 256M, `db` 512M); `app` `deploy.resources` (1G / 1.0, reservation 512M) untouched; `redis` untouched; no port/mount/health-check/depends_on change; `memswap_limit >= mem_limit` at every shipped value.
DoD: unset render keeps exactly today's numbers and create-time validity; `mem_limit == deploy…memory` for both services.

| Service | Compose attribute(s) | Variable | Default | Approved full-import |
|---|---|---|---:|---:|
| `rq-worker` | `mem_limit` + `deploy.resources.limits.memory` | `WORKER_MEMORY_BYTES` | 536870912 | 5368709120 |
| `rq-worker` | `memswap_limit` | `WORKER_MEMORY_SWAP_BYTES` | 1073741824 | 5368709120 |
| `rq-worker` | `deploy.resources.limits.cpus` | `WORKER_CPUS` | 0.5 | 4.0 |
| `db` | `mem_limit` + `deploy.resources.limits.memory` | `DB_MEMORY_BYTES` | 1073741824 | 2147483648 |
| `db` | `memswap_limit` | `DB_MEMORY_SWAP_BYTES` | 2147483648 | 2147483648 |
| `db` | `deploy.resources.limits.cpus` | `DB_CPUS` | 1.0 | 2.0 |

**U204‑3 — repair `test_nested_environment_override_preserves_legacy_settings` isolation.**
File: `tests/test_config.py`, class `TestManagedBatchSettings`.
Change: build the settings with `Settings(_env_file=None)` and explicitly `monkeypatch.delenv(key, raising=False)` the eight capacity keys the case does not pin (the ninth is the intentional override). Keep every existing assertion and its intent: nested override wins for `job_timeout_seconds`, legacy `upload.max_file_size_mb == 100`, `max_members == 64`, `max_total_expanded_bytes == 100 MiB`.
Why: the documented 204 workflow (capacity block in a developer `.env`) currently makes this host-native test fail (proven `assert 35 == 64`). The container gate is immune, so this is a host-runnable correctness fix, not a relaxation.
DoD: the case passes with `MANAGED_BATCH__*` exported in the shell and with a padded `.env`; the audit's recorded red case is added to `.ai/tmp/204/` as a negative control.

**U204‑4 — templates carry documented capacity and resource blocks.**
Files: `.env.example` (root, tracked) and `docker/.env.production` (tracked, placeholders only).
Change: in each file, one commented block for the nine `MANAGED_BATCH__*` names with their shipped defaults annotated, one commented block for the six resource names with units and the "memory + swap combined, swap ≥ memory" rule, and one clearly named full-import example block delimited by stable comment markers (`# BEGIN approved full-import example` / `# END approved full-import example`) containing exactly the plan-76 values (nine capacity + six resource lines) and a one-line provenance note (plan 76 / `.ai/plans/codex/29-theiss-b07-approved-bounds.json`). `docker/.env.production` keeps its placeholder discipline: no secret is given a value.
Why delimited: U204‑5 parses this block so the documented example and the test cannot drift.
DoD: block values equal the approved mapping exactly; no real credential; both files stay valid dotenv; `.env` (git-ignored) is never edited or staged.

**U204‑5 — new host-native render/parity test `tests/test_managed_import_env.py`.**
File: new `tests/test_managed_import_env.py` (skip module-level when `shutil.which("docker") is None`, precedent `tests/dashboard_packages/test_theiss_v2_managed_batch_rehearsal_stage.py`). Settings-only assertions live in the same file and run without docker.
Harness: `subprocess.run(["docker", "compose", "-f", …/docker-compose.yml, (optional -f …override.yml), ("--profile","production" for the base form), "config", "--format","json"], env=…, cwd=repo_root)`, parsing JSON only. Interpolation input = process env plus a synthetic required-var mapping (`DATABASE__PASSWORD`, `MKOBI_APP_PASSWORD`, `JWT__SECRET_KEY`, `ADMIN_USERNAME`, `ADMIN_PASSWORD`, plus `DATABASE__ADMIN_PASSWORD` for the dev form) and an **`--env-file` pointing at an empty `tmp_path` file**, so a developer `.env` or a future Compose default cannot pollute the "unset" case. Never write rendered config into the repo; on failure print only key path + value.
Required cases and assertions:
1. **Unset defaults** — every one of the fifteen names removed from the subprocess env; assert the nine rendered values equal the Pydantic defaults (parity: compare with `Settings(_env_file=None)` built with **no** capacity env, which is the one place the model default is the intended oracle), and assert worker/db `mem_limit`/`memswap_limit`/`deploy…memory`/`deploy…cpus` equal the unchanged runtime numbers.
2. **Coherent custom** — a configuration that differs from both the default and B07 (verified in the audit: 12 members / 8 MiB / 64 MiB / 64 MiB / 256 MiB / 512 MiB / 5M rows / 1500 chunks / 1800 s; worker 2 GiB / 3 GiB / 2.5 CPU; db 1.5 GiB / 1.5 GiB / 1.5 CPU) renders and is accepted by `Settings(_env_file=None).managed_batch` instantiated from the **rendered worker env** (never `ManagedBatchSettings()`, which ignores env — F3 trap).
3. **Approved full-import** — values parsed from the U204‑4 delimited block; assert the block equals the approved mapping; assert the render equals it, that app and worker agree on all nine, and that no overlay argument was used.
4. **Identity/merge** — for all nine keys, `app == rq-worker` in both the base and base+dev renders, and base == base+dev (the no-masking guard that replaces editing the override).
5. **Isolation** — `migrate`, `redis`, `nginx` and the dev-only `tools`/`frontend` services carry none of the nine keys; `mem_limit`/`memswap_limit` appear only on `rq-worker` and `db`; no service declares `env_file:`.
6. **Resource sanity** — for `rq-worker` and `db`: `mem_limit == deploy.resources.limits.memory` (string-equal), `memswap_limit >= mem_limit`, reservations unchanged, `app` deploy/resources unchanged.
7. **Invalid values still fail** — `MAX_MEMBERS=80` and an incoherent pair (member expanded > total expanded) raise `ValidationError` from the existing model; no clamping, no fallback.
8. **Frozen fixtures** — SHA-256 of `docker/docker-compose.b07.override.yml` and `.ai/plans/codex/29-theiss-b07-approved-bounds.json` equal the pinned constants.
9. **Hermetic test stack untouched** — `docker/docker-compose.test.yml` declares none of the fifteen names and no `include:` of the base file.
DoD: file passes host-native; passes (as skip) in `test-app`; no assertion is satisfied by grepping copied YAML or source strings.

**U204‑6 — controlled disposable container smoke (evidence only, no repo edits).**
Protocol: a throwaway project name (`mkobi-204-probe`, never `mkobi`/`mkobi-test`), `image: mkobi/app:local`, a sleeping entrypoint, **tiny** limits (e.g. `WORKER_MEMORY_BYTES=134217728`, `WORKER_MEMORY_SWAP_BYTES=268435456`, `WORKER_CPUS=0.25`), no volumes, no host ports, default project network only. Then `docker inspect` shows `Memory`/`MemorySwap`/`NanoCpus` equal to those values, and a `run --rm --no-deps` one-liner prints the effective `Settings().managed_batch` for the nine keys. Finish with `down --remove-orphans` and prove no container/network named for the probe remains.
Rationale: acceptance is a resolved-Compose **and** real-runtime claim; the tiny limits keep the 5 GiB workload and the operator's stack out of it. Record commands, sanitized output and the cleanup proof in `.ai/tmp/204/container-smoke.md`.

**U204‑7 — docs.**
Files: new `docs/11-guides/docker-capacity.md`; link edits in `docs/11-guides/docker.md` and `docs/11-guides/create-dashboard.md`.
Content (one owner, one file): units for compressed per-member/batch, expanded per-member/batch, cumulative intermediate bytes, cumulative rows, reader chunk rows, managed deadline, and worker/DB memory/swap/CPU; precedence (repository `.env` via `--env-file` for dev, explicit `--env-file docker/.env.production` for production, and the frozen B07 overlay **last** pinning its values and beating env-configurable base entries); recreate-not-restart semantics (env/resource edits need `compose up`, no image rebuild); sanitized resolved-capacity inspection (whitelist of capacity keys only — never dump resolved config, it prints secrets); the 4 GiB `app_data` free-space preflight with a cross-link to `docs/10-deployment/deployment.md`; the copyable full-import example with provenance and the "set memory and swap together; combined ≥ memory" rule; the hard `max_members ≤ 64` cap; terminal failed-batch recovery (new batch + fresh transfer; no retry of the failed finalize); a warning not to change only `UPLOAD__MAX_FILE_SIZE_MB`.
Linking: `docker.md` gains a pointer under `### Key Variables`/`## Environment Configuration` plus a row for the new names, and `create-dashboard.md` links from `## Upload Data` limits and `## Troubleshooting`. `deployment.md` is **not** edited; the B07 table is cross-linked.
DoD: frontmatter present (`id`, `domain`, `tags`, `related`), English, relative links verified, no copied B07 numeric table, no secrets, new file < 800 lines, `docker.md` growth limited to link/row lines.

**204 out of scope:** any Makefile target, parser, profile selector, `env_file:` wholesale, automatic rebuild, image rebuild, `app`/`redis` resource change, override edit, production-tier move, second settings model, settings UI/API, live-stack mutation.

## 4. Task 205 — semantic units (execution order)

**U205‑1 — typed exception.** `src/mkobi/utils/exceptions.py`: add `ManagedExpandedLimitError(AppException)` immediately after `FileUploadException` (audit F‑2 placement; the worker imports from this module and the class needs one public home). Constructor accepts **only** a positive `limit_bytes: int`, rejects non-positive input, hard-codes `code=ErrorCode.FILE_TOO_LARGE` and a fixed, client-safe English sentence of the form "Expanded input exceeds the effective configured limit of {limit_bytes} bytes. Check the managed per-file and batch-total expanded limits." No `detail`/path/source/exception parameter. No `ErrorCode` member is added, so `_assert_error_vocabulary_is_complete()` and `tests/test_error_code_vocabulary_guards.py` are unaffected.

**U205‑2 — translate at the managed boundary.** `src/mkobi/data/processing/package_batch.py`, `_prepare_member`: wrap **only** `loader.checked_scan(...)` in `try/except AppException`, and only when `exc.code is ErrorCode.FILE_TOO_LARGE` raise the typed class with `loader.config.max_file_size` (the exact `min(member allowance, remaining batch allowance)`), `from exc`. Other `AppException` codes and all non-`AppException` errors propagate unchanged; the original cause stays in private logs. No message parsing, no loader edit, no other `FILE_TOO_LARGE` site translated.

**U205‑3 — publish by positive allow-list.** `src/mkobi/workers/ingestion_batch_worker.py`, `run_ingestion_batch`: `detail=exc.detail if isinstance(exc, ManagedExpandedLimitError) else "Managed batch could not be processed"`, with a comment stating that only reviewed typed details are publishable. Code selection, logging, leases, ownership/CAS, deadline classification and cleanup behaviour unchanged.

**U205‑4 — preparation tests (host-runnable).** `tests/dashboard_packages/test_batch_preparation.py`: exact-bound input succeeds; one byte over fails with `FILE_TOO_LARGE` and the numeric effective limit in the typed message; a second member reports the smaller remaining batch allowance; the batch-total-exhausted path (`remaining <= 0`) still yields the generic worker text — this is the documented-scope negative control (audit F‑5); build limits with `ManagedBatchSettings(**values)` so `coherent_limits` runs. Do not duplicate `test_batch_lazy_loader.py`'s exact-ceiling loader cases.

**U205‑5 — worker/repository test (container-only).** `tests/dashboard_packages/test_batch_publication.py`: with limits injected via the existing post-admission `config.managed_batch` hook, a real `run_ingestion_batch` settles the batch and the active member with `FILE_TOO_LARGE` and the same safe detail; the status projection retains it; `result is None`; prior revision/rows unchanged; only the active member carries the error (the other 34 stay `uploaded`); terminal status with `execution_token is None` and `lease_deadline is None` (never `cleanup_status == COMPLETED`). Negative controls: generic-detail assignment restored, the configured member maximum substituted for the effective remaining limit, an unrelated `AppException` (even with `FILE_TOO_LARGE`) still generic, and an unexpected exception carrying a synthetic secret/path still yields the generic public text without those values.

**U205‑6 — frontend regression.** `frontend/src/features/upload/__tests__/BatchProgress.test.tsx`: parameterise the existing member-derived failure case (do not clone it) with `ErrorCode.FILE_TOO_LARGE` and the new safe sentence, asserting the detail renders next to the filename with the truthful transferred count; no invented transfer failure, no retry affordance, no Load action on a terminal failed batch. Optionally assert the batch-vs-member projection path, but no new render-only case that exercises no production branch.

**U205‑7 — docs.** `docs/07-frontend/upload-ui.md`, after "A terminal outcome is always named": one bounded-error bullet — a failed managed batch shows the server's reviewed detail; an expanded-size refusal names the effective byte limit (per-file or remaining batch-total, whichever is smaller); the text is a fixed server construction, not exception text; no path, filename or observed size is published; the number is the configured limit, not a measurement; and the scope limit — compressed-size, intermediate-byte, aggregate-row, member-count and pre-measurement exhausted-total refusals keep the generic message. No `docs/08-security/error-format.md` row (the code is unchanged).

**205 out of scope:** cap increases, clamping, fallback, validation bypass, schema/migration, new endpoint, DTO or frontend type change, error catalog, filename/provider/column logic, historical error rewrite, live-user data.

## 5. Verification strategy

**Mode facts (state them in evidence, do not work around them).** `test-app` has no docker CLI and no `.env`; `tests/test_managed_import_env.py` will **skip** there, and `tests/dashboard_packages/test_batch_publication.py` cannot even collect on this Windows host (`libmagic`) — it runs only through `test-app`. The canonical gate therefore proves "nothing else broke", not the 204 acceptance claim; host-native render/smoke runs are the claim.

| Gate | Command | Proves |
|---|---|---|
| G204‑A | `.\.venv\Scripts\python.exe -m pytest tests/test_managed_import_env.py tests/test_config.py::TestManagedBatchSettings tests/test_makefile_dev_env_guard.py -q --no-cov` (or `uv run pytest …`) | nine-key render/parity/isolation, settings validation, Makefile guard untouched |
| G204‑A′ | `npm --prefix frontend run test` not required (no frontend change) | — |
| G204‑B | disposable probe per U204‑6; evidence in `.ai/tmp/204/container-smoke.md` | real `Memory`/`MemorySwap`/`NanoCpus` + effective `Settings` |
| G204‑C | `.\Makefile.ps1 test` (test-app) | repo-wide gate; render file shows as skipped |
| G204‑D | `.\Makefile.ps1 lint`, `.\Makefile.ps1 typecheck` | changed Python files (none under `src/` for 204) |
| G205‑A | `.\.venv\Scripts\python.exe -m pytest tests/dashboard_packages/test_batch_preparation.py tests/dashboard_packages/test_batch_lazy_loader.py tests/test_error_code_vocabulary_guards.py -q --no-cov` | typed translation arithmetic + unchanged error vocabulary |
| G205‑B | `.\Makefile.ps1 test-up`; `.\Makefile.ps1 test-select tests/dashboard_packages/test_batch_publication.py -q`; `.\Makefile.ps1 test-down` | persistence/projection/ownership + negative controls |
| G205‑C | `npm --prefix frontend run test -- --coverage.enabled=false src/features/upload/__tests__/BatchProgress.test.tsx` | rendered safe detail |
| G205‑D | `.\Makefile.ps1 lint`, `.\Makefile.ps1 typecheck`, `.\Makefile.ps1 fe-lint`, `cd frontend; npm exec -- tsc -b` | changed backend + frontend files |
| batch close | `.\Makefile.ps1 test` after 205 (full gate) and one `.\Makefile.ps1 fe-test` for the touched frontend file set | whole-suite state |

Existing suites that must stay green and are named in the acceptance: `tests/test_config.py` compose-wiring classes (`TestRqWorkerComposeWiring`, `TestLogFileNotSetByCompose`, `TestRateLimiterOverrideWiring`, `TestQualityGateToolsService`, `TestRuntimeBoundaryAndSupervision`, `TestLocallyBuiltImageIdentity`), `tests/test_makefile_dev_env_guard.py`, the docker-gated assertion in `tests/test_nginx_edge_listener.py`, `tests/test_error_code_vocabulary_guards.py`, and `tests/dashboard_packages/test_batch_lazy_loader.py`. No existing test pins `mem_limit`, `memswap_limit` or the six numbers, so U204‑2 is new coverage, not a rewrite.

**Evidence hygiene.** Only sanitized capacity key/values and resource numbers are recorded. Never paste `.\Makefile.ps1 config` output (it prints secrets), never commit a resolved config, never write a real `.env`, and prefix probes with a disposable project name.

## 6. Risk controls and stop conditions

Frozen / must not change: `docker/docker-compose.b07.override.yml` (`998a8cd9…`), `.ai/plans/codex/29-theiss-b07-approved-bounds.json` (`0dd51b11…`), `docker/docker-compose.test.yml`, `Makefile.ps1` (byte-identical to HEAD), `docker/docker-compose.override.yml` (unedited), `app`/`redis` resources, ports, mounts, health checks, `ENV: production` literal in base, nginx `production` profile.

Structural guards: `mem_limit` must equal `deploy.resources.limits.memory` (Compose rejects divergence); `memswap_limit >= mem_limit` (create fails otherwise); nine keys identical in `app` and `rq-worker`; no `MANAGED_BATCH__*` or resource name in `$RequiredDevEnv`; no `env_file:`; no secret value in any tracked template; no production-profile move.

Ownership/tree guards: another agent's `.ai/plans/codex/72-managed-import-performance.md`, `.ai/plans/codex/theiss-roadmap.md`, plan 76 and untracked `.ai/tasks/todo/` must be preserved byte-for-byte; stage explicit paths only, never `git add -A`/`add .`/`commit -a`, never `git restore`/`checkout` foreign edits; if a tracked file's content changes between reads, stop and report rather than reconcile silently (this workspace already showed that once).

Stop conditions (report, do not improvise):
1. `docker compose config` rejects the edited base file — stop; never "fix" it by dropping one of the two memory bindings or by moving the value to a literal.
2. A render shows a key lost or masked in base+dev — stop; never add a literal to the override.
3. A frozen fixture digest differs at start — stop; the acceptance baseline is invalid.
4. `Makefile.ps1` or `docker-compose.override.yml` shows any diff — stop; the batch scope forbids it.
5. The smoke probe would need a host port, a volume, the `mkobi`/`mkobi-test` project name, or non-tiny limits — stop; the operator's stack and data are off limits.
6. The canonical `test-app` gate unexpectedly executes the docker-dependent tests — stop and record the mode mismatch instead of weakening the skip.
7. 205's publication half cannot run because the test stack port is closed and starting it is not authorized at that moment — report `blocked` with host-native evidence; the task stays in `todo/`.
8. Any temptation to publish `exc.detail` for a non-typed exception, or to translate a second `FILE_TOO_LARGE` site — stop; that is a scope change requiring a new task.

## 7. Notes log

- 2026-12-03 · plan 77 authored. Inputs read in full: revised 204 YAML, 205 YAML, `audit-204-env.md`, `audit-205.md`, plan 76, batch roadmap, `AGENTS.md`, doc-maintenance rules. Verified at HEAD `27d8aae2`: tree clean except another agent's `.ai/plans` edits and untracked `.ai/tasks/todo/`; task digests equal the roadmap snapshots; B07 overlay and manifest digests equal the pinned values; `docs/11-guides/docker.md` = 1044 lines, `create-dashboard.md` = 598; `tests/test_managed_import_env.py` and `tests/test_makefile_full_import_profile.py` both absent; Compose v5.6.1; a root-`.env`-free render was probed (no `.env` autoload interference from repo root, and `--env-file` isolation is still prescribed for the test).
- 2026-12-03 · rulings D‑1…D‑11 recorded; the withdrawn launcher design is treated as fully retired and is not re-created in any form (no `up-b07`, no `config-b07`, no new targets, no launcher test).
- 2026-12-03 · 204 scheduled first (high risk, host-native evidence, frozen fixtures), 205 second (independent, low risk). 205's audit conclusions carried unchanged per D‑10.

## 8. Open decisions for the Tech Lead

1. **Settings SSOT for the nine fields.** The audit (F12/R‑6) recommends a `MANAGED_BATCH__*` table in `docs/06-backend/configuration.md`, which today documents `DATA__*` but none of these fields; task 204 does not list that file, and D‑7 puts units in `docker-capacity.md`. Choose: (a) keep everything operational in `docker-capacity.md` and add only a link from `configuration.md` (my recommendation, minimal), or (b) move the nine-field units table into `configuration.md` as SSOT and cross-link from the new guide.
2. **Sibling dev templates.** `.env.example` is in scope; `docker/.env.example` and `docker/.env.development` are stale duplicates (F10). Update them in 204, or leave them as a follow-up? My recommendation: follow-up, to keep this batch's diff reviewable — but the drift is real and someone will copy the wrong file.
3. **`docker.md` is already 1044 lines at HEAD.** 204 adds link-level lines only. Split `docker.md` now (out of scope, large diff) or open a separate task? My recommendation: separate task.
4. **Template activeness.** D‑8 keeps all capacity/resource entries commented so "unset" remains the single conservative literal path. Confirm you do not want active `MANAGED_BATCH__*` default lines in `.env.example` (active lines would duplicate the Compose/Pydantic defaults a third time and make the dev `.env` non-empty by default).
5. **205 frontend depth.** D‑10 parameterises the existing `BatchProgress` member-failure case; the alternative is asserting only the `resolveBatchView` projection. Confirm the parameterised render case is worth its ~9 s gate time, or drop it to the projection assertion.
