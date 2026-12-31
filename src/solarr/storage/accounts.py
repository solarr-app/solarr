"""SQLite persistence for user accounts and their sessions (ADR-0054)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, cast

from sqlalchemy import CursorResult, Engine, delete, func, select, update
from sqlalchemy.orm import Session

from solarr.accounts.service import Account, Role, StoredSession
from solarr.transaction import store_session

from .schema import UserRow, UserSessionRow

__all__ = ["AccountStore"]


def _store_time(value: datetime) -> datetime:
    return value.astimezone(UTC).replace(tzinfo=None)


def _load_time(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC)


def _account(row: UserRow) -> Account:
    return Account(
        row.id,
        row.username,
        cast(Role, row.role),
        _load_time(row.created_at),
        _load_time(row.updated_at),
        auth_server_key=row.auth_server_key,
        external_user_id=row.external_user_id,
    )


class AccountStore:
    """Accounts as values; password hashes leave only through ``credentials``."""

    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def count(self) -> int:
        with store_session(self._engine) as session:
            return session.scalar(select(func.count()).select_from(UserRow)) or 0

    def count_role(self, role: Role) -> int:
        with store_session(self._engine) as session:
            return (
                session.scalar(
                    select(func.count()).select_from(UserRow).where(UserRow.role == role)
                )
                or 0
            )

    def list(self) -> tuple[Account, ...]:
        with store_session(self._engine) as session:
            rows = session.scalars(select(UserRow).order_by(UserRow.username_key)).all()
            return tuple(_account(row) for row in rows)

    def get(self, user_id: int) -> Account:
        with store_session(self._engine) as session:
            return _account(self._row(session, user_id))

    def credentials(self, username_key: str) -> tuple[Account, str | None] | None:
        with store_session(self._engine) as session:
            row = session.scalar(select(UserRow).where(UserRow.username_key == username_key))
            return None if row is None else (_account(row), row.password_hash)

    def by_external(self, server_key: str, external_user_id: str) -> Account | None:
        with store_session(self._engine) as session:
            row = session.scalar(
                select(UserRow).where(
                    UserRow.auth_server_key == server_key,
                    UserRow.external_user_id == external_user_id,
                )
            )
            return None if row is None else _account(row)

    def servers_with_external_accounts(self) -> frozenset[str]:
        with store_session(self._engine) as session:
            keys = session.scalars(
                select(UserRow.auth_server_key)
                .where(UserRow.auth_server_key.is_not(None))
                .distinct()
            ).all()
            return frozenset(key for key in keys if key is not None)

    def password_hash(self, user_id: int) -> str | None:
        with store_session(self._engine) as session:
            return self._row(session, user_id).password_hash

    def add(
        self, username: str, username_key: str, password_hash: str, role: Role, now: datetime
    ) -> Account:
        with store_session(self._engine) as session, session.begin():
            row = UserRow(
                username=username,
                username_key=username_key,
                password_hash=password_hash,
                role=role,
                created_at=_store_time(now),
                updated_at=_store_time(now),
            )
            session.add(row)
            session.flush()
            return _account(row)

    def add_external(
        self,
        username: str,
        username_key: str,
        auth_server_key: str,
        external_user_id: str,
        role: Role,
        now: datetime,
    ) -> Account:
        with store_session(self._engine) as session, session.begin():
            row = UserRow(
                username=username,
                username_key=username_key,
                password_hash=None,
                auth_server_key=auth_server_key,
                external_user_id=external_user_id,
                role=role,
                created_at=_store_time(now),
                updated_at=_store_time(now),
            )
            session.add(row)
            session.flush()
            return _account(row)

    def link_external(
        self, user_id: int, auth_server_key: str, external_user_id: str, now: datetime
    ) -> Account:
        with store_session(self._engine) as session, session.begin():
            row = self._row(session, user_id)
            row.password_hash = None
            row.auth_server_key = auth_server_key
            row.external_user_id = external_user_id
            row.updated_at = _store_time(now)
            session.flush()
            return _account(row)

    def unlink_external(self, user_id: int, password_hash: str, now: datetime) -> Account:
        with store_session(self._engine) as session, session.begin():
            row = self._row(session, user_id)
            row.password_hash = password_hash
            row.auth_server_key = None
            row.external_user_id = None
            row.updated_at = _store_time(now)
            session.flush()
            return _account(row)

    def rename(self, user_id: int, username: str, username_key: str, now: datetime) -> Account:
        with store_session(self._engine) as session, session.begin():
            row = self._row(session, user_id)
            row.username = username
            row.username_key = username_key
            row.updated_at = _store_time(now)
            session.flush()
            return _account(row)

    def update(
        self, user_id: int, *, role: Role | None, password_hash: str | None, now: datetime
    ) -> Account:
        with store_session(self._engine) as session, session.begin():
            row = self._row(session, user_id)
            if role is not None:
                row.role = role
            if password_hash is not None:
                row.password_hash = password_hash
            row.updated_at = _store_time(now)
            session.flush()
            return _account(row)

    def remove(self, user_id: int) -> None:
        with store_session(self._engine) as session, session.begin():
            deleted = cast(
                "CursorResult[Any]", session.execute(delete(UserRow).where(UserRow.id == user_id))
            )
            if deleted.rowcount == 0:
                raise LookupError(f"unknown user: {user_id}")

    def add_session(self, digest: str, user_id: int, now: datetime) -> None:
        with store_session(self._engine) as session, session.begin():
            session.add(
                UserSessionRow(
                    token_digest=digest,
                    user_id=user_id,
                    created_at=_store_time(now),
                    last_used_at=_store_time(now),
                )
            )

    def session(self, digest: str) -> StoredSession | None:
        with store_session(self._engine) as session:
            found = session.execute(
                select(UserSessionRow, UserRow)
                .join(UserRow, UserRow.id == UserSessionRow.user_id)
                .where(UserSessionRow.token_digest == digest)
            ).first()
            if found is None:
                return None
            stored, user = found
            return StoredSession(
                _account(user), _load_time(stored.created_at), _load_time(stored.last_used_at)
            )

    def touch_session(self, digest: str, now: datetime) -> None:
        with store_session(self._engine) as session, session.begin():
            session.execute(
                update(UserSessionRow)
                .where(UserSessionRow.token_digest == digest)
                .values(last_used_at=_store_time(now))
            )

    def remove_session(self, digest: str) -> None:
        with store_session(self._engine) as session, session.begin():
            session.execute(delete(UserSessionRow).where(UserSessionRow.token_digest == digest))

    def remove_sessions(self, user_id: int, *, keeping: str | None = None) -> None:
        statement = delete(UserSessionRow).where(UserSessionRow.user_id == user_id)
        if keeping is not None:
            statement = statement.where(UserSessionRow.token_digest != keeping)
        with store_session(self._engine) as session, session.begin():
            session.execute(statement)

    def remove_idle_sessions(self, before: datetime) -> None:
        with store_session(self._engine) as session, session.begin():
            session.execute(
                delete(UserSessionRow).where(UserSessionRow.last_used_at < _store_time(before))
            )

    @staticmethod
    def _row(session: Session, user_id: int) -> UserRow:
        row = session.get(UserRow, user_id)
        if row is None:
            raise LookupError(f"unknown user: {user_id}")
        return row
