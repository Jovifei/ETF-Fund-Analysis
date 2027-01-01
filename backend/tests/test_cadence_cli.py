"""CLI integration preserves the execution lock and actual input checks."""
import importlib.util
from datetime import date, datetime
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from app.workspace import display_scope
from app.workspace.shadow_bundle import digest


@pytest.fixture
def cli():
    path = Path(__file__).resolve().parents[2] / 'scripts' / 'run_local_compute.py'
    spec = importlib.util.spec_from_file_location('cadence_cli_test', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def run_args(tmp_path):
    (tmp_path / '.local-live').touch()
    (tmp_path / 'research.sqlite3').touch()
    config = tmp_path / 'config' / 'live.json'
    config.parent.mkdir()
    config.write_text(json.dumps({'universe': list(display_scope.approved_display_universe())}))
    return SimpleNamespace(root=str(tmp_path), db=str(tmp_path / 'research.sqlite3'), config=str(config),
        profile='live', provider='public_composite', expected_sha='b' * 40, private_research=True,
        closed_session_research=False, no_upload=True, compute_only=False, skip_trade_day_check=True,
        board_only=False, cadence_mode='auto', prepare_base=True)

def _base_on_completion(settings, universe, *, now, **kwargs):
    from app.services.settlement import settled_session
    return {'validated': True, 'target_trade_date': settled_session(settings, now).isoformat()}


def test_auto_recovers_missing_base_with_full_pipeline(cli, run_args, monkeypatch):
    calls = []
    monkeypatch.setattr(cli, 'get_current_git_sha', lambda: 'b' * 40)
    monkeypatch.setattr(cli, 'compute_local', lambda *a, **k: calls.append('full') or [{'status': 'succeeded'}])
    monkeypatch.setattr(cli, 'compute_local_fast', lambda *a, **k: pytest.fail('no valid base'))
    monkeypatch.setattr(cli, 'create_base_manifest', _base_on_completion)
    monkeypatch.setattr(cli, 'build_execution_lineage', lambda *a, **k: {'mode': k['mode'],
        'execution_hash': k['execution_hash'], 'config_file_hash': k['config_file_hash']})
    monkeypatch.setattr(cli, 'export_local_v2', lambda *a, **k: {'manifest': {'sequence': k['sequence'], 'universe': k['universe']}})
    assert cli.cmd_run(run_args) == 0
    assert calls == ['full']
    base = json.loads((Path(run_args.root) / 'state' / 'settled_base.json').read_text())
    assert base['validated'] is True and date.fromisoformat(base['target_trade_date'])


def test_fast_refuses_invalid_base_without_silent_recompute(cli, run_args, monkeypatch):
    run_args.cadence_mode = 'fast'
    monkeypatch.setattr(cli, 'get_current_git_sha', lambda: 'b' * 40)
    monkeypatch.setattr(cli, 'compute_local', lambda *a, **k: pytest.fail('strict fast must block'))
    with pytest.raises(ValueError, match='base unavailable'):
        cli.cmd_run(run_args)


def test_fast_rechecks_inputs_before_export_and_marks_optional_unavailable(cli, run_args, monkeypatch):
    from app.services.settlement import settled_session
    _, settings, _, _ = cli.read_execution(run_args)
    settled_day = settled_session(settings, datetime.now(settings.timezone))
    coverage = {'accepted_basis': 'stored_qualified_complete', 'slot_id': settled_day.isoformat() + ' 17:40'}
    state = Path(run_args.root) / 'state'
    state.mkdir()
    (state / 'settled_base.json').write_text(json.dumps({
        'target_trade_date': settled_day.isoformat(), 'settlement_coverage': coverage}))
    checks = []
    seen_coverage = []
    caches = []
    monkeypatch.setattr(cli, 'get_current_git_sha', lambda: 'b' * 40)
    def validate_base(*a, **k):
        checks.append('base')
        seen_coverage.append(k.get('partial_settlement_coverage'))
        caches.append(k.get('_history_cache'))
    monkeypatch.setattr(cli, 'validate_base_manifest', validate_base)
    monkeypatch.setattr(cli, 'validate_fast_result', lambda *a, **k: checks.append('quotes'))
    def compute_fast(*args, **kwargs):
        caches.append(kwargs.get('_history_cache'))
        return [{'status': 'succeeded', 'task_name': 'refresh_quotes'}]
    monkeypatch.setattr(cli, 'compute_local_fast', compute_fast)
    monkeypatch.setattr(cli, 'build_execution_lineage', lambda *a, **k: {'mode': k['mode'],
        'execution_hash': k['execution_hash'], 'config_file_hash': k['config_file_hash']})
    def export(*a, **k):
        assert k['unavailable_parts'] == []
        assert k['carry_optional'] is True
        assert checks[-2:] == ['base', 'quotes']
        assert k['execution_lineage']['mode'] == 'fast'
        assert len(k['execution_lineage']['execution_hash']) == 64
        return {'manifest': {'sequence': k['sequence'], 'universe': k['universe']}}
    monkeypatch.setattr(cli, 'export_local_v2', export)
    assert cli.cmd_run(run_args) == 0
    # A base built from an accepted 17:40 partial must be revalidated with its
    # coverage proof, otherwise the stored bars stage would be judged failed.
    assert seen_coverage == [coverage, coverage]
    assert len(caches) == 3 and isinstance(caches[0], dict)
    assert caches[0] is caches[1] is caches[2]
    checks.clear()
    assert cli.cmd_run(run_args) == 0
    assert caches[3] is caches[4] is caches[5]
    assert caches[0] is not caches[3]


@pytest.mark.parametrize('field,value', [('no_upload', True), ('compute_only', True),
                                        ('board_only', True), ('expected_sha', 'a' * 40)])
def test_dispatch_rejects_non_delivery_or_wrong_source(cli, run_args, monkeypatch, field, value):
    run_args.no_upload = False
    setattr(run_args, field, value)
    monkeypatch.setattr(cli, 'get_current_git_sha', lambda: 'b' * 40)
    with pytest.raises(ValueError, match='approved live source'):
        cli.cmd_dispatch(run_args)


@pytest.mark.parametrize('change', ['revoke', 'runtime_config'])
def test_pending_replay_rechecks_current_permissions_and_entire_config(cli, run_args, monkeypatch, change):
    from datetime import datetime, timedelta, timezone
    from app.utils.hashing import stable_hash
    from app.workspace import local_dispatch
    from app.workspace.local_display_contract import compute_parts_hashes
    run_args.no_upload = False
    run_args.sync_url = 'https://etf.joviluma.com/api/shadow/sync'
    monkeypatch.setattr(cli, 'get_current_git_sha', lambda: 'b' * 40)
    cfg, settings, execution, _ = cli.read_execution(run_args)
    config_hash = stable_hash(settings.load_strategy())
    now = datetime.now(timezone.utc)
    parts = {'overview': {'rows': []}, 'details': {}, 'charts': {}, 'sectors': {'sectors': []}}
    manifest = {'contract_version': 'local-display-v2', 'code_sha': 'b'*40, 'config_hash': config_hash,
        'sequence': 12, 'universe': cfg['universe'], 'generated_at': now.isoformat(),
        'expires_at': (now+timedelta(hours=2)).isoformat(), 'actionable': False,
        'parts_hashes': compute_parts_hashes(parts), 'execution_lineage': {
            'contract_version': 'local-execution-lineage-v1', 'mode': 'full', **execution,
            'base_input_hash': 'c'*64, 'quote_batch_hash': 'd'*64}}
    outbox = Path(run_args.root) / 'outbox'
    outbox.mkdir()
    (outbox / 'bundle_12.json').write_text(json.dumps({'manifest': manifest, 'parts': parts}))
    attempt = {'slot_id': now.astimezone(settings.timezone).date().isoformat()+' 13:55',
               'bundle_file': 'bundle_12.json', 'bundle_id': digest(manifest)}
    def dispatch(root, identity, **hooks):
        assert identity['config_hash'] == config_hash  # Strategy hash alone cannot detect this change.
        changed = {**cfg, 'provider_admission': {'status': 'REVOKED'}} if change == 'revoke' else {**cfg, 'cadence_note': 'changed'}
        Path(run_args.config).write_text(json.dumps(changed))
        expected = 'current provider admission blocked' if change == 'revoke' else 'execution configuration mismatch'
        with pytest.raises(ValueError, match=expected):
            hooks['replay'](attempt=attempt, on_receipt=lambda *a: pytest.fail('must not upload'))
        return 1
    monkeypatch.setattr(local_dispatch, 'dispatch_once', dispatch)
    assert cli.cmd_dispatch(run_args) == 1
    assert not (Path(run_args.root) / 'config' / 'producer_auth.json').exists()


def test_full_mode_keeps_partial_market_context_and_flags_failed_sectors(cli, run_args, monkeypatch):
    run_args.cadence_mode = 'full'
    monkeypatch.setattr(cli, 'get_current_git_sha', lambda: 'b' * 40)
    monkeypatch.setattr(cli, 'compute_local', lambda *a, **k: [
        {'status': 'partial', 'task_name': 'refresh_market_context', 'required': False, 'observed': 6},
        {'status': 'failed', 'task_name': 'refresh_sector_snapshots', 'required': False},
        {'status': 'succeeded', 'task_name': 'refresh_decision_board'}])
    monkeypatch.setattr(cli, 'create_base_manifest', _base_on_completion)
    monkeypatch.setattr(cli, 'build_execution_lineage', lambda *a, **k: {'mode': k['mode'],
        'execution_hash': k['execution_hash'], 'config_file_hash': k['config_file_hash']})
    def export(*a, **k):
        assert k['unavailable_parts'] == ['sectors']
        assert k['carry_optional'] is False
        return {'manifest': {'sequence': k['sequence'], 'universe': k['universe']}}
    monkeypatch.setattr(cli, 'export_local_v2', export)
    assert cli.cmd_run(run_args) == 0


def _synthetic_upload_config(run_args, monkeypatch):
    (Path(run_args.root) / 'config' / 'producer_auth.json').write_text(json.dumps({
        'producer_token': 'test-only', 'key_id': 'test-only', 'signing_secret': 'test-only'}))
    for key in ('SHADOW_PRODUCER_TOKEN', 'SHADOW_SIGNING_KEY_ID', 'SHADOW_SIGNING_SECRET'):
        monkeypatch.setenv(key, 'test-only')


@pytest.mark.parametrize('failure_stage', ['pre_upload_validation', 'transport_receipt'])
def test_upload_failure_reports_actual_safe_diagnostic(cli, run_args, monkeypatch, failure_stage):
    from app.workspace import shadow_client
    run_args.no_upload = False
    run_args.cadence_mode = 'full'
    events = []
    run_args._on_diagnostic = lambda phase, **event: events.append({'phase': phase, **event})
    monkeypatch.setattr(cli, 'get_current_git_sha', lambda: 'b' * 40)
    monkeypatch.setattr(cli, 'compute_local', lambda *a, **k: [{'status': 'succeeded'}])
    monkeypatch.setattr(cli, 'create_base_manifest', _base_on_completion)
    checks = []
    original_read = cli.read_execution
    def read(args):
        checks.append('check')
        if len(checks) == 3 and failure_stage == 'pre_upload_validation':
            raise TypeError('secret=private-payload https://private.invalid')
        return original_read(args)
    monkeypatch.setattr(cli, 'read_execution', read)
    monkeypatch.setattr(cli, 'build_execution_lineage', lambda *a, **k: {})
    monkeypatch.setattr(cli, 'export_local_v2', lambda *a, **k: {'manifest': {'sequence': k['sequence'], 'universe': k['universe']}})
    def upload(*a):
        assert failure_stage == 'transport_receipt', 'validation must block transport'
        raise TimeoutError('secret=private-payload https://private.invalid')
    monkeypatch.setattr(shadow_client, 'upload_bundle_auto', upload)
    # Synthetic authentication is confined to pytest's temporary root.
    _synthetic_upload_config(run_args, monkeypatch)
    assert cli.cmd_run(run_args) == 1
    failed = [event for event in events if event['status'] == 'failed']
    assert len(failed) == 1
    assert failed[0]['phase'] == failure_stage
    assert failed[0]['error_type'] == ('TypeError' if failure_stage == 'pre_upload_validation' else 'TimeoutError')
    assert failed[0]['reason'] == f'{failure_stage}_failed'
    assert failed[0]['duration_seconds'] >= 0
    assert 'private-payload' not in str(events)
    assert {'base_validation', 'projection_export', 'bundle_write'} <= {event['phase'] for event in events}


def test_dispatch_cli_persists_first_upload_error_through_real_ledger(cli, run_args, monkeypatch, capsys):
    from datetime import datetime, timedelta
    from zoneinfo import ZoneInfo
    from app.utils.hashing import stable_hash
    from app.workspace import local_dispatch, shadow_client
    from app.workspace.local_job_ledger import LocalJobLedger
    at = datetime(2026, 10, 16, 16, 10, tzinfo=ZoneInfo('Asia/Shanghai'))
    run_args.no_upload = False
    run_args.cadence_mode = 'full'
    monkeypatch.setattr(cli, 'get_current_git_sha', lambda: 'b' * 40)
    monkeypatch.setattr(cli, 'compute_local', lambda *a, **k: [{'status': 'succeeded'}])
    monkeypatch.setattr(cli, 'create_base_manifest', _base_on_completion)
    monkeypatch.setattr(cli, 'build_execution_lineage', lambda *a, **k: {
        'contract_version': 'local-execution-lineage-v1', 'mode': k['mode'],
        'execution_hash': k['execution_hash'], 'config_file_hash': k['config_file_hash'],
        'base_input_hash': 'c'*64, 'quote_batch_hash': 'd'*64})
    def export(settings, **kwargs):
        return {'manifest': {'contract_version': 'local-display-v2', 'sequence': kwargs['sequence'],
            'code_sha': kwargs['code_sha'], 'config_hash': stable_hash(settings.load_strategy()),
            'universe': kwargs['universe'], 'generated_at': at.isoformat(),
            'expires_at': (at + timedelta(hours=2)).isoformat(), 'execution_lineage': kwargs['execution_lineage']}}
    monkeypatch.setattr(cli, 'export_local_v2', export)
    _synthetic_upload_config(run_args, monkeypatch)
    def upload(*a):
        raise TypeError('private-payload must not persist')
    monkeypatch.setattr(shadow_client, 'upload_bundle_auto', upload)
    dispatch_once = local_dispatch.dispatch_once
    def dispatch(root, identity, **kwargs):
        kwargs.update(calendar=SimpleNamespace(decision=lambda day: SimpleNamespace(verified=True, is_trade_day=True)),
                      now=lambda: at)
        return dispatch_once(root, identity, **kwargs)
    monkeypatch.setattr(local_dispatch, 'dispatch_once', dispatch)
    assert cli.cmd_dispatch(run_args) == 1
    summary = LocalJobLedger(Path(run_args.root)).summary()
    upload_job = next(job for job in summary['jobs'] if job['job_name'] == 'upload_1')
    assert upload_job['details'] == {'error_type': 'TypeError', 'failure_stage': 'transport_receipt',
                                     'reason': 'transport_receipt_failed'}
    assert summary['attempts'][0]['status'] == 'EXPORTED'
    assert len(summary['diagnostics']) == 6
    assert 'private-payload' not in str(summary) + capsys.readouterr().out


def test_diagnostic_elapsed_uses_monotonic_clock_and_sanitizes_custom_error(cli, monkeypatch):
    events = []
    ticks = iter([500.0, 501.75])
    monkeypatch.setattr(cli, 'monotonic', lambda: next(ticks))
    args = SimpleNamespace(_on_diagnostic=lambda phase, **event: events.append(event))
    unsafe_type = type('private-payload', (TimeoutError,), {})
    with pytest.raises(TimeoutError):
        with cli.phase_diagnostic(args, 'transport_receipt'):
            raise unsafe_type('private-body')
    assert events == [{'status': 'failed', 'duration_seconds': 1.75,
                      'error_type': 'TimeoutError', 'reason': 'transport_receipt_failed'}]


def test_dispatch_exit_zero_does_not_claim_daily_acceptance(cli, run_args, monkeypatch, capsys):
    from app.workspace import local_dispatch
    run_args.no_upload = False
    monkeypatch.setattr(cli, 'get_current_git_sha', lambda: 'b' * 40)
    monkeypatch.setattr(local_dispatch, 'dispatch_once', lambda *a, **k: 0)
    assert cli.cmd_dispatch(run_args) == 0
    summary = json.loads(capsys.readouterr().out.splitlines()[-1])
    assert summary['status'] == 'dispatch_finished' and summary['exit_code'] == 0
    assert summary['daily_acceptance'] == 'NOT_EVALUATED'


def test_interrupted_ledger_preserves_first_matching_accepted_time(cli, tmp_path):
    from app.workspace.shadow_bundle import digest
    manifest = {'sequence': 11, 'generated_at': '2026-10-16T17:41:00+08:00',
                'expires_at': '2026-10-16T19:40:00+08:00'}
    first = {'sequence': 11, 'bundle_id': digest(manifest), 'manifest_hash': digest(manifest),
             'received_at': '2026-10-16T17:49:59+08:00', 'status': 'accepted'}
    duplicate = {**first, 'received_at': '2026-10-16T17:50:00+08:00', 'status': 'already_accepted'}
    path = tmp_path / 'bundle_11.receipt.json'
    # Simulate a crash after the file was flushed but before the ledger callback.
    cli.write_json_atomic(path, first)
    original = path.read_bytes()
    recovered = cli.save_receipt(path, manifest, duplicate)
    assert recovered == first and path.read_bytes() == original
    assert json.loads((tmp_path / 'retry-bundle_11.receipt.json').read_bytes()) == duplicate
    path.unlink()
    assert cli.save_receipt(path, manifest, duplicate) == duplicate
    assert json.loads(path.read_bytes())['status'] == 'already_accepted'


@pytest.mark.parametrize('bad', ['identity', 'sequence', 'time', 'duplicate_key', 'too_large', 'new_acceptance'])
def test_replay_does_not_overwrite_disputed_receipt(cli, tmp_path, bad):
    from app.workspace.shadow_bundle import digest
    manifest = {'sequence': 11, 'generated_at': '2026-10-16T17:41:00+08:00',
                'expires_at': '2026-10-16T19:40:00+08:00'}
    first = {'sequence': 11, 'bundle_id': digest(manifest), 'manifest_hash': digest(manifest),
             'received_at': '2026-10-16T17:49:59+08:00', 'status': 'accepted'}
    retry = {**first, 'received_at': '2026-10-16T17:50:00+08:00', 'status': 'already_accepted'}
    if bad == 'identity':
        first['manifest_hash'] = 'a' * 64
    if bad == 'sequence':
        first['sequence'] = 12
    if bad == 'time':
        first['received_at'] = '2026-10-16T17:40:59+08:00'
    if bad == 'new_acceptance':
        retry['status'] = 'accepted'
    path = tmp_path / 'bundle_11.receipt.json'
    data = json.dumps(first)
    if bad == 'duplicate_key':
        data = '{"sequence":7,' + data[1:]
    if bad == 'too_large':
        data += ' ' * 4096
    path.write_text(data, encoding='utf8')
    with pytest.raises(ValueError):
        cli.save_receipt(path, manifest, retry)
    assert path.read_text(encoding='utf8') == data


def test_replay_persists_both_original_and_retry(cli, tmp_path, monkeypatch):
    from app.workspace import shadow_client
    from app.workspace.shadow_bundle import digest

    manifest = {"sequence": 11, "generated_at": "2026-10-16T17:41:00+08:00",
                "expires_at": "2026-10-16T19:40:00+08:00"}
    first = {"status": "accepted", "sequence": 11, "received_at": "2026-10-16T17:49:59+08:00",
             "bundle_id": digest(manifest), "manifest_hash": digest(manifest)}
    repeat = {**first, "status": "already_accepted", "received_at": "2026-10-16T17:50:03+08:00"}

    def replay(url, bundle, *, on_first):
        on_first(first)
        return repeat

    monkeypatch.setattr(shadow_client, "upload_bundle_auto", replay)
    path = tmp_path / "bundle_11.receipt.json"
    assert cli.replay_receipt("unused", {"manifest": manifest}, path) == first
    assert json.loads(path.read_bytes()) == first
    assert json.loads((tmp_path / "retry-bundle_11.receipt.json").read_bytes()) == repeat


@pytest.mark.parametrize("finished, first_rc, follow", [
    ("14:49:59", 0, False), ("14:50:00", 0, True), ("14:50:07", 0, True),
    ("14:50:59", 0, True), ("14:51:00", 0, False), ("14:55:02", 0, False),
    ("14:50:07", 1, False), ("14:50:07", 2, False),
])
def test_tail_wake_one_bounded_followup(cli, run_args, monkeypatch, finished, first_rc, follow):
    from app.workspace import local_dispatch
    run_args.no_upload = False
    monkeypatch.setattr(cli, 'get_current_git_sha', lambda: run_args.expected_sha)
    monkeypatch.setattr(cli, 'cmd_run', lambda child: first_rc)
    monkeypatch.setattr(local_dispatch, 'utc_now', lambda: datetime.fromisoformat('2026-10-16T' + finished + '+08:00'))
    calls = []

    def once(*a, **kw):
        calls.append(kw.get('follow_from'))
        if len(calls) == 1:
            return kw['run_job']('fast', slot_id='2026-10-16 14:45', lock=None, on_task=None,
                                 on_export_intent=None, on_export=None, on_receipt=None)
        return 2

    monkeypatch.setattr(local_dispatch, 'dispatch_once', once)
    assert cli.cmd_dispatch(run_args) == (2 if follow else first_rc)
    assert calls == ([None, '2026-10-16 14:45'] if follow else [None])


@pytest.mark.parametrize('drift', ['sha', 'config'])
def test_handoff_revalidates_the_owner(cli, run_args, monkeypatch, drift):
    from app.workspace import local_dispatch
    run_args.no_upload = False
    monkeypatch.setattr(cli, 'get_current_git_sha', lambda: run_args.expected_sha)
    monkeypatch.setattr(local_dispatch, 'utc_now', lambda: datetime.fromisoformat('2026-10-16T14:55:07+08:00'))

    def once(*a, **kw):
        assert not kw.get('follow_from')
        return kw['run_job']('fast', slot_id='2026-10-16 14:50', lock=None, on_task=None,
                             on_export_intent=None, on_export=None, on_receipt=None)

    def mutate(child):
        if drift == 'sha':
            monkeypatch.setattr(cli, 'get_current_git_sha', lambda: 'd' * 40)
        else:
            with Path(child.config).open('a') as stream:
                stream.write(' ')
        return 0

    monkeypatch.setattr(local_dispatch, 'dispatch_once', once)
    monkeypatch.setattr(cli, 'cmd_run', mutate)
    with pytest.raises(ValueError, match='inputs changed'):
        cli.cmd_dispatch(run_args)


@pytest.mark.parametrize('slot,finish,success,follow', [
    ('14:45', '14:50:00', True, True),
    ('14:50', '14:55:07', True, True),
    ('14:55', '15:00:59', True, True),
    ('14:45', '14:49:59', True, False),
    ('14:50', '14:56:00', True, False),
    ('14:45', '14:55:03', True, False),
    ('14:55', '15:00:03', False, False),
])
def test_replay_handoff_uses_delivered_slot_only(cli, run_args, monkeypatch, slot, finish, success, follow):
    from app.workspace import local_dispatch

    run_args.no_upload = False
    run_args.sync_url = 'unused'
    sid = '2026-10-16 ' + slot
    _synthetic_upload_config(run_args, monkeypatch)
    monkeypatch.setattr(cli, 'get_current_git_sha', lambda: run_args.expected_sha)
    monkeypatch.setattr(local_dispatch, 'load_pending_bundle', lambda *a, **k: {'manifest': {}})
    monkeypatch.setattr(local_dispatch, 'utc_now', lambda: datetime.fromisoformat('2026-10-16T' + finish + '+08:00'))
    monkeypatch.setattr(cli, 'replay_receipt', lambda *a: {'status': 'accepted'})
    calls = []

    def dispatch(*args, **kwargs):
        calls.append(kwargs.get('follow_from'))
        if len(calls) == 1:
            kwargs['replay'](attempt={'slot_id': sid, 'bundle_file': 'bundle_1.json'},
                             on_receipt=lambda *a: None)
            return 0 if success else 1
        return 0

    monkeypatch.setattr(local_dispatch, 'dispatch_once', dispatch)
    assert cli.cmd_dispatch(run_args) == (0 if success else 1)
    assert calls == ([None, sid] if follow else [None])
