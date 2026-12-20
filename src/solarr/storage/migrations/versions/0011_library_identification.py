"""Series external ids, root folders, target details, and item monitoring.

Revision ID: 0011_library_identification
Revises: 0010_compat_resource_ids
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0011_library_identification"
down_revision: str | None = "0010_compat_resource_ids"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TV_COLUMNS = ("tvdb_id", "tmdb_id", "imdb_id")


def upgrade() -> None:
    # Purely additive: an existing library keeps every row it has and answers
    # NULL for what it was never told (ADR-0026 Decision 1). There is nothing
    # to backfill — no upstream fact for these fields exists in a 0010 database.
    op.add_column("tv_targets", sa.Column("tvdb_id", sa.Integer(), nullable=True))
    op.add_column("tv_targets", sa.Column("tmdb_id", sa.Integer(), nullable=True))
    op.add_column("tv_targets", sa.Column("imdb_id", sa.String(), nullable=True))

    op.create_table(
        "root_folders",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("folder_key", sa.String(), nullable=False, unique=True),
        sa.Column("path", sa.String(), nullable=False, unique=True),
    )
    op.create_table(
        "target_details",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("owner", sa.String(), nullable=False),
        sa.Column("target_key", sa.String(), nullable=False),
        sa.Column("path", sa.String(), nullable=True),
        sa.Column("monitored", sa.Boolean(), nullable=False),
        sa.Column("added", sa.DateTime(), nullable=True),
        sa.Column("root_folder_key", sa.String(), nullable=True),
        sa.ForeignKeyConstraint(
            ["root_folder_key"], ["root_folders.folder_key"], ondelete="SET NULL"
        ),
        sa.UniqueConstraint("owner", "target_key"),
    )
    op.create_table(
        "item_monitoring",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("owner", sa.String(), nullable=False),
        sa.Column("target_key", sa.String(), nullable=False),
        sa.Column("item_key", sa.String(), nullable=False),
        sa.Column("monitored", sa.Boolean(), nullable=False),
        sa.UniqueConstraint("owner", "target_key", "item_key"),
    )


def downgrade() -> None:
    op.drop_table("item_monitoring")
    op.drop_table("target_details")
    op.drop_table("root_folders")
    for column in _TV_COLUMNS:
        op.drop_column("tv_targets", column)
