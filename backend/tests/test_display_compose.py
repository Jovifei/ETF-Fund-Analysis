"""Only render synthetic Compose inputs. Never read a production environment."""
import json
import os
from pathlib import Path
import shutil
import subprocess

import pytest


ROOT = Path(__file__).resolve().parents[2]


def render(overlay, services, tmp_path, *, profile=""):
    if not shutil.which("docker"):
        pytest.skip("Docker CLI unavailable")
    env = dict(os.environ, COMPOSE_DISABLE_ENV_FILE="1", COMPOSE_PROFILES=profile)
    if subprocess.run(["docker", "compose", "version"], env=env, capture_output=True).returncode:
        pytest.skip("Docker Compose unavailable")
    source = tmp_path / "base.json"
    source.write_text(json.dumps({"services": services}), encoding="utf-8")
    result = subprocess.run(
        ["docker", "compose", "-p", "isolated", "-f", str(source), "-f", str(ROOT / "deploy" / overlay),
         "config", "--format", "json"],
        check=True, env=env, capture_output=True, timeout=30,
    )
    return json.loads(result.stdout)["services"]


def test_display_overlay_excludes_scheduler_and_keeps_worker(tmp_path):
    services = {role: {"image": "local:fixture"} for role in ("api", "worker", "scheduler")}
    for role in services.values():
        role["environment"] = {
            "KEEP_EXISTING": "ok", "SCHEDULER_ENABLED": "false",
            "WORKSPACE_RESEARCH_SOURCE": "local_bundle", "LOCAL_DISPLAY_V2_CACHE_ENTRIES": "1",
        }
    services["worker"]["healthcheck"] = {"test": ["CMD", "python", "scripts/workspace_worker_health.py"]}
    rendered = render("compose.display-only.yml", services, tmp_path)
    assert set(rendered) == {"api", "worker"}
    assert rendered["worker"]["healthcheck"]["test"] == services["worker"]["healthcheck"]["test"]
    for role in rendered.values():
        assert role["environment"]["KEEP_EXISTING"] == "ok"
        assert role["environment"]["WORKSPACE_RESEARCH_SOURCE"] == "local_bundle"
        assert role["environment"]["SCHEDULER_ENABLED"] == "false"
        assert role["environment"]["LOCAL_DISPLAY_V2_CACHE_ENTRIES"] == "1"
    opted_in = render("compose.display-only.yml", services, tmp_path, profile="scheduled")
    assert set(opted_in) == {"api", "worker", "scheduler"}
    assert opted_in["scheduler"]["environment"]["SCHEDULER_ENABLED"] == "false"


def test_postgres_overlay_retains_data_mount_and_image(tmp_path):
    services = {"db": {"image": "postgres:16-alpine", "volumes": ["/data:/var/lib/postgresql/data"]}}
    rendered = render("compose.postgres-small.yml", services, tmp_path)
    assert set(rendered) == {"db"}
    db = rendered["db"]
    assert db["image"] == services["db"]["image"]
    assert db["volumes"][0]["target"] == "/var/lib/postgresql/data"
    assert db["command"] == [
        "postgres", "-c", "shared_buffers=32MB", "-c", "work_mem=2MB",
        "-c", "maintenance_work_mem=32MB", "-c", "autovacuum_work_mem=16MB",
    ]
