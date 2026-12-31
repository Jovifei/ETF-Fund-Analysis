#!/usr/bin/env python3
"""Compare 60-session coverage on a pinned, offline research snapshot. No import or publishing."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import sqlite3
import sys
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

from sqlalchemy import create_engine, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.models import DailyBar, Instrument
from app.providers.corporate_action_contract import official_corporate_actions
from app.providers.tencent import TencentProvider
from app.services.forecast_service import ForecastService, similarity_forecast
from app.services.trading_calendar_service import _xshg_calendar
from app.utils.feature_store import feature_columns_for_horizon
from app.workspace.display_scope import approved_display_universe

FIELDS = ("open", "high", "low", "close", "volume", "amount")


class Rejected(ValueError):
    pass


def require(condition, reason):
    if not condition:
        raise Rejected(reason)


def iso(value):
    require(isinstance(value, str) and date.fromisoformat(value).isoformat() == value, "invalid_day")
    return value


def checked_file(path, digest, *, snapshot=False):
    path = Path(path).absolute()
    require(path.resolve(strict=True) == path and path.is_file(), "not_plain_file")
    if snapshot:
        require(path.suffix in {".sqlite3", ".sqlite", ".db"}, "snapshot_type")
        for suffix in ("-wal", "-shm", "-journal"):
            companion = path.with_name(path.name + suffix)
            require(not companion.exists() and not companion.is_symlink(), "not_standalone")
    else:
        require(path.suffix == ".json" and path.stat().st_size <= 8 * 1024 * 1024, "archive_size")
    with path.open("rb") as stream:
        require(hashlib.file_digest(stream, "sha256").hexdigest() == digest, "digest_mismatch")
    return path


def unique(pairs):
    data = dict(pairs)
    require(len(data) == len(pairs), "duplicate_field")
    return data


def read_archive(path, digest, code, as_of):
    raw = checked_file(path, digest).read_bytes()
    require(hashlib.sha256(raw).hexdigest() == digest, "archive_changed")
    doc = json.loads(raw.decode("utf-8"), object_pairs_hook=unique)
    require(isinstance(doc, dict) and set(doc) == {"provider", "operation", "adjust", "code", "requested", "rows"},
            "archive_fields")
    require(doc["provider"] == "TencentProvider" and doc["operation"] == "fetch_daily_bars"
            and doc["adjust"] == "none" and doc["code"] == code, "provenance_mismatch")
    start, end = map(iso, doc["requested"])
    rows = doc["rows"]
    require(isinstance(rows, list) and rows and start <= end <= as_of, "range")
    last = ""
    for row in rows:
        require(isinstance(row, dict) and set(row) == {"date", *FIELDS}, "bar_fields")
        day = iso(row["date"])
        require(start <= day <= end and last < day, "unordered_or_out_of_range")
        require(all(type(row[k]) in (int, float) and math.isfinite(row[k]) for k in FIELDS), "invalid_number")
        last = day
    return end, rows


def bar_problem(row):
    low, high, volume = row["low"], row["high"], row["volume"]
    if min(row[k] for k in FIELDS) <= 0 or not all(low <= row[k] <= high for k in ("open", "close")):
        return "invalid_bar"
    # Tencent turnover is rounded. Check the documented share and CNY units without rescaling.
    if not low * volume - 50 <= row["amount"] <= high * volume + 50:
        return "turnover"
    return None


def verified_tail(rows, existing, sessions, events):
    require(len(existing) >= 20 and len(rows) >= len(existing), "overlap_short")
    earlier, overlap = rows[:-len(existing)], rows[-len(existing):]
    prior = None
    for r, stored in zip(overlap, existing, strict=True):
        require(stored[-2:] == ("none", TencentProvider.source)
                and tuple(r[k] for k in ("date", *FIELDS)) == stored[:-2], "overlap_mismatch")
        day = r["date"]
        require(day in sessions and (prior is None or sessions[day] == prior + 1)
                and bar_problem(r) is None, "invalid_overlap")
        prior = sessions[day]
    following = overlap[0]
    for pos in range(len(earlier) - 1, -1, -1):
        r = earlier[pos]
        day, nxt = r["date"], following["date"]
        reason = bar_problem(r)
        if not reason:
            if day not in sessions or sessions[nxt] != sessions[day] + 1:
                reason = "calendar_gap"
            elif any(day < event <= nxt for event in events):
                reason = "corporate_action"
            elif max(abs(following[k] / r["close"] - 1) for k in ("open", "close")) > .101:
                reason = "price_jump"
        if reason:
            return earlier[pos + 1:], reason
        following = r
    return earlier, None if earlier else "no_prior"


def snapshot_rows(snapshot, digest, as_of, approved):
    path = checked_file(snapshot, digest, snapshot=True)
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        db.execute("PRAGMA query_only=ON")
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA temp_store=MEMORY")
        require({"instruments", "daily_bars"} <= {r[1] for r in db.execute("PRAGMA table_list")
                                                if r[0] == "main" and r[2] == "table"}, "table_type")
        active = db.execute("SELECT ts_code,id FROM instruments WHERE enabled=1 ORDER BY id").fetchall()
        codes = dict(active)
        require(set(approved) <= codes.keys() and len(codes) == len(active) == len(set(codes.values())),
                "background_scope")
        data = {ident: [] for ident in codes.values()}
        for ident, *row in db.execute("""
                SELECT d.instrument_id, d.trade_date, d.open, d.high, d.low, d.close,
                       d.volume, d.amount, d.pre_close, d.adjust, d.source
                FROM daily_bars d JOIN instruments i ON d.instrument_id=i.id
                WHERE i.enabled=1 ORDER BY d.instrument_id, d.trade_date
        """):
            day = iso(row[0])
            require(day <= as_of and (not data[ident] or data[ident][-1][0] < day), "snapshot_chronology")
            data[ident].append(tuple(row))
    require(all(data.values()), "background_empty")
    for code in approved:
        series = data[codes[code]]
        require(series and series[-1][0] == as_of and all(r[-2] == "none" for r in series), "snapshot_basis")
    return codes, data


def compare_frames(db, cfg, approved, as_of):
    service = ForecastService(SimpleNamespace(market_provider="composite", load_strategy=lambda: cfg))
    instruments = db.scalars(select(Instrument).order_by(Instrument.id)).all()
    frames = service._frames(db, instruments)
    opts = cfg["forecast"]
    results = {}
    for instrument in instruments:
        if instrument.ts_code not in approved:
            continue
        frame = frames.get(instrument.id)
        require(frame is not None and not frame.empty and str(frame.iloc[-1]["trade_date"])[:10] == as_of,
                "unqualified_history")
        forecast = similarity_forecast(
            frame, horizon=60, feature_columns=feature_columns_for_horizon(60, frame.columns),
            neighbors=opts["neighbors"], minimum_neighbors=opts["minimum_neighbors"],
            maximum_confidence=opts["maximum_confidence_uncalibrated"],
            conformal_alpha=opts["conformal_alpha"], minimum_effective_windows=opts["minimum_effective_windows"],
        )
        effective = forecast.diagnostics.get("effective_non_overlapping_neighbor_count")
        if forecast.p_up is not None:
            require(0 <= forecast.p_up <= 1 and effective is not None
                    and effective >= opts["minimum_effective_windows"], "forecast_gate")
        results[instrument.ts_code] = dict(
            bars=len(frame), p_up=forecast.p_up, effective=effective, selected=forecast.sample_count,
            reason=forecast.diagnostics.get("reason"),
        )
    require(results.keys() == set(approved), "missing_target")
    return results, len(frames)


def classify(before, after):
    if before is None:
        return "missing" if after is None else "gained"
    return "lost" if after is None else "retained"


def compare(args):
    as_of = iso(args.as_of)
    sessions = {s.date().isoformat(): i for i, s in enumerate(_xshg_calendar().sessions)}
    require(as_of in sessions and as_of <= datetime.now(timezone(timedelta(hours=8))).date().isoformat(),
            "invalid_session")
    approved = approved_display_universe()
    codes, data = snapshot_rows(args.snapshot, args.sha256, as_of, approved)
    strategy = Path(__file__).resolve().parents[1] / "config/strategy.json"
    config = strategy.read_bytes()
    cfg = json.loads(config)
    opts = cfg["forecast"]
    require(60 in opts["horizons"] and opts["minimum_effective_windows"] > 0, "missing_strategy_gate")
    archives, additions = {}, []
    for code, path, digest in args.history:
        require(code in approved and code not in archives, "archive_scope")
        end, rows = read_archive(path, digest, code, as_of)
        ident = codes[code]
        # The overlap includes the whole requested interval from the first stored bar.
        existing = [r[:7] + r[-2:] for r in data[ident] if r[0] <= end]
        events = [event.ex_date.isoformat() for event in official_corporate_actions(code)]
        tail, cut = verified_tail(rows, existing, sessions, events)
        archives[code] = dict(sha256=digest, overlap=len(existing), accepted=len(tail),
                              excluded=len(rows) - len(existing) - len(tail), cut=cut,
                              first=tail[0]["date"] if tail else None)
        for i, row in enumerate(tail):
            additions.append((ident, row["date"], *(row[k] for k in FIELDS),
                              tail[i - 1]["close"] if i else None, "none", TencentProvider.source, digest))

    # Only the two explicitly projected tables exist in this disposable database.
    engine = create_engine("sqlite://")
    try:
        Instrument.__table__.create(engine)
        DailyBar.__table__.create(engine)
        with engine.begin() as conn:
            conn.exec_driver_sql("PRAGMA temp_store=MEMORY")
            conn.execute(Instrument.__table__.insert(), [
                dict(id=ident, ts_code=k, name=k, symbol=k.split(".")[0]) for k, ident in codes.items()
            ])
            insert = """INSERT INTO daily_bars
                (instrument_id,trade_date,open,high,low,close,volume,amount,pre_close,adjust,source,quality_hash)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?)"""
            for ident, bars in data.items():
                conn.exec_driver_sql(insert, [(ident, *r, args.sha256) for r in bars])
            with Session(conn, autoflush=False) as session:
                before, n_before = compare_frames(session, cfg, approved, as_of)
            after, n_after = before, n_before
            if additions:
                conn.exec_driver_sql(insert, additions)
                with Session(conn, autoflush=False) as session:
                    after, n_after = compare_frames(session, cfg, approved, as_of)
    finally:
        engine.dispose()
    checked_file(args.snapshot, args.sha256, snapshot=True)
    for _, path, digest in args.history:
        checked_file(path, digest)
    require(strategy.read_bytes() == config, "strategy_changed")
    require(approved == approved_display_universe(), "scope_changed")
    summary = dict(retained=0, missing=0, gained=0, lost=0)
    rows = {}
    for code in approved:
        state = classify(before[code]["p_up"], after[code]["p_up"])
        rows[code] = dict(before=before[code], after=after[code], state=state)
        summary[state] += 1
    return dict(status="research_only", calibrated=False, actionable=False, as_of=as_of, horizon=60,
                snapshot_sha256=args.sha256, strategy_sha256=hashlib.sha256(config).hexdigest(),
                forecast_version=cfg["forecast_version"], neighbors=opts["neighbors"],
                minimum_effective_windows=opts["minimum_effective_windows"], approved=len(approved),
                enabled=len(codes), archives=archives, accepted=len(additions),
                frames=dict(before=n_before, after=n_after), summary=summary, rows=rows)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", required=True)
    parser.add_argument("--sha256", required=True)
    parser.add_argument("--as-of", required=True)
    parser.add_argument("--history", nargs=3, action="append", metavar=("CODE", "FILE", "SHA256"), required=True)
    args = parser.parse_args(argv)
    try:
        output = json.dumps(compare(args), sort_keys=True, allow_nan=False)
    except Rejected as exc:
        print(json.dumps(dict(status="blocked", reason=str(exc))))
        return 2
    except (OSError, ValueError, TypeError, SQLAlchemyError, sqlite3.Error, OverflowError, RecursionError):
        print(json.dumps(dict(status="blocked", reason="invalid_input")))
        return 2
    print(output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
