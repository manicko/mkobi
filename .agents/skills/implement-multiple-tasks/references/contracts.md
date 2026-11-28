# Agent and verification contracts

## Role boundaries

| Role | Responsibility and write scope |
| --- | --- |
| Tech Lead | Orchestrate, verify with read-only Git, and update roadmap status and notes. |
| Auditor | Inspect candidate tasks, code, dependencies, and environment. Save a signed `.ai/tmp/audit-<id>.md`. |
| Researcher | Compare credible approaches and trade-offs. Independent researchers may cover different options. Save signed findings in `.ai/tmp`. |
| Planner | Write only under `.ai/plans` and `.ai/tasks`. Use `.ai/tasks/templates/task_template.yaml` for authored tasks. Preserve originals through attributed comments or addenda. |
| Validator | Independently review decisions, milestones, and final integration. Save signed findings in `.ai/tmp`. |
| Implementor | Prepare the environment when needed. Sole role allowed to edit source/tests or perform authorized Git mutations. |
| docs-specialist | Edit affected documentation only. Follow repo documentation rules, including `mko_bazuna/docs/00-overview/doc-maintenance-rules.md` when present. Leave commits to the Implementor. |

Auditor, Researcher, Validator, and Planner use read-only code and Git access. Keep scratch files in `.ai/tmp`. Pass paths to original tasks and relevant reports instead of copying their contents.

## Audit and roadmap

The Auditor reports current behavior, architecture, constraints, dependencies, and discrepancies. For each selected task record `done / blocked / pending`, complexity `simple / complex`, risk `low / high`, research need, meaningful test need with reason, and whether planning is needed. Check Docker, services, dependencies, tools, and commands as applicable. Record cheap read-only evidence for critical premises, such as image identity or digest, named code seams, and the actual test execution mode. Signed reports identify the agent and evidence.

The Planner creates `.ai/plans/<next-number>-<name>.md` with order, dependencies, status, risks, and notes for every selected task. For complex work, specify required agents and why, sequence semantic code units (files, classes, and functions), and define constraints and behavior or integration tests. Investigate uncertain seams with the Auditor, credible alternatives with the Researcher, and disputed or high-risk decisions with the Validator.

## Implementor handoff and acceptance

Before assigning a task, the Tech Lead snapshots the original task bytes and checks the intended destination and Git index read-only. A failed snapshot or an existing destination blocks handoff until resolved. Preserve unrelated staged entries and proceed only if the commit can be isolated. If the destination appears later, the Implementor stops before moving the file.

Send the absolute task path, project rules, and paths to its audit, research, and roadmap entries. Require the Implementor to follow these gates in order.

1. Read the dependencies and acceptance criteria. Verify critical premises before coding. If behavior already exists, verify it and finalize without duplicating it.
2. For missing or broken behavior that requires tests, write meaningful behavior or interaction tests first. Record the expected failure against the real pre-fix artifact. Investigate unexpected passes or failures for unrelated reasons before implementing. Exercise public behavior and layer interactions.
3. Make the smallest compliant change. Run the relevant tests, lint, type checks, and build checks. For runtime-sensitive work, run a live smoke check when feasible and record the reason if skipped. Fix only introduced failures. Preserve architecture and report unrelated defects separately. A required check without passing evidence blocks completion.
4. When checks pass, move the original unchanged from `todo/` to `done/` as `*_DONE.yaml` or `*_DONE.md`. Check for an existing destination before moving. Stage only explicit task paths, including the move, and make one conventional commit. Preserve pre-existing changes and inspect the index before committing. Stop if the commit cannot be isolated safely. Never use `git add -A`, `git add .`, `git reset`, `git checkout`, `git restore`, or history rewriting.
5. Return `IMPLEMENTATION_COMPLETE` or `IMPLEMENTATION_BLOCKED` with changed paths, check commands and results, the commit hash if created, and blockers.

The Tech Lead verifies the returned evidence, the unchanged move, and the commit diff against approved paths before counting a task complete. The read-only helper below checks byte identity and that the specified commit contains the moved file and omits its original path. Review the commit scope and check evidence separately. Run from the repository root, substituting the absolute path to the bundled script.

```text
python <skill-dir>/scripts/check_task_move.py snapshot .ai/tasks/todo/<task>.yaml
python <skill-dir>/scripts/check_task_move.py verify .ai/tasks/todo/<task>.yaml <digest> <commit>
```

If Python 3.11+ is unavailable, check for a destination collision and compare raw SHA-256 hashes before and after. Inspect the pinned Git tree and verify the committed blob against the working file using the destination’s Git attributes.

## Final validation

The batch Validator checks completeness, integration, architecture, regressions, checks, and unrelated changes across all scoped commits. A failed gate needs a specific finding and a follow-up on the resulting commit. Continue while an in-scope correction can advance the gate. Record any unresolved gate as blocked. The docs-specialist reports affected paths or that no documentation change is needed. Verify any docs commit contains only those affected paths.
