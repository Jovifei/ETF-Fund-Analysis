import json
from datetime import date, datetime

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.db.base import Base
from app.models import DailyBar, Instrument

from app.workspace.local_reconcile import SHANGHAI, recent_base_days, reconcile_delivery, run_reconcile
from app.workspace.shadow_bundle import digest


def _seq(day: date, hour: int) -> int:
    return int(datetime(day.year, day.month, day.day, hour, tzinfo=SHANGHAI).timestamp() * 1000)


def _write(outbox, seq, universe, receipt=None):
    manifest = {"contract_version": "local-display-v2", "sequence": seq, "universe": universe}
    (outbox / f"bundle_{seq}.json").write_text(json.dumps({"manifest": manifest, "parts": {}}))
    if receipt is not None:
        payload = receipt(digest(manifest), seq)
        (outbox / f"bundle_{seq}.receipt.json").write_text(json.dumps(payload))
    return digest(manifest)


def test_delivery_states_and_session_filter(tmp_path):
    outbox = tmp_path / "outbox"; outbox.mkdir()
    day = date(2026, 10, 14)
    ok = lambda bid, seq: {"bundle_id": bid, "manifest_hash": bid, "status": "accepted", "sequence": seq,
                           "received_at": "2026-10-14T06:31:00+00:00"}
    _write(outbox, _seq(day, 14), ["510300.SH"], ok)
    _write(outbox, _seq(day, 15), ["510300.SH"], lambda bid, seq: {**ok(bid, seq), "manifest_hash": "0" * 64})
    _write(outbox, _seq(day, 16), ["510300.SH"])
    _write(outbox, _seq(date(2026, 10, 13), 14), ["510300.SH"], ok)  # other session ignored
    result = reconcile_delivery(outbox, day)
    assert result["counts"] == {"MATCHED": 1, "RECEIPT_MISMATCH": 1, "RECEIPT_MISSING": 1}
    assert result["latest_matched"]["sequence"] == _seq(day, 14)


@pytest.fixture
def outcome_db():
    engine = create_engine("sqlite://")
    try:
        Base.metadata.create_all(engine)
        with Session(engine) as db:
            inst = Instrument(ts_code="TEST.SH", symbol="TEST", name="synthetic")
            db.add(inst)
            db.flush()
            for day in (21, 22, 23, 24, 25, 28, 29, 30, 31):
                db.add(DailyBar(instrument_id=inst.id, trade_date=date(2026, 12, day),
                                open=1, high=1, low=1, close=1, source="mock", quality_hash=str(day) * 32))
            db.flush()
            yield db, inst
    finally:
        engine.dispose()


def test_reconcile_outcomes_mature_or_pending_and_report_local(tmp_path, outcome_db):
    db_session, inst = outcome_db
    session = date(2026, 12, 31)
    outbox = tmp_path / "outbox"; outbox.mkdir()
    ok = lambda bid, seq: {"bundle_id": bid, "manifest_hash": bid, "status": "accepted", "sequence": seq,
                           "received_at": "2026-10-14T06:31:00+00:00"}
    _write(outbox, _seq(session, 14), [inst.ts_code], ok)
    bases = recent_base_days(db_session, session, 6)
    assert bases == [date(2026, 12, day) for day in (24, 25, 28, 29, 30, 31)]
    cutoff = datetime(session.year, session.month, session.day, 16, 30, tzinfo=SHANGHAI)
    report = run_reconcile(tmp_path, session=session, db=db_session, outcome_base_days=bases, as_of=cutoff)
    assert report["consumer_identity"]["state"] == "NOT_RUN"
    assert report["actionable"] is False and report["calibration"] == "not_calibrated"
    by_base = {o["base_trade_date"]: o["rows"][0] for o in report["outcomes"]}
    newest = by_base[session.isoformat()]
    assert newest["t1"]["state"] == "PENDING_OUTCOME" and newest["t5"]["state"] == "PENDING_OUTCOME"
    oldest = by_base[bases[0].isoformat()]
    # Mock bars have no same-vintage comparable price proof.
    assert oldest["t1"]["reason"] == "settled_comparable_price_evidence_missing"
    assert oldest["t1"]["state"] == "UNKNOWN"
    assert report["state"] == "INCOMPLETE"
    saved = json.loads((tmp_path / "receipts" / "reconcile" / f"reconcile_{session.isoformat()}.json").read_text())
    assert saved["delivery"]["counts"] == {"MATCHED": 1}


def test_closed_base_day_cannot_start_a_pending_outcome(outcome_db):
    from app.workspace.local_reconcile import realised_outcomes

    db, inst = outcome_db
    row, = realised_outcomes(db, [inst.ts_code], date(2027, 1, 1),
                             as_of=datetime(2027, 1, 1, 16, 30, tzinfo=SHANGHAI))
    assert row["t1"] == row["t5"] == {"state": "UNKNOWN", "reason": "calendar_unverified"}


def test_reconcile_without_matched_bundle_has_no_outcomes(tmp_path):
    (tmp_path / "outbox").mkdir()
    report = run_reconcile(tmp_path, session=date(2026, 10, 14))
    assert report["delivery"]["counts"] == {} and report["outcomes"] == []


def test_board_only_local_refresh_runs_without_market_tasks(monkeypatch):
    from app.core.config import get_settings
    from app.services.task_service import TaskService
    from app.workspace.local_compute import compute_board_only

    seen = []

    def spy(self, db, task_name, **kwargs):
        # Wiring check only: never persist TaskRuns into the shared suite DB.
        seen.append(task_name)
        return {"status": "succeeded"}

    monkeypatch.setattr(TaskService, "run", spy)
    results = compute_board_only(get_settings())
    assert seen == ["refresh_decision_board"]
    assert results[0]["task_name"] == "refresh_decision_board"


def test_board_only_refuses_display_only_settings():
    import pytest
    from app.core.config import Settings
    from app.workspace.local_compute import compute_board_only
    with pytest.raises(ValueError):
        compute_board_only(Settings(_env_file=None, market_provider="mock", workspace_research_source="local_bundle"))
