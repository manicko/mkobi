# Generic development-process Docker resource lifecycle mechanism.
#
# This module is dot-sourced by Makefile.ps1 and can be called directly from a
# PowerShell session. It contains no project-specific literals: compose files,
# project name templates, ownership labels, image classes, build-cache budgets,
# protected persistent data, disk budgets, temporary-artifact roots, legacy
# allowlists and native tool commands are all supplied in the declarative
# configuration file (docker/resource-lifecycle.json in this repository).
#
# The module coordinates native Docker Compose, BuildKit, Git, Worktrunk and
# OpenCode mechanisms. It never runs a global prune (docker system prune,
# docker builder prune, docker image prune, docker volume prune) and never uses
# `docker compose down --rmi all`.

$script:LifecycleSizeUnitMap = @{
    'B'   = 1.0
    'KIB' = 1024.0
    'MIB' = [math]::Pow(1024, 2)
    'GIB' = [math]::Pow(1024, 3)
    'TIB' = [math]::Pow(1024, 4)
    'PIB' = [math]::Pow(1024, 5)
    'KB'  = 1000.0
    'MB'  = [math]::Pow(1000, 2)
    'GB'  = [math]::Pow(1000, 3)
    'TB'  = [math]::Pow(1000, 4)
    'PB'  = [math]::Pow(1000, 5)
}

function New-LifecycleSchemaRefusal {
    param([string]$Field, [string]$Detail)
    throw "refusal: config-schema: ${Field}: $Detail"
}

function Test-LifecycleDictionary {
    param($Value)
    return ($Value -is [System.Collections.IDictionary])
}

function Test-LifecycleArrayList {
    param($Value)
    return (($Value -is [System.Collections.IList]) -and -not ($Value -is [string]))
}

function Assert-LifecycleDictionary {
    param($Value, [string]$Field)
    if (-not (Test-LifecycleDictionary -Value $Value)) {
        New-LifecycleSchemaRefusal -Field $Field -Detail 'must be an object'
    }
}

function Assert-LifecycleArray {
    param($Value, [string]$Field, [switch]$AllowEmpty)
    if (-not (Test-LifecycleArrayList -Value $Value)) {
        New-LifecycleSchemaRefusal -Field $Field -Detail 'must be an array'
    }
    if (-not $AllowEmpty -and @($Value).Count -eq 0) {
        New-LifecycleSchemaRefusal -Field $Field -Detail 'must not be empty'
    }
}

function Assert-LifecycleNonEmptyString {
    param($Value, [string]$Field)
    if (-not ($Value -is [string]) -or [string]::IsNullOrWhiteSpace($Value)) {
        New-LifecycleSchemaRefusal -Field $Field -Detail 'must be a non-empty string'
    }
}

function Assert-LifecycleStringArray {
    param($Value, [string]$Field, [switch]$AllowEmpty)
    Assert-LifecycleArray -Value $Value -Field $Field -AllowEmpty:$AllowEmpty
    $index = 0
    foreach ($item in @($Value)) {
        Assert-LifecycleNonEmptyString -Value $item -Field "$Field[$index]"
        $index++
    }
}

function Test-LifecycleNumber {
    param($Value)
    return (($Value -is [int]) -or ($Value -is [long]) -or ($Value -is [double]) -or ($Value -is [decimal]))
}

function Assert-LifecycleByteBudget {
    param($Budget, [string]$Field)
    Assert-LifecycleDictionary -Value $Budget -Field $Field
    if (-not $Budget.Contains('value')) {
        New-LifecycleSchemaRefusal -Field "$Field.value" -Detail 'missing declaration'
    }
    if (-not $Budget.Contains('unit')) {
        New-LifecycleSchemaRefusal -Field "$Field.unit" -Detail 'missing declaration'
    }
    if (-not (Test-LifecycleNumber -Value $Budget['value'])) {
        New-LifecycleSchemaRefusal -Field "$Field.value" -Detail 'must be numeric'
    }
    if ([double]$Budget['value'] -le 0) {
        New-LifecycleSchemaRefusal -Field "$Field.value" -Detail 'must be positive'
    }
    Assert-LifecycleNonEmptyString -Value $Budget['unit'] -Field "$Field.unit"
    $unit = ([string]$Budget['unit']).ToUpperInvariant()
    if (-not $script:LifecycleSizeUnitMap.ContainsKey($unit)) {
        New-LifecycleSchemaRefusal -Field "$Field.unit" -Detail "unsupported unit '$($Budget['unit'])'"
    }
}

function ConvertTo-LifecycleBytes {
    param($Budget, [string]$Field)
    Assert-LifecycleByteBudget -Budget $Budget -Field $Field
    $unit = ([string]$Budget['unit']).ToUpperInvariant()
    return [long]([double]$Budget['value'] * [double]$script:LifecycleSizeUnitMap[$unit])
}

function Assert-LifecycleSizeString {
    param($Value, [string]$Field)
    Assert-LifecycleNonEmptyString -Value $Value -Field $Field
    if ([string]$Value -notmatch '^[0-9]+(\.[0-9]+)?\s*([KMGTPE]?i?B|%)$') {
        New-LifecycleSchemaRefusal -Field $Field -Detail "must be a byte or percentage budget such as '10GiB' (got '$Value')"
    }
}

function Assert-DockerResourceLifecycleConfig {
    param($Config)
    Assert-LifecycleDictionary -Value $Config -Field 'root'
    if (-not $Config.Contains('schema_version')) {
        New-LifecycleSchemaRefusal -Field 'schema_version' -Detail 'missing declaration'
    }
    if (-not (Test-LifecycleNumber -Value $Config['schema_version']) -or [int]$Config['schema_version'] -ne 1) {
        New-LifecycleSchemaRefusal -Field 'schema_version' -Detail 'unsupported schema version; expected 1'
    }
    $sections = @(
        'compose', 'ownership', 'native_tools', 'opencode', 'image_classes',
        'buildkit', 'disk', 'persistent_data', 'temporary_artifacts',
        'concurrency', 'legacy_cleanup'
    )
    foreach ($section in $sections) {
        if (-not $Config.Contains($section)) {
            New-LifecycleSchemaRefusal -Field $section -Detail 'missing declaration'
        }
        if ($section -ne 'image_classes') {
            Assert-LifecycleDictionary -Value $Config[$section] -Field $section
        }
    }

    # compose
    $compose = $Config['compose']
    Assert-LifecycleNonEmptyString -Value $compose['env_file'] -Field 'compose.env_file'
    Assert-LifecycleDictionary -Value $compose['files'] -Field 'compose.files'
    Assert-LifecycleDictionary -Value $compose['cleanup_profiles'] -Field 'compose.cleanup_profiles'
    Assert-LifecycleDictionary -Value $compose['cleanup_services'] -Field 'compose.cleanup_services'
    Assert-LifecycleDictionary -Value $compose['build_only_services'] -Field 'compose.build_only_services'
    foreach ($kind in @('dev', 'test', 'acceptance')) {
        if (-not $compose['files'].Contains($kind)) {
            New-LifecycleSchemaRefusal -Field "compose.files.$kind" -Detail 'missing declaration'
        }
        Assert-LifecycleStringArray -Value $compose['files'][$kind] -Field "compose.files.$kind"
        if (-not $compose['cleanup_profiles'].Contains($kind)) {
            New-LifecycleSchemaRefusal -Field "compose.cleanup_profiles.$kind" -Detail 'missing declaration'
        }
        Assert-LifecycleStringArray -Value $compose['cleanup_profiles'][$kind] -Field "compose.cleanup_profiles.$kind" -AllowEmpty
        if (-not $compose['cleanup_services'].Contains($kind)) {
            New-LifecycleSchemaRefusal -Field "compose.cleanup_services.$kind" -Detail 'missing declaration'
        }
        Assert-LifecycleStringArray -Value $compose['cleanup_services'][$kind] -Field "compose.cleanup_services.$kind"
        if (-not $compose['build_only_services'].Contains($kind)) {
            New-LifecycleSchemaRefusal -Field "compose.build_only_services.$kind" -Detail 'missing declaration'
        }
        Assert-LifecycleStringArray -Value $compose['build_only_services'][$kind] -Field "compose.build_only_services.$kind" -AllowEmpty
    }
    Assert-LifecycleStringArray -Value $compose['image_tag_patterns'] -Field 'compose.image_tag_patterns'
    Assert-LifecycleArray -Value $compose['project_name_templates'] -Field 'compose.project_name_templates'
    $templateIndex = 0
    foreach ($entry in @($compose['project_name_templates'])) {
        Assert-LifecycleDictionary -Value $entry -Field "compose.project_name_templates[$templateIndex]"
        Assert-LifecycleNonEmptyString -Value $entry['kind'] -Field "compose.project_name_templates[$templateIndex].kind"
        Assert-LifecycleNonEmptyString -Value $entry['scope'] -Field "compose.project_name_templates[$templateIndex].scope"
        Assert-LifecycleNonEmptyString -Value $entry['template'] -Field "compose.project_name_templates[$templateIndex].template"
        if (@('primary', 'isolated') -notcontains [string]$entry['scope']) {
            New-LifecycleSchemaRefusal -Field "compose.project_name_templates[$templateIndex].scope" -Detail "unsupported scope '$($entry['scope'])'"
        }
        $templateIndex++
    }

    # ownership
    $ownership = $Config['ownership']
    foreach ($key in @('project_label', 'working_dir_label', 'service_label', 'integration_ref_prefix', 'integration_evidence_dir', 'integration_target_branch')) {
        Assert-LifecycleNonEmptyString -Value $ownership[$key] -Field "ownership.$key"
    }
    Assert-LifecycleStringArray -Value $ownership['protected_branches'] -Field 'ownership.protected_branches'

    # native_tools
    $tools = $Config['native_tools']
    foreach ($key in @('git', 'docker', 'python')) {
        Assert-LifecycleNonEmptyString -Value $tools[$key] -Field "native_tools.$key"
    }
    Assert-LifecycleStringArray -Value $tools['worktrunk'] -Field 'native_tools.worktrunk'

    # opencode
    $opencode = $Config['opencode']
    Assert-LifecycleNonEmptyString -Value $opencode['database_path'] -Field 'opencode.database_path'
    Assert-LifecycleNonEmptyString -Value $opencode['sessions_query'] -Field 'opencode.sessions_query'
    Assert-LifecycleStringArray -Value $opencode['delete_command'] -Field 'opencode.delete_command'

    # image_classes
    Assert-LifecycleArray -Value $Config['image_classes'] -Field 'image_classes'
    $classIndex = 0
    foreach ($class in @($Config['image_classes'])) {
        Assert-LifecycleDictionary -Value $class -Field "image_classes[$classIndex]"
        Assert-LifecycleNonEmptyString -Value $class['name'] -Field "image_classes[$classIndex].name"
        Assert-LifecycleNonEmptyString -Value $class['disposition'] -Field "image_classes[$classIndex].disposition"
        if (@('protected', 'ephemeral', 'legacy') -notcontains [string]$class['disposition']) {
            New-LifecycleSchemaRefusal -Field "image_classes[$classIndex].disposition" -Detail "unsupported disposition '$($class['disposition'])'"
        }
        Assert-LifecycleStringArray -Value $class['patterns'] -Field "image_classes[$classIndex].patterns"
        $classIndex++
    }

    # buildkit
    $buildkit = $Config['buildkit']
    Assert-LifecycleDictionary -Value $buildkit['builder'] -Field 'buildkit.builder'
    Assert-LifecycleNonEmptyString -Value $buildkit['builder']['name'] -Field 'buildkit.builder.name'
    Assert-LifecycleNonEmptyString -Value $buildkit['builder']['driver'] -Field 'buildkit.builder.driver'
    Assert-LifecycleNonEmptyString -Value $buildkit['builder']['config_path'] -Field 'buildkit.builder.config_path'
    if (-not ($buildkit['builder']['use'] -is [bool])) {
        New-LifecycleSchemaRefusal -Field 'buildkit.builder.use' -Detail 'must be a boolean'
    }
    Assert-LifecycleDictionary -Value $buildkit['budgets'] -Field 'buildkit.budgets'
    $budgets = $buildkit['budgets']
    Assert-LifecycleNonEmptyString -Value $budgets['worker'] -Field 'buildkit.budgets.worker'
    if (-not ($budgets['gc'] -is [bool])) {
        New-LifecycleSchemaRefusal -Field 'buildkit.budgets.gc' -Detail 'must be a boolean'
    }
    foreach ($key in @('reserved_space', 'max_used_space', 'min_free_space')) {
        Assert-LifecycleSizeString -Value $budgets[$key] -Field "buildkit.budgets.$key"
    }
    Assert-LifecycleArray -Value $budgets['policy'] -Field 'buildkit.budgets.policy'
    $ruleIndex = 0
    foreach ($rule in @($budgets['policy'])) {
        Assert-LifecycleDictionary -Value $rule -Field "buildkit.budgets.policy[$ruleIndex]"
        if (-not ($rule['all'] -is [bool])) {
            New-LifecycleSchemaRefusal -Field "buildkit.budgets.policy[$ruleIndex].all" -Detail 'must be a boolean'
        }
        foreach ($sizeKey in @('reserved_space', 'max_used_space', 'min_free_space')) {
            if ($rule.Contains($sizeKey)) {
                Assert-LifecycleSizeString -Value $rule[$sizeKey] -Field "buildkit.budgets.policy[$ruleIndex].$sizeKey"
            }
        }
        if ($rule.Contains('filters')) {
            Assert-LifecycleStringArray -Value $rule['filters'] -Field "buildkit.budgets.policy[$ruleIndex].filters"
        }
        if ($rule.Contains('keep_duration')) {
            Assert-LifecycleNonEmptyString -Value $rule['keep_duration'] -Field "buildkit.budgets.policy[$ruleIndex].keep_duration"
        }
        $ruleIndex++
    }

    # disk
    $disk = $Config['disk']
    Assert-LifecycleDictionary -Value $disk['docker_vm'] -Field 'disk.docker_vm'
    Assert-LifecycleDictionary -Value $disk['host'] -Field 'disk.host'
    Assert-LifecycleDictionary -Value $disk['vhdx'] -Field 'disk.vhdx'
    Assert-LifecycleByteBudget -Budget $disk['docker_vm']['minimum_free'] -Field 'disk.docker_vm.minimum_free'
    Assert-LifecycleNonEmptyString -Value $disk['docker_vm']['probe_image'] -Field 'disk.docker_vm.probe_image'
    Assert-LifecycleStringArray -Value $disk['docker_vm']['probe_command'] -Field 'disk.docker_vm.probe_command'
    Assert-LifecycleByteBudget -Budget $disk['host']['minimum_free'] -Field 'disk.host.minimum_free'
    Assert-LifecycleStringArray -Value $disk['host']['drives'] -Field 'disk.host.drives'
    Assert-LifecycleNonEmptyString -Value $disk['vhdx']['path'] -Field 'disk.vhdx.path'
    Assert-LifecycleNonEmptyString -Value $disk['vhdx']['maintenance'] -Field 'disk.vhdx.maintenance'

    # persistent_data
    $persistent = $Config['persistent_data']
    Assert-LifecycleDictionary -Value $persistent['scope_volume_dispositions'] -Field 'persistent_data.scope_volume_dispositions'
    $scopeVolumeDispositions = $persistent['scope_volume_dispositions']
    foreach ($scopeName in @('primary', 'isolated')) {
        if (-not $scopeVolumeDispositions.Contains($scopeName)) {
            New-LifecycleSchemaRefusal -Field "persistent_data.scope_volume_dispositions.$scopeName" -Detail 'missing declaration'
        }
        Assert-LifecycleNonEmptyString -Value $scopeVolumeDispositions[$scopeName] -Field "persistent_data.scope_volume_dispositions.$scopeName"
    }
    if ([string]$scopeVolumeDispositions['primary'] -ne 'pattern-classification') {
        New-LifecycleSchemaRefusal -Field 'persistent_data.scope_volume_dispositions.primary' -Detail "unsupported disposition '$($scopeVolumeDispositions['primary'])'"
    }
    if ([string]$scopeVolumeDispositions['isolated'] -ne 'declared-project-volumes-disposable') {
        New-LifecycleSchemaRefusal -Field 'persistent_data.scope_volume_dispositions.isolated' -Detail "unsupported disposition '$($scopeVolumeDispositions['isolated'])'"
    }
    Assert-LifecycleStringArray -Value $persistent['protected_volume_patterns'] -Field 'persistent_data.protected_volume_patterns'
    Assert-LifecycleStringArray -Value $persistent['disposable_volume_patterns'] -Field 'persistent_data.disposable_volume_patterns' -AllowEmpty
    Assert-LifecycleStringArray -Value $persistent['protected_paths'] -Field 'persistent_data.protected_paths'

    # temporary_artifacts
    $temp = $Config['temporary_artifacts']
    Assert-LifecycleStringArray -Value $temp['roots'] -Field 'temporary_artifacts.roots'
    Assert-LifecycleArray -Value $temp['ephemeral_paths'] -Field 'temporary_artifacts.ephemeral_paths' -AllowEmpty
    $ephemeralIndex = 0
    foreach ($entry in @($temp['ephemeral_paths'])) {
        Assert-LifecycleDictionary -Value $entry -Field "temporary_artifacts.ephemeral_paths[$ephemeralIndex]"
        Assert-LifecycleNonEmptyString -Value $entry['path'] -Field "temporary_artifacts.ephemeral_paths[$ephemeralIndex].path"
        Assert-LifecycleNonEmptyString -Value $entry['disposition'] -Field "temporary_artifacts.ephemeral_paths[$ephemeralIndex].disposition"
        if (@('rebuildable', 'protected') -notcontains [string]$entry['disposition']) {
            New-LifecycleSchemaRefusal -Field "temporary_artifacts.ephemeral_paths[$ephemeralIndex].disposition" -Detail "unsupported disposition '$($entry['disposition'])'"
        }
        $ephemeralIndex++
    }
    Assert-LifecycleStringArray -Value $temp['protected_patterns'] -Field 'temporary_artifacts.protected_patterns'

    # concurrency
    $concurrency = $Config['concurrency']
    Assert-LifecycleNonEmptyString -Value $concurrency['lock_directory'] -Field 'concurrency.lock_directory'
    if (-not (Test-LifecycleNumber -Value $concurrency['lock_timeout_seconds']) -or [int]$concurrency['lock_timeout_seconds'] -le 0) {
        New-LifecycleSchemaRefusal -Field 'concurrency.lock_timeout_seconds' -Detail 'must be a positive number'
    }

    # legacy_cleanup
    $legacy = $Config['legacy_cleanup']
    Assert-LifecycleArray -Value $legacy['images'] -Field 'legacy_cleanup.images' -AllowEmpty
    $legacyIndex = 0
    foreach ($entry in @($legacy['images'])) {
        Assert-LifecycleDictionary -Value $entry -Field "legacy_cleanup.images[$legacyIndex]"
        Assert-LifecycleNonEmptyString -Value $entry['ref'] -Field "legacy_cleanup.images[$legacyIndex].ref"
        Assert-LifecycleNonEmptyString -Value $entry['image_id'] -Field "legacy_cleanup.images[$legacyIndex].image_id"
        Assert-LifecycleDictionary -Value $entry['labels'] -Field "legacy_cleanup.images[$legacyIndex].labels"
        Assert-LifecycleNonEmptyString -Value $entry['label_match'] -Field "legacy_cleanup.images[$legacyIndex].label_match"
        if (@('keys', 'exact', 'prefix') -notcontains [string]$entry['label_match']) {
            New-LifecycleSchemaRefusal -Field "legacy_cleanup.images[$legacyIndex].label_match" -Detail "unsupported label match '$($entry['label_match'])'"
        }
        $legacyIndex++
    }
    Assert-LifecycleArray -Value $legacy['networks'] -Field 'legacy_cleanup.networks' -AllowEmpty
    $networkIndex = 0
    foreach ($entry in @($legacy['networks'])) {
        Assert-LifecycleDictionary -Value $entry -Field "legacy_cleanup.networks[$networkIndex]"
        Assert-LifecycleNonEmptyString -Value $entry['name'] -Field "legacy_cleanup.networks[$networkIndex].name"
        Assert-LifecycleDictionary -Value $entry['labels'] -Field "legacy_cleanup.networks[$networkIndex].labels"
        $networkIndex++
    }
}

function Read-DockerResourceLifecycleConfig {
    param([Parameter(Mandatory = $true)][string]$Path)
    if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) {
        throw "refusal: config-missing: '$Path'"
    }
    try {
        $raw = Get-Content -LiteralPath $Path -Raw -ErrorAction Stop
    }
    catch {
        throw "refusal: config-read-failed: '$Path': $($_.Exception.Message)"
    }
    try {
        $config = $raw | ConvertFrom-Json -AsHashtable -Depth 32 -ErrorAction Stop
    }
    catch {
        throw "refusal: config-invalid-json: '$Path': $($_.Exception.Message)"
    }
    Assert-DockerResourceLifecycleConfig -Config $config
    return $config
}

function Invoke-LifecycleProcess {
    param(
        [string]$FilePath,
        [string[]]$Arguments = @(),
        [string]$WorkingDirectory = $null,
        [hashtable]$EnvironmentVariables = $null
    )
    $pushed = $false
    $savedEnvironment = @{}
    if ($WorkingDirectory) {
        Push-Location -LiteralPath $WorkingDirectory
        $pushed = $true
    }
    try {
        if ($EnvironmentVariables) {
            foreach ($name in @($EnvironmentVariables.Keys)) {
                $key = [string]$name
                $savedEnvironment[$key] = [System.Environment]::GetEnvironmentVariable($key, 'Process')
                [System.Environment]::SetEnvironmentVariable($key, [string]$EnvironmentVariables[$name], 'Process')
            }
        }
        $global:LASTEXITCODE = 0
        $lines = @(& $FilePath @Arguments 2>&1 | ForEach-Object { [string]$_ })
        $code = $LASTEXITCODE
    }
    catch {
        return [ordered]@{
            ExitCode = 127
            Lines    = @($_.Exception.Message)
            Output   = $_.Exception.Message
        }
    }
    finally {
        foreach ($name in @($savedEnvironment.Keys)) {
            $key = [string]$name
            [System.Environment]::SetEnvironmentVariable($key, $savedEnvironment[$key], 'Process')
        }
        if ($pushed) { Pop-Location }
    }
    if ($null -eq $code) { $code = 0 }
    return [ordered]@{
        ExitCode = [int]$code
        Lines    = @($lines)
        Output   = ($lines -join "`n")
    }
}

function Invoke-LifecycleReadOnlyGit {
    param(
        [hashtable]$Config,
        [string[]]$Arguments = @(),
        [string]$WorkingDirectory = $null
    )
    $git = [string]$Config['native_tools']['git']
    return Invoke-LifecycleProcess -FilePath $git -Arguments $Arguments -WorkingDirectory $WorkingDirectory -EnvironmentVariables @{ GIT_OPTIONAL_LOCKS = '0' }
}

function Invoke-ConfigToolCommand {
    param(
        [hashtable]$Config,
        [string]$Tool,
        [string[]]$Arguments = @(),
        [string]$WorkingDirectory = $null
    )
    $name = [string]$Config['native_tools'][$Tool]
    if (-not $name) {
        throw "refusal: config-schema: native_tools.${Tool}: missing command"
    }
    return Invoke-LifecycleProcess -FilePath $name -Arguments $Arguments -WorkingDirectory $WorkingDirectory
}

function Invoke-LifecycleNamedCommand {
    param(
        [string]$Command,
        [string[]]$Arguments = @(),
        [string]$WorkingDirectory = $null
    )
    return Invoke-LifecycleProcess -FilePath $Command -Arguments $Arguments -WorkingDirectory $WorkingDirectory
}

function Get-LifecycleJsonLines {
    param($Result)
    $records = @()
    foreach ($line in @($Result.Lines)) {
        $text = ([string]$line).Trim()
        if (-not $text.StartsWith('{')) { continue }
        try {
            $records += ($text | ConvertFrom-Json -AsHashtable -ErrorAction Stop)
        }
        catch {
            continue
        }
    }
    return @($records)
}

$script:LifecycleGlobRegexCache = @{}
function ConvertTo-LifecycleGlobRegex {
    param([string]$Pattern)
    if ($script:LifecycleGlobRegexCache.ContainsKey($Pattern)) {
        return $script:LifecycleGlobRegexCache[$Pattern]
    }
    $normalized = $Pattern.Replace('\', '/')
    $builder = [System.Text.StringBuilder]::new('^')
    $index = 0
    while ($index -lt $normalized.Length) {
        $character = $normalized[$index]
        if ($character -eq '*') {
            if ($index + 1 -lt $normalized.Length -and $normalized[$index + 1] -eq '*') {
                [void]$builder.Append('.*')
                $index += 2
                continue
            }
            [void]$builder.Append('[^/]*')
            $index++
            continue
        }
        if ($character -eq '?') {
            [void]$builder.Append('[^/]')
            $index++
            continue
        }
        if ($character -eq '[') {
            $end = $normalized.IndexOf(']', $index + 1)
            if ($end -gt $index + 1) {
                [void]$builder.Append($normalized.Substring($index, $end - $index + 1))
                $index = $end + 1
                continue
            }
        }
        [void]$builder.Append([regex]::Escape([string]$character))
        $index++
    }
    [void]$builder.Append('$')
    $regex = [regex]::new($builder.ToString(), [System.Text.RegularExpressions.RegexOptions]::IgnoreCase)
    $script:LifecycleGlobRegexCache[$Pattern] = $regex
    return $regex
}

function Test-LifecyclePathMatchesPatterns {
    param([string]$RelativePath, [string[]]$Patterns)
    $normalized = $RelativePath.Replace('\', '/').TrimStart('/')
    foreach ($pattern in @($Patterns)) {
        if (-not $pattern) { continue }
        $regex = ConvertTo-LifecycleGlobRegex -Pattern ([string]$pattern)
        if ($regex.IsMatch($normalized) -or $regex.IsMatch("$normalized/")) { return $true }
    }
    return $false
}

function Get-NormalizedLifecyclePath {
    param([string]$Path)
    if ([string]::IsNullOrWhiteSpace($Path)) { return '' }
    $full = [System.IO.Path]::GetFullPath($Path).TrimEnd([char[]]@('\', '/'))
    return $full.Replace('\', '/').ToLowerInvariant()
}

function ConvertTo-LifecyclePathString {
    param([string]$Key)
    if ([string]::IsNullOrWhiteSpace($Key)) { return $Key }
    $separator = [System.IO.Path]::DirectorySeparatorChar
    return $Key.Replace('/', $separator).Replace('\', $separator)
}

function ConvertTo-LifecycleSlug {
    param([string]$Value, [int]$MaxLength = 24)
    $slug = ($Value.ToLowerInvariant() -replace '[^a-z0-9]+', '-').Trim('-')
    if (-not $slug) { $slug = 'checkout' }
    if ($slug.Length -gt $MaxLength) {
        $slug = $slug.Substring(0, $MaxLength).TrimEnd('-')
    }
    if (-not $slug) { $slug = 'checkout' }
    return $slug
}

function Get-LifecyclePathHash8 {
    param([string]$Path)
    $canonical = [System.IO.Path]::GetFullPath($Path).TrimEnd([char[]]@('\', '/'))
    $sha = [System.Security.Cryptography.SHA256]::Create()
    try {
        $bytes = $sha.ComputeHash([System.Text.Encoding]::UTF8.GetBytes($canonical.ToLowerInvariant()))
    }
    finally {
        $sha.Dispose()
    }
    return (-join ($bytes[0..3] | ForEach-Object { $_.ToString('x2') }))
}

function Get-CandidateComposeProjects {
    param([hashtable]$Config, [string]$Path, [bool]$IsPrimary)
    $scope = if ($IsPrimary) { 'primary' } else { 'isolated' }
    $slug = ConvertTo-LifecycleSlug -Value (Split-Path -Leaf ([System.IO.Path]::GetFullPath($Path)))
    $hash = Get-LifecyclePathHash8 -Path $Path
    $projects = @()
    foreach ($entry in @($Config['compose']['project_name_templates'])) {
        if ([string]$entry['scope'] -ne $scope) { continue }
        $name = ([string]$entry['template']).Replace('{leaf_slug}', $slug).Replace('{path_hash8}', $hash)
        $projects += [ordered]@{
            Name     = $name
            Kind     = [string]$entry['kind']
            Template = [string]$entry['template']
        }
    }
    return @($projects)
}

function Get-ScopedCleanupPlan {
    param(
        [hashtable]$Config,
        [string]$ProjectKind,
        [switch]$RemoveImages
    )
    $profilesByKind = $Config['compose']['cleanup_profiles']
    if (-not $profilesByKind.Contains($ProjectKind)) {
        throw "refusal: config-schema: compose.cleanup_profiles.${ProjectKind}: unknown project kind"
    }
    $profiles = @($profilesByKind[$ProjectKind] | ForEach-Object { [string]$_ } | Where-Object { $_ })
    $profileArguments = @()
    foreach ($profile in $profiles) {
        $profileArguments += @('--profile', $profile)
    }
    $downArguments = @()
    if ($RemoveImages) {
        $downArguments += @('--rmi', 'local')
    }
    $downArguments += '--remove-orphans'
    return [ordered]@{
        ProjectKind      = $ProjectKind
        Profiles         = @($profiles)
        ProfileArguments = @($profileArguments)
        DownArguments    = @($downArguments)
        RemoveVolumes    = $false
    }
}

function Get-VolumeDisposition {
    param(
        [hashtable]$Config,
        [string]$Name,
        [ValidateSet('primary', 'isolated')][string]$Scope = 'primary'
    )
    $scopeDisposition = [string]$Config['persistent_data']['scope_volume_dispositions'][$Scope]
    if ($scopeDisposition -eq 'declared-project-volumes-disposable') {
        $declaredPatterns = @($Config['persistent_data']['protected_volume_patterns']) +
            @($Config['persistent_data']['disposable_volume_patterns'])
        foreach ($pattern in $declaredPatterns) {
            if ($Name -like [string]$pattern) {
                return [ordered]@{
                    Name        = $Name
                    Disposition = 'disposable'
                    Reason      = "isolated scope treats declared project volume pattern '$pattern' as environment-owned disposable"
                }
            }
        }
        return [ordered]@{
            Name        = $Name
            Disposition = 'protected'
            Reason      = 'unclassified volume is protected by default'
        }
    }
    foreach ($pattern in @($Config['persistent_data']['protected_volume_patterns'])) {
        if ($Name -like [string]$pattern) {
            return [ordered]@{
                Name        = $Name
                Disposition = 'protected'
                Reason      = "matches protected pattern '$pattern'"
            }
        }
    }
    foreach ($pattern in @($Config['persistent_data']['disposable_volume_patterns'])) {
        if ($Name -like [string]$pattern) {
            return [ordered]@{
                Name        = $Name
                Disposition = 'disposable'
                Reason      = "matches disposable pattern '$pattern'"
            }
        }
    }
    return [ordered]@{
        Name        = $Name
        Disposition = 'protected'
        Reason      = 'unclassified volume is protected by default'
    }
}

function Get-EnvironmentVolumeScope {
    param($Environment)
    if ($null -eq $Environment) { return 'primary' }
    if ($Environment.Surfaces -and $Environment.Surfaces.worktree -and [bool]$Environment.Surfaces.worktree.Primary) {
        return 'primary'
    }
    if ($Environment.Owner -and $Environment.Owner.Path) { return 'isolated' }
    return 'primary'
}

function Get-ProjectVolumeOwnership {
    param([hashtable]$Config, [string]$Name)
    $projectLabel = [string]$Config['ownership']['project_label']
    $inspect = Invoke-ConfigToolCommand -Config $Config -Tool 'docker' -Arguments @(
        'volume', 'inspect', '--format', '{{json .Labels}}', [string]$Name
    )
    if ($inspect.ExitCode -ne 0) {
        return [ordered]@{ Ok = $false; Owner = $null; Error = $inspect.Output }
    }
    $labels = @{}
    $raw = ([string]$inspect.Output).Trim()
    if ($raw -and $raw -ne 'null' -and $raw -ne '{}') {
        try {
            $parsed = $raw | ConvertFrom-Json -AsHashtable -ErrorAction Stop
            if ($parsed -is [System.Collections.IDictionary]) { $labels = $parsed }
        }
        catch {
            $labels = @{}
        }
    }
    $owner = if ($labels.ContainsKey($projectLabel)) { [string]$labels[$projectLabel] } else { '' }
    return [ordered]@{ Ok = $true; Owner = $owner; Error = $null }
}

function Get-ProjectVolumeInventory {
    param([hashtable]$Config, [string]$Project)
    $projectLabel = [string]$Config['ownership']['project_label']
    $result = Invoke-ConfigToolCommand -Config $Config -Tool 'docker' -Arguments @(
        'volume', 'ls', '-q', '--filter', "label=$projectLabel=$Project"
    )
    if ($result.ExitCode -ne 0) {
        return [ordered]@{ Ok = $false; Volumes = @(); Error = $result.Output }
    }
    $names = @($result.Lines | ForEach-Object { ([string]$_).Trim() } | Where-Object { $_ })
    return [ordered]@{ Ok = $true; Volumes = @($names); Error = $null }
}

function Remove-DisposableProjectVolumes {
    param(
        [hashtable]$Config,
        [string]$Project,
        [ValidateSet('primary', 'isolated')][string]$Scope = 'primary'
    )
    $inventory = Get-ProjectVolumeInventory -Config $Config -Project $Project
    if (-not $inventory.Ok) {
        return [ordered]@{
            Ok        = $false
            Removed   = @()
            Preserved = @()
            Failed    = @([ordered]@{ Name = '*'; Reason = 'volume probe failed' })
        }
    }
    $removed = @()
    $preserved = @()
    $failed = @()
    foreach ($name in @($inventory.Volumes)) {
        $disposition = Get-VolumeDisposition -Config $Config -Name ([string]$name) -Scope $Scope
        if ($disposition.Disposition -ne 'disposable') {
            $preserved += $disposition
            continue
        }
        $ownership = Get-ProjectVolumeOwnership -Config $Config -Name ([string]$name)
        if (-not $ownership.Ok) {
            $failed += [ordered]@{ Name = [string]$name; Reason = 'volume ownership probe failed' }
            continue
        }
        $owner = [string]$ownership.Owner
        if ($owner -ne $Project) {
            $preserved += [ordered]@{
                Name        = [string]$name
                Disposition = 'protected'
                Reason      = 'volume is not labelled with the expected project'
            }
            continue
        }
        $remove = Invoke-ConfigToolCommand -Config $Config -Tool 'docker' -Arguments @(
            'volume', 'rm', [string]$name
        )
        if ($remove.ExitCode -ne 0) {
            $failed += [ordered]@{ Name = [string]$name; Reason = "docker volume rm failed: $($remove.Output)" }
            continue
        }
        $removed += [string]$name
    }
    return [ordered]@{
        Ok        = ($failed.Count -eq 0)
        Removed   = @($removed)
        Preserved = @($preserved)
        Failed    = @($failed)
    }
}

function Invoke-LifecycleComposeCommand {
    param(
        [hashtable]$Config,
        [string[]]$ComposeArguments = @(),
        [string[]]$Arguments = @(),
        [hashtable]$Environment = @{},
        [string]$WorkingDirectory = $null
    )
    $docker = [string]$Config['native_tools']['docker']
    $keys = @('COMPOSE_PROFILES', 'COMPOSE_ENV_FILES')
    foreach ($key in $Environment.Keys) {
        if ($keys -notcontains $key) { $keys += $key }
    }
    $saved = @{}
    foreach ($key in $keys) {
        $saved[$key] = [System.Environment]::GetEnvironmentVariable($key, 'Process')
    }
    try {
        [System.Environment]::SetEnvironmentVariable('COMPOSE_PROFILES', '', 'Process')
        [System.Environment]::SetEnvironmentVariable('COMPOSE_ENV_FILES', '', 'Process')
        foreach ($key in $Environment.Keys) {
            [System.Environment]::SetEnvironmentVariable($key, [string]$Environment[$key], 'Process')
        }
        return Invoke-LifecycleProcess -FilePath $docker -Arguments (@('compose') + @($ComposeArguments) + @($Arguments)) -WorkingDirectory $WorkingDirectory
    }
    finally {
        foreach ($key in $keys) {
            [System.Environment]::SetEnvironmentVariable($key, $saved[$key], 'Process')
        }
    }
}

function Get-ImageClassForRef {
    param([hashtable]$Config, [string]$Ref)
    foreach ($class in @($Config['image_classes'])) {
        foreach ($pattern in @($class['patterns'])) {
            if ($Ref -like [string]$pattern) {
                return [ordered]@{
                    Name        = [string]$class['name']
                    Disposition = [string]$class['disposition']
                    Pattern     = [string]$pattern
                }
            }
        }
    }
    return [ordered]@{ Name = 'project_owned'; Disposition = 'ephemeral'; Pattern = $null }
}

function Test-ImageProtected {
    param([hashtable]$Config, [string]$Ref)
    return ((Get-ImageClassForRef -Config $Config -Ref $Ref).Disposition -eq 'protected')
}

function Invoke-OwnedImageFallbackCleanup {
    # Explicit fallback for profile-disabled or build-only images that Compose
    # cannot name through `down --rmi local`: resolve exact refs from the same
    # Compose model, prove ownership from the image's project/service labels and
    # remove each exact tag without force. Never removes unlabelled/base images.
    param(
        [hashtable]$Config,
        [string]$Project,
        [string[]]$Compose = @(),
        [string[]]$ProfileArguments = @(),
        [hashtable]$Environment = @{},
        [string[]]$AllowedServices = @()
    )
    $result = [ordered]@{
        Ok        = $true
        ProbeOk   = $true
        Removed   = @()
        Preserved = @()
        Skipped   = @()
        Failed    = @()
    }
    $composeArguments = @()
    $composeArguments += @($Compose)
    $composeArguments += @($ProfileArguments)
    if ($composeArguments.Count -eq 0) {
        $result.ProbeOk = $false
        $result.Ok = $false
        $result.Failed += [ordered]@{ Ref = '*'; Reason = 'no compose arguments supplied' }
        return $result
    }
    $configResult = Invoke-LifecycleComposeCommand -Config $Config -ComposeArguments $composeArguments -Arguments @('config', '--images') -Environment $Environment
    if ($configResult.ExitCode -ne 0) {
        $result.ProbeOk = $false
        $result.Ok = $false
        $result.Failed += [ordered]@{ Ref = '*'; Reason = "compose config --images failed: $($configResult.Output)" }
        return $result
    }
    $projectLabel = [string]$Config['ownership']['project_label']
    $serviceLabel = [string]$Config['ownership']['service_label']
    $refs = @()
    foreach ($line in @($configResult.Lines)) {
        $text = ([string]$line).Trim()
        if (-not $text) { continue }
        if ($text -notmatch '^[A-Za-z0-9][A-Za-z0-9._/@:-]*$') { continue }
        if ($refs -notcontains $text) { $refs += $text }
    }
    foreach ($ref in $refs) {
        if (Test-ImageProtected -Config $Config -Ref $ref) {
            $result.Skipped += [ordered]@{ Ref = $ref; Reason = 'protected image class' }
            continue
        }
        $inspect = Invoke-ConfigToolCommand -Config $Config -Tool 'docker' -Arguments @(
            'image', 'inspect', $ref, '--format', '{{json .Config}}'
        )
        if ($inspect.ExitCode -ne 0) {
            $result.Skipped += [ordered]@{ Ref = $ref; Reason = 'image absent (idempotent)' }
            continue
        }
        $labels = ConvertFrom-LifecycleImageConfigLabels -Text ([string]$inspect.Output)
        if (-not $labels.ContainsKey($projectLabel) -or [string]$labels[$projectLabel] -ne $Project) {
            $result.Skipped += [ordered]@{ Ref = $ref; Reason = 'not owned by this project or unlabelled base image' }
            continue
        }
        $service = if ($labels.ContainsKey($serviceLabel)) { [string]$labels[$serviceLabel] } else { '' }
        if ($AllowedServices.Count -gt 0 -and ($AllowedServices -notcontains $service)) {
            $result.Skipped += [ordered]@{ Ref = $ref; Reason = "service '$service' is outside the cleanup service set" }
            continue
        }
        $inUse = Invoke-ConfigToolCommand -Config $Config -Tool 'docker' -Arguments @('ps', '-aq', '--filter', "ancestor=$ref")
        if ($inUse.ExitCode -ne 0) {
            $result.Failed += [ordered]@{ Ref = $ref; Reason = 'in-use probe failed' }
            continue
        }
        if (@($inUse.Lines | Where-Object { ([string]$_).Trim() }).Count -gt 0) {
            $result.Preserved += [ordered]@{ Ref = $ref; Reason = 'image is still in use' }
            continue
        }
        $remove = Invoke-ConfigToolCommand -Config $Config -Tool 'docker' -Arguments @('image', 'rm', $ref)
        if ($remove.ExitCode -ne 0) {
            $result.Preserved += [ordered]@{ Ref = $ref; Reason = "docker image rm refused: $($remove.Output)" }
            continue
        }
        $verify = Invoke-ConfigToolCommand -Config $Config -Tool 'docker' -Arguments @('image', 'inspect', $ref, '--format', '{{.Id}}')
        if ($verify.ExitCode -eq 0) {
            $result.Failed += [ordered]@{ Ref = $ref; Reason = 'image still present after removal' }
            continue
        }
        $result.Removed += $ref
    }
    $result.Ok = ($result.Failed.Count -eq 0)
    return $result
}

function Test-LifecycleSearchText {
    param([string]$Text, [string]$Expected)
    if ($Expected -eq '') { return ($Text -eq '') }
    return $Text.StartsWith($Expected, [System.StringComparison]::Ordinal)
}

function Test-LegacyLabelMatch {
    param([hashtable]$Actual, [hashtable]$Expected, [string]$Mode, [string]$ProjectLabel)
    if ($null -eq $Actual) { $Actual = @{} }
    if ($ProjectLabel -and $Actual.ContainsKey($ProjectLabel)) { return $false }
    $actualKeys = @($Actual.Keys | ForEach-Object { [string]$_ } | Sort-Object)
    $expectedKeys = @($Expected.Keys | ForEach-Object { [string]$_ } | Sort-Object)
    if ($actualKeys.Count -ne $expectedKeys.Count) { return $false }
    foreach ($key in $expectedKeys) {
        if ($actualKeys -notcontains $key) { return $false }
    }
    if ($Mode -eq 'keys') { return $true }
    foreach ($key in $expectedKeys) {
        $actualValue = [string]$Actual[$key]
        $expectedValue = [string]$Expected[$key]
        if ($Mode -eq 'exact') {
            if ($actualValue -cne $expectedValue) { return $false }
        }
        elseif ($Mode -eq 'prefix') {
            if (-not (Test-LifecycleSearchText -Text $actualValue -Expected $expectedValue)) { return $false }
        }
    }
    return $true
}

function Invoke-LegacyResourceCleanup {
    param(
        [hashtable]$Config,
        [switch]$Authorized,
        [switch]$PreflightOnly
    )
    $projectLabel = [string]$Config['ownership']['project_label']
    $entries = @()
    $mutations = @()
    $failed = @()
    $preflight = $PreflightOnly -or (-not $Authorized)
    $missingPattern = '(?i)no such|not found|unknown'

    foreach ($entry in @($Config['legacy_cleanup']['images'])) {
        $ref = [string]$entry['ref']
        $record = [ordered]@{
            Type      = 'image'
            Ref       = $ref
            Outcome   = 'pending'
            Mutated   = $false
            Detail    = ''
        }
        $idResult = Invoke-ConfigToolCommand -Config $Config -Tool 'docker' -Arguments @('image', 'inspect', $ref, '--format', '{{.Id}}')
        if ($idResult.ExitCode -ne 0) {
            if ($idResult.Output -match $missingPattern) {
                $record.Outcome = 'already-clean'
                $record.Detail = 'image absent; idempotent success'
                $entries += $record
                continue
            }
            $record.Outcome = 'probe-failed'
            $record.Detail = "image inspect failed: $($idResult.Output)"
            $failed += $record
            $entries += $record
            continue
        }
        $actualId = ([string]$idResult.Output).Trim()
        if ($actualId -ine [string]$entry['image_id']) {
            $record.Outcome = 'blocked'
            $record.Detail = "image id mismatch; expected $($entry['image_id']) got $actualId"
            $entries += $record
            continue
        }
        $labelsResult = Invoke-ConfigToolCommand -Config $Config -Tool 'docker' -Arguments @('image', 'inspect', $ref, '--format', '{{json .Config}}')
        if ($labelsResult.ExitCode -ne 0) {
            $record.Outcome = 'probe-failed'
            $record.Detail = "image label probe failed: $($labelsResult.Output)"
            $failed += $record
            $entries += $record
            continue
        }
        $labels = ConvertFrom-LifecycleImageConfigLabels -Text ([string]$labelsResult.Output)
        if (-not (Test-LegacyLabelMatch -Actual $labels -Expected $entry['labels'] -Mode ([string]$entry['label_match']) -ProjectLabel $projectLabel)) {
            $record.Outcome = 'blocked'
            $record.Detail = 'legacy label set mismatch'
            $entries += $record
            continue
        }
        $inUse = Invoke-ConfigToolCommand -Config $Config -Tool 'docker' -Arguments @('ps', '-aq', '--filter', "ancestor=$ref")
        if ($inUse.ExitCode -ne 0) {
            $record.Outcome = 'probe-failed'
            $record.Detail = "in-use probe failed: $($inUse.Output)"
            $failed += $record
            $entries += $record
            continue
        }
        if (@($inUse.Lines | Where-Object { ([string]$_).Trim() }).Count -gt 0) {
            $record.Outcome = 'preserved'
            $record.Detail = 'image is referenced by a container; not removed'
            $entries += $record
            continue
        }
        if ($preflight) {
            $record.Outcome = 'would-remove'
            $record.Detail = 'preflight passed'
            $entries += $record
            continue
        }
        $remove = Invoke-ConfigToolCommand -Config $Config -Tool 'docker' -Arguments @('image', 'rm', $ref)
        if ($remove.ExitCode -ne 0) {
            if ($remove.Output -match '(?i)conflict|in use|being used') {
                $record.Outcome = 'preserved'
                $record.Detail = "docker image rm conflict: $($remove.Output)"
            }
            else {
                $record.Outcome = 'failed'
                $record.Detail = "docker image rm failed: $($remove.Output)"
                $failed += $record
            }
            $entries += $record
            continue
        }
        $record.Mutated = $true
        $mutations += "docker image rm $ref"
        $verify = Invoke-ConfigToolCommand -Config $Config -Tool 'docker' -Arguments @('image', 'inspect', $ref, '--format', '{{.Id}}')
        if ($verify.ExitCode -eq 0) {
            $record.Outcome = 'failed'
            $record.Detail = 'image still present after removal'
            $failed += $record
            $entries += $record
            continue
        }
        $record.Outcome = 'removed'
        $record.Detail = 'removed and verified absent'
        $entries += $record
    }

    foreach ($entry in @($Config['legacy_cleanup']['networks'])) {
        $name = [string]$entry['name']
        $record = [ordered]@{
            Type      = 'network'
            Ref       = $name
            Outcome   = 'pending'
            Mutated   = $false
            Detail    = ''
        }
        $labelsResult = Invoke-ConfigToolCommand -Config $Config -Tool 'docker' -Arguments @('network', 'inspect', $name, '--format', '{{json .Labels}}')
        if ($labelsResult.ExitCode -ne 0) {
            if ($labelsResult.Output -match $missingPattern) {
                $record.Outcome = 'already-clean'
                $record.Detail = 'network absent; idempotent success'
                $entries += $record
                continue
            }
            $record.Outcome = 'probe-failed'
            $record.Detail = "network inspect failed: $($labelsResult.Output)"
            $failed += $record
            $entries += $record
            continue
        }
        $labels = @{}
        $labelsRaw = ([string]$labelsResult.Output).Trim()
        if ($labelsRaw -and $labelsRaw -ne 'null' -and $labelsRaw -ne '{}') {
            try {
                $parsed = $labelsRaw | ConvertFrom-Json -AsHashtable -ErrorAction Stop
                if ($parsed -is [System.Collections.IDictionary]) { $labels = $parsed }
            }
            catch {
                $labels = @{}
            }
        }
        if (-not (Test-LegacyLabelMatch -Actual $labels -Expected $entry['labels'] -Mode 'exact' -ProjectLabel $projectLabel)) {
            $record.Outcome = 'blocked'
            $record.Detail = 'legacy network label set mismatch'
            $entries += $record
            continue
        }
        $containersResult = Invoke-ConfigToolCommand -Config $Config -Tool 'docker' -Arguments @('network', 'inspect', $name, '--format', '{{json .Containers}}')
        if ($containersResult.ExitCode -ne 0) {
            $record.Outcome = 'probe-failed'
            $record.Detail = "network container probe failed: $($containersResult.Output)"
            $failed += $record
            $entries += $record
            continue
        }
        $containers = @{}
        $containersRaw = ([string]$containersResult.Output).Trim()
        if ($containersRaw -and $containersRaw -ne 'null' -and $containersRaw -ne '{}') {
            try {
                $parsedContainers = $containersRaw | ConvertFrom-Json -AsHashtable -ErrorAction Stop
                if ($parsedContainers -is [System.Collections.IDictionary]) { $containers = $parsedContainers }
            }
            catch {
                $record.Outcome = 'probe-failed'
                $record.Detail = 'network containers could not be parsed'
                $failed += $record
                $entries += $record
                continue
            }
        }
        if ($containers.Count -gt 0) {
            $record.Outcome = 'preserved'
            $record.Detail = 'network has attached containers; not removed'
            $entries += $record
            continue
        }
        if ($preflight) {
            $record.Outcome = 'would-remove'
            $record.Detail = 'preflight passed'
            $entries += $record
            continue
        }
        $remove = Invoke-ConfigToolCommand -Config $Config -Tool 'docker' -Arguments @('network', 'rm', $name)
        if ($remove.ExitCode -ne 0) {
            if ($remove.Output -match '(?i)active endpoints|in use|has active') {
                $record.Outcome = 'preserved'
                $record.Detail = "docker network rm conflict: $($remove.Output)"
            }
            else {
                $record.Outcome = 'failed'
                $record.Detail = "docker network rm failed: $($remove.Output)"
                $failed += $record
            }
            $entries += $record
            continue
        }
        $record.Mutated = $true
        $mutations += "docker network rm $name"
        $verify = Invoke-ConfigToolCommand -Config $Config -Tool 'docker' -Arguments @('network', 'inspect', $name, '--format', '{{json .Labels}}')
        if ($verify.ExitCode -eq 0) {
            $record.Outcome = 'failed'
            $record.Detail = 'network still present after removal'
            $failed += $record
            $entries += $record
            continue
        }
        $record.Outcome = 'removed'
        $record.Detail = 'removed and verified absent'
        $entries += $record
    }

    return [ordered]@{
        Ok           = ($failed.Count -eq 0)
        PreflightOnly = [bool]$preflight
        Authorized   = [bool]$Authorized
        Entries      = @($entries)
        Mutations    = @($mutations)
        Failed       = @($failed)
        ExitCode     = if ($failed.Count -eq 0) { 0 } else { 1 }
    }
}

function Get-DockerVmFreeBytes {
    param([hashtable]$Config, [scriptblock]$Provider = $null)
    if ($null -ne $Provider) {
        return [long]([double](& $Provider))
    }
    $probe = $Config['disk']['docker_vm']
    $arguments = @('run', '--rm', '--network', 'none', [string]$probe['probe_image']) + @($probe['probe_command'])
    $result = Invoke-ConfigToolCommand -Config $Config -Tool 'docker' -Arguments $arguments
    if ($result.ExitCode -ne 0) {
        return [ordered]@{ Ok = $false; Error = "docker VM disk probe failed: $($result.Output)"; FreeBytes = $null }
    }
    $dataLine = $null
    foreach ($line in @($result.Lines)) {
        $text = ([string]$line).Trim()
        if (-not $text) { continue }
        $columns = @($text -split '\s+')
        if ($columns.Count -ge 6 -and $columns[1] -match '^[0-9]+$' -and $columns[3] -match '^[0-9]+$') {
            $dataLine = $columns
        }
    }
    if ($null -eq $dataLine) {
        return [ordered]@{ Ok = $false; Error = 'docker VM disk probe produced no df row'; FreeBytes = $null }
    }
    $availableKiB = [double]$dataLine[3]
    return [ordered]@{ Ok = $true; Error = $null; FreeBytes = [long]($availableKiB * 1024) }
}

function Get-HostDriveFreeBytes {
    param([string]$Drive, [scriptblock]$Provider = $null)
    if ($null -ne $Provider) {
        return [long]([double](& $Provider $Drive))
    }
    try {
        $resolved = if ($Drive.EndsWith(':')) { $Drive } else { "${Drive}:" }
        $info = Get-PSDrive -Name $resolved.TrimEnd(':') -ErrorAction Stop
        if ($null -eq $info.Free) {
            return [ordered]@{ Ok = $false; Error = "drive '$Drive' reports no free space"; FreeBytes = $null }
        }
        return [ordered]@{ Ok = $true; Error = $null; FreeBytes = [long]$info.Free }
    }
    catch {
        return [ordered]@{ Ok = $false; Error = "host drive probe failed for '$Drive': $($_.Exception.Message)"; FreeBytes = $null }
    }
}

function Get-DiskBudgetReport {
    param(
        [hashtable]$Config,
        [scriptblock]$HostFreeBytesProvider = $null,
        [scriptblock]$DockerVmFreeBytesProvider = $null
    )
    $checks = @()
    $refusal = $null
    $vmMinimum = ConvertTo-LifecycleBytes -Budget $Config['disk']['docker_vm']['minimum_free'] -Field 'disk.docker_vm.minimum_free'
    $vm = Get-DockerVmFreeBytes -Config $Config -Provider $DockerVmFreeBytesProvider
    if ($vm -is [System.Collections.IDictionary] -and -not $vm.Ok) {
        $checks += [ordered]@{
            Scope             = 'docker-vm'
            Ok                = $false
            FreeBytes         = $null
            MinimumFreeBytes  = $vmMinimum
            Error             = $vm.Error
        }
        if (-not $refusal) { $refusal = 'refusal: disk-probe-failed:docker-vm' }
    }
    else {
        $vmBytes = if ($vm -is [System.Collections.IDictionary]) { [long]$vm.FreeBytes } else { [long]$vm }
        $ok = $vmBytes -ge $vmMinimum
        $checks += [ordered]@{
            Scope            = 'docker-vm'
            Ok               = $ok
            FreeBytes        = $vmBytes
            MinimumFreeBytes = $vmMinimum
            Error            = $null
        }
        if (-not $ok -and -not $refusal) { $refusal = 'refusal: disk-pressure:docker-vm' }
    }
    $hostMinimum = ConvertTo-LifecycleBytes -Budget $Config['disk']['host']['minimum_free'] -Field 'disk.host.minimum_free'
    foreach ($drive in @($Config['disk']['host']['drives'])) {
        $hostResult = Get-HostDriveFreeBytes -Drive ([string]$drive) -Provider $HostFreeBytesProvider
        if ($hostResult -is [System.Collections.IDictionary] -and -not $hostResult.Ok) {
            $checks += [ordered]@{
                Scope            = "host:$drive"
                Ok               = $false
                FreeBytes        = $null
                MinimumFreeBytes = $hostMinimum
                Error            = $hostResult.Error
            }
            if (-not $refusal) { $refusal = "refusal: disk-probe-failed:host:$drive" }
        }
        else {
            $bytes = if ($hostResult -is [System.Collections.IDictionary]) { [long]$hostResult.FreeBytes } else { [long]$hostResult }
            $ok = $bytes -ge $hostMinimum
            $checks += [ordered]@{
                Scope            = "host:$drive"
                Ok               = $ok
                FreeBytes        = $bytes
                MinimumFreeBytes = $hostMinimum
                Error            = $null
            }
            if (-not $ok -and -not $refusal) { $refusal = "refusal: disk-pressure:host:$drive" }
        }
    }
    $vhdxPath = [string]$Config['disk']['vhdx']['path']
    $vhdx = [ordered]@{
        Path        = $vhdxPath
        Maintenance = [string]$Config['disk']['vhdx']['maintenance']
        Exists      = (Test-Path -LiteralPath $vhdxPath -PathType Leaf)
        SizeBytes   = $null
    }
    if ($vhdx.Exists) {
        try {
            $vhdx.SizeBytes = [long](Get-Item -LiteralPath $vhdxPath -ErrorAction Stop).Length
        }
        catch {
            $vhdx.SizeBytes = $null
        }
    }
    return [ordered]@{
        Ok      = ($null -eq $refusal)
        Refusal = $refusal
        Checks  = @($checks)
        Vhdx    = $vhdx
        ExitCode = if ($null -eq $refusal) { 0 } else { 1 }
    }
}

function Get-BuildKitPolicyToml {
    param([hashtable]$Config)
    $budgets = $Config['buildkit']['budgets']
    $worker = [string]$budgets['worker']
    $lines = [System.Collections.Generic.List[string]]::new()
    $lines.Add('# Generated by docker_resource_lifecycle.ps1 from declarative configuration.')
    $lines.Add("[worker.$worker]")
    $gcValue = if ($budgets['gc']) { 'true' } else { 'false' }
    $lines.Add("  gc = $gcValue")
    $lines.Add("  reservedSpace = `"$($budgets['reserved_space'])`"")
    $lines.Add("  maxUsedSpace = `"$($budgets['max_used_space'])`"")
    $lines.Add("  minFreeSpace = `"$($budgets['min_free_space'])`"")
    if ($budgets.Contains('keep_duration')) {
        $lines.Add("  keepDuration = `"$($budgets['keep_duration'])`"")
    }
    foreach ($rule in @($budgets['policy'])) {
        $lines.Add('')
        $lines.Add("[[worker.$worker.gcpolicy]]")
        $allValue = if ($rule['all']) { 'true' } else { 'false' }
        $lines.Add("  all = $allValue")
        if ($rule.Contains('filters')) {
            $filters = @($rule['filters'] | ForEach-Object { "`"$($_ -replace '\\', '\\' -replace '"', '\"' )`"" }) -join ', '
            $lines.Add("  filters = [$filters]")
        }
        if ($rule.Contains('keep_duration')) {
            $lines.Add("  keepDuration = `"$($rule['keep_duration'])`"")
        }
        if ($rule.Contains('reserved_space')) {
            $lines.Add("  reservedSpace = `"$($rule['reserved_space'])`"")
        }
        if ($rule.Contains('max_used_space')) {
            $lines.Add("  maxUsedSpace = `"$($rule['max_used_space'])`"")
        }
        if ($rule.Contains('min_free_space')) {
            $lines.Add("  minFreeSpace = `"$($rule['min_free_space'])`"")
        }
    }
    return (($lines.ToArray()) -join "`n") + "`n"
}

function Initialize-BuildKitBuilder {
    param(
        [hashtable]$Config,
        [Parameter(Mandatory = $true)][string]$CheckoutRoot
    )
    $builder = $Config['buildkit']['builder']
    $name = [string]$builder['name']
    $driver = [string]$builder['driver']
    $relativePath = [string]$builder['config_path']
    $tomlPath = if ([System.IO.Path]::IsPathRooted($relativePath)) { $relativePath } else { Join-Path $CheckoutRoot $relativePath }
    $directory = Split-Path -Parent $tomlPath
    if ($directory) { $null = [System.IO.Directory]::CreateDirectory($directory) }
    $toml = Get-BuildKitPolicyToml -Config $Config
    $tempPath = "$tomlPath.tmp"
    [System.IO.File]::WriteAllText($tempPath, $toml, [System.Text.UTF8Encoding]::new($false))
    Move-Item -LiteralPath $tempPath -Destination $tomlPath -Force
    $inspect = Invoke-ConfigToolCommand -Config $Config -Tool 'docker' -Arguments @('buildx', 'inspect', $name)
    if ($inspect.ExitCode -ne 0) {
        $createArguments = @('buildx', 'create', '--name', $name, '--driver', $driver, '--buildkitd-config', $tomlPath)
        if ([bool]$builder['use']) { $createArguments += '--use' }
        $create = Invoke-ConfigToolCommand -Config $Config -Tool 'docker' -Arguments $createArguments
        if ($create.ExitCode -ne 0) {
            return [ordered]@{
                Ok          = $false
                Refusal     = 'refusal: buildkit-builder-create-failed'
                BuilderName = $name
                Driver      = $driver
                ConfigPath  = $tomlPath
                Detail      = $create.Output
            }
        }
        $inspect = Invoke-ConfigToolCommand -Config $Config -Tool 'docker' -Arguments @('buildx', 'inspect', $name)
        if ($inspect.ExitCode -ne 0) {
            return [ordered]@{
                Ok          = $false
                Refusal     = 'refusal: buildkit-builder-inspect-failed'
                BuilderName = $name
                Driver      = $driver
                ConfigPath  = $tomlPath
                Detail      = $inspect.Output
            }
        }
    }
    $actualDriver = $null
    if ($inspect.Output -match '(?m)^\s*Driver:\s*(\S+)') {
        $actualDriver = $Matches[1]
    }
    if ($actualDriver -and $actualDriver -ne $driver) {
        return [ordered]@{
            Ok          = $false
            Refusal     = 'refusal: buildkit-driver-mismatch'
            BuilderName = $name
            Driver      = $driver
            ActualDriver = $actualDriver
            ConfigPath  = $tomlPath
            Detail      = $inspect.Output
        }
    }
    return [ordered]@{
        Ok           = $true
        Refusal      = $null
        BuilderName  = $name
        Driver       = $driver
        ActualDriver = $actualDriver
        ConfigPath   = $tomlPath
        PolicyToml   = $toml
        Detail       = $inspect.Output
    }
}

function Invoke-WithLifecycleLock {
    param(
        [hashtable]$Config,
        [Parameter(Mandatory = $true)][string]$CheckoutRoot,
        [string]$Name = 'docker-lifecycle',
        [scriptblock]$Action
    )
    $lockDirectory = if ([System.IO.Path]::IsPathRooted([string]$Config['concurrency']['lock_directory'])) {
        [string]$Config['concurrency']['lock_directory']
    }
    else {
        Join-Path $CheckoutRoot ([string]$Config['concurrency']['lock_directory'])
    }
    $null = [System.IO.Directory]::CreateDirectory($lockDirectory)
    $lockPath = Join-Path $lockDirectory "$Name.lock"
    $timeout = [int]$Config['concurrency']['lock_timeout_seconds']
    $deadline = [DateTimeOffset]::UtcNow.AddSeconds($timeout)
    $handle = $null
    while ($null -eq $handle) {
        try {
            $handle = [System.IO.File]::Open($lockPath, 'OpenOrCreate', 'ReadWrite', 'None')
        }
        catch [System.IO.IOException] {
            $errorCode = $_.Exception.HResult -band 0xffff
            if ($errorCode -notin @(11, 32, 33) -or [DateTimeOffset]::UtcNow -ge $deadline) {
                throw "refusal: cleanup-lock-timeout: '$lockPath'"
            }
            Start-Sleep -Milliseconds 100
        }
    }
    try {
        return (& $Action)
    }
    finally {
        $handle.Dispose()
    }
}

function Get-LifecycleRecordValue {
    param($Record, [string]$Name)
    if ($Record -is [System.Collections.IDictionary]) {
        foreach ($key in $Record.Keys) {
            if ([string]$key -ieq $Name) { return $Record[$key] }
        }
    }
    return $null
}

function ConvertFrom-LifecycleImageConfigLabels {
    param([string]$Text)
    $labels = @{}
    $raw = ([string]$Text).Trim()
    if (-not $raw -or $raw -eq 'null' -or $raw -eq '{}') { return $labels }
    try {
        $parsed = $raw | ConvertFrom-Json -AsHashtable -ErrorAction Stop
        if ($parsed -is [System.Collections.IDictionary]) {
            $candidate = Get-LifecycleRecordValue -Record $parsed -Name 'Labels'
            if ($candidate -is [System.Collections.IDictionary]) { return $candidate }
            $hasConfigFields = (
                $parsed.ContainsKey('User') -or $parsed.ContainsKey('Cmd') -or
                $parsed.ContainsKey('Env') -or $parsed.ContainsKey('ExposedPorts') -or
                $parsed.ContainsKey('WorkingDir') -or $parsed.ContainsKey('Entrypoint')
            )
            if (-not $hasConfigFields) { return $parsed }
        }
    }
    catch {
        return $labels
    }
    return $labels
}

function ConvertTo-LifecycleLabelMap {
    param([string]$Text)
    $map = @{}
    if ([string]::IsNullOrWhiteSpace($Text)) { return $map }
    foreach ($part in ($Text -split ',')) {
        $index = $part.IndexOf('=')
        if ($index -gt 0) {
            $key = $part.Substring(0, $index)
            if (-not $map.ContainsKey($key)) { $map[$key] = $part.Substring($index + 1) }
        }
    }
    return $map
}

function Test-LifecycleBranchProtected {
    param([hashtable]$Config, [string]$Branch)
    if ([string]::IsNullOrWhiteSpace($Branch)) { return $false }
    $short = $Branch -replace '^refs/heads/', ''
    foreach ($pattern in @($Config['ownership']['protected_branches'])) {
        if ($short -like [string]$pattern) { return $true }
    }
    return $false
}

function Get-GitNativeInventory {
    param([hashtable]$Config, [Parameter(Mandatory = $true)][string]$CheckoutRoot)
    $result = [ordered]@{
        Ok                 = $false
        Error              = $null
        PrimaryRoot        = $null
        Worktrees          = @()
        Branches           = @()
        IntegrationRefs    = @()
        IntegrationRecords = @()
    }
    $worktreeResult = Invoke-LifecycleReadOnlyGit -Config $Config -Arguments @('-C', $CheckoutRoot, 'worktree', 'list', '--porcelain')
    if ($worktreeResult.ExitCode -ne 0) {
        $result.Error = $worktreeResult.Output
        return $result
    }
    $worktrees = @()
    $current = $null
    foreach ($line in @($worktreeResult.Lines)) {
        $text = ([string]$line).TrimEnd()
        if (-not $text.Trim()) {
            if ($null -ne $current) {
                $worktrees += $current
                $current = $null
            }
            continue
        }
        if ($text -like 'worktree *') {
            if ($null -ne $current) { $worktrees += $current }
            $current = [ordered]@{
                Path            = $text.Substring('worktree '.Length).Trim()
                PathNormalized  = ''
                Head            = $null
                Branch          = $null
                Detached        = $false
                Bare            = $false
                Locked          = $false
                Prunable        = $false
                DirectoryExists = $false
                Clean           = $null
                Primary         = $false
                ProtectedBranch = $false
                Integrated      = $false
                IntegrationRefTip = $null
                EvidenceRecorded = $false
            }
            continue
        }
        if ($null -eq $current) { continue }
        if ($text -like 'HEAD *') {
            $current.Head = $text.Substring('HEAD '.Length).Trim()
        }
        elseif ($text -like 'branch *') {
            $ref = $text.Substring('branch '.Length).Trim()
            $current.Branch = $ref -replace '^refs/heads/', ''
        }
        elseif ($text -eq 'detached') { $current.Detached = $true }
        elseif ($text -eq 'bare') { $current.Bare = $true }
        elseif ($text -like 'locked*') { $current.Locked = $true }
        elseif ($text -like 'prunable*') { $current.Prunable = $true }
    }
    if ($null -ne $current) { $worktrees += $current }
    if ($worktrees.Count -eq 0) {
        $result.Error = 'git worktree list returned no worktrees'
        return $result
    }
    $primaryPath = [string]$worktrees[0].Path
    $result.PrimaryRoot = $primaryPath
    $primaryNormalized = Get-NormalizedLifecyclePath -Path $primaryPath

    $branchResult = Invoke-LifecycleReadOnlyGit -Config $Config -Arguments @(
        '-C', $CheckoutRoot, 'for-each-ref', '--format=%(refname)%09%(objectname)', 'refs/heads'
    )
    $branches = @()
    if ($branchResult.ExitCode -eq 0) {
        foreach ($line in @($branchResult.Lines)) {
            $text = ([string]$line).Trim()
            if (-not $text) { continue }
            $parts = $text -split "`t"
            if ($parts.Count -lt 2) { continue }
            $name = $parts[0] -replace '^refs/heads/', ''
            $branches += [ordered]@{
                Name            = $name
                Ref             = $parts[0]
                Tip             = $parts[1]
                Protected       = (Test-LifecycleBranchProtected -Config $Config -Branch $name)
                CheckedOutPath  = $null
                Integrated      = $false
                IntegrationRefTip = $null
                EvidenceRecorded = $false
            }
        }
    }

    $prefix = [string]$Config['ownership']['integration_ref_prefix']
    $integrationRefs = @()
    $refsResult = Invoke-LifecycleReadOnlyGit -Config $Config -Arguments @(
        '-C', $CheckoutRoot, 'for-each-ref', '--format=%(refname)%09%(objectname)', $prefix
    )
    if ($refsResult.ExitCode -eq 0) {
        foreach ($line in @($refsResult.Lines)) {
            $text = ([string]$line).Trim()
            if (-not $text) { continue }
            $parts = $text -split "`t"
            if ($parts.Count -lt 2) { continue }
            $integrationRefs += [ordered]@{
                Ref = $parts[0]
                Key = $parts[0].Substring([Math]::Min($prefix.Length, $parts[0].Length))
                Tip = $parts[1]
            }
        }
    }

    $integrationRecords = @()
    $evidenceDirectory = Join-Path $primaryPath ([string]$Config['ownership']['integration_evidence_dir'])
    if (Test-Path -LiteralPath $evidenceDirectory -PathType Container) {
        foreach ($file in @(Get-ChildItem -LiteralPath $evidenceDirectory -Filter '*.json' -File -ErrorAction SilentlyContinue)) {
            $relative = ([System.IO.Path]::GetRelativePath($primaryPath, $file.FullName)).Replace('\', '/')
            $record = [ordered]@{
                Path         = $file.FullName
                RelativePath = $relative
                Key          = $file.BaseName
                Branch       = $null
                SourceTip    = $null
                Target       = $null
                TargetAfter  = $null
                ParseOk      = $false
            }
            try {
                $parsed = Get-Content -LiteralPath $file.FullName -Raw -ErrorAction Stop | ConvertFrom-Json -AsHashtable -ErrorAction Stop
                $record.Branch = [string](Get-LifecycleRecordValue -Record $parsed -Name 'branch')
                $record.SourceTip = [string](Get-LifecycleRecordValue -Record $parsed -Name 'source_tip')
                $record.Target = [string](Get-LifecycleRecordValue -Record $parsed -Name 'target')
                $record.TargetAfter = [string](Get-LifecycleRecordValue -Record $parsed -Name 'target_after')
                $record.ParseOk = $true
            }
            catch {
                $record.ParseOk = $false
            }
            $integrationRecords += $record
        }
    }

    $integrationKeyMap = @{}
    foreach ($entry in $integrationRefs) { $integrationKeyMap[[string]$entry.Key] = $entry }
    $recordKeyMap = @{}
    foreach ($entry in $integrationRecords) { $recordKeyMap[[string]$entry.Key] = $entry }

    $targetBranch = [string]$Config['ownership']['integration_target_branch']
    # Resolve the fetched remote default branch from the symbolic ref
    # refs/remotes/origin/HEAD. This is a read only: no fetch and no write.
    $remoteDefaultRef = $null
    $remoteHeadResult = Invoke-LifecycleReadOnlyGit -Config $Config -Arguments @(
        '-C', $CheckoutRoot, 'symbolic-ref', '--quiet', 'refs/remotes/origin/HEAD'
    )
    if ($remoteHeadResult.ExitCode -eq 0) {
        $candidate = ''
        foreach ($line in @($remoteHeadResult.Lines)) {
            $text = ([string]$line).Trim()
            if ($text) { $candidate = $text; break }
        }
        if ($candidate) {
            $remoteDefaultExists = Invoke-LifecycleReadOnlyGit -Config $Config -Arguments @(
                '-C', $CheckoutRoot, 'show-ref', '--verify', '--quiet', $candidate
            )
            if ($remoteDefaultExists.ExitCode -eq 0) { $remoteDefaultRef = $candidate }
        }
    }
    $checkedOut = @{}
    foreach ($worktree in $worktrees) {
        $rawPath = [string]$worktree.Path
        if (-not [System.IO.Path]::IsPathRooted($rawPath)) {
            $rawPath = Join-Path $CheckoutRoot $rawPath
        }
        $worktree.PathNormalized = Get-NormalizedLifecyclePath -Path $rawPath
        $worktree.DirectoryExists = (Test-Path -LiteralPath $rawPath -PathType Container)
        $worktree.Primary = ($worktree.PathNormalized -eq $primaryNormalized)
        $worktree.ProtectedBranch = Test-LifecycleBranchProtected -Config $Config -Branch ([string]$worktree.Branch)
        if ($worktree.Branch) { $checkedOut[[string]$worktree.Branch] = $worktree.PathNormalized }
        if ($worktree.DirectoryExists) {
            $status = Invoke-LifecycleReadOnlyGit -Config $Config -Arguments @('-C', $rawPath, 'status', '--porcelain', '--untracked-files=normal')
            if ($status.ExitCode -eq 0) {
                $worktree.Clean = (@($status.Lines | Where-Object { ([string]$_).Trim() }).Count -eq 0)
            }
            else {
                $worktree.Clean = $null
            }
        }
        if ($worktree.Branch -and $worktree.Head) {
            $key = ([string]$worktree.Branch) -replace '/', '-'
            if ($integrationKeyMap.ContainsKey($key)) {
                $worktree.IntegrationRefTip = [string]$integrationKeyMap[$key].Tip
            }
            if ($recordKeyMap.ContainsKey($key) -and $recordKeyMap[$key].ParseOk) {
                $worktree.EvidenceRecorded = ($recordKeyMap[$key].SourceTip -eq [string]$worktree.Head)
            }
            $integrated = $false
            if ($worktree.IntegrationRefTip -and $worktree.IntegrationRefTip -eq [string]$worktree.Head) {
                $integrated = $true
            }
            if (-not $integrated) {
                $ancestor = Invoke-LifecycleReadOnlyGit -Config $Config -Arguments @(
                    '-C', $CheckoutRoot, 'merge-base', '--is-ancestor', [string]$worktree.Head, "refs/heads/$targetBranch"
                )
                if ($ancestor.ExitCode -eq 0) { $integrated = $true }
            }
            if (-not $integrated -and $remoteDefaultRef) {
                $remoteAncestor = Invoke-LifecycleReadOnlyGit -Config $Config -Arguments @(
                    '-C', $CheckoutRoot, 'merge-base', '--is-ancestor', [string]$worktree.Head, $remoteDefaultRef
                )
                if ($remoteAncestor.ExitCode -eq 0) { $integrated = $true }
            }
            $worktree.Integrated = $integrated
        }
    }
    foreach ($branch in $branches) {
        $branchName = [string]$branch.Name
        if ($checkedOut.ContainsKey($branchName)) {
            $branch.CheckedOutPath = [string]$checkedOut[$branchName]
        }
        $key = $branchName -replace '/', '-'
        if ($integrationKeyMap.ContainsKey($key)) {
            $branch.IntegrationRefTip = [string]$integrationKeyMap[$key].Tip
            if ($branch.IntegrationRefTip -eq [string]$branch.Tip) { $branch.Integrated = $true }
        }
        if ($recordKeyMap.ContainsKey($key) -and $recordKeyMap[$key].ParseOk) {
            $branch.EvidenceRecorded = ($recordKeyMap[$key].SourceTip -eq [string]$branch.Tip)
        }
        if (-not $branch.Integrated) {
            $ancestor = Invoke-LifecycleReadOnlyGit -Config $Config -Arguments @(
                '-C', $CheckoutRoot, 'merge-base', '--is-ancestor', [string]$branch.Tip, "refs/heads/$targetBranch"
            )
            if ($ancestor.ExitCode -eq 0) { $branch.Integrated = $true }
        }
        if (-not $branch.Integrated -and $remoteDefaultRef) {
            $remoteAncestor = Invoke-LifecycleReadOnlyGit -Config $Config -Arguments @(
                '-C', $CheckoutRoot, 'merge-base', '--is-ancestor', [string]$branch.Tip, $remoteDefaultRef
            )
            if ($remoteAncestor.ExitCode -eq 0) { $branch.Integrated = $true }
        }
    }

    $result.Ok = $true
    $result.Worktrees = @($worktrees)
    $result.Branches = @($branches)
    $result.IntegrationRefs = @($integrationRefs)
    $result.IntegrationRecords = @($integrationRecords)
    return $result
}

function Get-WorktrunkNativeFacts {
    param([hashtable]$Config, [Parameter(Mandatory = $true)][string]$CheckoutRoot)
    $command = @($Config['native_tools']['worktrunk'])
    $executable = [string]$command[0]
    $arguments = @($command | Select-Object -Skip 1)
    $result = Invoke-LifecycleProcess -FilePath $executable -Arguments $arguments -WorkingDirectory $CheckoutRoot
    if ($result.ExitCode -ne 0) {
        return [ordered]@{ Available = $false; Error = $result.Output; Records = @() }
    }
    try {
        $parsed = $result.Output | ConvertFrom-Json -AsHashtable -ErrorAction Stop
        if (Test-LifecycleDictionary -Value $parsed) {
            return [ordered]@{ Available = $true; Error = $null; Records = @($parsed) }
        }
        if (Test-LifecycleArrayList -Value $parsed) {
            return [ordered]@{ Available = $true; Error = $null; Records = @($parsed) }
        }
        return [ordered]@{ Available = $false; Error = 'unexpected worktrunk JSON shape'; Records = @() }
    }
    catch {
        return [ordered]@{ Available = $false; Error = $_.Exception.Message; Records = @() }
    }
}

function Test-LifecycleSessionStateActive {
    param([string]$State)
    return ($State -in @('busy', 'suspended'))
}

function ConvertTo-OpencodeSessionRecords {
    param($Rows)
    $records = @()
    foreach ($row in @($Rows)) {
        $id = [string](Get-LifecycleRecordValue -Record $row -Name 'id')
        $directory = [string](Get-LifecycleRecordValue -Record $row -Name 'directory')
        $title = [string](Get-LifecycleRecordValue -Record $row -Name 'title')
        $state = [string](Get-LifecycleRecordValue -Record $row -Name 'state')
        if (-not $state) {
            $timeBusy = Get-LifecycleRecordValue -Record $row -Name 'time_busy'
            $timeIdle = Get-LifecycleRecordValue -Record $row -Name 'time_idle'
            $timeSuspended = Get-LifecycleRecordValue -Record $row -Name 'time_suspended'
            if ($null -ne $timeBusy -and $null -eq $timeIdle) { $state = 'busy' }
            elseif ($null -ne $timeSuspended) { $state = 'suspended' }
            else { $state = 'idle' }
        }
        $state = $state.ToLowerInvariant()
        $directoryNormalized = if ($directory) { Get-NormalizedLifecyclePath -Path $directory } else { '' }
        $records += [ordered]@{
            Id                  = $id
            Directory           = $directory
            DirectoryNormalized = $directoryNormalized
            Title               = $title
            State               = $state
            Active              = (Test-LifecycleSessionStateActive -State $state)
        }
    }
    return @($records)
}

function Get-OpencodeNativeSessions {
    param([hashtable]$Config, [scriptblock]$SessionProvider = $null)
    if ($null -ne $SessionProvider) {
        try {
            $rows = @(& $SessionProvider)
            return [ordered]@{
                Available = $true
                Error     = $null
                Sessions  = @(ConvertTo-OpencodeSessionRecords -Rows $rows)
            }
        }
        catch {
            return [ordered]@{ Available = $false; Error = $_.Exception.Message; Sessions = @() }
        }
    }
    $databasePath = [string]$Config['opencode']['database_path']
    if (-not (Test-Path -LiteralPath $databasePath -PathType Leaf)) {
        return [ordered]@{ Available = $false; Error = "OpenCode session database missing: $databasePath"; Sessions = @() }
    }
    $script = @'
import json, sqlite3, sys, pathlib
db = pathlib.Path(sys.argv[1])
query = sys.argv[2]
try:
    uri = db.resolve().as_uri() + "?mode=ro"
    con = sqlite3.connect(uri, uri=True)
    con.row_factory = sqlite3.Row
    rows = [dict(row) for row in con.execute(query)]
except Exception as exc:
    print(json.dumps({"error": str(exc)}))
    sys.exit(0)
print(json.dumps({"sessions": rows}))
'@
    $result = Invoke-ConfigToolCommand -Config $Config -Tool 'python' -Arguments @(
        '-c', $script, $databasePath, [string]$Config['opencode']['sessions_query']
    )
    if ($result.ExitCode -ne 0) {
        return [ordered]@{ Available = $false; Error = "OpenCode session query failed: $($result.Output)"; Sessions = @() }
    }
    $payload = $null
    $resultLines = @($result.Lines)
    for ($index = $resultLines.Count - 1; $index -ge 0; $index--) {
        $text = ([string]$resultLines[$index]).Trim()
        if (-not $text.StartsWith('{')) { continue }
        try {
            $payload = $text | ConvertFrom-Json -AsHashtable -ErrorAction Stop
            break
        }
        catch { continue }
    }
    if ($null -eq $payload) {
        return [ordered]@{ Available = $false; Error = 'OpenCode session query returned no JSON payload'; Sessions = @() }
    }
    $errorText = Get-LifecycleRecordValue -Record $payload -Name 'error'
    if ($errorText) {
        return [ordered]@{ Available = $false; Error = [string]$errorText; Sessions = @() }
    }
    $rows = Get-LifecycleRecordValue -Record $payload -Name 'sessions'
    return [ordered]@{
        Available = $true
        Error     = $null
        Sessions  = @(ConvertTo-OpencodeSessionRecords -Rows @($rows))
    }
}

function Get-SharedBuildCacheDisposition {
    param([hashtable]$Config)
    return [ordered]@{
        Ownership   = 'shared'
        Manager     = 'native-buildkit-gc'
        Disposition = 'native-gc-managed-retained'
        Retained    = $true
        Removed     = $false
        Builder     = [string]$Config['buildkit']['builder']['name']
        Driver      = [string]$Config['buildkit']['builder']['driver']
        GlobalPrune = $false
        Reason      = 'shared-build-cache-not-environment-owned'
    }
}

function Get-DockerNativeInventory {
    param([hashtable]$Config)
    $docker = [string]$Config['native_tools']['docker']
    $projectLabel = [string]$Config['ownership']['project_label']
    $workingLabel = [string]$Config['ownership']['working_dir_label']
    $serviceLabel = [string]$Config['ownership']['service_label']
    $inventory = [ordered]@{
        Ok         = $false
        Error      = $null
        Containers = @()
        Networks   = @()
        Volumes    = @()
        Images     = @()
        BuildCache = (Get-SharedBuildCacheDisposition -Config $Config)
    }
    $containersResult = Invoke-LifecycleProcess -FilePath $docker -Arguments @('ps', '-a', '--format', '{{json .}}')
    if ($containersResult.ExitCode -ne 0) {
        $inventory.Error = "docker ps failed: $($containersResult.Output)"
        return $inventory
    }
    foreach ($row in @(Get-LifecycleJsonLines -Result $containersResult)) {
        $labels = ConvertTo-LifecycleLabelMap -Text ([string](Get-LifecycleRecordValue -Record $row -Name 'Labels'))
        $state = [string](Get-LifecycleRecordValue -Record $row -Name 'State')
        $project = if ($labels.ContainsKey($projectLabel)) { [string]$labels[$projectLabel] } else { '' }
        $working = if ($labels.ContainsKey($workingLabel)) { [string]$labels[$workingLabel] } else { '' }
        $service = if ($labels.ContainsKey($serviceLabel)) { [string]$labels[$serviceLabel] } else { '' }
        $inventory.Containers += [ordered]@{
            Id               = [string](Get-LifecycleRecordValue -Record $row -Name 'ID')
            Name             = [string](Get-LifecycleRecordValue -Record $row -Name 'Names')
            Image            = [string](Get-LifecycleRecordValue -Record $row -Name 'Image')
            State            = $state
            Running          = ($state -eq 'running')
            Labels           = $labels
            Project          = $project
            Service          = $service
            WorkingDirectory = $working
        }
    }
    $volumesResult = Invoke-LifecycleProcess -FilePath $docker -Arguments @('volume', 'ls', '--format', '{{json .}}')
    if ($volumesResult.ExitCode -ne 0) {
        $inventory.Error = "docker volume ls failed: $($volumesResult.Output)"
        return $inventory
    }
    foreach ($row in @(Get-LifecycleJsonLines -Result $volumesResult)) {
        $labels = ConvertTo-LifecycleLabelMap -Text ([string](Get-LifecycleRecordValue -Record $row -Name 'Labels'))
        $project = if ($labels.ContainsKey($projectLabel)) { [string]$labels[$projectLabel] } else { '' }
        $name = [string](Get-LifecycleRecordValue -Record $row -Name 'Name')
        $disposition = Get-VolumeDisposition -Config $Config -Name $name
        $inventory.Volumes += [ordered]@{
            Name        = $name
            Labels      = $labels
            Project     = $project
            Disposition = $disposition.Disposition
            Reason      = $disposition.Reason
        }
    }
    $networksResult = Invoke-LifecycleProcess -FilePath $docker -Arguments @('network', 'ls', '--format', '{{json .}}')
    if ($networksResult.ExitCode -ne 0) {
        $inventory.Error = "docker network ls failed: $($networksResult.Output)"
        return $inventory
    }
    foreach ($row in @(Get-LifecycleJsonLines -Result $networksResult)) {
        $labels = ConvertTo-LifecycleLabelMap -Text ([string](Get-LifecycleRecordValue -Record $row -Name 'Labels'))
        $project = if ($labels.ContainsKey($projectLabel)) { [string]$labels[$projectLabel] } else { '' }
        $inventory.Networks += [ordered]@{
            Id      = [string](Get-LifecycleRecordValue -Record $row -Name 'ID')
            Name    = [string](Get-LifecycleRecordValue -Record $row -Name 'Name')
            Driver  = [string](Get-LifecycleRecordValue -Record $row -Name 'Driver')
            Labels  = $labels
            Project = $project
        }
    }
    $imagesResult = Invoke-LifecycleProcess -FilePath $docker -Arguments @('image', 'ls', '--format', '{{json .}}')
    if ($imagesResult.ExitCode -ne 0) {
        $inventory.Error = "docker image ls failed: $($imagesResult.Output)"
        return $inventory
    }
    $rowsById = @{}
    $order = @()
    foreach ($row in @(Get-LifecycleJsonLines -Result $imagesResult)) {
        $id = [string](Get-LifecycleRecordValue -Record $row -Name 'ID')
        if (-not $id) { continue }
        if (-not $rowsById.ContainsKey($id)) {
            $rowsById[$id] = @()
            $order += $id
        }
        $repository = [string](Get-LifecycleRecordValue -Record $row -Name 'Repository')
        $tag = [string](Get-LifecycleRecordValue -Record $row -Name 'Tag')
        $ref = $null
        if ($repository -and $repository -ne '<none>') {
            $ref = if ($tag -and $tag -ne '<none>') { "${repository}:$tag" } else { $repository }
        }
        $rowsById[$id] += $ref
    }
    $labelsById = @{}
    $chunkSize = 32
    for ($offset = 0; $offset -lt $order.Count; $offset += $chunkSize) {
        $chunk = @($order[$offset..([Math]::Min($offset + $chunkSize - 1, $order.Count - 1))])
        $inspect = Invoke-LifecycleProcess -FilePath $docker -Arguments (@('image', 'inspect', '--format', '{{.Id}}|{{json .Config}}') + $chunk)
        if ($inspect.ExitCode -ne 0) {
            $inventory.Error = "docker image inspect failed: $($inspect.Output)"
            return $inventory
        }
        foreach ($line in @($inspect.Lines)) {
            $text = ([string]$line).Trim()
            if (-not $text) { continue }
            $separator = $text.IndexOf('|')
            if ($separator -lt 1) { continue }
            $fullId = $text.Substring(0, $separator).Trim()
            $labelsRaw = $text.Substring($separator + 1).Trim()
            $labels = ConvertFrom-LifecycleImageConfigLabels -Text $labelsRaw
            $labelsById[$fullId] = $labels
            $shortFull = $fullId -replace '^sha256:', ''
            foreach ($shortId in @($rowsById.Keys)) {
                if ($shortFull.StartsWith([string]$shortId) -or ([string]$shortId).StartsWith($shortFull.Substring(0, [Math]::Min(12, $shortFull.Length)))) {
                    if (-not $labelsById.ContainsKey($shortId)) { $labelsById[$shortId] = $labels }
                }
            }
        }
    }
    foreach ($shortId in $order) {
        $labels = if ($labelsById.ContainsKey($shortId)) { $labelsById[$shortId] } else {
            $found = $null
            foreach ($key in $labelsById.Keys) {
                if (([string]$key -replace '^sha256:', '').StartsWith([string]$shortId)) { $found = $labelsById[$key]; break }
            }
            if ($null -ne $found) { $found } else { @{} }
        }
        $project = if ($labels.ContainsKey($projectLabel)) { [string]$labels[$projectLabel] } else { '' }
        $service = if ($labels.ContainsKey($serviceLabel)) { [string]$labels[$serviceLabel] } else { '' }
        $refs = @($rowsById[$shortId] | Where-Object { $_ } | Sort-Object -Unique)
        $class = if ($refs.Count -gt 0) { Get-ImageClassForRef -Config $Config -Ref ([string]$refs[0]) } else { [ordered]@{ Name = 'unclassified'; Disposition = 'ephemeral'; Pattern = $null } }
        $inventory.Images += [ordered]@{
            Id        = [string]$shortId
            Refs      = @($refs)
            Labels    = $labels
            Project   = $project
            Service   = $service
            Class     = $class.Name
            Disposition = $class.Disposition
        }
    }
    $inventory.Ok = $true
    return $inventory
}

function New-EmptyEnvironmentSurfaces {
    return [ordered]@{
        branch             = [ordered]@{ Branches = @(); IntegrationRefs = @() }
        worktree           = [ordered]@{
            Registered       = $false
            Exists           = $false
            Path             = $null
            Branch           = $null
            Head             = $null
            Detached         = $false
            Clean            = $null
            Integrated       = $false
            ProtectedBranch  = $false
            Primary          = $false
        }
        agent_sessions     = [ordered]@{ Available = $false; Count = 0; ActiveCount = 0; Sessions = @() }
        docker_resources   = [ordered]@{
            Available = $false
            Projects  = @()
            Containers = @()
            Networks  = @()
            Volumes   = @()
            Images    = @()
            BuildCache = [ordered]@{}
        }
        temporary_artifacts = [ordered]@{
            Roots            = @()
            Entries          = @()
            Ephemeral        = @()
            ProtectedCount   = 0
            CandidateCount   = 0
            CompletionEvidence = @()
        }
    }
}

function Add-LifecycleEnvironmentRecord {
    param(
        [hashtable]$Map,
        [string]$Key,
        [string]$Kind,
        [string]$Path,
        [string]$Name
    )
    if (-not $Map.ContainsKey($Key)) {
        $Map[$Key] = [ordered]@{
            Key            = $Key
            Owner          = [ordered]@{ Kind = $Kind; Path = $Path; Name = $Name }
            Surfaces       = New-EmptyEnvironmentSurfaces
            Classification = 'RETAIN_FOR_PHASE_2'
            OrphanCandidate = $false
            Confirmed      = $false
            Ambiguous      = $true
            Reasons        = @()
        }
    }
    else {
        $environment = $Map[$Key]
        if ($Kind -and (-not $environment.Owner.Kind -or $environment.Owner.Kind -eq 'unknown')) { $environment.Owner.Kind = $Kind }
        if ($Path -and -not $environment.Owner.Path) { $environment.Owner.Path = $Path }
        if ($Name -and -not $environment.Owner.Name) { $environment.Owner.Name = $Name }
    }
    return $Map[$Key]
}

function Get-TemporaryArtifactInventory {
    param([hashtable]$Config, [string]$RootPath, [bool]$SessionActive)
    $protectedPatterns = @($Config['temporary_artifacts']['protected_patterns'])
    $entries = @()
    $protectedCount = 0
    $candidateCount = 0
    foreach ($root in @($Config['temporary_artifacts']['roots'])) {
        $rootFull = Join-Path $RootPath ([string]$root)
        if (-not (Test-Path -LiteralPath $rootFull -PathType Container)) { continue }
        foreach ($item in @(Get-ChildItem -LiteralPath $rootFull -Force -ErrorAction SilentlyContinue)) {
            $relative = ([System.IO.Path]::GetRelativePath($RootPath, $item.FullName)).Replace('\', '/')
            $isProtected = (Test-LifecyclePathMatchesPatterns -RelativePath $relative -Patterns $protectedPatterns)
            $reason = if ($isProtected) { 'protected-pattern' } elseif ($SessionActive) { 'active-session' } else { $null }
            $protected = $isProtected -or $SessionActive
            if ($protected) { $protectedCount++ } else { $candidateCount++ }
            $entries += [ordered]@{
                Path      = $relative
                FullPath  = $item.FullName
                Kind      = if ($item.PSIsContainer) { 'directory' } else { 'file' }
                SizeBytes = if ($item.PSIsContainer) { $null } else { [long]$item.Length }
                Protected = $protected
                Reason    = $reason
            }
        }
    }
    $ephemeral = @()
    foreach ($entry in @($Config['temporary_artifacts']['ephemeral_paths'])) {
        $path = Join-Path $RootPath ([string]$entry['path'])
        $exists = Test-Path -LiteralPath $path
        $kind = if ($exists) { if ((Get-Item -LiteralPath $path -ErrorAction SilentlyContinue).PSIsContainer) { 'directory' } else { 'file' } } else { 'absent' }
        $protected = ([string]$entry['disposition'] -eq 'protected') -or $SessionActive
        $ephemeral += [ordered]@{
            Path        = [string]$entry['path']
            Exists      = $exists
            Kind        = $kind
            Disposition = [string]$entry['disposition']
            Protected   = $protected
            Reason      = if ([string]$entry['disposition'] -eq 'protected') { 'declared-protected' } elseif ($SessionActive) { 'active-session' } else { $null }
        }
    }
    return [ordered]@{
        Roots          = @($Config['temporary_artifacts']['roots'])
        Entries        = @($entries)
        Ephemeral      = @($ephemeral)
        ProtectedCount = $protectedCount
        CandidateCount = $candidateCount
    }
}

function Set-LifecycleEnvironmentClassification {
    param(
        $Environment,
        [hashtable]$Config,
        [string]$NormalizedCheckout,
        [string]$NormalizedPrimary
    )
    $reasons = @()
    $environment = $Environment
    $worktree = $environment.Surfaces.worktree
    $primary = [bool]$worktree.Primary -or ($environment.Key -eq $NormalizedPrimary)
    if ($primary) { $reasons += 'primary-environment' }
    if ($environment.Key -eq $NormalizedCheckout) { $reasons += 'current-checkout' }
    if ($worktree.ProtectedBranch) { $reasons += 'protected-branch' }
    $activeSessions = @($environment.Surfaces.agent_sessions.Sessions | Where-Object { $_.Active })
    if ($activeSessions.Count -gt 0) { $reasons += 'active-session' }
    $runningContainers = @($environment.Surfaces.docker_resources.Containers | Where-Object { $_.Running })
    if ($runningContainers.Count -gt 0) { $reasons += 'running-container' }
    if ($worktree.Registered -and $worktree.Clean -eq $false) { $reasons += 'dirty-worktree' }
    if ($environment.Owner.Kind -eq 'branch') {
        $branch = @($environment.Surfaces.branch.Branches)[0]
        if ($branch -and $branch.Protected) { $reasons += 'protected-branch' }
    }
    if ($reasons.Count -gt 0) {
        $environment.Classification = 'KEEP_ACTIVE'
        $environment.OrphanCandidate = $false
        $environment.Confirmed = $false
        $environment.Ambiguous = $false
        $environment.Reasons = @($reasons)
        return
    }
    $candidate = $false
    if ($environment.Owner.Kind -eq 'worktree' -or $worktree.Registered) {
        if ($worktree.Registered -and $worktree.Exists -and $worktree.Clean -eq $true -and
            $worktree.Branch -and (-not $worktree.ProtectedBranch) -and $worktree.Integrated) {
            $candidate = $true
        }
    }
    elseif ($environment.Owner.Kind -eq 'branch') {
        $branch = @($environment.Surfaces.branch.Branches)[0]
        if ($branch -and (-not $branch.Protected) -and $branch.Integrated) { $candidate = $true }
    }
    elseif ($environment.Owner.Kind -eq 'docker-project') {
        $containers = @($environment.Surfaces.docker_resources.Containers)
        if ($containers.Count -eq 0) { $candidate = $true }
    }
    if ($candidate) {
        $environment.Classification = 'CANDIDATE_REVIEW'
        $environment.OrphanCandidate = $true
        $environment.Confirmed = $false
        $environment.Ambiguous = $false
        $environment.Reasons = @('clean-integrated-inactive-candidate')
    }
    else {
        $environment.Classification = 'RETAIN_FOR_PHASE_2'
        $environment.OrphanCandidate = $false
        $environment.Confirmed = $false
        $environment.Ambiguous = $true
        $environment.Reasons = @('ambiguous-or-unconfirmed')
    }
}

function Get-WorkingEnvironmentAudit {
    param(
        [hashtable]$Config,
        [Parameter(Mandatory = $true)][string]$CheckoutRoot,
        [scriptblock]$SessionProvider = $null
    )
    $normalizedCheckout = Get-NormalizedLifecyclePath -Path $CheckoutRoot
    $git = Get-GitNativeInventory -Config $Config -CheckoutRoot $CheckoutRoot
    $sessionsInfo = Get-OpencodeNativeSessions -Config $Config -SessionProvider $SessionProvider
    $docker = Get-DockerNativeInventory -Config $Config
    $worktrunk = Get-WorktrunkNativeFacts -Config $Config -CheckoutRoot $CheckoutRoot
    if (-not $git.Ok) {
        throw "refusal: git-probe-failed: $($git.Error)"
    }
    $primaryRoot = [string]$git.PrimaryRoot
    $normalizedPrimary = Get-NormalizedLifecyclePath -Path $primaryRoot
    $map = @{}

    foreach ($worktree in @($git.Worktrees)) {
        $rawPath = if ([System.IO.Path]::IsPathRooted([string]$worktree.Path)) { [string]$worktree.Path } else { Join-Path $CheckoutRoot ([string]$worktree.Path) }
        $key = [string]$worktree.PathNormalized
        $env = Add-LifecycleEnvironmentRecord -Map $map -Key $key -Kind 'worktree' -Path $rawPath -Name (Split-Path -Leaf $rawPath)
        $env.Surfaces.worktree = [ordered]@{
            Registered       = $true
            Exists           = [bool]$worktree.DirectoryExists
            Path             = $worktree.PathNormalized
            Branch           = $worktree.Branch
            Head             = $worktree.Head
            Detached         = [bool]$worktree.Detached
            Clean            = $worktree.Clean
            Integrated       = [bool]$worktree.Integrated
            ProtectedBranch  = [bool]$worktree.ProtectedBranch
            Primary          = [bool]$worktree.Primary
        }
        if ($worktree.Branch) {
            $branchRecord = @($git.Branches | Where-Object { $_.Name -eq $worktree.Branch }) | Select-Object -First 1
            if ($null -eq $branchRecord) {
                $branchRecord = [ordered]@{
                    Name = $worktree.Branch; Ref = "refs/heads/$($worktree.Branch)"; Tip = $worktree.Head
                    Protected = [bool]$worktree.ProtectedBranch; CheckedOutPath = $key
                    Integrated = [bool]$worktree.Integrated; IntegrationRefTip = $worktree.IntegrationRefTip
                    EvidenceRecorded = [bool]$worktree.EvidenceRecorded
                }
            }
            $env.Surfaces.branch.Branches = @($branchRecord)
            $matchingRefs = @($git.IntegrationRefs | Where-Object { $_.Key -eq (([string]$worktree.Branch) -replace '/', '-') })
            $env.Surfaces.branch.IntegrationRefs = @($matchingRefs)
        }
    }

    # OpenCode sessions grouped by their native directory.
    if ($sessionsInfo.Available) {
        foreach ($session in @($sessionsInfo.Sessions)) {
            $directory = [string]$session.Directory
            $key = if ($directory) { [string]$session.DirectoryNormalized } else { 'session:unknown' }
            if (-not $map.ContainsKey($key)) {
                $rawDirectory = if ($directory) { [System.IO.Path]::GetFullPath($directory) } else { $null }
                $env = Add-LifecycleEnvironmentRecord -Map $map -Key $key -Kind 'session-owner' -Path $rawDirectory -Name ($(if ($rawDirectory) { Split-Path -Leaf $rawDirectory } else { 'unknown' }))
                if ($rawDirectory) {
                    $env.Surfaces.worktree.Exists = Test-Path -LiteralPath $rawDirectory -PathType Container
                }
            }
            else {
                $env = $map[$key]
            }
            if (-not $env.Surfaces.agent_sessions.Available) {
                $env.Surfaces.agent_sessions.Available = $true
            }
            $env.Surfaces.agent_sessions.Sessions += $session
        }
    }
    foreach ($key in @($map.Keys)) {
        $env = $map[$key]
        $sessions = @($env.Surfaces.agent_sessions.Sessions)
        $env.Surfaces.agent_sessions.Available = [bool]$sessionsInfo.Available
        $env.Surfaces.agent_sessions.Count = $sessions.Count
        $env.Surfaces.agent_sessions.ActiveCount = @($sessions | Where-Object { $_.Active }).Count
    }

    # Docker resources: map working_dir labels first, then declarative templates.
    $projectOwner = @{}
    foreach ($container in @($docker.Containers)) {
        $working = [string]$container.WorkingDirectory
        if (-not $working) { continue }
        try {
            $normalized = Get-NormalizedLifecyclePath -Path $working
        }
        catch { continue }
        if ($map.ContainsKey($normalized) -and [string]$container.Project) {
            $projectOwner[[string]$container.Project] = $normalized
        }
    }
    $candidateKindByProject = @{}
    foreach ($key in @($map.Keys)) {
        $env = $map[$key]
        if (-not $env.Owner.Path) { continue }
        $isPrimary = [bool]$env.Surfaces.worktree.Primary
        foreach ($candidate in @(Get-CandidateComposeProjects -Config $Config -Path ([string]$env.Owner.Path) -IsPrimary $isPrimary)) {
            $candidateKindByProject[[string]$candidate.Name] = [string]$candidate.Kind
            if (-not $projectOwner.ContainsKey([string]$candidate.Name)) {
                $projectOwner[[string]$candidate.Name] = $key
            }
        }
    }
    $nextDockerEnvironment = {
        param([string]$ProjectName)
        if ([string]::IsNullOrWhiteSpace($ProjectName)) {
            return Add-LifecycleEnvironmentRecord -Map $map -Key 'docker-unowned' -Kind 'docker-unowned' -Path $null -Name 'unowned'
        }
        $key = "docker-project:$ProjectName"
        return Add-LifecycleEnvironmentRecord -Map $map -Key $key -Kind 'docker-project' -Path $null -Name $ProjectName
    }
    $attachProject = {
        param($Environment, [string]$ProjectName)
        if ($ProjectName) {
            $existing = @($Environment.Surfaces.docker_resources.Projects | Where-Object { $_.Name -eq $ProjectName })
            if ($existing.Count -eq 0) {
                $kind = if ($candidateKindByProject.ContainsKey($ProjectName)) { $candidateKindByProject[$ProjectName] } else { $null }
                $Environment.Surfaces.docker_resources.Projects += [ordered]@{ Name = $ProjectName; Kind = $kind }
            }
        }
    }
    if ($docker.Ok) {
        foreach ($container in @($docker.Containers)) {
            $projectName = [string]$container.Project
            if ($projectName -and $projectOwner.ContainsKey($projectName)) {
                $env = $map[[string]$projectOwner[$projectName]]
            }
            else {
                $env = & $nextDockerEnvironment $projectName
            }
            $attachProject.Invoke($env, $projectName)
            $env.Surfaces.docker_resources.Available = $true
            $env.Surfaces.docker_resources.Containers += $container
        }
        foreach ($network in @($docker.Networks)) {
            $projectName = [string]$network.Project
            if ($projectName -and $projectOwner.ContainsKey($projectName)) { $env = $map[[string]$projectOwner[$projectName]] }
            else { $env = & $nextDockerEnvironment $projectName }
            $attachProject.Invoke($env, $projectName)
            $env.Surfaces.docker_resources.Available = $true
            $env.Surfaces.docker_resources.Networks += $network
        }
        foreach ($volume in @($docker.Volumes)) {
            $projectName = [string]$volume.Project
            if ($projectName -and $projectOwner.ContainsKey($projectName)) { $env = $map[[string]$projectOwner[$projectName]] }
            else { $env = & $nextDockerEnvironment $projectName }
            $attachProject.Invoke($env, $projectName)
            $env.Surfaces.docker_resources.Available = $true
            $env.Surfaces.docker_resources.Volumes += $volume
        }
        foreach ($image in @($docker.Images)) {
            $projectName = [string]$image.Project
            if ($projectName -and $projectOwner.ContainsKey($projectName)) { $env = $map[[string]$projectOwner[$projectName]] }
            else { $env = & $nextDockerEnvironment $projectName }
            $attachProject.Invoke($env, $projectName)
            $env.Surfaces.docker_resources.Available = $true
            $env.Surfaces.docker_resources.Images += $image
        }
        foreach ($key in @($map.Keys)) {
            $map[$key].Surfaces.docker_resources.BuildCache = $docker.BuildCache
        }
    }
    else {
        foreach ($key in @($map.Keys)) {
            $map[$key].Surfaces.docker_resources.Available = $false
        }
    }

    # Local branches that are not checked out in any registered worktree.
    $checkedOutNames = @{}
    foreach ($worktree in @($git.Worktrees)) {
        if ($worktree.Branch) { $checkedOutNames[[string]$worktree.Branch] = $true }
    }
    foreach ($branch in @($git.Branches)) {
        if ($checkedOutNames.ContainsKey([string]$branch.Name)) { continue }
        $key = "branch:$($branch.Name)"
        $env = Add-LifecycleEnvironmentRecord -Map $map -Key $key -Kind 'branch' -Path $null -Name ([string]$branch.Name)
        $env.Surfaces.branch.Branches = @($branch)
        $env.Surfaces.branch.IntegrationRefs = @($git.IntegrationRefs | Where-Object { $_.Key -eq (([string]$branch.Name) -replace '/', '-') })
    }

    # Temporary artifacts and declared ephemeral paths for every existing directory.
    foreach ($key in @($map.Keys)) {
        $env = $map[$key]
        if (-not $env.Owner.Path) { continue }
        $pathString = [string]$env.Owner.Path
        if (-not (Test-Path -LiteralPath $pathString -PathType Container)) { continue }
        $sessionActive = ([int]$env.Surfaces.agent_sessions.ActiveCount -gt 0)
        $env.Surfaces.temporary_artifacts = Get-TemporaryArtifactInventory -Config $Config -RootPath $pathString -SessionActive $sessionActive
    }

    foreach ($key in @($map.Keys)) {
        Set-LifecycleEnvironmentClassification -Environment $map[$key] -Config $Config -NormalizedCheckout $normalizedCheckout -NormalizedPrimary $normalizedPrimary
    }

    $environments = @()
    foreach ($key in @($map.Keys | Sort-Object)) { $environments += $map[$key] }
    $summary = [ordered]@{
        Environments = $environments.Count
        KeepActive   = @($environments | Where-Object { $_.Classification -eq 'KEEP_ACTIVE' }).Count
        Candidates   = @($environments | Where-Object { $_.Classification -eq 'CANDIDATE_REVIEW' }).Count
        Retained     = @($environments | Where-Object { $_.Classification -eq 'RETAIN_FOR_PHASE_2' }).Count
        Confirmed    = 0
    }
    return [ordered]@{
        SchemaVersion       = 1
        ReadOnly            = $true
        CheckoutRoot        = $normalizedCheckout
        PrimaryRoot         = $normalizedPrimary
        Surfaces            = @('branch', 'worktree', 'agent_sessions', 'docker_resources', 'temporary_artifacts')
        Environments        = @($environments)
        Summary             = $summary
        CompletionEvidence  = [ordered]@{
            IntegrationRefs     = @($git.IntegrationRefs)
            IntegrationRecords  = @($git.IntegrationRecords)
            RefPrefix           = [string]$Config['ownership']['integration_ref_prefix']
            EvidenceDirectory   = [string]$Config['ownership']['integration_evidence_dir']
        }
        NativeFacts         = [ordered]@{
            WorktrunkAvailable = [bool]$worktrunk.Available
            WorktrunkError     = $worktrunk.Error
            WorktrunkRecords   = @($worktrunk.Records)
            SessionsAvailable  = [bool]$sessionsInfo.Available
            SessionsError      = $sessionsInfo.Error
            DockerAvailable    = [bool]$docker.Ok
            DockerError        = $docker.Error
            GitError           = $git.Error
        }
    }
}

function Remove-DeclaredTemporaryArtifacts {
    param(
        [hashtable]$Config,
        [Parameter(Mandatory = $true)][string]$RootPath,
        [bool]$SessionActive
    )
    $removed = @()
    $failed = @()
    if ($SessionActive) {
        return [ordered]@{ Removed = @(); Failed = @(); Skipped = 'active-session' }
    }
    $protectedPatterns = @($Config['temporary_artifacts']['protected_patterns'])
    foreach ($root in @($Config['temporary_artifacts']['roots'])) {
        $rootFull = Join-Path $RootPath ([string]$root)
        if (-not (Test-Path -LiteralPath $rootFull -PathType Container)) { continue }
        foreach ($child in @(Get-ChildItem -LiteralPath $rootFull -Force -ErrorAction SilentlyContinue)) {
            $relative = ([System.IO.Path]::GetRelativePath($RootPath, $child.FullName)).Replace('\', '/')
            if (Test-LifecyclePathMatchesPatterns -RelativePath $relative -Patterns $protectedPatterns) { continue }
            try {
                Remove-Item -LiteralPath $child.FullName -Recurse -Force -ErrorAction Stop
                $removed += $relative
            }
            catch {
                $failed += [ordered]@{ Path = $relative; Reason = $_.Exception.Message }
            }
        }
        $remaining = @(Get-ChildItem -LiteralPath $rootFull -Force -ErrorAction SilentlyContinue)
        if ($remaining.Count -eq 0) {
            Remove-Item -LiteralPath $rootFull -Force -ErrorAction SilentlyContinue
        }
    }
    foreach ($entry in @($Config['temporary_artifacts']['ephemeral_paths'])) {
        if ([string]$entry['disposition'] -eq 'protected') { continue }
        $target = Join-Path $RootPath ([string]$entry['path'])
        if (-not (Test-Path -LiteralPath $target)) { continue }
        try {
            Remove-Item -LiteralPath $target -Recurse -Force -ErrorAction Stop
            $removed += [string]$entry['path']
        }
        catch {
            $failed += [ordered]@{ Path = [string]$entry['path']; Reason = $_.Exception.Message }
        }
    }
    return [ordered]@{ Removed = @($removed); Failed = @($failed); Skipped = $null }
}

function Invoke-BatchProjectDockerCleanup {
    param(
        [hashtable]$Config,
        [string]$Project,
        [string]$ProjectKind,
        [string]$EnvironmentPath,
        [ValidateSet('primary', 'isolated')][string]$VolumeScope = 'primary'
    )
    $mutations = @()
    $notes = @()
    $inventoryBefore = Get-DockerNativeInventory -Config $Config
    if (-not $inventoryBefore.Ok) {
        return [ordered]@{ Mutations = @(); Notes = @($inventoryBefore.Error); ProbeOk = $false }
    }
    $hasResources = $false
    foreach ($collection in @($inventoryBefore.Containers, $inventoryBefore.Networks, $inventoryBefore.Volumes, $inventoryBefore.Images)) {
        if (@($collection | Where-Object { $_.Project -eq $Project }).Count -gt 0) { $hasResources = $true; break }
    }
    if (-not $hasResources) {
        return [ordered]@{ Mutations = @(); Notes = @(); ProbeOk = $true }
    }
    if ($ProjectKind -and $EnvironmentPath -and (Test-Path -LiteralPath $EnvironmentPath -PathType Container)) {
        $files = @()
        $composeFilesExist = $true
        foreach ($relative in @($Config['compose']['files'][$ProjectKind] | Where-Object { $_ })) {
            $candidate = Join-Path $EnvironmentPath ([string]$relative)
            if (Test-Path -LiteralPath $candidate -PathType Leaf) { $files += $candidate }
            else { $composeFilesExist = $false; break }
        }
        $envFileRelative = [string]$Config['compose']['env_file']
        $envFile = Join-Path $EnvironmentPath $envFileRelative
        if ($composeFilesExist -and $files.Count -gt 0 -and (Test-Path -LiteralPath $envFile -PathType Leaf)) {
            $composeArguments = @('-p', $Project, '--env-file', $envFile)
            foreach ($file in $files) { $composeArguments += @('-f', $file) }
            $plan = Get-ScopedCleanupPlan -Config $Config -ProjectKind $ProjectKind -RemoveImages
            $composeArguments += @($plan.ProfileArguments)
            $down = Invoke-LifecycleComposeCommand -Config $Config -ComposeArguments $composeArguments -Arguments (@('down') + @($plan.DownArguments))
            $mutations += "compose down --rmi local project=$Project"
            if ($down.ExitCode -ne 0) {
                $notes += "compose teardown returned exit $($down.ExitCode); label-scoped Docker cleanup continues"
            }
        }
    }
    $inventory = Get-DockerNativeInventory -Config $Config
    if (-not $inventory.Ok) {
        return [ordered]@{ Mutations = @($mutations); Notes = @($notes + $inventory.Error); ProbeOk = $false }
    }
    foreach ($container in @($inventory.Containers | Where-Object { $_.Project -eq $Project })) {
        if ($container.Running) { continue }
        $result = Invoke-ConfigToolCommand -Config $Config -Tool 'docker' -Arguments @('container', 'rm', [string]$container.Id)
        $mutations += "docker container rm $($container.Id)"
        if ($result.ExitCode -ne 0) { $notes += "container $($container.Id) removal returned exit $($result.ExitCode)" }
    }
    foreach ($network in @($inventory.Networks | Where-Object { $_.Project -eq $Project })) {
        $identifier = if ($network.Id) { [string]$network.Id } else { [string]$network.Name }
        $result = Invoke-ConfigToolCommand -Config $Config -Tool 'docker' -Arguments @('network', 'rm', $identifier)
        $mutations += "docker network rm $identifier"
        if ($result.ExitCode -ne 0) { $notes += "network $($network.Name) removal returned exit $($result.ExitCode)" }
    }
    foreach ($image in @($inventory.Images | Where-Object { $_.Project -eq $Project })) {
        foreach ($ref in @($image.Refs)) {
            if (-not $ref) { continue }
            if (Test-ImageProtected -Config $Config -Ref ([string]$ref)) { continue }
            $result = Invoke-ConfigToolCommand -Config $Config -Tool 'docker' -Arguments @('image', 'rm', [string]$ref)
            $mutations += "docker image rm $ref"
            if ($result.ExitCode -ne 0) { $notes += "image $ref removal returned exit $($result.ExitCode)" }
        }
    }
    $projectLabel = [string]$Config['ownership']['project_label']
    foreach ($volume in @($inventory.Volumes | Where-Object { $_.Project -eq $Project })) {
        $name = [string]$volume.Name
        $disposition = Get-VolumeDisposition -Config $Config -Name $name -Scope $VolumeScope
        if ($disposition.Disposition -ne 'disposable') { continue }
        $ownership = Get-ProjectVolumeOwnership -Config $Config -Name $name
        if (-not $ownership.Ok -or [string]$ownership.Owner -ne $Project) {
            $notes += "volume $name ownership could not be verified; preserved"
            continue
        }
        $result = Invoke-ConfigToolCommand -Config $Config -Tool 'docker' -Arguments @('volume', 'rm', $name)
        $mutations += "docker volume rm $name"
        if ($result.ExitCode -ne 0) { $notes += "volume $name removal returned exit $($result.ExitCode)" }
    }
    return [ordered]@{ Mutations = @($mutations); Notes = @($notes); ProbeOk = $true }
}

function Test-WorkingEnvironmentRemoved {
    param(
        [hashtable]$Config,
        [Parameter(Mandatory = $true)][string]$CheckoutRoot,
        [Parameter(Mandatory = $true)][string]$Key,
        $Environment = $null,
        [scriptblock]$SessionProvider = $null
    )
    $residuals = @()
    $keyLower = ([string]$Key).ToLowerInvariant()
    $specialDockerProject = $keyLower.StartsWith('docker-project:')
    $specialBranch = $keyLower.StartsWith('branch:')
    $specialSession = $keyLower.StartsWith('session:')
    $path = $null
    if ($Environment -and $Environment.Owner -and $Environment.Owner.Path) {
        $path = [string]$Environment.Owner.Path
    }
    elseif (-not ($specialDockerProject -or $specialBranch -or $specialSession) -and $keyLower -ne 'docker-unowned') {
        $path = ConvertTo-LifecyclePathString -Key $Key
    }
    $git = Get-GitNativeInventory -Config $Config -CheckoutRoot $CheckoutRoot
    if (-not $git.Ok) {
        $residuals += [ordered]@{ Surface = 'worktree'; Item = $Key; Reason = "git probe failed: $($git.Error)" }
    }

    $branchToVerify = $null
    $registeredWorktreeToVerify = $false
    if ($Environment) {
        if ($Environment.Owner.Kind -eq 'worktree') {
            $registeredWorktreeToVerify = [bool]$Environment.Surfaces.worktree.Registered -and (-not [bool]$Environment.Surfaces.worktree.Primary)
            if ($registeredWorktreeToVerify) { $branchToVerify = [string]$Environment.Surfaces.worktree.Branch }
        }
        elseif ($Environment.Owner.Kind -eq 'branch') {
            $specialBranch = $true
        }
    }
    if ($path -and -not $Environment) { $registeredWorktreeToVerify = $true }
    if ($specialBranch) {
        if ($Environment -and $Environment.Owner.Name) { $branchToVerify = [string]$Environment.Owner.Name }
        elseif (-not $Environment) { $branchToVerify = $Key.Substring('branch:'.Length) }
        $registeredWorktreeToVerify = $false
    }

    if ($branchToVerify -and -not (Test-LifecycleBranchProtected -Config $Config -Branch $branchToVerify)) {
        $branchPresent = @($git.Branches | Where-Object { [string]$_.Name -eq $branchToVerify }).Count -gt 0
        if ($branchPresent) {
            $residuals += [ordered]@{ Surface = 'branch'; Item = $branchToVerify; Reason = 'branch still exists' }
        }
    }

    if ($registeredWorktreeToVerify -and $path) {
        $normalizedPath = Get-NormalizedLifecyclePath -Path $path
        $registered = @($git.Worktrees | Where-Object { [string]$_.PathNormalized -eq $normalizedPath }).Count -gt 0
        if ($registered) {
            $residuals += [ordered]@{ Surface = 'worktree'; Item = $normalizedPath; Reason = 'worktree registration still exists' }
        }
        $pathString = ConvertTo-LifecyclePathString -Key $normalizedPath
        if (Test-Path -LiteralPath $pathString -PathType Container) {
            $residuals += [ordered]@{ Surface = 'worktree_directory'; Item = $normalizedPath; Reason = 'worktree directory still exists' }
            $tempInventory = Get-TemporaryArtifactInventory -Config $Config -RootPath $pathString -SessionActive $false
            if (@($tempInventory.Entries).Count -gt 0 -or @($tempInventory.Ephemeral | Where-Object { $_.Exists }).Count -gt 0) {
                $residuals += [ordered]@{ Surface = 'temporary_artifacts'; Item = $normalizedPath; Reason = 'declared temporary artifacts remain' }
            }
        }
    }

    $sessionsInfo = Get-OpencodeNativeSessions -Config $Config -SessionProvider $SessionProvider
    $directoryKey = if ($path) { Get-NormalizedLifecyclePath -Path $path } else { $keyLower }
    if ($sessionsInfo.Available) {
        foreach ($remaining in @($sessionsInfo.Sessions | Where-Object { ([string]$_.DirectoryNormalized) -eq $directoryKey })) {
            $residuals += [ordered]@{ Surface = 'agent_session'; Item = [string]$remaining.Id; Reason = 'session still owned by environment directory' }
        }
    }
    else {
        $residuals += [ordered]@{ Surface = 'agent_session'; Item = $Key; Reason = "session store unavailable: $($sessionsInfo.Error)" }
    }

    $projects = @()
    if ($Environment) {
        foreach ($project in @($Environment.Surfaces.docker_resources.Projects)) {
            if ($project.Name) { $projects += [string]$project.Name }
        }
        if ($Environment.Owner.Kind -eq 'docker-project' -and $Environment.Owner.Name) {
            $projects += [string]$Environment.Owner.Name
        }
    }
    if ($specialDockerProject -and -not $Environment) {
        $projects += $Key.Substring('docker-project:'.Length)
    }
    $volumeScope = Get-EnvironmentVolumeScope -Environment $Environment
    if ($path) {
        $isPrimary = $false
        if ($Environment -and $Environment.Surfaces.worktree) { $isPrimary = [bool]$Environment.Surfaces.worktree.Primary }
        foreach ($candidate in @(Get-CandidateComposeProjects -Config $Config -Path $path -IsPrimary $isPrimary)) {
            $projects += [string]$candidate.Name
        }
    }
    $projects = @($projects | Where-Object { $_ } | Sort-Object -Unique)
    if ($projects.Count -gt 0) {
        $docker = Get-DockerNativeInventory -Config $Config
        if (-not $docker.Ok) {
            $residuals += [ordered]@{ Surface = 'docker_resources'; Item = ($projects -join ', '); Reason = "docker probe failed: $($docker.Error)" }
        }
        else {
            foreach ($projectName in @($projects)) {
                $containers = @($docker.Containers | Where-Object { [string]$_.Project -eq $projectName })
                foreach ($container in $containers) {
                    $residuals += [ordered]@{ Surface = 'docker.container'; Item = [string]$container.Id; Reason = "container for project '$projectName' remains" }
                }
                $networks = @($docker.Networks | Where-Object { [string]$_.Project -eq $projectName })
                foreach ($network in $networks) {
                    $residuals += [ordered]@{ Surface = 'docker.network'; Item = [string]$network.Name; Reason = "network for project '$projectName' remains" }
                }
                $images = @($docker.Images | Where-Object { [string]$_.Project -eq $projectName })
                foreach ($image in $images) {
                    $label = if (@($image.Refs).Count -gt 0) { [string]@($image.Refs)[0] } else { [string]$image.Id }
                    $residuals += [ordered]@{ Surface = 'docker.image'; Item = $label; Reason = "image for project '$projectName' remains" }
                }
                $volumes = @($docker.Volumes | Where-Object { [string]$_.Project -eq $projectName })
                foreach ($volume in $volumes) {
                    $disposition = Get-VolumeDisposition -Config $Config -Name ([string]$volume.Name) -Scope $volumeScope
                    $reason = if ($disposition.Disposition -eq 'protected') { "protected volume preserved: $($disposition.Reason)" } else { 'volume remains' }
                    $residuals += [ordered]@{ Surface = 'docker.volume'; Item = [string]$volume.Name; Reason = $reason }
                }
            }
        }
    }

    $complete = ($residuals.Count -eq 0)
    return [ordered]@{
        Key        = $Key
        Complete   = $complete
        Residuals  = @($residuals)
        BuildCache = (Get-SharedBuildCacheDisposition -Config $Config)
        ExitCode   = $(if ($complete) { 0 } else { 1 })
    }
}

function Invoke-WorkingEnvironmentBatchCleanup {
    param(
        [hashtable]$Config,
        [Parameter(Mandatory = $true)][string]$CheckoutRoot,
        [string[]]$EnvironmentKeys = @(),
        [switch]$Confirmed,
        [switch]$PreflightOnly,
        [scriptblock]$SessionProvider = $null
    )
    $sharedBuildCache = Get-SharedBuildCacheDisposition -Config $Config
    if ($EnvironmentKeys.Count -eq 0) {
        return [ordered]@{
            Ok = $false; Complete = $false; Confirmed = [bool]$Confirmed; PreflightOnly = [bool]$PreflightOnly
            Refusal = 'refusal: environment-selection-required: pass --environment <key>'
            Results = @(); Mutations = @(); Residuals = @(); ExitCode = 2
            BuildCache = $sharedBuildCache
        }
    }
    if (-not $PreflightOnly -and -not $Confirmed) {
        return [ordered]@{
            Ok = $false; Complete = $false; Confirmed = $false; PreflightOnly = $false
            Refusal = 'refusal: confirmation-required: pass --yes to authorise whole-environment cleanup'
            Results = @(); Mutations = @(); Residuals = @(); ExitCode = 2
            BuildCache = $sharedBuildCache
        }
    }
    $executeBatch = {
        param(
            [hashtable]$Config,
            [string]$CheckoutRoot,
            [string[]]$EnvironmentKeys,
            [bool]$Confirmed,
            [bool]$PreflightOnly,
            [scriptblock]$SessionProvider
        )
        $audit = Get-WorkingEnvironmentAudit -Config $Config -CheckoutRoot $CheckoutRoot -SessionProvider $SessionProvider
        $normalizedCheckout = Get-NormalizedLifecyclePath -Path $CheckoutRoot
        $sharedBuildCache = Get-SharedBuildCacheDisposition -Config $Config
        $results = @()
        $allMutations = @()
        $allResiduals = @()
        $overallComplete = $true
        $overallOk = $true
        $overallRefusal = $null
        $exitCode = 0

        foreach ($rawKey in $EnvironmentKeys) {
            $requestedKey = [string]$rawKey
            $lookupKey = $requestedKey
            $environment = @($audit.Environments | Where-Object { [string]$_.Key -eq $lookupKey }) | Select-Object -First 1
            if ($null -eq $environment -and ($requestedKey -match '^[A-Za-z]:[\\/]' -or $requestedKey.StartsWith('/'))) {
                $lookupKey = Get-NormalizedLifecyclePath -Path $requestedKey
                $environment = @($audit.Environments | Where-Object { [string]$_.Key -eq $lookupKey }) | Select-Object -First 1
            }
            $key = if ($null -ne $environment) { [string]$environment.Key } else { $lookupKey.ToLowerInvariant() }
            $keyMutations = @()
            $keyResiduals = @()
            $keyRefusal = $null

            if ($null -ne $environment) {
                $ownerPath = if ($environment.Owner.Path) { [string]$environment.Owner.Path } else { $null }
                if ($ownerPath) {
                    $normalizedOwner = Get-NormalizedLifecyclePath -Path $ownerPath
                    if ($normalizedOwner -eq $normalizedCheckout) { $keyRefusal = 'refusal: protected-current-checkout' }
                    if ([bool]$environment.Surfaces.worktree.Primary) { $keyRefusal = 'refusal: protected-primary-environment' }
                }
                if (-not $keyRefusal) {
                    $activeSessions = @($environment.Surfaces.agent_sessions.Sessions | Where-Object { $_.Active })
                    if ($activeSessions.Count -gt 0) { $keyRefusal = 'refusal: active-session' }
                }
                if (-not $keyRefusal) {
                    $runningContainers = @($environment.Surfaces.docker_resources.Containers | Where-Object { $_.Running })
                    if ($runningContainers.Count -gt 0) { $keyRefusal = 'refusal: active-container' }
                }
                if (-not $keyRefusal -and [string]$environment.Classification -ne 'CANDIDATE_REVIEW') {
                    $keyRefusal = "refusal: environment-not-confirmed-orphan: classification is $($environment.Classification)"
                }
                if (-not $keyRefusal -and $ownerPath) {
                    foreach ($protectedRelative in @($Config['persistent_data']['protected_paths'])) {
                        $protectedPath = Join-Path $ownerPath ([string]$protectedRelative)
                        if (Test-Path -LiteralPath $protectedPath) {
                            $keyRefusal = "refusal: persistent-data-protected: $protectedRelative"
                            break
                        }
                    }
                }
                if ($keyRefusal) {
                    $overallOk = $false
                    $overallComplete = $false
                    if (-not $overallRefusal) { $overallRefusal = $keyRefusal }
                    if ($exitCode -eq 0) { $exitCode = 1 }
                    $results += [ordered]@{
                        Key = $key; Found = $true; PreflightOnly = [bool]$PreflightOnly; Complete = $false; Ok = $false
                        Refused = $true; Refusal = $keyRefusal; Mutations = @(); Residuals = @()
                        Classification = [string]$environment.Classification
                    }
                    continue
                }
                if ($PreflightOnly) {
                    $results += [ordered]@{
                        Key = $key; Found = $true; PreflightOnly = $true; Complete = $false; Ok = $true
                        Refused = $false; Refusal = $null; Mutations = @(); Residuals = @()
                        Classification = [string]$environment.Classification
                    }
                    continue
                }

                $ownerKind = [string]$environment.Owner.Kind
                $branchName = $null
                $isWorktreeRemoval = $false
                $expectedBranchTip = $null
                if ($ownerKind -eq 'worktree') {
                    $isWorktreeRemoval = [bool]$environment.Surfaces.worktree.Registered -and (-not [bool]$environment.Surfaces.worktree.Primary)
                    $branchName = [string]$environment.Surfaces.worktree.Branch
                    $expectedBranchTip = [string]$environment.Surfaces.worktree.Head
                }
                elseif ($ownerKind -eq 'branch') {
                    $branchName = [string]$environment.Owner.Name
                }
                if (-not $expectedBranchTip) {
                    $branchRecords = @($environment.Surfaces.branch.Branches)
                    if ($branchRecords.Count -gt 0) { $expectedBranchTip = [string]$branchRecords[0].Tip }
                }

                $projectMap = @{}
                foreach ($project in @($environment.Surfaces.docker_resources.Projects)) {
                    if ($project.Name) {
                        $projectMap[[string]$project.Name] = if ($project.Kind) { [string]$project.Kind } else { $null }
                    }
                }
                if ($ownerPath) {
                    $isPrimary = [bool]$environment.Surfaces.worktree.Primary
                    foreach ($candidate in @(Get-CandidateComposeProjects -Config $Config -Path $ownerPath -IsPrimary $isPrimary)) {
                        if (-not $projectMap.ContainsKey([string]$candidate.Name)) {
                            $projectMap[[string]$candidate.Name] = [string]$candidate.Kind
                        }
                    }
                }
                if ($ownerKind -eq 'docker-project' -and $environment.Owner.Name) {
                    $projectMap[[string]$environment.Owner.Name] = $null
                }
                $volumeScope = Get-EnvironmentVolumeScope -Environment $environment
                foreach ($projectName in @($projectMap.Keys | Sort-Object)) {
                    $kind = $projectMap[$projectName]
                    $outcome = Invoke-BatchProjectDockerCleanup -Config $Config -Project ([string]$projectName) -ProjectKind $kind -EnvironmentPath $ownerPath -VolumeScope $volumeScope
                    $keyMutations += @($outcome.Mutations)
                }

                foreach ($session in @($environment.Surfaces.agent_sessions.Sessions)) {
                    $sessionId = [string]$session.Id
                    if (-not $sessionId) { continue }
                    $deleteCommand = @($Config['opencode']['delete_command'])
                    $executable = [string]$deleteCommand[0]
                    $arguments = @($deleteCommand | Select-Object -Skip 1) + @($sessionId)
                    $deleted = Invoke-LifecycleProcess -FilePath $executable -Arguments $arguments
                    if ($deleted.ExitCode -eq 0) { $keyMutations += "session delete $sessionId" }
                }

                if ($ownerPath -and (Test-Path -LiteralPath $ownerPath -PathType Container)) {
                    $sessionActive = ([int]$environment.Surfaces.agent_sessions.ActiveCount -gt 0)
                    $tempOutcome = Remove-DeclaredTemporaryArtifacts -Config $Config -RootPath $ownerPath -SessionActive $sessionActive
                    foreach ($removedPath in @($tempOutcome.Removed)) {
                        $keyMutations += "temporary artifact remove $removedPath"
                    }
                }

                if ($isWorktreeRemoval -and $ownerPath) {
                    $removeWorktree = Invoke-ConfigToolCommand -Config $Config -Tool 'git' -Arguments @('-C', $CheckoutRoot, 'worktree', 'remove', $ownerPath)
                    if ($removeWorktree.ExitCode -eq 0) { $keyMutations += "git worktree remove $ownerPath" }
                }
                if ($branchName -and -not (Test-LifecycleBranchProtected -Config $Config -Branch $branchName)) {
                    $branchExists = Invoke-LifecycleReadOnlyGit -Config $Config -Arguments @('-C', $CheckoutRoot, 'show-ref', '--verify', '--quiet', "refs/heads/$branchName")
                    if ($branchExists.ExitCode -eq 0) {
                        $safeDelete = Invoke-ConfigToolCommand -Config $Config -Tool 'git' -Arguments @('-C', $CheckoutRoot, 'branch', '-d', $branchName)
                        if ($safeDelete.ExitCode -eq 0) {
                            $keyMutations += "git branch -d $branchName"
                        }
                        else {
                            $currentTip = Invoke-LifecycleReadOnlyGit -Config $Config -Arguments @('-C', $CheckoutRoot, 'rev-parse', '--verify', "refs/heads/$branchName")
                            $currentTipText = if ($currentTip.ExitCode -eq 0) { ([string]$currentTip.Output).Trim() } else { '' }
                            if ($expectedBranchTip -and $currentTipText -eq $expectedBranchTip) {
                                $proofDelete = Invoke-ConfigToolCommand -Config $Config -Tool 'git' -Arguments @('-C', $CheckoutRoot, 'branch', '-D', $branchName)
                                if ($proofDelete.ExitCode -eq 0) { $keyMutations += "git branch -D $branchName" }
                            }
                        }
                    }
                }
            }
            elseif ($PreflightOnly) {
                $results += [ordered]@{
                    Key = $key; Found = $false; PreflightOnly = $true; Complete = $false; Ok = $true
                    Refused = $false; Refusal = $null; Mutations = @(); Residuals = @(); Classification = $null
                }
                continue
            }

            $check = Test-WorkingEnvironmentRemoved -Config $Config -CheckoutRoot $CheckoutRoot -Key $key -Environment $environment -SessionProvider $SessionProvider
            $keyResiduals = @($check.Residuals)
            $complete = [bool]$check.Complete
            $allMutations += @($keyMutations)
            if (-not $complete) {
                $overallComplete = $false
                $overallOk = $false
                if ($exitCode -eq 0) { $exitCode = 1 }
                $allResiduals += @($keyResiduals)
            }
            $results += [ordered]@{
                Key = $key; Found = ($null -ne $environment); PreflightOnly = $false; Complete = $complete; Ok = $complete
                Refused = $false; Refusal = $null; Mutations = @($keyMutations); Residuals = $keyResiduals
                Classification = if ($environment) { [string]$environment.Classification } else { $null }
            }
        }

        return [ordered]@{
            Ok = $overallOk
            Complete = $overallComplete
            Completeness = [ordered]@{
                Scope = 'environment-owned-surfaces'
                Surfaces = @('branch', 'worktree', 'agent_session', 'docker.container', 'docker.network', 'docker.volume', 'docker.image', 'temporary_artifacts')
                SharedBuildCacheRetained = [bool]$sharedBuildCache.Retained
                SharedBuildCacheDisposition = [string]$sharedBuildCache.Disposition
            }
            BuildCache = $sharedBuildCache
            Confirmed = $Confirmed
            PreflightOnly = $PreflightOnly
            Refusal = $overallRefusal
            Results = @($results)
            Mutations = @($allMutations)
            Residuals = @($allResiduals)
            ExitCode = $exitCode
        }
    }
    if ($PreflightOnly) {
        return (& $executeBatch $Config $CheckoutRoot $EnvironmentKeys ([bool]$Confirmed) $true $SessionProvider)
    }
    return (Invoke-WithLifecycleLock -Config $Config -CheckoutRoot $CheckoutRoot -Name 'docker-cleanup' -Action {
        return (& $executeBatch $Config $CheckoutRoot $EnvironmentKeys $Confirmed $false $SessionProvider)
    })
}

function ConvertTo-DockerLifecycleJson {
    param($Value)
    return ($Value | ConvertTo-Json -Depth 14 -Compress)
}
