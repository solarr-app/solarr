"""Durable failure back-off per plugin instance (ADR-0059)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import Engine, delete, select

from solarr.transaction import store_session

from .schema import ProviderStatusRow

__all__ = ["ProviderStatus", "ProviderStatusStore"]


def _store_time(value: datetime | None) -> datetime | None:
    return None if value is None else value.astimezone(UTC).replace(tzinfo=None)


def _load_time(value: datetime | None) -> datetime | None:
    return None if value is None else value.replace(tzinfo=UTC)


@dataclass(frozen=True, slots=True)
class ProviderStatus:
    """Upstream's ``ProviderStatusBase`` for one instance."""

    key: str
    escalation_level: int = 0
    initial_failure: datetime | None = None
    most_recent_failure: datetime | None = None
    disabled_until: datetime | None = None

    def disabled(self, now: datetime) -> bool:
        return self.disabled_until is not None and self.disabled_until > now


class ProviderStatusStore:
    def __init__(self, engine: Engine, *, kind: str) -> None:
        self._engine = engine
        self._kind = kind

    def all(self) -> dict[str, ProviderStatus]:
        with store_session(self._engine) as session:
            rows = session.scalars(
                select(ProviderStatusRow).where(ProviderStatusRow.kind == self._kind)
            ).all()
            return {
                row.instance_key: ProviderStatus(
                    row.instance_key,
                    row.escalation_level,
                    _load_time(row.initial_failure),
                    _load_time(row.most_recent_failure),
                    _load_time(row.disabled_until),
                )
                for row in rows
            }

    def save(self, status: ProviderStatus) -> None:
        with store_session(self._engine) as session, session.begin():
            session.merge(
                ProviderStatusRow(
                    kind=self._kind,
                    instance_key=status.key,
                    escalation_level=status.escalation_level,
                    initial_failure=_store_time(status.initial_failure),
                    most_recent_failure=_store_time(status.most_recent_failure),
                    disabled_until=_store_time(status.disabled_until),
                )
            )

    def forget(self, key: str) -> None:
        with store_session(self._engine) as session, session.begin():
            session.execute(
                delete(ProviderStatusRow).where(
                    ProviderStatusRow.kind == self._kind, ProviderStatusRow.instance_key == key
                )
            )
