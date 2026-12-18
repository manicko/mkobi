---
id: roadmap-maintenance-quality
domain: overview
tags:
  - roadmap
  - maintenance
  - test-harness
  - quality
related:
  - roadmap
  - development-process
  - testing
  - decision-register
---

# Test environment and queue hygiene (MAINT)

## Purpose

The MAINT track carries defects **in the development environment and in the queue**, not in product
behaviour. Nothing it changes alters what a shipped surface returns; what it repairs is the
machinery that grades the product and the record that says what was graded:

- **The full test gate cannot run in one process.** The complete suite is published as a single
  command, and it does not complete as one run of that command, so a whole-suite verdict exists
  only where the limitation is recorded. The gate, its partial entry points and what each one
  measures are owned by
  [Testing - Complete and integration checks](../06-backend/testing.md#complete-and-integration-checks).
- **A test-isolation defect depends on fixture closure by accident.** A mixed-session failure is
  currently masked by the order in which fixtures happen to close rather than by the isolation the
  harness claims. The isolation contract and its SAVEPOINT pattern are owned by
  [Testing - Isolation and Migrations](../06-backend/testing.md#isolation-and-migrations), and the
  fixture that is requested rather than forced by
  [Testing - The Fixture Is Declared, Not Forced](../06-backend/testing.md#the-fixture-is-declared-not-forced).
- **The test-environment options need a product-owner decision.** More than one way to shorten the
  loop exists, and each trades coverage reach or environment fidelity for speed; choosing between
  them is not an engineering decision alone.
- **One command reference may document fewer commands than the queue uses.** A task's `tests_to_run`
  is drawn from the command reference, so a reference that publishes fewer commands than the queue
  runs lets a task name a check that the published set never lists. The join between a task and its
  commands is owned by
  [Development Process - Task lifecycle](../00-overview/development-process.md#task-lifecycle).
- **One census field is computed but never read.** The completeness census a managed reduction
  derives carries a field that no consumer reads; whether it must exist at all is a necessity
  question about that census, not an optimisation of it. The census and its derived-completeness
  rule are owned by
  [Backend Architecture - Single-pass transformation and derived completeness](../06-backend/architecture.md#single-pass-transformation-and-derived-completeness-perf-r1-perf-r2).

The rulings that bound the environment - the coverage floor's reach and the harness's ownership -
are rows of the `Testing and release` block of
[the decision register](../00-overview/decision-register.md#testing-and-release); this page cites
them and does not restate them. What the product does is owned by the domain documents: none of the
five defects above is a statement about behaviour.

This page is navigation only. It owns no state and restates no condition: milestone identity,
status, owner, review date and acceptance conditions are read from [`.ai/roadmap.yaml`](../../.ai/roadmap.yaml);
objective statements and criteria from [`.ai/objectives.yaml`](../../.ai/objectives.yaml); task
state from `.ai/tasks/`; the execution order and acceptance design from the milestone plan; and
the human view is generated into [ROADMAP.md](../ROADMAP.md).

## MAINT-01

`MAINT-01` carries the defects in the development environment and in the queue rather than in
product behaviour: the full test gate's one-process limitation, the test-isolation fixture-closure
defect, the test-environment option decision, the command-reference coverage question and one
census field's necessity. Its state, owner, review date and acceptance conditions are read at their
source:

- [`.ai/roadmap.yaml`](../../.ai/roadmap.yaml) - the `MAINT-01` row: identity, state, owner,
  `review_by` and its `accepts_when` acceptance claims, each naming a criterion of `OBJ-030`.
- [`.ai/objectives.yaml`](../../.ai/objectives.yaml) - `OBJ-030`, its scope, criteria and maintenance
  justification; the criteria the `MAINT-01` claims reference.
- [Plan 97 - Publication capacity and test environment](../../.ai/plans/97-publication-capacity-and-test-environment.md)
  - the live plan: lane order, dependency edges, fixed decisions, gates and exit criteria.
- [The generated roadmap](../ROADMAP.md) - the milestone hierarchy, open tasks and dependency edges.
- [Backend testing](../06-backend/testing.md) - the per-run test database, isolation contract and
  the complete and integration checks the harness owns.
- [Decision register - Testing and release](../00-overview/decision-register.md#testing-and-release)
  and [Performance and single-pass processing](../00-overview/decision-register.md#performance-and-single-pass-processing)
  - rulings including `PERF-R3` and `PERF-R5`.

**Scope.** `MAINT-01` owns the test harness: the gate's one-process limitation and the result a
limitation is recorded as; test isolation: the reproducer, the diagnosis and the fix or explicit
bound for the mixed-session failure; the command documentation's coverage question; and the
necessity of one census field, decided from its actual consumers. It does not own product
performance - the publication phase belongs to [`PERF-02`](r-05-dashboard-performance.md#perf-02),
and the dashboard read path and single-pass rule to
[`PERF-01`](r-05-dashboard-performance.md#perf-01) - any product contract, the task lifecycle
itself, or the derived-completeness rule the census field serves.

A **test-harness** ceiling is neither a counter-example to the no-resource-compensation rule nor a
precedent for raising one. A value raised in the test stack so that an existing gate can complete
lives in the test stack, never becomes a product envelope and closes no performance finding.
[`PERF-R3`](../00-overview/decision-register.md#performance-and-single-pass-processing) forbids the
performance reading, [`PERF-R5`](../00-overview/decision-register.md#performance-and-single-pass-processing)
records the gate-completion carve-out, and both are linked rather than restated.

## MAINT-02

`MAINT-02` is the development-infrastructure resource lifecycle milestone on the `MAINT` track. This section is navigation only; milestone state, owner, review date, acceptance conditions, objective criteria and execution order are read at their sources:

- [`.ai/roadmap.yaml`](../../.ai/roadmap.yaml) - the `MAINT-02` row: identity, state, owner, review date, plan and acceptance claims.
- [`.ai/objectives.yaml`](../../.ai/objectives.yaml) - objective `OBJ-026`, its scope and criteria.
- [Plan 108 - Development Docker resource lifecycle](../../.ai/plans/108-development-docker-resource-lifecycle.md) - the execution order, decisions, constraints, evidence and acceptance design.
- [The generated roadmap](../ROADMAP.md) - the milestone hierarchy, open tasks and dependency graph.
- [Worktree development](../11-guides/worktree-development.md), [Docker guide](../11-guides/docker.md) and [Import capacity and container resources](../11-guides/docker-capacity.md) - the operational guidance and declarative configuration contract the work updates.

## MAINT-03

`MAINT-03` is the frontend development container idle-CPU milestone on the `MAINT` track: it replaces Vite file polling through Docker Desktop's Windows FUSE mount with native Docker Compose Watch for the frontend development server. This section is navigation only; milestone state, owner, review date, acceptance conditions, objective criteria and execution order are read at their sources:

- [`.ai/roadmap.yaml`](../../.ai/roadmap.yaml) - the `MAINT-03` row: identity, state, owner, review date, plan and acceptance claims.
- [`.ai/objectives.yaml`](../../.ai/objectives.yaml) - objective `OBJ-031`, its scope, criteria and maintenance justification.
- [The generated roadmap](../ROADMAP.md) - the milestone hierarchy, open tasks and dependency graph.
- [Docker guide](../11-guides/docker.md) - the hot-reload and dev-image operational guidance the work updates.

`MAINT-03` is accepted: its plan, its done records (`495`, `496`, `497`, `498`) and its validation report are purged, and the archive row at `docs/roadmap/archive/2026.md` plus the dependency receipts keep every retired id and the pre-deletion revision `3d5f0c9a` resolvable. Its outcome is recorded once in `OBJ-031`, and the ruling it rests on is row `DEV-1` in the decision register.

## Navigation

- [Roadmap entry point](../ROADMAP.md) - the generated view for every current milestone.
- [Development process](../00-overview/development-process.md) - artifacts, lifecycle, retention and
  the checks contract.
- [Backend testing](../06-backend/testing.md) - the per-run test database and staging-root model the
  suite relies on.
