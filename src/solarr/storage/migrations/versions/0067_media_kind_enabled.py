"""Keep audiobooks on where the library already holds one.

An optional media kind is off until a person switches it on. A library that
holds an audiobook was using them, so its host must not hide them after the
upgrade. A saved choice is left alone.

Revision ID: 0067_media_kind_enabled
Revises: 0066_audiobook_indexer_categories
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0067_media_kind_enabled"
down_revision: str | None = "0066_audiobook_indexer_categories"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_SETTING = "media_kind.enabled.audiobook"


def upgrade() -> None:
    op.execute(
        "INSERT OR IGNORE INTO host_settings (setting_key, value) "
        f"SELECT '{_SETTING}', 'true' "
        "WHERE EXISTS (SELECT 1 FROM library_targets WHERE owner = 'audiobook')"
    )


def downgrade() -> None:
    # Code before this revision has no such setting.
    op.execute(f"DELETE FROM host_settings WHERE setting_key = '{_SETTING}'")
