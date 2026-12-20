"""Hold the season a TV title alias' releases number its TVDB season as.

Revision ID: 0057_tv_alias_scene_season
Revises: 0056_item_files_path_index

A plain ADD COLUMN, not a batch rebuild: the table carries the revision and
catalog-generation triggers, which a rebuild would drop.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0057_tv_alias_scene_season"
down_revision: str | None = "0056_item_files_path_index"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("tv_title_aliases", sa.Column("scene_season", sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column("tv_title_aliases", "scene_season")
