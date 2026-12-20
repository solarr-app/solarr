"""Store each movie's minimum availability for automatic acquisition.

Revision ID: 0033_movie_minimum_availability
Revises: 0032_item_file_added
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0033_movie_minimum_availability"
down_revision: str | None = "0032_item_file_added"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Existing movies take Radarr's default, ``released`` (ADR-0060); a
    # Radarr re-import restates each movie's own choice.
    with op.batch_alter_table("movie_targets") as batch:
        batch.add_column(
            sa.Column(
                "minimum_availability",
                sa.String(),
                nullable=False,
                server_default=sa.text("'released'"),
            )
        )


def downgrade() -> None:
    with op.batch_alter_table("movie_targets") as batch:
        batch.drop_column("minimum_availability")
