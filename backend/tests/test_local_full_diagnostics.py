"""Full-slot observations must describe the failure after the outer rollback."""
from datetime import datetime

import pytest
from sqlalchemy import create_engine, event, func, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.base import Base
from app.models import Instrument, QuoteSnapshot
from app.workspace import local_compute


@pytest.mark.parametrize("mode,stage", [
    ("service", "compute_service_call"),
    ("settled", "compute_settled_quote_validation"),
    ("closed", "compute_closed_quote_validation"),
    ("capture", "compute_capture_validation"),
    ("commit", "compute_commit"),
])
def test_full_quote_failure_phase_survives_outer_rollback(tmp_path, monkeypatch, mode, stage):
    settings = Settings(_env_file=None, market_provider="public_composite",
                        database_url=f'sqlite:///{tmp_path / "research.sqlite3"}')
    engine = create_engine(settings.database_url)
    Base.metadata.create_all(engine)
    with Session(engine) as db, db.begin():
        instrument = Instrument(ts_code="510300.SH", symbol="510300", name="synthetic", enabled=True)
        db.add(instrument)
    def broken(*args, **kwargs):
        raise ValueError("private full-slot diagnostic detail")
    class Tasks:
        def __init__(self, *args, **kwargs): pass
        def close(self): pass
        def run(self, db, task, **kwargs):
            if task == "refresh_quotes":
                item = db.scalar(select(Instrument))
                db.add(QuoteSnapshot(instrument_id=item.id, price=1.2, source="sina:hq_sinajs:v1",
                    quote_time=datetime.now(settings.timezone), fetched_at=datetime.now(settings.timezone),
                    quality_hash="b"*64))
                db.flush()
                db.info["quote_transaction"] = True
                if mode == "service":
                    broken()
            return {"status": "succeeded", "run_id": kwargs["run_id"]}
    monkeypatch.setattr("app.services.task_service.TaskService", Tasks)
    if mode in {"settled", "closed", "capture"}:
        hook = {"settled": "_settled_daily_quote_result", "closed": "_closed_session_quote_result",
                "capture": "_captured_quote_result"}[mode]
        monkeypatch.setattr(local_compute, hook, broken)
    def before_commit(db):
        if db.info.get("quote_transaction"):
            broken()
    if mode == "commit":
        event.listen(Session, "before_commit", before_commit)
    events = []
    try:
        with pytest.raises(ValueError):
            local_compute.compute_local(settings, ["510300.SH"], private_research=True,
                on_task=lambda *item: events.append(item))
        quote_events = [item for item in events if item[0] == "refresh_quotes"]
        assert len(quote_events) == 2 and quote_events[0][2] == quote_events[1][2]
        assert quote_events[1][1] == {"status": "failed", "error_type": "ValueError",
                                    "failure_stage": stage, "reason": f"{stage}_failed"}
        assert "private" not in str(events)
        with Session(engine) as db:
            assert db.scalar(select(func.count()).select_from(QuoteSnapshot)) == 0
    finally:
        if mode == "commit":
            event.remove(Session, "before_commit", before_commit)
        engine.dispose()
