"""Durable configured plugin instances, separate from installed and running code."""

from __future__ import annotations

import json
import re
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, cast

from sqlalchemy import ColumnElement, CursorResult, Delete, Engine, delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from solarr.transaction import store_session

from .schema import (
    IndexerTagScopeRow,
    NativeTagRow,
    PluginConfigurationHistoryRow,
    PluginInstanceRow,
)
from .snapshot import read_snapshot

_SLUG = re.compile(r"[^a-z0-9]+")
#: A derived key addresses the instance in URLs and logs; a long name need not.
_KEY_LENGTH = 48


@dataclass(frozen=True, slots=True)
class PluginInstance:
    id: int | None
    key: str
    name: str
    plugin_id: str
    config_schema_version: int
    configuration: Mapping[str, str] = field(repr=False)
    enabled: bool = True
    provenance: str | None = None
    notification_events: tuple[str, ...] | None = None
    tag_ids: tuple[int, ...] = ()

    def __post_init__(self) -> None:
        for value, label in (
            (self.key, "instance key"),
            (self.name, "name"),
            (self.plugin_id, "plugin ID"),
        ):
            if not value.strip():
                raise ValueError(f"{label} must be non-blank")
        if self.config_schema_version < 1:
            raise ValueError("configuration-schema version must be positive")


class PluginInstanceStore:
    """Durable instances of exactly one contract kind.

    Instance keys stay unique across the whole table, but one kind's
    lifecycle can never see, replace, or remove another kind's instances
    (ADR-0021 Decision 2).
    """

    def __init__(self, engine: Engine, *, kind: str) -> None:
        if not kind.strip():
            raise ValueError("plugin instance kind must be non-blank")
        self._engine = engine
        self._kind = kind

    def add(self, instance: PluginInstance) -> PluginInstance:
        with store_session(self._engine) as session, session.begin():
            if (
                session.scalar(
                    select(PluginInstanceRow.id).where(
                        PluginInstanceRow.instance_key == instance.key
                    )
                )
                is not None
            ):
                raise FileExistsError(f"plugin instance already exists: {instance.key!r}")
            row = self._row(instance)
            session.add(row)
            try:
                session.flush()
            except IntegrityError:
                # Another process took the key after the check above.
                raise FileExistsError(f"plugin instance already exists: {instance.key!r}") from None
            self._replace_tag_scope(session, instance)
            return self._value(row, session)

    def replace(self, instance: PluginInstance) -> PluginInstance:
        with store_session(self._engine) as session, session.begin():
            row = session.scalar(select(PluginInstanceRow).where(*self._match(instance.key)))
            if row is None:
                raise LookupError(f"unknown plugin instance: {instance.key!r}")
            if row.plugin_id != instance.plugin_id:
                # Kept settings belong to the plugin they were written for.
                session.execute(self._kept_copies(row.id))
            elif instance.config_schema_version > row.config_schema_version:
                # As a conversion keeps them: a later rollback restores these, the latest.
                self._keep(session, row)
            elif instance.config_schema_version < row.config_schema_version:
                # As a restore drops them: newer copies predate this save.
                session.execute(
                    self._kept_copies(row.id).where(
                        PluginConfigurationHistoryRow.config_schema_version
                        > instance.config_schema_version
                    )
                )
            row.name = instance.name
            row.plugin_id = instance.plugin_id
            row.config_schema_version = instance.config_schema_version
            row.configuration_json = json.dumps(dict(instance.configuration), sort_keys=True)
            row.enabled = instance.enabled
            row.provenance = instance.provenance
            row.notification_events_json = (
                None
                if instance.notification_events is None
                else json.dumps(instance.notification_events)
            )
            self._replace_tag_scope(session, instance)
            session.flush()
            return self._value(row, session)

    def convert(
        self, instance: PluginInstance, version: int, configuration: Mapping[str, str]
    ) -> PluginInstance:
        """Store ``configuration`` as version ``version`` in one transaction (ADR-0082).

        Going up, the settings the row holds now are kept for its plugin and
        their version, replacing an older copy of that version. Going down, a
        restore after a rollback, nothing is kept and every copy newer than
        ``version`` goes: it predates edits made since, and restoring it later
        would bring stale settings back.
        """

        with store_session(self._engine) as session, session.begin():
            row = session.scalar(select(PluginInstanceRow).where(*self._match(instance.key)))
            if row is None or row.id != instance.id:
                raise LookupError(f"unknown plugin instance: {instance.key!r}")
            if version < row.config_schema_version:
                session.execute(
                    self._kept_copies(row.id).where(
                        PluginConfigurationHistoryRow.config_schema_version > version
                    )
                )
            else:
                self._keep(session, row)
            row.config_schema_version = version
            row.configuration_json = json.dumps(dict(configuration), sort_keys=True)
            session.flush()
            return self._value(row, session)

    @staticmethod
    def _keep(session: Session, row: PluginInstanceRow) -> None:
        kept = session.scalar(
            select(PluginConfigurationHistoryRow).where(
                PluginConfigurationHistoryRow.instance_id == row.id,
                PluginConfigurationHistoryRow.plugin_id == row.plugin_id,
                PluginConfigurationHistoryRow.config_schema_version == row.config_schema_version,
            )
        )
        saved_at = datetime.now(UTC).replace(tzinfo=None)
        if kept is None:
            session.add(
                PluginConfigurationHistoryRow(
                    instance_id=row.id,
                    plugin_id=row.plugin_id,
                    config_schema_version=row.config_schema_version,
                    configuration_json=row.configuration_json,
                    saved_at=saved_at,
                )
            )
        else:
            kept.configuration_json = row.configuration_json
            kept.saved_at = saved_at

    def kept(self, key: str, plugin_id: str, version: int) -> Mapping[str, str] | None:
        """The settings ``key`` had as version ``version`` of ``plugin_id``, if kept."""

        with read_snapshot(self._engine) as session:
            stored = session.scalar(
                select(PluginConfigurationHistoryRow.configuration_json)
                .join(
                    PluginInstanceRow,
                    PluginInstanceRow.id == PluginConfigurationHistoryRow.instance_id,
                )
                .where(
                    *self._match(key),
                    PluginConfigurationHistoryRow.plugin_id == plugin_id,
                    PluginConfigurationHistoryRow.config_schema_version == version,
                )
            )
        return None if stored is None else _settings(stored)

    def remove(self, key: str) -> None:
        with store_session(self._engine) as session, session.begin():
            instance_id = session.scalar(select(PluginInstanceRow.id).where(*self._match(key)))
            if instance_id is not None:
                session.execute(self._kept_copies(instance_id))
            deleted = cast(
                "CursorResult[Any]",
                session.execute(delete(PluginInstanceRow).where(*self._match(key))),
            )
            if deleted.rowcount == 0:
                raise LookupError(f"unknown plugin instance: {key!r}")

    def free_key(self, name: str) -> str:
        """The key a new instance named ``name`` takes: a slug of it, disambiguated.

        Keys are unique across every kind, so "Jellyfin" beside an indexer
        already keyed ``jellyfin`` becomes ``jellyfin-2``, as compat custom
        formats disambiguate. Accents fold to ASCII; a name with nothing
        left falls back to the kind. Callers allocate and add inside one
        write so no other add can take the key in between.
        """

        folded = unicodedata.normalize("NFKD", name.casefold())
        slug = _SLUG.sub("-", folded.encode("ascii", "ignore").decode()).strip("-")
        slug = slug[:_KEY_LENGTH].rstrip("-") or self._kind
        with store_session(self._engine) as session:
            taken = set(
                session.scalars(
                    select(PluginInstanceRow.instance_key).where(
                        PluginInstanceRow.instance_key.startswith(slug, autoescape=True)
                    )
                )
            )
        if slug not in taken:
            return slug
        suffix = 2
        while f"{slug}-{suffix}" in taken:
            suffix += 1
        return f"{slug}-{suffix}"

    def get(self, key: str) -> PluginInstance:
        with read_snapshot(self._engine) as session:
            row = session.scalar(select(PluginInstanceRow).where(*self._match(key)))
            if row is None:
                raise LookupError(f"unknown plugin instance: {key!r}")
            return self._value(row, session)

    def list(self) -> tuple[PluginInstance, ...]:
        with read_snapshot(self._engine) as session:
            rows = session.scalars(
                select(PluginInstanceRow)
                .where(PluginInstanceRow.kind == self._kind)
                .order_by(PluginInstanceRow.id)
            ).all()
            scopes: dict[str, list[int]] = {row.instance_key: [] for row in rows}
            for instance_key, tag_id in session.execute(
                select(IndexerTagScopeRow.instance_key, IndexerTagScopeRow.tag_id)
                .where(IndexerTagScopeRow.instance_key.in_(scopes or ("",)))
                .order_by(IndexerTagScopeRow.instance_key, IndexerTagScopeRow.tag_id)
            ):
                scopes[instance_key].append(tag_id)
            return tuple(
                self._value(row, session, tag_ids=tuple(scopes[row.instance_key])) for row in rows
            )

    def _replace_tag_scope(self, session: Session, instance: PluginInstance) -> None:
        if instance.tag_ids and self._kind != "indexer":
            raise ValueError("tag scope requires an indexer instance")
        requested = tuple(dict.fromkeys(instance.tag_ids))
        for tag_id in requested:
            if session.get(NativeTagRow, tag_id) is None:
                raise LookupError(f"unknown tag: {tag_id}")
        session.execute(
            delete(IndexerTagScopeRow).where(IndexerTagScopeRow.instance_key == instance.key)
        )
        session.add_all(
            IndexerTagScopeRow(instance_key=instance.key, tag_id=tag_id) for tag_id in requested
        )

    @staticmethod
    def _kept_copies(instance_id: int) -> Delete:
        return delete(PluginConfigurationHistoryRow).where(
            PluginConfigurationHistoryRow.instance_id == instance_id
        )

    def _match(self, key: str) -> tuple[ColumnElement[bool], ...]:
        return (
            PluginInstanceRow.instance_key == key,
            PluginInstanceRow.kind == self._kind,
        )

    def _row(self, instance: PluginInstance) -> PluginInstanceRow:
        return PluginInstanceRow(
            instance_key=instance.key,
            kind=self._kind,
            name=instance.name,
            plugin_id=instance.plugin_id,
            config_schema_version=instance.config_schema_version,
            configuration_json=json.dumps(dict(instance.configuration), sort_keys=True),
            enabled=instance.enabled,
            provenance=instance.provenance,
            notification_events_json=(
                None
                if instance.notification_events is None
                else json.dumps(instance.notification_events)
            ),
        )

    @staticmethod
    def _value(
        row: PluginInstanceRow, session: Session, *, tag_ids: tuple[int, ...] | None = None
    ) -> PluginInstance:
        configuration = _settings(row.configuration_json)
        return PluginInstance(
            row.id,
            row.instance_key,
            row.name,
            row.plugin_id,
            row.config_schema_version,
            configuration,
            row.enabled,
            row.provenance,
            None
            if row.notification_events_json is None
            else tuple(json.loads(row.notification_events_json)),
            tag_ids
            if tag_ids is not None
            else tuple(
                session.scalars(
                    select(IndexerTagScopeRow.tag_id)
                    .where(IndexerTagScopeRow.instance_key == row.instance_key)
                    .order_by(IndexerTagScopeRow.tag_id)
                ).all()
            ),
        )


def _settings(stored: str) -> dict[str, str]:
    raw: object = json.loads(stored)
    if not isinstance(raw, dict):
        raise TypeError("stored plugin configuration is malformed")
    raw_mapping = cast(dict[object, object], raw)
    if any(
        not isinstance(key, str) or not isinstance(value, str) for key, value in raw_mapping.items()
    ):
        raise ValueError("stored plugin configuration is malformed")
    return cast(dict[str, str], raw_mapping)
