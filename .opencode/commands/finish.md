---
description: Integrate a committed worktree and prepare it for OpenCode removal
subagent: false
---

Finish the current mkobi worktree. The explicit local target branch is `$1`.
If no target was supplied, ask for it before running any changes. Confirm the
current directory, current branch, and Git status. Leave uncommitted changes
for the user to review. Do not stage, commit, push or force-delete anything.

Run `pwsh -NoProfile -NonInteractive -File ./Makefile.ps1 worktree-finish <target>`
with the explicit branch as one literal argument. Stop on failure and report
the failed stage. On success, record the original worktree path and source
branch and request an OpenCode session move to the target checkout using the
native session move tool if available. Verify the destination is the checkout
holding the requested target branch. If it is unavailable, ask the user to
move the session in Desktop or open a separate session at the target checkout.

End this turn before cleanup of the Git directory. The move takes effect at a
session boundary. In the next turn, only after the session is outside the
original worktree and its terminals are closed, use OpenCode's native worktree
removal without force, or give the user the corresponding Desktop action.
After OpenCode confirms removal, from the primary checkout run
`pwsh -NoProfile -NonInteractive -File ./Makefile.ps1 worktree-purge <source-branch>`
with the recorded source branch as one literal argument. It deletes the branch
only when the recorded integration evidence still matches the exact tip, and a
refusal leaves the branch available. Never force-delete the branch yourself and
never use Worktrunk to remove a worktree managed by OpenCode.
