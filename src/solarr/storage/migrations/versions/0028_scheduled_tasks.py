"""Add scheduled host tasks and the search sweep's per-item backoff.

Revision ID: 0028_scheduled_tasks
Revises: 0027_host_settings
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0028_scheduled_tasks"
down_revision: str | None = "0027_host_settings"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "scheduled_tasks",
        sa.Column("task_key", sa.String(), primary_key=True),
        sa.Column("last_started", sa.DateTime(), nullable=False),
        sa.Column("last_finished", sa.DateTime(), nullable=True),
        sa.Column("last_summary", sa.Text(), nullable=False),
    )
    op.create_table(
        "search_sweep_items",
        sa.Column("owner", sa.String(), primary_key=True),
        sa.Column("target_key", sa.String(), primary_key=True),
        sa.Column("item_key", sa.String(), primary_key=True),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("last_searched", sa.DateTime(), nullable=False),
        sa.Column("next_due", sa.DateTime(), nullable=False),
        sa.Column("dated", sa.Date(), nullable=True),
    )


def downgrade() -> None:
    op.drop_table("search_sweep_items")
    op.drop_table("scheduled_tasks")
