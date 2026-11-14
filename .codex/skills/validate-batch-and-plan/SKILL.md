---
name: validate-batch-and-plan
description: Validate delivered work, execute ready Codex checks, and advance existing roadmap gates before planning follow-ups.
---

# Validate a batch and plan the next one

1. Compare the delivered work with the plan, task criteria, revision and evidence. At the start of each review, scan every open MVP gate, including in-progress gates outside the delivered batch. Identify the next unfinished action on each branch, its owner, and what that action itself needs to run.
2. Run each ready Codex action in this review, even when a sibling check or the overall gate is waiting on implementation. If Codex can stage a required fixture or restore a test environment, do that as part of the check. Stage and consume expiring handoffs in the same session. Record the result and tested revision, then reevaluate dependencies and run newly ready Codex actions.
3. Accept each task or gate when its prerequisites and criteria pass. Update the roadmap and immediately walk downstream dependencies. Run newly ready Codex checks and hand ready implementation work to its assigned owner. Repeat until every remaining action has a named owner and no Codex check can run. Record the specific missing input or failed criterion for each blocked gate.
4. Before planning follow-ups or ending the review, account for every Codex action from the scan with a verified result or a concrete blocker and its owner. Run any remaining ready action. Reopen or reuse existing tasks first. Assign code fixes to the implementor, creating a new task only for an uncovered gap. Link it to its milestone and specify the evidence required.
5. Synchronize the task records and roadmap with verified outcomes, the next action and its owner. Check statuses, links and dependencies before handoff.
6. Update the Mermaid graph at each acceptance: remove completed tasks and accepted gates from the active view, preserving their evidence and dependency history in the roadmap. Label remaining nodes with owner and status. Draw arrows from prerequisite to dependent, using dashed arrows for roadmap gates and solid arrows for task dependencies. Include the current graph in the final response.
