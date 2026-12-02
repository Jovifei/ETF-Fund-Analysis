import json
import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).parents[2] / "scripts" / "register_local_observer_tasks.ps1"


def invoke(root, project="etf-v1-0-16-eeeeeeee"):
    (root / ".local-live").touch()
    return subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-File", str(SCRIPT),
        "-Python", sys.executable, "-LocalRoot", str(root), "-ExpectedSourceSha", "a" * 40,
        "-ExpectedConfigHash", "b" * 64, "-ExpectedImageId", "sha256:" + "c" * 64,
        "-ExpectedScopeHash", "d" * 64, "-ExpectedRuntimeSourceSha", "e" * 40,
        "-ExpectedObserverSha", "f" * 40, "-RuntimeProject", project], capture_output=True, text=True)


def test_offline_preview_lists_only_two_guarded_weekday_tasks(tmp_path):
    result = invoke(tmp_path)
    assert result.returncode == 0, result.stderr
    preview = json.loads(result.stdout)
    assert preview["mode"] == "PREVIEW"
    assert preview["system_timezone"] in {"China Standard Time", "Taipei Standard Time"}
    assert [(t["mode"], t["at"], t["enabled"]) for t in preview["tasks"]] == [
        ("before", "13:50", False), ("after", "17:51", False)]
    assert all("--expected-runtime-source-sha" in t["arguments"] for t in preview["tasks"])


def test_preview_rejects_injected_runtime_project(tmp_path):
    result = invoke(tmp_path, "etf-v1-0-16-eeeeeeee;whoami")
    assert result.returncode != 0
