"""Per-account interface preferences documents (ADR-0062)."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import Engine
from sqlalchemy.exc import IntegrityError

from solarr.transaction import store_session

from .schema import UserInterfacePreferencesRow

__all__ = ["InterfacePreferenceStore"]


class InterfacePreferenceStore:
    """The stored JSON text per account; validation belongs to the caller."""

    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def get(self, user_id: int) -> str | None:
        """The account's saved document; None when it never saved one."""

        with store_session(self._engine) as session:
            row = session.get(UserInterfacePreferencesRow, user_id)
            return None if row is None else row.document

    def set(self, user_id: int, document: str, now: datetime) -> None:
        """Save the document; LookupError when the account no longer exists."""

        try:
            with store_session(self._engine) as session, session.begin():
                session.merge(
                    UserInterfacePreferencesRow(
                        user_id=user_id,
                        document=document,
                        updated_at=now.astimezone(UTC).replace(tzinfo=None),
                    )
                )
        except IntegrityError:
            raise LookupError(f"unknown user: {user_id}") from None
