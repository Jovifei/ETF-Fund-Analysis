"""Overwrite-latest display snapshot mirror (remote display side)."""
from __future__ import annotations

from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models import DisplaySnapshotMirror, EventLog
from app.services.display_snapshot_contract import (
    DISPLAY_SNAPSHOT_SCHEMA_VERSION,
    DISPLAY_SNAPSHOT_SLOT_LATEST,
    DisplaySnapshotContractError,
    build_display_snapshot_envelope,
    content_sha256,
    payload_byte_size,
    validate_display_snapshot_envelope,
)
from app.services.event_service import emit_event


class DisplaySnapshotService:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def build_from_board(
        self,
        board_payload: dict[str, Any] | None,
        *,
        exported_at: datetime | None = None,
        source_host: str = "local_compute",
        source_label: str | None = None,
    ) -> dict[str, Any]:
        now = exported_at or datetime.now(tz=ZoneInfo(self.settings.timezone_name))
        return build_display_snapshot_envelope(
            board_payload,
            exported_at=now,
            source_host=source_host,
            source_label=source_label,
        )

    def upsert_latest(self, db: Session, payload: dict[str, Any]) -> dict[str, Any]:
        max_bytes = int(getattr(self.settings, "display_snapshot_max_bytes", 2_000_000))
        try:
            envelope = validate_display_snapshot_envelope(payload, max_bytes=max_bytes)
        except DisplaySnapshotContractError:
            raise
        now = datetime.now(tz=ZoneInfo(self.settings.timezone_name))
        digest = content_sha256(envelope)
        size = payload_byte_size(envelope)
        source = envelope.get("source") if isinstance(envelope.get("source"), dict) else {}
        board = envelope.get("decision_board") if isinstance(envelope.get("decision_board"), dict) else {}
        generated_raw = envelope.get("generated_at") or board.get("generated_at")
        generated_at = _parse_dt(generated_raw, fallback=now)

        existing = db.get(DisplaySnapshotMirror, DISPLAY_SNAPSHOT_SLOT_LATEST)
        if existing is None:
            row = DisplaySnapshotMirror(
                slot_key=DISPLAY_SNAPSHOT_SLOT_LATEST,
                schema_version=DISPLAY_SNAPSHOT_SCHEMA_VERSION,
                source_snapshot_id=_str_or_none(source.get("source_snapshot_id") or board.get("snapshot_id")),
                source_host=_str_or_none(source.get("host_role")) or "local_compute",
                source_label=_str_or_none(source.get("source_label")),
                generated_at=generated_at,
                synced_at=now,
                freshness=str(envelope.get("freshness") or "unknown"),
                content_sha256=digest,
                byte_size=size,
                payload_json=envelope,
            )
            db.add(row)
            action = "created"
        else:
            existing.schema_version = DISPLAY_SNAPSHOT_SCHEMA_VERSION
            existing.source_snapshot_id = _str_or_none(
                source.get("source_snapshot_id") or board.get("snapshot_id")
            )
            existing.source_host = _str_or_none(source.get("host_role")) or existing.source_host
            existing.source_label = _str_or_none(source.get("source_label"))
            existing.generated_at = generated_at
            existing.synced_at = now
            existing.freshness = str(envelope.get("freshness") or "unknown")
            existing.content_sha256 = digest
            existing.byte_size = size
            existing.payload_json = envelope
            action = "overwritten"
            row = existing

        emit_event(
            db,
            "display_snapshot_synced",
            {
                "action": action,
                "slot_key": DISPLAY_SNAPSHOT_SLOT_LATEST,
                "content_sha256": digest,
                "byte_size": size,
                "source_snapshot_id": row.source_snapshot_id,
                "freshness": row.freshness,
                "research_only": True,
                "actionable": False,
            },
        )
        db.flush()
        return {
            "ok": True,
            "action": action,
            "slot_key": row.slot_key,
            "synced_at": row.synced_at.isoformat(),
            "generated_at": row.generated_at.isoformat() if row.generated_at else None,
            "freshness": row.freshness,
            "content_sha256": row.content_sha256,
            "byte_size": row.byte_size,
            "source_snapshot_id": row.source_snapshot_id,
            "research_only": True,
            "actionable": False,
            "row_count": db.scalar(select(func.count()).select_from(DisplaySnapshotMirror)) or 0,
        }

    def read_latest(self, db: Session) -> dict[str, Any] | None:
        row = db.get(DisplaySnapshotMirror, DISPLAY_SNAPSHOT_SLOT_LATEST)
        if row is None:
            return None
        payload = dict(row.payload_json or {})
        payload["_mirror"] = {
            "slot_key": row.slot_key,
            "synced_at": row.synced_at.isoformat() if row.synced_at else None,
            "generated_at": row.generated_at.isoformat() if row.generated_at else None,
            "freshness": row.freshness,
            "content_sha256": row.content_sha256,
            "byte_size": row.byte_size,
            "source_host": row.source_host,
            "source_label": row.source_label,
            "source_snapshot_id": row.source_snapshot_id,
            "schema_version": row.schema_version,
            "research_only": True,
            "actionable": False,
        }
        payload["research_only"] = True
        payload["actionable"] = False
        return payload


def _str_or_none(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _parse_dt(value: Any, *, fallback: datetime) -> datetime:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=fallback.tzinfo)
    if isinstance(value, str) and value.strip():
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
            return parsed if parsed.tzinfo else parsed.replace(tzinfo=fallback.tzinfo)
        except ValueError:
            return fallback
    return fallback
