from __future__ import annotations

from datetime import date

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.models import SectorSnapshot
from app.services.holding_service import HoldingService
from app.services.signal_grade_service import GRADE_ORDER, SignalGradeService, assign_grade, classify_row


def _base_values(**overrides) -> dict:
    values = {
        "close": 2.4,
        "ma5": 2.40,
        "ma10": 2.35,
        "ma20": 2.22,
        "ma30": 2.10,
        "macd_dif": 0.02,
        "macd_dea": 0.01,
        "macd_hist": 0.01,
        "kdj_k": 55.0,
        "kdj_d": 50.0,
        "kdj_j": 60.0,
        "rsi14": 55.0,
        "volume_ratio": 1.0,
        "return_1d": 0.01,
        "return_5d": 0.03,
        "td_buy_setup": 0,
        "td_sell_setup": 0,
    }
    values.update(overrides)
    return values


def test_grade_add_entry_probe_watch_reduce_are_mutually_exclusive():
    cfg = {
        "j_add_cap": 90,
        "j_overbought": 100,
        "j_high": 90,
        "j_low": 20,
        "volume_expand": 1.35,
        "volume_contract": 0.85,
        "stall_return": 0.002,
        "macd_approach_hist": 0.0008,
    }
    add = classify_row(_base_values(volume_ratio=1.5, kdj_j=70), pct_change=0.02, cfg=cfg)
    entry = classify_row(_base_values(volume_ratio=1.0, kdj_j=50, macd_hist=0.01), pct_change=0.005, cfg=cfg)
    probe = classify_row(
        _base_values(
            volume_ratio=1.0,
            kdj_j=40,
            kdj_k=45,
            kdj_d=40,
            ma5=2.10,
            ma10=2.20,
            ma20=2.15,
            ma30=2.12,
            macd_hist=-0.02,
            macd_dif=-0.02,
            macd_dea=-0.01,
        ),
        pct_change=-0.01,
        previous={"macd_hist": -0.01, "macd_dif": -0.01, "macd_dea": -0.005, "kdj_k": 44, "kdj_d": 39},
        cfg=cfg,
    )
    watch = classify_row(_base_values(kdj_j=96, kdj_k=80, kdj_d=70, volume_ratio=1.5), pct_change=0.0, previous={"kdj_k": 70, "kdj_d": 72}, cfg=cfg)
    reduce = classify_row(
        _base_values(kdj_k=40, kdj_d=55, kdj_j=30, macd_hist=-0.01, macd_dif=-0.02, macd_dea=-0.01),
        pct_change=-0.02,
        previous={"kdj_k": 56, "kdj_d": 54, "macd_hist": 0.01, "macd_dif": 0.02, "macd_dea": 0.01},
        cfg=cfg,
    )
    grades = [add["grade"], entry["grade"], probe["grade"], watch["grade"], reduce["grade"]]
    assert grades == ["可加仓", "可入场", "可试探", "观望", "减仓"]
    assert len(set(grades)) == 5


@pytest.mark.parametrize("field", ["kdj_k", "kdj_d", "kdj_j"])
@pytest.mark.parametrize("bad", [None, float("nan"), float("inf")])
def test_partial_current_kdj_cannot_give_direction(field, bad):
    values = _base_values(volume_ratio=1.6, **{field: bad})
    row = classify_row(values, pct_change=0.02, previous=_base_values())
    assert row["kdj"]["kind"] == "unknown"
    assert row["grade"] == "数据异常"
    assert row["grade_reason"] == "核心指标缺失，停止分级"


def test_missing_core_indicators_are_anomaly_not_a_grade_bucket():
    row = classify_row({"close": 1.0}, pct_change=None, cfg={})
    assert row["grade"] == "数据异常"
    assert row["grade"] not in GRADE_ORDER
    assert row["grade_reason"] == "核心指标缺失，停止分级"


@pytest.mark.parametrize(
    ("overrides", "expected"),
    [
        ({"kdj_k": 40, "kdj_d": 55}, "KDJ死叉"),
        ({"macd_dif": -0.02, "macd_dea": -0.01, "macd_hist": -0.01}, "MACD死叉"),
        (
            {"kdj_k": 40, "kdj_d": 55, "macd_dif": 0.0105, "macd_dea": 0.01, "macd_hist": 0.0005},
            "KDJ死叉 · MACD正柱缩短，未确认死叉，仅提醒",
        ),
        (
            {"kdj_k": 40, "kdj_d": 55, "macd_dif": -0.02, "macd_dea": -0.01, "macd_hist": -0.01},
            "KDJ死叉 · MACD死叉",
        ),
    ],
)
def test_reduce_reason_lists_only_triggered_conditions(overrides, expected):
    previous = _base_values(kdj_k=56, kdj_d=54)
    row = classify_row(_base_values(**overrides), pct_change=0.02, previous=previous)
    assert row["grade"] == "减仓"
    assert row["grade_reason"] == expected


@pytest.mark.parametrize("previous", [None, {"kdj_k": 56}, {"kdj_d": 54}], ids=["no-previous", "missing-d", "missing-k"])
def test_kdj_without_both_previous_values_preserves_grade_but_does_not_claim_a_cross(previous):
    row = classify_row(_base_values(kdj_k=40, kdj_d=55), pct_change=0.02, previous=previous)
    assert row["grade"] == "减仓"
    assert row["kdj"]["kind"] == "death" and row["kdj"]["death"] is True
    assert row["kdj"]["label"] == "下穿待确认"
    assert row["kdj"]["note"] == "当前 K 低于 D，缺上一期值，无法确认下穿"
    assert row["grade_reason"] == row["kdj"]["note"]


@pytest.mark.parametrize(
    ("prior", "current", "kind", "label"),
    [
        (0.03, 0.02, "approach_death", "正柱缩短"),
        (0.0003, 0.0005, "approach_death", "正柱接近零"),
        (-0.03, -0.02, "approach_gold", "负柱缩短"),
        (-0.0003, -0.0005, "approach_gold", "负柱接近零"),
    ],
)
def test_macd_near_zero_and_shrinking_do_not_predict_a_cross(prior, current, kind, label):
    previous = _base_values(macd_dif=prior, macd_dea=0, macd_hist=prior)
    row = classify_row(_base_values(macd_dif=current, macd_dea=0, macd_hist=current),
                       pct_change=0.02, previous=previous)
    assert row["macd"]["kind"] == kind
    assert row["macd"]["label"] == label
    if current > 0:
        assert row["grade"] == "观望"
        assert row["grade_reason"] == "MACD" + label + "，未确认死叉，仅提醒"
    else:
        assert row["grade"] == "可入场"


@pytest.mark.parametrize("previous_k", [54, 56], ids=["equal", "above"])
def test_kdj_reasons_confirm_the_cross_with_both_previous_values(previous_k):
    row = classify_row(_base_values(kdj_k=40, kdj_d=55), pct_change=0.02,
                       previous={"kdj_k": previous_k, "kdj_d": 54})
    assert row["kdj"]["death"] is True
    assert row["kdj"]["label"] == "死叉"
    assert row["grade"] == "减仓" and row["grade_reason"] == "KDJ死叉"


def test_kdj_already_below_d_does_not_claim_a_new_cross():
    row = classify_row(_base_values(kdj_k=40, kdj_d=55), pct_change=0.02,
                       previous={"kdj_k": 40, "kdj_d": 54})
    assert row["kdj"]["death"] is False and row["kdj"]["kind"] == "healthy"
    assert row["kdj"]["label"] == "K低于D"
    assert "K<D" in row["kdj"]["note"]
    assert row["grade"] == "可入场"
    assert "死叉" not in row["grade_reason"]


def test_kdj_missing_previous_value_keeps_confirmed_macd_reason():
    row = classify_row(_base_values(kdj_k=40, kdj_d=55, macd_dif=-0.02, macd_dea=-0.01, macd_hist=-0.01),
                       pct_change=0.02, previous=_base_values(kdj_d=None))
    assert row["grade"] == "减仓"
    assert row["grade_reason"] == "当前 K 低于 D，缺上一期值，无法确认下穿 · MACD死叉"


def test_watch_reason_distinguishes_stall_and_configured_cap():
    stall = classify_row(_base_values(volume_ratio=1.5), pct_change=0)
    cap = classify_row(_base_values(kdj_j=85), pct_change=0.02, cfg={"j_add_cap": 80})
    assert stall["grade"] == cap["grade"] == "观望"
    assert stall["grade_reason"] == "放量滞涨"
    assert cap["grade_reason"] == "J 达到分级上限 80"


def test_add_reason_preserves_template_with_actual_configured_cap():
    row = classify_row(_base_values(volume_ratio=1.5), pct_change=0.02, cfg={"j_add_cap": 80})
    assert row["grade"] == "可加仓"
    assert row["grade_reason"] == "J < 80 · 上涨放量 · MA多头排列"


def test_grade_view_does_not_write_holdings(db_session):
    before = HoldingService().list(db_session)
    payload = TestClient(app).get("/api/signals/grade").json()
    after = HoldingService().list(db_session)
    assert payload["writes_holdings"] is False
    assert payload["research_only"] is True
    assert payload["version"] == "signal-grade-v0.3.9-macd-warning-watch"
    assert before == after
    assert all(not row["actionable"] for row in payload["rows"])
    assert set(payload["groups"]) == set(GRADE_ORDER)
    assert "数据异常" not in payload["groups"]


def test_assign_grade_reduce_beats_add_when_death_cross():
    grade = assign_grade(
        pct_change=0.03,
        volume={"kind": "expand"},
        ma={"kind": "bull"},
        macd={"kind": "death"},
        kdj={"j": 40, "kind": "death", "death": True},
        cfg={"j_add_cap": 90, "stall_return": 0.002},
    )
    assert grade == "减仓"


# --------------------------------------------------------------------------
# 板块口径：与「K线企稳分析看板」共用真实板块数据（行业 / 概念 / 全市场宽度）
# --------------------------------------------------------------------------

class _StubInstrument:
    """仅暴露 _sector_for 需要的主题属性。"""

    def __init__(self, theme_l1=None, theme_l2=None):
        self.theme_l1 = theme_l1
        self.theme_l2 = theme_l2


def _clear_sectors(db_session):
    db_session.query(SectorSnapshot).delete()
    db_session.flush()


def _add_sector(db_session, name, board_type, up, down, flat=0, total=None):
    db_session.add(
        SectorSnapshot(
            sector_name=name,
            trade_date=date(2026, 9, 1),
            up_count=up,
            down_count=down,
            flat_count=flat,
            total_count=total if total is not None else up + down + flat,
            pct_change=0.5,
            source="ut-signal-grade",
            board_type=board_type,
            quality_hash=f"u-{name}-{board_type}",
        )
    )
    db_session.flush()


def test_signal_grade_sector_uses_industry_board(db_session):
    """行业 ETF 应命中 board_type='industry' 的真实行业板块涨跌家数。"""
    _clear_sectors(db_session)
    _add_sector(db_session, "半导体", "industry", up=21, down=165)

    service = SignalGradeService()
    sector = service._sector_for(db_session, _StubInstrument(theme_l1="科技", theme_l2="半导体"))

    assert sector["board_type"] == "industry"
    assert sector["sector_name"] == "半导体"
    assert sector["up"] == 21
    assert sector["down"] == 165
    assert "半导体 21涨 165跌" in sector["label"]


def test_signal_grade_sector_falls_back_to_concept_board(db_session):
    """无行业板块命中时，应回退到 board_type='concept' 的概念板块。"""
    _clear_sectors(db_session)
    # 只落概念板块（半导体 → 芯片），不落行业板块
    _add_sector(db_session, "芯片", "concept", up=320, down=80)

    service = SignalGradeService()
    sector = service._sector_for(db_session, _StubInstrument(theme_l1="科技", theme_l2="半导体"))

    assert sector["board_type"] == "concept"
    assert sector["sector_name"] == "芯片"
    assert sector["up"] == 320
    assert sector["down"] == 80


def test_signal_grade_sector_uses_market_breadth_for_broad_theme(db_session):
    """宽基/指数主题 ETF 应取全市场涨跌家数（board_type='market'）。"""
    _clear_sectors(db_session)
    _add_sector(db_session, "全市场", "market", up=3094, down=1995, flat=125, total=5214)

    service = SignalGradeService()
    sector = service._sector_for(db_session, _StubInstrument(theme_l1="宽基", theme_l2="大盘核心"))

    assert sector["board_type"] == "market"
    assert sector["up"] == 3094
    assert sector["down"] == 1995
    assert "全市场 3094涨 1995跌" in sector["label"]


def test_signal_grade_sector_note_is_accurate_when_no_board(db_session):
    """无板块数据时 up/down 为 None，且 note 不得误导为"无全市场涨跌家数"。"""
    _clear_sectors(db_session)

    service = SignalGradeService()
    sector = service._sector_for(db_session, _StubInstrument(theme_l1="不存在的主题"))

    assert sector["up"] is None
    assert sector["down"] is None
    assert sector["board_type"] is None
    assert sector["note"] == "无对应行业/概念板块数据"


def test_reference_volume_thresholds_match_company_board():
    service = SignalGradeService()
    assert float(service.config["volume_expand"]) == 1.15
    assert float(service.config["volume_contract"]) == 0.9


@pytest.mark.parametrize("j,ratio,pct", [(44, 1.7, 0.03), (98, 0.9, -0.01), (112, 2.0, 0)])
def test_macd_warning_never_buys_or_reduces_by_itself(j, ratio, pct):
    previous = _base_values()
    current = _base_values(macd_hist=0.004, macd_dif=0.014, macd_dea=0.01, volume_ratio=ratio, kdj_j=j)
    row = classify_row(current, pct_change=pct, previous=previous, require_confirmed_prior=True)
    assert row["macd"]["kind"] == "approach_death"
    assert row["grade"] == "观望" and "仅提醒" in row["grade_reason"]
    assert classify_row(current, pct_change=pct, previous=None, require_confirmed_prior=True)["grade"] == "数据异常"
    assert classify_row({**current, "ma10": None, "ma20": None}, pct_change=pct, previous=previous)["grade"] == "数据异常"


def test_warning_followed_by_confirmation_changes_only_after_cross():
    first = _base_values()
    second = _base_values(macd_hist=0.006, macd_dif=0.016)
    third = _base_values(macd_hist=0.004, macd_dif=0.014)
    last = _base_values(macd_hist=-0.001, macd_dif=0.009)
    rows = [classify_row(b, pct_change=0.01, previous=a, require_confirmed_prior=True)
            for a, b in [(first, second), (second, third), (third, last)]]
    assert [r["grade"] for r in rows] == ["观望", "观望", "减仓"]
    assert rows[-1]["grade_reason"] == "MACD死叉"
