"""One deterministic close-window dispatcher; the OS lock owns execution."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
import json
import re
from math import isfinite
from inspect import Parameter, signature
from time import monotonic

from app.workspace.local_job_ledger import LocalJobLedger, public_error_type, COMPUTE_TASKS, DAILY_COVERAGE_COUNTS
from app.workspace.local_schedule import LOCAL_SCHEDULE_SLOTS, LocalRunLock, SHANGHAI
from app.workspace.local_compute import closed_session_result_accepted, quote_control_coverage, settled_daily_control, OPTIONAL_TASK_PARTS
from app.workspace.shadow_bundle import digest
from app.workspace.refresh_policy import lunch_close_quote_fresh

DISPATCH_SLOTS = tuple(sorted(('13:55', *LOCAL_SCHEDULE_SLOTS)))
FULL_SLOTS = {'13:55', '15:15', '16:10', '16:40', '17:40'}
# Post-close settlement attempts; the upstream provider publishes daily bars
# progressively (2026-10-22/23 ledger: 15:15 -> 0/34, 16:10 -> 3-6/34, full
# 34/34 only by the next 11:40), so the evening retries land the same-day close.
SETTLEMENT_SLOTS = {'16:10', '16:40', '17:40'}


def utc_now():
    return datetime.now(timezone.utc)


def _diagnostic_hook(callback, on_diagnostic):
    """Keep existing run/replay callback signatures usable without the new hook."""
    parameters = signature(callback).parameters
    return ({'on_diagnostic': on_diagnostic}
            if 'on_diagnostic' in parameters or any(p.kind == Parameter.VAR_KEYWORD for p in parameters.values()) else {})


def _slot_hook(callback, slot_id):
    parameters = signature(callback).parameters
    return ({'slot_id': slot_id}
            if 'slot_id' in parameters or any(p.kind == Parameter.VAR_KEYWORD for p in parameters.values()) else {})


LUNCH_SLOT = '11:40'


def _validate_fast_replay_quotes(bundle, now, *, slot=None):
    """A new board timestamp cannot renew an older exchange observation.

    The only relaxation: for the 11:40 lunch slot the provider marks the
    11:30 morning-close print as not realtime (no trading over lunch).  Such a
    quote is accepted only when ``slot == '11:40'``, its source timestamp is
    verified, and ``lunch_close_quote_fresh`` holds (same trade day, source
    >= 11:29, validation inside 11:40-12:15).  Every other case stays strict.
    """
    from app.workspace.read_model import market_time
    universe = set(bundle['manifest']['universe'])
    parts = bundle['parts']
    rows = parts['overview'].get('rows')
    details = parts['details']
    if (not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows)
            or len(rows) != len(universe) or {row.get('ts_code') for row in rows} != universe
            or set(details) != universe):
        raise ValueError('fast observation quote coverage incomplete')
    reference = now.astimezone(SHANGHAI)
    def stamp(value):
        try:
            result = market_time(value)
            if not isinstance(result, datetime):
                raise ValueError
            return result.astimezone(SHANGHAI)
        except (ValueError, TypeError, AttributeError, OverflowError):
            raise ValueError('fast observation timestamp invalid') from None
    for row in rows:
        quote = details[row['ts_code']].get('quote') or {}
        summary = row.get('quote') or {}
        if not isinstance(quote, dict) or not isinstance(summary, dict):
            raise ValueError('fast observation quote unqualified')
        realtime = quote.get('is_realtime')
        lunch_relaxed = False
        if realtime is False and slot == LUNCH_SLOT and quote.get('timestamp_verified') is True:
            lunch_observed = stamp(quote.get('source_time'))
            lunch_relaxed = (lunch_observed.date() == reference.date()
                             and lunch_close_quote_fresh(lunch_observed, reference))
            realtime = lunch_relaxed
        if (realtime is not True or quote.get('timestamp_verified') is not True
                or quote.get('is_mock') is not False or not isinstance(quote.get('source'), str)
                or not quote['source'].strip() or 'mock' in quote['source'].lower()
                or type(quote.get('price')) not in (int, float) or not isfinite(quote['price']) or quote['price'] <= 0):
            raise ValueError('fast observation quote unqualified')
        observed, fetched = stamp(quote.get('source_time')), stamp(quote.get('fetched_at'))
        if (observed.date() != reference.date() or fetched.date() != reference.date()
                or not observed <= fetched <= reference
                or not 0 <= (reference-fetched).total_seconds() <= 8*60
                or not (0 <= (reference-observed).total_seconds() <= 8*60
                        or lunch_close_quote_fresh(observed, reference))):
            raise ValueError('fast observation quote expired or outside session')
        if (stamp(summary.get('source_time')) != observed
                or summary.get('source') != quote['source']
                or any(summary.get(key) is not quote[key] for key in ('timestamp_verified', 'is_mock'))
                # The detail projection marks a >10 min old print as not realtime
                # while the board summary keeps the provider flag; only for an
                # accepted lunch-close quote may the two flags differ.
                or (summary.get('is_realtime') is not quote['is_realtime']
                    and not (lunch_relaxed and type(summary.get('is_realtime')) is bool))
                or ('fetched_at' in summary and stamp(summary['fetched_at']) != fetched)):
            raise ValueError('fast observation overview detail mismatch')


def load_pending_bundle(root: Path, attempt: dict, identity: dict, *, now: datetime):
    """Validate the immutable packet again; display TTL is not quote freshness."""
    from app.workspace.local_display_contract import verify_bundle_integrity, MAX_BUNDLE_BYTES
    from app.workspace.shadow_client import _unique_object
    name = attempt.get('bundle_file')
    if not isinstance(name, str) or not re.fullmatch(r'bundle_[1-9][0-9]*\.json', name):
        raise ValueError('owned bundle basename required')
    outbox = Path(root) / 'outbox'
    path = outbox / name
    for item in (Path(root), outbox, path):
        if item.is_symlink() or (hasattr(item, 'is_junction') and item.is_junction()):
            raise ValueError('owned immutable replay path required')
    if path.stat().st_size > MAX_BUNDLE_BYTES:
        raise ValueError('pending bundle over budget')
    bundle = json.loads(path.read_text(encoding='utf-8'), object_pairs_hook=_unique_object)
    manifest = bundle.get('manifest', {})
    from app.workspace import display_scope
    try:
        # A pending bundle written before this gate (or under a reduced config)
        # must never be replayed into an accepted generation.
        display_scope.assert_approved_display_universe(manifest.get('universe'))
    except display_scope.ApprovedScopeError as exc:
        raise ValueError(str(exc)) from None
    if (not verify_bundle_integrity(bundle, now=now) or digest(manifest) != attempt.get('bundle_id')
            or manifest.get('code_sha') != identity['code_sha']
            or manifest.get('config_hash') != identity['config_hash']
            or digest(sorted(manifest.get('universe', []))) != identity['scope_hash']):
        raise ValueError('pending bundle invalid expired or identity mismatch')
    lineage = manifest.get('execution_lineage') or {}
    if (not re.fullmatch(r'[0-9a-f]{64}', identity.get('execution_hash', ''))
            or lineage.get('contract_version') != 'local-execution-lineage-v1'
            or lineage.get('execution_hash') != identity['execution_hash']
            or lineage.get('config_file_hash') != identity.get('config_file_hash')):
        raise ValueError('pending execution configuration mismatch')
    if attempt['slot_id'].rsplit(' ', 1)[-1] not in FULL_SLOTS:
        generated = datetime.fromisoformat(manifest['generated_at'])
        if (now - generated).total_seconds() > 8 * 60:
            raise ValueError('fast observation expired')
        _validate_fast_replay_quotes(bundle, now, slot=attempt['slot_id'].rsplit(' ', 1)[-1])
    return bundle


def tail_due(previous: str, now: datetime) -> bool:
    """Only bridge adjacent five-minute slots before the next minute wake."""
    local = now.astimezone(SHANGHAI)
    target = local.replace(second=0, microsecond=0)
    prior = target - timedelta(minutes=5)
    return (previous == prior.strftime('%Y-%m-%d %H:%M')
            and prior.strftime('%H:%M') in DISPATCH_SLOTS
            and target.strftime('%H:%M') in DISPATCH_SLOTS)


def dispatch_once(root: Path, identity: dict, *, calendar, run_job, replay, now=utc_now,
                  slots=DISPATCH_SLOTS, recover_export=None, execution=None,
                  universe_size: int | None = None, follow_from: str | None = None) -> int:
    """Execute at most the newest eligible slot; the next minute catches overruns.

    run_job(mode, on_task, on_export, on_receipt, lock) returns its actual exit
    status. replay(attempt, on_receipt) resends its exact immutable bundle.
    Neither callback may bypass the existing market/admission/upload contracts.
    """
    lock = LocalRunLock(Path(root) / '.run.lock')
    if not lock.acquire():
        return 2
    ledger = None
    attempt = None
    try:
        ledger = LocalJobLedger(root)
        ledger.recover_interrupted(now(), lock_held=True)
        current = now()
        if follow_from is not None:
            target = current.astimezone(SHANGHAI).strftime('%Y-%m-%d %H:%M')
            if (not tail_due(follow_from, current) or target[-5:] not in slots
                    or (ledger.get_slot(follow_from) or {}).get('status') != 'DELIVERED'
                    or (ledger.get_slot(target) or {}).get('status') != 'PENDING'):
                return 0
        decision = calendar.decision(current.astimezone(SHANGHAI).date())
        verified = decision.verified and decision.is_trade_day
        if not decision.verified:
            return 1
        slot = ledger.plan_due(current, verified_trading=bool(verified), identity=identity, slots=slots)
        if not verified:
            return 0
        recovery_failed = False
        for intent in ledger.export_intents():
            try:
                if recover_export is None:
                    raise ValueError('export resolver unavailable')
                bundle = recover_export(attempt=intent)
                ledger.mark_export(intent['attempt_id'], manifest=bundle['manifest'],
                                   bundle_file=intent['bundle_file'], now=now())
            except Exception as exc:
                ledger.quarantine_export(intent['attempt_id'], reason=type(exc).__name__, now=now())
                recovery_failed = True
        pending = ledger.pending_replay(now=now(), identity=identity)
        upload_failure = {}

        def on_diagnostic(phase, *, status, duration_seconds, error_type=None, reason=None):
            ledger.record_diagnostic(attempt['attempt_id'], phase, status=status, now=now(),
                duration_seconds=duration_seconds, error_type=error_type, reason=reason)
            if status == 'failed' and phase in {'upload_auth', 'pre_upload_validation', 'transport_receipt'} and not upload_failure:
                upload_failure.update(error_type=error_type, reason=reason, failure_stage=phase)

        # A newer due observation takes priority over retrying an old generation.
        if slot is None and pending:
            # Replays hold the same lock as fresh observations. Defer without
            # consuming a retry when the next scheduled wake is too close.
            from app.workspace.shadow_client import UPLOAD_BUDGET_SECONDS
            started = current.astimezone(SHANGHAI)
            observed = now().astimezone(SHANGHAI)
            for planned in slots:
                hour, minute = map(int, planned.split(":"))
                wake = started.replace(hour=hour, minute=minute, second=0, microsecond=0)
                if started < wake and (wake - observed).total_seconds() <= UPLOAD_BUDGET_SECONDS:
                    return 1 if recovery_failed else 0
            attempt = pending
            uploads = [j for j in ledger.summary()['jobs']
                       if j['attempt_id'] == attempt['attempt_id'] and j['job_name'].startswith('upload_')]
            name = f'upload_{len(uploads) + 1}'
            ledger.record_job(attempt['attempt_id'], name, status='running', now=now())
            try:
                replay(attempt=attempt, on_receipt=lambda manifest, receipt: ledger.mark_delivered(
                    attempt['attempt_id'], manifest=manifest, receipt=receipt, now=now()),
                    **_diagnostic_hook(replay, on_diagnostic))
                if ledger.get_attempt(attempt['attempt_id'])['status'] != 'DELIVERED':
                    raise ValueError('validated receipt missing')
                ledger.record_job(attempt['attempt_id'], name, status='succeeded', now=now())
            except Exception as exc:
                ledger.record_job(attempt['attempt_id'], name, status='failed', now=now(),
                                  details=upload_failure or {'error_type': public_error_type(exc),
                                      'reason': 'replay_failed', 'failure_stage': 'replay'})
                return 1
            return 0 if ledger.get_attempt(attempt['attempt_id'])['status'] == 'DELIVERED' else 1
        if slot is None:
            return 1 if recovery_failed else 0
        attempt = ledger.claim(slot['slot_id'], now(), identity=identity, lock_held=True)
        aid = attempt['attempt_id']
        if execution is not None:
            ledger.record_job(aid, 'execution_identity', status='succeeded', required=False,
                              now=now(), details=execution)
        task_starts = {}

        def on_task(name, result, run_id):
            if result is None:
                task_starts[name] = monotonic()
                ledger.record_job(aid, name, status='running', now=now(), run_id=run_id,
                                  required=name not in OPTIONAL_TASK_PARTS)
                return
            details = {key: result[key] for key in ('requested', 'completed', 'failed_count', 'degraded_count', 'coverage_complete')
                       if key in result}
            if name in COMPUTE_TASKS and 'failure_stage' in result:
                details.update({key: result[key] for key in ('failure_stage', 'reason', 'error_type') if key in result})
            if name == 'refresh_bars' and DAILY_COVERAGE_COUNTS & set(result):
                details.update({key: result[key] for key in (*DAILY_COVERAGE_COUNTS, 'target_trade_date') if key in result})
            if name == 'refresh_bars':
                if 'accepted_partial_settlement' in result:
                    details['accepted_partial_settlement'] = result.get('accepted_partial_settlement') is True
                coverage = result.get('settlement_coverage')
                if isinstance(coverage, dict) and isinstance(coverage.get('accepted_basis'), str):
                    details['accepted_basis'] = coverage['accepted_basis']
            details.update({'source_task_status': result.get('status', 'unknown'),
                            'accepted_closed_session': closed_session_result_accepted(result)})
            if name in task_starts:
                details['duration_seconds'] = max(0, monotonic() - task_starts.pop(name))
            if name == 'refresh_quotes':
                control = quote_control_coverage(result, scope_hash=identity['scope_hash'], run_id=run_id)
                if control is not None:
                    details.update(control)
                daily_control = settled_daily_control(result, scope_hash=identity['scope_hash'], run_id=run_id)
                if daily_control is not None:
                    details.update(daily_control)
            actual_run = result.get('run_id')
            if actual_run is not None and actual_run != run_id:
                ledger.record_job(aid, name, status='failed', now=now(), run_id=run_id,
                    required=name not in OPTIONAL_TASK_PARTS,
                    details={'run_id': actual_run, 'error_type': 'TaskRunIdentityMismatch'})
                raise ValueError('task run identity changed')
            scope = result.get('execution_scope') or {}
            codes = scope.get('target_codes')
            if ('coverage_complete' not in details and result.get('status') == 'succeeded'
                    and isinstance(codes, list) and digest(sorted(codes)) == identity['scope_hash']
                    and type(result.get('requested')) is int and type(result.get('completed')) is int):
                details['coverage_complete'] = result['requested'] == result['completed'] == len(codes)
            status = result.get('status', 'failed')
            if status not in {'succeeded', 'partial', 'failed', 'unavailable', 'interrupted'}:
                status = 'unavailable' if name in OPTIONAL_TASK_PARTS else 'failed'
            ledger.record_job(aid, name, status=status, now=now(), run_id=run_id,
                              required=name not in OPTIONAL_TASK_PARTS, details=details)

        def on_export_intent(bundle, path):
            lineage = bundle['manifest'].get('execution_lineage') or {}
            if execution is not None and any(lineage.get(key) != value for key, value in execution.items()):
                raise ValueError('claimed execution configuration changed')
            coverage = bundle['manifest'].get('settlement_coverage')
            if coverage is not None:
                bars_job = ledger.get_job(aid, 'refresh_bars')
                details = (bars_job or {}).get('details') or {}
                observed = {key: details.get(key) for key in
                            ('requested', 'completed', 'response_target_completed', 'stored_qualified_target_completed')}
                if (not isinstance(coverage, dict)
                        or coverage.get('accepted_basis') != 'stored_qualified_complete'
                        or coverage.get('coverage_complete') is not False
                        or any(coverage.get(key) != value for key, value in observed.items())
                        or coverage.get('slot_id') != slot['slot_id']
                        or coverage.get('target_trade_date') != details.get('target_trade_date')):
                    raise ValueError('manifest settlement coverage does not match recorded bars result')
            details = {key: lineage.get(key) for key in ('execution_hash', 'config_file_hash',
                                                        'base_input_hash', 'quote_batch_hash')}
            details['execution_mode'] = lineage.get('mode')
            ledger.record_job(aid, 'execution_contract', status='succeeded', required=False,
                              now=now(), details=details)
            ledger.mark_export_intent(aid, manifest=bundle['manifest'], bundle_file=Path(path).name, now=now())

        def on_export(bundle, path):
            ledger.mark_export(aid, manifest=bundle['manifest'], bundle_file=Path(path).name, now=now())
            ledger.record_job(aid, 'upload_1', status='running', now=now())

        def on_receipt(manifest, receipt):
            ledger.mark_delivered(aid, manifest=manifest, receipt=receipt, now=now())
            ledger.record_job(aid, 'upload_1', status='succeeded', now=now())

        result = run_job('full' if slot['slot'] in FULL_SLOTS else 'fast', on_task=on_task,
                         on_export_intent=on_export_intent,
                         on_export=on_export, on_receipt=on_receipt, lock=lock,
                         **_diagnostic_hook(run_job, on_diagnostic), **_slot_hook(run_job, slot['slot_id']))
        if result == 3:
            # Exit 3 is only a candidate; the ledger revalidates attempt_no,
            # slot window, bundle absence and the recorded bars facts.
            try:
                if universe_size is None:
                    raise ValueError('expected skip universe size unavailable')
                ledger.mark_expected_skip(aid, now=now(), universe_size=universe_size)
            except ValueError:
                ledger.fail(aid, reason='expected_skip_unqualified', now=now())
                return 1
            return 0
        latest = ledger.get_attempt(aid)
        if latest['status'] == 'DELIVERED':
            return result
        if latest['status'] == 'EXPORTED':
            # Preserve the package across ambiguous HTTP outcomes; do not recalculate.
            ledger.record_job(aid, 'upload_1', status='failed', now=now(),
                              details=upload_failure or {'reason': 'delivery_not_acknowledged'})
        else:
            ledger.fail(aid, reason='run_failed' if result else 'receipt_missing', now=now())
        return result or 1
    except Exception as exc:
        if ledger is not None and attempt is not None:
            latest = ledger.get_attempt(attempt['attempt_id'])
            if latest['status'] in {'RUNNING', 'EXPORTING'}:
                ledger.fail(attempt['attempt_id'], reason=public_error_type(exc), now=now())
            elif latest['status'] == 'EXPORTED':
                ledger.record_job(attempt['attempt_id'], 'upload_1', status='failed', now=now(),
                    details=upload_failure or {'error_type': public_error_type(exc),
                        'reason': 'delivery_interrupted', 'failure_stage': 'delivery'})
        return 1
    finally:
        lock.release()
