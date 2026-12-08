# Post-audit worktrees

Use one branch and worktree per row. Plan numbers and filenames match the validated audit reports. Branch names below are proposed.

**Status 2026-12-08.** Only the plans that still authorize work are linked. Seven plans this index once listed were consumed and their files were deleted by the retention pass; the table keeps them as plain text, and the consumed-plan list below names the commit that absorbed each one. A consumed plan is history, not current authorization.

| Worktree folder | Branch | Plans | Implementation scope |
| --- | --- | --- | --- |
| Deployment and runtime | `postaudit/deployment-runtime` | 01, 02, 10 (consumed; see below) | Production process model, settings guard and redaction, Compose and nginx, backups, and capacity. |
| Identity and access | `postaudit/identity-access` | [03](identity-access/03-db-concurrency-remediation-plan.md), [04](identity-access/04-authentication-remediation-plan.md), [12](identity-access/12-authorization-remediation-plan.md), [15](identity-access/15-security-baseline-remediation-plan.md) | Shared database lock and auth session, account identity, authorization, credential delivery, and Redis authentication. |
| Ingestion and artifacts | `postaudit/ingestion-artifacts` | [05](ingestion-artifacts/05-data-pipeline-remediation-plan.md), [06](ingestion-artifacts/06-file-artifacts-remediation-plan.md) | Upload acceptance, queue delivery, staging, cleanup, and atomic publication. |
| HTTP boundaries | `postaudit/http-boundaries` | [07](http-boundaries/07-external-boundary-remediation-plan.md) | Shared rate limiter and body admission. This branch owns the small-body policy and the shared admission machinery. |
| Quality and verification | `postaudit/quality-verification` | 08, 09 (consumed; see below) | DTO rules, worker cleanup work after the lifecycle changes, registry and tooling checks, and test fixtures. |
| Dashboard, charts, and performance | `postaudit/dashboard-chart-performance` | 11 (consumed; see below), [13](dashboard-chart-performance/13-client-tier-remediation-plan.md), [16](dashboard-chart-performance/16-chart-presentation-contract-remediation-plan.md) | Bounded dashboard reads, frontend contracts, filter bindings, chart rendering, and performance measurements. |
| Schema migrations | `postaudit/schema-migrations` | 14 (consumed; see below) | Reconciler index, migration-chain safeguards, and rehearsal. |

### Consumed plans

Each plan below was folded into the execution plan that owned its work, and its file was deleted with that work. The commit is the surviving record; recover the plan from git history at that commit if its detail is ever needed.

| Plan | Subject | Absorbed by | Commit |
| --- | --- | --- | --- |
| 01 | Process architecture | Deployment and runtime execution plan | `06b60eec` |
| 02 | Configuration and secrets | Deployment and runtime execution plan | `bed08d7b` |
| 08 | Code quality | Quality and verification execution plan | `12582fcd` |
| 09 | Test coverage | Quality and verification execution plan | `12582fcd` |
| 10 | Production operations | Deployment and runtime execution plan | `eceb46c5` |
| 11 | Performance | Dashboard chart performance execution plans 86 and 87 | `31fa74fa` |
| 14 | Schema migrations | Schema migrations execution plan 14a | `d930452a` |

## Integration order

Start the independent work in each branch from the same integration baseline. Merge small dependency changes as separate commits or pull requests and sync the receiving worktree before starting the dependent edit. Keep the complete plan in its assigned folder even when one work item needs an earlier merge.

1. **Deployment and HTTP boundaries.** Plan 07 lands the shared ASGI admission machinery before plan 10 integrates multipart limits, slots and parser spooling. The rate limiter can ship independently. Plans 01 and 02 establish the API process and configuration contracts before plan 10 finalizes the pool and Compose capacity settings. Sync the shared changes to `app.py` and the deployed configuration before working on overlapping sections.
2. **Identity and access.** Plan 03's approval transaction, short auth session and common administrator lock land before the corresponding changes in plans 04, 12 and 15. Land the single-issuer topology from 01 and early application and edge log redaction from 04 and 10 before the 15 cutover. Retire the legacy credential route in 04 after that cutover and the client transition. Plan 15 owns Redis authentication across the deployed stack, including the backup client's authentication settings. Plan 10 keeps ownership of backup and restore operations. Use plan 07's shared limiter contract and plan 10's trusted-peer policy for the 15 change-password gate.
3. **Ingestion and charts.** Plan 05 lands the upload-delivery boundary before 11 integrates queue admission, and the atomic publication boundary before 16 integrates filter publication. Plan 06 fixes app-to-worker staging alongside the independent parser-spool work in 10. Use plan 11 to verify shared disk and container capacity together. Start metadata reads and chart-rendering fixes before the ingestion integration. Land plan 11's filesystem offload as a small early change before plan 03's production-shaped lease test. Integrate plan 01's per-operation reconciler isolation before the lease changes and use the resulting holder contract for plan 10's shared health reporting.
4. **Quality and verification.** Land the reusable Redis fixture work in 09 early for 07 and 15. Coordinate changes in `tests/conftest.py`, the Makefile, and CI across this and the runtime and identity worktrees. Plan 05's typed worker errors precede 08's worker refactor. Land the metric-normalizer change in 08 as a focused commit before DP-212 consumes it in 05. Run the repo-wide formatting pass after the overlapping behavior changes.
5. **Migrations.** Prepare 14's index and rehearsal independently. Sequence the migration revision in 04 and the revision in 14 from the actual integrated Alembic head, and rehearse the combined chain. Keep 10's logging change to the Alembic environment independent of schema changes.

Run live upload or import scenarios that share a worker queue, database or staging volume one at a time. Use separate disposable stacks for parallel live scenarios.
