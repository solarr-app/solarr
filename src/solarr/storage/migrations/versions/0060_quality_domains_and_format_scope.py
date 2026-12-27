"""Scope quality profiles by domain and backfill legacy unscoped custom formats.

Revision ID: 0060_quality_domains_and_format_scope
Revises: 0059_plugin_configuration_history
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0060_quality_domains_and_format_scope"
down_revision: str | None = "0059_plugin_configuration_history"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("quality_profiles") as batch:
        batch.add_column(
            sa.Column(
                "domain",
                sa.String(),
                nullable=False,
                server_default=sa.text("'video'"),
            )
        )
    op.execute("UPDATE custom_formats SET media_kinds = 'movie,tv' WHERE media_kinds = ''")


def downgrade() -> None:
    with op.batch_alter_table("quality_profiles") as batch:
        batch.drop_column("domain")
