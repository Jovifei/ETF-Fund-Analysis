#!/usr/bin/env python3
"""Report published factor evidence from one accepted local-display bundle."""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import date, datetime
import json
import math
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.workspace.local_display_contract import verify_bundle_integrity
from app.workspace.bundle_identity import approved_identity
from app.workspace.shadow_client import _validate_receipt

# The rules below were reviewed at this exact producer commit. An unknown
# producer must be reviewed before its inputs are described.
REVIEWED_PRODUCER = "29fe6e3520d83cbd9a2b33e71cd86e21c16ef550"
SETTLEMENT_PRODUCER = "8caa13af530a1d9b5e58593b2710fef073d6cf8b"
REVIEWED_PRODUCERS = frozenset({REVIEWED_PRODUCER, SETTLEMENT_PRODUCER})
# PR #92 and the legacy audited batch use this same reviewed configuration.
REVIEWED_CONFIG_HASH = "9efe8845e2e26406de22b30b08d0697f3c52b979f6d3e06b7a1398bcca21285b"
BASE_GRADE_INPUTS = ["price_change", "volume", "ma", "macd", "kdj"]
DISPLAY_FIELDS = ["rsi", "td", "chan", "structure_v1", "structure_shadow",
                  "support_resistance", "theme_relative_strength", "forecasts"]
HORIZONS = ("1", "3", "7", "20", "60")


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


def read_json(path: Path, limit: int):
    path = path.absolute()
    if any(item.is_symlink() or (hasattr(item, "is_junction") and item.is_junction())
           for item in (path, *path.parents)):
        raise ValueError("linked input path")
    if not path.is_file() or path.stat().st_size > limit:
        raise ValueError("missing or oversized input")
    data = path.read_bytes()
    if len(data) > limit:
        raise ValueError("input exceeds size limit")
    return json.loads(data, object_pairs_hook=_unique)


def has_number(value):
    if type(value) not in (int, float):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:
        return False


def published_grade_inputs(row, detail):
    def object_field(source, key):
        value = source.get(key)
        return value if isinstance(value, dict) else {}

    def number(source, key):
        value = source.get(key)
        return value if has_number(value) else None

    volume, ma, macd, kdj = (object_field(row, field) for field in ("volume", "ma", "macd", "kdj"))
    values = object_field(detail, "indicator_values")
    j = number(kdj, "j")
    if j is not None:
        j_status = "valid"
    else:
        j_status = "missing" if kdj.get("j") is None else "invalid"
    result = {
        "return_1d": number(row, "return_1d"),
        "volume": {"kind": volume.get("kind"), "ratio": number(volume, "ratio")},
        "ma": {"kind": ma.get("kind"), **{key: number(values, key) for key in ("ma5", "ma10", "ma20", "ma30")}},
        "macd": {"kind": macd.get("kind"), "dif": number(macd, "dif"), "dea": number(macd, "dea"),
                 "hist": number(values, "macd_hist")},
        "kdj": {"kind": kdj.get("kind"), "k": number(kdj, "k"), "d": number(kdj, "d"),
                "j": j, "j_status": j_status,
                "death": kdj["death"] if type(kdj.get("death")) is bool else None},
    }
    for name in ("volume", "ma", "macd", "kdj"):
        kind = result[name]["kind"]
        if not isinstance(kind, str) or not re.fullmatch(r"[a-z_]{1,32}", kind):
            result[name]["kind"] = None
    return result


def compare_date(value, target):
    if not value or not target:
        return "unknown"
    try:
        actual_date = date.fromisoformat(value)
        target_date = date.fromisoformat(target)
    except (TypeError, ValueError):
        return "invalid"
    if actual_date == target_date:
        return "matches_target"
    return "before_target" if actual_date < target_date else "after_target"


def forecast_evidence(value):
    expected = value.get("expected_return")
    status = value.get("calibration_status")
    reason = value.get("unavailable_reason") or value.get("reason") or value.get("status")
    return {
        "expected_return": expected if has_number(expected) else None,
        "calibration_status": status if isinstance(status, str) and status else "unknown",
        "missing_reason": None if has_number(expected) else (reason if isinstance(reason, str) and reason else "unknown"),
    }


def inspect(bundle, receipt, expected_producer):
    if expected_producer not in REVIEWED_PRODUCERS:
        raise ValueError("producer rules are not reviewed")
    if not isinstance(bundle, dict) or not isinstance(bundle.get("manifest"), dict):
        raise ValueError("missing manifest")
    manifest = bundle["manifest"]
    if manifest.get("code_sha") != expected_producer:
        raise ValueError("producer identity mismatch")
    config_hash = manifest.get("config_hash")
    if config_hash != REVIEWED_CONFIG_HASH or not approved_identity(expected_producer, config_hash):
        raise ValueError("producer configuration is not registered and reviewed")
    try:
        captured = datetime.fromisoformat(manifest["generated_at"])
    except (KeyError, ValueError, TypeError) as error:
        raise ValueError("invalid capture timestamp") from error
    if captured.tzinfo is None or captured.utcoffset() is None:
        raise ValueError("capture timezone required")
    if not verify_bundle_integrity(bundle, now=captured):
        raise ValueError("bundle integrity failed")
    _validate_receipt(receipt, manifest, "local-display-v2")
    received = datetime.fromisoformat(receipt["received_at"])
    if received < captured:
        raise ValueError("receipt precedes batch")
    overview = bundle.get("parts", {}).get("overview", {})
    rows = overview.get("rows")
    universe = manifest.get("universe")
    if overview.get("contains_mock") is not False:
        raise ValueError("non-mock origin not established")
    if not isinstance(rows, list) or len(rows) != 34 or not isinstance(universe, list) or len(universe) != 34:
        raise ValueError("34 instrument rows required")
    if not all(isinstance(row, dict) and isinstance(row.get("ts_code"), str)
               and re.fullmatch(r"[0-9]{6}[.](?:SH|SZ|BJ)", row["ts_code"]) for row in rows):
        raise ValueError("invalid instrument row")
    codes = [row["ts_code"] for row in rows]
    if len(set(codes)) != 34 or len(set(universe)) != 34 or set(codes) != set(universe):
        raise ValueError("batch universe mismatch")

    output_rows = []
    details = bundle.get("parts", {}).get("details", {})
    target_date = overview.get("target_trade_date")
    snapshot_id = overview.get("snapshot_id")
    if expected_producer == SETTLEMENT_PRODUCER:
        try:
            canonical_date = date.fromisoformat(target_date).isoformat()
        except (ValueError, TypeError) as error:
            raise ValueError("invalid target trade date") from error
        if target_date != canonical_date:
            raise ValueError("invalid target trade date")
        if (
            not isinstance(snapshot_id, str) or not snapshot_id.strip()
            or not isinstance(details, dict) or set(details) != set(codes)
            or any(not isinstance(detail, dict)
                   or detail.get("snapshot_id") != snapshot_id
                   or detail.get("target_trade_date") != target_date
                   for detail in details.values())
        ):
            raise ValueError("current producer requires 34 same-batch details")

    for row in rows:
        if not isinstance(row.get("grade"), str) or not isinstance(row.get("grade_reason"), str):
            raise ValueError("grade evidence missing")
        shadow = row.get("structure_shadow")
        forecasts = row.get("forecasts")
        detail = details.get(row["ts_code"]) if isinstance(details, dict) else None
        detail = detail if isinstance(detail, dict) else {}
        returns = row.get("returns")
        inputs = published_grade_inputs(row, detail)
        missing = ["price_change"] if inputs["return_1d"] is None else []
        missing.extend(key for key in ("volume", "ma", "macd", "kdj") if inputs[key]["kind"] in (None, "unknown"))
        if inputs["kdj"]["j"] is None:
            missing.append("kdj.j")
        indicator_hash = detail.get("indicator_input_hash")
        indicator_version = detail.get("indicator_version")
        output_rows.append({
            "ts_code": row["ts_code"],
            "name": row.get("name"),
            "grade": row["grade"],
            "grade_base": row.get("grade_base"),
            "grade_final": row.get("grade_final"),
            "grade_reason": row["grade_reason"],
            "published_grade_inputs": inputs,
            "grade_inputs_missing": missing,
            "indicator_input_hash": indicator_hash if isinstance(indicator_hash, str) and re.fullmatch(r"[a-f0-9]{64}", indicator_hash) else None,
            "indicator_version": indicator_version if isinstance(indicator_version, str) and re.fullmatch(r"[A-Za-z0-9_.-]{1,96}", indicator_version) else None,
            "returns_as_of_date": returns.get("as_of_date") if isinstance(returns, dict) else None,
            "indicator_as_of_date": detail.get("indicator_as_of"),
            "daily_as_of_date": detail.get("daily_as_of"),
            "detail_target_trade_date": detail.get("target_trade_date"),
            "date_comparison": {
                "daily": compare_date(detail.get("daily_as_of"), target_date),
                "indicator": compare_date(detail.get("indicator_as_of"), target_date),
                "detail_target": compare_date(detail.get("target_trade_date"), target_date),
            },
            "qualification": row.get("qualification"),
            "research_only": row.get("research_only"),
            "actionable": row.get("actionable"),
            "structure_adjustment": row.get("adjustment"),
            "structure_shadow_changes_live_grade": shadow.get("changes_live_grade") if isinstance(shadow, dict) else None,
            "published_fields_present": [key for key in DISPLAY_FIELDS
                                         if isinstance(row.get(key), (dict, list)) and bool(row[key])],
            "forecast_numeric_horizons": [horizon for horizon in HORIZONS
                                          if isinstance(forecasts, dict)
                                          and isinstance(forecasts.get(horizon), dict)
                                          and has_number(forecasts[horizon].get("expected_return"))],
            "forecasts": {
                horizon: forecast_evidence(value)
                for horizon in HORIZONS
                for value in [forecasts.get(horizon) if isinstance(forecasts, dict) and isinstance(forecasts.get(horizon), dict) else {}]
            },
        })

    coverage = {}
    for horizon in HORIZONS:
        values = [(row.get("forecasts") or {}).get(horizon, {}) if isinstance(row.get("forecasts"), dict) else {}
                  for row in rows]
        values = [value if isinstance(value, dict) else {} for value in values]
        coverage[horizon] = {
            "with_expected_return": sum(has_number(value.get("expected_return")) for value in values),
            "calibration_status": dict(Counter(str(value.get("calibration_status") or "unknown") for value in values)),
        }
    return {
        "producer_sha": expected_producer,
        "config_hash": manifest["config_hash"],
        "contract_version": manifest["contract_version"],
        "sequence": manifest["sequence"],
        "bundle_id": receipt["bundle_id"],
        "receipt_status": receipt["status"],
        "generated_at": manifest["generated_at"],
        "target_trade_date": overview.get("target_trade_date"),
        "research_only": overview.get("research_only"),
        "actionable": overview.get("actionable"),
        "base_grade_inputs": BASE_GRADE_INPUTS,
        "display_or_research_fields": DISPLAY_FIELDS,
        "structure_scope": "the reviewed producer can apply a bounded structure adjustment; the published reason and adjustment are the evidence for each row",
        "attribution_scope": "published reasons are preserved; field presence does not prove an individual factor caused a grade",
        "date_scope": "comparisons report published dates, not proof of same-day calculation or source qualification",
        "grade_input_scope": "published overview and detail fields are an evidence summary; they do not independently reproduce grading or authenticate the indicator input hash",
        "receipt_scope": "receipt fields and bundle hashes match; original transport authentication is not established by these files",
        "forecast_coverage": coverage,
        "rows": output_rows,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", required=True, type=Path)
    parser.add_argument("--receipt", required=True, type=Path)
    parser.add_argument("--producer-sha", required=True)
    args = parser.parse_args()
    try:
        result = inspect(read_json(args.bundle, 64 * 1024 * 1024),
                         read_json(args.receipt, 4096), args.producer_sha)
    except (OSError, ValueError, TypeError, KeyError, RecursionError) as error:
        print(f"无法核验输入：{type(error).__name__}", file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False, allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
