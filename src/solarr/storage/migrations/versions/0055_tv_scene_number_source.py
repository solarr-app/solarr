"""Record scene numbering provenance and extrapolation on TV episodes (ADR-0080).

``scene_source`` distinguishes manually entered scene numbers (``manual``) from
TheXEM-populated ones (``thexem``) so refreshes preserve manual overrides.
``scene_unverified`` marks extrapolated TheXEM entries for newly airing episodes.
Existing scene rows were all entered manually before S4 and are backfilled to
``manual``.

Revision ID: 0055_tv_scene_number_source
Revises: 0054_library_summaries
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0055_tv_scene_number_source"
down_revision: str | None = "0054_library_summaries"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("tv_episodes", sa.Column("scene_source", sa.String(), nullable=True))
    op.add_column(
        "tv_episodes",
        sa.Column("scene_unverified", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.execute(
        "UPDATE tv_episodes SET scene_source = 'manual' "
        "WHERE scene_season IS NOT NULL OR scene_absolute IS NOT NULL"
    )


def downgrade() -> None:
    op.drop_column("tv_episodes", "scene_unverified")
    op.drop_column("tv_episodes", "scene_source")
