"""Number each stored metadata document's changes.

On a large library, a single metadata write made the next list read decode
every stored document again. A per-row revision, stamped by a trigger whenever
a row is inserted or its document or target changes, lets a reader holding
decoded documents re-decode only the rows whose revision moved, whichever
connection or process wrote them.

The stamp is the metadata counter (row 2 of ``catalog_generation``) after the
trigger advances it, not a per-row count: SQLite reuses the id of a deleted
last row, and a new row counted from zero would match the revision a reader
holds for the deleted one. A counter stamp is greater than any revision held
before the write.

Revision ID: 0040_metadata_revision
Revises: 0039_metadata_generation
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0040_metadata_revision"
down_revision: str | None = "0039_metadata_generation"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TRIGGERS = {
    "target_metadata_revision": "AFTER UPDATE OF result_json, owner, target_key",
    "target_metadata_revision_insert": "AFTER INSERT",
}


def upgrade() -> None:
    # A plain ADD COLUMN, not a batch rebuild: rebuilding the table would drop
    # the generation triggers 0039 created on it.
    op.add_column(
        "target_metadata",
        sa.Column("revision", sa.Integer(), nullable=False, server_default=sa.text("0")),
    )
    # The update trigger fires on the document and its target only, so the
    # stamping UPDATE of the revision does not fire it again.
    for name, event in _TRIGGERS.items():
        op.execute(
            f"CREATE TRIGGER {name} {event} ON target_metadata BEGIN "
            "UPDATE catalog_generation SET generation = generation + 1 WHERE id = 2; "
            "UPDATE target_metadata SET revision = "
            "(SELECT generation FROM catalog_generation WHERE id = 2) "
            "WHERE id = NEW.id; END"
        )


def downgrade() -> None:
    for name in _TRIGGERS:
        op.execute(f"DROP TRIGGER IF EXISTS {name}")
    # Not batch mode, which would rebuild the table and drop 0039's triggers.
    op.drop_column("target_metadata", "revision")
