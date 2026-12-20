"""Add durable search operations and active transfer ownership.

Revision ID: 0021_search_operations
Revises: 0020_native_tags
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0021_search_operations"
down_revision: str | None = "0020_native_tags"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table(
        "acquisitions",
        recreate="always",
        table_kwargs={"sqlite_autoincrement": True},
    ) as batch:
        batch.add_column(sa.Column("superseded_by", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("superseded_at", sa.DateTime(), nullable=True))
        batch.add_column(sa.Column("superseded_reason", sa.String(), nullable=True))
    op.create_table(
        "active_transfers",
        sa.Column("download_client_key", sa.String(), primary_key=True),
        sa.Column("handle", sa.String(), primary_key=True),
        sa.Column(
            "acquisition_id",
            sa.Integer(),
            sa.ForeignKey("acquisitions.id", ondelete="CASCADE"),
            nullable=False,
            unique=True,
        ),
    )
    op.create_table(
        "search_operations",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column(
            "job_id",
            sa.Integer(),
            sa.ForeignKey("jobs.id", ondelete="CASCADE"),
            nullable=False,
            unique=True,
        ),
        sa.Column("owner", sa.String(), nullable=False),
        sa.Column("target_key", sa.String(), nullable=False),
        sa.Column("category", sa.String(), nullable=False),
        sa.Column("item_keys_json", sa.String(), nullable=False),
        sa.Column("phase", sa.String(), nullable=False),
        sa.Column("generation", sa.Integer(), nullable=False),
        sa.Column("deadline", sa.DateTime(), nullable=False),
        sa.Column("cancel_requested", sa.Boolean(), nullable=False),
        sa.Column("acquisition_id", sa.Integer(), nullable=True),
        sa.Column("reused", sa.Boolean(), nullable=False),
        sa.Column("outcome", sa.String(), nullable=False),
        sa.Column("late_acquisition_id", sa.Integer(), nullable=True),
    )
    op.create_index(
        "ix_search_operations_target",
        "search_operations",
        ["owner", "target_key", "job_id"],
    )
    op.create_index(
        "ix_search_operations_deadline",
        "search_operations",
        ["deadline"],
    )
    op.create_table(
        "search_reservations",
        sa.Column("owner", sa.String(), primary_key=True),
        sa.Column("target_key", sa.String(), primary_key=True),
        sa.Column("item_key", sa.String(), primary_key=True),
        sa.Column(
            "operation_id",
            sa.String(),
            sa.ForeignKey("search_operations.id", ondelete="CASCADE"),
            nullable=False,
        ),
    )
    op.create_index(
        "ix_search_reservations_operation_id",
        "search_reservations",
        ["operation_id"],
    )


def downgrade() -> None:
    op.drop_table("search_reservations")
    op.drop_index("ix_search_operations_deadline", table_name="search_operations")
    op.drop_index("ix_search_operations_target", table_name="search_operations")
    op.drop_table("search_operations")
    op.drop_table("active_transfers")
    with op.batch_alter_table("acquisitions") as batch:
        batch.drop_column("superseded_reason")
        batch.drop_column("superseded_at")
        batch.drop_column("superseded_by")
