"""The durable acquisition queue and its append-only history.

Revision ID: 0007_acquisitions
Revises: 0006_custom_formats
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0007_acquisitions"
down_revision: str | None = "0006_custom_formats"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _child(name: str, *columns: sa.Column[str]) -> None:
    op.create_table(
        name,
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "acquisition_id",
            sa.Integer(),
            sa.ForeignKey("acquisitions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        *columns,
        sa.Column("position", sa.Integer(), nullable=False),
        sa.UniqueConstraint("acquisition_id", "position"),
    )


def upgrade() -> None:
    op.create_table(
        "acquisitions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("owner", sa.String(), nullable=False),
        sa.Column("target_key", sa.String(), nullable=False),
        sa.Column("state", sa.String(), nullable=False),
        sa.Column("query", sa.String(), nullable=False),
        sa.Column("message", sa.String(), nullable=False),
        sa.Column("profile_key", sa.String(), nullable=False),
        sa.Column("quality_definition_id", sa.String(), nullable=True),
        sa.Column("format_score", sa.Integer(), nullable=False),
        sa.Column("release_title", sa.String(), nullable=True),
        sa.Column("release_download_url", sa.String(), nullable=True),
        sa.Column("release_info_url", sa.String(), nullable=True),
        sa.Column("release_size", sa.Integer(), nullable=True),
        sa.Column("release_seeders", sa.Integer(), nullable=True),
        sa.Column("release_protocol", sa.String(), nullable=True),
        sa.Column("indexer_key", sa.String(), nullable=True),
        sa.Column("download_client_key", sa.String(), nullable=True),
        sa.Column("handle", sa.String(), nullable=True),
        sa.Column("layout", sa.String(), nullable=True),
    )
    _child("acquisition_items", sa.Column("item_key", sa.String(), nullable=False))
    _child(
        "acquisition_rejections",
        sa.Column("title", sa.String(), nullable=False),
        sa.Column("indexer_key", sa.String(), nullable=False),
        sa.Column("reason", sa.String(), nullable=False),
    )
    _child("acquisition_matched_formats", sa.Column("format_key", sa.String(), nullable=False))
    _child("acquisition_files", sa.Column("path", sa.String(), nullable=False))
    # No foreign key and no cascade: history outlives the queue entry it
    # describes, which is the whole point of keeping it separate.
    op.create_table(
        "acquisition_history",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("acquisition_id", sa.Integer(), nullable=False),
        sa.Column("state", sa.String(), nullable=False),
        sa.Column("message", sa.String(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("acquisition_history")
    op.drop_table("acquisition_files")
    op.drop_table("acquisition_matched_formats")
    op.drop_table("acquisition_rejections")
    op.drop_table("acquisition_items")
    op.drop_table("acquisitions")
