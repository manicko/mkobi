# Test improvement execution

This ledger tracks implementation of the [phased test improvement plan](../audit/tests/08-test-improvement-plan.md). Existing Theiss candidate evidence remains attributable to its recorded revision. Repository-wide workflow milestones have independent acceptance. [Roadmap](codex/theiss-roadmap.md).

| Block | Prerequisite | Status and evidence |
| --- | --- | --- |
| 0 · Baseline and scoped recipes | Existing audit | Backend and frontend baselines are recorded. The initial fast slices establish feasibility. Representative workload sampling remains part of rollout. |
| 1 · Local commands and full gate | Baseline | [099](../tasks/done/099-publish-focused-test-commands_DONE.yaml) verified the fast entry points, coverage success and below-floor failure, and readiness failure propagation. Codex owns local candidate verification until a hosted runner is confirmed. Full covered candidate verification remains open. |
| 2 · Test quality and isolation | Relevant baseline and task contracts | Prior frontend recovery is recorded in 059. [100](../tasks/done/100-strengthen-test-contracts_DONE.yaml) passed 395 backend checks and 28 frontend checks. [101](../tasks/todo/101-isolate-handoff-and-batch-tests.yaml) covers owned fixtures and real lock proofs. [102](../tasks/todo/102-qualify-worker-test-resources.yaml) qualifies worker ownership before service-backed parallelism. |
| 3 · Benchmarks and fixture optimization | Relevant isolation and test repairs | Compare matched samples. Keep defaults where a measurable, equivalent candidate has not been established. |
| 4 · Shadow and adopt PR feedback | Fast commands and authoritative complete gate | Requires an owned runner and representative same-revision evidence. |
