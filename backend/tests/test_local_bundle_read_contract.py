"""Actual ASGI local-bundle reads over one entirely synthetic 34-code generation."""
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.config import Settings, get_settings
from app.db.base import Base
from app.db.session import get_db
from app.services.auth_service import AuthService
from app.workspace.local_display_contract import CONTRACT_VERSION, compute_parts_hashes
from app.workspace.local_display_read import LocalDisplayStore


CODE_SHA = "a" * 40
CONFIG_HASH = "c" * 64
GENERATION = 9000000000001
SNAPSHOT = "synthetic-local-bundle-34"
CODES = ["512480.SH"] + [f"{500000 + index:06d}.SH" for index in range(33)]


def publish_synthetic_bundle(store_dir, *, now=None):
    """Publish synthetic public data through the actual store and integrity contract."""
    now = now or datetime.now(timezone.utc)
    generated = now - timedelta(minutes=2)
    timestamp = generated.isoformat()
    rows = [{"ts_code": code, "name": f"合成标的{index:02d}", "theme_l1": "合成板块",
             "grade": "观察", "grade_reason": "synthetic", "price": 1.0 + index / 100,
             "forecasts": {}, "actionable": False}
            for index, code in enumerate(CODES)]
    bars = [{"date": (generated.date() - timedelta(days=259 - index)).isoformat(),
             "open": 1.0, "high": 1.1, "low": 0.9, "close": 1.0,
             "volume": 1000, "amount": 1000, "source": "mock"}
            for index in range(260)]
    parts = {
        "overview": {"snapshot_id": SNAPSHOT, "generated_at": timestamp, "rows": rows,
                     "contains_mock": True, "sector_timing": {}},
        "details": {code: {"instrument": {"ts_code": code, "name": f"合成标的{index:02d}"},
                           "quote": {"price": 1.0 + index / 100, "source": "mock"},
                           "actionable": False}
                    for index, code in enumerate(CODES)},
        "charts": {code: {"ts_code": code, "interval": "1d", "bars": bars,
                          "available": True, "actionable": False, "research_only": True}
                   for code in CODES},
        "sectors": {"sectors": [{"sector_name": "合成板块", "members": list(CODES),
                                   "actionable": False}]},
    }
    manifest = {"contract_version": CONTRACT_VERSION, "code_sha": CODE_SHA,
                "config_hash": CONFIG_HASH, "sequence": GENERATION,
                "generated_at": timestamp, "expires_at": (now + timedelta(hours=2)).isoformat(),
                "actionable": False, "data_origin": "local_research", "universe": list(CODES),
                "parts_hashes": compute_parts_hashes(parts)}
    store = LocalDisplayStore(store_dir)
    receipt = store.publish({"manifest": manifest, "parts": parts}, now=now)
    assert receipt["status"] == "accepted"
    published = store.load_bundle(str(GENERATION))
    assert published is not None and compute_parts_hashes(published["parts"]) == manifest["parts_hashes"]
    return manifest, receipt


def test_authenticated_asgi_same_generation_and_invalid_reads(tmp_path, monkeypatch):
    # app.main may instantiate Settings at import time; never read project dotenv.
    monkeypatch.setitem(Settings.model_config, "env_file", None)
    import app.main as main_module

    manifest, receipt = publish_synthetic_bundle(tmp_path / "store")
    settings = Settings(_env_file=None, app_env="test", auth_enabled=True, auth_cookie_secure=False,
                        market_provider="mock", allow_mock_fallback=False, scheduler_enabled=False,
                        workspace_research_source="local_bundle", local_display_v2_store_root=str(tmp_path / "store"),
                        shadow_sync_code_sha=CODE_SHA, shadow_sync_config_hash=CONFIG_HASH)
    engine = create_engine(f"sqlite:///{(tmp_path / 'auth.sqlite3').as_posix()}",
                           connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine, expire_on_commit=False)
    username = "local-bundle-" + uuid4().hex[:12]
    password = "test-only-admin-password"
    with sessions.begin() as db:
        AuthService().create_user(db, username=username, password=password, role="admin")

    def fixture_db():
        with sessions() as db:
            yield db

    app = main_module.app
    monkeypatch.setitem(app.dependency_overrides, get_settings, lambda: settings)
    monkeypatch.setitem(app.dependency_overrides, get_db, fixture_db)
    client = TestClient(app)  # no lifespan: the actual app routes and middleware remain in use
    try:
        endpoint = "/api/workspace/overview"
        anonymous = client.get(endpoint)
        assert anonymous.status_code == 401
        assert anonymous.headers["cache-control"] == "private, no-store"
        assert client.post("/api/auth/login", json={"identifier": username, "password": password}).status_code == 200
        query = {"generation": str(GENERATION)}
        overview = client.get(endpoint, params=query)
        board = client.get("/api/decision-board", params=query)
        sectors = client.get("/api/workspace/sectors", params=query)
        for response in (overview, board, sectors):
            assert response.status_code == 200
            assert response.headers["cache-control"] == "private, no-store"
            assert response.json()["generation"] == GENERATION
        ov, decision, sector = overview.json(), board.json(), sectors.json()
        assert ov["snapshot_id"] == decision["snapshot_id"] == SNAPSHOT
        assert ov["as_of"] == decision["as_of"] == manifest["generated_at"]
        assert ov["contains_mock"] is True and decision["actionable"] is False
        assert {row["ts_code"] for row in ov["rows"]} == set(CODES)
        assert {row["ts_code"] for row in decision["rows"]} == set(CODES)
        assert all(row["actionable"] is False for row in ov["rows"] + decision["rows"])
        assert sector["actionable"] is False and set(sector["sectors"][0]["members"]) == set(CODES)
        assert receipt["sequence"] == GENERATION
        for code in CODES:
            detail = client.get(f"/api/workspace/instruments/{code}", params=query)
            chart = client.get(f"/api/workspace/instruments/{code}/chart", params={**query, "limit": 260})
            for response in (detail, chart):
                assert response.status_code == 200
                assert response.headers["cache-control"] == "private, no-store"
                assert response.json()["generation"] == GENERATION
                assert response.json()["actionable"] is False
            assert detail.json()["instrument"]["ts_code"] == chart.json()["ts_code"] == code
            assert len(chart.json()["bars"]) == 260
        chart_path = f"/api/workspace/instruments/{CODES[0]}/chart"
        assert client.get(chart_path, params={**query, "as_of": manifest["generated_at"]}).status_code == 200
        wrong_time = (datetime.fromisoformat(manifest["generated_at"]) - timedelta(days=1)).isoformat()
        mismatch = client.get(chart_path, params={**query, "as_of": wrong_time})
        assert mismatch.status_code == 409 and mismatch.json()["detail"] == "generation_time_mismatch"
        wrong = {"generation": str(GENERATION + 1)}
        for path in (endpoint, "/api/decision-board", f"/api/workspace/instruments/{CODES[0]}", chart_path):
            assert client.get(path, params=wrong).status_code == 404
        absent_sector = client.get("/api/workspace/sectors", params=wrong).json()
        assert absent_sector["generation"] is None and absent_sector["reason"] == "local_display_generation_unavailable"
    finally:
        client.close()
        engine.dispose()
