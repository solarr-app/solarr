"""Store provider-neutral target metadata.

Revision ID: 0016_target_metadata
Revises: 0015_jobs
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0016_target_metadata"
down_revision: str | None = "0015_jobs"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "target_metadata",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("owner", sa.String(), nullable=False),
        sa.Column("target_key", sa.String(), nullable=False),
        sa.Column("provider_instance_key", sa.String(), nullable=False),
        sa.Column("refreshed", sa.DateTime(), nullable=False),
        sa.Column("result_json", sa.Text(), nullable=False),
        sa.UniqueConstraint("owner", "target_key"),
    )


def downgrade() -> None:
    op.drop_table("target_metadata")
