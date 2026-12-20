"""Item file state and the profile's cutoff terms.

Revision ID: 0008_item_files
Revises: 0007_acquisitions
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0008_item_files"
down_revision: str | None = "0007_acquisitions"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "item_files",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("owner", sa.String(), nullable=False),
        sa.Column("target_key", sa.String(), nullable=False),
        sa.Column("item_key", sa.String(), nullable=False),
        sa.Column("path", sa.String(), nullable=False),
        sa.Column("quality_definition_id", sa.String(), nullable=False),
        sa.Column("revision_version", sa.Integer(), nullable=False),
        sa.Column("revision_real", sa.Integer(), nullable=False),
        sa.Column("revision_is_repack", sa.Boolean(), nullable=False),
        sa.Column("size", sa.Integer(), nullable=True),
        sa.Column("format_score", sa.Integer(), nullable=False),
        sa.Column("release_title", sa.String(), nullable=False),
        sa.Column("acquisition_id", sa.String(), nullable=True),
        sa.UniqueConstraint("owner", "target_key", "item_key"),
    )
    # An existing profile named no cutoff, so its cutoff is "the best quality
    # it allows" and upgrading stays permitted, which is what it did before.
    op.add_column("quality_profiles", sa.Column("cutoff", sa.String(), nullable=True))
    op.add_column(
        "quality_profiles",
        sa.Column("cutoff_format_score", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "quality_profiles",
        sa.Column("upgrade_allowed", sa.Boolean(), nullable=False, server_default=sa.true()),
    )


def downgrade() -> None:
    op.drop_column("quality_profiles", "upgrade_allowed")
    op.drop_column("quality_profiles", "cutoff_format_score")
    op.drop_column("quality_profiles", "cutoff")
    op.drop_table("item_files")
