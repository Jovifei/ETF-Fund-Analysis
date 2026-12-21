from __future__ import annotations

from datetime import date
from types import SimpleNamespace

import pandas as pd

from app.core.config import Settings
from app.providers.akshare import AKShareProvider
from app.providers.composite import CompositeProvider
from app.providers.factory import build_provider
from app.providers.types import BarRecord
from app.providers.tencent import TencentProvider
from app.providers.unit_certification import DOCUMENTED_ENDPOINT_FIELDS


def test_tencent_history_normalizes_documented_share_and_cny_units() -> None:
    calls = []

    def history(**kwargs):
        calls.append(kwargs)
        return pd.DataFrame([
            {"date": date(2026, 9, 17), "open": 1.0, "close": 1.1, "high": 1.2,
             "low": 0.9, "volume": 1000, "amount": 1100},
            {"date": date(2026, 9, 18), "open": 1.1, "close": 1.2, "high": 1.3,
             "low": 1.0, "volume": 1200, "amount": 1440},
        ])

    provider = TencentProvider(Settings(_env_file=None), ak_client=SimpleNamespace(stock_zh_a_hist_tx=history))
    rows = provider.fetch_daily_bars("510300.SH", date(2026, 9, 17), date(2026, 9, 18))

    assert [row.trade_date for row in rows] == [date(2026, 9, 17), date(2026, 9, 18)]
    assert rows[-1].volume == 1200
    assert rows[-1].amount == 1440
    assert rows[-1].raw_volume == 1200
    assert rows[-1].raw_amount == 1440
    assert rows[-1].source == "tencent:stock_zh_a_hist_tx:v101"
    assert rows[-1].source_upstream == "tencent"
    assert calls[0]["symbol"] == "sh510300"


def test_sina_preserves_raw_fields_without_promoting_unverified_amount() -> None:
    provider = AKShareProvider(
        Settings(_env_file=None),
        ak_client=SimpleNamespace(
            fund_etf_hist_em=lambda **_: [],
            fund_etf_hist_sina=lambda **_: [
                {"date": "2026-09-18", "open": 1.1, "high": 1.3, "low": 1.0,
                 "close": 1.2, "volume": 12, "amount": 1440},
            ],
        ),
    )

    rows = provider.fetch_daily_bars("510300.SH", date(2026, 9, 18), date(2026, 9, 18))

    assert rows[0].source == "akshare:sina:v101"
    assert rows[0].raw_volume == 12
    assert rows[0].raw_amount == 1440
    assert rows[0].volume is None
    assert rows[0].amount is None
    assert rows[0].source_upstream == "sina"


def test_public_composite_contains_tencent_independent_candidate() -> None:
    provider = build_provider(Settings(_env_file=None, market_provider="public_composite"))

    assert isinstance(provider, CompositeProvider)
    assert [item.name for item in provider.providers] == ["akshare", "sina", "tencent"]


def test_tencent_endpoint_contract_is_explicit() -> None:
    contract = DOCUMENTED_ENDPOINT_FIELDS["tencent:stock_zh_a_hist_tx:v101"]

    assert contract["volume_raw_unit"] == "shares"
    assert contract["amount_raw_unit"] == "cny"
    assert contract["volume_to_shares"] == 1
    assert contract["amount_to_cny"] == 1


def test_composite_prefers_complete_tencent_batch_over_sina_price_only() -> None:
    day = date(2026, 9, 18)
    sina = SimpleNamespace(
        name="akshare",
        fetch_daily_bars=lambda *_: [BarRecord(
            ts_code="510300.SH", trade_date=day, open=1.1, high=1.3, low=1.0, close=1.2,
            source="akshare:sina:v101", raw_volume=20, raw_amount=2400,
        )],
    )
    tencent = SimpleNamespace(
        name="tencent",
        fetch_daily_bars=lambda *_: [BarRecord(
            ts_code="510300.SH", trade_date=day, open=1.1, high=1.3, low=1.0, close=1.2,
            volume=2000, amount=2400, source="tencent:stock_zh_a_hist_tx:v101",
            raw_volume=2000, raw_amount=2400,
        )],
    )

    rows = CompositeProvider([sina, tencent]).fetch_daily_bars("510300.SH", day, day)

    assert rows[0].source == "tencent:stock_zh_a_hist_tx:v101"


def test_tencent_settlement_quote_preserves_source_time_and_is_not_realtime(monkeypatch):
    from datetime import datetime, time
    from zoneinfo import ZoneInfo
    import httpx
    import app.providers.tencent as module
    from app.providers.tencent import TencentProvider

    real = datetime
    class Clock(real):
        @classmethod
        def now(cls, tz=None):
            value = real(2026, 12, 2, 17, 40, tzinfo=ZoneInfo("Asia/Shanghai"))
            return value.astimezone(tz) if tz else value.replace(tzinfo=None)

    monkeypatch.setattr(module, "datetime", Clock)
    fields = [""] * 40
    fields[0], fields[2], fields[3], fields[4], fields[30] = "1", "510300", "4.151", "4.159", "20261202161455"
    body = ('v_sh510300="' + "~".join(fields) + '";').encode("gb18030")
    transport = httpx.MockTransport(lambda request: httpx.Response(200, content=body))
    client = httpx.Client(transport=transport)
    provider = TencentProvider(Settings(_env_file=None), ak_client=SimpleNamespace(), quote_client=client)
    provider._enable_settlement_quote_fallback("2026-12-02 17:40")
    result = provider.fetch_spot_quotes(["510300.SH"])
    assert len(result) == 1
    quote = result[0]
    assert quote.ts_code == "510300.SH"
    assert quote.price == 4.151
    assert quote.quote_time == real(2026, 12, 2, 16, 14, 55, tzinfo=ZoneInfo("Asia/Shanghai"))
    assert quote.is_realtime is False and quote.degraded_reason
    assert quote.source == "tencent:qt:v1"
    assert quote.volume is None and quote.amount is None


def test_tencent_quote_rejects_bad_or_wrong_session_timestamps(monkeypatch):
    from datetime import datetime
    from zoneinfo import ZoneInfo
    import httpx
    import pytest
    import app.providers.tencent as module

    real = datetime
    class Clock(real):
        @classmethod
        def now(cls, tz=None):
            value = real(2026, 12, 2, 17, 40, tzinfo=ZoneInfo("Asia/Shanghai"))
            return value.astimezone(tz) if tz else value.replace(tzinfo=None)

    monkeypatch.setattr(module, "datetime", Clock)
    for source_time in ("", "invalid", "20261201160000", "20261202145959", "20261202180000"):
        fields = [""] * 40
        fields[0], fields[2], fields[3], fields[4], fields[30] = "1", "510300", "4.151", "4.159", source_time
        body = ('v_sh510300="' + "~".join(fields) + '";').encode("gb18030")
        client = httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(200, content=body)))
        provider = TencentProvider(Settings(_env_file=None), ak_client=SimpleNamespace(), quote_client=client)
        provider._enable_settlement_quote_fallback("2026-12-02 17:40")
        assert provider.fetch_spot_quotes(["510300.SH"]) == []


def test_tencent_quote_never_spoofs_code_or_accepts_duplicate(monkeypatch):
    from datetime import datetime
    from zoneinfo import ZoneInfo
    import httpx
    import pytest
    import app.providers.tencent as module
    from app.providers.base import ProviderError

    real = datetime
    class Clock(real):
        @classmethod
        def now(cls, tz=None):
            value = real(2026, 12, 2, 17, 40, tzinfo=ZoneInfo("Asia/Shanghai"))
            return value.astimezone(tz) if tz else value.replace(tzinfo=None)

    monkeypatch.setattr(module, "datetime", Clock)
    fields = [""] * 40
    fields[0], fields[2], fields[3], fields[4], fields[30] = "1", "510300", "4.151", "4.159", "20261202161455"
    line = 'v_sh510300="' + "~".join(fields) + '";'
    client = httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(200, text=line + line)))
    provider = TencentProvider(Settings(_env_file=None), ak_client=SimpleNamespace(), quote_client=client)
    provider._enable_settlement_quote_fallback("2026-12-02 17:40")
    with pytest.raises(ProviderError):
        provider.fetch_spot_quotes(["510300.SH"])

def test_tencent_settlement_quote_batch_returns_only_requested_unique_codes(monkeypatch):
    from datetime import datetime
    from zoneinfo import ZoneInfo
    import httpx
    import app.providers.tencent as module

    real = datetime
    class Clock(real):
        @classmethod
        def now(cls, tz=None):
            value = real(2026, 12, 2, 17, 40, tzinfo=ZoneInfo("Asia/Shanghai"))
            return value.astimezone(tz) if tz else value.replace(tzinfo=None)

    monkeypatch.setattr(module, "datetime", Clock)
    codes = [f"{510000 + index:06d}.SH" for index in range(34)]
    def quote_line(code):
        fields = [""] * 40
        fields[0], fields[2], fields[3], fields[4], fields[30] = "1", code[:6], "4.15", "4.16", "20261202161455"
        return 'v_sh' + code[:6] + '="' + "~".join(fields) + '";'
    body = "".join(quote_line(code) for code in codes[:33]) + quote_line("599999.SH")
    client = httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(200, content=body.encode("gb18030"))))
    provider = TencentProvider(Settings(_env_file=None), ak_client=SimpleNamespace(), quote_client=client)
    provider._enable_settlement_quote_fallback("2026-12-02 17:40")
    result = provider.fetch_spot_quotes(codes)
    assert {item.ts_code for item in result} == set(codes[:33])
    assert len(result) == 33
    assert all(item.is_realtime is False and item.volume is None and item.amount is None for item in result)
    client.close()


def test_tencent_settlement_quote_rejects_oversized_and_redirect(monkeypatch):
    from datetime import datetime
    from zoneinfo import ZoneInfo
    import httpx
    import pytest
    import app.providers.tencent as module
    from app.providers.base import ProviderError

    real = datetime
    class Clock(real):
        @classmethod
        def now(cls, tz=None):
            value = real(2026, 12, 2, 17, 40, tzinfo=ZoneInfo("Asia/Shanghai"))
            return value.astimezone(tz) if tz else value.replace(tzinfo=None)
    monkeypatch.setattr(module, "datetime", Clock)
    for response in (httpx.Response(302, headers={"location": "https://example.invalid"}),
                     httpx.Response(200, content=b"x" * 1_000_001)):
        client = httpx.Client(transport=httpx.MockTransport(lambda request: response))
        provider = TencentProvider(Settings(_env_file=None), ak_client=SimpleNamespace(), quote_client=client)
        provider._enable_settlement_quote_fallback("2026-12-02 17:40")
        with pytest.raises(ProviderError):
            provider.fetch_spot_quotes(["510300.SH"])
        client.close()


def test_tencent_transport_rate_limit_is_classified_without_retry():
    import httpx
    import pytest
    from app.providers.base import ProviderError
    from app.providers.bounded_sdk import _tencent_quote_http
    calls = []
    def handler(request):
        calls.append(request)
        return httpx.Response(429, headers={"Retry-After": "120"})
    client = httpx.Client(transport=httpx.MockTransport(handler))
    with pytest.raises(ProviderError) as error:
        _tencent_quote_http(["sh510300"], client=client)
    assert error.value.safe_code == "RATE_LIMITED"
    assert len(calls) == 1
    client.close()


def test_tencent_stream_deadline_is_monotonic(monkeypatch):
    import httpx
    import pytest
    import app.providers.bounded_sdk as bounded
    clock = iter([0.0, 7.0])
    monkeypatch.setattr(bounded, "monotonic", lambda: next(clock))
    client = httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(200, content=b"x")))
    with pytest.raises(bounded.ProviderTimeout):
        bounded._tencent_quote_http(["sh510300"], client=client)
    client.close()
