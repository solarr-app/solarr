"""Custom formats, their specifications, and per-profile scores.

Revision ID: 0006_custom_formats
Revises: 0005_quality_profiles
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0006_custom_formats"
down_revision: str | None = "0005_quality_profiles"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "custom_formats",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("format_key", sa.String(), nullable=False, unique=True),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
    )
    op.create_table(
        "custom_format_specifications",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "format_id",
            sa.Integer(),
            sa.ForeignKey("custom_formats.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("kind", sa.String(), nullable=False),
        sa.Column("parameters_json", sa.Text(), nullable=False),
        sa.Column("negate", sa.Boolean(), nullable=False),
        sa.Column("required", sa.Boolean(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.UniqueConstraint("format_id", "position"),
    )
    op.create_table(
        "quality_profile_format_scores",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "profile_id",
            sa.Integer(),
            sa.ForeignKey("quality_profiles.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("format_key", sa.String(), nullable=False),
        sa.Column("score", sa.Integer(), nullable=False),
        sa.UniqueConstraint("profile_id", "format_key"),
    )
    # Every existing profile predates custom formats, so its floor is "no
    # requirement" rather than a value the user chose.
    op.add_column(
        "quality_profiles",
        sa.Column("min_format_score", sa.Integer(), nullable=False, server_default="0"),
    )


def downgrade() -> None:
    op.drop_column("quality_profiles", "min_format_score")
    op.drop_table("quality_profile_format_scores")
    op.drop_table("custom_format_specifications")
    op.drop_table("custom_formats")
