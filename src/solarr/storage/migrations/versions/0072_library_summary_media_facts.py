"""Add author, narrator, and runtime columns to ``library_summaries``.

Stores media-type library facts in ``library_summaries`` so combined-library
reads can expose and SQL-sort by ``author``, ``narrator``, and ``runtime``
without decoding stored metadata documents. Resets ``library_summary_state``
to ``revision = NULL`` (and clears cached rows) so existing libraries rebuild
their summaries on the next read.

Revision ID: 0072_library_summary_media_facts
Revises: 0071_external_user_auth
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0072_library_summary_media_facts"
down_revision: str | None = "0071_external_user_auth"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLE = "library_summaries"
_COLUMN_NAMES = ("author", "author_sort", "narrator", "narrator_sort", "runtime_minutes")


def _new_columns() -> tuple[sa.Column[object], ...]:
    return (
        sa.Column("author", sa.Text(), nullable=True, server_default=sa.text("''")),
        sa.Column("author_sort", sa.Text(), nullable=True),
        sa.Column("narrator", sa.Text(), nullable=True, server_default=sa.text("''")),
        sa.Column("narrator_sort", sa.Text(), nullable=True),
        sa.Column("runtime_minutes", sa.Integer(), nullable=True),
    )


def upgrade() -> None:
    connection = op.get_bind()
    existing = {column["name"] for column in sa.inspect(connection).get_columns(_TABLE)}
    for column in _new_columns():
        if column.name not in existing:
            op.add_column(_TABLE, column)
    op.execute("DELETE FROM library_summaries")
    op.execute("DELETE FROM library_summary_state")
    op.execute(
        "INSERT INTO library_summary_state (id, revision, max_summary_date) VALUES (1, NULL, NULL)"
    )


def downgrade() -> None:
    connection = op.get_bind()
    existing = {column["name"] for column in sa.inspect(connection).get_columns(_TABLE)}
    for name in reversed(_COLUMN_NAMES):
        if name in existing:
            op.drop_column(_TABLE, name)
