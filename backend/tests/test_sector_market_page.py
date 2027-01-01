"""PR-E：行业板块一等页（/boards + /api/sectors/market）。

覆盖语义契约：板块行为 = SectorSnapshot 广度 + 池内 ETF 代理，非东财板块指数；
广度缺失时诚实 unavailable，不用成员 ETF 涨跌冒充板块行情。
"""
from __future__ import annotations

from datetime import date, timedelta

import pytest
from sqlalchemy import func, select

from app.models import SectorSnapshot
from app.services.board_service import BoardService


@pytest.fixture
def breadth_day(bootstrapped, db_session):
    # 仅在本用例内建立比已有快照更新的一天，结束后撤回本用例的写入。
    latest = db_session.scalar(select(func.max(SectorSnapshot.trade_date)))
    nested = db_session.begin_nested()
    try:
        yield (latest or date(2026, 12, 30)) + timedelta(days=1)
    finally:
        nested.rollback()


def _seed_breadth(db_session, trade_date: date, name: str, kind: str, up: int, down: int, pct: float) -> None:
    db_session.add(
        SectorSnapshot(
            board_type=kind,
            sector_name=name,
            trade_date=trade_date,
            up_count=up,
            down_count=down,
            flat_count=0,
            total_count=up + down,
            pct_change=pct,
            source="pr-e-test",
            quality_hash="pr-e-test-hash",
        )
    )
    db_session.flush()


def test_market_overview_ranks_by_breadth_and_merges_proxies(db_session, breadth_day):
    _seed_breadth(db_session, breadth_day, "半导体", "industry", up=210, down=40, pct=9.9)
    _seed_breadth(db_session, breadth_day, "贵金属", "industry", up=30, down=80, pct=-1.2)
    overview = BoardService().market_overview(db_session, kind="industry")
    assert overview["research_only"] is True and overview["actionable"] is False
    assert overview["scrapes_eastmoney"] is False
    assert overview["trade_date"] == breadth_day.isoformat()
    assert overview["counts"]["with_breadth"] >= 2

    names = [board["name"] for board in overview["boards"]]
    assert "半导体" in names and "贵金属" in names

    semiconductor = next(board for board in overview["boards"] if board["name"] == "半导体")
    assert semiconductor["breadth"]["up"] == 210
    assert semiconductor["breadth"]["down_ratio"] == round(40 / 250 * 100, 1)
    assert semiconductor["breadth"]["trade_date"] == breadth_day.isoformat()
    if semiconductor["members"]:
        assert semiconductor["members"][0]["grade"] in {"可加仓", "可入场", "可试探", "观望", "减仓", "数据异常"}

    # 未配置广度的板块诚实标注 None（前端显示不可用），不编造
    no_breadth = [board for board in overview["boards"] if board["breadth"] is None]
    assert all(board["sector_pct_change"] is None for board in no_breadth)

    # 本测试种下的两个板块之间按涨跌降序
    assert names.index("半导体") < names.index("贵金属")


def test_market_overview_kind_filter(db_session, breadth_day):
    _seed_breadth(db_session, breadth_day, "半导体", "industry", up=210, down=40, pct=9.9)
    overview_all = BoardService().market_overview(db_session, kind=None)
    kinds = {board["kind"] for board in overview_all["boards"]}
    assert kinds <= {"industry", "concept"}
    overview_concept = BoardService().market_overview(db_session, kind="concept")
    assert all(board["kind"] == "concept" for board in overview_concept["boards"])


def test_sectors_market_api_and_boards_page(bootstrapped):
    from fastapi.testclient import TestClient
    from app.main import app

    with TestClient(app) as client:
        response = client.get("/api/sectors/market")
        assert response.status_code == 200
        payload = response.json()
        assert payload["research_only"] is True
        assert "boards" in payload

        filtered = client.get("/api/sectors/market?kind=concept")
        assert filtered.status_code == 200
        assert all(board["kind"] == "concept" for board in filtered.json()["boards"])

        bad = client.get("/api/sectors/market?kind=invalid")
        assert bad.status_code == 422

        page = client.get("/boards")
        assert page.status_code == 200
        assert "行业板块 · 板块市场" in page.text
        assert "ETF 代理" in page.text
        script = client.get("/assets/boards.js")
        assert script.status_code == 200
        assert "/api/sectors/market" in script.text

        # 决策总览导航含板块入口
        home = client.get("/")
        assert home.status_code == 200
        assert 'href="/boards"' in home.text
