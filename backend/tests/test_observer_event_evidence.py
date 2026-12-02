import importlib.util
import json
import subprocess
import sys
from copy import deepcopy
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location("event_evidence", Path(__file__).parents[2] / "scripts" / "verify_observer_task_events.py")
verifier = importlib.util.module_from_spec(spec)
spec.loader.exec_module(verifier)


def sample():
    task = r"\ETF-Local-Cadence-Observe-Before-V2"
    instance = "a2324095-830c-4d42-bb1f-11f888444777"
    def event(number, second, **extras):
        return {"id": number, "task": task, "instance": instance,
                "at": f"2026-12-03T13:50:{second:02d}+08:00", **extras}
    return {"log_enabled": True, "session": "2026-12-03", "mode": "before",
            "events": [event(107, 0), event(100, 1), event(200, 2), event(201, 8, result_code=0), event(102, 9)],
            "attempts": [{"mode": "before", "session": "2026-12-03", "state": "CAPTURED",
                          "started_at": "2026-12-03T13:50:03+08:00", "finished_at": "2026-12-03T13:50:07+08:00"}]}


def test_unique_scheduled_instance_can_only_be_correlated_by_time():
    result = verifier.verify(sample())
    assert result == {"state": "CORROBORATED", "reason": "time_correlation_only"}


@pytest.mark.parametrize("change", [
    lambda x: x.update(log_enabled=False),
    lambda x: x["events"].pop(),
    lambda x: x["events"][0].update(id=110),
    lambda x: x["events"][1].update(instance="c2324095-830c-4d42-bb1f-11f888444777"),
    lambda x: x["events"][3].pop("result_code"),
    lambda x: x["events"][3].update(result_code=1),
    lambda x: x["events"].append(deepcopy(x["events"][0])),
    lambda x: x["attempts"].append(deepcopy(x["attempts"][0])),
    lambda x: x["attempts"][0].update(started_at="2026-12-03T13:49:03+08:00"),
    lambda x: x["events"][0].update(at="2026-12-03T13:49:59+08:00"),
    lambda x: x["events"][0].update(user_context="must not be accepted"),
    lambda x: x["events"][1].update(task=r"\different-task"),
    lambda x: x["events"][1].update(at="2026-12-03T13:50:01"),
    lambda x: x["attempts"][0].pop("started_at"),
    lambda x: x["events"][3].update(at="2026-12-03T13:50:06+08:00"),
])
def test_disabled_missing_manual_failed_or_ambiguous_history_cannot_pass(change):
    data = sample()
    change(data)
    assert verifier.verify(data)["state"] != "CORROBORATED"


def test_after_uses_1751_shanghai_and_utc_represents_same_instants():
    data = sample()
    data.update(mode="after")
    for event in data["events"]:
        event["task"] = r"\ETF-Local-Cadence-Observe-After-V2"
        event["at"] = event["at"].replace("13:50:", "09:51:").replace("+08:00", "+00:00")
    attempt = data["attempts"][0]
    attempt.update(mode="after", state="PASS")
    attempt["started_at"] = attempt["started_at"].replace("13:50:", "17:51:")
    attempt["finished_at"] = attempt["finished_at"].replace("13:50:", "17:51:")
    assert verifier.verify(data)["state"] == "CORROBORATED"
    data["events"][0]["at"] = "2026-12-03T09:50:59+00:00"
    assert verifier.verify(data)["state"] == "NOT_PROVEN"


def test_cli_outputs_only_correlation_status_and_rejects_duplicate_json_keys(tmp_path):
    source = tmp_path / "events.json"
    source.write_text(json.dumps(sample()), encoding="utf-8")
    command = [sys.executable, str(Path(verifier.__file__)), str(source)]
    result = subprocess.run(command, capture_output=True, text=True)
    assert result.returncode == 0
    assert json.loads(result.stdout) == {"state": "CORROBORATED", "reason": "time_correlation_only"}
    assert "a2324095" not in result.stdout and "ETF-Local" not in result.stdout
    source.write_text('{"log_enabled":false,"log_enabled":true}', encoding="utf-8")
    result = subprocess.run(command, capture_output=True, text=True)
    assert result.returncode != 0
    assert json.loads(result.stdout)["state"] == "NOT_PROVEN"
