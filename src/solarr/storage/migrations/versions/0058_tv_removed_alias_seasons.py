"""Keep the seasons a removed TV title alias stood for.

Revision ID: 0058_tv_removed_alias_seasons
Revises: 0057_tv_alias_scene_season

Titles removed before this revision keep no season: none was recorded. Plain
ADD COLUMNs, as in 0057, so the table keeps its triggers.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0058_tv_removed_alias_seasons"
down_revision: str | None = "0057_tv_alias_scene_season"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLE = "tv_removed_aliases"


def upgrade() -> None:
    op.add_column(_TABLE, sa.Column("season", sa.Integer(), nullable=True))
    op.add_column(_TABLE, sa.Column("scene_season", sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column(_TABLE, "scene_season")
    op.drop_column(_TABLE, "season")
