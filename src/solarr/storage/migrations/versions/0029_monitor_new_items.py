"""Store each target's monitoring of newly discovered item groups.

Revision ID: 0029_monitor_new_items
Revises: 0028_scheduled_tasks
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0029_monitor_new_items"
down_revision: str | None = "0028_scheduled_tasks"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Sonarr's default for a series added without a choice is "all".
    with op.batch_alter_table("target_details") as batch:
        batch.add_column(
            sa.Column(
                "monitor_new_items", sa.Boolean(), nullable=False, server_default=sa.text("1")
            )
        )


def downgrade() -> None:
    with op.batch_alter_table("target_details") as batch:
        batch.drop_column("monitor_new_items")
