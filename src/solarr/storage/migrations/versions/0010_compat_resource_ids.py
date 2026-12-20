"""Surface-scoped compatibility resource ids.

Revision ID: 0010_compat_resource_ids
Revises: 0009_import_mappings
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0010_compat_resource_ids"
down_revision: str | None = "0009_import_mappings"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _native_target_key(owner: str, target_key: str) -> str:
    """A frozen copy of the store's key spelling as of this revision.

    Importing the live spelling would let a later rename change what this
    migration means for anyone who has not run it yet, which is the silent
    rebinding ADR-0025 exists to prevent. The copy is deliberate; a test asserts
    the two still agree, so a divergence fails loudly instead.
    """

    return f"{owner}/{target_key}"


def _native_item_key(target_key: str, item_key: str) -> str:
    return f"{target_key}/{item_key}"


_projection = sa.table(
    "compat_resource_ids",
    sa.column("surface", sa.String),
    sa.column("resource", sa.String),
    sa.column("remote_id", sa.Integer),
    sa.column("native_key", sa.String),
    sa.column("retired", sa.Boolean),
)
_targets = sa.table(
    "library_targets",
    sa.column("id", sa.Integer),
    sa.column("owner", sa.String),
    sa.column("target_key", sa.String),
)
_items = sa.table(
    "media_items",
    sa.column("target_id", sa.Integer),
    sa.column("item_key", sa.String),
)
_files = sa.table(
    "item_files",
    sa.column("owner", sa.String),
    sa.column("target_key", sa.String),
    sa.column("item_key", sa.String),
)
_tv_targets = sa.table("tv_targets", sa.column("target_id", sa.Integer))
_movie_targets = sa.table("movie_targets", sa.column("target_id", sa.Integer))


def _target_keys(connection: sa.Connection, kind: sa.TableClause) -> tuple[str, ...]:
    rows = connection.execute(
        sa.select(_targets.c.owner, _targets.c.target_key).join(
            kind, kind.c.target_id == _targets.c.id
        )
    ).all()
    return tuple(_native_target_key(owner, target_key) for owner, target_key in rows)


def _item_keys(connection: sa.Connection, kind: sa.TableClause) -> tuple[str, ...]:
    rows = connection.execute(
        sa.select(_targets.c.owner, _targets.c.target_key, _items.c.item_key)
        .join(_items, _items.c.target_id == _targets.c.id)
        .join(kind, kind.c.target_id == _targets.c.id)
    ).all()
    return tuple(
        _native_item_key(_native_target_key(owner, target_key), item_key)
        for owner, target_key, item_key in rows
    )


def _file_keys(connection: sa.Connection, kind: sa.TableClause) -> tuple[str, ...]:
    rows = connection.execute(
        sa.select(_files.c.owner, _files.c.target_key, _files.c.item_key)
        .join(
            _targets,
            sa.and_(
                _targets.c.owner == _files.c.owner,
                _targets.c.target_key == _files.c.target_key,
            ),
        )
        .join(kind, kind.c.target_id == _targets.c.id)
    ).all()
    return tuple(
        _native_item_key(_native_target_key(owner, target_key), item_key)
        for owner, target_key, item_key in rows
    )


def _backfill(connection: sa.Connection, surface: str, resource: str, keys: Sequence[str]) -> None:
    """Number one pair's existing records in ascending native-key order.

    The order is the key's, not the query's, so the first exposure of a library
    that predates the table is reproducible rather than dependent on row order
    or on which tool asked first (ADR-0025 Decision 4).
    """

    if not keys:
        return
    connection.execute(
        sa.insert(_projection),
        [
            {
                "surface": surface,
                "resource": resource,
                "remote_id": remote_id,
                "native_key": native_key,
                "retired": False,
            }
            for remote_id, native_key in enumerate(sorted(keys), start=1)
        ],
    )


def upgrade() -> None:
    op.create_table(
        "compat_resource_ids",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("surface", sa.String(), nullable=False),
        sa.Column("resource", sa.String(), nullable=False),
        sa.Column("remote_id", sa.Integer(), nullable=False),
        # Nullable because retirement NULLs the key while keeping the row, so
        # the retired integer stays reserved and a re-created record can be
        # projected again without colliding on the unique key.
        sa.Column("native_key", sa.String(), nullable=True),
        sa.Column("retired", sa.Boolean(), nullable=False),
        sa.UniqueConstraint("surface", "resource", "remote_id"),
        sa.UniqueConstraint("surface", "resource", "native_key"),
    )

    connection = op.get_bind()
    # Which native record each resource addresses is ADR-0025 Decision 3. A
    # movie projects onto its target, so its edition items are backfilled as
    # nothing: they are unaddressable through the compatibility surfaces.
    _backfill(connection, "sonarr", "series", _target_keys(connection, _tv_targets))
    _backfill(connection, "sonarr", "episode", _item_keys(connection, _tv_targets))
    _backfill(connection, "sonarr", "episodeFile", _file_keys(connection, _tv_targets))
    _backfill(connection, "radarr", "movie", _target_keys(connection, _movie_targets))
    _backfill(connection, "radarr", "movieFile", _file_keys(connection, _movie_targets))


def downgrade() -> None:
    op.drop_table("compat_resource_ids")
