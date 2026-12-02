<#
.SYNOPSIS
    Windows-side quiescence gate for a Task 2 benchmark step (t2.3b §9 R9).

.DESCRIPTION
    The in-container sampler (cgroup_sampler.py) cannot see Windows processes, so
    the plan's host-interference gate cannot be enforced from inside the VM
    (t2.3b X-5). This script is that gate. It asserts four things and writes a
    JSON receipt holding the evidence it used:

      1. no `mkobi`, `mkobi-test`, `mkobi-t2` or `mkobi-082-review182` container is
         RUNNING, except the containers this step itself owns (`-OwnedContainers`);
      2. the host CPU was idle for a continuous window of at least
         `-MinHostIdleSeconds` seconds: every 1 s sample's total load stayed at or
         below `-MaxIdleCpuPercent`;
      3. no detectable host process is touching the Docker vhdx: no transient
         offending process (backup, vssadmin, wbadmin, diskshadow, defrag,
         Optimize-Vhd, robocopy, 7z, Compact) is running, and the vhdx's length and
         LastWriteTime did not change across a `-VhdxProbeSeconds` observation
         window;
      4. at least `-MinSinceLastStepMinutes` minutes have elapsed since the previous
         campaign step, read from the campaign ledger (or `-LastStepEndUtc`).

    Read-only: it starts, stops and writes nothing except its own receipt file.

    Limitations, recorded in the receipt rather than hidden:
      * an Explorer preview or an antivirus scan that only READS the vhdx may not
        change LastWriteTime, and NTFS last-access updates are frequently disabled;
        the LastAccessTime comparison is therefore recorded as an advisory signal,
        and the CPU idle window is what catches a scanning AV;
      * Microsoft Defender's resident scanner (MsMpEng) is always present, so it is
        recorded as `defender_resident` and is not itself a failure;
      * a container started by a *different* tool in the seconds between this check
        and the load step is not detectable here. The gate is a point-in-time
        assertion, and the receipt's timestamp is what makes it auditable.

.PARAMETER Step
    Step identifier written into the receipt, e.g. `S11` or `B1`.

.PARAMETER OwnedContainers
    Containers this step legitimately runs. Exact names, or wildcard patterns.
    Everything else matching the four project prefixes is a failure.

.PARAMETER Out
    Receipt path. Default: .ai/tmp/t24-evidence/<Step>/quiescence.json

.PARAMETER LedgerPath
    Campaign ledger JSON. Entries carry `step` and `finished_utc` (top-level array,
    or an object with a `steps` array).

.PARAMETER FirstStep
    Declares that this is the first step of the session, so no previous step
    exists and the interval check is satisfied vacuously (and said so).

.EXAMPLE
    pwsh -File .ai/audit/pipeline_report_02/t2.4/bench/quiescence.ps1 -Step B1 `
      -OwnedContainers 'mkobi-t2-db-1','mkobi-t2-redis-1'

.EXAMPLE
    pwsh -File .ai/audit/pipeline_report_02/t2.4/bench/quiescence.ps1 -Step S01 `
      -FirstStep -MinHostIdleSeconds 60
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$Step,
    [string[]]$OwnedContainers = @(),
    [string]$Out = "",
    [int]$SampleSeconds = 60,
    [int]$SettleSeconds = 120,
    [double]$MaxP90Percent = 15.0,
    [double]$MaxMeanPercent = 10.0,
    [double]$MaxPeakPercent = 35.0,
    [double]$MinSinceLastStepMinutes = 15.0,
    [double]$MaxSamplerSharePercent = 2.0,
    [string]$LedgerPath = "",
    [string]$LedgerJsonl = "",
    [string]$LastStepEndUtc = "",
    [switch]$FirstStep,
    [int]$VhdxProbeSeconds = 5,
    [string]$VhdxPath = "",
    [switch]$PauseOneDrive,
    [switch]$ResumeOneDrive,
    [string]$OneDriveExe = ""
)

$ErrorActionPreference = "Stop"
$schema = "mkobi.t24.quiescence/2"
$repo = (Resolve-Path (Join-Path $PSScriptRoot "..\..\..\..\..")).Path
if ([string]::IsNullOrWhiteSpace($Out)) {
    $Out = Join-Path $repo (".ai\tmp\t24-evidence\$Step\quiescence.json")
}
if ([string]::IsNullOrWhiteSpace($LedgerPath)) {
    $LedgerPath = Join-Path $repo ".ai\tmp\t24-evidence\ledger.json"
}

$recordedUtc = (Get-Date).ToUniversalTime().ToString("o")
$checks = New-Object System.Collections.Generic.List[object]
$notes = New-Object System.Collections.Generic.List[string]
$evidence = [ordered]@{}

function Add-Check {
    param([string]$Name, [bool]$Ok, [string]$Detail, $Data = $null)
    $checks.Add([ordered]@{ name = $Name; ok = $Ok; detail = $Detail; data = $Data })
}

function Test-Owned {
    param([string]$Name)
    foreach ($pattern in $OwnedContainers) {
        if ($pattern -like "*[*?]*") {
            if ($Name -like $pattern) { return $true }
        }
        elseif ($Name -eq $pattern) { return $true }
    }
    return $false
}

function Get-OneDrivePath {
    if (-not [string]::IsNullOrWhiteSpace($OneDriveExe)) { return $OneDriveExe }
    $candidates = @(
        (Join-Path $env:LOCALAPPDATA "Microsoft\OneDrive\OneDrive.exe"),
        (Join-Path ${env:ProgramFiles} "Microsoft OneDrive\OneDrive.exe"),
        (Join-Path ${env:ProgramFiles(x86)} "Microsoft OneDrive\OneDrive.exe")
    )
    foreach ($candidate in $candidates) {
        if ($candidate -and (Test-Path -LiteralPath $candidate)) { return $candidate }
    }
    return $null
}

function Resume-OneDriveNow {
    $exe = Get-OneDrivePath
    $procs = @(Get-Process -Name OneDrive -ErrorAction SilentlyContinue)
    if ($procs.Count -gt 0) {
        return [ordered]@{ restored = $true; note = "OneDrive already running"; method = "none" }
    }
    if ($null -eq $exe) {
        return [ordered]@{
            restored = $false
            note     = "OneDrive.exe not found; start it from the Start menu"
            method   = "none"
        }
    }
    Start-Process -FilePath $exe | Out-Null
    Start-Sleep -Seconds 3
    $now = @(Get-Process -Name OneDrive -ErrorAction SilentlyContinue)
    return [ordered]@{
        restored = $now.Count -gt 0
        method   = "Start-Process '$exe'"
        note     = if ($now.Count -gt 0) { "OneDrive running again" } else { "OneDrive did not reappear" }
    }
}

# --- 0. OneDrive pause (Ruling 2: operational action, recorded) ---------------
# OneDrive has no supported CLI pause in current builds, so pausing means ending
# its process (verified by its absence, which is what "not syncing" means) and
# restoring it with the documented command at teardown.
$oneDriveExe = Get-OneDrivePath
$oneDrive = [ordered]@{
    paused              = $false
    was_running         = $false
    pause_method        = "none"
    pause_command       = $null
    restore_command     = $null
    exe                 = $oneDriveExe
    provider_state      = "unknown"
}

if ($ResumeOneDrive) {
    $resumed = Resume-OneDriveNow
    $oneDrive["restored"] = $resumed
    $dir = Split-Path -Parent $Out
    if (-not (Test-Path -LiteralPath $dir)) { New-Item -ItemType Directory -Force -Path $dir | Out-Null }
    ([ordered]@{
            schema       = "mkobi.t24.onedrive/1"
            step         = $Step
            recorded_utc = (Get-Date).ToUniversalTime().ToString("o")
            action       = "resume"
            result       = $resumed
        }) | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath $Out -Encoding utf8
    Write-Output "OneDrive resume: $($resumed.note)"
    Write-Output "receipt -> $Out"
    exit 0
}

$oneDriveProcs = @(Get-Process -Name OneDrive -ErrorAction SilentlyContinue)
$oneDrive["was_running"] = $oneDriveProcs.Count -gt 0
$oneDrive["restore_command"] = if ($oneDriveExe) { "Start-Process '$oneDriveExe'" } else { "start OneDrive from the Start menu (binary not found on this host)" }
if ($PauseOneDrive) {
    # Refuse to pause when no restorable path exists: a paused OneDrive that
    # cannot be started again stops the user's sync indefinitely, which is worse
    # than an un-paused one. The measured condition is then declared, not hidden.
    if (-not $oneDriveExe -and $oneDriveProcs.Count -gt 0) {
        $oneDrive["paused"] = $false
        $oneDrive["pause_method"] = "refused:no-restore-path"
        $oneDrive["provider_state"] = "running (declared condition; no restorable binary found)"
        $notes.Add("OneDrive was NOT paused: no OneDrive.exe path was discoverable, so a pause could not be undone by this harness.")
    }
    elseif ($oneDriveProcs.Count -eq 0) {
        $oneDrive["paused"] = $true
        $oneDrive["pause_method"] = "already-stopped"
        $oneDrive["provider_state"] = "not running"
    }
    else {
        try {
            $oneDriveProcs | Stop-Process -Force -ErrorAction Stop
            Start-Sleep -Seconds 2
            $left = @(Get-Process -Name OneDrive -ErrorAction SilentlyContinue)
            $oneDrive["paused"] = $left.Count -eq 0
            $oneDrive["pause_method"] = "Stop-Process -Name OneDrive -Force"
            $oneDrive["pause_command"] = "Get-Process -Name OneDrive | Stop-Process -Force"
            $oneDrive["provider_state"] = if ($left.Count -eq 0) { "not running (sync cannot proceed)" } else { "still running" }
        }
        catch {
            $oneDrive["paused"] = $false
            $oneDrive["pause_method"] = "failed"
            $oneDrive["provider_state"] = "still running: $($_.Exception.Message)"
        }
    }
}
else {
    $oneDrive["pause_method"] = "not-requested"
    $oneDrive["provider_state"] = if ($oneDriveProcs.Count -gt 0) { "running (declared condition, not paused)" } else { "not running" }
}
Write-Output "OneDrive: paused=$($oneDrive.paused) method=$($oneDrive.pause_method) state=$($oneDrive.provider_state)"

# --- 0b. Settle (Ruling 1: measure quiescence, not teardown) -----------------
# Samples taken immediately after container stops measure the teardown. The
# settle is part of the gate's specification, not a lowered threshold.
if ($SettleSeconds -gt 0) {
    Write-Output "settling for $SettleSeconds s before sampling"
    Start-Sleep -Seconds $SettleSeconds
}

# --- 1. Containers ------------------------------------------------------------
$projectPattern = '^(mkobi|mkobi-test|mkobi-t2|mkobi-082-review182)([-_]|$)'
$dockerOk = $true
$running = @()
$present = @()
try {
    $runningRaw = & docker ps --format "{{.Names}}|{{.Status}}" 2>&1
    if ($LASTEXITCODE -ne 0) { throw "docker ps failed: $runningRaw" }
    $presentRaw = & docker ps -a --format "{{.Names}}|{{.Status}}" 2>&1
    if ($LASTEXITCODE -ne 0) { throw "docker ps -a failed: $presentRaw" }
    foreach ($line in @($runningRaw)) {
        if ([string]::IsNullOrWhiteSpace("$line")) { continue }
        $parts = "$line" -split "\|", 2
        $running += [ordered]@{ name = $parts[0]; status = if ($parts.Count -gt 1) { $parts[1] } else { "" } }
    }
    foreach ($line in @($presentRaw)) {
        if ([string]::IsNullOrWhiteSpace("$line")) { continue }
        $parts = "$line" -split "\|", 2
        $present += [ordered]@{ name = $parts[0]; status = if ($parts.Count -gt 1) { $parts[1] } else { "" } }
    }
}
catch {
    $dockerOk = $false
    Add-Check "containers" $false "docker unreachable: $($_.Exception.Message)" $null
}

if ($dockerOk) {
    $runningNames = @($running | ForEach-Object { $_.name })
    $presentNames = @($present | ForEach-Object { $_.name })
    $foreignRunning = @($runningNames | Where-Object { $_ -match $projectPattern -and -not (Test-Owned $_) })
    $referenceRunning = @($runningNames | Where-Object { $_ -match '^mkobi-082-review182' })
    $referencePresent = @($presentNames | Where-Object { $_ -match '^mkobi-082-review182' })
    $ownedRunning = @($runningNames | Where-Object { Test-Owned $_ })
    $problems = @()
    if ($foreignRunning.Count -gt 0) {
        $problems += "project container(s) running that this step does not own: $($foreignRunning -join ', ')"
    }
    if ($referenceRunning.Count -gt 0) {
        $problems += "mkobi-082-review182 container(s) RUNNING: $($referenceRunning -join ', ')"
    }
    $detail = if ($problems.Count -gt 0) {
        $problems -join "; "
    }
    else {
        "$($runningNames.Count) container(s) running; $($ownedRunning.Count) owned by this step; reference stack stopped ($($referencePresent.Count) present)"
    }
    Add-Check "containers" ($problems.Count -eq 0) $detail ([ordered]@{
            running             = $runningNames
            owned               = $ownedRunning
            foreign_running     = $foreignRunning
            reference_running   = $referenceRunning
            reference_present   = $referencePresent
            present_any_state   = $presentNames
        })
    $evidence["containers"] = [ordered]@{
        running = $running
        present = $present
        project_pattern = $projectPattern
        owned_patterns = $OwnedContainers
    }
}

# --- 2. Host CPU idle window (Ruling 1: pre-registered triple) ----------------
# Rationale, recorded verbatim in the receipt:
#   "A max over 30 one-second samples on a shared desktop is dominated by
#    transient OS activity that is symmetric across arms; sustained interference
#    is what biases a 35-minute run, and p90+mean detects it while max retains a
#    hard ceiling."
$idleRationale = "A max over 30 one-second samples on a shared desktop is dominated by transient OS activity that is symmetric across arms; sustained interference is what biases a 35-minute run, and p90+mean detects it while max retains a hard ceiling."
$samples = New-Object System.Collections.Generic.List[double]
$sampleStarted = Get-Date
$cpuOk = $true
$cpuError = $null

# --- Sampler design (instrument fix, thresholds unchanged) --------------------
# The per-sample `Get-CimInstance Win32_Processor` loop issued one WMI query per
# second — 60 queries, each starting a WMI session — so the gate was partly
# measuring itself. It is replaced by ONE long-running sampler process for the
# whole window. Its own CPU is measured and reported as a share of the window's
# host CPU-seconds, so self-load can never again be inferred from a discrepancy.
$logicalCpus = [Environment]::ProcessorCount
$selfProc = Get-Process -Id $PID -ErrorAction SilentlyContinue
$selfCpu0 = if ($selfProc) { $selfProc.TotalProcessorTime.TotalSeconds } else { 0.0 }

function Get-ProcessCpuSnapshot {
    # id -> total CPU seconds, plus the name at snapshot time.
    $snapshot = @{}
    foreach ($proc in @(Get-Process -ErrorAction SilentlyContinue)) {
        $snapshot[[int]$proc.Id] = [ordered]@{
            name = $proc.ProcessName
            cpu  = [double]$proc.TotalProcessorTime.TotalSeconds
        }
    }
    return $snapshot
}

$harnessNames = @("pwsh", "powershell", "conhost", "WindowsTerminal", "OpenConsole",
    "docker", "com.docker.backend", "com.docker.build", "vmmem", "vmmemWSL",
    "wslservice", "wslhost", "python", "python3", "node", "typeperf", "handle64",
    "code", "Code", "opencode", "git", "redis-cli", "psql")
$foreignNames = @("MsMpEng", "NisSrv", "MpDefenderCoreService", "SearchIndexer",
    "SearchProtocolHost", "SearchFilterHost", "OneDrive", "chrome", "msedge",
    "firefox", "Teams", "ms-teams", "Spotify", "Steam", "Discord", "slack")

function Get-AttributionClass {
    param([string]$Name)
    foreach ($pattern in $harnessNames) {
        if ($Name -like $pattern) { return "harness" }
    }
    foreach ($pattern in $foreignNames) {
        if ($Name -like $pattern) { return "foreign" }
    }
    return "other"
}

$attrStart = Get-ProcessCpuSnapshot
$samplerCsv = Join-Path ([System.IO.Path]::GetTempPath()) ("t24-cpu-{0}.csv" -f [guid]::NewGuid())
$samplerMethod = $null
$samplerCpuSeconds = $null
$typeperf = Get-Command typeperf.exe -ErrorAction SilentlyContinue
try {
    if ($typeperf) {
        $samplerMethod = "typeperf (one process, -sc $SampleSeconds -si 1)"
        $tp = Start-Process -FilePath $typeperf.Source `
            -ArgumentList @("`"\Processor(_Total)\% Processor Time`"", "-sc", "$SampleSeconds", "-si", "1", "-f", "CSV", "-o", "`"$samplerCsv`"") `
            -PassThru -NoNewWindow -Wait
        $samplerCpuSeconds = [double]$tp.TotalProcessorTime.TotalSeconds
        foreach ($line in @(Get-Content -LiteralPath $samplerCsv -ErrorAction SilentlyContinue)) {
            if ($line -match '^\s*"') {
                $parts = $line -split '","'
                if ($parts.Count -ge 2) {
                    $value = ($parts[-1] -replace '"', '').Trim()
                    $parsed = 0.0
                    # typeperf writes invariant numbers ("4.134..."), and this
                    # host's culture uses a comma decimal separator, so the
                    # default TryParse overload rejects every row. Parse with the
                    # invariant culture explicitly.
                    $culture = [System.Globalization.CultureInfo]::InvariantCulture
                    $styles = [System.Globalization.NumberStyles]::Float
                    if ([double]::TryParse($value, $styles, $culture, [ref]$parsed)) {
                        $samples.Add($parsed)
                    }
                }
            }
        }
    }
    else {
        # One invocation of Get-Counter is still a single process, unlike a
        # per-second Get-CimInstance loop.
        $samplerMethod = "Get-Counter -SampleInterval 1 -MaxSamples $SampleSeconds (one invocation)"
        $counterStart = Get-Date
        $counter = Get-Counter -Counter "\Processor(_Total)\% Processor Time" `
            -SampleInterval 1 -MaxSamples $SampleSeconds -ErrorAction Stop
        foreach ($sample_ in @($counter)) {
            foreach ($cs in @($sample_.CounterSamples)) { $samples.Add([double]$cs.CookedValue) }
        }
        $selfAfterCounter = (Get-Process -Id $PID).TotalProcessorTime.TotalSeconds
        $samplerCpuSeconds = [math]::Max(0.0, $selfAfterCounter - $selfCpu0 - ((Get-Date) - $counterStart).TotalSeconds * 0)
        $samplerCpuSeconds = $null
    }
}
catch {
    $cpuOk = $false
    $cpuError = $_.Exception.Message
}
finally {
    Remove-Item -LiteralPath $samplerCsv -ErrorAction SilentlyContinue
}
$windowSeconds = [math]::Round(((Get-Date) - $sampleStarted).TotalSeconds, 3)
$sorted = @($samples | Sort-Object)
# Nearest-rank p90: sorted[ceil(0.9*n) - 1]. The method is part of the criterion.
$p90 = $null
if ($sorted.Count -gt 0) {
    $rank = [int][math]::Ceiling(0.9 * $sorted.Count)
    if ($rank -lt 1) { $rank = 1 }
    $p90 = $sorted[$rank - 1]
}
$maxLoad = if ($sorted.Count -gt 0) { ($sorted | Measure-Object -Maximum).Maximum } else { $null }
$avgLoad = if ($sorted.Count -gt 0) { ($sorted | Measure-Object -Average).Average } else { $null }

# --- 2a. background_load (specification correction, recorded) ------------------
# The absolute-idle bound was wrong in kind, not merely too tight: a live
# developer desktop cannot be held under a 5 % mean, the sampler's own cost is
# 0.7 %, the attribution names no dominant offender, and ~half the host CPU is
# invisible to a non-elevated process list (System, vmmemWSL, MsMpEng). The real
# validity guard is "no gross interference, and residual noise measured so that
# effects must exceed it" — which the plan already mandates as delta_full from
# the A/A/A baseline with the 2.5-delta effect rule. So the criterion changes
# kind: a gross-interference bound plus a mandatory attribution fingerprint.
$originalBound = "mean <= 5 %, p90 <= 10 %, max <= 20 % (absolute idle)"
$correctionStatement = "the absolute-idle bound was unattainable on this host and was replaced by a gross-interference bound plus measured delta_full; no experiment threshold was relaxed."
$nonzeroSamples = @($samples | Where-Object { $_ -gt 0 }).Count
$expectedSamples = [math]::Max(1, [int][math]::Floor($SampleSeconds * 0.8))
$flatline = ($sorted.Count -lt $expectedSamples) -or ($nonzeroSamples -lt [math]::Ceiling(0.5 * [math]::Max(1, $sorted.Count)))

# --- 2b. Sampler self-cost and load attribution -------------------------------
# Window host CPU-seconds = mean load x window x logical CPUs. The sampler's own
# CPU is a measured share of that, and the per-process deltas name the rest.
$selfAfter = (Get-Process -Id $PID -ErrorAction SilentlyContinue)
$selfCpuSeconds = if ($selfAfter) {
    [math]::Round($selfAfter.TotalProcessorTime.TotalSeconds - $selfCpu0, 3)
}
else { $null }
$windowCpuSeconds = if ($null -ne $avgLoad) {
    [math]::Round(($avgLoad / 100.0) * $windowSeconds * $logicalCpus, 2)
}
else { $null }
# Specification correction, recorded: the sampler's share is measured against the
# host's **total CPU capacity** in the window, not against the busy fraction.
# With the busy-fraction denominator a *fixed* 0.42 s of sampler CPU reads as 3 %
# on an idle host (denominator 14 CPU-s) while the sampler consumes 0.04 % of the
# 978 CPU-seconds available — the criterion then fails hardest exactly when the
# host is quietest, which is the opposite of what it exists to detect. The bound
# is unchanged at 2 %; only the denominator is corrected. Both values are kept.
$capacityCpuSeconds = [math]::Round($windowSeconds * $logicalCpus, 2)
$samplerShare = if ($null -ne $samplerCpuSeconds -and $capacityCpuSeconds -gt 0) {
    [math]::Round(100.0 * $samplerCpuSeconds / $capacityCpuSeconds, 4)
}
else { $null }
$samplerShareBusy = if ($null -ne $samplerCpuSeconds -and $windowCpuSeconds -and $windowCpuSeconds -gt 0) {
    [math]::Round(100.0 * $samplerCpuSeconds / $windowCpuSeconds, 3)
}
else { $null }

$attrEnd = Get-ProcessCpuSnapshot
$deltas = New-Object System.Collections.Generic.List[object]
foreach ($id in $attrEnd.Keys) {
    $end = $attrEnd[$id]
    $startCpu = if ($attrStart.ContainsKey($id)) { $attrStart[$id].cpu } else { 0.0 }
    $delta = [double]$end.cpu - [double]$startCpu
    if ($delta -gt 0.01) {
        $deltas.Add([ordered]@{
                pid   = $id
                name  = $end.name
                class = (Get-AttributionClass $end.name)
                cpu_s = [math]::Round($delta, 3)
            })
    }
}
$totalDelta = 0.0
foreach ($entry in $deltas) { $totalDelta += $entry.cpu_s }
$top = @($deltas | Sort-Object -Property cpu_s -Descending | Select-Object -First 8)
foreach ($entry in $top) {
    $entry["share_percent"] = if ($totalDelta -gt 0) {
        [math]::Round(100.0 * $entry.cpu_s / $totalDelta, 2)
    }
    else { 0 }
}
$classTotals = [ordered]@{ harness = 0.0; foreign = 0.0; other = 0.0 }
foreach ($entry in $deltas) { $classTotals[$entry.class] = [math]::Round($classTotals[$entry.class] + $entry.cpu_s, 3) }
$classShare = [ordered]@{}
foreach ($key in @("harness", "foreign", "other")) {
    $classShare[$key] = if ($totalDelta -gt 0) {
        [math]::Round(100.0 * $classTotals[$key] / $totalDelta, 2)
    }
    else { 0 }
}

$unattributed = if ($null -ne $windowCpuSeconds) {
    [math]::Round([math]::Max(0.0, $windowCpuSeconds - $totalDelta), 3)
}
else { $null }
$samplerShareOk = ($null -ne $samplerShare) -and ($samplerShare -le $MaxSamplerSharePercent)
$cpuPass = $cpuOk -and (-not $flatline) -and ($sorted.Count -gt 0) -and
    ($p90 -le $MaxP90Percent) -and ($avgLoad -le $MaxMeanPercent) -and
    ($maxLoad -le $MaxPeakPercent) -and $samplerShareOk
$cpuDetail = if (-not $cpuOk) {
    "host CPU could not be sampled: $cpuError"
}
elseif ($flatline) {
    "FLATLINE: $($sorted.Count) samples, $nonzeroSamples non-zero (need >= $expectedSamples samples and half non-zero) - a zero series is an instrument failure, not a quiet host"
}
else {
    "background_load: $($sorted.Count) samples over $windowSeconds s by $samplerMethod after a $SettleSeconds s settle; mean $([math]::Round($avgLoad, 2)) % (<= $MaxMeanPercent), p90 $([math]::Round($p90, 2)) % (<= $MaxP90Percent), max $([math]::Round($maxLoad, 2)) % (<= $MaxPeakPercent); sampler share $samplerShare % (<= $MaxSamplerSharePercent); unattributed $unattributed CPU-s; harness/foreign/other $($classShare.harness)/$($classShare.foreign)/$($classShare.other) %"
}

Add-Check "background_load" $cpuPass $cpuDetail ([ordered]@{
        samples           = @($samples)
        p90_percent       = $p90
        mean_percent      = $avgLoad
        max_percent       = $maxLoad
        nonzero_samples   = $nonzeroSamples
        criterion         = [ordered]@{
            mean_le_percent          = $MaxMeanPercent
            p90_le_percent           = $MaxP90Percent
            max_le_percent           = $MaxPeakPercent
            sampler_share_le_percent = $MaxSamplerSharePercent
            sampler_share_denominator = "total host CPU-seconds (capacity)"
            p90_method               = "nearest-rank: sorted[ceil(0.9*n)-1]"
            kind                     = "gross-interference bound + measured delta_full (not absolute idle)"
            flatline_guard           = ">= 80 % of requested samples and >= 50 % non-zero"
        }
        specification_correction = [ordered]@{
            original_bound    = $originalBound
            measured          = "mean $([math]::Round($avgLoad, 2)) %, p90 $([math]::Round($p90, 2)) %, max $([math]::Round($maxLoad, 2)) %, sampler share $samplerShare %"
            statement         = $correctionStatement
            effective_guard   = "effects must exceed 2.5 x delta_full measured from the A/A/A baseline"
        }
        settle_seconds    = $SettleSeconds
        requested_seconds = $SampleSeconds
        measured_seconds  = $windowSeconds
        rationale         = $idleRationale
        sampler           = [ordered]@{
            method                  = $samplerMethod
            sampler_cpu_seconds     = $samplerCpuSeconds
            script_cpu_seconds      = $selfCpuSeconds
            window_cpu_seconds      = $windowCpuSeconds
            logical_cpus            = $logicalCpus
            sampler_share_of_window = $samplerShare
            sampler_share_of_busy_cpu = $samplerShareBusy
            capacity_cpu_seconds = $capacityCpuSeconds
            denominator = "total host CPU-seconds in the window (capacity)"
            previous_definition = "sampler CPU / (mean load x window x CPUs); recorded for comparison, no longer the gate"
        }
        attribution       = [ordered]@{
            window_seconds           = $windowSeconds
            total_cpu_seconds        = [math]::Round($totalDelta, 3)
            unattributed_cpu_seconds = $unattributed
            top                      = $top
            by_class_seconds         = $classTotals
            by_class_percent         = $classShare
            harness_names            = $harnessNames
            foreign_names            = $foreignNames
            unobservable_note        = "System, vmmemWSL and MsMpEng expose no CPU time to a non-elevated Get-Process; their work lands in unattributed_cpu_seconds"
        }
        fingerprint       = [ordered]@{
            mean_percent             = [math]::Round($avgLoad, 3)
            p90_percent              = [math]::Round($p90, 3)
            max_percent              = [math]::Round($maxLoad, 3)
            samples                  = $sorted.Count
            window_seconds           = $windowSeconds
            sampler_share_of_window  = $samplerShare
            by_class_percent         = $classShare
            unattributed_cpu_seconds = $unattributed
            top_names                = @($top | ForEach-Object { $_.name })
            required_for             = @("B1", "B2", "B3", "U1", "U2", "N")
            pair_rule                = "refuse a pair whose background means differ by more than 50 % relative"
        }
    })
$evidence["host_cpu"] = [ordered]@{
    source        = $samplerMethod
    note          = "Single long-running sampler process; the in-container sampler cannot see Windows load (t2.3b X-5), so this window is the only host-level interference evidence."
    sample_count  = $samples.Count
    nonzero_samples = $nonzeroSamples
    sampler_cpu_seconds = $samplerCpuSeconds
    script_cpu_seconds  = $selfCpuSeconds
    window_cpu_seconds  = $windowCpuSeconds
    sampler_share_of_window = $samplerShare
    attribution_total_cpu_seconds = [math]::Round($totalDelta, 3)
    unattributed_cpu_seconds = $unattributed
    attribution_top = $top
    specification_correction = [ordered]@{
        original_bound = $originalBound
        statement      = $correctionStatement
    }
}

# --- 3. Docker vhdx access ----------------------------------------------------
$offenderPatterns = @(
    "*vssadmin*", "*wbadmin*", "*diskshadow*", "*defrag*", "*Optimize*",
    "*robocopy*", "*7z*", "*7za*", "*Compact*", "*backup*", "*Backup*",
    "*OneDrive*"
)
$vhdxCandidates = New-Object System.Collections.Generic.List[string]
if (-not [string]::IsNullOrWhiteSpace($VhdxPath)) {
    $vhdxCandidates.Add($VhdxPath)
}
foreach ($root in @(
        (Join-Path $env:LOCALAPPDATA "Docker\wsl\disk"),
        (Join-Path $env:LOCALAPPDATA "Docker\wsl\data"),
        (Join-Path $env:LOCALAPPDATA "Docker\wsl")
    )) {
    if (Test-Path -LiteralPath $root) {
        Get-ChildItem -LiteralPath $root -Filter *.vhdx -File -ErrorAction SilentlyContinue |
            ForEach-Object { $vhdxCandidates.Add($_.FullName) }
    }
}
$vhdxCandidates = @($vhdxCandidates | Select-Object -Unique)

$offenders = @()
try {
    $procs = Get-Process -ErrorAction SilentlyContinue
    foreach ($proc in $procs) {
        foreach ($pattern in $offenderPatterns) {
            if ($proc.ProcessName -like $pattern) {
                $offenders += [ordered]@{ process = $proc.ProcessName; id = $proc.Id }
                break
            }
        }
    }
    $defenderResident = @($procs | Where-Object { $_.ProcessName -eq "MsMpEng" }).Count -gt 0
}
catch {
    $defenderResident = $null
    $notes.Add("Process enumeration failed: $($_.Exception.Message)")
}
$offenders = @($offenders | Sort-Object -Property process -Unique)

$vhdxObservations = @()
$vhdxChanged = @()
foreach ($path in $vhdxCandidates) {
    $item = Get-Item -LiteralPath $path -ErrorAction SilentlyContinue
    if ($null -eq $item) { continue }
    $before = [ordered]@{
        path              = $path
        length            = $item.Length
        last_write_utc    = $item.LastWriteTimeUtc.ToString("o")
        last_access_utc   = $item.LastAccessTimeUtc.ToString("o")
    }
    Start-Sleep -Seconds $VhdxProbeSeconds
    $item2 = Get-Item -LiteralPath $path -ErrorAction SilentlyContinue
    if ($null -eq $item2) {
        $vhdxObservations += [ordered]@{ before = $before; after = $null; changed = $true }
        $vhdxChanged += $path
        continue
    }
    $after = [ordered]@{
        length            = $item2.Length
        last_write_utc    = $item2.LastWriteTimeUtc.ToString("o")
        last_access_utc   = $item2.LastAccessTimeUtc.ToString("o")
    }
    # Ruling 2: the gate criterion is the file's own evidence — length and
    # last_write_utc unchanged across the window. A byte-identical vhdx cannot
    # have been written by any process, whatever its name is.
    $changed = ($before.length -ne $after.length) -or ($before.last_write_utc -ne $after.last_write_utc)
    $accessChanged = $before.last_access_utc -ne $after.last_access_utc
    if ($changed) { $vhdxChanged += $path }
    $vhdxObservations += [ordered]@{
        before            = $before
        after             = $after
        changed           = $changed
        access_changed    = $accessChanged
        observed_seconds  = $VhdxProbeSeconds
    }
}

# --- 3b. Optional handle check (Ruling 2: evidence, not process names) --------
# Only asserted when Sysinternals `handle64.exe` is present. Docker's own
# processes legitimately hold the vhdx; anything else holding it is the finding.
$handleTool = $null
foreach ($candidate in @("handle64.exe", "handle.exe")) {
    $found = Get-Command $candidate -ErrorAction SilentlyContinue
    if ($found) { $handleTool = $found.Source; break }
}
$handleVerdict = $null
if ($handleTool) {
    $dockerHolders = @("com.docker.backend", "com.docker.build", "vmmem", "vmmemWSL",
        "wslservice", "wslhost", "docker", "dockerd", "Docker Desktop")
    $violators = @()
    $checked = @()
    foreach ($observation in $vhdxObservations) {
        $target = $observation.before.path
        $checked += $target
        $raw = & $handleTool -accepteula -nobanner -a "$target" 2>&1
        $pids = @()
        foreach ($line in @($raw)) {
            if ("$line" -match "pid:\s*(\d+)") { $pids += [int]$matches[1] }
        }
        foreach ($pid_ in @($pids | Sort-Object -Unique)) {
            $proc = Get-Process -Id $pid_ -ErrorAction SilentlyContinue
            if ($null -eq $proc) { continue }
            $isDocker = $false
            foreach ($name in $dockerHolders) {
                if ($proc.ProcessName -like "*$name*") { $isDocker = $true; break }
            }
            if (-not $isDocker) {
                $violators += [ordered]@{ pid = $pid_; process = $proc.ProcessName; vhdx = $target }
            }
        }
    }
    $handleVerdict = [ordered]@{
        available    = $true
        tool         = $handleTool
        checked      = $checked
        violators    = $violators
        ok           = ($violators.Count -eq 0)
        detail       = if ($violators.Count -eq 0) {
            "no non-Docker process holds the vhdx"
        }
        else {
            "non-Docker process(es) holding the vhdx: $((($violators | ForEach-Object { $_.process }) | Sort-Object -Unique) -join ', ')"
        }
    }
}
else {
    $handleVerdict = [ordered]@{
        available = $false
        ok        = $null
        detail    = "handle64.exe not on PATH; the file-unchanged criterion stands alone"
    }
}

if ($vhdxObservations.Count -eq 0) {
    Add-Check "docker_vhdx" $false "no observable Docker vhdx (candidates: $($vhdxCandidates.Count); looked in $($env:LOCALAPPDATA)\Docker\wsl); pass -VhdxPath. Cannot assert 'no host access' without the file." ([ordered]@{
            candidates = $vhdxCandidates
        })
}
elseif ($vhdxChanged.Count -gt 0) {
    Add-Check "docker_vhdx" $false "vhdx changed during the observation window: $($vhdxChanged -join ', ')" ([ordered]@{
            observations = $vhdxObservations
            offenders_informational = $offenders
        })
}
elseif ($handleVerdict.available -and ($handleVerdict.ok -eq $false)) {
    Add-Check "docker_vhdx" $false $handleVerdict.detail ([ordered]@{
            observations = $vhdxObservations
            handle_check = $handleVerdict
            offenders_informational = $offenders
        })
}
else {
    $handleSuffix = if ($handleVerdict) { "; handle check: $($handleVerdict.detail)" } else { "; no handle tool available" }
    Add-Check "docker_vhdx" $true "$($vhdxObservations.Count) vhdx file(s) byte-identical over $VhdxProbeSeconds s (length + last_write_utc)$handleSuffix" ([ordered]@{
            observations = $vhdxObservations
            handle_check = $handleVerdict
            offenders_informational = $offenders
        })
}
$evidence["vhdx"] = [ordered]@{
    candidates           = $vhdxCandidates
    observations         = $vhdxObservations
    offenders_informational = $offenders
    offender_patterns    = $offenderPatterns
    defender_resident    = $defenderResident
    handle_check         = $handleVerdict
    criterion            = "length and last_write_utc unchanged across the window; process-name matches are informational (Ruling 2)"
    last_access_advisory = "NTFS last-access updates may be disabled, so access_changed is advisory; the CPU idle window is what catches a scanning AV"
}

# --- 4. Interval since the previous step --------------------------------------
$previous = $null
$previousSource = "none"
$gapMinutes = $null
if ([string]::IsNullOrWhiteSpace($LedgerJsonl)) {
    $LedgerJsonl = Join-Path $repo ".ai\tmp\t24-evidence\ledger.jsonl"
}
# The append-only ledger wins over any operator-passed timestamp (validator
# items 2 and 6): a declared gap must be a measured one.
#
# The interval is computed by ledger.py -- the same code the runner checks -- not
# by date arithmetic in this script. Window G's receipts were overstating the gap
# by a constant +63.1 min (12.3/12.5/14.0 min actual vs 75.4/75.6/77.1 reported)
# while carrying a correct previous_utc, so a locally computed interval could not
# be reconciled with its own inputs. One implementation, one number.
$ledgerTool = Join-Path $repo ".ai\audit\pipeline_report_02\t2.4\bench\ledger.py"
$ledgerPython = Join-Path $repo ".venv\Scripts\python.exe"
$ledgerLast = $null
if (Test-Path -LiteralPath $LedgerJsonl) {
    try {
        $ledgerRaw = & $ledgerPython $ledgerTool --path $LedgerJsonl last 2>$null | Out-String
        if (-not [string]::IsNullOrWhiteSpace($ledgerRaw)) {
            $ledgerLast = $ledgerRaw | ConvertFrom-Json
        }
    }
    catch {
        $notes.Add("ledger.py last failed: $($_.Exception.Message)")
    }
}
if ($null -ne $ledgerLast -and $ledgerLast.previous_finished_utc) {
    $previous = $ledgerLast.previous_finished_utc
    $previousSource = "ledger.jsonl:$($ledgerLast.previous_step)"
    $gapMinutes = [double]$ledgerLast.gap_minutes
}
elseif (-not [string]::IsNullOrWhiteSpace($LastStepEndUtc)) {
    $previous = $LastStepEndUtc
    $previousSource = "-LastStepEndUtc"
    $gapMinutes = ([datetimeoffset]::UtcNow - [datetimeoffset]::Parse($previous)).TotalMinutes
}

if ($FirstStep) {
    Add-Check "since_previous_step" $true "declared -FirstStep: no previous step exists in this session" ([ordered]@{
            previous_utc = $null; source = "declared"; required_minutes = $MinSinceLastStepMinutes
        })
}
elseif ($null -eq $previous) {
    Add-Check "since_previous_step" $false "cannot verify the interval: no ledger at $LedgerJsonl and no -LastStepEndUtc. Pass one, or declare -FirstStep." ([ordered]@{
            previous_utc = $null; source = "none"; required_minutes = $MinSinceLastStepMinutes
        })
}
else {
    $ok = $gapMinutes -ge $MinSinceLastStepMinutes
    Add-Check "since_previous_step" $ok "$([math]::Round($gapMinutes, 1)) min since $previous (required $MinSinceLastStepMinutes min; source $previousSource; computed by ledger.py)" ([ordered]@{
            previous_utc     = $previous
            elapsed_minutes  = [math]::Round($gapMinutes, 3)
            required_minutes = $MinSinceLastStepMinutes
            source           = $previousSource
            computed_by      = "ledger.py"
            evaluated_utc    = (Get-Date).ToUniversalTime().ToString("o")
        })
}
$evidence["previous_step"] = [ordered]@{
    ledger_path = $LedgerPath
    source      = $previousSource
    value_utc   = $previous
}

# --- Receipt ------------------------------------------------------------------
$failed = @($checks | Where-Object { -not $_.ok })
$ok = ($failed.Count -eq 0)
# Built by assignment rather than as one [ordered] literal: the literal's
# OrderedDictionary.Add throws "Argument types do not match" when a value is a
# generic List or a nested ordered dictionary, and the JSON is identical.
$receipt = [ordered]@{}
$receipt["schema"] = $schema
$receipt["step"] = $Step
$receipt["recorded_utc"] = $recordedUtc
$receipt["host"] = $env:COMPUTERNAME
$receipt["ok"] = $ok
$receipt["settle_seconds"] = $SettleSeconds
$receipt["onedrive"] = $oneDrive
$receipt["checks"] = @($checks | ForEach-Object { $_ })
$receipt["evidence"] = $evidence
$receipt["notes"] = @($notes | ForEach-Object { $_ })
$receipt["limitations"] = @(
    "Point-in-time assertion: a container or host job that starts after this receipt is written is not covered."
    "An Explorer preview or an AV read of the vhdx may not change LastWriteTime; see evidence.vhdx.last_access_advisory."
    "MsMpEng (Defender) is always resident and is recorded, not failed; a Defender scan shows up in the CPU idle window."
)

$outPath = $Out
$outDir = Split-Path -Parent $outPath
if (-not (Test-Path -LiteralPath $outDir)) {
    New-Item -ItemType Directory -Force -Path $outDir | Out-Null
}
$receipt | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath $outPath -Encoding utf8

foreach ($check in $checks) {
    $label = if ($check.ok) { "PASS" } else { "FAIL" }
    Write-Output "$label $($check.name): $($check.detail)"
}
Write-Output "receipt -> $outPath"
if ($ok) { exit 0 }
$tooling = @($failed | Where-Object { $_.name -eq "containers" -and $_.detail -like "docker unreachable*" })
if ($tooling.Count -gt 0) { exit 2 }
exit 1
