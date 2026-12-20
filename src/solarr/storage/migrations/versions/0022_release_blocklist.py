"""Add the durable, target-scoped release blocklist (ADR-0046).

Revision ID: 0022_release_blocklist
Revises: 0021_search_operations
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0022_release_blocklist"
down_revision: str | None = "0021_search_operations"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "release_blocklist",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("owner", sa.String(), nullable=False),
        sa.Column("target_key", sa.String(), nullable=False),
        sa.Column("item_keys_json", sa.String(), nullable=False),
        sa.Column("title", sa.String(), nullable=False),
        sa.Column("protocol", sa.String(), nullable=False),
        sa.Column("indexer_key", sa.String(), nullable=True),
        sa.Column("size", sa.Integer(), nullable=True),
        sa.Column("info_hash", sa.String(), nullable=True),
        sa.Column("quality_definition_id", sa.String(), nullable=True),
        sa.Column("reason", sa.String(), nullable=False),
        sa.Column("acquisition_id", sa.Integer(), nullable=True),
        sa.Column("created", sa.DateTime(), nullable=False),
        sqlite_autoincrement=True,
    )
    op.create_index("ix_release_blocklist_target", "release_blocklist", ["owner", "target_key"])


def downgrade() -> None:
    op.drop_index("ix_release_blocklist_target", table_name="release_blocklist")
    op.drop_table("release_blocklist")
