"""Keep an organized file's inode as text (ADR-0052).

Inode numbers are unsigned 64-bit values, and some mounts (mergerfs) use the
whole range, past what a signed 64-bit column holds. ``import_unit_journal_parts``
keeps its inodes as text for the same reason (0062). ``source_device`` stays an
integer: Linux reports device numbers in 32 bits.

SQLite DDL is not rolled back, so an interrupted upgrade is run again: a rebuild
table found here is only a leftover of one, and is dropped.

The downgrade refuses, before its first statement, while an operation on such a
file is ``queued`` or ``running``: only this version can finish it. A resting one
does not refuse, since a move that keeps failing would leave no way out (as for
0061, ADR-0091 section 5). Its entry loses the identity the older column cannot
hold, so the older version moves nothing for it and needs a new preview.

Revision ID: 0065_organization_inode_text
Revises: 0064_manual_import_journal
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0065_organization_inode_text"
down_revision: str | None = "0064_manual_import_journal"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLE = "file_organization_entries"
_LARGEST = str(2**63 - 1)
#: Compared as text, since a cast to INTEGER would clamp the value. The store
#: writes plain decimals, so a longer one is larger.
_TOO_LARGE = (
    f"(LENGTH(source_inode) > {len(_LARGEST)} "
    f"OR (LENGTH(source_inode) = {len(_LARGEST)} AND source_inode > '{_LARGEST}'))"
)


def _rebuild(existing: sa.types.TypeEngine, wanted: sa.types.TypeEngine) -> None:
    op.execute(f"DROP TABLE IF EXISTS _alembic_tmp_{_TABLE}")
    with op.batch_alter_table(_TABLE) as batch:
        batch.alter_column(
            "source_inode", existing_type=existing, type_=wanted, existing_nullable=True
        )


def upgrade() -> None:
    _rebuild(sa.Integer(), sa.String())


def downgrade() -> None:
    active = op.get_bind().scalar(
        sa.text(
            f"SELECT 1 FROM {_TABLE} AS entry "
            "JOIN file_organization_operations AS operation ON operation.id = entry.operation_id "
            f"WHERE operation.state IN ('queued', 'running') AND {_TOO_LARGE} LIMIT 1"
        )
    )
    if active:
        raise RuntimeError(
            "cannot downgrade while organizing a file with a very large inode number is "
            "queued or running: start this version once to finish or reconcile it"
        )
    # Without a device the store reads no identity at all.
    op.execute(
        f"UPDATE {_TABLE} SET source_device = NULL, source_inode = NULL, "
        f"source_size = NULL, source_mtime_ns = NULL WHERE {_TOO_LARGE}"
    )
    _rebuild(sa.String(), sa.Integer())
