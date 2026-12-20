"""Add durable managed-file organization manifests.

Revision ID: 0024_file_organization
Revises: 0023_naming_settings
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0024_file_organization"
down_revision: str | None = "0023_naming_settings"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "file_organization_operations",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("owner", sa.String(), nullable=False),
        sa.Column("target_key", sa.String(), nullable=False),
        sa.Column("target_path", sa.Text(), nullable=False),
        sa.Column("root_key", sa.String(), nullable=False),
        sa.Column("root_path", sa.Text(), nullable=False),
        sa.Column("state", sa.String(), nullable=False),
        sa.Column("job_id", sa.Integer(), sa.ForeignKey("jobs.id", ondelete="SET NULL")),
        sa.Column("created", sa.DateTime(), nullable=False),
        sa.Column("selected_entry_ids_json", sa.Text(), nullable=False),
    )
    op.create_index(
        "ix_file_organization_target",
        "file_organization_operations",
        ["owner", "target_key", "created"],
    )
    op.create_table(
        "file_organization_entries",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column(
            "operation_id",
            sa.String(),
            sa.ForeignKey("file_organization_operations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("item_keys_json", sa.Text(), nullable=False),
        sa.Column("item_labels_json", sa.Text(), nullable=False),
        sa.Column("item_file_ids_json", sa.Text(), nullable=False),
        sa.Column("records_json", sa.Text(), nullable=False),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("destination", sa.Text()),
        sa.Column("source_device", sa.Integer()),
        sa.Column("source_inode", sa.Integer()),
        sa.Column("source_size", sa.Integer()),
        sa.Column("source_mtime_ns", sa.Integer()),
        sa.Column("phase", sa.String(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
    )
    op.create_index(
        "ix_file_organization_entries_operation",
        "file_organization_entries",
        ["operation_id", "position"],
    )


def downgrade() -> None:
    op.drop_index("ix_file_organization_entries_operation", table_name="file_organization_entries")
    op.drop_table("file_organization_entries")
    op.drop_index("ix_file_organization_target", table_name="file_organization_operations")
    op.drop_table("file_organization_operations")
