"""Count changes to host-owned item facts so whole-library reads can be held.

Every list read joins each target's details, each item's monitoring flag and
each item's present file. On a large library hydrating those rows was most of
a warm read. Rows 3, 4 and 5 of ``catalog_generation``, advanced by triggers
on ``item_files``, ``target_details`` and ``item_monitoring``, tell a reader
whether what it read last is still what is stored, whichever connection or
process wrote it. A batch-mode rebuild of any of these tables drops its
triggers and must recreate them.

Revision ID: 0041_host_fact_generations
Revises: 0040_metadata_revision
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0041_host_fact_generations"
down_revision: str | None = "0040_metadata_revision"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_COUNTERS = {"item_files": 3, "target_details": 4, "item_monitoring": 5}
_EVENTS = ("INSERT", "UPDATE", "DELETE")


def _trigger(table: str, event: str) -> str:
    return f"host_fact_generation_{table}_{event.lower()}"


def upgrade() -> None:
    for table, counter in _COUNTERS.items():
        op.execute(f"INSERT INTO catalog_generation (id, generation) VALUES ({counter}, 0)")
        for event in _EVENTS:
            op.execute(
                f"CREATE TRIGGER {_trigger(table, event)} AFTER {event} ON {table} "
                "BEGIN UPDATE catalog_generation SET generation = generation + 1 "
                f"WHERE id = {counter}; END"
            )


def downgrade() -> None:
    for table, counter in _COUNTERS.items():
        for event in _EVENTS:
            op.execute(f"DROP TRIGGER IF EXISTS {_trigger(table, event)}")
        op.execute(f"DELETE FROM catalog_generation WHERE id = {counter}")
