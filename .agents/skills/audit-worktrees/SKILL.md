---
name: audit-worktrees
description: >-
  Perform a lightweight, read-only Phase 1 audit of whole working environments
  across Git branches, worktrees, agent sessions, Docker resources and temporary
  artifacts. Consume the repository's single read-only five-surface audit mechanism,
  group inventory and orphan classification by owner/worktree/session, delegate to
  subagents, validate every destructive recommendation independently, and report
  evidence and confidence scores. Prioritize items whose last commit or meaningful
  change is more than one month older than the development baseline. Retain
  ambiguous or potentially valuable work for Phase 2 and keep cleanup as a separate
  explicit operator-authorised action. Never delete, prune or mutate anything.
---

# Unified Working-Environment Audit (read-only)

## Goal

Safely exclude obviously unnecessary working environments from further
investigation at minimal cost. This is Phase 1 triage across one environment
model — branch, worktree, agent session, Docker resources and temporary
artifacts — not a deep assessment of code value and not a cleanup execution.
Prefer retaining an unnecessary item over losing useful work, completion
evidence, persistent data or historical knowledge. Produce recommendations only.
Relative staleness is a mandatory triage signal, not a deletion criterion on its
own. A report MUST cover all five surfaces per environment and MUST NOT report
only Docker or only Git.

## Operating model and implementation boundary

A working environment is the set of surfaces owned by one checkout/worktree and
its sessions: the Git branch, the worktree registration and directory, native
OpenCode agent sessions, Docker resources (containers, networks, volumes, images
and the shared build-cache disposition) and temporary artifacts (including
`.ai/tmp` and project-declared ephemeral paths). Persistent application data and
unmanaged persistent volumes remain protected and excluded from every target.

This skill owns orchestration, safety boundaries, evidence judgement and report
presentation. It consumes the single read-only inventory/classification
mechanism shipped in `.ai/tools/docker_resource_lifecycle.ps1` and invoked as
`.\Makefile.ps1 docker-lifecycle audit [--json]` (callable
`Get-WorkingEnvironmentAudit`). Do not reimplement inventory or ownership logic
in skill prose or ad-hoc scripts, and do not create a second audit of Docker or
Git beside it. The mechanism reads native facts:

- Git worktree list, local branches, status, `refs/mkobi/integrated/*`
  integration evidence and containment in the fetched remote default branch
  (the remote-tracking ref named by `refs/remotes/origin/HEAD`; other
  remote-tracking refs and actual remote heads are supplemental read-only
  queries in §1, not mechanism output);
- Worktrunk `wt list --format json` facts;
- native OpenCode session records and their `busy`, `suspended` and `idle` state
  (read-only; `busy` and `suspended` are active, `idle` is inactive, and
  directory presence or session age is never activity proof);
- Docker containers, networks, volumes and images ownership/labels, plus the
  shared build-cache disposition (native BuildKit GC; not environment-owned);
- declared temporary-artifact roots and ephemeral paths.

The native tools remain authoritative: Compose labels and ownership pre-flight,
BuildKit GC and its declared budgets, Git/Worktrunk state, and native OpenCode
sessions. Do not add a custom cache manager, lease, heartbeat, session tracker,
worktree manager or environment registry.

## Ownership and delegation

The `tech-lead` MUST orchestrate, not personally perform the investigation:

- `auditor`: run the read-only audit mechanism, inspect its per-environment
  inventory and classification, apply the read-only checks in this procedure and
  classify items across all five surfaces. Parallelize independent groups only
  where the mechanism supports a complete per-environment result.
- `researcher`: investigate historical purpose, PRs, agent sessions, experiment
  outcomes, legacy resources or activity only when a quick contextual check can
  resolve a case.
- `validator`: independently verify every proposed destructive recommendation —
  branch deletion, worktree removal, metadata pruning, Docker-resource removal,
  session deletion or temporary-artifact removal — and any whole-environment
  cleanup candidate using the underlying evidence.
- `tech-lead`: assign work, avoid duplication, resolve disagreements
  conservatively, check dependencies across the proposed cleanup set, and
  consolidate the report.

Use other roles only if essential. No implementation, full code review, tests,
benchmarks, or new automation infrastructure. If subagent delegation or required
verification is unavailable, report the limitation and do not mark affected
cleanup candidates as approved.

## Safety boundaries

This skill is strictly read-only with respect to repository, worktree, session,
Docker and filesystem state. Do not delete branches or files, remove/prune/repair/
unlock worktrees, fetch with or without pruning, switch branches, stash, reset,
clean, merge, rebase, cherry-pick, create backup refs, or change Git
configuration. Do not modify source code, run experimental code, start new
worktrees, or run `docker` removal/prune commands. Do not delete OpenCode
sessions or temporary artifacts. Do not build, bootstrap or recreate Docker
BuildKit builders. Do not modify Compose projects or persistent data. Unmanaged
persistent data is not investigated, listed as a target, measured against
budgets or deleted.

Use `GIT_OPTIONAL_LOCKS=0` or `git --no-optional-locks` for status checks to avoid
optional index writes. Do not expose secret values from local files. All cleanup
operations require separate explicit operator authorisation and a fresh
preflight; the skill never performs them. Running
`.\Makefile.ps1 docker-lifecycle audit [--json]` is the permitted read-only
inventory action. If the mechanism is unavailable or reports an unavailable
native fact, record the coverage gap instead of substituting a guessed or
mutating command.

## 1. Establish the baseline and run the five-surface inventory

Identify the authoritative current development ref using project instructions,
workflow configuration and available evidence; do not assume `main` or `develop`.
Record its full name, HEAD SHA, and HEAD committer timestamp (ISO 8601, normalized
to UTC). If ambiguous, report the uncertainty; do not approve cleanup dependent
on an unconfirmed baseline.

Run the read-only mechanism from the checkout and retain its provenance:

```powershell
.\Makefile.ps1 docker-lifecycle audit --json
```

The report groups environments by owner, worktree and session and covers all
five surfaces. Record unavailable native facts, stale data, inaccessible paths,
missing directories and other coverage gaps explicitly. Supply each environment
surface:

- **Branch:** local branches reported by the mechanism, distinguished separately
  from remote-tracking branches and accessible actual remote heads obtained with
  the supplemental read-only Git queries below. A remote-tracking ref is not a
  live remote branch. Include protected branches, release refs, stash references
  and in-progress Git operations where relevant; record inaccessible or unqueried
  remote facts as coverage gaps rather than inventing them.
- **Worktree:** all registered worktrees, including the primary worktree, linked
  worktrees, detached HEADs, locked entries, prunable entries and missing paths,
  with exact absolute paths.
- **Agent sessions:** native OpenCode session id, directory, title and browser
  state (`busy`/`suspended`/`idle`). Absence of a directory or old session age
  does not prove inactivity; only native `busy`/`suspended` state plus visible
  task evidence supports activity conclusions. Record session ownership evidence.
- **Docker resources:** containers, networks, volumes, images and the shared
  build-cache disposition associated with the environment's declared projects and
  labels. Record project/service labels, `working_dir` ownership where present,
  running state, image class (protected, legacy, project-owned) and volume
  disposition (protected or disposable). Never infer ownership from a project
  name alone where a name could collide, and never treat the shared build cache
  as an environment-owned disposable target. The mechanism reports its structured
  disposition — `Ownership: shared`, `Manager: native-buildkit-gc`,
  `Disposition: native-gc-managed-retained`, `Retained: true`, `Removed: false`,
  declared builder/driver, `GlobalPrune: false` — and does not measure cache
  usage. Observed usage or policy state, when needed, comes from
  supplemental read-only native queries (`docker buildx du`, `docker buildx
  inspect`) and is reported as an observation, never as an environment-owned
  removal target.
- **Temporary artifacts:** entries under declared roots (including `.ai/tmp`) and
  declared ephemeral paths in the environment directory, with protected status.
  Protect completion evidence and in-flight scratch: the integration evidence
  record `<primary>/.ai/tmp/worktree-integration/<key>.json`, `refs/mkobi/integrated/*`,
  the readiness evidence record `<primary>/.ai/tmp/worktree-readiness-evidence/<key>.json`,
  `refs/mkobi/ready/*`, active task/session evidence, and research, validation
  and audit evidence under `.ai/tmp` (including declared evidence directories,
  numbered task scratch, report/evidence files and `*-amendments*`). Protect checkout `backups/`,
  `data/tmp_uploads/`, `docker/secrets/`, `.env` and other declared protected
  paths. Rebuildable dependency trees (`.venv`, `frontend/node_modules`,
  `frontend/dist`) are ephemeral only where policy declares them so.

The mechanism's Git inventory covers local branches, worktrees, status and
integration evidence, including ancestry in the fetched remote default branch
resolved from `refs/remotes/origin/HEAD` (read only, never fetched); it does not
include remote-tracking branches or actual remote heads. Safe read-only Git
queries may independently verify a single item
or gather those omitted remote facts, but they do not replace the mechanism's
inventory:

```bash
git for-each-ref --format='%(refname) %(objectname) %(committerdate:iso8601) %(upstream:short)' refs/heads refs/remotes
git worktree list --porcelain -z
git show -s --format='%H %cI %aI' <baseline-ref>
git stash list
git remote -v
git ls-remote --heads <remote>
```

Use remote queries only when access is available and permitted. Do not fetch or
prune to refresh data. Identify symbolic remote HEAD aliases separately. Use exact
full ref names and absolute worktree paths throughout the audit, and record any
remote fact that could not be queried as a coverage gap rather than as absent.

## 2. Assess relative staleness and activity (mandatory for every branch and worktree)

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
- Flag `NOT_STALE_BY_DATE` when the known dates do not cross the threshold; flag
  `UNKNOWN` if a usable date or baseline is unavailable. State any gaps in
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
- For agent sessions, Docker resources and temporary artifacts, use native state
  and the mechanism's facts, not directory presence or age alone: a busy or
  suspended session, or a running container, keeps the environment active; a
  missing directory does not prove a session idle; old scratch inside a protected
  evidence pattern is not a cleanup candidate.

A stale flag raises investigation priority, not deletion confidence by itself.
A branch or worktree more than one month older than the baseline can still hold
valuable changes, experiment evidence, or active work. A recent item can also be
redundant. Apply all existing safety checks and independent validation regardless
of age. Retain ambiguous items for Phase 2 rather than doing expensive research.

## 3. Quickly triage branches and worktrees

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
commit messages, PR metadata, recorded decisions and diff summaries only as
needed. Patch equivalence and matching tips are evidence, not universal proof of
semantic equivalence. Squash merges, reverts and alternate implementations may
require Phase 2. A fully merged branch is not necessarily operationally
unnecessary.

Old age, inactivity, naming, a closed PR, or an experimental label alone never
justify deletion. A rejected experiment may still contain useful fixes, tests,
benchmarks or findings. Retain it unless safe redundancy or preservation and lack
of ongoing need are established quickly.

Check upstream relationships, other branch/worktree dependencies, active tasks,
protection and history recoverability. Assess local and actual remote deletion
separately; removing a remote-tracking ref is a distinct action, not remote
deletion.

Branch recommendations (one per actual ref, with scope): `DELETE_BRANCH`
(clearly unnecessary; all applicable safety checks pass), `RETAIN_FOR_PHASE_2`
(unique work, uncertain purpose, incomplete evidence or unresolved dependencies)
and `KEEP_ACTIVE` (active, protected, authoritative, or intentionally retained).

Assess each worktree independently of its branch. For accessible worktrees:

```bash
git --no-optional-locks -C <path> status --porcelain=v1 --untracked-files=normal
git --no-optional-locks -C <path> status --porcelain=v1 --untracked-files=normal --ignored=matching
git -C <path> rev-parse --verify HEAD
```

Check the following, escalating only when a quick check is sufficient:

- Primary worktree vs linked worktree; exact path, HEAD, branch or detached state.
- Staged and unstaged changes, conflicts, untracked and ignored files, local-only
  artifacts, results, notes, datasets or configuration. Classify ignored
  directories at a high level; inspect further only when necessary. A clean
  ordinary status does not establish that ignored files are disposable.
- Submodules or nested repositories, if present; check for unique local work.
- In-progress Git operations, locked status and reasons, active agent sessions,
  running tasks, services or user dependencies where observable.
- Detached HEAD commits and other worktree-only history, including relevant HEAD
  reflog entries when there is a plausible risk of losing unique work. Verify
  important commits remain reachable from durable retained refs, not just reflogs.
- Missing paths: distinguish confirmed removed directories from moved worktrees,
  offline mounts, temporarily inaccessible locations or permission failures.

Do not treat lack of visible activity as proof of inactivity. Unknown ownership,
non-disposable local files, unique commits, locks or unresolved access block
removal. Known reproducible caches or build artifacts need not block removal when
supported by evidence. Never inspect or report secret contents.

Worktree recommendations (one per registered worktree): `REMOVE_WORKTREE`
(unused linked worktree; no valuable local-only state or history will be lost; no
unresolved activity, lock or dependency), `PRUNE_METADATA` (missing worktree
confirmed permanently gone; only its stale registration needs removal and no
relevant history will be lost; a `prunable` flag alone is insufficient; never run
prune during this audit), `RETAIN_FOR_PHASE_2` (unresolved files, unique commits,
purpose, activity, access, or other uncertainty) and `KEEP_ACTIVE` (primary
worktree, active, protected, intentionally retained or intentionally locked).

If a branch is valuable but its worktree is disposable, recommend removing only
that worktree. If branch deletion requires removal of a checked-out worktree,
record the explicit dependency; do not approve branch deletion while the worktree
must be retained. For a missing worktree, do not confuse pruning metadata with
removing files from disk.

## 4. Classify Docker resources, sessions and temporary artifacts

Use the mechanism's per-environment Docker facts and apply the same conservatism:

- Classify each Docker resource against its environment: running containers and
  active stacks are `KEEP_ACTIVE`; protected image classes (base, builder,
  third-party, legacy-protected or policy-protected images), the BuildKit builder
  container/state and protected persistent volumes are `KEEP_ACTIVE`; unowned,
  label-ambiguous, in-use or multi-environment resources are
  `RETAIN_FOR_PHASE_2`. Unmanaged persistent data is excluded before
  classification and is never an audit target.
- Ownership comes from native Compose project/service labels, `working_dir`
  where it exists and the declarative ownership declarations. Containers, images
  and networks without `working_dir` require project/owner pre-flight; never infer
  safe ownership from a path-derived name alone when a collision is possible.
- The shared build cache is managed by native BuildKit GC with declarative
  budgets. It is not an environment-owned cleanup target: the mechanism reports
  its structured disposition (`Ownership: shared`, `Manager: native-buildkit-gc`,
  `Disposition: native-gc-managed-retained`, `Retained: true`, `Removed: false`,
  declared builder/driver, `GlobalPrune: false`) as shared/native-BuildKit-GC-managed
  and retained, not as a surface to remove. It does not report observed cache
  usage; the audit orchestrator may inspect observed usage or policy state with
  supplemental read-only `docker buildx du` / `docker buildx inspect` and must
  record any unrun observation as a coverage gap. Never recommend a manual
  global or builder prune.
- Volume disposition is declarative and scope-aware: primary/default scope keeps
  protected persistent volumes and unclassified volumes protected, while an
  isolated linked or derived checkout's declared project-owned volumes
  (PostgreSQL, Redis, app data, caches and staging) are environment-owned
  disposable resources for terminal cleanup after project-label verification.
  Foreign, unlabelled and unmanaged persistent volumes stay protected in every
  scope; the label-guarded acceptance staging volume is not removed by an audit.
- Agent sessions are classified from native state and ownership evidence.
  Busy/suspended sessions keep the environment active; missing directories and
  old session age are not inactivity proof. Only an explicit whole-environment
  cleanup may invoke the native OpenCode delete command for sessions of a
  confirmed orphan environment.
- Temporary artifacts under `.ai/tmp` and declared ephemeral paths are classified
  entry by entry. Protected completion evidence, in-flight scratch, research,
  validation and audit evidence are `KEEP_ACTIVE`; an active session protects the
  environment's temporary artifacts; ambiguous or uninspectable entries are
  `RETAIN_FOR_PHASE_2`. Never recommend deleting protected persistence paths.
- A legacy resource lacking owner labels is not a general cleanup candidate: it
  requires the declarative allowlist and explicit one-time operator authorisation
  described below, never a prune or ad-hoc `docker rm`.

## 5. Decide and verify

Stop as soon as a defensible classification is possible. If a decision requires
semantic code review, deep historical research, benchmarks or tests, defer it.

The mechanism's top-level environment classification is `KEEP_ACTIVE`,
`CANDIDATE_REVIEW` or `RETAIN_FOR_PHASE_2`, and a candidate is never a confirmed
orphan (`Confirmed` stays false until operator authorisation and a fresh
preflight). Map surface recommendations only onto that conservatism:
`DELETE_BRANCH`, `REMOVE_WORKTREE`, `PRUNE_METADATA`, `REMOVE_DOCKER_RESOURCES`,
`REMOVE_TEMPORARY_ARTIFACTS`, `DELETE_SESSION`, `KEEP_ACTIVE` and
`RETAIN_FOR_PHASE_2`; a whole-environment candidate is `CLEAN_WHOLE_ENVIRONMENT`
only when every environment-owned surface is understood and all cleanup gates
pass.

For each recommendation assign confidence 0–100 in the proposed action, not in
whether the underlying code is useful. The score is a judgment, not a calibrated
probability. A conservative decision to retain may have high confidence even if
code value is unknown.

- 95–100: direct, verifiable evidence; no material unresolved concerns.
- 85–94: strong evidence with remaining uncertainty.
- 70–84: moderate evidence; further investigation required.
- 0–69: weak or incomplete evidence.

Every destructive recommendation and every whole-environment cleanup candidate
requires ALL of:

1. Confidence >= 95.
2. Concrete evidence and no unresolved safety or activity concern, including
   active-session, running-container and persistent-data checks.
3. Independent `validator` approval of the exact environment key, surface,
   ref/path and action.
4. Durable preservation of all potentially valuable work and knowledge, without
   relying on reflog expiry, dangling objects, or another item also marked for
   removal; completion evidence (`refs/mkobi/integrated/*`, `refs/mkobi/ready/*`
   and the primary `.ai/tmp/worktree-integration/<key>.json`,
   `.ai/tmp/worktree-readiness-evidence/<key>.json`) stays intact.
5. Cross-item dependency checks against the entire proposed cleanup set, ensuring
   no other active or reuse environment depends on the item.

A score cannot override a failed safety check. If evidence is incomplete or the
validator disagrees, retain the item. A required backup not yet verified is a
blocker, not a completed preservation check.

The `tech-lead` checks collective safety: never approve deleting all refs or
worktrees that together preserve unique work. Identify the retained refs that
preserve relevant history. Record a safe ordering of approved actions when needed
(e.g. remove an eligible linked worktree before deleting its checked-out branch).
Recheck relevant HEADs, worktree status, activity, session state and Docker state
before any future execution; the report is valid only for its observed snapshot.

## 6. Read-only audit versus explicit operator-authorised whole-environment cleanup

Audit and cleanup are strictly separate. This skill is report-only: it never runs
a cleanup command. A recommendation becomes executable only after explicit
operator authorisation and a fresh preflight.

Whole-environment batch cleanup is the separate explicit operator action
`.\Makefile.ps1 docker-lifecycle cleanup-environments --environment <key>`, with
`--preflight` for a read-only plan and `--yes` for confirmed execution. It must
require preflight and confirmation, refuse a current checkout, primary
environment, active session, running container, non-`CANDIDATE_REVIEW`
classification or present protected persistent-data path, protect reuse/active
environments and persistent data, and remain idempotent (absent resources are
success and a second run is safe). It refuses a busy or suspended active session
and verifies complete removal of the whole environment across its
environment-owned surfaces — branch, worktree registration and directory,
session ownership evidence, Docker containers/networks/volumes/images for the
environment's declared projects (including all declared project-owned volumes of
a confirmed orphaned isolated environment after project-label verification, while
foreign, unlabelled and unmanaged persistent volumes stay protected) and
temporary artifacts. The result reports its
`Completeness` with `Scope: environment-owned-surfaces`, the checked surface list,
`SharedBuildCacheRetained: true` and `SharedBuildCacheDisposition:
native-gc-managed-retained`, plus the shared cache `BuildCache` disposition
(`Ownership: shared`, `Retained: true`, `Removed: false`). The shared BuildKit
build cache is not removed by batch cleanup and is not an environment-owned
removal surface, so its retention neither counts as a residual nor permits a
false completeness claim. Incomplete cleanup, any residual environment-owned
surface or a refused environment is reported non-zero, never as success. It uses the native
Git/Worktrunk/OpenCode/Compose mechanisms and never runs a global prune,
`--rmi all`, `-v` against protected stacks or arbitrary deletion.

The legacy one-time cleanup is a separate explicit operator-authorised action,
`.\Makefile.ps1 docker-lifecycle legacy-cleanup --preflight` then `--yes`, limited
to the exact declarative allowlist of images `mkobi-frontend:node24-q`,
`mkobi-frontend-dev:node24-q`, `mkobi/codex-gate:6728938`,
`mkobi/nginx:plotly4-q`, `mkobi/nginx:node24-q` and unlabeled zero-container
networks `mkobi-b07-d28dc1a3_default`, `mkobi-b07-d28dc1a3-parity_default`. Its
preflight verifies the recorded image ID, the expected legacy label set, no
Compose project label and no referencing container; it skips absent entries as
already-clean success, performs exact `docker image rm <tag>` / `docker network rm
<name>` without force, verifies absence and makes a second run mutation-free.
Base/third-party images, the BuildKit builder state, persistent data, `backups/`,
active-session environments and unmanaged persistent data are never candidates.

## 7. Deliver one consolidated report

### Summary

Baseline ref/SHA and HEAD committer date, observed timestamp, environment totals
and counts by top-level classification (`KEEP_ACTIVE`, `CANDIDATE_REVIEW`,
`RETAIN_FOR_PHASE_2`), branch and worktree totals, counts by surface action,
Phase 2 queue sizes, and staleness counts (more than one calendar month older, not
stale by date, unknown) separately for branches and worktrees. State which five
surfaces were inspected and state the per-environment totals for Docker resources
and temporary artifacts; never present only a Docker or only a Git report.
Include coverage gaps, unavailable native facts, coverage of sessions and any
blockers. Report local branches, actual remote branches, and remote-tracking refs
separately to avoid misleading totals; mark remote facts not gathered by the
supplemental read-only queries as `UNKNOWN` coverage gaps.

### Environments grouped by owner/worktree/session

| Environment key | Owner / worktree / session | Branch + worktree classification | Active sessions / Docker activity | Docker resources (containers/networks/volumes/images) | Temporary artifacts (protected/candidates) | Top-level classification | Recommendation | Confidence | Validator |
|---|---|---|---|---|---|---|---:|---|

Include every environment. Give concise reasons with concrete refs, SHAs, paths,
labels, session ids and evidence observations; mark unavailable evidence
explicitly. Use `NOT_REQUIRED` for independent validation of non-cleanup
recommendations.

### Branches

| Ref / scope | HEAD SHA / date | Last meaningful change / date (if known) | Gap vs baseline (days) / stale flag | Recommendation | Evidence / reason | Retained history / dependencies | Confidence | Validator |
|---|---|---|---|---|---|---|---|---:|---|

### Worktrees

| Absolute path | Branch / detached HEAD + SHA / date | Last meaningful change or activity / date (if known) | Gap vs baseline (days) / stale flag | Local state / activity | Recommendation | Evidence / reason | Confidence | Validator |
|---|---|---|---|---|---|---|---|---:|---|

### Docker resources and temporary artifacts

Report per environment the resource classes, ownership facts, volume
disposition, shared build-cache disposition (native-GC-managed/retained; observed
usage only if separately queried read-only, otherwise mark unobserved) and
temporary-artifact entries with protected/candidate status and reasons. Do not
list unmanaged persistent volumes or protected secret contents, and never
propose an item outside the declarative ownership/allowlist policy as confirmed.

### Agent sessions

Report per environment the native session ids/states, active status (`busy` and
`suspended` are active, `idle` is inactive), directory ownership evidence and
whether a session blocks environment cleanup.

### Final tech-lead recommendation

- Exact local and remote branches recommended for deletion (separate lists), and
  exact worktrees recommended for removal or metadata pruning.
- Exact Docker resources and temporary artifacts recommended for removal only as
  part of a whole-environment cleanup candidate; separate lists of protected and
  Phase 2 retained items.
- Whole-environment cleanup candidates with confidence, validator result,
  preflight command and exact environment keys; note that operator authorisation
  and a fresh preflight remain required.
- Branches, worktrees, sessions, Docker resources and temporary artifacts to
  retain for Phase 2, with a brief investigation question.
- Active/protected items to keep, prerequisites and dependency order.
- Confirmation of coverage, validation, and that no repository/worktree/session/
  Docker/filesystem changes or cleanup operations were performed; disclose any
  exceptions or blockers.

## Completion criteria

All observable environments are accounted for across all five surfaces (branch,
worktree, agent session, Docker resources and temporary artifacts, including
`.ai/tmp` and declared ephemeral paths), relative staleness is assessed for every
branch and worktree item (or explicitly marked unknown), every cleanup
recommendation is evidence-backed and independently validated, protected
completion evidence, persistent data and unmanaged persistent volumes are
retained, and ambiguous work is retained for Phase 2. The final result is a concise recommendation report, not a
cleanup execution or a full repository archaeology exercise.

## Planning handoff

This skill is **report-only**: it returns a working-environment report with
confidence scores, not numbered findings, and its safety boundaries forbid every
repository, session, Docker and filesystem mutation, so it invokes no planning
operation itself.

- **Route:** a caller that wants the report turned into work hands it to [plan-tasks](../plan-tasks/SKILL.md) as `RECONCILE` or `REPLAN` evidence under its own writing authorisation; this run requests neither.
- **Inputs that caller passes:** the report path, the pinned baseline revision and the accepted scope.
- **Output consumed verbatim:** the returned `dispositions` and `changed_ids`; a report sentence is not a disposition.
- **Permission barrier:** cleanup needs separate explicit operator authorisation and a fresh preflight, and a read-only request always returns the report.
- **Resume:** an interrupted run leaves the baseline, the inventory and the pending operation in its report; a successor reads the report.
- A link to the procedure is not evidence that it ran; the child trace and the state delta are.

Reference: https://git-scm.com/docs/git-worktree
