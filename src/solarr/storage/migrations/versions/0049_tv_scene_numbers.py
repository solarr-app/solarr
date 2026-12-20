"""Store the scene numbering a person enters per episode.

Upstream keeps ``SceneSeasonNumber``, ``SceneEpisodeNumber`` and
``SceneAbsoluteEpisodeNumber`` on each episode and matches a release by them
first. Each is nullable and nothing is backfilled: no scene numbering was
entered before. The episode table already carries the catalog generation
triggers (0038), so a change to them refreshes every cached TV module.

Revision ID: 0049_tv_scene_numbers
Revises: 0048_acquisition_import_failures
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0049_tv_scene_numbers"
down_revision: str | None = "0048_acquisition_import_failures"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_COLUMNS = ("scene_season", "scene_number", "scene_absolute")


def upgrade() -> None:
    # Plain ADD COLUMNs, as 0046: the episode table is never rebuilt for them.
    for column in _COLUMNS:
        op.add_column("tv_episodes", sa.Column(column, sa.Integer(), nullable=True))


def downgrade() -> None:
    for column in reversed(_COLUMNS):
        op.drop_column("tv_episodes", column)
