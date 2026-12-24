from pathlib import Path
from fastapi.testclient import TestClient

from app.main import app


REFERENCE_COLUMNS = (
    "标的",
    "今日涨幅",
    "量能",
    "均线多空",
    "MACD",
    "KDJ",
    "九转",
    "RSI",
    "板块涨跌",
    "近1周",
    "操作建议",
)


def test_reference_board_is_primary_and_research_is_task_surface() -> None:
    client = TestClient(app)

    primary = client.get("/")
    legacy = client.get("/legacy", follow_redirects=False)
    research = client.get("/research", follow_redirects=False)
    compatibility = client.get("/workbench/1430", follow_redirects=False)
    tail_mode = client.get("/decision/1430", follow_redirects=False)

    assert primary.status_code == 200
    # 命名统一：/ 页一页一名「ETF 决策 · 总览」。
    assert "ETF 决策 · 总览" in primary.text
    assert "K线企稳分析看板" not in primary.text
    assert "企稳" not in primary.text
    assert "gradeCounters" in primary.text
    assert "tickerStrip" in primary.text
    assert "referenceLegend" in primary.text
    assert "marketSummary" in primary.text
    assert "boardArea" in primary.text
    assert "horizonSelect" in primary.text
    assert "/assets/decision_board_workbuddy.js" in primary.text
    assert "workbuddy.link" not in primary.text

    # /legacy is historical compatibility only; normal navigation uses /research.
    assert legacy.status_code == 307
    assert legacy.headers["location"] == "/research"
    assert research.status_code == 200
    assert "ETF 研究中心" in research.text
    assert "决策看板（兼容）" in research.text

    # 14:30 is a secondary Decision mode. The historical workbench URL only redirects.
    assert compatibility.status_code == 307
    assert compatibility.headers["location"] == "/decision/1430"
    assert tail_mode.status_code == 200
    assert "14:30 尾盘模式" in tail_mode.text


def test_reference_board_assets_and_columns_are_same_origin() -> None:
    client = TestClient(app)
    css = client.get("/assets/decision_board_workbuddy.css")
    js = client.get("/assets/decision_board_workbuddy.js")

    assert css.status_code == 200
    assert "decision-data-row" in css.text
    assert "grade-pill" in css.text
    assert "score-mini" in css.text
    assert "Microsoft YaHei" in css.text

    assert js.status_code == 200
    for label in REFERENCE_COLUMNS:
        assert label in js.text
    # v104 explicitly removes the duplicate previous-day change column.
    assert "<th>较昨日</th>" not in js.text
    assert "sortDaily" in js.text
    assert "明日" in js.text and "3个月" in js.text
    assert "预测涨幅" in js.text and "上涨概率" in js.text and "当前未提供" in js.text
    assert "J 90~100" in js.text
    assert "J>100" in js.text
    assert "量比" in js.text
    assert "conf " in js.text
    assert "WorkBuddyDecisionBoard" in js.text


def test_reference_legend_matches_company_thresholds() -> None:
    root = Path(__file__).parents[1] / "app" / "static"
    html = (root / "decision_board_workbuddy.html").read_text(encoding="utf-8")
    assert "放量≥1.15" in html
    assert "0.9&lt;平量&lt;1.15" in html
    assert "缩量≤0.9" in html
    assert "RSI≥70" in html and "RSI≤30" in html
    assert "J≥100" in html and "J≤20" in html
    assert "90≤J&lt;100" in html
    assert "20&lt;J&lt;90" in html
    assert "conf≥60" in html


def test_legend_boundaries_match_the_active_classifiers() -> None:
    import json

    from app.core.config import PROJECT_ROOT
    from app.utils.indicator_state import classify_kdj, classify_rsi, classify_volume

    cfg = json.loads((PROJECT_ROOT / "config/strategy.json").read_text(encoding="utf-8"))["signal_grade"]
    for ratio, expected in [(0.9, "缩量"), (0.901, "平量"), (1.149, "平量"), (1.15, "放量")]:
        assert classify_volume(ratio, cfg["volume_expand"], cfg["volume_contract"])["label"] == expected
    for j, expected in [(20, "低位"), (20.1, "健康"), (89.9, "健康"), (90, "偏高"), (99.9, "偏高"), (100, "超买")]:
        assert classify_kdj({"kdj_k": 55, "kdj_d": 50, "kdj_j": j}, None, cfg)["label"] == expected
    for rsi, expected in [(30, "超卖"), (30.1, "偏弱"), (69.9, "正常偏强"), (70, "超买")]:
        assert classify_rsi(rsi, cfg)["label"].startswith(expected)


def test_reference_board_keeps_multi_user_session_auth():
    root = Path(__file__).parents[1] / "app" / "static"
    html = (root / "decision_board_workbuddy.html").read_text(encoding="utf-8")
    js = (root / "decision_board_workbuddy.js").read_text(encoding="utf-8")
    assert "identifierInput" in html and "passwordInput" in html and "logoutButton" in html
    assert "PRIVATE_ACCESS_TOKEN" not in html and "tokenInput" not in html
    assert "/api/auth/login" in js and "/api/auth/me" in js and "/api/auth/logout" in js
    assert "credentials:'same-origin'" in js and "X-CSRF-Token" in js
    assert "fundDecisionToken" not in js and "localStorage" not in js
