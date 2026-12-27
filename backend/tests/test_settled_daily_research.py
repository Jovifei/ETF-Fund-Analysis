"""Synthetic provider input through the real local research pipeline."""
from datetime import datetime, timedelta
from types import SimpleNamespace
from zoneinfo import ZoneInfo
import math

import pytest
from sqlalchemy import create_engine, select, event
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.base import Base
from app.models import Instrument, TaskRun, QuoteSnapshot, DailyBar, IndicatorSnapshot, ForecastSnapshot, SignalSnapshot, DecisionBoardSnapshot
from app.providers.mock import MockProvider
from app.providers.types import BarRecord, QuoteRecord
from app.services.execution_policy import TaskExecutionPolicy
from app.services.task_service import TaskService
from app.workspace import local_compute as local

TZ = ZoneInfo("Asia/Shanghai")
AT = datetime(2026, 10, 26, 17, 40, tzinfo=TZ)
SHA = "a" * 40
CODES = ["510300.SH", "510500.SH"]

@pytest.fixture
def settled_pipeline(tmp_path, monkeypatch):
    from app.services import market_service, task_service, signal_service, indicator_service, forecast_service, decision_board_service
    class ClockMeta(type):
        def __instancecheck__(cls, value):
            return isinstance(value, datetime)
    class Clock(datetime, metaclass=ClockMeta):
        @classmethod
        def now(cls, tz=None):
            return AT.astimezone(tz) if tz else AT.replace(tzinfo=None)
    import app.services.settlement as settlement_service
    for module in (market_service, task_service, signal_service, indicator_service, forecast_service, decision_board_service, local, settlement_service):
        if hasattr(module, "datetime"):
            monkeypatch.setattr(module, "datetime", Clock)
    monkeypatch.setenv("GIT_COMMIT_SHA", SHA)
    settings = Settings(_env_file=None, app_env="test", market_provider="public_composite",
                        database_url=f"sqlite:///{tmp_path / 'research.sqlite3'}")
    cfg = settings.load_strategy()
    cfg["forecast"]["min_history"] = 60
    monkeypatch.setattr(Settings, "load_strategy", lambda self: cfg)
    class Provider(MockProvider):
        name = "synthetic_provider"
        missing_bar = False
        def fetch_daily_bars(self, code, start_date, end_date):
            rows = []
            day = start_date
            while day <= end_date:
                if day.weekday() < 5 and not (self.missing_bar and code == CODES[1] and day == AT.date()):
                    price = 2 + (day.toordinal() % 1000) * .0001 + .01 * math.sin(day.toordinal() / 10)
                    rows.append(BarRecord(ts_code=code, trade_date=day, open=price, high=price+.02,
                        low=price-.02, close=price, pre_close=price-.001, pct_change=.1,
                        volume=1000000, amount=price*1000000, adjust="none", source="akshare:em:v101"))
                day += timedelta(days=1)
            return rows
        def fetch_spot_quotes(self, codes):
            return [QuoteRecord(ts_code=code, quote_time=AT.replace(hour=16, minute=29), price=9.9,
                        pct_change=-12, volume=9, amount=9, premium_rate=50,
                        source="sina:hq_sinajs:v1", is_realtime=True) for code in codes]
    provider = Provider(settings)
    engine = create_engine(settings.database_url)
    Base.metadata.create_all(engine)
    with Session(engine) as db, db.begin():
        db.add_all([Instrument(ts_code=code, symbol=code[:6], name="synthetic", enabled=True) for code in CODES])
    factory = TaskService
    monkeypatch.setattr(task_service, "TaskService", lambda settings, **kwargs: factory(settings, provider=provider,
                      execution_policy=TaskExecutionPolicy(resolve_runtime_provider=False)))
    def stamp(mapper, connection, target):
        target.generated_at = AT
    for model in (IndicatorSnapshot, ForecastSnapshot):
        event.listen(model, "before_insert", stamp)
    yield settings, provider, engine
    for model in (IndicatorSnapshot, ForecastSnapshot):
        event.remove(model, "before_insert", stamp)
    engine.dispose()


@pytest.mark.parametrize("legacy", [False, True])
def test_preopen_research_excludes_current_day_sector_observations(settled_pipeline, monkeypatch, legacy):
    from dataclasses import replace
    import sys
    from app.models import SectorSnapshot

    settings, provider, engine = settled_pipeline
    early = AT.replace(day=27, hour=6, minute=30)
    quoted = provider.fetch_spot_quotes(CODES)
    monkeypatch.setattr(sys.modules[__name__], "AT", early)
    monkeypatch.setattr(provider, "fetch_spot_quotes", lambda codes: [
        replace(q, quote_time=AT.replace(day=26, hour=15, minute=25), amount=200_000_000) for q in quoted
    ])
    if legacy:
        monkeypatch.setenv("GIT_COMMIT_SHA", "")
    with Session(engine) as db, db.begin():
        db.add(SectorSnapshot(sector_name="preopen", trade_date=early.date(), source="akshare",
                              board_type="industry", fetched_at=early, quality_hash="test"))
    requests = []
    monkeypatch.setattr(provider, "fetch_sector_snapshots", lambda *args, **kwargs: requests.append(True) or [])
    results = local.compute_local(settings, CODES, private_research=True, closed_session_research=True)
    assert results[-1]["task_name"] == "refresh_decision_board" and results[-1]["status"] == "succeeded"
    proof = next(r for r in results if r["task_name"] == "refresh_quotes")
    assert local.closed_session_result_accepted(proof) is legacy
    assert local.settled_daily_result_accepted(proof) is not legacy
    field = "closed_session_result" if legacy else "settled_daily_result"
    bundle = local.export_local_v2(settings, sequence=1, code_sha=SHA, universe=CODES, now=early,
                                  private_research=True, **{field: proof})
    parts = bundle["parts"]
    assert parts["sectors"] == {"sectors": [], "availability": "unavailable", "reason": local.OPTIONAL_REASON_NOT_TODAY}
    assert parts["overview"]["sector_timing"]["market_corroboration_status"] == "unavailable"
    assert all(r["sector"]["available"] is False for r in parts["overview"]["rows"])
    assert all(d["decision"]["sector"]["available"] is False for d in parts["details"].values())
    assert not requests
    assert not any(r["task_name"] == "refresh_sector_snapshots" for r in results)


def test_full_research_uses_complete_settled_bars_when_quotes_are_after_close(settled_pipeline):
    settings, _, engine = settled_pipeline
    results = local.compute_local(settings, CODES, private_research=True, closed_session_research=True)
    assert results[-1]["task_name"] == "refresh_decision_board"
    assert results[-1]["status"] == "succeeded"
    quote_result = next(r for r in results if r["task_name"] == "refresh_quotes")
    assert quote_result["status"] == "partial"
    assert not local.closed_session_result_accepted(quote_result)
    with Session(engine) as db:
        run = db.scalar(select(TaskRun).where(TaskRun.task_name == "refresh_quotes"))
        assert run.status == "partial" and run.result_json["realtime"] == 0
        assert all(not q.is_realtime for q in db.scalars(select(QuoteSnapshot)))
    base = local.create_base_manifest(settings, CODES, code_sha=SHA, now=AT)
    assert base["target_trade_date"] == "2026-10-26"
    assert local.settled_daily_result_accepted(quote_result)
    bundle = local.export_local_v2(settings, sequence=1, code_sha=SHA, universe=CODES, now=AT,
                                  private_research=True, settled_daily_result=quote_result)
    obs = bundle["manifest"]["input_observation"]
    assert obs["basis"] == "settled_daily_bars" and obs["is_realtime"] is False
    assert bundle["manifest"]["source_qualification"] == "UNKNOWN"
    assert bundle["manifest"]["calibration_status"] == "not_calibrated"
    with Session(engine) as db:
        from app.services.signal_grade_service import SignalGradeService
        grades = SignalGradeService(settings).build(db, as_of=AT, research_input=quote_result.context)
        assert all(row["pct_change"] == .001 for row in grades["rows"])
        assert all(row["flow_share"]["premium_rate"] is None for row in grades["rows"])
        board = db.scalar(select(DecisionBoardSnapshot))
        assert all(row["return_1d"] == .001 for row in board.payload_json["rows"])
        assert all(row["provisional"]["used_for_derived_values"] is False for row in board.payload_json["rows"])
        assert all(not row["quote"]["is_realtime"] for row in board.payload_json["rows"])
        assert all(row["flow_share"]["premium_rate"] is None and row["flow_share"]["main_net_inflow"] is None
                   for row in board.payload_json["rows"])
        signals = db.scalars(select(SignalSnapshot)).all()
        assert signals and all(not row.is_actionable for row in signals)
        assert all("50.00%" not in str(row.reasons_json) for row in signals)
        from app.services.signal_service import SignalService
        for signal in signals:
            daily = db.scalar(select(DailyBar).where(DailyBar.instrument_id == signal.instrument_id,
                                                   DailyBar.trade_date == AT.date()))
            indicator = db.scalar(select(IndicatorSnapshot).where(IndicatorSnapshot.instrument_id == signal.instrument_id))
            expected, _ = SignalService._fund_quality(SimpleNamespace(amount=daily.amount, premium_rate=None), indicator)
            assert signal.evidence_json["fund_quality_score"] == expected


def test_complete_daily_research_precedes_legacy_closing_quote_proof(settled_pipeline, monkeypatch):
    from dataclasses import replace
    from app.services.signal_grade_service import SignalGradeService
    from app.services.signal_service import SignalService
    settings, provider, engine = settled_pipeline
    fetch = provider.fetch_spot_quotes
    monkeypatch.setattr(provider, "fetch_spot_quotes", lambda codes: [
        replace(row, quote_time=AT.replace(hour=15, minute=35), amount=200_000_000)
        for row in fetch(codes)
    ])
    results = local.compute_local(settings, CODES, private_research=True, closed_session_research=True)
    assert results[-1]["task_name"] == "refresh_decision_board" and results[-1]["status"] == "succeeded"
    proof = next(row for row in results if row["task_name"] == "refresh_quotes")
    assert local.settled_daily_result_accepted(proof)
    assert not local.closed_session_result_accepted(proof)
    with Session(engine) as db:
        run = db.scalar(select(TaskRun).where(TaskRun.task_name == "refresh_quotes"))
        assert run.status == "partial" and run.result_json["realtime"] == 0
        old_proof = local._closed_session_quote_result(db, settings, universe=CODES, result=run.result_json,
            after_id=0, started_at=AT, finished_at=AT, private_research=True, enabled=True)
        assert local.closed_session_result_accepted(old_proof)  # Input also satisfies the unchanged old window.
        grades = SignalGradeService(settings).build(db, as_of=AT, research_input=proof.context)
        assert all(row["pct_change"] == .001 for row in grades["rows"])
        board = db.scalar(select(DecisionBoardSnapshot)).payload_json
        assert all(row["return_1d"] == .001 for row in board["rows"])
        assert all(row["flow_share"]["premium_rate"] is None for row in board["rows"])
        for signal in db.scalars(select(SignalSnapshot)):
            daily = db.scalar(select(DailyBar).where(DailyBar.instrument_id == signal.instrument_id,
                                                   DailyBar.trade_date == AT.date()))
            indicator = db.scalar(select(IndicatorSnapshot).where(IndicatorSnapshot.instrument_id == signal.instrument_id))
            expected, _ = SignalService._fund_quality(SimpleNamespace(amount=daily.amount, premium_rate=None), indicator)
            assert signal.evidence_json["fund_quality_score"] == expected
            assert signal.evidence_json["snapshot_inputs"]["research_input"]["type"] == "settled_daily_research"
            assert not signal.is_actionable
    exported = local.export_local_v2(settings, sequence=1, code_sha=SHA, universe=CODES, now=AT,
                                    private_research=True, settled_daily_result=proof)
    assert exported["manifest"]["input_observation"]["type"] == "settled_daily_research"


def test_legacy_closing_quote_proof_remains_fallback_without_daily_identity(settled_pipeline, monkeypatch):
    from dataclasses import replace
    settings, provider, _ = settled_pipeline
    fetch = provider.fetch_spot_quotes
    monkeypatch.setattr(provider, "fetch_spot_quotes", lambda codes: [
        replace(row, quote_time=AT.replace(hour=15, minute=35)) for row in fetch(codes)
    ])
    monkeypatch.setenv("GIT_COMMIT_SHA", "")  # Daily authority requires a fixed computation identity.
    results = local.compute_local(settings, CODES, private_research=True, closed_session_research=True)
    assert results[-1]["task_name"] == "refresh_decision_board"
    proof = next(row for row in results if row["task_name"] == "refresh_quotes")
    assert local.closed_session_result_accepted(proof)
    assert not local.settled_daily_result_accepted(proof)
    exported = local.export_local_v2(settings, sequence=1, code_sha=SHA, universe=CODES, now=AT,
                                    private_research=True, closed_session_result=proof)
    assert exported["manifest"]["input_observation"]["contract_version"] == local.CLOSED_SESSION_INPUT_VERSION


@pytest.mark.parametrize("adjust", ["qfq", "hfq"])
def test_settled_signal_quality_uses_the_qualified_single_daily_basis(settled_pipeline, monkeypatch, adjust):
    from dataclasses import replace
    settings, provider, engine = settled_pipeline
    fetch = provider.fetch_daily_bars
    monkeypatch.setattr(provider, "fetch_daily_bars", lambda code, start, end: [
        replace(row, adjust=adjust, amount=200_000_000) for row in fetch(code, start, end)
    ])
    results = local.compute_local(settings, CODES, private_research=True, closed_session_research=True)
    assert any(local.settled_daily_result_accepted(row) for row in results)
    assert results[-1]["task_name"] == "refresh_decision_board" and results[-1]["status"] == "succeeded"
    with Session(engine) as db:
        assert set(db.scalars(select(DailyBar.adjust).distinct())) == {adjust}
        signals = db.scalars(select(SignalSnapshot)).all()
        assert len(signals) == len(CODES)
        assert all(row.evidence_json["fund_quality_score"] == 85 for row in signals)
        assert all(not row.is_actionable for row in signals)


@pytest.mark.parametrize("has_history", [True, False])
def test_settled_background_returns_never_fall_back_to_quote(settled_pipeline, has_history):
    from app.utils.hashing import stable_hash
    settings, provider, engine = settled_pipeline
    with Session(engine) as db, db.begin():
        background = db.scalar(select(Instrument).where(Instrument.ts_code == CODES[1]))
        if has_history:
            for row in provider.fetch_daily_bars(CODES[1], AT.date() - timedelta(days=420), AT.date() - timedelta(days=1)):
                columns = {key: getattr(row, key) for key in (
                    "trade_date", "open", "high", "low", "close", "pre_close", "volume", "amount", "pct_change", "adjust", "source")}
                db.add(DailyBar(instrument_id=background.id, **columns, quality_hash=stable_hash(columns),
                                fetched_at=AT - timedelta(days=3)))
        db.add(QuoteSnapshot(instrument_id=background.id, quote_time=AT.replace(hour=16, minute=29),
            fetched_at=AT, price=9.9, pct_change=-12, amount=9, premium_rate=50, source="sina:hq_sinajs:v1",
            is_realtime=False, timestamp_verified=False, degraded_reason="quote source timestamp is stale",
            quality_hash="e" * 64))
    results = local.compute_local(settings, CODES[:1], private_research=True, closed_session_research=True)
    proof = next(row for row in results if local.settled_daily_result_accepted(row))
    assert proof.context.base["background_count"] == len(CODES)
    with Session(engine) as db:
        board = db.scalar(select(DecisionBoardSnapshot)).payload_json
        assert {row["ts_code"] for row in board["rows"]} == set(CODES)
        background = next(row for row in board["rows"] if row["ts_code"] == CODES[1])
        assert background["returns"]["basis"] == ("confirmed_daily_close" if has_history else "unavailable")
        assert background["returns"]["as_of_date"] == ("2026-10-23" if has_history else None)
        assert background["return_1d"] == (.001 if has_history else None)
        assert background["returns"]["target_trade_date"] == AT.date().isoformat()
        assert len(db.scalars(select(SignalSnapshot)).all()) == 1


@pytest.mark.parametrize("mutation", ["bar", "quote", "task", "scope", "code", "time", "json", "derived",
                                       "calendar", "future_bar", "source", "adjust", "clone", "board", "quality_hash", "open_session"])
def test_settled_daily_export_revalidates_input_identity(settled_pipeline, mutation, tmp_path, monkeypatch):
    settings, _, engine = settled_pipeline
    results = local.compute_local(settings, CODES, private_research=True, closed_session_research=True)
    proof = next(row for row in results if local.settled_daily_result_accepted(row))
    codes, code_sha, now = CODES, SHA, AT
    if mutation in {"bar", "quote", "task", "derived", "future_bar", "source", "adjust", "board", "quality_hash"}:
        with Session(engine) as db, db.begin():
            if mutation == "bar":
                db.scalar(select(DailyBar).order_by(DailyBar.id)).amount += 1
            elif mutation == "quote":
                db.scalar(select(QuoteSnapshot)).price += 1
            elif mutation == "task":
                db.scalar(select(TaskRun).where(TaskRun.task_name == "refresh_quotes")).status = "succeeded"
            elif mutation == "derived":
                db.scalar(select(IndicatorSnapshot)).input_hash = "0" * 64
            elif mutation == "future_bar":
                db.scalar(select(DailyBar).order_by(DailyBar.trade_date.desc())).trade_date = AT.date() + timedelta(days=1)
            elif mutation == "source":
                db.scalar(select(DailyBar)).source = "unqualified_source"
            elif mutation == "adjust":
                db.scalar(select(DailyBar)).adjust = "unknown"
            elif mutation == "quality_hash":
                db.scalar(select(QuoteSnapshot)).quality_hash = "wrong"
            else:
                board = db.scalar(select(DecisionBoardSnapshot))
                board.payload_json = {**board.payload_json, "target_trade_date": "2026-10-23"}
    elif mutation == "scope":
        codes = CODES[:1]
    elif mutation == "code":
        code_sha = "b" * 40
    elif mutation == "time":
        now = AT - timedelta(days=1)
    elif mutation == "open_session":
        now = (AT + timedelta(days=1)).replace(hour=10)
    elif mutation == "calendar":
        from app.services.trading_calendar_service import TradingCalendarService
        monkeypatch.setattr(TradingCalendarService, "decision", lambda self, day: SimpleNamespace(verified=False, is_trade_day=True))
    elif mutation == "clone":
        import shutil
        from pathlib import Path
        cloned = tmp_path / "clone.sqlite3"
        shutil.copyfile(Path(engine.url.database), cloned)
        settings = settings.model_copy(update={"database_url": f"sqlite:///{cloned}"})
    else:
        proof = dict(proof)
        assert not local.settled_daily_result_accepted(proof)
    with pytest.raises(ValueError):
        local.export_local_v2(settings, sequence=1, code_sha=code_sha, universe=codes, now=now,
                              private_research=True, settled_daily_result=proof)


def test_settled_daily_keeps_background_scope_with_subset_targets(settled_pipeline):
    settings, _, engine = settled_pipeline
    results = local.compute_local(settings, CODES[:1], private_research=True, closed_session_research=True)
    assert results[-1]["task_name"] == "refresh_decision_board"
    proof = next(row for row in results if local.settled_daily_result_accepted(row))
    assert proof.context.base["background_count"] == 2
    assert proof.context.base["target_codes"] == CODES[:1]
    with Session(engine) as db:
        payload = db.scalar(select(DecisionBoardSnapshot)).payload_json
        assert {row["ts_code"] for row in payload["rows"]} == set(CODES)
        assert len(db.scalars(select(SignalSnapshot)).all()) == 1


def test_settled_daily_does_not_evaluate_intraday_provisional(settled_pipeline, monkeypatch):
    from app.services.decision_board_service import DecisionBoardService
    settings, _, _ = settled_pipeline
    def forbidden(*args):
        raise AssertionError("closing research must not read provisional inputs")
    monkeypatch.setattr(DecisionBoardService, "_provisional_status", forbidden)
    results = local.compute_local(settings, CODES, private_research=True, closed_session_research=True)
    assert results[-1]["task_name"] == "refresh_decision_board"
    assert results[-1]["status"] == "succeeded"


def test_real_settled_pipeline_observer_persists_distinct_research_basis(settled_pipeline, tmp_path, monkeypatch):
    from app.workspace.local_dispatch import dispatch_once
    from app.workspace.local_job_ledger import LocalJobLedger
    from app.workspace.local_stability import _delivery
    from app.workspace.shadow_bundle import digest
    from app.workspace import display_scope
    # This pipeline test uses its two-code fixture universe as the approved
    # display scope; the real 34-code authority is covered separately by
    # test_display_scope_gate.py.
    monkeypatch.setattr(display_scope, "approved_display_universe", lambda: tuple(CODES))
    from app.workspace.local_display_contract import verify_bundle_integrity
    from app.services.trading_calendar_service import TradingCalendarService
    from app.utils.hashing import stable_hash
    settings, _, _ = settled_pipeline
    identity = {"code_sha": SHA, "config_hash": stable_hash(settings.load_strategy()), "scope_hash": digest(sorted(CODES))}
    execution = {"execution_hash": "b" * 64, "config_file_hash": "c" * 64}
    def run(mode, **hooks):
        assert mode == "full"
        results = local.compute_local(settings, CODES, private_research=True, closed_session_research=True,
                                      on_task=hooks["on_task"])
        proof = next(item for item in results if local.settled_daily_result_accepted(item))
        assert local.settled_daily_control(dict(proof), scope_hash=identity["scope_hash"], run_id=proof["run_id"]) is None
        base = local.create_base_manifest(settings, CODES, code_sha=SHA, now=AT, execution_hash=execution["execution_hash"])
        lineage = local.build_execution_lineage(settings, CODES, results, base_manifest=base, mode="full", now=AT, **execution)
        bundle = local.export_local_v2(settings, sequence=1, code_sha=SHA, universe=CODES, now=AT,
            private_research=True, settled_daily_result=proof, execution_lineage=lineage)
        assert verify_bundle_integrity(bundle, now=AT)
        path = tmp_path / "bundle_1.json"
        hooks["on_export_intent"](bundle, path)
        hooks["on_export"](bundle, path)
        manifest = bundle["manifest"]
        # Synthetic transport only; compute, proof, ledger and validator are real.
        receipt = {"status": "accepted", "sequence": 1, "bundle_id": digest(manifest),
                   "manifest_hash": digest(manifest), "received_at": AT.isoformat()}
        hooks["on_receipt"](manifest, receipt)
        return 0
    root = tmp_path / "schedule"
    assert dispatch_once(root, identity, calendar=TradingCalendarService(settings), run_job=run,
                         replay=lambda **kwargs: None, now=lambda: AT, slots=("17:40",), execution=execution) == 0
    ledger = LocalJobLedger(root).summary()
    quote_job = next(job for job in ledger["jobs"] if job["job_name"] == "refresh_quotes")
    assert quote_job["status"] == "partial"
    assert quote_job["details"]["accepted_closed_session"] is False
    assert quote_job["details"]["accepted_settled_daily"] is True
    assert quote_job["details"]["coverage_complete"] is False
    report = _delivery(AT.date(), ledger, SHA, identity["config_hash"], identity["scope_hash"], {"17:40": 300})
    slot = next(row for row in report["slots"] if row["slot_id"].endswith("17:40"))
    assert slot["state"] == "PASS"
    assert slot["research_coverage_accepted"] is True and slot["coverage_complete"] is False
    assert slot["input_qualification"] == "settled_daily_research"
    assert slot["closed_research_jobs"] == 0 and slot["settled_daily_research_jobs"] == 1


@pytest.mark.parametrize('stored_minute, blocking', [(36, True), (35, False), (34, False)])
def test_full_compute_checks_closing_capture_before_deriving_results(
    settled_pipeline, monkeypatch, stored_minute, blocking,
):
    from dataclasses import replace

    settings, provider, engine = settled_pipeline
    fetch = provider.fetch_spot_quotes
    monkeypatch.setattr(provider, 'fetch_spot_quotes', lambda codes: [
        replace(row, quote_time=AT.replace(hour=15, minute=35)) for row in fetch(codes)
    ])
    # One stored row can win the detail selector even when its price is identical.
    with Session(engine) as db, db.begin():
        instrument = db.scalar(select(Instrument).where(Instrument.ts_code == CODES[0]))
        db.add(QuoteSnapshot(
            instrument_id=instrument.id, quote_time=AT.replace(hour=15, minute=stored_minute),
            fetched_at=AT.replace(hour=16), price=9.9, source='tencent:qt:v1',
            is_realtime=False, timestamp_verified=False, quality_hash='e' * 64,
        ))
    observed = []

    def on_task(name, result, run_id):
        if name == 'refresh_quotes' and result is not None:
            observed.append((result['status'], local.closed_session_result_accepted(result),
                             local.settled_daily_result_accepted(result)))

    results = local.compute_local(settings, CODES, private_research=True,
                                  closed_session_research=True, on_task=on_task)
    quotes = next(item for item in results if item['task_name'] == 'refresh_quotes')
    with Session(engine) as db:
        run = db.scalar(select(TaskRun).where(TaskRun.task_name == 'refresh_quotes'))
        assert run.status == 'partial' and run.result_json['realtime'] == 0
        assert len(db.scalars(select(QuoteSnapshot)).all()) == len(CODES) + 1
        if blocking:
            assert results[-1] is quotes
            assert observed == [('partial', False, False)]
            assert quotes['closed_session_research']['reason'] == 'detail_quote_selection_mismatch'
            assert not db.scalar(select(IndicatorSnapshot))
            assert not db.scalar(select(ForecastSnapshot))
            assert not db.scalar(select(SignalSnapshot))
            assert not db.scalar(select(DecisionBoardSnapshot))
        else:
            assert observed == [('partial', False, True)]
            assert results[-1]['task_name'] == 'refresh_decision_board'
            assert results[-1]['status'] == 'succeeded'


def test_incomplete_settled_history_still_blocks_following_stages(settled_pipeline):
    settings, provider, _ = settled_pipeline
    provider.missing_bar = True
    results = local.compute_local(settings, CODES, private_research=True, closed_session_research=True)
    assert not any(r["task_name"] == "refresh_decision_board" for r in results)
    assert results[-1]["status"] != "succeeded"


def test_close_research_uses_scoped_degraded_vendor_when_primary_quote_fails(settled_pipeline, monkeypatch):
    from datetime import datetime
    from types import SimpleNamespace
    from zoneinfo import ZoneInfo
    import httpx
    from app.providers.base import ProviderError
    from app.providers.composite import CompositeProvider
    import app.providers.tencent as tencent_module
    from app.providers.tencent import TencentProvider
    from app.services import task_service

    settings, primary, engine = settled_pipeline
    codes = CODES + [f"{510600 + index:06d}.SH" for index in range(32)]
    monkeypatch.setitem(globals(), "CODES", codes)
    with Session(engine) as db, db.begin():
        db.add_all([Instrument(ts_code=code, symbol=code[:6], name="synthetic", enabled=True) for code in codes[2:]])
    fetch_bars = primary.fetch_daily_bars
    monkeypatch.setattr(primary, "fetch_daily_bars", lambda *args: fetch_bars(*args)[-90:])
    real = datetime
    class QuoteClock(real):
        @classmethod
        def now(cls, tz=None):
            return AT.astimezone(tz) if tz else AT.replace(tzinfo=None)

    monkeypatch.setattr(tencent_module, "datetime", QuoteClock)
    monkeypatch.setattr(primary, "fetch_spot_quotes", lambda codes: (_ for _ in ()).throw(ProviderError("unavailable")))
    def response(request):
        lines = []
        for code in CODES:
            market = code.split(".")[1].lower()
            fields = [""] * 40
            fields[0], fields[2], fields[3], fields[4], fields[30] = "1", code[:6], "4.15", "4.16", "20261026162900"
            lines.append('v_' + market + code[:6] + '="' + "~".join(fields) + '";')
        return httpx.Response(200, content="".join(lines).encode("gb18030"))
    client = httpx.Client(transport=httpx.MockTransport(response))
    fallback = TencentProvider(settings, ak_client=SimpleNamespace(), quote_client=client)
    composite = CompositeProvider([primary, fallback])
    monkeypatch.setattr(task_service, "TaskService", lambda settings, **kwargs: TaskService(
        settings, provider=composite, execution_policy=TaskExecutionPolicy(resolve_runtime_provider=False)))

    results = local.compute_local(settings, CODES, private_research=True, closed_session_research=True, settlement_slot_id="2026-10-26 17:40")
    proof = next(item for item in results if item["task_name"] == "refresh_quotes")
    assert local.settled_daily_result_accepted(proof)
    assert results[-1]["task_name"] == "refresh_decision_board" and results[-1]["status"] == "succeeded"
    with Session(engine) as db:
        from app.models import ProviderAudit
        quotes = db.scalars(select(QuoteSnapshot)).all()
        assert len(quotes) == len(CODES)
        assert all(q.source == "tencent:qt:v1" and not q.is_realtime for q in quotes)
        assert all(q.quote_time.date() == AT.date() and q.quote_time.hour == 16 for q in quotes)
        audit = db.scalars(select(ProviderAudit).where(ProviderAudit.operation == "fetch_spot_quotes", ProviderAudit.provider == "tencent")).one()
        assert audit.record_count == len(CODES)
        assert "qualified_missing=" in audit.reason
    bundle = local.export_local_v2(settings, sequence=1, code_sha=SHA, universe=CODES, now=AT,
                                  private_research=True, settled_daily_result=proof)
    assert bundle["manifest"]["input_observation"]["source_session"] == AT.date().isoformat()
    assert bundle["manifest"]["input_observation"]["is_realtime"] is False
    assert bundle["manifest"]["actionable"] is False
    client.close()


def test_settlement_slot_scope_drops_previous_session_before_backup():
    from app.providers.composite import CompositeProvider
    old = QuoteRecord(ts_code=CODES[0], quote_time=AT - timedelta(days=1), price=3,
                      source="old", is_realtime=False, degraded_reason="stale")
    today = QuoteRecord(ts_code=CODES[0], quote_time=AT.replace(hour=16), price=4,
                        source="tencent:qt:v1", is_realtime=False, degraded_reason="settlement_display_only")
    p1 = SimpleNamespace(name="old", fetch_spot_quotes=lambda codes: [old])
    p2 = SimpleNamespace(name="tencent", quote_selection_capability="degraded_only", fetch_spot_quotes=lambda codes: [today])
    composite = CompositeProvider([p1, p2])
    assert composite.fetch_spot_quotes(CODES[:1])[0].source == "old"
    composite._settlement_quote_session = AT.date()
    composite._settlement_quote_at = AT
    assert composite.fetch_spot_quotes(CODES[:1])[0].source == "tencent:qt:v1"
    old.quote_time = AT.replace(hour=11, minute=30)
    assert composite.fetch_spot_quotes(CODES[:1])[0].source == "tencent:qt:v1"
    old.quote_time, old.degraded_reason = AT, "source_timestamp_missing_observed_at_fetch"
    assert composite.fetch_spot_quotes(CODES[:1])[0].source == "tencent:qt:v1"
    old.quote_time = AT.replace(hour=11, minute=30)
    old.is_realtime, old.degraded_reason, old.source = True, None, "sina:hq_sinajs:v1"
    assert composite.fetch_spot_quotes(CODES[:1])[0].source == "tencent:qt:v1"
    old.quote_time = AT - timedelta(minutes=5)
    assert composite.fetch_spot_quotes(CODES[:1])[0].source == "sina:hq_sinajs:v1"
    old.quote_time = AT.replace(hour=11, minute=30)
    p2.fetch_spot_quotes = lambda codes: []
    with pytest.raises(Exception):
        composite.fetch_spot_quotes(CODES[:1])
    old.quote_time = AT - timedelta(days=1)
    with pytest.raises(Exception):
        composite.fetch_spot_quotes(CODES[:1])


@pytest.mark.parametrize("slot,at,eligible", [
    (None, AT, False), ("2026-10-26 16:10", AT.replace(hour=16, minute=10), False),
    ("2026-10-26 16:40", AT.replace(hour=16, minute=40), False),
    ("2026-10-25 17:40", AT, False), ("2026-10-26 17:40", AT, True),
    ("2026-10-26 17:40", AT.replace(minute=49, second=59), True),
    ("2026-10-26 17:40", AT.replace(minute=50), False),
])
def test_settlement_backup_is_limited_to_declared_natural_slot(slot, at, eligible):
    assert local._settlement_slot_eligible(slot, at, Settings(_env_file=None)) is eligible


def test_vendor_fallback_cannot_run_without_explicit_close_research(monkeypatch):
    import httpx
    from app.providers.base import CapabilityUnavailable
    from app.providers.tencent import TencentProvider

    calls = []
    client = httpx.Client(transport=httpx.MockTransport(lambda request: calls.append(request)))
    provider = TencentProvider(Settings(_env_file=None), ak_client=SimpleNamespace(), quote_client=client)
    with pytest.raises(CapabilityUnavailable):
        provider.fetch_spot_quotes(["510300.SH"])
    assert not calls
    client.close()

def test_close_research_rejects_incomplete_backup_quote_scope(settled_pipeline, monkeypatch):
    from types import SimpleNamespace
    from app.providers.base import ProviderError
    from app.providers.composite import CompositeProvider
    from app.providers.tencent import TencentProvider
    from app.services import task_service

    settings, primary, _ = settled_pipeline
    monkeypatch.setattr(primary, "fetch_spot_quotes", lambda codes: (_ for _ in ()).throw(ProviderError("unavailable")))
    fallback = TencentProvider(settings, ak_client=SimpleNamespace())
    monkeypatch.setattr(fallback, "fetch_spot_quotes", lambda codes: [QuoteRecord(
        ts_code=CODES[0], quote_time=AT.replace(hour=16, minute=29), price=4.15,
        source="tencent:qt:v1", is_realtime=False, degraded_reason="settlement_display_only")])
    composite = CompositeProvider([primary, fallback])
    monkeypatch.setattr(task_service, "TaskService", lambda settings, **kwargs: TaskService(
        settings, provider=composite, execution_policy=TaskExecutionPolicy(resolve_runtime_provider=False)))

    results = local.compute_local(settings, CODES, private_research=True, closed_session_research=True)
    quote_result = next(item for item in results if item["task_name"] == "refresh_quotes")
    assert quote_result["status"] == "partial"
    assert not local.settled_daily_result_accepted(quote_result)
    assert all(item["task_name"] != "refresh_decision_board" for item in results)
