---
name: Worktree Finish
description: Finalize an mkobi worktree — integrate committed work into an explicit target, then ask the user whether to remove the worktree and where to switch. Use when asked to finish, finalize, merge or clean up a linked worktree. Never for the primary checkout.
---

# Worktree finish

Integrate a linked worktree, then let the user decide whether it is removed.
The process SSOT is `docs/11-guides/worktree-development.md`; the `/finish`
command delegates here. If this skill and the guide disagree, the guide wins.

## Stop conditions

Stop and report, without changing anything, when:

- the current directory is the primary checkout or not a linked worktree;
- the working tree is not clean (`git status --porcelain` is non-empty);
- no source branch is attached;
- the target is missing, not a local branch, or equal to the source branch.

Do not stage, commit, push, merge, rebase, reset, or force anything yourself:
`worktree-finish` performs the integration, and an interrupted rebase is the
operator's decision to abort or continue. Never use Worktrunk to remove a worktree
managed by OpenCode. Never bypass the `pre-merge` gate with `--no-hooks`.

## 1. Prepare

1. Report `pwd`, `git branch --show-current`, `git status --porcelain`, and
   `git worktree list --porcelain`. Assert `pwd` is the linked-worktree root;
   every `./Makefile.ps1` call below depends on it.
2. Take the target as an explicit local branch. If none was supplied, ask for it
   and stop until answered. If it is not `feat/react`, confirm it before
   continuing.
3. If detached, run
   `pwsh -NoProfile -NonInteractive -File ./Makefile.ps1 worktree-init` once and
   re-check; do not invent a branch name.
4. Record `git rev-parse HEAD` and `git rev-parse <target>` before integrating;
   report them as the source tip and the target's before/after tips on success.

## 2. Integrate

Run exactly:

    pwsh -NoProfile -NonInteractive -File ./Makefile.ps1 worktree-finish <target>

On a non-zero exit, name the stage before doing anything else:

- Run `git merge-base --is-ancestor HEAD <target>`. If it succeeds, integration
  is proven in the target now and only the final `fullclean` failed. Retry
  `pwsh -NoProfile -NonInteractive -File ./Makefile.ps1 fullclean --yes --worktree-only`
  once. If it still exits non-zero, stop before removal and report the exit code:
  the guide requires a clean exit before a worktree is deleted.
- If the ancestry check fails, the integration or the `check` gate failed.
  Report the named gate and stop; do not continue to step 3.
- If the tree is left mid-rebase or mid-merge, report it and stop. Do not abort,
  reset, or continue it yourself; the operator decides.

On success, `worktree-finish` has rebased the source onto the target and
fast-forwarded the target (it skips the rebase when the source tip is already an
ancestor), created no merge commit or squash, and kept the worktree. Report that
accurately, with the source tip and the target's before/after tips recorded in
step 1, the evidence ref `refs/mkobi/integrated/<sanitized-branch>`, and the JSON
record under `<primary-checkout>/.ai/tmp/worktree-integration/`;
`<sanitized-branch>` replaces `/` with `-`.

## 3. Ask before removing

Do not remove anything yet. After a successful integration, ask the user with the
question tool (or end the turn with the question if it is unavailable):

1. "Remove this worktree?" Options:
   - Remove worktree and purge branch (Recommended)
   - Remove worktree, keep branch
   - Keep both
2. If removal is chosen: "Where should this session switch to before removal?"
   Enumerate every checkout from `git worktree list --porcelain` except the
   source worktree, with path and branch, and mark the checkout holding the
   target branch as the recommended default.

State that removal discards this checkout's ignored local state (`.env`,
`.venv`, `node_modules`, `.ai/tmp`). Proceed only on an explicit answer.
Silence, a timeout, or an ambiguous reply is not confirmation. If the path,
branch, or destination changes, or the confirmation is no longer present
verbatim in the current context (for example after compaction), ask again.

## 4. Switch, then remove

1. Request the session move tool (`opencode_session_move` as a direct tool, or
   `tools.opencode.session.move` in Code Mode) with the chosen checkout, and end
   the turn: the move applies at a session boundary. If the tool is unavailable,
   ask the user to move the session in Desktop.
2. In the next turn, run `pwd` and confirm it is the chosen checkout, not the
   source worktree. No tool observes Desktop terminals, so ask the user to close
   any terminal rooted in the source path.
3. Re-state the confirmed destination checkout and the exact worktree path to
   remove, then call the worktree removal tool (`opencode_worktree_remove` as a
   direct tool, or `tools.opencode.worktree_remove` in Code Mode) with
   `{ directory: "<source worktree path>" }` — never with `force`, or use the
   Desktop equivalent. If OpenCode does not recognize the worktree, stop and hand
   the removal to the user; never delete the directory manually.
4. Confirm removal with `git worktree list` before touching anything else.

## 5. Purge the branch (only when chosen)

From the current checkout:

    pwsh -NoProfile -NonInteractive -File ./Makefile.ps1 worktree-purge <source-branch>

Purge resolves the primary checkout itself, so any checkout of the repository
works. Report its verdict verbatim. A refusal leaves the branch intact: never
force-delete it yourself. If the branch name was lost, recover it with
`git branch --list 'worktree/*'`.

## Abandonment

Do not use this skill to abandon work. An abandoned worktree needs
`fullclean --yes --worktree-only --allow-unmerged` and an explicit operator
decision; the branch stays and purge will refuse it.
