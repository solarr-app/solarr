"""Discriminate durable plugin instances by contract kind.

Revision ID: 0003_plugin_instance_kind
Revises: 0002_plugin_instances
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003_plugin_instance_kind"
down_revision: str | None = "0002_plugin_instances"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("plugin_instances") as batch:
        batch.add_column(sa.Column("kind", sa.String(), nullable=False, server_default="indexer"))


def downgrade() -> None:
    with op.batch_alter_table("plugin_instances") as batch:
        batch.drop_column("kind")
