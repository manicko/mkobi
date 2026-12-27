---
description: Integrate a committed worktree, then remove it only after user confirmation
subagent: false
---

Finish the current mkobi worktree. Target branch is `$1`.
The process SSOT is docs/11-guides/worktree-development.md; if this command and
the guide disagree, the guide wins.

Delivery goes through a pull request in two explicit steps. Step 1 prepares the
pull request and keeps the worktree and its stacks. Step 2 closes the worktree
only after the Product Owner reports that the pull request merged. Both steps
fetch the remote (`git fetch origin`, plan 113 design point D5); a failed fetch
stops the step at the `fetch` stage with exit `16` and nothing else runs.

Verify before acting and stop on any failure:
- cwd is a linked worktree, not the primary checkout.
- `git status --porcelain` is empty. Never stage, commit, push, merge, rebase,
  reset, or force anything. Agents never push, merge or delete a remote branch;
  the Product Owner performs the push, the pull request, the merge, the
  remote-branch deletion and the printed deletion command.
- A source branch is attached. If detached, run
  `pwsh -NoProfile -NonInteractive -File ./Makefile.ps1 worktree-init` once and
  re-check; do not invent a branch name.
- The remote default branch resolves from the symbolic ref
  `refs/remotes/origin/HEAD`. When it does not, both steps refuse at
  `precondition` (exit `1`) and name `git remote set-head origin --auto`; do
  not guess a branch name.
- If `$1` is empty, ask and wait.

## Step 1: prepare the pull request

Run exactly:
  pwsh -NoProfile -NonInteractive -File ./Makefile.ps1 worktree-finish <default-branch>

The target names the remote default branch exactly as `refs/remotes/origin/HEAD`
resolves it: its short branch name (for example `main`), its remote-tracking
ref `refs/remotes/origin/main`, or the shorthand `origin/main`. The source
branch must differ from the default branch and the tree must be clean. Any
other existing local branch takes the local-target path described below.

The command prints a named stage line for every start and outcome
(`worktree-finish stage=<stage> result=<result> exit=<code>`). The stages on
this path are:

  precondition -> fetch -> rebase -> check -> test -> evidence -> handoff

- `precondition` (`1`): usage, linked worktree, attached source branch, source
  branch equal to the default branch, dirty tree, or an unresolvable
  `refs/remotes/origin/HEAD`. Fix nothing by force; report and stop.
- `fetch` (`16`): `git fetch origin` updates remote-tracking refs only. A
  failed fetch stops the step at `fetch` (exit `16`) with nothing else run: no
  rebase, gate, evidence or cleanup. The path cannot run offline; fetch from a
  host with network and retry.
- `rebase` (`10`): `git-wt step rebase -- <fetched remote default branch>`
  rebases the source without hooks onto the fetched remote default branch and
  moves no local branch. A conflict leaves the rebase open for the operator; no
  gate, readiness evidence or cleanup ran.
- `check` (`11`): `Makefile.ps1 check` runs on the rebased tip. The gate takes
  ~30+ minutes; a cut-off run is not a pass. On failure the source is left
  rebased; no local branch moved, no readiness evidence was recorded and no
  cleanup ran.
- `test` (`12`): the full Python `test` suite runs on the rebased tip; same
  side effects as `11` on failure.
- `evidence` (`14`): re-reads HEAD and refuses to record anything if it no
  longer equals the verified rebased tip, then records readiness evidence
  outside the worktree under its own identity: ref
  `refs/mkobi/ready/<sanitized-branch>` and JSON record
  `<primary-checkout>/.ai/tmp/worktree-readiness-evidence/<sanitized-branch>.json`.
  The record names the source branch, the verified source tip, the base ref and
  its tip, the gate results and the time. `<sanitized-branch>` replaces `/`
  with `-`.
- `handoff` (`0`): prints the verified source tip, keeps the worktree and its
  stacks, and prints the Product Owner's push command
  (`git push -u origin <source-branch>`) and pull-request creation command
  (`gh pr create --base <default-branch> --head <source-branch>`). It performs
  no remote write itself.

**Readiness is not integration.** A readiness ref or record never satisfies the
cleanup guard, the resume-only `fullclean --yes --worktree-only`,
`worktree-purge` or the lifecycle audit, and it lives outside
`refs/mkobi/integrated/`. The step moves, creates and deletes no local branch,
runs no `fullclean`, removes nothing and keeps the worktree and its stacks,
because review findings may need them again.

When the source tip is already contained in the fetched remote default branch,
nothing is prepared: the gate and the readiness record are skipped, the step
reports that the pull request has merged and names the closing step, and
`handoff` reports `already-contained` with exit `0`.

`push` (`13`) and `fullclean` (`15`) never run on this path and keep their
meaning on the local-target path.

On success, report the verified source tip, the base ref and its tip, the
readiness evidence ref `refs/mkobi/ready/<sanitized-branch>` and the JSON record
under `<primary-checkout>/.ai/tmp/worktree-readiness-evidence/`, then stop:
the Product Owner pushes the branch and opens the pull request, and the agent
never pushes, merges or deletes a remote branch. Do not ask removal questions
yet.

## Step 2: close the worktree after the merge

Run exactly:
  pwsh -NoProfile -NonInteractive -File ./Makefile.ps1 worktree-close

Run this step only after the Product Owner reports that the pull request
merged. It requires a linked worktree, an attached source branch, a clean tree
and a resolvable `refs/remotes/origin/HEAD`. The command prints
`worktree-close stage=<stage> result=<result> exit=<code>`. The stages are:

  precondition -> fetch -> merge-proof -> fullclean -> handoff

- `precondition` (`1`): usage, linked worktree, attached source branch, dirty
  tree, or an unresolvable `refs/remotes/origin/HEAD`. Report and stop.
- `fetch` (`16`): `git fetch origin`. A failed fetch stops the step at `fetch`
  (exit `16`) with nothing else run: no merge proof and no cleanup.
- `merge-proof` (`17`): proves the source tip is an ancestor of the fetched
  remote default branch. A source tip that is not contained, an unresolvable
  source tip or an ancestry error fails the stage with exit `17`, and nothing
  is cleaned, removed or deleted. A pull request closed without merging keeps
  its environment and the abandonment path below remains its only route.
- `fullclean` (`15`): only after the merge proof passes does the step run
  `fullclean --yes --worktree-only`, whose own guard passes through the same
  proof. It cleans only this checkout's dev, test and acceptance projects
  through the declarative scoped plan (`docker compose down --rmi local
  --remove-orphans` with the declared profiles, never `-v`, never `--rmi all`,
  plus the explicit owned-tag fallback and project-owned volumes according to
  the declared scope disposition: an isolated checkout's declared project
  volumes — PostgreSQL, Redis, app data, caches and staging — are removed after
  project-label verification). Primary-checkout protected persistent volumes
  and foreign, unlabelled and unclassified volumes are preserved; unmanaged
  persistent data is never targeted. No per-finish build-cache or daemon-global
  prune runs, and the report must state when any project remains or fails.
- `handoff` (`0` or `18`): first queries the remote branch read-only with
  `git ls-remote --heads origin refs/heads/<source-branch>`. When that query
  exits `0`: it reports that worktree removal and branch purge are now allowed,
  removes no worktree and purges no branch (removal stays a native OpenCode
  action and purge stays `Makefile.ps1 worktree-purge <source-branch>`), and
  prints the Product Owner's command that deletes the remote branch
  (`git push origin --delete <source-branch>`), which the Product Owner
  executes, or reports that the remote branch is already gone only on an empty
  exit `0` response; it performs no remote write. When the query exits
  non-zero, the stage fails closed with exit `18`: the remote-branch state is
  undetermined, no absence is claimed, no `handoff` success line is printed and
  nothing is removed, purged or deleted. Determine the remote-branch state
  read-only with `git ls-remote --heads origin <source-branch>` before any
  deletion, then rerun `worktree-close`.

Only the success of `worktree-close` (`handoff`, exit `0`) allows the removal
questions below, the native worktree removal and `worktree-purge`.

## Exit codes

Map the exit code to the failed stage before doing anything else:
- `0` success (`handoff` reached).
- `1` precondition refusal.
- `2` unknown argument of `fullclean` (unchanged).
- `10` `rebase` failed or left a conflict.
- `11` `check` failed on the rebased tip.
- `12` full Python `test` failed on the rebased tip.
- `13` `push` refused or failed (local-target path only).
- `14` `evidence` recording failed.
- `15` `fullclean` failed: retry
  `pwsh -NoProfile -NonInteractive -File ./Makefile.ps1 fullclean --yes --worktree-only`
  once, then stop and report if it still exits non-zero. The retry-once rule
  applies only to exit `15`.
- `16` `fetch` failed; nothing else ran.
- `17` `merge-proof` failed; nothing was cleaned, removed or deleted.
- `18` `handoff` failed: the remote-branch query (`git ls-remote`) failed, no
  absence is claimed and nothing was removed, purged or deleted. Only `handoff`
  exit `0` allows removal and purge.

## Local-target path

Any other existing local branch that is not the default branch keeps the
local-target path, for example `feat/react` (a declared protected branch and
the `C4` example). Run the same command with that branch as `<target>`:
  pwsh -NoProfile -NonInteractive -File ./Makefile.ps1 worktree-finish feat/react

The target must be an existing local branch that differs from the source and
is neither the default branch nor a protected branch other than `feat/react`.
The stages are:

  rebase -> check -> test -> push (fast-forward local target) -> evidence -> fullclean

On the not-ancestor path it rebases without hooks (`git-wt step rebase -- <target>`),
runs `check` and then the full Python `test` suite on the rebased tip, and only
then fast-forwards the local target (`git-wt step push -- <target>`). If the
source tip is already an ancestor of the target, nothing is being integrated
and the post-integration gate is skipped; the command records evidence and runs
`fullclean` as usual, whose retained worktree is then ready for removal.
`feat/react` remains a protected branch: it is never purged. Exit codes `10`–`15`
map to the stages above; `13` is a refused or failed push (target moved ahead,
HEAD changed during the gate, or push error) and leaves the target untouched.

## Task completion and cleanup

Task completion and cleanup completion are separate gates. A failed `check`,
`test` or `push` (exit `11`–`13`), a failed `merge-proof` (exit `17`) or an
interrupted run never authorises terminal environment deletion and leaves this
worktree's stacks, images, cache and volumes untouched. On the local-target path
only after the mandatory stages record success through the integration evidence
(`refs/mkobi/integrated/<sanitized-branch>` and
`<primary-checkout>/.ai/tmp/worktree-integration/<sanitized-branch>.json`) does
`fullclean` run; on the default-branch path success means the gate passed and
containment in the fetched remote default branch is proven (`D-17-2`).

Resume-only cleanup on the local-target path after recorded success is
`pwsh -NoProfile -NonInteractive -File ./Makefile.ps1 fullclean --yes --worktree-only`.
The abandonment path is unchanged: explicit task cancellation/abandonment uses
`pwsh -NoProfile -NonInteractive -File ./Makefile.ps1 fullclean --yes --worktree-only --allow-unmerged`
with an explicit operator cancellation decision. Neither entry path re-runs or
bypasses the mandatory stages, and abandonment never counts as integration:
the branch stays and `worktree-purge` refuses it. Neither `worktree-finish`,
`worktree-close` nor `fullclean` performs whole-environment cleanup.

## Removal after the closing step

Only after `worktree-close` succeeded, ask the user, with the question tool,
before removing anything:
1. "Remove this worktree?" Options: "Remove worktree and purge branch
   (Recommended)", "Remove worktree, keep branch", "Keep both".
2. If removal is chosen: "Where should this session switch to before removal?"
   List every checkout from `git worktree list --porcelain` except the source,
   with path and branch; mark the checkout holding the default branch as
   default.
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
   from the current checkout and report the verdict verbatim. Purge accepts
   recorded integration evidence or containment in the fetched remote default
   branch (resolved from `refs/remotes/origin/HEAD`, read without fetching) and
   never force-deletes the branch; a refusal leaves it intact. If the name was
   lost, recover it with `git branch --list 'worktree/*'`.

Do not use this command to abandon work: that needs
`fullclean --yes --worktree-only --allow-unmerged` and an explicit operator
cancellation decision; the branch stays and purge will refuse it.

## Working-environment audit and batch cleanup contract

The read-only working-environment audit is
`pwsh -NoProfile -NonInteractive -File ./Makefile.ps1 docker-lifecycle audit [--json]`
(or the `audit-worktrees` skill), which reports per-environment inventory and
classification across branches, worktrees, agent sessions, Docker resources and
temporary artifacts grouped by owner/worktree/session. It never mutates, deletes
or prunes, never exposes secrets and never reports only Docker or only Git.
Whole-environment batch cleanup is a separate explicit operator-authorised action:
`pwsh -NoProfile -NonInteractive -File ./Makefile.ps1 docker-lifecycle cleanup-environments --environment <key> --preflight`
is the read-only preflight and the same command with `--yes` is the confirmed
action. It refuses a current
checkout, primary environment, active session (native OpenCode `busy` or
`suspended` state), running container, non-candidate classification or present
protected persistent-data path; it protects reuse and
active environments and is idempotent. It verifies removal across the
environment-owned surfaces (branch, worktree registration and directory, session
ownership evidence, Docker containers/networks/volumes/images for the
environment's declared projects — including all declared project-owned volumes
of a confirmed orphaned isolated environment after project-label verification,
while foreign, unlabelled and unmanaged persistent volumes are preserved — and
temporary artifacts) and reports incomplete cleanup non-zero, never as success. The shared BuildKit build cache is reported
with `Disposition: native-gc-managed-retained`, `Ownership: shared`,
`Retained: true`, `Removed: false` and cleanup `Completeness` `Scope:
environment-owned-surfaces`; cleanup neither removes it nor treats its retention
as an incomplete result. Protected completion
evidence under `<primary-checkout>/.ai/tmp/worktree-integration/` and
`refs/mkobi/integrated/*`, readiness evidence under
`<primary-checkout>/.ai/tmp/worktree-readiness-evidence/` and
`refs/mkobi/ready/*`, active task/session evidence and research/validation
evidence under `.ai/tmp` stay protected. Never run cleanup without explicit
operator authorisation, never use a global prune or `--rmi all`, and do not treat
a failed finish as cleanup authorisation. One-time legacy cleanup and the
disk/VHDX budget check are separate explicit commands documented in
`docs/11-guides/worktree-development.md`, `docs/11-guides/docker.md` and
`docs/11-guides/docker-capacity.md`.
