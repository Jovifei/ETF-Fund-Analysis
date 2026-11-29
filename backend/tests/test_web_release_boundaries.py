"""HTTP ownership and upload boundaries using only synthetic accounts and data."""

from uuid import uuid4

import pytest
from sqlalchemy import delete, select

from app.core.config import get_settings
from app.db.session import session_scope
from app.main import app
from app.models import AuthSession, AuthUser, EventLog, Holding, HoldingImportCandidate, HoldingImportSession, Instrument
from app.ocr.contracts import OCRLine
from app.ocr.fake import FakeOCRBackend
from app.services import holding_import_service
from app.workspace.models import WorkspaceImportBatch
from backend.tests.test_multi_user_ownership import (
    _cleanup_ocr_test_rows,
    _client_for_user,
    _png_upload,
    multi_user_settings,
    two_users,
)


@pytest.fixture(scope="module")
def existing_instrument(database):
    with session_scope() as db:
        row = db.get(Instrument, 1)
        created = row is None
        if created:
            row = Instrument(id=1, ts_code=f"TEST-{uuid4().hex[:16]}", symbol="TEST", name="existing fixture", exchange="SH")
            db.add(row)
            db.flush()
        original = (row.id, row.ts_code, row.symbol, row.name, row.exchange)
    yield original
    with session_scope() as db:
        row = db.get(Instrument, original[0])
        assert row is not None
        assert (row.id, row.ts_code, row.symbol, row.name, row.exchange) == original
        if created:
            db.delete(row)


@pytest.fixture
def clients(existing_instrument, monkeypatch, tmp_path, multi_user_settings, two_users):
    import app.main as main_module

    settings = multi_user_settings.model_copy(
        update={"ocr_transient_root": tmp_path, "ocr_cloud_review_enabled": True}
    )
    app.dependency_overrides[get_settings] = lambda: settings
    monkeypatch.setattr(main_module, "settings", settings)
    monkeypatch.setattr(
        holding_import_service,
        "get_default_ocr_backend",
        lambda _: FakeOCRBackend(
            lines=(OCRLine(text="999021.SH 100 4.1", confidence=0.99, box=None),)
        ),
    )
    user_ids = (two_users["first_id"], two_users["second_id"])
    owner = other = None
    instrument_id = None
    created_instrument = False
    previous_events = None
    try:
        with session_scope() as db:
            row = db.scalar(select(Instrument).where(Instrument.ts_code == "999021.SH"))
            if row is None:
                row = Instrument(ts_code="999021.SH", symbol="999021", name="fixture ETF", exchange="SH")
                db.add(row)
                db.flush()
                created_instrument = True
            instrument_id = row.id
            previous_events = set(db.scalars(select(EventLog.id).where(
                EventLog.payload_json["user_id"].as_integer().in_(user_ids)
            )))
        owner = _client_for_user(settings, user_ids[0])
        other = _client_for_user(settings, user_ids[1])
        yield owner, other
    finally:
        if owner is not None:
            owner.close()
        if other is not None:
            other.close()
        app.dependency_overrides.pop(get_settings, None)
        with session_scope() as db:
            candidate_ids = list(db.scalars(select(HoldingImportCandidate.id).join(
                HoldingImportSession, HoldingImportCandidate.session_id == HoldingImportSession.id
            ).where(HoldingImportSession.user_id.in_(user_ids))))
            event_ids = set()
            if previous_events is not None:
                event_ids = set(db.scalars(select(EventLog.id).where(
                    EventLog.payload_json["user_id"].as_integer().in_(user_ids)
                ))) - previous_events
            if event_ids:
                db.execute(delete(EventLog).where(EventLog.id.in_(event_ids)))
            db.execute(delete(WorkspaceImportBatch).where(WorkspaceImportBatch.user_id.in_(user_ids)))
        _cleanup_ocr_test_rows(settings, user_ids)
        with session_scope() as db:
            assert not db.scalars(select(AuthUser.id).where(AuthUser.id.in_(user_ids))).all()
            assert not db.scalars(select(AuthSession.id).where(AuthSession.user_id.in_(user_ids))).all()
            assert not db.scalars(select(Holding.id).where(Holding.user_id.in_(user_ids))).all()
            assert not db.scalars(select(HoldingImportSession.id).where(HoldingImportSession.user_id.in_(user_ids))).all()
            assert not db.scalars(select(HoldingImportCandidate.id).where(HoldingImportCandidate.id.in_(candidate_ids))).all()
            assert not db.scalars(select(WorkspaceImportBatch.batch_id).where(WorkspaceImportBatch.user_id.in_(user_ids))).all()
            assert not db.scalars(select(EventLog.id).where(EventLog.id.in_(event_ids))).all()
            if created_instrument:
                db.execute(delete(Instrument).where(Instrument.id == instrument_id, Instrument.ts_code == "999021.SH"))
                assert db.scalar(select(Instrument.id).where(Instrument.id == instrument_id)) is None
            elif instrument_id is not None:
                assert db.get(Instrument, instrument_id) is not None
            row = db.get(Instrument, existing_instrument[0])
            assert row is not None
            assert (row.id, row.ts_code, row.symbol, row.name, row.exchange) == existing_instrument


def test_existing_first_instrument_survives_isolated_fixture(clients, existing_instrument):
    assert existing_instrument[0] == 1
    assert existing_instrument[1] != "999021.SH"
    with session_scope() as db:
        assert db.scalar(select(Instrument.id).where(Instrument.ts_code == "999021.SH")) is not None


def csrf(client):
    return {"X-CSRF-Token": client.cookies.get("fund-csrf")}


def create_ocr(client):
    response = client.post(
        "/api/holding-imports",
        files={"file": ("fixture.png", _png_upload(), "image/png")},
        headers=csrf(client),
    )
    assert response.status_code == 201, response.text
    result = response.json()
    candidate = result["candidates"][0]["id"]
    selected = client.patch(
        f"/api/holding-imports/{result['session_id']}/candidates/{candidate}",
        json={"selected_code": "999021.SH"}, headers=csrf(client),
    )
    assert selected.status_code == 200, selected.text
    return result["session_id"], candidate


@pytest.mark.parametrize("operation", ["edit", "confirm", "cancel", "consent"])
def test_ocr_foreign_mutations_leave_both_accounts_unchanged(clients, operation):
    owner, other = clients
    owner_id, owner_candidate = create_ocr(owner)
    other_id, other_candidate = create_ocr(other)

    def invoke(client, session_id, candidate):
        base = f"/api/holding-imports/{session_id}"
        if operation == "edit":
            return client.patch(f"{base}/candidates/{candidate}", json={"user_note": "fixture note"}, headers=csrf(client))
        if operation == "consent":
            return client.post(f"{base}/cloud-consent", json={"consent": True}, headers=csrf(client))
        return client.post(f"{base}/{operation}", headers=csrf(client))

    owner_before = owner.get(f"/api/holding-imports/{owner_id}")
    other_before = other.get(f"/api/holding-imports/{other_id}")
    assert owner_before.status_code == other_before.status_code == 200
    holdings_before = [client.get("/api/holdings").json() for client in (owner, other)]
    denied = invoke(other, owner_id, owner_candidate)
    assert denied.status_code in (403, 404), denied.text
    assert owner.get(f"/api/holding-imports/{owner_id}").json() == owner_before.json()
    assert other.get(f"/api/holding-imports/{other_id}").json() == other_before.json()
    assert [client.get("/api/holdings").json() for client in (owner, other)] == holdings_before
    allowed = invoke(other, other_id, other_candidate)
    assert allowed.status_code == 200, allowed.text


@pytest.mark.parametrize("kind", ["forged_type", "unsupported_extension", "oversized"])
def test_csv_upload_rejects_bad_content_without_leaking_or_writing(clients, kind):
    owner, other = clients
    url = "/api/workspace/imports/preview"
    valid = b"code,shares,unit_cost\n999021.SH,100,4.1\n"
    positive = other.post(url, files={"file": ("positions.csv", valid, "text/csv")}, headers=csrf(other))
    assert positive.status_code == 200, positive.text
    before = [client.get("/api/workspace/imports").json() for client in (owner, other)]
    holdings_before = [client.get("/api/holdings").json() for client in (owner, other)]
    marker = "fixture-private-marker"
    if kind == "forged_type":
        upload = (f"{marker}.csv", b"\xff\xff" + marker.encode(), "text/csv")
        expected = 422
    elif kind == "unsupported_extension":
        upload = (f"{marker}.exe", valid, "text/csv")
        expected = 415
    else:
        upload = (f"{marker}.csv", marker.encode() + b"x" * 2_000_001, "text/csv")
        expected = 413
    response = other.post(url, files={"file": upload}, headers=csrf(other))
    assert response.status_code == expected, response.text
    assert marker not in response.text and "Traceback" not in response.text
    assert [client.get("/api/workspace/imports").json() for client in (owner, other)] == before
    assert [client.get("/api/holdings").json() for client in (owner, other)] == holdings_before
