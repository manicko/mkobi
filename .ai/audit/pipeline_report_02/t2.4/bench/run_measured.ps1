<#
.SYNOPSIS
    One measured full-tier arm, with the validator's G1 fixes enforced.

.DESCRIPTION
    Enforces, in order, before any load:

      1. a **gate receipt** for this step with `ok: true` (fix 4) — the runner
         refuses without it, so a failed gate can no longer be stepped over;
      2. the **15-minute gap** read from the append-only ledger (fix 6), never
         from a passed timestamp;
      3. a **fresh database** (`down -v` + migrate) and then a **declared arm
         state** read back from `pg_settings` (fix 1) — `U`/`N` = logging off and
         `pg_stat_statements.track=none`, `I` = logging 0 and track all;
      4. a **deliberate counter reset** (`pg_stat_reset` + shared io/wal, fix 7).

    After the run, and **before any teardown** (fix 3), it exports
    `oracle.json`, `metadata.json`, `counters.json`, `host.json`,
    `timebase.json`, `fingerprint.json`, and appends the ledger entry with the
    real UTC start/end and the measured gap (fix 5).
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$Step,
    [Parameter(Mandatory = $true)][ValidateSet("U", "N", "I")][string]$Arm,
    [Parameter(Mandatory = $true)][string]$GateReceipt,
    [string]$EnvFile = "C:\py_dev\mkobi\.ai\tmp\t24-evidence\bench.env",
    [string]$WorkDir = "",
    [int]$Members = 35,
    [string]$DatasetDir = "",
    [int]$ExpectedRows = 0,
    [string]$ClientScript = "",
    [string[]]$ExtraCompose = @(),
    [int]$GapMinutes = 15,
    [switch]$SkipDriver,
    [switch]$KeepStack,
    # Run the managed chart read only after a manual ANALYZE of the measured
    # table. The hook lives in the client copy and is inert without this switch.
    [switch]$PreQueryAnalyze,
    # Keep the named volumes (and therefore the database and the retained
    # evidence in it) between runs. The measured table is truncated instead of
    # deleting the whole database, so a later export or audit can still read the
    # run's rows. Without this switch the historical `down -v` reset is used.
    [switch]$KeepVolumes
)

$ErrorActionPreference = "Stop"
$repo = "C:\py_dev\mkobi"
$t24 = Join-Path $repo ".ai\audit\pipeline_report_02\t2.4"
$python = Join-Path $repo ".venv\Scripts\python.exe"
$ledger = Join-Path $repo ".ai\tmp\t24-evidence\ledger.jsonl"
$compose = Join-Path $t24 "bench\docker-compose.bench.yml"
$export = Join-Path $t24 "bench\evidence_export.py"

function Save-RestartCounts {
    param([Parameter(Mandatory = $true)][string]$Phase)
    $services = @("db", "redis", "app", "rq-worker")
    $snapshot = [ordered]@{}
    foreach ($svc in $services) {
        $raw = "$(& docker @composeArgs ps -q $svc)".Trim()
        $cid = ($raw -split "`n")[0].Trim()
        if ([string]::IsNullOrWhiteSpace($cid)) { $snapshot[$svc] = $null; continue }
        $line = "$(& docker inspect --format "{{.RestartCount}}|{{.State.StartedAt}}|{{.Image}}" $cid)".Trim()
        $parts = $line.Split("|")
        $snapshot[$svc] = [ordered]@{
            container_id  = $cid
            restart_count = [int]$parts[0]
            started_at    = $parts[1]
            image_id      = $parts[2]
        }
    }
    $path = Join-Path $WorkDir ("restarts-{0}.json" -f $Phase)
    $snapshot | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath $path -Encoding utf8
    Write-Output ("restart counts ({0}) -> {1}" -f $Phase, $path)
}

if ([string]::IsNullOrWhiteSpace($WorkDir)) {
    $WorkDir = Join-Path $repo ".ai\tmp\t24-evidence\$Step"
}
New-Item -ItemType Directory -Force $WorkDir | Out-Null
$env:MKOBI_BENCH_EVIDENCE_DIR = $WorkDir

$composeArgs = @("compose", "-p", "mkobi-t2", "-f", $compose)
foreach ($extra in $ExtraCompose) { $composeArgs += @("-f", (Resolve-Path $extra).Path) }
if (-not [string]::IsNullOrWhiteSpace($EnvFile)) {
    $resolvedEnv = (Resolve-Path $EnvFile).Path
    $composeArgs += @("--env-file", $resolvedEnv)
    # The driver authenticates against the same stack, so it needs the same
    # credentials; compose reads the env file for interpolation only.
    foreach ($line in @(Get-Content -LiteralPath $resolvedEnv)) {
        $trimmed = "$line".Trim()
        if ([string]::IsNullOrWhiteSpace($trimmed) -or $trimmed.StartsWith("#")) { continue }
        $split = $trimmed.IndexOf("=")
        if ($split -gt 0) {
            [Environment]::SetEnvironmentVariable(
                $trimmed.Substring(0, $split).Trim(),
                $trimmed.Substring($split + 1),
                "Process"
            )
        }
    }
}

# --- 1. gate receipt must be ok ------------------------------------------------
if (-not (Test-Path -LiteralPath $GateReceipt)) {
    throw "no gate receipt at $GateReceipt; refusing to run a measured arm"
}
$gate = Get-Content -LiteralPath $GateReceipt -Raw | ConvertFrom-Json
if ($gate.ok -ne $true) {
    throw "gate receipt $GateReceipt is ok=$($gate.ok); a measured arm may not proceed"
}
Write-Output "gate ok (step $($gate.step))"

# --- 2. measured gap from the ledger ------------------------------------------
$gapJson = & $python (Join-Path $t24 "bench\ledger.py") --path $ledger gap | ConvertFrom-Json
if ($null -ne $gapJson.gap_minutes) {
    Write-Output ("gap since previous ledger entry: {0:N1} min" -f $gapJson.gap_minutes)
    if ($gapJson.gap_minutes -lt $GapMinutes) {
        throw ("measured gap {0:N1} min < {1} min; refusing to start" -f $gapJson.gap_minutes, $GapMinutes)
    }
}
else {
    Write-Output "ledger empty: first measured step of the session"
}

# --- 3. fresh database + declared arm ----------------------------------------
$armLogMin = if ($Arm -eq "I") { "0" } else { "-1" }
$armTrack = if ($Arm -eq "I") { "all" } else { "none" }
$env:BENCH_LOG_MIN_DURATION = $armLogMin
$env:BENCH_TRACK = $armTrack
$env:BENCH_TRACK_IO_TIMING = "on"

$resetMode = if ($KeepVolumes) {
    "volumes kept + TRUNCATE aggregated_data"
} else {
    "down -v + migrate (fresh database)"
}
if ($KeepVolumes) {
    & docker @composeArgs down 2>&1 | Out-Null
} else {
    & docker @composeArgs down -v 2>&1 | Out-Null
}
& docker @composeArgs up -d 2>&1 | Select-Object -Last 1
Start-Sleep -Seconds 30

$state = & docker @composeArgs exec -T db psql -U postgres -d bidb -tA -F "|" -c "select current_setting('log_min_duration_statement'), current_setting('pg_stat_statements.track'), current_setting('track_io_timing')"
$parts = "$state".Trim().Split("|")
if ($parts[0] -ne $armLogMin -or $parts[1] -ne $armTrack) {
    throw "arm state mismatch: declared log_min=$armLogMin track=$armTrack, pg_settings says log_min=$($parts[0]) track=$($parts[1])"
}
Write-Output "arm $Arm verified from pg_settings (log_min=$($parts[0]) track=$($parts[1]) io_timing=$($parts[2]))"

# --- 3b. keep-volume reset: empty the measured table, keep the database ------
if ($KeepVolumes) {
    # A previous run's rows must never be inherited. Truncating the measured
    # table is the campaign's own A/B reset (T2.4 handoff pitfall 9); dashboards,
    # graphs and the upload counter are configuration state, not measured data.
    & docker @composeArgs exec -T db psql -U postgres -d bidb -q -c "TRUNCATE TABLE aggregated_data" | Out-Null
    $kept = (& docker @composeArgs exec -T db psql -U postgres -d bidb -tA -c "select count(*) from aggregated_data").Trim()
    if ($kept -ne "0") { throw "keep-volume reset failed: aggregated_data still has $kept rows" }
    Write-Output "keep-volume reset: aggregated_data truncated (volumes retained)"
}

# --- 4. deliberate counter reset ---------------------------------------------
& docker @composeArgs exec -T db psql -U postgres -d bidb -q -c "select pg_stat_reset()" | Out-Null
& docker @composeArgs exec -T db psql -U postgres -d bidb -q -c "select pg_stat_reset_shared('io')" 2>&1 | Out-Null
& docker @composeArgs exec -T db psql -U postgres -d bidb -q -c "select pg_stat_reset_shared('wal')" 2>&1 | Out-Null
$resetAt = (& docker @composeArgs exec -T db psql -U postgres -d bidb -tA -c "select coalesce(stats_reset::text,'never') from pg_stat_database where datname='bidb'").Trim()
Write-Output "counters reset at $resetAt"

& $python (Join-Path $t24 "bench\pg_snapshot.py") --phase before --out (Join-Path $WorkDir "pg-before.json") | Out-Null
Save-RestartCounts -Phase "before"

# --- run ----------------------------------------------------------------------
$runStart = (Get-Date).ToUniversalTime().ToString("o")
$wid = (& docker @composeArgs ps -q rq-worker).Trim()
# Whole-run host load. The gate samples 60 s before the run; window G showed that a
# pre-run sample cannot explain a 34 % swing, because the capacity loss happened
# *during* the run. One typeperf process for the whole run, summarised at the end.
$hostloadCsv = Join-Path (Resolve-Path $WorkDir).Path "hostload-raw.csv"
$hostloadErr = Join-Path (Resolve-Path $WorkDir).Path "hostload-sampler.err"
$hostloadStartedUtc = (Get-Date).ToUniversalTime().ToString("o")
$hostload = $null
if (-not $SkipDriver) {
    # The gate's proven invocation shape, unchanged: typeperf.exe resolved by path,
    # counter quoted, absolute -o, stderr captured beside the CSV. B1's first
    # attempt used a bare `typeperf` with a relative -o and produced no CSV at
    # all. The smoke (20 s, this host) proved both shapes on disk: finite -sc 20
    # gave 19 rows / mean 2.223 %, and a long -sc stopped after 20 s gave 18 rows
    # (all 18 already flushed before the kill) / mean 2.194 %.
    # -sc is finite so an abandoned driver cannot leave a sampler running; a run
    # longer than 5,400 s would truncate the series, and that is recorded.
    $typeperfExe = Get-Command typeperf.exe -ErrorAction SilentlyContinue
    if ($typeperfExe) {
        $hostload = Start-Process -FilePath $typeperfExe.Source `
            -ArgumentList @("`"\Processor(_Total)\% Processor Time`"", "-sc", "5400", "-si", "1", "-f", "CSV", "-o", "`"$hostloadCsv`"") `
            -PassThru -NoNewWindow -RedirectStandardError $hostloadErr
        Write-Output ("host-load sampler started (pid {0})" -f $hostload.Id)
    }
    else {
        Write-Output "host-load sampler NOT started: typeperf.exe not found"
    }
}
if (-not $SkipDriver) {
    # The U arm has no probe volume, so the sampler is copied into the
    # container's own filesystem (tmpfs) instead of being mounted.
    $samplerPath = "/opt/probe/cgroup_sampler.py"
    if ($Arm -eq "U") {
        # The worker rootfs is read-only, so a copy into /tmp fails and the
        # sampler never starts; the evidence volume is writable.
        & docker cp (Join-Path $t24 "cgroup_sampler.py") ($wid + ":/opt/probe-out/cgroup_sampler.py") | Out-Null
        $samplerPath = "/opt/probe-out/cgroup_sampler.py"
    }
    & docker @composeArgs exec -d rq-worker /app/.venv/bin/python $samplerPath --cgroup-path /sys/fs/cgroup --out /opt/probe-out/cgroup --interval 1 2>&1 | Out-Null
    Start-Sleep -Seconds 2
    $driverArgs = @((Join-Path $t24 "bench\run_full.py"), "--base-url", "http://127.0.0.1:18890",
        "--out", (Join-Path $WorkDir "driver"), "--run-tag", $Step,
        "--poll-interval", "2", "--poll-deadline", "2400", "--members", "$Members", "--select", "first")
    if (-not [string]::IsNullOrWhiteSpace($DatasetDir)) {
        $driverArgs += @("--dataset-dir", (Resolve-Path $DatasetDir).Path)
    }
    if ($ExpectedRows -gt 0) {
        $driverArgs += @("--expected-rows", "$ExpectedRows")
    }
    if (-not [string]::IsNullOrWhiteSpace($ClientScript)) {
        $driverArgs += @("--client-script", (Resolve-Path $ClientScript).Path)
    }
    if ($PreQueryAnalyze) {
        $env:E2E_PRE_QUERY_ANALYZE = "1"
    } else {
        Remove-Item Env:E2E_PRE_QUERY_ANALYZE -ErrorAction SilentlyContinue
    }
    & $python @driverArgs
    $driverExit = $LASTEXITCODE
    Write-Output "driver exit $driverExit"
}

# --- whole-run host load, stopped with the driver ------------------------------
if ($null -ne $hostload -and -not $hostload.HasExited) {
    Stop-Process -Id $hostload.Id -Force
    Start-Sleep -Seconds 1
}
$hostSamples = @()
if (Test-Path -LiteralPath $hostloadCsv) {
    # The gate's parser, reused: typeperf writes invariant numbers but this host's
    # culture uses a comma decimal separator, so the default TryParse rejects rows.
    $culture = [System.Globalization.CultureInfo]::InvariantCulture
    $styles = [System.Globalization.NumberStyles]::Float
    foreach ($row in (Get-Content -LiteralPath $hostloadCsv)) {
        if ($row -notmatch '^\s*"') { continue }
        $cols = $row -split '","'
        if ($cols.Count -lt 2) { continue }
        $value = ($cols[-1] -replace '"', '').Trim()
        $parsed = 0.0
        if ([double]::TryParse($value, $styles, $culture, [ref]$parsed)) {
            $hostSamples += $parsed
        }
    }
}
if ($hostSamples.Count -gt 0) {
    $sorted = @($hostSamples | Sort-Object)
    $n = $sorted.Count
    $hostLoadDoc = [ordered]@{
        available         = $true
        source            = "typeperf \Processor(_Total)\% Processor Time, -sc 5400 -si 1, one process for the whole run, stderr captured"
        samples           = $n
        expected_samples  = 1
        mean_percent      = [math]::Round((($hostSamples | Measure-Object -Average).Average), 3)
        p90_percent       = [math]::Round($sorted[[math]::Max(0, [int][math]::Ceiling(0.9 * $n) - 1)], 3)
        max_percent       = [math]::Round($sorted[-1], 3)
        min_percent       = [math]::Round($sorted[0], 3)
        started_utc       = $hostloadStartedUtc
        finished_utc      = (Get-Date).ToUniversalTime().ToString("o")
        csv               = "hostload-raw.csv"
        non_zero_mean     = ((($hostSamples | Measure-Object -Average).Average) -gt 0.0)
    }
}
else {
    $errTail = ""
    if (Test-Path -LiteralPath $hostloadErr) {
        $errTail = (Get-Content -LiteralPath $hostloadErr -Raw) -replace "\s+", " "
        if ($errTail.Length -gt 400) { $errTail = $errTail.Substring(0, 400) }
    }
    $hostLoadDoc = [ordered]@{
        available   = $false
        reason      = "no typeperf samples parsed from hostload-raw.csv"
        csv         = "hostload-raw.csv"
        sampler_err = $errTail
    }
}
$hostLoadDoc | ConvertTo-Json -Depth 4 | Set-Content -LiteralPath (Join-Path $WorkDir "hostload.json") -Encoding utf8
if ($hostLoadDoc.available -eq $true) {
    Write-Output ("host load: mean {0} %, p90 {1} %, max {2} % over {3} samples" -f $hostLoadDoc.mean_percent, $hostLoadDoc.p90_percent, $hostLoadDoc.max_percent, $hostLoadDoc.samples)
}
else {
    Write-Output ("host load: NO SERIES ({0})" -f $hostLoadDoc.reason)
}

# stop the sampler first so its summary lands in the volume
$kill = "import os,signal,glob`nme=os.getpid()`nfor p in glob.glob('/proc/[0-9]*/cmdline'):`n    pid=int(p.split('/')[2])`n    if pid==me: continue`n    try: c=open(p,'rb').read()`n    except OSError: continue`n    if b'cgroup_sampler.py' in c: os.kill(pid, signal.SIGTERM)"
& docker exec $wid /app/.venv/bin/python -c $kill 2>&1 | Out-Null
Start-Sleep -Seconds 4

# The evidence volume is copied while the worker is STILL RUNNING: the sampler
# has written its summary, and a copy from a stopped container returned nothing.
& docker cp ($wid + ":/opt/probe-out/.") (Join-Path $WorkDir "probe") 2>&1 | Out-Null

# --- 3b. evidence while the stack is still up --------------------------------
# The job has finished, so `docker logs` already holds the whole run; the worker
# is deliberately NOT stopped yet, because host.json reads path classes from
# inside it. Stopping the worker first made every path class empty, which voids
# the run — the one defect this window is allowed to repair.
& docker @composeArgs logs db 2>&1 | Set-Content -LiteralPath (Join-Path $WorkDir "db.log") -Encoding utf8
& docker logs $wid 2>&1 | Set-Content -LiteralPath (Join-Path $WorkDir "rq-worker.log") -Encoding utf8
& $python (Join-Path $t24 "bench\pg_snapshot.py") --phase after --out (Join-Path $WorkDir "pg-after.json") | Out-Null
Save-RestartCounts -Phase "after"
$exportArgs = @($export, "--run-dir", $WorkDir, "--arm", $Arm, "--driver", (Join-Path $WorkDir "driver\result.json"))
& $python @exportArgs
$exportExit = $LASTEXITCODE

# only now stop the worker (arm I needs its exit document)
& docker @composeArgs stop -t 30 rq-worker 2>&1 | Out-Null

# stats_reset must be later than the run start: counters are then provably per-run
$afterReset = (& docker @composeArgs exec -T db psql -U postgres -d bidb -tA -c "select coalesce(stats_reset::text,'never') from pg_stat_database where datname='bidb'").Trim()
$runStartLocal = ([datetime]$runStart).ToLocalTime().ToString("yyyy-MM-dd HH:mm:ss")
$perRun = $false
try {
    $perRun = ([datetime]$afterReset) -gt ([datetime]$runStartLocal).AddSeconds(-120)
}
catch { $perRun = $false }
Write-Output "stats_reset after=$afterReset run_start=$runStartLocal per_run=$perRun"

$resultPath = Join-Path $WorkDir "driver\result.json"
$result = if (Test-Path $resultPath) { Get-Content $resultPath -Raw | ConvertFrom-Json } else { $null }
$outcome = if ($result -and $result.terminal_status -eq "completed" -and $result.ok -eq $true) { "completed" } else { "failed" }
# A run without a host-load series is VOID: the campaign's capacity question needs
# whole-run host load, and B1 was spent proving that a missing series is not
# recoverable afterwards.
$hostLoadVoid = ($hostLoadDoc.available -ne $true)
if ($hostLoadVoid -and $outcome -eq "completed") { $outcome = "void: no host-load series" }
$extra = [ordered]@{
    arm            = $Arm
    gate_receipt   = $GateReceipt
    gate_ok        = $gate.ok
    reset_mode     = $resetMode
    stats_reset    = $afterReset
    counters_per_run = $perRun
    rows           = if ($result) { $result.rows.aggregate_rows_reported } else { $null }
    t_e2e_s        = if ($result) { $result.phases.t_e2e_s } else { $null }
    charts         = if ($result) { $result.charts.chart_count } else { $null }
    driver_exit    = $driverExit
    export_exit    = $exportExit
    host_load_available = ($hostLoadDoc.available -eq $true)
    host_load_samples   = $hostLoadDoc.samples
    host_load_mean_pct  = $hostLoadDoc.mean_percent
    artifact_dir   = $WorkDir
} | ConvertTo-Json -Compress
& $python (Join-Path $t24 "bench\ledger.py") --path $ledger append --step $Step --arm $Arm --outcome $outcome --started $runStart --extra $extra | Out-Null

if (-not $KeepStack) { & docker @composeArgs down 2>&1 | Out-Null }
Write-Output "step $Step complete ($outcome); evidence in $WorkDir"
if ($hostLoadVoid) {
    Write-Output "step $Step is VOID: no whole-run host-load series (hostload.json available=false)"
}
if ($outcome -ne "completed") { exit 1 }
if ($exportExit -ne 0) { exit $exportExit }
exit 0

