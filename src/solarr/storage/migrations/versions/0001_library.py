"""Create the Phase 1B library schema.

Revision ID: 0001_library
Revises:
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0001_library"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "library_targets",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("owner", sa.String(), nullable=False),
        sa.Column("target_key", sa.String(), nullable=False),
        sa.UniqueConstraint("owner", "target_key"),
    )
    op.create_table(
        "media_items",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("target_id", sa.Integer(), nullable=False),
        sa.Column("item_key", sa.String(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["target_id"], ["library_targets.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("target_id", "item_key"),
    )
    op.create_table(
        "movie_targets",
        sa.Column("target_id", sa.Integer(), primary_key=True),
        sa.Column("title", sa.String(), nullable=False),
        sa.Column("year", sa.Integer()),
        sa.Column("tmdb_id", sa.Integer()),
        sa.Column("imdb_id", sa.String()),
        sa.ForeignKeyConstraint(["target_id"], ["library_targets.id"], ondelete="CASCADE"),
    )
    op.create_table(
        "movie_title_aliases",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("target_id", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["target_id"], ["movie_targets.target_id"], ondelete="CASCADE"),
        sa.UniqueConstraint("target_id", "position"),
    )
    op.create_table(
        "movie_editions",
        sa.Column("item_id", sa.Integer(), primary_key=True),
        sa.Column("is_default", sa.Boolean(), nullable=False),
        sa.ForeignKeyConstraint(["item_id"], ["media_items.id"], ondelete="CASCADE"),
    )
    op.create_table(
        "movie_edition_aliases",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("item_id", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["item_id"], ["movie_editions.item_id"], ondelete="CASCADE"),
        sa.UniqueConstraint("item_id", "position"),
    )
    op.create_table(
        "tv_targets",
        sa.Column("target_id", sa.Integer(), primary_key=True),
        sa.Column("title", sa.String(), nullable=False),
        sa.Column("preferred_shape", sa.String()),
        sa.ForeignKeyConstraint(["target_id"], ["library_targets.id"], ondelete="CASCADE"),
    )
    op.create_table(
        "tv_title_aliases",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("target_id", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(), nullable=False),
        sa.Column("season", sa.Integer()),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["target_id"], ["tv_targets.target_id"], ondelete="CASCADE"),
        sa.UniqueConstraint("target_id", "position"),
    )
    op.create_table(
        "tv_episodes",
        sa.Column("item_id", sa.Integer(), primary_key=True),
        sa.Column("season", sa.Integer(), nullable=False),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("air_date", sa.Date()),
        sa.Column("daily_part", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["item_id"], ["media_items.id"], ondelete="CASCADE"),
    )
    op.create_table(
        "tv_absolute_locators",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("item_id", sa.Integer(), nullable=False),
        sa.Column("number", sa.String(), nullable=False),
        sa.Column("is_special", sa.Boolean(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["item_id"], ["tv_episodes.item_id"], ondelete="CASCADE"),
        sa.UniqueConstraint("item_id", "is_special", "position"),
    )


def downgrade() -> None:
    for table in (
        "tv_absolute_locators",
        "tv_episodes",
        "tv_title_aliases",
        "tv_targets",
        "movie_edition_aliases",
        "movie_editions",
        "movie_title_aliases",
        "movie_targets",
        "media_items",
        "library_targets",
    ):
        op.drop_table(table)
