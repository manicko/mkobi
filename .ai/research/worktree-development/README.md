# Integrated Windows worktree replay

Run the probe from PowerShell 7 with the candidate checkout, OpenCode CLI,
pinned `git-wt.exe`, the official Worktrunk plugin file, and an existing scratch
directory. Pass the Desktop-bundled CLI explicitly when comparing it with the
separately installed CLI. No agent session is needed for the replay.

```powershell
pwsh -NoProfile -File .ai/research/worktree-development/Invoke-IntegratedProbe.ps1 `
    -Candidate $candidatePath `
    -OpenCode $openCodeCliPath `
    -Worktrunk $gitWtPath `
    -Plugin $worktrunkPluginPath `
    -RuntimeRoot $scratchPath
```

The probe creates new disposable Git repositories and a private OpenCode
database. OpenCode starts the native route with the project startup command and
the Worktrunk route with its project-local plugin and approved `pre-start`
hook. Both call the same candidate script. The command checks its return and
reads the worktree's `stack-info --json` result. The candidate revision,
Makefile hash, versions and worktree inventory go into `evidence.json` in the
run directory.

Add `-TestDocker` when the host Docker slot is free. This creates two owned
PostgreSQL/Redis test stacks sequentially, keeps both up for comparison, and
checks a second `init` while their host ports are already published. The
Worktrunk run corrupts only its synthetic `.env` and exercises `pre-remove`
before deleting that worktree. The probe then cleans its remaining stack and
compares the original `mkobi` and `mkobi-test` container, volume and network
inventories. The private OpenCode server is stopped at the end. The other
synthetic Git directories and the evidence are kept for inspection.

`--skip-deps` is part of this synthetic replay. Use the full project and its
normal `init`, test and build targets in the independent validation. The CLI
and API evidence covers the engine shipped with Desktop. GUI controls,
session attachment and an agent's first command require direct Desktop
observation.
