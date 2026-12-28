"""SQLite journal for multi-part publication (ADR-0091 section 4).

``import_publication`` performs the file effects; this store holds what they
need to be finished or undone after a crash, and refuses a phase move out of
order. An entry is open until it is ``done`` or ``rolled_back``.
"""

from __future__ import annotations

import json
import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal, cast

from sqlalchemy import Engine, Select, delete, select
from sqlalchemy.orm import Session

from solarr.media import LibraryTarget, PartRole
from solarr.transaction import acquire_write_lock, store_session
from solarr_parser import Revision

from .schema import ImportUnitJournalPartRow, ImportUnitJournalRow
from .snapshot import read_snapshot

#: ``staging``: temporary files are being written. ``publishing``: destinations
#: are being replaced, so it only moves forward. ``retiring``: the records name
#: the new files and the superseded ones are being unlinked. ``unresolved``:
#: recovery met a file it cannot account for and waits for a person.
JournalPhase = Literal["staging", "publishing", "retiring", "done", "rolled_back", "unresolved"]
CLOSED_PHASES: frozenset[str] = frozenset({"done", "rolled_back"})
#: Every other phase, listed so the query for them can use the index on phase.
OPEN_PHASES: frozenset[str] = frozenset({"staging", "publishing", "retiring", "unresolved"})
#: Each phase and the phases an entry may enter it from.
_MOVES: dict[JournalPhase, frozenset[str]] = {
    "publishing": frozenset({"staging", "unresolved"}),
    "retiring": frozenset({"publishing"}),
    "done": frozenset({"retiring"}),
    "rolled_back": frozenset({"staging"}),
    # Again from unresolved: the reason changed on a later look.
    "unresolved": frozenset({"publishing", "unresolved"}),
}


class ImportJournalConflictError(ValueError):
    """An open entry already holds this download, one of its items or a path."""


@dataclass(frozen=True, slots=True)
class PartIdentity:
    """What tells one file from another during one publication; never an asset's ID.

    No device number: some filesystems give a new one at each mount, which is
    when recovery runs, and files are compared under the names recorded.
    """

    inode: int
    size: int


@dataclass(frozen=True, slots=True)
class JournalPart:
    """One file of the unit: from ``source``, by way of ``staged``, to ``destination``."""

    source: str
    staged: str
    destination: str
    role: PartRole
    position: int
    #: Of the staged file; None until every part is staged.
    identity: PartIdentity | None = None


@dataclass(frozen=True, slots=True)
class SupersededPart:
    """A recorded file the unit replaces."""

    path: str
    #: As found when the unit started; None when no regular file was there,
    #: and then nothing at the path is replaced or unlinked.
    identity: PartIdentity | None


@dataclass(frozen=True, slots=True)
class ManualInventory:
    """What the records of a manual import will say, frozen before publishing.

    The items and the files are the entry's own; an acquisition's entry has
    none of this, since its acquisition says it.
    """

    quality: str
    revision: Revision
    release_title: str
    format_score: int = 0

    def __post_init__(self) -> None:
        # What cannot be read back is never written: an entry holding it would
        # publish nothing and record nothing.
        revision = self.revision
        if not (
            isinstance(self.quality, str)
            and self.quality.strip()
            and isinstance(self.release_title, str)
            and all(
                type(number) is int
                for number in (self.format_score, revision.version, revision.real)
            )
            and type(revision.is_repack) is bool
        ):
            raise ValueError("an import inventory field has the wrong type")


def encode_inventory(inventory: ManualInventory) -> str:
    revision = inventory.revision
    return json.dumps(
        {
            "quality": inventory.quality,
            "revision": [revision.version, revision.real, revision.is_repack],
            "release_title": inventory.release_title,
            "format_score": inventory.format_score,
        }
    )


def decode_inventory(document: str) -> ManualInventory:
    """The stored inventory; ``ValueError`` when it cannot be read as one."""

    try:
        value = json.loads(document)
        version, real, repack = value["revision"]
        return ManualInventory(
            value["quality"],
            Revision(version, real, repack),
            value["release_title"],
            value["format_score"],
        )
    except (KeyError, TypeError, ValueError, RecursionError) as error:
        raise ValueError(f"unreadable import inventory: {error}") from error


@dataclass(frozen=True, slots=True)
class JournalEntry:
    id: int
    target: LibraryTarget
    item_keys: tuple[str, ...]
    #: A manual entry has no acquisition; this is then its own unique key.
    acquisition_id: str
    root_path: str
    phase: JournalPhase
    message: str
    #: Both empty once the entry is closed.
    parts: tuple[JournalPart, ...]
    superseded: tuple[SupersededPart, ...]
    #: As stored, unread: ``decode_inventory`` may refuse it.
    inventory_json: str | None = None

    @property
    def is_manual(self) -> bool:
        return self.inventory_json is not None

    @property
    def is_open(self) -> bool:
        return self.phase not in CLOSED_PHASES


def path_key(path: str) -> str:
    """``path`` as a mount that ignores case or Unicode form would compare it."""

    return unicodedata.normalize("NFC", path).casefold()


def _held_names(parts: Sequence[JournalPart], superseded: Sequence[SupersededPart]) -> set[str]:
    """The names an entry holds: its destinations and what it supersedes."""

    return {path_key(part.destination) for part in parts} | {
        path_key(old.path) for old in superseded
    }


class ImportJournalStore:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def create(
        self,
        target: LibraryTarget,
        item_keys: Sequence[str],
        acquisition_id: str,
        root_path: str,
        parts: Sequence[JournalPart],
        superseded: Sequence[SupersededPart],
        inventory: ManualInventory | None = None,
    ) -> JournalEntry:
        """Open a ``staging`` entry, or refuse one that overlaps an open entry.

        It replaces the download's earlier ``rolled_back`` entry, and with an
        ``inventory`` the earlier manual ones of the same items.
        """

        with store_session(self._engine) as session, session.begin():
            acquire_write_lock(session)
            wanted = _held_names(parts, superseded)
            for other in self._open(session):
                if (
                    other.acquisition_id == acquisition_id
                    or (other.target == target and set(other.item_keys) & set(item_keys))
                    or wanted & _held_names(other.parts, other.superseded)
                ):
                    raise ImportJournalConflictError(
                        "an earlier import of these files is unfinished"
                    )
            # A download held for a lasting reason begins again at every poll:
            # only its latest rolled back attempt is kept.
            same = (
                (ImportUnitJournalRow.acquisition_id == acquisition_id,)
                if inventory is None
                else (
                    # Each manual attempt has a key of its own.
                    ImportUnitJournalRow.inventory_json.is_not(None),
                    ImportUnitJournalRow.owner == target.owner,
                    ImportUnitJournalRow.target_key == target.key,
                    ImportUnitJournalRow.item_keys_json == json.dumps(list(item_keys)),
                )
            )
            session.execute(
                delete(ImportUnitJournalRow).where(
                    ImportUnitJournalRow.phase == "rolled_back", *same
                )
            )
            row = ImportUnitJournalRow(
                owner=target.owner,
                target_key=target.key,
                item_keys_json=json.dumps(list(item_keys)),
                acquisition_id=acquisition_id,
                root_path=root_path,
                phase="staging",
                message="",
                created=datetime.now(UTC).replace(tzinfo=None),
                inventory_json=None if inventory is None else encode_inventory(inventory),
            )
            session.add(row)
            session.flush()
            session.add_all(
                ImportUnitJournalPartRow(
                    journal_id=row.id,
                    superseded=False,
                    position=part.position,
                    path=part.destination,
                    source=part.source,
                    staged=part.staged,
                    role=part.role,
                )
                for part in parts
            )
            session.add_all(
                ImportUnitJournalPartRow(
                    journal_id=row.id,
                    superseded=True,
                    position=position,
                    path=old.path,
                    inode=None if old.identity is None else str(old.identity.inode),
                    size=None if old.identity is None else old.identity.size,
                )
                for position, old in enumerate(superseded)
            )
            session.flush()
            return self._value(session, row)

    def record_staged(self, entry_id: int, identities: Mapping[int, PartIdentity]) -> JournalEntry:
        """Note each staged file's identity, by part position."""

        with store_session(self._engine) as session, session.begin():
            acquire_write_lock(session)
            row = self._row(session, entry_id)
            if row.phase != "staging":
                raise ValueError(f"import journal entry is {row.phase}; it cannot be staged")
            for part in session.scalars(self._parts(entry_id)):
                if not part.superseded:
                    identity = identities[part.position]
                    part.inode = str(identity.inode)
                    part.size = identity.size
            session.flush()
            return self._value(session, row)

    def advance(self, entry_id: int, phase: JournalPhase, message: str = "") -> JournalEntry:
        """Move an entry to ``phase``; closing it deletes its part rows."""

        with store_session(self._engine) as session, session.begin():
            acquire_write_lock(session)
            row = self._row(session, entry_id)
            if row.phase not in _MOVES.get(phase, frozenset()):
                raise ValueError(f"import journal entry is {row.phase}; it cannot become {phase}")
            row.phase = phase
            row.message = message
            if phase in CLOSED_PHASES:
                session.execute(
                    delete(ImportUnitJournalPartRow).where(
                        ImportUnitJournalPartRow.journal_id == entry_id
                    )
                )
            session.flush()
            return self._value(session, row)

    def note_failure(self, entry_id: int, message: str) -> None:
        """Keep why an open entry that is not ``unresolved`` stopped; its next
        move replaces it."""

        with store_session(self._engine) as session, session.begin():
            acquire_write_lock(session)
            row = self._row(session, entry_id)
            if row.phase in ("staging", "publishing", "retiring"):
                row.message = message

    def delete(self, entry_id: int, *, title_removed: bool = False) -> None:
        """Drop an entry, touching no file: an ``unresolved`` one whose download
        is being removed, or any open one whose title is."""

        with store_session(self._engine) as session, session.begin():
            acquire_write_lock(session)
            row = self._row(session, entry_id)
            if row.phase != "unresolved" and not (title_removed and row.phase not in CLOSED_PHASES):
                raise ValueError(f"import journal entry is {row.phase}; it cannot be deleted")
            session.delete(row)

    def get(self, entry_id: int) -> JournalEntry:
        with read_snapshot(self._engine) as session:
            return self._value(session, self._row(session, entry_id))

    def open_entries(self) -> tuple[JournalEntry, ...]:
        with read_snapshot(self._engine) as session:
            return self._open(session)

    def open_entry(self, acquisition_id: str) -> JournalEntry | None:
        return next(
            (entry for entry in self.open_entries() if entry.acquisition_id == acquisition_id),
            None,
        )

    def active_targets(self) -> frozenset[LibraryTarget]:
        return frozenset(entry.target for entry in self.open_entries())

    def holding(
        self, target: LibraryTarget, item_keys: Sequence[str] = (), path: str | None = None
    ) -> JournalEntry | None:
        """An open entry that holds one of the title's items, or the name ``path``."""

        wanted = set(item_keys)
        key = None if path is None else path_key(path)
        for entry in self.open_entries():
            if entry.target == target and wanted.intersection(entry.item_keys):
                return entry
            if key is not None and key in _held_names(entry.parts, entry.superseded):
                return entry
        return None

    def protected_paths(self) -> frozenset[str]:
        """The source and staged path of every file an open entry has yet to publish."""

        return frozenset(
            path
            for entry in self.open_entries()
            for part in entry.parts
            for path in (part.source, part.staged)
        )

    def _open(self, session: Session) -> tuple[JournalEntry, ...]:
        rows = session.scalars(
            select(ImportUnitJournalRow)
            .where(ImportUnitJournalRow.phase.in_(OPEN_PHASES))
            .order_by(ImportUnitJournalRow.id)
        ).all()
        return tuple(self._value(session, row) for row in rows)

    @staticmethod
    def _row(session: Session, entry_id: int) -> ImportUnitJournalRow:
        row = session.get(ImportUnitJournalRow, entry_id)
        if row is None:
            raise LookupError(f"unknown import journal entry: {entry_id}")
        return row

    @staticmethod
    def _parts(entry_id: int) -> Select[ImportUnitJournalPartRow]:
        return (
            select(ImportUnitJournalPartRow)
            .where(ImportUnitJournalPartRow.journal_id == entry_id)
            .order_by(ImportUnitJournalPartRow.position)
        )

    @classmethod
    def _value(cls, session: Session, row: ImportUnitJournalRow) -> JournalEntry:
        parts: list[JournalPart] = []
        superseded: list[SupersededPart] = []
        for part in session.scalars(cls._parts(row.id)):
            identity = (
                None
                if part.inode is None or part.size is None
                else PartIdentity(int(part.inode), part.size)
            )
            if part.superseded:
                superseded.append(SupersededPart(part.path, identity))
            else:
                # Written by ``create``, which gives every unit file all three.
                parts.append(
                    JournalPart(
                        cast(str, part.source),
                        cast(str, part.staged),
                        part.path,
                        cast(PartRole, part.role),
                        part.position,
                        identity,
                    )
                )
        # The column is written only from ``JournalPhase`` values.
        return JournalEntry(
            row.id,
            LibraryTarget(row.owner, row.target_key),
            tuple(json.loads(row.item_keys_json)),
            row.acquisition_id,
            row.root_path,
            cast(JournalPhase, row.phase),
            row.message,
            tuple(parts),
            tuple(superseded),
            row.inventory_json,
        )
