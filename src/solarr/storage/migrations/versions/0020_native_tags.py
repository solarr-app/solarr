"""Add native tags, target assignments, and indexer scopes.

Revision ID: 0020_native_tags
Revises: 0019_notifier_events
"""

from __future__ import annotations

import unicodedata
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0020_native_tags"
down_revision: str | None = "0019_notifier_events"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _label_key(label: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", label).split()).casefold()


def upgrade() -> None:
    op.create_table(
        "native_tags",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("label", sa.String(), nullable=False),
        sa.Column("label_key", sa.String(), nullable=False),
        sqlite_autoincrement=True,
    )
    connection = op.get_bind()
    legacy = list(
        connection.execute(
            sa.text("SELECT id, surface, remote_id, label FROM compat_tags ORDER BY id")
        ).mappings()
    )
    op.rename_table("compat_tags", "compat_tags_legacy")
    op.create_table(
        "compat_tags",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("surface", sa.String(), nullable=False),
        sa.Column("remote_id", sa.Integer(), nullable=False),
        sa.Column("label", sa.String(), nullable=False),
        sa.Column(
            "tag_id",
            sa.Integer(),
            sa.ForeignKey("native_tags.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column("retired", sa.Boolean(), nullable=False),
        sa.UniqueConstraint("surface", "remote_id"),
    )
    for row in legacy:
        result = connection.execute(
            sa.text("INSERT INTO native_tags (label, label_key) VALUES (:label, :label_key)"),
            {"label": row["label"], "label_key": _label_key(row["label"])},
        )
        tag_id = result.lastrowid
        connection.execute(
            sa.text(
                "INSERT INTO compat_tags "
                "(id, surface, remote_id, label, tag_id, retired) "
                "VALUES (:id, :surface, :remote_id, :label, :tag_id, 0)"
            ),
            {
                "id": row["id"],
                "surface": row["surface"],
                "remote_id": row["remote_id"],
                "label": row["label"],
                "tag_id": tag_id,
            },
        )
    op.drop_table("compat_tags_legacy")
    op.create_index(
        "uq_compat_tags_live_label",
        "compat_tags",
        ["surface", "label"],
        unique=True,
        sqlite_where=sa.text("retired = 0"),
    )
    op.create_index(
        "uq_compat_tags_live_identity",
        "compat_tags",
        ["surface", "tag_id"],
        unique=True,
        sqlite_where=sa.text("retired = 0"),
    )
    op.create_table(
        "target_tag_assignments",
        sa.Column("owner", sa.String(), primary_key=True),
        sa.Column("target_key", sa.String(), primary_key=True),
        sa.Column(
            "tag_id",
            sa.Integer(),
            sa.ForeignKey("native_tags.id", ondelete="RESTRICT"),
            primary_key=True,
        ),
    )
    op.create_table(
        "indexer_tag_scopes",
        sa.Column(
            "instance_key",
            sa.String(),
            sa.ForeignKey("plugin_instances.instance_key", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "tag_id",
            sa.Integer(),
            sa.ForeignKey("native_tags.id", ondelete="RESTRICT"),
            primary_key=True,
        ),
    )
    op.create_table(
        "compat_unresolved_tag_assignments",
        sa.Column("surface", sa.String(), primary_key=True),
        sa.Column("owner", sa.String(), primary_key=True),
        sa.Column("target_key", sa.String(), primary_key=True),
        sa.Column("remote_id", sa.Integer(), primary_key=True),
    )


def downgrade() -> None:
    op.drop_table("compat_unresolved_tag_assignments")
    op.drop_table("indexer_tag_scopes")
    op.drop_table("target_tag_assignments")
    op.rename_table("compat_tags", "compat_tags_native")
    op.create_table(
        "compat_tags",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("surface", sa.String(), nullable=False),
        sa.Column("remote_id", sa.Integer(), nullable=False),
        sa.Column("label", sa.String(), nullable=False),
        sa.UniqueConstraint("surface", "remote_id"),
        sa.UniqueConstraint("surface", "label"),
    )
    connection = op.get_bind()
    connection.execute(
        sa.text(
            "INSERT INTO compat_tags (id, surface, remote_id, label) "
            "SELECT id, surface, remote_id, label FROM compat_tags_native WHERE retired = 0"
        )
    )
    op.drop_table("compat_tags_native")
    op.drop_table("native_tags")
