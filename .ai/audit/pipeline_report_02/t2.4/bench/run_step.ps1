<#
.SYNOPSIS
    One Task 2 benchmark step, end to end, with the probe-delivery lifecycle the
    plan's path-class invariant requires (F19/V-d, plan re-validation D3).

.DESCRIPTION
    Executes, in order:

      1. `preflight.py` — dataset, B07 envelope, stack shape, **path classes**
         (every measured path must be a named volume), disk, ports, quiescence;
      2. `quiescence.ps1` — the Windows-side host gate the in-container sampler
         cannot perform;
      3. `docker compose up -d` — which brings up the one-shot `probe-seed`
         service first; the worker waits for it to complete successfully, so a
         run can never start uninstrumented;
      4. verification that the probe code really is inside the container-local
         volume (not a bind), plus the runtime path-class receipt;
      5. optionally the S00b mount-class positive control (`-Control`);
      6. the 35-member driver (`run_full.py`);
      7. teardown of the measured worker, which is what makes the probe write its
         exit document, then `docker cp` of the probe volume to the run directory
         — the evidence has to leave the volume before `down -v`.

    Nothing here starts a container by itself beyond step 3, and the only
    container it stops is the one it started.

.PARAMETER Step
    Ledger/step identifier, e.g. `S11` or `B1`.

.PARAMETER EnvFile
    Private env file supplying DATABASE__PASSWORD, MKOBI_APP_PASSWORD,
    JWT__SECRET_KEY, ADMIN_USERNAME, ADMIN_PASSWORD and CORS_ORIGINS. Optional if
    they are already in the environment.

.PARAMETER Control
    Also run the S00b positive control (host bind vs container-local, >= 10x).

.PARAMETER FirstStep
    Forwarded to `quiescence.ps1`: no previous step exists in this session.

.PARAMETER Down
    After collecting evidence, `docker compose down -v` (destroys the volumes and
    the probe code). Refuses while the probe documents are still inside the volume.

.EXAMPLE
    pwsh -File .ai/audit/pipeline_report_02/t2.4/bench/run_step.ps1 -Step B1 `
      -RunTag B1 -EnvFile docker/.env.bench -Control
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$Step,
    [string]$RunTag = "",
    [string]$EnvFile = "",
    [string]$WorkDir = "",
    [int]$Members = 0,
    [ValidateSet("first", "smallest", "largest")][string]$Select = "first",
    [switch]$Sampler,
    [string[]]$ExtraCompose = @(),
    [switch]$Uninstrumented,
    [switch]$SkipPreflight,
    [switch]$SkipQuiescence,
    [switch]$SkipDriver,
    [switch]$Control,
    [switch]$FirstStep,
    [switch]$Down
)

$ErrorActionPreference = "Stop"
$repo = (Resolve-Path (Join-Path $PSScriptRoot "..\..\..\..\..")).Path
$t24 = Join-Path $repo ".ai\audit\pipeline_report_02\t2.4"
$compose = Join-Path $t24 "bench\docker-compose.bench.yml"
$driver = Join-Path $t24 "bench\run_full.py"
$preflight = Join-Path $t24 "bench\preflight.py"
$quiescence = Join-Path $t24 "bench\quiescence.ps1"

if ([string]::IsNullOrWhiteSpace($RunTag)) { $RunTag = $Step }
if ([string]::IsNullOrWhiteSpace($WorkDir)) {
    $WorkDir = Join-Path $repo ".ai\tmp\t24-evidence\$Step"
}
New-Item -ItemType Directory -Force -Path $WorkDir | Out-Null
$env:MKOBI_BENCH_EVIDENCE_DIR = $WorkDir

$composeArgs = @("compose", "-p", "mkobi-t2", "-f", $compose)
foreach ($extra in $ExtraCompose) {
    $composeArgs += @("-f", (Resolve-Path $extra).Path)
}
if (-not [string]::IsNullOrWhiteSpace($EnvFile)) {
    $resolvedEnv = (Resolve-Path $EnvFile).Path
    $composeArgs += @("--env-file", $resolvedEnv)
    # The driver runs on the HOST and authenticates against the same stack, so it
    # needs the same credentials the containers were given. Compose reads the env
    # file for interpolation only; without this loop the child process has no
    # ADMIN_USERNAME and the client dies before its first request.
    foreach ($line in @(Get-Content -LiteralPath $resolvedEnv)) {
        $trimmed = "$line".Trim()
        if ([string]::IsNullOrWhiteSpace($trimmed)) { continue }
        if ($trimmed.StartsWith("#")) { continue }
        $split = $trimmed.IndexOf("=")
        if ($split -gt 0) {
            $key = $trimmed.Substring(0, $split).Trim()
            $value = $trimmed.Substring($split + 1)
            [Environment]::SetEnvironmentVariable($key, $value, "Process")
        }
    }
}

function Invoke-Step {
    param([string]$Name, [scriptblock]$Body)
    Write-Output "== $Name"
    & $Body
    if ($LASTEXITCODE -ne 0) {
        throw "$Name failed (exit $LASTEXITCODE)"
    }
}

# --- 1. In-guest pre-flight ---------------------------------------------------
if (-not $SkipPreflight) {
    Invoke-Step "preflight" {
        & python $preflight --json (Join-Path $WorkDir "preflight.json")
    }
}

# --- 2. Host-side quiescence --------------------------------------------------
if (-not $SkipQuiescence) {
    $q = @("-File", $quiescence, "-Step", $Step, "-Out", (Join-Path $WorkDir "quiescence.json"),
        "-LedgerPath", (Join-Path $repo ".ai\tmp\t24-evidence\ledger.json"))
    $owned = @(& docker ps --format "{{.Names}}" | Where-Object { $_ -match '^mkobi-t2' })
    if ($owned.Count -gt 0) { $q += @("-OwnedContainers") + $owned }
    if ($FirstStep) { $q += "-FirstStep" }
    Invoke-Step "quiescence" { & pwsh @q }
}

# --- 3. Stack (probe-seed runs first; the worker waits for it) ----------------
Invoke-Step "compose up" { & docker @composeArgs up -d }

# --- 4. Probe delivery and path classes --------------------------------------
# On the uninstrumented arm there is no probe to verify and no shim to import:
# the volume is not mounted and PYTHONPATH is empty, which is the point of U1.
$workerId = (& docker @composeArgs ps -q rq-worker).Trim()
if ([string]::IsNullOrWhiteSpace($workerId)) { throw "rq-worker is not running" }

if (-not $Uninstrumented) {
    Write-Output "== probe delivery"
    $seedState = (& docker @composeArgs ps -a --format "{{.Name}}|{{.State}}" |
        Select-String -Pattern "probe-seed").Line
    Write-Output "seed: $seedState"
    if ($seedState -notmatch "\|exited") {
        throw "probe-seed did not complete; the worker would start uninstrumented"
    }

# The class of the probe path, measured inside the container: this is the
# runtime half of the F19/V-d gate, and it is written beside the probe documents.
$classJson = (& docker exec $workerId /app/.venv/bin/python -c "import json, worker_probe; print(json.dumps(worker_probe._path_classes()))")
if ($LASTEXITCODE -ne 0) { throw "the path-class probe failed inside the worker" }
$classJson | Set-Content -LiteralPath (Join-Path $WorkDir "path-classes-worker.json") -Encoding utf8

# The database side cannot be seen from the worker's namespace; ask its own
# container. `stat -f -c %T` is the literal command the plan names.
$dbStat = (& docker @composeArgs exec -T db stat -f -c "%T %t %i" /var/lib/postgresql)
$dbClass = [ordered]@{
    path     = "/var/lib/postgresql"
    raw_stat = "$dbStat".Trim()
    fstype   = ("$dbStat".Trim() -split "\s+")[0]
    source   = "docker compose exec db stat -f -c '%T %t %i'"
}
$workerClass = $classJson | ConvertFrom-Json
$inadmissibleCount = @($workerClass.inadmissible).Count
$verdict = if ($inadmissibleCount -gt 0) {
    "inadmissible"
}
elseif ([string]::IsNullOrWhiteSpace("$($dbClass.fstype)")) {
    "unknown"
}
else {
    "$($workerClass.verdict)"
}
$merged = [ordered]@{
    schema          = "mkobi.t24.path_classes/1"
    step            = $Step
    recorded_utc    = (Get-Date).ToUniversalTime().ToString("o")
    probe_root      = "/opt/probe"
    worker          = $workerClass
    database        = $dbClass
    admissible      = @($workerClass.admissible_fstypes)
    inadmissible    = @($workerClass.inadmissible)
    verdict         = $verdict
}
$receipt = Join-Path $WorkDir "path-classes.json"
$merged | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath $receipt -Encoding utf8
Write-Output "path classes -> $receipt (verdict $($merged.verdict))"

# Re-run the pre-flight in-guest check with the runtime receipt, so an
# inadmissible class stops the step here rather than after a 35-minute run.
    Invoke-Step "path-class recheck" {
        & python $preflight --path-classes $receipt --skip-docker --skip-ports --json (Join-Path $WorkDir "preflight-runtime.json") |
            Out-Null
    }
}

# --- 5. Positive control (S00b) ---------------------------------------------
if ($Control) {
    Invoke-Step "mount control" {
        & docker @composeArgs --profile control run --rm mount-control
    }
}

# --- 5b. cgroup sampler (CB-2), started *inside* the measured container ------
# The container's own cgroup namespace makes /sys/fs/cgroup the target cgroup.
# It is stopped with SIGTERM before the worker, so its summary lands in the
# probe volume and is collected by the same `docker cp`.
$samplerStarted = $false
if ($Sampler) {
    Write-Output "== sampler"
    $samplerPath = "/opt/probe/cgroup_sampler.py"
    if ($Uninstrumented) {
        # No shim volume on this arm, so the sampler is copied into the
        # container's own filesystem (a tmpfs path, an admissible class) rather
        # than mounted. It is a measurement aid, not part of the measured code.
        & docker cp (Join-Path $t24 "cgroup_sampler.py") ("${workerId}:/tmp/cgroup_sampler.py") | Out-Null
        $samplerPath = "/tmp/cgroup_sampler.py"
    }
    & docker exec -d $workerId /app/.venv/bin/python $samplerPath `
        --cgroup-path /sys/fs/cgroup --out /opt/probe-out/cgroup `
        --interval 1 --require
    if ($LASTEXITCODE -ne 0) { throw "the cgroup sampler did not start" }
    Start-Sleep -Seconds 2
    $samplerStarted = $true
}

# --- 6. Driver ---------------------------------------------------------------
if (-not $SkipDriver) {
    $driverArgs = @($driver, "--base-url", "http://127.0.0.1:18890",
        "--out", (Join-Path $WorkDir "driver"), "--run-tag", $RunTag,
        "--poll-interval", "2", "--poll-deadline", "2400", "--select", $Select)
    if ($Members -gt 0) { $driverArgs += @("--members", "$Members") }
    Invoke-Step "driver" { & python @driverArgs }
}

# --- 6b. Stop the sampler first: SIGTERM makes it write its summary ----------
# The slim image has no procps (no pkill/pgrep), so the scan is done in Python
# against /proc, which every container has.
if ($samplerStarted) {
    Write-Output "== stopping the sampler (summary)"
    $killScript = "import os,signal,glob`nme=os.getpid()`nfor p in glob.glob('/proc/[0-9]*/cmdline'):`n    pid=int(p.split('/')[2])`n    if pid==me: continue`n    try: c=open(p,'rb').read()`n    except OSError: continue`n    if b'cgroup_sampler.py' in c:`n        os.kill(pid, signal.SIGTERM)`n        print('term', pid)"
    & docker exec $workerId /app/.venv/bin/python -c $killScript | Out-Null
    Start-Sleep -Seconds 4
    $still = & docker exec $workerId /app/.venv/bin/python -c "import os,glob;me=os.getpid();print(sum(1 for p in glob.glob('/proc/[0-9]*/cmdline') if int(p.split('/')[2])!=me and b'cgroup_sampler.py' in open(p,'rb').read()))"
    if ("$still".Trim() -ne "0") { throw "the cgroup sampler did not exit after SIGTERM" }
}

# --- 7. Probe dump, then evidence exit --------------------------------------
# SIGTERM is what makes the probe write its exit document; -t leaves it time.
Write-Output "== stopping the worker (probe dump) and collecting evidence"
& docker @composeArgs stop -t 30 rq-worker | Out-Null
& docker logs $workerId 2>&1 | Set-Content -LiteralPath (Join-Path $WorkDir "rq-worker.log") -Encoding utf8
$probeOut = Join-Path $WorkDir "probe"
New-Item -ItemType Directory -Force -Path $probeOut | Out-Null
& docker cp "${workerId}:/opt/probe-out/." $probeOut
if ($LASTEXITCODE -ne 0) { throw "docker cp of the probe volume failed" }
$docs = @(Get-ChildItem -Path $probeOut -Filter "probe-*.json" -File -ErrorAction SilentlyContinue)
Write-Output "probe documents: $($docs.Count)"

if ($Down) {
    if ($docs.Count -eq 0) {
        throw "refusing to destroy the volumes: no probe document was collected"
    }
    & docker @composeArgs down -v
}

Write-Output "step $Step complete; evidence in $WorkDir"
