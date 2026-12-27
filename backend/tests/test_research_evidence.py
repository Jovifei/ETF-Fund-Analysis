"""Stage-independent regression tests for the research evidence shown to readers."""
from datetime import UTC, datetime, timedelta
import json
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pandas as pd
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models import NewsItem
from app.services import factor_analysis_service as factors
from app.services.signal_service import SignalService
from app.utils.indicator_state import classify_kdj

SHANGHAI = ZoneInfo("Asia/Shanghai")


@pytest.mark.parametrize("benchmark", [None, "510500.SH"])
def test_nonempty_factor_report_uses_configured_benchmark(tmp_path, monkeypatch, benchmark):
    strategy = {
        "signal": {} if benchmark is None else {"regime_benchmark": benchmark},
        "factor_analysis": {"factors": ["test_factor"]},
    }
    service = factors.FactorAnalysisService(
        SimpleNamespace(timezone=SHANGHAI, reports_dir=tmp_path, load_strategy=lambda: strategy)
    )
    panel = pd.DataFrame([
        dict(trade_date="2025-10-10", regime="flat", theme_l1="test", ts_code=str(i),
             test_factor=i, **{f"forward_return_{h}": i / 100 for h in (1, 3, 7, 20, 60)})
        for i in range(6)
    ])
    monkeypatch.setattr(service, "_panel", lambda db: panel)
    events, artifacts = [], []
    monkeypatch.setattr(factors, "emit_event", lambda db, name, data: events.append(name))
    result = service.run(SimpleNamespace(add=artifacts.append, flush=lambda: None))
    report = json.loads((tmp_path / result["filename"]).read_text("utf-8"))
    assert report["methodology"]["benchmark_exposure"].endswith(benchmark or "510300.SH")
    assert report["qualification"] == "UNKNOWN"
    assert report["metrics"][-1]["rank_ic_mean"] == pytest.approx(1.0)
    assert events == ["factors.analysis.completed"]
    assert len(artifacts) == 1


@pytest.mark.parametrize("as_utc", [True, False])
def test_news_evidence_never_looks_past_the_decision(as_utc):
    local = datetime(2025, 10, 10, 15, tzinfo=SHANGHAI)
    now = local.astimezone(UTC) if as_utc else local
    engine = create_engine("sqlite://")
    NewsItem.__table__.create(engine)
    service = SignalService(Settings(_env_file=None))
    instrument = SimpleNamespace(theme_l1="科技", theme_l2=None)
    with Session(engine) as db:
        for name, publish, fetch, theme in [
            ("future", 1, 0, "科技"),
            ("late", -10, 1, "科技"),
            ("too_old", -72 * 3600 - 1, -100, "科技"),
            ("blank", -30, 0, ""),
            ("now", 0, 0, "科技"),
            ("lower", -72 * 3600, -10, "科技"),
        ]:
            db.add(NewsItem(
                source="test", source_id=name, title=name, quality_hash=name,
                published_at=local + timedelta(seconds=publish),
                fetched_at=local.astimezone(UTC) + timedelta(seconds=fetch),
                affected_themes_json=[theme], impact_score=1,
            ))
        db.flush()
        score, evidence = service._news_theme_score(db, instrument, now)
        assert evidence == ["now", "lower"]
        assert score == pytest.approx(71.88)
    engine.dispose()


@pytest.mark.parametrize(("j", "kind"), [(94, "high"), (6, "low")])
def test_kdj_position_alone_does_not_predict_direction(j, kind):
    result = classify_kdj(
        {"kdj_j": j, "kdj_k": 54, "kdj_d": 53}, None,
        {"j_overbought": 100, "j_high": 90, "j_low": 10},
    )
    assert result["kind"] == kind
    assert "动能偏" not in result["note"]
    assert "概率" not in result["note"]
