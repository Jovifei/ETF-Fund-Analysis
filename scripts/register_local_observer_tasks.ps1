<# Offline preview by default. Apply creates two new DISABLED tasks only.
Never changes, replaces, enables, or starts the legacy observers. #>
param(
    [Parameter(Mandatory=$true)][string]$Python,
    [Parameter(Mandatory=$true)][string]$LocalRoot,
    [Parameter(Mandatory=$true)][string]$ExpectedSourceSha,
    [Parameter(Mandatory=$true)][string]$ExpectedConfigHash,
    [Parameter(Mandatory=$true)][string]$ExpectedImageId,
    [Parameter(Mandatory=$true)][string]$ExpectedScopeHash,
    [Parameter(Mandatory=$true)][string]$ExpectedRuntimeSourceSha,
    [Parameter(Mandatory=$true)][string]$ExpectedObserverSha,
    [Parameter(Mandatory=$true)][string]$RuntimeProject,
    [switch]$ApiOnly,
    [switch]$Apply
)
$ErrorActionPreference = 'Stop'
foreach ($item in @($Python, $LocalRoot)) {
    if ([string]::IsNullOrWhiteSpace($item) -or $item -match '["`\r\n]') { throw 'Unsafe path' }
}
if ($ExpectedSourceSha -cnotmatch '^[a-f0-9]{40}$' -or $ExpectedRuntimeSourceSha -cnotmatch '^[a-f0-9]{40}$' -or $ExpectedObserverSha -cnotmatch '^[a-f0-9]{40}$' -or
    $ExpectedConfigHash -cnotmatch '^[a-f0-9]{64}$' -or $ExpectedScopeHash -cnotmatch '^[a-f0-9]{64}$' -or
    $ExpectedImageId -cnotmatch '^sha256:[a-f0-9]{64}$' -or
    $RuntimeProject -cnotmatch '^etf-v1-0-[0-9]+-[a-f0-9]{8}$' -or
    -not $RuntimeProject.EndsWith('-' + $ExpectedRuntimeSourceSha.Substring(0,8))) { throw 'Invalid fixed identity' }
$pythonPath = (Resolve-Path -LiteralPath $Python).Path
$rootPath = (Resolve-Path -LiteralPath $LocalRoot).Path
$tree = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$observer = Join-Path $tree 'scripts\observe_local_cadence.py'
if (-not (Test-Path -LiteralPath (Join-Path $rootPath '.local-live') -PathType Leaf) -or
    -not (Test-Path -LiteralPath $observer -PathType Leaf)) { throw 'Required owned root or observer missing' }
$common = '--root "{0}" --expected-source-sha {1} --expected-config-hash {2} --expected-image-id {3} --expected-scope-hash {4} --expected-runtime-source-sha {5} --runtime-project {6}' -f $rootPath,$ExpectedSourceSha,$ExpectedConfigHash,$ExpectedImageId,$ExpectedScopeHash,$ExpectedRuntimeSourceSha,$RuntimeProject
if ($ApiOnly) { $common += ' --api-only' }
$tasks = @(
    [ordered]@{name='ETF-Local-Cadence-Observe-Before-V2';mode='before';at='13:50';enabled=$false;arguments=('"{0}" before {1}' -f $observer,$common)},
    [ordered]@{name='ETF-Local-Cadence-Observe-After-V2';mode='after';at='17:51';enabled=$false;arguments=('"{0}" after {1}' -f $observer,$common)}
)
$zone = Get-TimeZone
if ($zone.Id -notin @('China Standard Time','Taipei Standard Time') -or
    $zone.BaseUtcOffset -ne [TimeSpan]::FromHours(8) -or $zone.SupportsDaylightSavingTime) {
    throw 'Requires a fixed UTC+08 China or Taipei system timezone; never changes timezone'
}
if (-not $Apply) {
    [ordered]@{mode='PREVIEW';timezone='Asia/Shanghai';system_timezone=$zone.Id;weekdays='Monday-Friday';tasks=$tasks} | ConvertTo-Json -Depth 5 -Compress
    return
}
$sha = (& git -C $tree rev-parse HEAD).Trim()
if ($LASTEXITCODE -ne 0 -or $sha -cne $ExpectedObserverSha) { throw 'Observer code identity mismatch' }
$dirty = & git -C $tree status --porcelain --untracked-files=all -- backend scripts
if ($LASTEXITCODE -ne 0 -or $dirty) { throw 'Observer worktree is not clean' }
foreach ($name in @('ETF-Local-Cadence-Observe-Before-20261016','ETF-Local-Cadence-Observe-After-20261016')) {
    $old = Get-ScheduledTask -TaskPath '\' -TaskName $name -ErrorAction SilentlyContinue
    if (-not $old -or $old.State -ne 'Disabled') { throw 'Legacy observer missing or enabled; refusing duplicate' }
}
foreach ($item in $tasks) {
    if (Get-ScheduledTask -TaskPath '\' -TaskName $item.name -ErrorAction SilentlyContinue) { throw 'Observer task already exists; refusing overwrite' }
}
$created = @()
try {
    foreach ($item in $tasks) {
        $time = [TimeSpan]::Parse($item.at)
        $trigger = New-ScheduledTaskTrigger -Weekly -DaysOfWeek Monday,Tuesday,Wednesday,Thursday,Friday -At ((Get-Date).Date.Add($time))
        $action = New-ScheduledTaskAction -Execute $pythonPath -Argument $item.arguments -WorkingDirectory $tree
        $settings = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Minutes 3)
        $definition = New-ScheduledTask -Action $action -Trigger $trigger -Settings $settings -Description "ETF read-only cadence observer; code=$sha; mode=$($item.mode)"
        $definition.Settings.Enabled = $false
        Register-ScheduledTask -TaskPath '\' -TaskName $item.name -InputObject $definition | Out-Null
        $created += $item.name
        $registered = Get-ScheduledTask -TaskPath '\' -TaskName $item.name
        if ($registered.State -ne 'Disabled' -or @($registered.Actions).Count -ne 1 -or
            $registered.Actions[0].Execute -cne $pythonPath -or $registered.Actions[0].Arguments -cne $item.arguments -or
            $registered.Actions[0].WorkingDirectory -cne $tree) { throw 'Registered task identity mismatch' }
    }
} catch {
    # Do not delete even a newly created definition on an uncertain partial failure.
    # Inspect both task names and undo deliberately; never overwrite another actor.
    throw 'Registration incomplete; inspect the two new task names; both were requested disabled'
}
[ordered]@{mode='REGISTERED_DISABLED';tasks=$created;observer_sha=$sha} | ConvertTo-Json -Compress
