"""Opt indexers synced before audiobooks existed out of them.

An indexer provisioned through a compatibility surface searches no audiobooks
until a person sets its categories; a blank field would search them. Indexers
added by hand keep the blank default, and a stated value is left alone.

Revision ID: 0066_audiobook_indexer_categories
Revises: 0065_organization_inode_text
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from typing import cast

import sqlalchemy as sa
from alembic import op

revision: str = "0066_audiobook_indexer_categories"
down_revision: str | None = "0065_organization_inode_text"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_PLUGINS = ("org.solarr.newznab", "org.solarr.torznab")
_FIELD = "audiobook_categories"


def _write(connection: sa.Connection, row_id: int, configuration: Mapping[str, str]) -> None:
    connection.execute(
        sa.text("UPDATE plugin_instances SET configuration_json = :configuration WHERE id = :id"),
        {"configuration": json.dumps(configuration, sort_keys=True), "id": row_id},
    )


def upgrade() -> None:
    connection = op.get_bind()
    rows = connection.execute(
        sa.text(
            "SELECT p.id, p.configuration_json FROM plugin_instances p "
            "JOIN compat_indexer_resources c ON c.instance_key = p.instance_key "
            "WHERE p.plugin_id IN :plugins"
        ).bindparams(sa.bindparam("plugins", expanding=True)),
        {"plugins": list(_PLUGINS)},
    ).all()
    for row_id, configuration_json in rows:
        configuration = cast(dict[str, str], json.loads(configuration_json))
        if _FIELD not in configuration:
            _write(connection, row_id, {**configuration, _FIELD: "none"})


def downgrade() -> None:
    # Code before this revision declares no such field, so it must not find it.
    connection = op.get_bind()
    rows = connection.execute(
        sa.text(
            "SELECT id, configuration_json FROM plugin_instances WHERE plugin_id IN :plugins"
        ).bindparams(sa.bindparam("plugins", expanding=True)),
        {"plugins": list(_PLUGINS)},
    ).all()
    for row_id, configuration_json in rows:
        configuration = cast(dict[str, str], json.loads(configuration_json))
        if configuration.pop(_FIELD, None) is not None:
            _write(connection, row_id, configuration)
