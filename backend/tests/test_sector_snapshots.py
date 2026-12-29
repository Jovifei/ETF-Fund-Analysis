from __future__ import annotations

from datetime import date

import pytest

from app.core.config import Settings
from app.models import ProviderAudit, SectorSnapshot
from app.providers.akshare import AKShareProvider
from app.providers.base import ProviderError
from app.providers.composite import CompositeProvider
from app.providers.types import SectorRecord
from app.services.kline_stabilization_service import KlineStabilizationService
from app.services.market_service import MarketService
from app.services.task_service import TaskService


class _FakeSectorProvider:
    """带 fetch_sector_snapshots 的假 provider，模拟成功路径。"""

    name = "fake"

    def fetch_sector_snapshots(self) -> list[SectorRecord]:
        return [
            SectorRecord(
                sector_name="AI应用",
                trade_date=date(2026, 8, 31),
                up_count=390,
                down_count=142,
                flat_count=8,
                total_count=540,
                pct_change=2.02,
            ),
            SectorRecord(
                sector_name="有色金属",
                trade_date=date(2026, 8, 31),
                up_count=20,
                down_count=180,
                flat_count=5,
                total_count=205,
                pct_change=-1.60,
            ),
        ]


class _FakeAllBoardsProvider:
    """同时支持 行业 / 概念 / 全市场 三类板块快照的假 provider。"""

    name = "fake-all"

    def fetch_sector_snapshots(self, trade_date=None) -> list[SectorRecord]:
        return [
            SectorRecord(
                sector_name="AI应用",
                trade_date=date(2026, 8, 31),
                up_count=390,
                down_count=142,
                flat_count=8,
                total_count=540,
                pct_change=2.02,
                board_type="industry",
            )
        ]

    def fetch_concept_snapshots(self, trade_date=None) -> list[SectorRecord]:
        return [
            SectorRecord(
                sector_name="芯片",
                trade_date=date(2026, 8, 31),
                up_count=300,
                down_count=80,
                flat_count=5,
                total_count=385,
                pct_change=3.0,
                board_type="concept",
            )
        ]

    def fetch_market_breadth(self, trade_date=None) -> SectorRecord | None:
        return SectorRecord(
            sector_name="全市场",
            trade_date=date(2026, 8, 31),
            up_count=3000,
            down_count=2000,
            flat_count=100,
            total_count=5100,
            pct_change=0.5,
            board_type="market",
        )


@pytest.mark.parametrize("workers", [1, 3])
def test_sector_collection_tracks_each_request_in_order(db_session, workers):
    from threading import Barrier, get_ident

    gate = Barrier(workers, timeout=5)
    closed = []
    thread_ids = set()

    class Boards(_FakeAllBoardsProvider):
        def fetch_sector_snapshots(self, trade_date=None):
            thread_ids.add(get_ident())
            gate.wait()
            return super().fetch_sector_snapshots(trade_date)

        def fetch_concept_snapshots(self, trade_date=None):
            thread_ids.add(get_ident())
            gate.wait()
            return super().fetch_concept_snapshots(trade_date)

        def fetch_market_breadth(self, trade_date=None):
            thread_ids.add(get_ident())
            gate.wait()
            return super().fetch_market_breadth(trade_date)

        def close(self):
            closed.append(self)

    settings = Settings(_env_file=None, market_provider="public_composite", LOCAL_BARS_FETCH_WORKERS=workers)
    root = Boards()
    service = MarketService(CompositeProvider([root]), settings,
                            provider_factory=lambda: CompositeProvider([Boards()]))
    run_id = f"sector-ordered-{workers}"
    result = service.refresh_sector_snapshots(db_session, run_id=run_id)
    assert result["status"] == "succeeded" and result["inserted"] == 3
    assert len(thread_ids) == workers
    assert len(set(closed)) == len(closed) == (3 if workers > 1 else 0)
    assert root not in closed
    db_session.flush()
    audits = db_session.query(ProviderAudit).filter_by(run_id=run_id).order_by(ProviderAudit.id).all()
    assert [row.operation for row in audits] == [
        "fetch_sector_snapshots", "fetch_concept_snapshots", "fetch_market_breadth",
    ]
    assert all(row.status == "ok" and row.record_count == 1 and row.latency_ms >= 0 for row in audits)
    assert len({row.quality_hash for row in audits}) == 3
    assert [trace.operation for trace in service.provider.last_trace] == [a.operation for a in audits]


@pytest.mark.parametrize("audit", [False, True])
def test_sector_collection_retains_fallback_and_empty_breadth(db_session, audit):
    class Missing(_FakeAllBoardsProvider):
        name = "missing"

        def fetch_concept_snapshots(self, trade_date=None):
            raise ProviderError("private upstream detail")

        def fetch_market_breadth(self, trade_date=None):
            return None

    service = MarketService(CompositeProvider([Missing(), _FakeAllBoardsProvider()]),
                            persist_provider_audits=audit)
    run_id = f"sector-partial-{audit}"
    result = service.refresh_sector_snapshots(db_session, run_id=run_id)
    assert result["status"] == "partial" and result["inserted"] == 2
    assert result["boards"]["market"]["error"] == "empty_response"
    db_session.flush()
    observed = db_session.query(ProviderAudit).filter_by(run_id=run_id).order_by(ProviderAudit.id).all()
    expected = [
        ("fetch_sector_snapshots", "missing", "ok", 1, None),
        ("fetch_concept_snapshots", "missing", "failed", 0, "ProviderError"),
        ("fetch_concept_snapshots", "fake-all", "fallback_used", 1, None),
        ("fetch_market_breadth", "missing", "empty", 0, "empty_response"),
    ]
    assert [(v.operation, v.provider, v.status, v.record_count, v.reason) for v in observed] == (
        expected if audit else []
    )


def test_sector_collection_does_not_borrow_traces_if_worker_init_fails(db_session, caplog):
    def unavailable():
        raise RuntimeError("private worker detail")

    provider = CompositeProvider([_FakeAllBoardsProvider()])
    provider.fetch_sector_snapshots()
    settings = Settings(_env_file=None, market_provider="public_composite", LOCAL_BARS_FETCH_WORKERS=2)
    service = MarketService(provider, settings, provider_factory=unavailable)
    result = service.refresh_sector_snapshots(db_session, run_id="sector-unavailable")
    assert result["status"] == "partial" and result["inserted"] == 0
    assert "private worker detail" not in caplog.text
    db_session.flush()
    audits = db_session.query(ProviderAudit).filter_by(run_id="sector-unavailable").all()
    assert len(audits) == 3 and len({row.operation for row in audits}) == 3
    assert all(row.status == "failed" and row.reason == "provider_init_failed" for row in audits)


@pytest.mark.parametrize("empty_all", [False, True])
def test_sector_collection_reports_text_errors_without_qualifying_empty_boards(db_session, empty_all):
    from app.models import TaskRun
    from app.services.execution_policy import TaskExecutionPolicy
    from app.services.task_outcome import normalize_outcome
    from app.workspace.local_compute import optional_result_available

    class Incomplete(_FakeAllBoardsProvider):
        def fetch_sector_snapshots(self, trade_date=None):
            return [] if empty_all else super().fetch_sector_snapshots(trade_date)

        def fetch_concept_snapshots(self, trade_date=None):
            return [] if empty_all else super().fetch_concept_snapshots(trade_date)

        def fetch_market_breadth(self, trade_date=None):
            return None

    settings = Settings(_env_file=None, app_env="test", market_provider="public_composite")
    tasks = TaskService(settings, provider=CompositeProvider([Incomplete()]),
                        execution_policy=TaskExecutionPolicy(resolve_runtime_provider=False))
    run_id = f"sector-coverage-{empty_all}"
    result = tasks.run(db_session, "refresh_sector_snapshots", run_id=run_id)
    saved = db_session.query(TaskRun).filter_by(run_id=run_id).one()
    assert saved.status == result["status"] == ("failed" if empty_all else "partial")
    assert result["inserted"] == (0 if empty_all else 2)
    assert result["boards"]["market"]["error"] == "empty_response"
    assert result["error"] and result.get("reason") != "invalid_result_counter"
    assert result["coverage_complete"] is False
    assert not optional_result_available({**result, "task_name": "refresh_sector_snapshots"})
    assert normalize_outcome(result)["status"] == result["status"]
    partial = {"status": "partial", "boards": result["boards"], "error": "market:empty_response"}
    assert normalize_outcome({**partial, "inserted": 1, "error": "market:mismatch"})["status"] == "failed"
    malformed = normalize_outcome({**partial, "inserted": "2"})
    assert malformed["status"] == "failed" and malformed["reason"] == "invalid_result_counter"


def test_sector_collection_keeps_traces_after_storage_failure(db_session, monkeypatch):
    from app.services.task_service import _provider_failure_audits

    class Broken(_FakeAllBoardsProvider):
        def fetch_concept_snapshots(self, trade_date=None):
            raise ProviderError("private response body")

    def fail_storage(*args, **kwargs):
        raise RuntimeError("storage_failure")

    provider = CompositeProvider([Broken()])
    service = MarketService(provider, Settings(_env_file=None, market_provider="public_composite"),
                            provider_factory=lambda: CompositeProvider([Broken()]))
    monkeypatch.setattr(db_session, "scalar", fail_storage)
    with pytest.raises(RuntimeError, match="storage_failure"):
        service.refresh_sector_snapshots(db_session)
    recovery = _provider_failure_audits(provider)
    assert [(a["operation"], a["status"], a["reason"]) for a in recovery] == [
        ("fetch_sector_snapshots", "ok", None),
        ("fetch_concept_snapshots", "failed", "ProviderError"),
        ("fetch_market_breadth", "ok", None),
    ]


def test_market_service_refresh_sector_snapshots_inserts(bootstrapped, db_session):
    service = MarketService(_FakeSectorProvider(), persist_provider_audits=False)
    result = service.refresh_sector_snapshots(db_session)
    assert result["inserted"] == 2
    # 行业板块成功落库；概念/全市场因该 fake provider 不支持而优雅降级（不抛异常）
    assert result["boards"]["industry"]["error"] is None
    assert result["boards"]["industry"]["inserted"] == 2
    assert result["boards"]["concept"]["error"] == "ProviderError"
    assert result["boards"]["market"]["error"] == "ProviderError"
    # 验证 fake provider 的板块已落库（按名称过滤，避免与其他来源数据串扰）
    ai = db_session.query(SectorSnapshot).filter(SectorSnapshot.sector_name == "AI应用").first()
    assert ai is not None
    assert ai.up_count == 390
    assert ai.down_count == 142
    assert ai.total_count == 540
    ys = db_session.query(SectorSnapshot).filter(SectorSnapshot.sector_name == "有色金属").first()
    assert ys is not None
    assert ys.up_count == 20


def test_market_service_refresh_sector_snapshots_idempotent(bootstrapped, db_session):
    service = MarketService(_FakeSectorProvider(), persist_provider_audits=False)
    first = service.refresh_sector_snapshots(db_session)
    assert first["inserted"] == 2
    second = service.refresh_sector_snapshots(db_session)
    # upsert 语义：再次刷新不新增行（fake 的 2026-08-31 AI应用 仍只有一条）
    assert second["inserted"] == 2
    count = (
        db_session.query(SectorSnapshot)
        .filter(SectorSnapshot.sector_name == "AI应用", SectorSnapshot.trade_date == date(2026, 8, 31))
        .count()
    )
    assert count == 1


def test_market_service_refresh_sector_snapshots_degrades_when_unsupported(bootstrapped, db_session):
    """provider 不支持板块快照时降级：inserted=0 + error，不抛异常，且不写入任何行。"""
    before = db_session.query(SectorSnapshot).count()

    class _NoSectorProvider:
        name = "mock-no-sector"

    service = MarketService(_NoSectorProvider(), persist_provider_audits=False)
    result = service.refresh_sector_snapshots(db_session)
    assert result["inserted"] == 0
    # 三类板块均降级，总 error 非 None 且首类为 ProviderError
    assert result["error"] is not None
    assert result["error"].startswith("industry:")
    assert result["boards"]["industry"]["error"] == "ProviderError"
    assert result["boards"]["concept"]["error"] == "ProviderError"
    assert result["boards"]["market"]["error"] == "ProviderError"
    after = db_session.query(SectorSnapshot).count()
    assert after == before  # 降级不写入任何新行


def test_kline_service_reads_sector_snapshot(bootstrapped, db_session):
    """落库后 kline 服务应能读出板块涨跌家数。"""
    service = MarketService(_FakeSectorProvider(), persist_provider_audits=False)
    service.refresh_sector_snapshots(db_session)

    kline = KlineStabilizationService()
    summary = kline.summary(db_session)
    # 任一行的 sector 结构必须合法（可能 null 或带值）
    for row in summary["rows"]:
        assert set(row["sector"]) >= {"up", "down", "ratio"}


def test_market_service_refresh_all_three_boards(bootstrapped, db_session):
    """provider 同时支持 行业/概念/全市场 时，三类快照都应落库。"""
    service = MarketService(_FakeAllBoardsProvider(), persist_provider_audits=False)
    result = service.refresh_sector_snapshots(db_session)
    assert result["inserted"] == 3
    assert result["error"] is None
    assert result["boards"]["industry"]["inserted"] == 1
    assert result["boards"]["concept"]["inserted"] == 1
    assert result["boards"]["market"]["inserted"] == 1
    # 验证 board_type 已正确落库（行业 / 概念 / 市场 各一条）
    boards = {
        s.board_type
        for s in db_session.query(SectorSnapshot)
        .filter(SectorSnapshot.trade_date == date(2026, 8, 31))
        .all()
    }
    assert boards == {"industry", "concept", "market"}


def test_sector_refresh_deduplicates_exact_full_keys_and_reports_count(bootstrapped, db_session):
    from dataclasses import replace
    row = SectorRecord(
        sector_name="重复行业", trade_date=date(2026, 8, 31), up_count=10,
        down_count=2, flat_count=1, total_count=13, pct_change=1.0,
        source="akshare", board_type="industry",
    )

    class _DuplicateProvider(_FakeAllBoardsProvider):
        def fetch_sector_snapshots(self, trade_date=None):
            return [row, replace(row)]

    result = MarketService(_DuplicateProvider(), persist_provider_audits=False).refresh_sector_snapshots(db_session)
    assert result["status"] == "succeeded"
    assert result["duplicate_records"] == 1 and result["conflict_keys"] == 0
    assert result["boards"]["industry"]["inserted"] == 1
    assert result["boards"]["industry"]["duplicate_records"] == 1
    assert db_session.query(SectorSnapshot).filter_by(sector_name="重复行业").count() == 1


def test_sector_refresh_conflicting_full_keys_keep_cache_and_mark_partial(bootstrapped, db_session):
    key_date = date(2026, 8, 31)
    existing = SectorSnapshot(
        sector_name="冲突行业", trade_date=key_date, up_count=99, down_count=1,
        flat_count=0, total_count=100, pct_change=9.9, source="akshare",
        board_type="industry", quality_hash="existing-cache",
    )
    db_session.add(existing); db_session.flush()
    conflict_a = SectorRecord("冲突行业", key_date, 10, 2, 0, 12, 1.0, "akshare", "industry")
    conflict_b = SectorRecord("冲突行业", key_date, 11, 1, 0, 12, 1.1, "akshare", "industry")
    valid = SectorRecord("保留行业", key_date, 8, 2, 0, 10, 0.8, "akshare", "industry")

    class _ConflictingProvider(_FakeAllBoardsProvider):
        def fetch_sector_snapshots(self, trade_date=None):
            return [conflict_a, conflict_b, valid]

    result = MarketService(_ConflictingProvider(), persist_provider_audits=False).refresh_sector_snapshots(db_session)
    saved = db_session.query(SectorSnapshot).filter_by(sector_name="冲突行业").one()
    assert result["status"] == "partial"
    assert result["conflict_keys"] == 1 and result["duplicate_records"] == 0
    assert result["boards"]["industry"]["error"] == "conflicting_duplicate_keys"
    assert result["boards"]["industry"]["conflict_keys"] == 1
    assert saved.up_count == 99 and saved.down_count == 1
    assert saved.quality_hash == "existing-cache" and saved.pct_change == 9.9
    assert db_session.query(SectorSnapshot).filter_by(sector_name="保留行业").one().up_count == 8


def test_sector_state_filters_by_board_type(bootstrapped, db_session):
    """_sector_state 必须按 board_type 精准隔离：行业命中不污染概念。"""
    from app.models import SectorSnapshot as SS

    db_session.add_all(
        [
            SS(sector_name="电池", trade_date=date(2026, 9, 1), up_count=30, down_count=10,
               flat_count=0, total_count=40, pct_change=1.5, source="ut-boardfilter", board_type="industry",
               quality_hash="u-ind"),
            SS(sector_name="芯片", trade_date=date(2026, 9, 1), up_count=300, down_count=80,
               flat_count=5, total_count=385, pct_change=3.0, source="ut-boardfilter", board_type="concept",
               quality_hash="u-con"),
        ]
    )
    db_session.flush()

    industry = KlineStabilizationService._sector_state(
        db_session, _StubInstrument(theme_l1="新能源车"), {"新能源车": "电池"}, board_type="industry"
    )
    assert industry["sector_name"] == "电池"
    assert industry["board_type"] == "industry"

    concept = KlineStabilizationService._sector_state(
        db_session, _StubInstrument(theme_l2="半导体"), {"半导体": "芯片"}, board_type="concept"
    )
    assert concept["sector_name"] == "芯片"
    assert concept["board_type"] == "concept"

    # 反向：用行业别名查 concept 类型必须落空（不串类别）
    miss = KlineStabilizationService._sector_state(
        db_session, _StubInstrument(theme_l1="新能源车"), {"新能源车": "电池"}, board_type="concept"
    )
    assert miss["up"] is None


def test_market_breadth_reads_single_row(bootstrapped, db_session):
    """_market_breadth 只取 board_type='market' 的唯一全市场行。"""
    from app.models import SectorSnapshot as SS

    # 清除 bootstrap（mock）可能写入的全市场行，避免污染断言
    db_session.query(SS).filter(SS.board_type == "market").delete()
    db_session.add(
        SS(sector_name="全市场", trade_date=date(2026, 9, 1), up_count=3000, down_count=2000,
           flat_count=100, total_count=5100, pct_change=0.5, source="ut-breadth", board_type="market",
           quality_hash="u-mkt")
    )
    db_session.flush()

    breadth = KlineStabilizationService._market_breadth(db_session)
    assert breadth is not None
    assert breadth["sector_name"] == "全市场"
    assert breadth["up"] == 3000
    assert breadth["down"] == 2000
    assert breadth["flat"] == 100
    assert breadth["total"] == 5100
    # 跌比 = 2000/5100 ≈ 39.2%
    assert round(breadth["ratio"], 1) == 39.2


def test_market_breadth_prefers_real_source_over_mock(bootstrapped, db_session):
    """健壮性核心：即使 mock 行更新（trade_date/fetched_at 更晚），真实源也必须优先。

    模拟真实风险场景——mock provider 在演示模式手动刷出一条「全市场」假数据，
    其时间戳晚于之前落库的真实 AKShare 宽度。_market_breadth 必须用 case 排序把
    真实源(source != 'mock-sector')顶到最前，避免假数据遮蔽真实研究结论。
    """
    from app.models import SectorSnapshot as SS
    from datetime import datetime

    db_session.query(SS).filter(SS.board_type == "market").delete()

    # 真实源：较早落库（akshare）
    db_session.add(
        SS(sector_name="全市场", trade_date=date(2026, 9, 1), up_count=3094, down_count=1995,
           flat_count=125, total_count=5214, pct_change=0.41, source="akshare", board_type="market",
           fetched_at=datetime(2026, 9, 1, 20, 2, 14), quality_hash="u-mkt-real")
    )
    # mock 源：更晚落库（演示假数据 3387/2039/126）——必须被真实源压过
    db_session.add(
        SS(sector_name="全市场", trade_date=date(2026, 9, 2), up_count=3387, down_count=2039,
           flat_count=126, total_count=5552, pct_change=-0.20, source="mock-sector", board_type="market",
           fetched_at=datetime(2026, 9, 2, 9, 0, 0), quality_hash="u-mkt-mock")
    )
    db_session.flush()

    breadth = KlineStabilizationService._market_breadth(db_session)
    assert breadth is not None
    # 取到的必须是真实 akshare 行，而不是更晚的 mock 行
    assert breadth["source"] == "akshare"
    assert breadth["is_mock"] is False
    assert breadth["up"] == 3094
    assert breadth["down"] == 1995
    assert breadth["total"] == 5214


def test_market_breadth_falls_back_to_mock_only_when_no_real(bootstrapped, db_session):
    """无任何真实源时，才回退到 mock 行（保留演示可用性，但显式标注 is_mock）。"""
    from app.models import SectorSnapshot as SS
    from datetime import datetime

    db_session.query(SS).filter(SS.board_type == "market").delete()
    db_session.add(
        SS(sector_name="全市场", trade_date=date(2026, 9, 2), up_count=3387, down_count=2039,
           flat_count=126, total_count=5552, pct_change=-0.20, source="mock-sector", board_type="market",
           fetched_at=datetime(2026, 9, 2, 9, 0, 0), quality_hash="u-mkt-mock")
    )
    db_session.flush()

    breadth = KlineStabilizationService._market_breadth(db_session)
    assert breadth is not None
    assert breadth["source"] == "mock-sector"
    assert breadth["is_mock"] is True
    assert breadth["up"] == 3387


class _StubInstrument:
    """仅暴露 _sector_state 需要的属性，避免改动真实标的行。"""

    def __init__(self, theme_l1=None, theme_l2=None):
        self.theme_l1 = theme_l1
        self.theme_l2 = theme_l2


def test_task_service_registers_sector_snapshot_task():
    """TaskService 注册了 refresh_sector_snapshots 调度任务。"""
    assert "refresh_sector_snapshots" in TaskService().task_names


# --------------------------------------------------------------------------
# AKShare provider：东财主源 → 同花顺备用源的降级链
# --------------------------------------------------------------------------

def _frame(rows: list[dict]):
    import pandas as pd

    return pd.DataFrame(rows)


class _FakeAk:
    """假的 akshare 模块，只暴露板块接口，用于脱离真实网络测试降级链。"""

    def __init__(self, em=None, ths=None):
        self._em = em
        self._ths = ths

    def stock_board_industry_name_em(self):
        if self._em is None:
            raise ProviderError("boom-em")
        if isinstance(self._em, Exception):
            raise self._em
        return self._em

    def stock_board_industry_summary_ths(self):
        if self._ths is None:
            raise ProviderError("boom-ths")
        if isinstance(self._ths, Exception):
            raise self._ths
        return self._ths


def _provider(em=None, ths=None) -> AKShareProvider:
    return AKShareProvider(ak_client=_FakeAk(em=em, ths=ths))


def test_akshare_sector_uses_eastmoney_when_available():
    """东财可用时优先用东财（含平盘家数）。"""
    em = _frame([{"板块名称": "AI应用", "上涨家数": 390, "下跌家数": 142, "平盘家数": 8, "涨跌幅": 2.02}])
    rows = _provider(em=em).fetch_sector_snapshots(trade_date=date(2026, 8, 31))
    assert len(rows) == 1
    assert rows[0].sector_name == "AI应用"
    assert (rows[0].up_count, rows[0].down_count, rows[0].flat_count) == (390, 142, 8)
    assert rows[0].total_count == 540
    assert rows[0].pct_change == 2.02


def test_akshare_sector_falls_back_to_ths():
    """东财不可达时降级到同花顺：总家数按 涨+跌 计，平盘记 0。"""
    ths = _frame([{"板块": "半导体", "涨跌幅": -2.64, "上涨家数": 21, "下跌家数": 165}])
    rows = _provider(em=RuntimeError("ProxyError"), ths=ths).fetch_sector_snapshots(trade_date=date(2026, 8, 31))
    assert len(rows) == 1
    assert rows[0].sector_name == "半导体"
    assert (rows[0].up_count, rows[0].down_count, rows[0].flat_count) == (21, 165, 0)
    assert rows[0].total_count == 186
    assert rows[0].pct_change == -2.64


def test_akshare_sector_raises_when_all_sources_fail():
    """v1.0.1: 每个源仅保留异常类别，不透传可能含凭据的原始错误。"""
    provider = _provider(em=RuntimeError("em-down"), ths=RuntimeError("ths-down"))
    with pytest.raises(ProviderError) as excinfo:
        provider.fetch_sector_snapshots()
    message = str(excinfo.value)
    assert "em: RuntimeError" in message
    assert "ths: RuntimeError" in message
    assert "em-down" not in message and "ths-down" not in message


def _fake_code_df():
    import pandas as pd

    return pd.DataFrame(
        {"code": ["600000", "000001", "920001", "300750"], "name": ["a", "b", "c", "d"]}
    )


def _provider_no_init(fake_ak):
    """绕过 __init__ 构造 AKShareProvider 实例（单元测试用，不触发真实网络/watchlist）。"""
    from zoneinfo import ZoneInfo

    prov = AKShareProvider.__new__(AKShareProvider)
    prov.name = "akshare"
    prov.ak = fake_ak
    prov.tz = ZoneInfo("Asia/Shanghai")
    return prov


# The fixtures are deliberately small. Coverage still has to be exact.
_BREADTH_DAY = date(2026, 9, 1)


def _breadth_provider(codes):
    from unittest.mock import MagicMock

    import pandas as pd

    api = MagicMock()
    api.stock_info_a_code_name.return_value = pd.DataFrame({"code": codes})
    api.stock_zh_a_spot.side_effect = RuntimeError("primary unavailable")
    return _provider_no_init(api)


def _quote_line(symbol, change, *, day="20260901", code=None):
    parts = ["x"] * 33
    parts[2] = symbol[2:] if code is None else code
    parts[30] = day + "144530"
    parts[32] = str(change)
    return 'v_' + symbol + '="' + "~".join(parts) + '";'


def _install_breadth_transport(monkeypatch, responder):
    from datetime import datetime
    from unittest.mock import Mock

    import httpx

    class AsOf(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2026, 9, 1, 14, 50, tzinfo=tz)

    monkeypatch.setattr("app.providers.akshare.datetime", AsOf)
    fetch = Mock(side_effect=responder)
    real_client = httpx.Client
    monkeypatch.setattr(httpx, "Client", lambda **kw: real_client(transport=httpx.MockTransport(fetch), **kw))
    return fetch


def _serve_breadth(monkeypatch, provider, lines, target=_BREADTH_DAY):
    import httpx

    def respond(request):
        return httpx.Response(200, content="".join(lines).encode("gbk"))

    fetch = _install_breadth_transport(monkeypatch, respond)
    return provider.fetch_market_breadth(target), fetch


def test_dated_market_scope_maps_beijing_and_excludes_depositary_receipts(monkeypatch):
    provider = _breadth_provider(["600000", "000001", "920001", "689009"])
    lines = [_quote_line("sz000001", 0), _quote_line("bj920001", 2), _quote_line("sh600000", -1)]
    row, fetch = _serve_breadth(monkeypatch, provider, lines)
    assert row is not None
    assert fetch.call_count == 1
    request = fetch.call_args.args[0]
    assert set(str(request.url).partition("q=")[2].split(",")) == {"sh600000", "sz000001", "bj920001"}
    assert (row.up_count, row.down_count, row.flat_count, row.total_count) == (1, 1, 1, 3)
    assert row.pct_change == 0.33
    assert row.source == "akshare" and row.trade_date == _BREADTH_DAY
    assert row.breadth_contract == "cn-a-breadth-v2" and row.breadth_source == "tencent"


@pytest.mark.parametrize("bad", [
    "", _quote_line("sh600000", 1), _quote_line("sh920001", 1), _quote_line("sz000002", 1),
    _quote_line("bj920001", 1, code="920002"), _quote_line("bj920001", 1, day="20260831"),
    _quote_line("bj920001", 1, day="20260902"), _quote_line("bj920001", 1, day="invalid"),
    _quote_line("bj920001", 1).replace("144530", "155959"),
    _quote_line("bj920001", "nan"), _quote_line("bj920001", "Inf"),
    _quote_line("bj920001", "--"), 'v_bj920001="broken";',
    _quote_line("bj920001", 1) * 2,
], ids=["missing", "duplicate", "wrong_market", "unrequested", "wrong_code", "previous_day",
        "future_day", "bad_time", "later_today", "nan", "inf", "bad_percent", "broken", "repeated_payload"])
def test_tencent_does_not_publish_unverified_or_incomplete_market(monkeypatch, bad):
    provider = _breadth_provider(["600000", "000001", "920001"])
    row, _ = _serve_breadth(monkeypatch, provider, [_quote_line("sh600000", 1), _quote_line("sz000001", -1), bad])
    assert row is None


def test_complete_first_chunk_does_not_hide_failed_last_chunk(monkeypatch):
    import httpx

    codes = [f"{600000 + i}" for i in range(199)] + ["000001", "920001"]

    def first_then_timeout(request, **kwargs):
        if request_symbols:
            raise TimeoutError
        request_symbols.extend(str(request.url).partition("q=")[2].split(","))
        return httpx.Response(200, content="".join(_quote_line(sym, 1) for sym in request_symbols).encode("gbk"))

    request_symbols = []
    fetch = _install_breadth_transport(monkeypatch, first_then_timeout)
    assert _breadth_provider(codes).fetch_market_breadth(_BREADTH_DAY) is None
    assert len(request_symbols) == 200
    assert fetch.call_count == 2


@pytest.mark.parametrize("codes", [
    ["600000", "000001", "920001", "920001"],
    ["600000", "000001", "sh920001"],
    ["600000", "000001", "920001", "bad,sz000002"],
    ["600000", "000001"], [],
])
def test_invalid_or_truncated_directory_not_sent_to_quote_endpoint(monkeypatch, codes):
    record, fetch = _serve_breadth(monkeypatch, _breadth_provider(codes), [_quote_line("sh600000", 1)])
    assert record is None
    fetch.assert_not_called()


def test_sina_and_tencent_share_stock_scope(monkeypatch):
    import pandas as pd

    provider = _breadth_provider(["600000", "000001", "920001", "689009"])
    provider.ak.stock_zh_a_spot.side_effect = None
    provider.ak.stock_zh_a_spot.return_value = pd.DataFrame({
        "代码": ["sh600000", "sz000001", "bj920001"], "涨跌幅": [0, 1, -2],
    })
    provider.ak.stock_zh_a_spot.return_value["时间戳"] = "2026-09-01 14:45:30"
    record, fetch = _serve_breadth(monkeypatch, provider, [])
    assert record is not None and record.total_count == 3 and record.pct_change == -0.33
    assert (record.up_count, record.down_count, record.flat_count) == (1, 1, 1)
    assert record.breadth_contract == "cn-a-breadth-v2" and record.breadth_source == "sina"
    fetch.assert_called_once()
    provider.ak.stock_zh_a_spot.assert_called_once()


@pytest.mark.parametrize(("symbol", "change"), [
    ("sh600000", 4), ("bj920004", 3), ("bj920001", float("nan")), ("bj920001", float("inf")),
])
def test_incomplete_dated_fallback_cannot_replace_failed_batch(monkeypatch, symbol, change):
    import pandas as pd

    provider = _breadth_provider(["600000", "000001", "920001"])
    provider.ak.stock_zh_a_spot.side_effect = None
    provider.ak.stock_zh_a_spot.return_value = pd.DataFrame({
        "代码": ["sh600000", "sz000001", symbol], "涨跌幅": [-9, -9, change],
    })
    provider.ak.stock_zh_a_spot.return_value["时间戳"] = "2026-09-01 14:43:31"
    record, fetch = _serve_breadth(monkeypatch, provider, [_quote_line("sh600000", 3)])
    assert record is None
    fetch.assert_called_once()
    provider.ak.stock_info_a_code_name.assert_called_once()


@pytest.mark.parametrize("stamp", ["14:39:00", "2026-08-31 15:00:00", "2026-09-01 24:00:00", None])
def test_sina_needs_a_verifiable_day_for_every_row(monkeypatch, stamp):
    import pandas as pd

    provider = _breadth_provider(["600000", "000001", "920001"])
    provider.ak.stock_zh_a_spot.side_effect = None
    provider.ak.stock_zh_a_spot.return_value = pd.DataFrame({
        "代码": ["sh600000", "sz000001", "bj920001"],
        "涨跌幅": [1, 2, -1],
        "时间戳": ["2026-09-01 14:39:00", "2026-09-01 14:39:00", stamp],
    })
    record, _ = _serve_breadth(monkeypatch, provider, [])
    assert record is None


@pytest.mark.parametrize("value", ["1_2.3", "123 ", "0x20", "−0.1"])
def test_non_decimal_percent_is_not_counted_as_an_equity(monkeypatch, value):
    prov = _breadth_provider(["600000", "000001", "920001"])
    lines = [_quote_line("sh600000", 1), _quote_line("sz000001", -1), _quote_line("bj920001", value)]
    record, _ = _serve_breadth(monkeypatch, prov, lines)
    assert record is None


def test_fallback_uses_no_rows_from_a_previously_completed_batch(monkeypatch):
    import httpx
    import pandas as pd

    codes = [str(600000 + i) for i in range(199)] + ["000001", "920001"]
    prov = _breadth_provider(codes)
    prov.ak.stock_zh_a_spot.side_effect = None
    prov.ak.stock_zh_a_spot.return_value = pd.DataFrame({
        "代码": codes, "涨跌幅": -1.0, "时间戳": "2026-09-01 14:40:00",
    })

    def respond(request):
        batch = str(request.url).partition("q=")[2].split(",")
        if len(batch) < 200:
            return httpx.Response(503)
        return httpx.Response(200, content="".join(_quote_line(sym, 7) for sym in batch).encode("gbk"))

    fetch = _install_breadth_transport(monkeypatch, respond)
    result = prov.fetch_market_breadth(_BREADTH_DAY)
    assert fetch.call_count == 2 and result.breadth_source == "sina"
    assert result.up_count == 0 and result.down_count == result.total_count == 201
    assert result.pct_change == -1.0


def test_directory_failure_logged_without_upstream_text(monkeypatch, caplog):
    prov = _breadth_provider([])
    prov.ak.stock_info_a_code_name.side_effect = OSError("raw-response-marker")
    result, fetch = _serve_breadth(monkeypatch, prov, [])
    assert result is None
    fetch.assert_not_called()
    assert "raw-response-marker" not in caplog.text
    for field in ("directory", "OSError", "rows=0", "latency_ms="):
        assert field in caplog.text


def test_zero_market_average_has_a_stable_database_digest(monkeypatch):
    from dataclasses import replace

    from app.utils.hashing import stable_hash

    prov = _breadth_provider(["600000", "000001", "920001"])
    row, _ = _serve_breadth(monkeypatch, prov, [
        _quote_line("sh600000", 0), _quote_line("sz000001", -0.01), _quote_line("bj920001", 0),
    ])
    assert row.down_count == 1 and row.pct_change == 0
    # SQLite returns 0.0 for a stored negative zero.
    assert stable_hash(row.to_dict()) == stable_hash(replace(row, pct_change=0.0).to_dict())


def test_unversioned_board_serialization_unchanged():
    from dataclasses import asdict

    item = _FakeAllBoardsProvider().fetch_sector_snapshots()[0]
    original_fields = asdict(item)
    original_fields.pop("breadth_contract", None)
    original_fields.pop("breadth_source", None)
    assert item.to_dict() == original_fields


def test_market_refresh_keeps_one_row_and_reports_verified_source(bootstrapped, db_session):
    from dataclasses import replace

    class Boards(_FakeAllBoardsProvider):
        upstream = "tencent"

        def fetch_market_breadth(self, trade_date=None):
            base = super().fetch_market_breadth(trade_date)
            return replace(base, breadth_contract="cn-a-breadth-v2", breadth_source=self.upstream)

    provider = Boards()
    service = MarketService(provider, persist_provider_audits=False)
    query = db_session.query(SectorSnapshot).filter_by(
        trade_date=date(2026, 8, 31), source="akshare", board_type="market",
    )
    hashes = []
    for source in ("tencent", "sina", "sina"):
        provider.upstream = source
        result = service.refresh_sector_snapshots(db_session)
        assert result["status"] == "succeeded"
        market = result["boards"]["market"]
        assert market["total_count"] == 5100
        assert market["breadth_contract"] == "cn-a-breadth-v2"
        assert market["breadth_source"] == source
        assert "breadth_source" not in result["boards"]["industry"]
        hashes.append(query.one().quality_hash)
        assert market["quality_hash"] == hashes[-1]
    assert hashes[0] != hashes[1] == hashes[2]


def test_akshare_market_breadth_tencent_parses_quotes(monkeypatch):
    """腾讯回退：批量报价按字段 32(涨跌幅%) 统计 涨/跌/平。"""
    from unittest.mock import MagicMock

    fake_ak = MagicMock()
    fake_ak.stock_info_a_code_name.return_value = _fake_code_df()
    prov = _provider_no_init(fake_ak)
    body = "".join([
        _quote_line("sh600000", 1.71), _quote_line("sz000001", 0),
        _quote_line("bj920001", -0.50), _quote_line("sz300750", 3.20),
    ])
    rec, _ = _serve_breadth(monkeypatch, prov, [body])
    assert rec is not None
    assert rec.board_type == "market"
    assert rec.sector_name == "全市场"
    assert rec.up_count == 2  # 600000(+1.71), 300750(+3.20)
    assert rec.down_count == 1  # 920001(-0.50)
    assert rec.flat_count == 1  # 000001(0.00)
    assert rec.total_count == 4
    assert rec.pct_change is not None


def test_akshare_market_breadth_prefers_dated_endpoint_and_no_mixing(monkeypatch):
    prov = _breadth_provider(_fake_code_df()["code"].tolist())
    symbols = ["sh600000", "sz000001", "bj920001", "sz300750"]
    rec, _ = _serve_breadth(monkeypatch, prov, [_quote_line(symbol, 2.0) for symbol in symbols])
    assert rec is not None and rec.up_count == rec.total_count == 4
    assert rec.down_count == 0
    prov.ak.stock_zh_a_spot.assert_not_called()


def test_one_row_out_of_four_must_not_pass(monkeypatch):
    prov = _breadth_provider(_fake_code_df()["code"].tolist())
    rec, _ = _serve_breadth(monkeypatch, prov, [_quote_line("sh600000", 2.0)])
    assert rec is None


def test_breadth_scope_does_not_expand_fund_quote_scope():
    from app.providers.bounded_sdk import _tencent_breadth_http, _tencent_quote_http

    with pytest.raises(ProviderError, match="invalid_quote_scope"):
        _tencent_quote_http(["bj920001"])
    for illegal in (["bj920001"] * 201, ["bj600001"], ["sz300001/extra"], ["sh920001"]):
        with pytest.raises(ProviderError, match="invalid_breadth_scope"):
            _tencent_breadth_http(illegal, client=None)


def test_akshare_market_breadth_returns_none_when_both_fail():
    """sina 与腾讯都失败时应优雅降级返回 None（不抛异常）。"""
    from unittest.mock import MagicMock

    fake_ak = MagicMock()
    fake_ak.stock_zh_a_spot.side_effect = RuntimeError("sina-down")
    fake_ak.stock_info_a_code_name.side_effect = RuntimeError("code-list-down")
    prov = _provider_no_init(fake_ak)
    assert prov.fetch_market_breadth(date(2026, 9, 1)) is None


# --------------------------------------------------------------------------
# AKShare provider：概念板块东财 → 同花顺降级（无涨跌家数）
# --------------------------------------------------------------------------

def test_akshare_concept_uses_eastmoney_when_available():
    """东财概念可用时优先用东财（含涨跌家数）。"""
    from unittest.mock import MagicMock

    fake_ak = MagicMock()
    fake_ak.stock_board_concept_name_em.return_value = _frame(
        [{"板块名称": "芯片概念", "上涨家数": 300, "下跌家数": 80, "平盘家数": 5, "涨跌幅": 3.0}]
    )
    prov = _provider_no_init(fake_ak)
    rows = prov.fetch_concept_snapshots(trade_date=date(2026, 8, 31))
    assert len(rows) == 1
    assert rows[0].sector_name == "芯片概念"
    assert rows[0].board_type == "concept"
    assert (rows[0].up_count, rows[0].down_count) == (300, 80)


def test_akshare_concept_falls_back_to_sina_with_pct_change():
    """东财概念被断时降级新浪概念：含公司家数 + 板块涨跌幅，无涨跌家数。"""
    from unittest.mock import MagicMock

    fake_ak = MagicMock()
    fake_ak.stock_board_concept_name_em.side_effect = RuntimeError("em-down")
    fake_ak.stock_sector_spot.return_value = _frame(
        [{"板块": "华为汽车", "公司家数": 97, "涨跌幅": -0.529}]
    )
    prov = _provider_no_init(fake_ak)
    rows = prov.fetch_concept_snapshots(trade_date=date(2026, 8, 31))
    assert len(rows) == 1
    assert rows[0].sector_name == "华为汽车"
    assert rows[0].board_type == "concept"
    assert rows[0].total_count == 97
    assert rows[0].pct_change == -0.529
    assert (rows[0].up_count, rows[0].down_count) == (0, 0)


def test_akshare_concept_falls_back_to_ths_without_breadth():
    """东财与新浪概念都失败时降级同花顺：有成分股数量但无涨跌家数/涨跌幅。"""
    from unittest.mock import MagicMock

    fake_ak = MagicMock()
    fake_ak.stock_board_concept_name_em.side_effect = RuntimeError("em-down")
    fake_ak.stock_sector_spot.side_effect = RuntimeError("sina-down")
    fake_ak.stock_board_concept_summary_ths.return_value = _frame(
        [{"概念名称": "MLCC概念", "成分股数量": 37, "驱动事件": "x", "龙头股": "y"}]
    )
    prov = _provider_no_init(fake_ak)
    rows = prov.fetch_concept_snapshots(trade_date=date(2026, 8, 31))
    assert len(rows) == 1
    assert rows[0].sector_name == "MLCC概念"
    assert rows[0].board_type == "concept"
    assert rows[0].total_count == 37
    assert (rows[0].up_count, rows[0].down_count) == (0, 0)


def test_akshare_concept_returns_empty_when_all_fail():
    """概念三源都失败时返回空列表（优雅降级，不抛异常）。"""
    from unittest.mock import MagicMock

    fake_ak = MagicMock()
    fake_ak.stock_board_concept_name_em.side_effect = RuntimeError("em-down")
    fake_ak.stock_sector_spot.side_effect = RuntimeError("sina-down")
    fake_ak.stock_board_concept_summary_ths.side_effect = RuntimeError("ths-down")
    prov = _provider_no_init(fake_ak)
    assert prov.fetch_concept_snapshots(trade_date=date(2026, 8, 31)) == []


# --------------------------------------------------------------------------
# AKShare provider：K线东财 → 新浪降级
# --------------------------------------------------------------------------

def test_akshare_daily_bars_falls_back_to_sina():
    """东财 fund_etf_hist_em 被断时降级新浪 fund_etf_hist_sina。"""
    from unittest.mock import MagicMock

    fake_ak = MagicMock()
    fake_ak.fund_etf_hist_em.side_effect = RuntimeError("em-down")
    fake_ak.fund_etf_hist_sina.return_value = _frame(
        [
            {"date": "2025-01-02", "open": 3.90, "high": 3.95, "low": 3.88, "close": 3.91, "volume": 1000, "amount": 2000},
            {"date": "2025-01-03", "open": 3.91, "high": 3.96, "low": 3.89, "close": 3.92, "volume": 1100, "amount": 2200},
        ]
    )
    prov = _provider_no_init(fake_ak)
    prov._watchlist = [{"symbol": "510300", "kind": "ETF"}]
    rows = prov.fetch_daily_bars("510300.SH", date(2025, 1, 1), date(2025, 1, 31))
    assert len(rows) == 2
    assert rows[0].trade_date == date(2025, 1, 2)
    assert rows[0].close == 3.91
    # 新浪源无涨跌幅字段，pct_change 记 None，但 pre_close 由前一日 close 回填
    assert rows[1].pre_close == 3.91


# --------------------------------------------------------------------------
# AKShare provider：大盘指数 market_context 拉取
# --------------------------------------------------------------------------

def test_akshare_fetch_market_context_index():
    """index 卡片应返回真实点位观测，且跳过非 index 卡片。"""
    from unittest.mock import MagicMock

    from app.market_context.contracts import ContextKind, MarketContextItem

    fake_ak = MagicMock()
    fake_ak.stock_zh_index_daily.return_value = _frame(
        [
            {"date": "2026-09-01", "close": 3941.39},
            {"date": "2026-08-29", "close": 3900.0},
        ]
    )
    fake_ak.index_us_stock_sina.return_value = _frame(
        [
            {"date": "2026-08-29", "close": 7600.0},
            {"date": "2026-09-01", "close": 7631.47},
        ]
    )
    prov = _provider_no_init(fake_ak)

    index_item = MarketContextItem(
        context_id="cn-shanghai-composite",
        label="上证指数",
        region="China",
        context_kind=ContextKind.INDEX,
        source_symbol="sh000001",
        enabled=True,
        display_order=1,
        verification_status="verified",
    )
    us_item = MarketContextItem(
        context_id="us-sp500",
        label="S&P 500",
        region="United States",
        context_kind=ContextKind.INDEX,
        source_symbol=".INX",
        enabled=True,
        display_order=2,
        verification_status="verified",
    )
    non_index = MarketContextItem(
        context_id="china-sector-breadth",
        label="板块广度",
        region="China",
        context_kind=ContextKind.SECTOR_BREADTH,
        source_symbol=None,
        enabled=False,
        display_order=3,
        verification_status="unverified",
    )

    obs = prov.fetch_market_context([index_item, us_item, non_index])
    assert len(obs) == 2  # 跳过 sector_breadth
    by_id = {o.context_id: o for o in obs}
    assert by_id["cn-shanghai-composite"].observed_value == 3941.39
    # 新浪日线无涨跌幅字段，用最后两根 close 推算：3941.39/3900 - 1 ≈ 1.06%
    assert round(by_id["cn-shanghai-composite"].today_pct_change, 2) == 1.06
    assert by_id["us-sp500"].observed_value == 7631.47
    assert by_id["us-sp500"].is_mock is False


def test_akshare_fetch_market_context_tradable_proxy():
    """v1.0.1: 没有源时间的 ETF 公开现价不得冒充 verified/fresh 上下文。"""
    from unittest.mock import MagicMock
    from datetime import datetime as dt
    from zoneinfo import ZoneInfo

    from app.market_context.contracts import ContextKind, MarketContextItem

    fake_ak = MagicMock()
    fake_ak.fund_etf_spot_em.return_value = _frame(
        [{"代码": "512480", "最新价": 1.01, "涨跌幅": -1.94, "昨收": 1.03}]
    )
    prov = _provider_no_init(fake_ak)

    proxy_item = MarketContextItem(
        context_id="china-semiconductor-etf",
        label="中国半导体可交易 ETF 代理",
        region="China",
        context_kind=ContextKind.TRADABLE_PROXY,
        source_symbol="512480",
        display_code="512480.SH",
        is_tradable_proxy=True,
        enabled=True,
        display_order=8,
        verification_status="verified",
    )

    obs = prov.fetch_market_context([proxy_item])
    assert obs == []  # source timestamp is absent; fetching now does not verify it


