# T1.4 evidence-step runner (per-run evidence directories).
#
# Runs exactly one campaign step in the isolated test stack. Every run writes to
# its own directory `run-<utc>-<step>`, so a retry never overwrites a previous
# run and no step can delete another step's artifacts.
#
# Usage:
#   pwsh -File run-step.ps1 -Step MF -Token p01mf -Package local -Reps 3
#   pwsh -File run-step.ps1 -Step A2 -Token p01a2
#   pwsh -File run-step.ps1 -Step C2 -Token p01c2 -PytestArgs @('tests/…','-k','…')

param(
    [Parameter(Mandatory = $true)][string]$Step,
    [Parameter(Mandatory = $true)][string]$Token,
    [string[]]$PytestArgs = @(),
    # local = the package is a container-local copy; mounted = the ../src mount.
    [ValidateSet("mounted", "local")][string]$Package = "mounted",
    [int]$Reps = 1,
    [switch]$NoTest
)

$ErrorActionPreference = "Stop"
$repo = "C:\py_dev\mkobi"
$evidenceRoot = Join-Path $repo ".ai\tmp\pipeline01-evidence"
$campaign = "/app/.ai/audit/pipeline_report_01/t1.4/campaign/test_pipeline_evidence.py"
$dataset = Join-Path $repo "data\tmp_uploads\theiss\data"
$runId = (Get-Date).ToUniversalTime().ToString("yyyyMMddTHHmmssZ")
$runDir = Join-Path $evidenceRoot "run-$runId-$Step"
$compose = @("compose", "-p", "mkobi-test", "-f", "docker/docker-compose.test.yml")

if (Test-Path $runDir) { throw "run directory already exists: $runDir" }
New-Item -ItemType Directory -Force -Path $runDir | Out-Null

# --- Abort rules checked before any load-generating step ---------------------
$reference = docker ps --format "{{.Names}}" | Select-String -Pattern "^mkobi-082-review182-"
if ($reference) { throw "REFERENCE STACK RUNNING: $reference. Aborting the whole plan." }
$running = docker ps --format "{{.Names}}"
$runContainers = $running | Select-String -Pattern "^mkobi-test-test-app-run-"
if ($runContainers) { throw "A previous test-app run container is still present: $runContainers" }

# --- Host facts -------------------------------------------------------------
$free = (Get-PSDrive C).Free / 1GB
$gitHead = (git -C $repo rev-parse HEAD)
$gitStatus = (git -C $repo status --porcelain)
$sanitisedStatus = ($gitStatus | Where-Object { $_ -notmatch "^.. \.ai/" }) -join "`n"

$pg = @{}
foreach ($name in @("log_min_duration_statement", "shared_buffers", "work_mem", "max_parallel_workers", "server_version")) {
    $value = (docker exec mkobi-test-test-db-1 psql -U postgres -d postgres -tAc "SHOW $name" 2>$null)
    $pg[$name] = if ($null -eq $value) { $null } else { "$value".Trim() }
}

$imageIds = @{}
foreach ($image in @("mkobi-test-test-app:latest", "postgres:18-bookworm", "redis:7.4-alpine")) {
    $id = (docker image inspect $image --format "{{.Id}}" 2>$null)
    $imageIds[$image] = if ($null -eq $id) { $null } else { "$id".Trim() }
}

[ordered]@{
    recorded_utc            = (Get-Date).ToUniversalTime().ToString("o")
    step                    = $Step
    token                   = $Token
    run_directory           = "run-$runId-$Step"
    package_mode            = $Package
    repetitions             = $Reps
    git_head                = "$gitHead".Trim()
    git_status_excluding_ai = "$sanitisedStatus"
    free_disk_gb            = [math]::Round($free, 2)
    docker_ps               = @($running)
    image_ids               = $imageIds
    pg_settings             = $pg
} | ConvertTo-Json -Depth 6 | Set-Content -Encoding utf8 (Join-Path $runDir "host.json")

Write-Output "run directory -> $runDir  package=$Package reps=$Reps  free=$([math]::Round($free, 2)) GiB"
if ($NoTest) { Write-Output $runDir; return }

# --- The step ---------------------------------------------------------------
$envArgs = @(
    "-e", "MKOBI_TEST_RUN_ID=$Token",
    "-e", "MKOBI_EVIDENCE_STEP=$Step",
    "-e", "MKOBI_EVIDENCE_OUT=/app/evidence/$(Split-Path $runDir -Leaf)",
    "-e", "MKOBI_EVIDENCE_ROOT=/app/evidence",
    "-e", "MKOBI_EVIDENCE_SOURCE=/app/realsource",
    "-e", "MKOBI_EVIDENCE_PACKAGE=$Package",
    "-e", "MKOBI_EVIDENCE_REPS=$Reps"
)
$mounts = @(
    "-v", "${dataset}:/app/realsource:ro",
    "-v", "${evidenceRoot}:/app/evidence"
)
$target = if ($PytestArgs.Count -gt 0) { $PytestArgs } else { @($campaign) }

$inner = @()
$argList = @(@($target) + @("-q", "--no-cov", "-p", "no:cacheprovider"))
$pytestArgLine = $argList -join " "
if ($Package -eq "local") {
    # A container-local copy of the package: the same code, resolved from the
    # filesystem a baked image would use instead of the ../src bind mount.
    # ``-o pythonpath=.`` suppresses the repository's ``pythonpath = ["src"]``,
    # which pytest would otherwise insert ahead of PYTHONPATH and thereby keep
    # the ``/app/src`` bind mount in front of the local copy.
    $command = "cp -r /app/src /tmp/pkg && PYTHONPATH=/tmp/pkg python -m pytest " +
        "-o pythonpath=. " + $pytestArgLine
    $inner = @("bash", "-c", $command)
}
else {
    $inner = @("python", "-m", "pytest") + $target + @(
        "-q", "--no-cov", "-p", "no:cacheprovider"
    )
}

$all = @(
    "compose", "-p", "mkobi-test", "-f", "docker/docker-compose.test.yml",
    "run", "--rm", "--no-deps"
) + $envArgs + $mounts + @("test-app") + $inner

$started = Get-Date
if ($env:MKOBI_EVIDENCE_DRY_RUN -eq "1") {
    Write-Output ("ARGV: " + ($all -join " "))
    exit 0
}
& docker $all 2>&1 | Tee-Object -FilePath (Join-Path $runDir "pytest.log")
$code = $LASTEXITCODE
$elapsed = ((Get-Date) - $started).TotalSeconds
Write-Output ("STEP {0} exit={1} wall_s={2:N1} dir={3}" -f $Step, $code, $elapsed, $runDir)
exit $code
