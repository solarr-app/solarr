"""Store each account's interface preferences document (ADR-0062).

Revision ID: 0035_user_interface_preferences
Revises: 0034_rejection_category
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0035_user_interface_preferences"
down_revision: str | None = "0034_rejection_category"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # No row means the built-in defaults, so existing accounts need no backfill.
    op.create_table(
        "user_interface_preferences",
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("document", sa.Text(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("user_interface_preferences")
