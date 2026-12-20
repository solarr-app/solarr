"""Backfill the quality profile compatibility projection.

Revision ID: 0012_compat_quality_profile_ids
Revises: 0011_library_identification
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0012_compat_quality_profile_ids"
down_revision: str | None = "0011_library_identification"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# A quality profile is a configuration record both surfaces address, numbered
# independently on each (ADR-0025 Decision 2). 0010 backfilled the library
# resources and missed this one, so every profile that predates this revision
# has no id on either surface — and because every series and movie row carries a
# `qualityProfileId`, an unprojected profile makes the whole library answer
# upstream's "no such profile" sentinel.
_SURFACES = ("radarr", "sonarr")
_RESOURCE = "qualityprofile"

_projection = sa.table(
    "compat_resource_ids",
    sa.column("surface", sa.String),
    sa.column("resource", sa.String),
    sa.column("remote_id", sa.Integer),
    sa.column("native_key", sa.String),
    sa.column("retired", sa.Boolean),
)
_profiles = sa.table(
    "quality_profiles",
    sa.column("id", sa.Integer),
    sa.column("profile_key", sa.String),
)


def upgrade() -> None:
    connection = op.get_bind()
    # Insertion order, not key order. `QualityProfileStore.add` allocates
    # `max + 1` as each profile is stored and `replace` updates a profile's row
    # in place, so on a host that had this projection from the start the
    # integers follow the order the profiles were added — and
    # `quality_profiles.id` is the only record of that order this database
    # keeps. Backfilling in key order instead would number an upgraded host's
    # profiles differently from a fresh host given the same sequence of adds,
    # and a Recyclarr config addressing `qualityprofile/1` would mean two
    # different profiles depending on which host answered.
    #
    # One divergence this cannot close: a profile *removed* before the upgrade
    # leaves no row behind, so the survivors are numbered consecutively here
    # where a fresh host would have skipped the retired profile's integer and
    # never reused it (ADR-0025 Decision 5). The retired integer is not
    # recorded anywhere an unbackfilled database can be read from, so no code
    # can recover it. An upgraded host therefore agrees with a fresh one only
    # about databases whose profiles were all added and edited, never removed.
    keys = [
        key
        for (key,) in connection.execute(
            sa.select(_profiles.c.profile_key).order_by(_profiles.c.id)
        ).all()
    ]
    if not keys:
        return
    for surface in _SURFACES:
        _backfill(connection, surface, keys)


def _backfill(connection: sa.Connection, surface: str, keys: Sequence[str]) -> None:
    """Number the profiles of one surface that have no id yet.

    Already-projected keys keep the integer they have and are skipped, and
    numbering continues above the highest integer the pair has ever handed out
    — a retired one included, so a retired integer is never reassigned
    (ADR-0025 Decision 5).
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
