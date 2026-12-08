# Execution plan — deployment/runtime remediation (01, 02, 10)

Source plans (verbatim, do not weaken):
- [01-process-architecture-remediation-plan.md](01-process-architecture-remediation-plan.md)
- [02-configuration-secrets-remediation-plan.md](02-configuration-secrets-remediation-plan.md)
- [10-production-ops-remediation-plan.md](10-production-ops-remediation-plan.md)

Source findings and validation reports: `.ai/audit/99-validation/` and raw `.ai/audit/<phase>/findings.md`.

Worktree: `C:\py_dev\mkobi\.worktrees\gentle-moon` (branch `worktree/mkobi-gentle-moon-22f4c5e6`).

This file is the Tech Lead's execution contract: scope, dependency order, per-block tasks, acceptance, agent assignment, and a signed progress log. Implementation tasks follow `.ai/tasks/templates/task_template.yaml` semantics.

---

## Scope decisions

### In scope (implemented in this execution)
Plan 01: TOPO-202, TOPO-204, TOPO-206, TOPO-207, TOPO-208, VAL-001, VAL-002, VAL-003, VAL-004, VAL-005.
Plan 02: CFG-201 … CFG-209, Plan B VAL-001, Plan B VAL-002 (via tooling block).
Plan 10: OPS-017, OPS-018, OPS-019 (code/template, activation-gated), OPS-020, OPS-021 (code, activation-gated), OPS-022, OPS-023, OPS-024, OPS-025 (exporter/probe; alerting activation-gated), OPS-026, OPS-027, OPS-028, OPS-029, TOPO-205, PERF-206, TST-003 (parity lane; pin change gated on plan 09 evidence), ART-204 (mechanism; final numbers gated on 06/11).

### Explicitly not owned here (delegated by the plans; do not duplicate)
- TOPO-201, VAL-006 → plan 06 (file-artifacts). Plan 01 only tracks delivery.
- TOPO-203 → plan 05 (data-pipeline).
- Plan 01/02 acceptance that depends on plans 05/06/07/09/11: recorded as cross-plan dependencies, not implemented here.
- OPERATOR-GATED activation (implement code now, document, do not claim active): production TLS cutover (OPS-019), encrypted off-host backup mount (OPS-018/021), alert receiver (OPS-021/025), final capacity numbers (ART-204).

### Cross-plan ordering constraints (from audit)
1. Plan 01 single-process + `app.py` rewrite → before TOPO-205 health body and PERF-206 final budget.
2. Plan 07 ASGI body admission → before OPS-017 parser limits/slots.
3. OPS-022 → OPS-021 → OPS-018 activation.
4. OPS-024 → OPS-028 scan inputs.
5. TLS decision (OPS-019) → OPS-027 + OPS-023 second pass as one nginx edit.
6. Plan 02 env-file rename + guarded verifier → OPS-019/OPS-029 doc paths and verifier edits.

---

## Execution waves and blocks

Status legend: `pending | in_progress | done | blocked`.

The per-block `- Status:` lines record the initial planning state. The **Progress log** table at the end of this file is the authoritative signed status.

### Wave 1 — Plan 01 (foundation)

#### Block 1.1 — Production process (TOPO-202 + VAL-001)
- Status: pending
- Owner: implementor
- Files: `docker/Dockerfile`, `docker/docker-compose.yml`, `docker/docker-compose.override.yml`, `src/mkobi/app.py::_terminate_process` docstring.
- Changes: remove `--workers 4` from prod CMD (single Uvicorn process); set default Compose `app.restart: "no"`; decide dev restart (set `restart: unless-stopped` in override to preserve dev auto-restart); correct `_terminate_process` docstring to describe single-process + terminal Compose policy against uvicorn 0.49.0.
- Acceptance: image CMD is single-process; default Compose renders `app.restart: "no"`; dev override keeps reload+restart; docstring accurate; `docker compose config` valid; focused startup/teardown tests green.
- Out of scope: RQ worker restart policy; DB budget (block 10.1).

#### Block 1.2 — Reconciler per-operation outcomes (TOPO-204)
- Status: pending
- Owner: implementor
- Files: `src/mkobi/workers/data_worker.py::start_stale_processing_cleanup_task`, `src/mkobi/core/reconciler_lease.py::ReconcilerStatus`, `tests/test_data_worker.py`, `tests/test_file_cleanup.py`.
- Changes: keep single lease-owner decision; give the lease stage and each of the four operations its own failure boundary; record bounded per-operation outcome by operation name with timestamp and counts; separate last-observed tick from last fully-successful tick; a partial tick advances attempt timestamp and records failure but does not advance full success; keep `record_success(swept, failed)` semantics/totals for existing consumers; catch operational errors, let `CancelledError` abort; fail-open Redis policy preserved; publish snapshot interface (fields/methods) for plan 10 consumption; do not publish health body here.
- Acceptance: new test isolates a failing operation and asserts later steps still run; partial tick advances attempt, not full success; subsequent idle success advances full success and retains totals; lease non-holder/fail-open/cancellation covered; existing reconciler tests green.
- Out of scope: Redis heartbeat serialization and `/health/detailed` body (block 10.10); plan 05 reclaimer.

#### Block 1.3 — HTTP SPA/API fallback + RFC 9457 method errors (TOPO-206) [HIGH RISK]
- Status: pending
- Owner: implementor; require independent validator review after completion.
- Files: `src/mkobi/app.py` (remove root `static` Mount, install post-routing unmatched-route fallback on `application.router.default` using Starlette ASGI types), `src/mkobi/utils/exceptions.py` (map 405 + forward `Allow`), `src/mkobi/models/enums.py` (`METHOD_NOT_ALLOWED` + status/title maps + `status_to_code`), `frontend/src/shared/types/enums.ts` + its test, `tests/test_static_bundle.py` (rewrite mount helper; add 404/405 matrix), `tests/test_health.py` only if semantics change.
- Constraints: verify `Router.default`/`StaticFiles.get_path` semantics against locked `starlette 1.3.1`; serve static/SPA only for GET/HEAD; preserve exact `/`, API/docs/health, assets, deep links, `SPA_TOP_LEVEL_SEGMENTS` allowlist, `resolve_frontend_bundle()` predicate; partial API routes must yield 405 with `Allow`; unknown paths 404; do not register fallback without bundle.
- Acceptance: matrix — known API paths with unsupported method → RFC 9457 405 + registered `Allow`; missing API and unowned paths → RFC 9457 404; with bundle, assets and owned GET/HEAD deep links resolve; slash behavior and `/`+health preserved.
- Out of scope: none.

#### Block 1.4 — Architecture docs (TOPO-207 + TOPO-208)
- Status: pending
- Owner: implementor (doc-only)
- Files: `docs/06-backend/architecture.md`; consistency-only review of `docs/06-backend/testing.md`.
- Changes: remove stale "Step 5 Stale Temp File Cleanup" from startup sequence and renumber/cross-reference; describe the existing periodic sweep owner accurately; replace "Redis-based recreation lock" with the actual PostgreSQL session advisory lock + bounded wait + release semantics (name `pg_locks` operator window). Do not restore a startup sweep; do not change code; do not edit `docs/SPEC.md` historical rows.
- Acceptance: docs match code; no startup-sweep claim; PG lock described correctly.

#### Block 1.5 — Audit tooling + raw report metadata (VAL-002/003/004/005)
- Status: pending
- Owner: implementor (tooling/raw-report only; no production code)
- Files: `.codex/templates/audit-findings.md`, `.kilo/commands/audit/phases/*.md` (active + 99; `_archive` decision), `.kilo/commands/audit/audit-multi-phase.md`, `.ai/audit/01-process-architecture/findings.md`.
- Changes: choose one canonical findings template (repoint declarations to the resolving `.codex/templates/audit-findings.md`; do not add a drifting second copy); make severity-taxonomy link explicit/resolvable (placeholder convention that works for phase 16 too); define exact zone metadata centrally in template + validator instructions; require primary-anchor disambiguators to resolve within the named symbols; fix phase 01 raw report TOPO-205 locator to `src/mkobi/app.py::create_app.detailed_health_check`; add `docs/11-guides` and `docs/99-reference` to phase 01 examined paths; relabel "Merge candidates" as related change sets; keep one disposition per finding; do not change validated reports or historical IDs.
- Acceptance: template/taxonomy/phase-99 references resolve in a clean checkout; phase 01 anchor check resolves nested health method + disambiguator; working tree has no `.ai/audit/templates` dangling reference.

### Wave 2 — Plan 02 (configuration and secrets)

#### Block 2.1 — Settings redaction + vacuous validator (CFG-201 + CFG-208)
- Status: pending
- Owner: implementor
- Files: `src/mkobi/config.py`, `tests/test_config.py`.
- Changes: add `hide_input_in_errors=True` to `Settings.model_config` without replacing other options; remove `DatabaseSettings.validate_password_not_placeholder` no-op; keep `Settings.validate_production_credentials`/`DATABASE_URL`; review settings/bootstrap logging to emit sanitized field/type diagnostics only.
- Acceptance: fresh process with invalid nested credential and after-validator failure shows field locator and no synthetic value in stderr/structured output; valid config accepted; existing placeholder-leak test still passes.

#### Block 2.2 — Public guarded-tier predicate + app CORS gate (CFG-202)
- Status: pending
- Owner: implementor
- Files: `src/mkobi/config.py` (public predicate reused by validators), `src/mkobi/app.py` (`create_app` uses predicate to refuse empty origins in staging+production), `tests/test_config.py`, generated catalog/reference text if predicate renamed, docs claims verify.
- Constraints: do not move emptiness check into `Settings` (existing test pins Settings construction with empty origins); keep dev/test behavior; coordinate app.py edits with 1.1/1.3 (sequential, no parallel implementor).
- Acceptance: staging and production app factories reject empty origins and accept explicit origin; dev/test unchanged; model-only `Settings` construction still works for guarded tiers; docs claims now true.

#### Block 2.3 — Repository boundary (CFG-203 + CFG-207 + Plan B VAL-001)
- Status: pending
- Owner: implementor
- Files: `git mv docker/.env.production docker/.env.production.example`, `.gitignore`, `.env.example`, `docker/docker-compose.yml` usage comment if needed, `tests/test_config.py` (`_TEMPLATES`), `tests/test_managed_import_env.py` (`_PRODUCTION_TEMPLATE`), remove `data/logs/app.json.log.1` from index, docs (`docs/10-deployment/deployment.md`, `docs/10-deployment/security-checklist.md`, `docs/11-guides/docker.md`, `docs/11-guides/docker-capacity.md`, `.ai/context/commands.md`).
- Changes: rename template placeholder-only; anchored ignore for live `docker/.env.production`; remove redundant production negation; add `*.log.*` and `data/logs/`; untrack rotated log through normal review; document operator move-before-checkout; `git check-ignore` test for live path and rotated suffix while example stays trackable.
- Acceptance: `git ls-files` lists example, excludes live dotenv and old log; `git check-ignore` accepts live+rotated and example remains trackable; template tests read new path; documented Compose commands render with temporary private env file.

#### Block 2.4 — Secret-file diagnostics, reserved charts, credential doc (CFG-204 + CFG-205 + CFG-209)
- Status: pending
- Owner: implementor
- Files: `src/mkobi/config.py` (`SecretsFileSource.__call__` absent/unreadable warnings; `ChartsSettings` reserved metadata), `.ai/tools/generate_config_catalog.py`, regenerated `.ai/context/config-catalog.json` + `docs/99-reference/configuration-reference.md` + generated block in `docs/06-backend/configuration.md`, `tests/test_config.py`, `docs/06-backend/configuration.md` (CFG-209 credential mapping).
- Changes: absent/unreadable recognized-secret files emit consistent warnings naming the configured variable and condition, never contents or raw path; keep precedence + success + non-secret/unknown distinction; mark `ChartsSettings` reserved/unused in owning metadata and generated catalog, keep accepted env keys; fix migration credential mapping (`POSTGRES_PASSWORD` for db, `DATABASE__PASSWORD` for migrate, admin fields dev/test-only).
- Acceptance: valid secret files still apply with precedence; missing/directory/permission cases warn without contents/path; legacy `CHARTS__*` still parses; catalog regeneration shows reserved-only charts; doc mapping correct.

#### Block 2.5 — Guarded settings verifier mode (CFG-206)
- Status: pending
- Owner: implementor
- Files: `.ai/tools/verify_deployment_config.py` (new guarded mode constructing real `Settings`/`create_app` in clean subprocesses with temp upload dir), `.github/workflows/ci.yml`, `Makefile.ps1::Invoke-ConfigCheck` (add mode/switch; keep test asserting no literal docker invocation), `tests/test_managed_import_env.py`, `tests/test_config.py` Makefile expectation, docs.
- Constraints: preserve `rendered` static and `runtime` read-only semantics and exit contract 0/1/2/3; missing checks → exit 2 (unavailable), never false pass; synthetic strong-looking credentials; explicit CORS lists; per-case clean env + temp paths; no secret/raw YAML in output; libmagic dependency handled (unavailable → 2).
- Acceptance: CI proves production and staging tiers resolve real settings and app-factory accepts positive/rejects negative cases; existing modes retain semantics.

### Wave 3 — Plan 10 (production operations)

#### Block 10.1 — DB ceiling + budget hardening (PERF-206)
- Status: pending (after 1.1)
- Owner: implementor
- Files: `docker/docker-compose.yml` (`db.command: postgres -c max_connections=100 -c superuser_reserved_connections=3`), `.ai/tools/verify_deployment_config.py` (budget counts app process count from one-process contract, worker horses, migration/startup reserve, operator headroom), `tests/test_config.py`, docs (`docs/06-backend/architecture.md` PRF-9, `docs/10-deployment/deployment.md`, `docs/11-guides/docker-capacity.md`).
- Acceptance: rendered budget rejects a topology over the ceiling; declared ceiling/reserved visible; agreed profile from 11 stays below with headroom; no existing volume major-version change.

#### Block 10.2 — nginx no-new-privileges (OPS-027)
- Status: pending
- Owner: implementor
- Files: `docker/docker-compose.yml::nginx` (`security_opt: [no-new-privileges:true]`), `tests/test_config.py`, `docs/11-guides/docker.md` (correct false crash claim; note `CAP_NET_BIND_SERVICE` if cap_drop later).
- Acceptance: nginx starts under the option; compose-config test asserts it; doc corrected.

#### Block 10.3 — Capped multipart spool (OPS-017, tmpfs/TMPDIR half)
- Status: pending (parser limits blocked on plan 07)
- Owner: implementor
- Files: `docker/docker-compose.yml::app` (tmpfs `/run/mkobi-upload-spool` non-root-writable with uid/mode, `TMPDIR`), `docker/docker-compose.b07.override.yml` (align/remove duplicate TMPDIR), `src/mkobi/config.py::UploadSettings` (spool/slot settings + capacity validator), regenerate catalog, `tests/test_config.py`, docs (`docs/10-deployment/deployment.md`, `docs/11-guides/docker.md`).
- Constraints: distinct path from `tmp_uploads` (do not mask volume); non-root writable; settings must not break migrator/local verifier.
- Acceptance: app service provides writable temp dir; spool capacity validated against slots and max body envelope; catalog regenerated; parser byte-limit/slots route guard explicitly blocked on plan 07 (record dependency).

#### Block 10.4 — Edge network + forwarded trust (OPS-020)
- Status: pending (activation gated on host-route confirmation)
- Owner: implementor
- Files: `docker/docker-compose.yml` (dedicated `edge` bridge with `ipam`, per-service `networks:`, nginx static address, `FORWARDED_ALLOW_IPS` derived from same value), `docker/docker-compose.override.yml` (keep dev explicit), `tests/test_config.py`, docs (`docs/10-deployment/deployment.md` network recreation).
- Acceptance: rendered subnet/trusted-proxy assertion; dev login unchanged; utility containers outside trust path documented.

#### Block 10.5 — Docker-DNS upstream + access-log contract (OPS-023, TLS-independent)
- Status: pending
- Owner: implementor
- Files: `docker/nginx/nginx.conf.template` (`resolver 127.0.0.11`, `set $upstream_app` + variable `proxy_pass` for API and health), `tests/test_nginx_edge_listener.py` (update proxy_pass assertion, log-format assertions), add `$request_time`/`$upstream_response_time`, remove `$http_referer`.
- Constraints: co-schedule with OPS-019 template work into one edit set; preserve original URI/query; update envsubst simulation if variable added.
- Acceptance: app recreation recovered within DNS window without nginx recreation; timing fields present; no referer; sensitive markers absent from logs; edge regression test green.

#### Block 10.6 — Image build/smoke + scan inputs (OPS-024 + OPS-028)
- Status: pending
- Owner: implementor
- Files: `.github/workflows/ci.yml` (no-push build `prod` + `frontend-nginx` + smoke incl. nginx config/read-only startup in disposable project), `.github/workflows/dependency-maintenance.yml` (`run_dependency_scan.py --images` on exact built refs, fail visibly if unavailable), `docker/Dockerfile` (comment: signed-but-floating APT; keep digests/checksum), `docs/10-deployment/dependency-maintenance.md`.
- Acceptance: CI builds/starts exact deployable targets without publishing; daily scan includes both refs and fails visibly when unbuilt.

#### Block 10.7 — Structured migrator logging (OPS-026)
- Status: pending
- Owner: implementor
- Files: `alembic/env.py` (opt into `mkobi.core.logging_config` from explicit `LOGGING__*` env without full settings; stderr separate from SQL stdout; offline/host compatible), `docker/docker-compose.yml` (`migrate` `LOGGING__*`), new test, docs.
- Constraints: do not call `get_config()`; keep programmatic migrations free of reconfiguration; coordinate plan 14.
- Acceptance: migrator emits one structured INFO/error event per original event with timestamp/logger/service; offline stdout stays consumable.

#### Block 10.8 — Backup/restore target family (OPS-022 + OPS-018 + OPS-021 buildable parts)
- Status: pending (off-host/schedule activation gated)
- Owner: implementor
- Files: `Makefile.ps1` (`$BackupDir`→typed validated target profile: compose project, file set, private env-file, backup store; `Invoke-Backup`, `Invoke-Restore`, `Invoke-RehearseRestore`, `Invoke-RestoreRedis`, `Invoke-PruneBackups`, `Get-BackupStamp`; nonzero status on incomplete/failed; staging + checksums + completion marker by rename; require mount, no empty local fallback; prune only verified), `tests/test_makefile_dev_env_guard.py` + new backup-target test, docs (`docs/10-deployment/deployment.md`, `docs/11-guides/docker.md`).
- Constraints: keep dev invocation working; production path must not require dev admin password; do not redirect rehearse to production.
- Acceptance: unattended command produces one verified off-host set from production-style env without dev credential; failed transfer/missing mount/partial manifest return nonzero and leave watermark; rehearsal restores staged set and records RTO (activation gated on operator mount).

#### Block 10.9 — Internal queue telemetry + worker probe (OPS-025)
- Status: pending (alerting activation gated)
- Owner: implementor
- Files: new internal exporter module/command (reuse Redis settings + RQ queue helpers; queue depth, oldest queued age, live subscriber count, scrape-source health), compose service (internal-only, no published port/nginx route), `src/mkobi/rq_worker_wrapper.py::check_worker_registered` (verify fresh worker consuming configured queues via `rq:workers:<queue>`), `pyproject.toml`+`uv.lock` if new dep, tests, docs.
- Acceptance: collector distinguishes healthy-empty from unavailable; sees queued work and matching live subscribers; worker healthcheck identifies wrong-queue; `/health` stays two-key DB-only, `/health/detailed` admin-only.

#### Block 10.10 — Holder-attributed reconciler heartbeat (TOPO-205, after 1.2 + 1.3)
- Status: pending
- Owner: implementor; independent validator review.
- Files: `src/mkobi/core/reconciler_lease.py` (short-TTL heartbeat under current lock ownership, holder instance id without lease credential, per-operation outcomes, attempt/full-success times, read bound to current ownership), `src/mkobi/workers/data_worker.py` (write under holding), `src/mkobi/app.py::create_app.detailed_health_check` (additive aggregate; Redis-unavailable retains replica diagnostics and marks aggregate unavailable), `tests/test_health.py`, `docs/05-health/health-api.md` (alert on aggregate age).
- Acceptance: two-replica test either admin response sees same current holder; lease turnover cannot refresh previous holder; partial sweep not full success; anonymous readiness unchanged.

#### Block 10.11 — TLS termination at edge (OPS-019) [ACTIVATION-GATED]
- Status: done (validated with a test-only certificate; public cutover operator-gated)
- Owner: implementor
- Files: `docker/nginx/nginx.conf.template` (live 443, HSTS, 80 redirect to configured host, cert/key read-only mounts), `docker/nginx/entrypoint-render.sh` (fail-fast actionable diagnostics), `docker/docker-compose.yml` (ports 443, cert volumes, server_name var, nginx healthcheck), `tests/test_nginx_edge_listener.py`, docs.
- Constraints: combine with 10.5 into one template edit; keep dev HTTP; secure refresh cookies; no HTTP session entry in production.
- Acceptance (buildable): test-only cert validates TLS ingress; production HTTP listener redirects; login+refresh secure cookie; dev logins still work. Public cutover abandoned to operator gate.

#### Block 10.12 — Production-parity DB lane + disk preflight (TST-003 + ART-204)
- Status: pending (pin change gated on plan 09 smoke; final numbers gated on 06/11)
- Owner: implementor
- Files: `.github/workflows/ci.yml` + new PG18 parity compose using production digest; `.ai/tools/verify_deployment_config.py` headroom check; `src/mkobi/services/ingestion_batch_service.py` / `api/routes/upload.py` pre-accept disk check (RFC 9457 refusal) using documented 4 GiB/50 GB values; `src/mkobi/config.py` budget settings + catalog; tests; docs.
- Acceptance: PG18 parity lane runs; disk preflight reports actionable reserve on insufficient capacity with RFC 9457; no capability change; pin change only after plan 09 evidence.

#### Block 10.13 — Ops documentation corrections (OPS-029)
- Status: pending
- Owner: implementor (doc-only)
- Files: `docs/10-deployment/deployment.md` (rollback restore private env from trusted copy; post-rename path), `docs/10-deployment/security-checklist.md` (use `test-app`).
- Acceptance: commands valid against real compose service names; no `git checkout HEAD~1 -- .env` claim.

---

## Progress log

| Block | Status | Commit | Evidence / notes |
|---|---|---|---|
| 1.1 | done | cfc3dc08 | Single Uvicorn process, base app `restart: "no"`, dev override keeps reload+`unless-stopped`; deploy-contract test added (c0bac954); compose config renders correctly. |
| 1.2 | done | 0ded89ff, 16653e30 | Per-operation isolation + bounded snapshot (`last_tick_at`, `last_success_at`, `operations`); lease-stage distinct marker `lease_error_category`; 98+ tests pass. |
| 1.3 | done | bfc12a3e, a71d55fc, c0bac954 | Post-routing SPA fallback on `router.default`; METHOD_NOT_ALLOWED 405 + `Allow` forwarding; OpenAPI/frontend contracts regenerated; validator reviewed (blocker cleared). |
| 1.4 | done | 4713cf5d | Startup sequence corrected (no stale Step 5), PostgreSQL advisory lock described; single-process topology reflected. |
| 1.5 | done | 35e46cf2, 041d783f | Canonical template `.codex/templates/audit-findings.md`, zone + taxonomy + disambiguator rules aligned; phase 01 raw locators/scope/grouping fixed; validated reports untouched. |
| 2.1 | done | 38737aee | `hide_input_in_errors=True`; nested+after-validator redaction proven; no-op DB password validator removed; guards intact. |
| 2.2 | done | 4a2fa550 | Public `requires_production_guards`; staging+production CORS gate; dev/test unchanged; model-only empty-origin construction retained; catalog regenerated. |
| 2.3 | done | 9acb5754 | Template renamed `.env.production.example`; live path anchored-ignored; rotated log untracked; `*.log.*`/`data/logs/`; tests/docs updated. |
| 2.4 | done | 51d6a65a | Missing/directory/unreadable secret warnings without path/secret; charts marked reserved/unused; credential doc corrected; catalog regenerated. |
| 2.5 | done | d53b3703 | Guarded verifier mode (real Settings/create_app, clean subprocess, synthetic creds, +/− cases, exit 2 unavailable); CI + Makefile wired; existing modes preserved. |
| 10.1 | done | a6344e4d | DB declares `max_connections=100`/`superuser_reserved_connections=3`; `ConnectionBudget` (single-process app + worker horses + startup/migration + headroom) enforced in rendered and runtime checks; default 72/97 fits, 2+2 rejected; booted PG18 evidence. |
| 10.2 | done | e3cc40f8 | nginx `security_opt: [no-new-privileges:true]`; focused compose assertion added; guide false crash claim corrected; nginx booted with the posture and served 200. |
| 10.3 | done | f1050c7f, fbb71e69 | Non-root-writable 256 MiB tmpfs at `/run/mkobi-upload-spool` (uid 100/gid 101) as `TMPDIR`, distinct from `/app/data`; `UploadSettings` spool dir/slots/capacity + capacity validator; catalog regenerated; runtime write proof. Final-validation follow-up: B07 keeps its approved artifact-volume spool but binds `UPLOAD__SPOOL_DIR` to `TMPDIR` and asserts consistency (self-verifying); b07 render test; frozen overlay hash updated. ASGI parser byte-limit/slots remain plan 07 (recorded). |
| 10.4 | done | 9ec13e81, 5ee0c9d1 | Dedicated `edge` bridge (`EDGE_SUBNET` 172.30.0.0/24); nginx static `NGINX_EDGE_IP`; app `FORWARDED_ALLOW_IPS` derives from same value; only app+nginx on `edge`; dev stays default-only/loopback; rendered + tests. Final-validation follow-up: nginx made EDGE-ONLY (removed from `default`) so egress source is deterministic and forwarded trust cannot intermittently fall back to an untrusted address; static determinism assertion added. Subnet/host-route recreation operator-gated. |
| 10.5 | done | 2e306b89 | `resolver 127.0.0.11 valid=10s` + variable upstream (API+health, original URI/query preserved); access log adds `$request_time`/`$upstream_response_time`, removes `$http_referer`, redacts temp-password path; live DNS-recovery + redaction verified; `nginx -t` ok. |
| 10.6 | done | 82977db5, 18e5ef2b | `ci-deployable-images` builds `prod`+`frontend-nginx`, `nginx -t`, read-only serve, disposable full-stack `up --wait`; daily scan builds and passes both refs to `--images` (fail-visible); Dockerfile APT provenance corrected; docs gap removed. |
| 10.7 | done | 39a914b1 | Migrator opts into structured logging via marker without full settings; JSON to stderr with timestamp/logger/service=`migrate`; SQL stdout kept clean; compose wiring; tests incl. offline parity. |
| 10.8 | done | ceada102, ec100440, 38798e5e | Typed backup target profiles (dev/prod/test); prod requires private env + off-host root (no local fallback) and not dev admin password; verified set (manifest+sha256+`COMPLETE` + atomic rename publish); prune only verified, keeps newest; `backup-age-check` RPO signal; restore refuses unverified; rehearsals stay test-stack. Host scheduler/alert receiver operator-gated. |
| 10.9 | done | 85d43705, 247da159, 2fff6ce7 | Dependency-free internal Prometheus-text exporter (queue depth, oldest age, live subscribers, scrape-up distinguishing healthy-empty vs unavailable), bounded probes, internal-only compose service; worker probe now requires the configured queue via `rq:workers:<queue>`. Alert receiver operator-gated; `/health` unchanged. |
| 10.10 | done | c879ffd0 | Holder-bound short-TTL aggregate heartbeat: non-secret holder-identity key in lockstep with the lease (write/renew/release), owner-checked write, ownership-bound read; per-op outcomes + attempt/full-success times; `/health/detailed` publishes it additively beside the local replica component (unavailable on Redis outage, local diagnostics retained); `/health` unchanged. Two-replica/turnover/partial/unavailable tests green; real test-Redis round-trip verified. |
| 10.11 | done | 1ef15ab0, 51aff1d7, 4749c27b | Active 443 (IPv4+IPv6) with HSTS + shared resolver/variable upstream + CSP/security headers; 80 returns 308 to `NGINX_PUBLIC_HOST` with `/health` kept on plain HTTP; entrypoint renders cert/key/public-host and fails fast (path-only, secret-free) when TLS is enabled and either file is absent/unreadable; compose publishes 443 and mounts operator cert/key read-only; secure refresh cookies unchanged (`APP__COOKIE_SECURE=true` prod, no HTTP session entry). Test-only self-signed cert: `nginx -t` + real TLS handshake + redirect + fail-fast verified in the pytest live tier and the CI smoke. Public cutover (real FQDN/certs/staging login-refresh rehearsal) operator-gated. |
| 10.12 | done | cd9c9524, d9232f04, dcb2f74b | PG18 production-parity CI lane (production digest, tmpfs data, asserts 100/3 + version, runs migrations + asyncpg smoke; pin unchanged, gated on plan 09); disk-reserve preflight (4 GiB default, `UPLOAD__DATA_VOLUME_RESERVE_BYTES`) on legacy+managed admission with RFC 9457 507 `INSUFFICIENT_STORAGE`, contracts regenerated; final sizing gated on 06/11. |
| 10.13 | done | (in docs pass) | OPS-029 rollback env-file and test-service-name corrections folded into the consolidated documentation pass below. |
| Docs pass | done | c8f0baa3, 33722d98 | Consolidated docs aligned to shipped code; final validation's restart/edge-trust/backup/capacity/dependency corrections applied; no generated blocks hand-edited. |
| Final validation | done | 5ee0c9d1, fbb71e69, 33722d98, 17242895, adc2882a, 5ecff3a6, 3d3369da | First pass found 2 acceptance defects (OPS-020 forwarded-trust determinism; OPS-017 B07 spool isolation) + doc drift. Fixes: nginx edge-only for deterministic attribution (5ee0c9d1); B07 spool bound to `TMPDIR` + consistency validator (fbb71e69); docs corrections (33722d98, 3d3369da); comment accuracy (17242895); CI-enforceable B07 test + portable frozen-hash guard + decoupled tmpfs size (adc2882a, 5ecff3a6). Re-validation verdict: APPROVE — OPS-020 PASS, OPS-017 PASS, docs PASS; renders + catalog + offline/contracts gates clean; container regression suites green. Operator-gated items remain: OPS-019 public TLS cutover, OPS-018/021 off-host mount + scheduler + alert receiver, OPS-025 alerting, ART-204 final sizing (06/11), TST-003 pin change (09). |

## Rebase integration note

This remediation was rebased onto `feat/react` (which carries the plan-07 external-boundary and plan-14 schema-migration work). The commit hashes recorded in the table above are the pre-rebase originals; the rebase rewrote them (content preserved; the only conflict was a `docs/SPEC.md` revision number, resolved by keeping `feat/react`'s 3.49 and numbering the deployment-runtime row 3.50). `feat/react` now contains both `7341c830` (Alembic transaction ownership) and the migrator structured-logging change in `alembic/env.py`. Post-rebase gates: compose renders (base/prod/dev/b07), config catalog, offline, and contracts checks clean; focused container suites 601 passed, 5 skipped.
