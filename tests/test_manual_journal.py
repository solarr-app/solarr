"""Journal entries of an import a person starts, which have no acquisition (ADR-0091).

Real files and a real database; the helpers are ``test_import_journal``'s. A
crash is a ``BaseException`` raised at one boundary, and recovery then runs
``finish_all`` on objects made anew, as startup does.
"""

from __future__ import annotations

import logging
import os
import sqlite3
import threading
from collections.abc import Callable, Generator
from contextlib import closing, contextmanager
from pathlib import Path
from typing import Any, cast, override

import pytest

from solarr.acquisition.contract import TransferLifecycle
from solarr.events import EventBus, ItemFileChanged
from solarr.files import publication as import_publication
from solarr.files.publication import ImportPublisher, PublicationRefusedError
from solarr.host import WriteCoordinator
from solarr.imports.unit import UnitImports, UnitPlan, unfinished_import, waiting
from solarr.queue import AcquisitionState, ImportUnfinishedError
from solarr.storage import database
from solarr.storage.import_journal import ImportJournalConflictError, JournalEntry, ManualInventory
from solarr_parser import Revision

from .conftest import downgrade_to
from .test_import_journal import (
    FORTY,
    ITEM,
    ONE,
    TARGET,
    UNMANAGED,
    Crash,
    Host,
    Library,
    _no_links,
)

INVENTORY = ManualInventory("mp3-128", Revision(2, 1, True), "Dune, read by someone", 7)


class Events(EventBus):
    def __init__(self) -> None:
        self.seen: list[object] = []

    @override
    def publish(self, event: Any) -> None:
        self.seen.append(event)


def _units(library: Library, host: Host | None = None, **given: Any) -> UnitImports:
    host = host or library.host()

    def unused(*_args: Any) -> Any:
        raise AssertionError("a manual entry has no acquisition")

    options: dict[str, Any] = {
        "journal": host.journal,
        "files": host.files,
        "store": host.acquisitions,
        "writes": WriteCoordinator(),
        "transfer_lifecycle": TransferLifecycle(),
        "events": None,
        "target_exists": library.targets.__contains__,
        "busy": lambda _target: None,
        "revision_of": unused,
        "refusals": unused,
        "remove_subtitles": None,
    }
    return UnitImports(**(options | given))


def _plan(library: Library) -> UnitPlan:
    return UnitPlan(TARGET, (ITEM,), library.root, tuple(library.plan()))


def _publish(units: UnitImports, library: Library, check: Any = lambda _entry: None) -> Any:
    return units.publish_manual(_plan(library), INVENTORY, check)


def _book(tmp_path: Path) -> Library:
    return Library(tmp_path, (), FORTY)


def _entry(library: Library) -> JournalEntry:
    (entry,) = library.host().journal.open_entries()
    return entry


def _staged(library: Library) -> list[str]:
    return [path.name for path in library.folder.glob("*.solarr-import")]


def _assert_untouched_acquisition(library: Library) -> None:
    record, _layout = library.host().acquisitions.get(library.acquisition.id)
    assert (record.state, record.message) == (AcquisitionState.GRABBED, "")


def _assert_imported(library: Library) -> None:
    host = library.host()
    assert library.listing() == {**library.new, **UNMANAGED}
    assert library.recorded(host) == list(library.new)
    assert library.rows() == (["done"], 0)
    found = host.files.get(TARGET, ITEM)
    assert found is not None
    assert (
        found.quality,
        found.revision,
        found.release_title,
        found.format_score,
        found.acquisition_id,
    ) == ("mp3-128", Revision(2, 1, True), "Dune, read by someone", 7, None)
    assert found.size == sum(map(len, library.new.values()))
    assert found.added is not None
    _assert_untouched_acquisition(library)


def test_a_manual_unit_is_published_and_recorded_from_its_inventory(tmp_path: Path) -> None:
    library = _book(tmp_path)
    events = Events()
    units = _units(library, events=events)

    published = _publish(units, library)

    assert (published.entry.phase, published.entry.is_manual, published.notes) == ("done", True, ())
    assert events.seen == [ItemFileChanged(TARGET, ITEM)]
    _assert_imported(library)


@contextmanager
def _stop_at(name: str, call: int, of: object = import_publication) -> Generator[None]:
    """Stop the process at the ``call``-th use of ``of.name``."""

    real = getattr(of, name)
    calls = 0

    def wrapper(*args: Any, **kwargs: Any) -> Any:
        nonlocal calls
        calls += 1
        if calls == call:
            raise Crash
        return real(*args, **kwargs)

    with pytest.MonkeyPatch.context() as patched:
        patched.setattr(of, name, wrapper)
        yield


@contextmanager
def _between_link_and_unlink(part: int) -> Generator[None]:
    """Stop once the ``part``-th staged file is linked to its name, before its own is gone."""

    real = os.unlink
    calls = 0

    def unlink(path: Any, *args: Any, **kwargs: Any) -> None:
        nonlocal calls
        if str(path).endswith(".solarr-import"):
            calls += 1
            if calls == part:
                raise Crash
        real(path, *args, **kwargs)

    with pytest.MonkeyPatch.context() as patched:
        patched.setattr(os, "unlink", unlink)
        yield


#: Each boundary, the phase it leaves, and whether startup ends with the book.
CRASHES: dict[str, tuple[Callable[[], Any], str, bool]] = {
    "staging chapter 17": (lambda: _stop_at("_stage", 17), "staging", False),
    "between link and unlink of 17": (lambda: _between_link_and_unlink(17), "publishing", True),
    "before the commit": (lambda: _stop_at("_commit", 1, UnitImports), "publishing", True),
    "before retiring": (lambda: _stop_at("retire", 1, ImportPublisher), "retiring", True),
}


@pytest.mark.parametrize("boundary", CRASHES)
def test_startup_finishes_or_undoes_a_manual_unit(tmp_path: Path, boundary: str) -> None:
    library = _book(tmp_path)
    stop, phase, forward = CRASHES[boundary]

    with stop(), pytest.raises(Crash):
        _publish(_units(library), library)

    assert _entry(library).phase == phase
    if boundary.startswith("between"):
        first, second = library.folder / "17.mp3", Path(_entry(library).parts[16].staged)
        assert first.stat().st_ino == second.stat().st_ino

    _units(library).finish_all()

    if forward:
        _assert_imported(library)
    else:
        assert library.listing() == UNMANAGED
        assert library.recorded(library.host()) == []
        assert library.rows() == (["rolled_back"], 0)
        _assert_untouched_acquisition(library)


def test_the_monitor_finishes_a_retiring_manual_entry(tmp_path: Path) -> None:
    library = _book(tmp_path)
    with _stop_at("retire", 1, ImportPublisher), pytest.raises(Crash):
        _publish(_units(library), library)

    _units(library).finish_all("retiring")

    _assert_imported(library)


def test_closing_removes_a_staged_name_left_beside_its_published_one(tmp_path: Path) -> None:
    library = _book(tmp_path)
    with _stop_at("retire", 1, ImportPublisher), pytest.raises(Crash):
        _publish(_units(library), library)
    part = _entry(library).parts[16]
    os.link(part.destination, part.staged)

    _units(library).finish_all()

    _assert_imported(library)


def _foreign_at(chapter: int) -> pytest.MonkeyPatch:
    """A foreign file takes the chapter's name after every check, just before it is published."""

    real = import_publication._publish
    patched = pytest.MonkeyPatch()

    def publish(root: Path, staged: Path, destination: Path, **kwargs: Any) -> Any:
        if destination.name == f"{chapter:02}.mp3":
            destination.write_bytes(b"somebody else's")
        return real(root, staged, destination, **kwargs)

    patched.setattr(import_publication, "_publish", publish)
    return patched


def test_a_file_that_races_in_is_kept_and_leaves_the_unit_unresolved(tmp_path: Path) -> None:
    library = _book(tmp_path)
    patched = _foreign_at(17)
    try:
        published = _publish(_units(library), library)
    finally:
        patched.undo()

    assert published.entry.phase == "unresolved"
    assert (library.folder / "17.mp3").read_bytes() == b"somebody else's"
    assert library.recorded(library.host()) == []
    said = waiting(published.entry)
    assert str(library.folder / "17.mp3") in said
    assert "repeat the manual import" in said
    assert "queue" not in said
    unfinished = unfinished_import(library.host().journal, TARGET)
    assert unfinished is not None
    assert unfinished.needs_person
    with pytest.raises(ImportUnfinishedError, match="repeat the manual import"):
        _units(library).refuse_held(TARGET, (ITEM,))

    # Repeating while it is in the way changes nothing.
    held = _units(library).reconcile_manual(TARGET, (ITEM,))
    assert held is not None
    assert held.phase == "unresolved"
    assert (library.folder / "17.mp3").read_bytes() == b"somebody else's"

    (library.folder / "17.mp3").unlink()
    assert _units(library).reconcile_manual(TARGET, (ITEM,)) is None
    _assert_imported(library)


def test_reconciling_for_other_items_leaves_the_entry(tmp_path: Path) -> None:
    library = _book(tmp_path)
    with _stop_at("_commit", 1, UnitImports), pytest.raises(Crash):
        _publish(_units(library), library)

    assert _units(library).reconcile_manual(TARGET, ("other",)) is None
    assert _entry(library).phase == "publishing"


def test_a_manual_unit_publishes_without_hard_links(tmp_path: Path) -> None:
    library = _book(tmp_path)
    with pytest.MonkeyPatch.context() as patched:
        _no_links(patched)
        published = _publish(_units(library), library)

    assert published.entry.phase == "done"
    _assert_imported(library)


def test_without_hard_links_a_file_that_races_in_is_still_kept(tmp_path: Path) -> None:
    library = _book(tmp_path)
    patched = _foreign_at(17)
    try:
        _no_links(patched)
        published = _publish(_units(library), library)
    finally:
        patched.undo()

    assert published.entry.phase == "unresolved"
    assert (library.folder / "17.mp3").read_bytes() == b"somebody else's"


@pytest.mark.parametrize(
    "stored",
    [
        "not json",
        "[]",
        "{}",
        '{"quality": "", "revision": [1, 0, false], "release_title": "", "format_score": 0}',
        '{"quality": "a", "revision": [1], "release_title": "", "format_score": 0}',
    ],
)
def test_a_broken_inventory_waits_for_a_person(tmp_path: Path, stored: str) -> None:
    library = _book(tmp_path)
    with _stop_at("_commit", 1, UnitImports), pytest.raises(Crash):
        _publish(_units(library), library)
    with closing(sqlite3.connect(library.database)) as connection, connection:
        connection.execute("UPDATE import_unit_journals SET inventory_json = ?", (stored,))

    units = _units(library)
    units.finish_all()

    entry = _entry(library)
    assert (entry.phase, entry.is_manual) == ("unresolved", True)
    assert library.recorded(library.host()) == []
    assert "Remove the title without its files" in waiting(entry)
    assert library.listing() == {**library.new, **UNMANAGED}
    with units.releasing(TARGET) as drop:
        drop()
    assert library.rows() == ([], 0)


def test_two_finishers_never_run_on_one_entry_at_once(tmp_path: Path) -> None:
    library = _book(tmp_path)
    with _stop_at("_commit", 1, UnitImports), pytest.raises(Crash):
        _publish(_units(library), library)
    units = _units(library)
    key = _entry(library).acquisition_id
    inside, leave = threading.Event(), threading.Event()
    commits: list[int] = []
    real = UnitImports._commit

    def commit(self: UnitImports, entry: JournalEntry) -> None:
        commits.append(entry.id)
        inside.set()
        assert leave.wait(10)
        real(self, entry)

    with pytest.MonkeyPatch.context() as patched:
        patched.setattr(UnitImports, "_commit", commit)
        first = threading.Thread(target=units.finish, args=(key,))
        first.start()
        assert inside.wait(10)
        second = threading.Thread(target=units.finish, args=(key,))
        second.start()
        second.join(0.3)
        waited = second.is_alive()
        # The title is not removed under a running finisher either.
        with pytest.raises(ImportUnfinishedError, match="running"), units.releasing(TARGET):
            pass
        leave.set()
        first.join(10)
        second.join(10)

    assert waited
    assert len(commits) == 1
    _assert_imported(library)


def test_a_title_is_not_released_while_its_manual_import_runs(tmp_path: Path) -> None:
    library = _book(tmp_path)
    units = _units(library)
    refused: list[Exception] = []

    def release() -> None:
        try:
            with units.releasing(TARGET):
                pass
        except ImportUnfinishedError as error:
            refused.append(error)

    def check(_entry: JournalEntry) -> None:
        other = threading.Thread(target=release)
        other.start()
        other.join(10)

    _publish(units, library, check)

    assert len(refused) == 1


def test_a_title_removed_without_its_files_drops_the_manual_entry(tmp_path: Path) -> None:
    library = _book(tmp_path)
    with _stop_at("_commit", 1, UnitImports), pytest.raises(Crash):
        _publish(_units(library), library)
    before = library.listing()

    with _units(library).releasing(TARGET) as drop:
        drop()

    assert library.rows() == ([], 0)
    assert library.listing() == before
    _assert_untouched_acquisition(library)


def test_a_second_manual_import_of_the_items_is_refused_while_open(tmp_path: Path) -> None:
    library = _book(tmp_path)
    with _stop_at("_stage", 17), pytest.raises(Crash):
        _publish(_units(library), library)

    with pytest.raises(ImportJournalConflictError):
        _publish(_units(library), library)


def test_a_refused_check_is_raised_and_only_the_latest_attempt_is_kept(tmp_path: Path) -> None:
    library = _book(tmp_path)

    def check(_entry: JournalEntry) -> None:
        raise PublicationRefusedError("no")

    for _attempt in range(2):
        with pytest.raises(PublicationRefusedError, match="no"):
            _publish(_units(library), library, check)

    assert library.rows() == (["rolled_back"], 0)
    assert library.listing() == UNMANAGED


def test_an_error_while_publishing_is_reported_on_the_open_entry(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    library = _book(tmp_path)

    def refuse(*_args: Any, **_kwargs: Any) -> None:
        raise PermissionError("not allowed")

    with pytest.MonkeyPatch.context() as patched:
        patched.setattr(import_publication, "_publish", refuse)
        published = _publish(_units(library), library)

    assert published.entry.phase == "publishing"
    said = waiting(published.entry)
    assert "not allowed" in said
    assert "repeat the manual import" in said
    assert _units(library).reconcile_manual(TARGET, (ITEM,)) is None
    _assert_imported(library)


def test_what_a_manual_unit_left_is_noted_in_the_log_and_the_result(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    library = Library(tmp_path, ONE, FORTY)
    old = str(library.folder / "Book.m4b")

    def stubborn(path: Any, *args: Any, **kwargs: Any) -> None:
        if str(path) == "Book.m4b":
            raise PermissionError("not allowed")
        real(path, *args, **kwargs)

    real = os.unlink
    with pytest.MonkeyPatch.context() as patched, caplog.at_level(logging.INFO):
        patched.setattr(os, "unlink", stubborn)
        published = _publish(_units(library), library)

    assert published.entry.phase == "done"
    assert len(published.notes) == 1
    assert old in published.notes[0]
    assert any(
        record.levelno == logging.INFO and published.notes[0] in record.getMessage()
        for record in caplog.records
    )
    _assert_untouched_acquisition(library)


def test_the_downgrade_refuses_only_while_a_manual_entry_is_open(
    tmp_path: Path, real_migrations: None
) -> None:
    del real_migrations
    library = _book(tmp_path)
    with _stop_at("_stage", 17), pytest.raises(Crash):
        _publish(_units(library), library)

    with pytest.raises(RuntimeError, match="manual import is unfinished"):
        downgrade_to(library.database, "0063_audiobook_catalog")

    _units(library).finish_all()
    downgrade_to(library.database, "0063_audiobook_catalog")
    with closing(sqlite3.connect(library.database)) as connection:
        columns = {row[1] for row in connection.execute("PRAGMA table_info(import_unit_journals)")}
    assert "inventory_json" not in columns
    database.migrate(library.database)


def test_an_unresolved_import_also_names_giving_up(tmp_path: Path) -> None:
    library = _book(tmp_path)
    patched = _foreign_at(17)
    try:
        published = _publish(_units(library), library)
    finally:
        patched.undo()

    said = waiting(published.entry)

    assert "repeat the manual import" in said
    assert "remove the title without its files" in said


@pytest.mark.parametrize(
    "fields",
    [
        {"quality": " "},
        {"quality": None},
        {"release_title": None},
        {"format_score": True},
        {"revision": Revision(cast(int, 1.5))},
    ],
)
def test_an_inventory_that_could_not_be_read_back_is_never_made(fields: dict[str, Any]) -> None:
    given: dict[str, Any] = {"quality": "mp3-128", "revision": Revision(), "release_title": "Dune"}
    given |= fields

    with pytest.raises(ValueError, match="import inventory"):
        ManualInventory(**given)


def test_an_entry_left_in_staging_says_why_and_to_repeat(tmp_path: Path) -> None:
    library = _book(tmp_path)

    def stubborn(_entry: JournalEntry) -> None:
        raise PermissionError("temporaries are stuck")

    def check(_entry: JournalEntry) -> None:
        raise PublicationRefusedError("not this one")

    with pytest.MonkeyPatch.context() as patched:
        patched.setattr(import_publication, "_discard", stubborn)
        left = _publish(_units(library), library, check).entry

    said = waiting(left)
    assert left.phase == "staging"
    assert "not this one" in said
    assert "repeat the manual import" in said
