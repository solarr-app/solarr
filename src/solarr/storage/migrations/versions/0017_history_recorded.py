"""Record when each acquisition transition happened.

Revision ID: 0017_history_recorded
Revises: 0016_target_metadata
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0017_history_recorded"
down_revision: str | None = "0016_target_metadata"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Nullable, with no server default and no backfill. History is append-only:
    # the rows already in the table were written by a host that never looked at
    # a clock, and stamping them now — with the migration's own time, or with
    # anything derived from their order — would answer "when did this happen?"
    # with a number nobody measured. They stay unknown, which is the truth.
    op.add_column(
        "acquisition_history",
        sa.Column("recorded", sa.DateTime(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("acquisition_history", "recorded")
