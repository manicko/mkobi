<#
.SYNOPSIS
    mkobi developer task runner (PowerShell 7+).
.DESCRIPTION
    Developer commands for Docker Compose and host tooling. Compose commands
    use explicit project names. Run `.\Makefile.ps1 help` for the target list.

    The compose file paths and `--env-file` are resolved against the directory
    that holds this script ($PSScriptRoot), not the process working directory,
    so the script behaves the same whether it is launched from the repo root, an
    IDE task, or a shell rooted elsewhere. Relative paths inside the compose
    files resolve against each file's own directory.
#>

param()

if ($PSVersionTable.PSVersion.Major -lt 7) {
    Write-Error "PowerShell 7+ is required (found $($PSVersionTable.PSVersion)). Re-run with: pwsh -File .\Makefile.ps1 $($args -join ' ')"
    exit 1
}

# A parameterless param() block keeps every token verbatim in $args. Declaring
# named parameters (e.g. -k) would make PowerShell try to bind them as parameter
# names and fail before the body runs.
# The @() wrapper is mandatory, not stylistic: `if` is a statement, so a
# one-element array it emits is unrolled on assignment and $Rest collapses to
# System.String. $Rest[0] then becomes a character ('.') and @Rest splats one
# argument per character, silently breaking every target that forwards a single
# trailing argument. Keep the parameterless param() block, and keep the @().
$Target = if ($args.Count -gt 0) { [string]$args[0] } else { 'help' }
$Rest   = @(if ($args.Count -gt 1) { [string[]]$args[1..($args.Count - 1)] } else { })

# ---------------------------------------------------------------------------
# Stack identity (worktree-aware provisioning)
# ---------------------------------------------------------------------------
#
# A checkout can be the normal repository, a linked Git worktree created by an
# external manager (inside or outside the repository) or a disposable clone
# nested under another checkout. Only the normal checkout may claim the legacy
# `mkobi` / `mkobi-test` project names: those names carry the developer's
# existing containers, volumes and data. Every other checkout derives a stable
# project name from its canonical path, so two live worktrees never share
# containers, networks, volumes, image tags or published ports.
#
# The classification is filesystem-only. A linked worktree is a `.git` *file*
# (the `gitdir:` pointer); a nested clone has an ancestor that contains `.git`.
# Git is queried later, for reporting only, so identity works even when Git is
# not on PATH. `MKOBI_STACK_NAMESPACE` adds an explicit human-readable suffix
# when a caller wants one; it is not required.

function Get-StackPathHash {
    # First four SHA-256 bytes of the canonical path, hex encoded. Used as the
    # short, collision-resistant identity suffix.
    param([string] $Value)
    $sha = [System.Security.Cryptography.SHA256]::Create()
    try {
        $bytes = $sha.ComputeHash([System.Text.Encoding]::UTF8.GetBytes($Value))
    }
    finally {
        $sha.Dispose()
    }
    return (-join ($bytes[0..3] | ForEach-Object { $_.ToString('x2') }))
}

function Get-StackPathSeed {
    # Unsigned 32-bit seed for deterministic port allocation.
    param([string] $Value)
    $sha = [System.Security.Cryptography.SHA256]::Create()
    try {
        $bytes = $sha.ComputeHash([System.Text.Encoding]::UTF8.GetBytes($Value))
    }
    finally {
        $sha.Dispose()
    }
    return [System.BitConverter]::ToUInt32($bytes, 0)
}

function ConvertTo-StackSlug {
    # Reduce a directory, namespace or branch name to a Compose-safe token.
    param([string] $Value, [int] $MaxLength = 24)
    $slug = ($Value.ToLowerInvariant() -replace '[^a-z0-9]+', '-').Trim('-')
    if (-not $slug) { $slug = 'checkout' }
    if ($slug.Length -gt $MaxLength) {
        $slug = $slug.Substring(0, $MaxLength).TrimEnd('-')
    }
    if (-not $slug) { $slug = 'checkout' }
    return $slug
}

function Test-NestedCheckout {
    # True when the checkout root lives inside another checkout. A disposable
    # clone under `.ai/tmp` of the live repository is the motivating case: it
    # must not inherit the live `mkobi` project names.
    param([string] $Root)
    $parent = Split-Path -Parent $Root
    while ($parent) {
        if (Test-Path -LiteralPath (Join-Path $parent '.git')) { return $true }
        $next = Split-Path -Parent $parent
        if (-not $next -or $next -eq $parent) { break }
        $parent = $next
    }
    return $false
}

function Get-StackIdentity {
    # Resolve the checkout identity once. The record is pure data so callers
    # (and tests) can inspect it without touching Docker or the network.
    param([string] $Root)

    $canonical = [System.IO.Path]::GetFullPath($Root).TrimEnd([char[]]@('\', '/'))
    $gitMarker = Join-Path $canonical '.git'
    $hasGitMarker = Test-Path -LiteralPath $gitMarker
    $isLinked = Test-Path -LiteralPath $gitMarker -PathType Leaf
    $isNested = Test-NestedCheckout -Root $canonical

    $namespaceRaw = $env:MKOBI_STACK_NAMESPACE
    $namespace = $null
    if (-not [string]::IsNullOrWhiteSpace($namespaceRaw)) {
        $namespace = ConvertTo-StackSlug -Value $namespaceRaw -MaxLength 16
    }
    # Only a real Git checkout may claim the protected main names. A script
    # copied outside Git has no marker and is isolated from its path, so it can
    # never adopt the live `mkobi` project by accident.
    $isolated = (-not $hasGitMarker) -or $isLinked -or $isNested -or ($null -ne $namespace)

    $pathHash = Get-StackPathHash -Value $canonical.ToLowerInvariant()
    $seed = Get-StackPathSeed -Value $canonical.ToLowerInvariant()
    $slug = ConvertTo-StackSlug -Value (Split-Path -Leaf $canonical)
    $suffix = if ($namespace) { "$slug-$namespace-$pathHash" } else { "$slug-$pathHash" }

    if ($isolated) {
        $devProject = "mkobi-$suffix"
        $testProject = "mkobi-test-$suffix"
    }
    else {
        $devProject = 'mkobi'
        $testProject = 'mkobi-test'
    }
    if ($devProject.Length -gt 63) { $devProject = $devProject.Substring(0, 63).TrimEnd('-') }
    if ($testProject.Length -gt 63) { $testProject = $testProject.Substring(0, 63).TrimEnd('-') }

    # A normal checkout must report (and use) the documented defaults. Only an
    # isolated checkout takes a derived six-port block; reporting a derived
    # block for main would mislead `stack-info`, `doctor` and any hook that
    # trusts the machine record even though Compose keeps the defaults.
    if ($isolated) {
        $portBase = 20000 + 6 * [int]($seed % 2500)
        $requestedBase = $env:MKOBI_STACK_PORT_BASE
        if (-not [string]::IsNullOrWhiteSpace($requestedBase)) {
            $parsedBase = 0
            if ([int]::TryParse($requestedBase.Trim(), [ref]$parsedBase) -and
                $parsedBase -ge 20000 -and $parsedBase -le 65030) {
                $portBase = $parsedBase
            }
        }
        $ports = [ordered]@{
            App       = $portBase
            DevDb     = $portBase + 1
            Frontend  = $portBase + 2
            TestDb    = $portBase + 3
            TestRedis = $portBase + 4
            TestApp   = $portBase + 5
        }
    }
    else {
        $ports = [ordered]@{
            App       = 8010
            DevDb     = 15432
            Frontend  = 5173
            TestDb    = 15434
            TestRedis = 6381
            TestApp   = 8001
        }
    }

    # The production acceptance lane (task 367) uses its own project and its own
    # image tag so an acceptance run never mixes data with, or retags, the
    # development or hermetic-test stacks. Both are worktree-derived, never a
    # task-specific literal. `Seed` is exposed so the lane can derive the edge
    # subnet from the same input the port block uses instead of recomputing it.
    $acceptanceProject = if ($isolated) { "mkobi-acceptance-$suffix" } else { 'mkobi-acceptance' }
    if ($acceptanceProject.Length -gt 63) { $acceptanceProject = $acceptanceProject.Substring(0, 63).TrimEnd('-') }

    return [ordered]@{
        Root              = $canonical
        Isolated          = $isolated
        LinkedWorktree    = $isLinked
        NestedCheckout    = $isNested
        Namespace         = $namespace
        DevProject        = $devProject
        TestProject       = $testProject
        AcceptanceProject = $acceptanceProject
        AcceptanceImageTag = "acceptance-$devProject"
        ImageTag          = if ($isolated) { "local-$devProject" } else { if ($env:IMAGE_TAG) { $env:IMAGE_TAG } else { 'local' } }
        Seed              = $seed
        Ports             = $ports
    }
}

$Stack = Get-StackIdentity -Root $PSScriptRoot
$CheckoutRoot = $Stack.Root
$EnvFile = Join-Path $CheckoutRoot '.env'

$DevProject  = $Stack.DevProject
$TestProject = $Stack.TestProject
# Paths are resolved against the directory that holds this script, not the
# process working directory. The script reads its own .env in Assert-DevEnv via
# $PSScriptRoot, so the compose invocation must resolve the same file, or the
# guard can pass on the repo's .env while compose reads a different (or absent)
# .env from wherever the process happens to be rooted.
$DevComposeFiles = @(
    (Join-Path $CheckoutRoot 'docker/docker-compose.yml'),
    (Join-Path $CheckoutRoot 'docker/docker-compose.override.yml')
)
$TestComposeFiles = @(
    (Join-Path $CheckoutRoot 'docker/docker-compose.test.yml')
)
# Production runs the base deployment file under the production profile. The
# development override is deliberately absent, so a production backup never
# layers development settings onto the production project. The private env file
# is the git-ignored live copy the deployment guide tells the operator to
# create from the tracked example.
$ProductionComposeFiles = @(
    (Join-Path $CheckoutRoot 'docker/docker-compose.yml')
)
$ProductionEnvFile = Join-Path $CheckoutRoot 'docker/.env.production'
$ProductionCompose = @('-p', 'mkobi', '--env-file', $ProductionEnvFile)
foreach ($composeFile in $ProductionComposeFiles) { $ProductionCompose += @('-f', $composeFile) }
$ProductionCompose += @('--profile', 'production')

$DevCompose = @('-p', $DevProject, '--env-file', $EnvFile)
foreach ($composeFile in $DevComposeFiles) { $DevCompose += @('-f', $composeFile) }
$TestCompose = @('-p', $TestProject)
foreach ($composeFile in $TestComposeFiles) { $TestCompose += @('-f', $composeFile) }
# Teardown ignores the ambient `.env` and never rewrites either file. Both
# cleanup arrays are independent copies that name the tracked `.env.example`
# explicitly, so a broken or partial `.env` is ignored in every checkout, not
# only isolated ones. `.env.example` is required whenever a project actually has
# resources to remove: a missing template fails that project instead of
# reporting success.
$DevExampleEnvFile = Join-Path $CheckoutRoot '.env.example'
$DevCleanupCompose = @('-p', $DevProject, '--env-file', $DevExampleEnvFile)
foreach ($composeFile in $DevComposeFiles) { $DevCleanupCompose += @('-f', $composeFile) }
$TestCleanupCompose = @('-p', $TestProject, '--env-file', $DevExampleEnvFile)
foreach ($composeFile in $TestComposeFiles) { $TestCleanupCompose += @('-f', $composeFile) }

# Production acceptance lane (task 367). The acceptance stack is the
# authoritative base production file plus ONE isolation override, run under this
# checkout's own derived project name, image tag, edge subnet and generated
# credentials. The development override is deliberately absent: an acceptance
# run must never layer development settings onto the production model.
$AcceptanceProject  = $Stack.AcceptanceProject
$AcceptanceTag      = $Stack.AcceptanceImageTag
$AcceptanceEnvFile  = Join-Path $CheckoutRoot 'docker/secrets/acceptance.env'
$AcceptanceTlsDir   = Join-Path $CheckoutRoot 'docker/secrets/acceptance-tls'
$AcceptanceComposeFiles = @(
    (Join-Path $CheckoutRoot 'docker/docker-compose.yml'),
    (Join-Path $CheckoutRoot 'docker/docker-compose.acceptance.yml')
)
$AcceptanceCompose = @('-p', $AcceptanceProject, '--env-file', $AcceptanceEnvFile)
foreach ($composeFile in $AcceptanceComposeFiles) { $AcceptanceCompose += @('-f', $composeFile) }
$AcceptanceCompose += @('--profile', 'production')
# The acceptance stack has a longer readiness budget than the development stack:
# a cold build precedes it and `migrate` plus the `app` start period are part of
# the first start.
$AcceptanceUpTimeout = 300
# Declared limits and reservations of the base production profile (MiB), read
# from docker/docker-compose.yml at its documented defaults. They are recorded by
# the preflight so the memory gate compares the measured host envelope with the
# published model instead of a remembered figure.
$AcceptanceDeclaredLimits = [ordered]@{
    'db'            = 1024
    'app'           = 1024
    'redis'         = 256
    'rq-worker'     = 512
    'queue-metrics' = 128
    'nginx'         = 128
}
$AcceptanceReservations = [ordered]@{
    'db'            = 512
    'app'           = 512
    'redis'         = 128
    'rq-worker'     = 256
    'queue-metrics' = 64
    'nginx'         = 64
}
# The acceptance runner is not part of the base model; its own bounds are the
# test-compose held shape (1 GiB limit, 512 MiB reservation).
$AcceptanceRunnerLimitMiB       = 1024
$AcceptanceRunnerReservationMiB = 512
# Constrained-volume acceptance procedure (task 370) - the run's recorded
# decision, not a mechanism re-derived per run:
#
#   mechanism  size-capped `tmpfs` named volume (research A3). The declared
#              bound is chosen from the measured memory headroom between the
#              lane's start floor and the VM's free memory, in power-of-two
#              MiB, between 32 MiB and 128 MiB: `tmpfs` pages are VM memory, so
#              the bound the scenario may make resident has to fit beside the
#              stack instead of being asserted into it. `tmpfs` is the right
#              mechanism for every bound in that range (research A3's
#              threshold is ~512 MiB); the loopback ext4 variant is documented
#              for a larger bound or a persistence requirement but this lane
#              does not implement it.
#   bound      the declared size AND the filesystem-reported total: `tmpfs`
#              reports the declared size exactly, so the criterion's "effective
#              capacity equals the bound" quotes the run's declared number (A7).
#   reserve    POSITIVE and strictly below the bound, one quarter of it
#              (research A4). `require_capacity` refuses when
#              `available - reserve < required`, so the base 4 GiB default would
#              refuse every admission on a small filesystem. The reserve is
#              never raised to fake scarcity and never zeroed: scarcity is the
#              filesystem's.
$AcceptanceStagingMechanism    = 'tmpfs'
$AcceptanceStagingMaxBoundMiB  = 128
$AcceptanceStagingMinBoundMiB  = 32
$AcceptanceStagingBoundBytes   = 134217728 # 128 MiB default; the preflight refines it
$AcceptanceStagingReserveBytes = 33554432  # 32 MiB default; one quarter of the bound
$AcceptanceStagingVolumeLabel  = 'com.mkobi.acceptance.worktree'
# The lane's in-app verification and refusal record. Git-ignored runtime
# evidence beside the run's TLS material, not a repository artefact.
$AcceptanceStagingRecord = Join-Path (Join-Path $CheckoutRoot 'docker/secrets') 'acceptance-staging-probe.json'
if ($AcceptanceStagingReserveBytes -le 0 -or $AcceptanceStagingReserveBytes -ge $AcceptanceStagingBoundBytes) {
    throw 'The acceptance staging reserve must be positive and strictly below the declared bound.'
}
# The one base image the local content store does not carry by pinned digest.
$PythonBaseImage = 'python:3.12-slim-bookworm@sha256:54c85f3c47607a77f32adec749d3c81d1348bf25833671f512b26a9b6d778cb3'
# The five external build inputs of a cold `prod` build. Reachability of each is
# a preflight obligation: an unavailable input must refuse, never hang.
$AcceptanceBuildInputs = @(
    [ordered]@{ Name = 'Debian package archive (apt-get)'; Url = 'http://deb.debian.org/debian/dists/bookworm/Release' }
    [ordered]@{ Name = 'uv installer (astral.sh)';          Url = 'https://astral.sh/uv/0.11.16/install.sh' }
    [ordered]@{ Name = 'PyPI (uv sync)';                    Url = 'https://pypi.org/simple/uv/' }
    [ordered]@{ Name = 'npm registry (npm ci)';             Url = 'https://registry.npmjs.org/-/ping' }
)
$BackupDir   = Join-Path $CheckoutRoot 'backups'
$UpTimeout   = 180
$TestDbName  = 'bidb_test'
# Default integration target used by the removal guard when no recorded
# evidence exists: a clean branch already contained here needs no separate proof.
$IntegrationBranch = 'feat/react'

# Generic Docker resource lifecycle engine. The mechanism is project-agnostic;
# this checkout's declarations and budgets live in docker/resource-lifecycle.json.
# Scratch checkouts created by host-contract tests copy the engine alongside this
# script; the lifecycle-dependent targets load their configuration lazily and
# fail with a named refusal if either file is missing.
$LifecycleEnginePath = Join-Path $CheckoutRoot '.ai/tools/docker_resource_lifecycle.ps1'
if (Test-Path -LiteralPath $LifecycleEnginePath -PathType Leaf) {
    . $LifecycleEnginePath
}

function Get-DockerLifecycleConfig {
    param([switch] $Optional)
    $configPath = Join-Path $CheckoutRoot 'docker/resource-lifecycle.json'
    if (-not (Get-Command Read-DockerResourceLifecycleConfig -ErrorAction SilentlyContinue)) {
        if ($Optional) { return $null }
        throw "refusal: lifecycle-engine-missing: '$LifecycleEnginePath'"
    }
    if (-not (Test-Path -LiteralPath $configPath -PathType Leaf)) {
        if ($Optional) { return $null }
        throw "refusal: config-missing: '$configPath'"
    }
    return Read-DockerResourceLifecycleConfig -Path $configPath
}

function Enable-DockerLifecycleBuildKitBuilder {
    $config = Get-DockerLifecycleConfig -Optional
    if ($null -eq $config) { return $true }
    try {
        $builder = Initialize-BuildKitBuilder -Config $config -CheckoutRoot $CheckoutRoot
    }
    catch {
        Write-Host "Docker lifecycle refused: $($_.Exception.Message)" -ForegroundColor Red
        return $false
    }
    if (-not $builder.Ok) {
        Write-Host "BuildKit builder refused: $($builder.Refusal)" -ForegroundColor Red
        if ($builder.Detail) { Write-Host "  $($builder.Detail)" -ForegroundColor Red }
        return $false
    }
    if ($builder.BuilderName) { $env:BUILDX_BUILDER = [string]$builder.BuilderName }
    return $true
}

# In an isolated checkout, inject the derived host ports and image tag into the
# child process environment. Compose gives the shell environment precedence over
# `--env-file`, so an inherited main checkout `.env` or exported variable cannot
# move this stack onto a sibling's ports. A normal checkout keeps the existing
# semantics untouched. The test compose is invoked without `--env-file`, so the
# `TEST_*` variables must come from this process environment.
if ($Stack.Isolated) {
    # The project and files are explicit in argv. Keep parent profiles and
    # additional env files from expanding an isolated stack into production.
    $env:COMPOSE_PROFILES = ''
    $env:COMPOSE_ENV_FILES = ''
    # Test service commands need a resolvable model even after a failed init or
    # broken .env. All resource names come from the explicit project and tracked
    # Compose files; the cleanup arrays already name the template themselves.
    $TestCompose = @('--env-file', $DevExampleEnvFile) + $TestCompose
    $env:APP_HOST_PORT = [string]$Stack.Ports['App']
    $env:DEV_DB_HOST_PORT = [string]$Stack.Ports['DevDb']
    $env:FRONTEND_HOST_PORT = [string]$Stack.Ports['Frontend']
    $env:TEST_DB_HOST_PORT = [string]$Stack.Ports['TestDb']
    $env:TEST_REDIS_HOST_PORT = [string]$Stack.Ports['TestRedis']
    $env:TEST_APP_HOST_PORT = [string]$Stack.Ports['TestApp']
    $env:IMAGE_TAG = $Stack.ImageTag
}

# The dev stack interpolates these six variables with the required-value form
# ``${VAR:?}`` in docker/docker-compose.yml and docker/docker-compose.override.yml.
# When any is absent, ``docker compose`` aborts during interpolation, before a
# single container is created, so the failure surfaces as an interpolation error
# and NOT as a health-check timeout. Assert-DevEnv fronts the compose call to
# report which variable is wrong instead of leaving the operator to decode a
# compose interpolation message. The list is the union of the base and override
# files for the dev profile (``tools`` declares no credentials and ``nginx`` is
# production-only). Kept in step with docs/11-guides/docker.md.
$RequiredDevEnv = @(
    'DATABASE__PASSWORD',
    'MKOBI_APP_PASSWORD',
    'JWT__SECRET_KEY',
    'ADMIN_USERNAME',
    'ADMIN_PASSWORD',
    'DATABASE__ADMIN_PASSWORD'
)
# The production base file interpolates these five names. The development
# override adds DATABASE__ADMIN_PASSWORD, a dev-only credential a production
# host does not carry, so the production target validates this set instead of
# the development one.
$RequiredProductionEnv = @(
    'DATABASE__PASSWORD',
    'MKOBI_APP_PASSWORD',
    'JWT__SECRET_KEY',
    'ADMIN_USERNAME',
    'ADMIN_PASSWORD'
)
# The exact union of `${VAR:?}` names interpolated by
# docker/docker-compose.yml and docker/docker-compose.acceptance.yml. The
# acceptance teardown renders that model without the generated, git-ignored
# docker/secrets/acceptance.env, so it supplies deterministic non-secret
# placeholders for these names. A host-contract test pins this list against the
# tracked compose files so it cannot drift.
$AcceptanceCleanupPlaceholderKeys = @(
    'DATABASE__PASSWORD',
    'MKOBI_APP_PASSWORD',
    'JWT__SECRET_KEY',
    'ADMIN_USERNAME',
    'ADMIN_PASSWORD',
    'ACCEPTANCE_IMAGE_TAG',
    'MKOBI_ACCEPTANCE_STAGING_BOUND_BYTES',
    'MKOBI_ACCEPTANCE_STAGING_RESERVE_BYTES',
    'MKOBI_ACCEPTANCE_STAGING_MECHANISM',
    'MKOBI_ACCEPTANCE_STAGING_VOLUME'
)
if ($Stack.Isolated) {
    # Compose prefers the shell over --env-file. An inherited credential from
    # another checkout must never replace this worktree's local value.
    foreach ($key in $RequiredDevEnv) {
        Remove-Item -LiteralPath "Env:$key" -ErrorAction SilentlyContinue
    }
}

# Targets whose Docker Compose invocation reads an env file. Pre-flight
# validation runs for these only: ``down``, ``clean`` and ``fullclean`` must
# stay usable to tear a stack down even when .env is broken, and ``config-test``
# / the ``test-*`` targets use the hermetic test compose, which needs no .env.
# The backup family validates the env file of its resolved target profile (the
# development default, or the production file under ``--target production``).
$EnvDependentTargets = @(
    'up', 'restart', 'build', 'rebuild', 'ps', 'logs', 'shell', 'exec',
    'dev-watch', 'lint', 'format', 'typecheck', 'migrate', 'migration-new',
    'migration-status', 'psql', 'psql-c', 'backup', 'restore', 'restore-redis',
    'rehearse-restore', 'config', 'doctor', 'check'
)

# A value the templates ship as a "fill me in" marker. Such a value passes
# Compose interpolation, so the guard must flag it separately; it is a warning
# in development, never a block (a local scratch stack may legitimately carry a
# placeholder password).
$PlaceholderEnvPrefix = 'CHANGE_ME'

# A restore database dump must be non-trivial: a truncated or empty artefact is
# the exact failure this floor catches before it is handed to pg_restore. The
# floor is named in the target's output so the operator sees the number that
# was checked, not merely that a check happened.
$MinDumpBytes = 1024

# The rehearsal scratch database never collides with a live database or with the
# conftest per-run databases (bidb_test_<token>). It is created and dropped
# inside Invoke-RehearseRestore on the test cluster only.
$RehearsalDbPrefix = 'mkobi_rehearse_'

# A forced Redis snapshot must be observed complete before its file is copied.
# The wait is bounded so a wedged or failing save fails the backup instead of
# hanging it: a copy of /data/dump.rdb while a save is in flight is a torn file.
$RedisSaveTimeoutSec = 60

# A recovery set is one directory named ``bidb-<stamp>`` holding the database
# dump, the cluster globals, the Redis snapshot and a manifest. The manifest is
# the authoritative descriptor of the full set: it carries the schema version,
# the run stamp, the producing target and one sha256 + byte count per artefact.
# A set is published only when every artefact matches its manifest and the
# COMPLETE marker exists; the marker is written last and the whole set is renamed
# into place, so a partial run can never look complete.
$BackupManifestName = 'manifest.json'
$BackupManifestSchema = 1
$BackupCompleteMarker = 'COMPLETE'
$BackupStampFormat = 'yyyyMMdd_HHmmss'
# Sets older than this are pruned, except the most recent known-good set, which
# is always retained so a broken schedule never leaves the store empty.
$BackupRetentionDays = 7
# The recovery-point objective. The age check fails when the newest complete,
# verified off-host set is older than this or absent.
$BackupRpoHours = 24
# A transfer is staged here on the destination filesystem before the atomic
# rename that publishes it. The leading dot keeps it out of the set enumeration.
$BackupIncomingName = '.incoming'

# /app is root:root 755 and unwritable by the non-root app user, so pytest's
# default .pytest_cache write at rootdir fails with Errno 13. Relocate to /tmp.
$PytestCacheArgs = @('-o', 'cache_dir=/tmp/pytest_cache')

# ---------------------------------------------------------------------------
# Redis authentication material
# ---------------------------------------------------------------------------
# One secret per stack. The raw password is consumed by the application and the
# worker through REDIS__PASSWORD_FILE; the Redis server reads ``requirepass``
# from a generated server config derived from the same value. Both files live in
# the git-ignored docker/secrets/ directory and are never passed as command
# arguments or interpolated into Compose. The value is generated once per stack
# and reused, so a restart (or a ``down -v``) never rotates the credential under
# a live consumer.

function New-StackSecret {
    $bytes = New-Object 'byte[]' 32
    [System.Security.Cryptography.RandomNumberGenerator]::Fill($bytes)
    return [Convert]::ToHexString($bytes).ToLowerInvariant()
}

function Initialize-RedisSecrets {
    # `acceptance` writes acceptance-scoped files only: the production acceptance
    # stack must never mount a development-scoped secret, and a concurrent `up`
    # in this checkout must never be able to mutate a secret an acceptance run
    # depends on. The set is `dev`, `test` and `acceptance`.
    param([Parameter(Mandatory)] [ValidateSet('dev', 'test', 'acceptance')] [string] $Target)

    $secretsDir = Join-Path $CheckoutRoot 'docker/secrets'
    if (-not (Test-Path -LiteralPath $secretsDir)) {
        New-Item -ItemType Directory -Path $secretsDir | Out-Null
    }
    switch ($Target) {
        'test'       { $prefix = 'test_';       $configLeaf = 'test-redis.conf' }
        'acceptance' { $prefix = 'acceptance_'; $configLeaf = 'acceptance-redis.conf' }
        default      { $prefix = '';            $configLeaf = 'redis.conf' }
    }
    $passwordPath = Join-Path $secretsDir "${prefix}redis_password"
    $configPath = Join-Path $secretsDir $configLeaf

    # Both paths are bind-mount sources. When the source file is missing Docker
    # materialises an empty directory at the mount point, and reading it fails
    # with a bare UnauthorizedAccessException that names neither the cause nor
    # the fix. Refuse the path before anything is read or written, and never
    # delete it: the directory may be a developer's own mount point.
    foreach ($secretPath in @($passwordPath, $configPath)) {
        if (Test-Path -LiteralPath $secretPath -PathType Container) {
            throw "Redis secret path '$secretPath' is a directory. The bind-mount source file is missing and Docker materialised a directory at this path. Remove the directory and re-run."
        }
    }

    $secret = ''
    if (Test-Path -LiteralPath $passwordPath -PathType Leaf) {
        $secret = ([System.IO.File]::ReadAllText($passwordPath)).Trim()
    }
    if ([string]::IsNullOrWhiteSpace($secret)) {
        $secret = New-StackSecret
        [System.IO.File]::WriteAllText($passwordPath, $secret)
    }

    # Rewrite the server config every start so it can never drift from the raw
    # password (for example if one file was removed by hand). ``dir /data``
    # keeps RDB persistence in the mounted volume; ``requirepass`` is the only
    # secret in it, and this file is never read by Compose interpolation.
    $config = "# Generated by Makefile.ps1 for the $Target stack; do not commit.`ndir /data`nrequirepass $secret`n"
    [System.IO.File]::WriteAllText($configPath, $config)
}

# Run a redis-cli subcommand with REDISCLI_AUTH sourced from the mounted raw
# password *inside* the container. The secret never appears in this process's
# argv (no ``-a``), in the shell command string, or in the output. redis-cli in
# the image exits 0 even on NOAUTH/WRONGPASS, so the wrapper detects those
# replies and exits nonzero; a wrong or missing credential therefore fails the
# backup/restore path instead of being read as success.
function Invoke-RedisAuthenticated {
    param(
        [Parameter(Mandatory)] [array] $Compose,
        [Parameter(Mandatory)] [string] $RedisService,
        [Parameter(Mandatory)] [string] $CliArguments
    )
    $script = 'out=$(REDISCLI_AUTH="$(cat /run/secrets/redis_password)" redis-cli ' + $CliArguments + ' 2>&1); rc=$?; printf "%s" "$out"; case "$out" in *NOAUTH*|*WRONGPASS*) exit 1;; esac; exit $rc'
    return docker compose @Compose exec -T $RedisService sh -c $script
}

# ---------------------------------------------------------------------------
# Help
# ---------------------------------------------------------------------------

function Show-Help {
    Write-Host "mkobi - Development Commands (PowerShell 7+)" -ForegroundColor Cyan
    Write-Host ""
    Write-Host "Usage: .\Makefile.ps1 <target> [args...]   (run from the repo root)"
    Write-Host "Every target resolves paths from this script, so it also works from a Git"
    Write-Host "worktree or another directory. Linked worktrees get isolated Compose"
    Write-Host "projects, images and host ports; a normal checkout keeps mkobi/mkobi-test."
    Write-Host ""
    Write-Host "Worktree provisioning:" -ForegroundColor Yellow
    Write-Host "  init           Provision .env, install locked host dependencies, verify ports"
    Write-Host "  worktree-init  Attach a branch if needed and provision a linked worktree"
    Write-Host "                 --env-only    only .env (no installs, no port check)"
    Write-Host "                 --skip-deps   skip dependency installs; --skip-ports skip ports"
    Write-Host "  worktree-finish <target>  Prepare pull-request delivery, or integrate into a local target"
    Write-Host "                 Pull-request path (<name>, origin/<name> or refs/remotes/origin/<name>):"
    Write-Host "                 fetch -> rebase onto fetched remote default branch -> check -> test -> evidence -> handoff."
    Write-Host "                 Fetches origin first; records readiness evidence outside the worktree"
    Write-Host "                 (refs/mkobi/ready/*, .ai/tmp/worktree-readiness-evidence/), keeps the worktree and stacks,"
    Write-Host "                 and prints the Product Owner's push and pull-request commands for the verified tip."
    Write-Host "                 An already-contained source skips the gate and readiness record and names worktree-close."
    Write-Host "                 Local-target path (any other existing local branch; the default branch is refused,"
    Write-Host "                 and protected branches are refused except feat/react):"
    Write-Host "                 rebase -> check -> test -> push (fast-forward the local target, never the default branch) -> evidence -> fullclean."
    Write-Host "                 The gate runs on the rebased tip (~30+ min; a cut-off run is not a pass). An already-ancestor"
    Write-Host "                 source skips the gate, records evidence and cleans."
    Write-Host "                 Exit: 0 success, 1 precondition, 10 rebase, 11 check, 12 test, 13 push,"
    Write-Host "                 14 evidence, 15 fullclean, 16 fetch, 17 merge-proof."
    Write-Host "  worktree-close            Close a worktree after its pull request merged"
    Write-Host "                 Stages: fetch -> merge-proof -> fullclean -> handoff. Proves the source tip is contained"
    Write-Host "                 in the fetched remote default branch before the guarded fullclean; keeps the worktree"
    Write-Host "                 and branch for OpenCode removal and worktree-purge and prints the Product Owner's"
    Write-Host "                 remote-branch deletion command."
    Write-Host "                 Exit: 0 success, 1 precondition, 15 fullclean, 16 fetch, 17 merge-proof, 18 handoff."
    Write-Host "  worktree-purge <branch>   Delete an integrated temporary branch after worktree removal"
    Write-Host "  stack-info     Print checkout identity, projects, ports, env and deps"
    Write-Host "                 --json        machine-readable readiness record for hooks"
    Write-Host ""
    Write-Host "Stack lifecycle (dev):" -ForegroundColor Yellow
    Write-Host "  up             Start dev stack and block until healthy"
    Write-Host "  down           Stop and remove dev containers + network"
    Write-Host "  restart        Restart code services (keeps volumes)"
    Write-Host "  build          Build dev images from cache"
    Write-Host "  rebuild        Rebuild from scratch, then start"
    Write-Host "  ps             Show dev container status"
    Write-Host "  logs [service] Follow logs (all services if omitted)"
    Write-Host "  shell          Interactive bash in a throwaway app container"
    Write-Host "  exec [cmd...]  Run a command in the running app container"
    Write-Host "  dev-watch      Run dev stack attached, streaming all logs"
    Write-Host ""
    Write-Host "Stack lifecycle (test):" -ForegroundColor Yellow
    Write-Host "  test-up        Start test-db + test-redis and wait for healthy"
    Write-Host "  test-down      Stop test stack, keep volumes"
    Write-Host "  test-reset     Destroy test volumes and recreate a clean test DB"
    Write-Host "  test-logs      Follow test service logs"
    Write-Host "  test-ps        Show test container status"
    Write-Host ""
    Write-Host "Tests:" -ForegroundColor Yellow
    Write-Host "  test-fast      Host Python smoke tests plus pure-AST architecture/hygiene guards (run uv-sync once)"
    Write-Host "  test           Default gate: full suite with the coverage floor (65%, DB auto-recreated)"
    Write-Host "  test-all       Same covered full suite and floor as 'test' (one coverage authority)"
    Write-Host "  test-fresh     Wipe test volumes, recreate schema, then the covered full suite"
    Write-Host "                 (inherits 'test', including the 65% floor)"
    Write-Host "  test-select    Forward arbitrary args to pytest (verbatim); collects no coverage"
    Write-Host "                 unless the caller passes --cov. A focused --cov run must add"
    Write-Host "                 --cov-fail-under=0 because one module cannot reach the 65% floor."
    Write-Host "  template-compliance [--negative-control <class>]"
    Write-Host "                 Mandatory bounded template package compliance gate in the"
    Write-Host "                 test-app container (fixed module/node selection, --no-cov)."
    Write-Host "                 Negative-control classes: missing-resource, malformed-resource,"
    Write-Host "                 unsupported-capability, rejected-hook, forbidden-dependency,"
    Write-Host "                 unbound-provisioning. Exit 0 pass, 1 failure, 2 usage."
    Write-Host "  static-quality Canonical deterministic static-quality gate (host-only):"
    Write-Host "                 pure-AST layering/hygiene guards, knip (files/dependencies/"
    Write-Host "                 devDependencies blocking; exports/types advisory) and jscpd"
    Write-Host "                 (20 lines/100 tokens) compared with tests/fixtures/"
    Write-Host "                 static_quality_exceptions.json; unlisted findings or stale"
    Write-Host "                 entries fail; scratch reports live in the temporary directory."
    Write-Host "  performance-gate [options]  Bounded PR performance gate built on task 515:"
    Write-Host "                 typed impact selector plus the event-neutral qualification"
    Write-Host "                 runner for the approved pr_bounded envelope (15-minute wall,"
    Write-Host "                 matched read/options arms, 1 confirmation rerun, scratch <=3 GiB)."
    Write-Host "                 Reads PERF_BASE_SHA/PERF_CANDIDATE_SHA/PERF_MERGE_SHA/PERF_LANE_REF,"
    Write-Host "                 PERF_ARTIFACT_DIR/PERF_SCRATCH_ROOT and QUALIFICATION_RUN_KEY/"
    Write-Host "                 PERF_INVOCATION_TOKEN; --route-only writes the typed routing JSON."
    Write-Host "  test-shadow [--plan] [--base <ref>] [--candidate <ref>] [--paths <p1,p2>]"
    Write-Host "                 Advisory changed-path plan: merge base, changed paths, reviewed"
    Write-Host "                 selection, per-selection runner (host/container) and the complete"
    Write-Host "                 commands. Add --plan to print only (any candidate ref). An"
    Write-Host "                 unresolved scope returns full-required (exit 2). Execution is"
    Write-Host "                 bound to the checkout: a run whose HEAD is not the candidate"
    Write-Host "                 commit, or whose tree is dirty, refuses with exit 3 and runs"
    Write-Host "                 nothing. The complete gate stays 'test'/'test-all'."
    Write-Host "  test-shell     Interactive bash inside the test image"
    Write-Host "  test-acceptance <pytest args|--scenario <name>>  Run a selected module or a"
    Write-Host "                 registered scenario (edge-tls, joint-ingestion,"
    Write-Host "                 joint-ingestion-constrained) through the test stage against the"
    Write-Host "                 base production stack (production profile, prod images, its own"
    Write-Host "                 worktree-derived project, tag, edge subnet, credentials and TLS)"
    Write-Host "                 --no-build  reuse images built by a previous acceptance run"
    Write-Host "                 The lane runs the registered joint scenarios; task 282's joint"
    Write-Host "                 release gate stays out of scope and owns the verdict."
    Write-Host ""
    Write-Host "Quality gates:" -ForegroundColor Yellow
    Write-Host "  lint           Ruff check backend + tests, then verify formatting"
    Write-Host "  format         Ruff auto-fix (incl. import sorting), then apply the formatter"
    Write-Host "  typecheck      Mypy"
    Write-Host "  fe-lint        ESLint"
    Write-Host "  fe-test-fast [file ...]  Focused Vitest without coverage (defaults to shared enums)"
    Write-Host "  fe-test        Vitest with coverage"
    Write-Host "  check          Aggregate gate: runs lint + typecheck + fe-lint + fe-test + fe-build + migration-check;"
    Write-Host "                 accumulates (does NOT stop at the first failure) and exits non-zero if any gate failed."
    Write-Host "                 Requires the test stack (migration-check runs against mkobi-test); start it with 'test-up'."
    Write-Host "  api-inventory  Regenerate .ai/context/api-inventory.json inside the test image"
    Write-Host "                 Add -Check to verify the committed inventory without writing"
    Write-Host "  scan           Scan the three lockfiles and supplied images with pinned Trivy"
    Write-Host "                 -Images <ref>[,<ref>...] -Severity HIGH,CRITICAL -Output <dir>"
    Write-Host "                 [-Offline] [-AllowStaleDb]; exit 0 clean, 1 findings, 2 unavailable, 3 usage"
    Write-Host "                 Reports default under .ai/tmp/scan and never enter Git"
    Write-Host "  config-check   Standalone configuration/contract drift checks (not part of 'check')"
    Write-Host "                 --offline    catalog/ENV reference, OpenAPI artifact and policy guards (no Docker)"
    Write-Host "                 --contracts  OpenAPI->TypeScript drift (pinned test-app image + host Node)"
    Write-Host "                 exit 0 clean, 1 drift, 2 unavailable, 3 usage"
    Write-Host "  roadmap-check  Verify .ai/roadmap.yaml, task milestone references and docs/ROADMAP.md"
    Write-Host "                 exit 0 no FAIL (warnings printed), 1 a FAIL, 2 usage"
    Write-Host "  roadmap-render Regenerate the Now block between the markers in docs/ROADMAP.md"
    Write-Host ""
    Write-Host "Database:" -ForegroundColor Yellow
    Write-Host "  migrate        Run alembic upgrade head (one-shot migrate service)"
    Write-Host "  migration-new  Autogenerate a revision"
    Write-Host "  migration-status  Show current vs head"
    Write-Host "  migration-check   Detect model/schema drift (alembic check, test DB)"
    Write-Host "  psql           Interactive psql on the dev DB"
    Write-Host "  psql-c [sql]   One-shot SQL against the dev DB"
    Write-Host ""
    Write-Host "Backup:" -ForegroundColor Yellow
    Write-Host "  backup [--target production] [--offhost <mount>]  Publish one verified recovery set (dump + globals + redis)"
    Write-Host "  restore <set-directory|file.dump> [--target production]  Restore a verified recovery set into the database"
    Write-Host "  restore-redis yes <set-directory|file.redis.rdb> [--target production]  Replace the Redis volume from a verified set"
    Write-Host "  rehearse-restore yes [set-directory|file.dump]  Restore a verified set into a throwaway TEST database"
    Write-Host "  prune-backups [--target production] [--offhost <mount>]  Delete verified sets older than 7 days, keep the newest"
    Write-Host "  backup-age-check [--target production] [--offhost <mount>] [--max-age-hours N]"
    Write-Host "                 Exit non-zero when the newest complete verified set is missing or older than the 24h RPO"
    Write-Host "  A recovery set is a bidb-<stamp>/ directory with a manifest.json and a COMPLETE marker; restore, prune"
    Write-Host "  and the age check only consume verified sets. The development default publishes into ./backups/."
    Write-Host "  --target production requires --offhost or MKOBI_BACKUP_OFFHOST_ROOT and never falls back to a local path."
    Write-Host "  Without --target the backup family uses the development stack (root .env + override)."
    Write-Host "  --target production uses the production compose set and docker/.env.production, and does not"
    Write-Host "  require the development-only DATABASE__ADMIN_PASSWORD."
    Write-Host ""
    Write-Host "Host-native:" -ForegroundColor Yellow
    Write-Host "  uv-sync        Sync the host Python venv from the lockfile"
    Write-Host "  fe-install     Deterministic frontend install (npm ci)"
    Write-Host "  fe-build       Production frontend build (TypeScript + Vite); runs inside 'check'"
    Write-Host "  open           Open the Vite dev URL in the default browser"
    Write-Host ""
    Write-Host "Diagnostics and cleanup:" -ForegroundColor Yellow
    Write-Host "  config         Print resolved dev config"
    Write-Host "  config-test    Print resolved test config"
    Write-Host "  doctor         Print Docker/Compose/PS versions and service lists"
    Write-Host "  clean          Remove dev + test + acceptance containers and networks, keep volumes"
    Write-Host "                 (including the external acceptance staging volume)"
    Write-Host "  fullclean      Same, plus remove this checkout's volumes and the label-guarded"
    Write-Host "                 external acceptance staging volume (prompts first)"
    Write-Host "                 --worktree-only requires a linked Git worktree"
    Write-Host "                 A linked worktree is cleaned only with integration proof: recorded evidence,"
    Write-Host "                 ancestry of feat/react, or containment in the fetched remote default branch"
    Write-Host "                 (resolved from refs/remotes/origin/HEAD); --allow-unmerged overrides for abandonment"
    Write-Host "                 --yes / -y / -Force  non-interactive (for manager hooks)"
    Write-Host "                 --check stops after the guard (no Docker teardown)"
    Write-Host "                 Cleanup is env-independent: .env.example and fixed non-secret placeholders"
    Write-Host "                 render the model; broken .env/acceptance.env files are ignored and unchanged."
    Write-Host "                 Ownership is checked for the dev, test and acceptance projects before mutation."
    Write-Host "                 Exit: 0 all projects succeeded, 1 any project failed (named), 2 unknown argument."
    Write-Host "  help           Print this target list"
}

# ---------------------------------------------------------------------------
# Worktree provisioning
# ---------------------------------------------------------------------------
#
# `init` and `stack-info` are the manager-independent interface. They never
# require Docker: provisioning writes an ignored checkout-local `.env` and
# installs locked host dependencies. Docker is only inspected to prove port or
# resource ownership, and only in the isolated (worktree) case.

function Get-EnvLineKey {
    param([string] $Line)
    $trimmed = $Line.Trim()
    if (-not $trimmed -or $trimmed.StartsWith('#')) { return $null }
    $eq = $trimmed.IndexOf('=')
    if ($eq -lt 1) { return $null }
    return $trimmed.Substring(0, $eq).Trim()
}

function Read-EnvPairs {
    # Parse KEY=VALUE lines the way Compose reads them for presence. Values are
    # returned for callers that need to preserve them; no caller prints them.
    param([string] $Path)
    $values = [ordered]@{}
    if (-not (Test-Path -LiteralPath $Path)) { return , $values }
    foreach ($line in [System.IO.File]::ReadAllLines($Path)) {
        $trimmed = $line.Trim()
        if (-not $trimmed -or $trimmed.StartsWith('#')) { continue }
        $eq = $trimmed.IndexOf('=')
        if ($eq -lt 1) { continue }
        $value = $trimmed.Substring($eq + 1).Trim()
        if ($value.Length -ge 2) {
            $first = $value[0]
            if (($first -eq "'" -or $first -eq '"') -and $value[$value.Length - 1] -eq $first) {
                $value = $value.Substring(1, $value.Length - 2)
            }
        }
        $values[$trimmed.Substring(0, $eq).Trim()] = $value
    }
    return , $values
}

function Write-EnvText {
    # Write through a sibling temp file so a failed run never truncates the
    # user's .env. The destination keeps its existing file, only its content is
    # replaced.
    param([string] $Path, [string] $Text)
    $directory = Split-Path -Parent $Path
    if ($directory -and -not (Test-Path -LiteralPath $directory)) {
        New-Item -ItemType Directory -Path $directory | Out-Null
    }
    $temp = "$Path.tmp-$PID"
    try {
        [System.IO.File]::WriteAllText($temp, $Text, [System.Text.UTF8Encoding]::new($false))
        if (Test-Path -LiteralPath $Path) {
            [System.IO.File]::Replace($temp, $Path, [NullString]::Value)
        }
        else {
            [System.IO.File]::Move($temp, $Path)
        }
    }
    finally {
        [System.IO.File]::Delete($temp)
    }
}

function Invoke-WithProvisionLock {
    param([string] $Name, [scriptblock] $Action)

    $ErrorActionPreference = 'Stop'
    $directory = Join-Path $CheckoutRoot '.ai/tmp/init'
    $null = [System.IO.Directory]::CreateDirectory($directory)
    $lockPath = Join-Path $directory "$Name.lock"
    $deadline = [DateTimeOffset]::UtcNow.AddMinutes(10)
    $handle = $null
    while ($null -eq $handle) {
        try {
            $handle = [System.IO.File]::Open($lockPath, 'OpenOrCreate', 'ReadWrite', 'None')
        }
        catch [System.IO.IOException] {
            $errorCode = $_.Exception.HResult -band 0xffff
            if ($errorCode -notin @(11, 32, 33) -or [DateTimeOffset]::UtcNow -ge $deadline) { throw }
            Start-Sleep -Milliseconds 200
        }
    }
    try {
        & $Action
    }
    finally {
        $handle.Dispose()
    }
}

function New-LocalSecret {
    param([int] $ByteCount = 32)
    $bytes = [System.Security.Cryptography.RandomNumberGenerator]::GetBytes($ByteCount)
    return [Convert]::ToHexString($bytes).ToLowerInvariant()
}

function Get-EnvProvisioningDefaults {
    # Approved local development values. Secrets are generated per checkout;
    # the admin address is the only fixed default and is not a credential. It
    # must be a valid email address because the administrator signs in with it
    # through the same address predicate the login request model applies.
    $defaults = [ordered]@{
        'DATABASE__PASSWORD'       = { New-LocalSecret -ByteCount 24 }
        'MKOBI_APP_PASSWORD'       = { New-LocalSecret -ByteCount 24 }
        'JWT__SECRET_KEY'          = { New-LocalSecret -ByteCount 32 }
        'ADMIN_USERNAME'           = { 'admin@example.com' }
        'ADMIN_PASSWORD'           = { New-LocalSecret -ByteCount 24 }
        'DATABASE__ADMIN_PASSWORD' = { New-LocalSecret -ByteCount 24 }
    }
    if ($Stack.Isolated) {
        $defaults['APP_HOST_PORT'] = { [string]$Stack.Ports['App'] }
        $defaults['DEV_DB_HOST_PORT'] = { [string]$Stack.Ports['DevDb'] }
        $defaults['FRONTEND_HOST_PORT'] = { [string]$Stack.Ports['Frontend'] }
    }
    return , $defaults
}

function Initialize-EnvFile {
    param([string] $Path = $EnvFile)
    Invoke-WithProvisionLock -Name 'env' -Action { Initialize-EnvFileLocked -Path $Path }
}

function Initialize-EnvFileLocked {
    # Provision `.env` without ever rewriting a value the developer already
    # wrote. A missing file is created from the tracked template with the six
    # required keys generated; an existing file only receives absent keys.
    param([string] $Path = $EnvFile)

    $template = Join-Path $CheckoutRoot '.env.example'
    $defaults = Get-EnvProvisioningDefaults
    $added = [System.Collections.Generic.List[string]]::new()

    if (-not (Test-Path -LiteralPath $Path)) {
        if (-not (Test-Path -LiteralPath $template)) {
            Write-Host "Provisioning failed: $template does not exist; cannot create .env." -ForegroundColor Red
            return $false
        }
        $text = [System.IO.File]::ReadAllText($template)
        $newline = if ($text.Contains("`r`n")) { "`r`n" } else { "`n" }
        $seen = @{}
        $output = [System.Collections.Generic.List[string]]::new()
        foreach ($line in ($text -split "`r?`n")) {
            $key = Get-EnvLineKey -Line $line
            if ($key -and $defaults.Contains($key)) {
                $output.Add("$key=$(& $defaults[$key])")
                $seen[$key] = $true
            }
            else {
                $output.Add($line)
            }
        }
        foreach ($key in $defaults.Keys) {
            if (-not $seen.ContainsKey($key)) {
                $output.Add("$key=$(& $defaults[$key])")
                $added.Add($key)
            }
        }
        Write-EnvText -Path $Path -Text (($output -join $newline).TrimEnd() + $newline)
        $generated = @($defaults.Keys)
        Write-Host "Provisioned $Path from the tracked template (generated: $($generated -join ', '))." -ForegroundColor Green
        return $true
    }

    $text = [System.IO.File]::ReadAllText($Path)
    $newline = if ($text.Contains("`r`n")) { "`r`n" } else { "`n" }
    $values = Read-EnvPairs -Path $Path
    $append = [System.Collections.Generic.List[string]]::new()
    foreach ($key in $defaults.Keys) {
        if (-not $values.Contains($key)) {
            $append.Add("$key=$(& $defaults[$key])")
            $added.Add($key)
        }
    }
    if ($append.Count -gt 0) {
        if ($text.Length -gt 0 -and -not $text.EndsWith($newline)) { $text += $newline }
        $text += (($append -join $newline) + $newline)
        Write-EnvText -Path $Path -Text $text
        Write-Host "Provisioned missing .env key(s): $($added -join ', ') (existing values preserved)." -ForegroundColor Green
    }
    else {
        Write-Host "Existing $Path already contains every provisioned key; values preserved." -ForegroundColor DarkGray
    }
    return $true
}

function Get-EnvStatus {
    # Presence-only report. Never includes a value.
    $values = Read-EnvPairs -Path $EnvFile
    $missing = [System.Collections.Generic.List[string]]::new()
    $empty = [System.Collections.Generic.List[string]]::new()
    $placeholders = [System.Collections.Generic.List[string]]::new()
    foreach ($key in $RequiredDevEnv) {
        if (-not $values.Contains($key)) {
            $missing.Add($key)
            continue
        }
        $value = [string]$values[$key]
        if ([string]::IsNullOrWhiteSpace($value)) {
            $empty.Add($key)
            continue
        }
        if ($value.StartsWith($PlaceholderEnvPrefix, [System.StringComparison]::OrdinalIgnoreCase)) {
            $placeholders.Add($key)
        }
    }
    return [ordered]@{
        path         = $EnvFile
        exists       = (Test-Path -LiteralPath $EnvFile)
        ready        = ($missing.Count -eq 0 -and $empty.Count -eq 0)
        missing      = @($missing)
        empty        = @($empty)
        placeholders = @($placeholders)
    }
}

function Get-EffectivePorts {
    # The identity carries isolated ports; a normal checkout reports the
    # documented defaults unless `.env` explicitly overrides one. The mapping
    # mirrors docker-compose.override.yml and docker-compose.test.yml.
    $ports = [ordered]@{
        App       = [int]$Stack.Ports['App']
        DevDb     = [int]$Stack.Ports['DevDb']
        Frontend  = [int]$Stack.Ports['Frontend']
        TestDb    = [int]$Stack.Ports['TestDb']
        TestRedis = [int]$Stack.Ports['TestRedis']
        TestApp   = [int]$Stack.Ports['TestApp']
    }
    if (-not $Stack.Isolated) {
        $values = Read-EnvPairs -Path $EnvFile
        $keys = [ordered]@{
            App       = 'APP_HOST_PORT'
            DevDb     = 'DEV_DB_HOST_PORT'
            Frontend  = 'FRONTEND_HOST_PORT'
            TestDb    = 'TEST_DB_HOST_PORT'
            TestRedis = 'TEST_REDIS_HOST_PORT'
            TestApp   = 'TEST_APP_HOST_PORT'
        }
        foreach ($name in $keys.Keys) {
            $envKey = $keys[$name]
            if ($values.Contains($envKey)) {
                $parsed = 0
                if ([int]::TryParse([string]$values[$envKey], [ref]$parsed) -and $parsed -gt 0 -and $parsed -le 65535) {
                    $ports[$name] = $parsed
                }
            }
        }
    }
    return , $ports
}

function Assert-HostPythonDeps {
    Invoke-WithProvisionLock -Name 'host-python' -Action { Install-HostPythonDeps }
}

function Install-HostPythonDeps {
    # Install the locked host environment when it is absent or the lockfile
    # changed. The stamp lives in the ignored .ai/tmp tree, not in the checkout.
    $venv = Join-Path $CheckoutRoot '.venv'
    $lock = Join-Path $CheckoutRoot 'uv.lock'
    $stampDirectory = Join-Path $CheckoutRoot '.ai/tmp/init'
    $stamp = Join-Path $stampDirectory 'host-python.stamp'
    $lockHash = if (Test-Path -LiteralPath $lock) {
        (Get-FileHash -LiteralPath $lock -Algorithm SHA256).Hash
    }
    else {
        'missing-lock'
    }
    if ((Test-Path -LiteralPath $venv) -and (Test-Path -LiteralPath $stamp) -and
        ((Get-Content -LiteralPath $stamp -Raw).Trim() -eq $lockHash)) {
        return $true
    }
    New-Item -ItemType Directory -Path $stampDirectory -Force | Out-Null
    Write-Host "Installing locked Python dependencies (uv sync --frozen)..." -ForegroundColor Yellow
    $code = 1
    Push-Location -LiteralPath $CheckoutRoot
    try {
        & uv sync --frozen
        $code = $LASTEXITCODE
    }
    catch {
        Write-Host "uv is unavailable: $($_.Exception.Message)" -ForegroundColor Red
        $code = 1
    }
    finally {
        Pop-Location
    }
    if ($code -ne 0) {
        Write-Host "Python dependency install failed (exit $code)." -ForegroundColor Red
        $global:LASTEXITCODE = $code
        return $false
    }
    [System.IO.File]::WriteAllText($stamp, $lockHash, [System.Text.UTF8Encoding]::new($false))
    $global:LASTEXITCODE = 0
    return $true
}

function Assert-FrontendDeps {
    Invoke-WithProvisionLock -Name 'frontend' -Action { Install-FrontendDeps }
}

function Install-FrontendDeps {
    $frontend = Join-Path $CheckoutRoot 'frontend'
    $lock = Join-Path $frontend 'package-lock.json'
    $modules = Join-Path $frontend 'node_modules'
    $stampDirectory = Join-Path $CheckoutRoot '.ai/tmp/init'
    $stamp = Join-Path $stampDirectory 'frontend.stamp'
    $lockHash = if (Test-Path -LiteralPath $lock) {
        (Get-FileHash -LiteralPath $lock -Algorithm SHA256).Hash
    }
    else {
        'missing-lock'
    }
    if ((Test-Path -LiteralPath $modules) -and (Test-Path -LiteralPath $stamp) -and
        ((Get-Content -LiteralPath $stamp -Raw).Trim() -eq $lockHash)) {
        return $true
    }
    New-Item -ItemType Directory -Path $stampDirectory -Force | Out-Null
    Write-Host "Installing locked frontend dependencies (npm ci)..." -ForegroundColor Yellow
    $code = 1
    try {
        & npm --prefix $frontend ci
        $code = $LASTEXITCODE
    }
    catch {
        Write-Host "npm is unavailable: $($_.Exception.Message)" -ForegroundColor Red
        $code = 1
    }
    if ($code -ne 0) {
        Write-Host "Frontend dependency install failed (exit $code)." -ForegroundColor Red
        $global:LASTEXITCODE = $code
        return $false
    }
    [System.IO.File]::WriteAllText($stamp, $lockHash, [System.Text.UTF8Encoding]::new($false))
    $global:LASTEXITCODE = 0
    return $true
}

function Test-TcpPortInUse {
    param([int] $Port)
    $client = [System.Net.Sockets.TcpClient]::new()
    try {
        $task = $client.ConnectAsync('127.0.0.1', $Port)
        if ($task.Wait(250) -and $client.Connected) { return $true }
    }
    catch {
        # A refused connection is the normal "free" outcome.
    }
    finally {
        $client.Dispose()
    }
    return $false
}

function Get-PortOwningProject {
    # Return the Compose project publishing `$Port`, or $null when the owner is
    # unknown (no Docker listener, Docker unavailable, or a non-Compose process).
    param([int] $Port)
    try {
        $rows = @(& docker ps --format '{{.Ports}}\t{{.Label "com.docker.compose.project"}}' 2>$null)
    }
    catch {
        return $null
    }
    if ($LASTEXITCODE -ne 0) { return $null }
    foreach ($line in $rows) {
        $publishedPorts, $project = [string]$line -split "`t", 2
        if ($publishedPorts -match ":$Port->" -and $project) {
            return $project
        }
    }
    return $null
}

function Assert-PortAllocation {
    # Isolated checkouts only. A port is acceptable when it is free or already
    # published by this identity; a sibling's listener is never touched.
    param([string[]] $OwnedProjects = @($DevProject, $TestProject))
    if (-not $Stack.Isolated) { return $true }
    $entries = @(
        [ordered]@{ Name = 'dev app';        Port = [int]$Stack.Ports['App'];       Project = $DevProject }
        [ordered]@{ Name = 'dev database';   Port = [int]$Stack.Ports['DevDb'];     Project = $DevProject }
        [ordered]@{ Name = 'dev frontend';   Port = [int]$Stack.Ports['Frontend'];  Project = $DevProject }
        [ordered]@{ Name = 'test database';  Port = [int]$Stack.Ports['TestDb'];    Project = $TestProject }
        [ordered]@{ Name = 'test redis';     Port = [int]$Stack.Ports['TestRedis']; Project = $TestProject }
        [ordered]@{ Name = 'test app';       Port = [int]$Stack.Ports['TestApp'];   Project = $TestProject }
    )
    foreach ($entry in $entries) {
        if (-not (Test-TcpPortInUse -Port $entry.Port)) { continue }
        $owner = Get-PortOwningProject -Port $entry.Port
        if ($owner -and ($OwnedProjects -contains $owner)) { continue }
        $ownerText = if ($owner) { "Compose project '$owner'" } else { 'an unknown process' }
        Write-Host "Port $($entry.Port) for the $($entry.Name) is already in use by $ownerText." -ForegroundColor Red
        Write-Host "This checkout owns the projects $($OwnedProjects -join ', '). Stop the other listener or set MKOBI_STACK_PORT_BASE to a free base (20000-65030)." -ForegroundColor Red
        return $false
    }
    return $true
}

function ConvertTo-ComparablePath {
    param([string] $Path)
    return ([System.IO.Path]::GetFullPath($Path).TrimEnd([char[]]@('\', '/'))).ToLowerInvariant()
}

function Assert-ProjectOwnership {
    # A project is ours only when every existing container for it was created
    # from this canonical checkout. No containers means nothing to collide with;
    # isolated project names are already unique to this checkout.
    # Measured limitation (Compose v5.6.1): networks and volumes carry no
    # `com.docker.compose.project.working_dir` label, so a collision is
    # attributed through containers only. Resource-only collisions are therefore
    # not detected universally; the acceptance staging volume adds its own
    # `com.mkobi.acceptance.worktree` label check before removal.
    param([string] $Project)
    try {
        $ids = @(& docker ps -aq --filter "label=com.docker.compose.project=$Project" 2>$null |
            Where-Object { $_ })
    }
    catch {
        Write-Host "Cannot verify ownership of project '$Project': Docker is unavailable." -ForegroundColor Red
        return $false
    }
    if ($LASTEXITCODE -ne 0) {
        Write-Host "Cannot verify ownership of project '$Project': docker ps failed (exit $LASTEXITCODE)." -ForegroundColor Red
        return $false
    }
    if ($ids.Count -eq 0) { return $true }

    try {
        $workingDirectories = @(& docker inspect --format '{{index .Config.Labels "com.docker.compose.project.working_dir"}}' @ids 2>$null)
    }
    catch {
        Write-Host "Cannot read ownership metadata for project '$Project'." -ForegroundColor Red
        return $false
    }
    if ($LASTEXITCODE -ne 0) {
        Write-Host "Cannot read ownership metadata for project '$Project' (exit $LASTEXITCODE)." -ForegroundColor Red
        return $false
    }

    # Compose records the project directory, which is the directory of the first
    # compose file (`<checkout>/docker`) on this layout. Accept the checkout root
    # as well, so the guard is correct regardless of whether Compose reports the
    # launch directory or the compose-file directory, while still refusing a
    # sibling checkout's path.
    $expectedRoots = @(
        (ConvertTo-ComparablePath -Path $CheckoutRoot),
        (ConvertTo-ComparablePath -Path (Join-Path $CheckoutRoot 'docker'))
    )
    foreach ($directory in $workingDirectories) {
        if (-not $directory -or $directory -eq '<no value>') {
            Write-Host "Refusing to touch project '$Project': it has no ownership metadata." -ForegroundColor Red
            return $false
        }
        $normalized = ConvertTo-ComparablePath -Path ([string]$directory)
        if ($expectedRoots -notcontains $normalized) {
            Write-Host "Refusing to touch project '$Project': it is not owned by this checkout." -ForegroundColor Red
            Write-Host "  this checkout: $CheckoutRoot" -ForegroundColor Red
            Write-Host "  stack owner:   $directory" -ForegroundColor Red
            return $false
        }
    }
    return $true
}

function Assert-StackOwnership {
    param([string[]] $Projects)
    foreach ($project in $Projects) {
        if (-not (Assert-ProjectOwnership -Project $project)) { return $false }
    }
    return $true
}

function Get-GitReport {
    # Reporting only; identity never depends on Git being installed.
    $record = [ordered]@{ branch = $null; head = $null }
    try {
        $branch = @(& git -C $CheckoutRoot branch --show-current 2>$null)
        if ($LASTEXITCODE -eq 0 -and $branch.Count -gt 0) {
            $record.branch = ([string]$branch[0]).Trim()
        }
        $head = @(& git -C $CheckoutRoot rev-parse --short HEAD 2>$null)
        if ($LASTEXITCODE -eq 0 -and $head.Count -gt 0) {
            $record.head = ([string]$head[0]).Trim()
        }
    }
    catch {
        # Git absent: the two fields stay null.
    }
    return $record
}

function Invoke-Init {
    # Idempotent provisioning entry point for manager hooks.
    param([string[]] $Argv, [switch] $AttachBranch)
    $known = @('--env-only', '--skip-deps', '--skip-ports')
    foreach ($argument in $Argv) {
        if ($argument -and -not ($known -contains $argument)) {
            Write-Host "Unknown init argument: $argument" -ForegroundColor Red
            Write-Host "Usage: .\Makefile.ps1 init [--env-only | --skip-deps] [--skip-ports]" -ForegroundColor Red
            $global:LASTEXITCODE = 2
            return
        }
    }
    $envOnly = $Argv -contains '--env-only'
    $skipDeps = $envOnly -or ($Argv -contains '--skip-deps')
    $skipPorts = $envOnly -or ($Argv -contains '--skip-ports')

    if ($AttachBranch) {
        if (-not $Stack.LinkedWorktree) {
            Write-Host 'worktree-init requires a linked Git worktree.' -ForegroundColor Red
            $global:LASTEXITCODE = 1
            return
        }
        Invoke-WithProvisionLock -Name 'branch' -Action {
            $branch = & git -C $CheckoutRoot branch --show-current
            if ($LASTEXITCODE -ne 0) { throw 'Could not identify the current worktree branch.' }
            if (-not $branch) {
                & git -C $CheckoutRoot switch -c "worktree/$DevProject"
                if ($LASTEXITCODE -ne 0) { throw 'Could not attach a branch to the worktree.' }
            }
        }
    }

    Write-Host "Checkout: $CheckoutRoot" -ForegroundColor Cyan
    $mode = if ($Stack.Isolated) { 'isolated worktree' } else { 'normal checkout (legacy project names)' }
    Write-Host "Stack mode: $mode"
    Write-Host "Projects: $DevProject / $TestProject"
    if ($Stack.Isolated) {
        Write-Host "Ports: app $($Stack.Ports['App']), db $($Stack.Ports['DevDb']), frontend $($Stack.Ports['Frontend']), test-db $($Stack.Ports['TestDb']), test-redis $($Stack.Ports['TestRedis']), test-app $($Stack.Ports['TestApp'])"
    }

    if (-not (Initialize-EnvFile -Path $EnvFile)) {
        $global:LASTEXITCODE = 1
        return
    }

    # The guard's named verdict is the readiness gate: a failed run must never
    # print ready, even after some keys were generated.
    if (-not (Assert-DevEnv -EnvFile $EnvFile)) {
        Write-Host "Provisioning is incomplete: the development .env is not usable (see above)." -ForegroundColor Red
        $global:LASTEXITCODE = 1
        return
    }

    if (-not $skipDeps) {
        if (-not (Assert-HostPythonDeps)) {
            Write-Host "Provisioning is incomplete: host Python dependencies are not installed." -ForegroundColor Red
            $global:LASTEXITCODE = 1
            return
        }
        if (-not (Assert-FrontendDeps)) {
            Write-Host "Provisioning is incomplete: frontend dependencies are not installed." -ForegroundColor Red
            $global:LASTEXITCODE = 1
            return
        }
    }

    if (-not $skipPorts) {
        if (-not (Assert-PortAllocation)) {
            Write-Host "Provisioning is incomplete: the derived port range is not available." -ForegroundColor Red
            $global:LASTEXITCODE = 1
            return
        }
    }

    if ($skipDeps -or $skipPorts) {
        Write-Host "Requested provisioning checks passed: $CheckoutRoot" -ForegroundColor Green
    }
    else {
        Write-Host "Ready: $CheckoutRoot" -ForegroundColor Green
    }
    $global:LASTEXITCODE = 0
}

function Invoke-StackInfo {
    # Machine-readable identity and readiness record for manager hooks.
    param([string[]] $Argv)
    $json = $Argv -contains '--json'
    foreach ($argument in $Argv) {
        if ($argument -and $argument -ne '--json') {
            Write-Host "Unknown stack-info argument: $argument" -ForegroundColor Red
            $global:LASTEXITCODE = 2
            return
        }
    }
    $git = Get-GitReport
    $ports = Get-EffectivePorts
    $record = [ordered]@{
        checkout_root  = $CheckoutRoot
        isolated       = [bool]$Stack.Isolated
        linked_worktree = [bool]$Stack.LinkedWorktree
        nested_checkout = [bool]$Stack.NestedCheckout
        namespace      = $Stack.Namespace
        branch         = $git.branch
        head           = $git.head
        dev_project    = $DevProject
        test_project   = $TestProject
        image_tag      = $Stack.ImageTag
        acceptance_project   = $AcceptanceProject
        acceptance_image_tag = $AcceptanceTag
        acceptance_edge      = [ordered]@{
            subnet      = "172.31.$([int]($Stack.Seed % 250)).0/24"
            nginx_address = "172.31.$([int]($Stack.Seed % 250)).10"
        }
        ports          = [ordered]@{
            app        = [int]$ports['App']
            dev_db     = [int]$ports['DevDb']
            frontend   = [int]$ports['Frontend']
            test_db    = [int]$ports['TestDb']
            test_redis = [int]$ports['TestRedis']
            test_app   = [int]$ports['TestApp']
        }
        env            = Get-EnvStatus
        dependencies   = [ordered]@{
            python   = (Test-Path -LiteralPath (Join-Path $CheckoutRoot '.venv'))
            frontend = (Test-Path -LiteralPath (Join-Path $CheckoutRoot 'frontend/node_modules'))
        }
    }
    if ($json) {
        Write-Output ($record | ConvertTo-Json -Depth 6 -Compress)
    }
    else {
        Write-Host "Checkout:    $($record.checkout_root)"
        Write-Host "Mode:        $(if ($record.isolated) { 'isolated worktree' } else { 'normal checkout' })"
        Write-Host "Namespace:   $(if ($record.namespace) { $record.namespace } else { '(none)' })"
        Write-Host "Branch/HEAD: $(if ($record.branch) { $record.branch } else { '?' }) / $(if ($record.head) { $record.head } else { '?' })"
        Write-Host "Projects:    $($record.dev_project) / $($record.test_project)"
        Write-Host "Image tag:   $($record.image_tag)"
        Write-Host "Acceptance:  $($record.acceptance_project) / $($record.acceptance_image_tag) / edge $($record.acceptance_edge.subnet) nginx $($record.acceptance_edge.nginx_address)"
        Write-Host "Ports:       app $($record.ports.app), db $($record.ports.dev_db), frontend $($record.ports.frontend), test-db $($record.ports.test_db), test-redis $($record.ports.test_redis), test-app $($record.ports.test_app)"
        Write-Host "Env:         $(if ($record.env.exists) { $record.env.path } else { 'missing: ' + $record.env.path })"
        Write-Host "Env ready:   $($record.env.ready)"
        if ($record.env.missing.Count) { Write-Host "  missing:    $($record.env.missing -join ', ')" }
        if ($record.env.empty.Count) { Write-Host "  empty:      $($record.env.empty -join ', ')" }
        if ($record.env.placeholders.Count) { Write-Host "  placeholder: $($record.env.placeholders -join ', ')" }
        Write-Host "Deps:        python=$($record.dependencies.python), frontend=$($record.dependencies.frontend)"
    }
    $global:LASTEXITCODE = 0
}

# ---------------------------------------------------------------------------
# Stack lifecycle (dev)
# ---------------------------------------------------------------------------

function Test-ComposeWatchProcessCommandLine {
    # Stateless identity check for a project-scoped Compose Watch client. A
    # watch session is two host processes: the docker.exe CLI wrapper and its
    # docker-compose.exe child. Both carry the exact derived `-p <project>`
    # token and the `watch` action, so matching by those tokens finds and stops
    # both without a registry, PID file, lease or state store.
    param([string] $CommandLine, [string] $Project)
    if ([string]::IsNullOrWhiteSpace($CommandLine) -or [string]::IsNullOrWhiteSpace($Project)) { return $false }
    $projectPattern = '(?:^|\s)(?:-p|--project-name)(?:\s+|=)["'']?' + [regex]::Escape($Project) + '["'']?(?=\s|$)'
    $composePattern = '(?:^|\s)compose(?=\s|$)'
    $watchPattern = '(?:^|\s)watch(?=\s|$)'
    return ($CommandLine -match $composePattern) -and
        ($CommandLine -match $projectPattern) -and
        ($CommandLine -match $watchPattern)
}

function Get-DevComposeWatchProcesses {
    # Read-only host-process lookup scoped by the derived Compose project. It
    # returns both process names a watch session creates and degrades to no
    # matches on a host without Win32_Process, never treating a failed query
    # as a reason to stop anything else.
    param([string] $Project)
    if ([string]::IsNullOrWhiteSpace($Project)) { return @() }
    try {
        $processes = @(Get-CimInstance -ClassName Win32_Process -Filter "Name = 'docker.exe' OR Name = 'docker-compose.exe'" -ErrorAction Stop)
    }
    catch {
        return @()
    }
    $found = @()
    foreach ($process in $processes) {
        if (Test-ComposeWatchProcessCommandLine -CommandLine ([string]$process.CommandLine) -Project $Project) {
            $found += $process
        }
    }
    return $found
}

function Stop-DevComposeWatch {
    # Stop every matching watch process for the project (wrapper and child),
    # tolerating zero matches so cleanup and `up` are idempotent. Returns the
    # number of matched processes stopped and whether any matching process
    # remained, so a failed stop fails its calling path instead of reporting
    # silent success.
    param([string] $Project)
    $matches = @(Get-DevComposeWatchProcesses -Project $Project)
    $stopped = $matches.Count
    if ($matches.Count -eq 0) {
        return [ordered]@{ Stopped = 0; Failed = $false }
    }
    foreach ($process in $matches) {
        Stop-Process -Id ([int]$process.ProcessId) -Force -ErrorAction SilentlyContinue
    }
    $deadline = (Get-Date).AddSeconds(5)
    while ((Get-Date) -lt $deadline) {
        $remaining = @(Get-DevComposeWatchProcesses -Project $Project)
        if ($remaining.Count -eq 0) { break }
        foreach ($process in $remaining) {
            Stop-Process -Id ([int]$process.ProcessId) -Force -ErrorAction SilentlyContinue
        }
        Start-Sleep -Milliseconds 100
    }
    $remaining = @(Get-DevComposeWatchProcesses -Project $Project)
    if ($remaining.Count -gt 0) {
        Write-Host "Could not stop the Compose Watch client for project '$Project' ($($remaining.Count) process(es) still running)." -ForegroundColor Red
        return [ordered]@{ Stopped = $stopped; Failed = $true }
    }
    return [ordered]@{ Stopped = $stopped; Failed = $false }
}

function Start-DevComposeWatch {
    # Start one hidden detached native Compose Watch client against the
    # already-healthy stack (`watch --no-up frontend`). Compose v5.8.1 has no
    # watch detach flag, so the native client is launched as a host OS process;
    # it holds no container or daemon resource and is stopped by the helpers
    # above. No shell is used, so checkout paths with spaces stay exact.
    param([string[]] $Compose)
    if (-not $Compose -or $Compose.Count -eq 0) { return $false }
    $arguments = @('compose') + @($Compose) + @('watch', '--no-up', 'frontend')
    $quoted = @()
    foreach ($argument in $arguments) {
        $text = [string]$argument
        if ($text -match '[\s"]') { $quoted += '"' + ($text -replace '"', '\"') + '"' }
        else { $quoted += $text }
    }
    try {
        $process = Start-Process -FilePath 'docker' -ArgumentList ($quoted -join ' ') -WorkingDirectory $CheckoutRoot -WindowStyle Hidden -PassThru -ErrorAction Stop
    }
    catch {
        Write-Host "Could not start the Compose Watch client: $($_.Exception.Message)" -ForegroundColor Red
        return $false
    }
    if ($null -eq $process) {
        Write-Host 'Could not start the Compose Watch client.' -ForegroundColor Red
        return $false
    }
    return $true
}

function Invoke-Up {
    # Provision this stack's Redis secret before any container is created; the
    # Redis service reads its ``requirepass`` config at startup and the app and
    # worker read the raw password through REDIS__PASSWORD_FILE.
    Initialize-RedisSecrets -Target 'dev'
    # ``rm -sf migrate`` interpolates the same .env. If the environment is not
    # usable, this fails here, before the stack is touched; report the real
    # compose error and never the health-timeout message.
    $rmOutput = docker compose @DevCompose rm -sf migrate 2>&1
    $rmExit = $LASTEXITCODE
    if ($rmExit -ne 0) {
        $rmOutput | ForEach-Object { Write-Host $_ }
        Write-Host "Docker Compose failed before the stack was started (exit $rmExit). Nothing was reported as a health timeout because no container ran." -ForegroundColor Red
        $global:LASTEXITCODE = $rmExit
        return
    }

    $upOutput = docker compose @DevCompose up -d --wait --wait-timeout $UpTimeout 2>&1
    $upExit = $LASTEXITCODE
    if ($upExit -eq 0) {
        $upOutput | ForEach-Object { Write-Host $_ }
        # After the stack is healthy, replace any stale project-scoped watch
        # client with one hidden detached native Compose Watch process. `up`
        # keeps its return contract: it does not attach to the watch stream.
        $stopResult = Stop-DevComposeWatch -Project $DevProject
        if ($stopResult.Failed) {
            $global:LASTEXITCODE = 1
            return
        }
        if (-not (Start-DevComposeWatch -Compose $DevCompose)) {
            $global:LASTEXITCODE = 1
            return
        }
        return
    }

    # A non-zero exit is one of three failures: an interpolation/setup error (the
    # stack never started), a startup crash (a service exits or restarts), or a
    # genuine health timeout (the stack started and did not become healthy within
    # $UpTimeout). Only the last is a slow start.
    $outputText = ($upOutput | Out-String)
    $isInterpolation = $outputText -match 'interpolating|lacks a value|missing a value|is required'
    $upOutput | ForEach-Object { Write-Host $_ }
    if ($isInterpolation) {
        Write-Host "Docker Compose failed to resolve the environment (exit $upExit). The stack was not started, so this is not a health timeout." -ForegroundColor Red
        Write-Host "Run '.\Makefile.ps1 up' again after fixing .env; 'config' prints the resolved configuration." -ForegroundColor Red
        $global:LASTEXITCODE = $upExit
        return
    }

    Write-Host "docker compose up failed (exit $upExit)."

    # Print the project container status, never `config` (it prints credentials)
    # or `logs` (a traceback can echo configuration values). `ps` prints
    # container metadata (name, image, command, service, state, ports), never the
    # service environment.
    $statusOutput = docker compose @DevCompose ps -a 2>&1
    $statusExit = $LASTEXITCODE
    $statusOutput | ForEach-Object { Write-Host $_ }
    $statusText = ($statusOutput | Out-String)

    if ($statusExit -ne 0) {
        Write-Host "Could not read container status (docker compose ps exited $statusExit); the Docker daemon may be unreachable." -ForegroundColor Red
        $global:LASTEXITCODE = $upExit
        return
    }

    # `Restarting` or a non-zero exit means a service crashed at startup, which a
    # longer wait cannot fix. `migrate` exits 0 by design, so `Exited (0)` is not
    # a crash, and a running-but-unhealthy container is not matched either: it
    # may still become healthy.
    if ($statusText -match 'Restarting' -or $statusText -match 'Exited \([1-9]') {
        Write-Host "A service crashed at startup (Restarting or a non-zero exit), not starting slowly." -ForegroundColor Red
        Write-Host "Raising --wait-timeout will not help. Read the cause with '.\Makefile.ps1 logs <service>' (e.g. migrate, app, rq-worker, db)." -ForegroundColor Red
        $global:LASTEXITCODE = $upExit
        return
    }

    Write-Host "The dev stack did not become healthy within $UpTimeout seconds (docker compose returned $upExit)." -ForegroundColor Red
    Write-Host "Docker Compose reported the failing service and reason above. Next steps:"
    Write-Host "  .\Makefile.ps1 ps            - container and health status"
    Write-Host "  .\Makefile.ps1 logs <service>  - logs for the failing service (db, app, redis, rq-worker, frontend)"
    Write-Host "  To allow a slow start, raise --wait-timeout above $UpTimeout in Makefile.ps1."
    $global:LASTEXITCODE = $upExit
}

function Invoke-Down {
    # `down` does not terminate a Compose Watch client; stop the project-scoped
    # client(s) first (including an abandoned one with no containers), then run
    # the existing env-independent teardown and keep its exit code. A failed
    # stop fails the command unless the teardown itself already failed.
    $stopResult = Stop-DevComposeWatch -Project $DevProject
    $result = Invoke-CleanupCompose -Compose $DevCleanupCompose -Arguments @('down', '--remove-orphans')
    $result.Output | ForEach-Object { Write-Host $_ }
    $exitCode = $result.ExitCode
    if ($exitCode -eq 0 -and $stopResult.Failed) { $exitCode = 1 }
    $global:LASTEXITCODE = $exitCode
}

function Invoke-Restart {
    # Restart the selected services in place, then replace the project-scoped
    # watch client so it reattaches to the restarted containers. A failed stop
    # aborts before restarting so two watchers never run, and a non-zero restart
    # keeps its existing failure semantics and starts no watcher.
    $stopResult = Stop-DevComposeWatch -Project $DevProject
    if ($stopResult.Failed) {
        $global:LASTEXITCODE = 1
        return
    }
    docker compose @DevCompose restart app rq-worker frontend
    $restartExit = $LASTEXITCODE
    if ($restartExit -eq 0) {
        if (-not (Start-DevComposeWatch -Compose $DevCompose)) {
            $global:LASTEXITCODE = 1
            return
        }
    }
    $global:LASTEXITCODE = $restartExit
}

function Invoke-Build {
    # `docker compose build` tags each locally-built service with the image
    # coordinate its compose file declares (mkobi/<service>:${IMAGE_TAG:-local}).
    # The build and the compose tag therefore produce the identical string, and
    # a rollback can select a previously built tag without any registry push.
    if (-not (Enable-DockerLifecycleBuildKitBuilder)) { $global:LASTEXITCODE = 1; return }
    docker compose @DevCompose build
}

function Invoke-Rebuild {
    if (-not (Enable-DockerLifecycleBuildKitBuilder)) { $global:LASTEXITCODE = 1; return }
    docker compose @DevCompose build --no-cache
    Invoke-Up
}

function Invoke-Ps {
    docker compose @DevCompose ps
}

function Invoke-Logs {
    docker compose @DevCompose logs -f --tail=200 @Rest
}

function Invoke-Shell {
    docker compose @DevCompose run --rm --no-deps app bash
}

function Invoke-Exec {
    docker compose @DevCompose exec app @Rest
}

function Invoke-DevWatch {
    Initialize-RedisSecrets -Target 'dev'
    # Attached dev-watch streams container logs and Compose watch events in one
    # foreground process; stop any detached background client first so two
    # watchers never run for the same project.
    $stopResult = Stop-DevComposeWatch -Project $DevProject
    if ($stopResult.Failed) {
        $global:LASTEXITCODE = 1
        return
    }
    docker compose @DevCompose up --remove-orphans --watch
}

# ---------------------------------------------------------------------------
# Stack lifecycle (test)
# ---------------------------------------------------------------------------

function Invoke-TestUp {
    Initialize-RedisSecrets -Target 'test'
    docker compose @TestCompose rm -sf test-migrate test-app
    docker compose @TestCompose up -d --wait --wait-timeout $UpTimeout test-db test-redis
}

function Invoke-TestDown {
    docker compose @TestCompose down --remove-orphans
}

function Invoke-TestReset {
    Initialize-RedisSecrets -Target 'test'
    docker compose @TestCompose down -v --remove-orphans
    docker compose @TestCompose up -d --wait --wait-timeout $UpTimeout test-db test-redis
}

function Invoke-TestLogs {
    docker compose @TestCompose logs -f --tail=200 test-db test-redis
}

function Invoke-TestPs {
    docker compose @TestCompose ps
}

# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

function Invoke-TestAppPytest {
    param([string[]] $PyArgs, [string[]] $EnvArgs = @())
    # The one-shot container owns this writable path, including any worker data files.
    docker compose @TestCompose run --rm --no-deps -e 'COVERAGE_FILE=/tmp/.coverage' @EnvArgs test-app pytest @PytestCacheArgs @PyArgs
}

function Invoke-TestFast {
    $testFiles = @(
        'tests/test_time_utils.py'
        'tests/test_validators.py'
        'tests/test_pydantic_models.py'
        'tests/test_graph_service.py'
        'tests/test_layout_service.py'
        'tests/test_api_layering.py'
        'tests/test_architecture_hygiene.py'
    )
    if (-not (Assert-HostPythonDeps)) {
        $global:LASTEXITCODE = 1
        return
    }
    Write-Host "Running host Python smoke tests without services or coverage: $($testFiles -join ', ')"
    Push-Location -LiteralPath $CheckoutRoot
    try {
        uv run --no-sync pytest -q --no-cov @testFiles
    }
    finally {
        Pop-Location
    }
}

# Canonical host entry point for the task-514 deterministic static-quality gate
# family: the pure-AST architecture/hygiene guards plus knip and jscpd compared
# with the single reviewed exception manifest. Task 516 owns this target; the
# bounded performance lane reuses 515's modules through `performance-gate`.
function Invoke-StaticQuality {
    if (-not (Assert-HostPythonDeps)) {
        $global:LASTEXITCODE = 1
        return
    }
    if (-not (Assert-FrontendDeps)) {
        $global:LASTEXITCODE = 1
        return
    }
    $failed = [System.Collections.Generic.List[string]]::new()
    Push-Location -LiteralPath $CheckoutRoot
    try {
        Write-Host 'static-quality: pure-AST architecture and hygiene guards'
        & uv run --no-sync pytest -q --no-cov tests/test_api_layering.py tests/test_architecture_hygiene.py
        if ($LASTEXITCODE -ne 0) { $failed.Add('pure-ast') }

        $scratch = Join-Path ([System.IO.Path]::GetTempPath()) ("mkobi-static-quality-" + [guid]::NewGuid().ToString('N'))
        New-Item -ItemType Directory -Path $scratch -Force | Out-Null
        try {
            $knipReport = Join-Path $scratch 'knip.json'
            $jscpdReportDir = Join-Path $scratch 'jscpd'
            $jscpdReport = Join-Path $jscpdReportDir 'jscpd-report.json'
            $frontendRoot = Join-Path $CheckoutRoot 'frontend'

            Write-Host 'static-quality: knip (files, dependencies, devDependencies blocking; exports/types advisory)'
            Push-Location -LiteralPath $frontendRoot
            try {
                & npm run --silent static:knip -- --reporter json --output-file "json=$knipReport" 2>$null | Out-Null
                $knipExit = $LASTEXITCODE
            }
            finally {
                Pop-Location
            }
            if (-not (Test-Path -LiteralPath $knipReport -PathType Leaf)) {
                Write-Host "static-quality: knip produced no JSON report (exit $knipExit)" -ForegroundColor Red
                $failed.Add('knip')
            }

            Write-Host 'static-quality: jscpd (20 lines / 100 tokens)'
            Push-Location -LiteralPath $frontendRoot
            try {
                & npm run --silent static:jscpd -- --reporters json --output $jscpdReportDir 2>$null | Out-Null
                $jscpdExit = $LASTEXITCODE
            }
            finally {
                Pop-Location
            }
            if (-not (Test-Path -LiteralPath $jscpdReport -PathType Leaf)) {
                Write-Host "static-quality: jscpd produced no JSON report (exit $jscpdExit)" -ForegroundColor Red
                $failed.Add('jscpd')
            }

            if (-not ($failed -contains 'knip') -and -not ($failed -contains 'jscpd')) {
                & uv run --no-sync python .ai/tools/static_quality_gate.py check `
                    --repo-root $CheckoutRoot `
                    --knip-report $knipReport `
                    --jscpd-report $jscpdReport
                if ($LASTEXITCODE -ne 0) { $failed.Add('manifest-comparison') }
            }
        }
        finally {
            Remove-Item -LiteralPath $scratch -Recurse -Force -ErrorAction SilentlyContinue
        }
    }
    finally {
        Pop-Location
    }
    if ($failed.Count -gt 0) {
        Write-Host "static-quality failed: $($failed -join ', ')" -ForegroundColor Red
        $global:LASTEXITCODE = 1
        return
    }
    Write-Host 'static-quality passed' -ForegroundColor Green
    $global:LASTEXITCODE = 0
}

# Resolve the bounded PR performance gate options. Pure parsing: callers supply
# explicit options or the hosting job's PERF_* environment. The canonical entry
# never invents a skip; a missing/invalid PR identity reaches 515's selector and
# fails closed there with a typed invalid_routing record.
function Resolve-PerformanceGateArguments {
    param([string[]] $Argv)
    $options = [ordered]@{
        BaseSha          = if ($env:PERF_BASE_SHA) { [string]$env:PERF_BASE_SHA } else { '' }
        CandidateSha     = if ($env:PERF_CANDIDATE_SHA) { [string]$env:PERF_CANDIDATE_SHA } else { '' }
        MergeSha         = if ($env:PERF_MERGE_SHA) { [string]$env:PERF_MERGE_SHA } elseif ($env:GITHUB_SHA) { [string]$env:GITHUB_SHA } else { '' }
        LaneRef          = if ($env:PERF_LANE_REF) { [string]$env:PERF_LANE_REF } elseif ($env:GITHUB_REF) { [string]$env:GITHUB_REF } else { '' }
        WorkflowSha      = if ($env:PERF_WORKFLOW_SHA) { [string]$env:PERF_WORKFLOW_SHA } elseif ($env:GITHUB_SHA) { [string]$env:GITHUB_SHA } else { '' }
        ChangedPathsFile = ''
        OutputDir        = if ($env:PERF_ARTIFACT_DIR) { [string]$env:PERF_ARTIFACT_DIR } else { '' }
        ScratchRoot      = if ($env:PERF_SCRATCH_ROOT) { [string]$env:PERF_SCRATCH_ROOT } else { '' }
        RunKey           = if ($env:QUALIFICATION_RUN_KEY) { [string]$env:QUALIFICATION_RUN_KEY } else { '' }
        InvocationToken  = if ($env:PERF_INVOCATION_TOKEN) { [string]$env:PERF_INVOCATION_TOKEN } elseif ($env:QUALIFICATION_INVOCATION_TOKEN) { [string]$env:QUALIFICATION_INVOCATION_TOKEN } else { '' }
        RunnerPolicy     = if ($env:PERF_RUNNER_POLICY) { [string]$env:PERF_RUNNER_POLICY } else { 'hosted' }
        RouteOnly        = $false
        Valid            = $true
        Error            = ''
    }
    $tokens = @(if ($null -ne $Argv) { $Argv } else { @() })
    $index = 0
    while ($index -lt $tokens.Count) {
        $token = [string]$tokens[$index]
        switch -Regex ($token) {
            '^(--route-only|-RouteOnly)$' { $options.RouteOnly = $true; $index++; continue }
            '^(--base-sha|-BaseSha)$' {
                if ($index + 1 -ge $tokens.Count) { $options.Valid = $false; $options.Error = '--base-sha needs a value'; return $options }
                $options.BaseSha = [string]$tokens[$index + 1]; $index += 2; continue
            }
            '^(--candidate-sha|-CandidateSha)$' {
                if ($index + 1 -ge $tokens.Count) { $options.Valid = $false; $options.Error = '--candidate-sha needs a value'; return $options }
                $options.CandidateSha = [string]$tokens[$index + 1]; $index += 2; continue
            }
            '^(--merge-sha|-MergeSha)$' {
                if ($index + 1 -ge $tokens.Count) { $options.Valid = $false; $options.Error = '--merge-sha needs a value'; return $options }
                $options.MergeSha = [string]$tokens[$index + 1]; $index += 2; continue
            }
            '^(--lane-ref|-LaneRef)$' {
                if ($index + 1 -ge $tokens.Count) { $options.Valid = $false; $options.Error = '--lane-ref needs a value'; return $options }
                $options.LaneRef = [string]$tokens[$index + 1]; $index += 2; continue
            }
            '^(--workflow-sha|-WorkflowSha)$' {
                if ($index + 1 -ge $tokens.Count) { $options.Valid = $false; $options.Error = '--workflow-sha needs a value'; return $options }
                $options.WorkflowSha = [string]$tokens[$index + 1]; $index += 2; continue
            }
            '^(--changed-paths-file|-ChangedPathsFile)$' {
                if ($index + 1 -ge $tokens.Count) { $options.Valid = $false; $options.Error = '--changed-paths-file needs a value'; return $options }
                $options.ChangedPathsFile = [string]$tokens[$index + 1]; $index += 2; continue
            }
            '^(--output-dir|-OutputDir)$' {
                if ($index + 1 -ge $tokens.Count) { $options.Valid = $false; $options.Error = '--output-dir needs a value'; return $options }
                $options.OutputDir = [string]$tokens[$index + 1]; $index += 2; continue
            }
            '^(--scratch-root|-ScratchRoot)$' {
                if ($index + 1 -ge $tokens.Count) { $options.Valid = $false; $options.Error = '--scratch-root needs a value'; return $options }
                $options.ScratchRoot = [string]$tokens[$index + 1]; $index += 2; continue
            }
            '^(--run-key|-RunKey)$' {
                if ($index + 1 -ge $tokens.Count) { $options.Valid = $false; $options.Error = '--run-key needs a value'; return $options }
                $options.RunKey = [string]$tokens[$index + 1]; $index += 2; continue
            }
            '^(--invocation-token|-InvocationToken)$' {
                if ($index + 1 -ge $tokens.Count) { $options.Valid = $false; $options.Error = '--invocation-token needs a value'; return $options }
                $options.InvocationToken = [string]$tokens[$index + 1]; $index += 2; continue
            }
            '^(--runner-policy|-RunnerPolicy)$' {
                if ($index + 1 -ge $tokens.Count) { $options.Valid = $false; $options.Error = '--runner-policy needs a value'; return $options }
                $options.RunnerPolicy = [string]$tokens[$index + 1]; $index += 2; continue
            }
            default {
                $options.Valid = $false
                $options.Error = "unknown performance-gate argument '$token'"
                return $options
            }
        }
    }
    if ($options.RunnerPolicy -notin @('hosted', 'local')) {
        $options.Valid = $false
        $options.Error = '--runner-policy must be hosted or local'
    }
    return $options
}

function Invoke-PerformanceGate {
    # Canonical host entry point for the bounded PR performance lane. It does
    # not measure anything itself: it asks 515's selector for the typed routing
    # decision, materializes disposable base/candidate origin worktrees when
    # the runtime comparison is required, and drives 515's comparison CLI with
    # the approved pr_bounded envelope (15-minute wall, 1 confirmation rerun,
    # scratch <= 3 GiB, 7-day sanitized artifacts). Any non-zero exit from the
    # selector or comparison is returned unchanged; nothing is skipped here.
    param([string[]] $Argv)
    $options = Resolve-PerformanceGateArguments -Argv $Argv
    if (-not $options.Valid) {
        Write-Host "performance-gate: $($options.Error)" -ForegroundColor Red
        $global:LASTEXITCODE = 3
        return
    }
    if (-not (Assert-HostPythonDeps)) {
        $global:LASTEXITCODE = 1
        return
    }
    $outputDir = $options.OutputDir
    if ([string]::IsNullOrWhiteSpace($outputDir)) {
        $outputDir = Join-Path ([System.IO.Path]::GetTempPath()) ("mkobi-performance-gate-" + [guid]::NewGuid().ToString('N'))
    }
    New-Item -ItemType Directory -Path $outputDir -Force | Out-Null
    $routingPath = Join-Path $outputDir 'routing.json'
    $reportPath = Join-Path $outputDir 'report.json'

    Push-Location -LiteralPath $CheckoutRoot
    try {
        $changedPathsFile = $options.ChangedPathsFile
        if ([string]::IsNullOrWhiteSpace($changedPathsFile) -and
            $options.BaseSha -match '^[0-9a-f]{40}$' -and
            $options.CandidateSha -match '^[0-9a-f]{40}$') {
            $computed = Get-ShadowGitChangedPaths -Base $options.BaseSha -Candidate $options.CandidateSha
            if ($null -ne $computed) {
                $changedPathsFile = Join-Path $outputDir 'changed-paths.json'
                $json = ConvertTo-Json -InputObject ([string[]]@($computed)) -Compress -Depth 3
                [System.IO.File]::WriteAllText($changedPathsFile, $json, [System.Text.UTF8Encoding]::new($false))
            }
        }
        $routeArgs = @(
            'route',
            "--base-sha=$($options.BaseSha)",
            "--head-sha=$($options.CandidateSha)",
            '--envelope', 'pr_bounded',
            '--output', $routingPath
        )
        if (-not [string]::IsNullOrWhiteSpace($changedPathsFile)) {
            $routeArgs += @('--changed-paths-file', $changedPathsFile)
        }
        & uv run --no-sync python .ai/tools/performance_regression.py @routeArgs
        $routeCode = $LASTEXITCODE
        if ($options.RouteOnly) {
            $global:LASTEXITCODE = $routeCode
            return
        }
        if ($routeCode -notin @(0, 1)) {
            $global:LASTEXITCODE = $routeCode
            return
        }

        $decision = ''
        if (Test-Path -LiteralPath $routingPath -PathType Leaf) {
            try {
                $routingDoc = Get-Content -LiteralPath $routingPath -Raw | ConvertFrom-Json
                $decision = [string]$routingDoc.decision
            }
            catch {
                $decision = ''
            }
        }

        $scratchRoot = $options.ScratchRoot
        if ([string]::IsNullOrWhiteSpace($scratchRoot)) {
            $scratchRoot = Join-Path ([System.IO.Path]::GetTempPath()) ("mkobi-performance-scratch-" + [guid]::NewGuid().ToString('N'))
        }
        New-Item -ItemType Directory -Path $scratchRoot -Force | Out-Null
        $runKey = $options.RunKey
        if ([string]::IsNullOrWhiteSpace($runKey)) {
            if ($env:GITHUB_RUN_ID -and $env:GITHUB_RUN_ATTEMPT) {
                $runKey = "pr-$($env:GITHUB_RUN_ID)-$($env:GITHUB_RUN_ATTEMPT)"
            }
            else {
                $runKey = "local-" + [guid]::NewGuid().ToString('N').Substring(0, 12)
            }
        }
        $token = $options.InvocationToken
        if ([string]::IsNullOrWhiteSpace($token)) {
            $token = New-StackSecret
        }
        $originParent = Join-Path $scratchRoot "origins/$runKey"
        $baseOrigin = Join-Path $originParent 'base'
        $candidateOrigin = Join-Path $originParent 'candidate'
        $createdWorktrees = [System.Collections.Generic.List[string]]::new()
        $exitCode = 1
        try {
            $originsReady = $true
            if ($decision -eq 'runtime_required') {
                foreach ($item in @(
                    @{ Path = $baseOrigin; Sha = $options.BaseSha },
                    @{ Path = $candidateOrigin; Sha = $options.CandidateSha }
                )) {
                    if (Test-Path -LiteralPath $item.Path) {
                        Write-Host "performance-gate: origin path already exists: $($item.Path)" -ForegroundColor Red
                        $originsReady = $false
                        break
                    }
                    & git -C $CheckoutRoot worktree add --detach $item.Path $item.Sha
                    if ($LASTEXITCODE -ne 0) {
                        Write-Host "performance-gate: cannot materialize the origin worktree for $($item.Sha)" -ForegroundColor Red
                        $originsReady = $false
                        break
                    }
                    $createdWorktrees.Add($item.Path)
                }
            }

            if ($originsReady) {
                $runArgs = @(
                    'run',
                    "--candidate-sha=$($options.CandidateSha)",
                    "--base-sha=$($options.BaseSha)",
                    '--origin-base', $baseOrigin,
                    '--origin-candidate', $candidateOrigin,
                    '--scratch-root', $scratchRoot,
                    '--run-key', $runKey,
                    '--invocation-token', $token,
                    '--lane', 'pull_request',
                    '--event-name', 'pull_request',
                    '--runner-policy', $options.RunnerPolicy,
                    '--envelope', 'pr_bounded',
                    '--output', $reportPath
                )
                if (-not [string]::IsNullOrWhiteSpace($options.MergeSha)) {
                    $runArgs += @('--merge-sha', $options.MergeSha)
                }
                if (-not [string]::IsNullOrWhiteSpace($options.LaneRef)) {
                    $runArgs += @('--lane-ref', $options.LaneRef)
                }
                if (-not [string]::IsNullOrWhiteSpace($options.WorkflowSha)) {
                    $runArgs += @('--workflow-sha', $options.WorkflowSha)
                }
                if (-not [string]::IsNullOrWhiteSpace($changedPathsFile)) {
                    $runArgs += @('--changed-paths-file', $changedPathsFile)
                }
                & uv run --no-sync python .ai/tools/performance_regression.py @runArgs
                $exitCode = $LASTEXITCODE
            }
        }
        finally {
            foreach ($worktree in $createdWorktrees) {
                if (Test-Path -LiteralPath $worktree) {
                    & git -C $CheckoutRoot worktree remove --force $worktree 2>$null | Out-Null
                }
            }
            & git -C $CheckoutRoot worktree prune 2>$null | Out-Null
        }
        # Cleanup commands run native git processes and overwrite the automatic
        # LASTEXITCODE; restore the comparison verdict exactly.
        $global:LASTEXITCODE = $exitCode
    }
    finally {
        Pop-Location
    }
}

function Invoke-Test {
    Initialize-RedisSecrets -Target 'test'
    docker compose @TestCompose up -d --wait --wait-timeout $UpTimeout test-db test-redis
    if ($LASTEXITCODE -ne 0) { return }
    Invoke-TestAppPytest -PyArgs @('--cov=src/mkobi', '--cov-report=term-missing')
}

function Invoke-TestAll {
    Initialize-RedisSecrets -Target 'test'
    docker compose @TestCompose up -d --wait --wait-timeout $UpTimeout test-db test-redis
    if ($LASTEXITCODE -ne 0) { return }
    Invoke-TestAppPytest -PyArgs @('--cov=src/mkobi', '--cov-report=term-missing')
}

function Invoke-TestFresh {
    Invoke-TestReset
    Invoke-Test
}

function Invoke-TestSelect {
    # A selected one-shot runs with --no-deps, so make the required services
    # part of the target rather than a manual prerequisite.
    Invoke-TestUp
    if ($LASTEXITCODE -ne 0) { return }
    Invoke-TestAppPytest -PyArgs $Rest
}

function Resolve-TemplateComplianceArguments {
    # Validate the only supported option before any Docker preflight or stack start.
    param([string[]] $Argv)
    $controls = @(
        'missing-resource', 'malformed-resource', 'unsupported-capability',
        'rejected-hook', 'forbidden-dependency', 'unbound-provisioning'
    )
    $argumentCount = if ($null -ne $Argv) { $Argv.Count } else { 0 }
    if ($argumentCount -eq 0) {
        return [ordered]@{ Valid = $true; EnvArgs = @(); Controls = $controls }
    }
    if ($argumentCount -eq 2 -and $Argv[0] -eq '--negative-control' -and ($controls -contains $Argv[1])) {
        return [ordered]@{
            Valid   = $true
            EnvArgs = @('-e', "MKOBI_TEMPLATE_COMPLIANCE_CONTROL=$($Argv[1])")
            Controls = $controls
        }
    }
    return [ordered]@{ Valid = $false; EnvArgs = @(); Controls = $controls }
}

function Show-TemplateComplianceUsage {
    param([string[]] $Controls)
    Write-Host 'Usage: .\Makefile.ps1 template-compliance [--negative-control <class>]' -ForegroundColor Red
    Write-Host "  classes: $($Controls -join ', ')" -ForegroundColor Red
}

function Invoke-TemplateCompliance {
    # One mandatory, bounded compliance gate shared by the local command and the
    # existing PR backend job. Explicit paths/node IDs preserve the default
    # `not release` deselection and need no new pytest marker. The selected
    # compliance module's session fixture builds the real wheel once from a
    # temporary copy and probes Theiss and Demo from the isolated install,
    # including a missing-resource failure control; no wheelhouse or network.
    param([string[]] $Argv)
    $selection = @(
        'tests/dashboard_packages/test_template_compliance.py',
        'tests/dashboard_packages/test_resource_contracts.py',
        'tests/dashboard_packages/test_agent_parity_scenarios.py',
        'tests/dashboard_packages/test_batch_date_overlap.py',
        'tests/dashboard_packages/test_batch_null_aggregates.py',
        'tests/dashboard_packages/test_package_lifecycle.py::test_late_activation_failure_rolls_back_all_children',
        'tests/dashboard_packages/test_package_lifecycle.py::test_apply_late_failure_rolls_back_new_owned_artifacts',
        'tests/dashboard_packages/test_batch_publication.py::test_any_late_failure_rolls_back_all_publication_state',
        'tests/dashboard_packages/test_batch_publication.py::test_completed_publication_is_not_merged_again_on_a_same_generation_rerun',
        'tests/dashboard_packages/test_package_concurrency.py::test_two_workers_publish_one_consistent_result'
    )
    $resolved = Resolve-TemplateComplianceArguments -Argv $Argv
    if (-not $resolved.Valid) {
        Show-TemplateComplianceUsage -Controls $resolved.Controls
        $global:LASTEXITCODE = 2
        return
    }
    Invoke-TestUp
    if ($LASTEXITCODE -ne 0) { return }
    Invoke-TestAppPytest -PyArgs (@('--no-cov') + $selection) -EnvArgs $resolved.EnvArgs
}

function Invoke-TestShell {
    docker compose @TestCompose run --rm -it --no-deps test-app bash
}

# Regenerate the machine-readable API inventory from the live application. The
# generator lives in .ai/tools and the committed document in .ai/context, so the
# run mounts the context directory writable over the compose file's read-only
# .ai tree. -Check compares the committed document with the live app and writes
# nothing; SOURCE_DATE_EPOCH is forwarded when set so repeated runs are
# byte-identical.
function Invoke-ApiInventory {
    param([string[]] $Argv)
    $check = ($Argv -contains '-Check') -or ($Argv -contains '--check')
    $contextDirectory = Join-Path $PSScriptRoot '.ai/context'
    $generatorArguments = @('python', '/app/.ai/tools/generate_api_inventory.py')
    if ($check) {
        $generatorArguments += '--check'
    }
    else {
        $generatorArguments += @('--output', '/app/.ai/context/api-inventory.json')
    }
    $environmentArguments = @()
    if ($env:SOURCE_DATE_EPOCH) {
        $environmentArguments += @('-e', "SOURCE_DATE_EPOCH=$($env:SOURCE_DATE_EPOCH)")
    }
    docker compose @TestCompose run --rm --no-deps @environmentArguments -v "${contextDirectory}:/app/.ai/context" test-app @generatorArguments
}

# Repeatable dependency and image scan (task 208). This target is deliberately
# thin: the product -- exit codes, report parsing and database freshness -- lives
# in the host Python wrapper so it is unit-testable without Docker. Reports are
# written under .ai/tmp by default and never enter Git. `scan` is NOT part of
# `check`: CI wiring is task 210's decision, not a contributor gate.
function Invoke-Scan {
    param([string[]] $Argv)
    if (-not (Assert-HostPythonDeps)) {
        $global:LASTEXITCODE = 1
        return
    }
    $scriptPath = Join-Path $PSScriptRoot '.ai/tools/run_dependency_scan.py'
    Push-Location -LiteralPath $CheckoutRoot
    try {
        uv run --no-sync python $scriptPath @Argv
    }
    finally {
        Pop-Location
    }
}

# Standalone configuration and contract drift checks (task 231). This target is
# deliberately not part of `check`: the two lanes have different prerequisites
# (`--offline` is host-only and needs no Docker; `--contracts` needs the Docker
# engine and the host Node toolchain), and CI wiring is task 210's decision. The
# product -- lane semantics, guard inventory and the exit contract -- lives in
# the host Python wrapper so it is unit-testable without Docker. Exit codes are
# the shared contract: 0 clean, 1 drift, 2 unavailable, 3 usage.
function Invoke-ConfigCheck {
    param([string[]] $Argv)
    if (-not (Assert-HostPythonDeps)) {
        $global:LASTEXITCODE = 1
        return
    }
    # `--guarded` switches from the configuration/contract wrapper to the
    # deployment verifier's guarded settings-resolution mode. It stays a host
    # Python invocation: the mode reports `2` (unavailable) when libmagic is
    # absent, which is the honest result on a host without the app dependency.
    $guarded = ($Argv -contains '--guarded') -or ($Argv -contains '-Guarded')
    $scriptPath = Join-Path $PSScriptRoot '.ai/tools/config_check.py'
    $guardedScriptPath = Join-Path $PSScriptRoot '.ai/tools/verify_deployment_config.py'
    Push-Location -LiteralPath $CheckoutRoot
    try {
        if ($guarded) {
            $forward = @($Argv | Where-Object { $_ -ne '--guarded' -and $_ -ne '-Guarded' })
            uv run --no-sync python $guardedScriptPath guarded @forward
        }
        else {
            uv run --no-sync python $scriptPath @Argv
        }
    }
    finally {
        Pop-Location
    }
}

function Invoke-RoadmapCheck {
    # The roadmap contract lives in host Python: the registry, the task queue and
    # the generated Now block are text, so no Docker and no services are needed.
    # Exit 0 means no FAIL (warnings are printed and tolerated), 1 means a FAIL.
    param([string[]] $Argv)
    if (-not (Assert-HostPythonDeps)) {
        $global:LASTEXITCODE = 1
        return
    }
    $scriptPath = Join-Path $PSScriptRoot '.ai/tools/roadmap.py'
    Push-Location -LiteralPath $CheckoutRoot
    try {
        uv run --no-sync python $scriptPath check @Argv
    }
    finally {
        Pop-Location
    }
}

function Invoke-RoadmapRender {
    # Rewrites only the region between the Now markers in docs/ROADMAP.md and
    # refuses to write when the markers are absent; nothing else is touched.
    param([string[]] $Argv)
    if (-not (Assert-HostPythonDeps)) {
        $global:LASTEXITCODE = 1
        return
    }
    $scriptPath = Join-Path $PSScriptRoot '.ai/tools/roadmap.py'
    Push-Location -LiteralPath $CheckoutRoot
    try {
        uv run --no-sync python $scriptPath render @Argv
    }
    finally {
        Pop-Location
    }
}

# ---------------------------------------------------------------------------
# Advisory changed-path shadow runner (task 103)
# ---------------------------------------------------------------------------
#
# `test-shadow` answers one question locally and offline: given the paths this
# branch changed against a base, which reviewed selection covers them, and with
# which runner? It is ADVISORY. It never changes the default suite scope, and
# the complete gate (`test` / `test-all`) stays a separate command that the plan
# only names. Hosted adoption and representative paired outcomes are NOT yet
# evidenced; this runner is a local plan tool, not a gate.
#
# The map is a small, explicit, maintained list -- deliberately not a heuristic
# that invents scopes from a path prefix. A path outside every entry is an
# unresolved scope and the verdict becomes `full-required`.
#
# Routing (F-4): the Windows host has no libmagic, so any selection whose import
# graph reaches `src/mkobi/services/file_processing.py` must run through
# `test-select` in the test container. The `backend-suite` entry lists the root
# modules that import `mkobi.main` / `mkobi.app` / the routes at module scope.
# `tests/test_config.py` reaches it too, but it is named in the cross-cutting
# list below (the gate configuration's own contract) rather than given a lane.
#
# Flags (all optional; the overrides exist so the plan is testable without
# touching repository history):
#   --plan                  print the plan only, run nothing
#   --base <ref>            base ref (default: origin/main, then main)
#   --candidate <ref>       candidate ref (default: HEAD)
#   --paths <p1,p2,...>     explicit changed paths; when given, the merge base is
#                           still computed and recorded, but changed paths come
#                           from this list (both rename sides must be listed)
#
# Exit codes: 0 scoped plan printed (and, without --plan, every selection
# succeeded); 2 full-required (unresolved scope; nothing was executed);
# 3 checkout-binding refusal (an executing run whose checkout is not the
# candidate commit, or is dirty; nothing was executed); otherwise the non-zero
# exit of the first selection that failed.

# The reviewed map. `name` is the stable identifier the plan prints; `paths` are
# repository paths exactly as they appear in a git name-status listing, and they
# double as the pytest arguments. `runner` is `host` or `container`; `container`
# exists only because the selection's import graph reaches `file_processing.py`.
$ShadowSelections = @(
    @{ name = 'host-unit';    runner = 'host';
       reason = 'pure host Python';
       paths  = @('tests/test_time_utils.py', 'tests/test_validators.py', 'tests/test_pydantic_models.py') },
    @{ name = 'host-service'; runner = 'host';
       reason = 'pure host Python';
       paths  = @('tests/test_graph_service.py', 'tests/test_layout_service.py') },
    @{ name = 'host-queue';   runner = 'host';
       reason = 'host Python; needs the test stack (test-up) for the real broker';
       paths  = @('tests/test_task_queue.py') },
    @{ name = 'backend-suite'; runner = 'container';
       reason = 'import graph reaches mkobi.services.file_processing (libmagic): container only';
       # Root modules that import `mkobi.main` / `mkobi.app` / the routes at module
       # scope. An explicit list, never a glob: an app-importing module outside it
       # is an unknown path, not an implicitly covered one.
       paths  = @(
           'tests/test_health.py',
           'tests/test_app_lifespan.py',
           'tests/test_static_bundle.py',
           'tests/test_openapi.py',
           'tests/test_router_declarations.py'
       ) }
)

# Paths that change the harness, the gate configuration or the images. Any one
# of them makes a scoped selection meaningless, so the verdict is full-required.
$ShadowCrossCuttingPaths = @(
    'tests/conftest.py',
    'tests/test_config.py',
    'pyproject.toml',
    'Makefile.ps1',
    'uv.lock',
    'alembic.ini'
)

# Prefixes (repository-relative, '/'-separated) that are cross-cutting for the
# same reason: a change under one of them is outside any single test selection.
$ShadowCrossCuttingPrefixes = @(
    'docker/',
    'alembic/',
    'src/mkobi/',
    'frontend/',
    'package.json',
    'package-lock.json'
)

function Get-ShadowCheckoutRoot {
    # The repository that holds this script, never the process working
    # directory: every shadow Git call must resolve the checkout an executing
    # run would use, so the plan behaves the same from any launch directory.
    git -C $PSScriptRoot rev-parse --show-toplevel 2>$null | Out-Null
    if ($LASTEXITCODE -ne 0) { return $null }
    $root = git -C $PSScriptRoot rev-parse --show-toplevel 2>$null
    if (-not $root) { return $null }
    return ($root | Select-Object -First 1).ToString().Trim()
}

function Get-ShadowCommit {
    # Resolve one ref to a full commit hash in `$Repo`; $null when it does not
    # name a commit. The commit, not the ref string, is the binding key: a ref
    # name can move between the plan and the run, a commit cannot.
    param([string] $Repo, [string] $Ref)
    $hash = git -C $Repo rev-parse --verify --quiet "$Ref^{commit}" 2>$null
    if ($LASTEXITCODE -ne 0 -or -not $hash) { return $null }
    return ($hash | Select-Object -First 1).ToString().Trim()
}

function Get-ShadowDirtyPaths {
    # Working-tree changes outside the ignore rules, each tagged staged,
    # unstaged or untracked. `--porcelain` covers all three; the two-letter
    # status decides the tag (`??` is untracked, an index letter is staged,
    # anything else is unstaged). Ignored files never appear here. Returns a
    # List (empty when clean); $null only when git itself failed.
    param([string] $Repo)
    $raw = git -C $Repo status --porcelain 2>$null
    if ($LASTEXITCODE -ne 0) { return $null }
    $entries = [System.Collections.Generic.List[string]]::new()
    foreach ($line in @($raw)) {
        if (-not $line -or $line.Length -lt 3) { continue }
        $indexStatus = $line.Substring(0, 1)
        $workStatus = $line.Substring(1, 1)
        $kind = if ($indexStatus -eq '?' -and $workStatus -eq '?') {
            'untracked'
        } elseif ($indexStatus -ne ' ' -and $indexStatus -ne '?') {
            'staged'
        } else {
            'unstaged'
        }
        $entries.Add("$kind $($line.Substring(3))")
    }
    return , $entries
}

function Format-ShadowPowerShellCommand {
    # The host selection executes `Argv` with `Env` applied to the process. The
    # published line must be the same run, replayable verbatim in PowerShell:
    # assignments first (`$env:KEY='value';`), then the argv quoted for that
    # shell. The former POSIX `KEY=value cmd` form is not a PowerShell command.
    param([string[]] $Argv, [System.Collections.IDictionary] $Env)
    $parts = [System.Collections.Generic.List[string]]::new()
    foreach ($key in @($Env.Keys | Sort-Object)) {
        $value = ConvertTo-ShadowPowerShellLiteral -Value ([string] $Env[$key])
        $parts.Add('${env:' + $key + '}=' + $value + ';')
    }
    foreach ($word in $Argv) {
        $parts.Add((ConvertTo-ShadowPowerShellLiteral -Value $word))
    }
    return ($parts -join ' ')
}

function ConvertTo-ShadowPowerShellLiteral {
    # One PowerShell argument/assignment literal. A value that is plain word
    # characters is left bare (readable); anything else is single-quoted with
    # any embedded quote doubled, PowerShell's own escape for a single string.
    param([string] $Value)
    if ($Value -match '^[A-Za-z0-9_.\-/:=]+$') { return $Value }
    return "'" + $Value.Replace("'", "''") + "'"
}

function Test-ShadowCheckoutBinding {
    # Decide whether an executing run may proceed. Returns an empty dictionary
    # for a clean checkout at the candidate commit, or a refusal record
    # (`reason`, `message`, `details`) that the caller turns into exit 3 without
    # running anything. Order matters: an unresolvable checkout is its own
    # refusal, then the candidate mismatch, then the dirty tree, so the most
    # fundamental reason is the one reported.
    param([System.Collections.IDictionary] $Plan)
    $details = [System.Collections.Generic.List[string]]::new()
    $root = $Plan.checkout_root
    if (-not $root) {
        return ([ordered]@{
            reason  = 'not-a-checkout'
            message = 'The directory that holds Makefile.ps1 is not inside a Git repository, so the executed revision cannot be verified.'
            details = @('Run the target from a Git checkout of the candidate commit.')
        })
    }
    $head = Get-ShadowCommit -Repo $root -Ref 'HEAD'
    $expected = $Plan.candidate_commit
    if (-not $head) {
        return ([ordered]@{
            reason  = 'unresolved-head'
            message = "The checkout at '$root' has no resolvable HEAD commit."
            details = @('Check that the checkout is complete and has at least one commit.')
        })
    }
    if (-not $expected) {
        return ([ordered]@{
            reason  = 'unresolved-candidate'
            message = "The candidate '$($Plan.candidate)' does not resolve to a commit in '$root'."
            details = @('Name a candidate ref that exists in this checkout, or run the complete gate.')
        })
    }
    if ($head -ne $expected) {
        $details.Add("candidate '$($Plan.candidate)' is commit $expected")
        $details.Add("the checkout HEAD is $head")
        $details.Add("check out $expected (or run again without --candidate) before executing")
        return ([ordered]@{
            reason  = 'candidate-mismatch'
            message = "The checkout HEAD ($head) is not the candidate commit ($expected)."
            details = @($details)
        })
    }
    $dirty = Get-ShadowDirtyPaths -Repo $root
    if ($null -eq $dirty) {
        return ([ordered]@{
            reason  = 'unreadable-status'
            message = "git could not read the working-tree status of '$root'."
            details = @('Repair the checkout, then re-run.')
        })
    }
    if ($dirty.Count -gt 0) {
        $kinds = @($dirty | ForEach-Object { ($_ -split ' ', 2)[0] } | Sort-Object -Unique)
        foreach ($entry in $dirty) { $details.Add($entry) }
        return ([ordered]@{
            reason  = 'dirty-checkout'
            message = "The checkout at '$root' has uncommitted changes ($($kinds -join ', '))."
            details = @($details)
        })
    }
    return ([ordered]@{})
}

function Test-ShadowReviewedModulePath {
    # A path is a reviewed module path only when it is literally one of the
    # entries in $ShadowSelections' `paths` lists. There is deliberately NO
    # `tests/test_*.py` glob: an unreviewed new test module is an unknown path,
    # not an implicitly covered one -- a glob would silently invent scope.
    param([string] $Path)
    foreach ($entry in $ShadowSelections) {
        if ($entry['paths'] -contains $Path) { return $true }
    }
    return $false
}

function Get-ShadowPathKind {
    # Classify one changed path. The order is the contract:
    #   1. an empty entry is `empty` (dropped, never a selection);
    #   2. a reviewed module path is `module`;
    #   3. a named cross-cutting path (harness, gate config) is `cross-cutting`
    #      -- BEFORE the `tests/` rule, or `tests/conftest.py` could never be
    #      reached;
    #   4. documentation (any `*.md`, `docs/`, or the agent/config trees) is
    #      `informational`;
    #   5. a cross-cutting prefix (`docker/`, `src/mkobi/`, ...) is
    #      `cross-cutting`;
    #   6. anything else -- including an unreviewed `tests/` path -- is
    #      `unknown`, which escalates to full-required.
    param([string] $Path)
    if (-not $Path) { return 'empty' }
    if (Test-ShadowReviewedModulePath -Path $Path) { return 'module' }
    if ($ShadowCrossCuttingPaths -contains $Path) { return 'cross-cutting' }
    if ($Path.StartsWith('docs/', [System.StringComparison]::Ordinal) -or $Path -like '*.md') { return 'informational' }
    if ($Path -like '.ai/*' -or $Path -like '.kilo/*' -or $Path -like '.agents/*') { return 'informational' }
    foreach ($prefix in $ShadowCrossCuttingPrefixes) {
        if ($Path.StartsWith($prefix, [System.StringComparison]::Ordinal)) { return 'cross-cutting' }
    }
    return 'unknown'
}

function Get-ShadowGitChangedPaths {
    # Changed paths from base to candidate with rename detection. A rename must
    # contribute BOTH sides, so the name-status codes are read and an R/C record
    # expands to its old AND new path. Records are NUL-separated (`-z`), which
    # keeps a path with a space or non-ASCII name intact. The split is literal
    # (String.Split with a char array), never `-split`: the operator form treats
    # its operand as a regex and a NUL byte there is not a usable separator.
    param([string] $Base, [string] $Candidate)
    $raw = (git -C $PSScriptRoot -c core.quotepath=false diff --name-status -z -M "$Base" "$Candidate") -join "`n"
    if ($LASTEXITCODE -ne 0) { return $null }
    $fields = @($raw.Split([char[]]@([char]0, [char]10)))
    $paths = [System.Collections.Generic.List[string]]::new()
    $index = 0
    while ($index -lt $fields.Count) {
        $code = $fields[$index]
        if (-not $code) { $index++; continue }
        if ($code -match '^[RC][0-9]+$') {
            if ($index + 2 -ge $fields.Count) { return $null }
            $paths.Add($fields[$index + 1])
            $paths.Add($fields[$index + 2])
            $index += 3
        } elseif ($code -match '^[AMDTUXB]$') {
            if ($index + 1 -ge $fields.Count) { return $null }
            $paths.Add($fields[$index + 1])
            $index += 2
        } else {
            return $null
        }
    }
    # An empty diff is NOT an error: return the (possibly empty) List, never
    # $null, so the caller can tell "nothing changed" (full-required) from
    # "git failed" (its own reason). A List is never a null sentinel: its
    # `.Count` is the truth. $null remains the only failure marker.
    return , $paths
}

function Resolve-ShadowPlan {
    # Build the plan record. Pure decision logic: no selection is executed and no
    # output is printed here, so the contract tests can read the record.
    param(
        [string] $BaseRef,
        [string] $CandidateRef,
        [AllowEmptyCollection()] [string[]] $ExplicitPaths,
        [bool] $HasExplicitPaths
    )

    $reasons = [System.Collections.Generic.List[string]]::new()
    $resolvedBase = $BaseRef
    if (-not $resolvedBase) {
        foreach ($candidateBase in @('origin/main', 'main')) {
            git -C $PSScriptRoot rev-parse --verify --quiet "$candidateBase^{commit}" 2>$null | Out-Null
            if ($LASTEXITCODE -eq 0) { $resolvedBase = $candidateBase; break }
        }
        if (-not $resolvedBase) { $resolvedBase = 'main' }
    }
    $resolvedCandidate = if ($CandidateRef) { $CandidateRef } else { 'HEAD' }

    $mergeBase = $null
    $changedPaths = @()
    git -C $PSScriptRoot rev-parse --verify --quiet "$resolvedCandidate^{commit}" 2>$null | Out-Null
    $candidateResolved = $LASTEXITCODE -eq 0
    if (-not $candidateResolved) {
        $reasons.Add("candidate ref '$resolvedCandidate' does not resolve to a commit")
    } else {
        $mergeBaseOutput = git -C $PSScriptRoot merge-base "$resolvedBase" "$resolvedCandidate" 2>$null
        if ($LASTEXITCODE -ne 0 -or -not $mergeBaseOutput) {
            $reasons.Add("no merge base for base '$resolvedBase' and candidate '$resolvedCandidate' (missing base ref or unrelated history); name a valid base or run the complete gate")
        } else {
            $mergeBase = ($mergeBaseOutput | Select-Object -First 1).ToString().Trim()
        }
    }

    if ($mergeBase) {
        if ($HasExplicitPaths) {
            $changedPaths = @($ExplicitPaths | Where-Object { $_ } | Sort-Object -Unique)
        } else {
            $computed = Get-ShadowGitChangedPaths -Base $mergeBase -Candidate $resolvedCandidate
            if ($null -eq $computed) {
                $reasons.Add('git could not list the changed paths; recompute the base or run the complete gate')
            } else {
                $changedPaths = @($computed)
            }        }
    }

    $unmapped = [System.Collections.Generic.List[string]]::new()
    $informational = [System.Collections.Generic.List[string]]::new()
    $selections = [System.Collections.Generic.List[object]]::new()

    if ($mergeBase) {
        $crossCutting = [System.Collections.Generic.List[string]]::new()
        $modulePaths = [System.Collections.Generic.List[string]]::new()
        foreach ($path in $changedPaths) {
            switch (Get-ShadowPathKind -Path $path) {
                'cross-cutting' { $crossCutting.Add($path) }
                'harness'       { $crossCutting.Add($path) }
                'informational' { $informational.Add($path) }
                'module'        { $modulePaths.Add($path) }
                'unknown'       { $unmapped.Add($path) }
            }
        }

        foreach ($path in $crossCutting) {
            $reasons.Add("cross-cutting change: $path affects the harness, gate configuration or images, so no scoped selection is meaningful")
        }
        foreach ($path in $unmapped) {
            $reasons.Add("no reviewed selection for $path (the reviewed map has no entry); add it to `$ShadowSelections or run the complete gate")
        }
        if ($changedPaths.Count -eq 0) {
            $reasons.Add('empty changed-path set: nothing to select, so no scoped run can report success')
        }

        if ($reasons.Count -eq 0) {
            foreach ($entry in $ShadowSelections) {
                $covered = @($entry['paths'] | Where-Object { $modulePaths -contains $_ })
                if ($covered.Count -eq 0) { continue }

                if ($entry['runner'] -eq 'container') {
                    # The one-shot `test-select` runs, composed from @TestCompose, so
                    # the printed command is the one that actually executes.
                    $argv = @('docker', 'compose') + @($TestCompose) + @(
                        'run', '--rm', '--no-deps', '-e', 'COVERAGE_FILE=/tmp/.coverage', 'test-app',
                        'pytest'
                    ) + @($PytestCacheArgs) + @($covered)
                    $quoted = foreach ($word in $argv) {
                        if ($word -match '[\s{}]' -or $word.StartsWith(':')) { "'$word'" } else { $word }
                    }
                    $selections.Add([ordered]@{
                        Name    = $entry['name']
                        Runner  = 'container'
                        Reason  = $entry['reason']
                        Command = $quoted -join ' '
                        Argv    = @($argv)
                        Env     = @{}
                        Paths   = @($covered)
                    })
                } else {
                    $coverageFile = Join-Path ([System.IO.Path]::GetTempPath()) ("mkobi-shadow-$($mergeBase.Substring(0, 8)).coverage")
                    $argv = @('uv', 'run', '--no-sync', 'pytest', '-q', '--no-cov') + @($covered)
                    # The published line is the exact run the runner performs:
                    # `Env` applied, then `Argv`, in PowerShell syntax.
                    $env = @{ COVERAGE_FILE = $coverageFile }
                    $selections.Add([ordered]@{
                        Name    = $entry['name']
                        Runner  = 'host'
                        Reason  = $entry['reason']
                        # The published form names the COVERAGE_FILE override the run
                        # sets, so a host run does not write the repository's own data
                        # file, and it can be replayed unchanged in PowerShell.
                        Command = Format-ShadowPowerShellCommand -Argv $argv -Env $env
                        Argv    = @($argv)
                        Env     = $env
                        Paths   = @($covered)
                    })
                }
            }
        }
    }

    if ($reasons.Count -eq 0 -and $selections.Count -eq 0) {
        if ($informational.Count -gt 0) {
            $reasons.Add('documentation-only change: no executable selection maps to these paths, so this plan names the complete gate instead of an empty run')
        } else {
            $reasons.Add('empty selection: no changed path mapped to a reviewed selection')
        }
    }

    $verdict = if ($reasons.Count -eq 0) { 'scoped' } else { 'full-required' }
    if ($verdict -eq 'full-required') { $selections.Clear() }

    $completeGate = '.\Makefile.ps1 test  (full suite, the complete gate; run it separately)  |  .\Makefile.ps1 test-all  (full suite with the coverage floor)'

    # Checkout identity. `git` runs in the repository that holds this script,
    # never the process working directory, so a plan launched from elsewhere
    # still names the checkout an executing run would use. The candidate COMMIT
    # is the binding key: a ref name can move, a commit cannot. When the
    # candidate ref resolved, its commit is whatever it names in that repository
    # -- the checkout HEAD for HEAD, an older commit for a cross-reference.
    $checkoutRoot = Get-ShadowCheckoutRoot
    $checkoutHead = $null
    $candidateCommit = $null
    if ($checkoutRoot) {
        $checkoutHead = Get-ShadowCommit -Repo $checkoutRoot -Ref 'HEAD'
    }
    if ($checkoutRoot -and $candidateResolved) {
        $candidateCommit = Get-ShadowCommit -Repo $checkoutRoot -Ref $resolvedCandidate
    }

    return [ordered]@{
        target             = 'test-shadow'
        advisory           = $true
        verdict            = $verdict
        base_ref           = $resolvedBase
        merge_base         = $mergeBase
        candidate          = $resolvedCandidate
        candidate_commit   = $candidateCommit
        checkout_root      = $checkoutRoot
        checkout_head      = $checkoutHead
        # A --paths plan selects from an operator-supplied list, not from the
        # reviewed map; the label keeps an explicit-path plan visibly advisory.
        selection_source   = if ($HasExplicitPaths) { 'explicit' } else { 'reviewed-map' }
        paths_from         = if ($HasExplicitPaths) { 'explicit' } else { 'git' }
        changed_paths      = @($changedPaths)
        unmapped_paths     = @($unmapped | Sort-Object -Unique)
        informational      = @($informational | Sort-Object -Unique)
        escalation_reasons = @($reasons)
        selections         = @($selections)
        complete_gate      = $completeGate
        evidence_status    = 'Local advisory routing only. Hosted adoption and representative paired outcomes are not yet evidenced; the complete gate remains test/test-all.'
    }
}

function ConvertTo-ShadowJson {
    # Emit the plan record as one-line JSON with lower_snake_case keys at every
    # level. A single builder (no generic object walker) keeps the shape exact:
    # every list is an array even when it has one item, and every key is
    # lowercased once here, so no consumer has to know ConvertTo-Json's habits
    # (it lowercases an ordered dictionary but not a nested hashtable).
    param([System.Collections.IDictionary] $Plan)
    $selectionObjects = foreach ($selection in $Plan.selections) {
        $env = [ordered]@{}
        foreach ($key in @($selection.Env.Keys | Sort-Object)) {
            $env[$key] = $selection.Env[$key]
        }
        [ordered]@{
            name    = $selection.Name
            runner  = $selection.Runner
            reason  = $selection.Reason
            command = $selection.Command
            argv    = @($selection.Argv)
            env     = $env
            paths   = @($selection.Paths)
        }
    }
    $record = [ordered]@{
        target             = $Plan.target
        advisory           = $Plan.advisory
        verdict            = $Plan.verdict
        base_ref           = $Plan.base_ref
        merge_base         = $Plan.merge_base
        candidate          = $Plan.candidate
        candidate_commit   = $Plan.candidate_commit
        checkout_root      = $Plan.checkout_root
        checkout_head      = $Plan.checkout_head
        selection_source   = $Plan.selection_source
        paths_from         = $Plan.paths_from
        changed_paths      = @($Plan.changed_paths)
        unmapped_paths     = @($Plan.unmapped_paths)
        informational      = @($Plan.informational)
        escalation_reasons = @($Plan.escalation_reasons)
        selections         = @($selectionObjects)
        complete_gate      = $Plan.complete_gate
        evidence_status    = $Plan.evidence_status
    }
    if ($null -ne $Plan['checkout_binding']) {
        $record['checkout_binding'] = $Plan['checkout_binding']
    }
    # @() around each list keeps a one-element list an array in the JSON; the
    # record itself is serialised with -AsArray-free ConvertTo-Json, so an empty
    # list renders as [] and a non-empty one as a list.
    return ($record | ConvertTo-Json -Depth 6 -Compress)
}

function Show-ShadowPlanHuman {
    param([System.Collections.IDictionary] $Plan)
    Write-Host "Advisory test-shadow plan (nothing is a gate; the complete gate is separate)." -ForegroundColor Cyan
    Write-Host "  verdict     : $($Plan.verdict)"
    Write-Host "  base        : $($Plan.base_ref)"
    Write-Host "  merge base  : $(if ($Plan.merge_base) { $Plan.merge_base } else { '<unresolved>' })"
    Write-Host "  candidate   : $($Plan.candidate)  (selection source: $($Plan.selection_source); paths from $($Plan.paths_from))"
    Write-Host "  candidate commit: $(if ($Plan.candidate_commit) { $Plan.candidate_commit } else { '<unresolved>' })"
    Write-Host "  checkout    : $(if ($Plan.checkout_root) { $Plan.checkout_root } else { '<not a git repository>' })"
    Write-Host "  checkout HEAD: $(if ($Plan.checkout_head) { $Plan.checkout_head } else { '<unresolved>' })"
    $binding = $Plan['checkout_binding']
    # An empty dictionary is falsy in PowerShell, so test for a refusal by its
    # content: a record carrying a `reason` is a refusal, an empty record is the
    # clean-and-matching outcome.
    if ($binding -and $binding['reason']) {
        Write-Host "  binding     : refused ($($binding['reason']))" -ForegroundColor Red
        foreach ($detail in @($binding['details'])) { Write-Host "    - $detail" -ForegroundColor Red }
    }
    Write-Host "  changed     : $(if ($Plan.changed_paths.Count) { $Plan.changed_paths -join ', ' } else { '<none>' })"
    if ($Plan.informational.Count) {
        Write-Host "  docs only   : $($Plan.informational -join ', ')"
    }
    if ($Plan.escalation_reasons.Count) {
        Write-Host "  escalation reasons:" -ForegroundColor Yellow
        foreach ($reason in $Plan.escalation_reasons) { Write-Host "    - $reason" -ForegroundColor Yellow }
    }
    foreach ($selection in $Plan.selections) {
        Write-Host "  selection   : $($selection.Name) runner=$($selection.Runner) paths=$($selection.Paths -join ',')"
        Write-Host "    reason    : $($selection.Reason)"
        Write-Host "    command   : $($selection.Command)"
    }
    Write-Host "  complete gate: $($Plan.complete_gate)"
    Write-Host "  evidence    : $($Plan.evidence_status)" -ForegroundColor DarkGray
    Write-Host "shadow:label=$($Plan.verdict)"
    if ($binding -and $binding['reason']) { Write-Host 'shadow:binding=refused' }
    Write-Host ('shadow:plan=' + (ConvertTo-ShadowJson -Plan $Plan))
}

function Invoke-TestShadow {
    $planOnly = $false
    $base = ''
    $candidate = ''
    $pathsArg = $null
    $hasPaths = $false

    # Parse the target arguments. An unknown flag is a usage error, not a silent
    # fall-through to the default plan.
    $index = 0
    while ($index -lt $Rest.Count) {
        $token = [string]$Rest[$index]
        switch -Regex ($token) {
            '^(--plan|-Plan)$' { $planOnly = $true; $index++ ; continue }
            '^(--base|-Base)$' {
                if ($index + 1 -ge $Rest.Count) { Write-Host 'test-shadow: --base needs a ref' -ForegroundColor Red; exit 2 }
                $base = [string]$Rest[$index + 1]; $index += 2; continue
            }
            '^(--candidate|-Candidate)$' {
                if ($index + 1 -ge $Rest.Count) { Write-Host 'test-shadow: --candidate needs a ref' -ForegroundColor Red; exit 2 }
                $candidate = [string]$Rest[$index + 1]; $index += 2; continue
            }
            '^(--paths|-Paths)$' {
                if ($index + 1 -ge $Rest.Count) { Write-Host 'test-shadow: --paths needs a comma-separated list' -ForegroundColor Red; exit 2 }
                $pathsArg = [string]$Rest[$index + 1]; $index += 2; $hasPaths = $true; continue
            }
            default {
                Write-Host "test-shadow: unknown argument '$token'. Supported: --plan --base <ref> --candidate <ref> --paths <p1,p2>" -ForegroundColor Red
                exit 2
            }
        }
    }

    $explicit = @()
    if ($hasPaths) {
        $explicit = @($pathsArg -split ',' | ForEach-Object { $_.Trim() } | Where-Object { $_ })
    }

    $plan = Resolve-ShadowPlan -BaseRef $base -CandidateRef $candidate -ExplicitPaths $explicit -HasExplicitPaths $hasPaths

    # Bind execution to the checkout. `--plan` may inspect any ref, but an
    # executing run must be the candidate commit in a clean working tree, or the
    # tested revision is not the claimed one. The refusal is computed before the
    # plan is printed, so the label and the record agree, and nothing is executed.
    if (-not $planOnly -and $plan.verdict -eq 'scoped') {
        $plan['checkout_binding'] = Test-ShadowCheckoutBinding -Plan $plan
    }
    Show-ShadowPlanHuman -Plan $plan

    if ($plan.verdict -ne 'scoped') {
        Write-Host "full-required: the scope is unresolved. Nothing was executed; run the complete gate when you are ready." -ForegroundColor Red
        $global:LASTEXITCODE = 2
        return
    }
    if ($planOnly) {
        Write-Host 'Plan only (--plan): nothing executed.' -ForegroundColor DarkGray
        $global:LASTEXITCODE = 0
        return
    }
    $binding = $plan['checkout_binding']
    if ($binding -and $binding['reason']) {
        Write-Host "checkout-binding: refused to execute. $($binding['message']) Nothing was executed; check out the candidate commit or commit/stash the changes, then re-run." -ForegroundColor Red
        $global:LASTEXITCODE = 3
        return
    }


    foreach ($selection in $plan.selections) {
        Write-Host ""
        Write-Host "Running selection '$($selection.Name)' on the $($selection.Runner) runner." -ForegroundColor Yellow
        Push-Location -LiteralPath $PSScriptRoot
        try {
            # Snapshot every override this selection sets, per key, so the restore
            # below cannot put one key's previous value onto another key.
            $previous = @{}
            foreach ($key in $selection.Env.Keys) {
                $previous[$key] = [System.Environment]::GetEnvironmentVariable($key)
                [System.Environment]::SetEnvironmentVariable($key, $selection.Env[$key])
            }
            $command = $selection.Argv[0]
            $commandArgs = if ($selection.Argv.Count -gt 1) { @($selection.Argv[1..($selection.Argv.Count - 1)]) } else { @() }
            & $command @commandArgs
            $exitCode = $LASTEXITCODE
        }
        finally {
            foreach ($key in $previous.Keys) {
                [System.Environment]::SetEnvironmentVariable($key, $previous[$key])
            }
            Pop-Location
        }
        if ($exitCode -ne 0) {
            Write-Host "Selection '$($selection.Name)' failed (exit $exitCode). Stopping; the complete gate is still separate." -ForegroundColor Red
            $global:LASTEXITCODE = $exitCode
            return
        }
    }
    $global:LASTEXITCODE = 0
}


# ---------------------------------------------------------------------------
# Quality gates
# ---------------------------------------------------------------------------

# Lint / format / typecheck run on the `tools` service, not on `app`: tools
# carries the source tree and the tooling with an explicitly empty application
# credential set, so a gate that executes against untrusted input cannot read
# the database password, JWT secret, admin credentials or Redis password from
# its own environment. `migration-new` and `migration-status` stay on `app`
# because autogenerate and `alembic current` need a real database connection
# and are not static analysis.
function Invoke-Lint {
    docker compose @DevCompose run --rm --no-deps tools ruff check src/ tests/ alembic/env.py alembic/versions/
    if ($LASTEXITCODE -ne 0) { return }
    docker compose @DevCompose run --rm --no-deps tools ruff format --check src/ tests/ alembic/env.py alembic/versions/
}

function Invoke-Format {
    docker compose @DevCompose run --rm --no-deps tools ruff check --fix src/ tests/ alembic/env.py alembic/versions/
    if ($LASTEXITCODE -ne 0) { return }
    docker compose @DevCompose run --rm --no-deps tools ruff format src/ tests/ alembic/env.py alembic/versions/
}

function Invoke-Typecheck {
    docker compose @DevCompose run --rm --no-deps tools mypy src/ alembic/env.py
}

function Invoke-FeLint {
    if (-not (Assert-FrontendDeps)) {
        $global:LASTEXITCODE = 1
        return
    }
    npm --prefix (Join-Path $CheckoutRoot 'frontend') run lint
}

function Invoke-FeTest {
    if (-not (Assert-FrontendDeps)) {
        $global:LASTEXITCODE = 1
        return
    }
    npm --prefix (Join-Path $CheckoutRoot 'frontend') run test
}

function Invoke-FeTestFast {
    $fileFilters = @(if ($Rest.Count) { $Rest } else { 'src/shared/types/__tests__/enums.test.ts' })
    foreach ($filter in $fileFilters) {
        if ([string]::IsNullOrWhiteSpace($filter) -or $filter.StartsWith('-')) {
            Write-Error 'fe-test-fast accepts only nonempty test file filters.'
            $global:LASTEXITCODE = 1
            return
        }
    }
    if (-not (Assert-FrontendDeps)) {
        $global:LASTEXITCODE = 1
        return
    }
    Write-Host "Running focused Vitest without coverage: $($fileFilters -join ', ')"
    $frontendPath = Join-Path $PSScriptRoot 'frontend'
    npm --prefix $frontendPath run test -- --coverage.enabled=false @fileFilters
}

function Invoke-FeBuild {
    if (-not (Assert-FrontendDeps)) {
        $global:LASTEXITCODE = 1
        return
    }
    npm --prefix (Join-Path $CheckoutRoot 'frontend') run build
}

# The aggregate gate ACCUMULATES: it runs every gate, reports each gate's own
# output, and exits non-zero if any gate failed. It does NOT return at the first
# failure, so one run surfaces every broken gate instead of one per fix cycle.
# This is a workflow change for contributors: a red `check` may report more than
# one failing gate, and the process exit code is the verdict for the whole set.
#
# The gate set is lint, typecheck, fe-lint, fe-test, fe-build and
# migration-check. Invoke-FeBuild is the production frontend build (TypeScript
# and Vite), so a break that only the production build sees fails the local
# aggregate exactly as it fails CI.
#
# Invoke-MigrationCheck is part of the aggregate, so `check` now requires the
# mkobi-test compose stack (start it once per session with `test-up`); the
# drift check runs against bidb_test, never the shared dev database.
#
# Invoke-Test is deliberately NOT chained here. Its omission is owned by phase 09
# (recorded as VAL-08-007): the full suite's place in an automated gate is a
# phase-09 decision. Do not "fix" it back into this list.
function Invoke-Check {
    $failed = @()
    Invoke-Lint
    if ($LASTEXITCODE -ne 0) { $failed += 'lint' }
    Invoke-Typecheck
    if ($LASTEXITCODE -ne 0) { $failed += 'typecheck' }
    Invoke-FeLint
    if ($LASTEXITCODE -ne 0) { $failed += 'fe-lint' }
    Invoke-FeTest
    if ($LASTEXITCODE -ne 0) { $failed += 'fe-test' }
    Invoke-FeBuild
    if ($LASTEXITCODE -ne 0) { $failed += 'fe-build' }
    Invoke-MigrationCheck -PrepareWorktree:$Stack.Isolated
    if ($LASTEXITCODE -ne 0) { $failed += 'migration-check' }
    if ($failed.Count -gt 0) {
        Write-Host ""
        Write-Host "check failed: $($failed -join ', ')" -ForegroundColor Red
        $global:LASTEXITCODE = 1
        return
    }
    Write-Host ""
    Write-Host "check passed: lint, typecheck, fe-lint, fe-test, fe-build, migration-check" -ForegroundColor Green
}

# ---------------------------------------------------------------------------
# Database
# ---------------------------------------------------------------------------

function Invoke-Migrate {
    docker compose @DevCompose run --rm migrate
}

function Invoke-MigrationNew {
    docker compose @DevCompose run --rm app alembic revision --autogenerate -m @Rest
}

function Invoke-MigrationStatus {
    docker compose @DevCompose run --rm app alembic current
}

# The drift check runs inside the hermetic test compose against bidb_test, never
# the shared dev database: a bare host `alembic check` would resolve through
# alembic.ini's unset sqlalchemy.url to the app config's DATABASE_URL (bidb on
# localhost). Running it as a one-shot against test-migrate's pinned environment
# makes that structurally impossible, so no refusal logic is needed in env.py.
# Calling `alembic check` also runs env.py online, so it takes the same migration
# advisory lock as `upgrade` and `migration-status` — note that a lock refusal
# prints "refusing to migrate", which is a lock verdict, not a drift verdict.
function Invoke-MigrationCheck {
    param([switch] $PrepareWorktree)
    # The test compose bind-mounts ./secrets/test_redis_password and
    # ./secrets/test-redis.conf. On a fresh worktree those files do not exist
    # yet: Docker would materialise a directory at the bind source and the
    # following `test` target would refuse it. Provision the test secrets before
    # any test-compose call so both the aggregate check and the manual pre-merge
    # hook path work on a fresh checkout.
    Initialize-RedisSecrets -Target 'test'
    if ($PrepareWorktree) {
        docker compose @TestCompose run --rm test-migrate
        if ($LASTEXITCODE -ne 0) { return }
    }
    docker compose @TestCompose run --rm test-migrate alembic check
}

function Invoke-Psql {
    docker compose @DevCompose exec db psql -U postgres -d bidb
}

function Invoke-PsqlC {
    docker compose @DevCompose exec -T db psql -U postgres -d bidb -c @Rest
}

# ---------------------------------------------------------------------------
# Backup
# ---------------------------------------------------------------------------
#
# Every step in these targets reads its own result and returns non-zero before
# the success line is reached, so the success line is unreachable on failure.
# Write-Host does not reset $LASTEXITCODE: a failed copy followed by a
# successful rm used to let the script exit zero with an unconditional success
# message (OPS-005). The guards below close that gap.
#
# Artefact movement always goes through `docker compose cp`; the database
# service writes the file inside its container. Nothing is ever piped through a
# host shell redirection: PowerShell's binary redirection corrupts a dump.

# Validate the required environment variables before a target runs.
#
# ``docker compose`` enforces ``${VAR:?}`` at interpolation time and aborts
# before creating any container. Left unguarded, that failure reaches
# Invoke-Up, which then reports a misleading "did not become healthy within N
# seconds" message even though nothing ever started. This helper reads the env
# file itself, so the operator sees exactly which variable is missing, empty or
# a placeholder, and the health-timeout text is reserved for a stack that
# actually ran and did not come up. The backup family reuses it with its target
# profile's file, required-key set and template, so the production path never
# asks for a development-only credential.
#
# Four failure classes are distinguished:
#   - the .env file does not exist          -> hard failure, points at .env.example
#   - a required variable line is absent    -> hard failure, names it
#   - a required variable is empty/whitespace -> hard failure, names it
#   - a required variable is a CHANGE_ME placeholder -> warning only, never blocks
#
# Returns $true when the environment is usable for a compose call, $false when a
# hard failure was found. Reuses the Assert-* contract: a coloured message and a
# boolean verdict, so the caller decides the exit status.
function Assert-DevEnv {
    param(
        # The .env file to validate. Overridable so tests can point the helper at
        # a fixture without touching the real file.
        [string] $EnvFile = '.env',
        # The required keys. Defaults to the dev-stack set; exposed so a test can
        # narrow the set without re-deriving it from the compose files.
        [string[]] $Required = $RequiredDevEnv,
        # The template named in the missing-file message. The production target
        # points at its own tracked example instead of the dev template.
        [string] $Template = '.env.example'
    )

    # Resolve a relative path against the repository root (the directory that
    # holds this script), not against the caller's process CWD. The __ReadOnly
    # .NET call below resolves relative paths against the *process* working
    # directory, which is not necessarily the shell's location (an IDE task or a
    # `cd` elsewhere leaves the process rooted at C:\WINDOWS\System32), so a bare
    # '.env' would otherwise be read from the wrong directory and throw. Test-Path
    # and the read must agree on one resolved path.
    $resolvedEnv = if ([System.IO.Path]::IsPathRooted($EnvFile)) {
        $EnvFile
    } else {
        Join-Path $PSScriptRoot $EnvFile
    }

    if (-not (Test-Path -LiteralPath $resolvedEnv)) {
        Write-Host "Pre-flight failed: $EnvFile does not exist (looked in $resolvedEnv)." -ForegroundColor Red
        Write-Host "Create it from the template, e.g. 'Copy-Item $Template $EnvFile', then fill in the required values." -ForegroundColor Red
        return $false
    }

    # Parse KEY=VALUE lines the way Compose reads them for presence: split on the
    # first '=', trim trailing CR (a CRLF checkout), and strip one matching pair
    # of surrounding single or double quotes so a quoted value is judged by its
    # content. A key is never quoted, so only the value is normalised.
    $values = @{}
    $lines = try {
        [System.IO.File]::ReadAllLines($resolvedEnv)
    }
    catch {
        Write-Host "Pre-flight failed: could not read ${resolvedEnv}: $($_.Exception.Message)" -ForegroundColor Red
        return $false
    }
    foreach ($line in $lines) {
        $trimmed = $line.Trim()
        if ($trimmed.Length -eq 0 -or $trimmed.StartsWith('#')) { continue }
        $eq = $trimmed.IndexOf('=')
        if ($eq -lt 1) { continue }
        $key = $trimmed.Substring(0, $eq).Trim()
        $value = $trimmed.Substring($eq + 1).Trim()
        if ($value.Length -ge 2) {
            $first = $value[0]
            if (($first -eq "'" -or $first -eq '"') -and $value[$value.Length - 1] -eq $first) {
                $value = $value.Substring(1, $value.Length - 2)
            }
        }
        $values[$key] = $value
    }

    $missing = @()
    $empty = @()
    $placeholders = @()
    foreach ($key in $Required) {
        if (-not $values.ContainsKey($key)) {
            $missing += $key
            continue
        }
        $value = $values[$key]
        if ([string]::IsNullOrWhiteSpace($value)) {
            $empty += $key
            continue
        }
        # Case-insensitive prefix match: the templates use upper-case markers but
        # a hand-edited file may not, and a placeholder is a placeholder either way.
        if ($value.StartsWith($PlaceholderEnvPrefix, [System.StringComparison]::OrdinalIgnoreCase)) {
            $placeholders += $key
        }
    }

    if ($missing.Count -gt 0) {
        Write-Host "Pre-flight failed: $EnvFile is missing required variable(s): $($missing -join ', ')." -ForegroundColor Red
        Write-Host "Add each missing key with a value; see .env.example for the expected set." -ForegroundColor Red
    }
    if ($empty.Count -gt 0) {
        Write-Host "Pre-flight failed: $EnvFile has empty required variable(s): $($empty -join ', ')." -ForegroundColor Red
        Write-Host "Compose treats an empty value the same as an absent one; set a real value." -ForegroundColor Red
    }
    if ($missing.Count -gt 0 -or $empty.Count -gt 0) {
        return $false
    }

    if ($placeholders.Count -gt 0) {
        Write-Host "Pre-flight warning: $EnvFile still contains $PlaceholderEnvPrefix placeholders for: $($placeholders -join ', ')." -ForegroundColor Yellow
        Write-Host "The stack will start, but these values are not secrets. Replace them before any shared or production use." -ForegroundColor Yellow
    }

    return $true
}

# A fresh restore artefact must exist and reach the size floor before it is
# handed to pg_restore. Returns $true only when both hold.
function Assert-DumpArtefact {
    param(
        [Parameter(Mandatory)] [string] $Path,
        [Parameter(Mandatory)] [string] $Label
    )
    if (-not (Test-Path -LiteralPath $Path)) {
        Write-Host "Assertion failed: $Label does not exist: $Path" -ForegroundColor Red
        return $false
    }
    $len = (Get-Item -LiteralPath $Path).Length
    if ($len -lt $MinDumpBytes) {
        Write-Host "Assertion failed: $Label is $len bytes, below the $MinDumpBytes-byte floor: $Path" -ForegroundColor Red
        return $false
    }
    Write-Host "Asserted: $Label exists and is $len bytes (floor $MinDumpBytes): $Path" -ForegroundColor DarkGray
    return $true
}

# An RDB artefact is binary and can be legitimately short on an almost-empty
# store, so the SQL byte floor does not fit it. The proof that a file is an RDB
# is its header: the first five bytes are the ASCII magic 'REDIS'. A non-empty
# file whose header is 'REDIS' is a loadable RDB; anything else is refused.
function Assert-RdbArtefact {
    param(
        [Parameter(Mandatory)] [string] $Path,
        [Parameter(Mandatory)] [string] $Label
    )
    if (-not (Test-Path -LiteralPath $Path)) {
        Write-Host "Assertion failed: $Label does not exist: $Path" -ForegroundColor Red
        return $false
    }
    $len = (Get-Item -LiteralPath $Path).Length
    if ($len -lt 9) {
        Write-Host "Assertion failed: $Label is $len bytes, too short to be an RDB: $Path" -ForegroundColor Red
        return $false
    }
    $magic = [System.Text.Encoding]::ASCII.GetString((Get-Content -LiteralPath $Path -AsByteStream -TotalCount 5))
    if ($magic -ne 'REDIS') {
        Write-Host "Assertion failed: $Label does not start with the RDB magic 'REDIS' (found '$magic'): $Path" -ForegroundColor Red
        return $false
    }
    Write-Host "Asserted: $Label is a $len-byte RDB (header 'REDIS'): $Path" -ForegroundColor DarkGray
    return $true
}

# The backup/rehearsal/restore family serves two tiers with two different env
# contracts. One typed target profile per tier keeps the Compose project, the
# compose file set, the private env file and the backup store together, so an
# operation cannot run half against production and half against development.
# ``test`` is the rehearsal's source stack and is never selected by an operator.
function Get-BackupTargetProfile {
    param(
        [Parameter(Mandatory)]
        [ValidateSet('dev', 'production', 'test')]
        [string] $Name
    )

    $profile = switch ($Name) {
        'dev' {
            [pscustomobject]@{
                Name        = 'dev'
                Project     = $DevProject
                Files       = $DevComposeFiles
                Compose     = $DevCompose
                EnvFile     = $EnvFile
                EnvTemplate = '.env.example'
                RequiredEnv = $RequiredDevEnv
                BackupStore = $BackupDir
            }
        }
        'production' {
            [pscustomobject]@{
                Name        = 'production'
                Project     = 'mkobi'
                Files       = $ProductionComposeFiles
                Compose     = $ProductionCompose
                EnvFile     = $ProductionEnvFile
                EnvTemplate = 'docker/.env.production.example'
                RequiredEnv = $RequiredProductionEnv
                # Production has no local fallback store: the destination is the
                # operator's off-host mount, resolved explicitly at run time.
                BackupStore = $null
            }
        }
        'test' {
            [pscustomobject]@{
                Name        = 'test'
                Project     = $TestProject
                Files       = $TestComposeFiles
                Compose     = $TestCompose
                EnvFile     = $null
                EnvTemplate = '.env.example'
                RequiredEnv = @()
                BackupStore = $BackupDir
            }
        }
    }

    # A profile that names a file the checkout does not carry would fail later
    # inside Compose with a path error; refuse it here instead.
    foreach ($file in $profile.Files) {
        if (-not (Test-Path -LiteralPath $file)) {
            Write-Host "Backup target '$Name' references a missing compose file: $file" -ForegroundColor Red
            return $null
        }
    }
    return $profile
}

# Resolve the operator's explicit ``--target`` selection (default development)
# and return the arguments with the option removed, so a positional restore or
# rehearsal artefact is parsed exactly as before. ``--offhost`` names the
# ops-provisioned backup root and is parsed here for the same reason: a restore
# positional must not see it. Returns $null on a bad value; the caller reports a
# usage failure without touching Compose.
function Resolve-BackupTargetSelection {
    param(
        [string[]] $Arguments = @(),
        [string] $Default = 'dev',
        [string[]] $Allowed = @('dev', 'production')
    )

    $name = $Default
    $offhost = $null
    $positional = [System.Collections.Generic.List[string]]::new()
    for ($index = 0; $index -lt $Arguments.Count; $index++) {
        $argument = [string]$Arguments[$index]
        if ($argument -eq '--target' -or $argument -eq '-Target') {
            if ($index + 1 -ge $Arguments.Count) {
                Write-Host "Target selection failed: $argument requires a value ($($Allowed -join ', '))." -ForegroundColor Red
                return $null
            }
            $name = [string]$Arguments[$index + 1]
            $index++
            continue
        }
        if ($argument -eq '--offhost' -or $argument -eq '-Offhost') {
            if ($index + 1 -ge $Arguments.Count) {
                Write-Host "Target selection failed: $argument requires the off-host backup root path." -ForegroundColor Red
                return $null
            }
            $offhost = [string]$Arguments[$index + 1]
            $index++
            continue
        }
        $positional.Add($argument)
    }

    if ($name -notin $Allowed) {
        Write-Host "Target selection failed: '$name' is not valid here (allowed: $($Allowed -join ', '))." -ForegroundColor Red
        return $null
    }

    $profile = Get-BackupTargetProfile -Name $name
    if (-not $profile) { return $null }

    return [pscustomobject]@{
        Profile     = $profile
        Arguments   = $positional.ToArray()
        OffhostRoot = $offhost
    }
}

# ---------------------------------------------------------------------------
# Backup recovery sets: names, manifest, verification and atomic publish
# ---------------------------------------------------------------------------
#
# One run is one recovery set: a directory ``bidb-<stamp>`` holding the dump, the
# cluster globals, the Redis snapshot, ``manifest.json`` and a ``COMPLETE``
# marker. The artefacts keep the historical ``bidb-<stamp>.<kind>`` names inside
# the directory, so a human reading the store still sees the run as one unit and
# a restore names the directory or any file inside it.

function Get-BackupArtifactNames {
    # The three artefacts of one run, derived from the shared stamp.
    param([Parameter(Mandatory)] [string] $Stamp)
    return [pscustomobject]@{
        Dump    = "bidb-$Stamp.dump"
        Globals = "bidb-$Stamp.globals.sql"
        Redis   = "bidb-$Stamp.redis.rdb"
    }
}

function ConvertFrom-BackupStamp {
    # Parse a run stamp as local time, the same zone ``Get-Date`` wrote it in.
    # Returns $null for a name that is not a stamp, so callers can refuse it.
    param([Parameter(Mandatory)] [string] $Stamp)
    $parsed = [datetime]::MinValue
    $parsedOk = [datetime]::TryParseExact(
        $Stamp,
        $BackupStampFormat,
        [System.Globalization.CultureInfo]::InvariantCulture,
        [System.Globalization.DateTimeStyles]::AssumeLocal,
        [ref]$parsed
    )
    if ($parsedOk) { return $parsed }
    return $null
}

function Get-Sha256Hex {
    # Lower-case sha256 of a file, the manifest's checksum spelling.
    param([Parameter(Mandatory)] [string] $Path)
    return (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash.ToLowerInvariant()
}

function Write-BackupManifest {
    # Write the manifest that describes the FULL staged set. Returns the manifest
    # object, or $null when a required artefact is missing. The manifest is not
    # self-hashed; it is covered transitively because the publish step re-verifies
    # every listed artefact at the destination before the marker is written.
    param(
        [Parameter(Mandatory)] [string] $Directory,
        [Parameter(Mandatory)] [string] $Stamp,
        [Parameter(Mandatory)] [string] $TargetName
    )

    $names = Get-BackupArtifactNames -Stamp $Stamp
    $entries = [System.Collections.Generic.List[object]]::new()
    foreach ($name in @($names.Dump, $names.Globals, $names.Redis)) {
        $path = Join-Path $Directory $name
        if (-not (Test-Path -LiteralPath $path -PathType Leaf)) {
            Write-Host "Backup failed: staged artefact missing before the manifest was written: $name" -ForegroundColor Red
            return $null
        }
        $entries.Add([ordered]@{
            name   = $name
            bytes  = [int64](Get-Item -LiteralPath $path).Length
            sha256 = Get-Sha256Hex -Path $path
        })
    }

    $manifest = [ordered]@{
        schema      = $BackupManifestSchema
        stamp       = $Stamp
        target      = $TargetName
        created_utc = (Get-Date).ToUniversalTime().ToString('o')
        artifacts   = @($entries)
    }
    $manifestPath = Join-Path $Directory $BackupManifestName
    $json = ($manifest | ConvertTo-Json -Depth 5) + "`n"
    [System.IO.File]::WriteAllText($manifestPath, $json, [System.Text.UTF8Encoding]::new($false))
    return $manifest
}

function Read-BackupManifest {
    # Parse a manifest, or return $null when it is absent or not valid JSON.
    param([Parameter(Mandatory)] [string] $Path)
    if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) { return $null }
    try {
        return (Get-Content -LiteralPath $Path -Raw | ConvertFrom-Json)
    }
    catch {
        return $null
    }
}

function Assert-BackupSetChecksums {
    # Verify the directory against its own manifest: schema, stamp, and one file
    # with the recorded byte count and sha256 for each of the three artefact
    # kinds. A missing entry or a missing file is a partial set and is refused.
    param(
        [Parameter(Mandatory)] [string] $Directory,
        [Parameter(Mandatory)] [string] $Label,
        [switch] $Quiet
    )

    $manifestPath = Join-Path $Directory $BackupManifestName
    if (-not (Test-Path -LiteralPath $manifestPath -PathType Leaf)) {
        if (-not $Quiet) { Write-Host "Assertion failed: $Label has no $BackupManifestName." -ForegroundColor Red }
        return $false
    }
    $manifest = Read-BackupManifest -Path $manifestPath
    if (-not $manifest) {
        if (-not $Quiet) { Write-Host "Assertion failed: $Label has an unreadable manifest." -ForegroundColor Red }
        return $false
    }
    if ([int]$manifest.schema -ne $BackupManifestSchema) {
        if (-not $Quiet) { Write-Host "Assertion failed: $Label manifest schema $($manifest.schema) is not $BackupManifestSchema." -ForegroundColor Red }
        return $false
    }
    $stamp = [string]$manifest.stamp
    if (-not (ConvertFrom-BackupStamp -Stamp $stamp)) {
        if (-not $Quiet) { Write-Host "Assertion failed: $Label manifest carries an invalid run stamp '$stamp'." -ForegroundColor Red }
        return $false
    }

    $names = Get-BackupArtifactNames -Stamp $stamp
    $expected = @($names.Dump, $names.Globals, $names.Redis)
    $byName = @{}
    foreach ($entry in @($manifest.artifacts)) {
        if ($entry -and $entry.name) { $byName[[string]$entry.name] = $entry }
    }
    foreach ($name in $expected) {
        if (-not $byName.ContainsKey($name)) {
            if (-not $Quiet) { Write-Host "Assertion failed: $Label manifest does not cover '$name' (partial set)." -ForegroundColor Red }
            return $false
        }
        $entry = $byName[$name]
        $path = Join-Path $Directory $name
        if (-not (Test-Path -LiteralPath $path -PathType Leaf)) {
            if (-not $Quiet) { Write-Host "Assertion failed: $Label is missing '$name'." -ForegroundColor Red }
            return $false
        }
        $length = [int64](Get-Item -LiteralPath $path).Length
        if ([int64]$entry.bytes -ne $length) {
            if (-not $Quiet) { Write-Host "Assertion failed: $Label '$name' is $length bytes, manifest says $($entry.bytes)." -ForegroundColor Red }
            return $false
        }
        $hash = Get-Sha256Hex -Path $path
        if ($hash -ne ([string]$entry.sha256).ToLowerInvariant()) {
            if (-not $Quiet) { Write-Host "Assertion failed: $Label '$name' checksum mismatch." -ForegroundColor Red }
            return $false
        }
    }
    return $true
}

function Test-BackupSet {
    # A published set is a directory with a COMPLETE marker and a manifest whose
    # checksums all verify. Anything else is not consumed by restore, prune or
    # the age check.
    param(
        [Parameter(Mandatory)] [string] $Directory,
        [Parameter(Mandatory)] [string] $Label,
        [switch] $Quiet
    )
    if (-not (Test-Path -LiteralPath $Directory -PathType Container)) {
        if (-not $Quiet) { Write-Host "Assertion failed: $Label set directory does not exist: $Directory" -ForegroundColor Red }
        return $false
    }
    if (-not (Test-Path -LiteralPath (Join-Path $Directory $BackupCompleteMarker) -PathType Leaf)) {
        if (-not $Quiet) { Write-Host "Assertion failed: $Label is not a published set (no $BackupCompleteMarker marker)." -ForegroundColor Red }
        return $false
    }
    return (Assert-BackupSetChecksums -Directory $Directory -Label $Label -Quiet:$Quiet)
}

function Get-BackupSetStamp {
    # The run stamp encoded in a set directory name, or $null for a directory
    # that is not a recovery set (e.g. the incoming staging area).
    param([Parameter(Mandatory)] [string] $Directory)
    $leaf = Split-Path -Leaf $Directory
    if ($leaf -match '^bidb-([0-9]{8}_[0-9]{6})$') { return $Matches[1] }
    return $null
}

function Resolve-BackupSetPath {
    # Map an operator-supplied path to the published set that contains it. A set
    # directory resolves to itself; any file inside a set resolves to the parent
    # directory. A legacy flat ``bidb-<stamp>.dump`` in the store does not resolve,
    # so a restore cannot consume an unverified set.
    param([Parameter(Mandatory)] [string] $Path)
    if (Test-Path -LiteralPath $Path -PathType Container) {
        $directory = (Resolve-Path -LiteralPath $Path).Path
    }
    elseif (Test-Path -LiteralPath $Path -PathType Leaf) {
        $directory = Split-Path -Parent (Resolve-Path -LiteralPath $Path).Path
    }
    else {
        return $null
    }
    $stamp = Get-BackupSetStamp -Directory $directory
    if (-not $stamp) { return $null }
    return [pscustomobject]@{
        Directory = $directory
        Stamp     = $stamp
        Names     = (Get-BackupArtifactNames -Stamp $stamp)
    }
}

function Get-BackupSetDirectories {
    # Enumerate recovery-set directories in a root, oldest first. Stamps are
    # fixed-width and lexicographically ordered, so name order is time order.
    param([Parameter(Mandatory)] [string] $Root)
    if (-not (Test-Path -LiteralPath $Root -PathType Container)) { return @() }
    return @(Get-ChildItem -LiteralPath $Root -Directory -ErrorAction SilentlyContinue |
        Where-Object { $_.Name -match '^bidb-[0-9]{8}_[0-9]{6}$' } |
        Sort-Object Name)
}

function Resolve-BackupDestinationRoot {
    # Resolve the root a run is published into. Development and test default to
    # the local store, which is created if absent. Production MUST name an
    # already-mounted off-host root (``--offhost`` or MKOBI_BACKUP_OFFHOST_ROOT);
    # a missing mount is refused rather than silently falling back to a local
    # path, because a local fallback is not a backup.
    param(
        [Parameter(Mandatory)] $Target,
        [string] $OffhostRoot
    )

    if ([string]::IsNullOrWhiteSpace($OffhostRoot) -and $env:MKOBI_BACKUP_OFFHOST_ROOT) {
        $OffhostRoot = $env:MKOBI_BACKUP_OFFHOST_ROOT
    }

    $explicit = $Target.Name -eq 'production' -or (-not [string]::IsNullOrWhiteSpace($OffhostRoot))
    $root = if (-not [string]::IsNullOrWhiteSpace($OffhostRoot)) { $OffhostRoot } else { $Target.BackupStore }

    if ([string]::IsNullOrWhiteSpace($root)) {
        Write-Host "Backup refused: the production target requires an off-host backup root." -ForegroundColor Red
        Write-Host "Pass --offhost <mount-path> or set MKOBI_BACKUP_OFFHOST_ROOT to the ops-provisioned encrypted mount." -ForegroundColor Red
        return $null
    }

    $full = [System.IO.Path]::GetFullPath($root)
    if (-not (Test-Path -LiteralPath $full -PathType Container)) {
        if ($explicit) {
            Write-Host "Backup refused: the backup destination is not an available directory: $full" -ForegroundColor Red
            Write-Host "Mount the encrypted off-host backup filesystem at that path before running a production backup." -ForegroundColor Red
            return $null
        }
        New-Item -ItemType Directory -Path $full -Force | Out-Null
    }
    return $full
}

function Publish-BackupSet {
    # Transfer a fully staged set to the destination, re-verify every checksum
    # there, write the COMPLETE marker last, then rename the incoming directory to
    # its final name on the same filesystem. The rename is the atomic publish: a
    # partial or failed transfer leaves only a dot-prefixed incoming directory,
    # never a visible ``bidb-<stamp>`` set.
    param(
        [Parameter(Mandatory)] [string] $SourceDirectory,
        [Parameter(Mandatory)] [string] $DestinationRoot,
        [Parameter(Mandatory)] [string] $Stamp,
        [Parameter(Mandatory)] [string] $Label
    )

    $finalDirectory = Join-Path $DestinationRoot "bidb-$Stamp"
    if (Test-Path -LiteralPath $finalDirectory) {
        Write-Host "Backup failed: a set for run $Stamp already exists at $finalDirectory; refusing to overwrite it." -ForegroundColor Red
        return $false
    }

    $incomingRoot = Join-Path $DestinationRoot $BackupIncomingName
    $incomingDirectory = Join-Path $incomingRoot "bidb-$Stamp"
    $published = $false
    try {
        $null = [System.IO.Directory]::CreateDirectory($incomingRoot)
        if (Test-Path -LiteralPath $incomingDirectory) {
            Remove-Item -LiteralPath $incomingDirectory -Recurse -Force
        }
        $null = [System.IO.Directory]::CreateDirectory($incomingDirectory)

        $names = Get-BackupArtifactNames -Stamp $Stamp
        foreach ($name in @($names.Dump, $names.Globals, $names.Redis, $BackupManifestName)) {
            $source = Join-Path $SourceDirectory $name
            if (-not (Test-Path -LiteralPath $source -PathType Leaf)) {
                Write-Host "Backup failed: staged artefact missing before transfer: $name" -ForegroundColor Red
                return $false
            }
            Copy-Item -LiteralPath $source -Destination (Join-Path $incomingDirectory $name) -Force
        }

        if (-not (Assert-BackupSetChecksums -Directory $incomingDirectory -Label "$Label transfer")) {
            return $false
        }

        $markerPath = Join-Path $incomingDirectory $BackupCompleteMarker
        [System.IO.File]::WriteAllText(
            $markerPath,
            "verified $((Get-Date).ToUniversalTime().ToString('o'))`n",
            [System.Text.UTF8Encoding]::new($false)
        )

        # Same-filesystem directory rename is the atomic publish boundary.
        [System.IO.Directory]::Move($incomingDirectory, $finalDirectory)
        $published = $true
    }
    catch {
        Write-Host "Backup failed: publishing the recovery set failed: $($_.Exception.Message)" -ForegroundColor Red
        return $false
    }
    finally {
        if (Test-Path -LiteralPath $incomingDirectory) {
            Remove-Item -LiteralPath $incomingDirectory -Recurse -Force -ErrorAction SilentlyContinue
        }
        if ($published -and -not (Test-BackupSet -Directory $finalDirectory -Label $Label -Quiet)) {
            Write-Host "Backup failed: the published set did not verify: $finalDirectory" -ForegroundColor Red
            Remove-Item -LiteralPath $finalDirectory -Recurse -Force -ErrorAction SilentlyContinue
            $published = $false
        }
    }
    return $published
}

# The backup entry point. It resolves the destination root before touching
# Compose, so a production run on an unmounted host fails immediately instead of
# capturing a set it cannot publish. Success is one verified, atomically
# published recovery set; every failure arm leaves the store unchanged and makes
# the command exit non-zero so a scheduler or alert receiver can act on it.
function Invoke-Backup {
    $selection = Resolve-BackupTargetSelection -Arguments $Rest
    if (-not $selection) { $global:LASTEXITCODE = 2; return }
    $target = $selection.Profile

    $destinationRoot = Resolve-BackupDestinationRoot -Target $target -OffhostRoot $selection.OffhostRoot
    if (-not $destinationRoot) {
        $global:LASTEXITCODE = 1
        return
    }

    $published = New-VerifiedBackupSet -Target $target -DestinationRoot $destinationRoot
    $global:LASTEXITCODE = if ($published) { 0 } else { 1 }
}

# Stage, verify, checksum, transfer and publish one recovery set. The set is
# built in a private temporary directory, described by a manifest, then published
# through Publish-BackupSet. No path here writes an artefact directly into the
# visible store, so a partial run cannot look like a complete set.
function New-VerifiedBackupSet {
    param(
        [Parameter(Mandatory)] $Target,
        [Parameter(Mandatory)] [string] $DestinationRoot
    )

    $compose = $Target.Compose
    $stamp = Get-Date -Format $BackupStampFormat
    $names = Get-BackupArtifactNames -Stamp $stamp
    $stagingDirectory = Join-Path ([System.IO.Path]::GetTempPath()) `
        ("mkobi-backup-$stamp-$([guid]::NewGuid().ToString('N').Substring(0, 8))")

    Write-Host "Backup target: $($Target.Name) (project $($Target.Project), env $($Target.EnvFile))." -ForegroundColor Cyan
    Write-Host "Destination: $DestinationRoot (run $stamp)" -ForegroundColor Cyan

    try {
        $null = [System.IO.Directory]::CreateDirectory($stagingDirectory)
        Write-Host "Staging the complete set in a private temporary directory: $stagingDirectory" -ForegroundColor DarkGray

        # First artefact: the custom-format database dump.
        $dumpPath = Join-Path $stagingDirectory $names.Dump
        docker compose @compose exec -T db pg_dump -U postgres -d bidb -F c -f /tmp/mkobi.dump
        if ($LASTEXITCODE -ne 0) {
            Write-Host "Backup failed: pg_dump returned $LASTEXITCODE." -ForegroundColor Red
            return $false
        }
        docker compose @compose cp db:/tmp/mkobi.dump $dumpPath
        if ($LASTEXITCODE -ne 0) {
            Write-Host "Backup failed: copying the dump out of the container returned $LASTEXITCODE." -ForegroundColor Red
            return $false
        }
        docker compose @compose exec -T db rm -f /tmp/mkobi.dump
        if ($LASTEXITCODE -ne 0) {
            Write-Host "Backup failed: removing the in-container temp dump returned $LASTEXITCODE." -ForegroundColor Red
            return $false
        }

        # Second artefact: cluster globals (roles + grants), same run stamp.
        $globalsPath = Join-Path $stagingDirectory $names.Globals
        if (-not (Export-ClusterGlobals -Destination $globalsPath -Compose $compose -DbService 'db')) { return $false }

        # Third artefact: the consistent Redis snapshot, same run stamp.
        $redisPath = Join-Path $stagingDirectory $names.Redis
        if (-not (Export-RedisSnapshot -Destination $redisPath -Compose $compose -RedisService 'redis')) { return $false }

        # Reuse the shipped format/size checks on the staged set before it is
        # described by the manifest.
        if (-not (Assert-DumpArtefact -Path $dumpPath -Label 'database dump')) { return $false }
        if (-not (Assert-DumpArtefact -Path $globalsPath -Label 'cluster globals')) { return $false }
        if (-not (Assert-RdbArtefact -Path $redisPath -Label 'redis snapshot')) { return $false }

        $manifest = Write-BackupManifest -Directory $stagingDirectory -Stamp $stamp -TargetName $Target.Name
        if (-not $manifest) { return $false }

        if (-not (Publish-BackupSet -SourceDirectory $stagingDirectory -DestinationRoot $DestinationRoot -Stamp $stamp -Label 'recovery set')) {
            return $false
        }

        $finalDirectory = Join-Path $DestinationRoot "bidb-$stamp"
        Write-Host "Backup published: $finalDirectory (dump + globals + redis, verified by manifest)" -ForegroundColor Green
        Write-Host "The $BackupCompleteMarker marker is present; restore, prune and the RPO age check only consume verified sets." -ForegroundColor Cyan
        return $true
    }
    finally {
        if (Test-Path -LiteralPath $stagingDirectory) {
            Remove-Item -LiteralPath $stagingDirectory -Recurse -Force -ErrorAction SilentlyContinue
        }
    }
}

# Export a consistent Redis snapshot beside the database dump, with the same
# stamp. The snapshot must not be a copy of a file in motion: a plain `cp` of
# /data/dump.rdb while a background save is running captures a torn file that is
# silently unloadable. The mechanism is therefore a forced background save whose
# completion is verified from Redis itself, never from the shell's exit code:
#   - BGSAVE returns immediately, so its exit code says nothing about completion.
#   - Poll INFO persistence for rdb_bgsave_in_progress:0 with
#     rdb_last_bgsave_status:ok, having first observed the save in progress.
#   - Independently, poll LASTSAVE, the unix time of the most recent *successful*
#     save, and require it to advance past the value read before the save was
#     forced. LASTSAVE updates only when the RDB child finishes.
# Either signal is sufficient; the wait is bounded by $RedisSaveTimeoutSec, and a
# save not observed complete fails the backup rather than copying unknown state.
# Taking the snapshot drops nothing and stops nothing: BGSAVE forks and leaves
# the service serving writes. It never uses SHUTDOWN or a blocking SAVE.
function Export-RedisSnapshot {
    param(
        [Parameter(Mandatory)] [string] $Destination,
        [Parameter(Mandatory)] [array] $Compose,
        [Parameter(Mandatory)] [string] $RedisService
    )

    # Every Redis command authenticates with REDISCLI_AUTH sourced from the
    # mounted secret inside the container; no ``-a`` argument and no secret in
    # this process's command line or output.
    $before = ((Invoke-RedisAuthenticated -Compose $Compose -RedisService $RedisService -CliArguments 'LASTSAVE') -join '').Trim()
    if ($LASTEXITCODE -ne 0 -or -not ($before -match '^[0-9]+$')) {
        Write-Host "Backup failed: could not read LASTSAVE from $RedisService (returned $LASTEXITCODE)." -ForegroundColor Red
        return $false
    }

    # A concurrent save is already a save in flight; that is fine, we still wait
    # for it. Any other BGSAVE failure is reported.
    $bgsaveOut = (Invoke-RedisAuthenticated -Compose $Compose -RedisService $RedisService -CliArguments 'BGSAVE') -join ''
    if ($LASTEXITCODE -ne 0 -and $bgsaveOut -notmatch 'already in progress') {
        Write-Host "Backup failed: BGSAVE on $RedisService returned $LASTEXITCODE." -ForegroundColor Red
        return $false
    }

    $deadline = (Get-Date).AddSeconds($RedisSaveTimeoutSec)
    $completed = $false
    $sawInProgress = $false
    $after = $before
    while ((Get-Date) -lt $deadline) {
        $info = (Invoke-RedisAuthenticated -Compose $Compose -RedisService $RedisService -CliArguments 'INFO persistence') -join "`n"
        if ($LASTEXITCODE -ne 0) {
            Write-Host "Backup failed: reading INFO persistence from $RedisService returned $LASTEXITCODE." -ForegroundColor Red
            return $false
        }
        $inProgress = if ($info -match 'rdb_bgsave_in_progress:(\d+)') { $Matches[1] } else { '' }
        $status = if ($info -match 'rdb_last_bgsave_status:(\w+)') { $Matches[1] } else { '' }
        if ($inProgress -eq '1') { $sawInProgress = $true }
        $after = ((Invoke-RedisAuthenticated -Compose $Compose -RedisService $RedisService -CliArguments 'LASTSAVE') -join '').Trim()
        # LASTSAVE has one-second resolution, so an advanced value is definitive
        # but a same-second completion is not. The observed-in-progress-and-then-
        # settled signal covers that case without trusting a stale 'ok'.
        $advanced = ($after -match '^[0-9]+$') -and ([int64]$after -gt [int64]$before)
        $settled  = $sawInProgress -and $inProgress -eq '0' -and $status -eq 'ok'
        if ($advanced -or $settled) { $completed = $true; break }
        Start-Sleep -Milliseconds 500
    }
    if (-not $completed) {
        Write-Host "Backup failed: Redis did not confirm a completed BGSAVE within ${RedisSaveTimeoutSec}s (LASTSAVE $before -> $after). The snapshot was NOT copied." -ForegroundColor Red
        return $false
    }
    Write-Host "Redis BGSAVE completed on $RedisService (LASTSAVE $before -> $after; rdb_bgsave_in_progress:0, rdb_last_bgsave_status:ok)." -ForegroundColor DarkGray

    docker compose @Compose cp "${RedisService}:/data/dump.rdb" $Destination
    if ($LASTEXITCODE -ne 0) {
        Write-Host "Backup failed: copying the Redis snapshot out of the container returned $LASTEXITCODE." -ForegroundColor Red
        return $false
    }
    if (-not (Assert-RdbArtefact -Path $Destination -Label 'redis snapshot')) { return $false }

    # The durable classes this artefact is expected to carry. rq:queue:default is
    # deliberately not asserted: the producer writes through enqueue_job and that
    # key is transient, so its absence is normal, not a defect.
    Write-Host "Redis snapshot durable classes: rq:workers, rq:workers:default, rq:worker:<id>, rq:queues, and the reconciler lease mkobi:reconciler:stale_processing:lease." -ForegroundColor Cyan
    return $true
}

# Emit a run's cluster globals beside the database dump, with the same stamp.
# The file is a role definition - the postgres superuser role and mkobi_app with
# its grants - because roles are cluster-global and a per-database pg_dump does
# not carry them. pg_dumpall supplies the role definitions (including the
# password hash); the grants mirror docker/init-scripts/01-create-app-role.sh,
# which is the authority for mkobi_app's privileges (USAGE on schema public, not
# CREATE - the CREATE form is the test tier's variant in db/starter.py). The
# `:"globals_db"` psql variable in the grants is the same `-v <name>` shape the
# init script uses for `:dbname`, so one artefact loads against the dev database
# and against a rehearsal scratch database alike.
#
# CREATE ROLE has no IF NOT EXISTS, so each role is guarded with a DO block that
# reuses the same "does it already exist?" shape the repo's admin-user bootstrap
# uses (db/starter.py::ensure_admin_user's ON CONFLICT DO NOTHING): a role that
# already exists must not abort the run.
#
# Compose and DbService are parameters because the same export serves the dev
# run (project mkobi, service db) and the test-stack-only rehearsal (project
# mkobi-test, service test-db). Only the dev run writes to ./backups/; the
# rehearsal writes its own throwaway pair.
function Export-ClusterGlobals {
    param(
        [Parameter(Mandatory)] [string] $Destination,
        [Parameter(Mandatory)] [array] $Compose,
        [Parameter(Mandatory)] [string] $DbService
    )

    $script = @'
set -e
pg_dumpall -U postgres --roles-only > /tmp/mkobi-globals.raw.sql
awk '
/^CREATE ROLE / {
  name=$3; sub(/;$/,"",name);
  printf "DO $do$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = %c%s%c) THEN CREATE ROLE %s; END IF; END $do$;\n", 39, name, 39, name;
  next
}
{ print }
END {
  sq = sprintf("%c", 39);
  printf "\n-- mkobi_app grants (source: docker/init-scripts/01-create-app-role.sh; USAGE on schema public)\n";
  print "GRANT CONNECT ON DATABASE :\"globals_db\" TO mkobi_app;";
  print "GRANT USAGE ON SCHEMA public TO mkobi_app;";
  print "GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO mkobi_app;";
  print "GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO mkobi_app;";
  print "ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO mkobi_app;";
  print "ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT USAGE ON SEQUENCES TO mkobi_app;";
  print "-- dashboard_template_releases is read-only for the runtime role (guarded; safe before/after restore).";
  print "DO $release_catalog$ BEGIN IF to_regclass(" sq "public.dashboard_template_releases" sq ") IS NOT NULL THEN EXECUTE " sq "REVOKE INSERT, UPDATE, DELETE, TRUNCATE ON TABLE public.dashboard_template_releases FROM mkobi_app" sq "; EXECUTE " sq "GRANT SELECT ON TABLE public.dashboard_template_releases TO mkobi_app" sq "; END IF; END $release_catalog$;";
}
' /tmp/mkobi-globals.raw.sql > /tmp/mkobi-globals.sql
rm -f /tmp/mkobi-globals.raw.sql
'@

    docker compose @Compose exec -T $DbService sh -c $script
    if ($LASTEXITCODE -ne 0) {
        Write-Host "Backup failed: generating cluster globals returned $LASTEXITCODE." -ForegroundColor Red
        return $false
    }
    docker compose @Compose cp "${DbService}:/tmp/mkobi-globals.sql" $Destination
    if ($LASTEXITCODE -ne 0) {
        Write-Host "Backup failed: copying cluster globals out of the container returned $LASTEXITCODE." -ForegroundColor Red
        return $false
    }
    if (-not (Assert-DumpArtefact -Path $Destination -Label 'cluster globals')) { return $false }
    docker compose @Compose exec -T $DbService rm -f /tmp/mkobi-globals.sql
    if ($LASTEXITCODE -ne 0) {
        Write-Host "Backup failed: removing the in-container globals file returned $LASTEXITCODE." -ForegroundColor Red
        return $false
    }
    return $true
}

# Resolve the shared run stamp from an artefact or set-directory name. Returns
# $null when the name carries no recognised stamp, so the pairing cannot be
# resolved.
function Get-BackupStamp {
    param([Parameter(Mandatory)] [string] $Path)
    $name = Split-Path -Leaf $Path
    if ($name -match '^bidb-([0-9]{8}_[0-9]{6})$') { return $Matches[1] }
    if ($name -match '^bidb-([0-9_]+)\.[A-Za-z.]+$') { return $Matches[1] }
    return $null
}

# Load a run's cluster globals into the dev database. It runs strictly after the
# pg_restore --clean drop phase: the globals artefact is a role definition, and
# the roles own the grants the restore re-issues, so loading it before the
# restore would have it dropped, and loading it against an already-restored
# database is the correct order. Idempotent by construction: guarded CREATE ROLE
# plus GRANT/ALTER DEFAULT PRIVILEGES, which are idempotent in PostgreSQL.
function Invoke-Load-Globals {
    param(
        [Parameter(Mandatory)] [string] $Source,
        [Parameter(Mandatory)] [string] $Database,
        [Parameter(Mandatory)] [array] $Compose
    )
    docker compose @Compose cp $Source db:/tmp/mkobi-globals.sql
    if ($LASTEXITCODE -ne 0) {
        Write-Host "Globals load failed: copying the globals file into the container returned $LASTEXITCODE." -ForegroundColor Red
        return $false
    }
    # The grants file is database-name-agnostic: `:"globals_db"` is resolved here
    # to the database the restore targeted, so the same artefact loads against
    # bidb in production and against a scratch database in rehearsal.
    docker compose @Compose exec -T db psql -U postgres -d $Database -v ON_ERROR_STOP=1 -v "globals_db=$Database" -f /tmp/mkobi-globals.sql
    $loadExit = $LASTEXITCODE
    docker compose @Compose exec -T db rm -f /tmp/mkobi-globals.sql
    if ($loadExit -ne 0) {
        Write-Host "Globals load failed: psql returned $loadExit." -ForegroundColor Red
        return $false
    }
    return $true
}

# Read alembic_version from a database that has just been restored. Reading the
# running database's pre-restore state would report the state the operator
# already had, which is the false comfort this read exists to remove.
function Read-RestoredAlembicRevision {
    param(
        [Parameter(Mandatory)] [array] $Compose,
        [Parameter(Mandatory)] [string] $Database,
        [Parameter(Mandatory)] [string] $Context
    )
    $rev = (docker compose @Compose exec -T db psql -U postgres -d $Database -tAc "SELECT version_num FROM alembic_version LIMIT 1") -join ''
    if ($LASTEXITCODE -ne 0 -or -not $rev) {
        Write-Host "Could not read alembic_version from the restored database ($Context)." -ForegroundColor Red
        return $false
    }
    Write-Host "Restored alembic_version ($Context) = $($rev.Trim()) (read from the restored database)." -ForegroundColor Green
    return $true
}

# The restore target. A restore consumes one published recovery set: the set
# directory, or any file inside it. The set is verified against its manifest and
# COMPLETE marker before a single byte reaches the container, so an incomplete or
# tampered set is refused. The dump is restored with pg_restore --clean, then the
# paired cluster globals are loaded. Every failure arm sets a non-zero status.
function Invoke-Restore {
    $selection = Resolve-BackupTargetSelection -Arguments $Rest
    if (-not $selection) { $global:LASTEXITCODE = 2; return }
    $target = $selection.Profile
    $compose = $target.Compose
    $positional = $selection.Arguments

    if (-not $positional -or -not $positional[0]) {
        Write-Host "Usage: .\Makefile.ps1 restore <set-directory|file.dump> [--target production]" -ForegroundColor Red
        Write-Host "A restore consumes a published recovery set: a 'bidb-<stamp>' directory or any file inside it." -ForegroundColor Red
        $global:LASTEXITCODE = 2
        return
    }

    $set = Resolve-BackupSetPath -Path $positional[0]
    if (-not $set) {
        Write-Host "Error: '$($positional[0])' is not inside a published recovery set." -ForegroundColor Red
        Write-Host "Pass the 'bidb-<stamp>' set directory or a file inside it; an unverified artefact is refused." -ForegroundColor Red
        $global:LASTEXITCODE = 1
        return
    }
    if (-not (Test-BackupSet -Directory $set.Directory -Label "restore set $($set.Stamp)")) {
        $global:LASTEXITCODE = 1
        return
    }

    $source = Join-Path $set.Directory $set.Names.Dump
    $globals = Join-Path $set.Directory $set.Names.Globals
    if (-not (Assert-DumpArtefact -Path $source -Label 'database dump')) { $global:LASTEXITCODE = 1; return }
    if (-not (Assert-DumpArtefact -Path $globals -Label 'cluster globals')) { $global:LASTEXITCODE = 1; return }

    Write-Host "Restore target: $($target.Name) (project $($target.Project), env $($target.EnvFile))." -ForegroundColor Cyan
    Write-Host "Restore set (run $($set.Stamp)): $($set.Names.Dump) + $($set.Names.Globals) (verified against manifest)" -ForegroundColor Cyan

    docker compose @compose cp $source db:/tmp/mkobi-restore.dump
    if ($LASTEXITCODE -ne 0) {
        Write-Host "Restore failed: copying the dump into the container returned $LASTEXITCODE." -ForegroundColor Red
        $global:LASTEXITCODE = 1
        return
    }
    # Load order, printed so the operator reads it while it runs:
    #   1) pg_restore --clean --if-exists  (drop phase, then data)
    #   2) cluster globals                 (roles + grants, strictly after the drop)
    # The globals artefact is a role definition, and the roles own the grants the
    # restore re-issues: loaded before the restore they are dropped by it, loaded
    # after they are correct. The pg_restore exit status is read; --exit-on-error
    # is deliberately not passed (it moves where the tool stops, not whether it
    # reports).
    Write-Host "Cross-tier restore order: Redis first, then this database. The reconciler lease and the RQ queue live in Redis; restoring the database against a stale store is the worse failure." -ForegroundColor Cyan
    Write-Host "Load order: 1) pg_restore --clean (drop phase, then data), 2) cluster globals (roles + grants)." -ForegroundColor Cyan
    docker compose @compose exec -T db pg_restore -U postgres -d bidb --clean --if-exists /tmp/mkobi-restore.dump
    if ($LASTEXITCODE -ne 0) {
        Write-Host "Restore failed: pg_restore returned $LASTEXITCODE." -ForegroundColor Red
        $global:LASTEXITCODE = 1
        return
    }
    if (-not (Invoke-Load-Globals -Source $globals -Database 'bidb' -Compose $compose)) { $global:LASTEXITCODE = 1; return }
    if (-not (Read-RestoredAlembicRevision -Compose $compose -Database 'bidb' -Context "$($target.Name) bidb")) { $global:LASTEXITCODE = 1; return }
    docker compose @compose exec -T db rm -f /tmp/mkobi-restore.dump
    if ($LASTEXITCODE -ne 0) {
        Write-Host "Restore failed: removing the in-container temp dump returned $LASTEXITCODE." -ForegroundColor Red
        $global:LASTEXITCODE = 1
        return
    }
    Write-Host "Restore completed: $($set.Directory) (run $($set.Stamp))" -ForegroundColor Green
    $global:LASTEXITCODE = 0
}

# Rehearsal: prove the restore path works against a database that serves no
# traffic. It runs entirely on the test stack (test-db, project mkobi-test): a
# fresh run sources its dump and its globals from the test cluster, and an
# explicit artefact is paired by its run stamp from ./backups/. It never reads
# or writes the dev database bidb, and it never restores into or drops any
# bidb_test* database. The only database it writes is its own uniquely-named
# scratch database, which is dropped on every exit path, including failure.
#
# It exercises the paired artefacts: a fresh run emits a .dump and its matching
# .globals.sql, and an explicit artefact is paired by its run stamp. A missing
# or mismatched globals file is a reported failure, not an absorbed one.
function Invoke-RehearseRestore {
    # Rehearsal is pinned to its source stack: the test cluster. An operator
    # cannot select production here, so a rehearsal never touches the served
    # database. The option parser keeps the literal 'yes' positional contract.
    $selection = Resolve-BackupTargetSelection -Arguments $Rest -Default 'test' -Allowed @('test')
    if (-not $selection) { $global:LASTEXITCODE = 2; return }
    $target = $selection.Profile
    $compose = $target.Compose
    $positional = $selection.Arguments

    # Explicit operator action. The target is destructive to a scratch database
    # and must not run by accident, so it requires the literal 'yes' argument.
    if (-not $positional -or -not $positional[0] -or $positional[0] -ne 'yes') {
        Write-Host "Usage: .\Makefile.ps1 rehearse-restore yes [set-directory|file.dump]" -ForegroundColor Red
        Write-Host "This rehearses a restore into a throwaway database on the TEST stack." -ForegroundColor Red
        Write-Host "Passing a published recovery set proves both the set and the restore path." -ForegroundColor Red
        Write-Host "Passing 'yes' is the explicit operator action that allows it to run." -ForegroundColor Red
        $global:LASTEXITCODE = 2
        return
    }
    $explicitSource = if ($positional.Count -gt 1) { $positional[1] } else { $null }

    # A fresh run stages its own throwaway set in a private temp directory, so a
    # rehearsal never deposits an unverified artefact in the store. An explicit
    # source must be a published, verified set.
    $stagingDirectory = $null
    if ($explicitSource) {
        $set = Resolve-BackupSetPath -Path $explicitSource
        if (-not $set) {
            Write-Host "Rehearsal failed: '$explicitSource' is not inside a published recovery set." -ForegroundColor Red
            Write-Host "Pass the 'bidb-<stamp>' set directory or a file inside it; an unverified artefact is refused." -ForegroundColor Red
            $global:LASTEXITCODE = 1
            return
        }
        if (-not (Test-BackupSet -Directory $set.Directory -Label "rehearsal set $($set.Stamp)")) {
            $global:LASTEXITCODE = 1
            return
        }
        $runStamp = $set.Stamp
        $artifact = Join-Path $set.Directory $set.Names.Dump
        $globals = Join-Path $set.Directory $set.Names.Globals
    }
    else {
        # Fresh set from the test cluster only: the dump is a read of the test
        # database, nothing is restored into it, and the dev database bidb is
        # never touched.
        $stamp = Get-Date -Format $BackupStampFormat
        $names = Get-BackupArtifactNames -Stamp $stamp
        $stagingDirectory = Join-Path ([System.IO.Path]::GetTempPath()) `
            ("mkobi-rehearse-$stamp-$([guid]::NewGuid().ToString('N').Substring(0, 8))")
        $null = [System.IO.Directory]::CreateDirectory($stagingDirectory)
        $artifact = Join-Path $stagingDirectory $names.Dump
        docker compose @compose exec -T test-db pg_dump -U postgres -d $TestDbName -F c -f /tmp/mkobi-rehearsal.dump
        if ($LASTEXITCODE -ne 0) {
            Write-Host "Rehearsal failed: pg_dump returned $LASTEXITCODE." -ForegroundColor Red
            Remove-Item -LiteralPath $stagingDirectory -Recurse -Force -ErrorAction SilentlyContinue
            $global:LASTEXITCODE = 1
            return
        }
        docker compose @compose cp test-db:/tmp/mkobi-rehearsal.dump $artifact
        if ($LASTEXITCODE -ne 0) {
            Write-Host "Rehearsal failed: copying the fresh dump out returned $LASTEXITCODE." -ForegroundColor Red
            Remove-Item -LiteralPath $stagingDirectory -Recurse -Force -ErrorAction SilentlyContinue
            $global:LASTEXITCODE = 1
            return
        }
        docker compose @compose exec -T test-db rm -f /tmp/mkobi-rehearsal.dump
        if ($LASTEXITCODE -ne 0) {
            Write-Host "Rehearsal failed: removing the in-container temp dump returned $LASTEXITCODE." -ForegroundColor Red
            Remove-Item -LiteralPath $stagingDirectory -Recurse -Force -ErrorAction SilentlyContinue
            $global:LASTEXITCODE = 1
            return
        }
        $globals = Join-Path $stagingDirectory $names.Globals
        if (-not (Export-ClusterGlobals -Destination $globals -Compose $compose -DbService 'test-db')) {
            Remove-Item -LiteralPath $stagingDirectory -Recurse -Force -ErrorAction SilentlyContinue
            $global:LASTEXITCODE = 1
            return
        }
        $runStamp = $stamp
    }

    $scratchDb = "$RehearsalDbPrefix$([guid]::NewGuid().ToString('N').Substring(0, 8))"
    Write-Host "Rehearsal target: $($target.Name) (project $($target.Project)); it never reads or writes production." -ForegroundColor Cyan
    Write-Host "Rehearsing restore of run '$runStamp' into scratch database '$scratchDb'." -ForegroundColor Cyan
    Write-Host "RPO 24h / RTO 4h: this run proves the 4h recovery-time path against a database that serves no traffic." -ForegroundColor Cyan

    $rc = 0
    try {
        if (-not (Assert-DumpArtefact -Path $artifact -Label 'rehearsal dump')) { $rc = 1; return }
        if (-not (Assert-DumpArtefact -Path $globals -Label 'rehearsal globals')) { $rc = 1; return }
        docker compose @compose exec -T test-db psql -U postgres -d postgres -c "CREATE DATABASE `"$scratchDb`""
        if ($LASTEXITCODE -ne 0) {
            Write-Host "Rehearsal failed: creating scratch database returned $LASTEXITCODE." -ForegroundColor Red
            $rc = 1; return
        }

        # Load order across the two artefacts: pg_restore --clean first (drop
        # phase, then data), then the globals (roles + grants) strictly after.
        Write-Host "Load order: 1) pg_restore --clean (drop phase, then data), 2) cluster globals (roles + grants)." -ForegroundColor Cyan

        docker compose @compose cp $artifact test-db:/tmp/mkobi-rehearse.dump
        if ($LASTEXITCODE -ne 0) {
            Write-Host "Rehearsal failed: copying the dump into test-db returned $LASTEXITCODE." -ForegroundColor Red
            $rc = 1; return
        }
        # The corrupted-artefact case lands here: a truncated dump makes
        # pg_restore exit non-zero and the rehearsal reports it. --exit-on-error
        # is deliberately NOT passed; the exit status of pg_restore is the signal.
        docker compose @compose exec -T test-db pg_restore -U postgres -d $scratchDb --clean --if-exists /tmp/mkobi-rehearse.dump
        $restoreExit = $LASTEXITCODE
        docker compose @compose exec -T test-db rm -f /tmp/mkobi-rehearse.dump
        if ($restoreExit -ne 0) {
            Write-Host "Rehearsal failed: pg_restore into scratch database returned $restoreExit." -ForegroundColor Red
            $rc = 1; return
        }

        docker compose @compose cp $globals test-db:/tmp/mkobi-rehearse-globals.sql
        if ($LASTEXITCODE -ne 0) {
            Write-Host "Rehearsal failed: copying the globals into test-db returned $LASTEXITCODE." -ForegroundColor Red
            $rc = 1; return
        }
        docker compose @compose exec -T test-db psql -U postgres -d $scratchDb -v ON_ERROR_STOP=1 -v "globals_db=$scratchDb" -f /tmp/mkobi-rehearse-globals.sql
        $globalsExit = $LASTEXITCODE
        docker compose @compose exec -T test-db rm -f /tmp/mkobi-rehearse-globals.sql
        if ($globalsExit -ne 0) {
            Write-Host "Rehearsal failed: cluster globals load into scratch database returned $globalsExit." -ForegroundColor Red
            $rc = 1; return
        }

        # alembic_version is read from the RESTORED database (the scratch one),
        # never from the dev database, whose state the operator already had.
        $rev = (docker compose @compose exec -T test-db psql -U postgres -d $scratchDb -tAc "SELECT version_num FROM alembic_version LIMIT 1") -join ''
        if ($LASTEXITCODE -ne 0 -or -not $rev) {
            Write-Host "Rehearsal failed: could not read alembic_version from the restored scratch database." -ForegroundColor Red
            $rc = 1; return
        }
        Write-Host "Rehearsal succeeded: restored alembic_version = $($rev.Trim()) (read from the restored database)." -ForegroundColor Green
        Write-Host "RPO 24h (daily backup) / RTO 4h: the restore path completed against a non-serving database." -ForegroundColor Green
    }
    finally {
        # Drop the scratch database on every exit path, including failure. The
        # drop is attempted even when creation failed; IF EXISTS makes it safe.
        docker compose @compose exec -T test-db psql -U postgres -d postgres -c "DROP DATABASE IF EXISTS `"$scratchDb`" WITH (FORCE)" | Out-Null
        if ($LASTEXITCODE -ne 0) {
            Write-Host "Warning: could not drop scratch database '$scratchDb'; remove it manually." -ForegroundColor Yellow
        } else {
            Write-Host "Scratch database '$scratchDb' dropped." -ForegroundColor DarkGray
        }
        if ($stagingDirectory -and (Test-Path -LiteralPath $stagingDirectory)) {
            Remove-Item -LiteralPath $stagingDirectory -Recurse -Force -ErrorAction SilentlyContinue
        }
        $global:LASTEXITCODE = $rc
    }
}

# Restore the Redis volume from a published recovery set. This is a file
# replacement, so Redis must be stopped first: loading an RDB happens only at
# startup, and a live server would overwrite the staged file on its next save. It
# is an explicit, separately-invoked operation - never part of rehearse-restore -
# that refuses while redis is up and requires the literal 'yes' plus the set (or a
# file inside it). The set is verified against its manifest before the RDB is
# used, and a database .dump can never be selected. Every failure arm sets a
# non-zero status.
function Invoke-RestoreRedis {
    $selection = Resolve-BackupTargetSelection -Arguments $Rest
    if (-not $selection) { $global:LASTEXITCODE = 2; return }
    $target = $selection.Profile
    $compose = $target.Compose
    $positional = $selection.Arguments

    if (-not $positional -or $positional.Count -lt 2 -or $positional[0] -ne 'yes') {
        Write-Host "Usage: .\Makefile.ps1 restore-redis yes <set-directory|file.redis.rdb> [--target production]" -ForegroundColor Red
        Write-Host "This replaces the Redis data volume from a published recovery set. Redis must be stopped first." -ForegroundColor Red
        Write-Host "Passing 'yes' is the explicit operator action that allows it to run." -ForegroundColor Red
        $global:LASTEXITCODE = 2
        return
    }

    $set = Resolve-BackupSetPath -Path $positional[1]
    if (-not $set) {
        Write-Host "Redis restore failed: '$($positional[1])' is not inside a published recovery set." -ForegroundColor Red
        Write-Host "Pass the 'bidb-<stamp>' set directory or a file inside it; an unverified artefact is refused." -ForegroundColor Red
        $global:LASTEXITCODE = 1
        return
    }
    if (-not (Test-BackupSet -Directory $set.Directory -Label "redis restore set $($set.Stamp)")) {
        $global:LASTEXITCODE = 1
        return
    }

    $source = Join-Path $set.Directory $set.Names.Redis
    $leaf = $set.Names.Redis

    # The service must be stopped: a running redis holds the volume open and
    # would ignore or overwrite the staged file. Refuse plainly rather than
    # producing a silent no-op.
    $running = (docker compose @compose ps --status running --services) -join "`n"
    if ($running -match '(?m)^redis$') {
        Write-Host "Redis restore refused: the 'redis' service is running." -ForegroundColor Red
        Write-Host "An RDB is loaded only at startup, and a live server would overwrite the staged file on its next save." -ForegroundColor Red
        Write-Host "Stop it first, e.g. .\Makefile.ps1 down, then re-run this target." -ForegroundColor Red
        $global:LASTEXITCODE = 1
        return
    }

    if (-not (Assert-RdbArtefact -Path $source -Label 'redis restore artefact')) { $global:LASTEXITCODE = 1; return }

    Write-Host "Redis restore target: $($target.Name) (project $($target.Project), env $($target.EnvFile))." -ForegroundColor Cyan
    Write-Host "Cross-tier restore order: Redis first, then the database. The reconciler lease and the RQ queue live in Redis; restoring the database against a stale store is the worse failure." -ForegroundColor Cyan
    Write-Host "Redis restore will load artefact: $leaf (verified against manifest)" -ForegroundColor Cyan

    docker compose @compose cp $source redis:/data/dump.rdb
    if ($LASTEXITCODE -ne 0) {
        Write-Host "Redis restore failed: staging the snapshot into the stopped container returned $LASTEXITCODE." -ForegroundColor Red
        $global:LASTEXITCODE = 1
        return
    }

    docker compose @compose start redis
    if ($LASTEXITCODE -ne 0) {
        Write-Host "Redis restore failed: starting redis to load the snapshot returned $LASTEXITCODE." -ForegroundColor Red
        $global:LASTEXITCODE = 1
        return
    }
    $deadline = (Get-Date).AddSeconds($RedisSaveTimeoutSec)
    $ready = $false
    while ((Get-Date) -lt $deadline) {
        Invoke-RedisAuthenticated -Compose $DevCompose -RedisService 'redis' -CliArguments 'PING' | Out-Null
        if ($LASTEXITCODE -eq 0) { $ready = $true; break }
        Start-Sleep -Milliseconds 500
    }
    if (-not $ready) {
        Write-Host "Redis restore failed: redis did not answer PING within ${RedisSaveTimeoutSec}s." -ForegroundColor Red
        $global:LASTEXITCODE = 1
        return
    }
    Write-Host "Redis restore completed: $leaf loaded into the redis volume." -ForegroundColor Green
    Write-Host "Redis durable classes loaded: rq:workers, rq:workers:default, rq:worker:<id>, rq:queues, and the reconciler lease mkobi:reconciler:stale_processing:lease." -ForegroundColor Cyan
    $global:LASTEXITCODE = 0
}

# Prune verified recovery sets subject to retention. Unverified or unmarked
# directories are never deleted: only a set that verifies against its manifest is
# a known-good backup, and the most recent known-good set is always kept even
# when it is older than the retention window, so a broken schedule cannot leave
# the store empty.
function Invoke-PruneBackupSets {
    param(
        [Parameter(Mandatory)] [string] $Root,
        [int] $RetentionDays = $BackupRetentionDays
    )

    $verified = [System.Collections.Generic.List[object]]::new()
    foreach ($set in (Get-BackupSetDirectories -Root $Root)) {
        if (Test-BackupSet -Directory $set.FullName -Label "set $($set.Name)" -Quiet) {
            $verified.Add($set)
        }
        else {
            Write-Host "Skipping unverified set (kept): $($set.Name)" -ForegroundColor Yellow
        }
    }
    if ($verified.Count -eq 0) {
        Write-Host "No verified backup sets to prune." -ForegroundColor DarkGray
        return 0
    }

    $mostRecent = $verified[$verified.Count - 1]
    $cutoff = (Get-Date).AddDays(-$RetentionDays)
    $failed = $false
    foreach ($set in $verified) {
        if ($set.FullName -eq $mostRecent.FullName) {
            Write-Host "Keeping most recent known-good set: $($set.Name)" -ForegroundColor DarkGray
            continue
        }
        $stamp = Get-BackupSetStamp -Directory $set.FullName
        $created = if ($stamp) { ConvertFrom-BackupStamp -Stamp $stamp } else { $null }
        if (-not $created -or $created -ge $cutoff) { continue }
        try {
            Remove-Item -LiteralPath $set.FullName -Recurse -Force
            Write-Host "Pruned old verified backup set: $($set.Name)" -ForegroundColor Yellow
        }
        catch {
            Write-Host "Prune failed for $($set.Name): $($_.Exception.Message)" -ForegroundColor Red
            $failed = $true
        }
    }
    if ($failed) { return 1 }
    return 0
}

function Invoke-PruneBackups {
    $selection = Resolve-BackupTargetSelection -Arguments $Rest
    if (-not $selection) { $global:LASTEXITCODE = 2; return }
    $target = $selection.Profile

    $root = Resolve-BackupDestinationRoot -Target $target -OffhostRoot $selection.OffhostRoot
    if (-not $root) {
        $global:LASTEXITCODE = 1
        return
    }
    if (-not (Test-Path -LiteralPath $root -PathType Container)) {
        Write-Host "No backup store found at $root; nothing to prune." -ForegroundColor Yellow
        $global:LASTEXITCODE = 0
        return
    }

    $global:LASTEXITCODE = Invoke-PruneBackupSets -Root $root
}

# RPO age check. It reports the age of the most recent COMPLETE, verified set in
# the resolved root and fails when that set is absent or older than the 24-hour
# recovery-point objective. This is the signal an operator's alert receiver wires
# to; it reads only the filesystem, so CI can point it at a temp directory with
# --offhost and exercise both the fresh and stale cases without a real mount.
function Invoke-BackupAgeCheck {
    $selection = Resolve-BackupTargetSelection -Arguments $Rest
    if (-not $selection) { $global:LASTEXITCODE = 2; return }
    $target = $selection.Profile

    $limitHours = $BackupRpoHours
    $arguments = @($selection.Arguments)
    for ($index = 0; $index -lt $arguments.Count; $index++) {
        if ($arguments[$index] -eq '--max-age-hours' -or $arguments[$index] -eq '-MaxAgeHours') {
            if ($index + 1 -ge $arguments.Count) {
                Write-Host "RPO_CHECK=ERROR reason=usage detail=--max-age-hours needs a number" -ForegroundColor Red
                $global:LASTEXITCODE = 2
                return
            }
            $parsed = 0
            if (-not [int]::TryParse([string]$arguments[$index + 1], [ref]$parsed) -or $parsed -le 0) {
                Write-Host "RPO_CHECK=ERROR reason=usage detail=--max-age-hours must be a positive integer" -ForegroundColor Red
                $global:LASTEXITCODE = 2
                return
            }
            $limitHours = $parsed
            $index++
            continue
        }
        Write-Host "RPO check failed: unknown argument '$($arguments[$index])'." -ForegroundColor Red
        $global:LASTEXITCODE = 2
        return
    }

    $root = Resolve-BackupDestinationRoot -Target $target -OffhostRoot $selection.OffhostRoot
    if (-not $root) {
        Write-Host "RPO_CHECK=STALE reason=destination_unavailable root=(unresolved)" -ForegroundColor Red
        $global:LASTEXITCODE = 1
        return
    }

    $newest = $null
    $newestCreated = $null
    foreach ($set in (Get-BackupSetDirectories -Root $root)) {
        if (-not (Test-BackupSet -Directory $set.FullName -Label "rpo set $($set.Name)" -Quiet)) { continue }
        $stamp = Get-BackupSetStamp -Directory $set.FullName
        $created = if ($stamp) { ConvertFrom-BackupStamp -Stamp $stamp } else { $null }
        if (-not $created) { continue }
        if (-not $newest -or $created -gt $newestCreated) {
            $newest = $set
            $newestCreated = $created
        }
    }

    if (-not $newest) {
        Write-Host "RPO_CHECK=STALE reason=missing root=$root" -ForegroundColor Red
        Write-Host "No complete verified set was found. A successful backup must publish one before the RPO signal can pass." -ForegroundColor Red
        $global:LASTEXITCODE = 1
        return
    }

    $ageHours = ((Get-Date) - $newestCreated).TotalHours
    $ageText = [math]::Round($ageHours, 2)
    if ($ageHours -gt $limitHours) {
        Write-Host "RPO_CHECK=STALE set=$($newest.Name) age_hours=$ageText limit_hours=$limitHours" -ForegroundColor Red
        Write-Host "The most recent verified set is older than the ${limitHours}-hour RPO; the backup schedule has missed or failed to publish." -ForegroundColor Red
        $global:LASTEXITCODE = 1
        return
    }

    Write-Host "RPO_CHECK=OK set=$($newest.Name) age_hours=$ageText limit_hours=$limitHours" -ForegroundColor Green
    $global:LASTEXITCODE = 0
}

# ---------------------------------------------------------------------------
# Host-native
# ---------------------------------------------------------------------------

function Invoke-UvSync {
    Push-Location -LiteralPath $CheckoutRoot
    try {
        uv sync --frozen
    }
    finally {
        Pop-Location
    }
}

function Invoke-FeInstall {
    npm --prefix (Join-Path $CheckoutRoot 'frontend') ci
}

function Invoke-Open {
    $pairs = Read-EnvPairs -Path $EnvFile
    $port = if ($Stack.Isolated) {
        [string]$Stack.Ports['Frontend']
    }
    elseif ($pairs.Contains('FRONTEND_HOST_PORT') -and $pairs['FRONTEND_HOST_PORT']) {
        [string]$pairs['FRONTEND_HOST_PORT']
    }
    else {
        '5173'
    }
    Start-Process "http://localhost:$port"
}

# ---------------------------------------------------------------------------
# Diagnostics and cleanup
# ---------------------------------------------------------------------------

function Invoke-Config {
    if ($Stack.Isolated) {
        docker compose @DevCompose config --no-interpolate
    }
    else {
        docker compose @DevCompose config
    }
}

function Invoke-ConfigTest {
    docker compose @TestCompose config
}

function Invoke-Doctor {
    $mode = if ($Stack.Isolated) { 'isolated worktree' } else { 'normal checkout' }
    $ports = Get-EffectivePorts
    Write-Host "Checkout: $CheckoutRoot ($mode)"
    Write-Host "Ports: app $($ports['App']), db $($ports['DevDb']), frontend $($ports['Frontend']), test-db $($ports['TestDb']), test-redis $($ports['TestRedis']), test-app $($ports['TestApp'])"
    docker version --format '{{.Server.Version}}'
    docker compose version
    Write-Host "PowerShell: $($PSVersionTable.PSVersion)"
    Write-Host "Dev project: $DevProject (services below)"
    docker compose @DevCompose config --services
    Write-Host "Test project: $TestProject (services below)"
    docker compose @TestCompose config --services
}

function Invoke-CleanupCompose {
    # Run one teardown compose child with a clean Compose environment: inherited
    # profiles and extra env files are cleared so an ambient shell cannot expand
    # the model, and the supplied environment (deterministic placeholders for
    # acceptance) is restored in `finally`. Returns the exit code and output
    # without echoing credentials.
    param(
        [string[]] $Compose,
        [string[]] $Arguments,
        $Environment = @{}
    )
    $keys = @('COMPOSE_PROFILES', 'COMPOSE_ENV_FILES')
    foreach ($key in $Environment.Keys) {
        if ($keys -notcontains $key) { $keys += $key }
    }
    $saved = @{}
    foreach ($key in $keys) {
        $saved[$key] = [System.Environment]::GetEnvironmentVariable($key, 'Process')
    }
    $output = @()
    $exitCode = 1
    try {
        [System.Environment]::SetEnvironmentVariable('COMPOSE_PROFILES', '', 'Process')
        [System.Environment]::SetEnvironmentVariable('COMPOSE_ENV_FILES', '', 'Process')
        foreach ($key in $Environment.Keys) {
            [System.Environment]::SetEnvironmentVariable($key, [string]$Environment[$key], 'Process')
        }
        $output = @(& docker compose @Compose @Arguments 2>&1)
        $exitCode = $LASTEXITCODE
    }
    catch {
        $output = @($_.Exception.Message)
        $exitCode = 1
    }
    finally {
        foreach ($key in $keys) {
            [System.Environment]::SetEnvironmentVariable($key, $saved[$key], 'Process')
        }
    }
    return [ordered]@{ ExitCode = $exitCode; Output = @($output) }
}

function Get-ComposeProjectResourceState {
    # Read-only, label-based resource probe for one Compose project. Returns
    # 'found', 'absent' or 'probe-failed'. A non-zero Docker exit or error is
    # never treated as 'absent'. Owned images count as resources so a checkout
    # whose containers were already torn down still gets scoped image cleanup.
    param([string] $Project)
    try {
        $containers = @(& docker ps -aq --filter "label=com.docker.compose.project=$Project" 2>$null | Where-Object { $_ })
        if ($LASTEXITCODE -ne 0) { return 'probe-failed' }
        $networks = @(& docker network ls -q --filter "label=com.docker.compose.project=$Project" 2>$null | Where-Object { $_ })
        if ($LASTEXITCODE -ne 0) { return 'probe-failed' }
        $volumes = @(& docker volume ls -q --filter "label=com.docker.compose.project=$Project" 2>$null | Where-Object { $_ })
        if ($LASTEXITCODE -ne 0) { return 'probe-failed' }
        $images = @(& docker image ls -q --filter "label=com.docker.compose.project=$Project" 2>$null | Where-Object { $_ })
        if ($LASTEXITCODE -ne 0) { return 'probe-failed' }
    }
    catch {
        return 'probe-failed'
    }
    if ($containers.Count -gt 0 -or $networks.Count -gt 0 -or $volumes.Count -gt 0 -or $images.Count -gt 0) { return 'found' }
    return 'absent'
}

function Get-AcceptanceStagingVolumeState {
    # The external staging volume ignores the Compose project prefix, so it is
    # located by its exact derived name. Returns 'present', 'absent' or
    # 'probe-failed'; a failed list is never read as 'absent'.
    param([string] $Name)
    try {
        $present = @(& docker volume ls -q --filter "name=$Name" 2>$null | Where-Object { $_ -eq $Name })
        if ($LASTEXITCODE -ne 0) { return 'probe-failed' }
    }
    catch {
        return 'probe-failed'
    }
    if ($present.Count -gt 0) { return 'present' }
    return 'absent'
}

function Invoke-ProjectCleanup {
    # Teardown one checkout-owned project. `clean` removes containers and
    # networks through the scoped Compose down plan and never removes volumes;
    # `fullclean` uses the declarative scoped plan (down --rmi local without
    # `-v`), removes explicit owned tagged images through the fallback, removes
    # project-owned volumes according to the scope disposition (primary keeps
    # protected persistent volumes; isolated scope treats declared project
    # volumes as environment-owned disposable), and keeps the label-guarded
    # external staging volume contract intact. A project with no resources is
    # skipped and reported, never failed. The dev project's abandoned Compose
    # Watch client is stopped through the stateless process helper
    # independently of the Docker resource probe, and a failed stop is recorded
    # as a project failure.
    param(
        [string] $Name,
        [string] $Project,
        [string[]] $Compose = @(),
        [string[]] $DownArguments = @('--remove-orphans'),
        [string[]] $ProfileArguments = @(),
        [string] $ProjectKind = '',
        [string] $RequiredEnvFile = '',
        [switch] $Acceptance,
        [switch] $RemoveExternalStaging,
        [switch] $RemoveImages,
        [switch] $RemoveDisposableVolumes,
        [ValidateSet('primary', 'isolated')][string] $VolumeScope = 'primary'
    )
    $result = [ordered]@{ Name = $Name; Result = 'nothing to remove'; Failed = $false }
    $watchStopped = 0
    $watchFailed = $false
    if ($ProjectKind -eq 'dev') {
        $watchResult = Stop-DevComposeWatch -Project $Project
        $watchStopped = [int]$watchResult.Stopped
        $watchFailed = [bool]$watchResult.Failed
    }
    $state = Get-ComposeProjectResourceState -Project $Project
    if ($state -eq 'probe-failed') {
        Write-Host "  $Name`: resource probe failed; nothing was removed for it." -ForegroundColor Red
        $result.Result = 'failed (probe failed)'
        $result.Failed = $true
        return $result
    }
    $stagingName = $null
    $stagingState = 'absent'
    if ($Acceptance) {
        $stagingName = Get-AcceptanceStagingVolumeName
        $stagingState = Get-AcceptanceStagingVolumeState -Name $stagingName
        if ($stagingState -eq 'probe-failed') {
            Write-Host "  $Name`: staging volume probe failed; nothing was removed for it." -ForegroundColor Red
            $result.Result = 'failed (staging volume probe failed)'
            $result.Failed = $true
            return $result
        }
    }
    $didWork = $false
    if ($state -eq 'found') {
        if ($RequiredEnvFile -and -not (Test-Path -LiteralPath $RequiredEnvFile)) {
            Write-Host "  $Name`: teardown requires the tracked environment template '$RequiredEnvFile', which is missing." -ForegroundColor Red
            $result.Result = 'failed (missing .env.example)'
            $result.Failed = $true
            return $result
        }
        if ($Acceptance) {
            $exitCode = Invoke-AcceptanceComposeTeardown -DownArguments $DownArguments
        }
        else {
            $composeWithProfiles = @($Compose)
            $composeWithProfiles += @($ProfileArguments)
            $composeResult = Invoke-CleanupCompose -Compose $composeWithProfiles -Arguments (@('down') + @($DownArguments))
            $composeResult.Output | ForEach-Object { Write-Host "  $_" }
            $exitCode = $composeResult.ExitCode
        }
        if ($exitCode -ne 0) {
            Write-Host "  $Name`: teardown failed (exit $exitCode)." -ForegroundColor Red
            $result.Result = "failed (exit $exitCode)"
            $result.Failed = $true
            return $result
        }
        $didWork = $true
    }
    if ($Acceptance -and $RemoveExternalStaging -and $stagingState -eq 'present') {
        if (-not (Remove-AcceptanceStagingVolume -Name $stagingName)) {
            $result.Result = 'failed (staging volume preserved)'
            $result.Failed = $true
            return $result
        }
        $didWork = $true
    }
    if ($didWork -and $RemoveImages -and -not $Acceptance) {
        $config = Get-DockerLifecycleConfig
        $allowedServices = @()
        if ($ProjectKind -and $config['compose']['cleanup_services'].Contains($ProjectKind)) {
            $allowedServices = @($config['compose']['cleanup_services'][$ProjectKind] | ForEach-Object { [string]$_ })
        }
        $fallback = Invoke-OwnedImageFallbackCleanup -Config $config -Project $Project -Compose $Compose -ProfileArguments $ProfileArguments -AllowedServices $allowedServices
        if (-not $fallback.Ok) {
            Write-Host "  $Name`: explicit owned-tag image cleanup failed." -ForegroundColor Red
            $result.Result = 'failed (owned image cleanup)'
            $result.Failed = $true
            return $result
        }
        if (@($fallback.Removed).Count -gt 0) { $didWork = $true }
    }
    if ($didWork -and $RemoveDisposableVolumes) {
        $config = Get-DockerLifecycleConfig
        $volumeResult = Remove-DisposableProjectVolumes -Config $config -Project $Project -Scope $VolumeScope
        if (-not $volumeResult.Ok) {
            Write-Host "  $Name`: volume cleanup failed." -ForegroundColor Red
            $result.Result = 'failed (volume cleanup)'
            $result.Failed = $true
            return $result
        }
        if (@($volumeResult.Removed).Count -gt 0) { $didWork = $true }
    }
    if ($watchFailed) {
        Write-Host "  $Name`: Compose Watch client could not be stopped." -ForegroundColor Red
        $result.Result = 'failed (watch stop)'
        $result.Failed = $true
        return $result
    }
    if ($didWork -or $watchStopped -gt 0) { $result.Result = 'removed' }
    return $result
}

function Write-CleanupResults {
    # Print one named result line per project and set the aggregate exit code:
    # 0 when every project succeeded, 1 naming the failed project(s) otherwise.
    param([object[]] $Results)
    $failed = @()
    foreach ($entry in $Results) {
        $colour = if ($entry.Failed) { 'Red' } else { 'Green' }
        Write-Host "$($entry.Name): $($entry.Result)" -ForegroundColor $colour
        if ($entry.Failed) { $failed += $entry.Name }
    }
    if ($failed.Count -gt 0) {
        Write-Host "cleanup failed: $($failed -join ', ')" -ForegroundColor Red
        $global:LASTEXITCODE = 1
        return $false
    }
    $global:LASTEXITCODE = 0
    return $true
}

function Invoke-Clean {
    $config = Get-DockerLifecycleConfig
    $devPlan = Get-ScopedCleanupPlan -Config $config -ProjectKind 'dev'
    $testPlan = Get-ScopedCleanupPlan -Config $config -ProjectKind 'test'
    $acceptancePlan = Get-ScopedCleanupPlan -Config $config -ProjectKind 'acceptance'
    $run = {
        $localResults = @()
        $localResults += Invoke-ProjectCleanup -Name 'dev' -Project $DevProject -Compose $DevCleanupCompose -DownArguments $devPlan.DownArguments -ProfileArguments $devPlan.ProfileArguments -ProjectKind 'dev' -RequiredEnvFile $DevExampleEnvFile
        $localResults += Invoke-ProjectCleanup -Name 'test' -Project $TestProject -Compose $TestCleanupCompose -DownArguments $testPlan.DownArguments -ProfileArguments $testPlan.ProfileArguments -ProjectKind 'test' -RequiredEnvFile $DevExampleEnvFile
        $localResults += Invoke-ProjectCleanup -Name 'acceptance' -Project $AcceptanceProject -DownArguments $acceptancePlan.DownArguments -ProfileArguments $acceptancePlan.ProfileArguments -ProjectKind 'acceptance' -Acceptance
        return $localResults
    }
    $results = @(Invoke-WithLifecycleLock -Config $config -CheckoutRoot $CheckoutRoot -Name 'docker-cleanup' -Action $run)
    $null = Write-CleanupResults -Results $results
}

# ---------------------------------------------------------------------------
# Worktree removal guard and integration evidence
# ---------------------------------------------------------------------------
#
# A manager's own removal menu deletes the worktree directory without reading
# Git, so a clean checkout can be removed while its branch still holds unmerged
# commits. These helpers make the Makefile workflow the safe path: integration
# is proven before teardown and recorded outside the worktree (a shared Git ref
# plus a JSON record under the primary checkout) so the proof survives removal.
# Managers keep the branch after removal; `worktree-purge` deletes it afterwards.

function Get-MainWorktreeRoot {
    # The primary worktree is the first `worktree <path>` record Git prints.
    param([string] $Root)
    $lines = & git -C $Root worktree list --porcelain 2>$null
    if ($LASTEXITCODE -ne 0) { return $null }
    foreach ($line in $lines) {
        $entry = ([string]$line).Trim()
        if ($entry -like 'worktree *') {
            return $entry.Substring('worktree '.Length).Trim()
        }
    }
    return $null
}

function ConvertTo-IntegrationEvidenceKey {
    # A branch name may contain `/`, which cannot be a single ref or file name.
    param([string] $Branch)
    return ($Branch -replace '/', '-')
}

function Test-WorktreeProtectedBranch {
    # Protected branches come from the declarative lifecycle policy when the
    # engine is available; the preserved evidence branch always stays protected.
    param([string] $Branch)
    if (-not $Branch) { return $false }
    if ($Branch -ceq 'worktree/mkobi-lucky-circuit-68f39df0') { return $true }
    $config = Get-DockerLifecycleConfig -Optional
    if ($config) {
        foreach ($pattern in @($config['ownership']['protected_branches'])) {
            if ($Branch -like [string]$pattern) { return $true }
        }
        return $false
    }
    return ($Branch -ceq 'main' -or $Branch -ceq $IntegrationBranch -or $Branch -like 'codex/*')
}

function Write-WorktreeReadinessEvidence {
    # Persist preparation readiness under its own identity, outside the worktree.
    # A readiness ref or record is never an integration proof.
    param(
        [string] $Root,
        [string] $Branch,
        [string] $SourceTip,
        [string] $BaseRef,
        [string] $BaseTip
    )
    $key = ConvertTo-IntegrationEvidenceKey -Branch $Branch
    $refName = "refs/mkobi/ready/$key"
    $mainRoot = Get-MainWorktreeRoot -Root $Root
    if (-not $mainRoot) { throw 'Could not resolve the primary worktree for readiness evidence.' }
    $directory = Join-Path $mainRoot '.ai/tmp/worktree-readiness-evidence'
    if (Test-Path -LiteralPath $directory -PathType Leaf) {
        throw "Readiness evidence path '$directory' is not a directory."
    }
    New-Item -ItemType Directory -Force -Path $directory | Out-Null
    $record = [ordered]@{
        branch      = $Branch
        source_tip  = $SourceTip
        base_ref    = $BaseRef
        base_tip    = $BaseTip
        check       = 'passed'
        test        = 'passed'
        recorded_at = (Get-Date).ToUniversalTime().ToString('o')
    }
    $path = Join-Path $directory "$key.json"
    $temp = "$path.tmp"
    $record | ConvertTo-Json -Depth 4 | Set-Content -LiteralPath $temp -Encoding utf8
    & git -C $Root update-ref $refName $SourceTip
    if ($LASTEXITCODE -ne 0) {
        Remove-Item -LiteralPath $temp -Force -ErrorAction SilentlyContinue
        throw "Could not record readiness ref '$refName'."
    }
    try {
        Move-Item -LiteralPath $temp -Destination $path -Force
    }
    catch {
        & git -C $Root update-ref -d $refName
        Remove-Item -LiteralPath $temp -Force -ErrorAction SilentlyContinue
        throw
    }
    $short = if ($SourceTip.Length -gt 12) { $SourceTip.Substring(0, 12) } else { $SourceTip }
    Write-Host "Recorded readiness evidence: $refName -> $short"
}

function Get-WorktreeIntegrationEvidence {
    # Return the recorded evidence only when the ref and the JSON agree; a
    # partial or unreadable record counts as no evidence.
    param([string] $Root, [string] $Branch)
    if (-not $Branch) { return $null }
    $key = ConvertTo-IntegrationEvidenceKey -Branch $Branch
    $refName = "refs/mkobi/integrated/$key"
    $refTip = & git -C $Root rev-parse --verify --quiet $refName 2>$null
    if ($LASTEXITCODE -ne 0 -or -not $refTip) { return $null }
    $mainRoot = Get-MainWorktreeRoot -Root $Root
    if (-not $mainRoot) { return $null }
    $path = Join-Path (Join-Path $mainRoot '.ai/tmp/worktree-integration') "$key.json"
    if (-not (Test-Path -LiteralPath $path)) { return $null }
    try {
        $record = Get-Content -LiteralPath $path -Raw -ErrorAction Stop | ConvertFrom-Json -ErrorAction Stop
    }
    catch {
        return $null
    }
    return [ordered]@{
        Ref          = ([string]$refTip).Trim()
        SourceTip    = [string]$record.source_tip
        Target       = [string]$record.target
        TargetBefore = [string]$record.target_before
        TargetAfter  = [string]$record.target_after
        Path         = $path
    }
}

function Write-WorktreeIntegrationEvidence {
    # Persist the exact source tip and the target movement outside the worktree.
    param(
        [string] $Root,
        [string] $Branch,
        [string] $Target,
        [string] $SourceTip,
        [string] $TargetBefore,
        [string] $TargetAfter
    )
    $key = ConvertTo-IntegrationEvidenceKey -Branch $Branch
    $refName = "refs/mkobi/integrated/$key"
    & git -C $Root update-ref $refName $SourceTip
    if ($LASTEXITCODE -ne 0) { throw "Could not record integration ref '$refName'." }

    $mainRoot = Get-MainWorktreeRoot -Root $Root
    if (-not $mainRoot) { throw 'Could not resolve the primary worktree for integration evidence.' }
    $directory = Join-Path $mainRoot '.ai/tmp/worktree-integration'
    New-Item -ItemType Directory -Force -Path $directory | Out-Null
    $record = [ordered]@{
        branch        = $Branch
        source_tip    = $SourceTip
        target        = $Target
        target_before = $TargetBefore
        target_after  = $TargetAfter
        recorded_at   = (Get-Date).ToUniversalTime().ToString('o')
    }
    # Write to a temporary name and move, so a crash never leaves a partial record.
    $path = Join-Path $directory "$key.json"
    $temp = "$path.tmp"
    $record | ConvertTo-Json -Depth 4 | Set-Content -LiteralPath $temp -Encoding utf8
    Move-Item -LiteralPath $temp -Destination $path -Force
    $short = if ($SourceTip.Length -gt 12) { $SourceTip.Substring(0, 12) } else { $SourceTip }
    Write-Host "Recorded integration evidence: $refName -> $short"
}

function Get-RemoteDefaultBranchRef {
    # The remote default branch is a Git fact read from the symbolic ref
    # refs/remotes/origin/HEAD and is declared nowhere a second time. This is a
    # read: it never fetches, writes or guesses a local branch.
    param([string] $Root)
    $symbolic = & git -C $Root symbolic-ref --quiet refs/remotes/origin/HEAD 2>$null
    if ($LASTEXITCODE -ne 0 -or -not $symbolic) { return $null }
    $ref = ([string]$symbolic).Trim()
    & git -C $Root show-ref --verify --quiet $ref
    if ($LASTEXITCODE -ne 0) { return $null }
    return $ref
}

function Test-WorktreeIntegrated {
    # Integrated when recorded evidence matches the current tip, when the tip
    # is already an ancestor of the default integration branch, or when the tip
    # is contained in the fetched remote default branch.
    param([string] $Root, [string] $Branch, [string] $Tip)
    $evidence = Get-WorktreeIntegrationEvidence -Root $Root -Branch $Branch
    if ($evidence -and $evidence.Ref -eq $Tip -and $evidence.SourceTip -eq $Tip) {
        return $true
    }
    $integrationRef = "refs/heads/$IntegrationBranch"
    & git -C $Root show-ref --verify --quiet $integrationRef
    if ($LASTEXITCODE -eq 0) {
        & git -C $Root merge-base --is-ancestor $Tip $integrationRef
        if ($LASTEXITCODE -eq 0) { return $true }
    }
    $remoteDefaultRef = Get-RemoteDefaultBranchRef -Root $Root
    if ($remoteDefaultRef) {
        & git -C $Root merge-base --is-ancestor $Tip $remoteDefaultRef
        if ($LASTEXITCODE -eq 0) { return $true }
    }
    return $false
}

function Assert-WorktreeCleanupAllowed {
    # A linked worktree may only be torn down when it has no uncommitted changes
    # and its tip is demonstrably integrated. This runs before any Docker query,
    # so an unmerged worktree is preserved, and `--allow-unmerged` is the
    # explicit override for abandoning one.
    param([string[]] $Argv)
    if (-not ($Argv -contains '--worktree-only')) { return $true }
    if (-not $Stack.LinkedWorktree) { return $true }
    if ($Argv -contains '--allow-unmerged') { return $true }

    $branch = & git -C $CheckoutRoot branch --show-current
    if ($LASTEXITCODE -ne 0) { $branch = $null }
    $changes = & git -C $CheckoutRoot status --porcelain --untracked-files=normal
    if ($LASTEXITCODE -ne 0) {
        Write-Host 'Aborted: could not read this worktree''s Git status.' -ForegroundColor Red
        return $false
    }
    if ($changes) {
        Write-Host 'Aborted: this worktree has uncommitted changes. Commit or discard them before cleanup.' -ForegroundColor Red
        return $false
    }
    $tip = & git -C $CheckoutRoot rev-parse HEAD
    if ($LASTEXITCODE -ne 0 -or -not $tip) {
        Write-Host 'Aborted: could not resolve this worktree''s HEAD.' -ForegroundColor Red
        return $false
    }
    $tip = ([string]$tip).Trim()
    if (Test-WorktreeIntegrated -Root $CheckoutRoot -Branch $branch -Tip $tip) { return $true }

    $label = if ($branch) { "'$branch'" } else { 'the detached HEAD' }
    $remoteDefaultRef = Get-RemoteDefaultBranchRef -Root $CheckoutRoot
    Write-Host 'Aborted: unmerged worktree; run the post-merge closing step of pull-request delivery (worktree-close), or pass --allow-unmerged to abandon it.' -ForegroundColor Red
    Write-Host "  $label is not integrated into the fetched remote default branch or '$IntegrationBranch' and has no integration evidence." -ForegroundColor Red
    if (-not $remoteDefaultRef) {
        Write-Host '  refs/remotes/origin/HEAD does not resolve, so the remote default branch ancestry proof is unavailable; set it with: git remote set-head origin --auto' -ForegroundColor Red
    }
    return $false
}

function Invoke-FullClean {
    param([string[]] $Argv)
    $assumeYes = ($Argv -contains '--yes') -or ($Argv -contains '-y') -or ($Argv -contains '-Force')
    foreach ($argument in $Argv) {
        if ($argument -and -not (@('--yes', '-y', '-Force', '--worktree-only', '--allow-unmerged', '--check') -contains $argument)) {
            Write-Host "Unknown fullclean argument: $argument" -ForegroundColor Red
            $global:LASTEXITCODE = 2
            return
        }
    }
    if (-not (Assert-WorktreeCleanupAllowed -Argv $Argv)) {
        $global:LASTEXITCODE = 1
        return
    }
    if ($Argv -contains '--check') {
        Write-Host 'Worktree cleanup guard passed (--check); no Docker teardown was run.' -ForegroundColor Green
        $global:LASTEXITCODE = 0
        return
    }
    try {
        $config = Get-DockerLifecycleConfig
    }
    catch {
        Write-Host $_.Exception.Message -ForegroundColor Red
        $global:LASTEXITCODE = 1
        return
    }
    $devPlan = Get-ScopedCleanupPlan -Config $config -ProjectKind 'dev' -RemoveImages
    $testPlan = Get-ScopedCleanupPlan -Config $config -ProjectKind 'test' -RemoveImages
    $acceptancePlan = Get-ScopedCleanupPlan -Config $config -ProjectKind 'acceptance' -RemoveImages
    $volumeScope = if ($Stack.Isolated) { 'isolated' } else { 'primary' }
    if ($Stack.Isolated) {
        Write-Host "This removes containers, networks, owned images and all declared project-owned volumes (PostgreSQL, Redis, app data, caches and staging) for the '$DevProject', '$TestProject' and '$AcceptanceProject' isolated projects only; unclassified, foreign and unlabelled volumes are preserved." -ForegroundColor Yellow
    }
    else {
        Write-Host "This removes containers, networks, owned images and disposable volumes for the '$DevProject', '$TestProject' and '$AcceptanceProject' projects only; declared protected volumes are preserved." -ForegroundColor Yellow
    }
    if (-not $assumeYes) {
        $answer = Read-Host "Type 'yes' to continue"
        if ($answer -ne 'yes') {
            Write-Host "Aborted." -ForegroundColor Yellow
            return
        }
    }
    $run = {
        $localResults = @()
        $localResults += Invoke-ProjectCleanup -Name 'dev' -Project $DevProject -Compose $DevCleanupCompose -DownArguments $devPlan.DownArguments -ProfileArguments $devPlan.ProfileArguments -ProjectKind 'dev' -RequiredEnvFile $DevExampleEnvFile -RemoveImages -RemoveDisposableVolumes -VolumeScope $volumeScope
        $localResults += Invoke-ProjectCleanup -Name 'test' -Project $TestProject -Compose $TestCleanupCompose -DownArguments $testPlan.DownArguments -ProfileArguments $testPlan.ProfileArguments -ProjectKind 'test' -RequiredEnvFile $DevExampleEnvFile -RemoveImages -RemoveDisposableVolumes -VolumeScope $volumeScope
        $localResults += Invoke-ProjectCleanup -Name 'acceptance' -Project $AcceptanceProject -DownArguments $acceptancePlan.DownArguments -ProfileArguments $acceptancePlan.ProfileArguments -ProjectKind 'acceptance' -Acceptance -RemoveExternalStaging -RemoveImages -RemoveDisposableVolumes -VolumeScope $volumeScope
        return $localResults
    }
    $results = @(Invoke-WithLifecycleLock -Config $config -CheckoutRoot $CheckoutRoot -Name 'docker-cleanup' -Action $run)
    if (Write-CleanupResults -Results $results) {
        Write-Host "Containers, networks, owned images and project volumes for '$DevProject', '$TestProject' and '$AcceptanceProject' removed." -ForegroundColor Green
    }
}

function Write-WorktreeFinishStageResult {
    # One named stage line per start/outcome, with an explicit exit code. Sets
    # the aggregate LASTEXITCODE so every caller and test sees the contract:
    # 0 success, 1 precondition, 10 rebase, 11 check, 12 test, 13 push,
    # 14 evidence, 15 fullclean, 16 fetch, 17 merge-proof, 18 handoff.
    param(
        [string] $Stage,
        [string] $Result,
        [int] $ExitCode,
        [string] $Message = '',
        [string] $Tool = 'worktree-finish'
    )
    $line = "$Tool stage=$Stage result=$Result exit=$ExitCode"
    if ($ExitCode -eq 0) { Write-Host $line -ForegroundColor Green } else { Write-Host $line -ForegroundColor Red }
    if ($Message) { [Console]::Error.WriteLine($Message) }
    $global:LASTEXITCODE = $ExitCode
}

function Invoke-WorktreeFinishDefaultBranch {
    # Pull-request preparation (plan 113, design points D2-D8). Fetches origin,
    # rebases the source onto the fetched remote default branch, runs the local
    # gate on the rebased tip, records readiness evidence outside the worktree
    # and hands off to the Product Owner. No local branch target moves, no
    # fullclean runs and no remote write happens here.
    param(
        [string] $Root,
        [string] $Branch,
        [string] $Target,
        [string] $RemoteDefaultRef
    )
    $worktrunk = if ($env:WORKTRUNK_BIN) { $env:WORKTRUNK_BIN } else { 'git-wt' }

    Write-Host "worktree-finish stage=fetch start remote=origin target=$Target" -ForegroundColor Cyan
    & git -C $Root fetch origin
    $fetchExit = $LASTEXITCODE
    if ($fetchExit -ne 0) {
        Write-WorktreeFinishStageResult -Stage 'fetch' -Result 'failed' -ExitCode 16 -Message "Could not fetch 'origin' (exit $fetchExit). Nothing else ran: no rebase, gate, evidence or cleanup."
        return
    }
    $baseTipRaw = & git -C $Root rev-parse --verify --quiet $RemoteDefaultRef
    if ($LASTEXITCODE -ne 0 -or -not $baseTipRaw) {
        Write-WorktreeFinishStageResult -Stage 'fetch' -Result 'failed' -ExitCode 16 -Message "The fetch completed but the fetched remote default branch '$RemoteDefaultRef' could not be read."
        return
    }
    $baseTip = ([string]$baseTipRaw).Trim()
    Write-WorktreeFinishStageResult -Stage 'fetch' -Result 'passed' -ExitCode 0

    & git -C $Root merge-base --is-ancestor HEAD $RemoteDefaultRef
    $containedExit = $LASTEXITCODE
    if ($containedExit -gt 1) {
        Write-WorktreeFinishStageResult -Stage 'rebase' -Result 'failed' -ExitCode 10 -Message "Could not verify whether the source tip is contained in the fetched remote default branch '$RemoteDefaultRef' (exit $containedExit). Nothing was prepared or cleaned."
        return
    }
    if ($containedExit -eq 0) {
        Write-Host "The source tip is already contained in the fetched remote default branch '$RemoteDefaultRef': nothing is prepared, the gate and readiness evidence are skipped. The pull request has merged; run worktree-close." -ForegroundColor Yellow
        Write-WorktreeFinishStageResult -Stage 'handoff' -Result 'already-contained' -ExitCode 0
        $global:LASTEXITCODE = 0
        return
    }

    $headBeforeRaw = & git -C $Root rev-parse HEAD
    if ($LASTEXITCODE -ne 0 -or -not $headBeforeRaw) {
        Write-WorktreeFinishStageResult -Stage 'precondition' -Result 'failed' -ExitCode 1 -Message 'Could not resolve this worktree''s HEAD.'
        return
    }
    Write-Host "worktree-finish stage=rebase start target=$RemoteDefaultRef" -ForegroundColor Cyan
    & $worktrunk -C $Root step rebase -- $RemoteDefaultRef
    $rebaseExit = $LASTEXITCODE
    if ($rebaseExit -ne 0) {
        Write-WorktreeFinishStageResult -Stage 'rebase' -Result 'failed' -ExitCode 10 -Message "The rebase onto the fetched remote default branch '$RemoteDefaultRef' failed or left a conflict (exit $rebaseExit). The rebase/conflict is left for the operator; no local target branch was moved and no gate, readiness evidence or cleanup ran."
        return
    }
    $rebasedRaw = & git -C $Root rev-parse HEAD
    if ($LASTEXITCODE -ne 0 -or -not $rebasedRaw) {
        Write-WorktreeFinishStageResult -Stage 'rebase' -Result 'failed' -ExitCode 10 -Message 'The rebase completed but the rebased tip could not be read.'
        return
    }
    $verifiedTip = ([string]$rebasedRaw).Trim()
    Write-WorktreeFinishStageResult -Stage 'rebase' -Result 'passed' -ExitCode 0

    Write-Host "worktree-finish stage=check start: running 'check' on the rebased tip (estimated 30+ minutes; a cut-off run is not a pass) ..." -ForegroundColor Cyan
    & pwsh -NoProfile -NonInteractive -File $PSCommandPath check
    $checkExit = $LASTEXITCODE
    if ($checkExit -ne 0) {
        Write-WorktreeFinishStageResult -Stage 'check' -Result 'failed' -ExitCode 11 -Message "The 'check' gate failed on the rebased tip (exit $checkExit). The source is left rebased; no local target branch was moved, no readiness evidence was recorded and no cleanup ran."
        return
    }
    Write-WorktreeFinishStageResult -Stage 'check' -Result 'passed' -ExitCode 0

    Write-Host "worktree-finish stage=test start: running the full Python test suite on the rebased tip (estimated 30+ minutes; a cut-off run is not a pass) ..." -ForegroundColor Cyan
    & pwsh -NoProfile -NonInteractive -File $PSCommandPath test
    $testExit = $LASTEXITCODE
    if ($testExit -ne 0) {
        Write-WorktreeFinishStageResult -Stage 'test' -Result 'failed' -ExitCode 12 -Message "The full Python test suite failed on the rebased tip (exit $testExit). The source is left rebased; no local target branch was moved, no readiness evidence was recorded and no cleanup ran."
        return
    }
    Write-WorktreeFinishStageResult -Stage 'test' -Result 'passed' -ExitCode 0

    $headNowRaw = & git -C $Root rev-parse HEAD
    if ($LASTEXITCODE -ne 0 -or -not $headNowRaw) {
        Write-WorktreeFinishStageResult -Stage 'evidence' -Result 'failed' -ExitCode 14 -Message 'Could not re-read HEAD after the gate; no readiness evidence was recorded.'
        return
    }
    $headNow = ([string]$headNowRaw).Trim()
    if ($headNow -ne $verifiedTip) {
        Write-WorktreeFinishStageResult -Stage 'evidence' -Result 'failed' -ExitCode 14 -Message "HEAD changed from the verified rebased tip '$verifiedTip' to '$headNow' during the gate; refusing to record readiness evidence or hand off."
        return
    }

    Write-Host "worktree-finish stage=evidence start" -ForegroundColor Cyan
    try {
        Write-WorktreeReadinessEvidence -Root $Root -Branch $Branch -SourceTip $verifiedTip -BaseRef $RemoteDefaultRef -BaseTip $baseTip
    }
    catch {
        Write-WorktreeFinishStageResult -Stage 'evidence' -Result 'failed' -ExitCode 14 -Message "Recording readiness evidence failed: $($_.Exception.Message)"
        return
    }
    Write-WorktreeFinishStageResult -Stage 'evidence' -Result 'recorded' -ExitCode 0

    Write-Host "worktree-finish stage=handoff start" -ForegroundColor Cyan
    $baseShort = $RemoteDefaultRef -replace '^refs/remotes/origin/', ''
    Write-Host "Verified source tip: $verifiedTip on branch '$Branch' (rebased onto the fetched remote default branch '$RemoteDefaultRef' at $baseTip)." -ForegroundColor Green
    Write-Host "The worktree and its stacks are kept; a readiness ref and record were written outside the worktree and are not integration evidence."
    Write-Host 'Product Owner push command:'
    Write-Host "  git push -u origin $Branch"
    Write-Host 'Product Owner pull-request creation command:'
    Write-Host "  gh pr create --base $baseShort --head $Branch"
    Write-WorktreeFinishStageResult -Stage 'handoff' -Result 'passed' -ExitCode 0
    $global:LASTEXITCODE = 0
}

function Invoke-WorktreeFinish {
    # Two paths selected from the symbolic ref refs/remotes/origin/HEAD
    # (plan 113, design point D8): the pull-request preparation path when the
    # target names the fetched remote default branch, and the unchanged
    # local-target path for any other existing local branch.
    param([string[]] $Argv)
    if ($Argv.Count -ne 1 -or $Argv[0] -like '-*') {
        Write-WorktreeFinishStageResult -Stage 'precondition' -Result 'failed' -ExitCode 1 -Message 'Usage: Makefile.ps1 worktree-finish <default-branch|local-target-branch>'
        return
    }
    if (-not $Stack.LinkedWorktree) {
        Write-WorktreeFinishStageResult -Stage 'precondition' -Result 'failed' -ExitCode 1 -Message 'worktree-finish requires a linked Git worktree.'
        return
    }

    $target = $Argv[0]
    $branch = & git -C $CheckoutRoot branch --show-current
    if ($LASTEXITCODE -ne 0 -or -not $branch) {
        Write-WorktreeFinishStageResult -Stage 'precondition' -Result 'failed' -ExitCode 1 -Message 'Attach a source branch before finishing the worktree.'
        return
    }
    $remoteDefaultRef = Get-RemoteDefaultBranchRef -Root $CheckoutRoot
    if (-not $remoteDefaultRef) {
        Write-WorktreeFinishStageResult -Stage 'precondition' -Result 'failed' -ExitCode 1 -Message "Could not resolve the remote default branch from refs/remotes/origin/HEAD. Set the symbolic ref with: git remote set-head origin --auto. Neither the pull-request path nor the local-target path is selected and no branch is moved."
        return
    }
    $remoteDefaultName = $remoteDefaultRef -replace '^refs/remotes/origin/', ''
    $defaultPath = ($target -ceq $remoteDefaultName) -or
        ($target -ceq $remoteDefaultRef) -or
        ($target -ceq "origin/$remoteDefaultName")
    if ($defaultPath) {
        if ($branch -ceq $remoteDefaultName) {
            Write-WorktreeFinishStageResult -Stage 'precondition' -Result 'failed' -ExitCode 1 -Message 'The source branch must not be the default branch.'
            return
        }
        $changes = & git -C $CheckoutRoot status --porcelain --untracked-files=normal
        if ($LASTEXITCODE -ne 0 -or $changes) {
            Write-WorktreeFinishStageResult -Stage 'precondition' -Result 'failed' -ExitCode 1 -Message 'Commit the intended worktree changes before finishing.'
            return
        }
        Invoke-WorktreeFinishDefaultBranch -Root $CheckoutRoot -Branch $branch -Target $target -RemoteDefaultRef $remoteDefaultRef
        return
    }

    $targetRef = "refs/heads/$target"
    if ("refs/heads/$branch" -ceq $targetRef) {
        Write-WorktreeFinishStageResult -Stage 'precondition' -Result 'failed' -ExitCode 1 -Message 'The source and target branches must differ.'
        return
    }
    & git -C $CheckoutRoot show-ref --verify --quiet $targetRef
    if ($LASTEXITCODE -ne 0) {
        Write-WorktreeFinishStageResult -Stage 'precondition' -Result 'failed' -ExitCode 1 -Message 'The target must be an existing local branch.'
        return
    }
    # Refuse the remote default branch itself on the local-target path. Git on a
    # case-insensitive filesystem resolves a case variant of the local branch, so
    # compare the canonical ref Git resolves the target to with the canonical ref
    # of the remote default branch name. This is independent of the configured
    # protected list and hard-codes no branch name.
    $remoteDefaultLocalRef = "refs/heads/$remoteDefaultName"
    $localHeadRefs = @(& git -C $CheckoutRoot for-each-ref --format='%(refname)' refs/heads/ 2>$null)
    $resolvedTargetRef = $null
    $resolvedDefaultRef = $null
    foreach ($headRef in $localHeadRefs) {
        $headName = [string]$headRef
        if (-not $resolvedTargetRef -and ($headName -ceq $targetRef)) { $resolvedTargetRef = $headName }
        if (-not $resolvedDefaultRef -and ($headName -ceq $remoteDefaultLocalRef)) { $resolvedDefaultRef = $headName }
    }
    if (-not $resolvedTargetRef) {
        $targetCaseMatches = @($localHeadRefs | Where-Object { [string]$_ -ieq $targetRef })
        if ($targetCaseMatches.Count -eq 1) { $resolvedTargetRef = [string]$targetCaseMatches[0] }
    }
    if (-not $resolvedDefaultRef) {
        $defaultCaseMatches = @($localHeadRefs | Where-Object { [string]$_ -ieq $remoteDefaultLocalRef })
        if ($defaultCaseMatches.Count -eq 1) { $resolvedDefaultRef = [string]$defaultCaseMatches[0] }
    }
    if ($resolvedTargetRef -and $resolvedDefaultRef -and ($resolvedTargetRef -ceq $resolvedDefaultRef)) {
        Write-WorktreeFinishStageResult -Stage 'precondition' -Result 'failed' -ExitCode 1 -Message "The local-target path refuses the default branch '$remoteDefaultName' as its target (target '$target' resolves to that branch); the default branch is never moved, used as a base or deleted by worktree-finish."
        return
    }
    if ((Test-WorktreeProtectedBranch -Branch $target) -and ($target -cne $IntegrationBranch)) {
        Write-WorktreeFinishStageResult -Stage 'precondition' -Result 'failed' -ExitCode 1 -Message "The local-target path refuses protected branch '$target' as its target; only the integration branch '$IntegrationBranch' is accepted among protected branches."
        return
    }
    $changes = & git -C $CheckoutRoot status --porcelain --untracked-files=normal
    if ($LASTEXITCODE -ne 0 -or $changes) {
        Write-WorktreeFinishStageResult -Stage 'precondition' -Result 'failed' -ExitCode 1 -Message 'Commit the intended worktree changes before finishing.'
        return
    }

    $targetBeforeRaw = & git -C $CheckoutRoot rev-parse $targetRef
    if ($LASTEXITCODE -ne 0 -or -not $targetBeforeRaw) {
        Write-WorktreeFinishStageResult -Stage 'precondition' -Result 'failed' -ExitCode 1 -Message 'Could not read the target branch tip.'
        return
    }
    $targetBefore = ([string]$targetBeforeRaw).Trim()

    & git -C $CheckoutRoot merge-base --is-ancestor HEAD $targetRef
    $ancestorExit = $LASTEXITCODE
    if ($ancestorExit -gt 1) {
        Write-WorktreeFinishStageResult -Stage 'ancestry' -Result 'failed' -ExitCode 1 -Message "Could not verify whether HEAD is an ancestor of '$target' (exit $ancestorExit)."
        return
    }

    $worktrunk = if ($env:WORKTRUNK_BIN) { $env:WORKTRUNK_BIN } else { 'git-wt' }
    $rebasedTip = $null
    if ($ancestorExit -eq 0) {
        $alreadyRaw = & git -C $CheckoutRoot rev-parse HEAD
        if ($LASTEXITCODE -ne 0 -or -not $alreadyRaw) {
            Write-WorktreeFinishStageResult -Stage 'ancestry' -Result 'failed' -ExitCode 1 -Message 'Could not resolve this worktree''s HEAD.'
            return
        }
        $rebasedTip = ([string]$alreadyRaw).Trim()
        Write-Host "worktree-finish stage=integrate result=already-integrated exit=0" -ForegroundColor Yellow
        Write-Host "The source tip is already an ancestor of '$target': nothing is being integrated and the post-integration check+test gate is skipped." -ForegroundColor Yellow
    }
    else {
        Write-Host "worktree-finish stage=rebase start target=$target" -ForegroundColor Cyan
        & $worktrunk -C $CheckoutRoot step rebase -- $target
        $rebaseExit = $LASTEXITCODE
        if ($rebaseExit -ne 0) {
            Write-WorktreeFinishStageResult -Stage 'rebase' -Result 'failed' -ExitCode 10 -Message "The rebase onto '$target' failed or left a conflict (exit $rebaseExit). The rebase/conflict is left for the operator; the target was not moved and no gate, evidence or cleanup ran."
            return
        }
        $rebasedRaw = & git -C $CheckoutRoot rev-parse HEAD
        if ($LASTEXITCODE -ne 0 -or -not $rebasedRaw) {
            Write-WorktreeFinishStageResult -Stage 'rebase' -Result 'failed' -ExitCode 10 -Message 'The rebase completed but the rebased tip could not be read.'
            return
        }
        $rebasedTip = ([string]$rebasedRaw).Trim()
        Write-WorktreeFinishStageResult -Stage 'rebase' -Result 'passed' -ExitCode 0

        Write-Host "worktree-finish stage=check start: running 'check' on the rebased tip (estimated 30+ minutes; a cut-off run is not a pass) ..." -ForegroundColor Cyan
        & pwsh -NoProfile -NonInteractive -File $PSCommandPath check
        $checkExit = $LASTEXITCODE
        if ($checkExit -ne 0) {
            Write-WorktreeFinishStageResult -Stage 'check' -Result 'failed' -ExitCode 11 -Message "The post-integration 'check' failed on the rebased tip (exit $checkExit). The source is left rebased, the target '$target' was not moved, and no evidence or cleanup ran."
            return
        }
        Write-WorktreeFinishStageResult -Stage 'check' -Result 'passed' -ExitCode 0

        Write-Host "worktree-finish stage=test start: running the full Python test suite on the rebased tip (estimated 30+ minutes; a cut-off run is not a pass) ..." -ForegroundColor Cyan
        & pwsh -NoProfile -NonInteractive -File $PSCommandPath test
        $testExit = $LASTEXITCODE
        if ($testExit -ne 0) {
            Write-WorktreeFinishStageResult -Stage 'test' -Result 'failed' -ExitCode 12 -Message "The post-integration full Python test suite failed on the rebased tip (exit $testExit). The source is left rebased, the target '$target' was not moved, and no evidence or cleanup ran."
            return
        }
        Write-WorktreeFinishStageResult -Stage 'test' -Result 'passed' -ExitCode 0

        $headNowRaw = & git -C $CheckoutRoot rev-parse HEAD
        if ($LASTEXITCODE -ne 0 -or -not $headNowRaw) {
            Write-WorktreeFinishStageResult -Stage 'push' -Result 'failed' -ExitCode 13 -Message 'Could not re-read HEAD before the push.'
            return
        }
        $headNow = ([string]$headNowRaw).Trim()
        if ($headNow -ne $rebasedTip) {
            Write-WorktreeFinishStageResult -Stage 'push' -Result 'failed' -ExitCode 13 -Message "HEAD changed from the verified rebased tip '$rebasedTip' to '$headNow' during the gate; refusing the push and leaving the target untouched."
            return
        }

        $beforePushRaw = & git -C $CheckoutRoot rev-parse $targetRef
        if ($LASTEXITCODE -ne 0 -or -not $beforePushRaw) {
            Write-WorktreeFinishStageResult -Stage 'push' -Result 'failed' -ExitCode 13 -Message "Could not read the target branch tip '$target' immediately before the push."
            return
        }
        $targetBefore = ([string]$beforePushRaw).Trim()

        Write-Host "worktree-finish stage=push start target=$target" -ForegroundColor Cyan
        & $worktrunk -C $CheckoutRoot step push -- $target
        $pushExit = $LASTEXITCODE
        if ($pushExit -ne 0) {
            Write-WorktreeFinishStageResult -Stage 'push' -Result 'failed' -ExitCode 13 -Message "The fast-forward of '$target' was refused or failed (exit $pushExit). The target was left untouched and no evidence or cleanup ran."
            return
        }
        $targetAfterRaw = & git -C $CheckoutRoot rev-parse $targetRef
        if ($LASTEXITCODE -ne 0 -or -not $targetAfterRaw) {
            Write-WorktreeFinishStageResult -Stage 'push' -Result 'failed' -ExitCode 13 -Message "Could not read the target branch tip '$target' after the push."
            return
        }
        $targetAfter = ([string]$targetAfterRaw).Trim()
        if ($targetAfter -ne $rebasedTip) {
            Write-WorktreeFinishStageResult -Stage 'push' -Result 'failed' -ExitCode 13 -Message "The target tip '$targetAfter' does not equal the verified rebased tip '$rebasedTip'; refusing to record evidence or clean up."
            return
        }
        Write-WorktreeFinishStageResult -Stage 'push' -Result 'integrated' -ExitCode 0
    }

    $targetAfterRaw = & git -C $CheckoutRoot rev-parse $targetRef
    if ($LASTEXITCODE -ne 0 -or -not $targetAfterRaw) {
        Write-WorktreeFinishStageResult -Stage 'evidence' -Result 'failed' -ExitCode 14 -Message "Could not read the target branch tip '$target' to record evidence."
        return
    }
    $targetAfter = ([string]$targetAfterRaw).Trim()

    Write-Host "worktree-finish stage=evidence start" -ForegroundColor Cyan
    try {
        Write-WorktreeIntegrationEvidence -Root $CheckoutRoot -Branch $branch -Target $target -SourceTip $rebasedTip -TargetBefore $targetBefore -TargetAfter $targetAfter
    }
    catch {
        Write-WorktreeFinishStageResult -Stage 'evidence' -Result 'failed' -ExitCode 14 -Message "Recording integration evidence failed after the target moved: $($_.Exception.Message)"
        return
    }
    Write-WorktreeFinishStageResult -Stage 'evidence' -Result 'recorded' -ExitCode 0

    Write-Host "worktree-finish stage=fullclean start" -ForegroundColor Cyan
    & pwsh -NoProfile -NonInteractive -File $PSCommandPath fullclean --yes --worktree-only
    $cleanExit = $LASTEXITCODE
    if ($cleanExit -ne 0) {
        Write-WorktreeFinishStageResult -Stage 'fullclean' -Result 'failed' -ExitCode 15 -Message "Integration and evidence are complete, but 'fullclean --yes --worktree-only' failed (exit $cleanExit). Retry 'pwsh -NoProfile -NonInteractive -File ./Makefile.ps1 fullclean --yes --worktree-only' once, then stop if it still fails."
        return
    }
    Write-WorktreeFinishStageResult -Stage 'fullclean' -Result 'passed' -ExitCode 0
    if ($ancestorExit -eq 0) {
        Write-Host "The source branch '$branch' was already an ancestor of '$target'; evidence was recorded and the worktree's stacks were cleaned. The worktree is ready for OpenCode removal." -ForegroundColor Green
    }
    else {
        Write-Host "Integrated branch '$branch' into '$target' and cleaned its stacks. The worktree is ready for OpenCode removal." -ForegroundColor Green
    }
    $global:LASTEXITCODE = 0
}

function Invoke-WorktreeClose {
    # Closing step of pull-request delivery (plan 113, design points D3/D4).
    # Fetches origin, proves the source tip is an ancestor of the fetched remote
    # default branch, then runs the guarded fullclean. It removes no worktree,
    # purges no branch and performs no remote write.
    param([string[]] $Argv)
    if ($Argv.Count -ne 0) {
        Write-WorktreeFinishStageResult -Tool 'worktree-close' -Stage 'precondition' -Result 'failed' -ExitCode 1 -Message 'Usage: Makefile.ps1 worktree-close'
        return
    }
    if (-not $Stack.LinkedWorktree) {
        Write-WorktreeFinishStageResult -Tool 'worktree-close' -Stage 'precondition' -Result 'failed' -ExitCode 1 -Message 'worktree-close requires a linked Git worktree.'
        return
    }
    $branch = & git -C $CheckoutRoot branch --show-current
    if ($LASTEXITCODE -ne 0 -or -not $branch) {
        Write-WorktreeFinishStageResult -Tool 'worktree-close' -Stage 'precondition' -Result 'failed' -ExitCode 1 -Message 'Attach a source branch before closing the worktree.'
        return
    }
    $changes = & git -C $CheckoutRoot status --porcelain --untracked-files=normal
    if ($LASTEXITCODE -ne 0 -or $changes) {
        Write-WorktreeFinishStageResult -Tool 'worktree-close' -Stage 'precondition' -Result 'failed' -ExitCode 1 -Message 'Commit or discard the worktree changes before closing it.'
        return
    }
    $remoteDefaultRef = Get-RemoteDefaultBranchRef -Root $CheckoutRoot
    if (-not $remoteDefaultRef) {
        Write-WorktreeFinishStageResult -Tool 'worktree-close' -Stage 'precondition' -Result 'failed' -ExitCode 1 -Message "Could not resolve the remote default branch from refs/remotes/origin/HEAD. Set the symbolic ref with: git remote set-head origin --auto."
        return
    }
    Write-WorktreeFinishStageResult -Tool 'worktree-close' -Stage 'precondition' -Result 'passed' -ExitCode 0

    Write-Host 'worktree-close stage=fetch start remote=origin' -ForegroundColor Cyan
    & git -C $CheckoutRoot fetch origin
    $fetchExit = $LASTEXITCODE
    if ($fetchExit -ne 0) {
        Write-WorktreeFinishStageResult -Tool 'worktree-close' -Stage 'fetch' -Result 'failed' -ExitCode 16 -Message "Could not fetch 'origin' (exit $fetchExit). Nothing else ran: no merge proof and no cleanup."
        return
    }
    Write-WorktreeFinishStageResult -Tool 'worktree-close' -Stage 'fetch' -Result 'passed' -ExitCode 0

    Write-Host "worktree-close stage=merge-proof start base=$remoteDefaultRef" -ForegroundColor Cyan
    $tipRaw = & git -C $CheckoutRoot rev-parse --verify HEAD
    if ($LASTEXITCODE -ne 0 -or -not $tipRaw) {
        Write-WorktreeFinishStageResult -Tool 'worktree-close' -Stage 'merge-proof' -Result 'failed' -ExitCode 17 -Message 'Could not resolve the source tip to prove the merge; nothing was cleaned, removed or deleted.'
        return
    }
    $tip = ([string]$tipRaw).Trim()
    & git -C $CheckoutRoot merge-base --is-ancestor $tip $remoteDefaultRef
    $ancestryExit = $LASTEXITCODE
    if ($ancestryExit -eq 1) {
        Write-WorktreeFinishStageResult -Tool 'worktree-close' -Stage 'merge-proof' -Result 'failed' -ExitCode 17 -Message "The source tip '$tip' is not contained in the fetched remote default branch '$remoteDefaultRef'; nothing was cleaned, removed or deleted. A pull request closed without merging keeps its environment and --allow-unmerged remains the abandonment path."
        return
    }
    if ($ancestryExit -ne 0) {
        Write-WorktreeFinishStageResult -Tool 'worktree-close' -Stage 'merge-proof' -Result 'failed' -ExitCode 17 -Message "Could not verify whether the source tip is contained in the fetched remote default branch '$remoteDefaultRef' (exit $ancestryExit); nothing was cleaned, removed or deleted."
        return
    }
    Write-WorktreeFinishStageResult -Tool 'worktree-close' -Stage 'merge-proof' -Result 'passed' -ExitCode 0

    Write-Host 'worktree-close stage=fullclean start' -ForegroundColor Cyan
    & pwsh -NoProfile -NonInteractive -File $PSCommandPath fullclean --yes --worktree-only
    $cleanExit = $LASTEXITCODE
    if ($cleanExit -ne 0) {
        Write-WorktreeFinishStageResult -Tool 'worktree-close' -Stage 'fullclean' -Result 'failed' -ExitCode 15 -Message "The merge proof passed, but 'fullclean --yes --worktree-only' failed (exit $cleanExit). Retry 'pwsh -NoProfile -NonInteractive -File ./Makefile.ps1 fullclean --yes --worktree-only' once, then stop if it still fails."
        return
    }
    Write-WorktreeFinishStageResult -Tool 'worktree-close' -Stage 'fullclean' -Result 'passed' -ExitCode 0

    Write-Host 'worktree-close stage=handoff start' -ForegroundColor Cyan
    # Query the remote branch before any handoff success line: an empty
    # successful response and a failed query are different facts, and only a
    # failed query is a fail-closed handoff failure (exit 18).
    $remoteHeads = & git -C $CheckoutRoot ls-remote --heads origin "refs/heads/$branch" 2>$null
    $lsRemoteExit = $LASTEXITCODE
    if ($lsRemoteExit -ne 0) {
        Write-WorktreeFinishStageResult -Tool 'worktree-close' -Stage 'handoff' -Result 'failed' -ExitCode 18 -Message "The remote-branch state is undetermined: 'git ls-remote --heads origin refs/heads/$branch' exited $lsRemoteExit, so the remote branch '$branch' is neither confirmed present nor confirmed absent. The remote branch was not deleted, this step performed no remote write, removed no worktree and purged no branch. Determine the remote-branch state read-only with: git ls-remote --heads origin $branch before any deletion, then rerun worktree-close."
        return
    }
    Write-Host "The merge proof passed for '$branch' at ${tip}: worktree removal and branch purge are now allowed." -ForegroundColor Green
    Write-Host "This step removes no worktree and purges no branch: remove the worktree through OpenCode, then run: Makefile.ps1 worktree-purge $branch"
    $remoteBranchExists = (@($remoteHeads | Where-Object { ([string]$_).Trim() }).Count -gt 0)
    if ($remoteBranchExists) {
        Write-Host "The remote branch 'origin/$branch' still exists; the Product Owner deletes it with:"
        Write-Host "  git push origin --delete $branch"
    }
    else {
        Write-Host "The remote branch 'origin/$branch' is already gone; nothing to delete."
    }
    Write-WorktreeFinishStageResult -Tool 'worktree-close' -Stage 'handoff' -Result 'passed' -ExitCode 0
    $global:LASTEXITCODE = 0
}


function Get-WorktreeContainedSourceTree {
    # Squash integration rewrites commit identities, so ancestry can fail even
    # when the target holds the source content. Prove it with exact objects: the
    # recorded source tip's tree id must appear in the recorded target's history.
    # Returns that tree id when it does, so the caller can print the proof.
    param([string] $Root, [string] $SourceTip, [string] $TargetAfter)
    if (-not $SourceTip -or -not $TargetAfter) { return $null }
    $sourceTree = & git -C $Root rev-parse --verify --quiet "$SourceTip^{tree}" 2>$null
    if ($LASTEXITCODE -ne 0 -or -not $sourceTree) { return $null }
    $sourceTree = ([string]$sourceTree).Trim()
    $targetTrees = & git -C $Root log --format=%T $TargetAfter 2>$null
    if ($LASTEXITCODE -ne 0) { return $null }
    if (-not (@($targetTrees) -contains $sourceTree)) { return $null }
    return $sourceTree
}

function Invoke-WorktreePurge {
    # Delete a temporary local branch after its worktree directory is gone, but
    # only when the exact integrated tip is recorded or the branch tip is
    # contained in the fetched remote default branch. Runs from a checkout that
    # does not hold the branch; the guard never force-deletes on absence alone.
    param([string[]] $Argv)
    if ($Argv.Count -ne 1 -or $Argv[0] -like '-*') {
        throw 'Usage: Makefile.ps1 worktree-purge <local-branch>'
    }
    $branch = $Argv[0]
    $branchRef = "refs/heads/$branch"

    # Protected branches and the preserved evidence branch are never purged.
    if (@('feat/react', 'main', 'worktree/mkobi-lucky-circuit-68f39df0') -contains $branch -or
        $branch -like 'codex/*') {
        throw "Refusing to purge protected branch '$branch'."
    }

    # A branch cannot be deleted from a worktree that holds it.
    $worktrees = & git -C $CheckoutRoot worktree list --porcelain
    if ($LASTEXITCODE -ne 0) { throw 'Could not list worktrees.' }
    $holder = $null
    $currentPath = $null
    foreach ($line in $worktrees) {
        $entry = ([string]$line).Trim()
        if ($entry -like 'worktree *') {
            $currentPath = $entry.Substring('worktree '.Length).Trim()
        }
        elseif ($entry -eq "branch $branchRef") {
            $holder = $currentPath
        }
    }
    if ($holder) { throw "Refusing to purge '$branch': it is checked out in '$holder'." }

    # Already gone is success, so a retried purge is idempotent.
    & git -C $CheckoutRoot show-ref --verify --quiet $branchRef
    if ($LASTEXITCODE -ne 0) {
        Write-Host "Branch '$branch' is already gone; nothing to purge." -ForegroundColor Green
        $global:LASTEXITCODE = 0
        return
    }

    $tip = & git -C $CheckoutRoot rev-parse --verify $branchRef
    if ($LASTEXITCODE -ne 0 -or -not $tip) { throw "Could not resolve '$branch'." }
    $tip = ([string]$tip).Trim()

    $remoteDefaultRef = Get-RemoteDefaultBranchRef -Root $CheckoutRoot
    $evidence = Get-WorktreeIntegrationEvidence -Root $CheckoutRoot -Branch $branch
    if ($evidence) {
        if ($evidence.Ref -ne $tip -or $evidence.SourceTip -ne $tip) {
            throw "Refusing to purge '$branch': the branch tip changed since integration was recorded."
        }

        $targetRef = if ($evidence.Target) { "refs/heads/$($evidence.Target)" } else { $null }
        if ($targetRef) {
            & git -C $CheckoutRoot show-ref --verify --quiet $targetRef
            if ($LASTEXITCODE -eq 0) {
                & git -C $CheckoutRoot merge-base --is-ancestor $branchRef $targetRef
                if ($LASTEXITCODE -eq 0) {
                    # Prefer the safe delete. Its own check is against the primary
                    # checkout's HEAD/upstream, so it can refuse a branch that is
                    # provably integrated into a different explicit target. Fall back
                    # to -D only because the ancestry proof above already succeeded.
                    & git -C $CheckoutRoot branch -d $branch 2>$null
                    if ($LASTEXITCODE -eq 0) {
                        Write-Host "Deleted integrated branch '$branch'." -ForegroundColor Green
                        return
                    }
                    Write-Host "Justification: '$branch' at $tip is proven an ancestor of recorded target '$($evidence.Target)', so it is safe to force-delete even though git branch -d checks the primary HEAD/upstream." -ForegroundColor Yellow
                    & git -C $CheckoutRoot branch -D $branch
                    if ($LASTEXITCODE -ne 0) { throw "git branch -D refused '$branch'." }
                    Write-Host "Deleted integrated branch '$branch'." -ForegroundColor Green
                    return
                }
            }
        }

        # Squash and rebase integration rewrite commit identities, so the source tip
        # is not an ancestor. Accept the purge only under an exact content proof: the
        # recorded source tip's tree must appear in the recorded target's history.
        # Recorded target movement alone says nothing about what the target holds.
        $sourceTree = Get-WorktreeContainedSourceTree -Root $CheckoutRoot `
            -SourceTip $evidence.SourceTip -TargetAfter $evidence.TargetAfter
        if ($sourceTree) {
            Write-Host "Justification: the tree of '$branch' at $tip ($sourceTree) appears in the recorded target '$($evidence.Target)' history at $($evidence.TargetAfter), so the rewritten source branch is safe to delete." -ForegroundColor Yellow
            & git -C $CheckoutRoot branch -D $branch
            if ($LASTEXITCODE -ne 0) { throw "git branch -D refused '$branch'." }
            Write-Host "Deleted squash-integrated branch '$branch'." -ForegroundColor Green
            return
        }
    }

    if ($remoteDefaultRef) {
        & git -C $CheckoutRoot merge-base --is-ancestor $branchRef $remoteDefaultRef
        if ($LASTEXITCODE -eq 0) {
            # Prefer the safe delete. Its own check is against the primary
            # checkout's HEAD/upstream, so it can refuse a branch that is
            # contained in the fetched remote default branch. Fall back to -D
            # only because the ancestry proof above already succeeded.
            & git -C $CheckoutRoot branch -d $branch 2>$null
            if ($LASTEXITCODE -eq 0) {
                Write-Host "Deleted integrated branch '$branch'." -ForegroundColor Green
                return
            }
            Write-Host "Justification: '$branch' at $tip is contained in the fetched remote default branch '$remoteDefaultRef', so it is safe to force-delete even though git branch -d checks the primary HEAD/upstream." -ForegroundColor Yellow
            & git -C $CheckoutRoot branch -D $branch
            if ($LASTEXITCODE -ne 0) { throw "git branch -D refused '$branch'." }
            Write-Host "Deleted integrated branch '$branch'." -ForegroundColor Green
            return
        }
    }

    if (-not $evidence) {
        if ($remoteDefaultRef) {
            throw "Refusing to purge '$branch': no recorded integration evidence and the branch tip is not contained in the fetched remote default branch '$remoteDefaultRef'."
        }
        throw "Refusing to purge '$branch': no recorded integration evidence and refs/remotes/origin/HEAD does not resolve (set it with 'git remote set-head origin --auto'), so the remote default branch ancestry proof is unavailable."
    }

    throw "Refusing to purge '$branch': the recorded source tree is absent from recorded target '$($evidence.Target)' history, so integration cannot be proven."
}

# ---------------------------------------------------------------------------
# Production acceptance lane (task 367)
# ---------------------------------------------------------------------------
#
# `test-acceptance` is the reusable production-equivalent lane. It starts the
# authoritative base compose file (`docker/docker-compose.yml`, production
# profile) under this checkout's own acceptance project, with its own image tag,
# credentials, TLS material and derived edge network, then runs a selected test
# module or a registered scenario (`--scenario <name>`, e.g. `edge-tls`,
# `joint-ingestion`, `joint-ingestion-constrained`) through the Dockerfile `test`
# stage against those services.
#
# Boundaries this section keeps:
#   - the base compose file and the Dockerfile are read-only inputs;
#   - only `docker/docker-compose.acceptance.yml` carries isolation overrides;
#   - no fixed host port is allocated: the edge publishes dynamic loopback ports
#     and the lane reads the assigned port back with `docker compose port`;
#   - the edge subnet is DERIVED from the existing stack seed, never invented;
#   - TLS material is minted test-only by the Git-bundled OpenSSL, invoked by
#     absolute path (`openssl` is not on PATH on Windows hosts);
#   - the lane runs the registered scenarios end to end; task 282's joint release
#     gate assembles their evidence and is not performed here.

$SupportedAcceptanceScenarios = @('edge-tls', 'joint-ingestion', 'joint-ingestion-constrained')

function ConvertTo-MiB {
    # Parse the `docker stats` memory column ("190.3MiB", "1.2GiB") into MiB.
    param([string] $Text)
    if (-not $Text) { return 0 }
    if ($Text.Trim() -notmatch '^([0-9.]+)\s*([KMGT]i?B|B)$') { return 0 }
    $number = [double]$Matches[1]
    $unit = $Matches[2].ToUpperInvariant()
    switch -Regex ($unit) {
        '^B$'      { return [int]($number / 1MB) }
        '^KI?B$'   { return [int]($number / 1024) }
        '^MI?B$'   { return [int]$number }
        '^GI?B$'   { return [int]($number * 1024) }
        '^TI?B$'   { return [int]($number * 1024 * 1024) }
    }
    return 0
}

function Get-Ipv4Bytes {
    param([string] $Address)
    if (-not $Address) { return $null }
    $parts = $Address.Trim().Split('.')
    if ($parts.Count -ne 4) { return $null }
    $bytes = New-Object 'int[]' 4
    for ($i = 0; $i -lt 4; $i++) {
        $octet = 0
        if (-not [int]::TryParse($parts[$i], [ref]$octet) -or $octet -lt 0 -or $octet -gt 255) { return $null }
        $bytes[$i] = $octet
    }
    return , $bytes
}

function Get-CidrRecord {
    param([string] $Cidr)
    if (-not $Cidr) { return $null }
    $parts = $Cidr.Trim().Split('/')
    if ($parts.Count -ne 2) { return $null }
    $bytes = Get-Ipv4Bytes -Address $parts[0]
    if ($null -eq $bytes) { return $null }
    $prefix = 0
    if (-not [int]::TryParse($parts[1], [ref]$prefix)) { return $null }
    if ($prefix -lt 0 -or $prefix -gt 32) { return $null }
    return [ordered]@{ Bytes = $bytes; Prefix = $prefix }
}

function Get-MaskedIpv4Bytes {
    param([array] $Bytes, [int] $Prefix)
    $masked = New-Object 'int[]' 4
    for ($i = 0; $i -lt 4; $i++) {
        $bits = [Math]::Min(8, [Math]::Max(0, $Prefix - 8 * $i))
        $mask = 256 - [int][Math]::Pow(2, 8 - $bits)
        $masked[$i] = [int]$Bytes[$i] -band $mask
    }
    return , $masked
}

function Test-CidrOverlap {
    # True when two IPv4 blocks share at least one address.
    param([string] $Left, [string] $Right)
    $leftRecord = Get-CidrRecord -Cidr $Left
    $rightRecord = Get-CidrRecord -Cidr $Right
    if (-not $leftRecord -or -not $rightRecord) { return $false }
    $prefix = [Math]::Min($leftRecord.Prefix, $rightRecord.Prefix)
    $leftMasked = (Get-MaskedIpv4Bytes -Bytes $leftRecord.Bytes -Prefix $prefix) -join '.'
    $rightMasked = (Get-MaskedIpv4Bytes -Bytes $rightRecord.Bytes -Prefix $prefix) -join '.'
    return ($leftMasked -eq $rightMasked)
}

function Test-Ipv4AddressInCidr {
    param([string] $Address, [string] $Cidr)
    $record = Get-CidrRecord -Cidr $Cidr
    $bytes = Get-Ipv4Bytes -Address $Address
    if (-not $record -or -not $bytes) { return $false }
    $maskedAddress = (Get-MaskedIpv4Bytes -Bytes $bytes -Prefix $record.Prefix) -join '.'
    $maskedNetwork = (Get-MaskedIpv4Bytes -Bytes $record.Bytes -Prefix $record.Prefix) -join '.'
    return ($maskedAddress -eq $maskedNetwork)
}

function Get-AcceptanceIdentity {
    # Resolve the acceptance identity. The project and tag come from the checkout
    # identity; the edge network is DERIVED from the same path seed the port block
    # uses, so it is stable per worktree and distinct across worktrees:
    #   EDGE_SUBNET   = 172.31.<seed % 250>.0/24
    #   NGINX_EDGE_IP = 172.31.<seed % 250>.10
    # It is never 172.30.0.0/24, the base file's production default, so an
    # acceptance edge cannot attach to a production-shaped edge.
    $subnetOverride = $env:ACCEPTANCE_EDGE_SUBNET
    $addressOverride = $env:NGINX_EDGE_IP
    $hasSubnetOverride = -not [string]::IsNullOrWhiteSpace($subnetOverride)
    $hasAddressOverride = -not [string]::IsNullOrWhiteSpace($addressOverride)
    $octet = [int]($Stack.Seed % 250)
    $subnet = "172.31.$octet.0/24"
    $address = "172.31.$octet.10"
    if ($hasSubnetOverride) {
        $subnet = $subnetOverride.Trim()
        if (-not $hasAddressOverride) {
            # An overridden subnet carries its own address even without a second
            # override, so the two values cannot be provided inconsistently.
            $record = Get-CidrRecord -Cidr $subnet
            if ($record) { $address = (($record.Bytes[0..2]) -join '.') + '.10' }
        }
    }
    if ($hasAddressOverride) { $address = $addressOverride.Trim() }

    $record = Get-CidrRecord -Cidr $subnet
    if (-not $record) {
        Write-Host "Refusing the acceptance lane: EDGE_SUBNET '$subnet' is not an IPv4 CIDR block." -ForegroundColor Red
        return $null
    }
    if ($record.Prefix -lt 16) {
        Write-Host "Refusing the acceptance lane: EDGE_SUBNET '$subnet' is broader than /16; the edge is a single app-to-edge bridge, not a routable network." -ForegroundColor Red
        return $null
    }
    if (-not (Test-Ipv4AddressInCidr -Address $address -Cidr $subnet)) {
        Write-Host "Refusing the acceptance lane: NGINX_EDGE_IP '$address' is outside EDGE_SUBNET '$subnet'." -ForegroundColor Red
        return $null
    }
    if (Test-CidrOverlap -Left $subnet -Right '172.30.0.0/24') {
        Write-Host "Refusing the acceptance lane: derived edge subnet '$subnet' overlaps the base production default 172.30.0.0/24; an acceptance edge must not attach to a production-shaped edge." -ForegroundColor Red
        return $null
    }
    return [ordered]@{
        Project        = $AcceptanceProject
        ImageTag       = $AcceptanceTag
        Seed           = $Stack.Seed
        Octet          = $octet
        Subnet         = $subnet
        Address        = $address
        Derived        = (-not $hasSubnetOverride -and -not $hasAddressOverride)
    }
}

function Get-GitOpenSslPath {
    # Resolve the OpenSSL binary shipped with Git by absolute path. `openssl` is
    # NOT on PATH on this host; the binary exists only under Git's installation.
    # `git --exec-path` is the sanctioned way to find it, with the directory of
    # the `git` executable as a fallback for installations that answer neither.
    $candidates = @()
    $git = Get-Command git -ErrorAction SilentlyContinue
    if ($git) {
        $execPath = $null
        try { $execPath = (& git --exec-path 2>$null | Select-Object -First 1) } catch { $execPath = $null }
        if ($execPath) {
            $directory = ([string]$execPath).Trim()
            for ($depth = 0; $depth -lt 5; $depth++) {
                if (-not $directory) { break }
                $candidates += (Join-Path $directory 'usr/bin/openssl.exe')
                $candidates += (Join-Path $directory 'mingw64/bin/openssl.exe')
                $directory = Split-Path -Parent $directory
            }
        }
        if ($git.Source) {
            $gitDirectory = Split-Path -Parent $git.Source
            $candidates += (Join-Path $gitDirectory 'usr/bin/openssl.exe')
            $candidates += (Join-Path (Split-Path -Parent $gitDirectory) 'usr/bin/openssl.exe')
            $candidates += (Join-Path $gitDirectory 'mingw64/bin/openssl.exe')
            $candidates += (Join-Path (Split-Path -Parent $gitDirectory) 'mingw64/bin/openssl.exe')
        }
    }
    $seen = @{}
    foreach ($candidate in $candidates) {
        if (-not $candidate) { continue }
        try { $full = [System.IO.Path]::GetFullPath($candidate) } catch { continue }
        if ($seen.ContainsKey($full)) { continue }
        $seen[$full] = $true
        if (-not (Test-Path -LiteralPath $full -PathType Leaf)) { continue }
        $version = $null
        try { $version = (& $full version 2>$null | Select-Object -First 1) } catch { $version = $null }
        if ($LASTEXITCODE -ne 0 -or -not $version) { continue }
        return [ordered]@{ Path = $full; Version = [string]$version }
    }
    return $null
}

function New-AcceptanceTlsMaterial {
    # Mint test-only TLS material for ONE acceptance run under the git-ignored
    # docker/secrets/ tree. Regenerated every run so a stale certificate is never
    # served; never a development or production certificate.
    $openssl = Get-GitOpenSslPath
    if (-not $openssl) {
        Write-Host "Refusing the acceptance lane: no OpenSSL binary could be resolved from the Git installation, and the production edge refuses to serve without TLS." -ForegroundColor Red
        return $null
    }
    $certificate = Join-Path $AcceptanceTlsDir 'cert.pem'
    $keyPath = Join-Path $AcceptanceTlsDir 'key.pem'
    foreach ($path in @($certificate, $keyPath)) {
        if (Test-Path -LiteralPath $path -PathType Container) {
            Write-Host "Acceptance TLS path '$path' is a directory; remove it and re-run." -ForegroundColor Red
            return $null
        }
    }
    $null = [System.IO.Directory]::CreateDirectory($AcceptanceTlsDir)
    $arguments = @(
        'req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-days', '2',
        '-keyout', ($keyPath -replace '\\', '/'),
        '-out', ($certificate -replace '\\', '/'),
        '-subj', '/CN=acceptance-edge',
        '-addext', 'subjectAltName=DNS:nginx,DNS:localhost,IP:127.0.0.1'
    )
    & $openssl.Path @arguments 2>&1 | ForEach-Object { Write-Host $_ }
    if ($LASTEXITCODE -ne 0 -or
        -not (Test-Path -LiteralPath $certificate -PathType Leaf) -or
        -not (Test-Path -LiteralPath $keyPath -PathType Leaf)) {
        Write-Host "The acceptance TLS generator '$($openssl.Path)' failed (exit $LASTEXITCODE); the edge was not started." -ForegroundColor Red
        return $null
    }
    return [ordered]@{
        Certificate = $certificate
        Key         = $keyPath
        Generator   = $openssl.Path
        Version     = $openssl.Version
    }
}

function Get-AcceptanceCredentials {
    # The five names the production base file requires. Generated once per
    # checkout and reused, exactly like the development and test stacks: a
    # restart (or `down -v`) must never rotate a credential a mounted consumer
    # started with. ADMIN_USERNAME is a fixed, valid, non-placeholder identity.
    $existing = Read-EnvPairs -Path $AcceptanceEnvFile
    $credentials = [ordered]@{}
    foreach ($name in $RequiredProductionEnv) {
        if ($name -eq 'ADMIN_USERNAME') { continue }
        $value = ''
        if ($existing.Contains($name)) { $value = [string]$existing[$name] }
        if ([string]::IsNullOrWhiteSpace($value)) { $value = New-StackSecret }
        $credentials[$name] = $value
    }
    $credentials['ADMIN_USERNAME'] = 'acceptance-operator@example.org'
    return $credentials
}

function Write-AcceptanceEnvFile {
    # One generated, git-ignored env file. Compose reads it with `--env-file`;
    # every value is explicit so an inherited development variable cannot supply
    # or weaken an acceptance setting. The staging block records the run's
    # configuration: `live` mounts the normal app_data volume and uses the base
    # 4 GiB reserve; `constrained` mounts the task 370 bounded tmpfs and its
    # positive reserve. The bound/mechanism are still recorded for the
    # constrained run (the live module ignores them). The staged volume name is
    # always declared because the override interpolates it at render time, but in
    # `live` that volume is never provisioned and never mounted.
    param(
        [hashtable] $Credentials,
        [hashtable] $Identity,
        [hashtable] $Tls,
        [hashtable] $Staging,
        [string] $StageMode
    )
    $stagingSource = if ($StageMode -eq 'live') { 'acceptance_live_staging' } else { 'acceptance_staging' }
    $stagingReserve = if ($StageMode -eq 'live') { 4294967296 } else { $Staging.ReserveBytes }
    $lines = @(
        '# Generated by Makefile.ps1 for the production acceptance lane (task 367).'
        '# Do not commit. Regenerated on every run; credentials are reused so a'
        '# restart never rotates a mounted secret.'
        "DATABASE__PASSWORD=$($Credentials['DATABASE__PASSWORD'])"
        "MKOBI_APP_PASSWORD=$($Credentials['MKOBI_APP_PASSWORD'])"
        "JWT__SECRET_KEY=$($Credentials['JWT__SECRET_KEY'])"
        "ADMIN_USERNAME=$($Credentials['ADMIN_USERNAME'])"
        "ADMIN_PASSWORD=$($Credentials['ADMIN_PASSWORD'])"
        'CORS_ORIGINS=["https://acceptance.mkobi.example"]'
        'NGINX_PUBLIC_HOST=localhost'
        "EDGE_SUBNET=$($Identity.Subnet)"
        "NGINX_EDGE_IP=$($Identity.Address)"
        "ACCEPTANCE_IMAGE_TAG=$($Identity.ImageTag)"
        "NGINX_TLS_CERTIFICATE_HOST_PATH=$($Tls.Certificate)"
        "NGINX_TLS_CERTIFICATE_KEY_HOST_PATH=$($Tls.Key)"
        '# Staging configuration (task 370 bounded / task 372 live split).'
        "MKOBI_ACCEPTANCE_STAGE_MODE=$StageMode"
        "MKOBI_ACCEPTANCE_STAGING_SOURCE=$stagingSource"
        "MKOBI_ACCEPTANCE_STAGING_VOLUME=$($Staging.Name)"
        "MKOBI_ACCEPTANCE_STAGING_BOUND_BYTES=$($Staging.BoundBytes)"
        "MKOBI_ACCEPTANCE_STAGING_RESERVE_BYTES=$stagingReserve"
        "MKOBI_ACCEPTANCE_STAGING_MECHANISM=$($Staging.Mechanism)"
    )
    Write-EnvText -Path $AcceptanceEnvFile -Text (($lines -join "`n") + "`n")
}

function Get-AcceptanceEdgeConflicts {
    # Compare the derived edge subnet with every Docker network on the host,
    # ignoring this lane's own project (a leftover from a crashed run is
    # reused by the next `up` rather than reported as a collision). Returns
    # $null when Docker cannot be inspected: a preflight must not guess.
    param([string] $Subnet, [string] $Project)
    $names = @(& docker network ls --format '{{.Name}}' 2>$null)
    if ($LASTEXITCODE -ne 0) { return $null }
    $conflicts = @()
    $inspected = 0
    foreach ($name in $names) {
        if (-not $name) { continue }
        $labels = @(& docker network inspect $name --format '{{index .Labels "com.docker.compose.project"}}' 2>$null)
        $owner = ''
        if ($labels.Count -gt 0) { $owner = [string]$labels[0] }
        if ($owner -eq $Project) { continue }
        $raw = (& docker network inspect $name --format '{{range .IPAM.Config}}{{.Subnet}} {{end}}' 2>$null | Out-String).Trim()
        if ($raw) { $inspected++ }
        foreach ($existing in ($raw -split '\s+' | Where-Object { $_ })) {
            if (Test-CidrOverlap -Left $Subnet -Right $existing) {
                $conflicts += "$name ($existing)"
            }
        }
    }
    return [ordered]@{ Conflicts = $conflicts; Inspected = $inspected; Networks = $names.Count }
}

function Invoke-AcceptancePreflight {
    # Measured host envelope, build-input reachability and the edge-subnet
    # collision check. Any unavailable input refuses BEFORE the build starts and
    # before a container is created, so the lane never hangs on an unreachable
    # registry nor fails half-way through a build. `StageMode` decides whether the
    # bounded staging volume belongs to this run: only the constrained
    # configuration provisions and mounts it, so only there is its size part of
    # the envelope.
    param([hashtable] $Identity, [string] $StageMode = 'constrained')
    $ok = $true
    Write-Host ""
    Write-Host "Acceptance preflight (task 367)" -ForegroundColor Cyan
    Write-Host "  project:       $($Identity.Project)"
    Write-Host "  image tag:     $($Identity.ImageTag)   (development tag: $($Stack.ImageTag))"

    $memTotalRaw = (& docker info --format '{{.MemTotal}}' 2>$null | Select-Object -First 1)
    if ($LASTEXITCODE -ne 0 -or -not $memTotalRaw) {
        Write-Host "  BLOCKED: the Docker engine is unreachable; the acceptance stack cannot be measured or started." -ForegroundColor Red
        return $false
    }
    $memTotalMiB = [int]([int64]$memTotalRaw / 1MB)

    $workingSetMiB = 0
    $liveNames = @(& docker stats --no-stream --format '{{.Name}}|{{.MemUsage}}' 2>$null)
    foreach ($row in $liveNames) {
        $parts = [string]$row -split '\|', 2
        if ($parts.Count -lt 2) { continue }
        $workingSetMiB += (ConvertTo-MiB -Text (($parts[1] -split '/')[0]))
    }

    $declaredMiB = 0
    $declaredParts = @()
    foreach ($entry in $AcceptanceDeclaredLimits.GetEnumerator()) {
        $declaredMiB += [int]$entry.Value
        $declaredParts += "$($entry.Key) $($entry.Value)"
    }
    $reservationMiB = 0
    foreach ($value in $AcceptanceReservations.Values) { $reservationMiB += [int]$value }
    $availableMiB = $memTotalMiB - $workingSetMiB

    # The bounded staging volume is a size-capped tmpfs, so its declared bound is
    # memory this scenario can make resident. Only the constrained configuration
    # provisions and mounts it: the live configuration runs on the host-backed
    # app_data bucket, so a live run must neither pay for nor be refused by a bound
    # it never uses. When the volume is in play, size it from the measured headroom
    # between the lane's start floor and the free VM memory, in power-of-two MiB,
    # and record the decision: the bound is a measured number, not a constant
    # asserted into the envelope. Below the minimum the procedure cannot run.
    $floorWithoutStagingMiB = $reservationMiB + $AcceptanceRunnerReservationMiB
    $headroomMiB = $availableMiB - $floorWithoutStagingMiB
    $stagingMiB = 0
    $reserveMiB = 0
    if ($StageMode -eq 'constrained') {
        $stagingMiB = $AcceptanceStagingMaxBoundMiB
        while ($stagingMiB -gt $AcceptanceStagingMinBoundMiB -and $stagingMiB -gt $headroomMiB) {
            $stagingMiB = [int]($stagingMiB / 2)
        }
        $script:AcceptanceStagingBoundBytes = [int64]$stagingMiB * 1MB
        $script:AcceptanceStagingReserveBytes = [int64]([int]($stagingMiB / 4)) * 1MB
        $reserveMiB = [int]($script:AcceptanceStagingReserveBytes / 1MB)
    }

    $declaredWithRunnerMiB = $declaredMiB + $AcceptanceRunnerLimitMiB
    $floorMiB = $floorWithoutStagingMiB
    Write-Host "  Docker VM memory:        $memTotalMiB MiB"
    Write-Host "  Declared limits:         $(($declaredParts -join ', ')) + migrate (unbounded, transient) + runner $AcceptanceRunnerLimitMiB = $declaredWithRunnerMiB MiB"
    Write-Host "  Declared reservations:   $reservationMiB MiB + runner $AcceptanceRunnerReservationMiB = $floorMiB MiB (the lane's start floor)"
    Write-Host "  Live container working set: $workingSetMiB MiB over $($liveNames.Count) containers (other checkouts are never stopped)"
    Write-Host "  Available for this stack:   $availableMiB MiB"
    if ($StageMode -eq 'constrained') {
        Write-Host "  Bounded staging volume:  $AcceptanceStagingMechanism, ${stagingMiB} MiB bound + ${reserveMiB} MiB positive reserve (headroom ${headroomMiB} MiB)"
    }
    else {
        Write-Host "  Staging configuration:   live, the default app_data bucket (no bounded volume is provisioned or mounted)"
    }
    Write-Host "  Measured edge subnet:    $($Identity.Subnet) (seed $($Identity.Seed), octet $($Identity.Octet))"
    Write-Host "  Measured edge address:   $($Identity.Address)  -> FORWARDED_ALLOW_IPS"

    if ($availableMiB -lt $floorMiB) {
        Write-Host "  BLOCKED: the base production stack cannot fit the measured envelope." -ForegroundColor Red
        Write-Host "    measured envelope: VM ${memTotalMiB} MiB, live working set ${workingSetMiB} MiB, available ${availableMiB} MiB, floor ${floorMiB} MiB (declared reservations + runner reservation)" -ForegroundColor Red
        Write-Host "    owner: the maintainer (Docker VM memory)" -ForegroundColor Red
        Write-Host "    missing input: ${floorMiB} MiB of Docker VM memory free while the other checkouts are resident" -ForegroundColor Red
        return $false
    }
    if ($StageMode -eq 'constrained' -and $stagingMiB -gt $headroomMiB) {
        Write-Host "  BLOCKED: the bounded staging volume cannot fit the measured envelope." -ForegroundColor Red
        Write-Host "    measured envelope: available ${availableMiB} MiB, start floor ${floorMiB} MiB, headroom ${headroomMiB} MiB, minimum bound $AcceptanceStagingMinBoundMiB MiB" -ForegroundColor Red
        Write-Host "    owner: the maintainer (Docker VM memory)" -ForegroundColor Red
        Write-Host "    missing input: $AcceptanceStagingMinBoundMiB MiB of Docker VM memory above the start floor while the other checkouts are resident" -ForegroundColor Red
        return $false
    }


    $driveRoot = [System.IO.Path]::GetPathRoot($CheckoutRoot)
    $freeGiB = 0.0
    try {
        $drive = [System.IO.DriveInfo]::new($driveRoot)
        $freeGiB = [Math]::Round($drive.AvailableFreeSpace / 1GB, 2)
    }
    catch {
        Write-Host "  BLOCKED: free disk on '$driveRoot' could not be measured." -ForegroundColor Red
        return $false
    }
    Write-Host "  Free host disk ($driveRoot): $freeGiB GiB"
    if ($freeGiB -lt 8) {
        Write-Host "  BLOCKED: free host disk ${freeGiB} GiB is below the 8 GiB floor a cold prod build needs." -ForegroundColor Red
        Write-Host "    owner: the maintainer (host disk); missing input: 8 GiB free on $driveRoot" -ForegroundColor Red
        return $false
    }

    $basePresent = (& docker image inspect $PythonBaseImage --format '{{.Id}}' 2>$null | Select-Object -First 1)
    if ($LASTEXITCODE -ne 0 -or -not $basePresent) {
        Write-Host "  Docker Hub ($PythonBaseImage): absent locally; pulling ..."
        & docker pull $PythonBaseImage 2>&1 | ForEach-Object { Write-Host "    $_" }
        if ($LASTEXITCODE -ne 0) {
            Write-Host "  BLOCKED: Docker Hub did not deliver the one missing base image ($PythonBaseImage)." -ForegroundColor Red
            return $false
        }
        Write-Host "  Docker Hub ($PythonBaseImage): pulled" -ForegroundColor Green
    }
    else {
        Write-Host "  Docker Hub ($PythonBaseImage): present in the local content store" -ForegroundColor Green
    }

    foreach ($input in $AcceptanceBuildInputs) {
        try {
            $response = Invoke-WebRequest -Uri $input.Url -TimeoutSec 20 -MaximumRedirection 5
            Write-Host "  $($input.Name): HTTP $($response.StatusCode)" -ForegroundColor Green
        }
        catch {
            $ok = $false
            Write-Host "  $($input.Name): UNREACHABLE ($($_.Exception.Message))" -ForegroundColor Red
        }
    }
    if (-not $ok) {
        Write-Host "  BLOCKED: an external build input is unavailable; refusing rather than starting a build that fails mid-way." -ForegroundColor Red
        Write-Host "    owner: the build environment; missing input: the unreachable registry named above" -ForegroundColor Red
        return $false
    }

    $openssl = Get-GitOpenSslPath
    if (-not $openssl) {
        Write-Host "  BLOCKED: no TLS generator (Git-bundled OpenSSL) and the edge always terminates TLS." -ForegroundColor Red
        Write-Host "    owner: the maintainer (host toolchain); missing input: openssl.exe under the Git installation" -ForegroundColor Red
        return $false
    }
    Write-Host "  TLS generator:  $($openssl.Path) ($($openssl.Version))" -ForegroundColor Green

    $edge = Get-AcceptanceEdgeConflicts -Subnet $Identity.Subnet -Project $Identity.Project
    if ($null -eq $edge) {
        Write-Host "  BLOCKED: existing Docker network subnets could not be inspected." -ForegroundColor Red
        return $false
    }
    if ($edge.Conflicts.Count -gt 0) {
        Write-Host "  BLOCKED: the derived edge subnet $($Identity.Subnet) overlaps an existing Docker network:" -ForegroundColor Red
        foreach ($conflict in $edge.Conflicts) { Write-Host "    $conflict" -ForegroundColor Red }
        Write-Host "    Set ACCEPTANCE_EDGE_SUBNET / NGINX_EDGE_IP to a free block, or remove the conflicting network." -ForegroundColor Red
        return $false
    }
    Write-Host "  Edge subnet collision check: no overlap across $($edge.Networks) Docker networks ($($edge.Inspected) with a subnet)" -ForegroundColor Green
    return $true
}

function Invoke-AcceptanceBuild {
    # Build BEFORE the stack starts: the prod build (apt-get, uv sync, npm ci,
    # vite build) and the running stack cannot share the remaining headroom of a
    # small Docker VM.
    if (-not (Enable-DockerLifecycleBuildKitBuilder)) { return $false }
    Write-Host ""
    Write-Host "Building the acceptance images from the production Dockerfile targets ..." -ForegroundColor Cyan
    docker compose @AcceptanceCompose --profile acceptance build app migrate rq-worker nginx acceptance-runner 2>&1 |
        ForEach-Object { Write-Host $_ }
    if ($LASTEXITCODE -ne 0) {
        Write-Host "The acceptance build failed (exit $LASTEXITCODE); the stack was not started." -ForegroundColor Red
        return $false
    }
    Write-Host "Acceptance build completed at $(Get-Date -Format o); the stack has not been started yet." -ForegroundColor Green
    return $true
}

function Invoke-AcceptanceUp {
    # Start the base production stack under the acceptance project. The edge's
    # host ports are Docker-assigned; nothing here allocates a fixed port.
    Write-Host ""
    Write-Host "Starting the base production stack as project '$AcceptanceProject' ..." -ForegroundColor Cyan
    docker compose @AcceptanceCompose up -d --wait --wait-timeout $AcceptanceUpTimeout db redis migrate app nginx queue-metrics 2>&1 |
        ForEach-Object { Write-Host $_ }
    if ($LASTEXITCODE -ne 0) {
        docker compose @AcceptanceCompose ps -a 2>&1 | ForEach-Object { Write-Host $_ }
        Write-Host "The production-shaped services did not become ready (exit $LASTEXITCODE)." -ForegroundColor Red
        return $false
    }
    # rq-worker is started but not gated: its registry probe can lag the other
    # readiness signals, so its recorded state is reported rather than used to
    # abort a lane whose evidence is the production ingress and the test module.
    docker compose @AcceptanceCompose up -d rq-worker 2>&1 | ForEach-Object { Write-Host $_ }
    if ($LASTEXITCODE -ne 0) {
        Write-Host "The rq-worker service did not start (exit $LASTEXITCODE)." -ForegroundColor Red
        return $false
    }
    docker compose @AcceptanceCompose ps 2>&1 | ForEach-Object { Write-Host $_ }
    return $true
}

function Get-AcceptancePublishedPort {
    # Read back the host port Docker actually assigned to a published edge port.
    param([Parameter(Mandatory)] [int] $ContainerPort)
    $bindings = @(& docker compose @AcceptanceCompose port nginx $ContainerPort 2>$null | Where-Object { $_ })
    if ($LASTEXITCODE -ne 0 -or $bindings.Count -eq 0) { return 0 }
    $parts = ([string]$bindings[0]).Split(':')
    $port = 0
    if (-not [int]::TryParse($parts[$parts.Count - 1].Trim(), [ref]$port)) { return 0 }
    return $port
}

function Write-AcceptanceRuntimeEvidence {
    # Record the ACTUAL running settings for the services the acceptance criteria
    # name: the image reference, the user, the read-only root filesystem and the
    # forwarded-header trust value. No secret is read or printed.
    param([int] $HttpsPort, [int] $HttpPort)
    Write-Host ""
    Write-Host "Runtime evidence (actual container settings, not the render):" -ForegroundColor Cyan
    $format = '{{.Name}} image=' + '{{.Config.Image}}' +
        ' image_id=' + '{{.Image}}' +
        ' user=' + '{{if .Config.User}}{{.Config.User}}{{else}}(image default){{end}}' +
        ' read_only_rootfs=' + '{{.HostConfig.ReadonlyRootfs}}'
    foreach ($service in @('db', 'redis', 'migrate', 'app', 'rq-worker', 'queue-metrics', 'nginx')) {
        $ids = @(& docker compose @AcceptanceCompose ps -q $service 2>$null | Where-Object { $_ })
        if ($ids.Count -eq 0) {
            Write-Host "  $service`: no container"
            continue
        }
        docker inspect --format $format @ids 2>&1 | ForEach-Object { Write-Host "  $_" }
    }
    $appIds = @(& docker compose @AcceptanceCompose ps -q app 2>$null | Where-Object { $_ })
    if ($appIds.Count -gt 0) {
        $forwarded = @(& docker inspect --format '{{range .Config.Env}}{{println .}}{{end}}' @appIds 2>$null |
            Where-Object { $_ -like 'FORWARDED_ALLOW_IPS=*' } | Select-Object -First 1)
        if ($forwarded.Count -gt 0) { Write-Host "  app environment: $($forwarded[0])" }
    }
    Write-Host "  edge published: https=127.0.0.1:$HttpsPort (container 443) http=127.0.0.1:$HttpPort (container 80)"
}

function Invoke-AcceptanceRun {
    # The Dockerfile `test` stage is the runner: the prod image carries no pytest
    # and must not. Selection is forwarded to pytest verbatim (module path or
    # node id); no marker is introduced.
    param([string[]] $PytestArgs)
    Write-Host ""
    Write-Host "Running through the test stage: pytest $($PytestArgs -join ' ')" -ForegroundColor Cyan
    docker compose @AcceptanceCompose --profile acceptance run --rm --no-deps -e 'COVERAGE_FILE=/tmp/.coverage' acceptance-runner pytest @PytestCacheArgs @PytestArgs 2>&1 |
        ForEach-Object { Write-Host $_ }
    return $LASTEXITCODE
}

function Invoke-AcceptanceScenario {
    # The reusable scenario: one request through the real nginx ingress and TLS
    # path. The in-network service name is the primary path; the Docker-assigned
    # loopback port is the operator path. The in-network probe verifies the run's
    # own certificate with --cacert, so the handshake is graded, not bypassed.
    param([string] $Name, [int] $HttpsPort, [int] $HttpPort)
    if ($Name -eq 'joint-ingestion') {
        # Live configuration (default app_data staging): the scenarios that
        # must succeed, plus the parser-slot saturation/release phase. The
        # bounded volume cannot carry a successful managed batch (the worker
        # reserves max_intermediate_bytes above the reserve), so no successful
        # managed upload runs here.
        $liveNodeIds = @(
            'tests/test_live_joint_upload_acceptance.py::test_the_client_reaches_only_the_tls_edge',
            'tests/test_live_joint_upload_acceptance.py::test_both_routes_accept_below_and_above_the_rollover',
            'tests/test_live_joint_upload_acceptance.py::test_accepted_uploads_reach_terminal_state_and_persist',
            'tests/test_live_joint_upload_acceptance.py::test_parser_slots_saturate_with_real_concurrency',
            'tests/test_live_joint_upload_acceptance.py::test_excess_admission_is_refused_with_retryable_problem',
            'tests/test_live_joint_upload_acceptance.py::test_slots_and_resources_are_released',
            '-o', 'log_cli=true', '--log-cli-level=INFO'
        )
        return (Invoke-AcceptanceRun -PytestArgs $liveNodeIds)
    }
    if ($Name -eq 'joint-ingestion-constrained') {
        # Constrained configuration (task 370 bounded tmpfs): only the
        # scenarios where the upload must be refused. A refused upload never
        # reaches the worker, so the bounded volume is sufficient here.
        $constrainedNodeIds = @(
            'tests/test_live_joint_upload_acceptance.py::test_the_client_reaches_only_the_tls_edge',
            'tests/test_live_joint_upload_acceptance.py::test_known_size_and_streamed_rejection_are_distinct',
            'tests/test_live_joint_upload_acceptance.py::test_rejection_leaves_no_side_effects',
            'tests/test_live_joint_upload_acceptance.py::test_recovery_follows_capacity_return',
            'tests/test_live_joint_upload_acceptance.py::test_constrained_mount_is_the_admission_filesystem',
            '-o', 'log_cli=true', '--log-cli-level=INFO'
        )
        return (Invoke-AcceptanceRun -PytestArgs $constrainedNodeIds)
    }
    if ($Name -ne 'edge-tls') {
        Write-Host "Unknown acceptance scenario '$Name'. Supported: $($SupportedAcceptanceScenarios -join ', ')." -ForegroundColor Red
        return 2
    }
    $script = (@(
        'set -eu',
        "https=`$(curl -sS --cacert /run/acceptance/tls/cert.pem -o /tmp/health.body -w '%{http_code}' https://nginx/health)",
        "plain=`$(curl -sS -o /dev/null -w '%{http_code}' http://nginx/health)",
        "redirect=`$(curl -sS -o /dev/null -w '%{http_code}' http://nginx/)",
        "printf 'in-network https://nginx/health -> %s\n' `"`$https`"",
        "printf 'in-network http://nginx/health  -> %s\n' `"`$plain`"",
        "printf 'in-network http://nginx/        -> %s (expected 308)\n' `"`$redirect`"",
        "grep -q healthy /tmp/health.body",
        '[ "$https" = "200" ]',
        '[ "$plain" = "200" ]',
        '[ "$redirect" = "308" ]'
    ) -join "`n")
    Write-Host ""
    Write-Host "Acceptance scenario '$Name': in-network edge/TLS path (service name 'nginx')" -ForegroundColor Cyan
    docker compose @AcceptanceCompose --profile acceptance run --rm --no-deps acceptance-runner sh -c $script 2>&1 |
        ForEach-Object { Write-Host $_ }
    if ($LASTEXITCODE -ne 0) { return $LASTEXITCODE }

    if ($HttpsPort -le 0 -or $HttpPort -le 0) {
        Write-Host "The edge published no dynamic host port; the operator path cannot be exercised." -ForegroundColor Red
        return 1
    }
    Write-Host "Acceptance scenario '$Name': operator path on the Docker-assigned loopback port" -ForegroundColor Cyan
    $httpsCode = (& curl.exe -sS -k -o NUL -w '%{http_code}' "https://127.0.0.1:$HttpsPort/health")
    $httpsExit = $LASTEXITCODE
    Write-Host "  https://127.0.0.1:$HttpsPort/health -> $httpsCode"
    if ($httpsExit -ne 0 -or $httpsCode -ne '200') { return 1 }
    $httpCode = (& curl.exe -sS -o NUL -w '%{http_code}' "http://127.0.0.1:$HttpPort/")
    $httpExit = $LASTEXITCODE
    Write-Host "  http://127.0.0.1:$HttpPort/ -> $httpCode (expected 308)"
    if ($httpExit -ne 0 -or $httpCode -ne '308') { return 1 }
    return 0
}

function Invoke-AcceptanceDown {
    # Remove only this acceptance project's containers, networks and volumes.
    Write-Host ""
    Write-Host "Tearing down project '$AcceptanceProject' (its containers, networks and volumes only) ..." -ForegroundColor Cyan
    return Invoke-AcceptanceComposeTeardown -DownArguments @('-v', '--remove-orphans')
}

function Get-AcceptanceCleanupPlaceholders {
    # Deterministic, non-secret values for every `${VAR:?}` name the acceptance
    # compose files interpolate. The staging coordinates are derived and the
    # credentials are fixed dummies, so teardown never reads, writes, creates or
    # validates docker/secrets/acceptance.env.
    $placeholders = [ordered]@{}
    foreach ($key in $AcceptanceCleanupPlaceholderKeys) {
        switch ($key) {
            'DATABASE__PASSWORD' { $placeholders[$key] = 'cleanup-placeholder-database-password' }
            'MKOBI_APP_PASSWORD' { $placeholders[$key] = 'cleanup-placeholder-app-password' }
            'JWT__SECRET_KEY' { $placeholders[$key] = 'cleanup-placeholder-jwt-secret' }
            'ADMIN_USERNAME' { $placeholders[$key] = 'cleanup-placeholder-admin' }
            'ADMIN_PASSWORD' { $placeholders[$key] = 'cleanup-placeholder-admin-password' }
            'ACCEPTANCE_IMAGE_TAG' { $placeholders[$key] = $AcceptanceTag }
            'MKOBI_ACCEPTANCE_STAGING_BOUND_BYTES' { $placeholders[$key] = [string]$AcceptanceStagingBoundBytes }
            'MKOBI_ACCEPTANCE_STAGING_RESERVE_BYTES' { $placeholders[$key] = [string]$AcceptanceStagingReserveBytes }
            'MKOBI_ACCEPTANCE_STAGING_MECHANISM' { $placeholders[$key] = $AcceptanceStagingMechanism }
            'MKOBI_ACCEPTANCE_STAGING_VOLUME' { $placeholders[$key] = Get-AcceptanceStagingVolumeName }
        }
    }
    return $placeholders
}

function Invoke-AcceptanceComposeTeardown {
    # Env-independent acceptance teardown: the explicit project and compose
    # files define every resource name, and the derived staging coordinates plus
    # fixed dummy credentials satisfy every `${VAR:?}` interpolation without the
    # generated acceptance.env. Both profiles are passed because `--profile
    # production` alone omits the acceptance-runner service. The temporary env
    # file lives outside docker/secrets/ so an ambient `.env` cannot inject
    # anything, and it is deleted in `finally`.
    param([string[]] $DownArguments = @())
    $placeholders = Get-AcceptanceCleanupPlaceholders
    $tempEnvFile = Join-Path ([System.IO.Path]::GetTempPath()) ("mkobi-acceptance-cleanup-{0}.env" -f [guid]::NewGuid().ToString('N'))
    $lines = foreach ($key in $AcceptanceCleanupPlaceholderKeys) { "$key=$($placeholders[$key])" }
    try {
        [System.IO.File]::WriteAllLines($tempEnvFile, [string[]]@($lines))
        $compose = @('-p', $AcceptanceProject, '--env-file', $tempEnvFile)
        foreach ($composeFile in $AcceptanceComposeFiles) { $compose += @('-f', $composeFile) }
        $compose += @('--profile', 'production', '--profile', 'acceptance')
        $result = Invoke-CleanupCompose -Compose $compose -Arguments (@('down') + @($DownArguments)) -Environment $placeholders
        $result.Output | ForEach-Object { Write-Host $_ }
        return $result.ExitCode
    }
    finally {
        Remove-Item -LiteralPath $tempEnvFile -Force -ErrorAction SilentlyContinue
    }
}

function Get-AcceptanceStagingVolumeName {
    # An EXTERNAL volume ignores the Compose project prefix, so its name is
    # exactly what is passed. Derive it from the checkout identity (research
    # §7.3) with the same 63-character project-name truncation, so it cannot
    # collide with the main checkout's volumes, a sibling worktree's volumes or
    # the base definition's own `app_data` / `postgres_data` / `redis_data`.
    $name = "$DevProject-acceptance-staging"
    if ($name.Length -gt 63) { $name = $name.Substring(0, 63).TrimEnd('-') }
    return $name
}

function Get-AcceptanceJsonRecord {
    # Parse the one JSON line a service-side program printed. Compose adds its
    # own progress lines, so only a line opening with `{` is a record.
    param([hashtable] $Result)
    foreach ($line in $Result.Lines) {
        $text = ([string]$line).Trim()
        if (-not $text.StartsWith('{')) { continue }
        try { return $text | ConvertFrom-Json } catch { continue }
    }
    return $null
}

function Assert-AcceptanceStagingVolumeOwnership {
    # `Assert-ProjectOwnership` covers containers only and `down -v` does not
    # remove an external volume, so the acceptance asserts the volume's own
    # `com.mkobi.acceptance.worktree` label before removing it. `docker volume
    # prune` is never used: an unlabelled or foreign volume is left alone.
    param([string] $Name)
    try {
        $raw = (& docker volume inspect $Name --format '{{json .Labels}}' 2>$null | Select-Object -First 1)
        $inspectExit = $LASTEXITCODE
    }
    catch {
        $raw = $null
        $inspectExit = 1
    }
    if ($inspectExit -ne 0 -or -not $raw) {
        Write-Host "  refusing to remove '$Name': label $AcceptanceStagingVolumeLabel could not be verified; it is not removed." -ForegroundColor Red
        return $false
    }
    $labels = $null
    try { $labels = $raw | ConvertFrom-Json } catch { $labels = $null }
    $owner = ''
    if ($labels) { $owner = [string]$labels.$AcceptanceStagingVolumeLabel }
    if ($owner -ne $AcceptanceProject) {
        Write-Host "  refusing to remove '$Name': label $AcceptanceStagingVolumeLabel is '$owner', not '$AcceptanceProject'." -ForegroundColor Red
        return $false
    }
    return $true
}

function Initialize-AcceptanceStagingVolume {
    # Setup phase. Measured order for the `tmpfs` variant (research A6): create
    # the labelled named volume, then attach it. The filesystem root is created
    # with uid 100 / gid 101 and mode 0700 -- the `app` user both services run
    # as -- so the non-root services can write the bucket and nothing else can.
    # A leftover from a crashed run is removed and recreated only after its
    # acceptance label proves it is this checkout's. Returns an ordered result
    # `{ Ok; Created }`: `Created` becomes true immediately after `volume create`
    # succeeds, so a later options/label failure still triggers the guarded
    # cleanup in the caller's `finally`. A foreign-labelled volume returns
    # `Ok = false; Created = false` and is never removed.
    param([string] $Name)
    $boundMiB = [int]($AcceptanceStagingBoundBytes / 1MB)
    $reserveMiB = [int]($AcceptanceStagingReserveBytes / 1MB)
    Write-Host ""
    Write-Host "Provisioning the bounded staging volume '$Name' ($AcceptanceStagingMechanism, ${boundMiB} MiB, positive reserve ${reserveMiB} MiB) ..." -ForegroundColor Cyan
    try {
        $existing = @(& docker volume ls --filter "name=$Name" --format '{{.Name}}' 2>$null | Where-Object { $_ -eq $Name })
        $listExit = $LASTEXITCODE
    }
    catch {
        $existing = @()
        $listExit = 1
    }
    if ($listExit -ne 0) {
        Write-Host "  the Docker volume list could not be read." -ForegroundColor Red
        return [ordered]@{ Ok = $false; Created = $false }
    }
    if ($existing.Count -gt 0) {
        Write-Host "  a volume with this name already exists; it is this checkout's only if its label says so."
        if (-not (Assert-AcceptanceStagingVolumeOwnership -Name $Name)) {
            return [ordered]@{ Ok = $false; Created = $false }
        }
        docker volume rm $Name 2>&1 | ForEach-Object { Write-Host "    $_" }
        if ($LASTEXITCODE -ne 0) {
            Write-Host "  the leftover volume is in use; tearing down this checkout's own acceptance project once and retrying ..."
            $null = Invoke-AcceptanceComposeTeardown -DownArguments @('-v', '--remove-orphans')
            docker volume rm $Name 2>&1 | ForEach-Object { Write-Host "    $_" }
            if ($LASTEXITCODE -ne 0) {
                Write-Host "  the leftover staging volume could not be removed; refusing to start." -ForegroundColor Red
                return [ordered]@{ Ok = $false; Created = $false }
            }
        }
    }
    docker volume create --driver local `
        --label "$AcceptanceStagingVolumeLabel=$AcceptanceProject" `
        --opt type=tmpfs --opt device=tmpfs `
        --opt "o=size=$AcceptanceStagingBoundBytes,uid=100,gid=101,mode=0700" `
        $Name 2>&1 | ForEach-Object { Write-Host "  $_" }
    if ($LASTEXITCODE -ne 0) {
        Write-Host "  the bounded staging volume could not be created." -ForegroundColor Red
        return [ordered]@{ Ok = $false; Created = $false }
    }
    $created = $true
    $options = (& docker volume inspect $Name --format '{{json .Options}}' 2>$null | Select-Object -First 1)
    if ($LASTEXITCODE -ne 0 -or -not ($options -match '"type":"tmpfs"')) {
        Write-Host "  the created volume does not report the declared tmpfs mechanism: $options" -ForegroundColor Red
        return [ordered]@{ Ok = $false; Created = $created }
    }
    if (-not (Assert-AcceptanceStagingVolumeOwnership -Name $Name)) {
        return [ordered]@{ Ok = $false; Created = $created }
    }
    Write-Host "  provisioned: $options" -ForegroundColor Green
    Write-Host "  label:       $AcceptanceStagingVolumeLabel=$AcceptanceProject" -ForegroundColor Green
    return [ordered]@{ Ok = $true; Created = $created }
}

function Remove-AcceptanceStagingVolume {
    # Cleanup phase. Measured order for the `tmpfs` variant (research A6):
    # `compose down` (the caller runs it first), then `docker volume rm`. The
    # loopback variant adds `umount` and `losetup -d` before the removal because
    # its mount survives `compose down`; this run never creates either. Ownership
    # is asserted from the volume's label before removal. A failed list is a
    # failure, never "not present".
    param([string] $Name)
    Write-Host ""
    Write-Host "Removing the bounded staging volume '$Name' ..." -ForegroundColor Cyan
    try {
        $present = @(& docker volume ls --filter "name=$Name" --format '{{.Name}}' 2>$null | Where-Object { $_ -eq $Name })
        $listExit = $LASTEXITCODE
    }
    catch {
        $present = @()
        $listExit = 1
    }
    if ($listExit -ne 0) {
        Write-Host "  the Docker volume list could not be read; '$Name' is not removed." -ForegroundColor Red
        return $false
    }
    if ($present.Count -eq 0) {
        Write-Host "  not present; nothing to remove." -ForegroundColor Green
        return $true
    }
    if (-not (Assert-AcceptanceStagingVolumeOwnership -Name $Name)) { return $false }
    docker volume rm $Name 2>&1 | ForEach-Object { Write-Host "  $_" }
    if ($LASTEXITCODE -ne 0) {
        Write-Host "  the staging volume is still in use; it is left for the operator and never pruned." -ForegroundColor Red
        return $false
    }
    Write-Host "  removed." -ForegroundColor Green
    return $true
}

function Invoke-AcceptanceServiceScript {
    # Run one short Python program inside a RUNNING acceptance service. `exec`
    # invokes the interpreter directly (no shell), so the program is exactly one
    # argv element and no quoting layer reinterprets it.
    param([string] $Service, [string] $Script)
    $lines = @(& docker compose @AcceptanceCompose exec -T $Service /app/.venv/bin/python -c $Script 2>&1)
    $exit = $LASTEXITCODE
    return [ordered]@{ ExitCode = $exit; Lines = @($lines) }
}

function Invoke-AcceptanceStagingVerification {
    # Verification and execution phases of the constrained-volume procedure.
    #
    # Verification records what the REAL services see: the filesystem-reported
    # total at the bucket, the device identity (a nested mount, not the data
    # volume root), the non-root writer, and one file written by `app` and read
    # by `rq-worker`.
    #
    # Execution produces the filesystem's real refusal with a writer that does
    # NOT preflight against the reserve (research A5): a direct write at
    # `/app/data/tmp_uploads` INSIDE the app container. The record is left in
    # the git-ignored secrets tree for the module, which reproduces the same
    # refusal from its own process and asserts the application-level 503
    # separately. The probe file stays on the volume so the module starts from
    # the bound rather than filling it twice.
    param([string] $Name)
    $factsScript = @'
import json, os
root = '/app/data/tmp_uploads'
staging = os.statvfs(root)
record = {
    'total_bytes': staging.f_blocks * staging.f_frsize,
    'free_bytes': staging.f_bavail * staging.f_frsize,
    'device': os.stat(root).st_dev,
    'data_device': os.stat('/app/data').st_dev,
    'euid': os.geteuid(),
}
proof = os.path.join(root, '.acceptance', 'shared-proof.txt')
try:
    with open(proof, encoding='utf-8') as handle:
        record['shared_proof'] = handle.read()
except OSError:
    record['shared_proof'] = ''
print(json.dumps(record))
'@
    $proofScript = @'
import os
root = '/app/data/tmp_uploads/.acceptance'
os.makedirs(root, exist_ok=True)
with open(os.path.join(root, 'shared-proof.txt'), 'w', encoding='utf-8') as handle:
    handle.write('written-by-app')
print('written-by-app')
'@
    $probeScript = @'
import errno, json, os
root = '/app/data/tmp_uploads/.acceptance'
os.makedirs(root, exist_ok=True)
path = os.path.join(root, 'app-enospc-probe.bin')
block = b'\0' * (1024 * 1024)
written = 0
value = 0
name = 'none'
descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
try:
    while True:
        written += os.write(descriptor, block)
except OSError as error:
    value = int(error.errno or 0)
    name = errno.errorcode.get(error.errno, str(error.errno))
finally:
    os.close(descriptor)
staging = os.statvfs('/app/data/tmp_uploads')
print(json.dumps({
    'path': path,
    'errno': value,
    'errno_name': name,
    'bytes_written': written,
    'free_bytes_after': staging.f_bavail * staging.f_frsize,
    'euid': os.geteuid(),
}))
'@

    Write-Host ""
    Write-Host "Verifying the bounded staging volume (real services, not the render) ..." -ForegroundColor Cyan
    $appFacts = Get-AcceptanceJsonRecord -Result (Invoke-AcceptanceServiceScript -Service 'app' -Script $factsScript)
    if (-not $appFacts) {
        Write-Host "  the app service did not report the staging filesystem." -ForegroundColor Red
        return $false
    }
    Write-Host "  app       total=$($appFacts.total_bytes) B free=$($appFacts.free_bytes) B device=$($appFacts.device) data_device=$($appFacts.data_device) euid=$($appFacts.euid)"

    $write = Invoke-AcceptanceServiceScript -Service 'app' -Script $proofScript
    if ($write.ExitCode -ne 0) {
        Write-Host "  the app service could not write the shared proof file." -ForegroundColor Red
        return $false
    }
    $workerFacts = Get-AcceptanceJsonRecord -Result (Invoke-AcceptanceServiceScript -Service 'rq-worker' -Script $factsScript)
    if (-not $workerFacts) {
        Write-Host "  the rq-worker service did not report the staging filesystem." -ForegroundColor Red
        return $false
    }
    Write-Host "  rq-worker total=$($workerFacts.total_bytes) B free=$($workerFacts.free_bytes) B device=$($workerFacts.device) data_device=$($workerFacts.data_device) euid=$($workerFacts.euid)"
    Write-Host "  shared file written by app, read by rq-worker: '$($workerFacts.shared_proof)'"

    if ($appFacts.total_bytes -ne $AcceptanceStagingBoundBytes -or $workerFacts.total_bytes -ne $AcceptanceStagingBoundBytes) {
        Write-Host "  both services must report the declared bound ($AcceptanceStagingBoundBytes B) as the filesystem total." -ForegroundColor Red
        return $false
    }
    if ($appFacts.device -ne $workerFacts.device) {
        Write-Host "  app and rq-worker must observe the same bounded filesystem." -ForegroundColor Red
        return $false
    }
    if ($appFacts.device -eq $appFacts.data_device) {
        Write-Host "  the bound must be a nested mount at the bucket, not the app_data root." -ForegroundColor Red
        return $false
    }
    if ($workerFacts.shared_proof -ne 'written-by-app') {
        Write-Host "  a file written by app on the bounded filesystem must be readable by rq-worker." -ForegroundColor Red
        return $false
    }
    if ($appFacts.euid -ne 100 -or $workerFacts.euid -ne 100) {
        Write-Host "  both services must write the bucket as the non-root app user (uid 100)." -ForegroundColor Red
        return $false
    }

    Write-Host "  refusing a non-preflighting write inside the app container (the filesystem's own ENOSPC) ..." -ForegroundColor Cyan
    $enospc = Get-AcceptanceJsonRecord -Result (Invoke-AcceptanceServiceScript -Service 'app' -Script $probeScript)
    if (-not $enospc) {
        Write-Host "  the app container did not report the direct-write outcome." -ForegroundColor Red
        return $false
    }
    Write-Host "  app write: errno=$($enospc.errno) ($($enospc.errno_name)) written=$($enospc.bytes_written) B free_after=$($enospc.free_bytes_after) B euid=$($enospc.euid)"
    if ($enospc.errno -ne 28 -or $enospc.bytes_written -le 0) {
        Write-Host "  the direct, non-preflighting write must reach the filesystem's ENOSPC (errno 28)." -ForegroundColor Red
        return $false
    }

    $record = [ordered]@{
        mechanism      = $AcceptanceStagingMechanism
        volume         = $Name
        bound_bytes    = $AcceptanceStagingBoundBytes
        reserve_bytes  = $AcceptanceStagingReserveBytes
        app            = $appFacts
        worker         = $workerFacts
        enospc         = $enospc
    }
    $null = [System.IO.Directory]::CreateDirectory((Split-Path -Parent $AcceptanceStagingRecord))
    [System.IO.File]::WriteAllText($AcceptanceStagingRecord, (($record | ConvertTo-Json -Depth 6) + "`n"))
    Write-Host "  record: $AcceptanceStagingRecord" -ForegroundColor Green
    return $true
}

function Show-AcceptanceHelp {
    Write-Host "Production acceptance lane (task 367)"
    Write-Host ""
    Write-Host 'Usage: .\Makefile.ps1 test-acceptance <pytest args...>'
    Write-Host '       .\Makefile.ps1 test-acceptance --scenario edge-tls'
    Write-Host '       .\Makefile.ps1 test-acceptance [--no-build] <pytest args...>'
    Write-Host '       .\Makefile.ps1 test-acceptance --scenario joint-ingestion'
    Write-Host '       .\Makefile.ps1 test-acceptance --scenario joint-ingestion-constrained'
    Write-Host ""
    Write-Host 'Selection is forwarded to pytest verbatim: a module path or a pytest node id,'
    Write-Host 'e.g. tests/test_container_legacy_upload_residence.py or'
    Write-Host 'tests/test_auth_service.py::TestAuthService::test_case.'
    Write-Host ""
    Write-Host 'The stack is the base docker/docker-compose.yml under the production profile,'
    Write-Host 'with docker/docker-compose.acceptance.yml layered over it. It is started under'
    Write-Host "this checkout's own acceptance project, built from the prod target and torn"
    Write-Host 'down (containers, networks, volumes) after the run, success or failure.'
    Write-Host ''
    Write-Host 'Staging configurations (task 370 bounded / task 372 split):'
    Write-Host '  live        default host-backed staging at UPLOAD__TEMP_DIR, base 4 GiB reserve.'
    Write-Host '              joint-ingestion proves success, worker lifecycle, slot saturation'
    Write-Host '              and release. A module-path run of the joint module defaults here.'
    Write-Host '  constrained task 370 bounded tmpfs, measured bound and positive reserve; the'
    Write-Host '              lane verifies both services and probes the real ENOSPC.'
    Write-Host '              joint-ingestion-constrained proves the known-size and streamed'
    Write-Host '              refusals, their side effects, recovery and the shared filesystem.'
    Write-Host '  .\Makefile.ps1 test-acceptance tests/test_constrained_volume_acceptance.py'
    Write-Host "Task 282's joint gate itself stays out of scope; task 282 owns the verdict."
}

function Invoke-TestAcceptance {
    param([string[]] $Argv)
    $scenario = $null
    $pytestArgs = @()
    $skipBuild = $false
    for ($index = 0; $index -lt $Argv.Count; $index++) {
        $argument = [string]$Argv[$index]
        if ($argument -eq '--scenario') {
            if ($index + 1 -ge $Argv.Count) {
                Write-Host 'Usage: .\Makefile.ps1 test-acceptance --scenario <name>' -ForegroundColor Red
                $global:LASTEXITCODE = 2
                return
            }
            $index++
            $scenario = [string]$Argv[$index]
            continue
        }
        if ($argument -eq '--no-build') { $skipBuild = $true; continue }
        if ($argument -eq '--help' -or $argument -eq '-h') { Show-AcceptanceHelp; $global:LASTEXITCODE = 0; return }
        $pytestArgs += $argument
    }
    if ($scenario -and $pytestArgs.Count -gt 0) {
        Write-Host 'Usage: select either a named scenario or pytest arguments, not both.' -ForegroundColor Red
        $global:LASTEXITCODE = 2
        return
    }
    if (-not $scenario -and $pytestArgs.Count -eq 0) {
        Show-AcceptanceHelp
        $global:LASTEXITCODE = 2
        return
    }
    if ($scenario -and ($SupportedAcceptanceScenarios -notcontains $scenario)) {
        Write-Host "Unknown acceptance scenario '$scenario'. Supported: $($SupportedAcceptanceScenarios -join ', ')." -ForegroundColor Red
        $global:LASTEXITCODE = 2
        return
    }

    # Which staging configuration this invocation proves. The live (default
    # app_data) configuration carries the success/lifecycle/saturation/release
    # scenarios; the constrained (bounded tmpfs) configuration carries the
    # refusal/recovery/shared-filesystem scenarios. A module-path run of the
    # joint module defaults to live; every other selection (the 370 module,
    # edge-tls) keeps the bounded configuration it was built for.
    $pytestSelection = ($pytestArgs -join ' ')
    $stageMode = 'constrained'
    if ($scenario -eq 'joint-ingestion') {
        $stageMode = 'live'
    }
    elseif (-not $scenario -and $pytestSelection -like '*test_live_joint_upload_acceptance*') {
        $stageMode = 'live'
    }

    $identity = Get-AcceptanceIdentity
    if (-not $identity) { $global:LASTEXITCODE = 1; return }

    if (-not (Invoke-AcceptancePreflight -Identity $identity -StageMode $stageMode)) {
        Write-Host ""
        Write-Host "BLOCKED: the acceptance lane refused to start. Nothing was built, started or removed." -ForegroundColor Red
        $global:LASTEXITCODE = 1
        return
    }

    $credentials = Get-AcceptanceCredentials
    Initialize-RedisSecrets -Target 'acceptance'
    $tls = New-AcceptanceTlsMaterial
    if (-not $tls) {
        Write-Host "BLOCKED: the acceptance stack cannot serve the mandatory TLS path. Nothing was built or started." -ForegroundColor Red
        $global:LASTEXITCODE = 1
        return
    }
    $stagingName = Get-AcceptanceStagingVolumeName
    $staging = [ordered]@{
        Name        = $stagingName
        BoundBytes  = $AcceptanceStagingBoundBytes
        ReserveBytes = $AcceptanceStagingReserveBytes
        Mechanism   = $AcceptanceStagingMechanism
    }
    Write-AcceptanceEnvFile -Credentials $credentials -Identity $identity -Tls $tls -Staging $staging -StageMode $stageMode
    Write-Host "  TLS material:   $($tls.Certificate) (generated by $($tls.Generator))"
    Write-Host "  Env file:       $AcceptanceEnvFile"
    Write-Host "  Staging config: $stageMode$(if ($stageMode -eq 'live') { ' (default app_data staging, base 4 GiB reserve)' } else { " (bounded tmpfs, $([int]($AcceptanceStagingBoundBytes / 1MB)) MiB bound, $([int]($AcceptanceStagingReserveBytes / 1MB)) MiB reserve)" })"
    if ($stageMode -eq 'live') {
        # The runner bind-mounts the probe record read-only; a live run skips the
        # in-app probe, so write a placeholder file instead of letting Docker
        # create a directory at that path.
        $probeDir = Split-Path -Parent $AcceptanceStagingRecord
        $null = [System.IO.Directory]::CreateDirectory($probeDir)
        [System.IO.File]::WriteAllText($AcceptanceStagingRecord, ('{"mode":"live"}' + "`n"))
    }

    $runExit = 1
    $started = $false
    $provisioned = $false
    try {
        if (-not $skipBuild) {
            if (-not (Invoke-AcceptanceBuild)) { return }
        }
        if ($stageMode -eq 'constrained') {
            # Only the constrained configuration mounts the bounded tmpfs; the live
            # run uses the host-backed app_data bucket and provisions nothing.
            $stagingResult = Initialize-AcceptanceStagingVolume -Name $stagingName
            # `Created` is true as soon as `docker volume create` succeeds, so a
            # later options/label refusal still triggers the label-guarded removal
            # in `finally`. A foreign-labelled volume reports Created = false.
            if ($stagingResult.Created) { $provisioned = $true }
            if (-not $stagingResult.Ok) {
                Write-Host ""
                Write-Host "BLOCKED: the bounded staging volume could not be provisioned. Nothing was started." -ForegroundColor Red
                return
            }
        }
        $started = $true
        if (-not (Invoke-AcceptanceUp)) { return }
        $httpsPort = Get-AcceptancePublishedPort -ContainerPort 443
        $httpPort = Get-AcceptancePublishedPort -ContainerPort 80
        Write-Host "Edge published loopback ports: https=127.0.0.1:$httpsPort http=127.0.0.1:$httpPort"
        Write-AcceptanceRuntimeEvidence -HttpsPort $httpsPort -HttpPort $httpPort
        $verified = $true
        if ($stageMode -eq 'constrained') {
            $verified = Invoke-AcceptanceStagingVerification -Name $stagingName
        }
        if (-not $verified) {
            Write-Host ""
            Write-Host "BLOCKED: the bounded staging volume did not verify against both services; the selected run was not started." -ForegroundColor Red
            $runExit = 1
        }
        elseif ($scenario) {
            $runExit = Invoke-AcceptanceScenario -Name $scenario -HttpsPort $httpsPort -HttpPort $httpPort
        }
        else {
            $runExit = Invoke-AcceptanceRun -PytestArgs $pytestArgs
        }
    }
    finally {
        if ($started) {
            $downExit = Invoke-AcceptanceDown
            if ($downExit -ne 0 -and $runExit -eq 0) { $runExit = $downExit }
        }
        if ($provisioned) {
            if (-not (Remove-AcceptanceStagingVolume -Name $stagingName) -and $runExit -eq 0) {
                $runExit = 1
            }
        }
        $global:LASTEXITCODE = $runExit
    }
}

function Show-DockerLifecycleHelp {
    Write-Host 'Usage: .\Makefile.ps1 docker-lifecycle <subcommand> [options]'
    Write-Host ''
    Write-Host '  audit [--json]'
    Write-Host '      Read-only five-surface working-environment inventory and classification'
    Write-Host '      (branch, worktree, agent session, Docker resources, temporary artifacts).'
    Write-Host '  cleanup-environments --environment <key> [...] --yes [--preflight] [--json]'
    Write-Host '      Explicit operator-authorised whole-environment cleanup with completeness'
    Write-Host '      verification; incomplete removal is reported non-zero.'
    Write-Host '  legacy-cleanup [--preflight] [--yes] [--json]'
    Write-Host '      Allowlisted, idempotent one-time cleanup of the declared legacy resources.'
    Write-Host '  buildkit-bootstrap'
    Write-Host '      Materialise the declared BuildKit GC policy and create/verify the'
    Write-Host '      declared configurable builder.'
    Write-Host '  disk-budget [--json]'
    Write-Host '      Check the declared Docker VM and host free-space budgets and report VHDX size separately.'
}

function Invoke-DockerLifecycle {
    param([string[]] $Argv)
    $subcommand = if ($Argv.Count -gt 0 -and $Argv[0]) { ([string]$Argv[0]).ToLowerInvariant() } else { 'help' }
    $arguments = @(if ($Argv.Count -gt 1) { $Argv[1..($Argv.Count - 1)] } else { })
    if ($subcommand -eq 'help' -or $subcommand -eq '--help' -or $subcommand -eq '-h') {
        Show-DockerLifecycleHelp
        $global:LASTEXITCODE = 0
        return
    }
    try {
        $config = Get-DockerLifecycleConfig
    }
    catch {
        Write-Host $_.Exception.Message -ForegroundColor Red
        $global:LASTEXITCODE = 1
        return
    }
    switch ($subcommand) {
        'audit' {
            $json = $arguments -contains '--json'
            try {
                $audit = Get-WorkingEnvironmentAudit -Config $config -CheckoutRoot $CheckoutRoot
            }
            catch {
                Write-Host $_.Exception.Message -ForegroundColor Red
                $global:LASTEXITCODE = 1
                return
            }
            if ($json) {
                Write-Output (ConvertTo-DockerLifecycleJson -Value $audit)
            }
            else {
                Write-Host "Working-environment audit (read-only): $($audit.Environments.Count) environments, $($audit.Summary.KeepActive) active, $($audit.Summary.Candidates) candidates, $($audit.Summary.Retained) retained" -ForegroundColor Cyan
                foreach ($environment in @($audit.Environments)) {
                    $surfaces = @($audit.Surfaces | ForEach-Object { $_ }) -join ','
                    Write-Host "  $($environment.Key) [$($environment.Classification)] owner=$($environment.Owner.Kind) reasons=$($environment.Reasons -join ',') surfaces=$surfaces"
                }
            }
            $global:LASTEXITCODE = 0
            return
        }
        'cleanup-environments' {
            $keys = @()
            $confirmed = $false
            $preflight = $false
            $json = $false
            for ($index = 0; $index -lt $arguments.Count; $index++) {
                $argument = [string]$arguments[$index]
                if ($argument -eq '--yes' -or $argument -eq '-y') { $confirmed = $true; continue }
                if ($argument -eq '--preflight') { $preflight = $true; continue }
                if ($argument -eq '--json') { $json = $true; continue }
                if ($argument -eq '--environment') {
                    if ($index + 1 -ge $arguments.Count) {
                        Write-Host 'Usage: --environment requires a key' -ForegroundColor Red
                        $global:LASTEXITCODE = 2
                        return
                    }
                    $index++
                    $keys += [string]$arguments[$index]
                    continue
                }
                if ($argument -like '--environment=*') {
                    $keys += $argument.Substring('--environment='.Length)
                    continue
                }
                Write-Host "Unknown cleanup-environments argument: $argument" -ForegroundColor Red
                $global:LASTEXITCODE = 2
                return
            }
            try {
                $outcome = Invoke-WorkingEnvironmentBatchCleanup -Config $config -CheckoutRoot $CheckoutRoot -EnvironmentKeys $keys -Confirmed:$confirmed -PreflightOnly:$preflight
            }
            catch {
                Write-Host $_.Exception.Message -ForegroundColor Red
                $global:LASTEXITCODE = 1
                return
            }
            if ($json) {
                Write-Output (ConvertTo-DockerLifecycleJson -Value $outcome)
            }
            else {
                foreach ($result in @($outcome.Results)) {
                    if ($result.Refused) {
                        Write-Host "$($result.Key): refused ($($result.Refusal))" -ForegroundColor Red
                    }
                    elseif ($result.PreflightOnly) {
                        Write-Host "$($result.Key): preflight ok (classification $($result.Classification))" -ForegroundColor Cyan
                    }
                    else {
                        Write-Host "$($result.Key): complete=$($result.Complete) mutations=$(@($result.Mutations).Count) residuals=$(@($result.Residuals).Count)"
                        foreach ($residual in @($result.Residuals)) {
                            Write-Host "  residual $($residual.Surface) $($residual.Item): $($residual.Reason)" -ForegroundColor Red
                        }
                    }
                }
                if ($outcome.Refusal) { Write-Host $outcome.Refusal -ForegroundColor Red }
            }
            $global:LASTEXITCODE = [int]$outcome.ExitCode
            return
        }
        'legacy-cleanup' {
            $confirmed = $false
            $preflight = $false
            $json = $false
            foreach ($argument in $arguments) {
                if ($argument -eq '--yes' -or $argument -eq '-y') { $confirmed = $true }
                elseif ($argument -eq '--preflight') { $preflight = $true }
                elseif ($argument -eq '--json') { $json = $true }
                else {
                    Write-Host "Unknown legacy-cleanup argument: $argument" -ForegroundColor Red
                    $global:LASTEXITCODE = 2
                    return
                }
            }
            if (-not $confirmed -and -not $preflight) {
                Write-Host 'refusal: confirmation-required: pass --yes to authorise legacy cleanup (or --preflight for a read-only plan)' -ForegroundColor Red
                $global:LASTEXITCODE = 2
                return
            }
            $outcome = Invoke-LegacyResourceCleanup -Config $config -Authorized:$confirmed -PreflightOnly:($preflight -and -not $confirmed)
            if ($json) {
                Write-Output (ConvertTo-DockerLifecycleJson -Value $outcome)
            }
            else {
                foreach ($entry in @($outcome.Entries)) {
                    Write-Host "$($entry.Type) $($entry.Ref): $($entry.Outcome)$(if ($entry.Detail) { ' (' + $entry.Detail + ')' })"
                }
                foreach ($mutation in @($outcome.Mutations)) { Write-Host "mutation: $mutation" }
            }
            $global:LASTEXITCODE = [int]$outcome.ExitCode
            return
        }
        'buildkit-bootstrap' {
            try {
                $result = Initialize-BuildKitBuilder -Config $config -CheckoutRoot $CheckoutRoot
            }
            catch {
                Write-Host $_.Exception.Message -ForegroundColor Red
                $global:LASTEXITCODE = 1
                return
            }
            if ($result.Ok) {
                Write-Host "BuildKit builder ready: $($result.BuilderName) driver=$($result.Driver) policy=$($result.ConfigPath)" -ForegroundColor Green
                $global:LASTEXITCODE = 0
            }
            else {
                Write-Host "$($result.Refusal) $($result.Detail)" -ForegroundColor Red
                $global:LASTEXITCODE = 1
            }
            return
        }
        'disk-budget' {
            $json = $arguments -contains '--json'
            $report = Get-DiskBudgetReport -Config $config
            if ($json) {
                Write-Output (ConvertTo-DockerLifecycleJson -Value $report)
            }
            else {
                foreach ($check in @($report.Checks)) {
                    Write-Host "$($check.Scope): free=$($check.FreeBytes) minimum=$($check.MinimumFreeBytes) ok=$($check.Ok)$(if ($check.Error) { ' error=' + $check.Error })"
                }
                Write-Host "VHDX: $($report.Vhdx.Path) exists=$($report.Vhdx.Exists) size=$($report.Vhdx.SizeBytes) maintenance=$($report.Vhdx.Maintenance)"
                if ($report.Refusal) { Write-Host $report.Refusal -ForegroundColor Red }
            }
            $global:LASTEXITCODE = [int]$report.ExitCode
            return
        }
        default {
            Write-Host "Unknown docker-lifecycle subcommand: $subcommand" -ForegroundColor Red
            Show-DockerLifecycleHelp
            $global:LASTEXITCODE = 2
            return
        }
    }
}

# ---------------------------------------------------------------------------
# Dispatch
# ---------------------------------------------------------------------------

# Pre-flight: validate the development environment before any target whose
# compose invocation reads .env. This runs before the switch so a bad .env is
# reported as a named miss instead of a compose interpolation error, and the
# teardown targets (down, clean, fullclean) that must keep working on a
# broken .env are deliberately outside the list.
$TargetKey = $Target.ToLower()
if ($TargetKey -eq 'fullclean') {
    if ($Rest -contains '--check' -and -not ($Rest -contains '--worktree-only')) {
        Write-Host 'Aborted: --check requires --worktree-only.' -ForegroundColor Red
        exit 2
    }
    if ($Rest -contains '--worktree-only') {
        if (-not $Stack.LinkedWorktree) {
            Write-Host 'Aborted: --worktree-only requires a linked Git worktree.' -ForegroundColor Red
            exit 1
        }
        # Read Git state before any Docker query: a dirty or unmerged worktree is
        # preserved, and teardown needs --allow-unmerged to override that.
        if (-not (Assert-WorktreeCleanupAllowed -Argv $Rest)) {
            exit 1
        }
        # --check stops after the guard, so tests and operators can verify the
        # decision without a Docker daemon or a running stack.
        if ($Rest -contains '--check') {
            Write-Host 'Worktree cleanup guard passed (--check); no Docker teardown was run.' -ForegroundColor Green
            exit 0
        }
    }
}
# Validate template-compliance usage before any ownership/port preflight so an
# invalid option is a pure exit-2 usage error and never queries Docker.
if ($TargetKey -eq 'template-compliance') {
    $templateComplianceArgs = Resolve-TemplateComplianceArguments -Argv $Rest
    if (-not $templateComplianceArgs.Valid) {
        Show-TemplateComplianceUsage -Controls $templateComplianceArgs.Controls
        exit 2
    }
}
# The backup/rehearsal/restore family resolves one explicit target up front so
# the env pre-flight validates the same tier the operation will run against.
# The default stays development; ``--target production`` selects the production
# compose set and its private env file. A rehearsal is pinned to the test stack
# and refuses any other target.
$BackupFamilyTargets = @(
    'backup', 'restore', 'restore-redis', 'prune-backups', 'rehearse-restore',
    'backup-age-check'
)
$BackupSelection = $null
if ($BackupFamilyTargets -contains $TargetKey) {
    $selectionDefault = if ($TargetKey -eq 'rehearse-restore') { 'test' } else { 'dev' }
    $selectionAllowed = if ($TargetKey -eq 'rehearse-restore') { @('test') } else { @('dev', 'production') }
    $BackupSelection = Resolve-BackupTargetSelection -Arguments $Rest -Default $selectionDefault -Allowed $selectionAllowed
    if (-not $BackupSelection) { exit 2 }
}

if ($EnvDependentTargets -contains $TargetKey) {
    # Provision before validating: a fresh checkout gets a usable, ignored .env
    # from the tracked template, while an existing .env keeps every value the
    # developer wrote and only gains absent keys. A failed provision or an
    # incomplete file never reports ready. Provisioning is a development-only
    # action; the production target validates its own private env file.
    $envProfile = if ($BackupSelection) { $BackupSelection.Profile } else { Get-BackupTargetProfile -Name 'dev' }
    if (-not $envProfile) {
        Write-Host "Aborted: the backup target profile could not be resolved." -ForegroundColor Red
        exit 2
    }
    if ($envProfile.EnvFile) {
        if ($Stack.Isolated -and $envProfile.Name -eq 'dev' -and -not (Initialize-EnvFile -Path $envProfile.EnvFile)) {
            Write-Host "Aborted: the development .env could not be provisioned." -ForegroundColor Red
            exit 1
        }
        if (-not (Assert-DevEnv -EnvFile $envProfile.EnvFile -Required $envProfile.RequiredEnv -Template $envProfile.EnvTemplate)) {
            Write-Host "Aborted: the $($envProfile.Name) env file is not usable (see the pre-flight messages above)." -ForegroundColor Red
            exit 1
        }
    }
}

# Ownership pre-flight: stop and refuse before any target that can stop,
# replace, exec into or delete containers for a Compose project. A disposable
# clone or a second primary checkout must not adopt the live `mkobi` project;
# an isolated worktree's derived names are unique, and a hash collision is
# refused here rather than acted on. Read-only diagnostics (config, doctor)
# are intentionally excluded.
$DevOwnershipTargets = @(
    'up', 'restart', 'rebuild', 'down', 'dev-watch', 'ps', 'logs', 'shell',
    'exec', 'lint', 'format', 'typecheck', 'migrate', 'migration-new',
    'migration-status', 'psql', 'psql-c', 'backup', 'restore', 'restore-redis',
    'clean', 'fullclean', 'check'
)
$TestOwnershipTargets = @(
    'test-up', 'test-down', 'test-reset', 'test', 'test-all', 'test-fresh',
    'test-select', 'template-compliance', 'test-shell', 'test-logs', 'test-ps',
    'migration-check', 'api-inventory', 'clean', 'fullclean', 'check'
)
# The acceptance project is this checkout's own derived identity, so it belongs
# in the same ownership guard as the development and test projects: a project
# created from another checkout's directory is refused before Compose touches it.
$AcceptanceOwnershipTargets = @(
    'test-acceptance', 'clean', 'fullclean'
)
$OwnedProjects = @()
if ($DevOwnershipTargets -contains $TargetKey) {
    # A production-targeted backup belongs to the production project, not to
    # this checkout's development project. Rehearsal is handled separately.
    $ownedDevProject = if ($BackupSelection -and $TargetKey -ne 'rehearse-restore') {
        $BackupSelection.Profile.Project
    } else {
        $DevProject
    }
    $OwnedProjects += $ownedDevProject
}
if ($TestOwnershipTargets -contains $TargetKey) { $OwnedProjects += $TestProject }
if ($AcceptanceOwnershipTargets -contains $TargetKey) { $OwnedProjects += $AcceptanceProject }
if ($TargetKey -eq 'rehearse-restore') { $OwnedProjects += @($DevProject, $TestProject) }
if ($OwnedProjects.Count -gt 0) {
    if (-not (Assert-StackOwnership -Projects $OwnedProjects)) {
        Write-Host "Aborted: this checkout does not own the Compose project(s) the target would touch." -ForegroundColor Red
        exit 1
    }
}

# Port pre-flight for isolated checkouts: fail before Compose binds a sibling's
# port. Re-running with the stack up passes because the listener is attributed
# to this identity.
$PortCheckTargets = @('up', 'rebuild', 'dev-watch', 'test-up', 'test', 'test-all', 'test-fresh', 'test-select', 'template-compliance', 'check')
if ($PortCheckTargets -contains $TargetKey) {
    if (-not (Assert-PortAllocation)) {
        Write-Host "Aborted: the derived host port range is not available." -ForegroundColor Red
        exit 1
    }
}

switch ($TargetKey) {
    'help'             { Show-Help }
    'init'             { Invoke-Init -Argv $Rest }
    'worktree-init'    { Invoke-Init -Argv $Rest -AttachBranch }
    'worktree-finish'  { Invoke-WorktreeFinish -Argv $Rest }
    'worktree-close'   { Invoke-WorktreeClose -Argv $Rest }
    'worktree-purge'   { Invoke-WorktreePurge -Argv $Rest }
    'stack-info'       { Invoke-StackInfo -Argv $Rest }
    'up'               { Invoke-Up }
    'down'             { Invoke-Down }
    'restart'          { Invoke-Restart }
    'build'            { Invoke-Build }
    'rebuild'          { Invoke-Rebuild }
    'ps'               { Invoke-Ps }
    'logs'             { Invoke-Logs }
    'shell'            { Invoke-Shell }
    'exec'             { Invoke-Exec }
    'dev-watch'        { Invoke-DevWatch }
    'test-up'          { Invoke-TestUp }
    'test-down'        { Invoke-TestDown }
    'test-reset'       { Invoke-TestReset }
    'test-logs'        { Invoke-TestLogs }
    'test-ps'          { Invoke-TestPs }
    'test-fast'        { Invoke-TestFast }
    'static-quality'   { Invoke-StaticQuality }
    'performance-gate' { Invoke-PerformanceGate -Argv $Rest }
    'test'             { Invoke-Test }
    'test-all'         { Invoke-TestAll }
    'test-fresh'       { Invoke-TestFresh }
    'test-select'      { Invoke-TestSelect }
    'template-compliance' { Invoke-TemplateCompliance -Argv $Rest }
    'test-acceptance'  { Invoke-TestAcceptance -Argv $Rest }
    'test-shadow'      { Invoke-TestShadow }
    'test-shell'       { Invoke-TestShell }
    'api-inventory'    { Invoke-ApiInventory -Argv $Rest }
    'scan'             { Invoke-Scan -Argv $Rest }
    'config-check'     { Invoke-ConfigCheck -Argv $Rest }
    'roadmap-check'    { Invoke-RoadmapCheck -Argv $Rest }
    'roadmap-render'   { Invoke-RoadmapRender -Argv $Rest }
    'lint'             { Invoke-Lint }
    'format'           { Invoke-Format }
    'typecheck'        { Invoke-Typecheck }
    'fe-lint'          { Invoke-FeLint }
    'fe-test-fast'     { Invoke-FeTestFast }
    'fe-test'          { Invoke-FeTest }
    'fe-build'         { Invoke-FeBuild }
    'check'            { Invoke-Check }
    'migrate'          { Invoke-Migrate }
    'migration-new'    { Invoke-MigrationNew }
    'migration-status' { Invoke-MigrationStatus }
    'migration-check'  { Invoke-MigrationCheck }
    'psql'             { Invoke-Psql }
    'psql-c'           { Invoke-PsqlC }
    'backup'           { Invoke-Backup }
    'restore'          { Invoke-Restore }
    'restore-redis'    { Invoke-RestoreRedis }
    'rehearse-restore' { Invoke-RehearseRestore }
    'prune-backups'    { Invoke-PruneBackups }
    'backup-age-check' { Invoke-BackupAgeCheck }
    'uv-sync'          { Invoke-UvSync }
    'fe-install'       { Invoke-FeInstall }
    'open'             { Invoke-Open }
    'config'           { Invoke-Config }
    'config-test'      { Invoke-ConfigTest }
    'doctor'           { Invoke-Doctor }
    'clean'            { Invoke-Clean }
    'fullclean'        { Invoke-FullClean -Argv $Rest }
    'docker-lifecycle' { Invoke-DockerLifecycle -Argv $Rest }
    default {
        Write-Host "Unknown target: $Target" -ForegroundColor Red
        Show-Help
        exit 1
    }
}

exit $LASTEXITCODE
