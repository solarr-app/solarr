"""Add durable review-only cleanup scans.

Revision ID: 0025_cleanup_review
Revises: 0024_file_organization
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0025_cleanup_review"
down_revision: str | None = "0024_file_organization"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "cleanup_scans",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("instance_key", sa.String(), nullable=False),
        sa.Column("age_days", sa.Integer(), nullable=False),
        sa.Column("state", sa.String(), nullable=False),
        sa.Column(
            "job_id",
            sa.Integer(),
            sa.ForeignKey("jobs.id", ondelete="CASCADE"),
            nullable=False,
            unique=True,
        ),
        sa.Column("created", sa.DateTime(), nullable=False),
        sa.Column("completed", sa.DateTime()),
        sa.Column("expires_at", sa.DateTime()),
        sa.Column("user_count", sa.Integer(), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("row_count", sa.Integer(), nullable=False),
        sa.Column("configuration_identity", sa.String(), nullable=False),
    )
    op.create_index("ix_cleanup_scans_created", "cleanup_scans", ["created"])
    op.create_table(
        "cleanup_candidates",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "scan_id",
            sa.String(),
            sa.ForeignKey("cleanup_scans.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("owner", sa.String(), nullable=False),
        sa.Column("target_key", sa.String(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("preset", sa.String(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("match_reason", sa.Text(), nullable=False),
        sa.Column("external_id", sa.String()),
        sa.Column("added_at", sa.DateTime()),
        sa.Column("age_days", sa.Integer()),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("file_count", sa.Integer(), nullable=False),
        sa.Column("inventory_identity", sa.String(), nullable=False),
        sa.UniqueConstraint("scan_id", "owner", "target_key"),
    )
    op.create_index("ix_cleanup_candidates_scan", "cleanup_candidates", ["scan_id", "position"])
    op.create_table(
        "cleanup_exclusions",
        sa.Column("owner", sa.String(), primary_key=True),
        sa.Column("target_key", sa.String(), primary_key=True),
    )


def downgrade() -> None:
    op.drop_table("cleanup_exclusions")
    op.drop_index("ix_cleanup_candidates_scan", table_name="cleanup_candidates")
    op.drop_table("cleanup_candidates")
    op.drop_index("ix_cleanup_scans_created", table_name="cleanup_scans")
    op.drop_table("cleanup_scans")
