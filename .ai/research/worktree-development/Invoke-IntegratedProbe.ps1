#requires -Version 7.0
[CmdletBinding()]
param(
    [Parameter(Mandatory)] [string] $Candidate,
    [Parameter(Mandatory)] [string] $OpenCode,
    [Parameter(Mandatory)] [string] $Worktrunk,
    [Parameter(Mandatory)] [string] $Plugin,
    [Parameter(Mandatory)] [string] $RuntimeRoot,
    [ValidateRange(1024, 65535)] [int] $Port = 24692,
    [switch] $TestDocker
)

$ErrorActionPreference = 'Stop'
$Candidate = (Resolve-Path -LiteralPath $Candidate).Path
$env:WORKTRUNK_BIN = (Resolve-Path -LiteralPath $Worktrunk).Path
$runtime = Join-Path ([System.IO.Path]::GetFullPath($RuntimeRoot)) ('integrated-' + (Get-Date -Format 'yyyyMMdd-HHmmss-fff'))
$null = New-Item -ItemType Directory -Path $runtime
$env:WORKTRUNK_CONFIG_PATH = Join-Path $runtime 'worktrunk.toml'
$env:WORKTRUNK_APPROVALS_PATH = Join-Path $runtime 'worktrunk-approvals.toml'
$env:XDG_CACHE_HOME = Join-Path $runtime 'cache'
$env:XDG_CONFIG_HOME = Join-Path $runtime 'config'
$env:XDG_DATA_HOME = Join-Path $runtime 'data'
$env:XDG_STATE_HOME = Join-Path $runtime 'state'
$env:OPENCODE_DB = Join-Path $runtime 'opencode.db'
$env:OPENCODE_DISABLE_AUTOUPDATE = '1'
'worktree-path = "{{ repo_path }}/.worktrees/{{ branch | sanitize }}"' |
    Set-Content -LiteralPath $env:WORKTRUNK_CONFIG_PATH

function Invoke-CheckedGit {
    param([string] $Repo, [string[]] $Arguments)
    $output = & git -C $Repo @Arguments
    if ($LASTEXITCODE -ne 0) { throw "git $($Arguments[0]) failed for $Repo (exit $LASTEXITCODE)." }
    $output
}

function New-ProbeRepo {
    param([string] $Name, [switch] $UseWorktrunk)
    $repo = Join-Path $runtime $Name
    $null = New-Item -ItemType Directory -Path (Join-Path $repo '.opencode/plugins') -Force
    Copy-Item -LiteralPath (Join-Path $Candidate 'Makefile.ps1'), (Join-Path $Candidate '.env.example') -Destination $repo
    $null = New-Item -ItemType Directory -Path (Join-Path $repo 'docker')
    foreach ($composeFile in @('docker-compose.yml', 'docker-compose.override.yml', 'docker-compose.test.yml')) {
        Copy-Item -LiteralPath (Join-Path $Candidate "docker/$composeFile") -Destination (Join-Path $repo 'docker')
    }
    Copy-Item -LiteralPath (Join-Path $Candidate 'docker/init-scripts') -Destination (Join-Path $repo 'docker/init-scripts') -Recurse
    @('.worktrees/', '.env', '.ai/tmp/') | Set-Content -LiteralPath (Join-Path $repo '.gitignore')
    '{"worktree":{"directory":".worktrees"}}' | Set-Content -LiteralPath (Join-Path $repo '.opencode/opencode.jsonc')
    '*.sh text eol=lf' | Set-Content -LiteralPath (Join-Path $repo '.gitattributes')
    if ($UseWorktrunk) {
        Copy-Item -LiteralPath $Plugin -Destination (Join-Path $repo '.opencode/plugins/worktrunk.ts')
        $null = New-Item -ItemType Directory -Path (Join-Path $repo '.config')
        @'
pre-start = "pwsh -NoProfile -NonInteractive -File ./Makefile.ps1 init --skip-deps"
pre-remove = "pwsh -NoProfile -NonInteractive -File ./Makefile.ps1 fullclean --yes"
'@ | Set-Content -LiteralPath (Join-Path $repo '.config/wt.toml')
    }
    Invoke-CheckedGit $repo @('init', '-q', '-b', 'main') | Out-Null
    Invoke-CheckedGit $repo @('config', 'core.hooksPath', '.git/no-hooks') | Out-Null
    Invoke-CheckedGit $repo @('config', 'user.name', 'Worktree Probe') | Out-Null
    Invoke-CheckedGit $repo @('config', 'user.email', 'worktree-probe@example.invalid') | Out-Null
    Invoke-CheckedGit $repo @('add', '--all') | Out-Null
    Invoke-CheckedGit $repo @('commit', '-q', '-m', 'Seed worktree probe from candidate') | Out-Null
    if ($UseWorktrunk) {
        & $env:WORKTRUNK_BIN -C $repo config approvals add --yes | Out-Host
        if ($LASTEXITCODE -ne 0) { throw 'Worktrunk hook approval failed in the disposable project.' }
    }
    $repo
}

function Invoke-OpenCodeApi {
    param([string] $Method, [string] $Path, [hashtable] $Body)
    $request = @{Uri = "http://127.0.0.1:$Port$Path"; Headers = $headers; Method = $Method; TimeoutSec = 40; SkipHttpErrorCheck = $true}
    if ($Body) {
        $request.ContentType = 'application/json'
        $request.Body = $Body | ConvertTo-Json -Depth 6 -Compress
    }
    $response = Invoke-WebRequest @request
    [pscustomobject]@{status = [int] $response.StatusCode; body = $response.Content | ConvertFrom-Json}
}

function Get-ProjectId {
    param([string] $Repo)
    $directory = [uri]::EscapeDataString($Repo)
    $response = Invoke-OpenCodeApi 'Get' "/api/location?location[directory]=$directory"
    if ($response.status -ne 200) { throw "Project registration failed ($($response.status))." }
    $response.body.project.id
}

function Set-NativeHook {
    param([string] $ProjectId, [string] $Options)
    $response = Invoke-OpenCodeApi 'Patch' "/api/project/$ProjectId" @{commands = @{start = "pwsh -NoProfile -NonInteractive -File ./Makefile.ps1 init $Options"}}
    if ($response.status -ne 200) { throw "Project startup command failed ($($response.status))." }
}

function New-ApiWorktree {
    param([string] $ProjectId, [string] $Name, [int] $ExpectedStatus = 200)
    $clock = [Diagnostics.Stopwatch]::StartNew()
    $response = Invoke-OpenCodeApi 'Post' '/api/worktree' @{projectID = $ProjectId; name = $Name}
    if ($response.status -ne $ExpectedStatus) {
        throw "OpenCode create '$Name' returned $($response.status) instead of ${ExpectedStatus}: $($response.body | ConvertTo-Json -Depth 5 -Compress)"
    }
    if ($ExpectedStatus -ne 200) {
        return [ordered]@{name = $Name; status = $response.status; elapsed_ms = $clock.ElapsedMilliseconds; error = $response.body.data.message}
    }
    $path = $response.body.directory
    $output = & pwsh -NoProfile -NonInteractive -File (Join-Path $path 'Makefile.ps1') stack-info --json
    if ($LASTEXITCODE -ne 0) { throw "stack-info failed for $path." }
    $stack = $output | ConvertFrom-Json
    if (-not $stack.env.ready -or -not $stack.linked_worktree -or -not $stack.isolated) {
        throw "Makefile did not finish provisioning an isolated checkout at $path."
    }
    [ordered]@{name = $Name; status = $response.status; elapsed_ms = $clock.ElapsedMilliseconds; stack = $stack}
}

function Get-DockerInventory {
    param([string] $Project)
    $filter = "label=com.docker.compose.project=$Project"
    $containers = @(& docker ps -a --filter $filter --format '{{.ID}} {{.Names}} {{.Ports}}' | Sort-Object)
    if ($LASTEXITCODE -ne 0) { throw "Could not read the container inventory for $Project." }
    $volumes = @(& docker volume ls --filter $filter --format '{{.Name}}' | Sort-Object)
    if ($LASTEXITCODE -ne 0) { throw "Could not read the volume inventory for $Project." }
    $networks = @(& docker network ls --filter $filter --format '{{.ID}} {{.Name}}' | Sort-Object)
    if ($LASTEXITCODE -ne 0) { throw "Could not read the network inventory for $Project." }
    [ordered]@{containers = $containers; volumes = $volumes; networks = $networks}
}

function Invoke-ProbeMakefile {
    param([string] $Path, [string[]] $Arguments)
    & pwsh -NoProfile -NonInteractive -File (Join-Path $Path 'Makefile.ps1') @Arguments | Out-Host
    if ($LASTEXITCODE -ne 0) { throw "Makefile target '$($Arguments[0])' failed in $Path (exit $LASTEXITCODE)." }
}

function Test-IsolatedDocker {
    param($First, $Second, [string] $WorktrunkRepo)
    $time = [Diagnostics.Stopwatch]::StartNew()
    $record = [ordered]@{protected_before = @{}; protected_after = @{}; test_projects = @(); done = $false}
    $results.docker = $record
    $started = [Collections.Generic.List[object]]::new()
    foreach ($project in @('mkobi', 'mkobi-test')) { $record.protected_before[$project] = Get-DockerInventory $project }
    foreach ($checkout in @($First, $Second)) {
        if ((Resolve-Path -LiteralPath $checkout.checkout_root).Path -notlike "$runtime\*" -or
            -not $checkout.linked_worktree -or -not $checkout.isolated -or
            $checkout.dev_project -notlike 'mkobi-*-????????' -or $checkout.test_project -notlike 'mkobi-test-*-????????') {
            throw 'The Docker probe requires a worktree owned by this run.'
        }
        $before = Get-DockerInventory $checkout.test_project
        if ($before.containers.Count -or $before.volumes.Count -or $before.networks.Count) {
            throw "The test project already exists: $($checkout.test_project)."
        }
    }
    try {
        foreach ($checkout in @($First, $Second)) {
            $started.Add($checkout)
            Invoke-ProbeMakefile $checkout.checkout_root @('test-up')
            $inventory = Get-DockerInventory $checkout.test_project
            if ($inventory.containers.Count -ne 2 -or $inventory.volumes.Count -ne 2) {
                throw "Expected two test services and their volumes in $($checkout.test_project)."
            }
            $record.test_projects += [ordered]@{project = $checkout.test_project; live = $inventory}
        }
        Invoke-ProbeMakefile $First.checkout_root @('init', '--skip-deps')
        Invoke-ProbeMakefile $Second.checkout_root @('init', '--skip-deps')
        $record.retry_with_own_ports = $true

        # The Worktrunk hook must be able to clean an owned stack even if its
        # developer env no longer parses. Only a synthetic worktree is modified.
        'INVALID_INTERPOLATION=${' | Set-Content -LiteralPath (Join-Path $Second.checkout_root '.env')
        & $env:WORKTRUNK_BIN -C $Second.checkout_root remove --foreground $Second.branch | Out-Host
        if ($LASTEXITCODE -ne 0 -or (Test-Path -LiteralPath $Second.checkout_root)) {
            throw 'Worktrunk did not complete pre-remove cleanup and worktree removal.'
        }
        $record.after_worktrunk_removal = Get-DockerInventory $Second.test_project
        if ($record.after_worktrunk_removal.containers.Count -or $record.after_worktrunk_removal.volumes.Count -or $record.after_worktrunk_removal.networks.Count) {
            throw 'Worktrunk removal left resources behind.'
        }
        $record.native_after_worktrunk_removal = Get-DockerInventory $First.test_project
        if (($record.native_after_worktrunk_removal | ConvertTo-Json -Compress) -ne ($record.test_projects[0].live | ConvertTo-Json -Compress)) {
            throw 'Removing the Worktrunk worktree changed the native control stack.'
        }
        $record.worktrunk_branch_remaining = @(Invoke-CheckedGit $WorktrunkRepo @('branch', '--list', $Second.branch)).Count -ne 0
        $record.done = $true
    }
    finally {
        $record.cleanup = @{}
        foreach ($checkout in $started) {
            if (Test-Path -LiteralPath $checkout.checkout_root) {
                try { Invoke-ProbeMakefile $checkout.checkout_root @('fullclean', '--yes') }
                catch { Write-Warning $_.Exception.Message; $record.done = $false }
            }
            $remaining = Get-DockerInventory $checkout.test_project
            $record.cleanup[$checkout.test_project] = $remaining
            if ($remaining.containers.Count -or $remaining.volumes.Count -or $remaining.networks.Count) { $record.done = $false }
        }
        foreach ($project in @('mkobi', 'mkobi-test')) { $record.protected_after[$project] = Get-DockerInventory $project }
        $record.protected_unchanged = foreach ($project in @('mkobi', 'mkobi-test')) {
            ($record.protected_before[$project] | ConvertTo-Json -Compress) -eq ($record.protected_after[$project] | ConvertTo-Json -Compress)
        }
        $record.elapsed_ms = $time.ElapsedMilliseconds
    }
    if (-not $record.done -or $record.protected_unchanged -contains $false) { throw 'Docker cleanup or the protected control check failed.' }
}

$native = New-ProbeRepo 'native repository'
$linked = New-ProbeRepo 'worktrunk repository' -UseWorktrunk
$results = [ordered]@{
    candidate = Invoke-CheckedGit $Candidate @('rev-parse', 'HEAD')
    makefile_sha256 = (Get-FileHash -LiteralPath (Join-Path $Candidate 'Makefile.ps1')).Hash
    worktrunk_version = & $env:WORKTRUNK_BIN --version
    native = @()
    worktrunk = @()
}
$env:OPENCODE_SERVER_PASSWORD = [Convert]::ToHexString([Security.Cryptography.RandomNumberGenerator]::GetBytes(24))
$auth = [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes("opencode:$($env:OPENCODE_SERVER_PASSWORD)"))
$headers = @{Authorization = "Basic $auth"}
$server = Start-Process -FilePath $OpenCode -ArgumentList @('serve', '--hostname', '127.0.0.1', '--port', "$Port") -WorkingDirectory $runtime -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $runtime 'server.log') -RedirectStandardError (Join-Path $runtime 'server.err.log')
try {
    $deadline = [DateTimeOffset]::UtcNow.AddSeconds(25)
    do {
        if ($server.HasExited) { throw "OpenCode server exited ($($server.ExitCode)). See $runtime/server.err.log." }
        try { $ready = Invoke-OpenCodeApi 'Get' '/api/info' } catch { Start-Sleep -Milliseconds 200 }
    } until ($ready.status -eq 200 -or [DateTimeOffset]::UtcNow -ge $deadline)
    if ($ready.status -ne 200) { throw "OpenCode server was not ready. See $runtime/server.err.log." }
    $results.opencode_version = $ready.body.version

    $nativeId = Get-ProjectId $native
    Set-NativeHook $nativeId '--skip-deps'
    $results.native += New-ApiWorktree $nativeId 'native-one'
    $results.native += New-ApiWorktree $nativeId 'native two'
    Set-NativeHook $nativeId '--probe-invalid-argument'
    $results.native += New-ApiWorktree $nativeId 'native-failed' 400
    $results.native += New-ApiWorktree $nativeId 'native-failed' 400

    $linkedId = Get-ProjectId $linked
    $results.worktrunk += New-ApiWorktree $linkedId 'worktrunk-one'
    $results.worktrunk += New-ApiWorktree $linkedId 'worktrunk-two'
    if ($results.worktrunk[0].stack.branch -ne 'worktrunk-one') {
        throw 'OpenCode did not select the Worktrunk strategy for the plugin project.'
    }
    if ($results.native[0].stack.branch) { throw 'The native route attached a branch unexpectedly.' }
    if ($TestDocker) { Test-IsolatedDocker $results.native[0].stack $results.worktrunk[0].stack $linked }
}
finally {
    if (-not $server.HasExited) {
        $server.Kill($true)
        $server.WaitForExit()
    }
    $results.native_worktrees = @(Invoke-CheckedGit $native @('worktree', 'list', '--porcelain'))
    $results.worktrunk_worktrees = @(Invoke-CheckedGit $linked @('worktree', 'list', '--porcelain'))
    $results | ConvertTo-Json -Depth 10 | Set-Content -LiteralPath (Join-Path $runtime 'evidence.json')
    Write-Host "Evidence: $runtime/evidence.json"
}
