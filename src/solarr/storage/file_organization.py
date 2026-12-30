"""SQLite journal for recoverable managed-file organization (ADR-0052)."""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import replace
from datetime import UTC, datetime
from typing import cast
from uuid import uuid4

from sqlalchemy import Engine, delete, select, update
from sqlalchemy.orm import Session

from solarr.files.records import header_of
from solarr.library.file_organization import (
    EntryPhase,
    EntryStatus,
    FileIdentity,
    FileOrganizationConflictError,
    ManagedLocation,
    OperationState,
    OrganizationEntry,
    OrganizationOperation,
)
from solarr.media import LibraryTarget
from solarr.system.jobs import JobState
from solarr.transaction import store_session

from .files import holds_path, read_parts
from .projection import native_target_key, project_item_file
from .schema import (
    FileOrganizationEntryRow,
    FileOrganizationOperationRow,
    ItemFilePartRow,
    ItemFileRow,
    JobRow,
)
from .snapshot import read_snapshot

#: The states an operation may be written into, from the states it may leave. ``accept`` owns
#: ``queued``, from a preview or a retried operation.
_OPERATION_MOVES: dict[OperationState, frozenset[str]] = {
    "running": frozenset({"queued"}),
    "completed": frozenset({"queued", "running"}),
    "partial": frozenset({"queued", "running"}),
    "interrupted": frozenset({"queued", "running"}),
}


def _require_phase(entry: FileOrganizationEntryRow, allowed: frozenset[str], step: str) -> None:
    if entry.phase not in allowed:
        raise ValueError(f"organization entry is {entry.phase}; it cannot be {step}")


class FileOrganizationStore:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def create(
        self, target: LibraryTarget, location: ManagedLocation, entries: Sequence[OrganizationEntry]
    ) -> OrganizationOperation:
        identifier = uuid4().hex
        now = datetime.now(UTC).replace(tzinfo=None)
        with store_session(self._engine) as session, session.begin():
            # A preview nobody approved describes files as they were then. The
            # review makes one each time it opens, and the list of recent
            # operations is for the ones that did something.
            superseded = select(FileOrganizationOperationRow.id).where(
                FileOrganizationOperationRow.owner == target.owner,
                FileOrganizationOperationRow.target_key == target.key,
                FileOrganizationOperationRow.state == "previewed",
            )
            session.execute(
                delete(FileOrganizationEntryRow).where(
                    FileOrganizationEntryRow.operation_id.in_(superseded)
                )
            )
            session.execute(
                delete(FileOrganizationOperationRow).where(
                    FileOrganizationOperationRow.owner == target.owner,
                    FileOrganizationOperationRow.target_key == target.key,
                    FileOrganizationOperationRow.state == "previewed",
                )
            )
            operation = FileOrganizationOperationRow(
                id=identifier,
                owner=target.owner,
                target_key=target.key,
                target_path=location.path,
                root_key=location.root_key,
                root_path=location.root_path,
                state="previewed",
                job_id=None,
                created=now,
                selected_entry_ids_json="[]",
            )
            session.add(operation)
            session.flush()
            for position, entry in enumerate(entries):
                session.add(self._entry_row(identifier, position, entry))
            session.flush()
            return self._value(session, operation)

    def get(self, operation_id: str) -> OrganizationOperation:
        with read_snapshot(self._engine) as session:
            row = session.get(FileOrganizationOperationRow, operation_id)
            if row is None:
                raise LookupError(f"unknown file organization operation: {operation_id!r}")
            return self._value(session, row)

    def list_target(self, target: LibraryTarget, limit: int) -> tuple[OrganizationOperation, ...]:
        with read_snapshot(self._engine) as session:
            rows = session.scalars(
                select(FileOrganizationOperationRow)
                .where(
                    FileOrganizationOperationRow.owner == target.owner,
                    FileOrganizationOperationRow.target_key == target.key,
                )
                .order_by(FileOrganizationOperationRow.created.desc())
                .limit(limit)
            ).all()
            return tuple(self._value(session, row) for row in rows)

    def accept(
        self, operation_id: str, entry_ids: tuple[str, ...], *, retry: bool = False
    ) -> tuple[OrganizationOperation, bool]:
        with store_session(self._engine) as session, session.begin():
            row = session.get(FileOrganizationOperationRow, operation_id)
            if row is None:
                raise LookupError(f"unknown file organization operation: {operation_id!r}")
            selected = tuple(json.loads(row.selected_entry_ids_json))
            if retry:
                if row.state not in {"partial", "interrupted"} or not selected:
                    raise FileOrganizationConflictError(
                        "only an interrupted or partial operation can retry"
                    )
                entry_ids = selected
            elif row.state != "previewed":
                if selected == entry_ids:
                    return self._value(session, row), False
                raise FileOrganizationConflictError(
                    "this preview already has a different approved selection"
                )
            entries = {
                entry.id: entry
                for entry in session.scalars(
                    select(FileOrganizationEntryRow).where(
                        FileOrganizationEntryRow.operation_id == operation_id
                    )
                )
            }
            unknown = sorted(set(entry_ids) - entries.keys())
            if unknown:
                raise ValueError(f"unknown organization entries: {', '.join(unknown)}")
            allowed = {"ready", "failed", "moved"} if retry else {"ready"}
            refused = [
                identifier for identifier in entry_ids if entries[identifier].status not in allowed
            ]
            if refused:
                raise ValueError(f"organization entries are not ready: {', '.join(refused)}")
            job = JobRow(
                kind="file-organization",
                request_json=json.dumps({"operation": operation_id, "entries": entry_ids}),
                state=JobState.QUEUED.value,
                created=datetime.now(UTC).replace(tzinfo=None),
                started=None,
                ended=None,
                message="",
                result_json="{}",
            )
            session.add(job)
            session.flush()
            row.job_id = job.id
            row.state = "queued"
            row.selected_entry_ids_json = json.dumps(entry_ids)
            session.flush()
            return self._value(session, row), True

    def mark_running(self, operation_id: str) -> None:
        self._set_operation(operation_id, "running")

    def mark_publishing(self, operation_id: str, entry_id: str) -> None:
        with store_session(self._engine) as session, session.begin():
            entry = self._entry(session, operation_id, entry_id)
            if entry.destination is None:
                raise ValueError("organization entry has no destination")
            # Again from publishing: a retry whose link never landed.
            _require_phase(entry, frozenset({"planned", "publishing"}), "published")
            entry.phase = "publishing"

    def validate_entry(self, operation_id: str, entry_id: str) -> None:
        with store_session(self._engine) as session:
            entry = self._entry(session, operation_id, entry_id)
            if entry.destination is None:
                raise ValueError("organization entry has no destination")
            identifiers = tuple(self._ints(entry.item_file_ids_json))
            expected = self._records(entry.records_json)
            rows = session.scalars(
                select(ItemFileRow)
                .where(holds_path(entry.source) | holds_path(entry.destination))
                .order_by(ItemFileRow.id)
            ).all()
            if tuple(row.id for row in rows) != identifiers:
                raise ValueError("managed source group changed after preview")
            actual = tuple(self._record(row) for row in rows)
            moved = self._moved(expected, entry.source, entry.destination)
            if actual != expected and actual != moved:
                raise ValueError("managed file records changed after preview")

    def commit_repath(self, operation_id: str, entry_id: str) -> None:
        """CAS every frozen item row and the publication journal in one transaction."""

        with store_session(self._engine) as session, session.begin():
            entry = self._entry(session, operation_id, entry_id)
            if entry.destination is None:
                raise ValueError("organization entry has no destination")
            # Again from recorded: recovery repeating a commit that landed.
            _require_phase(entry, frozenset({"publishing", "recorded"}), "recorded")
            expected_records = self._records(entry.records_json)
            identifiers = tuple(self._ints(entry.item_file_ids_json))
            rows = session.scalars(
                select(ItemFileRow).where(ItemFileRow.id.in_(identifiers)).order_by(ItemFileRow.id)
            ).all()
            if len(rows) != len(identifiers) or tuple(row.id for row in rows) != identifiers:
                raise ValueError("managed file records changed after preview")
            actual = tuple(self._record(row) for row in rows)
            parts = read_parts(session, ItemFileRow.id.in_(identifiers))
            moved = self._moved(expected_records, entry.source, entry.destination)
            # Recovery may repeat after the atomic commit. A part other than
            # the first leaves the header as it was, so the parts decide.
            paths = {key: {part.path for part in held} for key, held in parts.items()}
            if actual == moved and all(
                entry.destination in paths.get(identifier, ())
                and entry.source not in paths.get(identifier, ())
                for identifier in identifiers
            ):
                entry.phase = "recorded"
                return
            if actual != expected_records:
                raise ValueError("managed file records changed after preview")
            for row in rows:
                held = parts.get(row.id, [])
                if entry.source not in paths.get(row.id, ()):
                    raise ValueError("managed file records changed after preview")
                session.execute(
                    update(ItemFilePartRow)
                    .where(
                        ItemFilePartRow.item_file_id == row.id,
                        ItemFilePartRow.path == entry.source,
                    )
                    .values(path=entry.destination)
                )
                row.path, row.size = header_of(
                    [
                        replace(part, path=entry.destination) if part.path == entry.source else part
                        for part in held
                    ]
                )
                project_item_file(
                    session, native_target_key(row.owner, row.target_key), row.item_key
                )
            entry.phase = "recorded"
            session.flush()

    def fail_entry(self, operation_id: str, entry_id: str, message: str) -> None:
        """Mark an entry failed where it stands: a retry resumes from its phase."""

        with store_session(self._engine) as session, session.begin():
            entry = self._entry(session, operation_id, entry_id)
            entry.status = "failed"
            entry.message = message

    def complete_entry(self, operation_id: str, entry_id: str, message: str) -> None:
        """Mark an entry moved once its record is repathed and its old name gone."""

        with store_session(self._engine) as session, session.begin():
            entry = self._entry(session, operation_id, entry_id)
            _require_phase(entry, frozenset({"recorded", "completed"}), "completed")
            entry.status = "moved"
            entry.message = message
            entry.phase = "completed"

    def finish(self, operation_id: str, state: OperationState) -> None:
        self._set_operation(operation_id, state)

    def interrupt(self, operation_id: str, message: str) -> None:
        with store_session(self._engine) as session, session.begin():
            row = session.get(FileOrganizationOperationRow, operation_id)
            if row is None:
                raise LookupError(f"unknown file organization operation: {operation_id!r}")
            selected = tuple(json.loads(row.selected_entry_ids_json))
            entries = session.scalars(
                select(FileOrganizationEntryRow).where(
                    FileOrganizationEntryRow.operation_id == operation_id,
                    FileOrganizationEntryRow.id.in_(selected),
                )
            ).all()
            for entry in entries:
                if entry.status not in {"moved", "failed"}:
                    entry.status = "failed"
                    entry.message = message
            self._move_operation(row, "interrupted")

    def active(self) -> tuple[OrganizationOperation, ...]:
        with read_snapshot(self._engine) as session:
            rows = session.scalars(
                select(FileOrganizationOperationRow).where(
                    FileOrganizationOperationRow.state.in_(("queued", "running"))
                )
            ).all()
            return tuple(self._value(session, row) for row in rows)

    def paths_at(self, path: str) -> tuple[LibraryTarget, ...]:
        with store_session(self._engine) as session:
            rows = session.execute(
                select(ItemFileRow.owner, ItemFileRow.target_key)
                .where(holds_path(path))
                .distinct()
                .order_by(ItemFileRow.owner, ItemFileRow.target_key)
            ).all()
            return tuple(LibraryTarget(owner, key) for owner, key in rows)

    def _set_operation(self, operation_id: str, state: OperationState) -> None:
        with store_session(self._engine) as session, session.begin():
            row = session.get(FileOrganizationOperationRow, operation_id)
            if row is None:
                raise LookupError(f"unknown file organization operation: {operation_id!r}")
            self._move_operation(row, state)

    @staticmethod
    def _move_operation(row: FileOrganizationOperationRow, state: OperationState) -> None:
        if row.state not in _OPERATION_MOVES[state]:
            raise ValueError(f"file organization operation is {row.state}; it cannot be {state}")
        row.state = state

    @staticmethod
    def _entry(session: Session, operation_id: str, entry_id: str) -> FileOrganizationEntryRow:
        row = session.get(FileOrganizationEntryRow, entry_id)
        if row is None or row.operation_id != operation_id:
            raise LookupError(f"unknown file organization entry: {entry_id!r}")
        return row

    @staticmethod
    def _entry_row(
        operation_id: str, position: int, entry: OrganizationEntry
    ) -> FileOrganizationEntryRow:
        identity = entry.identity
        return FileOrganizationEntryRow(
            id=entry.id,
            operation_id=operation_id,
            position=position,
            item_keys_json=json.dumps(entry.item_keys),
            item_labels_json=json.dumps(entry.item_labels),
            item_file_ids_json=json.dumps(entry.item_file_ids),
            records_json=json.dumps(entry.records, sort_keys=True),
            source=entry.source,
            destination=entry.destination,
            source_device=None if identity is None else identity.device,
            source_inode=None if identity is None else str(identity.inode),
            source_size=None if identity is None else identity.size,
            source_mtime_ns=None if identity is None else identity.mtime_ns,
            phase=entry.phase,
            status=entry.status,
            message=entry.message,
        )

    @classmethod
    def _value(cls, session: Session, row: FileOrganizationOperationRow) -> OrganizationOperation:
        entries = session.scalars(
            select(FileOrganizationEntryRow)
            .where(FileOrganizationEntryRow.operation_id == row.id)
            .order_by(FileOrganizationEntryRow.position)
        ).all()
        # The column is written only from ``OperationState`` values.
        return OrganizationOperation(
            row.id,
            LibraryTarget(row.owner, row.target_key),
            cast(OperationState, row.state),
            row.job_id,
            row.created.replace(tzinfo=UTC),
            tuple(json.loads(row.selected_entry_ids_json)),
            tuple(cls._entry_value(entry) for entry in entries),
            row.target_path,
            row.root_key,
            row.root_path,
        )

    @classmethod
    def _entry_value(cls, row: FileOrganizationEntryRow) -> OrganizationEntry:
        identity = (
            None
            if row.source_device is None
            else FileIdentity(
                row.source_device,
                int(row.source_inode or 0),
                row.source_size or 0,
                row.source_mtime_ns or 0,
            )
        )
        # The columns are written only from ``EntryStatus`` and ``EntryPhase`` values.
        return OrganizationEntry(
            row.id,
            tuple(json.loads(row.item_keys_json)),
            tuple(json.loads(row.item_labels_json)),
            row.source,
            row.destination,
            cast(EntryStatus, row.status),
            row.message,
            tuple(cls._ints(row.item_file_ids_json)),
            cls._records(row.records_json),
            identity,
            cast(EntryPhase, row.phase),
        )

    @staticmethod
    def _ints(raw: str) -> list[int]:
        return [int(value) for value in json.loads(raw)]

    @staticmethod
    def _records(raw: str) -> tuple[dict[str, object], ...]:
        return tuple(json.loads(raw))

    @staticmethod
    def _moved(
        records: Sequence[dict[str, object]], source: str, destination: str
    ) -> tuple[dict[str, object], ...]:
        """``records`` as they read once the part at ``source`` is at ``destination``."""

        return tuple(
            {**record, "path": destination} if record["path"] == source else record
            for record in records
        )

    @staticmethod
    def _record(row: ItemFileRow) -> dict[str, object]:
        return {
            "id": row.id,
            "owner": row.owner,
            "target": row.target_key,
            "item": row.item_key,
            "path": row.path,
            "quality": row.quality_definition_id,
            "revision": [row.revision_version, row.revision_real, row.revision_is_repack],
            "size": row.size,
            "format_score": row.format_score,
            "release_title": row.release_title,
            "acquisition_id": row.acquisition_id,
        }
