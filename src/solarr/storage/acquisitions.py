"""The durable acquisition queue and its append-only history (ADR-0022 D4)."""

from __future__ import annotations

import json
from collections.abc import Collection, Iterable, Sequence
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import PurePosixPath
from typing import cast

from sqlalchemy import ColumnElement, Engine, and_, delete, func, or_, select
from sqlalchemy.orm import Session

from solarr.media import LibraryTarget
from solarr.queue import (
    ACQUISITION_TRANSITIONS,
    AcquisitionRecord,
    AcquisitionState,
    AcquisitionSummary,
    AcquisitionTransition,
    ImportFailure,
    ImportUnfinishedError,
    RejectedRelease,
    RejectionCategory,
    RemovedEntry,
    SearchFailure,
)
from solarr.transaction import store_session
from solarr_plugin_api import Release

from .import_journal import CLOSED_PHASES
from .schema import (
    AcquisitionFileRow,
    AcquisitionHistoryRow,
    AcquisitionItemRow,
    AcquisitionMatchedFormatRow,
    AcquisitionRejectionRow,
    AcquisitionRow,
    ActiveTransferRow,
    ImportUnitJournalRow,
    RemovedAcquisitionRow,
)
from .snapshot import read_snapshot

# Ids bound per IN list, well under SQLite's bound-parameter limit.
_CHUNK = 500


class TransferOwnershipError(RuntimeError):
    pass


class AcquisitionTransitionError(ValueError):
    """An update that would move a settled acquisition."""

    def __init__(self, acquisition_id: str, stored: str, requested: str) -> None:
        self.acquisition_id = acquisition_id
        super().__init__(f"this download is {stored}; it cannot become {requested}")


class SupersededAcquisitionError(RuntimeError):
    def __init__(self, acquisition_id: str, canonical_id: str) -> None:
        self.acquisition_id = acquisition_id
        self.canonical_id = canonical_id
        super().__init__("this download was superseded by a newer attempt")


def none_about(
    column: ColumnElement[int], owners: Collection[str]
) -> tuple[ColumnElement[bool], ...]:
    """Conditions leaving out rows whose acquisition ``column`` is about one of ``owners``.

    An acquisition removed since is still known by what removing it left behind.
    No condition at all when ``owners`` is empty.
    """

    if not owners:
        return ()
    named = sorted(owners)
    return (
        column.not_in(select(AcquisitionRow.id).where(AcquisitionRow.owner.in_(named))),
        column.not_in(
            select(RemovedAcquisitionRow.acquisition_id).where(
                RemovedAcquisitionRow.owner.in_(named)
            )
        ),
    )


class AcquisitionStore:
    """Acquisitions as values; no row and no ORM object ever leaves the adapter."""

    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def add(self, record: AcquisitionRecord, layout: PurePosixPath | None) -> AcquisitionRecord:
        """Persist a new acquisition, and its first transition, under one id."""

        with store_session(self._engine) as session, session.begin():
            return self._insert(session, record, layout)

    def resolve_or_add(
        self, record: AcquisitionRecord, layout: PurePosixPath | None
    ) -> tuple[AcquisitionRecord, bool]:
        """Bind an active client handle once, or return its exact owner."""

        if (
            record.state is not AcquisitionState.GRABBED
            or record.download_client is None
            or record.handle is None
        ):
            return self.add(record, layout), True
        with store_session(self._engine) as session, session.begin():
            binding = session.get(ActiveTransferRow, (record.download_client, record.handle))
            if binding is not None:
                owner = session.get(AcquisitionRow, binding.acquisition_id)
                assert owner is not None
                existing = self._value(session, owner)
                if existing.target != record.target or tuple(sorted(existing.item_keys)) != tuple(
                    sorted(record.item_keys)
                ):
                    raise TransferOwnershipError(
                        f"transfer {record.download_client}/{record.handle} belongs to download {existing.id}"
                    )
                return existing, False
            legacy = session.scalars(
                select(AcquisitionRow)
                .where(
                    AcquisitionRow.download_client_key == record.download_client,
                    AcquisitionRow.handle == record.handle,
                    AcquisitionRow.state == AcquisitionState.GRABBED.value,
                    AcquisitionRow.superseded_by.is_(None),
                )
                .order_by(AcquisitionRow.id)
            ).all()
            if legacy:
                existing_values = tuple(self._value(session, row) for row in legacy)
                normalized_items = tuple(sorted(record.item_keys))
                if any(
                    existing.target != record.target
                    or tuple(sorted(existing.item_keys)) != normalized_items
                    for existing in existing_values
                ):
                    raise TransferOwnershipError(
                        f"transfer {record.download_client}/{record.handle} has conflicting legacy owners"
                    )
                existing = existing_values[0]
                session.add(
                    ActiveTransferRow(
                        download_client_key=record.download_client,
                        handle=record.handle,
                        acquisition_id=legacy[0].id,
                    )
                )
                return existing, False
            stored = self._insert(session, record, layout)
            session.add(
                ActiveTransferRow(
                    download_client_key=record.download_client,
                    handle=record.handle,
                    acquisition_id=int(stored.id),
                )
            )
            return stored, True

    def _insert(
        self,
        session: Session,
        record: AcquisitionRecord,
        layout: PurePosixPath | None,
    ) -> AcquisitionRecord:
        row = AcquisitionRow(
            owner=record.target.owner,
            target_key=record.target.key,
            state=record.state.value,
            query=record.query,
            message=record.message,
            profile_key=record.profile,
            quality_definition_id=record.quality,
            format_score=record.format_score,
            layout=str(layout) if layout is not None else None,
            # NULL is one, as every row written before the column reads.
            layout_folder_depth=record.folder_depth if record.folder_depth > 1 else None,
            superseded_by=None,
            superseded_at=None,
            superseded_reason=None,
            manual=record.manual,
            search_failure=_failure_value(record),
            import_failures_json=_import_failures_value(record),
        )
        self._apply_release(row, record)
        session.add(row)
        session.flush()
        session.add_all(
            AcquisitionItemRow(acquisition_id=row.id, item_key=key, position=position)
            for position, key in enumerate(record.item_keys)
        )
        session.add_all(
            AcquisitionRejectionRow(
                acquisition_id=row.id,
                title=item.title,
                indexer_key=item.indexer,
                reason=item.reason,
                category=item.category.value,
                position=position,
            )
            for position, item in enumerate(record.rejections)
        )
        self._replace_lists(session, row.id, record)
        stored = self._with_id(record, row.id)
        self._append(session, stored)
        return stored

    def update(
        self, record: AcquisitionRecord, *, committing_import: bool = False
    ) -> AcquisitionRecord:
        """Persist a transition and append it to history.

        Rejections and the search failure are not rewritten: they are the
        search's verdict, decided once, and a later transfer failure does not
        change what was rejected. A retry is a new acquisition, never an update.

        While an import of it is unfinished, only that import's own commit step
        (``committing_import``) may move it out of grabbed (ADR-0091).
        """

        with store_session(self._engine) as session, session.begin():
            row = session.get(AcquisitionRow, self._identifier(record.id))
            if row is None:
                raise LookupError("this download is no longer recorded")
            if row.superseded_by is not None:
                raise SupersededAcquisitionError(record.id, str(row.superseded_by))
            if record.state not in ACQUISITION_TRANSITIONS[AcquisitionState(row.state)]:
                raise AcquisitionTransitionError(record.id, row.state, record.state.value)
            if (
                not committing_import
                and row.state == AcquisitionState.GRABBED.value
                and record.state is not AcquisitionState.GRABBED
            ):
                _require_no_open_import(session, row.id)
            row.state = record.state.value
            row.message = record.message
            row.import_failures_json = _import_failures_value(record)
            row.profile_key = record.profile
            row.quality_definition_id = record.quality
            row.format_score = record.format_score
            self._apply_release(row, record)
            if record.state is not AcquisitionState.GRABBED:
                session.execute(
                    delete(ActiveTransferRow).where(ActiveTransferRow.acquisition_id == row.id)
                )
            self._replace_lists(session, row.id, record)
            self._append(session, record)
            return record

    def remove(self, acquisition_id: str) -> AcquisitionRecord:
        """Drop one queue entry, leaving its history where it is.

        The rows an acquisition owns — its items, rejections, matched formats
        and imported paths — go with it by cascade. ``acquisition_history``
        deliberately carries no foreign key, and what the entry was about is
        kept beside it, so what happened stays answerable after the entry a
        person cleared is gone.
        """

        with store_session(self._engine) as session, session.begin():
            row = session.get(AcquisitionRow, self._identifier(acquisition_id))
            if row is None:
                raise LookupError("this download is no longer recorded")
            record = self._value(session, row)
            if row.superseded_by is not None:
                raise SupersededAcquisitionError(acquisition_id, str(row.superseded_by))
            _require_no_open_import(session, row.id)
            session.add(
                RemovedAcquisitionRow(
                    acquisition_id=row.id,
                    owner=row.owner,
                    target_key=row.target_key,
                    item_keys_json=json.dumps(record.item_keys),
                    query=row.query,
                    quality_definition_id=row.quality_definition_id,
                    format_score=row.format_score,
                    release_title=row.release_title,
                )
            )
            session.delete(row)
            return record

    def removed(self, of: LibraryTarget | Iterable[str]) -> dict[str, RemovedEntry]:
        """What removed entries were about, by id: one target's, or those named.

        An entry removed before migration 0052 is simply absent.
        """

        row = RemovedAcquisitionRow
        selections: list[ColumnElement[bool]]
        if isinstance(of, LibraryTarget):
            selections = [and_(row.owner == of.owner, row.target_key == of.key)]
        else:
            identifiers = [self._identifier(value) for value in of]
            selections = [
                row.acquisition_id.in_(identifiers[offset : offset + _CHUNK])
                for offset in range(0, len(identifiers), _CHUNK)
            ]
        with read_snapshot(self._engine) as session:
            return {
                str(found.acquisition_id): RemovedEntry(
                    LibraryTarget(found.owner, found.target_key),
                    tuple(cast(list[str], json.loads(found.item_keys_json))),
                    found.query,
                    found.quality_definition_id,
                    found.format_score,
                    found.release_title,
                )
                for selected in selections
                for found in session.scalars(select(row).where(selected))
            }

    def removed_imports(self, target: LibraryTarget) -> tuple[RemovedEntry, ...]:
        """The target's removed entries that had imported, which only history says."""

        with read_snapshot(self._engine) as session:
            imported = {
                str(found)
                for found in session.scalars(
                    select(AcquisitionHistoryRow.acquisition_id)
                    .join(
                        RemovedAcquisitionRow,
                        RemovedAcquisitionRow.acquisition_id
                        == AcquisitionHistoryRow.acquisition_id,
                    )
                    .where(
                        RemovedAcquisitionRow.owner == target.owner,
                        RemovedAcquisitionRow.target_key == target.key,
                        AcquisitionHistoryRow.state == AcquisitionState.IMPORTED.value,
                    )
                )
            }
        return tuple(entry for key, entry in self.removed(target).items() if key in imported)

    def get(self, acquisition_id: str) -> tuple[AcquisitionRecord, PurePosixPath | None]:
        with read_snapshot(self._engine) as session:
            row = session.get(AcquisitionRow, self._identifier(acquisition_id))
            if row is None:
                raise LookupError("this download is no longer recorded")
            return self._value(session, row), (
                PurePosixPath(row.layout) if row.layout is not None else None
            )

    def list(
        self,
        target: LibraryTarget | None = None,
        *,
        state: AcquisitionState | None = None,
        rejections: bool = True,
    ) -> tuple[AcquisitionRecord, ...]:
        """Live records in id order, every target's or only ``target``'s, in ``state`` if given.

        Without ``rejections`` each record's are left unread and empty.
        """

        selected = AcquisitionRow.superseded_by.is_(None)
        if target is not None:
            selected = and_(
                selected,
                AcquisitionRow.owner == target.owner,
                AcquisitionRow.target_key == target.key,
            )
        if state is not None:
            selected = and_(selected, AcquisitionRow.state == state.value)
        with read_snapshot(self._engine) as session:
            rows = session.scalars(
                select(AcquisitionRow).where(selected).order_by(AcquisitionRow.id)
            ).all()
            return self._values(session, rows, rejections=rejections)

    def prune_rejections(self, finished_before: datetime, limit: int) -> int:
        """Forget the rejections of up to ``limit`` acquisitions settled before an instant.

        Settled is imported or failed, a state an acquisition never leaves; its last transition is
        when it settled. One whose history
        carries no instant settled before the column existed, so long ago.
        Returns how many acquisitions lost their rejections.
        """

        cutoff = finished_before.astimezone(UTC).replace(tzinfo=None)
        last = (
            select(
                AcquisitionHistoryRow.acquisition_id,
                func.max(AcquisitionHistoryRow.recorded).label("settled"),
            )
            .group_by(AcquisitionHistoryRow.acquisition_id)
            .subquery()
        )
        with store_session(self._engine) as session, session.begin():
            chosen = session.scalars(
                select(AcquisitionRow.id)
                .outerjoin(last, last.c.acquisition_id == AcquisitionRow.id)
                .where(
                    AcquisitionRow.state.in_(
                        (AcquisitionState.IMPORTED.value, AcquisitionState.FAILED.value)
                    ),
                    or_(last.c.settled.is_(None), last.c.settled < cutoff),
                    select(AcquisitionRejectionRow.id)
                    .where(AcquisitionRejectionRow.acquisition_id == AcquisitionRow.id)
                    .exists(),
                )
                .order_by(AcquisitionRow.id)
                .limit(limit)
            ).all()
            if chosen:
                session.execute(
                    delete(AcquisitionRejectionRow).where(
                        AcquisitionRejectionRow.acquisition_id.in_(chosen)
                    )
                )
            return len(chosen)

    def summaries(
        self,
        target: LibraryTarget | None = None,
        *,
        superseded: bool = False,
        excluding: Collection[str] = (),
    ) -> tuple[AcquisitionSummary, ...]:
        """Summaries in id order, without a record's rejections or files.

        ``superseded`` includes the aliases a historical join needs.
        """

        selected: list[ColumnElement[bool]] = []
        if excluding:
            selected.append(AcquisitionRow.owner.not_in(sorted(excluding)))
        if not superseded:
            selected.append(AcquisitionRow.superseded_by.is_(None))
        if target is not None:
            selected += [
                AcquisitionRow.owner == target.owner,
                AcquisitionRow.target_key == target.key,
            ]
        with read_snapshot(self._engine) as session:
            rows = session.execute(
                select(
                    AcquisitionRow.id,
                    AcquisitionRow.owner,
                    AcquisitionRow.target_key,
                    AcquisitionRow.state,
                    AcquisitionRow.release_title,
                    AcquisitionRow.release_download_url,
                )
                .where(*selected)
                .order_by(AcquisitionRow.id)
            ).all()
            item_keys: dict[int, list[str]] = {}
            for acquisition_id, item_key in session.execute(
                select(AcquisitionItemRow.acquisition_id, AcquisitionItemRow.item_key)
                .join(AcquisitionRow, AcquisitionRow.id == AcquisitionItemRow.acquisition_id)
                .where(*selected)
                .order_by(AcquisitionItemRow.acquisition_id, AcquisitionItemRow.position)
            ):
                item_keys.setdefault(acquisition_id, []).append(item_key)
        return tuple(
            AcquisitionSummary(
                str(identifier),
                LibraryTarget(owner, target_key),
                tuple(item_keys.get(identifier, ())),
                AcquisitionState(state),
                # The same rule as ``_values``, which builds the release.
                title is not None and download_url is not None,
            )
            for identifier, owner, target_key, state, title, download_url in rows
        )

    def records(
        self, acquisition_ids: Iterable[str], *, rejections: bool = True
    ) -> dict[str, AcquisitionRecord]:
        """The named records, aliases included; one that is gone is simply absent.

        Without ``rejections`` each record's are left unread and empty.
        """

        identifiers = [self._identifier(value) for value in acquisition_ids]
        with read_snapshot(self._engine) as session:
            rows = [
                row
                for offset in range(0, len(identifiers), _CHUNK)
                for row in session.scalars(
                    select(AcquisitionRow).where(
                        AcquisitionRow.id.in_(identifiers[offset : offset + _CHUNK])
                    )
                ).all()
            ]
            return {
                record.id: record for record in self._values(session, rows, rejections=rejections)
            }

    def require_canonical(self, acquisition_id: str) -> None:
        with store_session(self._engine) as session:
            row = session.get(AcquisitionRow, self._identifier(acquisition_id))
            if row is None:
                raise LookupError("this download is no longer recorded")
            if row.superseded_by is not None:
                raise SupersededAcquisitionError(acquisition_id, str(row.superseded_by))

    def unbind(self, acquisition_id: str, message: str) -> None:
        """Forget one entry's transfer handle, with a history line saying why.

        Only the handle and message change: the rest of the row is whatever it
        is now, not a copy read before a slow client call (ADR-0071).
        """

        with store_session(self._engine) as session, session.begin():
            row = session.get(AcquisitionRow, self._identifier(acquisition_id))
            if row is None:
                raise LookupError("this download is no longer recorded")
            row.handle = None
            row.message = message
            session.add(
                AcquisitionHistoryRow(
                    acquisition_id=row.id,
                    state=row.state,
                    message=message,
                    recorded=datetime.now(UTC).replace(tzinfo=None),
                )
            )

    def sharing(self, client: str, handle: str) -> tuple[AcquisitionRecord, ...]:
        """Every live record bound to one transfer, in id order.

        A regrab of the same release re-adds the same torrent, so one transfer
        can belong to several acquisitions (ADR-0044, ADR-0071 Decision 4).
        """

        with read_snapshot(self._engine) as session:
            rows = session.scalars(
                select(AcquisitionRow)
                .where(
                    AcquisitionRow.download_client_key == client,
                    AcquisitionRow.handle == handle,
                    AcquisitionRow.superseded_by.is_(None),
                )
                .order_by(AcquisitionRow.id)
            ).all()
            return self._values(session, rows)

    def active_transfer_keys(self) -> tuple[tuple[str, str], ...]:
        return self.transfer_keys(AcquisitionState.GRABBED)

    def transfer_keys(self, state: AcquisitionState) -> tuple[tuple[str, str], ...]:
        """Each (client, handle) a live record in ``state`` is bound to, once."""

        with store_session(self._engine) as session:
            rows = session.execute(
                select(AcquisitionRow.download_client_key, AcquisitionRow.handle)
                .where(
                    AcquisitionRow.state == state.value,
                    AcquisitionRow.download_client_key.is_not(None),
                    AcquisitionRow.handle.is_not(None),
                    AcquisitionRow.superseded_by.is_(None),
                )
                .distinct()
                .order_by(AcquisitionRow.download_client_key, AcquisitionRow.handle)
            ).all()
            return tuple((str(client), str(handle)) for client, handle in rows)

    def reconcile_duplicates(self, *, apply: bool = False) -> dict[str, object]:
        groups: list[dict[str, object]] = []
        conflicts: list[dict[str, object]] = []
        with store_session(self._engine) as session, session.begin():
            rows = session.scalars(
                select(AcquisitionRow)
                .where(
                    AcquisitionRow.state == AcquisitionState.GRABBED.value,
                    AcquisitionRow.download_client_key.is_not(None),
                    AcquisitionRow.handle.is_not(None),
                    AcquisitionRow.superseded_by.is_(None),
                )
                .order_by(AcquisitionRow.id)
            ).all()
            keyed: dict[tuple[str, str], list[AcquisitionRow]] = {}
            for row in rows:
                assert row.download_client_key is not None and row.handle is not None
                keyed.setdefault((row.download_client_key, row.handle), []).append(row)
            for (client, handle), candidates in keyed.items():
                if len(candidates) < 2:
                    continue
                values = [self._value(session, row) for row in candidates]
                canonical = values[0]
                compatible = all(
                    value.target == canonical.target
                    and tuple(sorted(value.item_keys)) == tuple(sorted(canonical.item_keys))
                    and value.profile == canonical.profile
                    and value.quality == canonical.quality
                    and value.format_score == canonical.format_score
                    and value.matched_formats == canonical.matched_formats
                    and value.release == canonical.release
                    and value.files == canonical.files
                    and row.layout == candidates[0].layout
                    and row.layout_folder_depth == candidates[0].layout_folder_depth
                    for row, value in zip(candidates[1:], values[1:], strict=True)
                ) and not any(_open_import(session, row.id) for row in candidates[1:])
                report: dict[str, object] = {
                    "client": client,
                    "handle": handle,
                    "canonical": canonical.id,
                    "duplicates": [value.id for value in values[1:]],
                }
                if not compatible:
                    conflicts.append(report)
                    continue
                groups.append(report)
                if apply:
                    now = datetime.now(UTC).replace(tzinfo=None)
                    for row in candidates[1:]:
                        row.superseded_by = candidates[0].id
                        row.superseded_at = now
                        row.superseded_reason = "duplicate active transfer reconciliation"
                    binding = session.get(ActiveTransferRow, (client, handle))
                    if binding is None:
                        session.add(
                            ActiveTransferRow(
                                download_client_key=client,
                                handle=handle,
                                acquisition_id=candidates[0].id,
                            )
                        )
            return {"applied": apply, "groups": groups, "conflicts": conflicts}

    def history(
        self, acquisition_id: str | None = None, *, excluding: Collection[str] = ()
    ) -> tuple[AcquisitionTransition, ...]:
        """Every recorded transition, oldest first, optionally for one acquisition."""

        statement = (
            select(AcquisitionHistoryRow)
            .where(*none_about(AcquisitionHistoryRow.__table__.c.acquisition_id, excluding))
            .order_by(AcquisitionHistoryRow.id)
        )
        if acquisition_id is not None:
            statement = statement.where(
                AcquisitionHistoryRow.acquisition_id == self._identifier(acquisition_id)
            )
        with store_session(self._engine) as session:
            return tuple(
                AcquisitionTransition(
                    row.id,
                    str(row.acquisition_id),
                    AcquisitionState(row.state),
                    row.message,
                    # Stored naive in UTC, as every instant in this schema is.
                    # A row from before the column existed stays unknown here
                    # rather than acquiring a time nobody measured.
                    None if row.recorded is None else row.recorded.replace(tzinfo=UTC),
                )
                for row in session.scalars(statement).all()
            )

    @staticmethod
    def _identifier(acquisition_id: str) -> int:
        try:
            return int(acquisition_id)
        except ValueError:
            raise LookupError("this download is no longer recorded") from None

    @staticmethod
    def _with_id(record: AcquisitionRecord, identifier: int) -> AcquisitionRecord:
        # Every field but the id, which the insert assigned: a field listed
        # here by hand was a field a new one could be left out of.
        return replace(record, id=str(identifier))

    @staticmethod
    def _apply_release(row: AcquisitionRow, record: AcquisitionRecord) -> None:
        release = record.release
        row.release_title = release.title if release is not None else None
        row.release_download_url = release.download_url if release is not None else None
        row.release_info_url = release.info_url if release is not None else None
        row.release_size = release.size if release is not None else None
        row.release_seeders = release.seeders if release is not None else None
        row.release_protocol = release.protocol if release is not None else None
        row.indexer_key = record.indexer
        row.download_client_key = record.download_client
        row.handle = record.handle

    @staticmethod
    def _replace_lists(session: Session, identifier: int, record: AcquisitionRecord) -> None:
        """Rewrite the lists a transition can change, whole rather than diffed."""

        for table in (AcquisitionMatchedFormatRow, AcquisitionFileRow):
            session.execute(delete(table).where(table.acquisition_id == identifier))
        session.flush()
        session.add_all(
            AcquisitionMatchedFormatRow(
                acquisition_id=identifier, format_key=key, position=position
            )
            for position, key in enumerate(record.matched_formats)
        )
        session.add_all(
            AcquisitionFileRow(acquisition_id=identifier, path=path, position=position)
            for position, path in enumerate(record.files)
        )

    @staticmethod
    def _append(session: Session, record: AcquisitionRecord) -> None:
        """Write one transition down, stamped with the moment it was written.

        The clock is read here rather than taken from the caller: this is the
        one place a transition becomes history, so every path that moves an
        acquisition — the first insert and every later update alike — stamps
        the same way and none can forget to.
        """

        session.add(
            AcquisitionHistoryRow(
                acquisition_id=int(record.id),
                state=record.state.value,
                message=record.message,
                recorded=datetime.now(UTC).replace(tzinfo=None),
            )
        )

    @classmethod
    def _value(cls, session: Session, row: AcquisitionRow) -> AcquisitionRecord:
        return cls._values(session, (row,))[0]

    @staticmethod
    def _values(
        session: Session, rows: Sequence[AcquisitionRow], *, rejections: bool = True
    ) -> tuple[AcquisitionRecord, ...]:
        """Rows as records, their lists read once per chunk rather than per row.

        A per-row read made every list cost four statements per acquisition
        ever recorded, which a title's detail page paid on each load.
        """

        item_keys: dict[int, list[str]] = {}
        rejected: dict[int, list[RejectedRelease]] = {}
        matched: dict[int, list[str]] = {}
        files: dict[int, list[str]] = {}
        identifiers = [row.id for row in rows]
        for offset in range(0, len(identifiers), _CHUNK):
            chunk = identifiers[offset : offset + _CHUNK]
            for acquisition_id, item_key in session.execute(
                select(AcquisitionItemRow.acquisition_id, AcquisitionItemRow.item_key)
                .where(AcquisitionItemRow.acquisition_id.in_(chunk))
                .order_by(AcquisitionItemRow.acquisition_id, AcquisitionItemRow.position)
            ):
                item_keys.setdefault(acquisition_id, []).append(item_key)
            if rejections:
                for acquisition_id, title, indexer_key, reason, category in session.execute(
                    select(
                        AcquisitionRejectionRow.acquisition_id,
                        AcquisitionRejectionRow.title,
                        AcquisitionRejectionRow.indexer_key,
                        AcquisitionRejectionRow.reason,
                        AcquisitionRejectionRow.category,
                    )
                    .where(AcquisitionRejectionRow.acquisition_id.in_(chunk))
                    .order_by(
                        AcquisitionRejectionRow.acquisition_id, AcquisitionRejectionRow.position
                    )
                ):
                    rejected.setdefault(acquisition_id, []).append(
                        RejectedRelease(title, indexer_key, reason, _category(category))
                    )
            for acquisition_id, format_key in session.execute(
                select(
                    AcquisitionMatchedFormatRow.acquisition_id,
                    AcquisitionMatchedFormatRow.format_key,
                )
                .where(AcquisitionMatchedFormatRow.acquisition_id.in_(chunk))
                .order_by(
                    AcquisitionMatchedFormatRow.acquisition_id,
                    AcquisitionMatchedFormatRow.position,
                )
            ):
                matched.setdefault(acquisition_id, []).append(format_key)
            for acquisition_id, path in session.execute(
                select(AcquisitionFileRow.acquisition_id, AcquisitionFileRow.path)
                .where(AcquisitionFileRow.acquisition_id.in_(chunk))
                .order_by(AcquisitionFileRow.acquisition_id, AcquisitionFileRow.position)
            ):
                files.setdefault(acquisition_id, []).append(path)
        values: list[AcquisitionRecord] = []
        for row in rows:
            release: Release | None = None
            if row.release_title is not None and row.release_download_url is not None:
                release = Release(
                    row.release_title,
                    row.release_download_url,
                    row.release_size,
                    row.release_info_url,
                    row.release_seeders,
                    protocol=row.release_protocol or "",
                )
            values.append(
                AcquisitionRecord(
                    str(row.id),
                    LibraryTarget(row.owner, row.target_key),
                    tuple(item_keys.get(row.id, ())),
                    AcquisitionState(row.state),
                    row.query,
                    row.message,
                    row.profile_key,
                    row.quality_definition_id,
                    row.format_score,
                    tuple(matched.get(row.id, ())),
                    release,
                    row.indexer_key,
                    row.download_client_key,
                    row.handle,
                    tuple(rejected.get(row.id, ())),
                    tuple(files.get(row.id, ())),
                    None if row.superseded_by is None else str(row.superseded_by),
                    None if row.superseded_at is None else row.superseded_at.replace(tzinfo=UTC),
                    row.superseded_reason,
                    row.manual,
                    None if row.search_failure is None else _search_failure(row.search_failure),
                    _import_failures(row.import_failures_json),
                    row.layout_folder_depth or 1,
                )
            )
        return tuple(values)


def _open_import(session: Session, identifier: int) -> bool:
    journal = ImportUnitJournalRow
    return (
        session.scalars(
            select(journal.id)
            .where(
                journal.acquisition_id == str(identifier),
                journal.phase.not_in(CLOSED_PHASES),
            )
            .limit(1)
        ).first()
        is not None
    )


def _require_no_open_import(session: Session, identifier: int) -> None:
    if _open_import(session, identifier):
        raise ImportUnfinishedError("an import of this download is unfinished")


def _import_failures_value(record: AcquisitionRecord) -> str | None:
    if not record.import_failures:
        return None
    return json.dumps(
        [[failure.file, failure.reason, failure.unseen] for failure in record.import_failures]
    )


def _import_failures(value: str | None) -> tuple[ImportFailure, ...]:
    if value is None:
        return ()
    return tuple(
        # Older rows hold the file and the reason alone.
        ImportFailure(str(file), str(reason), any(unseen))
        for file, reason, *unseen in cast(list[list[object]], json.loads(value))
    )


def _failure_value(record: AcquisitionRecord) -> str | None:
    return None if record.search_failure is None else record.search_failure.value


def _search_failure(value: str) -> SearchFailure | None:
    """A stored failure code, or None for one this host does not know."""

    try:
        return SearchFailure(value)
    except ValueError:
        return None


def _category(value: str) -> RejectionCategory:
    """A stored category, or ``other`` for one this host does not know."""

    try:
        return RejectionCategory(value)
    except ValueError:
        return RejectionCategory.OTHER
