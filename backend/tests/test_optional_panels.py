"""Optional market-context / sector panels: publish real data, or an honest reason."""
import json
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from sqlalchemy import delete, func, select

from app.core.config import get_settings
from app.models import SectorSnapshot, TaskRun
from app.services.task_service import TaskService
from app.workspace.local_compute import (
    OPTIONAL_REASON_CARRIED, OPTIONAL_REASON_FAILED, OPTIONAL_REASON_NOT_TODAY,
    _market_item_too_old, export_local_v2, optional_result_available,
)
from app.workspace.local_display_read import LocalDisplayReader

UNIVERSE = ["510300.SH", "512480.SH"]


@pytest.mark.parametrize("result,expected", [
    ({"task_name": "refresh_market_context", "status": "succeeded"}, True),
    ({"task_name": "refresh_market_context", "status": "partial", "observed": 6}, True),
    ({"task_name": "refresh_market_context", "status": "partial", "observed": 0}, False),
    ({"task_name": "refresh_market_context", "status": "partial", "observed": True}, False),
    ({"task_name": "refresh_market_context", "status": "failed", "observed": 6}, False),
    ({"task_name": "refresh_sector_snapshots", "status": "partial", "observed": 6}, False),
    ({"task_name": "refresh_sector_snapshots", "status": "succeeded"}, True),
    ({"task_name": "refresh_sector_snapshots", "status": "unavailable"}, False),
])
def test_optional_result_available(result, expected):
    assert optional_result_available(result) is expected


def test_market_item_age_gate():
    now = datetime(2026, 10, 22, 6, 0, tzinfo=timezone.utc)
    assert _market_item_too_old({"source_timestamp": datetime(2016, 6, 12, 16)}, now)
    assert not _market_item_too_old({"source_timestamp": datetime(2026, 10, 20, 16)}, now)
    assert not _market_item_too_old({"source_timestamp": None}, now)
    assert not _market_item_too_old({"source_timestamp": "not-a-date"}, now)


@pytest.fixture
def board(database, bootstrapped, db_session):
    settings = get_settings()
    TaskService(settings).run(db_session, "refresh_decision_board")
    db_session.commit()
    yield settings
    db_session.execute(delete(TaskRun).where(TaskRun.run_id.like("optpanel-%")))
    db_session.commit()


def _add_run(db, settings, task, status, start, finish, result):
    db.add(TaskRun(run_id=f"optpanel-{uuid4().hex}", task_name=task, status=status,
                   started_at=start, finished_at=finish, result_json=json.dumps(result)))
    db.commit()


def _sector_window(db):
    # Anchor both task times and the exporter to the fixture, even across local midnight.
    column = SectorSnapshot.fetched_at
    anchors = (SectorSnapshot.source == "mock-sector", SectorSnapshot.board_type == "industry")
    hi = db.scalar(select(func.max(column)).where(*anchors))
    assert hi is not None, "bootstrap must have stored industry snapshots"
    start = datetime.combine(hi.date(), datetime.min.time())
    lo = db.scalar(select(func.min(column)).where(*anchors, column.between(start, hi)))
    local_now = min(hi + timedelta(seconds=2), datetime.combine(hi.date(), datetime.max.time()))
    return lo, hi, local_now


def test_fast_slot_carries_same_day_refresh_with_label(board, db_session):
    settings = board
    lo, hi, local_now = _sector_window(db_session)
    as_of = local_now.replace(tzinfo=settings.timezone)
    _add_run(db_session, settings, "refresh_sector_snapshots", "succeeded", lo, hi, {"status": "succeeded"})
    _add_run(db_session, settings, "refresh_market_context", "partial", lo, hi,
             {"status": "partial", "observed": 3})
    bundle = export_local_v2(settings, sequence=1, code_sha="b" * 40, universe=UNIVERSE, now=as_of,
                             private_research=True, unavailable_parts=[], carry_optional=True)
    sectors = bundle["parts"]["sectors"]
    assert sectors["sectors"], "same-day stored sectors must be published"
    assert sectors["availability"] == "carried_forward"
    assert sectors["reason"] == OPTIONAL_REASON_CARRIED and sectors["refreshed_in_slot"] is False
    assert sectors["refreshed_at"].startswith(local_now.date().isoformat())
    market = bundle["parts"]["market_context"]
    assert market["availability"] == "carried_forward" and isinstance(market["items"], list)
    # Grades and row corroboration keep the fast-slot "not refreshed" projection.
    detail = bundle["parts"]["details"]["510300.SH"]
    assert "sectors_optional_not_refreshed" in detail["decision_explanation"]["evidence_caveats"]


def test_fast_slot_without_same_day_refresh_reports_reason(board, db_session):
    settings = board
    db_session.execute(delete(TaskRun).where(TaskRun.task_name.in_(
        ["refresh_sector_snapshots", "refresh_market_context"])))
    db_session.commit()
    bundle = export_local_v2(settings, sequence=2, code_sha="b" * 40, universe=UNIVERSE,
                             private_research=True, unavailable_parts=[], carry_optional=True)
    assert bundle["parts"]["sectors"] == {"sectors": [], "availability": "unavailable",
                                          "reason": OPTIONAL_REASON_NOT_TODAY}
    assert bundle["parts"]["market_context"] == {"items": [], "availability": "unavailable",
                                                 "reason": OPTIONAL_REASON_NOT_TODAY}


def test_failed_refresh_keeps_failure_reason_and_later_failed_rows_are_excluded(board, db_session):
    settings = board
    lo, hi, local_now = _sector_window(db_session)
    as_of = local_now.replace(tzinfo=settings.timezone)
    _add_run(db_session, settings, "refresh_sector_snapshots", "succeeded", lo, hi, {"status": "succeeded"})
    late = hi + timedelta(milliseconds=5)
    db_session.add(SectorSnapshot(board_type="industry", sector_name="optpanel-late-failed-row",
                                  trade_date=late.date(), pct_change=9.9, source="test", fetched_at=late,
                                  quality_hash="optpanel"))
    db_session.commit()
    try:
        bundle = export_local_v2(settings, sequence=3, code_sha="b" * 40, universe=UNIVERSE, now=as_of,
                                 private_research=True, unavailable_parts=[], carry_optional=True)
        names = {row["sector_name"] for row in bundle["parts"]["sectors"]["sectors"]}
        assert names and "optpanel-late-failed-row" not in names
        failed = export_local_v2(settings, sequence=4, code_sha="b" * 40, universe=UNIVERSE, now=as_of,
                                 private_research=True, unavailable_parts=["sectors"])
        assert failed["parts"]["sectors"]["reason"] == OPTIONAL_REASON_FAILED
    finally:
        db_session.execute(delete(SectorSnapshot).where(SectorSnapshot.sector_name == "optpanel-late-failed-row"))
        db_session.commit()


@pytest.mark.parametrize(("case", "expected"), [
    ("canonical", True), ("legacy", False), ("other_source", False), ("missing", False),
    ("after_run", False), ("old_day", False), ("bad_total", False), ("bool_count", False),
    ("wrong_hash", False), ("older_contract", False), ("invalid_boards", False),
    ("overlap", False), ("missing_digest", False), ("day_rollover", False),
])
def test_market_carry_matches_current_contract_and_written_row(db_session, case, expected):
    from dataclasses import replace
    from types import SimpleNamespace

    from app.providers.types import SectorRecord
    from app.utils.hashing import stable_hash
    from app.workspace.local_compute import _same_day_optional_refresh

    settings = SimpleNamespace(market_provider="public_composite", timezone=get_settings().timezone)
    finished = datetime(2025, 3, 12, 10, 5, 0)
    as_of = finished.replace(tzinfo=settings.timezone) + timedelta(minutes=15)
    if case == "day_rollover":
        as_of += timedelta(days=1)
    record = SectorRecord(
        sector_name="全市场", trade_date=(finished - timedelta(days=int(case == "old_day"))).date(),
        up_count=1, down_count=1, flat_count=1, total_count=3, pct_change=0.25,
        source="akshare", board_type="market",
        breadth_contract="cn-a-breadth-v2", breadth_source="tencent",
    )
    proof = {
        "inserted": 1, "error": None, "total_count": 3, "breadth_contract": record.breadth_contract,
        "breadth_source": record.breadth_source, "quality_hash": stable_hash(record.to_dict()),
    }
    if case == "missing_digest":
        proof.pop("quality_hash")
    if case == "overlap":
        # A distinct refresh can overwrite the market row within this run's window.
        record = replace(record, up_count=2, flat_count=0)
    if case == "legacy":
        proof = {"inserted": 1, "error": None}
    if case == "older_contract":
        proof["breadth_contract"] = "old"
    if case == "other_source":
        proof["breadth_source"] = "sina"
    if case == "bad_total":
        proof["total_count"] = 4
    if case == "bool_count":
        proof["inserted"] = True
    output = {"status": "succeeded", "boards": [] if case == "invalid_boards" else {"market": proof}}
    with db_session.begin_nested() as nested:
        db_session.add(TaskRun(
            run_id=f"optpanel-{uuid4().hex}", task_name="refresh_sector_snapshots", status="succeeded",
            started_at=finished - timedelta(minutes=1), finished_at=finished, result_json=output,
        ))
        if case != "missing":
            db_session.add(SectorSnapshot(
                sector_name=record.sector_name, trade_date=record.trade_date, board_type=record.board_type,
                source=record.source, up_count=record.up_count, down_count=record.down_count,
                flat_count=record.flat_count, total_count=record.total_count, pct_change=record.pct_change,
                fetched_at=finished + timedelta(seconds=int(case == "after_run")),
                quality_hash="wrong" if case == "wrong_hash" else stable_hash(record.to_dict()),
            ))
        db_session.flush()
        carried = _same_day_optional_refresh(db_session, settings, "refresh_sector_snapshots", as_of)
        assert bool(carried) is expected
        nested.rollback()


def test_reader_passes_honest_status_through():
    class Store:
        pass
    reader = LocalDisplayReader.__new__(LocalDisplayReader)
    reader.load_bundle = lambda generation=None: {"manifest": {"sequence": 7}, "parts": {
        "sectors": {"sectors": [], "availability": "unavailable", "reason": OPTIONAL_REASON_NOT_TODAY}}}
    view = reader.read_sectors()
    assert view["available"] is False and view["reason"] == OPTIONAL_REASON_NOT_TODAY
    reader.load_bundle = lambda generation=None: {"manifest": {"sequence": 8}, "parts": {
        "sectors": {"sectors": [{"sector_name": "x", "pct_change": 1.0, "trade_date": "2026-10-22"}],
                    "availability": "carried_forward", "reason": OPTIONAL_REASON_CARRIED,
                    "refreshed_at": "2026-10-22T13:58:25+08:00", "source_as_of": "2026-10-22"}}}
    view = reader.read_sectors()
    assert view["available"] is True and view["source_as_of"] == "2026-10-22"
    assert view["boards"][0]["sector_pct_change"] == 1.0
