"""Record which gate refused each rejected release.

Revision ID: 0034_rejection_category
Revises: 0033_movie_minimum_availability
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0034_rejection_category"
down_revision: str | None = "0033_movie_minimum_availability"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Refusals recorded before categories existed keep their reason and read
    # as ``other``; nothing parses the English reason to guess one.
    with op.batch_alter_table("acquisition_rejections") as batch:
        batch.add_column(
            sa.Column("category", sa.String(), nullable=False, server_default=sa.text("'other'"))
        )


def downgrade() -> None:
    with op.batch_alter_table("acquisition_rejections") as batch:
        batch.drop_column("category")
