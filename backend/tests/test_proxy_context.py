from dataclasses import replace
from datetime import datetime, timedelta
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import httpx
import pytest

from app.core.config import Settings
from app.market_context.contracts import MarketContextItem, MarketContextObservation
from app.providers.base import ProviderError
from app.providers.composite import CompositeProvider
from app.providers.sina import SinaProvider
from app.providers.types import QuoteRecord
from app.services.trading_calendar_service import TradingCalendarService

NOW = datetime(2026, 12, 28, 10, 12, tzinfo=ZoneInfo("Asia/Shanghai"))
PROXY = MarketContextItem(
    context_id="etf-card", label="ETF", region="China", context_kind="tradable_proxy",
    display_code="512480.SH", source_symbol="512480", is_tradable_proxy=True,
    enabled=True, display_order=1, verification_status="verified",
)
INDEX = MarketContextItem(
    context_id="index-card", label="index", region="China", context_kind="index",
    source_symbol="sh000001", enabled=True, display_order=2, verification_status="verified",
)
QUOTE = QuoteRecord(
    ts_code="512480.SH", price=1.01, pre_close=1.0, pct_change=1.0,
    quote_time=NOW - timedelta(minutes=1), source="sina:hq_sinajs:v1", is_realtime=True,
)


class IndexOnly:
    name = "index"

    def fetch_market_context(self, requests):
        assert requests == [INDEX]
        return [MarketContextObservation(
            context_id=INDEX.context_id, source_symbol=INDEX.source_symbol,
            observed_value=100, today_pct_change=0, source=self.name,
            source_timestamp=NOW, fetched_at=NOW, freshness="fresh", verification_status="verified",
        )]


@pytest.fixture
def route(monkeypatch):
    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return NOW.astimezone(tz)

    monkeypatch.setattr("app.providers.sina.datetime", Clock)
    with httpx.Client(transport=httpx.MockTransport(lambda _: pytest.fail("unexpected network"))) as client:
        sina = SinaProvider(Settings(_env_file=None, app_env="test"), client=client)
        yield CompositeProvider([IndexOnly(), sina]), sina


def test_proxy_and_index_have_independent_sources_and_times(route, monkeypatch):
    provider, sina = route
    requested = []

    def quotes(codes):
        requested.append(codes)
        return [QUOTE]

    monkeypatch.setattr(sina, "fetch_spot_quotes", quotes)
    by_id = {item.context_id: item for item in provider.fetch_market_context([PROXY, INDEX])}
    assert requested == [["512480.SH"]]
    assert by_id["index-card"].source == "index"
    p = by_id["etf-card"]
    assert p.source == QUOTE.source and p.source_symbol == "512480"
    assert p.today_pct_change == 1.0 and p.price == p.observed_value == 1.01
    assert p.fetched_at == NOW and p.source_timestamp == QUOTE.quote_time
    assert p.freshness == "fresh" and not p.is_mock and p.verification_status == "verified"
    assert [(t.provider, t.record_count) for t in provider.last_trace] == [("index", 1), ("sina", 1)]


@pytest.mark.parametrize("change", [
    {"ts_code": "512480.SZ"}, {"ts_code": "512481.SH"}, {"source": "mock"},
    {"quote_time": NOW + timedelta(seconds=1)}, {"quote_time": NOW - timedelta(days=1)},
    {"quote_time": NOW - timedelta(minutes=20, seconds=1)}, {"quote_time": NOW.replace(tzinfo=None)},
    {"quote_time": None}, {"is_realtime": False}, {"degraded_reason": "missing"},
    {"price": 0}, {"price": float("inf")}, {"pct_change": None}, {"pct_change": float("nan")},
    {"pct_change": 2.0}, {"pre_close": 0}, {"pre_close": None},
])
def test_proxy_rejects_bad_provenance_without_losing_index(route, monkeypatch, change):
    provider, sina = route
    monkeypatch.setattr(sina, "fetch_spot_quotes", lambda _: [replace(QUOTE, **change)])
    assert [p.context_id for p in provider.fetch_market_context([PROXY, INDEX])] == ["index-card"]
    assert [(t.provider, t.status) for t in provider.last_trace] == [("index", "ok"), ("sina", "failed")]


@pytest.mark.parametrize("rows", [[], [QUOTE, QUOTE], None])
def test_proxy_source_failure_is_recorded_and_never_reuses_an_old_price(route, monkeypatch, rows):
    provider, sina = route
    monkeypatch.setattr(sina, "fetch_spot_quotes", lambda _: [QUOTE])
    assert len(provider.fetch_market_context([PROXY, INDEX])) == 2

    def quotes(_):
        if rows is None:
            raise ProviderError("hidden")
        return rows

    monkeypatch.setattr(sina, "fetch_spot_quotes", quotes)
    assert [p.context_id for p in provider.fetch_market_context([PROXY, INDEX])] == ["index-card"]
    assert len(provider.last_trace) == 2 and provider.last_trace[1].status == "failed"
    assert provider.last_trace[1].record_count == 0 and "hidden" not in provider.last_trace[1].reason


@pytest.mark.parametrize("change", [
    {"display_code": "512480.HK"}, {"display_code": "512481.SH"}, {"source_symbol": "sz512480"},
    {"display_code": "512480.SZ"}, {"enabled": False}, {"verification_status": "unverified"},
])
def test_proxy_rejects_unsupported_configuration_before_query(route, monkeypatch, change):
    provider, sina = route
    monkeypatch.setattr(sina, "fetch_spot_quotes", lambda _: pytest.fail("invalid proxy queried"))
    bad = PROXY.model_copy(update=change)
    assert [p.context_id for p in provider.fetch_market_context([bad, INDEX])] == ["index-card"]


def test_proxy_rejects_unverified_calendar(route, monkeypatch):
    provider, sina = route
    monkeypatch.setattr(TradingCalendarService, "decision", lambda *_: SimpleNamespace(
        verified=False, is_trade_day=True))
    monkeypatch.setattr(sina, "fetch_spot_quotes", lambda _: [QUOTE])
    assert [p.context_id for p in provider.fetch_market_context([PROXY, INDEX])] == ["index-card"]


def test_proxy_exact_age_limit_and_batch_isolation(route, monkeypatch):
    provider, sina = route
    other = PROXY.model_copy(update={"context_id": "sz-card", "source_symbol": "159999",
                                     "display_code": "159999.SZ", "display_order": 3})
    ok = replace(QUOTE, ts_code="159999.SZ", quote_time=NOW - timedelta(minutes=20))
    monkeypatch.setattr(sina, "fetch_spot_quotes", lambda _: [ok, QUOTE, QUOTE])
    assert [p.context_id for p in provider.fetch_market_context([other, PROXY])] == ["sz-card"]
    assert len(provider.last_trace) == 1 and provider.last_trace[0].provider == "sina"


@pytest.mark.parametrize("age", [0, 19, 20])
def test_visible_proxy_requires_matching_latest_refresh_and_current_price(route, monkeypatch, age):
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session

    from app.db.base import Base
    from app.models import ProviderAudit, TaskRun
    from app.services.market_context_service import MarketContextService

    provider, sina = route
    monkeypatch.setattr(sina, "fetch_spot_quotes", lambda _: [QUOTE])
    service = MarketContextService(provider=provider, settings=sina.settings)
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        def collect(tag, status):
            result = service.refresh(db, config=[PROXY, INDEX], run_id=tag)
            db.add(TaskRun(task_name="refresh_market_context", run_id=tag, status=status,
                           result_json=result, started_at=NOW - timedelta(seconds=1), finished_at=NOW))
            db.flush()
            return result

        def view():
            return {r["context_id"]: r for r in service.latest_view(db)}

        class ReadClock(datetime):
            @classmethod
            def now(cls, tz=None):
                return (NOW + timedelta(minutes=age)).astimezone(tz)

        monkeypatch.setattr("app.services.market_context_service.datetime", ReadClock)
        first = collect("first", "succeeded")
        assert first["observed"] == 2
        if age <= 19:
            shown = view()["etf-card"]
            assert shown["source_timestamp"] == QUOTE.quote_time
            assert shown["observation"]["fetched_at"] == NOW
        assert view()["etf-card"]["price"] == (QUOTE.price if age <= 19 else None)
        assert collect("same", "succeeded")["inserted"] == 0
        assert view()["etf-card"]["price"] == (QUOTE.price if age <= 19 else None)
        monkeypatch.setattr(sina, "fetch_spot_quotes", lambda _: [])
        assert collect("missing", "partial")["missing"] == 1
        shown = view()
        assert shown["index-card"]["observed_value"] == 100
        assert shown["etf-card"]["observation"] is None and shown["etf-card"]["price"] is None
        assert shown["etf-card"]["freshness"] == "unavailable"
        assert db.query(ProviderAudit).filter_by(run_id="missing", provider="sina", status="failed").count() == 1
        monkeypatch.setattr(sina, "fetch_spot_quotes", lambda _: [replace(QUOTE, price=1.02, pct_change=2.)])
        collect("conflict", "succeeded")
        assert view()["etf-card"]["price"] is None
    engine.dispose()


def test_failed_index_does_not_suppress_proxy(route, monkeypatch):
    provider, sina = route
    monkeypatch.setattr(sina, "fetch_spot_quotes", lambda _: [QUOTE])
    monkeypatch.setattr(IndexOnly, "fetch_market_context", lambda *_: 1 / 0)
    assert [p.context_id for p in provider.fetch_market_context([INDEX, PROXY])] == ["etf-card"]
    assert provider.last_trace[0].status == "failed" and provider.last_trace[-1].status == "ok"


def test_no_timestamped_provider_cannot_defer_proxy_to_index_provider():
    provider = CompositeProvider([IndexOnly()])
    assert [p.context_id for p in provider.fetch_market_context([INDEX, PROXY])] == ["index-card"]
    assert provider.last_trace[-1].status == "unsupported"


def test_unrequested_proxy_returned_by_index_provider_is_rejected(route, monkeypatch):
    provider, sina = route
    monkeypatch.setattr(sina, "fetch_spot_quotes", lambda _: [])
    fake = IndexOnly().fetch_market_context([INDEX])[0].model_copy(
        update={"context_id": PROXY.context_id, "source_symbol": PROXY.source_symbol})
    monkeypatch.setattr(IndexOnly, "fetch_market_context", lambda *_: [fake])
    with pytest.raises(ProviderError):
        provider.fetch_market_context([PROXY, INDEX])


def test_duplicate_context_id_is_rejected_before_either_query(route, monkeypatch):
    provider, sina = route
    monkeypatch.setattr(sina, "fetch_spot_quotes", lambda _: pytest.fail("duplicate queried"))
    with pytest.raises(ProviderError):
        provider.fetch_market_context([INDEX, PROXY.model_copy(update={"context_id": INDEX.context_id})])


def test_no_off_session_fetch(route, monkeypatch):
    provider, sina = route
    monkeypatch.setitem(globals(), "NOW", NOW.replace(hour=12))
    monkeypatch.setattr(sina, "fetch_spot_quotes", lambda _: pytest.fail("outside session"))
    assert [p.context_id for p in provider.fetch_market_context([PROXY, INDEX])] == ["index-card"]


@pytest.mark.parametrize(("seconds", "status"), [
    (-1, "unverified"), (0, "recent_observation"), (1200, "recent_observation"), (1201, "stale"),
])
def test_captured_card_source_time_remains_bounded_when_read_later(seconds, status):
    from app.workspace.display_freshness import context_display

    record = {"source": QUOTE.source, "source_timestamp": (NOW - timedelta(seconds=seconds)).isoformat(),
              "fetched_at": NOW.isoformat(), "verification_status": "verified", "freshness": "fresh"}
    result = context_display(record, context_kind="tradable_proxy", now=NOW)
    assert result["status"] == status
    assert result["actionable"] is False
    assert record["freshness"] == "fresh"


def test_old_proxy_without_timestamped_source_cannot_appear_in_composite(route, monkeypatch):
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session

    from app.db.base import Base
    from app.services.market_context_service import MarketContextService

    provider, sina = route
    settings = sina.settings.model_copy(update={"market_provider": "public_composite"})
    legacy = IndexOnly().fetch_market_context([INDEX])[0].model_copy(
        update={"context_id": PROXY.context_id, "source_symbol": PROXY.source_symbol, "source": "legacy"})
    monkeypatch.setattr(provider, "fetch_market_context", lambda _: [legacy])
    service = MarketContextService(provider=provider, settings=settings)
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        service.refresh(db, config=[PROXY], run_id="old")
        assert service.latest_view(db)[0]["observation"] is None
        assert service.history(db, PROXY.context_id) is not None
    engine.dispose()
