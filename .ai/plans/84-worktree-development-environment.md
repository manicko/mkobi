# Plan 84 - Worktree development environment on Windows

**Status** - Initial research and implementation started on 2026-12-05 from `dbed905577767a863f25381e28951756be13e338`. Integrated evidence is recorded against candidate `f231339`. The existing checkout is on `feat/react`. Merge rehearsals use disposable `main` branches. The project owner approves permanent adoption separately.

**Accountability** — DeepSeek V4.1 Flash supplies four independent sessions. Codex dispatches them, owns the serialized Windows test schedule, reviews evidence and routes failures back to the assigned agent. Each session owns only the files and sandbox named in its task.

| Task | Role and ownership | Start condition | Handoff |
| --- | --- | --- | --- |
| [244](../tasks/done/244-evaluate-opencode-native-worktrees_DONE.yaml) | Researcher A, OpenCode native PoC and A evidence | Start alongside 245 and 246 | Official references, Windows lifecycle evidence, PoC files and Makefile hook requirements |
| [245](../tasks/done/245-evaluate-worktrunk-integration_DONE.yaml) | Researcher B, Worktrunk PoC and B evidence | Start alongside 244 and 246 | Same evidence for B, including the exact Desktop steps and install requirements |
| [246](../tasks/done/246-implement-worktree-aware-makefile_DONE.yaml) | Implementor, Makefile and supporting project files | Audit and edit in parallel with both researchers | Reviewable candidate revision or patch, stable provisioning interface, command and resource inventory, scoped test evidence |
| [247](../tasks/done/247-validate-worktree-development-environment_DONE.yaml) | Initial comparison and validation | Archived and followed by [253](../tasks/done/253-verify-worktrunk-opencode-desktop-lifecycle_DONE.yaml) | Historical evidence and unresolved risks |

## Risk assessment

| Risk or complexity | Severity | Test or control |
| --- | --- | --- |
| Main data loss or cross-worktree cleanup | Critical | Existing Makefile uses `mkobi` and `mkobi-test`. Treat all pre-existing projects, data, worktrees and branches as protected. Require ownership checks against resolved paths and Compose metadata before any deletion. Test `fullclean` only against an owned disposable project with two live controls. |
| Resource collisions despite distinct Compose names | High | Audit published ports, explicit names, image tags, bind mounts, volumes, networks and inherited shell overrides. Prove stable identity across re-runs and two live worktrees. Test port collisions and startup failures with a third project present. |
| Desktop behavior differs from documented CLI behavior | High | Existing native worktrees are outside the repository. The working copy already has an uncommitted `.worktrees` setting. Verify the installed Desktop build honors it and test the agent's first command, the actual checkout path and Desktop state after lifecycle operations. |
| Worktrunk and Desktop own different lifecycle steps | High | Verify external worktree discovery and whether Desktop creation can trigger Worktrunk hooks. Count user and agent commands on the normal path. Identify the Worktrunk executable by version and provenance since `wt.exe` can be a Windows Terminal alias. |
| Credentials and paths cross trust boundaries | High | Derive or provision approved local development values from declared sources. Exercise special characters and missing values with synthetic secrets. Capture only redacted results. Verify targeted access for shared fixtures, Desktop tools and Docker without broad permission grants. |
| Readiness, retries and partial setup | High | Inject failures in template resolution, dependency sync, port binding and service startup. Verify repeated and overlapping initialization of the same worktree and independent initialization of a second worktree. Confirm that a failed run cannot report ready and that retry does not replace user edits. |
| Dirty branch, merge conflicts or rejected checks | High | Use a disposable `main` seeded from the recorded development baseline. Use conflicting commits, dirty state and a failing check to verify recovery. Confirm safe squash, branch deletion and worktree removal only after a successful merge into the intended target. |
| Shared Windows UI, Docker and THEISS capacity | Medium to high | Start research and implementation concurrently. Serialize UI input to the shared Desktop and all Docker lifecycle, THEISS uploads, cleanup and benchmark operations across this plan and existing work such as 216 and 240. |
| Existing environment or dependency baseline changes during qualification | Medium to high | Record commit, pending changes, tool versions and active projects before checks. Build candidate and controls from known inputs. Track broad failures on the main baseline separately and replay affected checks after candidate changes. |

## Execution and coordination

1. Freeze a common Git revision. Use separate disposable checkouts for A, B, implementation and validation. Keep the live repository, uncommitted `.opencode`, ignore and Compose changes, and pre-existing worktrees outside their write scope. Test pending configuration, when relevant, as an explicitly recorded isolated overlay. Keep PoC configurations isolated and reviewable.
2. Start 244, 245 and 246 in parallel. The researchers test Git and tool behavior with lightweight hook probes first. Implementor publishes the proposed Makefile interface, exit behavior and ownership scheme before integration. Researchers adapt their candidates to that interface. The manager scripts and hooks call the same Makefile commands and pass only lifecycle context.
3. Codex records phase, revision, next action, blockers and the active host test holder in the log below. Agents report after preflight, once they have a meaningful handoff and whenever blocked. Release the host test slot after reporting the surviving resources and evidence. Parallel work may include official-source research, source review and isolated host-only checks. Runtime resource operations wait for the single slot. Distinct environments may stay live together while operations on them are sequenced to demonstrate coexistence.
4. Run 247 using a separate session once handoffs converge on one candidate. Suggested serial order is main baseline, A lifecycle, B lifecycle, destructive isolation matrix, any approved THEISS upload, then any benchmark. Test the unmodified main identity and command resolution without writing to legacy Docker resources. Rehearse legacy-name destruction only on an isolated Docker engine. Otherwise exercise cleanup against owned projects and record the live legacy-name case as blocked. Coordinate test execution with other host work and use a bounded check or controlled fixture unless evidence requires THEISS.
5. Assess every criterion as Pass, Fail or Blocked on observed evidence. Route a failure to its task owner and rerun affected checks on the new revision before accepting. Desktop, Docker and permission blockers keep affected gates open. The validation report may recommend A, B or defer adoption. The project owner reviews the comparison before permanent installation or default configuration.

## Acceptance and evidence

| Gate | Evidence required |
| --- | --- |
| Desktop qualification | For each candidate, try creating two separate worktrees through the installed OpenCode Desktop from the project. Record actual paths, first-command readiness, required manual steps and UI state after create, merge and remove. Alternative CLI creation and Desktop discovery are measured separately when a Desktop-first route fails. |
| Developer workflow | Run the existing frontend dependency install, TypeScript, Vitest, lint and production build paths and the existing Python dependency sync, Ruff, mypy and Docker-based test paths without a manual setup command in either worktree. Record command, result and the exact revision. |
| Isolation and recovery | Prove distinct effective resource ownership and live endpoints with main plus two worktrees. Verify fixture mount mode, isolated mutable state, repeated initialization, controlled failure, safe retry and readiness. Cover caller working directory, spaces and worktree shapes seen on Windows. |
| Merge and removal | Exercise successful merge into disposable `main`, squash, conflict, failed checks, safe recovery, branch and worktree removal and scoped Docker cleanup. Record Git and Desktop state. Preserve unmerged or dirty work during failure. |
| Protected controls | Compare the original main and sibling resource inventory and a representative data marker before and after removing one environment. Verify the baseline main commands on the frozen candidate and report regressions or inherited blockers. |
| Delivery | Candidate Makefile and scoped supporting files, two PoC configurations and replay steps, and a short comparison covering official claims versus observations, Windows limitations, manual steps, operational cost, recommendation and blockers. |

For each live check, record the case, tool/version, revision, command or Desktop action, expected and observed result, exit code or equivalent UI outcome, and redacted runtime evidence. Include timestamps and sanitized resource identifiers when comparing state. Keep temporary run files under `.ai/tmp`. Store reviewable research and validation results under `.ai/research`.

## Dispatch log

| Stage | State |
| --- | --- |
| Planning | Tasks 244-247 drafted for the four DeepSeek roles. |
| Dispatch | OpenCode started three separate `opencode-go/deepseek-v4.1-flash` sessions. Tasks 244 and 245 are assigned to the A and B research clones, respectively, and 246 to the Makefile clone. The initial dispatch covers official-source research, probe preparation and host-only implementation. |
| Lifecycle interface | 246 published a provisional interface in its `.ai/tmp/246-lifecycle-interface.md`. Codex forwarded the same draft to both research clones. Implementation and integration evidence are pending. |
| Integrated candidate | `f231339` in `.ai/tmp/worktree-evaluation-84/246-candidate`, based on `f60425a`. Both PoCs call the candidate's `init`, `stack-info --json` and `fullclean --yes` interface. |
| Host test slot | Released after the sequential two-stack Docker probe. Both temporary stacks were removed. The inventory of each primary project matched before and after. |
| Acceptance | The [244](../research/244-opencode-native-worktrees.md), [245](../research/245-worktrunk-integration.md), [246](../research/246-worktree-aware-makefile.md) and [247](../research/247-worktree-development-validation.md) reports preserve the original evidence. The [253 report](../research/253-worktrunk-open-code-desktop-lifecycle.md) records agent-side checks. The operator creates worktrees and manages sessions in Desktop through the normal workflow. |
