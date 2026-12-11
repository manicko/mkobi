---
name: audit-git-stale
description: >-
  Perform a lightweight, read-only Phase 1 audit of Git branches and worktrees.
  Identify clearly obsolete, redundant, integrated, abandoned, or archival branches
  and unused worktrees that can safely be removed. Prioritize items whose last
  commit or meaningful change is more than one month older than the development
  baseline. Delegate to subagents, validate
  cleanup candidates independently, and report evidence and confidence scores.
  Retain ambiguous or potentially valuable work for Phase 2. Never delete or prune.
---

# Quick Git Branch and Worktree Audit

## Goal

Safely exclude obviously unnecessary branches and worktrees from further
investigation at minimal cost. This is Phase 1 triage, not a deep assessment of
code value. Prefer retaining an unnecessary item over losing useful work or
historical knowledge. Produce recommendations only. Relative staleness is a mandatory
triage signal, not a deletion criterion on its own.

## Ownership and delegation

The `tech-lead` MUST orchestrate, not personally perform the investigation:

- `auditor`: inventory branches and worktrees, run read-only Git checks, and
  classify items. Parallelize independent groups if worthwhile.
- `researcher`: investigate historical purpose, PRs, agent sessions, experiment
  outcomes, or activity only when a quick contextual check can resolve a case.
- `validator`: independently verify every proposed branch deletion, worktree
  removal, and metadata-pruning recommendation using the underlying evidence.
- `tech-lead`: assign work, avoid duplication, resolve disagreements conservatively,
  check dependencies across the proposed cleanup set, and consolidate the report.

Use other roles only if essential. No implementation, full code review, tests,
benchmarks, or new automation infrastructure. If subagent delegation or required
verification is unavailable, report the limitation and do not mark affected
cleanup candidates as approved.

## Safety boundaries

This skill is strictly read-only with respect to repository and worktree state.
Do not delete branches or files, remove/prune/repair/unlock worktrees, fetch with
or without pruning, switch branches, stash, reset, clean, merge, rebase, cherry-pick,
create backup refs, or change Git configuration. Do not modify source code or
run experimental code. Do not start new worktrees for the audit.

Use `GIT_OPTIONAL_LOCKS=0` or `git --no-optional-locks` for status checks to avoid
optional index writes. Do not expose secret values from local files.
All cleanup operations require separate explicit approval and a fresh preflight.

## 1. Establish the baseline and inventory

Identify the authoritative current development ref using project instructions,
workflow configuration and available evidence; do not assume `main` or `develop`.
Record its full name, HEAD SHA, and HEAD committer timestamp (ISO 8601, normalized
to UTC). If ambiguous, report the uncertainty; do not
approve cleanup dependent on an unconfirmed baseline.

Inventory:

- All local branches, remote-tracking branches, and accessible actual remote heads.
  Distinguish these three; a remote-tracking ref is not a live remote branch.
- All registered worktrees, including the primary worktree, linked worktrees,
  detached HEADs, locked entries, prunable entries, and missing paths.
- Known active agents, tasks, open PRs, protected branches, release refs, and relevant
  dependencies; inspect available session/task records if present.
- Stash references and per-worktree in-progress Git operations where relevant.

Suggested read-only commands (adapt placeholders to actual refs and paths):

```bash
git for-each-ref --format='%(refname) %(objectname) %(committerdate:iso8601) %(upstream:short)' refs/heads refs/remotes
git worktree list --porcelain -z
git show -s --format='%H %cI %aI' <baseline-ref>
git stash list
git remote -v
git ls-remote --heads <remote>
```

Use remote queries only when access is available and permitted. Do not fetch or
prune to refresh data. Identify symbolic remote HEAD aliases separately. Record
remote visibility, stale data, inaccessible paths and other coverage gaps.
Use exact full ref names and absolute worktree paths throughout the audit.

## 2. Assess relative staleness (mandatory for every branch and worktree)

Use the authoritative development branch's HEAD committer date as the reference,
not today's date or the date when the audit is run. Record the date of the latest
commit (HEAD committer date) of each branch and each worktree, including detached
HEADs. Where cheaply available, also record the last meaningful independent
change and its date (e.g. a branch-specific non-equivalent commit, documented
agent work, or observed local worktree changes). Distinguish these dates from
routine merges, rebases, checkout events, and filesystem/cache activity.

```bash
git show -s --format='%H %cI %aI' <branch-ref>
git -C <path> show -s --format='%H %cI %aI' HEAD
```

For each item:

- Calculate the signed HEAD age gap in days: baseline HEAD timestamp minus item
  HEAD timestamp. A positive gap means the item tip is older; a negative gap
  means it is newer. Also calculate the meaningful-change gap when that date is
  reliably known. Do not confuse elapsed time with commits behind or integration
  status; record divergence separately.
- Flag `STALE_CANDIDATE` when the item's HEAD date or reliably established last
  meaningful independent change is strictly earlier than the baseline HEAD date
  minus one calendar month. Use UTC and clamp the day to the last valid day of
  the preceding month when needed. One month exactly is not beyond the threshold.
  This is a strong signal that an item may no longer be needed; prioritize these
  candidates for quick redundancy, archival-purpose and inactivity checks.
- Flag `NOT_STALE_BY_DATE` when the known dates do not cross the threshold;
  flag `UNKNOWN` if a usable date or baseline is unavailable. State any gaps in
  evidence; do not invent a meaningful-change date. A newer tip or routine merge
  does not establish that the branch's independent work is current.
- For worktrees, explicitly check whether uncommitted changes or credible recent
  activity exist despite an old HEAD. Record the latest meaningful activity date
  if known, its evidence and whether it contradicts the stale signal. Git status
  alone does not date local edits; filesystem modification times are supporting
  clues only, not proof of activity or inactivity. Do not scan large trees just
  to obtain a timestamp. If activity dates are unavailable, mark them `UNKNOWN`.
- For accessible actual remote heads without local commit objects, record the
  reported SHA and mark dates unknown unless independently verifiable; do not
  fetch merely to calculate staleness.

A stale flag raises investigation priority, not deletion confidence by itself.
A branch or worktree more than one month older than the baseline can still hold
valuable changes, experiment evidence, or active work. A recent item can also be
redundant. Apply all existing safety checks and independent validation regardless
of age. Retain ambiguous items for Phase 2 rather than doing expensive research.

## 3. Quickly triage branches

Start with inexpensive ancestry, tip, and patch-equivalence checks:

```bash
git merge-base --is-ancestor <branch-ref> <baseline-ref>
git rev-list --left-right --count <baseline-ref>...<branch-ref>
git cherry -v <baseline-ref> <branch-ref>
git diff --stat <baseline-ref>...<branch-ref>
git diff --stat <baseline-ref> <branch-ref>
```

Check whether the branch is fully integrated, duplicates a retained ref, has no
independent changes, or is a confirmed obsolete temporary/archive branch. Use
commit messages, PR metadata, recorded decisions and diff summaries only as needed.
Patch equivalence and matching tips are evidence, not universal proof of semantic
equivalence. Squash merges, reverts and alternate implementations may require
Phase 2. A fully merged branch is not necessarily operationally unnecessary.

Old age, inactivity, naming, a closed PR, or an experimental label alone never
justify deletion. A rejected experiment may still contain useful fixes, tests,
benchmarks or findings. Retain it unless safe redundancy or preservation and lack
of ongoing need are established quickly.

Check upstream relationships, other branch/worktree dependencies, active tasks,
protection and history recoverability. Assess local and actual remote deletion
separately; removing a remote-tracking ref is a distinct action, not remote deletion.

Branch recommendations (one per actual ref, with scope):

- `DELETE_BRANCH`: clearly unnecessary; all applicable safety checks pass.
- `RETAIN_FOR_PHASE_2`: unique work, uncertain purpose, incomplete evidence or
  unresolved dependencies; deeper analysis would be needed.
- `KEEP_ACTIVE`: active, protected, authoritative, or intentionally retained ref.

## 4. Quickly triage worktrees

Assess each worktree independently of its branch. For accessible worktrees:

```bash
git --no-optional-locks -C <path> status --porcelain=v1 --untracked-files=normal
git --no-optional-locks -C <path> status --porcelain=v1 --untracked-files=normal --ignored=matching
git -C <path> rev-parse --verify HEAD
```

Check the following, escalating only when a quick check is sufficient:

- Primary worktree vs linked worktree; exact path, HEAD, branch or detached state.
- Staged and unstaged changes, conflicts, untracked and ignored files, local-only
  artifacts, results, notes, datasets or configuration. Classify ignored directories
  at a high level; inspect further only when necessary. A clean ordinary status
  does not establish that ignored files are disposable.
- Submodules or nested repositories, if present; check for unique local work.
- In-progress Git operations, locked status and reasons, active agent sessions,
  running tasks, services or user dependencies where observable.
- Detached HEAD commits and other worktree-only history, including relevant HEAD
  reflog entries when there is a plausible risk of losing unique work. Verify
  important commits remain reachable from durable retained refs, not just reflogs.
- Missing paths: distinguish confirmed removed directories from moved worktrees,
  offline mounts, temporarily inaccessible locations or permission failures.

Do not treat lack of visible activity as proof of inactivity. Unknown ownership,
non-disposable local files, unique commits, locks or unresolved access block removal.
Known reproducible caches or build artifacts need not block removal when supported
by evidence. Never inspect or report secret contents.

Worktree recommendations (one per registered worktree):

- `REMOVE_WORKTREE`: unused linked worktree; no valuable local-only state or history
  will be lost; no unresolved activity, lock or dependency.
- `PRUNE_METADATA`: missing worktree confirmed permanently gone; only its stale
  registration needs removal and no relevant history will be lost. A `prunable`
  flag alone is insufficient; never run prune during this audit.
- `RETAIN_FOR_PHASE_2`: unresolved files, unique commits, purpose, activity, access,
  or other uncertainty.
- `KEEP_ACTIVE`: primary worktree, active, protected, intentionally retained or
  intentionally locked worktree.

If a branch is valuable but its worktree is disposable, recommend removing only
that worktree. If branch deletion requires removal of a checked-out worktree,
record the explicit dependency; do not approve branch deletion while the worktree
must be retained. For a missing worktree, do not confuse pruning metadata with
removing files from disk.

## 5. Decide and verify

Stop as soon as a defensible classification is possible. If a decision requires
semantic code review, deep historical research, benchmarks or tests, defer it.

For each recommendation assign confidence 0–100 in the proposed action, not in
whether the underlying code is useful. The score is a judgment, not a calibrated
probability. A conservative decision to retain may have high confidence even if
code value is unknown.

- 95–100: direct, verifiable evidence; no material unresolved concerns.
- 85–94: strong evidence with remaining uncertainty.
- 70–84: moderate evidence; further investigation required.
- 0–69: weak or incomplete evidence.

`DELETE_BRANCH`, `REMOVE_WORKTREE`, and `PRUNE_METADATA` require ALL of:

1. Confidence >= 95.
2. Concrete evidence and no unresolved safety or activity concern.
3. Independent `validator` approval of the exact ref/path and action.
4. Durable preservation of all potentially valuable work and knowledge, without
   relying on reflog expiry, dangling objects, or another item also marked for removal.
5. Cross-item dependency checks against the entire proposed cleanup set.

A score cannot override a failed safety check. If evidence is incomplete or the
validator disagrees, retain the item. A required backup not yet verified is a
blocker, not a completed preservation check.

The `tech-lead` checks collective safety: never approve deleting all refs or
worktrees that together preserve unique work. Identify the retained refs that
preserve relevant history. Record a safe ordering of approved actions when needed
(e.g. remove an eligible linked worktree before deleting its checked-out branch).
Recheck relevant HEADs, worktree status, activity and remote state before any
future execution; the report is valid only for its observed snapshot.

## 6. Deliver one consolidated report

### Summary

Baseline ref/SHA and HEAD committer date, observed timestamp, branch and worktree
totals, counts by action, Phase 2 queue sizes, and staleness counts (more than one
calendar month older, not stale by date, unknown) separately for branches and
worktrees. Include coverage gaps and any blockers. Report local branches, actual
remote branches, and remote-tracking refs separately to avoid misleading totals.

### Branches

| Ref / scope | HEAD SHA / date | Last meaningful change / date (if known) | Gap vs baseline (days) / stale flag | Recommendation | Evidence / reason | Retained history / dependencies | Confidence | Validator |
|---|---|---|---|---|---|---|---:|---|

### Worktrees

| Absolute path | Branch / detached HEAD + SHA / date | Last meaningful change or activity / date (if known) | Gap vs baseline (days) / stale flag | Local state / activity | Recommendation | Evidence / reason | Confidence | Validator |
|---|---|---|---|---|---|---|---:|---|

Include every in-scope item. Report HEAD and meaningful-change gaps separately
when both are available; use `UNKNOWN` for missing dates or gaps. Give concise
reasons, with concrete refs, SHAs, paths,
PRs, status observations or decisions. Mark unavailable evidence explicitly. Use
`NOT_REQUIRED` for independent validation of non-cleanup recommendations.

### Final tech-lead recommendation

- Exact local and remote branches recommended for deletion (separate lists).
- Exact worktree paths recommended for removal.
- Exact stale worktree registrations recommended for metadata pruning.
- Branches and worktrees to retain for Phase 2, with a brief investigation question.
- Active/protected items to keep, prerequisites and dependency order.
- Confirmation of coverage, validation, and that no repository/worktree changes
  or cleanup operations were performed; disclose any exceptions or blockers.

## Completion criteria

All observable branches and worktrees are accounted for, relative staleness is
assessed for every item (or explicitly marked unknown), every cleanup recommendation
is evidence-backed and independently validated, and ambiguous work is retained.
The final result is a concise recommendation report, not a cleanup execution or a
full repository archaeology exercise.

## Planning handoff

This skill is **report-only**: it returns a branch and worktree report with confidence scores, not numbered findings, and its safety boundaries forbid every repository mutation, so it invokes no planning operation itself.

- **Route:** a caller that wants the report turned into work hands it to [plan-tasks](../plan-tasks/SKILL.md) as `RECONCILE` or `REPLAN` evidence under its own writing authorisation; this run requests neither.
- **Inputs that caller passes:** the report path, the pinned baseline revision and the accepted scope.
- **Output consumed verbatim:** the returned `dispositions` and `changed_ids`; a report sentence is not a disposition.
- **Permission barrier:** cleanup needs separate explicit approval and a fresh preflight, and a read-only request always returns the report.
- **Resume:** an interrupted run leaves the baseline, the inventory and the pending operation in its report; a successor reads the report.
- A link to the procedure is not evidence that it ran; the child trace and the state delta are.

Reference: https://git-scm.com/docs/git-worktree
