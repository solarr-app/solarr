"""Persist host-owned notifier subscriptions."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0019_notifier_events"
down_revision: str | None = "0018_compat_tags"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "plugin_instances", sa.Column("notification_events_json", sa.Text(), nullable=True)
    )


def downgrade() -> None:
    op.drop_column("plugin_instances", "notification_events_json")
