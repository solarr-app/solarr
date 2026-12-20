"""Per-surface quality size limits, and the profile's minimum upgrade increase.

Revision ID: 0013_quality_surface
Revises: 0012_compat_quality_profile_ids
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0013_quality_surface"
down_revision: str | None = "0012_compat_quality_profile_ids"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Upstream's own default, and what the pre-column behaviour already meant: an
# upgrade had to be strictly better, which is an increase of at least one
# (ADR-0028 Decision 7). Backfilling anything else would change how existing
# profiles behave.
_DEFAULT_MINIMUM_UPGRADE = 1


def upgrade() -> None:
    # Added with a server default so the existing rows get the value without a
    # second UPDATE, then left in place: SQLite cannot drop a column default
    # without rebuilding the table, and a default of 1 is the truth about this
    # column anyway.
    op.add_column(
        "quality_profiles",
        sa.Column(
            "min_upgrade_format_score",
            sa.Integer(),
            nullable=False,
            server_default=sa.text(str(_DEFAULT_MINIMUM_UPGRADE)),
        ),
    )
    # Nothing is seeded here. An empty table means every quality answers the
    # generated asset's captured upstream default (ADR-0028 Decision 3), so
    # seeding those same values would only make a never-configured host
    # indistinguishable from one configured to upstream's defaults.
    op.create_table(
        "compat_quality_sizes",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("surface", sa.String(), nullable=False),
        sa.Column("quality_id", sa.Integer(), nullable=False),
        sa.Column("min_size", sa.Float(), nullable=False),
        sa.Column("max_size", sa.Float(), nullable=True),
        sa.Column("preferred_size", sa.Float(), nullable=True),
        sa.UniqueConstraint("surface", "quality_id"),
    )


def downgrade() -> None:
    op.drop_table("compat_quality_sizes")
    op.drop_column("quality_profiles", "min_upgrade_format_score")
