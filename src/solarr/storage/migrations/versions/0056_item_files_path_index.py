"""Index item_files.path so deletion reference checks avoid full-table scans.

Revision ID: 0056_item_files_path_index
Revises: 0055_tv_scene_number_source
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0056_item_files_path_index"
down_revision: str | None = "0055_tv_scene_number_source"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_index("ix_item_files_path", "item_files", ["path"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_item_files_path", table_name="item_files")
