#!/usr/bin/env python3
"""Report published factor evidence from one accepted local-display bundle."""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime
import json
import math
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.workspace.local_display_contract import verify_bundle_integrity
from app.workspace.shadow_client import _validate_receipt

# The rules below were reviewed at this exact producer commit. An unknown
# producer must be reviewed before its inputs are described.
REVIEWED_PRODUCER = "29fe6e3520d83cbd9a2b33e71cd86e21c16ef550"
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
    return type(value) in (int, float) and math.isfinite(value)


def inspect(bundle, receipt, expected_producer):
    if expected_producer != REVIEWED_PRODUCER:
        raise ValueError("producer rules are not reviewed")
    if not isinstance(bundle, dict) or not isinstance(bundle.get("manifest"), dict):
        raise ValueError("missing manifest")
    manifest = bundle["manifest"]
    if manifest.get("code_sha") != expected_producer:
        raise ValueError("producer identity mismatch")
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
    for row in rows:
        if not isinstance(row.get("grade"), str) or not isinstance(row.get("grade_reason"), str):
            raise ValueError("grade evidence missing")
        shadow = row.get("structure_shadow")
        forecasts = row.get("forecasts")
        output_rows.append({
            "ts_code": row["ts_code"],
            "name": row.get("name"),
            "grade": row["grade"],
            "grade_base": row.get("grade_base"),
            "grade_final": row.get("grade_final"),
            "grade_reason": row["grade_reason"],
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
