# 244 - Native OpenCode worktrees on Windows

The API proof of concept uses the `2.4.3` CLI bundled with the installed
OpenCode Desktop `2.4.3` and the Makefile candidate from task 246. It starts a
temporary loopback server with an isolated database. The shared Desktop window
was minimized on an unrelated session when inspected. Its UI lifecycle and
first agent command remain open.

| Case | Observed result |
| --- | --- |
| Create two worktrees, including a name with spaces | Both API calls returned HTTP 200. The directories were under the disposable project's `.worktrees`. Git reported detached HEAD in both. |
| Provision on startup | The project's `commands.start` ran `Makefile.ps1 init --skip-deps`. The environment and isolated stack identity were present when each API request returned. |
| Failure and retry | An invalid Makefile argument exited 2. Both create requests returned HTTP 400. Git retained the original directory and a second directory with a `-2` suffix. |
| Squash and conflict in Git | A commit from the first detached worktree was squashed into disposable `main`. The second worktree produced an add/add conflict. `git merge --abort` restored clean `main` and preserved the second commit. |
| Remove safely | Run the candidate's `fullclean --yes` from the owned worktree before removing it. Native automatic pre-removal cleanup still needs a demonstrated lifecycle hook. |

Use `pwsh -NoProfile -NonInteractive -File ./Makefile.ps1 init` for the full
startup path. The probe's `--skip-deps` flag keeps the small synthetic Git
repositories independent of project dependencies. Desktop merge and check
gating, refresh and first-command behavior are still open. Preserve failed or
dirty worktrees during this examination.

Replay with [the integrated probe](worktree-development/Invoke-IntegratedProbe.ps1)
and its [instructions](worktree-development/README.md). See the
[2.4.3 integrated result](../tmp/worktree-evaluation-84/integrated-20261205-130614-212/evidence.json)
[and Git merge result](../tmp/worktree-evaluation-84/integrated-20261205-130614-212/native-git-merge.json).
See the original
[2.4.2 CLI research](../tmp/worktree-evaluation-84/244-native/.ai/research/244-opencode-native-worktrees.md)
for Git paths, tracked and ignored files, and the original evidence inventory.
Reference: [OpenCode worktree configuration](https://opencode.ai/docs/config/#worktrees).
