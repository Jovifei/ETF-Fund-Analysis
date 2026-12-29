"""Exercise the actual cold imports outside the pytest process and its warm caches."""
import os
import subprocess
import sys
from pathlib import Path

import pytest


@pytest.mark.parametrize("role", ["worker", "scheduler", "execute"])
def test_display_process_does_not_load_research_stack(role, tmp_path):
    root = Path(__file__).resolve().parents[2]
    env = dict(
        os.environ,
        PYTHONPATH=os.pathsep.join((str(root / "backend"), str(root))),
        WORKSPACE_RESEARCH_SOURCE="local_bundle",
        SCHEDULER_ENABLED="false",
        DATABASE_URL=f"sqlite:///{tmp_path / 'display.sqlite3'}",
        AUTO_CREATE_SCHEMA="true",
        MARKET_PROVIDER="mock",
    )
    if role == "worker":
        # Production migrates separately. A warm metadata registry created by
        # init_db() inside the worker can hide a missing foreign key mapping.
        subprocess.run(
            [sys.executable, "-B", "-c",
             "import app.workspace.models; from app.db.session import init_db; init_db()"],
            env=env, check=True, timeout=60,
        )
        env["AUTO_CREATE_SCHEMA"] = "false"
    probe = """
import sys
if sys.argv[1] == "worker":
    from app.workspace import worker
    sys.argv = ["worker", "--once"]
    assert worker.main() == 0
    from scripts.workspace_worker_health import healthy
    assert healthy()
elif sys.argv[1] == "execute":
    from app.workspace import worker
    sys.argv = ["worker", "--execute", "a" * 32]
    assert worker.main() == 1
else:
    from app import scheduler
    assert not scheduler.get_settings().scheduler_enabled
    scheduler.STOP = True
    scheduler.main()
blocked = {"app.analysis.adapters", "pandas", "numpy", "app.services.task_service", "app.services.decision_board_service", "app.workspace.jobs"}
blocked.update({"app.providers.factory", "app.services.watchlist_service", "app.services.runtime_service"})
if "app.scheduler" in sys.modules:
    blocked.update({"sqlalchemy", "app.db.session", "app.models"})
assert not blocked.intersection(sys.modules), sorted(blocked.intersection(sys.modules))
"""
    subprocess.run([sys.executable, "-B", "-c", probe, role], env=env, check=True, timeout=60)


def test_analysis_public_exports_are_available_on_demand():
    probe = """
import sys
import app.analysis as analysis
from app.analysis.contracts import AnalysisProvider

assert analysis.AnalysisProvider is AnalysisProvider
assert 'app.analysis.adapters' not in sys.modules
assert not hasattr(analysis, 'missing_analysis_attribute')
assert 'app.analysis.adapters' not in sys.modules
names = {
    'AnthropicMessagesAdapter', 'CodexOpenAIResponsesAdapter',
    'DeepSeekOpenAICompatibleAdapter', 'build_analysis_prompt',
}
assert names <= set(analysis.__all__)
assert names <= set(dir(analysis))
from app.analysis import build_analysis_prompt
from app.analysis import adapters
assert build_analysis_prompt is adapters.build_analysis_prompt
for name in names:
    assert getattr(analysis, name) is getattr(adapters, name)
    assert getattr(analysis, name) is vars(analysis)[name]
from app.analysis import *
assert all(globals()[name] is getattr(analysis, name) for name in analysis.__all__)
"""
    env = dict(os.environ, PYTHONPATH=str(Path(__file__).resolve().parents[1]))
    subprocess.run([sys.executable, "-B", "-c", probe], env=env, check=True, timeout=60)


def test_board_clock_keeps_all_slots_in_shanghai_time():
    from datetime import UTC, datetime, timedelta
    from zoneinfo import ZoneInfo

    from app.scheduler import decision_board_due_slot
    from app.services.decision_board_service import decision_board_due_slot as board_slot

    expected = {
        "0930", "1030", "1130", "1300", "1330", "1400", "1430",
        "1440", "1450", "1452", "1454", "1456", "1458", "1500",
    }
    assert board_slot is decision_board_due_slot
    local_zone = ZoneInfo("Asia/Shanghai")
    for minute in range(24 * 60):
        local = datetime(2026, 8, 31) + timedelta(minutes=minute)
        stamp = local.strftime("%H%M")
        key = "20260831-" + stamp if stamp in expected else None
        assert board_slot(local, is_trade_day=True) == key
        assert board_slot(local.replace(tzinfo=local_zone).astimezone(UTC), is_trade_day=True) == key
        assert board_slot(local, is_trade_day=False) is None
        assert board_slot(local - timedelta(days=1), is_trade_day=True) is None


def test_enabled_daily_review_still_enqueues_after_close(monkeypatch):
    from contextlib import contextmanager
    from datetime import datetime
    from types import SimpleNamespace

    from app.core.config import get_settings
    from app.workspace import jobs, worker

    class AfterClose(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2026, 8, 31, 16, tzinfo=tz)

    class FakeSession:
        def scalars(self, query):
            return SimpleNamespace(all=lambda: [SimpleNamespace(user_id=1, settings_json={"daily_review": True})])

        def get(self, model, user_id):
            return SimpleNamespace(id=user_id, status="active")

        @contextmanager
        def begin_nested(self):
            yield

    @contextmanager
    def session():
        yield FakeSession()

    calls = []
    settings = get_settings().model_copy(update={"workspace_research_source": "database", "market_provider": "composite"})
    monkeypatch.setattr(worker, "datetime", AfterClose)
    monkeypatch.setattr(worker, "get_settings", lambda: settings)
    monkeypatch.setattr(worker, "workspace_settings", lambda: SimpleNamespace(daily_review_enabled=True))
    monkeypatch.setattr(worker, "session_scope", session)
    monkeypatch.setattr(worker.TradingCalendarService, "decision", lambda self, day: SimpleNamespace(is_trade_day=True, verified=True))
    monkeypatch.setattr(jobs.DecisionBoardService, "read_latest", lambda self, db: {
        "generated_at": "2026-08-31T15:15:00+08:00", "rows": [{"ts_code": "510300.SH"}],
    })

    def enqueue(db, settings, request, user_id):
        calls.append((request.kind, request.request_key, user_id))
        return None, True

    monkeypatch.setattr(jobs, "enqueue", enqueue)
    assert worker.enqueue_daily_reviews() == 1
    assert calls == [("daily", "daily-review-20260831", 1)]
