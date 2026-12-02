from datetime import datetime, timedelta, timezone
import copy
import json
import subprocess
import sys
from pathlib import Path

import pytest

from app.workspace.local_display_contract import compute_parts_hashes, verify_bundle_integrity
from app.workspace.shadow_bundle import digest

ROOT = Path(__file__).resolve().parents[2]
PRODUCER = "29fe6e3520d83cbd9a2b33e71cd86e21c16ef550"


def package():
    now = datetime.now(timezone.utc)
    codes = [f"{510000 + index:06d}.SH" for index in range(34)]
    rows = [{"ts_code": code, "name": "合成ETF", "grade": "观望", "grade_base": "观望",
             "grade_final": "观望", "grade_reason": "synthetic", "qualification": "UNKNOWN",
             "research_only": True, "actionable": False, "macd": {"dif": 1, "dea": 2},
             "rsi": {"value": 47}, "structure_shadow": {"score": 0.1, "changes_live_grade": False},
             "forecasts": {"1": {"expected_return": 0.1, "calibration_status": "not_calibrated"}}}
            for code in codes]
    parts = {"overview": {"rows": rows, "generated_at": now.isoformat(), "contains_mock": False,
                          "target_trade_date": now.date().isoformat(), "snapshot_id": "synthetic",
                          "actionable": False, "research_only": True},
             "details": {}, "charts": {}, "sectors": {"sectors": []}}
    manifest = {"contract_version": "local-display-v2", "code_sha": PRODUCER, "config_hash": "b" * 64,
                "sequence": 12345, "generated_at": now.isoformat(),
                "expires_at": (now + timedelta(hours=1)).isoformat(), "actionable": False,
                "data_origin": "local_research", "universe": codes, "parts_hashes": compute_parts_hashes(parts)}
    value = {"manifest": manifest, "parts": parts}
    assert verify_bundle_integrity(value)
    identity = digest(manifest)
    receipt = {"bundle_id": identity, "manifest_hash": identity, "sequence": 12345,
               "status": "accepted", "received_at": (now + timedelta(minutes=1)).isoformat()}
    return value, receipt


def invoke(tmp_path, value, receipt):
    bundle = tmp_path / "bundle.json"
    acknowledgment = tmp_path / "receipt.json"
    bundle.write_text(json.dumps(value), encoding="utf8")
    acknowledgment.write_text(json.dumps(receipt), encoding="utf8")
    return subprocess.run([sys.executable, str(ROOT / "scripts" / "inspect_accepted_factors.py"),
                           "--bundle", str(bundle), "--receipt", str(acknowledgment),
                           "--producer-sha", PRODUCER], text=True, capture_output=True)


def test_reports_34_actual_grades_without_inventing_factor_attribution(tmp_path):
    value, receipt = package()
    result = invoke(tmp_path, value, receipt)
    assert result.returncode == 0, result.stderr
    report = json.loads(result.stdout)
    assert report["producer_sha"] == PRODUCER and report["sequence"] == 12345
    assert len(report["rows"]) == 34 and report["rows"][0]["grade_reason"] == "synthetic"
    assert report["forecast_coverage"]["1"]["with_expected_return"] == 34
    assert report["forecast_coverage"]["3"]["with_expected_return"] == 0
    assert "rsi" not in report["base_grade_inputs"]
    assert "rsi" in report["display_or_research_fields"]
    assert report["rows"][0]["structure_shadow_changes_live_grade"] is False


@pytest.mark.parametrize("change", ["wrong_sequence", "wrong_hash", "not_accepted", "unknown_producer",
                                    "duplicate_code", "mock"])
def test_rejects_untrusted_or_mismatched_input(tmp_path, change):
    value, receipt = package()
    if change == "wrong_sequence":
        receipt["sequence"] += 1
    elif change == "wrong_hash":
        receipt["bundle_id"] = "0" * 64
    elif change == "not_accepted":
        receipt["status"] = "failed"
    elif change == "unknown_producer":
        value["manifest"]["code_sha"] = "c" * 40
        receipt["bundle_id"] = receipt["manifest_hash"] = digest(value["manifest"])
    elif change == "duplicate_code":
        value["parts"]["overview"]["rows"][1]["ts_code"] = value["parts"]["overview"]["rows"][0]["ts_code"]
        value["manifest"]["parts_hashes"] = compute_parts_hashes(value["parts"])
        receipt["bundle_id"] = receipt["manifest_hash"] = digest(value["manifest"])
    else:
        value["parts"]["overview"]["contains_mock"] = True
        value["manifest"]["parts_hashes"] = compute_parts_hashes(value["parts"])
        receipt["bundle_id"] = receipt["manifest_hash"] = digest(value["manifest"])
    assert invoke(tmp_path, value, receipt).returncode != 0
