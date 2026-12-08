"""Overwrite-latest display snapshot mirrors for local→remote sync.

Revision ID: i1b2c3d4e5f6
Revises: f0e1d2c3b4a5
Create Date: 2026-10-11
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "i1b2c3d4e5f6"
down_revision: str | None = "f0e1d2c3b4a5"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "display_snapshot_mirrors",
        sa.Column("slot_key", sa.String(length=32), primary_key=True),
        sa.Column("schema_version", sa.String(length=64), nullable=False),
        sa.Column("source_snapshot_id", sa.String(length=64), nullable=True),
        sa.Column("source_host", sa.String(length=64), nullable=False),
        sa.Column("source_label", sa.String(length=128), nullable=True),
        sa.Column("generated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("synced_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("freshness", sa.String(length=16), nullable=False),
        sa.Column("content_sha256", sa.String(length=64), nullable=False),
        sa.Column("byte_size", sa.Integer(), nullable=False),
        sa.Column("payload_json", sa.JSON(), nullable=False),
        sa.CheckConstraint(
            "freshness IN ('fresh', 'stale', 'missing', 'degraded', 'unknown')",
            name="ck_display_snapshot_mirrors_freshness",
        ),
        sa.CheckConstraint("slot_key = 'latest'", name="ck_display_snapshot_mirrors_slot_latest"),
        sa.CheckConstraint("byte_size >= 0", name="ck_display_snapshot_mirrors_byte_size"),
    )


def downgrade() -> None:
    op.drop_table("display_snapshot_mirrors")
