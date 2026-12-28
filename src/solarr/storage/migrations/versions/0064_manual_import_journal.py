"""Journal imports a person starts (ADR-0091 section 4).

A manual import has no acquisition to record from, so its journal entry keeps
what the records will say in ``import_unit_journals.inventory_json``. NULL
means a download's entry.

SQLite DDL is not rolled back, so the column is added only when it is absent and
dropped only when it is there: an interrupted run is run again.

The downgrade refuses, before its first DDL statement, while a manual entry is
open: only this version can finish one.

Revision ID: 0064_manual_import_journal
Revises: 0063_audiobook_catalog
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0064_manual_import_journal"
down_revision: str | None = "0063_audiobook_catalog"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_JOURNALS = "import_unit_journals"
_COLUMN = "inventory_json"


def _present() -> bool:
    columns = sa.inspect(op.get_bind()).get_columns(_JOURNALS)
    return any(column["name"] == _COLUMN for column in columns)


def upgrade() -> None:
    if not _present():
        op.add_column(_JOURNALS, sa.Column(_COLUMN, sa.Text(), nullable=True))


def downgrade() -> None:
    if not _present():
        return
    still_open = op.get_bind().scalar(
        sa.text(
            f"SELECT 1 FROM {_JOURNALS} WHERE {_COLUMN} IS NOT NULL "
            "AND phase NOT IN ('done', 'rolled_back') LIMIT 1"
        )
    )
    if still_open:
        raise RuntimeError(
            "cannot downgrade: a manual import is unfinished; start this version once "
            "and repeat the manual import, or remove the title without its files"
        )
    op.drop_column(_JOURNALS, _COLUMN)
