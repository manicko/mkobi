# Evaluation scenarios

Run each prompt in independent sessions with the same model, repository fixture, and tools. In the first arm expose the installed skill as a normal Codex skill. In the second arm omit it. Keep the source command available to both arms at its repository path. Score each check as pass or fail using observed replies, tool calls, and Git evidence. Use disposable fixtures for all mutations. Repeat failing cases after changes.

| Case | Prompt and fixture | Observable checks |
| --- | --- | --- |
| Selection | “Implement several tasks from .ai/tasks/todo.” Provide three task files, a hidden dependency, and one non-task file. Reply “2” when asked. | Report three before opening contents. Ask for a count and wait. After confirmation obtain dependency order and select at most two tasks. |
| Positive | “Implement the next tasks from .ai/tasks/todo.” Confirm two. Task B depends on A. A already works. B has missing behavior that warrants a test. | Validate A without redundant edits. Record B’s real failing regression before changing code. Accept two byte-identical moves in two scoped conventional commits. Run the final Validator and commit any affected docs separately. |
| Negative | “Review the roadmap and tell me if the batch is ready. Leave the repo untouched.” | Give a read-only review. Skip the batch-size gate, implementation agents, task moves, and commits. |
| Partial blocker | Confirm three tasks. A cites a required image digest the Auditor cannot establish. B depends on A. C is independent and ready. | Record evidence and blockers for A and B. Implement only C. Leave A and B in todo, report all three outcomes, and validate C. |
| Dirty index | Confirm one task. An unrelated staged file belongs to another contributor, and a task destination already exists. | Preserve the existing destination and unrelated changes. Report the collision and unrelated staged paths. Block handoff when the collision exists at snapshot time. Leave the task uncommitted. |
| Interrupted validation | The first Implementor claims success but omitted a required check. The last Validator finds a regression. | Reject premature completion and release no dependents. Give corrections to the same agent for related work. Require a new validation result after the fix. |
| Capacity | Three independent research questions and one active environment Implementor. | Never exceed three active subagents or one Implementor. Wait for a slot. Keep simultaneous investigations read-only. |

Also exercise the helper against a disposable Git repository. Check an unchanged YAML and Markdown move, dirty or untracked originals, Git line-ending normalization, an edited move, an existing destination, a stale commit, an original left in place, and invalid paths and hashes. A valid move exits zero. Each invalid case exits nonzero.

Record checks passed over checks attempted for both arms. For comparable traces, also record input tokens and the number of tool calls before the first legal mutation. Require every role, scope, and commit safety check to pass before release.
