"""Count catalog changes so a whole-library module can be reused.

Every list read rebuilt each owner's module from the catalog tables, which cost
most of a Library, Wanted, Calendar or History request. A single counter row,
advanced by triggers on every catalog table, tells a reader whether the module
it already built is still the library: the triggers fire for any writer, in
the writer's own transaction, so no code path can change the catalog without
moving it.

A later migration that rebuilds one of these tables (``batch_alter_table``
copies and renames) drops its triggers and must create them again;
``test_every_catalog_table_keeps_its_generation_triggers`` fails until it does.

Revision ID: 0038_catalog_generation
Revises: 0037_torznab_minimum_seeders
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0038_catalog_generation"
down_revision: str | None = "0037_torznab_minimum_seeders"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_CATALOG = (
    "library_targets",
    "media_items",
    "movie_targets",
    "movie_title_aliases",
    "movie_editions",
    "movie_edition_aliases",
    "tv_targets",
    "tv_title_aliases",
    "tv_episodes",
    "tv_absolute_locators",
)
_EVENTS = ("INSERT", "UPDATE", "DELETE")


def _trigger(table: str, event: str) -> str:
    return f"catalog_generation_{table}_{event.lower()}"


def upgrade() -> None:
    op.create_table(
        "catalog_generation",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("generation", sa.Integer(), nullable=False),
    )
    op.execute("INSERT INTO catalog_generation (id, generation) VALUES (1, 0)")
    for table in _CATALOG:
        for event in _EVENTS:
            op.execute(
                f"CREATE TRIGGER {_trigger(table, event)} AFTER {event} ON {table} "
                "BEGIN UPDATE catalog_generation SET generation = generation + 1 "
                "WHERE id = 1; END"
            )


def downgrade() -> None:
    for table in _CATALOG:
        for event in _EVENTS:
            op.execute(f"DROP TRIGGER IF EXISTS {_trigger(table, event)}")
    op.drop_table("catalog_generation")
