"""SQLite persistence for title requests and request allowances (issue #106)."""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import Engine, delete, func, or_, select, update

from solarr.accounts.service import RequestAllowance
from solarr.media import LibraryTarget
from solarr.transaction import store_session
from solarr_plugin_api import MetadataIdentifier

from .schema import RequestAllowanceRow, RequestRow, UserRow

__all__ = ["NewRequest", "RequestStore", "TitleRequest", "sharing_an_id"]


@dataclass(frozen=True, slots=True)
class NewRequest:
    """One title, or one part of it, that a person asks for, to record."""

    user_id: int
    #: None once the title was removed.
    target: LibraryTarget | None
    #: A ``MetadataKind`` value.
    kind: str
    #: The requested one first.
    identifiers: tuple[MetadataIdentifier, ...]
    title: str
    year: int | None
    #: An ``ItemGroup`` key; None for a title that is not divided.
    part: str | None
    part_label: str | None
    #: UTC.
    requested_at: datetime


@dataclass(frozen=True, slots=True, kw_only=True)
class TitleRequest(NewRequest):
    """A recorded request."""

    id: int


def sharing_an_id(
    requests: Iterable[TitleRequest],
    asked: MetadataIdentifier,
    listed: Iterable[MetadataIdentifier],
) -> tuple[TitleRequest, ...]:
    """The requests naming a title by the id asked for or one its source lists."""

    ids = {asked, *listed}
    return tuple(request for request in requests if ids.intersection(request.identifiers))


def _store_time(value: datetime) -> datetime:
    return value.astimezone(UTC).replace(tzinfo=None)


def _row(request: NewRequest) -> RequestRow:
    target = request.target
    return RequestRow(
        user_id=request.user_id,
        owner=None if target is None else target.owner,
        target_key=None if target is None else target.key,
        kind=request.kind,
        identifiers_json=json.dumps(
            [[identifier.namespace, identifier.value] for identifier in request.identifiers]
        ),
        title=request.title,
        year=request.year,
        part=request.part or "",
        part_label=request.part_label,
        requested_at=_store_time(request.requested_at),
    )


def _request(row: RequestRow) -> TitleRequest:
    return TitleRequest(
        id=row.id,
        user_id=row.user_id,
        target=(
            None
            if row.owner is None or row.target_key is None
            else LibraryTarget(row.owner, row.target_key)
        ),
        kind=row.kind,
        identifiers=tuple(MetadataIdentifier(*pair) for pair in json.loads(row.identifiers_json)),
        title=row.title,
        year=row.year,
        part=row.part or None,
        part_label=row.part_label,
        requested_at=row.requested_at.replace(tzinfo=UTC),
    )


_NEWEST_FIRST = (RequestRow.requested_at.desc(), RequestRow.id.desc())


class RequestStore:
    """What people asked for, and what each of them may ask for."""

    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def record(self, requests: Sequence[NewRequest]) -> tuple[TitleRequest, ...]:
        """Store all of these or, if one is already held, none of them."""

        with store_session(self._engine) as session, session.begin():
            rows = [_row(request) for request in requests]
            session.add_all(rows)
            session.flush()
            return tuple(_request(row) for row in rows)

    def of_user(self, user_id: int) -> tuple[TitleRequest, ...]:
        """One person's active requests, newest first."""

        statement = (
            select(RequestRow)
            .where(RequestRow.user_id == user_id, RequestRow.cancelled_at.is_(None))
            .order_by(*_NEWEST_FIRST)
        )
        with store_session(self._engine) as session:
            return tuple(_request(row) for row in session.scalars(statement))

    def everyone(self) -> tuple[tuple[TitleRequest, str], ...]:
        """Every active request with its requester's username, newest first."""

        statement = (
            select(RequestRow, UserRow.username)
            .join(UserRow, UserRow.id == RequestRow.user_id)
            .where(RequestRow.cancelled_at.is_(None))
            .order_by(*_NEWEST_FIRST)
        )
        with store_session(self._engine) as session:
            return tuple((_request(row), username) for row, username in session.execute(statement))

    def cancel(
        self,
        request_id: int,
        *,
        cancelled_at: datetime,
        user_id: int | None = None,
    ) -> TitleRequest | None:
        """Soft-delete one active request, scoped to ``user_id`` when given.

        Returns the cancelled request, or ``None`` when no matching active row
        exists. Cancelled rows remain stored so weekly limits are not refunded.
        """

        conditions = [RequestRow.id == request_id, RequestRow.cancelled_at.is_(None)]
        if user_id is not None:
            conditions.append(RequestRow.user_id == user_id)
        statement = (
            update(RequestRow)
            .where(*conditions)
            .values(cancelled_at=_store_time(cancelled_at))
            .returning(RequestRow)
        )
        with store_session(self._engine) as session, session.begin():
            row = session.scalars(statement).first()
            return None if row is None else _request(row)

    def counted_since(self, user_id: int, kind: str, since: datetime) -> int:
        """How many of one media type a person asked for from ``since`` on.

        A request whose title was removed still counts.
        """

        statement = (
            select(func.count())
            .select_from(RequestRow)
            .where(
                RequestRow.user_id == user_id,
                RequestRow.kind == kind,
                RequestRow.requested_at >= _store_time(since),
            )
        )
        with store_session(self._engine) as session:
            return session.scalar(statement) or 0

    def anything_to_show(self) -> bool:
        """Whether an account is a requester or an active request is recorded, which is
        when an admin is offered the list of requests."""

        statement = select(
            or_(
                select(RequestRow.id).where(RequestRow.cancelled_at.is_(None)).exists(),
                select(UserRow.id).where(UserRow.role == "requester").exists(),
            )
        )
        with store_session(self._engine) as session:
            return bool(session.scalar(statement))

    def allowances(self, user_id: int) -> tuple[RequestAllowance, ...]:
        statement = (
            select(RequestAllowanceRow)
            .where(RequestAllowanceRow.user_id == user_id)
            .order_by(RequestAllowanceRow.kind)
        )
        with store_session(self._engine) as session:
            return tuple(
                RequestAllowance(row.kind, row.allowed, row.weekly_limit)
                for row in session.scalars(statement)
            )

    def all_allowances(self) -> Mapping[int, tuple[RequestAllowance, ...]]:
        """Every stored per-user override row, grouped by user ID."""

        statement = select(RequestAllowanceRow).order_by(
            RequestAllowanceRow.user_id, RequestAllowanceRow.kind
        )
        grouped: dict[int, list[RequestAllowance]] = {}
        with store_session(self._engine) as session:
            for row in session.scalars(statement):
                grouped.setdefault(row.user_id, []).append(
                    RequestAllowance(row.kind, row.allowed, row.weekly_limit)
                )
        return {user_id: tuple(rows) for user_id, rows in grouped.items()}

    def set_allowances(self, user_id: int, allowances: Sequence[RequestAllowance]) -> None:
        """Store these media types' allowances; the others keep theirs."""

        with store_session(self._engine) as session, session.begin():
            for entry in allowances:
                session.merge(
                    RequestAllowanceRow(
                        user_id=user_id,
                        kind=entry.kind,
                        allowed=entry.allowed,
                        weekly_limit=entry.weekly_limit,
                    )
                )

    def delete_allowances(self, user_id: int, kinds: Sequence[str] | None = None) -> None:
        """Delete stored overrides for ``user_id`` (all kinds when ``kinds`` is None)."""

        statement = delete(RequestAllowanceRow).where(RequestAllowanceRow.user_id == user_id)
        if kinds is not None:
            if not kinds:
                return
            statement = statement.where(RequestAllowanceRow.kind.in_(kinds))
        with store_session(self._engine) as session, session.begin():
            session.execute(statement)
