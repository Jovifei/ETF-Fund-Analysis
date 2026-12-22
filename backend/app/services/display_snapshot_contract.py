"""Additive display-snapshot sync contract (local compute → remote display).

Does not bump READ_MODEL_VERSION. Always research_only / non-actionable.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime
from typing import Any

DISPLAY_SNAPSHOT_SCHEMA_VERSION = "display-snapshot-v1"
DISPLAY_SNAPSHOT_SLOT_LATEST = "latest"
DEFAULT_MAX_BYTES = 2_000_000

_ALLOWED_FRESHNESS = frozenset({"fresh", "stale", "missing", "degraded", "unknown"})


class DisplaySnapshotContractError(ValueError):
    """Schema or policy violation for a display snapshot envelope."""


def _as_dict(value: Any, *, field: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise DisplaySnapshotContractError(f"{field} must be an object")
    return value


def _iso_or_none(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.isoformat()
    text = str(value).strip()
    return text or None


def content_sha256(payload: dict[str, Any]) -> str:
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def payload_byte_size(payload: dict[str, Any]) -> int:
    raw = json.dumps(payload, ensure_ascii=False, default=str, separators=(",", ":"))
    return len(raw.encode("utf-8"))


def slim_decision_board(board: dict[str, Any] | None) -> dict[str, Any]:
    """Keep display fields; drop nothing critical, but tolerate empty boards."""
    if not isinstance(board, dict):
        return {
            "snapshot_id": None,
            "generated_at": None,
            "freshness": "missing",
            "rows": [],
            "groups": {},
            "counts": {},
            "sector_timing": {},
            "research_only": True,
            "actionable": False,
        }
    sector = board.get("sector_timing") if isinstance(board.get("sector_timing"), dict) else {}
    return {
        "snapshot_id": board.get("snapshot_id"),
        "generated_at": _iso_or_none(board.get("generated_at")),
        "next_refresh_at": _iso_or_none(board.get("next_refresh_at")),
        "freshness": board.get("freshness") if board.get("freshness") in _ALLOWED_FRESHNESS else "unknown",
        "read_model_version": board.get("read_model_version"),
        "selected_forecast_horizon": board.get("selected_forecast_horizon", board.get("selected_horizon", 1)),
        "rows": board.get("rows") if isinstance(board.get("rows"), list) else [],
        "groups": board.get("groups") if isinstance(board.get("groups"), dict) else {},
        "counts": board.get("counts") if isinstance(board.get("counts"), dict) else {},
        "data_status": board.get("data_status") if isinstance(board.get("data_status"), dict) else {},
        "source_status": board.get("source_status") if isinstance(board.get("source_status"), dict) else {},
        "sector_timing": sector,
        "flow_share_contract": board.get("flow_share_contract"),
        "flow_share_changes_grade": bool(board.get("flow_share_changes_grade", False)),
        "research_only": True,
        "actionable": False,
        "automatic_orders": False,
    }


def build_display_snapshot_envelope(
    board_payload: dict[str, Any] | None,
    *,
    exported_at: datetime | str,
    source_host: str = "local_compute",
    source_label: str | None = None,
) -> dict[str, Any]:
    board = slim_decision_board(board_payload)
    sector = board.get("sector_timing") if isinstance(board.get("sector_timing"), dict) else {}
    digest = sector.get("digest") if isinstance(sector.get("digest"), dict) else {}
    freshness = board.get("freshness") if board.get("freshness") in _ALLOWED_FRESHNESS else "unknown"
    envelope: dict[str, Any] = {
        "schema_version": DISPLAY_SNAPSHOT_SCHEMA_VERSION,
        "slot_key": DISPLAY_SNAPSHOT_SLOT_LATEST,
        "source": {
            "host_role": source_host,
            "source_label": source_label,
            "exported_at": _iso_or_none(exported_at),
            "source_snapshot_id": board.get("snapshot_id"),
            "read_model_version": board.get("read_model_version"),
        },
        "freshness": freshness,
        "generated_at": board.get("generated_at"),
        "next_refresh_at": board.get("next_refresh_at"),
        "decision_board": board,
        "sector_timing": sector,
        "sector_timing_digest": digest,
        "research_only": True,
        "actionable": False,
        "calibration_status": "not_calibrated",
        "automatic_orders": False,
    }
    return envelope


def validate_display_snapshot_envelope(
    payload: Any,
    *,
    max_bytes: int = DEFAULT_MAX_BYTES,
) -> dict[str, Any]:
    data = _as_dict(payload, field="body")
    if data.get("schema_version") != DISPLAY_SNAPSHOT_SCHEMA_VERSION:
        raise DisplaySnapshotContractError(
            f"schema_version must be {DISPLAY_SNAPSHOT_SCHEMA_VERSION}"
        )
    slot = data.get("slot_key", DISPLAY_SNAPSHOT_SLOT_LATEST)
    if slot != DISPLAY_SNAPSHOT_SLOT_LATEST:
        raise DisplaySnapshotContractError("slot_key must be 'latest' in v1")
    freshness = data.get("freshness")
    if freshness not in _ALLOWED_FRESHNESS:
        raise DisplaySnapshotContractError("freshness is invalid")
    if data.get("actionable") is True:
        raise DisplaySnapshotContractError("actionable must remain false")
    if data.get("research_only") is False:
        raise DisplaySnapshotContractError("research_only must remain true")
    board = _as_dict(data.get("decision_board"), field="decision_board")
    if board.get("actionable") is True:
        raise DisplaySnapshotContractError("decision_board.actionable must remain false")
    source = data.get("source")
    if source is not None:
        _as_dict(source, field="source")
    size = payload_byte_size(data)
    if size > max_bytes:
        raise DisplaySnapshotContractError(f"payload exceeds max_bytes ({size} > {max_bytes})")
    # Defense in depth: normalize flags on a shallow copy.
    normalized = dict(data)
    normalized["slot_key"] = DISPLAY_SNAPSHOT_SLOT_LATEST
    normalized["research_only"] = True
    normalized["actionable"] = False
    normalized["automatic_orders"] = False
    normalized["calibration_status"] = "not_calibrated"
    board_copy = dict(board)
    board_copy["research_only"] = True
    board_copy["actionable"] = False
    board_copy["automatic_orders"] = False
    normalized["decision_board"] = board_copy
    if not isinstance(normalized.get("sector_timing"), dict):
        normalized["sector_timing"] = board_copy.get("sector_timing") or {}
    return normalized
