"""ETF-20261213-01: compressed settlement chain and partial acceptance.

Core matrix coverage:
- U01-U12 / N04 / N11: 17:40 partial-settlement acceptance predicate.
- U13-U18: intraday EXPECTED_SKIPPED candidate predicate.
- U19-U22: lineage-time partial revalidation.
- I01/I10/I11/I12 / N01-N03: 34-code approved scope compatibility.
- C4: projection cache returns byte-identical readings.
- C1: bounded parallel daily fetch equals the sequential result.
- P01/P02: local segment timing observations (NOT a real 17:40 run).
"""
from datetime import date, datetime, timedelta
from types import SimpleNamespace
from zoneinfo import ZoneInfo
import json
import math
import time as time_module
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, select, event
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.base import Base
from app.models import DailyBar, DecisionBoardSnapshot, ForecastSnapshot, IndicatorSnapshot, Instrument
from app.providers.mock import MockProvider
from app.providers.types import BarRecord, QuoteRecord
from app.services.execution_policy import TaskExecutionPolicy
from app.services.task_service import TaskService
from app.utils.hashing import stable_hash
from app.workspace import display_scope
from app.workspace import local_compute as local

TZ = ZoneInfo("Asia/Shanghai")
AT = datetime(2026, 10, 26, 17, 40, tzinfo=TZ)
SHA = "a" * 40
CODES = ["510300.SH", "510500.SH"]


@pytest.fixture
def approved_two(monkeypatch):
    """The predicate must use the scope authority, not a hardcoded code list."""
    monkeypatch.setattr(display_scope, "approved_display_universe", lambda: tuple(CODES))
    return CODES


def settings_for(tmp_path, **overrides):
    return Settings(_env_file=None, app_env="test", market_provider="public_composite",
                    database_url=f"sqlite:///{tmp_path / 'research.sqlite3'}", **overrides)


def coverage_rows(codes=CODES, *, complete=True, status="ok"):
    return [{"ts_code": code, "stored_history_status": status,
             "stored_qualified_target_complete": True if complete else False}
            for code in codes]


def bars_result(**overrides):
    result = {
        "task_name": "refresh_bars", "status": "partial", "coverage_complete": False,
        "requested": 2, "completed": 1, "response_target_completed": 1,
        "stored_qualified_target_completed": 2, "failed_count": 0,
        "target_trade_date": "2026-10-26", "coverage_diagnostics": {"rows": coverage_rows()},
    }
    result.update(overrides)
    return result


def skip_results(**overrides):
    bars = bars_result(**{"stored_qualified_target_completed": 1, **overrides})
    return [{"task_name": "refresh_market_context", "status": "succeeded"}, bars]


def local_now(hour=17, minute=40):
    return datetime(2026, 10, 26, hour, minute, tzinfo=TZ)


# ---------------------------------------------------------------- U01-U12 ----


def test_u01_partial_settlement_accepts_stored_complete_scope(tmp_path, approved_two):
    settings = settings_for(tmp_path)
    coverage = local.partial_settlement_bars_coverage(
        bars_result(), universe=CODES, slot_id="2026-10-26 17:40", now=local_now(), settings=settings)
    assert coverage == {
        "slot_id": "2026-10-26 17:40", "target_trade_date": "2026-10-26",
        "requested": 2, "completed": 1, "response_target_completed": 1,
        "stored_qualified_target_completed": 2, "coverage_complete": False,
        "accepted_basis": "stored_qualified_complete",
        "evaluated_at": local_now().isoformat(),
    }


@pytest.mark.parametrize(("mutate", "value"), [
    ("status", "succeeded"),
    ("coverage_complete", True),
    ("failure_stage", "compute_service_call"),
    ("error_type", "ProviderError"),
    ("reason", "target_date_missing"),
    ("requested", 1),
    ("completed", 2),
    ("completed", 0),
    ("response_target_completed", 3),
    ("stored_qualified_target_completed", 1),
    ("failed_count", 1),
    ("target_trade_date", "2026-10-23"),
])
def test_u02_u12_partial_settlement_rejects_each_violation(tmp_path, approved_two, mutate, value):
    settings = settings_for(tmp_path)
    assert local.partial_settlement_bars_coverage(
        bars_result(**{mutate: value}), universe=CODES, slot_id="2026-10-26 17:40",
        now=local_now(), settings=settings) is None


@pytest.mark.parametrize(("hour", "minute"), [(17, 39), (17, 50), (17, 51)])
def test_u02_partial_settlement_requires_the_17_40_window(tmp_path, approved_two, hour, minute):
    settings = settings_for(tmp_path)
    assert local.partial_settlement_bars_coverage(
        bars_result(), universe=CODES, slot_id=f"2026-10-26 {hour:02d}:{minute:02d}",
        now=local_now(hour, minute), settings=settings) is None


def test_u02_partial_settlement_rejects_other_slots_and_incomplete_rows(tmp_path, approved_two):
    settings = settings_for(tmp_path)
    assert local.partial_settlement_bars_coverage(
        bars_result(), universe=CODES, slot_id="2026-10-26 16:40", now=local_now(16, 40),
        settings=settings) is None
    assert local.partial_settlement_bars_coverage(
        bars_result(coverage_diagnostics={"rows": coverage_rows(complete=False)}),
        universe=CODES, slot_id="2026-10-26 17:40", now=local_now(), settings=settings) is None
    assert local.partial_settlement_bars_coverage(
        bars_result(coverage_diagnostics={"rows": coverage_rows(status="unavailable")}),
        universe=CODES, slot_id="2026-10-26 17:40", now=local_now(), settings=settings) is None


def test_u03_marker_is_never_trusted_without_full_revalidation(tmp_path, approved_two):
    settings = settings_for(tmp_path)
    result = bars_result()
    coverage = local.partial_settlement_bars_coverage(
        result, universe=CODES, slot_id="2026-10-26 17:40", now=local_now(), settings=settings)
    result.update(accepted_partial_settlement=True, settlement_coverage=coverage)
    assert local.partial_settlement_result_accepted(result, settings=settings, universe=CODES)
    tampered = {**result, "completed": 2}
    assert not local.partial_settlement_result_accepted(tampered, settings=settings, universe=CODES)
    assert not local.partial_settlement_result_accepted(
        {**result, "accepted_partial_settlement": False}, settings=settings, universe=CODES)


# ---------------------------------------------------------------- U13-U18 ----


def test_u13_u14_expected_skip_accepts_first_clean_intraday_partial(tmp_path, approved_two):
    settings = settings_for(tmp_path)
    for slot in ("15:15", "16:10", "16:40"):
        hour, minute = map(int, slot.split(":"))
        facts = local.expected_intraday_skip(
            skip_results(), slot_id=f"2026-10-26 {slot}", universe=CODES,
            now=local_now(hour, minute), settings=settings)
        assert facts is not None and facts["reason"] == "upstream_daily_incomplete"
        assert facts["stored_qualified_target_completed"] == 1


@pytest.mark.parametrize(("mutate", "value"), [
    ("coverage_complete", True),
    ("status", "succeeded"),
    ("failure_stage", "compute_service_call"),
    ("error_type", "ProviderError"),
    ("reason", "target_date_missing"),
    ("requested", 1),
    ("completed", 2),
    ("completed", 0),
    ("stored_qualified_target_completed", 2),
    ("failed_count", 1),
    ("target_trade_date", "2026-10-23"),
])
def test_u15_u17_expected_skip_rejects_bars_faults(tmp_path, approved_two, mutate, value):
    settings = settings_for(tmp_path)
    assert local.expected_intraday_skip(
        skip_results(**{mutate: value}), slot_id="2026-10-26 16:10", universe=CODES,
        now=local_now(16, 10), settings=settings) is None


@pytest.mark.parametrize("slot", ["13:55", "14:20", "17:40", "11:40"])
def test_u15_expected_skip_is_limited_to_intraday_slots(tmp_path, approved_two, slot):
    settings = settings_for(tmp_path)
    hour, minute = map(int, slot.split(":"))
    assert local.expected_intraday_skip(
        skip_results(), slot_id=f"2026-10-26 {slot}", universe=CODES,
        now=local_now(hour, minute), settings=settings) is None


@pytest.mark.parametrize(("hour", "minute"), [(16, 9), (16, 21), (17, 0)])
def test_u15_expected_skip_requires_the_slot_window(tmp_path, approved_two, hour, minute):
    settings = settings_for(tmp_path)
    assert local.expected_intraday_skip(
        skip_results(), slot_id="2026-10-26 16:10", universe=CODES,
        now=local_now(hour, minute), settings=settings) is None


def test_u17_expected_skip_rejects_extra_required_stage_or_wrong_scope(tmp_path, approved_two):
    settings = settings_for(tmp_path)
    results = skip_results() + [{"task_name": "refresh_quotes", "status": "failed"}]
    assert local.expected_intraday_skip(
        results, slot_id="2026-10-26 16:10", universe=CODES, now=local_now(16, 10),
        settings=settings) is None
    assert local.expected_intraday_skip(
        skip_results(), slot_id="2026-10-26 16:10", universe=CODES[:1],
        now=local_now(16, 10), settings=settings) is None


# ---------------------------------------------------------------- U19-U22 ----


def test_u19_u22_lineage_revalidates_partial_scope_and_target(tmp_path, approved_two):
    settings = settings_for(tmp_path)
    result = bars_result()
    coverage = local.partial_settlement_bars_coverage(
        result, universe=CODES, slot_id="2026-10-26 17:40", now=local_now(), settings=settings)
    result.update(accepted_partial_settlement=True, settlement_coverage=coverage)
    base = {"target_trade_date": "2026-10-26"}
    assert local.partial_settlement_lineage_accepted(result, universe=CODES, base_manifest=base)
    assert not local.partial_settlement_lineage_accepted(
        result, universe=CODES, base_manifest={"target_trade_date": "2026-10-23"})
    assert not local.partial_settlement_lineage_accepted(
        {**result, "failed_count": 1}, universe=CODES, base_manifest=base)
    assert not local.partial_settlement_lineage_accepted(
        result, universe=CODES[:1], base_manifest=base)


# --------------------------------------------------- I11/I12, N01-N03 gate ----


def test_i11_i12_partial_and_skip_never_accept_a_reduced_scope(tmp_path):
    settings = settings_for(tmp_path)
    approved = display_scope.approved_display_universe()
    reduced = list(approved[:33])
    assert local.partial_settlement_bars_coverage(
        bars_result(requested=33, completed=32, response_target_completed=32,
                    stored_qualified_target_completed=33,
                    coverage_diagnostics={"rows": coverage_rows(reduced)}),
        universe=reduced, slot_id="2026-10-26 17:40", now=local_now(), settings=settings) is None
    assert local.expected_intraday_skip(
        [bars_result(requested=33, completed=32, response_target_completed=32,
                     stored_qualified_target_completed=32,
                     coverage_diagnostics={"rows": coverage_rows(reduced)})],
        slot_id="2026-10-26 16:10", universe=reduced, now=local_now(16, 10), settings=settings) is None


def test_n01_n03_export_coverage_rejects_reduced_or_inconsistent_scope():
    approved = list(display_scope.approved_display_universe())
    coverage = {"slot_id": "2026-10-26 17:40", "target_trade_date": "2026-10-26",
                "requested": 34, "completed": 30, "response_target_completed": 30,
                "stored_qualified_target_completed": 34, "coverage_complete": False,
                "accepted_basis": "stored_qualified_complete",
                "evaluated_at": local_now().isoformat()}
    assert local.settlement_coverage_for_export(
        coverage, universe=approved, target_trade_date="2026-10-26") == coverage
    assert local.settlement_coverage_for_export(
        coverage, universe=approved[:33], target_trade_date="2026-10-26") is None
    assert local.settlement_coverage_for_export(
        {**coverage, "stored_qualified_target_completed": 33},
        universe=approved, target_trade_date="2026-10-26") is None


# -------------------------------------------------------------- pipeline -----


@pytest.fixture
def partial_pipeline(tmp_path, monkeypatch):
    from app.services import (market_service, task_service, signal_service,
                              indicator_service, forecast_service, decision_board_service)
    class ClockMeta(type):
        def __instancecheck__(cls, value):
            return isinstance(value, datetime)
    class Clock(datetime, metaclass=ClockMeta):
        @classmethod
        def now(cls, tz=None):
            return AT.astimezone(tz) if tz else AT.replace(tzinfo=None)
    import app.services.settlement as settlement_service
    for module in (market_service, task_service, signal_service, indicator_service,
                   forecast_service, decision_board_service, local, settlement_service):
        if hasattr(module, "datetime"):
            monkeypatch.setattr(module, "datetime", Clock)
    monkeypatch.setenv("GIT_COMMIT_SHA", SHA)
    monkeypatch.setattr(display_scope, "approved_display_universe", lambda: tuple(CODES))
    settings = settings_for(tmp_path)
    cfg = settings.load_strategy()
    cfg["forecast"]["min_history"] = 60
    monkeypatch.setattr(Settings, "load_strategy", lambda self: cfg)

    class Provider(MockProvider):
        name = "synthetic_provider"
        missing_code = None
        def fetch_daily_bars(self, code, start_date, end_date):
            rows = []
            day = start_date
            while day <= end_date:
                if day.weekday() < 5 and not (code == self.missing_code and day == AT.date()):
                    price = 2 + (day.toordinal() % 1000) * .0001 + .01 * math.sin(day.toordinal() / 10)
                    rows.append(BarRecord(ts_code=code, trade_date=day, open=price, high=price + .02,
                        low=price - .02, close=price, pre_close=price - .001, pct_change=.1,
                        volume=1000000, amount=price * 1000000, adjust="none", source="akshare:em:v101"))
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
        instruments = {code: Instrument(ts_code=code, symbol=code[:6], name="synthetic", enabled=True)
                       for code in CODES}
        db.add_all(instruments.values())
        db.flush()
        for code in CODES:
            for row in provider.fetch_daily_bars(code, AT.date() - timedelta(days=420), AT.date()):
                columns = {key: getattr(row, key) for key in (
                    "trade_date", "open", "high", "low", "close", "pre_close", "volume",
                    "amount", "pct_change", "adjust", "source")}
                db.add(DailyBar(instrument_id=instruments[code].id, **columns,
                                quality_hash=stable_hash(columns), fetched_at=AT - timedelta(days=1)))
    factory = TaskService
    monkeypatch.setattr(task_service, "TaskService", lambda settings, **kwargs: factory(
        settings, provider=provider, execution_policy=TaskExecutionPolicy(resolve_runtime_provider=False)))
    def stamp(mapper, connection, target):
        target.generated_at = AT
    for model in (IndicatorSnapshot, ForecastSnapshot):
        event.listen(model, "before_insert", stamp)
    yield settings, provider, engine
    for model in (IndicatorSnapshot, ForecastSnapshot):
        event.remove(model, "before_insert", stamp)
    engine.dispose()


def _partial_run(settings):
    return local.compute_local(settings, CODES, private_research=True, closed_session_research=True,
                               settlement_slot_id="2026-10-26 17:40", execution_hash="e" * 64)


def test_i01_i10_12_10_partial_replay_builds_real_base_lineage_and_bundle(partial_pipeline):
    settings, provider, _ = partial_pipeline
    provider.missing_code = CODES[1]
    results = _partial_run(settings)
    bars = next(row for row in results if row["task_name"] == "refresh_bars")
    assert (bars["status"], bars["completed"], bars["stored_qualified_target_completed"]) == ("partial", 1, 2)
    assert bars["accepted_partial_settlement"] is True
    assert local.partial_settlement_result_accepted(bars, settings=settings, universe=CODES)
    quote = next(row for row in results if row["task_name"] == "refresh_quotes")
    assert results[-1]["task_name"] == "refresh_decision_board" and results[-1]["status"] == "succeeded", (
        quote.get("status"), quote.get("accepted_settled_daily"), quote.get("failure_stage"),
        quote.get("reason"))
    proof = next(row for row in results if local.settled_daily_result_accepted(row))
    base = proof.full_base
    coverage = bars["settlement_coverage"]
    assert base["target_trade_date"] == "2026-10-26" and base["execution_hash"] == "e" * 64
    assert local.validate_base_manifest(settings, CODES, base, code_sha=SHA, execution_hash="e" * 64,
                                        now=AT, partial_settlement_coverage=coverage)
    # The same stored partial bars stage fails closed unless the caller replays
    # the accepted coverage proof (fast-mode base reuse must pass it through).
    with pytest.raises(ValueError, match="base successful scoped stages required"):
        local.validate_base_manifest(settings, CODES, base, code_sha=SHA, execution_hash="e" * 64,
                                     now=AT)
    lineage = local.build_execution_lineage(
        settings, CODES, results, base_manifest=base, execution_hash="e" * 64,
        config_file_hash="f" * 64, mode="full", base_verified=True)
    bundle = local.export_local_v2(
        settings, sequence=1, code_sha=SHA, universe=CODES, now=AT, private_research=True,
        settled_daily_result=proof, execution_lineage=lineage, settlement_coverage=coverage)
    manifest = bundle["manifest"]
    assert manifest["settlement_coverage"] == coverage
    assert manifest["universe"] == CODES
    assert set(bundle["parts"]["details"]) == set(CODES)
    assert set(bundle["parts"]["charts"]) == set(CODES)
    assert all(bundle["parts"]["charts"][code]["bars"] for code in CODES)
    # U23: the added coverage claim stays inside the public display contract.
    from app.workspace.local_display_contract import (
        _scan_deep_privacy_and_actionable, validate_bundle_manifest)
    assert _scan_deep_privacy_and_actionable(manifest)
    assert validate_bundle_manifest(manifest).actionable is False


def test_i01_partial_requires_stored_complete_and_fails_closed(partial_pipeline):
    settings, provider, engine = partial_pipeline
    provider.missing_code = CODES[1]
    with Session(engine) as db, db.begin():
        victim = db.scalar(select(Instrument).where(Instrument.ts_code == CODES[1]))
        db.query(DailyBar).filter(DailyBar.instrument_id == victim.id,
                                  DailyBar.trade_date == AT.date()).delete()
    results = _partial_run(settings)
    bars = next(row for row in results if row["task_name"] == "refresh_bars")
    assert bars["status"] == "partial"
    assert bars.get("accepted_partial_settlement") is not True
    assert local.partial_settlement_result_accepted(bars, settings=settings, universe=CODES) is False
    assert results[-1]["task_name"] == "refresh_bars"


def test_c4_projection_cache_preserves_parts_hashes(partial_pipeline, monkeypatch):
    settings, provider, _ = partial_pipeline
    provider.missing_code = CODES[1]
    results = _partial_run(settings)
    proof = next(row for row in results if local.settled_daily_result_accepted(row))
    bars = next(row for row in results if row["task_name"] == "refresh_bars")
    base = proof.full_base
    lineage = local.build_execution_lineage(
        settings, CODES, results, base_manifest=base, execution_hash="e" * 64,
        config_file_hash="f" * 64, mode="full", base_verified=True)
    kwargs = dict(sequence=7, code_sha=SHA, universe=CODES, now=AT, private_research=True,
                  settled_daily_result=proof, execution_lineage=lineage,
                  settlement_coverage=bars["settlement_coverage"])
    from app.workspace import candle_periods as candle_module
    from app.workspace import read_model as read_model_module
    class FixedClock(datetime):
        @classmethod
        def now(cls, tz=None):
            return AT.astimezone(tz) if tz else AT.replace(tzinfo=None)
    monkeypatch.setattr(read_model_module, "datetime", FixedClock)
    monkeypatch.setattr(candle_module, "datetime", FixedClock)
    cached = local.export_local_v2(settings, **kwargs)
    real_chart, real_detail = local.chart_data, local.instrument_detail
    monkeypatch.setattr(local, "chart_data", lambda *a, **k: real_chart(*a, **{**k, "_cache": None}))
    monkeypatch.setattr(local, "instrument_detail", lambda *a, **k: real_detail(*a, **{**k, "_cache": None}))
    uncached = local.export_local_v2(settings, **kwargs)
    assert cached["manifest"]["parts_hashes"] == uncached["manifest"]["parts_hashes"]
    assert cached["parts"] == uncached["parts"]


# --------------------------------------------------------------- C4 unit -----


@pytest.fixture
def read_model_db(tmp_path):
    settings = settings_for(tmp_path)
    engine = create_engine(settings.database_url)
    Base.metadata.create_all(engine)
    with Session(engine) as db, db.begin():
        inst = Instrument(ts_code=CODES[0], symbol=CODES[0][:6], name="synthetic", enabled=True)
        db.add(inst)
        db.flush()
        day = AT.date() - timedelta(days=430)
        while day <= AT.date():
            if day.weekday() < 5:
                price = 3 + (day.toordinal() % 1000) * .0001
                columns = {"trade_date": day, "open": price, "high": price + .02, "low": price - .02,
                           "close": price, "pre_close": price - .001, "volume": 1000000,
                           "amount": price * 1000000, "pct_change": .1, "adjust": "none",
                           "source": "akshare:em:v101"}
                db.add(DailyBar(instrument_id=inst.id, **columns,
                                quality_hash=stable_hash(columns), fetched_at=AT - timedelta(days=1)))
            day += timedelta(days=1)
    yield settings, engine
    engine.dispose()


def _strip_computed_at(value):
    if isinstance(value, dict):
        return {key: _strip_computed_at(item) for key, item in value.items() if key != "computed_at"}
    if isinstance(value, list):
        return [_strip_computed_at(item) for item in value]
    return value


def test_c4_chart_and_detail_readings_are_identical_with_cache(read_model_db):
    from app.workspace.read_model import chart_data, instrument_detail
    settings, engine = read_model_db
    with Session(engine) as db:
        daily = chart_data(db, settings, CODES[0], "1d", 250, as_of=AT)
        cache = {}
        cached_daily = chart_data(db, settings, CODES[0], "1d", 250, as_of=AT, _cache=cache)
        again = chart_data(db, settings, CODES[0], "1d", 250, as_of=AT, _cache=cache)
        assert _strip_computed_at(daily) == _strip_computed_at(cached_daily) == _strip_computed_at(again)
        weekly = chart_data(db, settings, CODES[0], "1w", 250, as_of=AT)
        weekly_cached = chart_data(db, settings, CODES[0], "1w", 250, as_of=AT, _cache=cache)
        monthly_cached = chart_data(db, settings, CODES[0], "1mo", 250, as_of=AT, _cache=cache)
        weekly_again = chart_data(db, settings, CODES[0], "1w", 250, as_of=AT, _cache=cache)
        assert _strip_computed_at(weekly) == _strip_computed_at(weekly_cached) == _strip_computed_at(weekly_again)
        assert monthly_cached is not None
        # The 8000-bar recursive daily read is computed once per code.
        keys = [key for key in cache if key[0] == "chart" and key[2] == "1d" and key[3] == 8000]
        assert len(keys) == 1
        detail = instrument_detail(db, settings, CODES[0], None, as_of=AT, _display_chart=daily)
        detail_cache = {}
        detail_cached = instrument_detail(db, settings, CODES[0], None, as_of=AT,
                                          _display_chart=daily, _cache=detail_cache)
        detail_again = instrument_detail(db, settings, CODES[0], None, as_of=AT,
                                         _display_chart=daily, _cache=detail_cache)
        assert _strip_computed_at(detail) == _strip_computed_at(detail_cached) == _strip_computed_at(detail_again)
        assert any(key[0] == "board_payload" for key in detail_cache)


# --------------------------------------------------------------- C1 unit -----


class FetchProvider:
    name = "fixture_daily_provider"
    def __init__(self, tracker):
        self.tracker = tracker
        tracker["instances"].append(self)
    def fetch_daily_bars(self, code, start_date, end_date):
        self.tracker["calls"].append(self)
        rows, day = [], end_date - timedelta(days=4)
        while day <= end_date:
            if day.weekday() < 5:
                rows.append(BarRecord(ts_code=code, trade_date=day, open=2.0, high=2.1, low=1.9,
                                      close=2.0, pre_close=1.99, pct_change=.1, volume=1000,
                                      amount=2000, adjust="none", source="akshare:em:v101"))
            day += timedelta(days=1)
        return rows


def _fetch_db(tmp_path, codes=CODES):
    tmp_path.mkdir(parents=True, exist_ok=True)
    settings = settings_for(tmp_path)
    engine = create_engine(settings.database_url)
    Base.metadata.create_all(engine)
    with Session(engine) as db, db.begin():
        db.add_all([Instrument(ts_code=code, symbol=code[:6], name="synthetic", enabled=True)
                    for code in codes])
    return settings, engine


def _fetch_run(tmp_path, monkeypatch, *, workers, factory):
    from app.services import market_service as market_module
    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return AT.astimezone(tz) if tz else AT.replace(tzinfo=None)
    monkeypatch.setattr(market_module, "datetime", Clock)
    settings, engine = _fetch_db(tmp_path)
    settings = settings.model_copy(update={"local_bars_fetch_workers": workers})
    tracker = {"instances": [], "calls": []}
    provider = FetchProvider({"instances": [], "calls": []})
    service = market_module.MarketService(provider, settings, persist_provider_audits=False,
                                          provider_factory=(lambda: FetchProvider(tracker)) if factory else None)
    with Session(engine) as db, db.begin():
        result = service.refresh_daily_bars(db)
        rows = db.execute(select(DailyBar.instrument_id, DailyBar.trade_date, DailyBar.close,
                                 DailyBar.quality_hash).order_by(DailyBar.instrument_id, DailyBar.trade_date)).all()
    engine.dispose()
    main_calls = provider.tracker["calls"]
    return {key: value for key, value in result.items() if key != "run_id"}, rows, tracker, main_calls


def test_c1_parallel_fetch_matches_sequential_result(tmp_path, monkeypatch):
    sequential, seq_rows, seq_tracker, seq_calls = _fetch_run(
        tmp_path / "seq", monkeypatch, workers=1, factory=False)
    parallel, par_rows, tracker, main_calls = _fetch_run(
        tmp_path / "par", monkeypatch, workers=2, factory=True)
    assert parallel == sequential
    assert par_rows == seq_rows
    assert seq_calls and not main_calls
    assert tracker["instances"] and set(map(id, tracker["calls"])) == set(map(id, tracker["instances"]))


def test_c1_single_worker_keeps_the_sequential_provider(tmp_path, monkeypatch):
    _, _, tracker, main_calls = _fetch_run(tmp_path, monkeypatch, workers=1, factory=True)
    assert main_calls and not tracker["instances"]


def test_p02_bounded_parallel_fetch_shortens_wall_time(tmp_path, monkeypatch):
    from app.services import market_service as market_module
    class SlowProvider(FetchProvider):
        def fetch_daily_bars(self, code, start_date, end_date):
            time_module.sleep(0.08)
            return super().fetch_daily_bars(code, start_date, end_date)
    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return AT.astimezone(tz) if tz else AT.replace(tzinfo=None)
    monkeypatch.setattr(market_module, "datetime", Clock)
    codes = [f"51{index:04d}.SH" for index in range(6)]
    timings = {}
    for label, workers, factory in (("sequential", 1, False), ("parallel", 4, True)):
        settings, engine = _fetch_db(tmp_path / label, codes)
        settings = settings.model_copy(update={"local_bars_fetch_workers": workers})
        tracker = {"instances": [], "calls": []}
        service = market_module.MarketService(
            SlowProvider({"instances": [], "calls": []}), settings, persist_provider_audits=False,
            provider_factory=(lambda: SlowProvider(tracker)) if factory else None)
        with Session(engine) as db, db.begin():
            started = time_module.monotonic()
            service.refresh_daily_bars(db)
            timings[label] = time_module.monotonic() - started
        engine.dispose()
    print(f"P02 sequential={timings['sequential']:.3f}s parallel={timings['parallel']:.3f}s")
    assert timings["parallel"] < timings["sequential"]


# ------------------------------------------- P2-1 audit trace attribution -----

TRACE_CODES = ["159915.SZ", "510300.SH", "510500.SH", "512100.SH"]


class TraceProvider:
    """Distinct rows per code so every fetch has a unique composite trace hash."""

    name = "fixture_trace_daily_provider"

    def fetch_daily_bars(self, code, start_date, end_date):
        price = 2.0 + (TRACE_CODES.index(code) * 0.1)
        rows, day = [], end_date - timedelta(days=4)
        while day <= end_date:
            if day.weekday() < 5:
                rows.append(BarRecord(ts_code=code, trade_date=day, open=price, high=price + 0.02,
                                      low=price - 0.02, close=price, pre_close=price - 0.001,
                                      pct_change=0.1, volume=1000, amount=price * 1000,
                                      adjust="none", source="akshare:em:v101"))
            day += timedelta(days=1)
        return rows


def _trace_audit_run(tmp_path, monkeypatch, *, workers):
    from sqlalchemy import func
    from app.models import ProviderAudit
    from app.providers.composite import CompositeProvider
    from app.services import market_service as market_module

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return AT.astimezone(tz) if tz else AT.replace(tzinfo=None)

    monkeypatch.setattr(market_module, "datetime", Clock)
    settings, engine = _fetch_db(tmp_path, TRACE_CODES)
    settings = settings.model_copy(update={"local_bars_fetch_workers": workers})
    service = market_module.MarketService(
        CompositeProvider([TraceProvider()]), settings, persist_provider_audits=True,
        provider_factory=(lambda: CompositeProvider([TraceProvider()])) if workers > 1 else None)
    with Session(engine) as db, db.begin():
        result = service.refresh_daily_bars(db)
        audits = db.scalars(select(ProviderAudit).order_by(ProviderAudit.id)).all()
        stored = db.scalar(select(func.count()).select_from(DailyBar))
        observed = [{"quality_hash": row.quality_hash, "provider": row.provider,
                     "record_count": row.record_count} for row in audits]
    engine.dispose()
    return {key: value for key, value in result.items() if key != "run_id"}, observed, stored


def _expected_trace_hashes(end_date):
    provider = TraceProvider()
    expected = {}
    for code in TRACE_CODES:
        rows = provider.fetch_daily_bars(code, end_date, end_date)
        expected[code] = (stable_hash(rows), len(rows))
    return expected


def test_c1_provider_audit_traces_map_per_instrument_in_both_modes(tmp_path, monkeypatch):
    seq_result, seq_audits, seq_stored = _trace_audit_run(
        tmp_path / "seq-audit", monkeypatch, workers=1)
    par_result, par_audits, par_stored = _trace_audit_run(
        tmp_path / "par-audit", monkeypatch, workers=2)
    # The parallel fetch must not change the ingestion result.
    assert par_result == seq_result
    # 4 instruments x 3 stored trading days; the outcome-level "stored" is per instrument.
    assert (seq_stored, par_stored) == (12, 12)
    assert par_result["requested"] == 4 and par_result["completed"] == 4
    assert par_result["stored_qualified_target_completed"] == 4
    assert par_result["coverage_complete"] is True
    expected = _expected_trace_hashes(date.fromisoformat(par_result["target_trade_date"]))
    for label, observed in (("sequential", seq_audits), ("parallel", par_audits)):
        mapped = [next((code for code, (digest, _count) in expected.items()
                        if digest == row["quality_hash"]), None) for row in observed]
        assert mapped == TRACE_CODES, (label, mapped)
        assert [row["record_count"] for row in observed] == [expected[code][1] for code in TRACE_CODES]
        assert all(row["provider"] == TraceProvider.name for row in observed)
