from datetime import date, timedelta, datetime, UTC
from types import SimpleNamespace
from uuid import uuid4
import pytest
from sqlalchemy import select
from app.core.config import get_settings
from app.providers.index_history import decode, tushare_index, akshare_index
from app.providers.base import ProviderError
from app.providers.types import BarRecord
from app.models import MarketContextRegistry
from app.workspace.models import WorkspacePreference
from app.workspace import index_history
from app.workspace.worker import bounded_step_summary


def test_index_decoder_rejects_close_only_or_wrong_identity():
    with pytest.raises(ProviderError):
        decode([{'date':'2026-09-01','close':3000}], 'sh000300',date(2026,1,1),date(2026,9,8),'test')
    with pytest.raises(ProviderError):
        decode([{'ts_code':'000001.SH','trade_date':'20260901','open':1,'close':1,'high':1,'low':1}],
               'sh000300',date(2026,1,1),date(2026,9,8),'test',tushare=True)


def test_tushare_index_identity_units_and_dates():
    def call(**kw):
        assert kw['ts_code']=='000985.CSI'
        return [{'ts_code':'000985.CSI','trade_date':'20260901','open':3000,'close':3001,'high':3020,'low':2990,'vol':3,'amount':5}]
    p=SimpleNamespace(pro=SimpleNamespace(index_daily=call),_records=lambda x:x)
    bar=tushare_index(p,'sh000985',date(2026,1,1),date(2026,9,8))[0]
    assert bar.volume==300 and bar.amount==5000 and bar.trade_date==date(2026,9,1)


def test_akshare_index_uses_full_ohlc_fallback_before_truncated_sina():
    calls = []

    class FakeSDK:
        def index_zh_a_hist(self, **kwargs):
            calls.append(("index_zh_a_hist", kwargs))
            return [{"日期": "20260901", "开盘": 3000, "最高": 3020, "最低": 2990, "收盘": 3001}]

        def stock_zh_index_daily_em(self, **kwargs):
            raise AssertionError("full OHLC fallback should have succeeded first")

        def stock_zh_index_daily_tx(self, **kwargs):
            raise AssertionError("truncated fallback should not be called")

        def stock_zh_index_daily(self, **kwargs):
            raise AssertionError("old Sina fallback should not be called")

    provider = SimpleNamespace(ak=FakeSDK(), _records=lambda value: value)
    bars = akshare_index(provider, "sh000985", date(2026, 1, 1), date(2026, 9, 8))
    assert len(bars) == 1 and bars[0].open == 3000 and bars[0].source == "akshare:index:zh-a-v103"
    assert calls[0][1]["symbol"] == "000985"


def test_cache_is_durable_idempotent_and_failure_preserves_history(db_session):
    db=db_session; ident='test-index-'+uuid4().hex[:8]
    registry=MarketContextRegistry(context_id=ident,label='测试指数',region='CN',context_kind='index',
        source_symbol='sh000001',is_tradable_proxy=False,enabled=True,display_order=999,
        verification_status='verified',source_priority=['test'],freshness_rule='test')
    db.add(registry);db.flush()
    class Provider:
        name='test'
        fail=False
        def fetch_index_bars(self,symbol,start,end):
            if self.fail: raise TimeoutError('must not be echoed')
            return [BarRecord(symbol,end-timedelta(days=i),3000,3010,2990,3001,source='test') for i in range(5)]
    p=Provider();settings=get_settings()
    index_history.refresh(db,settings,p,uuid4().hex)
    value=index_history.read(db,settings,ident)
    assert value['available'] and len(value['bars'])==5
    assert value['summary']['change_ratio']==0 and value['actionable'] is False
    before=value['data_hash'];p.fail=True
    result=index_history.refresh(db,settings,p,uuid4().hex)
    # All requests failed: retained cached data does not make this attempt partial.
    assert result['status']=='failed'
    assert index_history.read(db,settings,ident)['data_hash']==before
    # Read does not touch the provider, and never synthesizes OHLC from point history.
    assert value['bars'][-1]['open']==3000
    cache=db.get(WorkspacePreference,index_history.PREFIX+ident)
    cache.settings_json={**cache.settings_json,'data_hash':'a'*64};db.flush()
    assert index_history.read(db,settings,ident)['available'] is False
    db.rollback()


def test_worker_keeps_only_bounded_sanitized_index_failures():
    outcome = {
        'status': 'partial',
        'instruments': 2,
        'requested': 3,
        'failures': [
            {'context_id': 'cn-csi-all', 'reason': 'CapabilityUnavailable', 'raw': 'token=do-not-store'},
            {'context_id': 'BAD/ID', 'reason': 'ProviderError: secret=do-not-store'},
        ],
    }
    summary = bounded_step_summary(outcome)
    assert summary['failures'] == [{'context_id': 'cn-csi-all', 'reason': 'CapabilityUnavailable'}]
    assert 'raw' not in summary


def test_csi_all_uses_two_settled_sessions(monkeypatch):
    from app.market_context.contracts import FreshnessStatus, MarketContextItem
    from app.providers import bounded_sdk
    from app.providers.akshare import AKShareProvider

    calls = []

    def fetch(module, name, params, *, timeout, **kwargs):
        calls.append((module, name, params, timeout))
        if module == "akshare":
            return [{"date": "2016-06-13", "close": 100}]
        return [200, 199]

    monkeypatch.setattr(bounded_sdk, "bounded_call", fetch)
    request = MarketContextItem(context_id="cn-csi-all", label="中证全指", region="China",
                                context_kind="index", source_symbol="sh000985", display_order=4,
                                enabled=True, verification_status="verified")
    settings = get_settings().model_copy(update={"akshare_timeout_seconds": 12})
    provider = AKShareProvider(settings, ak_client=bounded_sdk.BoundedSDK("akshare", 12))
    before = datetime(2026, 12, 28, 7, 14, 59, tzinfo=UTC)
    result = provider._fetch_index_observation(request, "sh000985", before)
    assert result.observed_value == result.price == 199
    assert result.today_pct_change == -0.5
    assert result.source_timestamp.astimezone(provider.tz).date() == date(2026, 12, 25)
    assert result.freshness == FreshnessStatus.STALE and result.source == "tencent:csi-all:day-v1"
    assert calls == [("tencent_index", "csi_all", {"start": "2026-12-24", "end": "2026-12-25"}, 6)]
    after = before + timedelta(seconds=1)
    provider._fetch_index_observation(request, "sh000985", after)
    assert calls[-1][2] == {"start": "2026-12-25", "end": "2026-12-28"}
    monkeypatch.setattr("app.services.trading_calendar_service.TradingCalendarService.decision",
                        lambda self, day: SimpleNamespace(is_trade_day=True, verified=False))
    assert provider._fetch_index_observation(request, "sh000985", after) is None
    assert len(calls) == 2


def test_csi_all_raw_daily_pair():
    import httpx
    from app.providers import bounded_sdk

    def response(request):
        assert request.url.params["param"] == "sh000985,day,2026-12-24,2026-12-25,2,"
        assert request.url.scheme == "https" and request.url.host == "proxy.finance.qq.com"
        return httpx.Response(200, json={"code": 0, "data": {"sh000985": {"day": [
            ["2026-12-24", "100", "101", "103", "99", "60"],
            ["2026-12-25", "101", "102", "105", "95", "70"],
        ]}}})

    with httpx.Client(transport=httpx.MockTransport(response)) as client:
        assert bounded_sdk._csi_all_closes(client, "2026-12-24", "2026-12-25") == [101, 102]


@pytest.mark.parametrize("bad", ["code", "symbol", "adjust", "missing", "duplicate", "future", "stale",
                                 "bool", "infinite", "low", "high", "zero", "short", "large", "redirect",
                                 "ambiguous_key", "compressed"])
def test_csi_all_rejects_invalid_pair(bad):
    import httpx
    from app.providers import bounded_sdk

    rows = [["2026-12-24", 100, 101, 103, 99], ["2026-12-25", 101, 102, 105, 95]]
    item = {"day": rows}
    if bad == "adjust":
        item["qfqday"] = rows
    elif bad == "missing":
        rows.pop()
    elif bad == "duplicate":
        rows[1] = rows[0]
    elif bad == "future":
        rows[1][0] = "2026-12-28"
    elif bad == "stale":
        rows[0][0] = "2026-12-23"
    elif bad == "short":
        rows[1].pop()
    elif bad in ("bool", "infinite", "zero"):
        rows[1][2] = {"bool": True, "infinite": "inf", "zero": 0}[bad]
    elif bad == "low":
        rows[1][4] = 104
    elif bad == "high":
        rows[1][3] = 100
    payload = {"code": 1 if bad == "code" else 0,
               "data": {"sh000300" if bad == "symbol" else "sh000985": item}}

    def respond(request):
        if bad == "ambiguous_key":
            import json
            body = json.dumps(payload).replace('"code": 0', '"code": 1, "code": 0')
            return httpx.Response(200, content=body)
        if bad == "compressed":
            import gzip
            import json
            body = gzip.compress(json.dumps(payload).encode())
            return httpx.Response(200, content=body, headers={"Content-Encoding": "gzip"})
        if bad == "large":
            return httpx.Response(200, content=b" " * 70_000)
        if bad == "redirect":
            return httpx.Response(302, headers={"location": "https://example.invalid"})
        return httpx.Response(200, json=payload)

    with httpx.Client(transport=httpx.MockTransport(respond)) as client, pytest.raises(ProviderError):
        bounded_sdk._csi_all_closes(client, "2026-12-24", "2026-12-25")
