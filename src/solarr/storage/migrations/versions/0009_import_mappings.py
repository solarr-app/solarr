"""Upstream import mappings.

Revision ID: 0009_import_mappings
Revises: 0008_item_files
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0009_import_mappings"
down_revision: str | None = "0008_item_files"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "import_mappings",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("source", sa.String(), nullable=False),
        sa.Column("source_kind", sa.String(), nullable=False),
        sa.Column("source_id", sa.Integer(), nullable=False),
        sa.Column("native_key", sa.String(), nullable=False),
        sa.UniqueConstraint("source", "source_kind", "source_id"),
    )


def downgrade() -> None:
    op.drop_table("import_mappings")
