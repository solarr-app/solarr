"""Materialized per-target summaries for SQL-paged Library reads.

Combined-library reads previously rebuilt every title's entry in Python and
decoded every metadata document on a cold start. ``library_summaries`` stores
one row per target maintained inside the write transaction (via
``WriteCoordinator``'s pre-commit hook) and synced incrementally against
``target_revisions`` (counter 6) on reads after external writes or upgrades.

``target_metadata`` gains ``target_revisions`` triggers here so metadata writes
stamp their target alongside catalog, file, detail and monitoring writes.
``library_summary_state.revision`` starts ``NULL`` so existing databases
backfill once on first use without duplicating media-module logic in SQL.

Revision ID: 0054_library_summaries
Revises: 0053_cleanup_candidate_queries
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0054_library_summaries"
down_revision: str | None = "0053_cleanup_candidate_queries"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_COUNTER = 6
_ROWS = {"INSERT": ("NEW",), "UPDATE": ("OLD", "NEW"), "DELETE": ("OLD",)}


def _trigger(event: str) -> str:
    return f"target_revision_target_metadata_{event.lower()}"


def _stamp(row: str) -> str:
    return (
        "INSERT INTO target_revisions (owner, target_key, revision) "
        f"SELECT {row}.owner, {row}.target_key, "
        f"(SELECT generation FROM catalog_generation WHERE id = {_COUNTER}) "
        "WHERE true "
        "ON CONFLICT (owner, target_key) DO UPDATE SET revision = excluded.revision;"
    )


def upgrade() -> None:
    op.create_table(
        "library_summary_state",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=False),
        sa.Column("revision", sa.Integer(), nullable=True),
        sa.Column("max_summary_date", sa.Date(), nullable=True),
    )
    op.execute(
        "INSERT INTO library_summary_state (id, revision, max_summary_date) VALUES (1, NULL, NULL)"
    )
    op.create_table(
        "library_summaries",
        sa.Column("owner", sa.String(), nullable=False),
        sa.Column("target_key", sa.String(), nullable=False),
        sa.Column("target_key_sort", sa.String(), nullable=False),
        sa.Column("kind", sa.String(), nullable=False),
        sa.Column("kind_sort", sa.String(), nullable=True),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("sort_title", sa.Text(), nullable=False),
        sa.Column("year", sa.Integer(), nullable=True),
        sa.Column("monitored", sa.Boolean(), nullable=False),
        sa.Column("item_count", sa.Integer(), nullable=False),
        sa.Column("file_count", sa.Integer(), nullable=False),
        sa.Column("missing_count", sa.Integer(), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("has_remote_poster", sa.Boolean(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("status_sort", sa.String(), nullable=True),
        sa.Column("origin", sa.String(), nullable=False),
        sa.Column("origin_sort", sa.String(), nullable=True),
        sa.Column("release_date", sa.Date(), nullable=True),
        sa.Column("aired_date", sa.Date(), nullable=True),
        sa.Column("rating", sa.Float(), nullable=True),
        sa.Column("summary_date", sa.Date(), nullable=False),
        sa.Column("next_date_change", sa.Date(), nullable=True),
        sa.PrimaryKeyConstraint("owner", "target_key"),
    )
    op.create_index(
        "ix_library_summaries_title_order",
        "library_summaries",
        ["sort_title", "year", "target_key", "owner"],
    )
    op.create_index(
        "ix_library_summaries_date_rollover",
        "library_summaries",
        ["next_date_change"],
    )
    for event, rows in _ROWS.items():
        stamps = " ".join(_stamp(row) for row in rows)
        op.execute(
            f"CREATE TRIGGER {_trigger(event)} AFTER {event} ON target_metadata BEGIN "
            f"UPDATE catalog_generation SET generation = generation + 1 WHERE id = {_COUNTER}; "
            f"{stamps} END"
        )


def downgrade() -> None:
    for event in _ROWS:
        op.execute(f"DROP TRIGGER IF EXISTS {_trigger(event)}")
    op.drop_index("ix_library_summaries_date_rollover", table_name="library_summaries")
    op.drop_index("ix_library_summaries_title_order", table_name="library_summaries")
    op.drop_table("library_summaries")
    op.drop_table("library_summary_state")
