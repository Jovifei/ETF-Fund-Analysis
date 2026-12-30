"""Real provider-adapter/TaskService/SQLite quote shape, not a fabricated result."""
from datetime import datetime, timedelta
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.base import Base
from app.models import Instrument, QuoteSnapshot, TaskRun
from app.providers.types import QuoteRecord
from app.services.execution_policy import TaskExecutionPolicy
from app.services.task_service import TaskService
from app.workspace import local_compute
from app.workspace.local_dispatch import dispatch_once
from app.workspace.local_job_ledger import LocalJobLedger
from app.workspace.shadow_bundle import digest
from test_closed_session_research import accept, closing_batch as closing_batch

TZ = ZoneInfo("Asia/Shanghai")
CODES = ["510300.SH", "512480.SH"]


@pytest.fixture
def real_quotes(tmp_path, monkeypatch):
    from app.services import market_service, task_service
    from app.workspace import display_scope
    # This file exercises quote control, not display scope. Its two-code
    # fixture is treated as the approved scope for the stability report; the
    # real 34-code authority is covered by test_display_scope_gate.py.
    monkeypatch.setattr(display_scope, "approved_display_universe", lambda: tuple(CODES))
    at = datetime(2026, 10, 16, 14, 30, tzinfo=TZ)
    class ClockMeta(type):
        def __instancecheck__(cls, value):
            return isinstance(value, datetime)
    class Clock(datetime, metaclass=ClockMeta):
        @classmethod
        def now(cls, tz=None):
            return at.astimezone(tz) if tz else at.replace(tzinfo=None)
    for module in (market_service, task_service, local_compute):
        monkeypatch.setattr(module, "datetime", Clock)
    settings = Settings(_env_file=None, database_url=f"sqlite:///{(tmp_path / 'quotes.sqlite3').as_posix()}",
                        market_provider="public_composite")
    engine = create_engine(settings.database_url)
    Base.metadata.create_all(engine)
    with Session(engine) as db, db.begin():
        db.add_all([Instrument(ts_code=code, symbol=code[:6], name="synthetic", enabled=True) for code in CODES])
    class Provider:
        name = "sina"
        missing = False
        partial = False
        def fetch_spot_quotes(self, codes):
            selected = codes[:1] if self.missing else codes
            return [QuoteRecord(ts_code=code, quote_time=at-timedelta(minutes=30 if self.partial else 0),
                    price=1.2, source="sina:hq_sinajs:v1", is_realtime=True) for code in selected]
    provider = Provider()
    factory = TaskService
    def service(settings, **kwargs):
        return factory(settings, provider=provider,
                       execution_policy=TaskExecutionPolicy(resolve_runtime_provider=False))
    monkeypatch.setattr(task_service, "TaskService", service)
    yield settings, provider, engine, at
    engine.dispose()


def _quote_only_chain(monkeypatch):
    original_run = TaskService.run
    def run(self, db, task, **kwargs):
        if task == "refresh_quotes":
            return original_run(self, db, task, **kwargs)
        return {"status": "succeeded", "coverage_complete": True, "run_id": kwargs["run_id"]}
    monkeypatch.setattr(TaskService, "run", run)


@pytest.mark.parametrize("compute_mode", ["full", "fast"])
def test_real_task_quote_shape_gets_only_typed_control_coverage(real_quotes, monkeypatch, tmp_path, compute_mode):
    from app.workspace.local_execution import execution_identity
    from app.workspace.local_stability import _delivery, DEFAULT_DEADLINES
    from app.workspace.local_atomic import write_json_atomic
    settings, provider, engine, at = real_quotes
    _quote_only_chain(monkeypatch)
    monkeypatch.setattr(local_compute, "validate_base_manifest", lambda *args, **kwargs: {})
    identity = {"code_sha": "a"*40, "config_hash": "b"*64, "scope_hash": digest(sorted(CODES))}
    execution = execution_identity(b'{"universe":["510300.SH","512480.SH"]}',
        database=tmp_path / "quotes.sqlite3", profile="live", provider="public_composite",
        private_research=True, closed_session_research=False, sync_url="https://etf.joviluma.com/api/shadow/sync")
    def run(mode, **hooks):
        if compute_mode == "full":
            results = local_compute.compute_local(settings, universe=CODES, private_research=True,
                closed_session_research=True, on_task=hooks["on_task"])
        else:
            results = local_compute.compute_local_fast(settings, CODES, base_manifest={}, code_sha=identity["code_sha"],
                private_research=True, now=at, on_task=hooks["on_task"])
        quote = next(result for result in results if result["task_name"] == "refresh_quotes")
        manifest = {"contract_version": "local-display-v2", "sequence": 1,
            "code_sha": identity["code_sha"], "config_hash": identity["config_hash"], "universe": CODES,
            "generated_at": at.isoformat(), "expires_at": (at + timedelta(hours=2)).isoformat(),
            "execution_lineage": {"contract_version": "local-execution-lineage-v1", "mode": compute_mode,
                                  **execution, "base_input_hash": digest({"synthetic_base": compute_mode}),
                                  "quote_batch_hash": quote.proof["quote_batch_hash"]}}
        bundle, path = {"manifest": manifest}, tmp_path / "outbox" / "bundle_1.json"
        hooks["on_export_intent"](bundle, path)
        write_json_atomic(path, bundle)
        hooks["on_export"](bundle, path)
        # Synthetic transport acknowledgment, no HTTP call or live acceptance claim.
        hooks["on_receipt"](manifest, {"status": "accepted", "sequence": 1, "bundle_id": digest(manifest),
                                      "manifest_hash": digest(manifest), "received_at": at.isoformat()})
        return 0
    calendar = SimpleNamespace(decision=lambda day: SimpleNamespace(verified=True, is_trade_day=True))
    assert dispatch_once(tmp_path / "ledger", identity, calendar=calendar, run_job=run,
                         replay=None, now=lambda: at, execution=execution) == 0
    summary = LocalJobLedger(tmp_path / "ledger").summary()
    quote = next(job for job in summary["jobs"] if job["job_name"] == "refresh_quotes")
    assert quote["details"].get("coverage_complete") is True
    assert quote["details"]["scope_hash"] == identity["scope_hash"]
    delivery = _delivery(at.date(), summary, identity["code_sha"], identity["config_hash"],
                         identity["scope_hash"], DEFAULT_DEADLINES)
    current = next(row for row in delivery["slots"] if row["slot_id"].endswith("14:30"))
    assert current["state"] == "PASS"
    assert delivery["state"] != "PASS"  # Other slots were not run, never infer a two-day pass.
    with Session(engine) as db:
        raw = db.scalar(select(TaskRun).where(TaskRun.task_name == "refresh_quotes")).result_json
        assert raw["status"] == "succeeded" and raw["requested"] == raw["received"] == 2
        assert not {"coverage_complete", "completed", "execution_scope"} & set(raw)


@pytest.mark.parametrize("mode", ["missing", "wrong_scope", "partial"])
def test_bad_real_quote_batch_does_not_gain_control_coverage(real_quotes, monkeypatch, tmp_path, mode):
    settings, provider, engine, at = real_quotes
    _quote_only_chain(monkeypatch)
    provider.missing = mode == "missing"
    provider.partial = mode == "partial"
    codes = [*CODES, "999999.SH"] if mode == "wrong_scope" else CODES
    captured = []
    local_compute.compute_local(settings, universe=codes, private_research=True,
        on_task=lambda name, result, run_id: captured.append((result, run_id))
        if name == "refresh_quotes" and result is not None else None)
    result, run_id = captured[0]
    assert local_compute.quote_control_coverage(result, scope_hash=digest(sorted(codes)), run_id=run_id) is None


def test_plain_json_or_mutated_typed_result_cannot_claim_control_scope(real_quotes, monkeypatch):
    settings, _, _, _ = real_quotes
    _quote_only_chain(monkeypatch)
    results = local_compute.compute_local(settings, universe=CODES, private_research=True)
    quote = next(result for result in results if result["task_name"] == "refresh_quotes")
    args = {"scope_hash": digest(sorted(CODES)), "run_id": quote["run_id"]}
    assert local_compute.quote_control_coverage(quote, **args)["coverage_complete"] is True
    assert local_compute.quote_control_coverage(dict(quote), **args) is None
    assert local_compute.quote_control_coverage(quote, **{**args, "scope_hash": "f"*64}) is None
    quote["received"] = 1
    assert local_compute.quote_control_coverage(quote, **args) is None


@pytest.mark.parametrize("change", ["old_batch", "wrong_run", "wrong_counts", "future_fetch", "changed_task", "wrong_selector"])
def test_real_quote_control_proof_requires_exact_db_task_and_new_batch(real_quotes, change):
    settings, provider, engine, at = real_quotes
    service = TaskService(settings, provider=provider,
        execution_policy=TaskExecutionPolicy(resolve_runtime_provider=False))
    try:
        with Session(engine) as db, db.begin():
            after_id = 0
            if change == "wrong_selector":
                old = QuoteSnapshot(instrument_id=db.scalar(select(Instrument.id)),
                    quote_time=at + timedelta(seconds=1), fetched_at=at-timedelta(seconds=5),
                    source="sina:hq_sinajs:v1", price=1.2, is_realtime=True,
                    timestamp_verified=True, quality_hash="e"*64)
                db.add(old); db.flush(); after_id = old.id
            raw = service.run(db, "refresh_quotes", codes=CODES, run_id="actual-quote-run")
            result, run_id = dict(raw), raw["run_id"]
            if change == "old_batch":
                after_id = max(row.id for row in db.scalars(select(QuoteSnapshot)))
            elif change == "wrong_run":
                run_id = "different-run"
            elif change == "wrong_counts":
                raw = {**raw, "received": 1}
            elif change == "future_fetch":
                db.scalar(select(QuoteSnapshot)).fetched_at = at + timedelta(seconds=5)
            elif change == "changed_task":
                db.scalar(select(TaskRun)).result_json = {**raw, "received": 1}
            db.flush()
            captured = local_compute._captured_quote_result(db, settings, universe=CODES,
                result=result, raw_result=raw, run_id=run_id, after_id=after_id,
                started_at=at, finished_at=at)
            assert local_compute.quote_control_coverage(captured, scope_hash=digest(sorted(CODES)), run_id=run_id) is None
    finally:
        service.close()


def test_closed_partial_proof_and_raw_quality_remain_unchanged(closing_batch):
    result = accept(closing_batch)
    raw = dict(result)
    captured = local_compute._captured_quote_result(closing_batch,
        Settings(_env_file=None, market_provider="public_composite"), universe=CODES,
        result=result, raw_result=result, run_id=result["run_id"], after_id=0,
        started_at=datetime(2026, 10, 15, 16, 10, tzinfo=TZ),
        finished_at=datetime(2026, 10, 15, 16, 10, 10, tzinfo=TZ))
    assert captured is result and dict(captured) == raw
    assert local_compute.closed_session_result_accepted(captured)
    assert captured["coverage_complete"] is False and captured["status"] == "partial"
    assert local_compute.quote_control_coverage(captured, scope_hash=digest(sorted(CODES)), run_id=result["run_id"]) is None


@pytest.mark.parametrize('mode, attempts', [
    ('recovered', 2), ('manual', 2), ('repeated', 2), ('stale', 2), ('late', 1),
    ('other_scope', 1), ('disabled', 1), ('another_source', 1), ('other_error', 1),
    ('partial', 1), ('closed', 1), ('unverified', 1), ('wrong_slot', 1), ('elapsed', 1),
    ('full_slot', 2), ('lunch', 1), ('rollover', 1), ('missed_slot', 1), ('auction', 1),
    ('no_backup', 2), ('rollback', 1), ('wrong_date', 1), ('backup_first', 0), ('denied', 0),
    ('evening', 2), ('settlement', 2), ('evening_denied', 1), ('day_change', 1),
    ('settlement_late', 1), ('settlement_cutoff', 1), ('evening_repeat', 2),
    ('evening_other_scope', 1), ('evening_wrong_slot', 1), ('evening_early', 1),
    ('evening_delayed', 1), ('evening_midnight', 1), ('settlement_near', 2),
])
def test_private_full_quote_retry_is_scoped_to_one_batch(real_quotes, monkeypatch, mode, attempts):
    import httpx

    from app.models import ProviderAudit
    from app.providers.composite import CompositeProvider
    from app.providers.sina import SinaProvider
    from app.services import market_service, task_service
    from app.services.trading_calendar_service import TradingCalendarService
    from test_sina_quote_provider import _quote_payload

    settings, fallback, engine, at = real_quotes
    _quote_only_chain(monkeypatch)
    if mode == 'another_source':
        settings = settings.model_copy(update={'market_provider': 'akshare'})
    if mode == 'disabled':
        with Session(engine) as db, db.begin():
            db.scalar(select(Instrument).where(Instrument.ts_code == CODES[1])).enabled = False
    if mode == 'unverified':
        monkeypatch.setattr(TradingCalendarService, 'actionable_day', lambda *args: False)

    start = {
        'closed': at.replace(hour=17, minute=40), 'auction': at.replace(hour=9, minute=20),
        'full_slot': at.replace(hour=13, minute=56), 'lunch': at.replace(hour=11, minute=30),
        'rollover': at.replace(hour=11, minute=30),
    }.get(mode, at)
    evening = mode.startswith('evening') or mode == 'day_change'
    if evening:
        start = at.replace(hour=20, minute=0)
    if mode.startswith('settlement'):
        start = at.replace(hour=17, minute=40)
    if mode in ('settlement_cutoff', 'settlement_late', 'settlement_near'):
        start = at.replace(hour=17, minute=49, second=46)
    if mode == 'evening_midnight':
        start = at.replace(hour=23, minute=59, second=55)
    quote_stamp = (start.replace(hour=15, minute=0, second=0) if evening or mode.startswith('settlement')
                   else start - timedelta(minutes=1))
    wall = [start]

    class LocalClock(local_compute.datetime):
        @classmethod
        def now(cls, tz=None):
            return wall[0].astimezone(tz) if tz else wall[0].replace(tzinfo=None)

    monkeypatch.setattr(market_service, 'datetime', LocalClock)
    monkeypatch.setattr(task_service, 'datetime', LocalClock)
    monkeypatch.setattr(local_compute, 'datetime', LocalClock)
    calls = []

    def respond(request):
        calls.append(request.url.path)
        codes = CODES
        if mode == 'partial':
            codes = CODES[:1]
        if mode in ('other_error', 'evening_denied'):
            return httpx.Response(403)
        if mode == 'late':
            wall[0] = at + timedelta(seconds=120)
        if mode == 'lunch':
            wall[0] = start + timedelta(seconds=1)
        if mode == 'rollover':
            wall[0] = at
        if mode == 'rollback':
            wall[0] = start - timedelta(seconds=1)
        if mode == 'day_change':
            wall[0] = start + timedelta(days=1)
        if mode == 'evening_early':
            wall[0] = start - timedelta(seconds=1)
        if mode == 'settlement_late':
            wall[0] = start + timedelta(seconds=14)
        if mode == 'settlement_cutoff':
            wall[0] = start + timedelta(seconds=8)
        if mode == 'settlement_near':
            wall[0] = start + timedelta(seconds=7)
        if mode == 'evening_delayed':
            wall[0] = start + timedelta(seconds=31)
        if mode in ('repeated', 'no_backup', 'evening_repeat') or (len(calls) == 1 and mode != 'partial'):
            raise httpx.ReadTimeout('synthetic')
        source_time = start - timedelta(minutes=30) if mode == 'stale' else quote_stamp
        body = '\n'.join(_quote_payload(code, source_time=source_time.strftime('%Y-%m-%d,%H:%M:%S'))
                         for code in codes)
        return httpx.Response(200, content=body.encode('gb18030'))

    client = httpx.Client(transport=httpx.MockTransport(respond))
    source = SinaProvider(settings, client=client)
    fallback.name = 'backup'
    sources = [source, fallback]
    if mode == 'no_backup':
        sources = [source]
    if mode == 'backup_first':
        sources.reverse()
    provider = CompositeProvider(sources)
    monkeypatch.setattr(task_service, 'TaskService', lambda settings, **kw: TaskService(
        settings, provider=provider, execution_policy=TaskExecutionPolicy(resolve_runtime_provider=False)))
    slot = {'manual': None, 'wrong_slot': '2026-10-16 17:40', 'elapsed': '2026-10-16 14:20',
            'full_slot': '2026-10-16 13:55', 'missed_slot': '2026-10-16 14:45', 'wrong_date': '2026-10-15 14:30',
            'closed': None, 'lunch': None, 'rollover': None, 'auction': None}.get(mode, '2026-10-16 14:30')
    if evening and mode != 'evening_wrong_slot':
        slot = None
    if mode.startswith('settlement'):
        slot = '2026-10-16 17:40'
    codes = CODES[:1] if mode in ('other_scope', 'evening_other_scope') else CODES

    def run():
        return local_compute.compute_local(settings, codes, private_research=True, settlement_slot_id=slot,
                                           closed_session_research=evening or slot is not None)

    with client:
        if mode == 'denied':
            with pytest.raises(ValueError, match='provider acquisition'):
                local_compute.compute_local(settings, codes, private_research=True, admission={'status': 'DENIED'})
            assert not calls
            return
        if mode in ('settlement_late', 'settlement_cutoff'):
            # The fallback fixture predates the close and is ineligible.
            with pytest.raises(task_service.TaskExecutionError):
                run()
            assert len(calls) == 1
            with Session(engine) as db:
                assert not db.scalar(select(QuoteSnapshot.id))
                failed = db.scalars(select(TaskRun)).one()
                assert failed.status == 'failed'
                rows = db.scalars(select(ProviderAudit).where(ProviderAudit.run_id == failed.run_id,
                                   ProviderAudit.provider == 'sina')).all()
                assert [r.reason for r in rows] == ['SINA_QUOTE_TIMEOUT']
            return
        if mode == 'no_backup':
            with pytest.raises(task_service.TaskExecutionError):
                run()
            assert len(calls) == 2 and calls[0] == calls[1]
            with Session(engine) as db:
                failed = db.scalars(select(TaskRun)).one()
                assert failed.status == 'failed' and failed.task_name == 'refresh_quotes'
                audits = db.scalars(select(ProviderAudit).where(ProviderAudit.run_id == failed.run_id)).all()
                assert [row.reason for row in audits] == ['SINA_QUOTE_TIMEOUT'] * 2
                assert not db.scalar(select(QuoteSnapshot.id))
            return
        results = run()
    result = next(r for r in results if r['task_name'] == 'refresh_quotes')
    assert len(calls) == attempts
    active_codes = codes[:1] if mode == 'disabled' else codes
    assert calls == ['/list=' + ','.join('sh' + code[:6] for code in active_codes)] * attempts
    assert provider.retry_sina_timeout_once is False
    with Session(engine) as db:
        audits = db.scalars(select(ProviderAudit).where(ProviderAudit.run_id == result['run_id'],
                            ProviderAudit.provider == 'sina').order_by(ProviderAudit.id)).all()
        assert len(audits) == attempts
        assert all(a.latency_ms >= 0 for a in audits)
        if attempts == 2:
            assert audits[0].reason == 'SINA_QUOTE_TIMEOUT' and audits[0].record_count == 0
            expected = 'partial' if mode.startswith('settlement') else 'ok'
            assert audits[1].status == ('failed' if mode in ('repeated', 'evening_repeat') else expected)
        snapshots = db.scalars(select(QuoteSnapshot)).all()
        if mode in ('recovered', 'manual', 'full_slot'):
            assert len(snapshots) == len(CODES) and all(row.price == 2.10 for row in snapshots)
            assert all(row.quote_time == (start - timedelta(minutes=1)).replace(tzinfo=None) for row in snapshots)
            assert local_compute.quote_control_coverage(result, scope_hash=digest(sorted(CODES)),
                                                        run_id=result['run_id'])['coverage_complete']
        if mode in ('evening', 'settlement', 'settlement_near'):
            assert len(snapshots) == len(CODES)
            assert all(row.quote_time == quote_stamp.replace(tzinfo=None) for row in snapshots)
            assert not any(row.is_realtime for row in snapshots)
        if mode == 'stale':
            assert not any(row.is_realtime for row in snapshots)
            assert not any(r['task_name'] == 'refresh_signals' for r in results)
