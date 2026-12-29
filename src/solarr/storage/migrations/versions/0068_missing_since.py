"""Keep since when each part of an item's file has been missing.

An incomplete file is repaired only once its parts have been gone for a while
(ADR-0091). When a part flagged before this revision went is not known, so its
time starts at the upgrade.

Revision ID: 0068_missing_since
Revises: 0067_media_kind_enabled
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime

import sqlalchemy as sa
from alembic import op

revision: str = "0068_missing_since"
down_revision: str | None = "0067_media_kind_enabled"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLE = "item_file_parts"
_COLUMN = "missing_since"


def upgrade() -> None:
    connection = op.get_bind()
    # Left by an upgrade that was interrupted: SQLite commits DDL on its own.
    held = {column["name"] for column in sa.inspect(connection).get_columns(_TABLE)}
    if _COLUMN not in held:
        op.add_column(_TABLE, sa.Column(_COLUMN, sa.DateTime(), nullable=True))
    parts = sa.table(_TABLE, sa.column("missing", sa.Boolean()), sa.column(_COLUMN, sa.DateTime()))
    connection.execute(
        parts.update()
        .where(parts.c.missing, parts.c[_COLUMN].is_(None))
        .values({_COLUMN: datetime.now(UTC).replace(tzinfo=None)})
    )


def downgrade() -> None:
    op.drop_column(_TABLE, _COLUMN)
