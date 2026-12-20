"""Count stored-metadata changes so decoded summaries can be reused.

The Library and the Calendar decode every title's stored provider document on
each read. A second row of ``catalog_generation``, advanced by triggers on
``target_metadata``, tells a reader whether the summaries it decoded last are
still what is stored, whichever connection or process wrote them.

Revision ID: 0039_metadata_generation
Revises: 0038_catalog_generation
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0039_metadata_generation"
down_revision: str | None = "0038_catalog_generation"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_EVENTS = ("INSERT", "UPDATE", "DELETE")


def _trigger(event: str) -> str:
    return f"metadata_generation_target_metadata_{event.lower()}"


def upgrade() -> None:
    op.execute("INSERT INTO catalog_generation (id, generation) VALUES (2, 0)")
    for event in _EVENTS:
        op.execute(
            f"CREATE TRIGGER {_trigger(event)} AFTER {event} ON target_metadata "
            "BEGIN UPDATE catalog_generation SET generation = generation + 1 "
            "WHERE id = 2; END"
        )


def downgrade() -> None:
    for event in _EVENTS:
        op.execute(f"DROP TRIGGER IF EXISTS {_trigger(event)}")
    op.execute("DELETE FROM catalog_generation WHERE id = 2")
