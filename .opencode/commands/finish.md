---
description: Integrate a committed worktree, then remove it only after user confirmation
subagent: false
---

Finish the current mkobi worktree. Target branch is `$1`.

Load the `worktree-finish` skill with the skill tool and follow it exactly. It
owns the procedure, the confirmation gates and the removal ordering; do not
duplicate or shortcut them.

If `$1` is empty, ask for the target branch and stop until answered.
