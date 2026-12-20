"""Durable host-wide settings, one value per key (ADR-0049)."""

from __future__ import annotations

from sqlalchemy import Engine

from solarr.transaction import store_session

from .schema import HostSettingRow

__all__ = ["HostSettingsStore"]


class HostSettingsStore:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def get(self, key: str) -> str | None:
        """The saved value of one setting; None when it was never saved."""

        with store_session(self._engine) as session:
            row = session.get(HostSettingRow, key)
            return None if row is None else row.value

    def set(self, key: str, value: str) -> None:
        with store_session(self._engine) as session, session.begin():
            session.merge(HostSettingRow(setting_key=key, value=value))
