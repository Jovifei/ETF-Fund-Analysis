"""Schema + overwrite-latest semantics for local→remote display snapshots."""
from __future__ import annotations

import os
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.core.config import get_settings
from app.db.session import session_scope
from app.main import app
from app.models import DisplaySnapshotMirror, EventLog
from app.services.display_snapshot_contract import (
    DISPLAY_SNAPSHOT_SCHEMA_VERSION,
    DisplaySnapshotContractError,
    build_display_snapshot_envelope,
    validate_display_snapshot_envelope,
)
from app.services.display_snapshot_service import DisplaySnapshotService

SYNC_FIXTURE = "display-snapshot-sync-fixture-20261011"


def _sample_board(*, snapshot_id: str = "snap-a", headline: str = "偏强观察") -> dict:
    return {
        "snapshot_id": snapshot_id,
        "generated_at": "2026-10-11T14:30:00+08:00",
        "next_refresh_at": "2026-10-11T14:45:00+08:00",
        "freshness": "fresh",
        "read_model_version": "decision-read-v110-flow-share-provenance",
        "rows": [
            {
                "ts_code": "510880.SH",
                "theme_l1": "红利",
                "grade": "可加仓",
                "actionable": False,
                "research_only": True,
            }
        ],
        "groups": {"可加仓": [{"ts_code": "510880.SH"}]},
        "counts": {"可加仓": 1},
        "sector_timing": {
            "research_only": True,
            "actionable": False,
            "digest": {
                "headline": headline,
                "add_themes": ["红利"],
                "reduce_themes": [],
                "actionable": False,
                "field_path": "sector_timing.digest",
            },
        },
        "research_only": True,
        "actionable": False,
        "automatic_orders": False,
    }


def test_build_envelope_forces_research_flags() -> None:
    dirty = _sample_board()
    dirty["actionable"] = True
    dirty["research_only"] = False
    envelope = build_display_snapshot_envelope(
        dirty,
        exported_at=datetime(2026, 10, 11, 6, 30, tzinfo=timezone.utc),
        source_host="local_compute",
        source_label="unit-test",
    )
    assert envelope["schema_version"] == DISPLAY_SNAPSHOT_SCHEMA_VERSION
    assert envelope["actionable"] is False
    assert envelope["research_only"] is True
    assert envelope["calibration_status"] == "not_calibrated"
    assert envelope["decision_board"]["actionable"] is False
    assert envelope["sector_timing_digest"]["headline"] == "偏强观察"
    assert envelope["source"]["source_snapshot_id"] == "snap-a"


def test_validate_rejects_actionable_true() -> None:
    envelope = build_display_snapshot_envelope(_sample_board(), exported_at="2026-10-11T14:30:00+08:00")
    envelope["actionable"] = True
    with pytest.raises(DisplaySnapshotContractError, match="actionable"):
        validate_display_snapshot_envelope(envelope)


def test_validate_rejects_wrong_schema() -> None:
    envelope = build_display_snapshot_envelope(_sample_board(), exported_at="2026-10-11T14:30:00+08:00")
    envelope["schema_version"] = "display-snapshot-v0"
    with pytest.raises(DisplaySnapshotContractError, match="schema_version"):
        validate_display_snapshot_envelope(envelope)


def test_upsert_overwrites_latest_single_row(db_session) -> None:
    settings = get_settings()
    service = DisplaySnapshotService(settings)
    first = service.build_from_board(_sample_board(snapshot_id="snap-1", headline="第一次"))
    second = service.build_from_board(_sample_board(snapshot_id="snap-2", headline="第二次"))

    r1 = service.upsert_latest(db_session, first)
    assert r1["ok"] is True
    assert r1["action"] == "created"
    assert r1["row_count"] == 1

    r2 = service.upsert_latest(db_session, second)
    assert r2["ok"] is True
    assert r2["action"] == "overwritten"
    assert r2["row_count"] == 1
    assert r2["source_snapshot_id"] == "snap-2"

    count = db_session.scalar(select(func.count()).select_from(DisplaySnapshotMirror))
    assert count == 1
    latest = service.read_latest(db_session)
    assert latest is not None
    assert latest["source"]["source_snapshot_id"] == "snap-2"
    assert latest["sector_timing_digest"]["headline"] == "第二次"
    assert latest["actionable"] is False
    assert latest["_mirror"]["content_sha256"] == r2["content_sha256"]

    events = db_session.scalars(
        select(EventLog).where(EventLog.event_type == "display_snapshot_synced")
    ).all()
    assert len(events) >= 2
    assert events[-1].payload_json["action"] == "overwritten"


@pytest.fixture()
def sync_token_env(monkeypatch):
    monkeypatch.setenv("DISPLAY_SNAPSHOT_SYNC_TOKEN", SYNC_FIXTURE)
    get_settings.cache_clear()
    yield SYNC_FIXTURE
    get_settings.cache_clear()
    # restore prior absence for other tests in process
    monkeypatch.delenv("DISPLAY_SNAPSHOT_SYNC_TOKEN", raising=False)
    get_settings.cache_clear()


def test_internal_post_get_roundtrip(bootstrapped, sync_token_env):
    settings = get_settings()
    assert settings.display_snapshot_sync_configured is True
    envelope = DisplaySnapshotService(settings).build_from_board(
        _sample_board(snapshot_id="api-1", headline="接口推送")
    )
    headers = {"Authorization": f"Bearer {sync_token_env}"}
    # Shared session DB may already hold a mirror from service-level tests.
    with session_scope() as db:
        existing = db.get(DisplaySnapshotMirror, "latest")
        if existing is not None:
            db.delete(existing)
            db.commit()

    with TestClient(app) as client:
        missing = client.get("/api/internal/display-snapshot", headers=headers)
        assert missing.status_code == 404

        created = client.post("/api/internal/display-snapshot", json=envelope, headers=headers)
        assert created.status_code == 200, created.text
        body = created.json()
        assert body["ok"] is True
        assert body["action"] == "created"
        assert body["row_count"] == 1
        assert body["actionable"] is False

        envelope2 = DisplaySnapshotService(settings).build_from_board(
            _sample_board(snapshot_id="api-2", headline="覆盖推送")
        )
        overwritten = client.post("/api/internal/display-snapshot", json=envelope2, headers=headers)
        assert overwritten.status_code == 200
        assert overwritten.json()["action"] == "overwritten"
        assert overwritten.json()["row_count"] == 1

        fetched = client.get("/api/internal/display-snapshot", headers=headers)
        assert fetched.status_code == 200
        payload = fetched.json()
        assert payload["source"]["source_snapshot_id"] == "api-2"
        assert payload["sector_timing_digest"]["headline"] == "覆盖推送"
        assert payload["research_only"] is True
        assert payload["actionable"] is False

        # logged-in private path (auth disabled in tests)
        private = client.get("/api/display-snapshot")
        assert private.status_code == 200
        assert private.json()["source"]["source_snapshot_id"] == "api-2"


def test_internal_post_unauthorized_without_token(bootstrapped, sync_token_env):
    settings = get_settings()
    envelope = DisplaySnapshotService(settings).build_from_board(_sample_board())
    with TestClient(app) as client:
        denied = client.post("/api/internal/display-snapshot", json=envelope)
        assert denied.status_code == 401


def test_internal_post_rejects_actionable_payload(bootstrapped, sync_token_env):
    settings = get_settings()
    envelope = DisplaySnapshotService(settings).build_from_board(_sample_board())
    envelope["actionable"] = True
    headers = {"Authorization": f"Bearer {sync_token_env}"}
    with TestClient(app) as client:
        bad = client.post("/api/internal/display-snapshot", json=envelope, headers=headers)
        assert bad.status_code == 422
