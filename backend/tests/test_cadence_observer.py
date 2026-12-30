import importlib.util
import json
from datetime import date, datetime
from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest
from app.workspace.local_stability import RESEARCH_TABLES, REPORT_VERSION
from test_local_stability import jobs as complete_ledger, session as assessed_session, cloud as assessed_cloud, runtime as assessed_runtime, SCOPE


SCRIPT = Path(__file__).parents[2] / "scripts" / "observe_local_cadence.py"
spec = importlib.util.spec_from_file_location("cadence_observer_test", SCRIPT)
observer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(observer)

SHA, CONFIG, IMAGE = "a" * 40, "b" * 64, "sha256:" + "c" * 64
ZONE = ZoneInfo("Asia/Shanghai")


class Calendar:
    def decision(self, day):
        return SimpleNamespace(verified=True, is_trade_day=day.weekday() < 5, source="test-XSHG")


def cloud(when):
    return {"captured_at": when.isoformat(), "transaction_read_only": "on",
            "transaction_isolation": "repeatable read", "database_oid": "16384",
            "server_start": "2026-10-13T22:25:09.55433+08:00", "stats_reset": None,
            "schema_heads": ["f0"], "tables": [
                {"table_name": table, "exact_count": 100, "n_tup_ins": 100,
                 "n_tup_upd": 0, "n_tup_del": 0, "heap_bytes": 8192, "total_bytes": 16384}
                for table in RESEARCH_TABLES]}


def runtime(when):
    return {"captured_at": when.isoformat(), "source_sha": SHA, "services": [
        {"role": role, "image_id": IMAGE, "state": "running", "restart_count": 0,
         "oom_killed": False, "started_at": "2026-10-16T00:00:00Z",
         "health": "disabled" if role == "scheduler" else "healthy",
         "scheduler_enabled": False, "workspace_research_source": "local_bundle"}
        for role in ("api", "worker", "scheduler")]}


class Runner:
    def __init__(self, when):
        self.when, self.calls = when, []
        self.fail = None
        self.runtime = runtime(when)

    def __call__(self, command, **kwargs):
        self.calls.append((command, kwargs))
        assert kwargs["timeout"] <= 120
        if self.fail and command[0] == self.fail:
            return SimpleNamespace(returncode=1, stdout="", stderr="private URL must be suppressed")
        if command[0] == "scp":
            Path(command[-1]).write_text(json.dumps(cloud(self.when)), encoding="utf-8")
            out = ""
        elif command[0] == "powershell.exe":
            out = json.dumps({"task_name": "ETF-Local-Live-Compute", "state": "Ready",
                              "last_result": 0, "last_run_at": self.when.isoformat(),
                              "next_run_at": self.when.isoformat(), "action_sha": SHA})
        elif command[-1] == "-":
            out = json.dumps(self.runtime)
        else:
            phase = command[-1]
            out = json.dumps({"receipt": str(observer.REMOTE_DIRECTORY) + f"/research-counts-{phase}-1792000000.json",
                              "readonly": True, "tables": 14})
        return SimpleNamespace(returncode=0, stdout=out, stderr="")


@pytest.fixture
def owned(tmp_path, monkeypatch):
    root = tmp_path / "owned"
    root.mkdir()
    (root / ".local-live").touch()
    monkeypatch.setattr(observer, "DOWNLOAD_ROOT", tmp_path / "downloads")
    return root


def invoke(root, mode="before", when=None, runner=None, **overrides):
    when = when or datetime(2026, 10, 16, 13, 50, tzinfo=ZONE)
    args = dict(mode=mode, root=root, session=date(2026, 10, 16),
                expected_source_sha=SHA, expected_config_hash=CONFIG, expected_image_id=IMAGE,
                expected_scope_hash=SCOPE,
                calendar=Calendar(), now=lambda: when, runner=runner or Runner(when))
    args.update(overrides)
    return observer.observe(**args)


def ledger(day="2026-10-16"):
    return complete_ledger(day)


def test_before_capture_uses_fixed_alias_and_preserves_immutable_baseline(owned):
    when = datetime(2026, 10, 16, 13, 50, tzinfo=ZONE)
    runner = Runner(when)
    result = invoke(owned, runner=runner)
    assert result["state"] == "CAPTURED"
    assert result["natural_trigger"]["state"] == "NOT_RUN"
    assert any(call[0][0] == "scp" for call in runner.calls)
    assert all("aliyun-etf" in call[0] or call[0][0] == "powershell.exe" or call[0][0] == "scp"
               for call in runner.calls)
    count = len(runner.calls)
    assert invoke(owned, runner=runner)["state"] == "ALREADY_CAPTURED"
    assert len(runner.calls) == count


@pytest.mark.parametrize("when", [datetime(2026, 10, 16, 13, 49, tzinfo=ZONE),
                                  datetime(2026, 10, 16, 13, 55, tzinfo=ZONE),
                                  datetime(2026, 10, 17, 13, 50, tzinfo=ZONE)])
def test_before_missing_window_or_wrong_day_does_not_call_network(owned, when):
    runner = Runner(when)
    assert invoke(owned, when=when, runner=runner)["state"] == "PARTIAL"
    assert runner.calls == []


@pytest.mark.parametrize("when", [
    datetime(2026, 10, 16, 16, 35, tzinfo=ZONE),
    datetime(2026, 10, 16, 17, 49, 59, tzinfo=ZONE),
    datetime(2026, 10, 16, 18, 30, tzinfo=ZONE),
])
def test_after_rejects_times_outside_settlement_observation_window(owned, when):
    runner = Runner(when)
    result = invoke(owned, "after", when, runner)
    assert result["state"] == "PARTIAL"
    assert result["reason"] == "observation_window_missed"
    assert runner.calls == []


def test_after_missing_baseline_cannot_be_invented(owned):
    when = datetime(2026, 10, 16, 17, 50, tzinfo=ZONE)
    runner = Runner(when)
    assert invoke(owned, "after", when, runner)["state"] == "PARTIAL"
    assert runner.calls == []


def test_external_command_failure_is_sanitized_and_not_retried(owned):
    runner = Runner(datetime(2026, 10, 16, 13, 50, tzinfo=ZONE))
    runner.fail = "ssh"
    result = invoke(owned, runner=runner)
    assert result["state"] == "UNKNOWN"
    assert "private URL" not in json.dumps(result)
    assert len(runner.calls) == 1
    attempts = list((owned / "receipts" / "stability-observations" / "2026-10-16" / "attempts").glob("*.json"))
    assert len(attempts) == 1


def test_runtime_program_outputs_only_selected_metadata():
    program = observer.RUNTIME_PROGRAM
    assert "json .Config.Env" not in program
    assert "Health.Log" not in program
    assert "producer_auth" not in program
    assert "GIT_COMMIT_SHA" in program
    assert "SCHEDULER_ENABLED" in program
    assert "WORKSPACE_RESEARCH_SOURCE" in program
    assert "etf-workspace-v108-production-" in program
    assert "org.opencontainers.image.revision" in program


def test_remote_program_parses_selected_fields_and_scheduler_none(monkeypatch, capsys):
    import subprocess
    templates = []
    names = []
    def inspect(command, **kwargs):
        assert command[:3] == ["docker", "inspect", "--format"]
        templates.append(command[3])
        names.append(command[-1])
        role = command[-1].split("-")[-1]
        state = {"state": "running", "started_at": "2026-10-16T00:00:00Z",
                 "restart_count": 0, "oom_killed": False, "image_id": IMAGE,
                 "health": "healthy" if role != "scheduler" else None,
                 "healthcheck_test": ["NONE"] if role == "scheduler" else ["CMD", "probe"]}
        lines = [json.dumps(state), json.dumps("GIT_COMMIT_SHA=" + SHA),
                 json.dumps("SCHEDULER_ENABLED=false"), json.dumps("WORKSPACE_RESEARCH_SOURCE=local_bundle")]
        return SimpleNamespace(returncode=0, stdout="\n".join(lines).encode(), stderr=b"")
    monkeypatch.setattr(subprocess, "run", inspect)
    import sys
    monkeypatch.setattr(sys, "argv", ["runtime-observer"])
    exec(compile(observer.RUNTIME_PROGRAM, "runtime-observer", "exec"), {})
    value = json.loads(capsys.readouterr().out)
    assert value["source_sha"] == SHA
    assert names == ["etf-workspace-v108-production-" + role for role in ("api", "worker", "scheduler")]
    assert value["services"][-1]["health"] == "disabled"
    assert value["services"][-1]["scheduler_enabled"] is False
    assert all('{{printf "\\n"}}' in template for template in templates)
    assert all('{{json .Config.Env}}' not in template for template in templates)


def test_after_assesses_real_paths_without_claiming_two_days(owned, monkeypatch):
    invoke(owned)
    monkeypatch.setattr(observer, "load_ledger", lambda root, session: ledger())
    result = invoke(owned, "after", datetime(2026, 10, 16, 17, 50, tzinfo=ZONE))
    assert result["state"] == "PASS"
    assert result["two_day_state"] == "PARTIAL"
    assert result["natural_trigger"]["state"] == "NOT_RUN"
    assert invoke(owned, "summary")["state"] == "PARTIAL"


def test_reparse_root_and_unowned_root_rejected_before_network(tmp_path):
    with pytest.raises(ValueError, match="owned"):
        invoke(tmp_path)


def test_different_runtime_or_task_sha_cannot_open_passing_baseline(owned):
    class WrongTask(Runner):
        def __call__(self, command, **kwargs):
            result = super().__call__(command, **kwargs)
            if command[0] == "powershell.exe":
                value = json.loads(result.stdout)
                value["action_sha"] = "f" * 40
                result.stdout = json.dumps(value)
            return result
    assert invoke(owned, runner=WrongTask(datetime(2026, 10, 16, 13, 50, tzinfo=ZONE)))["state"] == "UNKNOWN"


def test_summary_cannot_reuse_an_old_release_acceptance(owned):
    folder = owned / "receipts" / "stability"
    folder.mkdir(parents=True)
    for day in ("2026-10-14", "2026-10-15"):
        (folder / f"{day}.json").write_text(json.dumps({
            "report_version": REPORT_VERSION, "session": day, "state": "PASS",
            "calendar": {"verified": True, "is_trade_day": True},
            "identity": {"source_sha": "f" * 40, "config_hash": CONFIG,
                         "image_id": IMAGE, "scope_hash": SCOPE}}), encoding="utf-8")
    result = invoke(owned, "summary")
    assert result["state"] == "PARTIAL"
    assert result["verified_trade_days"] == []


def test_summary_requires_after_deadline_and_all_twelve_delivery_receipts(owned):
    folder = owned / "receipts" / "stability"
    folder.mkdir(parents=True)
    reports = [assessed_session(day, cloud_after=assessed_cloud(day, "17:50"),
                               runtime_after=assessed_runtime(day, "17:50"))
               for day in ("2026-10-16", "2026-10-19")]
    for report in reports:
        (folder / (report["session"] + ".json")).write_text(json.dumps(report), encoding="utf-8")
    after_both = datetime(2026, 10, 20, 18, 0, tzinfo=ZONE)
    assert invoke(owned, "summary", when=after_both)["state"] == "PASS"
    assert invoke(owned, "summary", when=after_both)["consumer_identity"]["state"] == "NOT_RUN"
    assert invoke(owned, "summary", when=datetime(2026, 10, 19, 17, 30, tzinfo=ZONE))["state"] != "PASS"

    second = reports[1]
    second["checks"]["delivery"]["slots"][-1]["receipt_matched"] = False
    (folder / (second["session"] + ".json")).write_text(json.dumps(second), encoding="utf-8")
    assert invoke(owned, "summary", when=after_both)["state"] != "PASS"

    second["checks"]["delivery"]["slots"][-1]["receipt_matched"] = True
    second["checks"]["cloud_zero_growth"]["after_at"] = "2026-10-19T16:35:00+08:00"
    (folder / (second["session"] + ".json")).write_text(json.dumps(second), encoding="utf-8")
    assert invoke(owned, "summary", when=after_both)["state"] != "PASS"
    second["checks"]["cloud_zero_growth"]["after_at"] = "2026-10-19T17:50:00+08:00"
    second["generated_at"] = "2026-10-19T17:49:59+08:00"
    (folder / (second["session"] + ".json")).write_text(json.dumps(second), encoding="utf-8")
    assert invoke(owned, "summary", when=after_both)["state"] != "PASS"


def test_summary_rejects_pass_label_without_slot_evidence(owned):
    folder = owned / "receipts" / "stability"
    folder.mkdir(parents=True)
    for day in ("2026-10-16", "2026-10-19"):
        (folder / f"{day}.json").write_text(json.dumps({
            "report_version": REPORT_VERSION, "session": day, "state": "PASS",
            "generated_at": day + "T18:00:00+08:00",
            "calendar": {"verified": True, "is_trade_day": True},
            "identity": {"source_sha": SHA, "config_hash": CONFIG,
                         "image_id": IMAGE, "scope_hash": SCOPE}}), encoding="utf-8")
    assert invoke(owned, "summary")["state"] != "PASS"


RUNTIME_SHA = "d" * 40
RUNTIME_PROJECT = "etf-v1-0-16-dddddddd"


@pytest.mark.parametrize("single", [False, True])
def test_runtime_source_and_producer_are_separately_bound(owned, monkeypatch, single):
    when = datetime(2026, 10, 16, 13, 50, tzinfo=ZONE)
    class ModernRunner(Runner):
        def __call__(self, command, **kwargs):
            if command[0] == observer.GIT_SSH and "docker" in command:
                return SimpleNamespace(returncode=0, stdout=json.dumps(cloud(self.when)), stderr="")
            if command[0] == observer.GIT_SSH:
                expected = ["-", RUNTIME_PROJECT] + (["--api-only"] if single else [])
                assert command[-len(expected):] == expected
                assert "org.opencontainers.image.revision" in kwargs["input"]
                sample = runtime(when)
                if single:
                    sample.update(api_only=True, services=sample["services"][:1])
                return SimpleNamespace(returncode=0, stdout=json.dumps({**sample, "source_sha": RUNTIME_SHA,
                    "producer_source_sha": SHA, "producer_config_hash": CONFIG}), stderr="")
            return super().__call__(command, **kwargs)
    result = invoke(owned, when=when, runner=ModernRunner(when), api_only=single,
                    expected_runtime_source_sha=RUNTIME_SHA, runtime_project=RUNTIME_PROJECT)
    assert result["state"] == "CAPTURED"
    assert result["identity"].get("api_only", False) is single
    assert result["identity"]["source_sha"] == SHA
    assert result["identity"]["runtime_source_sha"] == RUNTIME_SHA
    assert result["identity"]["runtime_project"] == RUNTIME_PROJECT


@pytest.mark.parametrize("project", ["prod; id", "etf-v1-0-16-aaaaaaaa", "anything", "etf-v1-0-16-dddddddd/"])
def test_runtime_project_rejects_unapproved_names_before_capture(owned, project):
    runner = Runner(datetime(2026, 10, 16, 13, 50, tzinfo=ZONE))
    with pytest.raises(ValueError):
        invoke(owned, runner=runner, expected_runtime_source_sha=RUNTIME_SHA, runtime_project=project)
    assert runner.calls == []


def test_runtime_identity_is_bound_to_two_day_reports(owned):
    folder = owned / "receipts" / "stability"
    folder.mkdir(parents=True)
    for day in ("2026-10-16", "2026-10-19"):
        report = assessed_session(day)
        report["identity"]["runtime_source_sha"] = RUNTIME_SHA
        report["identity"]["runtime_project"] = RUNTIME_PROJECT
        (folder / f"{day}.json").write_text(json.dumps(report), encoding="utf-8")
    result = invoke(owned, "summary")
    assert result["state"] == "PARTIAL"
    assert result["verified_trade_days"] == []


def test_runtime_capture_must_be_after_settlement_deadline(owned, monkeypatch):
    when = datetime(2026, 10, 16, 17, 50, tzinfo=ZONE)
    invoke(owned)
    folder = owned / "receipts" / "stability-observations" / "2026-10-16"
    before = json.loads((folder / "before.json").read_text(encoding="utf-8"))
    before.update(mode="after")
    before["cloud"]["captured_at"] = "2026-10-16T16:35:00+08:00"
    before["runtime"]["captured_at"] = "2026-10-16T16:35:00+08:00"
    (folder / "after.json").write_text(json.dumps(before), encoding="utf-8")
    monkeypatch.setattr(observer, "load_ledger", lambda root, session: ledger())
    assert invoke(owned, "after", when)["state"] != "PASS"


@pytest.mark.parametrize("topology", ["legacy", "single", "residual", "swapped"])
def test_modern_runtime_program_reads_fixed_roles_and_separate_image_label(monkeypatch, capsys, topology):
    import subprocess
    calls = []
    def inspect(command, **kwargs):
        calls.append(command)
        if command[1:3] == ["image", "inspect"]:
            assert command[-1] == IMAGE
            return SimpleNamespace(returncode=0, stdout=(RUNTIME_SHA + "\n").encode(), stderr=b"")
        if command[1] == "ps":
            assert "label=com.docker.compose.project=" + RUNTIME_PROJECT in command
            cid = "b" * 64 if topology == "swapped" and len(calls) > 1 else "a" * 64
            rows = "api|" + RUNTIME_PROJECT + "-api-1|" + cid
            if topology == "residual":
                rows += "\nworker|residual|" + "c" * 64
            return SimpleNamespace(returncode=0, stdout=rows.encode(), stderr=b"")
        name = command[-1]
        role = "api" if name == "a" * 64 else next(
            role for role in ("api", "worker", "scheduler") if name.endswith("-" + role + "-1"))
        state = {"state": "running", "started_at": "2026-10-16T00:00:00Z",
                 "restart_count": 0, "oom_killed": False, "image_id": IMAGE,
                 "health": None if role == "scheduler" else "healthy",
                 "healthcheck_test": None if role == "scheduler" else ["CMD", "probe"]}
        lines = [json.dumps(state), json.dumps("GIT_COMMIT_SHA=" + SHA),
                 json.dumps("SCHEDULER_ENABLED=false"), json.dumps("WORKSPACE_RESEARCH_SOURCE=local_bundle"),
                 json.dumps("SHADOW_SYNC_CODE_SHA=" + SHA), json.dumps("SHADOW_SYNC_CONFIG_HASH=" + CONFIG)]
        return SimpleNamespace(returncode=0, stdout="\n".join(lines).encode(), stderr=b"")
    monkeypatch.setattr(subprocess, "run", inspect)
    import sys
    options = [] if topology == "legacy" else ["--api-only"]
    monkeypatch.setattr(sys, "argv", ["runtime-modern", RUNTIME_PROJECT, *options])
    if topology in ("residual", "swapped"):
        with pytest.raises(RuntimeError):
            exec(compile(observer.RUNTIME_PROGRAM, "runtime-modern", "exec"), {})
        return
    exec(compile(observer.RUNTIME_PROGRAM, "runtime-modern", "exec"), {})
    value = json.loads(capsys.readouterr().out)
    assert value["source_sha"] == RUNTIME_SHA and value["producer_source_sha"] == SHA
    assert value["producer_config_hash"] == CONFIG
    if topology == "single":
        assert value["api_only"] is True
        assert [r["role"] for r in value["services"]] == ["api"]
        assert [c[-1] for c in calls if c[1] == "inspect"] == ["a" * 64]
        return
    assert value["services"][-1]["health"] == "disabled"
    assert [call[-1] for call in calls if call[1] == "inspect"] == [
        RUNTIME_PROJECT + "-" + role + "-1" for role in ("api", "worker", "scheduler")]
    assert len(calls) == 6


def test_modern_two_phase_observer_retains_separate_pins_and_reports_no_web_acceptance(owned, monkeypatch):
    class ModernRunner(Runner):
        def __call__(self, command, **kwargs):
            if command[0] == observer.GIT_SSH and "docker" in command:
                return SimpleNamespace(returncode=0, stdout=json.dumps(cloud(self.when)), stderr="")
            if command[0] == observer.GIT_SSH:
                assert command[-2:] == ["-", RUNTIME_PROJECT]
                captured = {**runtime(self.when), "source_sha": RUNTIME_SHA,
                            "producer_source_sha": SHA, "producer_config_hash": CONFIG}
                return SimpleNamespace(returncode=0, stdout=json.dumps(captured), stderr="")
            return super().__call__(command, **kwargs)
    before = datetime(2026, 10, 16, 13, 50, tzinfo=ZONE)
    after = datetime(2026, 10, 16, 17, 50, tzinfo=ZONE)
    pins = {"expected_runtime_source_sha": RUNTIME_SHA, "runtime_project": RUNTIME_PROJECT}
    assert invoke(owned, when=before, runner=ModernRunner(before), **pins)["state"] == "CAPTURED"
    monkeypatch.setattr(observer, "load_ledger", lambda root, session: ledger())
    result = invoke(owned, "after", after, ModernRunner(after), **pins)
    assert result["state"] == "PASS" and result["two_day_state"] == "PARTIAL"
    report = json.loads((owned / result["report_file"]).read_text(encoding="utf8"))
    assert report["identity"]["runtime_source_sha"] == RUNTIME_SHA
    assert report["identity"]["source_sha"] == SHA
    assert report["consumer_identity"]["state"] == "NOT_RUN"


def test_runtime_config_mismatch_blocks_capture_before_network_result_is_accepted(owned):
    class BadConfig(Runner):
        def __call__(self, command, **kwargs):
            if command[0] == observer.GIT_SSH and "docker" in command:
                return SimpleNamespace(returncode=0, stdout=json.dumps(cloud(self.when)), stderr="")
            if command[0] == observer.GIT_SSH:
                payload = {**runtime(self.when), "source_sha": RUNTIME_SHA,
                           "producer_source_sha": SHA, "producer_config_hash": "f" * 64}
                return SimpleNamespace(returncode=0, stdout=json.dumps(payload), stderr="")
            return super().__call__(command, **kwargs)
    when = datetime(2026, 10, 16, 13, 50, tzinfo=ZONE)
    result = invoke(owned, when=when, runner=BadConfig(when),
                    expected_runtime_source_sha=RUNTIME_SHA, runtime_project=RUNTIME_PROJECT)
    assert result["state"] == "UNKNOWN"


def test_modern_cloud_capture_uses_exact_api_container_not_retired_helper(owned):
    when = datetime(2026, 10, 16, 13, 50, tzinfo=ZONE)
    calls = []
    def run(command, **kwargs):
        calls.append(command)
        if "docker" in command:
            assert command[-7:] == ["docker", "exec", "-i", RUNTIME_PROJECT + "-api-1", "python3", "-B", "-"]
            assert command[0] == observer.GIT_SSH
            assert "SET TRANSACTION" in kwargs["input"]
            value = cloud(when)
        elif command[0] == "powershell.exe":
            value = {"task_name": "ETF-Local-Live-Compute", "state": "Ready", "last_result": 0,
                     "last_run_at": when.isoformat(), "next_run_at": when.isoformat(), "action_sha": SHA}
        else:
            assert command[-2:] == ["-", RUNTIME_PROJECT]
            value = {**runtime(when), "source_sha": RUNTIME_SHA,
                     "producer_source_sha": SHA, "producer_config_hash": CONFIG}
        return SimpleNamespace(returncode=0, stdout=json.dumps(value), stderr="")
    result = invoke(owned, when=when, runner=run, expected_runtime_source_sha=RUNTIME_SHA,
                    runtime_project=RUNTIME_PROJECT)
    assert result["state"] == "CAPTURED"
    assert len(calls) == 3
    assert all(observer.REMOTE_HELPER not in c for c in calls)

def test_task_query_has_no_fallback_to_rounded_cmdlet_times():
    assert "Get-ScheduledTaskInfo" not in observer.TASK_PROGRAM
    assert "Schedule.Service" in observer.TASK_PROGRAM
    assert "Register-ScheduledTask" not in observer.TASK_PROGRAM
    assert "Start-ScheduledTask" not in observer.TASK_PROGRAM


@pytest.mark.parametrize("mode", ["ready", "multiple", "missing", "zero", "unavailable", "never"])
def test_observer_reads_native_seconds_from_the_fixed_task(mode):
    import shutil
    import subprocess

    shell = shutil.which("powershell.exe") or shutil.which("pwsh")
    if not shell:
        pytest.skip("PowerShell required for the task adapter")
    stubs = r"""
$ErrorActionPreference='Stop'
class LocalScheduler {
    [bool]$connected
    [void]Connect() { $this.connected=$true }
    [object]GetFolder([string]$folder) {
        if (!$this.connected -or $folder -ne '\') { throw 'wrong folder' }
        return $this
    }
    [object]GetTask([string]$name) {
        if ($name -ne 'ETF-Local-Live-Compute' -or $global:mode -eq 'unavailable') { throw 'unavailable' }
        return $global:native
    }
}
function New-Object($ComObject) {
    if ($ComObject -ne 'Schedule.Service') { throw 'only local Task Scheduler' }
    return [LocalScheduler]::new()
}
function Get-ScheduledTask($TaskName,$TaskPath) {
    if ($TaskName -ne 'ETF-Local-Live-Compute' -or $TaskPath -ne '\') { throw 'wrong task' }
    $action=[pscustomobject]@{Arguments='--expected-sha __SHA__ --ignored private-fixture'}
    $actions=@($action)
    if ($global:mode -eq 'multiple') { $actions+=@($action) }
    return [pscustomobject]@{State='Ready';Actions=$actions}
}
function Get-ScheduledTaskInfo { throw 'do not use unreliable time fields' }
$global:mode='__MODE__'
$global:native=[pscustomobject]@{
    LastTaskResult=-2147024894
    LastRunTime=[datetime]'2026-06-18T14:50:07+08:00'
    NextRunTime=[datetime]'2026-06-18T14:55:00+08:00'
}
if ($global:mode -eq 'missing') { $global:native.NextRunTime=$null }
if ($global:mode -eq 'zero') { $global:native.LastRunTime=[datetime]::FromOADate(0) }
if ($global:mode -eq 'never') { $global:native.LastTaskResult=0x41303 }
"""
    program = stubs.replace("__SHA__", SHA).replace("__MODE__", mode) + observer.TASK_PROGRAM
    result = subprocess.run(
        [shell, "-NoProfile", "-NonInteractive", "-Command", program],
        text=True, capture_output=True, timeout=20,
    )
    assert "private-fixture" not in result.stdout
    if mode not in ("ready", "multiple"):
        assert result.returncode != 0 and not result.stdout.strip()
        return
    assert result.returncode == 0, result.stderr
    actual = json.loads(result.stdout)
    assert datetime.fromisoformat(actual.pop("last_run_at")) == datetime.fromisoformat("2026-06-18T14:50:07+08:00")
    assert datetime.fromisoformat(actual.pop("next_run_at")) == datetime.fromisoformat("2026-06-18T14:55:00+08:00")
    assert actual == {"task_name": "ETF-Local-Live-Compute", "state": "Ready",
                      "last_result": 2147942402, "action_sha": SHA if mode == "ready" else None}


@pytest.mark.parametrize(("role", "field", "value"), [
    ("api", "restart_count", 1), ("worker", "restart_count", False),
    ("api", "restart_count", -1), ("api", "oom_killed", True),
    ("scheduler", "oom_killed", 0), ("worker", "health", "disabled"),
    ("scheduler", "health", "healthy"), ("api", "image_id", "hidden-image"),
    ("worker", "state", "hidden-state"), ("scheduler", "scheduler_enabled", True),
    ("api", "workspace_research_source", "hidden-source"),
])
def test_unhealthy_capture_names_only_role_and_failed_field(owned, role, field, value):
    when = datetime(2026, 10, 16, 13, 50, tzinfo=ZONE)
    runner = Runner(when)
    next(r for r in runner.runtime["services"] if r["role"] == role)[field] = value
    attempt = invoke(owned, when=when, runner=runner)
    assert attempt["state"] == "UNKNOWN"
    assert attempt["reason"] == "runtime_not_expected_healthy_read_only"
    assert attempt["runtime_failures"] == {role: [field]}
    path = owned / "receipts/stability-observations/2026-10-16"
    saved = next((path / "attempts").glob("*.json")).read_text(encoding="utf-8")
    assert json.loads(saved)["runtime_failures"] == attempt["runtime_failures"]
    assert "hidden-" not in saved
    assert not (path / "before.json").exists()
    after = invoke(owned, mode="after", when=when.replace(hour=17, minute=51))
    assert after["reason"] == "before_capture_missing"


def test_health_reports_all_failures_without_runtime_values(owned):
    when = datetime(2026, 10, 16, 13, 50, tzinfo=ZONE)
    runner = Runner(when)
    runner.runtime["services"][0].update(restart_count=4, oom_killed=True)
    runner.runtime["services"][1].update(state="hidden-state")
    assert invoke(owned, runner=runner)["runtime_failures"] == {
        "api": ["restart_count", "oom_killed"], "worker": ["state"],
    }


def test_single_api_runtime_is_explicit_and_requires_both_endpoints():
    from app.workspace.local_stability import _runtime
    start = datetime(2026, 10, 16, 13, 50, tzinfo=ZONE)
    a, b = runtime(start), runtime(start.replace(hour=18))
    for row in (a, b):
        row.update(producer_source_sha=SHA, producer_config_hash=CONFIG, api_only=True)
        row["services"] = row["services"][:1]
    assert _runtime(a, b, SHA, IMAGE, SHA, CONFIG)["state"] != "PASS"
    assert _runtime(a, b, SHA, IMAGE, SHA, CONFIG, api_only=True)["state"] == "PASS"
    b.pop("api_only")
    assert _runtime(a, b, SHA, IMAGE, SHA, CONFIG, api_only=True)["state"] != "PASS"
