# B3 — writer cost versus server cost.
#
# Arms log_min_duration_statement=0 on the isolated test database, runs the
# publication arm in one container, captures the database's own log, parses it in
# a second container, and always resets the setting.
#
# The threshold is 0, not the plan's 100 ms: at this scale an 8,000-row write can
# finish below any positive threshold, and the oracle needs every write counted.
# The cost is a few hundred extra lines in the log, which is measured and reported.

param(
    [Parameter(Mandatory = $true)][string]$Token
)

$ErrorActionPreference = "Stop"
$repo = "C:\py_dev\mkobi"
$evidenceRoot = Join-Path $repo ".ai\tmp\pipeline01-evidence"
$stepDir = Join-Path $evidenceRoot "step-B3"
$composeArgs = @("compose", "-p", "mkobi-test", "-f", "docker/docker-compose.test.yml")
$dbContainer = "mkobi-test-test-db-1"

New-Item -ItemType Directory -Force -Path $stepDir | Out-Null

$reference = docker ps --format "{{.Names}}" | Select-String -Pattern "^mkobi-082-review182-"
if ($reference) { throw "REFERENCE STACK RUNNING: $reference. Aborting." }

function Set-DbSetting([string]$sql) {
    $out = & docker exec $dbContainer psql -U postgres -d postgres -tAc $sql 2>&1
    if ($LASTEXITCODE -ne 0) { throw "psql failed: $out" }
    return "$out".Trim()
}

Write-Output "enabling log_min_duration_statement=0"
& docker exec $dbContainer psql -U postgres -d postgres -c "ALTER SYSTEM SET log_min_duration_statement = 0" | Out-Null
$null = Set-DbSetting "SELECT pg_reload_conf()"
Start-Sleep -Milliseconds 600
$effective = Set-DbSetting "SHOW log_min_duration_statement"
Write-Output "effective threshold: $effective"

$expected = "0"
if ($effective -ne $expected) {
    # Reset before failing so a bad start cannot contaminate the next step.
    & docker exec $dbContainer psql -U postgres -d postgres -c "ALTER SYSTEM RESET log_min_duration_statement" | Out-Null
    $null = Set-DbSetting "SELECT pg_reload_conf()"
    throw "log_min_duration_statement did not take effect (saw '$effective')"
}

& docker exec $dbContainer psql -U postgres -d postgres -c "SELECT pg_current_logfile()" | Out-Null
# Truncate the container's observed log window by recording the current size of
# the postgres log inside the container; the whole log is captured afterwards and
# the parse keys on statement shape, not on position.
$startMarker = (Get-Date).ToUniversalTime().ToString("o")
Write-Output "window start: $startMarker"

$runOk = $false
try {
    & pwsh -NoProfile -File (Join-Path $repo ".ai\audit\pipeline_report_01\t1.4\run-step.ps1") -Step B3 -Token $Token
    $runOk = ($LASTEXITCODE -eq 0)
}
finally {
    Write-Output "capturing the database log"
    & docker logs $dbContainer > (Join-Path $stepDir "db.log") 2>&1
    $logSize = (Get-Item (Join-Path $stepDir "db.log")).Length
    Write-Output "db.log bytes: $logSize"

    Write-Output "resetting log_min_duration_statement"
    & docker exec $dbContainer psql -U postgres -d postgres -c "ALTER SYSTEM RESET log_min_duration_statement" | Out-Null
    $null = Set-DbSetting "SELECT pg_reload_conf()"
    Start-Sleep -Milliseconds 600
    $after = Set-DbSetting "SHOW log_min_duration_statement"
    if ($after -ne "-1") { throw "log_min_duration_statement was not reset (saw '$after')" }
    Write-Output "threshold reset: $after"
}

if (-not $runOk) { exit 1 }

# Parse the captured log and complete B3's report.
$parse = @(
    "compose", "-p", "mkobi-test", "-f", "docker/docker-compose.test.yml",
    "run", "--rm", "--no-deps",
    "-e", "MKOBI_TEST_RUN_ID=$($Token)p",
    "-e", "MKOBI_EVIDENCE_STEP=B3P",
    "-e", "MKOBI_EVIDENCE_OUT=/app/evidence/step-B3",
    "-e", "MKOBI_EVIDENCE_ROOT=/app/evidence",
    "-v", "$($evidenceRoot):/app/evidence",
    "test-app", "pytest", "tests/dashboard_packages/test_pipeline_evidence.py",
    "-q", "--no-cov", "-p", "no:cacheprovider"
)
& docker $parse
exit $LASTEXITCODE
