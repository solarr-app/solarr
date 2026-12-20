"""Store each series' origin country for its country-qualified title.

Revision ID: 0031_series_origin_country
Revises: 0030_provider_status
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0031_series_origin_country"
down_revision: str | None = "0030_provider_status"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # No backfill: no stored metadata document recorded a country before
    # this revision, so an existing series learns it on its next refresh.
    with op.batch_alter_table("tv_targets") as batch:
        batch.add_column(sa.Column("original_country", sa.String(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("tv_targets") as batch:
        batch.drop_column("original_country")
