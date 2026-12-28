"""Add audiobook catalog tables with generation and revision triggers (ADR-0089).

Each audiobook recording is stored as a ``library_targets`` row owned by the
audiobook module, with its work-level facts in ``audiobook_targets``, ordered
authors in ``audiobook_authors``, edition slots in ``audiobook_editions``
(indexed on ``(audible_region, audible_asin)``), and ordered per-edition
narrators in ``audiobook_edition_narrators``.

All four tables advance change counter 1 (``catalog_generation`` row 1) and
stamp ``target_revisions`` using counter 6 (``OLD`` and ``NEW`` on ``UPDATE``)
so incremental whole-library reads stay accurate across processes.

SQLite DDL is not rolled back, so the upgrade drops the four tables child-first
if present before creating them, making an interrupted upgrade safe to re-run
(ADR-0091 section 5); the downgrade drops only what is still there. It refuses before its first DDL statement if
any ``audiobook_targets`` row exists.

Revision ID: 0063_audiobook_catalog
Revises: 0062_import_unit_journal
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0063_audiobook_catalog"
down_revision: str | None = "0062_import_unit_journal"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_CATALOG_COUNTER = 1
_REVISION_COUNTER = 6
_BY_TARGET = (
    "SELECT owner AS owner, target_key AS target_key FROM library_targets "
    "WHERE id = {row}.target_id"
)
_BY_ITEM = (
    "SELECT t.owner AS owner, t.target_key AS target_key FROM media_items i "
    "JOIN library_targets t ON t.id = i.target_id WHERE i.id = {row}.item_id"
)
_DROP_ORDER = (
    "audiobook_edition_narrators",
    "audiobook_editions",
    "audiobook_authors",
    "audiobook_targets",
)
_SELECTS = {
    "audiobook_targets": _BY_TARGET,
    "audiobook_authors": _BY_TARGET,
    "audiobook_editions": _BY_ITEM,
    "audiobook_edition_narrators": _BY_ITEM,
}
_ROWS = {"INSERT": ("NEW",), "UPDATE": ("OLD", "NEW"), "DELETE": ("OLD",)}


def _generation_trigger(table: str, event: str) -> str:
    return f"catalog_generation_{table}_{event.lower()}"


def _revision_trigger(table: str, event: str) -> str:
    return f"target_revision_{table}_{event.lower()}"


def _stamp(select: str) -> str:
    return (
        "INSERT INTO target_revisions (owner, target_key, revision) "
        "SELECT owner, target_key, "
        f"(SELECT generation FROM catalog_generation WHERE id = {_REVISION_COUNTER}) "
        f"FROM ({select}) AS stamped WHERE true "
        "ON CONFLICT (owner, target_key) DO UPDATE SET revision = excluded.revision;"
    )


def upgrade() -> None:
    for table in _DROP_ORDER:
        op.execute(f"DROP TABLE IF EXISTS {table}")
    op.create_table(
        "audiobook_targets",
        sa.Column("target_id", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(), nullable=False),
        sa.Column("year", sa.Integer(), nullable=True),
        sa.Column("series_name", sa.String(), nullable=True),
        sa.Column("series_position", sa.String(), nullable=True),
        sa.ForeignKeyConstraint(["target_id"], ["library_targets.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("target_id"),
    )
    op.create_table(
        "audiobook_authors",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("target_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["target_id"], ["audiobook_targets.target_id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("target_id", "position"),
    )
    op.create_table(
        "audiobook_editions",
        sa.Column("item_id", sa.Integer(), nullable=False),
        sa.Column("language", sa.String(), nullable=True),
        sa.Column("abridged", sa.Boolean(), nullable=True),
        sa.Column("runtime_minutes", sa.Integer(), nullable=True),
        sa.Column("release_date", sa.Date(), nullable=True),
        sa.Column("audible_asin", sa.String(), nullable=True),
        sa.Column("audible_region", sa.String(), nullable=True),
        sa.Column("is_default", sa.Boolean(), nullable=False),
        sa.ForeignKeyConstraint(["item_id"], ["media_items.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("item_id"),
    )
    op.create_index(
        "ix_audiobook_editions_audible",
        "audiobook_editions",
        ["audible_region", "audible_asin"],
    )
    op.create_table(
        "audiobook_edition_narrators",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("item_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["item_id"], ["audiobook_editions.item_id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("item_id", "position"),
    )
    for table, select in _SELECTS.items():
        for event, rows in _ROWS.items():
            op.execute(
                f"CREATE TRIGGER {_generation_trigger(table, event)} AFTER {event} ON {table} "
                "BEGIN UPDATE catalog_generation SET generation = generation + 1 "
                f"WHERE id = {_CATALOG_COUNTER}; END"
            )
            stamps = " ".join(_stamp(select.format(row=row)) for row in rows)
            op.execute(
                f"CREATE TRIGGER {_revision_trigger(table, event)} AFTER {event} ON {table} BEGIN "
                f"UPDATE catalog_generation SET generation = generation + 1 "
                f"WHERE id = {_REVISION_COUNTER}; "
                f"{stamps} END"
            )


def downgrade() -> None:
    # An interrupted run may have dropped the table already, only ever empty.
    bind = op.get_bind()
    if sa.inspect(bind).has_table("audiobook_targets") and bind.scalar(
        sa.text("SELECT 1 FROM audiobook_targets LIMIT 1")
    ):
        raise RuntimeError(
            "cannot downgrade: audiobook targets exist in the library; "
            "remove them before downgrading"
        )
    for table in _DROP_ORDER:
        for event in _ROWS:
            op.execute(f"DROP TRIGGER IF EXISTS {_generation_trigger(table, event)}")
            op.execute(f"DROP TRIGGER IF EXISTS {_revision_trigger(table, event)}")
    op.execute("DROP INDEX IF EXISTS ix_audiobook_editions_audible")
    for table in _DROP_ORDER:
        op.execute(f"DROP TABLE IF EXISTS {table}")
