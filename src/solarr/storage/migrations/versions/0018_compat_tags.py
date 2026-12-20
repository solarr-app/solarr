"""Add durable compatibility tags.

Revision ID: 0018_compat_tags
Revises: 0017_history_recorded
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0018_compat_tags"
down_revision: str | None = "0017_history_recorded"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "compat_tags",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("surface", sa.String(), nullable=False),
        sa.Column("remote_id", sa.Integer(), nullable=False),
        sa.Column("label", sa.String(), nullable=False),
        sa.UniqueConstraint("surface", "remote_id"),
        sa.UniqueConstraint("surface", "label"),
    )


def downgrade() -> None:
    op.drop_table("compat_tags")
