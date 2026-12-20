"""Add each plugin instance's failure back-off.

Revision ID: 0030_provider_status
Revises: 0029_monitor_new_items
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0030_provider_status"
down_revision: str | None = "0029_monitor_new_items"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # A new table only: every existing instance starts healthy, as Sonarr's
    # status rows are created on an instance's first failure.
    op.create_table(
        "provider_status",
        sa.Column("kind", sa.String(), primary_key=True),
        sa.Column("instance_key", sa.String(), primary_key=True),
        sa.Column("escalation_level", sa.Integer(), nullable=False),
        sa.Column("initial_failure", sa.DateTime(), nullable=True),
        sa.Column("most_recent_failure", sa.DateTime(), nullable=True),
        sa.Column("disabled_until", sa.DateTime(), nullable=True),
    )


def downgrade() -> None:
    op.drop_table("provider_status")
