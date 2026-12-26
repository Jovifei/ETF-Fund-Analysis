from datetime import date

from app.services.trading_calendar_service import TradingCalendarService


def test_xshg_calendar_verifies_session_and_holiday():
    service = TradingCalendarService()
    session = service.decision(date(2024, 1, 2))
    holiday = service.decision(date(2024, 1, 1))
    assert session.verified is True
    assert session.is_trade_day is True
    assert session.actionable is True
    assert holiday.verified is True
    assert holiday.is_trade_day is False
    assert holiday.actionable is False
    assert session.source == "exchange_calendars:XSHG"


def test_sse_2027_notice_closures_and_year_boundary():
    from datetime import timedelta

    from app.services.trading_calendar_service import _xshg_calendar

    service = TradingCalendarService()
    sessions = _xshg_calendar().sessions_in_range("2026-12-26", "2027-01-04")
    assert [day.date() for day in sessions] == [
        date(2026, 12, 28), date(2026, 12, 29), date(2026, 12, 30),
        date(2026, 12, 31), date(2027, 1, 4),
    ]
    closed = ((1, 1, 3), (2, 5, 13), (4, 3, 5), (5, 1, 5), (6, 9, 9), (9, 15, 15), (10, 1, 7))
    day = date(2027, 1, 1)
    while day.year == 2027:
        expected = day.weekday() < 5 and not any(
            day.month == month and start <= day.day <= end for month, start, end in closed
        )
        value = service.decision(day)
        assert value.verified and value.is_trade_day == expected, day
        assert value.actionable == expected
        day += timedelta(days=1)
    # Never extrapolate beyond the actual end of the installed calendar.
    outside = _xshg_calendar().last_session.date() + timedelta(days=4)
    assert not service.decision(outside).verified
    assert not service.decision(outside).actionable
