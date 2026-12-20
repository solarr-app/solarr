"""Keep a connection's settings from before its plugin changed them.

Revision ID: 0059_plugin_configuration_history
Revises: 0058_tv_removed_alias_seasons

A plugin that raises its settings version converts stored settings at start;
the old ones are kept here so a rollback can restore them (ADR-0082).
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0059_plugin_configuration_history"
down_revision: str | None = "0058_tv_removed_alias_seasons"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "plugin_configuration_history",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "instance_id",
            sa.Integer(),
            sa.ForeignKey("plugin_instances.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("plugin_id", sa.String(), nullable=False),
        sa.Column("config_schema_version", sa.Integer(), nullable=False),
        sa.Column("configuration_json", sa.Text(), nullable=False),
        sa.Column("saved_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("instance_id", "plugin_id", "config_schema_version"),
    )


def downgrade() -> None:
    op.drop_table("plugin_configuration_history")
