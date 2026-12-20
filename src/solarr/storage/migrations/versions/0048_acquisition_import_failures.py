"""Store the files an acquisition's last import could not place.

"Partially imported, retrying" lived only in the message text, so the
compatibility queue could not answer upstream's ``importBlocked`` for it. Nothing is backfilled: the
next import of a grabbed transfer writes
it, and a code read from an old message would be the parsing this replaces.

Revision ID: 0048_acquisition_import_failures
Revises: 0047_tv_removed_aliases
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0048_acquisition_import_failures"
down_revision: str | None = "0047_tv_removed_aliases"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # A plain ADD COLUMN, as 0046: the acquisitions table is never rebuilt for it.
    op.add_column("acquisitions", sa.Column("import_failures_json", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("acquisitions", "import_failures_json")
