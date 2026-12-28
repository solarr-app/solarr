"""Give each item file its physical parts (ADR-0091).

``item_files`` stays the logical record of one item's files; ``item_file_parts``
holds their names, and every existing record gets the one primary part it
already describes. The stamping triggers (catalog counters 3 and 6, migrations
0041 and 0051) are created after that backfill, so no existing target is
stamped. A later migration that rebuilds this table drops them and must create
them again. One that batch-rebuilds ``item_files`` must drop the
``target_revision_item_file_parts_*`` triggers first and create them again
afterwards, because they read that table.

SQLite DDL is not rolled back, so the upgrade refuses before its first statement
while an organization operation is still ``queued`` or ``running``. It can also
be interrupted and run again: at this revision an ``item_file_parts`` table is
only a leftover of that, and is dropped.

Revision ID: 0061_item_file_parts
Revises: 0060_quality_domains_and_format_scope
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0061_item_file_parts"
down_revision: str | None = "0060_quality_domains_and_format_scope"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLE = "item_file_parts"
_ROWS = {"INSERT": ("NEW",), "UPDATE": ("OLD", "NEW"), "DELETE": ("OLD",)}


def _fact_trigger(event: str) -> str:
    return f"host_fact_generation_{_TABLE}_{event.lower()}"


def _target_trigger(event: str) -> str:
    return f"target_revision_{_TABLE}_{event.lower()}"


def _stamp(row: str) -> str:
    # A part deleted with its header finds no header here; the header's own
    # trigger stamps the target.
    return (
        "INSERT INTO target_revisions (owner, target_key, revision) "
        "SELECT owner, target_key, (SELECT generation FROM catalog_generation WHERE id = 6) "
        f"FROM item_files WHERE id = {row}.item_file_id "
        "ON CONFLICT (owner, target_key) DO UPDATE SET revision = excluded.revision;"
    )


def upgrade() -> None:
    active = op.get_bind().scalar(
        sa.text(
            "SELECT COUNT(*) FROM file_organization_operations WHERE state IN ('queued', 'running')"
        )
    )
    if active:
        raise RuntimeError(
            f"cannot upgrade while {active} file organization operation(s) are queued or "
            "running: start the previous version once to finish or reconcile organization"
        )
    # Its index and triggers go with it.
    op.execute(f"DROP TABLE IF EXISTS {_TABLE}")
    op.create_table(
        _TABLE,
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("item_file_id", sa.Integer(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("path", sa.String(), nullable=False),
        sa.Column("role", sa.String(), nullable=False),
        sa.Column("size", sa.Integer(), nullable=True),
        sa.Column("missing", sa.Boolean(), nullable=False),
        sa.ForeignKeyConstraint(["item_file_id"], ["item_files.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("item_file_id", "position"),
        sa.UniqueConstraint("item_file_id", "path"),
    )
    op.create_index("ix_item_file_parts_path", _TABLE, ["path"])
    op.execute(
        f"INSERT INTO {_TABLE} (item_file_id, position, path, role, size, missing) "
        "SELECT id, 0, path, 'primary', size, 0 FROM item_files"
    )
    for event, rows in _ROWS.items():
        op.execute(
            f"CREATE TRIGGER {_fact_trigger(event)} AFTER {event} ON {_TABLE} "
            "BEGIN UPDATE catalog_generation SET generation = generation + 1 WHERE id = 3; END"
        )
        stamps = " ".join(_stamp(row) for row in rows)
        op.execute(
            f"CREATE TRIGGER {_target_trigger(event)} AFTER {event} ON {_TABLE} BEGIN "
            "UPDATE catalog_generation SET generation = generation + 1 WHERE id = 6; "
            f"{stamps} END"
        )


def downgrade() -> None:
    several = op.get_bind().scalar(
        sa.text(f"SELECT 1 FROM {_TABLE} GROUP BY item_file_id HAVING COUNT(*) > 1 LIMIT 1")
    )
    if several:
        raise RuntimeError(
            "cannot downgrade: an item file has more than one part, which one path cannot hold"
        )
    for event in _ROWS:
        op.execute(f"DROP TRIGGER IF EXISTS {_fact_trigger(event)}")
        op.execute(f"DROP TRIGGER IF EXISTS {_target_trigger(event)}")
    op.drop_index("ix_item_file_parts_path", table_name=_TABLE)
    op.drop_table(_TABLE)
