"""Custom format labels, the renaming flag, and the compatibility projection.

Revision ID: 0014_compat_custom_format_ids
Revises: 0013_quality_surface
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0014_compat_custom_format_ids"
down_revision: str | None = "0013_quality_surface"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# The twin of 0012, for the other configuration record both surfaces address
# (ADR-0028 Decision 5). Without it, a host that had custom formats before this
# revision would answer them with no id at all — and every profile's
# `formatItems` names its formats by exactly these integers, so an unprojected
# format makes a profile's scores unresolvable rather than merely incomplete.
_SURFACES = ("radarr", "sonarr")
_RESOURCE = "customformat"

_projection = sa.table(
    "compat_resource_ids",
    sa.column("surface", sa.String),
    sa.column("resource", sa.String),
    sa.column("remote_id", sa.Integer),
    sa.column("native_key", sa.String),
    sa.column("retired", sa.Boolean),
)
_formats = sa.table(
    "custom_formats",
    sa.column("id", sa.Integer),
    sa.column("format_key", sa.String),
)


def upgrade() -> None:
    # Both columns are additive and carry what a syncing client sets and reads
    # back (ADR-0028 Decision 12). An existing format has no label for its
    # specifications and did not ask to appear in a renaming template, so the
    # empty string and false are the truth about it rather than a placeholder.
    op.add_column(
        "custom_formats",
        sa.Column(
            "include_when_renaming", sa.Boolean(), nullable=False, server_default=sa.text("0")
        ),
    )
    op.add_column(
        "custom_format_specifications",
        sa.Column("label", sa.String(), nullable=False, server_default=""),
    )

    connection = op.get_bind()
    # Insertion order, not key order, and `CustomFormatStore.replace` updates a
    # format's row in place so that order survives an edit — the same premise
    # 0012 depends on, and the same reason it has to be true.
    #
    # The same divergence 0012 records applies here: a format *removed* before
    # the upgrade left no row, so the survivors are numbered consecutively where
    # a fresh host would have skipped the retired integer and never reused it
    # (ADR-0025 Decision 5). Nothing in an unbackfilled database records what
    # that integer was.
    keys = [
        key
        for (key,) in connection.execute(
            sa.select(_formats.c.format_key).order_by(_formats.c.id)
        ).all()
    ]
    if not keys:
        return
    for surface in _SURFACES:
        _backfill(connection, surface, keys)


def _backfill(connection: sa.Connection, surface: str, keys: Sequence[str]) -> None:
    """Number the formats of one surface that have no id yet.

    Already-projected keys keep the integer they have, and numbering continues
    above the highest the pair has ever handed out — a retired one included.
    """

    projected = connection.execute(
        sa.select(_projection.c.remote_id, _projection.c.native_key).where(
            _projection.c.surface == surface,
            _projection.c.resource == _RESOURCE,
        )
    ).all()
    live = {native_key for _, native_key in projected}
    highest = max((remote_id for remote_id, _ in projected), default=0)
    rows: list[dict[str, object]] = []
    for key in keys:
        if key in live:
            continue
        highest += 1
        rows.append(
            {
                "surface": surface,
                "resource": _RESOURCE,
                "remote_id": highest,
                "native_key": key,
                "retired": False,
            }
        )
    if rows:
        connection.execute(sa.insert(_projection), rows)


def downgrade() -> None:
    connection = op.get_bind()
    connection.execute(sa.delete(_projection).where(_projection.c.resource == _RESOURCE))
    op.drop_column("custom_format_specifications", "label")
    op.drop_column("custom_formats", "include_when_renaming")
