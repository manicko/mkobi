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
  [Testing → Complete and integration checks](../06-backend/testing.md#complete-and-integration-checks).
- **A test-isolation defect depends on fixture closure by accident.** A mixed-session failure is
  currently masked by the order in which fixtures happen to close rather than by the isolation the
  harness claims. The isolation contract and its SAVEPOINT pattern are owned by
  [Testing → Isolation and Migrations](../06-backend/testing.md#isolation-and-migrations), and the
  fixture that is requested rather than forced by
  [Testing → The Fixture Is Declared, Not Forced](../06-backend/testing.md#the-fixture-is-declared-not-forced).
- **The test-environment options need a product-owner decision.** More than one way to shorten the
  loop exists, and each trades coverage reach or environment fidelity for speed; choosing between
  them is not an engineering decision alone.
- **One command reference may document fewer commands than the queue uses.** A task's `tests_to_run`
  is drawn from the command reference, so a reference that publishes fewer commands than the queue
  runs lets a task name a check that the published set never lists. The join between a task and its
  commands is owned by
  [Development Process → Task lifecycle](../00-overview/development-process.md#task-lifecycle).
- **One census field is computed but never read.** The completeness census a managed reduction
  derives carries a field that no consumer reads; whether it must exist at all is a necessity
  question about that census, not an optimisation of it. The census and its derived-completeness
  rule are owned by
  [Backend Architecture → Single-pass transformation and derived completeness](../06-backend/architecture.md#single-pass-transformation-and-derived-completeness-perf-r1-perf-r2).

The rulings that bound the environment — the coverage floor's reach and the harness's ownership — are
rows of the `Testing and release` block of
[the decision register](../00-overview/decision-register.md#testing-and-release); this page cites them
and does not restate them. What the product does is owned by the domain documents: none of the five
defects above is a statement about behaviour.

## MAINT-01

| ID | Milestone | Status | Owner | Accepts when | Evidence | Reviewed |
| --- | --- | --- | --- | --- | --- | --- |
| MAINT-01 | Test environment and queue hygiene | planned | tech-lead | 6 conditions, listed below | pending | pending |

Track `maint`. The row above mirrors `.ai/roadmap.yaml` (id, title, status and owner); the registry
wins on any disagreement. The milestone is registered at `planned`, and the plan it executes under is
named in [Plan](#plan).

**Accepts when** all of the following hold:

- The full test gate runs in the shipped test container, or the limitation is resolved and its
  resulting command recorded, or the residual is bounded with evidence and a named owner
- The test-isolation defect carries a recorded reproducer, a diagnosis, and a fix or an explicit
  bound, and the mixed-session failure no longer depends on fixture closure by accident
- The test-environment optimisation options are researched, a product-owner decision is recorded,
  and the chosen option is applied or explicitly deferred with that decision named
- The `commands.md` documentation defect is verified against the source of truth and corrected, or
  closed with the stated reason it is not a defect
- The necessity of `_ScopeCensus.covered_facts` is decided from its actual consumers and the
  decision is applied, not left as a dead field with no ruling
- Every delivered task is backed by evidence at a pinned revision, and no limit, cap or timeout is
  raised as a substitute for a fix

### Plan

[The publication capacity and test environment plan](../../.ai/plans/97-publication-capacity-and-test-environment.md)
carries the lane order and the dependency edges that fix it, the decisions settled before dispatch,
the gates each lane is judged by and the exit criteria this milestone is accepted against. Task state
lives in the task files and is joined to this milestone through `roadmap_milestone`, so this page
carries no task status, no count of what remains and no evidence link. Acceptance is the maintainer's
gate and is decided at a pinned revision, not by registration.

### Scope

| Owned by `MAINT-01` | Not owned by `MAINT-01` |
| --- | --- |
| The test harness: the gate's one-process limitation and the result a limitation is recorded as. | Product performance — the publication phase belongs to [`PERF-02`](r-05-dashboard-performance.md#perf-02), the dashboard read path and the single-pass rule to [`PERF-01`](r-05-dashboard-performance.md#perf-01). |
| Test isolation: the reproducer, the diagnosis and the fix or the explicit bound for the mixed-session failure. | Any product contract: what a gate grades may be made runnable here, never redefined here. |
| Command documentation: whether the published command set covers what the queue runs. | The task lifecycle itself, including where task state lives and how it joins a milestone (owned by [Development Process](../00-overview/development-process.md#task-lifecycle)). |
| The necessity of one census field, decided from its actual consumers. | The derived-completeness rule the field serves (owned by [Backend Architecture](../06-backend/architecture.md#single-pass-transformation-and-derived-completeness-perf-r1-perf-r2) and `PERF-R2`). |

A passing gate is the point of the milestone, not a claim it may make about the product: the
conditions ask for a gate that runs, an isolation defect that is explained, a decision that is
written down and a dead field that is ruled on. None of them is satisfied by raising a limit, a cap
or a timeout in place of the fix.

A **test-harness** ceiling is neither a counter-example to that rule nor a precedent for raising one.
The task in this batch that raises the test container's memory does so under an explicit maintainer
decision, and what the resource buys is a gate that can complete at all, not a shorter run: the value
lives in the test stack, never becomes a product envelope and closes no performance finding.
[`PERF-R3`](../00-overview/decision-register.md#performance-and-single-pass-processing) is the
ruling that forbids the performance reading, and it is linked rather than restated.
