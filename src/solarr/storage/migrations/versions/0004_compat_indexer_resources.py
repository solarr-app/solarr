"""Durable indexer resources owned by the compatibility surfaces.

Revision ID: 0004_compat_indexer_resources
Revises: 0003_plugin_instance_kind
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004_compat_indexer_resources"
down_revision: str | None = "0003_plugin_instance_kind"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "compat_indexer_resources",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("surface", sa.String(), nullable=False),
        sa.Column("remote_id", sa.Integer(), nullable=False),
        sa.Column("instance_key", sa.String(), nullable=False, unique=True),
        sa.Column("document_json", sa.Text(), nullable=False),
        sa.UniqueConstraint("surface", "remote_id"),
    )


def downgrade() -> None:
    op.drop_table("compat_indexer_resources")
