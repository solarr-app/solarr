"""Scope a custom format to the media kinds it judges.

One host serves both compatibility surfaces, and a guide format each
application defines differently (TRaSH's ``LQ`` lists 101 release groups for
Radarr and 31 for Sonarr) was one stored format, rewritten by whichever
surface synced last. A format now names the kinds it judges. Every existing
format keeps judging every kind: the empty value.

Revision ID: 0050_custom_format_kinds
Revises: 0049_tv_scene_numbers
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0050_custom_format_kinds"
down_revision: str | None = "0049_tv_scene_numbers"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "custom_formats",
        sa.Column("media_kinds", sa.String(), nullable=False, server_default=""),
    )


def downgrade() -> None:
    op.drop_column("custom_formats", "media_kinds")
