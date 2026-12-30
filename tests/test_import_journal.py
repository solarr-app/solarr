"""The import-unit journal and the publisher that places a multi-file unit (ADR-0091).

Real files and a real database. A crash is a ``BaseException`` raised at one
boundary; recovery then runs with stores and a publisher made anew.
"""

from __future__ import annotations

import errno
import os
import shutil
import sqlite3
import stat
from collections.abc import Callable, Sequence
from contextlib import closing
from dataclasses import dataclass, replace
from pathlib import Path, PurePosixPath
from typing import Any, get_args

import pytest

from solarr.files import publication as import_publication
from solarr.files.publication import (
    ImportPublisher,
    PlannedPart,
    PublicationRefusedError,
    RootUnavailableError,
)
from solarr.files.records import ItemFile, ItemFilePart, header_of
from solarr.host import WriteCoordinator
from solarr.media import LibraryTarget
from solarr.queue import AcquisitionRecord, AcquisitionState
from solarr.storage.acquisitions import AcquisitionStore
from solarr.storage.database import create_library_engine, migrate
from solarr.storage.files import ItemFileStore
from solarr.storage.import_journal import (
    CLOSED_PHASES,
    OPEN_PHASES,
    ImportJournalConflictError,
    ImportJournalStore,
    JournalEntry,
    JournalPhase,
)
from solarr.transaction import commit_pending

from .conftest import downgrade_to

TARGET = LibraryTarget("book", "dune")
ITEM = "main"
FORTY = tuple(f"{number:02}.mp3" for number in range(1, 41))
ONE = ("Book.m4b",)
UNMANAGED = {"cover.jpg": b"cover", "metadata.json": b"{}"}
#: What the unit replaces, and with what: many by one, one by many, and many by
#: many under the same names.
SHAPES = {
    "40-to-1": (FORTY, ONE),
    "1-to-40": (ONE, FORTY),
    "40-to-40": (FORTY, FORTY),
}


class Crash(BaseException):
    """The process stopping: nothing may handle it."""


@dataclass
class Host:
    """One process's view of the library; ``Library.host`` makes a fresh one."""

    files: ItemFileStore
    journal: ImportJournalStore
    acquisitions: AcquisitionStore
    publisher: ImportPublisher


class Library:
    def __init__(self, base: Path, old: Sequence[str], new: Sequence[str]) -> None:
        self.database = base / "library.db"
        self.root = base / "library"
        self.folder = self.root / "Dune"
        self.transfer = base / "transfer"
        self.folder.mkdir(parents=True)
        self.transfer.mkdir()
        self.targets: set[LibraryTarget] = {TARGET}
        self.old = {name: f"old {name}".encode() for name in old}
        self.new = {name: f"new {name} and longer".encode() for name in new}
        for name, content in {**self.old, **UNMANAGED}.items():
            (self.folder / name).write_bytes(content)
        for name, content in self.new.items():
            (self.transfer / name).write_bytes(content)
        migrate(self.database)
        host = self.host()
        if old:
            self.record(host.files, [self.folder / name for name in old])
        self.acquisition = host.acquisitions.add(
            AcquisitionRecord(
                "", TARGET, (ITEM,), AcquisitionState.GRABBED, "Dune", "", quality="unknown"
            ),
            None,
        )

    def record(self, files: ItemFileStore, paths: Sequence[Path], item: str = ITEM) -> None:
        parts = tuple(
            ItemFilePart(str(path), "primary", path.stat().st_size, position)
            for position, path in enumerate(paths)
        )
        path, size = header_of(parts)
        files.record(ItemFile(None, TARGET, item, path, "unknown", size=size, parts=parts))

    def host(self) -> Host:
        engine = create_library_engine(self.database)
        files, journal = ItemFileStore(engine), ImportJournalStore(engine)
        return Host(
            files,
            journal,
            AcquisitionStore(engine),
            ImportPublisher(journal, files, WriteCoordinator(), self.targets.__contains__),
        )

    def plan(self) -> list[PlannedPart]:
        return [
            PlannedPart(self.transfer / name, self.folder / name, "primary", position)
            for position, name in enumerate(self.new)
        ]

    def begin(self, host: Host, plan: list[PlannedPart] | None = None) -> JournalEntry:
        return host.publisher.begin(
            TARGET, (ITEM,), self.acquisition.id, self.root, plan or self.plan()
        )

    def commit(self, host: Host) -> Callable[[JournalEntry], None]:
        """What the import pipeline will do: the records and the acquisition's state."""

        def step(entry: JournalEntry) -> None:
            parts = tuple(
                ItemFilePart(part.destination, part.role, _size(part), part.position)
                for part in entry.parts
            )
            path, size = header_of(parts)
            for key in entry.item_keys:
                host.files.record(
                    ItemFile(None, entry.target, key, path, "unknown", size=size, parts=parts)
                )
            record, _layout = host.acquisitions.get(entry.acquisition_id)
            host.acquisitions.update(
                replace(record, state=AcquisitionState.IMPORTED), committing_import=True
            )

        return step

    def run(self, host: Host) -> JournalEntry:
        entry = host.publisher.stage(self.begin(host))
        entry = host.publisher.publish(entry, self.commit(host))
        return host.publisher.retire(entry).entry

    def recover(self) -> tuple[Host, JournalEntry]:
        host = self.host()
        (entry,) = host.journal.open_entries()
        return host, host.publisher.reconcile(entry, self.commit(host)).entry

    # What is on disk and in the database.

    def listing(self) -> dict[str, bytes]:
        return {path.name: path.read_bytes() for path in sorted(self.folder.iterdir())}

    def rows(self) -> tuple[list[str], int]:
        """Each journal entry's phase, and how many part rows are left."""

        with closing(sqlite3.connect(self.database)) as connection:
            phases = connection.execute(
                "SELECT phase FROM import_unit_journals ORDER BY id"
            ).fetchall()
            (count,) = connection.execute(
                "SELECT COUNT(*) FROM import_unit_journal_parts"
            ).fetchone()
        return [phase for (phase,) in phases], count

    def recorded(self, host: Host) -> list[str]:
        record = host.files.get(TARGET, ITEM)
        return [] if record is None else [Path(path).name for path in record.all_paths]

    def assert_old(self) -> None:
        host = self.host()
        assert self.listing() == {**self.old, **UNMANAGED}
        assert self.recorded(host) == list(self.old)
        assert host.acquisitions.get(self.acquisition.id)[0].state is AcquisitionState.GRABBED
        assert self.rows() == (["rolled_back"], 0)

    def assert_new(self) -> None:
        host = self.host()
        assert self.listing() == {**self.new, **UNMANAGED}
        assert self.recorded(host) == list(self.new)
        assert host.acquisitions.get(self.acquisition.id)[0].state is AcquisitionState.IMPORTED
        assert self.rows() == (["done"], 0)


def _size(part: Any) -> int:
    return part.identity.size


def _library(base: Path, shape: str) -> Library:
    return Library(base, *SHAPES[shape])


def _crash_on(
    patched: pytest.MonkeyPatch,
    module: object,
    name: str,
    call: int,
    error: BaseException | None = None,
) -> None:
    """Raise at the ``call``-th use of ``module.name``, instead of doing it."""

    real = getattr(module, name)
    calls = 0

    def wrapper(*args: Any, **kwargs: Any) -> Any:
        nonlocal calls
        calls += 1
        if calls == call:
            raise error or Crash
        return real(*args, **kwargs)

    patched.setattr(module, name, wrapper)


def _no_links(patched: pytest.MonkeyPatch) -> None:
    def link(*_args: Any, **_kwargs: Any) -> None:
        raise OSError(errno.EXDEV, "Invalid cross-device link")

    patched.setattr(os, "link", link)


def _middle(count: int) -> int:
    return max(1, count // 2)


# Crashes. Each takes the unit as far as one boundary and stops there.


def _after_rows(library: Library, host: Host, _patched: pytest.MonkeyPatch) -> None:
    library.begin(host)
    raise Crash


def _mid_staging(library: Library, host: Host, patched: pytest.MonkeyPatch) -> None:
    _no_links(patched)
    real = shutil.copyfileobj
    calls = 0

    def half(reader: Any, writer: Any, length: int = 0) -> None:
        nonlocal calls
        calls += 1
        if calls == _middle(len(library.new)):
            writer.write(reader.read(3))
            raise Crash
        real(reader, writer, length)

    patched.setattr(shutil, "copyfileobj", half)
    host.publisher.stage(library.begin(host))


def _after_staging(library: Library, host: Host, _patched: pytest.MonkeyPatch) -> None:
    host.publisher.stage(library.begin(host))
    raise Crash


def _before_first_replace(library: Library, host: Host, patched: pytest.MonkeyPatch) -> None:
    entry = host.publisher.stage(library.begin(host))
    _crash_on(patched, import_publication, "_publish", 1)
    host.publisher.publish(entry, library.commit(host))


def _between_replaces(library: Library, host: Host, patched: pytest.MonkeyPatch) -> None:
    entry = host.publisher.stage(library.begin(host))
    _crash_on(
        patched, import_publication, "_publish", _middle(len(library.new)) + (len(library.new) > 1)
    )
    host.publisher.publish(entry, library.commit(host))


def _after_last_replace(library: Library, host: Host, patched: pytest.MonkeyPatch) -> None:
    entry = host.publisher.stage(library.begin(host))
    _crash_on(patched, import_publication, "_sync", 1)
    host.publisher.publish(entry, library.commit(host))


def _before_retiring_commit(library: Library, host: Host, _patched: pytest.MonkeyPatch) -> None:
    entry = host.publisher.stage(library.begin(host))

    def commit(current: JournalEntry) -> None:
        library.commit(host)(current)
        raise Crash

    host.publisher.publish(entry, commit)


def _after_retiring_commit(library: Library, host: Host, _patched: pytest.MonkeyPatch) -> None:
    entry = host.publisher.stage(library.begin(host))
    host.publisher.publish(entry, library.commit(host))
    raise Crash


def _between_unlinks(library: Library, host: Host, patched: pytest.MonkeyPatch) -> None:
    entry = host.publisher.stage(library.begin(host))
    entry = host.publisher.publish(entry, library.commit(host))
    superseded = len(set(library.old) - set(library.new))
    _crash_on(patched, os, "unlink", _middle(superseded) + (superseded > 1))
    host.publisher.retire(entry)


#: Each boundary, the phase it leaves, and whether recovery ends with the new set.
CRASHES: dict[str, tuple[Callable[..., None], str, bool]] = {
    "after the rows": (_after_rows, "staging", False),
    "halfway through staging": (_mid_staging, "staging", False),
    "after staging": (_after_staging, "staging", False),
    "before the first replace": (_before_first_replace, "publishing", True),
    "between replaces": (_between_replaces, "publishing", True),
    "after the last replace": (_after_last_replace, "publishing", True),
    "before the retiring commit": (_before_retiring_commit, "publishing", True),
    "after the retiring commit": (_after_retiring_commit, "retiring", True),
    "between unlinks": (_between_unlinks, "retiring", True),
}


@pytest.mark.parametrize("shape", SHAPES)
@pytest.mark.parametrize("boundary", CRASHES)
def test_a_crash_at_any_boundary_recovers_to_one_whole_set(
    tmp_path: Path, shape: str, boundary: str
) -> None:
    if boundary == "between unlinks" and shape == "40-to-40":
        pytest.skip("every old name is reused, so nothing is unlinked")
    library = _library(tmp_path, shape)
    crash, phase, forward = CRASHES[boundary]

    with pytest.MonkeyPatch.context() as patched, pytest.raises(Crash):
        crash(library, library.host(), patched)

    assert library.rows()[0] == [phase]
    host = library.host()
    if phase != "retiring":
        # Nothing but the whole new set is ever on record.
        assert library.recorded(host) == list(library.old)
    _, entry = library.recover()

    assert entry.phase == ("done" if forward else "rolled_back")
    library.assert_new() if forward else library.assert_old()


@pytest.mark.parametrize("shape", SHAPES)
def test_a_unit_is_published_and_reconciling_it_again_changes_nothing(
    tmp_path: Path, shape: str
) -> None:
    library = _library(tmp_path, shape)
    host = library.host()

    entry = library.run(host)

    library.assert_new()
    again = host.publisher.reconcile(entry, library.commit(host))
    assert again.entry.phase == "done"
    library.assert_new()


@pytest.mark.parametrize("boundary", ["between replaces", "after the retiring commit"])
def test_a_crash_during_recovery_recovers_again(tmp_path: Path, boundary: str) -> None:
    library = _library(tmp_path, "40-to-1" if boundary.endswith("commit") else "1-to-40")
    with pytest.MonkeyPatch.context() as patched, pytest.raises(Crash):
        CRASHES[boundary][0](library, library.host(), patched)
    with pytest.MonkeyPatch.context() as patched, pytest.raises(Crash):
        if boundary.endswith("commit"):
            _crash_on(patched, os, "unlink", 3)
        else:
            _crash_on(patched, import_publication, "_publish", 3)
        library.recover()

    library.recover()

    library.assert_new()


def test_every_phase_is_either_open_or_closed() -> None:
    assert OPEN_PHASES | CLOSED_PHASES == set(get_args(JournalPhase))
    assert not OPEN_PHASES & CLOSED_PHASES


def test_rows_with_every_name_are_committed_before_the_first_byte(tmp_path: Path) -> None:
    library = _library(tmp_path, "1-to-40")
    host = library.host()

    entry = library.begin(host)

    assert library.rows() == (["staging"], 41)
    assert [part.destination for part in entry.parts] == [
        str(library.folder / name) for name in library.new
    ]
    assert len({part.staged for part in entry.parts}) == 40
    assert library.listing() == {**library.old, **UNMANAGED}


def test_no_file_is_written_until_its_row_is_committed(tmp_path: Path) -> None:
    library = _library(tmp_path, "1-to-40")
    host = library.host()
    real_create = ImportJournalStore.create
    real_link = os.link
    seen: list[tuple[list[str], int]] = []

    def create(*args: Any) -> JournalEntry:
        real_create(*args)
        raise Crash

    def link(*args: Any, **kwargs: Any) -> None:
        seen.append(library.rows())
        real_link(*args, **kwargs)

    with pytest.MonkeyPatch.context() as patched, pytest.raises(Crash):
        patched.setattr(ImportJournalStore, "create", create)
        library.begin(host)
    assert library.rows() == ([], 0)
    assert library.listing() == {**library.old, **UNMANAGED}

    with pytest.MonkeyPatch.context() as patched:
        patched.setattr(os, "link", link)
        host.publisher.stage(library.begin(host))

    # Another connection sees every name from the first file on.
    assert seen == [(["staging"], 41)] * 40


def test_the_new_names_are_on_disk_before_the_records_commit(tmp_path: Path) -> None:
    library = _library(tmp_path, "40-to-40")
    host = library.host()
    events: list[str] = []
    real_fsync, real_replace = os.fsync, os.replace
    folder = library.folder.stat().st_ino

    def fsync(descriptor: int) -> None:
        if os.fstat(descriptor).st_ino == folder:
            events.append("folder synced")
        real_fsync(descriptor)

    def rename(*args: Any, **kwargs: Any) -> None:
        events.append("replaced")
        real_replace(*args, **kwargs)

    def commit(current: JournalEntry) -> None:
        events.append("committing")
        library.commit(host)(current)

    entry = host.publisher.stage(library.begin(host))
    with pytest.MonkeyPatch.context() as patched:
        patched.setattr(os, "fsync", fsync)
        patched.setattr(os, "replace", rename)
        host.publisher.publish(entry, commit)

    assert events == [*["replaced"] * 40, "folder synced", "committing"]


@pytest.mark.parametrize("copied", [False, True], ids=["linked", "copied"])
def test_every_staged_file_is_on_disk_before_publishing(tmp_path: Path, copied: bool) -> None:
    library = _library(tmp_path, "1-to-40")
    host = library.host()
    synced: set[int] = set()
    real = os.fsync

    def fsync(descriptor: int) -> None:
        synced.add(os.fstat(descriptor).st_ino)
        real(descriptor)

    with pytest.MonkeyPatch.context() as patched:
        patched.setattr(os, "fsync", fsync)
        if copied:
            _no_links(patched)
        entry = host.publisher.stage(library.begin(host))

    inodes = {part.identity.inode for part in entry.parts if part.identity}
    assert len(inodes) == 40
    assert inodes <= synced
    assert library.folder.stat().st_ino in synced
    sources = {(library.transfer / name).stat().st_ino for name in library.new}
    assert inodes.isdisjoint(sources) if copied else inodes == sources


def test_a_copy_across_filesystems_publishes_and_keeps_the_download(tmp_path: Path) -> None:
    library = _library(tmp_path, "40-to-40")

    with pytest.MonkeyPatch.context() as patched:
        _no_links(patched)
        library.run(library.host())

    library.assert_new()
    for name, content in library.new.items():
        assert (library.transfer / name).read_bytes() == content
        assert (library.folder / name).stat().st_nlink == 1


def test_a_file_imported_onto_itself_keeps_its_one_name(tmp_path: Path) -> None:
    library = Library(tmp_path, FORTY, ())
    library.new = dict(library.old)
    plan = [
        PlannedPart(library.folder / name, library.folder / name, "primary", position)
        for position, name in enumerate(FORTY)
    ]
    host = library.host()

    entry = host.publisher.stage(library.begin(host, plan))
    entry = host.publisher.publish(entry, library.commit(host))
    host.publisher.retire(entry)

    library.assert_new()
    assert all(path.stat().st_nlink == 1 for path in library.folder.iterdir())


def test_a_download_already_linked_into_the_library_is_published_in_place(tmp_path: Path) -> None:
    library = _library(tmp_path, "40-to-40")
    for name in FORTY:
        (library.folder / name).unlink()
        os.link(library.transfer / name, library.folder / name)

    library.run(library.host())

    library.assert_new()


def _foreign_case(tmp_path: Path) -> tuple[Library, Path, Path]:
    """A 40-file unit crashed before publishing, with a foreign file then at one name."""

    library = _library(tmp_path, "1-to-40")
    with pytest.MonkeyPatch.context() as patched, pytest.raises(Crash):
        _before_first_replace(library, library.host(), patched)
    foreign = library.folder / "17.mp3"
    foreign.write_bytes(b"somebody else's")
    return library, foreign, tmp_path / "moved away.mp3"


def test_a_foreign_file_is_never_replaced_and_its_removal_finishes_the_unit(
    tmp_path: Path,
) -> None:
    library, foreign, away = _foreign_case(tmp_path)
    before = library.listing()

    _, entry = library.recover()

    assert entry.phase == "unresolved"
    assert str(foreign) in entry.message
    assert library.listing() == before
    assert library.rows() == (["unresolved"], 41)
    _, entry = library.recover()
    assert entry.phase == "unresolved"
    assert library.listing() == before

    foreign.rename(away)
    library.recover()

    library.assert_new()


def test_a_foreign_file_found_before_publishing_rolls_the_unit_back(tmp_path: Path) -> None:
    library = _library(tmp_path, "1-to-40")
    host = library.host()
    entry = host.publisher.stage(library.begin(host))
    (library.folder / "17.mp3").write_bytes(b"somebody else's")

    with pytest.raises(PublicationRefusedError, match="17.mp3"):
        host.publisher.publish(entry, library.commit(host))

    assert library.listing() == {**library.old, **UNMANAGED, "17.mp3": b"somebody else's"}
    assert library.rows() == (["rolled_back"], 0)


def test_a_refusing_check_rolls_the_unit_back(tmp_path: Path) -> None:
    library = _library(tmp_path, "40-to-1")
    host = library.host()
    entry = host.publisher.stage(library.begin(host))

    def check(_entry: JournalEntry) -> None:
        raise LookupError("this download's transfer changed")

    with pytest.raises(LookupError, match="transfer changed"):
        host.publisher.publish(entry, library.commit(host), check)

    library.assert_old()


@pytest.mark.parametrize("boundary", ["after staging", "between replaces", "between unlinks"])
def test_an_unmounted_root_changes_nothing(tmp_path: Path, boundary: str) -> None:
    library = _library(tmp_path, "1-to-40" if boundary == "between replaces" else "40-to-1")
    crash, phase, forward = CRASHES[boundary]
    with pytest.MonkeyPatch.context() as patched, pytest.raises(Crash):
        crash(library, library.host(), patched)
    rows = library.rows()
    away = tmp_path / "unplugged"
    library.root.rename(away)
    library.root.mkdir()

    _, entry = library.recover()

    assert entry.phase == phase
    assert library.rows() == rows
    assert list(library.root.iterdir()) == []
    library.root.rmdir()
    away.rename(library.root)
    library.recover()
    library.assert_new() if forward else library.assert_old()


def test_a_unit_is_not_begun_or_published_while_its_root_is_away(tmp_path: Path) -> None:
    library = _library(tmp_path, "40-to-1")
    host = library.host()
    entry = host.publisher.stage(library.begin(host))
    away = tmp_path / "unplugged"
    library.root.rename(away)
    library.root.mkdir()

    with pytest.raises(RootUnavailableError):
        host.publisher.publish(entry, library.commit(host))
    with pytest.raises(RootUnavailableError):
        library.begin(host)

    assert library.rows() == (["staging"], 41)
    away_entry = host.journal.get(entry.id)
    assert host.publisher.reconcile(away_entry, library.commit(host)).entry.phase == "staging"
    library.root.rmdir()
    away.rename(library.root)


def test_a_first_import_into_an_empty_root_recovers(tmp_path: Path) -> None:
    library = Library(tmp_path, (), ONE)
    for name in UNMANAGED:
        (library.folder / name).unlink()
    library.folder.rmdir()
    with pytest.MonkeyPatch.context() as patched, pytest.raises(Crash):
        _after_rows(library, library.host(), patched)

    _, entry = library.recover()

    assert entry.phase == "rolled_back"
    assert library.listing() == {}


@pytest.mark.parametrize("failing", [1, 20], ids=["first file", "twentieth file"])
def test_a_full_disk_while_staging_rolls_back(tmp_path: Path, failing: int) -> None:
    library = _library(tmp_path, "1-to-40")
    host = library.host()
    entry = library.begin(host)

    with pytest.MonkeyPatch.context() as patched, pytest.raises(OSError, match="No space"):
        _no_links(patched)
        _crash_on(patched, shutil, "copyfileobj", failing, OSError(errno.ENOSPC, "No space left"))
        host.publisher.stage(entry)

    library.assert_old()


def test_a_refused_permission_while_publishing_waits_for_the_next_reconcile(
    tmp_path: Path,
) -> None:
    library = _library(tmp_path, "1-to-40")
    host = library.host()
    entry = host.publisher.stage(library.begin(host))

    with pytest.MonkeyPatch.context() as patched, pytest.raises(PermissionError):
        _crash_on(patched, import_publication, "_publish", 3, PermissionError("Permission denied"))
        host.publisher.publish(entry, library.commit(host))

    assert library.rows() == (["publishing"], 41)
    (waiting,) = library.host().journal.open_entries()
    assert waiting.message == "Permission denied"
    _, entry = library.recover()
    assert entry.message == ""
    library.assert_new()


def test_a_reason_that_stops_recovery_is_kept_on_the_entry(tmp_path: Path) -> None:
    library = _library(tmp_path, "1-to-40")
    with pytest.MonkeyPatch.context() as patched, pytest.raises(Crash):
        _before_first_replace(library, library.host(), patched)
    assert library.host().journal.open_entries()[0].message == "", "a crash states no reason"

    with pytest.MonkeyPatch.context() as patched, pytest.raises(PermissionError):
        _crash_on(patched, import_publication, "_publish", 1, PermissionError("Permission denied"))
        library.recover()

    assert library.host().journal.open_entries()[0].message == "Permission denied"


def test_a_failing_commit_step_commits_nothing_of_it(tmp_path: Path) -> None:
    library = _library(tmp_path, "40-to-1")
    host = library.host()
    entry = host.publisher.stage(library.begin(host))

    def commit(current: JournalEntry) -> None:
        library.commit(host)(current)
        raise ValueError("the database refused")

    with pytest.raises(ValueError, match="refused"):
        host.publisher.publish(entry, commit)

    assert library.recorded(host) == list(library.old)
    assert host.acquisitions.get(library.acquisition.id)[0].state is AcquisitionState.GRABBED
    assert library.rows() == (["publishing"], 41)
    assert host.journal.get(entry.id).message == "the database refused"


def test_the_records_the_acquisition_and_the_phase_commit_together(tmp_path: Path) -> None:
    library = _library(tmp_path, "40-to-1")
    host = library.host()
    entry = host.publisher.stage(library.begin(host))

    def commit(current: JournalEntry) -> None:
        library.commit(host)(current)
        # Another connection still reads the old state until the phase moves too.
        with closing(sqlite3.connect(library.database)) as connection:
            (count,) = connection.execute("SELECT COUNT(*) FROM item_file_parts").fetchone()
        assert count == len(library.old)
        assert library.rows() == (["publishing"], 41)

    host.publisher.publish(entry, commit)

    assert library.rows()[0] == ["retiring"]
    assert library.recorded(library.host()) == list(ONE)
    assert set(library.old) <= set(library.listing()), "nothing is unlinked before it"


def test_gone_and_changed_superseded_files_are_skipped(tmp_path: Path) -> None:
    library = _library(tmp_path, "40-to-1")
    (library.folder / "01.mp3").unlink()
    host = library.host()
    entry = host.publisher.stage(library.begin(host))
    entry = host.publisher.publish(entry, library.commit(host))
    (library.folder / "01.mp3").write_bytes(b"back again")
    (library.folder / "02.mp3").unlink()
    (library.folder / "02.mp3").write_bytes(b"somebody else's")
    (library.folder / "03.mp3").unlink()

    settled = host.publisher.retire(entry)

    assert settled.entry.phase == "done"
    assert settled.problems == ()
    assert len(settled.removed) == 37
    assert library.listing() == {
        **library.new,
        **UNMANAGED,
        "01.mp3": b"back again",
        "02.mp3": b"somebody else's",
    }


def test_a_superseded_file_another_item_records_is_kept(tmp_path: Path) -> None:
    library = _library(tmp_path, "40-to-1")
    host = library.host()
    library.record(host.files, [library.folder / "01.mp3"], "other")

    library.run(host)

    assert (library.folder / "01.mp3").read_bytes() == library.old["01.mp3"]
    assert "02.mp3" not in library.listing()


def test_a_superseded_file_that_cannot_be_unlinked_is_noted_and_the_entry_closes(
    tmp_path: Path,
) -> None:
    library = _library(tmp_path, "40-to-1")
    host = library.host()
    entry = host.publisher.stage(library.begin(host))
    entry = host.publisher.publish(entry, library.commit(host))

    with pytest.MonkeyPatch.context() as patched:
        _crash_on(patched, os, "unlink", 1, PermissionError("Permission denied"))
        settled = host.publisher.retire(entry)

    assert settled.entry.phase == "done"
    (problem,) = settled.problems
    assert "01.mp3 was not removed" in problem
    assert settled.entry.message == problem
    assert library.listing() == {**library.new, **UNMANAGED, "01.mp3": library.old["01.mp3"]}


@pytest.mark.parametrize("names", [("01.mp3", "01.mp3"), ("Track.mp3", "track.MP3")])
def test_two_files_that_would_take_one_name_are_refused_before_staging(
    tmp_path: Path, names: tuple[str, str]
) -> None:
    library = _library(tmp_path, "40-to-1")
    host = library.host()
    plan = [
        PlannedPart(library.transfer / "Book.m4b", library.folder / name, "primary", position)
        for position, name in enumerate(names)
    ]

    with pytest.raises(PublicationRefusedError, match="one name"):
        library.begin(host, plan)

    assert library.rows() == ([], 0)


def test_a_destination_another_item_records_is_refused_before_staging(tmp_path: Path) -> None:
    library = _library(tmp_path, "1-to-40")
    host = library.host()
    library.record(host.files, [library.folder / "cover.jpg"], "other")
    plan = [PlannedPart(library.transfer / "01.mp3", library.folder / "cover.jpg")]

    with pytest.raises(PublicationRefusedError, match="another item"):
        library.begin(host, plan)

    assert library.rows() == ([], 0)


def test_a_destination_outside_the_root_folder_is_refused(tmp_path: Path) -> None:
    library = _library(tmp_path, "40-to-1")
    plan = [PlannedPart(library.transfer / "Book.m4b", tmp_path / "Book.m4b")]

    with pytest.raises(ValueError, match="outside its root folder"):
        library.begin(library.host(), plan)

    assert library.rows() == ([], 0)


def test_a_symlinked_source_is_never_followed(tmp_path: Path) -> None:
    library = _library(tmp_path, "40-to-1")
    secret = tmp_path / "secret"
    secret.write_bytes(b"secret")
    (library.transfer / "Book.m4b").unlink()
    (library.transfer / "Book.m4b").symlink_to(secret)
    host = library.host()

    with pytest.raises(PublicationRefusedError, match="not a regular file"):
        host.publisher.stage(library.begin(host))

    assert library.listing() == {**library.old, **UNMANAGED}
    assert library.recorded(host) == list(library.old)
    assert host.acquisitions.get(library.acquisition.id)[0].state is AcquisitionState.GRABBED
    assert library.rows() == ([], 0)


def test_a_title_gone_by_recovery_is_left_unresolved_with_every_file(tmp_path: Path) -> None:
    library = _library(tmp_path, "40-to-40")
    with pytest.MonkeyPatch.context() as patched, pytest.raises(Crash):
        _between_replaces(library, library.host(), patched)
    before = library.listing()
    library.targets.clear()

    host, entry = library.recover()

    assert entry.phase == "unresolved"
    assert "no longer in the library" in entry.message
    assert library.listing() == before
    assert library.recorded(host) == list(library.old)


def test_open_entries_name_what_they_hold_and_refuse_a_second_import(tmp_path: Path) -> None:
    library = _library(tmp_path, "40-to-40")
    host = library.host()
    entry = library.begin(host)
    journal = host.journal

    assert journal.open_entry(library.acquisition.id) == entry
    assert journal.open_entry("999") is None
    assert journal.active_targets() == {TARGET}
    assert TARGET in journal.active_targets()
    assert journal.holding(TARGET, (ITEM,)) == entry
    assert journal.holding(TARGET, path=entry.parts[0].destination.upper()) == entry
    assert journal.holding(TARGET, ("other",), entry.parts[0].source) is None
    assert journal.protected_paths() == {
        path for part in entry.parts for path in (part.source, part.staged)
    }
    with pytest.raises(ImportJournalConflictError):
        library.begin(host)
    for acquisition, item in (("999", ITEM), (library.acquisition.id, "other")):
        with pytest.raises(ImportJournalConflictError):
            journal.create(TARGET, (item,), acquisition, str(library.root), (), ())
    with pytest.raises(ImportJournalConflictError):
        journal.create(TARGET, ("other",), "999", str(library.root), entry.parts[:1], ())

    entry = host.publisher.stage(entry)
    host.publisher.retire(host.publisher.publish(entry, library.commit(host)))

    assert journal.open_entries() == ()
    assert journal.open_entry(library.acquisition.id) is None
    assert journal.active_targets() == frozenset()
    assert journal.protected_paths() == frozenset()
    assert journal.get(entry.id).parts == ()


def test_only_an_unresolved_entry_can_be_deleted_and_no_file_is_touched(tmp_path: Path) -> None:
    library, _, _ = _foreign_case(tmp_path)
    host = library.host()
    (entry,) = host.journal.open_entries()
    with pytest.raises(ValueError, match="cannot be deleted"):
        host.journal.delete(entry.id)
    host, entry = library.recover()
    before = library.listing()

    host.journal.delete(entry.id)

    assert library.rows() == ([], 0)
    assert library.listing() == before


@pytest.mark.parametrize(
    ("moves", "refused"),
    [
        ((), "retiring"),
        ((), "done"),
        ((), "unresolved"),
        (("publishing",), "rolled_back"),
        (("publishing",), "done"),
        (("publishing", "unresolved"), "retiring"),
        (("publishing", "unresolved"), "rolled_back"),
        (("publishing", "retiring"), "publishing"),
        (("publishing", "retiring"), "rolled_back"),
        (("publishing", "retiring", "done"), "publishing"),
        (("rolled_back",), "publishing"),
    ],
)
def test_the_store_refuses_a_phase_move_out_of_order(
    tmp_path: Path, moves: tuple[Any, ...], refused: Any
) -> None:
    library = _library(tmp_path, "40-to-1")
    host = library.host()
    entry = library.begin(host)
    for phase in moves:
        host.journal.advance(entry.id, phase)

    with pytest.raises(ValueError, match="cannot become"):
        host.journal.advance(entry.id, refused)


def test_publication_refuses_to_run_inside_a_host_write(tmp_path: Path) -> None:
    library = _library(tmp_path, "40-to-1")
    host = library.host()

    def inside() -> None:
        commit_pending()
        library.begin(host)

    with pytest.raises(RuntimeError, match="outside one"):
        WriteCoordinator().run(inside)

    assert library.rows() == ([], 0)


def test_the_downgrade_refuses_while_an_entry_is_open(
    tmp_path: Path, real_migrations: None
) -> None:
    del real_migrations
    library = _library(tmp_path, "40-to-1")
    host = library.host()
    entry = library.begin(host)

    with pytest.raises(RuntimeError, match="unfinished"):
        downgrade_to(library.database, "0061_item_file_parts")

    # The later revisions went down before 0062 refused; a start restores them.
    migrate(library.database)
    host.publisher.reconcile(entry, library.commit(host))
    downgrade_to(library.database, "0061_item_file_parts")
    with closing(sqlite3.connect(library.database)) as connection:
        tables = {name for (name,) in connection.execute("SELECT name FROM sqlite_master")}
        columns = {row[1] for row in connection.execute("PRAGMA table_info(acquisitions)")}
    assert not tables & {"import_unit_journals", "import_unit_journal_parts"}
    assert "layout_folder_depth" not in columns
    migrate(library.database)


def test_the_title_folders_depth_is_kept_with_the_layout(tmp_path: Path) -> None:
    library = _library(tmp_path, "40-to-1")
    host = library.host()
    record = replace(library.acquisition, id="", state=AcquisitionState.FAILED)
    layout = PurePosixPath("Frank Herbert/Dune/Dune")

    deep = host.acquisitions.add(replace(record, folder_depth=2), layout)
    plain = host.acquisitions.add(record, layout)

    assert host.acquisitions.get(deep.id)[0].folder_depth == 2
    assert host.acquisitions.get(plain.id)[0].folder_depth == 1


@pytest.mark.parametrize("changed", ["destination", "staged"])
def test_a_file_that_is_not_the_one_recorded_is_never_published_over_or_from(
    tmp_path: Path, changed: str
) -> None:
    library = _library(tmp_path, "40-to-40")
    with pytest.MonkeyPatch.context() as patched, pytest.raises(Crash):
        _before_first_replace(library, library.host(), patched)
    (entry,) = library.host().journal.open_entries()
    part = entry.parts[4]
    path = Path(part.destination if changed == "destination" else part.staged)
    # Another file under the same name: its identity is not the recorded one.
    other = tmp_path / "other"
    other.write_bytes(b"somebody else's, not ours")
    other.replace(path)
    before = library.listing()

    _, entry = library.recover()

    assert entry.phase == "unresolved"
    assert library.listing() == before


def test_an_old_name_that_is_the_published_file_is_kept(tmp_path: Path) -> None:
    library = Library(tmp_path, ONE, ())
    host = library.host()
    old, new = library.folder / "Book.m4b", library.folder / "Dune.m4b"

    entry = host.publisher.stage(library.begin(host, [PlannedPart(old, new)]))
    settled = host.publisher.retire(host.publisher.publish(entry, library.commit(host)))

    # A mount that aliases names would delete the new file by unlinking the old
    # name, so one that is the same file stays, as a single-file upgrade keeps it.
    assert settled.removed == ()
    assert old.samefile(new)
    assert library.recorded(library.host()) == ["Dune.m4b"]


def _another_device(patched: pytest.MonkeyPatch) -> None:
    """Every file reports a new device number, as some mounts do after a restart."""

    def moved(real: Callable[..., os.stat_result]) -> Callable[..., os.stat_result]:
        def look(*args: Any, **kwargs: Any) -> os.stat_result:
            values = list(real(*args, **kwargs))
            values[stat.ST_DEV] += 1000
            return os.stat_result(values)

        return look

    patched.setattr(os, "lstat", moved(os.lstat))
    patched.setattr(os, "fstat", moved(os.fstat))


@pytest.mark.parametrize("boundary", ["before the first replace", "between unlinks"])
def test_a_changed_device_number_does_not_stop_recovery(tmp_path: Path, boundary: str) -> None:
    library = _library(tmp_path, "40-to-1")
    with pytest.MonkeyPatch.context() as patched, pytest.raises(Crash):
        CRASHES[boundary][0](library, library.host(), patched)

    with pytest.MonkeyPatch.context() as patched:
        _another_device(patched)
        _, entry = library.recover()

    assert entry.phase == "done"
    library.assert_new()


def _fsync_fails(patched: pytest.MonkeyPatch, error: int, *, folders: bool) -> None:
    """``fsync`` fails on every folder, or on every file."""

    real = os.fsync

    def fsync(descriptor: int) -> None:
        if stat.S_ISDIR(os.fstat(descriptor).st_mode) is folders:
            raise OSError(error, os.strerror(error))
        real(descriptor)

    patched.setattr(os, "fsync", fsync)


def _nested_plan(library: Library) -> list[PlannedPart]:
    """Into a folder that does not exist yet, so that one is made."""

    return [
        replace(part, destination=library.folder / "Disc 1" / part.destination.name)
        for part in library.plan()
    ]


@pytest.mark.parametrize("error", [errno.EINVAL, errno.ENOTSUP, errno.EBADF])
def test_folders_that_cannot_be_synced_do_not_stop_a_unit(tmp_path: Path, error: int) -> None:
    library = _library(tmp_path, "40-to-40")
    host = library.host()

    with pytest.MonkeyPatch.context() as patched:
        _fsync_fails(patched, error, folders=True)
        entry = host.publisher.stage(library.begin(host, _nested_plan(library)))
        entry = host.publisher.publish(entry, library.commit(host))
        settled = host.publisher.retire(entry)

    assert settled.entry.phase == "done"
    assert settled.problems == ()
    assert len(settled.removed) == 40
    assert sorted(path.name for path in (library.folder / "Disc 1").iterdir()) == list(FORTY)


@pytest.mark.parametrize("folders", [True, False], ids=["a folder", "a file"])
def test_a_sync_that_really_fails_refuses_the_unit(tmp_path: Path, folders: bool) -> None:
    library = _library(tmp_path, "1-to-40")
    host = library.host()
    entry = library.begin(host)

    with pytest.MonkeyPatch.context() as patched, pytest.raises(OSError, match="Input/output"):
        _fsync_fails(patched, errno.EIO, folders=folders)
        host.publisher.stage(entry)

    # For a folder the temporary files went too, though no removal could be synced.
    library.assert_old()


def test_every_temporary_file_is_tried_when_one_cannot_be_removed(tmp_path: Path) -> None:
    library = _library(tmp_path, "1-to-40")
    host = library.host()
    entry = host.publisher.stage(library.begin(host))

    with pytest.MonkeyPatch.context() as patched, pytest.raises(PermissionError):
        _crash_on(patched, os, "unlink", 1, PermissionError("Permission denied"))
        host.publisher.reconcile(entry, library.commit(host))

    assert library.rows() == (["staging"], 41)
    stuck = Path(entry.parts[0].staged).name
    assert set(library.listing()) == {*library.old, *UNMANAGED, stuck}
    library.recover()
    library.assert_old()


def test_an_unlink_that_worked_is_not_reported_when_its_sync_fails(tmp_path: Path) -> None:
    library = _library(tmp_path, "40-to-1")
    host = library.host()
    entry = host.publisher.stage(library.begin(host))
    entry = host.publisher.publish(entry, library.commit(host))

    with pytest.MonkeyPatch.context() as patched:
        _fsync_fails(patched, errno.EIO, folders=True)
        settled = host.publisher.retire(entry)

    assert settled.problems == ()
    assert len(settled.removed) == 40
    library.assert_new()


def test_an_unreadable_destination_keeps_the_old_files_and_closes_the_entry(
    tmp_path: Path,
) -> None:
    library = _library(tmp_path, "40-to-1")
    host = library.host()
    entry = host.publisher.stage(library.begin(host))
    entry = host.publisher.publish(entry, library.commit(host))
    real = os.lstat

    def lstat(path: Any, *args: Any, **kwargs: Any) -> os.stat_result:
        if str(path).endswith("Book.m4b"):
            raise PermissionError("Permission denied")
        return real(path, *args, **kwargs)

    with pytest.MonkeyPatch.context() as patched:
        patched.setattr(os, "lstat", lstat)
        settled = host.publisher.retire(entry)

    assert settled.entry.phase == "done"
    assert settled.removed == ()
    (problem,) = settled.problems
    assert "Permission denied" in problem
    assert library.listing() == {**library.old, **library.new, **UNMANAGED}


def test_a_destination_directly_in_the_root_folder_is_refused(tmp_path: Path) -> None:
    library = _library(tmp_path, "40-to-1")
    plan = [PlannedPart(library.transfer / "Book.m4b", library.root / "Book.m4b")]

    with pytest.raises(PublicationRefusedError, match="directly in the root folder"):
        library.begin(library.host(), plan)

    assert library.rows() == ([], 0)


def test_a_symlinked_title_folder_gets_nothing_made_behind_it(tmp_path: Path) -> None:
    library = Library(tmp_path, (), ONE)
    outside = tmp_path / "outside"
    outside.mkdir()
    (library.root / "Linked").symlink_to(outside, target_is_directory=True)
    plan = [
        PlannedPart(library.transfer / "Book.m4b", library.root / "Linked" / "Disc 1" / "a.m4b")
    ]

    with pytest.raises(PublicationRefusedError, match="symbolic link"):
        library.begin(library.host(), plan)

    assert list(outside.iterdir()) == []
    assert library.rows() == ([], 0)


def _linked_record(tmp_path: Path, name: str) -> tuple[Library, Path]:
    """The one recorded file of the item is a link to a file elsewhere."""

    library = Library(tmp_path, ONE, ())
    elsewhere = tmp_path / "elsewhere.m4b"
    elsewhere.write_bytes(b"the link's target")
    (library.folder / "Book.m4b").unlink()
    (library.folder / "Book.m4b").symlink_to(elsewhere)
    (library.transfer / name).write_bytes(b"the new file")
    return library, elsewhere


def test_a_recorded_link_is_replaced_under_its_name_without_touching_its_target(
    tmp_path: Path,
) -> None:
    library, elsewhere = _linked_record(tmp_path, "Book.m4b")
    host = library.host()
    plan = [PlannedPart(library.transfer / "Book.m4b", library.folder / "Book.m4b")]

    entry = host.publisher.stage(library.begin(host, plan))
    host.publisher.retire(host.publisher.publish(entry, library.commit(host)))

    assert not (library.folder / "Book.m4b").is_symlink()
    assert (library.folder / "Book.m4b").read_bytes() == b"the new file"
    assert elsewhere.read_bytes() == b"the link's target"


def test_a_recorded_link_under_another_name_is_kept_and_noted(tmp_path: Path) -> None:
    library, elsewhere = _linked_record(tmp_path, "Dune.m4b")
    host = library.host()
    plan = [PlannedPart(library.transfer / "Dune.m4b", library.folder / "Dune.m4b")]

    entry = host.publisher.stage(library.begin(host, plan))
    settled = host.publisher.retire(host.publisher.publish(entry, library.commit(host)))

    (problem,) = settled.problems
    assert "symbolic link" in problem
    assert (library.folder / "Book.m4b").is_symlink()
    assert elsewhere.read_bytes() == b"the link's target"


def test_a_link_nothing_records_is_never_replaced(tmp_path: Path) -> None:
    library = _library(tmp_path, "1-to-40")
    host = library.host()
    link = library.folder / "17.mp3"
    link.symlink_to(library.folder / "cover.jpg")
    with pytest.raises(PublicationRefusedError, match="17.mp3"):
        library.begin(host)
    link.unlink()
    entry = host.publisher.stage(library.begin(host))
    # One that appears once staged.
    link.symlink_to(library.folder / "cover.jpg")

    with pytest.raises(PublicationRefusedError, match="17.mp3"):
        host.publisher.publish(entry, library.commit(host))

    assert (library.folder / "17.mp3").is_symlink()


class _WideInodes:
    """``os`` as a mount numbering files above what a signed 64-bit column holds."""

    OFFSET = 2**63 + 5

    def __getattr__(self, name: str) -> Any:
        return getattr(os, name)

    def lstat(self, path: Any, **kwargs: Any) -> os.stat_result:
        return self._wide(os.lstat(path, **kwargs))

    def fstat(self, descriptor: int) -> os.stat_result:
        return self._wide(os.fstat(descriptor))

    def _wide(self, found: os.stat_result) -> os.stat_result:
        values = list(found)
        values[stat.ST_INO] += self.OFFSET
        return os.stat_result(values)


@pytest.mark.parametrize("boundary", ["whole", "after staging"])
def test_inode_numbers_past_a_signed_integer_are_kept_exactly(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, boundary: str
) -> None:
    library = _library(tmp_path, "40-to-40")
    monkeypatch.setattr(import_publication, "os", _WideInodes())
    host = library.host()

    if boundary == "whole":
        library.run(host)
    else:
        staged = host.publisher.stage(library.begin(host))
        assert all(
            part.identity and part.identity.inode >= _WideInodes.OFFSET for part in staged.parts
        )
        assert all(
            old.identity and old.identity.inode >= _WideInodes.OFFSET for old in staged.superseded
        )
        # Read back exactly: publishing compares them with the files.
        assert host.journal.get(staged.id) == staged
        host.publisher.retire(host.publisher.publish(staged, library.commit(host)))

    library.assert_new()


def test_begin_refuses_symlink_and_directory_sources_before_staging(tmp_path: Path) -> None:
    library = Library(tmp_path, (), ONE)
    host = library.host()
    secret = tmp_path / "secret.m4b"
    secret.write_bytes(b"secret")
    symlink_src = library.transfer / "link.m4b"
    symlink_src.symlink_to(secret)
    dir_src = library.transfer / "dir.m4b"
    dir_src.mkdir()
    fifo_src = library.transfer / "fifo.m4b"
    os.mkfifo(fifo_src)

    for bad_source in (symlink_src, dir_src, fifo_src):
        with pytest.raises(PublicationRefusedError, match="regular file"):
            library.begin(host, [PlannedPart(bad_source, library.folder / "Book.m4b")])
        assert library.rows() == ([], 0)
        assert list(library.folder.glob("*.solarr-import")) == []

    # Positive control: a regular source still begins normally.
    entry = library.begin(
        host, [PlannedPart(library.transfer / "Book.m4b", library.folder / "Book.m4b")]
    )
    assert entry.phase == "staging"

    # Recorded-symlink destination replacement stays intact when source is regular.
    linked_root = tmp_path / "linked-dest"
    linked_root.mkdir()
    linked_library, elsewhere = _linked_record(linked_root, "Book.m4b")
    linked_host = linked_library.host()
    linked_plan = [
        PlannedPart(linked_library.transfer / "Book.m4b", linked_library.folder / "Book.m4b")
    ]
    staged = linked_host.publisher.stage(linked_library.begin(linked_host, linked_plan))
    linked_host.publisher.retire(
        linked_host.publisher.publish(staged, linked_library.commit(linked_host))
    )
    assert not (linked_library.folder / "Book.m4b").is_symlink()
    assert (linked_library.folder / "Book.m4b").read_bytes() == b"the new file"
    assert elsewhere.read_bytes() == b"the link's target"


def test_already_in_place_regular_file_publishes_to_done_without_copying_when_link_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    library = Library(tmp_path, ONE, ())
    destination = library.folder / "Book.m4b"
    host = library.host()
    copies: list[tuple[Path, Path]] = []

    def forbid_link(*_args: Any, **_kwargs: Any) -> None:
        raise OSError(errno.EPERM, "Operation not permitted")

    def count_copy(source: Path, staged: Path) -> None:
        copies.append((source, staged))
        raise AssertionError("copy_regular should not be called for already-in-place file")

    monkeypatch.setattr(os, "link", forbid_link)
    monkeypatch.setattr(import_publication, "copy_regular", count_copy)

    # Same regular file (same dev, ino) at source and destination.
    plan = [PlannedPart(destination, destination)]
    entry = library.begin(host, plan)
    staged = host.publisher.stage(entry)
    published = host.publisher.publish(staged, library.commit(host))
    assert published.phase == "retiring"
    settled = host.publisher.retire(published)
    assert settled.entry.phase == "done"
    assert copies == []
    assert destination.read_bytes() == library.old["Book.m4b"]
    assert list(library.folder.glob("*.solarr-import")) == []
