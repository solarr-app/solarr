"""Host-owned quality profiles and their target assignments.

Revision ID: 0005_quality_profiles
Revises: 0004_compat_indexer_resources
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005_quality_profiles"
down_revision: str | None = "0004_compat_indexer_resources"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "quality_profiles",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("profile_key", sa.String(), nullable=False, unique=True),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("language", sa.String()),
    )
    op.create_table(
        "quality_profile_groups",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "profile_id",
            sa.Integer(),
            sa.ForeignKey("quality_profiles.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.UniqueConstraint("profile_id", "position"),
    )
    op.create_table(
        "quality_profile_group_items",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "group_id",
            sa.Integer(),
            sa.ForeignKey("quality_profile_groups.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("definition_id", sa.String(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.UniqueConstraint("group_id", "position"),
    )
    op.create_table(
        "target_quality_profiles",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("owner", sa.String(), nullable=False),
        sa.Column("target_key", sa.String(), nullable=False),
        sa.Column("profile_key", sa.String(), nullable=False),
        sa.UniqueConstraint("owner", "target_key"),
    )


def downgrade() -> None:
    op.drop_table("target_quality_profiles")
    op.drop_table("quality_profile_group_items")
    op.drop_table("quality_profile_groups")
    op.drop_table("quality_profiles")
