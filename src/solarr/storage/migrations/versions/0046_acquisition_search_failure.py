"""Store why an automatic search chose no release.

A code beside the message, so callers stop matching the message text. Nothing
is backfilled: only a fresh search's record is ever classified by it, and a
code guessed from an old message would be the parsing this column replaces.

Revision ID: 0046_acquisition_search_failure
Revises: 0045_media_info
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0046_acquisition_search_failure"
down_revision: str | None = "0045_media_info"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # A plain ADD COLUMN: the acquisitions table is never rebuilt for it.
    op.add_column("acquisitions", sa.Column("search_failure", sa.String(), nullable=True))


def downgrade() -> None:
    # SQLite 3.35+ drops a plain column in place, as 0032 does on this table.
    op.drop_column("acquisitions", "search_failure")
