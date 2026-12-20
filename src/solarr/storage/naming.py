"""Durable naming settings per media owner (ADR-0050)."""

from __future__ import annotations

from collections.abc import Mapping

from sqlalchemy import Engine, delete, select

from solarr.transaction import store_session

from .schema import NamingSettingRow

__all__ = ["NamingSettingsStore"]


class NamingSettingsStore:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def values(self, owner: str) -> dict[str, str]:
        """The saved settings of one owner; an unsaved setting is absent."""

        with store_session(self._engine) as session:
            rows = session.scalars(
                select(NamingSettingRow).where(NamingSettingRow.owner == owner)
            ).all()
            return {row.setting_key: row.value for row in rows}

    def replace(self, owner: str, values: Mapping[str, str]) -> None:
        """Store exactly ``values`` as the owner's settings, in one transaction."""

        with store_session(self._engine) as session, session.begin():
            session.execute(delete(NamingSettingRow).where(NamingSettingRow.owner == owner))
            session.add_all(
                NamingSettingRow(owner=owner, setting_key=key, value=value)
                for key, value in values.items()
            )
