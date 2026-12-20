"""Stamp each target whose catalog rows or host facts change (ADR-0079).

A whole-library read held between writes was read again whole once any row of
its tables changed: one added title made the next list read rebuild every
record of its owner, and one monitoring change re-read every target's details.
``target_revisions`` keeps, per target, the value of a new counter (row 6 of
``catalog_generation``) as of the last change to any row about it, so a reader
holding a read can ask which targets changed since and read only those.

Triggers stamp the target on every insert, update and delete of the catalog
tables and of ``item_files``, ``target_details`` and ``item_monitoring``; an
update stamps both the old and the new target, since a row can move. Child
rows find their target through ``target_id`` or ``item_id``. When a target is
deleted its own row stamps it, and its cascaded children find no target and
stamp nothing more. A stamp row is never deleted, so a removed target still
says when it went. Nothing is backfilled: a reader with nothing held reads
everything, and a target with no stamp has not changed since the migration.

A later migration that rebuilds one of these tables drops its triggers and
must create them again; ``test_every_watched_table_keeps_its_stamping_triggers``
fails until it does.

Revision ID: 0051_target_revisions
Revises: 0050_custom_format_kinds
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0051_target_revisions"
down_revision: str | None = "0050_custom_format_kinds"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_COUNTER = 6
#: Each table, and how a row of it names its target (``{row}`` is NEW or OLD).
_DIRECT = "SELECT {row}.owner AS owner, {row}.target_key AS target_key"
_BY_TARGET = (
    "SELECT owner AS owner, target_key AS target_key FROM library_targets "
    "WHERE id = {row}.target_id"
)
_BY_ITEM = (
    "SELECT t.owner AS owner, t.target_key AS target_key FROM media_items i "
    "JOIN library_targets t ON t.id = i.target_id WHERE i.id = {row}.item_id"
)
_TABLES = {
    "library_targets": _DIRECT,
    "media_items": _BY_TARGET,
    "movie_targets": _BY_TARGET,
    "movie_title_aliases": _BY_TARGET,
    "movie_editions": _BY_ITEM,
    "movie_edition_aliases": _BY_ITEM,
    "tv_targets": _BY_TARGET,
    "tv_title_aliases": _BY_TARGET,
    "tv_removed_aliases": _BY_TARGET,
    "tv_episodes": _BY_ITEM,
    "tv_absolute_locators": _BY_ITEM,
    "item_files": _DIRECT,
    "target_details": _DIRECT,
    "item_monitoring": _DIRECT,
}
_ROWS = {"INSERT": ("NEW",), "UPDATE": ("OLD", "NEW"), "DELETE": ("OLD",)}


def _trigger(table: str, event: str) -> str:
    return f"target_revision_{table}_{event.lower()}"


def _stamp(select: str) -> str:
    # The outer SELECT states a WHERE before ON CONFLICT: without one SQLite
    # cannot tell an upsert's ON from a join's.
    return (
        "INSERT INTO target_revisions (owner, target_key, revision) "
        "SELECT owner, target_key, "
        f"(SELECT generation FROM catalog_generation WHERE id = {_COUNTER}) "
        f"FROM ({select}) AS stamped WHERE true "
        "ON CONFLICT (owner, target_key) DO UPDATE SET revision = excluded.revision;"
    )


def upgrade() -> None:
    op.create_table(
        "target_revisions",
        sa.Column("owner", sa.String(), nullable=False),
        sa.Column("target_key", sa.String(), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("owner", "target_key"),
    )
    op.create_index("ix_target_revisions_revision", "target_revisions", ["revision"])
    op.execute(f"INSERT INTO catalog_generation (id, generation) VALUES ({_COUNTER}, 0)")
    for table, select in _TABLES.items():
        for event, rows in _ROWS.items():
            stamps = " ".join(_stamp(select.format(row=row)) for row in rows)
            op.execute(
                f"CREATE TRIGGER {_trigger(table, event)} AFTER {event} ON {table} BEGIN "
                f"UPDATE catalog_generation SET generation = generation + 1 WHERE id = {_COUNTER}; "
                f"{stamps} END"
            )


def downgrade() -> None:
    for table in _TABLES:
        for event in _ROWS:
            op.execute(f"DROP TRIGGER IF EXISTS {_trigger(table, event)}")
    op.execute(f"DELETE FROM catalog_generation WHERE id = {_COUNTER}")
    op.drop_index("ix_target_revisions_revision", table_name="target_revisions")
    op.drop_table("target_revisions")
