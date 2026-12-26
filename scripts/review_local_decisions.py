#!/usr/bin/env python3
"""Read-only, post-close cross-check. No market, broker, upload or mail calls."""
from __future__ import annotations

import argparse
from contextlib import closing
from datetime import date
import hashlib
import json
from pathlib import Path
import sqlite3
import sys
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "backend"), str(ROOT)]

from app.providers.corporate_action_contract import canonical_research_history
from app.providers.data_contract import assess_history, finite
from app.providers.hithink import historical_coverage
from app.research.structure_decision import apply_structure_decision
from app.research.structure_shadow import compute_structure_shadow
from app.research.structure_v1 import structure_v1_from_history
from app.services.signal_grade_service import classify_row
from app.services.trading_calendar_service import _xshg_calendar
from app.utils.indicator_history import same_comparison_basis
from app.utils.indicators_v05 import calculate_indicators
from app.workspace.bundle_identity import current_identity
from app.workspace.display_scope import ApprovedScopeError, assert_approved_display_universe
from app.workspace.shadow_bundle import canonical
from scripts.inspect_accepted_factors import inspect, read_json
from scripts.run_local_notifications import owned_root, read_delivery


class IncompleteHistory(ValueError):
    """A stable, non-sensitive reason suitable for the CLI."""


def strategy():
    return json.loads((ROOT / "config/strategy.json").read_text(encoding="utf-8"))


def open_readonly(path):
    if not path.is_file() or path.resolve() != path:
        raise ValueError("local database not found or redirected")
    db = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=3)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA query_only=ON")
    db.execute("PRAGMA temp_store=MEMORY")
    db.execute("BEGIN")
    return db


def history(db, code, day):
    rows = []
    for item in db.execute(
        "SELECT b.trade_date,b.open,b.high,b.low,b.close,b.pre_close,b.volume,b.amount,"
        "b.pct_change,b.adjust,b.source FROM daily_bars b JOIN instruments i ON i.id=b.instrument_id "
        "WHERE i.ts_code=? AND b.trade_date<=? ORDER BY b.trade_date,b.id",
        (code, day.isoformat()),
    ):
        row = SimpleNamespace(**dict(item))
        row.trade_date = date.fromisoformat(row.trade_date)
        rows.append(row)
    return rows


def _series(rows, code, as_of):
    if len(rows) < 250 or rows[-1].trade_date != as_of or any(r.adjust != "none" for r in rows):
        raise IncompleteHistory("incomplete_or_ambiguous_history")
    # Never replace an absent day with the previous close. Include only an explicitly
    # dated, uninterrupted recent window. Older non-trading periods are not filled.
    try:
        sessions = _xshg_calendar().sessions_in_range(rows[-250].trade_date.isoformat(), as_of.isoformat())
    except (ValueError, TypeError, ImportError) as exc:
        raise IncompleteHistory("calendar_unavailable") from exc
    if [s.date() for s in sessions] != [r.trade_date for r in rows[-250:]]:
        raise IncompleteHistory("recent_session_mismatch")
    series = canonical_research_history(rows, code, effective_through=as_of)
    if not series.allowed or assess_history(series.rows):
        raise IncompleteHistory("history_not_verified")
    for bar in series.rows[-250:]:
        if not (bar.volume > 0 and bar.amount > 0 and
                bar.low - 0.001 <= bar.amount / bar.volume <= bar.high + 0.001):
            raise IncompleteHistory("turnover_unit_mismatch")
    return series.rows


def _inputs(series, config):
    import pandas as pd

    frame = pd.DataFrame([{k: getattr(b, k) for k in
                           ("trade_date", "open", "high", "low", "close", "volume", "amount")}
                          for b in series])
    return calculate_indicators(frame, config["indicator"]).values


def recompute(code, day, rows, config):
    """Recompute from dated history, without borrowing future splits or a published score."""
    bars = _series(rows, code, day)
    prior = _series(rows[:-1], code, rows[-2].trade_date)
    if not same_comparison_basis(code, prior[-1].trade_date, day):
        raise IncompleteHistory("comparison_price_basis_changed")
    change = bars[-1].close / bars[-2].close - 1
    rule = config["signal_grade"]
    verdict = classify_row(_inputs(bars, config), previous=_inputs(prior, config),
                           pct_change=change, cfg=rule, require_confirmed_prior=True)
    base = verdict["grade"]
    # Structure consumes a dated window. Keep every price in this view on the same basis.
    window = [dict(date=str(b.trade_date), open=b.open, high=b.high, low=b.low,
                   close=b.close, volume=b.volume) for b in bars[-160:]]
    block = structure_v1_from_history(ts_code=code, history=window)
    shadow = compute_structure_shadow(block, live_grade=base)
    if not shadow or base == "数据异常":
        raise IncompleteHistory("insufficient_grading_evidence")
    final = apply_structure_decision(base, shadow, rule["structure_decision"])["final_grade"]
    return dict(last_day=str(day), prior_day=str(prior[-1].trade_date), bar_count=len(bars),
                base=base, final=final, change=change)


def first_receipt(receipt):
    # A replay receipt timestamps lookup, not initial acceptance. Timing qualification
    # is still the responsibility of local_stability and requires the entire ledger.
    return receipt["received_at"] if receipt.get("status") == "accepted" else None


def compare(row, detail, day, rows, config):
    decision = detail.get("decision") or {}
    dates = ("indicator_as_of", "daily_as_of", "target_trade_date")
    fields = ("ts_code", "grade", "grade_base", "grade_final", "return_1d")
    if (any(detail.get(key) != str(day) for key in dates)
            or any(decision.get(key) != row.get(key) for key in fields)
            or row.get("grade") != row.get("grade_final")
            or any(item.get("actionable") is not False or item.get("research_only") is not True
                   or not finite(item.get("return_1d")) for item in (row, decision))):
        raise ValueError("inconsistent settled decision")
    result = recompute(row["ts_code"], day, rows, config)
    differences = [k for k in ("base", "final") if result[k] != row.get("grade_" + k)]
    # A source may round percentage points to two decimals. Never excuse a reversal.
    observed = float(row["return_1d"])
    if observed * result["change"] < 0 or abs(observed - result["change"]) > 0.0000500001:
        differences.append("return_1d")
    return dict(code=row["ts_code"], match=not differences, differences=differences,
                sessions=result["bar_count"], prior_day=result["prior_day"])


def review(root, day, hithink=None):
    root = owned_root(root)
    if root.resolve() != root or (root / "state").resolve() != root / "state":
        raise ValueError("redirected store")
    identity = current_identity()
    pack = read_delivery(root, str(day), "17:40", identity["code_sha"], identity["config_hash"])
    if not pack:
        raise ValueError("missing settled delivery")
    bundle, receipt = pack
    inspect(bundle, receipt, identity["code_sha"])
    m = bundle["manifest"]
    context = m.get("input_observation") or {}
    if (context.get("type") != "settled_daily_research" or context.get("source_session") != str(day)
            or m.get("research_only") is not True or m.get("actionable") is not False):
        raise ValueError("research settlement required")
    assert_approved_display_universe(m["universe"])
    cfg = strategy()
    rows = bundle["parts"]["overview"]["rows"]
    details = bundle["parts"]["details"]
    results = []
    coverage = None
    with closing(open_readonly(root / "db/research.sqlite3")) as db:
        if hithink is not None:
            document = read_json(hithink, 2 * 1024 * 1024)
            code = document["data"]["thscode"]
            if code not in m["universe"]:
                raise ValueError("unapproved comparison")
            dates = {item.trade_date for item in history(db, code, day)}
            coverage = historical_coverage(document, m["universe"], day, dates)
        for row in rows:
            code = row["ts_code"]
            results.append(compare(row, details[code], day, history(db, code, day), cfg))
    return dict(session=str(day), secondary_coverage=coverage, producer=m["code_sha"], config_hash=m["config_hash"],
                strategy_sha256=hashlib.sha256(canonical(cfg)).hexdigest(),
                grade_version=cfg["signal_grade_version"], bundle_sha256=hashlib.sha256(canonical(bundle)).hexdigest(),
                receipt_status=receipt["status"], original_receipt_at=first_receipt(receipt),
                delivery_qualified=None,
                research_only=True, actionable=False, scope="historical_recomputation_not_delivery_qualification",
                matched=sum(item["match"] for item in results), comparisons=results)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--session", type=date.fromisoformat, required=True)
    parser.add_argument("--hithink", type=Path, help="Licensed single-ETF JSON, coverage only")
    args = parser.parse_args()
    try:
        report = review(args.root, args.session, args.hithink)
    except IncompleteHistory as exc:
        print(json.dumps({"status": "unknown", "reason": str(exc), "actionable": False}))
        return 2
    except (ValueError, TypeError, KeyError, AttributeError, OSError, sqlite3.Error,
            ArithmeticError, RecursionError, ApprovedScopeError):
        print(json.dumps({"status": "unknown", "actionable": False}))
        return 2
    print(json.dumps(report, ensure_ascii=False, allow_nan=False))
    return 0 if report["matched"] == len(report["comparisons"]) else 1


if __name__ == "__main__":
    raise SystemExit(main())
