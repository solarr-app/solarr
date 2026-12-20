"""Index cleanup candidates for bounded SQL filtering, ordering and paging.

Cleanup candidate pages previously hydrated every stored row, descriptor and
file on cold reads and whenever filters or ordering changed. Recording the
``target_revisions`` counter (migration 0051) captured before scan evaluation
lets reads check ``_inventory_identity`` only for targets stamped since the
scan, while ``title_sort`` (Unicode ``str.casefold()``) and composite indexes
let SQLite filter, order, count and page directly.

Existing scans keep ``inventory_revision = NULL`` and fall back to full
inventory checks; existing candidate rows are backfilled with exact casefolded
``title_sort``.

Revision ID: 0053_cleanup_candidate_queries
Revises: 0052_removed_acquisitions
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0053_cleanup_candidate_queries"
down_revision: str | None = "0052_removed_acquisitions"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("cleanup_scans", sa.Column("inventory_revision", sa.Integer(), nullable=True))
    op.add_column(
        "cleanup_candidates",
        sa.Column("title_sort", sa.Text(), nullable=False, server_default=""),
    )
    connection = op.get_bind()
    rows = connection.execute(sa.text("SELECT id, title FROM cleanup_candidates")).all()
    if rows:
        connection.execute(
            sa.text("UPDATE cleanup_candidates SET title_sort = :title_sort WHERE id = :id"),
            [{"id": row_id, "title_sort": str(title).casefold()} for row_id, title in rows],
        )
    op.create_index(
        "ix_cleanup_candidates_scan_status_title",
        "cleanup_candidates",
        ["scan_id", "status", "title_sort", "owner", "target_key"],
    )
    op.create_index(
        "ix_cleanup_candidates_scan_title",
        "cleanup_candidates",
        ["scan_id", "title_sort", "owner", "target_key"],
    )
    op.create_index(
        "ix_cleanup_candidates_scan_size",
        "cleanup_candidates",
        ["scan_id", "size_bytes", "title_sort", "owner", "target_key"],
    )


def downgrade() -> None:
    op.drop_index("ix_cleanup_candidates_scan_size", table_name="cleanup_candidates")
    op.drop_index("ix_cleanup_candidates_scan_title", table_name="cleanup_candidates")
    op.drop_index("ix_cleanup_candidates_scan_status_title", table_name="cleanup_candidates")
    op.execute("ALTER TABLE cleanup_candidates DROP COLUMN title_sort")
    op.execute("ALTER TABLE cleanup_scans DROP COLUMN inventory_revision")
