"""Plugin instances a new host starts with, offered once (ADR-0083)."""

from __future__ import annotations

from collections.abc import Sequence

from sqlalchemy import Engine, select

from solarr.transaction import store_session

from .plugins import PluginInstance, PluginInstanceStore
from .schema import HostSettingRow, PluginInstanceRow, UserRow

__all__ = ["offer_default_instances"]


def offer_default_instances(
    engine: Engine, *, kind: str, marker: str, instances: Sequence[PluginInstance]
) -> bool:
    """Add ``instances`` to a new host, and record the offer whatever the host is.

    New is no account and no plugin instance of any kind. The ``marker`` host
    setting makes the offer once, so an instance a person removes stays removed
    even on a host that looks new again. Call it inside one host write, which
    keeps the marker and the instances together. Returns whether it added them.
    """

    with store_session(engine) as session, session.begin():
        if session.get(HostSettingRow, marker) is not None:
            return False
        new_host = (
            session.scalar(select(UserRow.id).limit(1)) is None
            and session.scalar(select(PluginInstanceRow.id).limit(1)) is None
        )
        session.add(HostSettingRow(setting_key=marker, value="true"))
    if not new_host or not instances:
        return False
    store = PluginInstanceStore(engine, kind=kind)
    for instance in instances:
        store.add(instance)
    return True
