"""Support soft-deleting requests while preserving weekly-limit counts.

Adds ``cancelled_at`` to ``requests``, enables SQLite ``AUTOINCREMENT`` so
deleted-account cascades cannot recycle request ids across users, and narrows
``ix_requests_title`` to active rows so a removed request can be made again.

Revision ID: 0070_request_cancellation
Revises: 0069_requests
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0070_request_cancellation"
down_revision: str | None = "0069_requests"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLE = "requests"
_REBUILD = "requests_new"
_TITLE_INDEX = "ix_requests_title"
_COUNTED_INDEX = "ix_requests_counted"


def _has_autoincrement(connection: sa.Connection) -> bool:
    ddl = connection.execute(
        sa.text("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = :name"),
        {"name": _TABLE},
    ).scalar_one_or_none()
    return isinstance(ddl, str) and "AUTOINCREMENT" in ddl.upper()


def _create_table(name: str) -> None:
    op.create_table(
        name,
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("owner", sa.String(), nullable=True),
        sa.Column("target_key", sa.String(), nullable=True),
        sa.Column("kind", sa.String(), nullable=False),
        sa.Column("identifiers", sa.Text(), nullable=False),
        sa.Column("title", sa.String(), nullable=False),
        sa.Column("year", sa.Integer(), nullable=True),
        sa.Column("part", sa.String(), nullable=False, server_default=sa.text("''")),
        sa.Column("part_label", sa.String(), nullable=True),
        sa.Column("requested_at", sa.DateTime(), nullable=False),
        sa.Column("cancelled_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sqlite_autoincrement=True,
    )


def upgrade() -> None:
    connection = op.get_bind()
    inspector = sa.inspect(connection)
    tables = set(inspector.get_table_names())

    # Recover cleanly from an interrupted earlier run (SQLite commits DDL on its own).
    if _REBUILD in tables:
        if _TABLE in tables:
            op.drop_table(_REBUILD)
        else:
            op.rename_table(_REBUILD, _TABLE)
        inspector = sa.inspect(connection)

    columns = {column["name"] for column in inspector.get_columns(_TABLE)}
    needs_rebuild = "cancelled_at" not in columns or not _has_autoincrement(connection)
    if needs_rebuild:
        _create_table(_REBUILD)
        cancelled_expr = "cancelled_at" if "cancelled_at" in columns else "NULL"
        connection.execute(
            sa.text(
                f"INSERT INTO {_REBUILD} ("
                "id, user_id, owner, target_key, kind, identifiers, title, year, "
                "part, part_label, requested_at, cancelled_at"
                ") SELECT "
                "id, user_id, owner, target_key, kind, identifiers, title, year, "
                f"part, part_label, requested_at, {cancelled_expr} "
                f"FROM {_TABLE}"
            )
        )
        op.drop_table(_TABLE)
        op.rename_table(_REBUILD, _TABLE)

    connection.execute(sa.text(f"DROP INDEX IF EXISTS {_TITLE_INDEX}"))
    op.create_index(
        _TITLE_INDEX,
        _TABLE,
        ["user_id", "owner", "target_key", "part"],
        unique=True,
        sqlite_where=sa.text("target_key IS NOT NULL AND cancelled_at IS NULL"),
        if_not_exists=True,
    )
    op.create_index(
        _COUNTED_INDEX,
        _TABLE,
        ["user_id", "kind", "requested_at"],
        if_not_exists=True,
    )


def downgrade() -> None:
    connection = op.get_bind()
    # Clear target references on cancelled rows so restoring the original unique
    # index succeeds even after re-requests, while preserving weekly-limit rows.
    requests = sa.table(
        _TABLE,
        sa.column("owner", sa.String()),
        sa.column("target_key", sa.String()),
        sa.column("cancelled_at", sa.DateTime()),
    )
    connection.execute(
        requests.update()
        .where(requests.c.cancelled_at.is_not(None))
        .values(owner=None, target_key=None)
    )
    connection.execute(sa.text(f"DROP INDEX IF EXISTS {_TITLE_INDEX}"))
    columns = {column["name"] for column in sa.inspect(connection).get_columns(_TABLE)}
    if "cancelled_at" in columns:
        op.drop_column(_TABLE, "cancelled_at")
    op.create_index(
        _TITLE_INDEX,
        _TABLE,
        ["user_id", "owner", "target_key", "part"],
        unique=True,
        sqlite_where=sa.text("target_key IS NOT NULL"),
        if_not_exists=True,
    )
