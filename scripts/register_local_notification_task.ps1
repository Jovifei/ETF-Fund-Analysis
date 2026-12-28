<# Preview by default. Register only a new, disabled task for notification dispatch. #>
param(
    [string]$Python = "E:\project\ETF-Fund-Analysis\.venv\Scripts\python.exe",
    [string]$Workspace = "E:\project\ETF-Fund-Analysis",
    [string]$LocalRoot = "F:\ETF_Data\ETF-Fund-Analysis",
    [string[]]$Slots = @("11:40", "14:30", "14:45", "18:00"),
    [string]$TaskName = "ETF-Local-Notifications",
    [switch]$Apply
)
$ErrorActionPreference = 'Stop'
foreach ($val in @($Python, $Workspace, $LocalRoot, $TaskName)) {
    if ([string]::IsNullOrWhiteSpace($val) -or $val -match '["`\r\n]') { throw "Unsafe or empty task parameter" }
}
if ($TaskName -match '[*?\[\]]') { throw "Task name must be literal" }
$zone = Get-TimeZone
if ($zone.Id -notin @('China Standard Time', 'Taipei Standard Time') -or
    $zone.BaseUtcOffset -ne [TimeSpan]::FromHours(8) -or
    $zone.SupportsDaylightSavingTime -ne $false) {
    throw 'Requires a fixed UTC+08 China or Taipei system timezone; never changes timezone'
}
if (Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue) { throw "Task already exists; refusing to overwrite" }

$resolvedTree = (Resolve-Path -LiteralPath $Workspace).Path
$resolvedPython = (Resolve-Path -LiteralPath $Python).Path
$scriptPath = Join-Path $resolvedTree "scripts\run_local_notifications.py"
foreach ($path in @($scriptPath, (Join-Path $LocalRoot '.local-live'))) {
    if (-not (Test-Path -LiteralPath $path -PathType Leaf)) { throw "Required local file missing" }
}

if ($Slots.Count -eq 0 -or @($Slots | Select-Object -Unique).Count -ne $Slots.Count) { throw "Unique notification slots required" }
foreach ($slot in $Slots) {
    if ($slot -notin @('11:40', '14:30', '14:45', '18:00')) { throw "Unsupported notification slot: $slot" }
}

$arguments = '"{0}" dispatch --root "{1}" --slots {2}' -f $scriptPath, $LocalRoot, ($Slots -join ' ')
$action = New-ScheduledTaskAction -Execute $resolvedPython -Argument $arguments -WorkingDirectory $resolvedTree
# The producer starts at the nominal slot. Recheck while the digest is eligible;
# the final wake can report missing data but cannot send a late recommendation.
$triggers = @(foreach ($slot in $Slots) {
    $start = [TimeSpan]::Parse($slot)
    $lastMinute = if ($slot -eq '18:00') { 0 } else { 10 }
    for ($minute = 0; $minute -le $lastMinute; $minute++) {
        $at = $start.Add([TimeSpan]::FromMinutes($minute))
        New-ScheduledTaskTrigger -Daily -At $at.ToString()
    }
})
$settings = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Minutes 15)
$description = "Deterministic local ETF decision digest and notification dispatcher. Slots=$($Slots -join ', ')"

Write-Output "Task: $TaskName; Slots=$($Slots -join ', '); Daily triggers=$($triggers.Count)"
if (-not $Apply) {
    Write-Output 'PREVIEW ONLY; -Apply registers disabled task, manually verify before enabling'
    return
}

$definition = New-ScheduledTask -Action $action -Trigger $triggers -Settings $settings -Description $description
$definition.Settings.Enabled = $false
Register-ScheduledTask -TaskName $TaskName -InputObject $definition | Out-Null
Write-Output "Registered DISABLED: $TaskName"
