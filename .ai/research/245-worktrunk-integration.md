# 245 - Worktrunk and OpenCode on Windows

The integrated proof of concept uses Worktrunk `0.83.0` and the `2.4.3` CLI
bundled with OpenCode Desktop. The private OpenCode runtime loaded the official
project-local Worktrunk plugin and created two named branches under the test
project's `.worktrees`. Both API responses returned HTTP 200 with the real
task 246 Makefile's generated `.env` already in place. No separate `wt switch`
was needed for either request.

| Operation | What runs |
| --- | --- |
| Create through the OpenCode runtime | The loaded plugin selects the Worktrunk strategy. Worktrunk creates the branch and invokes the approved foreground `pre-start` hook. The full hook calls `Makefile.ps1 init`. |
| Retry provisioning | Run `git-wt hook pre-start` from the existing worktree or re-run `Makefile.ps1 init` there. The first-phase Windows probe confirmed that a failed pre-start preserves the worktree. |
| Merge with Worktrunk checks | Invoke `git-wt merge` when Worktrunk should own squash, check gating and removal. A configured `pre-merge` can call the existing Makefile checks. Desktop merge invoking that route remains unverified. |
| Remove | `git-wt remove --foreground` ran `fullclean --yes` in `pre-remove`, even with an invalid worktree `.env`. Worktrunk removed the worktree and its already-integrated branch. The neighboring test stack continued running. |
| Provision `.env` | `copy-ignored` copies an existing file. The Makefile generates and validates the local values and owns the worktree's runtime identity. |

The PoC uses `git-wt.exe` explicitly to avoid the Windows Terminal `wt.exe`
alias. Hook approvals are written to a disposable file. A change to a hook
command requires fresh approval, including the change from the probe's
`init --skip-deps` to full `init`.

Use the [integrated replay instructions](worktree-development/README.md), the
[2.4.3 integrated result](../tmp/worktree-evaluation-84/integrated-20261205-130614-212/evidence.json)
and
the [original Worktrunk report](../tmp/worktree-evaluation-84/245-worktrunk/.ai/research/245-worktrunk-integration.md)
for CLI merge, conflict, hook timing, path handling and `copy-ignored`
evidence. The Desktop UI, external worktree refresh and merge through the UI
remain open. References: [Worktrunk agent integration](https://worktrunk.dev/claude-code/),
[lifecycle hooks](https://worktrunk.dev/hook/) and
[copy-ignored](https://worktrunk.dev/step/#wt-step-copy-ignored).
