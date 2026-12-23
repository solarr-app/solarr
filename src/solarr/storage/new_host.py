"""Whether anyone has set this host up yet (ADR-0083)."""

from __future__ import annotations

from sqlalchemy import Engine, select

from solarr.transaction import store_session

from .schema import PluginInstanceRow, UserRow

__all__ = ["is_new_host"]


def is_new_host(engine: Engine) -> bool:
    """True with no account and no plugin instance of any kind."""

    with store_session(engine) as session:
        return (
            session.scalar(select(UserRow.id).limit(1)) is None
            and session.scalar(select(PluginInstanceRow.id).limit(1)) is None
        )
