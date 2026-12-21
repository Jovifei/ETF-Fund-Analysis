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
NEW_PRODUCER = "8caa13af530a1d9b5e58593b2710fef073d6cf8b"
CONFIG_HASH = "9efe8845e2e26406de22b30b08d0697f3c52b979f6d3e06b7a1398bcca21285b"


def package(producer=PRODUCER, config_hash=CONFIG_HASH):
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
    if producer == NEW_PRODUCER:
        parts["details"] = {
            code: {"snapshot_id": "synthetic", "target_trade_date": parts["overview"]["target_trade_date"]}
            for code in codes
        }
    manifest = {"contract_version": "local-display-v2", "code_sha": producer, "config_hash": config_hash,
                "sequence": 12345, "generated_at": now.isoformat(),
                "expires_at": (now + timedelta(hours=1)).isoformat(), "actionable": False,
                "data_origin": "local_research", "universe": codes, "parts_hashes": compute_parts_hashes(parts)}
    value = {"manifest": manifest, "parts": parts}
    assert verify_bundle_integrity(value)
    identity = digest(manifest)
    receipt = {"bundle_id": identity, "manifest_hash": identity, "sequence": 12345,
               "status": "accepted", "received_at": (now + timedelta(minutes=1)).isoformat()}
    return value, receipt


def invoke(tmp_path, value, receipt, producer=PRODUCER):
    bundle = tmp_path / "bundle.json"
    acknowledgment = tmp_path / "receipt.json"
    bundle.write_text(json.dumps(value), encoding="utf8")
    acknowledgment.write_text(json.dumps(receipt), encoding="utf8")
    return subprocess.run([sys.executable, str(ROOT / "scripts" / "inspect_accepted_factors.py"),
                           "--bundle", str(bundle), "--receipt", str(acknowledgment),
                           "--producer-sha", producer], text=True, capture_output=True)


def test_registered_new_producer_reports_real_metadata_and_missing_horizons(tmp_path):
    value, receipt = package(NEW_PRODUCER)
    row = value["parts"]["overview"]["rows"][0]
    row["returns"] = {"as_of_date": "2026-12-04", "target_trade_date": "2026-12-04"}
    target = value["parts"]["overview"]["target_trade_date"]
    value["parts"]["details"][row["ts_code"]].update(indicator_as_of="2026-01-01", daily_as_of=target)
    row["forecasts"]["3"] = {"expected_return": None, "calibration_status": "not_calibrated", "unavailable_reason": "forecast_snapshot_missing"}
    row["forecasts"]["7"] = {"expected_return": None, "status": "unavailable"}
    value["manifest"]["parts_hashes"] = compute_parts_hashes(value["parts"])
    receipt["bundle_id"] = receipt["manifest_hash"] = digest(value["manifest"])
    result = invoke(tmp_path, value, receipt, NEW_PRODUCER)
    assert result.returncode == 0, result.stderr
    report = json.loads(result.stdout)
    assert report["producer_sha"] == NEW_PRODUCER
    assert report["config_hash"] == CONFIG_HASH
    assert report["contract_version"] == "local-display-v2"
    assert report["rows"][0]["returns_as_of_date"] == "2026-12-04"
    assert report["rows"][0]["indicator_as_of_date"] == "2026-01-01"
    assert report["rows"][0]["daily_as_of_date"] == target
    assert report["rows"][0]["date_comparison"] == {"daily": "matches_target", "indicator": "before_target", "detail_target": "matches_target"}
    assert report["rows"][1]["date_comparison"]["daily"] == "unknown"
    assert report["rows"][0]["forecasts"]["3"] == {"expected_return": None, "calibration_status": "not_calibrated", "missing_reason": "forecast_snapshot_missing"}
    assert report["rows"][0]["forecasts"]["7"]["missing_reason"] == "unavailable"
    assert report["rows"][0]["forecasts"]["20"] == {"expected_return": None, "calibration_status": "unknown", "missing_reason": "unknown"}
    assert "does not prove" in report["attribution_scope"]


@pytest.mark.parametrize("producer", [PRODUCER, NEW_PRODUCER])
def test_rejects_unregistered_producer_configuration(tmp_path, producer):
    value, receipt = package(producer, "b" * 64)
    assert invoke(tmp_path, value, receipt, producer).returncode != 0


def test_rejects_reviewed_producer_when_manifest_claims_different_producer(tmp_path):
    value, receipt = package(NEW_PRODUCER)
    assert invoke(tmp_path, value, receipt, PRODUCER).returncode != 0


def test_date_comparison_does_not_treat_missing_or_malformed_as_current():
    import runpy
    module = runpy.run_path(str(ROOT / "scripts" / "inspect_accepted_factors.py"))
    compare = module["compare_date"]
    assert compare("2026-12-04", "2026-12-04") == "matches_target"
    assert compare("2026-12-03", "2026-12-04") == "before_target"
    assert compare("2026-12-05", "2026-12-04") == "after_target"
    assert compare(None, "2026-12-04") == "unknown"
    assert compare("2026-99-99", "2026-12-04") == "invalid"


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


def test_input_summary_uses_whitelisted_values_from_each_row(tmp_path):
    value, receipt = package(NEW_PRODUCER)
    first, second = value["parts"]["overview"]["rows"][:2]
    first.update(return_1d=0.02, volume={"kind": "expand", "ratio": 1.6}, ma={"kind": "bull"},
                 kdj={"k": 55, "d": 50, "j": 65, "death": False}, private_position={"shares": 123})
    second["return_1d"] = -0.03
    value["parts"]["details"][first["ts_code"]].update(
        indicator_input_hash="a" * 64, indicator_version="fixture-v1",
        indicator_values={"ma5": 1.2, "ma20": 1.1, "macd_hist": 0.1, "private": 42},
    )
    value["manifest"]["parts_hashes"] = compute_parts_hashes(value["parts"])
    receipt["bundle_id"] = receipt["manifest_hash"] = digest(value["manifest"])
    run = invoke(tmp_path, value, receipt, NEW_PRODUCER)
    assert run.returncode == 0, run.stderr
    first_result, second_result = json.loads(run.stdout)["rows"][:2]
    inputs = first_result["published_grade_inputs"]
    assert inputs["return_1d"] == 0.02 and second_result["published_grade_inputs"]["return_1d"] == -0.03
    assert inputs["volume"] == {"kind": "expand", "ratio": 1.6}
    assert inputs["ma"] == {"kind": "bull", "ma5": 1.2, "ma10": None, "ma20": 1.1, "ma30": None}
    assert inputs["macd"]["hist"] == 0.1 and inputs["kdj"]["death"] is False
    assert first_result["indicator_input_hash"] == "a" * 64
    assert first_result["indicator_version"] == "fixture-v1"
    assert second_result["indicator_input_hash"] is None
    assert "volume" in second_result["grade_inputs_missing"]
    assert "private" not in json.dumps(first_result)


@pytest.mark.parametrize(
    ("j_field", "value", "status"),
    [
        ({}, None, "missing"),
        ({"j": None}, None, "missing"),
        ({"j": True}, None, "invalid"),
        ({"j": "0"}, None, "invalid"),
        ({"j": 10**400}, None, "invalid"),
        ({"j": 0}, 0, "valid"),
        ({"j": -5.5}, -5.5, "valid"),
    ],
)
def test_audit_reports_kdj_j_even_when_the_kind_is_available(j_field, value, status):
    from scripts.inspect_accepted_factors import inspect

    bundle, receipt = package(NEW_PRODUCER)
    row = bundle["parts"]["overview"]["rows"][0]
    row["kdj"] = {"kind": "healthy", "k": 55, "d": 50, "death": False, **j_field}
    bundle["manifest"]["parts_hashes"] = compute_parts_hashes(bundle["parts"])
    receipt["bundle_id"] = receipt["manifest_hash"] = digest(bundle["manifest"])
    original = copy.deepcopy(bundle)
    report = inspect(bundle, receipt, NEW_PRODUCER)
    result = report["rows"][0]
    assert ("kdj.j" in result["grade_inputs_missing"]) == (status != "valid")
    assert result["published_grade_inputs"]["kdj"]["j"] == value
    assert result["published_grade_inputs"]["kdj"]["j_status"] == status
    assert result["grade_reason"] == row["grade_reason"]
    assert result["grade_base"] == row["grade_base"]
    assert result["grade_final"] == row["grade_final"]
    assert bundle == original
    assert digest(bundle["manifest"]) == receipt["manifest_hash"]


@pytest.mark.parametrize("j", [float("nan"), float("inf"), float("-inf")], ids=["nan", "inf", "negative-inf"])
def test_nonfinite_kdj_j_is_invalid_and_breaks_bundle_integrity(j):
    from scripts.inspect_accepted_factors import inspect, published_grade_inputs

    bundle, receipt = package(NEW_PRODUCER)
    row = bundle["parts"]["overview"]["rows"][0]
    row["kdj"] = {"kind": "healthy", "j": j}
    evidence = published_grade_inputs(row, {})["kdj"]
    assert evidence["j"] is None and evidence["j_status"] == "invalid"
    with pytest.raises(ValueError, match="bundle integrity failed"):
        inspect(bundle, receipt, NEW_PRODUCER)


@pytest.mark.parametrize("producer", [NEW_PRODUCER[:7], "0" * 40])
def test_rejects_short_or_unreviewed_producer_argument(producer):
    from scripts.inspect_accepted_factors import inspect

    bundle, receipt = package(NEW_PRODUCER)
    with pytest.raises(ValueError, match="producer rules are not reviewed"):
        inspect(bundle, receipt, producer)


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


@pytest.mark.parametrize("change", ["missing_detail", "other_snapshot", "other_trade_date", "invalid_overview_date"])
def test_rejects_incomplete_or_cross_batch_details_from_new_producer(tmp_path, change):
    value, receipt = package(NEW_PRODUCER)
    parts = value["parts"]
    code = parts["overview"]["rows"][0]["ts_code"]
    if change == "missing_detail":
        del parts["details"][code]
    elif change == "other_snapshot":
        parts["details"][code]["snapshot_id"] = "other"
    elif change == "other_trade_date":
        parts["details"][code]["target_trade_date"] = "2026-01-01"
    else:
        parts["overview"]["target_trade_date"] = "2026-99-01"
        for detail in parts["details"].values():
            detail["target_trade_date"] = "2026-99-01"
    value["manifest"]["parts_hashes"] = compute_parts_hashes(parts)
    receipt["bundle_id"] = receipt["manifest_hash"] = digest(value["manifest"])
    result = invoke(tmp_path, value, receipt, NEW_PRODUCER)
    assert result.returncode != 0
    assert result.stderr.strip() == "无法核验输入：ValueError"
