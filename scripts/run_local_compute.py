#!/usr/bin/env python3
"""CLI for local deterministic compute and export."""
from __future__ import annotations

import argparse
import json
import os
import sys
from contextlib import contextmanager
from pathlib import Path
from time import monotonic

# Add project root to sys.path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "backend"))

from app.workspace.local_compute import (
    compute_board_only,
    compute_local,
    doctor_check,
    export_local_v2,
    local_settings,
    load_local_config,
    validate_provider_admission,
    OPTIONAL_TASK_PARTS,
    optional_result_available,
    closed_session_result_accepted, settled_daily_result_accepted,
    partial_settlement_result_accepted,
    expected_intraday_skip,
    compute_local_fast,
    create_base_manifest,
    validate_base_manifest,
    validate_fast_result,
    build_execution_lineage,
)
from app.workspace.local_schedule import LocalRunLock
from app.workspace.local_atomic import write_json_atomic
from app.workspace.local_execution import execution_identity
from app.workspace.local_job_ledger import public_error_type
from app.workspace import display_scope


def scope_block(root, error):
    """Persist and print a bounded, readable approved-scope rejection."""
    from datetime import datetime, timezone
    payload = {'status': 'export_blocked', 'reason': getattr(error, 'code', 'scope_mismatch')}
    for key in ('expected_count', 'actual_count', 'missing', 'unexpected'):
        value = getattr(error, key, None)
        if value is not None:
            payload[key] = value
    for key in ('missing_truncated', 'unexpected_truncated'):
        if getattr(error, key, False):
            payload[key] = True
    payload['checked_at'] = datetime.now(timezone.utc).isoformat()
    try:
        outbox = Path(root) / 'outbox'
        outbox.mkdir(parents=True, exist_ok=True)
        write_json_atomic(outbox / 'last_export_error.json', payload)
    except Exception:
        pass
    print(json.dumps(payload, ensure_ascii=False))
    return 1


@contextmanager
def phase_diagnostic(args, phase):
    """Report only fixed phase/category metadata and monotonic elapsed time."""
    setattr(args, '_active_phase', phase)
    started = monotonic()
    event = {'status': 'failed', 'error_type': 'Exception', 'reason': f'{phase}_failed'}
    try:
        yield
    except BaseException as exc:
        event = {'status': 'failed', 'error_type': public_error_type(exc), 'reason': f'{phase}_failed'}
        raise
    else:
        event = {'status': 'succeeded'}
    finally:
        if callback := getattr(args, '_on_diagnostic', None):
            callback(phase, duration_seconds=max(0, monotonic() - started), **event)


def read_execution(args):
    root = Path(args.root)
    database = Path(args.db) if args.db else root / 'db' / 'research.sqlite3'
    config = Path(args.config) if args.config else root / 'config' / 'live.json'
    try:
        if not config.is_file() or config.is_symlink():
            raise ValueError('local config file required')
        raw = config.read_bytes()
    except OSError:
        raise ValueError('local config file required') from None
    cfg = load_local_config(root, config, content=raw)
    settings = local_settings(root, database, profile=args.profile, market_provider=args.provider)
    identity = execution_identity(raw, database=database, profile=args.profile, provider=args.provider,
        private_research=getattr(args, 'private_research', False),
        closed_session_research=getattr(args, 'closed_session_research', False),
        sync_url=getattr(args, 'sync_url', None) or 'https://etf.joviluma.com/api/shadow/sync')
    return cfg, settings, identity, raw


def get_current_git_sha() -> str:
    import subprocess
    import sys
    cf = 0x08000000 if sys.platform == "win32" else 0
    # Hard gate: verify that tracked runtime code (backend, scripts, config) has NO uncommitted changes
    status_proc = subprocess.run(
        ["git", "status", "--porcelain", "--untracked-files=all", "backend/", "scripts/", "config/", "frontend/", "pyproject.toml"],
        cwd=str(PROJECT_ROOT),
        capture_output=True,
        text=True,
        check=True,
        creationflags=cf,
    )
    if status_proc.stdout.strip():
        raise RuntimeError("uncommitted runtime modifications detected in repo")

    res = subprocess.run(["git", "rev-parse", "HEAD"], cwd=str(PROJECT_ROOT), capture_output=True, text=True, check=True, creationflags=cf)
    sha = res.stdout.strip()
    if not sha or len(sha) < 40 or set(sha) == {"0"}:
        raise RuntimeError("git rev-parse HEAD failed to return a valid non-zero commit SHA")
    return sha


def cmd_doctor(args: argparse.Namespace) -> int:
    root = Path(args.root)
    database = Path(args.db) if args.db else root / "db" / "research.sqlite3"
    result = doctor_check(root, database, profile=args.profile)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0 if all(result.get(key) for key in ("root_exists", "marker_exists", "database_exists", "disk_sufficient")) else 1


def save_receipt(path: Path, manifest: dict, receipt: dict) -> dict:
    """Keep a durable first receipt if the process stopped before ledger commit."""
    from datetime import datetime
    from app.workspace.shadow_client import _unique_object, _validate_receipt

    def linked(item):
        return item.is_symlink() or (hasattr(item, "is_junction") and item.is_junction())

    if linked(path) or linked(path.parent):
        raise ValueError("unsafe receipt path")
    _validate_receipt(receipt, manifest, "local-display-v2")
    if not path.exists():
        # The client has validated the response. A duplicate alone proves no first time.
        write_json_atomic(path, receipt)
        return receipt
    if not path.is_file() or path.stat().st_size > 4096:
        raise ValueError("invalid stored receipt")
    with path.open("rb") as stream:
        data = stream.read(4097)
    if len(data) > 4096:
        raise ValueError("invalid stored receipt")
    original = json.loads(data.decode("utf-8"), object_pairs_hook=_unique_object)
    _validate_receipt(original, manifest, "local-display-v2")
    if original == receipt:
        return original
    recorded = datetime.fromisoformat(original["received_at"])
    if (receipt["status"] != "already_accepted"
            or recorded > datetime.fromisoformat(receipt["received_at"])
            or (original["status"] == "accepted" and not (
                datetime.fromisoformat(manifest["generated_at"]) <= recorded
                < datetime.fromisoformat(manifest["expires_at"])))):
        raise ValueError("conflicting delivery evidence")
    retry = path.with_name("retry-" + path.name)
    if linked(retry):
        raise ValueError("unsafe replay receipt path")
    write_json_atomic(retry, receipt)
    return original


def cmd_run(args: argparse.Namespace) -> int:
    import time
    from datetime import datetime
    from zoneinfo import ZoneInfo
    from app.services.settlement import settled_session

    root = Path(args.root)
    config_path = Path(args.config) if args.config else root / "config" / "live.json"
    sha = get_current_git_sha()
    expected = getattr(args, "expected_sha", None)
    if expected and expected != sha:
        raise ValueError("configured code identity mismatch")
    if args.profile == "live" and not expected:
        raise ValueError("live execution requires --expected-sha")
    if args.profile == "mock" and not args.no_upload:
        raise ValueError("mock profile cannot upload")
    cfg, settings, execution, original_config = read_execution(args)
    # Sample the settled-session clock exactly once per run. base_validation and
    # base preparation each used to call datetime.now() on their own, so a run
    # that straddled SETTLEMENT_CUTOFF (15:15) validated against one trade date
    # and stamped the base with the next one. Every base_manifest call below
    # shares this single sample, keeping one run on one settled session.
    run_now = datetime.now(settings.timezone)
    universe = cfg["universe"]
    if args.profile == "live" and not getattr(args, "compute_only", False):
        # Producer-side hard gate: a live display run may only export the
        # approved 34-code scope. Check before any compute so a mismatched
        # configuration cannot spend provider calls or write an outbox file.
        try:
            display_scope.assert_approved_display_universe(universe)
        except display_scope.ApprovedScopeError as exc:
            return scope_block(root, exc)
    admission = cfg.get("provider_admission")
    private_research = getattr(args, "private_research", False)
    closed_session_research = getattr(args, "closed_session_research", False)
    if closed_session_research and (not private_research or args.profile != "live"):
        raise ValueError("closed-session research requires explicit live private research scope")
    if args.profile == "live":
        required = "compute" if getattr(args, "compute_only", False) else "export"
        check = validate_provider_admission(args.provider, evidence=admission, purpose=required,
                                            private_research=private_research)
        if not check["operation_permitted"]:
            print(json.dumps({"status": "admission_blocked", "admission": check}, ensure_ascii=False))
            return 1
    def check_execution():
        current_cfg, _, current, _ = read_execution(args)
        if args.profile == 'live' and not validate_provider_admission(args.provider, profile=args.profile,
                evidence=current_cfg.get('provider_admission'), purpose='export',
                private_research=private_research)['operation_permitted']:
            raise ValueError('current provider admission blocked')
        if current != execution or get_current_git_sha() != sha:
            raise ValueError('execution configuration changed')

    # Fix-7: Trading day gate — check verified trade day
    if not args.skip_trade_day_check:
        from app.services.trading_calendar_service import TradingCalendarService
        SHANGHAI = ZoneInfo("Asia/Shanghai")
        today = datetime.now(SHANGHAI).date()
        cal = TradingCalendarService(settings)
        decision = cal.decision(today)
        if not decision.verified:
            print(json.dumps({"status": "calendar_unknown", "date": today.isoformat()}))
            return 1
        if not decision.is_trade_day:
            print(json.dumps({
                "status": "skipped",
                "reason": "non_trading_day_or_unverified",
                "date": today.isoformat(),
                "is_trade_day": decision.is_trade_day,
                "verified": getattr(decision, "verified", False),
            }, ensure_ascii=False))
            return 0

    external_lock = getattr(args, '_external_lock', None)
    lock = external_lock or LocalRunLock(root / ".run.lock")
    if external_lock is not None and (not isinstance(external_lock, LocalRunLock) or external_lock._fd is None):
        raise ValueError('dispatcher execution lock required')
    if external_lock is None and not lock.acquire():
        print(json.dumps({"error": "another local compute task is currently running"}, ensure_ascii=False))
        return 2

    try:
        previous_source = os.environ.get('GIT_COMMIT_SHA')
        os.environ['GIT_COMMIT_SHA'] = sha  # Only this verified process; no persistent configuration change.
        mode = getattr(args, 'cadence_mode', 'full')
        base_path = root / 'state' / 'settled_base.json'
        base = None
        # Share derived history only within this locked invocation. Each validation
        # still reads all inputs. The export transaction recomputes independently.
        history_cache = {}
        if mode in {'fast', 'auto'}:
            try:
                with phase_diagnostic(args, 'base_validation'):
                    base = json.loads(base_path.read_text(encoding='utf-8'))
                    # Cheap date precheck before the full base scan: a previous
                    # session's base can never be reused and a mismatch is the
                    # normal reason auto mode falls back to a full run.
                    if base.get('target_trade_date') != settled_session(settings, run_now).isoformat():
                        raise ValueError('settled session changed')
                    validate_base_manifest(settings, universe, base, code_sha=sha, execution_hash=execution['execution_hash'],
                                           now=run_now, _history_cache=history_cache,
                                           partial_settlement_coverage=base.get('settlement_coverage'))
                mode = 'fast'
            except (OSError, ValueError, TypeError):
                if mode == 'fast':
                    raise ValueError('fast settled base unavailable') from None
                mode = 'full'
                print(json.dumps({'status': 'base_recovery', 'mode': 'full'}))
        observer = getattr(args, '_on_task', None)
        if getattr(args, "board_only", False):
            # Local refresh-then-sync: no market fetch, rebuild board from stored rows, then export + upload.
            results = compute_board_only(settings, universe=universe)
        elif mode in {'fast', 'auto'}:
            results = compute_local_fast(settings, universe, base_manifest=base, code_sha=sha,
                admission=admission, private_research=private_research, on_task=observer,
                execution_hash=execution['execution_hash'], _history_cache=history_cache)
        else:
            results = compute_local(settings, universe=universe, admission=admission, private_research=private_research,
                                    closed_session_research=closed_session_research, on_task=observer,
                                    settlement_slot_id=getattr(args, '_settlement_slot_id', None),
                                    execution_hash=execution['execution_hash'])

        # Check if any required task failed
        if not results:
            print(json.dumps({"status": "compute_failed", "reason": "no_task_results"}))
            return 1
        partial_settlement = next((item for item in results if partial_settlement_result_accepted(
            item, settings=settings, universe=universe)), None)
        # Intraday expected skip is only a candidate here: the ledger validates
        # attempt_no==1 and the recorded facts before writing the terminal state.
        skip = (expected_intraday_skip(results, slot_id=getattr(args, '_settlement_slot_id', None),
                                       universe=universe, now=datetime.now(settings.timezone), settings=settings)
                if mode == 'full' else None)
        if skip is not None:
            print(json.dumps({"status": "expected_skipped", **skip}, ensure_ascii=False))
            return 3
        for task_result in results:
            closed_accepted = closed_session_research and private_research and (closed_session_result_accepted(task_result) or settled_daily_result_accepted(task_result))
            partial_accepted = task_result is partial_settlement
            if (task_result.get("required", True) and task_result.get("status") != "succeeded"
                    and not closed_accepted and not partial_accepted):
                print(json.dumps({"status": "compute_failed", "tasks": results}, indent=2, ensure_ascii=False))
                return 1

        print(json.dumps({"status": "completed", "tasks": results}, indent=2, ensure_ascii=False))
        if mode == 'full' and getattr(args, 'prepare_base', False):
            with phase_diagnostic(args, 'base_validation'):
                # Use completion time for freshness, but never change trade date.
                completed_at = datetime.now(settings.timezone)
                locked_session = settled_session(settings, run_now)
                if settled_session(settings, completed_at) != locked_session:
                    raise ValueError('settled session changed during base preparation')
                # C3: reuse the base already scanned at the end of compute_local.
                # Re-create only when that in-process proof is absent or belongs
                # to a different execution identity/session.
                proof = next((item for item in results if settled_daily_result_accepted(item)), None)
                proof_base = getattr(proof, 'full_base', None) if proof is not None else None
                if (isinstance(proof_base, dict) and proof_base.get('code_sha') == sha
                        and proof_base.get('execution_hash') == execution['execution_hash']
                        and proof_base.get('target_trade_date') == locked_session.isoformat()
                        and proof_base.get('contract_version')):
                    base = proof_base
                else:
                    try:
                        base = create_base_manifest(settings, universe, code_sha=sha,
                                                    now=completed_at, execution_hash=execution['execution_hash'])
                    except ValueError:
                        if partial_settlement is not None:
                            print(json.dumps({"status": "compute_failed",
                                              "reason": "partial_settlement_base_unqualified"}, ensure_ascii=False))
                            return 1
                        raise
                if base.get('target_trade_date') != locked_session.isoformat():
                    raise ValueError('base manifest has missing or mismatched settled session')
                write_json_atomic(base_path, base)
        def validate_fast():
            if mode in {'fast', 'auto'}:
                with phase_diagnostic(args, 'base_validation'):
                    validate_base_manifest(settings, universe, base, code_sha=sha, execution_hash=execution['execution_hash'],
                                           now=run_now, _history_cache=history_cache,
                                           partial_settlement_coverage=base.get('settlement_coverage'))
                    validate_fast_result(settings, universe, results)
        validate_fast()
        if getattr(args, "compute_only", False):
            return 0

        # Export v2 bundle — monotonic sequence: max(current ms, previous max seq + 1)
        if get_current_git_sha() != sha or config_path.read_bytes() != original_config:
            raise ValueError("code/config identity changed during compute")
        if args.profile == "live" and not validate_provider_admission(
            args.provider, evidence=admission, private_research=private_research
        )["operation_permitted"]:
            print(json.dumps({"status": "export_blocked", "reason": "display_or_quality_UNKNOWN"}))
            return 1
        outbox = root / "outbox"
        outbox.mkdir(parents=True, exist_ok=True)
        
        highest_seq = 0
        for bfile in outbox.glob("bundle_*.json"):
            try:
                s_part = bfile.stem.split("_")[1]
                highest_seq = max(highest_seq, int(s_part))
            except (IndexError, ValueError):
                pass

        now_ms = int(time.time() * 1000)
        sequence = max(now_ms, highest_seq + 1)

        unavailable = sorted({OPTIONAL_TASK_PARTS[item["task_name"]] for item in results
                              if item.get("task_name") in OPTIONAL_TASK_PARTS and not optional_result_available(item)})
        # Fast slots never call providers for optional context; they re-publish a same-day
        # full refresh labelled as carried forward, or an honest not_refreshed_today reason.
        carry_optional = mode in {'fast', 'auto'}
        projection_seconds = {}
        projection_diagnostic = getattr(args, '_on_diagnostic', None)
        with phase_diagnostic(args, 'projection_export'):
            check_execution()
            try:
                lineage = (build_execution_lineage(settings, universe, results, base_manifest=base,
                            execution_hash=execution['execution_hash'], config_file_hash=execution['config_file_hash'],
                            mode='fast' if mode == 'fast' else 'full', base_verified=True)
                           if getattr(args, 'prepare_base', False) else None)
                bundle = export_local_v2(settings, sequence=sequence, code_sha=sha, universe=universe,
                                         admission=admission, private_research=private_research, unavailable_parts=unavailable,
                                         closed_session_result=next((item for item in results if closed_session_result_accepted(item)), None),
                                         settled_daily_result=next((item for item in results if settled_daily_result_accepted(item)), None),
                                         execution_lineage=lineage,
                                         settlement_coverage=(partial_settlement.get('settlement_coverage')
                                                              if partial_settlement is not None else None),
                                         carry_optional=carry_optional,
                                         projection_seconds=projection_seconds if projection_diagnostic else None)
            except ValueError:
                if partial_settlement is not None:
                    print(json.dumps({"status": "export_blocked",
                                      "reason": "partial_settlement_base_unqualified"}, ensure_ascii=False))
                    return 1
                raise
        if projection_diagnostic:
            for phase, duration_seconds in projection_seconds.items():
                projection_diagnostic(phase, status='succeeded', duration_seconds=duration_seconds)

        if args.profile == "live":
            # Final gate before the bundle is written (and before an export
            # intent is recorded): the manifest itself must carry the approved
            # 34-code universe, never a silently reduced scope.
            try:
                display_scope.assert_approved_display_universe(bundle.get("manifest", {}).get("universe"))
            except display_scope.ApprovedScopeError as exc:
                return scope_block(root, exc)

        bundle_path = outbox / f"bundle_{bundle['manifest']['sequence']}.json"
        if callback := getattr(args, '_on_export_intent', None):
            callback(bundle, bundle_path)
        with phase_diagnostic(args, 'bundle_write'):
            write_json_atomic(bundle_path, bundle)
        if callback := getattr(args, '_on_export', None):
            callback(bundle, bundle_path)

        print(json.dumps({
            "status": "exported",
            "bundle_file": str(bundle_path),
            "manifest": bundle["manifest"],
        }, indent=2, ensure_ascii=False))

        if not args.no_upload:
            try:
                with phase_diagnostic(args, 'upload_auth'):
                    # Missing or malformed authentication is an observed hard failure.
                    auth_file = root / "config" / "producer_auth.json"
                    auth_data = json.loads(auth_file.read_text(encoding='utf-8'))
                    os.environ["SHADOW_PRODUCER_TOKEN"] = auth_data["producer_token"]
                    os.environ["SHADOW_SIGNING_KEY_ID"] = auth_data["key_id"]
                    os.environ["SHADOW_SIGNING_SECRET"] = auth_data["signing_secret"]
                sync_url = getattr(args, "sync_url", None) or "https://etf.joviluma.com/api/shadow/sync"
                from app.workspace.shadow_client import upload_bundle_auto
                with phase_diagnostic(args, 'pre_upload_validation'):
                    check_execution()
                    validate_fast()
                # <=16 MiB per request (wire and decoded); larger bundles go chunked + atomic commit.
                with phase_diagnostic(args, 'transport_receipt'):
                    receipt = upload_bundle_auto(sync_url, bundle)
                    receipt_path = outbox / f"bundle_{bundle['manifest']['sequence']}.receipt.json"
                    receipt = save_receipt(receipt_path, bundle["manifest"], receipt)
                    if callback := getattr(args, '_on_receipt', None):
                        callback(bundle['manifest'], receipt)
                print(json.dumps({"status": "uploaded", "receipt": receipt}, indent=2, ensure_ascii=False))
            except Exception as exc:
                # Fix-6: upload failure must exit non-zero so Windows Task Scheduler records it
                err_type = public_error_type(exc)
                err_msg = str(exc)
                active_phase = getattr(args, '_active_phase', 'upload_unknown')
                err_payload = {
                    "status": "upload_failed",
                    "error_type": err_type,
                    "error_message": err_msg,
                    "phase": active_phase,
                }
                try:
                    from datetime import datetime, timezone
                    err_file = outbox / "last_upload_error.json"
                    write_json_atomic(err_file, {
                        **err_payload,
                        "timestamp": datetime.now(timezone.utc).isoformat(),
                        "sequence": bundle.get("manifest", {}).get("sequence") if isinstance(bundle, dict) else None,
                    })
                except Exception:
                    pass
                print(json.dumps({"status": "upload_failed", "error_type": err_type}, ensure_ascii=False))
                return 1

        return 0
    finally:
        if previous_source is None:
            os.environ.pop('GIT_COMMIT_SHA', None)
        else:
            os.environ['GIT_COMMIT_SHA'] = previous_source
        if external_lock is None:
            lock.release()


def replay_receipt(url: str, bundle: dict, path: Path) -> dict:
    """Persist the verified original before the separate duplicate, if available."""
    from app.workspace.shadow_client import upload_bundle_auto

    manifest = bundle["manifest"]

    def remember(first):
        save_receipt(path, manifest, first)

    reply = upload_bundle_auto(url, bundle, on_first=remember)
    return save_receipt(path, manifest, reply)


def cmd_dispatch(args: argparse.Namespace) -> int:
    """Minute wake-ups share one durable scheduling and execution owner."""
    from copy import copy
    from datetime import datetime, timezone
    from app.services.trading_calendar_service import TradingCalendarService
    from app.utils.hashing import stable_hash
    from app.workspace.local_dispatch import dispatch_once, load_pending_bundle, tail_due, utc_now
    from app.workspace.shadow_bundle import digest
    root = Path(args.root)
    cfg, settings, execution, _ = read_execution(args)
    sha = get_current_git_sha()
    if args.profile != 'live' or args.expected_sha != sha or args.no_upload or args.compute_only or args.board_only:
        raise ValueError('dispatcher requires approved live source and real delivery')
    identity = {'code_sha': sha, 'config_hash': stable_hash(settings.load_strategy()),
                'scope_hash': digest(sorted(cfg['universe']))}

    started_slot = None

    def run_job(mode, *, on_task, on_export_intent, on_export, on_receipt, lock, on_diagnostic=None, slot_id=None):
        nonlocal started_slot
        started_slot = slot_id
        child = copy(args)
        child._settlement_slot_id = slot_id
        child.cadence_mode = 'auto' if mode == 'fast' else 'full'
        child.prepare_base = True
        def observe(name, result, run_id):
            if name == 'refresh_decision_board' and result is not None and result.get('status') == 'succeeded':
                from sqlalchemy import select
                from app.models import DecisionBoardSnapshot
                from app.workspace.local_compute import local_session
                with local_session(settings) as db:
                    snapshot = db.scalar(select(DecisionBoardSnapshot).where(
                        DecisionBoardSnapshot.snapshot_id == result.get('snapshot_id')))
                    rows = (snapshot.payload_json or {}).get('rows', []) if snapshot else []
                    found = [row.get('ts_code') for row in rows if row.get('ts_code') in cfg['universe']]
                result = {**result, 'requested': len(cfg['universe']), 'completed': len(found),
                          'coverage_complete': len(found) == len(set(found)) == len(cfg['universe'])}
            on_task(name, result, run_id)
        child._external_lock, child._on_task = lock, observe
        child._on_export_intent, child._on_export, child._on_receipt = on_export_intent, on_export, on_receipt
        child._on_diagnostic = on_diagnostic
        return cmd_run(child)

    def recover_export(*, attempt):
        if get_current_git_sha() != sha:
            raise ValueError('replay source changed')
        current_cfg, _, current_execution, _ = read_execution(args)
        if not validate_provider_admission(args.provider, profile=args.profile,
                evidence=current_cfg.get('provider_admission'), purpose='export',
                private_research=args.private_research)['operation_permitted']:
            raise ValueError('current provider admission blocked')
        return load_pending_bundle(root, attempt, {**identity, **current_execution}, now=datetime.now(timezone.utc))

    def replay(*, attempt, on_receipt, on_diagnostic=None):
        nonlocal started_slot
        replay_args = copy(args)
        replay_args._on_diagnostic = on_diagnostic
        with phase_diagnostic(replay_args, 'pre_upload_validation'):
            bundle = recover_export(attempt=attempt)
        bundle_path = root / 'outbox' / attempt['bundle_file']
        manifest = bundle['manifest']
        with phase_diagnostic(replay_args, 'upload_auth'):
            auth_file = root / 'config' / 'producer_auth.json'
            auth_data = json.loads(auth_file.read_text(encoding='utf-8'))
            os.environ.update(SHADOW_PRODUCER_TOKEN=auth_data['producer_token'],
                              SHADOW_SIGNING_KEY_ID=auth_data['key_id'], SHADOW_SIGNING_SECRET=auth_data['signing_secret'])
        with phase_diagnostic(replay_args, 'transport_receipt'):
            receipt = replay_receipt(args.sync_url, bundle, bundle_path.with_suffix('.receipt.json'))
            on_receipt(manifest, receipt)
            # A replay can also finish after the next minute wake was discarded.
            started_slot = attempt['slot_id']

    def run_once(**kwargs):
        return dispatch_once(root, identity, calendar=TradingCalendarService(settings),
                             run_job=run_job, replay=replay, recover_export=recover_export, execution=execution,
                             universe_size=len(cfg['universe']), **kwargs)

    result = run_once()
    # IgnoreNew discards a minute wake while a preceding job is publishing.
    # Reacquire the ordinary lock at most once, with the same approved inputs.
    if result == 0 and started_slot and tail_due(started_slot, utc_now()):
        if get_current_git_sha() != sha or read_execution(args)[2] != execution:
            raise ValueError('dispatch inputs changed before handoff')
        result = run_once(follow_from=started_slot)
    print(json.dumps({'status': 'dispatch_finished', 'exit_code': result, 'daily_acceptance': 'NOT_EVALUATED'}))
    return result


def cmd_reconcile(args: argparse.Namespace) -> int:
    from datetime import date, datetime
    from zoneinfo import ZoneInfo
    from app.workspace.local_compute import local_session
    from app.workspace.local_reconcile import recent_base_days, run_reconcile

    root = Path(args.root)
    database = Path(args.db) if args.db else root / "db" / "research.sqlite3"
    session = date.fromisoformat(args.session) if args.session else datetime.now(ZoneInfo("Asia/Shanghai")).date()
    expected = getattr(args, "expected_sha", None)
    if args.profile == "live" and (not expected or get_current_git_sha() != expected):
        raise ValueError("reconcile requires approved clean --expected-sha")
    settings = local_settings(root, database, profile=args.profile, market_provider=args.provider)
    with local_session(settings) as db:
        report = run_reconcile(root, session=session, db=db, outcome_base_days=recent_base_days(db, session, args.lookback))
    print(json.dumps({"status": "reconciled", "report_file": report["report_file"],
                      "delivery_counts": report["delivery"]["counts"],
                      "consumer_identity": report["consumer_identity"]["state"],
                      "outcomes": [{"base": o["base_trade_date"], **o["summary"]} for o in report["outcomes"]]},
                     indent=2, ensure_ascii=False))
    return 0 if report["state"] == "PASS" else 1


def main() -> int:
    parser = argparse.ArgumentParser(description="Local ETF compute and display export CLI")
    subparsers = parser.add_subparsers(dest="command", required=True)

    # Doctor
    p_doc = subparsers.add_parser("doctor", help="Check local environment and provider admission")
    p_doc.add_argument("--root", required=True, help="Local root directory")
    p_doc.add_argument("--db", default=None, help="SQLite database path")
    p_doc.add_argument("--profile", default="live", choices=["live", "mock"], help="Execution profile")

    # Run
    p_run = subparsers.add_parser("run", help="Run deterministic compute sequence")
    p_run.add_argument("--root", required=True, help="Local root directory")
    p_run.add_argument("--db", default=None, help="SQLite database path")
    p_run.add_argument("--profile", default="live", choices=["live", "mock"], help="Execution profile")
    p_run.add_argument("--provider", default="public_composite", help="Market provider")
    p_run.add_argument("--config", default=None, help="Path to config json (universe, slots)")
    p_run.add_argument("--expected-sha", default=None, help="Full approved code SHA (required for live execution)")
    p_run.add_argument("--sync-url", default="https://etf.joviluma.com/api/shadow/sync", help="HTTPS upload endpoint")
    p_run.add_argument("--no-upload", action="store_true", help="Do not upload after export")
    p_run.add_argument("--compute-only", action="store_true", help="Local compute only; no display export or upload")
    p_run.add_argument("--private-research", action="store_true", help="Explicit owner-private research execution scope; does not certify data rights or quality")
    p_run.add_argument("--closed-session-research", action="store_true", help="Private non-realtime closing research: current verified session after 16:00, previous verified session before 09:00")
    p_run.add_argument("--skip-trade-day-check", action="store_true", help="Bypass trading day gate (for testing/manual runs)")

    p_run.add_argument("--board-only", action="store_true", help="Local refresh-then-sync: rebuild decision board from stored local rows, no market fetch")
    p_run.add_argument('--cadence-mode', default='full', choices=['full', 'fast', 'auto'])
    p_run.add_argument('--prepare-base', action='store_true', help='Persist validated settled inputs after full preparation')

    subparsers.add_parser('dispatch', parents=[p_run], add_help=False,
                         help='Recover and execute the latest due slot; invoke every minute')

    # Reconcile (16:30): local outbox vs receipts + matured T+1/T+5 outcomes; read-only, results stay local
    p_rec = subparsers.add_parser("reconcile", help="Reconcile local bundles with receipts and summarise matured T+1/T+5 outcomes")
    p_rec.add_argument("--root", required=True, help="Local root directory")
    p_rec.add_argument("--db", default=None, help="SQLite database path")
    p_rec.add_argument("--profile", default="live", choices=["live", "mock"], help="Execution profile")
    p_rec.add_argument("--provider", default="public_composite", help="Market provider (no network use in reconcile)")
    p_rec.add_argument("--session", default=None, help="Session date YYYY-MM-DD (default: today Asia/Shanghai)")
    p_rec.add_argument("--lookback", type=int, default=6, help="Number of recent trade days used as outcome bases")
    p_rec.add_argument("--expected-sha", default=None, help="Full approved code SHA (required for live reconcile)")

    args = parser.parse_args()
    if args.command == "doctor":
        return cmd_doctor(args)
    elif args.command == "run":
        return cmd_run(args)
    elif args.command == "reconcile":
        return cmd_reconcile(args)
    elif args.command == 'dispatch':
        return cmd_dispatch(args)
    return 1


def emit_exit(rc: int) -> int:
    """Machine-readable failure sentinel: `| tail` hides the process exit code."""
    if rc:
        print(json.dumps({"exit_code": rc, "status": "failed",
                          "note": "管道会掩盖退出码；请用 PIPESTATUS 或读取本行"}, ensure_ascii=False))
    return rc


if __name__ == "__main__":
    raise SystemExit(emit_exit(main()))
