---
description: Integrate a committed worktree, then remove it only after user confirmation
subagent: false
---

Finish the current mkobi worktree. Target branch is `$1`.
The process SSOT is docs/11-guides/worktree-development.md; if this command and
the guide disagree, the guide wins.

Verify before acting and stop on any failure:
- cwd is a linked worktree, not the primary checkout.
- `git status --porcelain` is empty. Never stage, commit, push, merge, rebase,
  reset, or force anything.
- A source branch is attached. If detached, run
  `pwsh -NoProfile -NonInteractive -File ./Makefile.ps1 worktree-init` once and
  re-check; do not invent a branch name.
- Target is an existing local branch and differs from the source. If `$1` is
  empty, ask and wait. If it is not `feat/react`, confirm it first.
Record `git rev-parse HEAD` and `git rev-parse <target>` before integrating.

Run exactly:
  pwsh -NoProfile -NonInteractive -File ./Makefile.ps1 worktree-finish <target>

The command prints a named stage line for every start and outcome
(`worktree-finish stage=<stage> result=<result> exit=<code>`). The stages are:

  rebase -> check -> test -> push (fast-forward target) -> evidence -> fullclean

On the not-ancestor path it rebases without hooks (`git-wt step rebase -- <target>`),
runs `check` and then the full Python `test` suite on the rebased tip, and only
then fast-forwards the target (`git-wt step push -- <target>`). The gate takes
~30+ minutes; a cut-off run is not a pass. If the source tip is already an
ancestor of the target, nothing is being integrated and the post-integration
gate is skipped; the command records evidence and runs `fullclean` as usual.

Map the exit code to the failed stage before doing anything else:
- `1` precondition refusal (usage, linked worktree, attached branch, same
  branch, missing target, dirty tree, or an ancestry check that returned
  neither true nor false): fix nothing by force; report and stop.
- `10` rebase failed or left a conflict: the source is left in the rebase or
  conflict for the operator; the target is unchanged; no gate, evidence or
  fullclean ran. Report and stop.
- `11` `check` failed on the rebased tip: the source is left rebased, the
  target is unchanged, and no evidence or fullclean ran; stacks may remain.
  Report the named gate and stop.
- `12` full Python `test` failed on the rebased tip: same side effects as `11`.
  Report and stop.
- `13` push refused or failed (target moved ahead, HEAD changed during the gate,
  or push error): the target is untouched; no evidence or fullclean ran. Report
  and stop.
- `14` evidence recording failed after the push: the target moved and no
  fullclean ran; rerunning `worktree-finish` recovers through the
  already-ancestor path. Report and stop.
- `15` fullclean failed after integration and evidence: retry
  `pwsh -NoProfile -NonInteractive -File ./Makefile.ps1 fullclean --yes --worktree-only`
  once, then stop and report if it still exits non-zero. The retry-once rule
  applies only to exit `15`.
- Hook-approval refusal applies only to a manual `git-wt merge`; `worktree-finish`
  does not invoke hooks (`git-wt step rebase`/`step push` run no hooks). Never
  pass `--no-hooks` to a manual merge.

On success the source branch was rebased onto the target, `check` and the full
Python `test` suite passed on the rebased tip, and the target fast-forwarded (no
merge commit or squash, so the source branch's individual commits are
preserved; the rebase and gate are skipped when the source tip is already an
ancestor) and the worktree was kept. Report the source tip, the
target's before/after tips, the evidence ref
`refs/mkobi/integrated/<sanitized-branch>` and the JSON record under
`<primary-checkout>/.ai/tmp/worktree-integration/`; `<sanitized-branch>` replaces
`/` with `-`.

Then ask the user, with the question tool, before removing anything:
1. "Remove this worktree?" Options: "Remove worktree and purge branch
   (Recommended)", "Remove worktree, keep branch", "Keep both".
2. If removal is chosen: "Where should this session switch to before removal?"
   List every checkout from `git worktree list --porcelain` except the source,
   with path and branch; mark the checkout holding the target branch as default.
State that removal discards that checkout's `.env`, `.venv`, `node_modules` and
`.ai/tmp`. Silence or an ambiguous reply is not confirmation; ask again if the
confirmation is no longer present verbatim in the current context.

Only after an explicit answer:
1. Move the session with the native session move tool (`opencode_session_move`,
   or `tools.opencode.session.move` in Code Mode) to the chosen checkout and end
   the turn; the move applies at a session boundary.
2. Next turn: run `pwd` and confirm it is not the source worktree. Ask the user
   to close Desktop terminals rooted in the source path (no tool observes them).
3. Re-state the destination and the exact path, then remove with
   `opencode_worktree_remove` (`tools.opencode.worktree_remove` in Code Mode) and
   `{ directory: "<source worktree path>" }` — never with `force`. If OpenCode
   does not recognize the worktree, hand removal to the user; never delete the
   directory manually. Confirm with `git worktree list`.
4. Only when the user chose purge: run
   `pwsh -NoProfile -NonInteractive -File ./Makefile.ps1 worktree-purge <source-branch>`
   from the current checkout and report the verdict verbatim. Never force-delete
   the branch; a refusal leaves it intact. If the name was lost, recover it with
   `git branch --list 'worktree/*'`.

Do not use this command to abandon work: that needs
`fullclean --yes --worktree-only --allow-unmerged` and an explicit operator
decision; the branch stays and purge will refuse it.
