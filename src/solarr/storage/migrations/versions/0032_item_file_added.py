"""Date each item file and mark manual acquisitions.

Revision ID: 0032_item_file_added
Revises: 0031_series_origin_country
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0032_item_file_added"
down_revision: str | None = "0031_series_origin_country"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # A transition is read by its acquisition (``AcquisitionStore.history``),
    # and the backfill below looks each file's acquisition up the same way.
    op.create_index("ix_acquisition_history_acquisition", "acquisition_history", ["acquisition_id"])
    with op.batch_alter_table("item_files") as batch:
        batch.add_column(sa.Column("added", sa.DateTime(), nullable=True))
    # Whether a person chose the release; every earlier acquisition reads as
    # automatic, which only decides whether a refused import is blocklisted.
    # A plain ADD COLUMN: a batch rebuild would drop the table's AUTOINCREMENT,
    # and with it the promise that a removed acquisition's id is never reused.
    op.add_column(
        "acquisitions",
        sa.Column("manual", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    # A file an acquisition imported was added when that acquisition was
    # recorded imported. Every other file (a manual or library import, or
    # history written before transitions carried an instant) stays unknown,
    # which RSS sync treats as too old for a proper: a guessed instant would
    # read like a measurement. The file's text id is cast to the history's
    # integer, not the reverse, so each lookup uses the index rather than
    # scanning the history once per file; no UPDATE ... FROM, which older
    # SQLite builds lack.
    op.execute(
        """
        UPDATE item_files SET added = (
            SELECT MAX(history.recorded) FROM acquisition_history AS history
            WHERE history.acquisition_id = CAST(item_files.acquisition_id AS INTEGER)
              AND history.state = 'imported'
        )
        WHERE acquisition_id IS NOT NULL
        """
    )


def downgrade() -> None:
    op.drop_column("acquisitions", "manual")
    with op.batch_alter_table("item_files") as batch:
        batch.drop_column("added")
    op.drop_index("ix_acquisition_history_acquisition", table_name="acquisition_history")
