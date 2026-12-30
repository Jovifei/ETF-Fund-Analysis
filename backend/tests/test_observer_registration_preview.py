import base64
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parents[2] / "scripts" / "register_local_observer_tasks.ps1"


def select_powershell(platform):
    return shutil.which("powershell.exe" if platform == "win32" else "pwsh")


def test_portable_powershell_selector(monkeypatch):
    monkeypatch.setattr("shutil.which", lambda name: "/usr/bin/pwsh" if name == "pwsh" else None)
    assert select_powershell("linux") == "/usr/bin/pwsh"


@pytest.fixture(params=["native", "core-simulated"] if sys.platform == "win32" else ["core-simulated"])
def shell(request):
    native = request.param == "native"
    executable = select_powershell("win32" if native else "linux")
    if not executable:
        if os.environ.get("CI"):
            pytest.fail("PowerShell is required for observer preview validation in CI")
        pytest.skip("PowerShell executable unavailable")
    return executable, native


def invoke(root, shell, project="etf-v1-0-16-eeeeeeee", *, api_only=False):
    (root / ".local-live").touch()
    executable, native = shell
    args = [str(SCRIPT), "-Python", sys.executable, "-LocalRoot", str(root), "-ExpectedSourceSha", "a" * 40,
        "-ExpectedConfigHash", "b" * 64, "-ExpectedImageId", "sha256:" + "c" * 64,
        "-ExpectedScopeHash", "d" * 64, "-ExpectedRuntimeSourceSha", "e" * 40,
        "-ExpectedObserverSha", "f" * 40, "-RuntimeProject", project]
    if native:
        command = [executable, "-NoProfile", "-NonInteractive", "-File", *args]
        if api_only:
            command.append("-ApiOnly")
    else:
        # Linux reports IANA zone names; simulate the Windows timezone object
        # while exercising the real script, argument validation and preview.
        quote = lambda value: "'" + str(value).replace("'", "''") + "'"
        invocation = quote(args[0]) + " " + " ".join(
            args[index] + " " + quote(args[index + 1]) for index in range(1, len(args), 2))
        if api_only:
            invocation += " -ApiOnly"
        script = ("function Get-TimeZone { [pscustomobject]@{Id='China Standard Time'; "
                  "BaseUtcOffset=[TimeSpan]::FromHours(8); SupportsDaylightSavingTime=$false} }; & "
                  + invocation)
        encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
        command = [executable, "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded]
    return subprocess.run(command, capture_output=True, text=True)


def test_offline_preview_lists_only_two_guarded_weekday_tasks(tmp_path, shell):
    result = invoke(tmp_path, shell)
    assert result.returncode == 0, result.stderr
    preview = json.loads(result.stdout)
    assert preview["mode"] == "PREVIEW"
    assert preview["system_timezone"] in {"China Standard Time", "Taipei Standard Time"}
    assert [(t["mode"], t["at"], t["enabled"]) for t in preview["tasks"]] == [
        ("before", "13:50", False), ("after", "17:51", False)]
    assert all("--expected-runtime-source-sha" in t["arguments"] for t in preview["tasks"])


def test_preview_rejects_injected_runtime_project(tmp_path, shell):
    result = invoke(tmp_path, shell, "etf-v1-0-16-eeeeeeee;whoami")
    assert result.returncode != 0
    assert "Invalid fixed identity" in result.stderr


def test_single_api_observers_require_explicit_preview(tmp_path, shell):
    for single in (False, True):
        result = invoke(tmp_path, shell, api_only=single)
        assert result.returncode == 0
        preview = json.loads(result.stdout)
        assert preview["mode"] == "PREVIEW" and len(preview["tasks"]) == 2
        for task in preview["tasks"]:
            assert task["enabled"] is False
            assert ("--api-only" in task["arguments"].split()) == single
