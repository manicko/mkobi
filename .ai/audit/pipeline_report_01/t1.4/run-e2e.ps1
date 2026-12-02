# End-to-end harness: HTTP API -> broker -> separate worker -> publication -> read.
#
# One run, one evidence directory (`run-<utc>-e2e`), per-run container names and
# per-run log files, so a run never overwrites a previous one. Everything the run
# needs lives in the repository: this file, `campaign/e2e/client.py` and
# `campaign/e2e/verify_e2e.py`.

param(
    [string]$Token = "e2e",
    [int]$HostPort = 18011,
    [int]$Members = 1
)

$ErrorActionPreference = "Stop"
$repo = "C:\py_dev\mkobi"
$evidenceRoot = Join-Path $repo ".ai\tmp\pipeline01-evidence"
$runId = (Get-Date).ToUniversalTime().ToString("yyyyMMddTHHmmssZ")
$runDir = Join-Path $evidenceRoot "run-$runId-e2e"
$dataset = Join-Path $repo "data\tmp_uploads\theiss\data"
$uploadsHost = Join-Path $runDir "uploads"
$dbName = "bidb_test_$($Token)"
$apiName = "mkobi-e2e-api-$runId"
$workerName = "mkobi-e2e-worker-$runId"
$clientName = "mkobi-e2e-client-$runId"
$compose = @("compose", "-p", "mkobi-test", "-f", "docker/docker-compose.test.yml")

if (Test-Path $runDir) { throw "run directory already exists: $runDir" }
New-Item -ItemType Directory -Force -Path $runDir, $uploadsHost | Out-Null

$restoration = [ordered]@{ run_directory = "run-$runId-e2e"; started_utc = (Get-Date).ToUniversalTime().ToString("o") }

# --- Preflight ---------------------------------------------------------------
$reference = docker ps --format "{{.Names}}" | Select-String -Pattern "^mkobi-082-review182-"
if ($reference) { throw "REFERENCE STACK RUNNING: $reference. Aborting." }
$stray = docker ps --format "{{.Names}}" | Select-String -Pattern "^(mkobi-test-test-app-run-|mkobi-e2e-)"
if ($stray) { throw "A verification container is still running: $stray" }

$threshold = (docker exec mkobi-test-test-db-1 psql -U postgres -d postgres -tAc "SHOW log_min_duration_statement").Trim()
if ($threshold -ne "-1") { throw "log_min_duration_statement is $threshold, expected -1" }

& docker exec mkobi-test-test-db-1 psql -U postgres -d postgres -c "DROP DATABASE IF EXISTS $dbName" | Out-Null
& docker exec mkobi-test-test-db-1 psql -U postgres -d postgres -c "CREATE DATABASE $dbName OWNER mkobi_app" | Out-Null

# The approved B07 values, straight from docker/docker-compose.b07.override.yml.
$common = @(
    "-e", "ENV=test",
    "-e", "HOME=/tmp",
    "-e", "UV_CACHE_DIR=/tmp/.cache/uv",
    "-e", "DATABASE__HOST=test-db",
    "-e", "DATABASE__PORT=5432",
    "-e", "DATABASE__USER=mkobi_app",
    "-e", "DATABASE__PASSWORD=test_app_password",
    "-e", "DATABASE__DBNAME=$dbName",
    "-e", "DATABASE__TEST_DBNAME=$dbName",
    "-e", "DATABASE__ADMIN_USER=postgres",
    "-e", "DATABASE__ADMIN_PASSWORD=test_password",
    "-e", "REDIS__HOST=test-redis",
    "-e", "REDIS__PORT=6379",
    "-e", "JWT__SECRET_KEY=test_jwt_secret_key_for_integration_tests_32_chars",
    "-e", "JWT__ALGORITHM=HS256",
    "-e", "ADMIN_USERNAME=test-admin@example.com",
    "-e", "ADMIN_PASSWORD=test-password-for-integration-tests",
    "-e", "LOGGING__LEVEL=INFO",
    "-e", "RECREATE_TEST_DB=false",
    "-e", "UPLOAD__TEMP_DIR=/tmp/e2e-uploads",
    "-e", "MANAGED_BATCH__MAX_MEMBERS=35",
    "-e", "MANAGED_BATCH__MAX_MEMBER_COMPRESSED_BYTES=16777216",
    "-e", "MANAGED_BATCH__MAX_TOTAL_COMPRESSED_BYTES=402653184",
    "-e", "MANAGED_BATCH__MAX_MEMBER_EXPANDED_BYTES=268435456",
    "-e", "MANAGED_BATCH__MAX_TOTAL_EXPANDED_BYTES=5368709120",
    "-e", "MANAGED_BATCH__MAX_INTERMEDIATE_BYTES=2147483648",
    "-e", "MANAGED_BATCH__MAX_AGGREGATE_ROWS=20000000",
    "-e", "MANAGED_BATCH__JOB_TIMEOUT_SECONDS=2400",
    "-e", "MANAGED_BATCH__EXECUTION_LEASE_SECONDS=300",
    "-e", "MANAGED_BATCH__HEARTBEAT_SECONDS=20",
    "-v", "$($uploadsHost):/tmp/e2e-uploads"
)
$evidenceMount = @("-v", "$($evidenceRoot):/app/evidence")
$allMembers = @(
    "/app/realsource/data_table_20261023-114606_35.csv.gz",
    "/app/realsource/data_table_20261023-114606_7.csv.gz",
    "/app/realsource/data_table_20261023-114606_20.csv.gz"
)
$selected = $allMembers[0..($Members - 1)]

$clientExit = 1
try {
    Write-Output "applying migrations to $dbName"
    & docker ($compose + @("run", "--rm", "--no-deps") + $common + @("test-app", "alembic", "upgrade", "head"))
    if ($LASTEXITCODE -ne 0) { throw "alembic upgrade head failed" }

    Write-Output "starting the API container ($apiName)"
    $env:TEST_APP_HOST_PORT = "$HostPort"
    & docker ($compose + @(
            "run", "-d", "--name", $apiName, "--service-ports", "--no-deps"
        ) + $common + $evidenceMount + @(
            "-v", "$($dataset):/app/realsource:ro",
            "test-app", "uvicorn", "mkobi.main:app", "--host", "0.0.0.0", "--port", "8000"
        )) | Out-Null

    $health = "http://localhost:$HostPort/health"
    $ready = $false
    $started = Get-Date
    while (((Get-Date) - $started).TotalSeconds -lt 300) {
        try {
            $response = Invoke-WebRequest -Uri $health -TimeoutSec 5 -UseBasicParsing
            if ($response.StatusCode -eq 200) { $ready = $true; break }
        }
        catch { Start-Sleep -Milliseconds 1500 }
    }
    if (-not $ready) { throw "the API did not become healthy" }
    $restoration["api_healthy_seconds"] = [math]::Round(((Get-Date) - $started).TotalSeconds, 1)
    Write-Output ("API healthy after {0:N1} s" -f $restoration["api_healthy_seconds"])

    Write-Output "starting the worker container ($workerName)"
    & docker ($compose + @(
            "run", "-d", "--name", $workerName, "--no-deps"
        ) + $common + $evidenceMount + @(
            "-v", "$($dataset):/app/realsource:ro",
            "test-app", "python", "-m", "mkobi.rq_worker_wrapper"
        )) | Out-Null
    Start-Sleep -Seconds 5
    if (-not (docker ps --format "{{.Names}}" | Select-String -Pattern "^$workerName$")) {
        throw "the worker container is not running"
    }

    Write-Output "driving the HTTP contract"
    & docker ($compose + @(
            "run", "--rm", "--no-deps", "--name", $clientName
        ) + $evidenceMount + @(
            "-v", "$($dataset):/app/realsource:ro",
            "-e", "E2E_BASE_URL=http://${apiName}:8000",
            "-e", "E2E_MEMBERS=$($selected -join ',')",
            "-e", "E2E_OUT=/app/evidence/run-$runId-e2e",
            "-e", "E2E_RUN_TAG=$Token",
            "-e", "E2E_POLL_DEADLINE=2400",
            "-e", "E2E_POLL_INTERVAL=3",
            "-e", "E2E_READ_TIMEOUT=600",
            "-e", "ADMIN_USERNAME=test-admin@example.com",
            "-e", "ADMIN_PASSWORD=test-password-for-integration-tests",
            "-e", "NO_PROXY=*",
            "test-app", "python", "/app/.ai/audit/pipeline_report_01/t1.4/campaign/e2e/client.py"
        ))
    $clientExit = $LASTEXITCODE
    Write-Output "client exit: $clientExit"

    if ($clientExit -eq 0) {
        Write-Output "verifying the persisted rows in PostgreSQL"
        & docker ($compose + @("run", "--rm", "--no-deps") + $common + $evidenceMount + @(
                "-e", "E2E_OUT=/app/evidence/run-$runId-e2e",
                "test-app", "python", "/app/.ai/audit/pipeline_report_01/t1.4/campaign/e2e/verify_e2e.py"
            ))
        if ($LASTEXITCODE -ne 0) { throw "the persisted-row verifier failed" }
    }
}
finally {
    Write-Output "capturing container logs and timings"
    foreach ($name in @($workerName, $apiName)) {
        $logs = Join-Path $runDir "$name.log"
        try { & docker logs $name > $logs 2>&1 } catch { Write-Output "no log for $name" }
        $state = & docker inspect $name --format "{{json .State}}" 2>$null
        if ($state) { $state | Set-Content (Join-Path $runDir "$name.state.json") }
    }
    foreach ($name in @($workerName, $apiName, $clientName)) {
        & docker rm -f $name 2>&1 | Out-Null
    }
    & docker exec mkobi-test-test-db-1 psql -U postgres -d postgres -c "DROP DATABASE IF EXISTS $dbName" | Out-Null
    Start-Sleep -Seconds 2
    Remove-Item -Recurse -Force $uploadsHost -ErrorAction SilentlyContinue

    $restoration["residual_containers"] = @(
        docker ps -a --format "{{.Names}}" | Select-String -Pattern "^(mkobi-e2e-|mkobi-test-test-app-run-)"
    )
    $dbLeft = docker exec mkobi-test-test-db-1 psql -U postgres -d postgres -tAc "SELECT datname FROM pg_database WHERE datname = '$dbName'"
    $restoration["database_remaining"] = "$dbLeft".Trim()
    $restoration["uploads_dir_removed"] = -not (Test-Path $uploadsHost)
    $restoration["finished_utc"] = (Get-Date).ToUniversalTime().ToString("o")
    $restoration | ConvertTo-Json -Depth 5 | Set-Content -Encoding utf8 (Join-Path $runDir "restoration.json")
    $restoration | ConvertTo-Json -Depth 5
}

Write-Output "run directory -> $runDir"
exit $clientExit
