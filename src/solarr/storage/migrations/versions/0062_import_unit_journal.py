"""Journal multi-part publications (ADR-0091 section 4).

``import_unit_journals`` holds one row per import unit and keeps it after the
unit is closed, as the record of the outcome. ``import_unit_journal_parts``
holds the unit's files and the files it supersedes, with the filesystem
identities compared during the operation; closing an entry deletes them. An
inode is kept as text: some mounts (mergerfs) number files past what a signed
64-bit column holds.

``acquisitions.layout_folder_depth`` says how many leading segments of the
stored layout are the title's folder. NULL means one.

SQLite DDL is not rolled back, so an interrupted upgrade is run again: at this
revision the two tables and the column are only leftovers of one.

The downgrade refuses, before its first statement, while an entry is open:
only this version can finish one.

Revision ID: 0062_import_unit_journal
Revises: 0061_item_file_parts
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0062_import_unit_journal"
down_revision: str | None = "0061_item_file_parts"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_JOURNALS = "import_unit_journals"
_PARTS = "import_unit_journal_parts"


def upgrade() -> None:
    op.execute(f"DROP TABLE IF EXISTS {_PARTS}")
    op.execute(f"DROP TABLE IF EXISTS {_JOURNALS}")
    op.create_table(
        _JOURNALS,
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("owner", sa.String(), nullable=False),
        sa.Column("target_key", sa.String(), nullable=False),
        sa.Column("item_keys_json", sa.Text(), nullable=False),
        sa.Column("acquisition_id", sa.String(), nullable=False),
        sa.Column("root_path", sa.Text(), nullable=False),
        sa.Column("phase", sa.String(), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("created", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sqlite_autoincrement=True,
    )
    op.create_index("ix_import_unit_journals_phase", _JOURNALS, ["phase"])
    op.create_table(
        _PARTS,
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("journal_id", sa.Integer(), nullable=False),
        sa.Column("superseded", sa.Boolean(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("path", sa.Text(), nullable=False),
        sa.Column("source", sa.Text(), nullable=True),
        sa.Column("staged", sa.Text(), nullable=True),
        sa.Column("role", sa.String(), nullable=True),
        sa.Column("inode", sa.String(), nullable=True),
        sa.Column("size", sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(["journal_id"], [f"{_JOURNALS}.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("journal_id", "superseded", "position"),
    )
    columns = sa.inspect(op.get_bind()).get_columns("acquisitions")
    if not any(column["name"] == "layout_folder_depth" for column in columns):
        op.add_column("acquisitions", sa.Column("layout_folder_depth", sa.Integer(), nullable=True))


def downgrade() -> None:
    still_open = op.get_bind().scalar(
        sa.text(f"SELECT 1 FROM {_JOURNALS} WHERE phase NOT IN ('done', 'rolled_back') LIMIT 1")
    )
    if still_open:
        raise RuntimeError(
            "cannot downgrade: a multi-file import is unfinished; "
            "start this version once to finish it, or remove its download"
        )
    op.drop_column("acquisitions", "layout_folder_depth")
    op.drop_table(_PARTS)
    op.drop_index("ix_import_unit_journals_phase", table_name=_JOURNALS)
    op.drop_table(_JOURNALS)
