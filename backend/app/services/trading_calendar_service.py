from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from functools import lru_cache
from typing import Any

from app.core.config import Settings, get_settings


@dataclass(frozen=True, slots=True)
class TradingDayDecision:
    day: date
    is_trade_day: bool
    verified: bool
    source: str
    reason: str | None = None

    @property
    def actionable(self) -> bool:
        return self.verified and self.is_trade_day


@lru_cache(maxsize=1)
def _xshg_calendar() -> Any:
    import exchange_calendars as xcals

    calendar = xcals.get_calendar("XSHG")
    if calendar.bound_max().year != 2026:
        return calendar

    # https://www.sse.com.cn/disclosure/announcement/general/c/c_20261223_10841920.shtml
    # Extend only a complete 2026 calendar. Weekend closures already follow XSHG.
    # Prefer the package's own calendar once it ships 2027. Do not register globally.
    import pandas as pd
    from exchange_calendars.exchange_calendar_xshg import XSHGExchangeCalendar

    class XSHGThrough2027(XSHGExchangeCalendar):
        notice_2027 = "SSE:XSHG:20261223-10841920"

        @classmethod
        def precomputed_holidays(cls):
            closures = pd.DatetimeIndex([
                "2027-01-01",
                "2027-02-05", "2027-02-08", "2027-02-09", "2027-02-10", "2027-02-11", "2027-02-12",
                "2027-04-05", "2027-05-03", "2027-05-04", "2027-05-05",
                "2027-06-09", "2027-09-15",
                "2027-10-01", "2027-10-04", "2027-10-05", "2027-10-06", "2027-10-07",
            ])
            return super().precomputed_holidays().union(closures)

    return XSHGThrough2027(end="2027-12-31")


class TradingCalendarService:
    """Single calendar authority for China-market task and action gates.

    XSHG is the primary local authority. Provider/weekday fallbacks are explicitly
    unverified and may support read-only research scheduling, but never actionable
    signals. This avoids treating Chinese public holidays as ordinary weekdays.
    """

    def __init__(self, settings: Settings | None = None, provider: Any | None = None) -> None:
        self.settings = settings or get_settings()
        self.provider = provider

    def decision(self, day: date) -> TradingDayDecision:
        try:
            calendar = _xshg_calendar()
            return TradingDayDecision(
                day=day,
                is_trade_day=bool(calendar.is_session(day.isoformat())),
                verified=True,
                source=(getattr(calendar, "notice_2027", "exchange_calendars:XSHG")
                        if day.year == 2027 else "exchange_calendars:XSHG"),
            )
        except Exception as calendar_error:
            if self.provider is not None and callable(getattr(self.provider, "is_trade_day", None)):
                try:
                    provider_value = bool(self.provider.is_trade_day(day))
                    return TradingDayDecision(
                        day=day,
                        is_trade_day=provider_value,
                        verified=False,
                        source=f"provider-unverified:{getattr(self.provider, 'name', type(self.provider).__name__)}",
                        reason=f"XSHG unavailable: {type(calendar_error).__name__}",
                    )
                except Exception as provider_error:
                    reason = (
                        f"XSHG unavailable: {type(calendar_error).__name__}; "
                        f"provider unavailable: {type(provider_error).__name__}"
                    )
            else:
                reason = f"XSHG unavailable: {type(calendar_error).__name__}"
            return TradingDayDecision(
                day=day,
                is_trade_day=day.weekday() < 5,
                verified=False,
                source="weekday-fallback-unverified",
                reason=reason,
            )

    def actionable_day(self, day: date) -> bool:
        return self.decision(day).actionable

    def effective_trade_date(self, day: date) -> date:
        current = day
        for _ in range(30):
            if self.decision(current).is_trade_day:
                return current
            current -= timedelta(days=1)
        return day
