"""Offline comparison of a licensed HiThink single-ETF historical response.

The official fund-market contract specifies forward-adjusted prices even for
adjust=null. Never advertise these rows as raw closes or verified volume units.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import math

from app.services.trading_calendar_service import _xshg_calendar

SHANGHAI = timezone(timedelta(hours=8))


def _day(value):
    if type(value) is not int or not 10**12 <= value < 10**13:
        raise ValueError("invalid millisecond timestamp")
    return datetime.fromtimestamp(value / 1000, SHANGHAI).date()


def historical_coverage(document: dict, codes, cutoff: date, local_dates: set[date]) -> dict:
    """Inspect coverage only. No provider registration, market writes or grading."""
    if not isinstance(document, dict) or type(document.get("code")) is not int or document["code"] != 0:
        raise ValueError("failed response")
    data = document.get("data")
    if (not isinstance(data, dict) or not isinstance(data.get("thscode"), str)
            or data["thscode"] not in codes or data.get("interval") != "1d"
            or "adjust" not in data or data["adjust"] is not None):
        raise ValueError("unexpected instrument or price basis")
    items = data.get("item")
    if not isinstance(items, list) or not 1 <= len(items) <= 1830:
        raise ValueError("empty or oversized daily response")
    calendar = _xshg_calendar()
    seen = set()
    for item in items:
        if not isinstance(item, dict):
            raise ValueError("invalid record")
        day = _day(item.get("date_ms"))
        if day in seen or day > cutoff or not calendar.is_session(day.isoformat()):
            raise ValueError("duplicate, future or non-session bar")
        numbers = [item.get(k) for k in ("open_price", "high_price", "low_price",
                                         "close_price", "volume", "turnover")]
        if any(type(x) not in (int, float) or not math.isfinite(x) or x <= 0 for x in numbers):
            raise ValueError("invalid numeric field")
        op, high, low, close, _, _ = numbers
        if not low <= min(op, close) <= max(op, close) <= high:
            raise ValueError("inconsistent OHLC")
        seen.add(day)
    if _day(data.get("timestamp")) != max(seen):
        raise ValueError("timestamp mismatch")
    return dict(source="hithink:fund/market/historical", code=data["thscode"],
                price_basis="qfq", sessions=len(seen), overlap=len(seen & local_dates),
                only_in_export=sorted(str(d) for d in seen - local_dates),
                raw_backfill_allowed=False, used_for_grading=False)
