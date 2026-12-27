# Codex Desktop reviewer launcher environment mechanism

**Task 562 · Plan 112 EXTEND (R512-REVIEWER-DESKTOP-01) · Batch 512 · PERF-04 · OBJ-033**  
**Actor:** researcher · **Date:** 2026-12-27  
**Revision observed:** `f2352d4a` (clean worktree; live state re-observed at this revision; the task record cites
HEAD `954003d1d48d102fd02591dabe7cf9ff589a7fd2` for the planning observation)  
**Research verdict:** `go-with-changes` (mechanism proven at component level; exact 563 amendments required;
live fresh-Desktop proof is an operator-run acceptance step)

This report answers one question for task 562. It is research only: no source code, task, status, plan,
documentation, installed launcher, DPAPI file, Codex/Desktop configuration or GitHub setting was changed.
The only repository write is this report; probe scratch under `.ai/tmp/562/` was removed after the probe.

## Question

Which launch/restart mechanism makes the launcher's process-local `GH_REVIEW_TOKEN` available inside a
local Codex Desktop reviewer session — including the commands the agent runs — while an already-running
Desktop that may not inherit the new environment is handled deterministically, and with no write to a
global Windows environment variable, project configuration, argv or log?

## Current state observed (read-only)

Observed on 2026-12-27 (Windows 11 Professional 10.0.26300, PowerShell 7, Windows account `Om`):

| Surface | Observation |
|---|---|
| Codex CLI | `codex-cli 0.180.0` (npm install at `%APPDATA%\npm\node_modules\@openai\codex\...\bin\codex.exe`). `codex app`, `codex app-server daemon start|restart|stop|version`, `codex app-server generate-json-schema` exist. `codex --no-daemon` exists at root and works before subcommands; `codex exec`/`codex review` reject `--no-daemon` when placed after the subcommand. |
| Codex Desktop | MSIX package `OpenAI.Codex` version `26.1218.6710.0` at `C:\Program Files\WindowsApps\OpenAI.Codex_26.1218.6710.0_x64__2p2nqsd0c76g0`. Manifest: application `App` executable `app/ChatGPT.exe`, `uap3:AppExecutionAlias Alias="chatgpt-desktop.exe"`; protocol `codex` with `--single-argument %1`. Alias exists at `%LOCALAPPDATA%\Microsoft\WindowsApps\chatgpt-desktop.exe`. |
| Desktop process state | Desktop was already running: main `ChatGPT.exe` PID `13140`, created 2026-12-26 10:42:05, parent `explorer.exe` (`33344`); 11 `ChatGPT.exe` processes total. Its local app-server child `codex.exe` PID `15080` (created 2026-12-26 10:42:08, parent Desktop helper `3996`). Desktop log `2026-12-26 ...-3996-...log` records `stdio_transport_spawned ... pid=15080 argsCount=24` for `app\resources\codex.exe`; Desktop also connected to hostId=durable over websocket. |
| Desktop health detection | `codex doctor --json` reported `desktop.app.version.details.running = "false"` while 11 `ChatGPT.exe` processes from the package existed. `doctor` is therefore not a reliable already-running detector. |
| Background daemon | `codex app-server daemon version` returned `{"status":"running","backend":"pid","managedCodexPath":"C:\\Users\\Om\\.codex\\packages/app-server-daemon/current/bin/codex.exe","managedCodexVersion":"0.180.0","socketPath":"C:\\Users\\Om\\.codex\\app-server-control\\app-server-control.sock","cliVersion":"0.180.0","appServerVersion":"0.180.0"}`. `daemon.pid` records PID `8980`, created 2026-12-27 00:00:08, parent `18876` (no longer exists); updater PID `7788`; both detached. |
| Installed launcher and DPAPI | `%USERPROFILE%\.mkobot\Start-Review.ps1` (1230 bytes, LastWriteTime 2026-12-24 11:09:27) and `review-token.dpapi` (622 bytes, 2026-12-24 11:05:09) present. Neither was read (secret file content), decrypted, executed or modified. Recipe 18 in `docs/99-reference/agent-verification-playbook.md` is the versioned single-runner contract; the review-lane texts (validate-implementation `SKILL.md` §9, `references/review-design.md`, `references/pr-review-lane.md`, `.codex/agents/validator.toml`, `.opencode/agents/validator.md`) require the launcher and fail closed without it. |
| User Codex config | `%USERPROFILE%\.codex\config.toml` contains no `shell_environment_policy`, no `daemon_auto_start` override and no `CODEX_APP_SERVER_USE_LOCAL_DAEMON` setting. `codex features list` reports `daemon_auto_start stable true`. |
| App-server schema | Generated schema under `.ai/tmp/codex-schema` (from earlier planning scratch; read-only here): `env` appears only in `command/exec` (`CommandExecParams.env`) and in the `LocalShellAction` type definition (nested in `ThreadResumeParams` and the protocol schema). `thread/start`, `turn/start`, `thread/shellCommand` and `thread/resume` command params expose no per-thread/per-session environment override. |

## Compared alternatives with evidence

### 1. Launcher starts Desktop (`codex app` or the Desktop executable) as its child — `codex app` rejected; direct exe not a supported path; execution alias is viable

- **`codex app` does not create a child Desktop process and cannot transport the environment.**
  Official source at tag `rust-v0.180.0`, `codex-rs/cli/src/desktop_app/windows.rs`:
  `run_windows_app_open_or_install` checks the package with
  `powershell.exe -NoProfile -Command "Get-StartApps | Where-Object AppID -Like 'OpenAI.Codex_*!App' ..."`,
  then calls `open_url("codex://threads/new?path=<workspace>")` where `open_url` runs
  `powershell.exe -NoProfile -Command "& { param($target) Start-Process -FilePath $target }" <url>`.
  `Start-Process` on a `codex://` URI performs ShellExecute/protocol activation and returns; the
  spawned PowerShell child exits immediately and `codex app` itself then exits. The Desktop app (new or
  existing) is activated by the shell/AppModel, not created as a child of the launcher, so the launcher's
  environment block is not inherited. The installed CLI binary contains the same strings
  (`Opening workspace`, `Desktop app not found; opening Windows installer`, `After installing the Desktop
  app, open workspace`, `Get-StartApps`), confirming the binary matches the 0.180.0 source.
- **Direct execution of `app\ChatGPT.exe` under `Program Files\WindowsApps`** is not a documented or
  stable interface: the path is version-specific (`OpenAI.Codex_26.1218.6710.0...` changes on each
  update), it bypasses package activation identity used by the packaged app, and the Desktop app takes a
  single-instance lock (`requestSingleInstanceLock` / `second-instance` in `app.asar`). It was not run and
  is not recommended.
- **`chatgpt-desktop.exe` App Execution Alias is a supported child launch and does inherit the caller
  environment.** The package manifest declares this execution alias for `app/ChatGPT.exe`. A generic
  App Execution Alias probe with the packaged Notepad app (same Windows AppModel mechanism) showed the
  alias stub process inheriting a dummy environment variable and the packaged app process inheriting it as
  its direct child (`probePresent=True`; see probe section). The alias stub exits immediately after
  starting the app, so a launcher must not rely on the alias PID for lifetime; it must find and wait on
  the launched package `ChatGPT.exe` process tree.
- Inside a fresh Desktop, the local app-server is a child of Desktop. Read-only inspection of the
  installed `app.asar` shows the stdio app-server is spawned with
  `env = { ...process.env, LOG_FORMAT:"json", RUST_LOG: ..., CODEX_INTERNAL_ORIGINATOR_OVERRIDE: ... }`
  and deletes only Codex-internal variables (`CODEX_ELECTRON_USER_DATA_PATH`, `CODEX_CLI_PATH` when not
  matching, internal MCP/runtime binding variables, `CODEX_WINDOWS_REGISTERED_CORE` in some cases); it
  does not strip `GH_REVIEW_TOKEN`. Observed Desktop logs show this local stdio app-server spawn
  (`pid=15080`). Therefore, if a fresh Desktop process inherits the launcher environment, its local
  stdio app-server inherits it, and agent shell commands inherit from the app-server (proven separately
  below). Desktop also has a separate `durable` (websocket/background) host connection; local threads use
  the local stdio host, and the durable/cloud host must not be used for the reviewer session.

### 2. Launcher-owned `codex app-server daemon start|restart|stop` — rejected

Evidence from the official `codex-rs/app-server-daemon/README.md` (tag `rust-v0.180.0`) and observed state:

- "Shared clients use the environment inherited when the daemon started. Opening a new terminal or
  clearing variables there does not clear the running daemon's environment; per-client environment
  isolation is not provided."
- "`start` is idempotent and returns after app-server is ready ..."; "`restart` stops any managed daemon
  and starts it again." The daemon is a "detached process" with a detached updater loop; its state lives
  under `CODEX_HOME/app-server-daemon/`.
- Observed: `codex app-server daemon start` under a dummy variable returned `{"status":"alreadyRunning",
  ...}` with `daemon.pid` still PID `8980`; the daemon process environment did not contain the dummy
  variable. `restart` would stop the shared, pre-existing, unowned daemon and start a new detached daemon
  with the launcher environment; the token would then persist in a detached process after the launcher
  exits, shared by all daemon clients, and the updater may later restart the daemon. This violates the
  process-local credential boundary, the "never kill an unowned process" constraint and the "no new
  service" constraint. The daemon must not be stopped or restarted by the launcher.

### 3. App-server protocol `env` override for agent-run commands — insufficient coverage; rejected as the mechanism

From the generated schema (`.ai/tmp/codex-schema`):

- `v2/CommandExecParams.json` has `env`: "Optional environment overrides merged into the server-computed
  environment. Matching names override inherited values. Set a key to `null` to unset an inherited
  variable." This applies only to the standalone `command/exec` RPC issued by the protocol client itself;
  it does not configure a Desktop UI conversation or the agent's own tool commands.
- `LocalShellAction` (inside `ThreadResumeParams.json` / protocol schema) has an `env` field, but this is
  a model/action type (Responses API local-shell action), not a client-set thread/session environment;
  putting the credential into model-visible input would also violate the transcript/secret boundary.
- `ThreadStartParams.json` and `TurnStartParams.json` have no `env` field. `ThreadShellCommandParams.json`
  has `command`, `threadId`, `timeoutMs` only.
- Therefore there is no reliable per-thread/per-session environment override for all agent commands. The
  `command/exec` override is useful for the probe and remains a documented API, not a launcher mechanism.

### 4. Other documented mechanisms — rejected

- Writing `[shell_environment_policy] set = ...` or Desktop "shell environment" settings would persist the
  token into project/Codex configuration: prohibited and persistent.
- `codex://threads/new?path=<workspace>` deep link carries only the workspace path; it cannot carry
  environment variables and uses protocol activation (see alternative 1).
- `codex app-server` remote/`--remote`/`exec-server` or `thread/environment/attach` would require a new
  service/helper and is not exposed to the Desktop UI for launcher injection; `README.md` states there is
  no documented path to reuse the already-open Desktop app-server or to inject client-side env per session.
- Global/User/Machine Windows environment variable (`setx`, registry, scheduled task) is prohibited.

### 5. No viable mechanism — not selected

A viable mechanism exists: launcher-owned fresh Desktop through the package's App Execution Alias, with
process-based already-running refusal and the daemon exclusion corrections below.

### Already-running Desktop comparison

| Approach | Result |
|---|---|
| Detect and fail closed with exact operator instructions to fully exit and relaunch through the launcher | **Recommended.** Deterministic; no unowned process touched; no global/config write. Detected by package process path, not by `codex doctor` (observed false negative while 11 `ChatGPT.exe` processes existed). |
| Launcher-owned restart of a launcher-owned process | Not applicable to an existing Desktop started outside the launcher; killing an unowned Desktop is forbidden. A Desktop was already running in this environment and was not touched. |
| Attach to an existing instance that cannot receive the variable | **Refused.** Desktop `requestSingleInstanceLock`/`second-instance` forwards activation to the primary process; the primary's environment cannot be changed by a second launch. Existing Desktop main PID `13140`, its local app-server PID `15080` and daemon PID `8980` all lacked the dummy probe variable while the launcher shell had it set. |
| Never kill unowned process | Observed and preserved; no Desktop or daemon process was stopped. |

## Local probe evidence (dummy variable only; no real token read or decrypted)

A random dummy variable `MKOBOT_LAUNCHER_PROBE=dummy-<random>` was used in every probe. `GH_REVIEW_TOKEN`
was never read, decrypted, printed, echoed or passed; the DPAPI file and installed launcher were not
modified. Scratch scripts and isolated `CODEX_HOME` lived under `.ai/tmp/562/` and were removed.

1. **Environment and process inventory (read-only).**
   - `codex --version` → `codex-cli 0.180.0`.
   - `codex app --help`, `codex app-server --help`, `codex app-server daemon start|restart|stop --help`
     (all exit 0; `codex app` help notes "Launch the Desktop app (opens the app installer if missing)").
   - `codex doctor --json`: `desktop.app.version.details.running = "false"` and version
     `26.1218.6710.0`; `app_server.status` running with the control socket path; despite `running=false`,
     `tasklist`/CIM showed 11 `ChatGPT.exe` processes including main PID `13140` (parent `explorer.exe`).
   - `codex app-server daemon version` → running, backend `pid`, CLI/app-server versions `0.180.0`
     (output in the current-state table).
   - Process tree: Desktop main `13140` (2026-12-26 10:42:05), helper `3996`, local app-server `15080`
     (2026-12-26 10:42:08), durable daemon `8980` (2026-12-27 00:00:08, dead parent `18876`), updater
     `7788`, and an unrelated `codex.exe` `26360` (parent node `20316`). None was stopped.

2. **Dummy environment inheritance probe with a read-only PEB reader.**
   The probe read only the named dummy variable from the target process environment (no other variable
   values were read or printed); the script was scratch under `.ai/tmp/562/read-proc-env.ps1`.
   - Sanity child: spawned `cmd.exe /d /c "ping -n 30 127.0.0.1 > nul"` with
     `MKOBOT_LAUNCHER_PROBE=dummy-9d081d78f5dd`; result `Present=True, Value=dummy-9d081d78f5dd`; child
     stopped; `dummy-removed-from-current=True`.
   - Packaged app execution alias (generic AppModel evidence, packaged Notepad
     `%LOCALAPPDATA%\Microsoft\WindowsApps\notepad.exe`): shell PID `28908`, alias stub PID `9280`
     (`HasExited=True` after launch), packaged `Notepad.exe` PID `31612` with parent `9280`, created after
     launch, `probePresent=True` with dummy `dummy-ae0724d79947`. The probe stopped only the new Notepad
     PID; `notepadAfterCleanup=` empty; `dummyRemoved=True`. Second lifecycle run: alias PID `28264`
     exited immediately (`aliasHasExited=True`) while Notepad PID `18824` (parent `28264`) remained.
     Conclusion: the execution alias stub is a short-lived child whose packaged app child inherits the
     caller's environment; the launcher must discover/wait on the packaged `ChatGPT.exe` process tree, not
     the alias PID.
   - Already-running Desktop/daemon: while `MKOBOT_LAUNCHER_PROBE=dummy-fa5dd010bef9` was set in the
     probe shell, read-only PEB probe results were: Desktop main `13140` `probePresent=False`; local
     app-server `15080` `probePresent=False`; daemon `8980` `probePresent=False`. Cleanup:
     `currentProcessProbeRemoved=True`, `userEnvProbe=False`, `machineEnvProbe=False`.
   - `codex app` protocol activation was not executed against the live Desktop because it would open/focus
     the user's Desktop UI and could create a new thread draft; its behavior is settled by the exact
     version-matched source and binary strings above (returns after `Start-Process`; no child process; no
     env transport; existing instance cannot receive env).

3. **Daemon start idempotency probe.**
   `codex app-server daemon start` with `MKOBOT_LAUNCHER_PROBE=dummy-...` returned
   `{"status":"alreadyRunning","backend":"pid",...}`; `daemon.pid` remained PID `8980` with identical
   identity record; `daemonProbePresent=False`; `currentProbeRemoved=True`. `restart`/`stop` were not run
   (would affect the unowned shared daemon).

4. **Isolated app-server stdio probe (scratch, isolated `CODEX_HOME`).**
   Started the codex 0.180.0 executable as `codex app-server --listen stdio://` as a child with an
   isolated `CODEX_HOME` under `.ai/tmp/562/codex-home`, `MKOBOT_LAUNCHER_PROBE` set to a dummy and
   `GH_REVIEW_TOKEN` removed from the child env. JSON-RPC over stdio (`initialize`, `command/exec`,
   `thread/start`, `thread/shellCommand`):
   - `initialize` → ok.
   - `command/exec` with `cmd.exe /d /c "if defined MKOBOT_LAUNCHER_PROBE (echo present) else (echo absent)"`:
     no `env` override → `stdout="present"`, exit 0; `env: { MKOBOT_LAUNCHER_PROBE: null }` →
     `stdout="absent"`; `env: { MKOBOT_LAUNCHER_PROBE: "dummy-override" }` → `stdout="present"`.
   - `thread/start` (`ephemeral: true`) → ok; `thread/shellCommand` returned `{}` and the marker file was
     not written within 15 s (`observed: null`) — inconclusive, likely requires an active turn/session;
     recorded as a limitation, not as a negative result.
   - Probe cleanup: app-server stdin closed, `appserverExitCode=0`; isolated `codex-home` removed.
   - Source confirmation of the agent-command path: `codex-rs/protocol/src/shell_environment.rs` and
     `config_types.rs` at `rust-v0.180.0`: `ShellEnvironmentPolicy::default()` is
     `inherit: All`, `ignore_default_excludes: true`, empty excludes/set/include_only. `create_env` builds
     command env from `std::env::vars()` (the app-server process env) and applies the policy;
     `NON_INHERITABLE_ENV_VARS` contains only Codex internal vars (`CODEX_EXEC_SERVER_NOISE_AUTH_TOKEN`,
     `NODE_REPL_AUTH_TOKEN`, `CODEX_GUARDIAN_DECISIONS_API_KEY`, workload-identity vars) and does not
     contain `GH_REVIEW_TOKEN`. `codex-rs/core/src/unified_exec/process_manager.rs` uses the same policy
     for the agent `exec_command` tool. The local `config.toml` has no `shell_environment_policy` and no
     Desktop `shellEnvironment` keys were found in `%USERPROFILE%\.codex\config.toml` or global state.

5. **CLI TUI shared-daemon finding (material).**
   - `codex features list` → `daemon_auto_start stable true`.
   - `codex-rs/tui/src/startup_orchestration.rs` (`rust-v0.180.0`): with `DaemonAutoStart` enabled,
     `implicit_connection`, `!cli.no_daemon` and no daemon exclusion, the TUI calls
     `codex_app_server_daemon::start_with_features_classified` (which returns `alreadyRunning` on the
     existing socket) and sets `app_server_target = LocalDaemon { socket_path }`; only `--no-daemon` (or
     a daemon exclusion such as `-c`/profile) selects the embedded server. `codex_rs/app-server-daemon/README.md`
     states shared clients inherit the environment captured when the daemon started and have no per-client
     isolation. The running daemon PID `8980` started 2026-12-27 00:00:08 (before this session) has no
     launcher token. Therefore `codex` CLI launched by the current single-runner launcher without
     `--no-daemon` can attach to the shared daemon (no token in agent commands) or, if no daemon exists,
     auto-start a detached daemon inheriting the token that persists after the launcher exits — both
     violate the credential boundary. `codex --no-daemon <subcommand>` is accepted at root for `resume`,
     `exec` and `review` (verified with `--help`); `codex exec --no-daemon` (flag after subcommand) is
     rejected, so the launcher must insert `--no-daemon` before `RunnerArgs`.
   - Desktop's local app-server path does not use daemon auto-attachment for local stdio: app.asar's local
     host uses the websocket local daemon only when `CODEX_APP_SERVER_USE_LOCAL_DAEMON` is truthy (and
     `CODEX_APP_SERVER_FORCE_CLI` is not `1`, `CODEX_CLI_PATH` is unset, no custom CLI command, and
     `app-server daemon version` succeeds); otherwise it spawns the bundled stdio app-server. Current
     environment has no such variable and the observed Desktop spawned local PID `15080` via stdio.

6. **Cleanup proof.**
   - Dummy variable absent from current process env after each probe (`currentProcessProbeRemoved=True`);
     `[Environment]::GetEnvironmentVariable('MKOBOT_LAUNCHER_PROBE','User')` and `...'Machine'` both
     `False`.
   - Helper processes: cmd child, Notepad alias/child, and isolated app-server were stopped (Notepad
     remaining empty; app-server exit 0); pre-existing Desktop/daemon PIDs `13140`, `15080`, `8980`,
     `7788`, `26360` unchanged and untouched.
   - Scratch directory `.ai/tmp/562/` (both probe scripts and isolated `codex-home`) removed; no
     `thread-probe.txt` remains.
   - Installed launcher `Start-Review.ps1` (1230 bytes, 2026-12-24 11:09:27) and
     `review-token.dpapi` (622 bytes, 2026-12-24 11:05:09) unchanged; no token value read, decrypted or
     printed; no GitHub action performed; repository diff contains only this report.

## Exact recommended design for `Start-Review.ps1` (for task 563; not applied here)

Keep the existing single script, DPAPI path and decryption unchanged; add explicit mode selection and
make the launch mechanism deterministic. Parameter order (all named; `PositionalBinding = $false`):

```powershell
[CmdletBinding(PositionalBinding = $false)]
param(
    [string] $SecretFile = (Join-Path $env:USERPROFILE '.mkobot\review-token.dpapi'),
    [ValidateSet('CLI', 'Desktop')]
    [string] $Mode = 'CLI',
    [ValidateSet('codex', 'opencode')]
    [string] $Runner = 'codex',
    [Parameter(ValueFromRemainingArguments)] [string[]] $RunnerArgs
)
```

Validation order and behavior:

1. **Secret-file check (both modes).** If `-SecretFile` is missing, throw the existing message
   `Reviewer credential file not found: $SecretFile` (exit non-zero, no token set). Preserve
   `Get-Content -LiteralPath $SecretFile | ConvertTo-SecureString` and
   `[System.Net.NetworkCredential]::new('', $secure).Password` exactly; do not print the password.
2. **Mode argument validation.** `ValidateSet('CLI','Desktop')` default `CLI` preserves every existing
   invocation. In `Desktop` mode, reject `-Runner` if explicitly bound (`$PSBoundParameters.ContainsKey('Runner')`)
   or non-empty `$RunnerArgs` with a typed error such as
   `Runner arguments are only valid in CLI mode; run Start-Review.ps1 -Mode Desktop without arguments`
   (exit non-zero, no token set). `-Runner codex|opencode` and remaining args remain fully supported in
   `CLI` mode.
3. **CLI mode (preserved contract plus daemon isolation).**
   - Decrypt DPAPI into process-local `$env:GH_REVIEW_TOKEN`.
   - Invoke `& $Runner --no-daemon @RunnerArgs` when `$Runner -eq 'codex'` (the flag is placed before
     `RunnerArgs`; verified accepted for root `codex`, `resume`, `exec`, `review`; `exec`/`review` reject
     it only when placed after the subcommand). Invoke `& $Runner @RunnerArgs` when
     `$Runner -eq 'opencode'` (opencode is unaffected by the Codex daemon).
   - Cleanup in `finally`: `Remove-Item Env:GH_REVIEW_TOKEN -ErrorAction SilentlyContinue`. This keeps the
     app-server embedded in the launcher child process tree and prevents attach to/auto-start of the
     shared background app-server daemon.
4. **Desktop mode (recommended mechanism).** Before decrypting or setting any token:
   a. **Detect an already-running Desktop by package process path.** Enumerate
      `Get-CimInstance Win32_Process -Filter "Name='ChatGPT.exe'"` and match
      `$_.ExecutablePath -like '*\WindowsApps\OpenAI.Codex_*\app\ChatGPT.exe'` (read-only; do not use
      `codex doctor`, which returned `running=false` while 11 processes existed). If any match, throw a
      deterministic fail-closed error naming the PIDs and the operator action, for example:
      `Codex Desktop is already running (ChatGPT.exe PID <pids>) and cannot receive this session's
      environment. Fully exit Codex Desktop from the tray (Quit); confirm no ChatGPT.exe from
      OpenAI.Codex remains; then rerun Start-Review.ps1 -Mode Desktop.` The launcher must not kill or
      attach to the running process; exit non-zero and set no token.
   b. Resolve `$desktopAlias = Join-Path $env:LOCALAPPDATA 'Microsoft\WindowsApps\chatgpt-desktop.exe'`.
      If absent, throw `Codex Desktop execution alias not found: $desktopAlias. Install the Codex Desktop
      app, then rerun Start-Review.ps1 -Mode Desktop` (exit non-zero, no token).
   c. Fail closed if `$env:CODEX_APP_SERVER_USE_LOCAL_DAEMON` is set (this would make Desktop's local host
      use the shared daemon/websocket instead of spawning its local stdio app-server); message:
      `CODEX_APP_SERVER_USE_LOCAL_DAEMON is set; Desktop local sessions would attach to a shared daemon.
      Clear it in this shell and rerun Start-Review.ps1 -Mode Desktop`.
   d. Decrypt the DPAPI secret exactly as today into process-local `$env:GH_REVIEW_TOKEN`.
   e. Start the alias as a child (`Start-Process -FilePath $desktopAlias -PassThru`; do not pass the
      token or any approval/workspace argument on argv; the alias needs none; the user opens the review
      workspace in Desktop). Poll up to about 30 seconds for new package `ChatGPT.exe` process(es)
      (CreationDate at/after launch time, allowing a 2-second clock tolerance). If none appear, throw
      `Codex Desktop did not start through the launcher; no ChatGPT.exe from OpenAI.Codex was observed.
      Restart the launcher; publish nothing.` (exit non-zero; token removed in finally).
   f. Do not rely on the alias stub PID: it exits immediately while the packaged `ChatGPT.exe` tree
      continues. Wait until the newly launched package `ChatGPT.exe` process tree exits (so the token
      lifetime is bounded to the Desktop session), then let `finally` remove `Env:GH_REVIEW_TOKEN` from
      the launcher process. Desktop inherits its own copy only in the launcher-started process tree and
      its local stdio app-server/shell children; no token is written anywhere.
5. **Fail-closed cases (both modes).** Non-zero exit with the typed message and no token set when the
   secret file is absent/unreadable, mode/runner arguments are invalid, Desktop is already running, the
   Desktop alias is missing, Desktop does not start, or `CODEX_APP_SERVER_USE_LOCAL_DAEMON` is set. A
   session started without the launcher has no `GH_REVIEW_TOKEN` and fails closed without publishing, as
   today. Never print, echo, log or place the token in argv/config/global env.
6. **Secret-hygiene boundary.** The only token lifetime is the launcher process environment and copies
   inherited by the launcher-owned process tree (`codex` embedded app-server or fresh Desktop main
   process → Desktop local stdio app-server → agent shell commands); the launcher removes its own copy
   in `finally` when the child process tree exits. No User/Machine environment variable, project or Codex
   config, argv, transcript, log, report or artifact receives the token. No new service, dependency,
   credential store or helper script is introduced; the DPAPI file location/format and Recipe 18 gate /
   PERF-R24 publication procedure are unchanged.

## Trade-offs, compatibility impact and residual risks

- **Trade-off:** CLI mode with `-Runner codex` now runs with `--no-daemon`, losing shared background
  daemon/remote-control behavior for the reviewer session; that is required to keep the credential in the
  launcher-owned process tree and to make availability deterministic. `-Runner opencode` and all other
  CLI invocations remain compatible; the script interface keeps `-Mode` default `CLI`.
- **Trade-off:** Desktop mode requires a fresh Desktop launch; if Desktop is running (including tray/
  background processes), the launcher fails closed and the operator must fully exit it first. The
  launcher terminal remains occupied while Desktop runs (matching the token lifetime); the operator
  still opens the review workspace/thread in the Desktop UI (the alias launch does not open a workspace).
- **Desktop local-host requirement:** a reviewer session must use a local Desktop thread (hostId=local,
  the Desktop-spawned stdio app-server). Durable/remote/cloud Desktop threads execute on the shared
  daemon/remote host and do not have the launcher environment; they are out of scope and documented as
  unsupported for the review lane.
- **Residual risk:** if a user/Desktop setting configures `shell_environment_policy` with default
  excludes (`ignore_default_excludes = false` or an exclude matching `*TOKEN*`), agent shell commands
  will not see `GH_REVIEW_TOKEN` even when the app-server has it. Local config has no such setting and
  the source default is `ignore_default_excludes = true`; 563 acceptance must verify the effective policy.
- **Residual risk:** the exact fresh-Desktop launch through `chatgpt-desktop.exe` and an agent command in
  a live Desktop session were not executed in 562 because a Desktop instance started outside the
  launcher was already running (main PID `13140` since 2026-12-26 10:42) and must not be killed. The
  mechanism is supported by the exact-version source, installed manifest/app.asar, packaged-app alias
  inheritance probe (packaged Notepad), observed Desktop local app-server spawn/env propagation, and
  isolated app-server `command/exec` probe; the live Desktop UI/agent proof is the operator-run
  acceptance step for 563.
- **Residual risk:** `thread/shellCommand` in the isolated app-server probe returned `{}` without a
  written marker (inconclusive; likely requires an active turn); the agent-command env path is established
  from source (`shell_environment.rs`/`process_manager.rs`) and the `command/exec` probe.
- **Residual risk:** a future Codex/Desktop update can change the package identity/alias, the local-host
  stdio behavior, or add another daemon auto-attach path; 563 verification must re-check the installed
  version rather than assume this observation holds indefinitely.

## One acceptance check proving the boundary

**Acceptance check (563, operator-run once):** With `GH_REVIEW_TOKEN` absent from User/Machine
environment, project/Codex config, argv and logs, fully exit Codex Desktop including its tray/background
processes (verify no `ChatGPT.exe` from `OpenAI.Codex` remains), then run the installed launcher in
Desktop mode (`& "$env:USERPROFILE\.mkobot\Start-Review.ps1" -Mode Desktop`; the launcher keeps the
token process-local and waits for Desktop). In a **local** Desktop thread for the review workspace, the
agent runs a read-only detection/verification command without any manually supplied token (for example
`if ($env:GH_REVIEW_TOKEN) { 'present' } else { 'absent' }` followed by a read-only `gh api` call with
the token mapped to process-local `GH_TOKEN` in a `finally` block; verify the GitHub App installation/
identity for App `6375994`; no check run, review or other write). Expected: the agent observes
`present` and the read-only authenticated GitHub verification succeeds as mkobot. Then close Desktop;
the launcher exits and removes `GH_REVIEW_TOKEN`; verify the variable is absent from current/User/Machine
env, config, argv, logs, transcripts and the diff. As a deterministic negative control in the same check,
with Desktop already running, rerunning the launcher in Desktop mode must exit non-zero with the
already-running message and set no token (never silently proceeding); a session started without the
launcher must fail closed with no `GH_REVIEW_TOKEN`. Record the exact outputs and the cleanup proof.

## Research verdict and residual items

```yaml
research_verdict: go-with-changes
```

Exact adjustments task 563 must make before dispatch (attributed amendment, independently reviewed):

1. Replace any `codex app`/Desktop executable launch assumption with the launcher-owned
   `chatgpt-desktop.exe` App Execution Alias child launch, package-path process detection, post-launch
   `ChatGPT.exe` discovery/wait, and `finally` cleanup described above; never kill or attach to an
   already-running Desktop.
2. Add the already-running Desktop fail-closed preflight before token decryption/launch using package
   process path (not `codex doctor`), exact operator message, non-zero exit and no token; reject
   `-Runner`/remaining args in Desktop mode; fail closed when the alias is missing or launch does not
   produce a package `ChatGPT.exe`.
3. Correct CLI mode for the shared background app-server daemon: invoke `-Runner codex` as
   `codex --no-daemon @RunnerArgs` (root flag before subcommand args) so the reviewer session uses the
   embedded app-server and never attaches to/auto-starts the shared detached daemon; document the
   daemon rejection and the `-Runner opencode` unchanged path.
4. Document the Desktop local-host requirement (local thread, not durable/cloud host) and fail closed
   when `CODEX_APP_SERVER_USE_LOCAL_DAEMON` is set; update Recipe 18, validate-implementation §9 and
   references, both validator role texts, development-process merge gate and the append-only PERF-R25
   row with both modes, the process-local token boundary, already-running Desktop handling, rejected
   alternatives, the CLI `--no-daemon` rule and the verification criteria.
5. Add the operator-run fresh-Desktop acceptance/verification step and precondition (fully exit Desktop
   including tray; verify no package `ChatGPT.exe`; run launcher; local thread read-only authenticated
   GitHub verification as mkobot; close Desktop; cleanup proof) plus the existing-Desktop negative
   control and absent-token/absent-secret fail-closed checks; record the 562 live-Desktop limitation and
   the effective `shell_environment_policy` check.

```yaml
residual_items:
  - id: R562-1
    disposition: adopt-and-implement
    owner: 563 implementor
    detail: >-
      Use the package App Execution Alias chatgpt-desktop.exe (manifest: app/ChatGPT.exe) as the
      launcher child for fresh Desktop; codex app is rejected because windows.rs uses Start-Process on
      codex://... (protocol/ShellExecute activation) and returns without a child or env transport.
      Notepad execution-alias probe proved packaged child env inheritance; alias stub exits before the
      app, so discover/wait on the packaged ChatGPT.exe process tree.
  - id: R562-2
    disposition: adopt-and-implement
    owner: 563 implementor
    detail: >-
      Detect an already-running Codex Desktop by Win32_Process ChatGPT.exe with ExecutablePath under
      WindowsApps\OpenAI.Codex_*\app\ChatGPT.exe (codex doctor reported running=false while 11 package
      ChatGPT.exe processes existed). Fail closed before decrypting/setting the token with the exact
      message to fully exit Desktop from the tray and rerun -Mode Desktop; never kill or attach to the
      unowned process; fail closed if the alias is missing or no new package ChatGPT.exe appears.
  - id: R562-3
    disposition: adopt-and-implement
    owner: 563 implementor
    detail: >-
      Shared background app-server daemon is incompatible with the process-local credential:
      daemon_auto_start is effective true; codex CLI TUI attaches to the existing daemon (PID 8980,
      env without launcher token) or auto-starts a detached daemon that would retain the token after
      launcher exit; daemon README states no per-client env isolation; daemon start alreadyRunning
      returned same PID and no dummy env; restart/stop would disrupt an unowned shared daemon. Invoke
      -Runner codex CLI as codex --no-daemon @RunnerArgs (verified root flag accepted for root/resume/
      exec/review before subcommand; exec/review reject it after subcommand); never restart or stop the
      daemon from the launcher.
  - id: R562-4
    disposition: adopt-and-document
    owner: 563 implementor-and-documentation
    detail: >-
      Desktop local sessions must use the local stdio app-server spawned by Desktop with process.env
      (deletes only Codex-internal vars; observed child PID 15080). Fail closed in Desktop mode if
      CODEX_APP_SERVER_USE_LOCAL_DAEMON is set (would route local host to the shared daemon); document
      that durable/remote/cloud Desktop threads are not covered. Desktop's shellEnvironment settings,
      if configured with default excludes, could hide GH_REVIEW_TOKEN; local config has none and the
      source default is inherit=All, ignore_default_excludes=true.
  - id: R562-5
    disposition: defer-to-operator-acceptance
    owner: 563 verification owner (Codex/operator)
    detail: >-
      Live fresh-Desktop UI/agent command proof was not executed in 562 because an unowned Desktop was
      already running (main ChatGPT.exe PID 13140 since 2026-12-26 10:42) and must not be killed; no
      Desktop UI automation exists in this session. Component proofs: exact-tag source, manifest/app.asar,
      packaged-app alias env-inheritance probe, observed Desktop stdio app-server spawn, isolated
      app-server command/exec dummy-variable probe (inherited present, env null absent, env override
      present). 563 AC5(c) must run the operator precondition (fully exit Desktop including tray, no
      package ChatGPT.exe) and live local-thread read-only authenticated GitHub check; state the
      limitation honestly.
  - id: R562-6
    disposition: verify-in-563
    owner: 563 verification owner (Codex)
    detail: >-
      Isolated thread/shellCommand returned {} without executing the marker command within 15 s
      (inconclusive; likely needs an active turn). Agent-command env inheritance is supported by source
      (shell_environment.rs default inherit All, ignore_default_excludes true; process_manager.rs uses
      create_env from process env; GH_REVIEW_TOKEN is not in NON_INHERITABLE_ENV_VARS). 563 acceptance
      must assert effective shell_environment_policy does not exclude *TOKEN* and observe the real
      Desktop agent command seeing GH_REVIEW_TOKEN.
  - id: R562-7
    disposition: adopt-and-document
    owner: 563 implementor-and-documentation
    detail: >-
      Keep the script parameter order (SecretFile, Mode default CLI, Runner codex|opencode, RunnerArgs),
      preserve DPAPI decryption unchanged, reject Runner/RunnerArgs in Desktop mode, wait for the new
      ChatGPT.exe process tree so token lifetime is bounded to the launcher-started session, remove
      Env:GH_REVIEW_TOKEN in finally, never write the token to User/Machine env, project/Codex config,
      argv, logs, transcripts or reports, and add no service, dependency, credential store or helper.
      Verification criteria and docs (Recipe 18, SKILL §9, review-design, pr-review-lane, both validator
      role texts, development-process merge gate, appended PERF-R25) must carry both modes, the
      existing-Desktop message and the cleanup proof; review architecture, approval rules, access
      rights, PERF-R24, rulesets and CODEOWNERS remain unchanged.
```

## Limitations of this research session

- The existing Desktop (main PID `13140`) was running and its process tree/daemon were not killed,
  restarted or stopped; therefore a fresh Desktop launch through `chatgpt-desktop.exe`, a live Desktop
  agent command observing the dummy variable, and the UI-side already-running activation effect were not
  executed end-to-end. They are covered by exact-version source, installed manifest/app.asar inspection,
  the packaged-app alias probe, observed Desktop app-server spawn behavior, and isolated app-server
  `command/exec` evidence, and must be confirmed by the operator-run 563 acceptance check.
- `thread/shellCommand` did not produce an observable result in the isolated app-server probe; the
  agent-command environment conclusion rests on the source-defined environment path and the
  `command/exec` probe.
- `codex app` protocol activation and `codex app-server daemon restart|stop` were deliberately not run
  against the live Desktop/daemon to avoid UI disruption and modification of unowned processes; their
  behavior is settled by the version-matched source, README, observed state and the idempotent `start`
  probe.
