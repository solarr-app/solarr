"""Remember the series aliases a person removed.

A provider alias removed in the alias editor came back on the next metadata
refresh, which adds every title the provider lists. The removed titles are
kept per series so the refresh can pass over a provider title that normalizes
like one. Nothing is backfilled: no removal was recorded before.

The table is part of the series aggregate, so it carries the catalog
generation triggers (0038) like the other catalog tables.

Revision ID: 0047_tv_removed_aliases
Revises: 0046_acquisition_search_failure
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0047_tv_removed_aliases"
down_revision: str | None = "0046_acquisition_search_failure"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLE = "tv_removed_aliases"
_EVENTS = ("INSERT", "UPDATE", "DELETE")


def upgrade() -> None:
    op.create_table(
        _TABLE,
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "target_id",
            sa.Integer(),
            sa.ForeignKey("tv_targets.target_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("title", sa.String(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.UniqueConstraint("target_id", "position"),
    )
    for event in _EVENTS:
        op.execute(
            f"CREATE TRIGGER catalog_generation_{_TABLE}_{event.lower()} AFTER {event} "
            f"ON {_TABLE} BEGIN UPDATE catalog_generation SET generation = generation + 1 "
            "WHERE id = 1; END"
        )


def downgrade() -> None:
    for event in _EVENTS:
        op.execute(f"DROP TRIGGER IF EXISTS catalog_generation_{_TABLE}_{event.lower()}")
    op.drop_table(_TABLE)
