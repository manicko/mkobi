# S2 — final restoration and verification.
#
# Proves, programmatically, that the verification run left nothing behind, never
# started the protected reference stack, and did not mutate the dataset.

param(
    [string]$PlanStartUtc = "2026-11-29T08:30:00Z"
)

$ErrorActionPreference = "Stop"
$repo = "C:\py_dev\mkobi"
$evidenceRoot = Join-Path $repo ".ai\tmp\pipeline01-evidence"
$stepDir = Join-Path $evidenceRoot "step-S2"
$dbContainer = "mkobi-test-test-db-1"
New-Item -ItemType Directory -Force -Path $stepDir | Out-Null

$report = [ordered]@{ verified_utc = (Get-Date).ToUniversalTime().ToString("o") }

# 1) The protected reference stack never ran.
$referenceContainers = @(
    "mkobi-082-review182-app-1", "mkobi-082-review182-rq-worker-1",
    "mkobi-082-review182-migrate-1", "mkobi-082-review182-db-1",
    "mkobi-082-review182-redis-1"
)
$reference = @()
foreach ($name in $referenceContainers) {
    $inspect = & docker inspect $name --format "{{json .State}}" 2>$null
    if (-not $inspect) { $reference += [ordered]@{ name = $name; exists = $false }; continue }
    $state = $inspect | ConvertFrom-Json
    $reference += [ordered]@{
        name      = $name
        exists    = $true
        status    = $state.Status
        started   = $state.StartedAt
        finished  = $state.FinishedAt
        restarted_after_plan_start = ([datetime]$state.FinishedAt -gt [datetime]$PlanStartUtc)
    }
}
$report["reference_stack"] = $reference
$report["reference_running"] = @(docker ps --format "{{.Names}}" | Select-String -Pattern "^mkobi-082-review182-")
$report["reference_postgres_volume"] = (& docker volume inspect mkobi-082-review182_postgres_data --format "{{.Name}} {{.Mountpoint}}" 2>$null) -join ""
$report["reference_any_started_during_run"] = @($reference | Where-Object { $_.exists -and $_.restarted_after_plan_start })

# 2) No container of the verification run survives.
$leftover = @(docker ps -a --format "{{.Names}}" | Select-String -Pattern "^(mkobi-test-test-app-run-|mkobi-e2e-)")
$report["residual_run_containers"] = $leftover

# 3) No per-step database survives (only the base `bidb_test` should exist).
$databases = @(docker exec $dbContainer psql -U postgres -d postgres -tAc "SELECT datname FROM pg_database WHERE datname LIKE 'bidb_test%' ORDER BY datname")
$report["databases"] = $databases
$report["step_databases_remaining"] = @($databases | Where-Object { $_ -match "bidb_test_p01" })

# 4) The server log setting is reset.
$report["log_min_duration_statement"] = (docker exec $dbContainer psql -U postgres -d postgres -tAc "SHOW log_min_duration_statement").Trim()

# 5) Every step manifest verifies and the dataset is unchanged.
$manifestResults = @()
foreach ($dir in Get-ChildItem -Path $evidenceRoot -Directory | Sort-Object Name) {
    if ($dir.Name -eq "_probe") { continue }
    $manifest = Join-Path $dir.FullName "manifest.json"
    if (-not (Test-Path $manifest)) {
        $manifestResults += [ordered]@{ step = $dir.Name; manifest = "absent" }
        continue
    }
    $entries = Get-Content $manifest -Raw | ConvertFrom-Json
    $bad = 0
    $count = 0
    foreach ($property in $entries.PSObject.Properties) {
        $count++
        $path = Join-Path $dir.FullName $property.Name
        if (-not (Test-Path $path)) { $bad++; continue }
        $size = (Get-Item $path).Length
        if ($size -ne $property.Value.size) { $bad++; continue }
        $hash = (Get-FileHash -Algorithm SHA256 -Path $path).Hash.ToLower()
        if ($hash -ne $property.Value.sha256) { $bad++ }
    }
    $manifestResults += [ordered]@{ step = $dir.Name; files = $count; mismatched = $bad }
}
$report["manifests"] = $manifestResults

# 6) The dataset digests from S0 still hold (re-verified in a container with the
#    dataset mounted read-only; nothing is written there).
$datasetRun = @(
    "compose", "-p", "mkobi-test", "-f", "docker/docker-compose.test.yml",
    "run", "--rm", "--no-deps",
    "-e", "MKOBI_TEST_RUN_ID=s2verify",
    "-v", "$($repo)\data\tmp_uploads\theiss\data:/app/realsource:ro",
    "-v", "$($evidenceRoot):/app/evidence",
    "test-app", "python", "/app/evidence/step-S2/verify_dataset.py"
)
& docker $datasetRun
$report["dataset_verification"] = (Get-Content (Join-Path $stepDir "dataset-verify.json") -Raw | ConvertFrom-Json)

$report | ConvertTo-Json -Depth 8 | Set-Content -Encoding utf8 (Join-Path $stepDir "restoration.json")
$report | ConvertTo-Json -Depth 6
