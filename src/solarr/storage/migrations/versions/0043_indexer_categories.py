"""Carry a syncing client's categories into indexers synced before they were read.

An indexer provisioned through a compatibility surface keeps the upstream
document as received, its category fields included, but its instance
configuration was built without them, so every search went to every indexer.
The client sees its own values echoed back and never resends them. This fills
each search kind's categories as the surface's translation now does: Sonarr's
``categories`` and ``animeCategories`` for series and anime, Radarr's
``categories`` for movies, an empty list as ``none``, and ``none`` for a kind
the surface's application never searches. A kind the configuration already
states is left alone.

Revision ID: 0043_indexer_categories
Revises: 0042_root_folder_path_keys
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from typing import Any, cast

import sqlalchemy as sa
from alembic import op

revision: str = "0043_indexer_categories"
down_revision: str | None = "0042_root_folder_path_keys"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_PLUGINS = ("org.solarr.newznab", "org.solarr.torznab")
_NONE = "none"
_FIELDS: Mapping[str, Mapping[str, str | None]] = {
    "sonarr": {
        "tv_categories": "categories",
        "anime_categories": "animeCategories",
        "movie_categories": None,
    },
    "radarr": {
        "tv_categories": None,
        "anime_categories": None,
        "movie_categories": "categories",
    },
}
_ALL_FIELDS = ("tv_categories", "anime_categories", "movie_categories")


def _field_values(document_json: str) -> dict[str, object]:
    try:
        document: object = json.loads(document_json)
    except ValueError:
        return {}
    if not isinstance(document, Mapping):
        return {}
    fields = cast(Mapping[str, Any], document).get("fields")
    values: dict[str, object] = {}
    if not isinstance(fields, list):
        return values
    for field in cast("list[object]", fields):
        if not isinstance(field, Mapping):
            continue
        entry = cast(Mapping[str, object], field)
        name = entry.get("name")
        if isinstance(name, str):
            values[name] = entry.get("value")
    return values


def _stated(surface: str, document_json: str) -> dict[str, str]:
    fields = _field_values(document_json)
    stated: dict[str, str] = {}
    for configuration_field, upstream_field in _FIELDS.get(surface, {}).items():
        if upstream_field is None:
            stated[configuration_field] = _NONE
            continue
        value = fields.get(upstream_field)
        if not isinstance(value, list):
            continue
        listed = cast("list[object]", value)
        categories = [
            category
            for category in listed
            if isinstance(category, int) and not isinstance(category, bool) and category > 0
        ]
        if len(categories) != len(listed):
            continue
        stated[configuration_field] = (
            ",".join(str(category) for category in dict.fromkeys(categories)) or _NONE
        )
    return stated


def _write(connection: sa.Connection, row_id: int, configuration: Mapping[str, str]) -> None:
    connection.execute(
        sa.text("UPDATE plugin_instances SET configuration_json = :configuration WHERE id = :id"),
        {"configuration": json.dumps(configuration, sort_keys=True), "id": row_id},
    )


def upgrade() -> None:
    connection = op.get_bind()
    rows = connection.execute(
        sa.text(
            "SELECT p.id, p.configuration_json, c.surface, c.document_json "
            "FROM plugin_instances p JOIN compat_indexer_resources c "
            "ON c.instance_key = p.instance_key WHERE p.plugin_id IN :plugins"
        ).bindparams(sa.bindparam("plugins", expanding=True)),
        {"plugins": list(_PLUGINS)},
    ).all()
    for row_id, configuration_json, surface, document_json in rows:
        configuration = cast(dict[str, str], json.loads(configuration_json))
        missing = {
            field: value
            for field, value in _stated(surface, document_json).items()
            if field not in configuration
        }
        if missing:
            _write(connection, row_id, {**configuration, **missing})


def downgrade() -> None:
    # Code before this revision declares no such fields, so it must not find them.
    connection = op.get_bind()
    rows = connection.execute(
        sa.text(
            "SELECT id, configuration_json FROM plugin_instances WHERE plugin_id IN :plugins"
        ).bindparams(sa.bindparam("plugins", expanding=True)),
        {"plugins": list(_PLUGINS)},
    ).all()
    for row_id, configuration_json in rows:
        configuration = cast(dict[str, str], json.loads(configuration_json))
        kept = {key: value for key, value in configuration.items() if key not in _ALL_FIELDS}
        if len(kept) != len(configuration):
            _write(connection, row_id, kept)
