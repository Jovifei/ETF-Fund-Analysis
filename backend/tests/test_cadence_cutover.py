"""Dual-window controller tests. All scheduling operations use isolated doubles."""

import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/migrate_local_cadence_task.ps1"
REGISTRY = "config/bundle_identity_registry.json"


def test_registry_checkout_matches_reviewed_bytes():
    rules = (ROOT / ".gitattributes").read_text(encoding="utf-8").splitlines()
    assert f"/{REGISTRY} text eol=lf" in rules
    assert b"\r" not in (ROOT / REGISTRY).read_bytes()


@pytest.mark.parametrize("change", ["", "source", "reverse", "target", "rollback", "registry", "plan", "digest"])
def test_reviewed_pair_requires_exact_bytes_and_running_strategies(tmp_path, monkeypatch, change):
    from scripts import check_cadence_cutover as check
    from scripts.check_bundle_identity import registered_plan
    from app.workspace.bundle_identity import load_identities

    entries = load_identities()[-2:]
    pairs = [(item["code_sha"], item["config_hash"]) for item in entries]
    registry = tmp_path / "registry.json"
    registry.write_bytes((ROOT / REGISTRY).read_bytes())
    plan = tmp_path / "plan.json"
    plan.write_text(json.dumps(registered_plan(registry, *pairs)), encoding="utf-8")
    digest = hashlib.sha256(plan.read_bytes()).hexdigest()
    actions = [(sha, "python", tmp_path / str(i)) for i, (sha, _) in enumerate(pairs)]
    values = {action[2]: pair[1] for action, pair in zip(actions, pairs, strict=True)}
    if change == "source":
        actions[0] = actions[1]
    if change == "reverse":
        actions.reverse()
    if change in ("target", "rollback"):
        values[actions[int(change == "rollback")][2]] = "0" * 64
    if change in ("registry", "plan"):
        file = registry if change == "registry" else plan
        file.write_bytes(file.read_bytes() + b"\n")
    if change == "digest":
        digest = "0" * 64
    seen = []

    def read(python, tree, root):
        seen.append(tree)
        return values[tree]

    monkeypatch.setattr(check, "strategy_hash", read)
    if change:
        with pytest.raises(ValueError):
            check.verify(plan, digest, registry, tmp_path, *actions)
        if change not in ("target", "rollback"):
            assert not seen
    else:
        check.verify(plan, digest, registry, tmp_path, *actions)
        assert seen == [action[2] for action in actions]


def test_dual_mode_is_explicit_and_follows_backup():
    text = SCRIPT.read_text(encoding="utf-8")
    assert "[switch]$PreserveCadence" in text
    assert "Assert-OriginalTriggers $task.Triggers" in text
    assert text.index("if (-not $Apply)") < text.index("FileMode]::CreateNew")
    assert text.index("$hashStream.Dispose()") < text.index("\n    Set-PreservedAction\n")
    assert "if ($PreserveCadence) { 'dispatch' } else { 'run' }" in text


def test_action_only_cutover_rejects_schedule_drift_and_recovers():
    shell = shutil.which("powershell") or shutil.which("pwsh")
    if not shell:
        pytest.skip("PowerShell unavailable")
    # Load only named functions. The full migration script never runs here.
    program = r"""
$ErrorActionPreference = 'Stop'
$errors = $null
$tokens = $null
$ast = [System.Management.Automation.Language.Parser]::ParseFile($env:ETF_SCRIPT, [ref]$tokens, [ref]$errors)
if ($errors.Count) { throw 'Parse error' }
foreach ($name in @('Assert-CurrentCadence', 'Get-OnlyController', 'Get-TaskSection',
                    'Assert-TaskDefinition', 'Set-PreservedAction')) {
    $fn = $ast.Find({param($n) $n -is [System.Management.Automation.Language.FunctionDefinitionAst] -and $n.Name -eq $name}, $true)
    if (-not $fn) { throw "Missing helper $name" }
    Invoke-Expression $fn.Extent.Text
}
$TaskName = 'fixture'
$PreserveCadence = $true
$previousExe = 'old'
$resolvedPython = 'new'
$resolvedTree = 'target'
$previousArguments = 'prior'
$arguments = 'next'
$originalAction = [pscustomobject]@{CimClass=@{CimClassName='MSFT_TaskExecAction'};Execute='old';Arguments='prior';WorkingDirectory='rollback'}
$action = [pscustomobject]@{CimClass=@{CimClassName='MSFT_TaskExecAction'};Execute='new';Arguments='next';WorkingDirectory='target'}
$originalXml = '<Task><Principals><Principal/></Principals><Triggers><A/><B/></Triggers><Settings><S/></Settings><Actions>old</Actions></Task>'
function Trigger($kind, $time, $duration) {
    [pscustomobject]@{
        CimClass=@{CimClassName=$kind}; StartBoundary="2025-01-01T${time}+08:00"; Enabled=$true
        Repetition=@{Interval='PT1M';Duration=$duration;StopAtDurationEnd=$false}
        DaysInterval=1; DaysOfWeek=62; WeeksInterval=1; EndBoundary=$null; RandomDelay=$null
    }
}
$daily = Trigger 'MSFT_TaskDailyTrigger' '13:50:00' 'PT4H30M'
$weekly = Trigger 'MSFT_TaskWeeklyTrigger' '11:38:00' 'PT20M'
$settings = @{MultipleInstances='IgnoreNew';ExecutionTimeLimit='PT20M';Priority=7;StartWhenAvailable=$true;Enabled=$true}
$fixture = [pscustomobject]@{State='Ready'; TaskPath='\'; TaskName=$TaskName; Actions=@($originalAction)
    Settings=$settings; Triggers=@($weekly, $daily)}
function Get-ScheduledTask($TaskName) { $fixture; if ($duplicate) { $fixture } }
function Export-ScheduledTask($TaskName, $TaskPath) {
    $text = $originalXml.Replace('old', $fixture.Actions[0].Execute)
    if ($drift) { return $text.Replace('<S/>','<X/>') }
    return $text
}
function Set-ScheduledTask($TaskName, $TaskPath, $Action) {
    if ($args.Count -or $TaskName -cne 'fixture' -or $TaskPath -cne '\') { throw 'Unexpected change' }
    $fixture.Actions = @($Action)
    $script:writes += 1
}
function Assert-ReviewedCutover {
    if ($fail -and $fixture.Actions[0].Execute -eq 'new') { throw 'Strategy drift' }
}
function Expect-Rejection($block) {
    try { & $block } catch { return }
    throw 'Unexpected approval'
}
Get-OnlyController | Out-Null
foreach ($case in @(
    @($daily,'DaysInterval',2), @($weekly,'DaysOfWeek',127), @($weekly,'WeeksInterval',2),
    @($weekly,'Enabled',$false), @($daily,'StartBoundary','2025-01-01T13:50:01+08:00'),
    @($weekly,'StartBoundary','2025-01-01T11:38:00+00:00'),
    @($weekly,'EndBoundary','2030-01-01T10:00:00'), @($daily,'RandomDelay','PT1M'),
    @($daily.Repetition,'Duration','PT3H'), @($weekly.Repetition,'Interval','PT2M'),
    @($weekly.Repetition,'StopAtDurationEnd',$true), @($settings,'StartWhenAvailable',$false),
    @($settings,'ExecutionTimeLimit','PT1H'), @($settings,'MultipleInstances','Parallel'),
    @($fixture,'TaskPath','\other\'), @($fixture,'State','Running'))) {
    $item, $field, $bad = $case
    $old = $item.$field
    $item.$field = $bad
    Expect-Rejection { Get-OnlyController }
    $item.$field = $old
}
$duplicate = $true
Expect-Rejection { Get-OnlyController }
$duplicate = $false
$script:writes = 0
$drift = $true
Expect-Rejection { Set-PreservedAction }
$drift = $false
if ($writes) { throw 'Wrote after drift' }
$fail = $true
Expect-Rejection { Set-PreservedAction }
if ($writes -ne 2 -or $fixture.Actions[0].Execute -ne 'old') { throw 'Rollback failed' }
$fail = $false
Set-PreservedAction
if ($writes -ne 3 -or $fixture.Actions[0].Execute -ne 'new') { throw 'Cutover failed' }
Write-Output 'PASS'
"""
    result = subprocess.run([shell, "-NoProfile", "-NonInteractive", "-Command", program],
                            env={**os.environ, "ETF_SCRIPT": str(SCRIPT)}, capture_output=True,
                            text=True, timeout=40)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "PASS"

def test_rollout_keeps_recovery_material_local():
    text = (ROOT / "OPERATIONS.md").read_text(encoding="utf-8")
    assert "备份只落在本机" in text
    assert "旧镜像与旧容器保留到下次发布" not in text
    assert "服务器：pg_dump" not in text
    assert "云端禁止执行" in text and "backup_postgres.sh" in text


def test_strategy_digest_uses_isolated_local_settings(tmp_path):
    import sys
    from app.utils.hashing import stable_hash
    from app.workspace.local_compute import local_settings
    from scripts.check_cadence_cutover import strategy_hash

    (tmp_path / ".local-live").touch()
    database = tmp_path / "db/research.sqlite3"
    database.parent.mkdir()
    database.touch()
    expected = local_settings(tmp_path, database, market_provider="public_composite")
    assert strategy_hash(sys.executable, ROOT, tmp_path) == stable_hash(expected.load_strategy())
    assert not database.read_bytes()


def test_unapproved_pair_blocks_before_interpreter_use(tmp_path):
    import sys

    digest = hashlib.sha256(b"{}").hexdigest()
    plan = tmp_path / "unapproved.json"
    plan.write_bytes(b"{}")
    result = subprocess.run(
        [sys.executable, "-I", "-B", str(ROOT / "scripts/check_cadence_cutover.py"),
         str(plan), digest, str(ROOT / REGISTRY), str(tmp_path), "a" * 40, "b" * 40,
         str(tmp_path / "unused"), str(tmp_path)],
        capture_output=True, timeout=30,
    )
    assert result.returncode == 1
    assert not result.stdout and not result.stderr
