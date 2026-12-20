"""Persist configured plugin instances.

Revision ID: 0002_plugin_instances
Revises: 0001_library
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002_plugin_instances"
down_revision: str | None = "0001_library"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "plugin_instances",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("instance_key", sa.String(), nullable=False, unique=True),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("plugin_id", sa.String(), nullable=False),
        sa.Column("config_schema_version", sa.Integer(), nullable=False),
        sa.Column("configuration_json", sa.Text(), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("provenance", sa.String()),
    )


def downgrade() -> None:
    op.drop_table("plugin_instances")
