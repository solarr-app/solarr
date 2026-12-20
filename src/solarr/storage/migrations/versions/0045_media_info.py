"""Keep what ffprobe read from each managed file (ADR-0070).

One row per file path, with the size and modification time it was read at,
so a changed file reads as unanalysed. Nothing is backfilled: the scheduled
analysis pass reads existing libraries.

Revision ID: 0045_media_info
Revises: 0044_series_year_episode_titles
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0045_media_info"
down_revision: str | None = "0044_series_year_episode_titles"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "media_info",
        sa.Column("path", sa.String(), primary_key=True),
        sa.Column("size", sa.Integer(), nullable=False),
        sa.Column("mtime_ns", sa.Integer(), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("analysed_at", sa.DateTime(), nullable=False),
        sa.Column("facts_json", sa.Text(), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
    )


def downgrade() -> None:
    op.drop_table("media_info")
