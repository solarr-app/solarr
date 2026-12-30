"""Keep title requests and what each requester may ask for (issue #106).

Revision ID: 0069_requests
Revises: 0068_missing_since
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0069_requests"
down_revision: str | None = "0068_missing_since"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _user() -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE")


def upgrade() -> None:
    # Each step may be left by an upgrade that was interrupted: SQLite commits
    # DDL on its own.
    op.create_table(
        "requests",
        sa.Column("id", sa.Integer(), primary_key=True),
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
        _user(),
        if_not_exists=True,
    )
    op.create_index(
        "ix_requests_title",
        "requests",
        ["user_id", "owner", "target_key", "part"],
        unique=True,
        sqlite_where=sa.text("target_key IS NOT NULL"),
        if_not_exists=True,
    )
    op.create_index(
        "ix_requests_counted",
        "requests",
        ["user_id", "kind", "requested_at"],
        if_not_exists=True,
    )
    op.create_table(
        "request_allowances",
        sa.Column("user_id", sa.Integer(), primary_key=True),
        sa.Column("kind", sa.String(), primary_key=True),
        sa.Column("allowed", sa.Boolean(), nullable=False),
        sa.Column("weekly_limit", sa.Integer(), nullable=True),
        _user(),
        if_not_exists=True,
    )


def downgrade() -> None:
    op.drop_table("request_allowances")
    op.drop_table("requests")
