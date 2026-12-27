"""Read bounds for the immutable decision snapshot history."""
import json
from datetime import datetime, timedelta

import pytest
from sqlalchemy import create_engine, update
from sqlalchemy.orm import Session

from app.models import DecisionBoardSnapshot as Board
from app.utils.hashing import stable_hash
from app.workspace.local_compute import _latest_board_hash
from app.workspace.read_model import _decision_delta


@pytest.fixture
def history():
    decoded = []

    def counted(raw):
        decoded.append(len(raw))
        return json.loads(raw)

    engine = create_engine("sqlite://", json_deserializer=counted)
    Board.__table__.create(engine)
    with Session(engine) as db:
        for n in range(25):
            db.add(Board(
                snapshot_id=f"snapshot-{n}",
                generated_at=datetime(2025, 1, 1) + timedelta(hours=n // 2),
                freshness="fresh",
                payload_json={"rows": [
                    {"ts_code": "A", "grade": str(n), "data_status": "current", "extra": "omitted"},
                    {"ts_code": "B", "grade": "hold", "data_status": "current"},
                    {"ts_code": "A", "grade": "duplicate"},
                ]},
            ))
        db.commit()
        yield db, decoded
    engine.dispose()


def current(n=24, code="A"):
    return {"snapshot_id": f"snapshot-{n}", "ts_code": code, "grade": "hold", "data_status": "current"}


def test_single_comparison_reads_only_previous_payload(history):
    db, decoded = history
    assert _decision_delta(db, current()) == {
        "status": "available", "previous_snapshot_id": "snapshot-23",
        "previous_grade": "23", "current_grade": "hold", "grade_changed": True,
        "previous_data_status": "current", "current_data_status": "current",
        "data_status_changed": False,
    }
    assert len(decoded) == 1


def test_last_twenty_boundary_and_tie_order(history):
    db, decoded = history
    assert _decision_delta(db, None)["reason_code"] == "decision_not_generated"
    for n in (5, 4, 99):
        assert _decision_delta(db, current(n)) == {
            "status": "unavailable", "reason_code": "no_previous_snapshot",
        }
    assert not decoded
    assert _decision_delta(db, current(6))["previous_snapshot_id"] == "snapshot-5"
    assert _decision_delta(db, current(23))["previous_snapshot_id"] == "snapshot-22"


def test_export_reuses_only_previous_fields_within_one_snapshot(history):
    db, decoded = history
    cache = {}
    for _ in range(17):
        assert _decision_delta(db, current(), _cache=cache)["previous_grade"] == "23"
        assert _decision_delta(db, current(code="B"), _cache=cache)["grade_changed"] is False
    assert _decision_delta(db, current(code="C"), _cache=cache) == {
        "status": "unavailable", "reason_code": "instrument_absent_from_previous_snapshot",
        "previous_snapshot_id": "snapshot-23",
    }
    assert len(decoded) == 1
    assert "omitted" not in repr(cache)
    assert _decision_delta(db, current(22), _cache=cache)["previous_grade"] == "21"
    assert len(decoded) == 2
    assert _decision_delta(db, current(), _cache={})["previous_grade"] == "23"
    assert len(decoded) == 3


def test_latest_hash_preserves_full_content_without_loading_older_rows(history):
    db, decoded = history
    row = db.get(Board, 25)
    expected = stable_hash({column.name: getattr(row, column.name) for column in Board.__table__.columns})
    db.expunge_all()
    decoded.clear()
    assert _latest_board_hash(db) == expected
    assert len(decoded) == 1
    db.execute(update(Board).where(Board.id == 25).values(payload_json={"rows": [], "other": "changed"}))
    db.commit()
    assert _latest_board_hash(db) != expected


def test_empty_history_has_no_hash_or_comparison():
    engine = create_engine("sqlite://")
    Board.__table__.create(engine)
    with Session(engine) as db:
        assert _latest_board_hash(db) is None
        assert _decision_delta(db, current())["reason_code"] == "no_previous_snapshot"
    engine.dispose()
