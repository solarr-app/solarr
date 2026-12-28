"""Host-owned facts about a library target and its items (ADR-0026 Decision 1).

Where a target lives on disk, whether the host wants better files for it, and
when it was added are the host's to know rather than a media-type module's, so
they are keyed on the opaque ``(owner, target_key)`` pair the module hands out
and never on the module-owned aggregate row. Replacing a whole aggregate — what
``LibraryStore.replace_tv`` does on every re-import — must not discard them.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from types import MappingProxyType
from typing import Any, cast

from sqlalchemy import ColumnElement, CursorResult, Engine, delete, select
from sqlalchemy.orm import Session

from solarr.media import LibraryTarget
from solarr.transaction import store_session

from .folders import stored_root_key
from .generation import ITEM_MONITORING, TARGET_DETAILS, HeldByTarget, target_conditions
from .projection import native_target_key, project_root_folder
from .schema import ItemMonitoringRow, TargetDetailRow


def _stored(value: datetime | None) -> datetime | None:
    """One instant as SQLite can hold it: UTC, and naive on the wire.

    A naive input is read as UTC rather than rejected. Every producer here —
    the API, the CLI, both importers — already means UTC, so rejecting would
    only push the same conversion into three transports; interpreting it as
    local time would make the same database answer differently on two machines.
    """

    if value is None:
        return None
    aware = value.replace(tzinfo=UTC) if value.tzinfo is None else value
    return aware.astimezone(UTC).replace(tzinfo=None)


def _loaded(value: datetime | None) -> datetime | None:
    """The stored instant with the UTC it was normalized to put back on."""

    return None if value is None else value.replace(tzinfo=UTC)


@dataclass(frozen=True, slots=True)
class TargetDetails:
    """Where one target lives and how the host treats it."""

    target: LibraryTarget
    path: str | None = None
    monitored: bool = True
    # Timezone-aware UTC. None is "we were never told when", which is not the
    # same as the epoch.
    added: datetime | None = None
    root_folder: str | None = None
    #: Read-only here: ``record`` leaves the stored value alone, so a writer
    #: that rebuilds a target's details cannot reset it. Set it with
    #: ``set_monitor_new_items`` (ADR-0056).
    monitor_new_items: bool = True


@dataclass(frozen=True, slots=True)
class ItemMonitoring:
    """Whether the host wants a better file for one item."""

    target: LibraryTarget
    item_key: str
    monitored: bool


def _read_details(
    session: Session, targets: Collection[LibraryTarget] | None
) -> dict[LibraryTarget, tuple[int, TargetDetails]]:
    """Each target's details and row id: every target's, or only ``targets``'."""

    found: dict[LibraryTarget, tuple[int, TargetDetails]] = {}
    for where in target_conditions(targets, TargetDetailRow.owner, TargetDetailRow.target_key):
        statement = (
            select(
                TargetDetailRow.id,
                TargetDetailRow.owner,
                TargetDetailRow.target_key,
                TargetDetailRow.path,
                TargetDetailRow.monitored,
                TargetDetailRow.added,
                TargetDetailRow.root_folder_key,
                TargetDetailRow.monitor_new_items,
            )
            .where(*where)
            .order_by(TargetDetailRow.id)
        )
        for (
            row_id,
            owner,
            target_key,
            path,
            monitored,
            added,
            root_folder_key,
            monitor_new_items,
        ) in session.execute(statement):
            target = LibraryTarget(owner, target_key)
            found[target] = (
                row_id,
                TargetDetails(
                    target,
                    path,
                    monitored,
                    _loaded(added),
                    root_folder_key,
                    monitor_new_items is not False,
                ),
            )
    return found


def _read_flags(
    session: Session, targets: Collection[LibraryTarget] | None
) -> dict[LibraryTarget, tuple[int, Mapping[str, bool]]]:
    """Each target's flags in row order, and its first row's id."""

    grouped: dict[tuple[str, str], tuple[int, dict[str, bool]]] = {}
    for where in target_conditions(targets, ItemMonitoringRow.owner, ItemMonitoringRow.target_key):
        statement = (
            select(
                ItemMonitoringRow.id,
                ItemMonitoringRow.owner,
                ItemMonitoringRow.target_key,
                ItemMonitoringRow.item_key,
                ItemMonitoringRow.monitored,
            )
            .where(*where)
            .order_by(ItemMonitoringRow.id)
        )
        for row_id, owner, target_key, item_key, monitored in session.execute(statement):
            grouped.setdefault((owner, target_key), (row_id, {}))[1][item_key] = monitored
    # Held and shared by every caller, so read-only at run time as well.
    return {
        LibraryTarget(*target): (first, MappingProxyType(flags))
        for target, (first, flags) in grouped.items()
    }


def _assembled[V](entries: Sequence[tuple[LibraryTarget, V]]) -> Mapping[LibraryTarget, V]:
    # Held and shared by every caller, so read-only at run time as well.
    return MappingProxyType(dict(entries))


class TargetDetailStore:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine
        # Every target's details, reused until a write to ``target_details``
        # moves its counter, then read again for the changed targets
        # only.
        self._held = HeldByTarget(engine, TARGET_DETAILS, _read_details, _assembled)

    def record(self, details: TargetDetails) -> TargetDetails:
        """Write the target's details, replacing whatever it had before.

        Recording where a target lives is also what makes its root folder
        visible to the surfaces that address that target, so the folder's
        compatibility ids are allocated here, in the same transaction
        (ADR-0025 Decision 4). A target that leaves a folder does not retire
        it: another target may still be under it, and an id that came back as a
        different directory later would be worse than one listed a while
        longer.
        """

        with store_session(self._engine) as session, session.begin():
            return self._record(session, details)

    def _record(self, session: Session, details: TargetDetails) -> TargetDetails:
        """Record details using a transaction owned by the caller."""

        row = session.scalar(select(TargetDetailRow).where(*self._match(details.target)))
        if row is None:
            row = TargetDetailRow(
                owner=details.target.owner,
                target_key=details.target.key,
            )
            session.add(row)
        row.path = details.path
        row.monitored = details.monitored
        row.added = _stored(details.added)
        root_folder = None
        if details.root_folder is not None:
            # Resolved as typed, so ``/media/tv/`` names the ``/media/tv``
            # folder rather than failing the foreign key.
            root_folder = stored_root_key(session, details.root_folder)
            if root_folder is None:
                raise LookupError(f"unknown root folder: {details.root_folder!r}")
        row.root_folder_key = root_folder
        session.flush()
        if root_folder is not None:
            project_root_folder(
                session,
                root_folder,
                native_target_key(details.target.owner, details.target.key),
            )
        return self._value(row)

    def monitor_new_items(self, target: LibraryTarget) -> bool:
        """Whether a new group of items a refresh finds starts monitored.

        A target without details answers upstream's default, ``all`` (ADR-0056).
        """

        with store_session(self._engine) as session:
            value = session.scalar(
                select(TargetDetailRow.monitor_new_items).where(*self._match(target))
            )
            return True if value is None else value

    def set_monitor_new_items(self, target: LibraryTarget, value: bool) -> None:
        with store_session(self._engine) as session, session.begin():
            self._set_monitor_new_items(session, target, value)

    def _set_monitor_new_items(self, session: Session, target: LibraryTarget, value: bool) -> None:
        """Set the flag using a transaction owned by the caller; details must exist."""

        row = session.scalar(select(TargetDetailRow).where(*self._match(target)))
        if row is None:
            raise LookupError(f"no details are recorded for {target.owner}/{target.key}")
        row.monitor_new_items = value

    def forget(self, target: LibraryTarget) -> None:
        """Drop one target's details; a target with none is not an error."""

        with store_session(self._engine) as session, session.begin():
            session.execute(delete(TargetDetailRow).where(*self._match(target)))

    def get(self, target: LibraryTarget) -> TargetDetails | None:
        """The stored details, or None: a target without them is normal."""

        with store_session(self._engine) as session:
            row = session.scalar(select(TargetDetailRow).where(*self._match(target)))
            return self._value(row) if row is not None else None

    def path_in_use(self, path: str) -> bool:
        """Whether any stored target already uses ``path``."""

        normalized = path.rstrip("/") or path
        candidates = (
            (path, normalized) if normalized == "/" else (path, normalized, f"{normalized}/")
        )
        with store_session(self._engine) as session:
            return (
                session.scalar(
                    select(TargetDetailRow.id).where(TargetDetailRow.path.in_(candidates)).limit(1)
                )
                is not None
            )

    def list(self, owner: str | None = None) -> tuple[TargetDetails, ...]:
        """Every stored target's details, or one owner's, in record order."""

        return tuple(self.by_target(owner).values())

    def by_target(self, owner: str | None = None) -> Mapping[LibraryTarget, TargetDetails]:
        """Every stored target's details, or one owner's, keyed by target, in one read.

        The combined library joins details onto ten thousand targets; asking
        row by row is one query per row, which is the difference between a page
        that renders and a page that is waited on. Shared with every other
        caller, so it must not be changed.
        """

        held = self._held()
        if owner is None:
            return held
        return {target: details for target, details in held.items() if target.owner == owner}

    @staticmethod
    def _match(target: LibraryTarget) -> tuple[ColumnElement[bool], ...]:
        return (
            TargetDetailRow.owner == target.owner,
            TargetDetailRow.target_key == target.key,
        )

    @staticmethod
    def _value(row: TargetDetailRow) -> TargetDetails:
        return TargetDetails(
            LibraryTarget(row.owner, row.target_key),
            row.path,
            row.monitored,
            _loaded(row.added),
            row.root_folder_key,
            row.monitor_new_items is not False,
        )


class ItemMonitoringStore:
    """One monitored flag per item, keyed on opaque owner/target/item strings."""

    def __init__(self, engine: Engine) -> None:
        self._engine = engine
        # Every flag, reused until a write to ``item_monitoring`` moves its
        # counter, then read again for the changed targets only.
        self._held_flags = HeldByTarget(engine, ITEM_MONITORING, _read_flags, _assembled)

    def record(self, state: ItemMonitoring) -> ItemMonitoring:
        with store_session(self._engine) as session, session.begin():
            return self._record(session, state)

    def _record(self, session: Session, state: ItemMonitoring) -> ItemMonitoring:
        """Record item monitoring using a transaction owned by the caller."""

        row = session.scalar(
            select(ItemMonitoringRow).where(*self._match(state.target, state.item_key))
        )
        if row is None:
            row = ItemMonitoringRow(
                owner=state.target.owner,
                target_key=state.target.key,
                item_key=state.item_key,
            )
            session.add(row)
        row.monitored = state.monitored
        session.flush()
        return self._value(row)

    def forget(self, target: LibraryTarget, item_key: str) -> None:
        with store_session(self._engine) as session, session.begin():
            deleted = cast(
                "CursorResult[Any]",
                session.execute(delete(ItemMonitoringRow).where(*self._match(target, item_key))),
            )
            if deleted.rowcount == 0:
                raise LookupError("no monitored state is recorded for this item")

    def forget_target(self, target: LibraryTarget) -> None:
        """Drop every item state of one target; a target with none is not an error."""

        with store_session(self._engine) as session, session.begin():
            session.execute(
                delete(ItemMonitoringRow).where(
                    ItemMonitoringRow.owner == target.owner,
                    ItemMonitoringRow.target_key == target.key,
                )
            )

    def get(self, target: LibraryTarget, item_key: str) -> bool | None:
        """The stored flag, or None when the item has no recorded state."""

        with store_session(self._engine) as session:
            row = session.scalar(select(ItemMonitoringRow).where(*self._match(target, item_key)))
            return None if row is None else row.monitored

    def list(
        self, target: LibraryTarget | None = None, *, owner: str | None = None
    ) -> tuple[ItemMonitoring, ...]:
        statement = select(ItemMonitoringRow).order_by(ItemMonitoringRow.id)
        if owner is not None:
            statement = statement.where(ItemMonitoringRow.owner == owner)
        if target is not None:
            statement = statement.where(
                ItemMonitoringRow.owner == target.owner,
                ItemMonitoringRow.target_key == target.key,
            )
        with store_session(self._engine) as session:
            return tuple(self._value(row) for row in session.scalars(statement).all())

    def flags(self, owner: str | None = None) -> Mapping[LibraryTarget, Mapping[str, bool]]:
        """Every recorded item flag, or one owner's, grouped by target.

        A whole-library list reads every flag. Read as columns and held until
        a flag changes, so the mapping is shared with every
        other caller and must not be changed.
        """

        held = self._held_flags()
        if owner is None:
            return held
        return {target: flags for target, flags in held.items() if target.owner == owner}

    @staticmethod
    def _match(target: LibraryTarget, item_key: str) -> tuple[ColumnElement[bool], ...]:
        return (
            ItemMonitoringRow.owner == target.owner,
            ItemMonitoringRow.target_key == target.key,
            ItemMonitoringRow.item_key == item_key,
        )

    @staticmethod
    def _value(row: ItemMonitoringRow) -> ItemMonitoring:
        return ItemMonitoring(LibraryTarget(row.owner, row.target_key), row.item_key, row.monitored)
