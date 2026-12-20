"""Keep what a removed acquisition was about, for its history (ADR-0046).

``acquisition_history`` carries only an acquisition id, so removing a queue
entry left its rows naming neither title nor release and dropped them from the
title's own history. Removal now records the target, items and release here in
the same transaction. Nothing is backfilled: an entry removed before this
migration left nothing to read.

Revision ID: 0052_removed_acquisitions
Revises: 0051_target_revisions
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0052_removed_acquisitions"
down_revision: str | None = "0051_target_revisions"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "removed_acquisitions",
        sa.Column("acquisition_id", sa.Integer(), primary_key=True, autoincrement=False),
        sa.Column("owner", sa.String(), nullable=False),
        sa.Column("target_key", sa.String(), nullable=False),
        sa.Column("item_keys_json", sa.Text(), nullable=False),
        sa.Column("query", sa.String(), nullable=False),
        sa.Column("quality_definition_id", sa.String(), nullable=True),
        sa.Column("format_score", sa.Integer(), nullable=False),
        sa.Column("release_title", sa.String(), nullable=True),
    )
    op.create_index(
        "ix_removed_acquisitions_target", "removed_acquisitions", ["owner", "target_key"]
    )


def downgrade() -> None:
    op.drop_index("ix_removed_acquisitions_target", table_name="removed_acquisitions")
    op.drop_table("removed_acquisitions")
