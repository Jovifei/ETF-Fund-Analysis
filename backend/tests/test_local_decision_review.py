"""Synthetic fixtures only. The review never needs a live source or a mail configuration."""
from datetime import date, timedelta
from types import SimpleNamespace

import pytest

from scripts import review_local_decisions as audit


END = date(2026, 10, 30)
CODE = "510300.SH"


def history():
    from app.services.trading_calendar_service import _xshg_calendar

    dates = _xshg_calendar().sessions_in_range("2025-01-01", END.isoformat())[-300:]
    return [
        SimpleNamespace(
            trade_date=stamp.date(), source="akshare:em:v101", adjust="none",
            open=2.01, close=2 + (n % 30) / 1000, high=2.04, low=1.99,
            volume=12300 + n, amount=(12300 + n) * 2.01,
            pre_close=None, pct_change=None,
        )
        for n, stamp in enumerate(dates)
    ]


@pytest.mark.parametrize("issue", ["future", "hole", "mixed", "duplicate", "mock", "zero", "volume", "ohlc"])
def test_unusable_history_is_not_graded(issue):
    rows = history()
    if issue == "future":
        rows[-1].trade_date += timedelta(days=1)
    if issue == "hole":
        rows.pop(-5)
    if issue == "mixed":
        rows[-1].adjust = "qfq"
    if issue == "duplicate":
        rows.insert(1, rows[0])
    if issue == "mock":
        rows[-1].source = "mock"
    if issue == "zero":
        rows[-1].volume = 0
    if issue == "volume":
        rows[-1].amount *= 100
    if issue == "ohlc":
        rows[-1].high = float("nan")
    with pytest.raises(ValueError):
        audit.recompute(CODE, END, rows, audit.strategy())


def test_recompute_uses_prior_session_and_leaves_input_unchanged():
    rows = history()
    before = [vars(r).copy() for r in rows]
    result = audit.recompute(CODE, END, rows, audit.strategy())
    assert result["base"] and result["final"]
    assert result["last_day"] == str(END)
    assert result["prior_day"] == str(rows[-2].trade_date)
    assert result["bar_count"] == 300
    assert before == [vars(r) for r in rows]


def test_offline_review_does_not_cross_split_price_bases(monkeypatch):
    from app.providers import corporate_action_contract as actions

    rows = history()
    current = actions.CorporateActionEvent(CODE, rows[-2].trade_date, END, "1:2", "test_split")
    future = actions.CorporateActionEvent(CODE, END, END + timedelta(days=3), "1:2", "future_split")
    monkeypatch.setattr(actions, "official_corporate_actions", lambda code: (future,))
    assert audit.recompute(CODE, END, rows, audit.strategy())["last_day"] == END.isoformat()
    monkeypatch.setattr(actions, "official_corporate_actions", lambda code: (current, future))
    # Raw prices halve, volume doubles and turnover stays comparable across the split.
    for field in ("open", "high", "low", "close"):
        setattr(rows[-1], field, getattr(rows[-1], field) / 2)
    rows[-1].volume *= 2
    with pytest.raises(audit.IncompleteHistory, match="comparison_price_basis_changed"):
        audit.recompute(CODE, END, rows, audit.strategy())


def test_no_attempt_to_synthesize_first_acceptance():
    assert audit.first_receipt({"status": "already_accepted", "received_at": "2026-10-30T09:45:00Z"}) is None
    assert audit.first_receipt({"status": "accepted", "received_at": "2026-10-30T09:50:00Z"}) == "2026-10-30T09:50:00Z"


def test_reject_future_or_ambiguous_database_root(tmp_path):
    with pytest.raises(ValueError):
        audit.review(tmp_path, END)
    assert not list(tmp_path.iterdir())


def test_offline_db_reader_does_not_create_missing_database(tmp_path):
    with pytest.raises((OSError, ValueError)):
        audit.open_readonly(tmp_path / "db" / "research.sqlite3")
    assert not list(tmp_path.iterdir())


def test_review_detects_conflicting_publication_and_returns_no_raw_rows(monkeypatch):
    def result(*_):
        return dict(last_day=str(END), prior_day="2026-10-29", bar_count=300,
                    base="观望", final="可入场", close=2.1, change=0.01)

    monkeypatch.setattr(audit, "recompute", result)
    row = {"ts_code": CODE, "grade": "减仓", "grade_final": "减仓", "grade_base": "观望",
           "return_1d": 0.01, "actionable": False, "research_only": True}
    detail = {"indicator_as_of": str(END), "daily_as_of": str(END),
              "target_trade_date": str(END), "decision": dict(row)}
    verdict = audit.compare(row, detail, END, [], {})
    assert verdict["match"] is False and "final" in verdict["differences"]
    assert "price" not in verdict and "history" not in verdict
    for key, value in (("grade_base", "减仓"), ("grade_final", "可试探"), ("return_1d", -0.01),
                       ("actionable", True), ("research_only", False)):
        with pytest.raises(ValueError):
            audit.compare(row, {**detail, "decision": {**row, key: value}}, END, [], {})
    for field in ("indicator_as_of", "daily_as_of", "target_trade_date"):
        with pytest.raises(ValueError):
            audit.compare(row, {**detail, field: "2026-10-29"}, END, [], {})


def test_replay_never_accepts_missing_structure(monkeypatch):
    monkeypatch.setattr(audit, "structure_v1_from_history", lambda **kwargs: None)
    with pytest.raises(ValueError):
        audit.recompute(CODE, END, history(), audit.strategy())

def hithink_document(day=END):
    from datetime import datetime, timezone

    stamp = int(datetime.combine(day, datetime.min.time(),
                                timezone(timedelta(hours=8))).timestamp() * 1000)
    return {"code": 0, "data": {"thscode": CODE, "interval": "1d", "adjust": None,
                                 "timestamp": stamp, "item": [
        {"date_ms": stamp, "open_price": 2, "close_price": 2.02, "high_price": 2.03,
         "low_price": 1.99, "turnover": 220, "volume": 110},
    ]}}


def test_hithink_null_adjust_is_forward_adjusted_not_a_raw_repair():
    from app.providers.hithink import historical_coverage

    result = historical_coverage(hithink_document(), [CODE], END, {END})
    assert result["price_basis"] == "qfq" and result["overlap"] == 1
    assert not result["raw_backfill_allowed"] and not result["used_for_grading"]
    assert "close_price" not in str(result)
    assert historical_coverage(hithink_document(), [CODE], END, set())["only_in_export"] == [str(END)]


@pytest.mark.parametrize("issue", ["api", "bool", "wrong_symbol", "duplicate", "timestamp",
                                   "bad_adjust", "bad_price", "bad_volume", "weekend", "future"])
def test_bad_secondary_source_cannot_enter_research(issue):
    from app.providers.hithink import historical_coverage

    doc = hithink_document(END + timedelta(days=1) if issue == "weekend" else END)
    data = doc["data"]
    if issue == "api":
        doc["code"] = 403
    if issue == "bool":
        doc["code"] = False
    if issue == "wrong_symbol":
        data["thscode"] = "510310.SH"
    if issue == "duplicate":
        data["item"] *= 2
    if issue == "timestamp":
        data["timestamp"] += 86400000
    if issue == "bad_adjust":
        data["adjust"] = "none"
    if issue == "bad_price":
        data["item"][0]["low_price"] = 3
    if issue == "bad_volume":
        data["item"][0]["volume"] = float("nan")
    cutoff = END - timedelta(days=1) if issue == "future" else END + timedelta(days=3)
    with pytest.raises(ValueError):
        historical_coverage(doc, [CODE], cutoff, {END})

def test_calendar_outside_verified_range_is_distinct_from_missing_history(monkeypatch):
    rows = history()
    with pytest.raises(audit.IncompleteHistory, match="recent_session_mismatch"):
        audit.recompute(CODE, END, rows[:-2] + rows[-1:], audit.strategy())

    def absent():
        raise ValueError("unavailable")

    monkeypatch.setattr(audit, "_xshg_calendar", absent)
    with pytest.raises(audit.IncompleteHistory, match="calendar_unavailable"):
        audit.recompute(CODE, END, rows, audit.strategy())


def test_local_reader_clips_future_and_cannot_mutate_the_file(tmp_path):
    from contextlib import closing
    import sqlite3

    path = tmp_path / "bars.sqlite3"
    with closing(sqlite3.connect(path)) as db:
        db.executescript("""
        CREATE TABLE instruments(id, ts_code);
        INSERT INTO instruments VALUES (1, '510300.SH');
        CREATE TABLE daily_bars(id, instrument_id, trade_date, open, high, low, close, pre_close,
                               volume, amount, pct_change, adjust, source);
        INSERT INTO daily_bars VALUES (1,1,'2026-10-30',2,2,2,2,2,10,20,0,'none','akshare:em:v101');
        INSERT INTO daily_bars VALUES (2,1,'2026-11-02',8,8,8,8,8,10,80,0,'none','akshare:em:v101');
        """)
    with closing(audit.open_readonly(path)) as db:
        assert [x.trade_date for x in audit.history(db, CODE, END)] == [END]
        with pytest.raises(sqlite3.OperationalError):
            db.execute("UPDATE daily_bars SET close=0")
