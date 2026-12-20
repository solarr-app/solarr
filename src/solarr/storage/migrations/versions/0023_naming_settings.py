"""Add configurable naming settings.

Revision ID: 0023_naming_settings
Revises: 0022_release_blocklist

The table starts empty: every setting with no row renders with its media
module's default, and the defaults are the names imports used before naming
was configurable (ADR-0050), so an upgraded install names its next import
exactly as it named its last.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0023_naming_settings"
down_revision: str | None = "0022_release_blocklist"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "naming_settings",
        sa.Column("owner", sa.String(), primary_key=True),
        sa.Column("setting_key", sa.String(), primary_key=True),
        sa.Column("value", sa.Text(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("naming_settings")
