"""Carry a syncing client's minimum seeders into indexers synced before it was read.

A Torznab indexer provisioned through a compatibility surface keeps the
upstream document as received, ``minimumSeeders`` included, but its instance
configuration was built without it. The client sees its own value echoed back and
never resends it, so without this the adapter would hold its default of 1
whatever the sync profile says. A configuration that already states a minimum
is left alone.

Revision ID: 0037_torznab_minimum_seeders
Revises: 0036_job_state_index
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from typing import Any, cast

import sqlalchemy as sa
from alembic import op

revision: str = "0037_torznab_minimum_seeders"
down_revision: str | None = "0036_job_state_index"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TORZNAB = "org.solarr.torznab"
_FIELD = "minimum_seeders"


def _stated_minimum(document_json: str) -> int | None:
    try:
        document: object = json.loads(document_json)
    except ValueError:
        return None
    if not isinstance(document, Mapping):
        return None
    fields = cast(Mapping[str, Any], document).get("fields")
    if not isinstance(fields, list):
        return None
    for field in cast("list[object]", fields):
        if not isinstance(field, Mapping):
            continue
        entry = cast(Mapping[str, object], field)
        if entry.get("name") != "minimumSeeders":
            continue
        value = entry.get("value")
        if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
            return value
        return None
    return None


def upgrade() -> None:
    connection = op.get_bind()
    rows = connection.execute(
        sa.text(
            "SELECT p.id, p.configuration_json, c.document_json "
            "FROM plugin_instances p JOIN compat_indexer_resources c "
            "ON c.instance_key = p.instance_key WHERE p.plugin_id = :plugin"
        ),
        {"plugin": _TORZNAB},
    ).all()
    for row_id, configuration_json, document_json in rows:
        minimum = _stated_minimum(document_json)
        configuration = cast(dict[str, str], json.loads(configuration_json))
        if minimum is None or _FIELD in configuration:
            continue
        configuration[_FIELD] = str(minimum)
        connection.execute(
            sa.text(
                "UPDATE plugin_instances SET configuration_json = :configuration WHERE id = :id"
            ),
            {"configuration": json.dumps(configuration, sort_keys=True), "id": row_id},
        )


def downgrade() -> None:
    # Code before this revision declares no such field, so it must not find one.
    connection = op.get_bind()
    rows = connection.execute(
        sa.text("SELECT id, configuration_json FROM plugin_instances WHERE plugin_id = :plugin"),
        {"plugin": _TORZNAB},
    ).all()
    for row_id, configuration_json in rows:
        configuration = cast(dict[str, str], json.loads(configuration_json))
        if configuration.pop(_FIELD, None) is None:
            continue
        connection.execute(
            sa.text(
                "UPDATE plugin_instances SET configuration_json = :configuration WHERE id = :id"
            ),
            {"configuration": json.dumps(configuration, sort_keys=True), "id": row_id},
        )
