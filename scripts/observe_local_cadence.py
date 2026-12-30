"""Read-only, bounded observations for two real trading-session acceptance.

Uses the owner's existing SSH alias, an audited read-only PostgreSQL capture
helper, selected Docker metadata and Windows task metadata. No deployment,
database writes, event-history inference, credentials or automatic retries.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import time
from datetime import date, datetime, time as day_time, timedelta, timezone
from pathlib import Path, PurePosixPath
from uuid import uuid4

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "backend"))

from app.services.trading_calendar_service import TradingCalendarService
from app.core.config import Settings
from app.workspace.local_job_ledger import LocalJobLedger
from app.workspace.local_schedule import LocalRunLock, SHANGHAI
from app.workspace.local_stability import (
    DEFAULT_DEADLINES, METRICS, REPORT_VERSION, SLOTS, _cloud, assess_session,
    receipt_is_on_time, record_stability, runtime_health_failures, stability_report_path, summarize_stability,
)

DOWNLOAD_ROOT = Path(r"E:\Claude_allow\Download\Codex")
REMOTE_DIRECTORY = PurePosixPath("/opt/china-fund-decision/release-phase1-final-9fe9fe8-20261015")
REMOTE_HELPER = str(REMOTE_DIRECTORY / "capture_research_counts_host36_v3.py")
SSH_OPTIONS = ["-o", "BatchMode=yes", "-o", "ConnectTimeout=10"]
GIT_SSH = r"D:\Program Files\Git\usr\bin\ssh.exe"
NATURAL_TRIGGER = {"state": "NOT_RUN", "reason": "task operational metadata is not Windows task-history proof"}

# Docker emits only the required fields and allowlisted environment keys.
# Neither complete inspect JSON, healthcheck output nor Config.Env is printed.
RUNTIME_PROGRAM = r'''
import datetime,json,re,subprocess,sys
api_only=len(sys.argv)==3 and sys.argv[2]=='--api-only'
if len(sys.argv)>2 and not api_only: raise RuntimeError('invalid runtime project')
project=sys.argv[1] if len(sys.argv)>=2 else None
if project is not None and not re.fullmatch(r'etf-v1-0-[0-9]+-[0-9a-f]{8}',project):
    raise RuntimeError('invalid runtime project')
roles=('api',) if api_only else ('api','worker','scheduler')
def only_api():
    fmt='{{.Label "com.docker.compose.service"}}|{{.Names}}|{{.ID}}'
    result=subprocess.run(['docker','ps','--no-trunc','--filter','label=com.docker.compose.project='+project,
                           '--format',fmt],stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=15,check=True)
    members=[line for line in result.stdout.decode().splitlines()
             if line.split('|')[0] in ('api','worker','scheduler')]
    if len(members)!=1 or not re.fullmatch(r'api\|'+re.escape(project)+r'-api-1\|[0-9a-f]{64}',members[0]):
        raise RuntimeError('unexpected display roles')
    return members[0].split('|')[-1]
if api_only: pinned_api=only_api()
if project is None:
    names=[(role,'etf-workspace-v108-production-'+role) for role in roles]
    keys=('GIT_COMMIT_SHA','SCHEDULER_ENABLED','WORKSPACE_RESEARCH_SOURCE')
else:
    names=[(role,project+'-'+role+'-1') for role in roles]
    keys=('GIT_COMMIT_SHA','SCHEDULER_ENABLED','WORKSPACE_RESEARCH_SOURCE','SHADOW_SYNC_CODE_SHA','SHADOW_SYNC_CONFIG_HASH')
template='{"state":{{json .State.Status}},"started_at":{{json .State.StartedAt}},"restart_count":{{json .RestartCount}},"oom_killed":{{json .State.OOMKilled}},"image_id":{{json .Image}},"health":{{if .State.Health}}{{json .State.Health.Status}}{{else}}null{{end}},"healthcheck_test":{{if .Config.Healthcheck}}{{json .Config.Healthcheck.Test}}{{else}}null{{end}}}{{printf "\\n"}}'
tests=['(eq (printf "%%.%ds" .) "%s=")' % (len(key)+1,key) for key in keys]
template+='{{range .Config.Env}}{{if or '+' '.join(tests)+'}}{{json .}}{{printf "\\n"}}{{end}}{{end}}'
services=[]
sources=[]
producer_sources=[]
producer_configs=[]
for role,name in names:
    result=subprocess.run(['docker','inspect','--format',template,pinned_api if api_only else name],stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=25)
    if result.returncode: raise RuntimeError('runtime inspection failed')
    lines=result.stdout.decode('utf-8').strip().splitlines()
    value=json.loads(lines[0]); env={}
    for line in lines[1:]:
        key,item=json.loads(line).split('=',1)
        if key not in keys or key in env: raise RuntimeError('invalid selected metadata')
        env[key]=item
    producer_source=env.get('GIT_COMMIT_SHA','')
    if not re.fullmatch(r'[0-9a-f]{40}',producer_source): raise RuntimeError('producer source metadata missing')
    if project is None:
        source=producer_source
    else:
        config=env.get('SHADOW_SYNC_CONFIG_HASH','')
        if env.get('SHADOW_SYNC_CODE_SHA')!=producer_source or not re.fullmatch(r'[0-9a-f]{64}',config):
            raise RuntimeError('shadow producer identity mismatch')
        result=subprocess.run(['docker','image','inspect','--format','{{index .Config.Labels "org.opencontainers.image.revision"}}',value['image_id']],stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=25)
        if result.returncode: raise RuntimeError('image source metadata missing')
        source=result.stdout.decode('ascii').strip()
        producer_sources.append(producer_source)
        producer_configs.append(config)
    if not re.fullmatch(r'[0-9a-f]{40}',source): raise RuntimeError('source metadata missing')
    sources.append(source)
    enabled=env.get('SCHEDULER_ENABLED','').lower()
    value['scheduler_enabled']=False if enabled=='false' else True if enabled=='true' else None
    value['workspace_research_source']=env.get('WORKSPACE_RESEARCH_SOURCE')
    value['role']=role
    if role=='scheduler' and (value['healthcheck_test']==['NONE'] or (project is not None and value['healthcheck_test'] is None)):
        value['health']='disabled'
    value.pop('healthcheck_test')
    services.append(value)
if len(set(sources))!=1: raise RuntimeError('mixed source metadata')
if project is not None and (len(set(producer_sources))!=1 or len(set(producer_configs))!=1):
    raise RuntimeError('mixed producer metadata')
report={'captured_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'source_sha':sources[0],'services':services}
if project is not None:
    report.update(producer_source_sha=producer_sources[0],producer_config_hash=producer_configs[0])
if api_only:
    if only_api()!=pinned_api: raise RuntimeError('display changed during capture')
    report['api_only']=True
print(json.dumps(report))
'''

TASK_PROGRAM = r'''
$ErrorActionPreference='Stop'
$name='ETF-Local-Live-Compute'
$task=Get-ScheduledTask -TaskPath '\' -TaskName $name
# The CIM provider can repeat the minute in the seconds field.
$scheduler=New-Object -ComObject 'Schedule.Service'
$scheduler.Connect()
$info=$scheduler.GetFolder('\').GetTask($name)
$last=$info.LastRunTime
$next=$info.NextRunTime
$result=$info.LastTaskResult
if ($null -eq $result -or $result -eq 0x41303 -or
    $last -isnot [datetime] -or $next -isnot [datetime] -or
    $last -le [datetime]::FromOADate(0) -or $next -le [datetime]::FromOADate(0)) {
    throw 'Task timing unavailable'
}
$actionSha=$null
if ($task.Actions.Count -eq 1 -and $task.Actions[0].Arguments -match '--expected-sha\s+([a-f0-9]{40})(?:\s|$)') {$actionSha=$Matches[1]}
[ordered]@{
    task_name=$name
    state=[string]$task.State
    last_result=([long]$result -band 4294967295L)
    last_run_at=([DateTimeOffset]$last).ToString('o')
    next_run_at=([DateTimeOffset]$next).ToString('o')
    action_sha=$actionSha
}|ConvertTo-Json -Compress
'''


class ObservationError(Exception):
    """Only constant, public reason codes are passed here."""


def _safe_path(path: Path) -> Path:
    path = path.absolute()
    for current in (path, *path.parents):
        if current.is_symlink() or (hasattr(current, "is_junction") and current.is_junction()):
            raise ValueError("owned non-reparse path required")
    return path


def _json(text: str):
    def unique(pairs):
        value = {}
        for key, item in pairs:
            if key in value:
                raise ObservationError("duplicate_observation_field")
            value[key] = item
        return value
    def nonfinite(_):
        raise ObservationError("nonfinite_observation")
    value = json.loads(text, object_pairs_hook=unique, parse_constant=nonfinite)
    if not isinstance(value, dict):
        raise ObservationError("observation_object_required")
    return value


def _read(path: Path) -> dict:
    if _safe_path(path).stat().st_size > 1024 * 1024:
        raise ObservationError("observation_input_over_budget")
    return _json(path.read_text(encoding="utf-8-sig"))


def _immutable(path: Path, value: dict) -> None:
    _safe_path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True).encode("utf-8")
    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    with os.fdopen(fd, "wb") as handle:
        handle.write(payload)
        handle.flush()
        os.fsync(handle.fileno())


def _run(command: list[str], *, runner, deadline: float, input: str | None = None):
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise ObservationError("capture_deadline_exceeded")
    result = runner(command, input=input, text=True, capture_output=True,
                    timeout=min(110, remaining), check=False)
    if result.returncode:
        raise ObservationError("observation_command_failed")
    if len(result.stdout.encode("utf-8")) > 1024 * 1024:
        raise ObservationError("observation_output_over_budget")
    return result.stdout


def _capture(mode, session, *, runner, deadline, runtime_project=None, api_only=False):
    if runtime_project is not None:
        if re.fullmatch(r"etf-v1-0-[0-9]+-[0-9a-f]{8}", runtime_project) is None:
            raise ObservationError("invalid_runtime_project")
        program = (PROJECT_ROOT / "scripts" / "capture_research_counts_readonly.py").read_text(encoding="utf-8")
        raw = _run([GIT_SSH, *SSH_OPTIONS, "aliyun-etf", "docker", "exec", "-i",
                    runtime_project + "-api-1", "python3", "-B", "-"], runner=runner, deadline=deadline, input=program)
        cloud = _json(raw)
        cloud_sha256 = hashlib.sha256(raw.encode("utf-8")).hexdigest()
    else:
        response = _json(_run(["ssh", *SSH_OPTIONS, "aliyun-etf", "python3", REMOTE_HELPER, mode],
                          runner=runner, deadline=deadline))
        receipt = response.get("receipt")
        pattern = re.escape(str(REMOTE_DIRECTORY)) + rf"/research-counts-{mode}-[0-9]+\.json"
        if (response.get("readonly") is not True or response.get("tables") != 14
                or not isinstance(receipt, str) or re.fullmatch(pattern, receipt) is None):
            raise ObservationError("unapproved_cloud_receipt")
        download = _safe_path(DOWNLOAD_ROOT / f"ETF-cadence-observation-{session.isoformat()}")
        download.mkdir(parents=True, exist_ok=True)
        target = download / f"{mode}-{uuid4().hex}.json"
        _run(["scp", *SSH_OPTIONS, f"aliyun-etf:{receipt}", str(target)], runner=runner, deadline=deadline)
        cloud = _read(target)
        cloud_sha256 = hashlib.sha256(target.read_bytes()).hexdigest()
    _cloud(cloud)
    # Strip unknown fields rather than copying an arbitrary input into F: receipts.
    cloud = {key: cloud[key] for key in ("captured_at", "transaction_read_only", "transaction_isolation",
                                        "database_oid", "server_start", "stats_reset", "schema_heads", "tables")}
    cloud["tables"] = [{key: row[key] for key in ("table_name", *METRICS)} for row in cloud["tables"]]
    runtime_command = [GIT_SSH if runtime_project is not None else "ssh", *SSH_OPTIONS, "aliyun-etf", "python3", "-"]
    if runtime_project is not None:
        runtime_command.append(runtime_project)
    if api_only:
        runtime_command.append("--api-only")
    runtime = _json(_run(runtime_command, runner=runner, deadline=deadline, input=RUNTIME_PROGRAM))
    task = _json(_run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", TASK_PROGRAM],
                     runner=runner, deadline=deadline))
    runtime_keys = ("captured_at", "source_sha", "services")
    if runtime_project is not None:
        runtime_keys += ("producer_source_sha", "producer_config_hash")
    if runtime.get("api_only", False) is not api_only:
        raise ObservationError("runtime_topology_mismatch")
    if api_only:
        runtime_keys += ("api_only",)
    runtime = {key: runtime[key] for key in runtime_keys}
    service_keys = ("role", "image_id", "state", "health", "restart_count", "oom_killed", "started_at",
                    "scheduler_enabled", "workspace_research_source")
    runtime["services"] = [{key: row[key] for key in service_keys} for row in runtime["services"]]
    task = {key: task[key] for key in ("task_name", "state", "last_result", "last_run_at", "next_run_at", "action_sha")}
    return {"cloud": cloud, "runtime": runtime, "windows_task": task,
            "cloud_capture_sha256": cloud_sha256}


def load_ledger(root: Path, session: date) -> dict:
    if not _safe_path(root / "state" / "schedule.sqlite3").is_file():
        raise ObservationError("ledger_missing")
    return LocalJobLedger(root).summary(session.isoformat())


def _complete_delivery_report(report: dict, as_of: datetime) -> bool:
    """Validate the stored operational verdict before counting a trade day."""
    try:
        session = date.fromisoformat(report["session"])
        generated = datetime.fromisoformat(report["generated_at"].replace("Z", "+00:00"))
        cutoff = datetime.combine(session, day_time.fromisoformat("17:40"), SHANGHAI)
        cutoff += timedelta(seconds=DEFAULT_DEADLINES["17:40"])
        if generated.tzinfo is None or generated < cutoff or generated > as_of:
            return False
        checks = report["checks"]
        if any(checks[name]["state"] != "PASS" for name in
               ("delivery", "cloud_zero_growth", "runtime", "observation_window")):
            return False
        for name in ("cloud_zero_growth", "runtime"):
            observed = datetime.fromisoformat(checks[name]["after_at"].replace("Z", "+00:00"))
            if observed.tzinfo is None or not cutoff <= observed <= generated:
                return False
        slots = checks["delivery"]["slots"]
        if not isinstance(slots, list) or len(slots) != len(SLOTS):
            return False
        expected = {f"{session.isoformat()} {slot}" for slot in SLOTS}
        if {slot["slot_id"] for slot in slots} != expected:
            return False
        required = ("receipt_matched", "identity_matched", "monotonic_delivery",
                    "input_window_valid", "research_coverage_accepted", "on_time")
        for row in slots:
            if (row["state"] != "PASS" or row["execution"]["state"] != "PASS"
                    or any(row.get(field) is not True for field in required)):
                return False
            received = datetime.fromisoformat(row["first_qualified_received_at"])
            slot = row["slot_id"].split()[1]
            planned = datetime.combine(session, day_time.fromisoformat(slot), SHANGHAI)
            if (received.tzinfo is None or received > generated
                    or not receipt_is_on_time(slot, planned, received, DEFAULT_DEADLINES[slot])):
                return False
        return True
    except (KeyError, TypeError, ValueError, AttributeError):
        return False


def _summary(root: Path, identity: dict, *, as_of: datetime) -> dict:
    reports = []
    folder = _safe_path(root / "receipts" / "stability")
    for path in sorted(folder.glob("*.json")):
        report = _read(path)
        if report.get("identity") == identity:
            if (report.get("report_version") == REPORT_VERSION and report.get("state") == "PASS"
                    and not _complete_delivery_report(report, as_of)):
                report = {**report, "state": "PARTIAL", "reason": "incomplete_or_early_delivery_report"}
            reports.append(report)
    return {**summarize_stability(reports), "identity": identity, "natural_trigger": NATURAL_TRIGGER}


def observe(*, mode: str, root: Path, session: date, expected_source_sha: str,
            expected_config_hash: str, expected_image_id: str, expected_scope_hash: str | None = None,
            expected_runtime_source_sha: str | None = None, runtime_project: str | None = None,
            api_only: bool = False, calendar=None, now=lambda: datetime.now(timezone.utc), runner=subprocess.run) -> dict:
    root = _safe_path(Path(root))
    if not _safe_path(root / ".local-live").is_file():
        raise ValueError("owned .local-live root required")
    identity = {"source_sha": expected_source_sha, "config_hash": expected_config_hash,
                "image_id": expected_image_id, "scope_hash": expected_scope_hash}
    if (re.fullmatch(r"[0-9a-f]{40}", expected_source_sha) is None
            or re.fullmatch(r"[0-9a-f]{64}", expected_config_hash) is None
            or re.fullmatch(r"sha256:[0-9a-f]{64}", expected_image_id) is None
            or (expected_scope_hash is not None and re.fullmatch(r"[0-9a-f]{64}", expected_scope_hash) is None)):
        raise ValueError("fixed observation identities required")
    runtime_source = expected_runtime_source_sha or expected_source_sha
    if re.fullmatch(r"[0-9a-f]{40}", runtime_source) is None:
        raise ValueError("fixed runtime source identity required")
    if runtime_project is not None and (re.fullmatch(r"etf-v1-0-[0-9]+-[0-9a-f]{8}", runtime_project) is None
            or not runtime_project.endswith("-" + runtime_source[:8])):
        raise ValueError("invalid runtime project identity")
    if runtime_source != expected_source_sha and runtime_project is None:
        raise ValueError("modern runtime project required for separate runtime source")
    if runtime_source != expected_source_sha:
        identity["runtime_source_sha"] = runtime_source
    if runtime_project is not None:
        identity["runtime_project"] = runtime_project
    if type(api_only) is not bool or (api_only and not runtime_project):
        raise ValueError("single API requires a pinned runtime project")
    if api_only:
        identity["api_only"] = True
    if mode == "summary":
        summary_time = now()
        if summary_time.tzinfo is None:
            raise ValueError("observation clock requires timezone")
        return _summary(root, identity, as_of=summary_time)
    if mode not in {"before", "after"}:
        raise ValueError("before/after/summary mode required")
    current = now()
    if current.tzinfo is None:
        raise ValueError("observation clock requires timezone")
    local = current.astimezone(SHANGHAI)
    folder = _safe_path(root / "receipts" / "stability-observations" / session.isoformat())
    attempt = {"mode": mode, "session": session.isoformat(), "attempt_id": uuid4().hex,
               "started_at": current.isoformat(), "state": "PARTIAL", "identity": identity,
               "natural_trigger": NATURAL_TRIGGER}
    lock = LocalRunLock(_safe_path(root / ".stability-observer.lock"))
    if not lock.acquire():
        return {**attempt, "reason": "observer_already_running"}
    try:
        decision = (calendar or TradingCalendarService(Settings(_env_file=None))).decision(session)
        if local.date() != session or not decision.verified or not decision.is_trade_day:
            raise ObservationError("verified_current_trading_session_required")
        # The final 17:40 slot has a 600-second delivery deadline. Evaluate only
        # after that deadline, once all twelve slot outcomes can be observed.
        lower, upper = (day_time(13, 50), day_time(13, 55)) if mode == "before" else (day_time(17, 50), day_time(18, 30))
        if not lower <= local.time() < upper:
            raise ObservationError("observation_window_missed")
        saved = folder / f"{mode}.json"
        if mode == "after" and not (folder / "before.json").is_file():
            raise ObservationError("before_capture_missing")
        if saved.exists():
            capture = _read(saved)
            if capture.get("identity") != identity:
                raise ObservationError("capture_identity_mismatch")
            if mode == "before":
                return {**attempt, "state": "ALREADY_CAPTURED"}
        else:
            capture = _capture(mode, session, runner=runner, deadline=time.monotonic() + 120,
                               runtime_project=runtime_project, api_only=api_only)
            runtime = capture["runtime"]
            if (runtime.get("source_sha") != runtime_source
                    or (runtime_project is not None and (runtime.get("producer_source_sha") != expected_source_sha
                                                       or runtime.get("producer_config_hash") != expected_config_hash))
                    or capture["windows_task"].get("action_sha") != expected_source_sha):
                raise ObservationError("runtime_or_task_source_mismatch")
            roles = {"api"} if api_only else {"api", "worker", "scheduler"}
            if len(runtime["services"]) != len(roles) or {row["role"] for row in runtime["services"]} != roles:
                raise ObservationError("runtime_roles_missing")
            failures = runtime_health_failures(runtime["services"], expected_image_id)
            if failures:
                attempt["runtime_failures"] = failures
                raise ObservationError("runtime_not_expected_healthy_read_only")
            capture.update(identity=identity, session=session.isoformat(), mode=mode,
                           natural_trigger=NATURAL_TRIGGER)
            _immutable(saved, capture)
        if mode == "after":
            for item in (capture["cloud"], capture["runtime"]):
                observed_at = datetime.fromisoformat(item["captured_at"].replace("Z", "+00:00"))
                if (observed_at.tzinfo is None or observed_at.astimezone(SHANGHAI).date() != session
                        or observed_at.astimezone(SHANGHAI).time() < lower
                        or observed_at.astimezone(SHANGHAI).time() >= upper or observed_at > now()):
                    raise ObservationError("observation_capture_outside_window")
        if mode == "before":
            attempt["state"] = "CAPTURED"
        else:
            before = _read(folder / "before.json")
            if before.get("identity") != identity:
                raise ObservationError("baseline_identity_mismatch")
            report = assess_session(session=session, ledger_summary=load_ledger(root, session),
                cloud_before=before["cloud"], cloud_after=capture["cloud"],
                runtime_before=before["runtime"], runtime_after=capture["runtime"],
                expected_source_sha=expected_source_sha, expected_config_hash=expected_config_hash,
                expected_image_id=expected_image_id, expected_scope_hash=expected_scope_hash,
                expected_runtime_source_sha=expected_runtime_source_sha, expected_runtime_project=runtime_project, api_only=api_only,
                expected_observation_end=datetime.combine(session, lower, SHANGHAI),
                calendar=calendar, as_of=now())
            report["natural_trigger"] = NATURAL_TRIGGER
            _safe_path(stability_report_path(root, session))
            report_path = record_stability(root, report)
            attempt.update(state=report["state"], two_day_state=_summary(root, identity, as_of=now())["state"],
                           report_file=report_path.relative_to(root).as_posix())
    except ObservationError as exc:
        attempt.update(reason=str(exc), state="PARTIAL" if str(exc) in {
            "verified_current_trading_session_required", "observation_window_missed", "before_capture_missing", "ledger_missing"} else "UNKNOWN")
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
        attempt.update(state="UNKNOWN", reason="invalid_or_unavailable_observation")
    finally:
        try:
            attempt["finished_at"] = now().isoformat()
            _immutable(folder / "attempts" / f"{attempt['attempt_id']}.json", attempt)
        finally:
            lock.release()
    return attempt


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("before", "after", "summary"))
    parser.add_argument("--root", required=True)
    parser.add_argument("--session", default=None)
    parser.add_argument("--expected-source-sha", required=True)
    parser.add_argument("--expected-config-hash", required=True)
    parser.add_argument("--expected-image-id", required=True)
    parser.add_argument("--expected-scope-hash")
    parser.add_argument("--expected-runtime-source-sha")
    parser.add_argument("--runtime-project")
    parser.add_argument("--api-only", action="store_true")
    args = parser.parse_args(argv)
    report = observe(mode=args.mode, root=Path(args.root),
        session=date.fromisoformat(args.session) if args.session else datetime.now(SHANGHAI).date(),
        expected_source_sha=args.expected_source_sha, expected_config_hash=args.expected_config_hash,
        expected_image_id=args.expected_image_id, expected_scope_hash=args.expected_scope_hash,
        expected_runtime_source_sha=args.expected_runtime_source_sha, runtime_project=args.runtime_project, api_only=args.api_only)
    print(json.dumps(report, ensure_ascii=False, allow_nan=False))
    return 0 if report["state"] in {"CAPTURED", "ALREADY_CAPTURED", "PASS"} else 1


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, TypeError, KeyError):
        print(json.dumps({"state": "UNKNOWN", "reason": "invalid_or_unavailable_observation"}))
        raise SystemExit(2)
