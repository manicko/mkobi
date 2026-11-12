---
phase: 04-modern-testing-practices
executed: 2026-11-12
executor: researcher
problems-only: true
findings: 4
by-severity:
  CRITICAL: 0
  HIGH: 1
  MEDIUM: 3
  LOW: 0
---

# Phase 04 — Findings

## Summary

Official runner documentation and published engineering research were evaluated against the repository's FastAPI, PostgreSQL, Redis and React/Vitest paths. This was a documentation and applicability analysis. The strongest match is an explicit fast local loop backed by a complete automated validation run. Performance estimates for worker tuning, fixture changes and coverage remain hypotheses until compared with the repository's measured baseline.

## Findings

### PRACTICE-001 — A full-run default makes ordinary feedback wait for unrelated tests

**Severity** — HIGH

**Zone** — "Developer feedback and continuous validation"

**Observation** — Backend `test` selects every non-release case and the repository has no named service-free or risk-based backend check. The frontend offers watch mode, while its named non-watch test command requests coverage.

**Evidence** — `Makefile.ps1`, `pyproject.toml` and `frontend/package.json`. Google's published CI study describes separate presubmit selection and broader validation, and its documented process expands presubmit scope for widely used libraries. Pytest supports paths, node IDs and strict markers. Vitest v4 documents filename filters, `related` and `--changed`. [Google CI study](https://research.google/pubs/techniques-for-improving-regression-testing-in-continuous-integration-development-environments/) · [Google Cloud change process](https://docs.cloud.google.com/docs/cloud-approach-to-change) · [Pytest markers and selection](https://docs.pytest.org/en/latest/example/markers.html) · [Vitest v4 CLI](https://v4.vitest.dev/guide/cli)

**Consequence** — Every contributor using the named default for a local edit pays the full regression cost. Neither Python filename heuristics nor the frontend import graph describe every cross-layer contract, since package JSON, migrations, role grants and HTTP conventions cross static import boundaries.

**Recommendation** — Publish a fast local command and explicit feature-zone selections. Run a focused PR feedback job first and keep full validation required at the integration boundary. Start with a reviewed path-to-zone mapping, a small always-run smoke set and an escalation list for shared auth/config, DB migrations, lockfiles, framework fixtures, API contracts and unrecognized inputs. Compare every selected run with a full run at the same commit during a shadow period. Use Vitest change selection locally, and treat it as a candidate PR optimization only after the shadow comparison.

### PRACTICE-002 — Parallel speedups depend on ownership and measured worker limits

**Severity** — MEDIUM

**Zone** — "Runner scheduling"

**Observation** — The Python test dependency set already includes xdist and uses worker-specific DB names. Each DB-backed worker still recreates and migrates its own database, while an explicitly shared run token points staging at the same directory. Vitest already runs files in parallel and the repo records latency spikes under 15 forked workers.

**Evidence** — `tests/conftest.py`, `pyproject.toml`, and `frontend/vite.config.ts`. xdist exposes process IDs and separate scheduling strategies. Vitest documents the CPU and memory trade-off of file workers. [xdist worker identity and session fixtures](https://pytest-xdist.readthedocs.io/en/latest/how-to.html) · [xdist distribution](https://pytest-xdist.readthedocs.io/en/latest/distribution.html) · [Vitest v4 file parallelism](https://v4.vitest.dev/guide/parallelism)

**Consequence** — Setting both runners to use all CPUs has no demonstrated benefit on this stack. Repeated DB bootstrap, shared Redis or filesystem state, Docker memory limits and frontend concurrency can turn extra workers into queueing or inconsistent verdicts.

**Recommendation** — Start an opt-in Python trial with a small fixed worker count on verified disposable resources. Compare serial, two and four workers with `--dist loadfile` and compare a work-stealing run if file imbalance dominates and tests are proven independent. Explicitly compare inventory, outcomes, cleanup, CPU/memory and DB connection count. Separately sweep bounded Vitest worker counts using representative cold and warm runs. Retain per-file Vitest isolation and avoid running heavy gates concurrently on a single host until measured.

### PRACTICE-003 — A broader shared DB fixture could hide real commit behavior

**Severity** — MEDIUM

**Zone** — "Database fixture isolation"

**Observation** — The common SQLAlchemy function fixture uses a SAVEPOINT with a listener. Its documentation states that committed rows may persist, so tests that commit still own cleanup. The test engine uses `NullPool` and the session schema is rebuilt per process.

**Evidence** — `tests/conftest.py` fixtures `async_db_session`, `async_test_engine`, `setup_test_database` and `docs/06-backend/testing.md`. SQLAlchemy documents binding a test session to an externally managed transaction with `join_transaction_mode="create_savepoint"`. PostgreSQL supports copying a prepared database template under documented connection and permissions constraints. [SQLAlchemy test transactions](https://docs.sqlalchemy.org/en/20/orm/session_transaction.html#joining-a-session-into-an-external-transaction-such-as-for-test-suites) · [PostgreSQL 18 template databases](https://www.postgresql.org/docs/18/manage-ag-templatedbs.html) · [Pytest fixture scopes](https://docs.pytest.org/en/latest/how-to/fixtures.html)

**Consequence** — Session-wide mutable seeds can expose state between tests. A single outer transaction would change visibility to separate worker connections, advisory locks, concurrency and other true-commit tests.

**Recommendation** — First profile seed, hash, connection and migration cost separately. Trial external-transaction rollback only for tests whose code can stay on one connection, and keep a real-commit lane for worker, migration, race and visibility contracts. Keep function-scoped cleanup until the replacement proves isolation. Consider a disposable migrated template only if measured schema work limits speedup, key it to the migration tree plus database image and grants, and preserve a fresh migration lane.

### PRACTICE-004 — Selected runs and independent shards need distinct coverage handling

**Severity** — MEDIUM

**Zone** — "Coverage and continuous validation"

**Observation** — Backend coverage has a 65% repository floor. Vitest covers the full source include and applies repository-wide metric floors. Neither repository command defines a per-shard report or merge contract.

**Evidence** — `pyproject.toml` and `frontend/vite.config.ts`. pytest-cov documents combined worker coverage for xdist load mode. Coverage.py combines raw datasets by source paths. Vitest documents that changed coverage has a narrower denominator. GitHub documents that a path-skipped required workflow can remain pending. [pytest-cov distributed testing](https://pytest-cov.readthedocs.io/en/latest/xdist.html) · [Coverage.py combine](https://coverage.readthedocs.io/en/latest/commands/cmd_combine.html) · [Vitest v4 CLI](https://v4.vitest.dev/guide/cli) · [GitHub required-check troubleshooting](https://docs.github.com/en/pull-requests/how-tos/merge-and-close-pull-requests/troubleshooting-required-status-checks)

**Consequence** — Applying whole-repository floors to individual selected jobs or shards changes the meaning of the result. Changing where a required workflow starts can also leave the integration decision without the expected status.

**Recommendation** — Keep routine local runs coverage-free and retain full-coverage floors on the complete validation lane. For independent CI shards, require a complete artifact set from one revision, merge raw reports, verify stable path identity, then apply thresholds once. Expose one unconditional status for the integration decision if the chosen CI provider uses required checks. Measure dependency install time separately and cache immutable downloads keyed by lockfile, runtime and platform only if setup is material.

## Distribution

The findings cover developer feedback, worker scheduling, DB fixtures and coverage. Developer feedback offers the first opportunity to remove repeated full-suite time from ordinary work without changing test behavior.

## Cross-Finding Analysis

PRACTICE-001 and PRACTICE-004 share the need to define scope separately from the complete validation verdict. PRACTICE-002 and PRACTICE-003 share the requirement that faster scheduling preserve ownership and commit visibility.

## Roadmap

1. Measure the full path, a reviewed fast subset and the cost of coverage independently. Publish the scoped local commands once their dependency and timing budgets are verified. This addresses PRACTICE-001.
2. Shadow focused PR results with full same-revision results and introduce one complete validation verdict. Require every mapped high-risk regression to appear in a relevant selected lane and retain full runs for unmapped changes. This addresses PRACTICE-001 and PRACTICE-004.
3. Check per-worker ownership, then trial bounded backend and frontend concurrency. Preserve serial reproducibility and record verdict parity before promoting a candidate. This addresses PRACTICE-002.
4. Modify only fixture phases shown to dominate runtime. Validate transaction semantics, role grants, migration drift, cleanup and cross-connection visibility before changing the defaults. This addresses PRACTICE-003.

## Rollout Safety

Keep the full serial gate available while new jobs run in shadow. If the focused job misses a meaningful full-gate failure, expand its mapping and retest the original change. If parallelism changes a verdict, leaks scratch data or raises flakiness, revert the scheduling change and reproduce against the same test resources serially. Run fresh schema and installed-wheel verification on explicit integration or release triggers.

## Appendices

### Applicability and confidence

| Candidate | Confidence | Evidence or prerequisite |
| --- | --- | --- |
| Named local selectors and full automated validation | High | Current pytest and Vitest capabilities plus the verified absence of a named backend fast lane. |
| Vitest Node environment for proven non-DOM tests | Medium | The existing config uses global jsdom, including for pure modules. Verify per-file setup and globals before changing environment. Compare transform, import, environment, setup and test time with the v4 runner. [Vitest v4 environments](https://v4.vitest.dev/guide/environment) · [Vitest v4 profiling](https://v4.vitest.dev/guide/profiling-test-performance) |
| Bounded parallelism | High for tool capability, medium for performance | Existing tools are sufficient. Resource ownership and throughput must be measured on the target runner. |
| Per-worker migrated template or pooling | Low for current need | Only consider after DB bootstrap or connection time is confirmed as material. |
| Dependency-download caching | Medium when setup dominates | The repo uses `uv.lock` and npm lockfiles. Do not cache mutable DB/Redis data or artifacts from unrelated revisions. [uv CI guide](https://docs.astral.sh/uv/guides/integration/github/) · [GitHub dependency caching](https://docs.github.com/en/actions/reference/workflows-and-actions/dependency-caching) |
| Learned regression test prediction | Low | Large-scale evidence depends on historical change and failure data and does not transfer an expected recall to this repository. A reviewed mapping is cheaper to validate and explain. [Google selection evaluation](https://research.google/pubs/assessing-transition-based-test-selection-algorithms-at-google/) · [Meta predictive selection](https://engineering.fb.com/2018/11/21/developer-tools/predictive-test-selection/) |
