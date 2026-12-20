"""Index jobs by state, for the searches running now (ADR-0063).

The recent-activity read asks which searches have not finished on every
change-feed nudge; without this it scanned every job ever recorded.

Revision ID: 0036_job_state_index
Revises: 0035_user_interface_preferences
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0036_job_state_index"
down_revision: str | None = "0035_user_interface_preferences"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_index("ix_jobs_state", "jobs", ["state"])


def downgrade() -> None:
    op.drop_index("ix_jobs_state", table_name="jobs")
