"""Only synthetic rows are used for historical-extension diagnostics."""
import hashlib
import json
import sqlite3
from contextlib import closing

import pytest
from app.providers.tencent import TencentProvider
from app.services.trading_calendar_service import _xshg_calendar

from scripts import compare_history_extension as audit

CODE = "1" * 6 + ".SH"
SECOND = "2" * 6 + ".SZ"
SOURCE = TencentProvider.source


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture
def inputs(tmp_path, monkeypatch):
    monkeypatch.setattr(audit, "approved_display_universe", lambda: (CODE,))
    days = [s.date().isoformat() for s in _xshg_calendar().sessions_in_range("2019-01-02", "2020-05-29")]
    rows = []
    for i, day in enumerate(days):
        price = 10 + i / 1000 + (i % 7) / 100
        rows.append(dict(date=day, open=price, high=price + .08, low=price - .1, close=price,
                         volume=10000 + i, amount=(10000 + i) * price))
    snapshot = tmp_path / "snapshot.sqlite3"
    with closing(sqlite3.connect(snapshot)) as db:
        db.executescript("""
            CREATE TABLE instruments(id INTEGER, ts_code TEXT, enabled INT);
            CREATE TABLE daily_bars(instrument_id INTEGER,trade_date TEXT,open REAL,high REAL,
                low REAL,close REAL,volume REAL,amount REAL,pre_close REAL,adjust TEXT,source TEXT);
        """)
        for ident, code in enumerate((CODE, SECOND), 1):
            db.execute("INSERT INTO instruments VALUES(?,?,1)", (ident, code))
            db.executemany("INSERT INTO daily_bars VALUES (?,?,?,?,?,?,?,?,NULL,'none',?)",
                           [(ident, *row.values(), SOURCE) for row in rows[30:]])
        db.commit()
    archive = dict(provider="TencentProvider", operation="fetch_daily_bars", code=CODE,
                   adjust="none", requested=[days[0], days[49]], rows=rows[:50])
    return snapshot, tmp_path / "earlier.json", archive, days[-1]


def invoke(inputs, capsys, *, raw=None, stale=False, bad_archive=False, extra=()):
    db, path, doc, as_of = inputs
    path.write_text(raw if raw is not None else json.dumps(doc), encoding="utf-8")
    zero = "0" * 64
    original = digest(db), digest(path)
    args = ["--snapshot", str(db), "--sha256", zero if stale else original[0], "--as-of", as_of,
            "--history", CODE, str(path), zero if bad_archive else original[1], *extra]
    rc = audit.main(args)
    assert (digest(db), digest(path)) == original
    captured = capsys.readouterr()
    assert not captured.err and str(path.parent) not in captured.out
    result = json.loads(captured.out)
    if rc:
        assert rc == 2 and result["status"] == "blocked" and "rows" not in result
    return result


def test_repeatable_complete_background_immutable(inputs, capsys):
    a = invoke(inputs, capsys)
    assert a == invoke(inputs, capsys)
    assert a["status"] == "research_only" and not a["actionable"] and not a["calibrated"]
    assert a["enabled"] == 2 and a["approved"] == 1 and a["accepted"] == 30
    assert a["neighbors"] == 80 and a["minimum_effective_windows"] == 10
    assert a["archives"][CODE]["overlap"] == 20
    row = a["rows"][CODE]
    assert row["after"]["bars"] == row["before"]["bars"] + 30
    assert row["after"]["p_up"] is None and row["state"] == "missing"
    assert row["after"]["effective"] < 10 and row["after"]["reason"] == "insufficient_independent_windows"


@pytest.mark.parametrize("error", [
    "db_digest", "history_digest", "duplicate_field", "duplicate_day", "order", "range", "short",
    "code", "provider", "operation", "adjust", "future", "cross_provider", "wrong_basis", "boolean",
    "as_of", "repeat_code", "gap_in_overlap", "duplicate_local", "sidecar", "missing_scope",
    "open", "high", "low", "close", "volume", "amount",
])
def test_bad_evidence_blocks_entire_comparison(inputs, capsys, error, monkeypatch):
    db, path, doc, last = inputs
    raw, extra = None, []
    rows = doc["rows"]
    if error in ("provider", "operation", "adjust", "code"):
        doc[error] = "wrong"
    elif error == "duplicate_field":
        raw = '{"adjust":"none",' + json.dumps(doc)[1:]
    elif error == "duplicate_day":
        rows.insert(2, rows[2])
    elif error == "order":
        rows[0], rows[1] = rows[1], rows[0]
    elif error == "range":
        doc["requested"][0] = rows[1]["date"]
    elif error == "short":
        rows.pop()
        doc["requested"][1] = rows[-1]["date"]
    elif error == "gap_in_overlap":
        rows.pop(-3)
    elif error == "boolean":
        rows[-3]["high"] = True
    elif error == "as_of":
        inputs = db, path, doc, rows[-1]["date"]
    elif error == "repeat_code":
        extra = ["--history", CODE, str(path), hashlib.sha256(json.dumps(doc).encode()).hexdigest()]
    elif error == "sidecar":
        db.with_name(db.name + "-wal").touch()
    elif error == "missing_scope":
        monkeypatch.setattr(audit, "approved_display_universe", lambda: (CODE, SECOND, "absent"))
    elif error in ("future", "cross_provider", "wrong_basis", "duplicate_local"):
        with closing(sqlite3.connect(db)) as con:
            if error == "future":
                con.execute("UPDATE daily_bars SET trade_date='2099-06-01' WHERE trade_date=? AND instrument_id=2", (last,))
            elif error == "duplicate_local":
                con.execute("INSERT INTO daily_bars SELECT * FROM daily_bars WHERE rowid=2")
            else:
                field = "source" if error == "cross_provider" else "adjust"
                con.execute(f"UPDATE daily_bars SET {field}='unsupported' WHERE rowid=1")
            con.commit()
    elif error in ("open", "high", "low", "close", "volume", "amount"):
        rows[-1][error] += .001
    assert invoke(inputs, capsys, raw=raw, stale=error == "db_digest",
                  bad_archive=error == "history_digest", extra=extra)["status"] == "blocked"


@pytest.mark.parametrize("issue", ["calendar_gap", "price_jump", "turnover", "invalid_bar", "corporate_action"])
def test_keep_only_contiguous_suffix(inputs, capsys, issue, monkeypatch):
    from datetime import date
    from types import SimpleNamespace

    rows = inputs[2]["rows"]
    if issue == "calendar_gap":
        rows.pop(9)
    elif issue == "price_jump":
        for field in ("open", "high", "low", "close", "amount"):
            rows[9][field] *= 2
    elif issue == "turnover":
        rows[9]["volume"] *= 100
    elif issue == "invalid_bar":
        rows[9]["low"] *= 3
    else:
        event = SimpleNamespace(ex_date=date.fromisoformat(rows[10]["date"]))
        monkeypatch.setattr(audit, "official_corporate_actions", lambda code: (event,))
    a = invoke(inputs, capsys)
    assert a["archives"][CODE]["cut"] == issue
    assert a["accepted"] == 20


def test_no_earlier_rows_is_evidence_not_new_history(inputs, capsys):
    del inputs[2]["rows"][:30]
    a = invoke(inputs, capsys)
    assert a["accepted"] == 0 and a["archives"][CODE]["cut"] == "no_prior"
    assert a["rows"][CODE]["before"] == a["rows"][CODE]["after"]


@pytest.mark.parametrize(("old", "new", "state"), [
    (None, .5, "gained"), (0., None, "lost"), (None, None, "missing"), (.4, .6, "retained"),
])
def test_classify_without_filling_in_missing_probabilities(old, new, state):
    assert audit.classify(old, new) == state


@pytest.mark.parametrize("case", ["stale_background", "horizon", "bar", "snapshot_header"])
def test_reject_wrong_or_incomplete_input(inputs, capsys, case):
    db, _, doc, _ = inputs
    if case == "stale_background":
        with closing(sqlite3.connect(db)) as con:
            con.execute("DELETE FROM daily_bars WHERE instrument_id=2")
            con.commit()
    elif case == "horizon":
        doc["requested"][1] = "2099-01-01"
    elif case == "bar":
        doc["rows"][0]["volume"] = float("inf")
    else:
        db.write_bytes(b"not a database")
    assert invoke(inputs, capsys)["status"] == "blocked"


def test_empty_suffix_cannot_repair_last_invalid_record(inputs, capsys):
    inputs[2]["rows"][29]["volume"] = 0
    a = invoke(inputs, capsys)
    assert a["archives"][CODE]["cut"] == "invalid_bar"
    assert a["archives"][CODE]["excluded"] == 30 and a["accepted"] == 0


def test_reject_context_changed_during_comparison(inputs, capsys, monkeypatch):
    db, _, _, _ = inputs
    original = audit.compare_frames
    changes = []

    def simulated_rotation(*args, **kwargs):
        if not changes:
            changes.append(True)
            with closing(sqlite3.connect(db)) as new_data:
                new_data.execute("UPDATE daily_bars SET volume=volume+1 WHERE rowid=1")
                new_data.commit()
        return original(*args, **kwargs)

    monkeypatch.setattr(audit, "compare_frames", simulated_rotation)
    path, doc, last = inputs[1:]
    path.write_text(json.dumps(doc), encoding="utf-8")
    args = ["--snapshot", str(db), "--sha256", digest(db), "--as-of", last,
            "--history", CODE, str(path), digest(path)]
    rc = audit.main(args)
    assert changes and rc == 2 and json.loads(capsys.readouterr().out)["status"] == "blocked"


def test_excluded_background_and_scope_are_not_silently_counted(inputs, capsys):
    db, _, _, _ = inputs
    with closing(sqlite3.connect(db)) as con:
        con.execute("UPDATE daily_bars SET volume=NULL, amount=NULL WHERE instrument_id=2")
        con.commit()
    result = invoke(inputs, capsys)
    assert result["enabled"] == 2 and result["frames"] == {"before": 1, "after": 1}
    assert result["summary"] == {"retained": 0, "missing": 1, "gained": 0, "lost": 0}


def test_reject_unqualified_approved_instrument(inputs, capsys):
    with closing(sqlite3.connect(inputs[0])) as con:
        con.execute("UPDATE daily_bars SET volume=NULL, amount=NULL WHERE instrument_id=1")
        con.commit()
    assert invoke(inputs, capsys)["status"] == "blocked"
