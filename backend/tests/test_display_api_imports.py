"""The display API must serve the cloud shell without loading research engines."""
import os
from pathlib import Path
import subprocess
import sys


def test_display_api_startup_requests_and_shutdown(tmp_path):
    root = Path(__file__).resolve().parents[2]
    env = dict(
        os.environ,
        PYTHONPATH=os.pathsep.join((str(root / "backend"), str(root))),
        APP_ENV="test",
        DATABASE_URL=f"sqlite:///{tmp_path / 'api.sqlite3'}",
        LOCAL_DISPLAY_V2_STORE_ROOT=str(tmp_path / "store"),
        SHADOW_SYNC_CODE_SHA="a" * 40,
        SHADOW_SYNC_CONFIG_HASH="c" * 64,
        AUTH_ENABLED="false",
        AUTO_CREATE_SCHEMA="true",
        WORKSPACE_UI_ENABLED="true",
        SCHEDULER_ENABLED="false",
        MARKET_PROVIDER="mock",
        WORKSPACE_RESEARCH_SOURCE="local_bundle",
    )
    probe = """
import sys
from fastapi.testclient import TestClient

attempts = []
class ImportProbe:
    def find_spec(self, fullname, path, target=None):
        if fullname in {"numpy", "pandas"}:
            attempts.append(fullname)
        return None

sys.meta_path.insert(0, ImportProbe())
from app.main import app, settings

def check_imports():
    heavy = {"pandas", "numpy", "app.services.task_service", "app.services.etf_1430_service"}
    assert not heavy.intersection(sys.modules), sorted(heavy.intersection(sys.modules))
    assert not attempts, attempts

assert settings.workspace_research_source == "local_bundle"
check_imports()
with TestClient(app) as client:
    assert client.get("/api/health").status_code == 200
    overview = client.get("/api/workspace/overview")
    assert overview.status_code == 200, overview.status_code
    assert not overview.json().get("rows")
    assert client.get("/api/workspace/holdings").status_code == 200
    assert client.get("/api/workspace/instruments/510300.SH/chart").status_code == 404
    from datetime import datetime, timedelta, timezone
    from app.workspace.local_display_contract import CONTRACT_VERSION, compute_parts_hashes
    from app.workspace.local_display_read import LocalDisplayStore

    now = datetime.now(timezone.utc).replace(microsecond=0)
    symbol = "510300.SH"
    parts = {
        "overview": {"rows": [{"ts_code": symbol, "price": 4.12, "actionable": False}],
                     "total": 1, "snapshot_id": "test", "generated_at": now.isoformat()},
        "details": {symbol: {"instrument": {"ts_code": symbol}, "quote": {"price": 4.12}}},
        "charts": {symbol: {"bars": [{"date": now.date().isoformat(), "open": 4.1, "close": 4.12}], "studies": {}}},
        "sectors": {"sectors": []},
        "market_context": {"items": []},
    }
    bundle = {"parts": parts, "manifest": {
        "contract_version": CONTRACT_VERSION, "sequence": 1, "code_sha": "a" * 40, "config_hash": "c" * 64,
        "generated_at": now.isoformat(), "expires_at": (now + timedelta(hours=1)).isoformat(),
        "actionable": False, "data_origin": "local_research", "universe": [symbol],
        "parts_hashes": compute_parts_hashes(parts),
    }}
    receipt = LocalDisplayStore(settings.local_display_v2_store_root).publish(bundle, now=now)
    assert receipt["status"] == "accepted"
    assert client.get("/api/workspace/overview").json()["rows"][0]["ts_code"] == symbol
    assert client.get("/api/workspace/instruments/510300.SH/chart").json()["bars"][0]["close"] == 4.12
    assert client.get("/api/workspace/overview?generation=999").status_code == 404
    from app.db.session import session_scope
    from app.models import Holding, Instrument

    with session_scope() as db:
        item = Instrument(ts_code=symbol, name="Fixture", symbol="510300")
        db.add(item)
        db.flush()
        db.add(Holding(instrument_id=item.id, shares=10, cost_price=4))
    assert client.get("/api/workspace/holdings").json()["items"][0]["shares"] == 10
    assert client.get("/api/holdings").json()[0]["ts_code"] == symbol
    from app.core.config import get_settings
    app.dependency_overrides[get_settings] = lambda: settings.model_copy(update={"auth_enabled": True})
    assert client.get("/api/workbench/1430/summary").status_code == 401
    assert client.get("/api/workbench/1430/510300.SH").status_code == 401
    assert client.post("/api/workbench/1430/generate").status_code == 401
    check_imports()
check_imports()
"""
    subprocess.run([sys.executable, "-B", "-c", probe], env=env, check=True, timeout=60)
