"""A first local run must not infer a crossover from a missing previous snapshot."""
from copy import deepcopy
from datetime import date
from types import SimpleNamespace

import pandas as pd
import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.base import Base
from app.models import DailyBar, IndicatorSnapshot, Instrument
from app.services.decision_board_service import DecisionBoardService
from app.services.indicator_service import IndicatorService
from app.services.signal_grade_service import SignalGradeService, classify_row
from app.services.trading_calendar_service import _xshg_calendar
from app.utils.indicator_history import previous_values
from app.utils.indicators_v05 import calculate_indicators


@pytest.fixture
def market():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        instrument = Instrument(ts_code="510300.SH", symbol="510300", name="synthetic", enabled=True)
        db.add(instrument)
        db.flush()
        days = _xshg_calendar().sessions_in_range("2025-01-06", "2026-10-08")[-300:]
        rows = [DailyBar(instrument_id=instrument.id, trade_date=day.date(), source="akshare:em:v101",
                         open=2.01, high=2.08, low=1.96, close=2 + (i % 17) / 1000,
                         volume=100000 + i, amount=(100000 + i) * 2.01, adjust="none",
                         quality_hash=f"{i:064x}") for i, day in enumerate(days)]
        db.add_all(rows)
        db.flush()
        cfg = get_settings().model_copy(update={"market_provider": "public_composite"})
        yield db, rows, cfg
    engine.dispose()


def latest(db, cfg):
    result = IndicatorService(cfg).refresh_all(db, codes=["510300.SH"])
    assert not result["failures"]
    db.flush()
    db.expire_all()
    return db.scalars(select(IndicatorSnapshot).order_by(IndicatorSnapshot.as_of_date.desc())).first()


def test_cold_start_uses_only_prior_day_inputs_and_does_not_invent_a_historical_run(market):
    db, rows, cfg = market
    current = latest(db, cfg)
    inputs = [{key: getattr(row, key) for key in ("trade_date", "open", "high", "low",
                                                  "close", "volume", "amount")} for row in rows[:-1]]
    expected = calculate_indicators(pd.DataFrame(inputs), cfg.load_strategy()["indicator"]).values
    found = previous_values(db, current)
    assert found and found["_as_of_date"] == "2026-09-30"
    assert found["_comparison_basis"] == "recomputed_previous_session"
    for key in ("close", "kdj_k", "kdj_d", "kdj_j", "macd_dif", "macd_dea", "macd_hist",
                "rsi14", "volume_ratio", "ma20", "td_buy_setup", "td_sell_setup", "return_1d"):
        assert found[key] == expected[key], key
    for read in (SignalGradeService._previous_indicators, DecisionBoardService._previous_indicator_values):
        assert read(db, {current.instrument_id: current})[current.instrument_id] == found
    assert len(db.scalars(select(IndicatorSnapshot)).all()) == 1
    rows[-1].close = 2.06
    assert previous_values(db, latest(db, cfg)) == found


def test_interrupted_run_and_incompatible_snapshot_do_not_override_verified_prefix(market):
    db, rows, cfg = market
    current = latest(db, cfg)
    expected = previous_values(db, current)
    assert expected
    prior = IndicatorSnapshot(instrument_id=current.instrument_id, version=current.version,
                              feature_schema_version=current.feature_schema_version,
                              config_hash=current.config_hash, data_quality=1, technical_score=50, risk_score=50,
                              trend_label="fixture", input_hash="a" * 64, values_json={"kdj_d": 99},
                              generated_at=current.generated_at, as_of_date=rows[-3].trade_date)
    db.add(prior)
    db.flush()
    assert previous_values(db, current) == expected
    prior.as_of_date = rows[-2].trade_date
    prior.config_hash = "b" * 64
    db.flush()
    assert previous_values(db, current) == expected
    prior.config_hash = current.config_hash
    db.flush()
    assert previous_values(db, current) is None  # Same identity but conflicting history.
    prior.values_json = {k: v for k, v in expected.items() if not k.startswith("_")}
    db.flush()
    assert previous_values(db, current)["_comparison_basis"] == "previous_same_formula_snapshot"


@pytest.mark.parametrize("field", ["instrument_id", "as_of_date", "version", "config_hash",
                                   "feature_schema_version", "input_hash", "payload"])
def test_prior_inputs_cannot_move_between_snapshots(market, field):
    db, _, cfg = market
    current = latest(db, cfg)
    assert previous_values(db, current)
    fields = ("instrument_id", "as_of_date", "version", "config_hash", "feature_schema_version",
              "input_hash", "reproducibility_json")
    altered = SimpleNamespace(**{k: deepcopy(getattr(current, k)) for k in fields})
    if field == "payload":
        altered.reproducibility_json["prior_session"]["values"]["kdj_d"] = 100
    else:
        setattr(altered, field, {"instrument_id": 999, "as_of_date": date(2026, 10, 12)}.get(field, "x"))
    assert previous_values(db, altered) is None


def test_missing_exchange_session_never_falls_back_to_two_days_ago(market):
    db, rows, cfg = market
    db.delete(rows[-2])
    db.flush()
    current = latest(db, cfg)
    assert previous_values(db, current) is None
    row = classify_row(current.values_json, previous=None, pct_change=0.01,
                       cfg=cfg.load_strategy()["signal_grade"], require_confirmed_prior=True)
    assert row["grade"] == "数据异常" and "前一交易日" in row["grade_reason"]


def test_grade_reader_sees_same_run_and_rejects_unbound_evidence(market):
    from datetime import datetime

    db, _, cfg = market
    current = latest(db, cfg)
    # The fixture simulates a snapshot taken on the first session after a holiday.
    current.generated_at = datetime.fromisoformat("2026-10-08T16:40:00+08:00")
    db.flush()
    at = datetime.fromisoformat("2026-10-08T17:40:00+08:00")
    service = SignalGradeService(cfg)
    expected = classify_row(current.values_json, previous=previous_values(db, current),
                            pct_change=current.values_json["return_1d"], cfg=service.config)
    first = service.build(db, as_of=at)["rows"][0]
    assert first["grade"] == expected["grade"] != "数据异常"
    assert first["kdj"] == expected["kdj"] and first["macd"] == expected["macd"]
    current.reproducibility_json = {}
    db.flush()
    blocked = service.build(db, as_of=at)["rows"][0]
    assert blocked["grade"] == "数据异常" and "前一交易日" in blocked["grade_reason"]


def test_later_snapshot_is_not_available_at_the_original_cutoff(market):
    from datetime import timedelta

    db, rows, cfg = market
    current = latest(db, cfg)
    expected = previous_values(db, current)
    later = IndicatorSnapshot(instrument_id=current.instrument_id, version=current.version,
                              feature_schema_version=current.feature_schema_version,
                              config_hash=current.config_hash, data_quality=1, technical_score=50, risk_score=50,
                              trend_label="fixture", input_hash="a" * 64, values_json={"kdj_d": 99},
                              generated_at=current.generated_at + timedelta(minutes=1),
                              as_of_date=rows[-2].trade_date)
    db.add(later)
    db.flush()
    assert previous_values(db, current) == expected


def test_corporate_action_cutoff_never_uses_tomorrows_split(market, monkeypatch):
    from app.providers import corporate_action_contract as actions

    db, rows, cfg = market
    before = latest(db, cfg)
    expected = previous_values(db, before)
    assert expected is not None
    split = SimpleNamespace(ex_date=date(2026, 10, 9))
    original = actions.official_corporate_actions
    monkeypatch.setattr(actions, "official_corporate_actions", lambda code: (split,) if code == "510300.SH" else original(code))
    frame = pd.DataFrame([{key: getattr(item, key) for key in
                           ("trade_date", "open", "high", "low", "close", "volume", "amount")} for item in rows])
    # The comparison uses a frame already bounded to the current market date.
    service = IndicatorService(cfg)
    assert service._settled_comparison(frame, "510300.SH")[1]["kdj_d"] == expected["kdj_d"]
    split.ex_date = date(2026, 10, 8)
    assert service._settled_comparison(frame, "510300.SH") is None
