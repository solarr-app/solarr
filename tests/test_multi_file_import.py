"""Automatic import of units of several files, and what an unfinished one holds
(ADR-0091 section 4).

One real host over the native API: real files, a real database, the controlled
indexer and download client. Nothing ships a unit of several files yet, so a
synthetic classifier stands in on the movie module: a transfer's ``.mp3`` and
``.m4b`` files are one unit, each filed under its own name.

A crash is a ``BaseException`` raised at one boundary of the publisher.
"""

from __future__ import annotations

import errno
import logging
import os
import shutil
import sqlite3
from collections.abc import Generator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from pathlib import Path, PurePosixPath
from threading import Event, Thread
from typing import Any

import pytest
from fastapi.testclient import TestClient

from solarr import cli
from solarr.acquisition.stalled_downloads import StalledDownloadConfiguration, StallEntry
from solarr.api.app import create_app
from solarr.api.kernel import Runtime
from solarr.events import DomainEvent, EventBus, ImportCompleted
from solarr.files import publication as import_publication
from solarr.files.publication import PlannedPart
from solarr.files.records import ItemFile, ItemFilePart, header_of
from solarr.imports import placement as acquisition_import
from solarr.imports.unit import UnitPlan
from solarr.library.target_removal import TargetRemovalService
from solarr.media import (
    FileFacts,
    ImportLayout,
    ImportUnit,
    LibraryTarget,
    MediaItem,
    MovieModule,
    UnitCompleteness,
    UnitPart,
)
from solarr.media.info import MediaFacts
from solarr.plugins.download_clients import DownloadClientService
from solarr.queue import AcquisitionRecord, AcquisitionState, ImportUnfinishedError
from solarr.storage.database import LibraryStore, create_library_engine
from solarr.storage.file_organization import FileOrganizationStore
from solarr.storage.files import ItemFileStore
from solarr.storage.import_journal import ImportJournalStore, ManualInventory
from solarr_cli.commands import _detached, _failed_outcomes
from solarr_cli.output import as_text
from solarr_parser import Revision
from solarr_plugin_api import DownloadState, DownloadStatus

from .conftest import pipeline_plugins
from .test_import_upgrade_guard import HEADERS, Host, _add, _grab, host

__all__ = ["host"]

_DATA_KEPT = "left in the download client: an import of it is unresolved, so its files are kept"
_TEMPORARY = "temporary files were left in its folder"
FORTY = tuple(f"{number:02}.mp3" for number in range(1, 41))
ONE = ("Book.m4b",)
UNMANAGED = {"cover.jpg": b"cover", "metadata.json": b"{}"}


class Crash(BaseException):
    """The process stopping: nothing may handle it."""


@dataclass
class Transfer:
    """What the download client says of the one transfer."""

    folder: Path
    files: tuple[str, ...] = ()
    state: DownloadState = DownloadState.COMPLETED
    completeness: UnitCompleteness = UnitCompleteness.COMPLETE

    def hold(self, names: Sequence[str]) -> None:
        """The transfer's files, each with its own bytes."""

        if self.folder.exists():
            shutil.rmtree(self.folder)
        self.folder.mkdir(parents=True)
        paths = [self.folder / name for name in names]
        for path in paths:
            path.write_bytes(f"new {path.name} and longer".encode())
        self.files = tuple(str(path) for path in paths)


@pytest.fixture
def transfer(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Transfer:
    transfer = Transfer(tmp_path / "downloads" / "Book")

    def classify(
        _module: MovieModule, files: Sequence[str], *, requested_items: int
    ) -> tuple[ImportUnit, ...]:
        sources = sorted(Path(name) for name in files)
        parts = tuple(UnitPart(source, "primary", index) for index, source in enumerate(sources))
        reason = "" if transfer.completeness is UnitCompleteness.COMPLETE else "as stated"
        return (ImportUnit(parts, transfer.completeness, reason, sources[0]),)

    def layout(
        module: MovieModule,
        items: tuple[MediaItem, ...],
        unit: ImportUnit,
        file: FileFacts | None = None,
    ) -> ImportLayout:
        folder = module.import_layout(items, file).parts[0]
        return ImportLayout(
            PurePosixPath(folder), tuple(PurePosixPath(part.source.stem) for part in unit.parts)
        )

    monkeypatch.setattr(MovieModule, "classify_transfer", classify, raising=False)
    monkeypatch.setattr(MovieModule, "unit_layout", layout, raising=False)
    monkeypatch.setattr(MovieModule, "valid_probe", lambda _module, _facts: None, raising=False)
    status = DownloadClientService.download_status_with_timeout

    def listed(service: DownloadClientService, key: str, handle: Any, **kwargs: Any) -> Any:
        found = status(service, key, handle, **kwargs)
        return replace(found, state=transfer.state, files=transfer.files)

    monkeypatch.setattr(DownloadClientService, "download_status_with_timeout", listed)
    return transfer


@pytest.fixture
def announced(monkeypatch: pytest.MonkeyPatch) -> list[ImportCompleted]:
    """Every import announced, by this host and any started after it."""

    found: list[ImportCompleted] = []
    deliver = EventBus._deliver

    def capture(bus: EventBus, event: DomainEvent) -> None:
        if isinstance(event, ImportCompleted):
            found.append(event)
        deliver(bus, event)

    monkeypatch.setattr(EventBus, "_deliver", capture)
    return found


@dataclass
class Book:
    """One movie in the library, grabbed, and its folder."""

    host: Host
    target: str
    item: str
    acquisition: str = ""
    folder_at_start: Path = Path()
    old: dict[str, bytes] = field(default_factory=dict[str, bytes])

    @property
    def runtime(self) -> Runtime:
        return self.host.client.app.state.runtime  # ty: ignore[missing-attribute]

    @property
    def library_target(self) -> LibraryTarget:
        owner, key = self.target.split("/")
        return LibraryTarget(owner, key)

    @property
    def folder(self) -> Path:
        details = self.runtime.details.get(self.library_target)
        assert details is not None and details.path is not None
        return Path(details.path)

    def record(self) -> AcquisitionRecord:
        return self.runtime.acquisitions.get(self.acquisition)

    def run(self) -> AcquisitionRecord:
        return self.runtime.imports.import_completed(self.acquisition)

    def listing(self) -> dict[str, bytes]:
        return {path.name: path.read_bytes() for path in sorted(self.folder.iterdir())}

    def recorded(self) -> list[str]:
        found = self.runtime.item_files.get(self.library_target, self.item)
        return [] if found is None else [Path(path).name for path in found.all_paths]

    def open_phase(self) -> str | None:
        entry = self.runtime.imports.units.open_entry(self.acquisition)
        return None if entry is None else entry.phase


def _book(
    host: Host, transfer: Transfer, old: Sequence[str] = (), new: Sequence[str] = FORTY
) -> Book:
    """A grabbed movie that has ``old`` recorded and whose transfer holds ``new``."""

    target, items = _add(host, "movie", "tmdb", "78")
    book = Book(host, target, items[0])
    book.folder_at_start = book.folder
    book.folder.mkdir(parents=True, exist_ok=True)
    book.old = {name: f"old {name}".encode() for name in old}
    for name, content in {**book.old, **UNMANAGED}.items():
        (book.folder / name).write_bytes(content)
    if old:
        parts = tuple(
            ItemFilePart(str(book.folder / name), "primary", len(book.old[name]), position)
            for position, name in enumerate(old)
        )
        path, size = header_of(parts)
        book.runtime.item_files.record(
            ItemFile(
                None,
                book.library_target,
                book.item,
                path,
                "hdtv-720p",
                size=size,
                parts=parts,
            )
        )
    book.acquisition = _grab(host, target, items)["id"]
    transfer.hold(new)
    return book


def _sources(transfer: Transfer) -> dict[str, bytes]:
    return {Path(name).name: Path(name).read_bytes() for name in transfer.files}


def _assert_imported(book: Book, transfer: Transfer) -> None:
    new = _sources(transfer)
    assert book.record().state is AcquisitionState.IMPORTED, book.record().message
    assert book.listing() == {**new, **UNMANAGED}
    assert book.recorded() == list(new)
    assert book.open_phase() is None


def _assert_untouched(book: Book) -> None:
    assert book.listing() == {**book.old, **UNMANAGED}
    assert book.recorded() == list(book.old)


@contextmanager
def _crash(monkeypatch: pytest.MonkeyPatch, boundary: str, after: int = 0) -> Generator[None]:
    """Stop the process in ``staging``, ``publishing`` or ``retiring``."""

    name = {"staging": "_stage", "publishing": "_publish", "retiring": "_unlink"}[boundary]
    real = getattr(import_publication, name)
    calls: list[object] = []

    def stop(*args: Any, **kwargs: Any) -> Any:
        if boundary == "retiring" and str(args[1]).endswith(".solarr-import"):
            return real(*args, **kwargs)
        calls.append(args)
        if len(calls) > after:
            raise Crash
        return real(*args, **kwargs)

    with monkeypatch.context() as patched:
        patched.setattr(import_publication, name, stop)
        yield


def _interrupt(book: Book, monkeypatch: pytest.MonkeyPatch, boundary: str, after: int = 0) -> None:
    with _crash(monkeypatch, boundary, after), pytest.raises(Crash):
        book.run()
    assert book.open_phase() == boundary


@contextmanager
def _restarted(book: Book) -> Generator[Book]:
    """The same host started again, as after its process died."""

    book.host.client.__exit__(None, None, None)
    base = book.host.library.parent
    app = create_app(
        base / "library.db",
        "api-secret",
        library_root=book.host.library,
        plugins=pipeline_plugins(),
    )
    with TestClient(app) as client:
        yield replace(book, host=replace(book.host, client=client))


# -- publication --------------------------------------------------------------


def test_single_item_40_part_import_places_and_records_all_40_parts(
    host: Host, transfer: Transfer, announced: list[ImportCompleted]
) -> None:
    book = _book(host, transfer)

    imported = book.run()

    assert (imported.state, imported.message) == (AcquisitionState.IMPORTED, "import complete")
    assert imported.files == tuple(str(book.folder / name) for name in FORTY)
    _assert_imported(book, transfer)
    found = book.runtime.item_files.get(book.library_target, book.item)
    assert found is not None
    assert [part.position for part in found.parts] == list(range(40))
    assert found.size == sum(map(len, _sources(transfer).values()))
    assert found.path == str(book.folder / "01.mp3")
    assert found.acquisition_id == book.acquisition and found.quality == "bluray-1080p"
    # Once per import, however many files it has.
    assert [(event.record.item_keys, event.is_upgrade) for event in announced] == [
        ((book.item,), False)
    ]
    assert book.run() == imported
    assert len(announced) == 1


@pytest.mark.parametrize(("old", "new"), [(FORTY, ONE), (ONE, FORTY)], ids=["40-to-1", "1-to-40"])
def test_upgrade_between_40_mp3_and_one_m4b_retires_the_old_set_and_keeps_unmanaged_files(
    host: Host,
    transfer: Transfer,
    announced: list[ImportCompleted],
    old: tuple[str, ...],
    new: tuple[str, ...],
) -> None:
    book = _book(host, transfer, old, new)
    folder = book.folder

    book.run()

    _assert_imported(book, transfer)
    assert folder.is_dir()
    assert [event.is_upgrade for event in announced] == [True]


def test_an_upgrade_that_is_refused_for_the_item_is_treated_as_any_other(
    host: Host, transfer: Transfer
) -> None:
    book = _book(host, transfer, ONE, FORTY)
    present = book.runtime.item_files.get(book.library_target, book.item)
    assert present is not None
    book.runtime.item_files.record(replace(present, quality="bluray-2160p-remux"))

    failed = book.run()

    assert failed.state is AcquisitionState.FAILED
    assert failed.message.startswith("not an upgrade for the existing file")
    _assert_untouched(book)


def test_a_multi_part_unit_across_filesystems_is_copied(
    host: Host, transfer: Transfer, monkeypatch: pytest.MonkeyPatch
) -> None:
    book = _book(host, transfer)
    link = os.link

    def another_device(source: Any, destination: Any, **kwargs: Any) -> None:
        if str(source).startswith(str(transfer.folder)):
            raise OSError(errno.EXDEV, "Invalid cross-device link")
        link(source, destination, **kwargs)

    monkeypatch.setattr(os, "link", another_device)

    book.run()

    _assert_imported(book, transfer)
    assert not any(Path(name).samefile(book.folder / Path(name).name) for name in transfer.files)


@pytest.mark.parametrize(
    ("completeness", "state", "blocked", "said"),
    [
        (UnitCompleteness.INCOMPLETE, AcquisitionState.GRABBED, False, "retrying"),
        (UnitCompleteness.AMBIGUOUS, AcquisitionState.FAILED, False, "manual import"),
        (UnitCompleteness.INVALID, AcquisitionState.FAILED, True, "release blocklisted"),
    ],
)
def test_completeness_outcomes_hold_incomplete_fail_ambiguous_without_block_and_block_invalid(
    host: Host,
    transfer: Transfer,
    completeness: UnitCompleteness,
    state: AcquisitionState,
    blocked: bool,
    said: str,
) -> None:
    book = _book(host, transfer, ONE, FORTY)
    transfer.completeness = completeness

    settled = book.run()

    assert settled.state is state
    assert said in settled.message and "01.mp3: as stated" in settled.message
    assert bool(book.runtime.blocklist.list(book.library_target)) is blocked
    _assert_untouched(book)
    assert book.open_phase() is None


def test_one_part_that_is_no_video_is_a_verdict_on_the_whole_unit(
    host: Host, transfer: Transfer, monkeypatch: pytest.MonkeyPatch
) -> None:
    book = _book(host, transfer)
    facts = MediaFacts("mp3", 1.0, None)

    def read(path: Path, /, *, timeout: float | None = None) -> MediaFacts | None:
        return facts if path.name == "07.mp3" else None

    book.runtime.imports._read_source = read
    monkeypatch.setattr(
        MovieModule,
        "valid_probe",
        lambda _module, read: "no audio in it" if read == facts else None,
    )
    book.runtime.imports._clock = lambda: 4e9

    failed = book.run()

    assert failed.state is AcquisitionState.FAILED
    assert failed.message.startswith("07.mp3: no audio in it")
    _assert_untouched(book)


def test_parts_of_a_unit_share_the_read_budget_and_one_left_unread_holds_it(
    host: Host, transfer: Transfer
) -> None:
    book = _book(host, transfer, new=("01.mp3", "02.mp3", "03.mp3"))
    now = [0.0]
    timeouts: list[float | None] = []

    def read(path: Path, /, *, timeout: float | None = None) -> MediaFacts | None:
        timeouts.append(timeout)
        now[0] += 200.0
        return MediaFacts("mp3", 1.0, None)

    book.runtime.imports._read_source = read
    with pytest.MonkeyPatch.context() as patched:
        patched.setattr(acquisition_import, "monotonic", lambda: now[0])

        held = book.run()

        assert held.state is AcquisitionState.GRABBED
        assert held.message == (
            "not imported yet, retrying: 01.mp3: 1 of 3 files are not yet read by ffprobe"
        )
        assert timeouts == [300.0, 100.0]
        assert not (book.folder / "01.mp3").exists()

        # What was read is kept, so the next poll reads only what is left.
        book.run()

    assert timeouts == [300.0, 100.0, 300.0]
    _assert_imported(book, transfer)


def test_a_read_cut_short_by_the_budget_holds_the_unit(host: Host, transfer: Transfer) -> None:
    book = _book(host, transfer, new=("01.mp3", "02.mp3"))
    now = [0.0]

    def timed_out(path: Path, /, *, timeout: float | None = None) -> MediaFacts | None:
        assert timeout is not None
        now[0] += timeout
        return None

    book.runtime.imports._read_source = timed_out
    with pytest.MonkeyPatch.context() as patched:
        patched.setattr(acquisition_import, "monotonic", lambda: now[0])
        held = book.run()

    assert held.state is AcquisitionState.GRABBED
    assert "2 of 2 files are not yet read" in held.message
    _assert_untouched(book)


def test_a_one_file_unit_is_read_without_a_timeout(host: Host, transfer: Transfer) -> None:
    book = _book(host, transfer, new=ONE)
    timeouts: list[float | None] = []

    def read(path: Path, /, *, timeout: float | None = None) -> MediaFacts | None:
        timeouts.append(timeout)
        return None

    book.runtime.imports._read_source = read

    assert book.run().state is AcquisitionState.IMPORTED
    assert timeouts == [None]


# -- crashes and recovery -----------------------------------------------------


@pytest.mark.parametrize("copied", [False, True], ids=["linked", "copied"])
def test_crash_in_staging_rolls_back_and_imports_again(
    host: Host, transfer: Transfer, monkeypatch: pytest.MonkeyPatch, copied: bool
) -> None:
    book = _book(host, transfer, ONE, FORTY)
    if copied:

        def another_device(source: Any, destination: Any, **kwargs: Any) -> None:
            raise OSError(errno.EXDEV, "Invalid cross-device link")

        monkeypatch.setattr(os, "link", another_device)
    _interrupt(book, monkeypatch, "staging", 20)
    assert list(book.folder.glob("*.solarr-import"))

    with _restarted(book) as again:
        assert again.open_phase() is None
        _assert_untouched(again)
        assert again.record().state is AcquisitionState.GRABBED

        again.run()

        _assert_imported(again, transfer)


@pytest.mark.parametrize(
    ("boundary", "after"), [("publishing", 0), ("publishing", 20), ("retiring", 0), ("retiring", 9)]
)
def test_crash_reconciled_at_startup_finishes_and_announces_once(
    host: Host,
    transfer: Transfer,
    monkeypatch: pytest.MonkeyPatch,
    announced: list[ImportCompleted],
    boundary: str,
    after: int,
) -> None:
    book = _book(host, transfer, FORTY, FORTY if boundary == "publishing" else ONE)
    _interrupt(book, monkeypatch, boundary, after)
    # Recorded and announced with the retiring commit, or not at all before it.
    assert len(announced) == (boundary == "retiring")

    with _restarted(book) as again:
        _assert_imported(again, transfer)
        assert [event.record.item_keys for event in announced] == [(again.item,)]
        assert [event.is_upgrade for event in announced] == [True]


def test_retiring_reaches_done_when_a_chapter_name_is_reused(
    host: Host, transfer: Transfer
) -> None:
    book = _book(host, transfer, FORTY, FORTY)

    book.run()

    _assert_imported(book, transfer)


def test_a_retiring_entry_left_open_is_finished_by_the_monitor(
    host: Host, transfer: Transfer, monkeypatch: pytest.MonkeyPatch
) -> None:
    book = _book(host, transfer, FORTY, ONE)
    _interrupt(book, monkeypatch, "retiring")

    book.runtime.acquisition_monitor.reconcile()

    _assert_imported(book, transfer)


@pytest.mark.parametrize("lost", [DownloadState.FAILED, DownloadState.DOWNLOADING])
def test_a_transfer_the_client_lost_does_not_fail_an_unfinished_import(
    host: Host, transfer: Transfer, monkeypatch: pytest.MonkeyPatch, lost: DownloadState
) -> None:
    book = _book(host, transfer, FORTY, FORTY)
    sources = _sources(transfer)
    _interrupt(book, monkeypatch, "publishing", 20)
    transfer.state = lost

    imported = book.run()

    assert imported.state is AcquisitionState.IMPORTED
    assert book.listing() == {**sources, **UNMANAGED}


def test_an_unmounted_root_holds_the_download_and_says_why(
    host: Host, transfer: Transfer, monkeypatch: pytest.MonkeyPatch
) -> None:
    book = _book(host, transfer, FORTY, FORTY)
    _interrupt(book, monkeypatch, "publishing", 20)
    away = host.library.parent / "away"
    host.library.rename(away)
    transfer.state = DownloadState.FAILED

    held = book.run()

    assert held.state is AcquisitionState.GRABBED
    assert "an earlier import of it is unfinished: its root folder" in held.message
    assert held.import_failures and book.open_phase() == "publishing"
    away.rename(host.library)

    assert book.run().state is AcquisitionState.IMPORTED


def test_recovery_never_replaces_a_foreign_file_and_finishes_once_it_is_moved_away(
    host: Host, transfer: Transfer, monkeypatch: pytest.MonkeyPatch
) -> None:
    book = _book(host, transfer, ONE, FORTY)
    _interrupt(book, monkeypatch, "publishing", 20)
    foreign = book.folder / "40.mp3"
    foreign.write_bytes(b"someone else's")

    held = book.run()

    assert held.state is AcquisitionState.GRABBED
    assert "the import needs a person: cannot publish" in held.message
    assert foreign.read_bytes() == b"someone else's"
    assert book.open_phase() == "unresolved"
    foreign.unlink()

    assert book.run().state is AcquisitionState.IMPORTED
    _assert_imported(book, transfer)


def test_crash_while_copying_parts_leaves_no_temporary_files_after_recovery(
    host: Host, transfer: Transfer, monkeypatch: pytest.MonkeyPatch
) -> None:
    book = _book(host, transfer)

    def another_device(source: Any, destination: Any, **kwargs: Any) -> None:
        raise OSError(errno.EXDEV, "Invalid cross-device link")

    def half(source: Path, destination: Path) -> None:
        destination.write_bytes(source.read_bytes()[:3])
        raise Crash

    monkeypatch.setattr(os, "link", another_device)
    with monkeypatch.context() as patched, pytest.raises(Crash):
        patched.setattr(import_publication, "copy_regular", half)
        book.run()

    with _restarted(book) as again:
        assert again.listing() == UNMANAGED


def _journal_rows(book: Book) -> list[str]:
    with sqlite3.connect(book.host.library.parent / "library.db") as connection:
        found = connection.execute("SELECT phase FROM import_unit_journals ORDER BY id").fetchall()
    return [phase for (phase,) in found]


def test_a_foreign_file_in_the_way_copies_nothing_and_adds_no_rows(
    host: Host, transfer: Transfer, monkeypatch: pytest.MonkeyPatch
) -> None:
    book = _book(host, transfer)
    foreign = book.folder / "40.mp3"
    foreign.write_bytes(b"someone else's")
    link = os.link
    copied: list[Path] = []
    copy = import_publication.copy_regular

    def another_device(source: Any, destination: Any, **kwargs: Any) -> None:
        if str(source).startswith(str(transfer.folder)):
            raise OSError(errno.EXDEV, "Invalid cross-device link")
        link(source, destination, **kwargs)

    def counted(source: Path, destination: Path) -> None:
        copied.append(source)
        copy(source, destination)

    monkeypatch.setattr(os, "link", another_device)
    monkeypatch.setattr(import_publication, "copy_regular", counted)

    for _poll in range(3):
        book.runtime.acquisition_monitor.reconcile()

    held = book.record()
    assert held.state is AcquisitionState.GRABBED
    assert f"destination {foreign} holds a file this import does not replace" in held.message
    assert (copied, _journal_rows(book)) == ([], [])
    assert book.listing() == {"40.mp3": b"someone else's", **UNMANAGED}
    foreign.unlink()

    book.runtime.acquisition_monitor.reconcile()

    _assert_imported(book, transfer)
    assert len(copied) == 40


def test_the_transfers_own_file_already_at_its_destination_is_not_in_the_way(
    host: Host, transfer: Transfer
) -> None:
    book = _book(host, transfer)
    os.link(transfer.files[6], book.folder / "07.mp3")

    book.run()

    _assert_imported(book, transfer)


def test_a_lasting_staging_error_keeps_one_rolled_back_entry(
    host: Host, transfer: Transfer, monkeypatch: pytest.MonkeyPatch
) -> None:
    book = _book(host, transfer)

    def full(*_args: Any) -> Any:
        raise OSError(errno.ENOSPC, "No space left on device")

    with monkeypatch.context() as patched:
        patched.setattr(import_publication, "_stage", full)
        for _poll in range(3):
            assert book.run().state is AcquisitionState.GRABBED
            assert _journal_rows(book) == ["rolled_back"]

    book.run()

    _assert_imported(book, transfer)
    assert _journal_rows(book) == ["done"]


def test_replaced_files_that_cannot_be_looked_for_are_noted(
    host: Host,
    transfer: Transfer,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The title's own mount is away once published, the root around it is not."""

    book = _book(host, transfer, ("a.mp3", "b.mp3"))
    _interrupt(book, monkeypatch, "retiring")
    folder = book.folder
    away = host.library.parent / "away"
    (folder.parent / "another title").mkdir()
    folder.rename(away)

    with caplog.at_level(logging.INFO):
        book.runtime.acquisition_monitor.reconcile()

    assert book.open_phase() is None
    assert book.record().message == (
        "import complete; the replaced files could not be checked and may still be there"
    )
    assert f"{folder / 'a.mp3'}, {folder / 'b.mp3'}" in caplog.text
    away.rename(folder)
    assert {"a.mp3", "b.mp3"} <= set(book.listing())


# -- what an open entry holds -------------------------------------------------


@pytest.fixture
def unfinished(host: Host, transfer: Transfer, monkeypatch: pytest.MonkeyPatch) -> Book:
    """40 files replacing one, stopped halfway through publishing."""

    book = _book(host, transfer, ONE, FORTY)
    _interrupt(book, monkeypatch, "publishing", 20)
    return book


def _refused(answered: Any) -> None:
    assert answered.status_code == 409, answered.text
    assert "unfinished" in answered.json()["detail"]


def test_organize_refuses_a_title_with_an_unfinished_import(unfinished: Book) -> None:
    body = {"target": {"owner": "movie", "key": unfinished.library_target.key}}
    client = unfinished.host.client

    refused = client.post("/api/v1/file-organization/preview", headers=HEADERS, json=body)

    _refused(refused)
    # Of the title, whichever items the import is of.
    assert "organize it once that has finished" in refused.json()["detail"]


@pytest.mark.parametrize("action", ["apply", "retry"])
def test_organize_refuses_to_move_what_an_unfinished_import_holds(
    host: Host, transfer: Transfer, monkeypatch: pytest.MonkeyPatch, action: str
) -> None:
    book = _book(host, transfer, ONE, FORTY)
    original_layout = MovieModule.unit_layout  # type: ignore[attr-defined]

    def organize_layout(
        module: MovieModule,
        items: tuple[MediaItem, ...],
        unit: ImportUnit,
        file: FileFacts | None = None,
    ) -> ImportLayout:
        if len(unit.parts) == 1:
            folder, *below = module.import_layout(items, file).parts
            return ImportLayout(PurePosixPath(folder), (PurePosixPath(*below),))
        return original_layout(module, items, unit, file)

    monkeypatch.setattr(MovieModule, "unit_layout", organize_layout, raising=False)
    body = {"target": {"owner": "movie", "key": book.library_target.key}}
    preview = host.client.post("/api/v1/file-organization/preview", headers=HEADERS, json=body)
    assert preview.status_code in (200, 201), preview.text
    (entry,) = preview.json()["entries"]
    assert entry["status"] == "ready", entry
    _interrupt(book, monkeypatch, "publishing", 20)
    request = {"entry_ids": [entry["id"]]} if action == "apply" else None

    _refused(
        host.client.post(
            f"/api/v1/file-organization/{preview.json()['id']}/{action}",
            headers=HEADERS,
            json=request,
        )
    )
    assert (book.folder / "Book.m4b").exists()


def test_organize_blocks_an_item_of_several_files(host: Host, transfer: Transfer) -> None:
    book = _book(host, transfer)
    book.run()
    body = {"target": {"owner": "movie", "key": book.library_target.key}}

    preview = host.client.post("/api/v1/file-organization/preview", headers=HEADERS, json=body)

    (entry,) = preview.json()["entries"]
    assert entry["status"] == "blocked"
    assert entry["message"] == "organizing an item of several files is not supported yet"


def test_library_removal_refuses_to_delete_the_files_of_an_unfinished_import(
    unfinished: Book,
) -> None:
    client = unfinished.host.client
    before = unfinished.listing()
    key = unfinished.library_target.key
    flag = "true"

    _refused(client.delete(f"/api/v1/library/movie/{key}?delete_files={flag}", headers=HEADERS))
    _refused(
        client.delete(
            f"/api/v1/item-files/movie/{key}/{unfinished.item}?delete_file=false",
            headers=HEADERS,
        )
    )
    _refused(
        client.delete(
            f"/api/v1/item-files/movie/{key}/{unfinished.item}?delete_file={flag}",
            headers=HEADERS,
        )
    )
    bulk = client.post(
        "/api/v1/library/remove",
        headers=HEADERS,
        json={"targets": [unfinished.target], "delete_files": True},
    )
    assert bulk.status_code == 200, bulk.text
    assert bulk.json()["removed"] == 0
    assert "unfinished" in bulk.json()["outcomes"][0]["error"]
    assert unfinished.listing() == before and unfinished.recorded() == ["Book.m4b"]


def test_a_title_with_an_unfinished_import_is_not_moved(unfinished: Book) -> None:
    details = unfinished.runtime.details.get(unfinished.library_target)
    assert details is not None

    with pytest.raises(ImportUnfinishedError, match="move the title"):
        unfinished.runtime.details.record(replace(details, path=f"{details.path} moved"))
    # What else is said of the title is not held.
    unfinished.runtime.details.record(replace(details, monitored=False))


def test_the_missing_file_scan_leaves_a_title_with_an_unfinished_import_alone(
    unfinished: Book,
) -> None:
    (unfinished.folder / "Book.m4b").rename(unfinished.folder.parent / "elsewhere")
    refreshed = unfinished.host.client.post(
        f"/api/v1/library/{unfinished.target}/refresh", headers=HEADERS
    )

    assert refreshed.status_code == 200, refreshed.text
    assert unfinished.recorded() == ["Book.m4b"]


def test_manual_import_refuses_the_items_of_an_unfinished_import(unfinished: Book) -> None:
    host = unfinished.host
    name = host.write("Blade.Runner.1982.1080p.BluRay.mkv", b"by hand")
    files = [{"path": name, "target": unfinished.target, "item_keys": [unfinished.item]}]
    body = {"folder": str(host.incoming), "files": files}

    preview = host.client.post("/api/v1/manual-import/preview", headers=HEADERS, json=body)
    ran = host.client.post("/api/v1/manual-import", headers=HEADERS, json=body)

    assert "unfinished" in preview.json()[0]["reason"], preview.text
    [result] = ran.json()["results"]
    assert result["status"] == "failed" and "unfinished" in result["message"]


def test_another_download_for_the_same_item_waits(unfinished: Book) -> None:
    first = unfinished.record()
    other = unfinished.runtime.imports._store.add(
        replace(first, id="", handle="another"), PurePosixPath("Blade Runner (1982)/Other")
    )

    held = unfinished.runtime.imports.import_completed(other.id)

    assert held.state is AcquisitionState.GRABBED
    assert held.message == (
        "not imported yet, retrying: an earlier import of these files is unfinished "
        "(it has not finished publishing)"
    )


def test_an_unfinished_import_keeps_its_download_from_being_removed_as_unused(
    unfinished: Book, transfer: Transfer
) -> None:
    removal = unfinished.runtime.acquisition_removal
    first = unfinished.record()
    assert first.download_client is not None and first.handle is not None

    assert set(transfer.files) <= set(removal.library_paths())
    refused = removal.remove_finished_transfer(first.download_client, first.handle)
    assert "another queue entry is still downloading it" in refused
    other = removal.remove_finished_transfer(first.download_client, "another")
    assert "an unfinished import needs its file" in other


@pytest.mark.parametrize("change", ["fail", "remove"])
def test_the_store_keeps_an_unfinished_import_grabbed(unfinished: Book, change: str) -> None:
    store = unfinished.runtime.imports._store
    record = unfinished.record()

    with pytest.raises(ImportUnfinishedError):
        if change == "fail":
            store.update(replace(record, state=AcquisitionState.FAILED))
        else:
            store.remove(record.id)
    store.update(replace(record, message="still grabbed"))


# -- removing the acquisition -------------------------------------------------


def _remove(book: Book, delete_data: bool = True) -> Any:
    flag = "true" if delete_data else "false"
    return book.host.client.delete(
        f"/api/v1/acquisitions/{book.acquisition}?delete_data={flag}", headers=HEADERS
    )


@pytest.fixture
def client_removals(monkeypatch: pytest.MonkeyPatch) -> list[bool]:
    """``delete_data`` of each removal the download client was asked for."""

    asked: list[bool] = []

    def remove(
        _service: DownloadClientService, _key: str, _handle: Any, *, delete_data: bool, **_: Any
    ) -> None:
        asked.append(delete_data)

    monkeypatch.setattr(DownloadClientService, "remove_download_with_timeout", remove)
    return asked


def test_removing_the_acquisition_of_a_staging_entry_rolls_it_back(
    host: Host, transfer: Transfer, monkeypatch: pytest.MonkeyPatch, client_removals: list[bool]
) -> None:
    book = _book(host, transfer, ONE, FORTY)
    _interrupt(book, monkeypatch, "staging", 20)

    removed = _remove(book)

    assert removed.status_code == 200, removed.text
    assert client_removals == [True]
    _assert_untouched(book)


def test_removing_the_acquisition_of_a_publishing_entry_finishes_it_first(
    unfinished: Book, transfer: Transfer, client_removals: list[bool]
) -> None:
    removed = _remove(unfinished, delete_data=False)

    assert removed.status_code == 200, removed.text
    assert removed.json()["acquisition"]["state"] == "imported"
    assert unfinished.recorded() == list(FORTY)


@pytest.mark.parametrize("boundary", ["publishing", "retiring"])
def test_removing_an_acquisition_that_cannot_be_finished_is_refused(
    host: Host,
    transfer: Transfer,
    monkeypatch: pytest.MonkeyPatch,
    client_removals: list[bool],
    boundary: str,
) -> None:
    book = _book(host, transfer, FORTY, ONE)
    _interrupt(book, monkeypatch, boundary)
    away = host.library.parent / "away"
    host.library.rename(away)

    _refused(_remove(book))
    compat = host.client.delete(
        f"/radarr/api/v3/queue/{book.acquisition}?removeFromClient=true", headers=HEADERS
    )
    blocked = host.client.post(
        "/api/v1/blocklist",
        headers=HEADERS,
        json={"acquisitions": [book.acquisition], "remove": True},
    )

    assert client_removals == []
    assert book.open_phase() == boundary
    assert blocked.status_code in (200, 201), blocked.text
    assert book.runtime.blocklist.list(book.library_target) == ()
    if boundary == "publishing":
        assert 400 <= compat.status_code < 500, compat.text
    else:
        # Imported, so no longer in upstream's queue.
        assert compat.status_code == 404, compat.text


def test_removing_the_acquisition_of_an_unresolved_entry_drops_it_and_leaves_every_file(
    unfinished: Book, transfer: Transfer, client_removals: list[bool]
) -> None:
    (unfinished.folder / "40.mp3").write_bytes(b"someone else's")
    unfinished.run()
    before = unfinished.listing()
    sources = _sources(transfer)

    removed = _remove(unfinished)

    assert removed.status_code == 200, removed.text
    assert removed.json()["deleted_data"] is False
    assert removed.json()["detached"] == _DATA_KEPT
    assert removed.json()["left_behind"] == (
        f"this title may now hold files of two releases, and {_TEMPORARY}"
    )
    assert client_removals == []
    assert unfinished.listing() == before and _sources(transfer) == sources
    assert unfinished.runtime.imports._store.list(unfinished.library_target) == ()
    assert unfinished.runtime.imports.units.open_entries() == ()


# -- the rest -----------------------------------------------------------------


def test_the_title_folder_depth_of_a_grab_is_kept(
    host: Host, transfer: Transfer, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        MovieModule,
        "unit_layout",
        lambda _module, _items, _unit, _file=None: ImportLayout(PurePosixPath("Author/Book"), ()),
    )

    book = _book(host, transfer)

    assert book.record().folder_depth == 2


def test_a_retried_status_poll_is_not_needed_to_finish(
    unfinished: Book, monkeypatch: pytest.MonkeyPatch
) -> None:
    def outage(_service: DownloadClientService, *_args: Any, **_kwargs: Any) -> DownloadStatus:
        raise TimeoutError("client is away")

    monkeypatch.setattr(DownloadClientService, "download_status_with_timeout", outage)

    assert unfinished.run().state is AcquisitionState.IMPORTED


@pytest.mark.parametrize("at", ["update", "advance"], ids=["acquisition", "phase"])
def test_records_state_and_phase_are_committed_together(
    host: Host, transfer: Transfer, monkeypatch: pytest.MonkeyPatch, at: str
) -> None:
    book = _book(host, transfer, ONE, FORTY)
    owner: type = ImportJournalStore if at == "advance" else type(book.runtime.imports._store)
    real = getattr(owner, at)

    def stop(store: Any, *args: Any, **kwargs: Any) -> Any:
        closing = (
            "retiring" in args if at == "advance" else args[0].state is AcquisitionState.IMPORTED
        )
        if closing:
            raise Crash
        return real(store, *args, **kwargs)

    with monkeypatch.context() as patched, pytest.raises(Crash):
        patched.setattr(owner, at, stop)
        book.run()

    assert book.recorded() == ["Book.m4b"]
    assert book.record().state is AcquisitionState.GRABBED
    assert book.open_phase() == "publishing"

    assert book.run().state is AcquisitionState.IMPORTED
    _assert_imported(book, transfer)


def test_a_pack_with_a_title_in_parts_is_held(
    host: Host, transfer: Transfer, monkeypatch: pytest.MonkeyPatch
) -> None:
    def two_units(
        _module: MovieModule, files: Sequence[str], *, requested_items: int
    ) -> tuple[ImportUnit, ...]:
        first, *rest = (Path(name) for name in sorted(files))
        return (
            ImportUnit((UnitPart(first, "primary"),)),
            ImportUnit(tuple(UnitPart(source, "primary", i) for i, source in enumerate(rest))),
        )

    book = _book(host, transfer)
    monkeypatch.setattr(MovieModule, "classify_transfer", two_units)

    held = book.run()

    assert held.state is AcquisitionState.GRABBED
    assert "files in parts cannot be imported" in held.message
    _assert_untouched(book)


def test_a_pack_without_its_module_imports_the_largest_file(
    host: Host, transfer: Transfer, monkeypatch: pytest.MonkeyPatch
) -> None:
    book = _book(host, transfer, new=("small.mkv", "large.mkv"))
    Path(transfer.files[1]).write_bytes(b"the largest of the two files")
    monkeypatch.setattr(book.runtime.imports, "_module_for", lambda _owner: None)

    imported = book.run()

    assert imported.state is AcquisitionState.IMPORTED, imported.message
    (placed,) = [name for name in book.listing() if name.endswith(".mkv")]
    assert book.listing()[placed] == b"the largest of the two files"


def test_a_download_the_recorded_files_would_refuse_waits_for_an_unfinished_import(
    unfinished: Book,
) -> None:
    """What it is compared against is not recorded yet."""

    present = unfinished.runtime.item_files.get(unfinished.library_target, unfinished.item)
    assert present is not None
    unfinished.runtime.item_files.record(replace(present, quality="bluray-2160p-remux"))
    other = unfinished.runtime.imports._store.add(
        replace(unfinished.record(), id="", handle="another"),
        PurePosixPath("Blade Runner (1982)/Other"),
    )

    assert unfinished.runtime.imports.import_completed(other.id).state is AcquisitionState.GRABBED


def test_no_single_file_import_lands_on_a_name_an_unfinished_import_holds(
    unfinished: Book, tmp_path: Path
) -> None:
    imports = unfinished.runtime.imports
    target = unfinished.library_target
    source = tmp_path / "other.mp3"
    source.write_bytes(b"another item's")
    # Not yet published, so nothing is there to be found.
    held = unfinished.folder / "40.mp3"
    assert not held.exists()

    with pytest.raises(ImportUnfinishedError):
        imports._place_at(target, held, source, ("another item",))
    with pytest.raises(ImportUnfinishedError):
        imports.import_destination(
            target,
            PurePosixPath("Blade Runner (1982)/40"),
            ".mp3",
            item_keys=("another item",),
        )
    assert not held.exists()


@pytest.mark.parametrize(("work", "said"), [("organize", "organized"), ("removal", "removed")])
def test_an_import_waits_while_the_titles_files_are_being_worked_on(
    host: Host, transfer: Transfer, monkeypatch: pytest.MonkeyPatch, work: str, said: str
) -> None:
    book = _book(host, transfer, ONE, FORTY)
    target = book.library_target
    if work == "organize":
        operation = type("Active", (), {"target": target})()
        monkeypatch.setattr(FileOrganizationStore, "active", lambda _store: (operation,))
    else:
        monkeypatch.setattr(TargetRemovalService, "removing", lambda _removal: (target,))

    held = book.run()

    assert held.state is AcquisitionState.GRABBED
    assert f"files are being {said}" in held.message
    _assert_untouched(book)
    assert book.open_phase() is None


def test_a_transfer_still_being_retired_is_kept(
    host: Host, transfer: Transfer, monkeypatch: pytest.MonkeyPatch
) -> None:
    book = _book(host, transfer, FORTY, ONE)
    _interrupt(book, monkeypatch, "retiring")
    record = book.record()
    assert record.state is AcquisitionState.IMPORTED
    assert record.download_client is not None and record.handle is not None

    refused = book.runtime.acquisition_removal.remove_finished_transfer(
        record.download_client, record.handle
    )

    assert refused == (
        "left in the download client: an import of it is unfinished "
        "(the files it replaces are not yet removed)"
    )


@pytest.mark.parametrize("old", ["cd1.mkv", "film.mkv"], ids=["same name", "another name"])
def test_subtitles_of_a_video_that_parts_replace_are_removed(
    host: Host, transfer: Transfer, old: str
) -> None:
    book = _book(host, transfer, (old,), ("cd1.mkv", "cd2.mkv"))
    subtitle = book.folder / f"{Path(old).stem}.en.srt"
    subtitle.write_bytes(b"of the old release")

    imported = book.run()

    assert imported.state is AcquisitionState.IMPORTED, imported.message
    assert book.recorded() == ["cd1.mkv", "cd2.mkv"]
    assert not subtitle.exists()


# -- leaving a title whose import cannot finish --------------------------------

PHASES = ("staging", "publishing", "retiring", "unresolved")


def _stuck(
    host: Host, transfer: Transfer, monkeypatch: pytest.MonkeyPatch, phase: str
) -> tuple[Book, Path]:
    """An entry left in ``phase`` and then the root folder gone, and where it went."""

    book = _book(host, transfer, ONE, FORTY)
    if phase == "unresolved":
        _interrupt(book, monkeypatch, "publishing", 20)
        (book.folder / "40.mp3").write_bytes(b"someone else's")
        book.run()
    else:
        _interrupt(book, monkeypatch, phase, 0 if phase == "retiring" else 20)
    assert book.open_phase() == phase
    away = host.library.parent / "away"
    host.library.rename(away)
    return book, away


def _tree(root: Path) -> dict[str, bytes]:
    return {
        str(path.relative_to(root)): path.read_bytes()
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }


@pytest.mark.parametrize("phase", PHASES)
def test_a_title_is_removed_without_its_files_whatever_its_import_left(
    host: Host,
    transfer: Transfer,
    monkeypatch: pytest.MonkeyPatch,
    client_removals: list[bool],
    caplog: pytest.LogCaptureFixture,
    phase: str,
) -> None:
    book, away = _stuck(host, transfer, monkeypatch, phase)
    before = _tree(away)
    key = book.library_target.key

    refused = host.client.delete(f"/api/v1/library/movie/{key}?delete_files=true", headers=HEADERS)
    _refused(refused)
    if phase != "unresolved":
        assert "does not exist" in refused.json()["detail"]
        assert "remove the title without its files" in refused.json()["detail"]
    with caplog.at_level("INFO"):
        removed = host.client.delete(f"/api/v1/library/movie/{key}", headers=HEADERS)

    assert removed.status_code == 200, removed.text
    assert removed.json()["removed"] is True
    assert book.runtime.details.get(book.library_target) is None
    assert book.runtime.imports.units.open_entry(book.acquisition) is None
    assert _tree(away) == before
    assert str(book.folder_at_start / "01.mp3") in caplog.text
    after = _remove(book)
    assert after.status_code == 200, after.text


def test_a_title_is_not_removed_while_its_import_is_running(unfinished: Book) -> None:
    lifecycle = unfinished.runtime.imports._transfer_lifecycle
    record = unfinished.record()
    running, done = Event(), Event()

    def publish() -> None:
        with lifecycle.for_record(record):
            running.set()
            done.wait(30)

    thread = Thread(target=publish)
    thread.start()
    try:
        assert running.wait(30)
        refused = unfinished.host.client.delete(
            f"/api/v1/library/{unfinished.target}", headers=HEADERS
        )
    finally:
        done.set()
        thread.join()

    assert refused.status_code == 409, refused.text
    assert "running" in refused.json()["detail"]
    assert unfinished.runtime.details.get(unfinished.library_target) is not None
    assert unfinished.open_phase() == "publishing"


@pytest.mark.parametrize(
    ("published", "delete_data", "detached", "left"),
    [
        (20, False, "", f"this title may now hold files of two releases, and {_TEMPORARY}"),
        (0, False, "", _TEMPORARY),
        (0, True, _DATA_KEPT, _TEMPORARY),
    ],
)
def test_dropping_an_unresolved_entry_says_what_it_leaves(
    host: Host,
    transfer: Transfer,
    monkeypatch: pytest.MonkeyPatch,
    client_removals: list[bool],
    caplog: pytest.LogCaptureFixture,
    published: int,
    delete_data: bool,
    detached: str,
    left: str,
) -> None:
    book = _book(host, transfer, ONE, FORTY)
    _interrupt(book, monkeypatch, "publishing", published)
    (book.folder / "40.mp3").write_bytes(b"someone else's")
    book.run()
    assert book.open_phase() == "unresolved"

    with caplog.at_level("INFO"):
        removed = _remove(book, delete_data=delete_data)

    assert removed.status_code == 200, removed.text
    assert removed.json()["detached"] == detached
    assert removed.json()["left_behind"] == left
    # Told to forget the transfer, unless that would take the data.
    assert client_removals == ([] if delete_data else [False])
    # The records stay: they still own every path.
    assert book.recorded() == ["Book.m4b"]
    assert ".solarr-import" in caplog.text
    assert ("published: none" in caplog.text) is not bool(published)


# -- what a refusal says ------------------------------------------------------


def test_every_refusal_says_why_and_the_way_out_of_an_unresolved_import(
    host: Host, transfer: Transfer, monkeypatch: pytest.MonkeyPatch
) -> None:
    book = _book(host, transfer, ONE, FORTY)
    _interrupt(book, monkeypatch, "publishing", 20)
    (book.folder / "40.mp3").write_bytes(b"someone else's")
    book.run()
    key = book.library_target.key
    body = {"target": {"owner": "movie", "key": key}}
    name = host.write("Blade.Runner.1982.1080p.BluRay.mkv", b"by hand")
    files = [{"path": name, "target": book.target, "item_keys": [book.item]}]
    manual = host.client.post(
        "/api/v1/manual-import/preview",
        headers=HEADERS,
        json={"folder": str(host.incoming), "files": files},
    )
    details = book.runtime.details.get(book.library_target)
    assert details is not None
    with pytest.raises(ImportUnfinishedError) as moved:
        book.runtime.details.record(replace(details, path=f"{details.path} moved"))
    of_the_title = [
        host.client.post("/api/v1/file-organization/preview", headers=HEADERS, json=body).json()[
            "detail"
        ],
        host.client.delete(
            f"/api/v1/library/movie/{key}?delete_files=true", headers=HEADERS
        ).json()["detail"],
        str(moved.value),
    ]
    said = [*of_the_title, manual.json()[0]["reason"], book.record().import_failures[0].reason]

    for message in of_the_title:
        assert message.startswith(
            "an import of this title is unfinished and the import needs a person: "
        ), message
        assert message.endswith("; to give up on the import, remove its queue entry"), message
    for message in said:
        assert "cannot publish" in message, message
        assert "remove its queue entry" in message, message
        # Removing the queue entry is the way here, not removing the title.
        assert "without its files" not in message, message


def test_a_download_kept_for_an_unfinished_import_says_why(
    host: Host, transfer: Transfer, monkeypatch: pytest.MonkeyPatch
) -> None:
    book = _book(host, transfer, FORTY, ONE)
    _interrupt(book, monkeypatch, "retiring")
    record = book.record()
    assert record.download_client is not None and record.handle is not None
    host.library.rename(host.library.parent / "away")

    refused = book.runtime.acquisition_removal.remove_finished_transfer(
        record.download_client, record.handle
    )

    assert "is unfinished (its root folder" in refused, refused


def test_a_refused_blocklisting_removal_is_not_answered_as_an_unknown_id(
    host: Host,
    transfer: Transfer,
    monkeypatch: pytest.MonkeyPatch,
    client_removals: list[bool],
) -> None:
    book = _book(host, transfer, ONE, FORTY)
    _interrupt(book, monkeypatch, "publishing", 20)
    host.library.rename(host.library.parent / "away")

    answered = host.client.delete(
        f"/radarr/api/v3/queue/{book.acquisition}?removeFromClient=true&blocklist=true",
        headers=HEADERS,
    )

    # Upstream's validation failure, not its 404.
    assert answered.status_code == 400, (answered.status_code, answered.text)
    assert "unfinished" in answered.text
    assert book.runtime.blocklist.list(book.library_target) == ()
    assert client_removals == []


def test_a_blocklisting_removal_of_a_film_through_sonarr_is_of_an_unknown_id(
    host: Host,
    transfer: Transfer,
    monkeypatch: pytest.MonkeyPatch,
    client_removals: list[bool],
) -> None:
    book = _book(host, transfer, ONE, FORTY)
    _interrupt(book, monkeypatch, "publishing", 20)

    answered = host.client.delete(
        f"/sonarr/api/v3/queue/{book.acquisition}?removeFromClient=true&blocklist=true",
        headers=HEADERS,
    )

    assert answered.status_code == 404, (answered.status_code, answered.text)
    assert book.runtime.blocklist.list(book.library_target) == ()
    assert client_removals == []
    assert book.record().state is AcquisitionState.GRABBED
    assert book.open_phase() == "publishing"


# -- after the commit, and around it -------------------------------------------


@pytest.mark.parametrize("fails", ["_add_subtitles", "_after"])
def test_a_failure_after_the_commit_leaves_the_import_imported(
    host: Host,
    transfer: Transfer,
    monkeypatch: pytest.MonkeyPatch,
    announced: list[ImportCompleted],
    fails: str,
) -> None:
    book = _book(host, transfer, ("cd1.mkv",), ("cd1.mkv", "cd2.mkv"))
    owner: Any = book.runtime.imports if fails == "_add_subtitles" else book.runtime.imports.units

    def broken(*_args: Any) -> None:
        raise OSError(errno.EIO, "injected")

    monkeypatch.setattr(owner, fails, broken)

    imported = book.run()

    assert (imported.state, imported.message) == (AcquisitionState.IMPORTED, "import complete")
    assert imported.import_failures == ()
    assert len(announced) == 1


@pytest.mark.parametrize("error", [ValueError, KeyError, RuntimeError])
def test_a_classifier_that_cannot_say_the_folder_depth_does_not_fail_the_grab(
    host: Host, transfer: Transfer, monkeypatch: pytest.MonkeyPatch, error: type[Exception]
) -> None:
    def broken(*_args: Any, **_kwargs: Any) -> ImportLayout:
        raise error("needs a part")

    monkeypatch.setattr(MovieModule, "unit_layout", broken)

    book = _book(host, transfer)

    assert book.record().state is AcquisitionState.GRABBED
    assert book.record().folder_depth == 1


def test_reconciling_duplicates_leaves_an_unfinished_import_alone(unfinished: Book) -> None:
    store = unfinished.runtime.imports._store
    record = unfinished.record()
    # Alike in everything a reconciliation compares.
    _record, layout = store.get(record.id)
    copy = store.add(replace(record, id=""), layout)
    assert record.download_client is not None and record.handle is not None

    def reconciled() -> tuple[list[Any], list[Any]]:
        report: Any = store.reconcile_duplicates()
        return report["groups"], report["conflicts"]

    # The entry names the older one, so with it moved to the newer the newer is
    # the one a reconciliation would supersede.
    with sqlite3.connect(unfinished.host.library.parent / "library.db") as database:
        database.execute("UPDATE import_unit_journals SET acquisition_id = ?", (copy.id,))
    groups, conflicts = reconciled()

    assert groups == [] and [entry["duplicates"] for entry in conflicts] == [[copy.id]]


def test_an_unfinished_import_is_left_out_of_stalled_download_handling(
    unfinished: Book, monkeypatch: pytest.MonkeyPatch, client_removals: list[bool]
) -> None:
    (unfinished.folder / "40.mp3").write_bytes(b"someone else's")
    unfinished.run()
    record = unfinished.record()
    assert record.download_client is not None and record.handle is not None
    stalls = unfinished.runtime.acquisition_monitor._stalls
    assert stalls is not None
    entry = StallEntry(
        0.0,
        record.download_client,
        record.handle,
        DownloadState.DOWNLOADING,
        True,
        1,
        0.5,
        True,
        False,
    )
    monkeypatch.setattr(stalls._settings, "current", lambda: StalledDownloadConfiguration(True, 15))
    monkeypatch.setattr(stalls.clock, "entry", lambda _id: entry)
    monkeypatch.setattr(stalls.clock, "stalled_for", lambda _id: 1e6)

    stalls.settle({record.id: "Blade Runner"})

    assert unfinished.open_phase() == "unresolved"
    assert unfinished.record().state is AcquisitionState.GRABBED
    assert unfinished.runtime.blocklist.list(unfinished.library_target) == ()
    assert client_removals == []


def test_dropping_a_first_imports_entry_does_not_speak_of_two_releases(
    host: Host,
    transfer: Transfer,
    monkeypatch: pytest.MonkeyPatch,
    client_removals: list[bool],
) -> None:
    book = _book(host, transfer)
    _interrupt(book, monkeypatch, "publishing", 20)
    (book.folder / "40.mp3").write_bytes(b"someone else's")
    book.run()

    removed = _remove(book, delete_data=False)

    assert (removed.json()["detached"], removed.json()["left_behind"]) == ("", _TEMPORARY)


@pytest.mark.parametrize("delete_data", [False, True])
def test_blocking_an_unresolved_entry_searches_only_when_the_client_let_go(
    unfinished: Book, client_removals: list[bool], delete_data: bool
) -> None:
    (unfinished.folder / "40.mp3").write_bytes(b"someone else's")
    unfinished.run()

    blocked = unfinished.host.client.post(
        "/api/v1/blocklist",
        headers=HEADERS,
        json={
            "acquisitions": [unfinished.acquisition],
            "remove": True,
            "delete_data": delete_data,
            "search": True,
        },
    )

    assert blocked.status_code in (200, 201), blocked.text
    (outcome,) = blocked.json()["outcomes"]
    assert "two releases" in outcome["left_behind"]
    if delete_data:
        # The client was not told, so the transfer is still there.
        assert outcome["detached"] == _DATA_KEPT
        assert outcome["search_operation"] is None and outcome["search_error"]
    else:
        assert (outcome["detached"], outcome["search_error"]) == ("", None)
        assert outcome["search_operation"] is not None


def test_a_failing_retirement_says_why_in_the_refusals(
    host: Host, transfer: Transfer, monkeypatch: pytest.MonkeyPatch
) -> None:
    book = _book(host, transfer, FORTY, ONE)
    looked_up = ItemFileStore.targets_at

    def broken(store: ItemFileStore, path: str) -> Any:
        if path.endswith("01.mp3"):
            raise OSError(errno.EIO, "injected")
        return looked_up(store, path)

    with monkeypatch.context() as patched:
        patched.setattr(ItemFileStore, "targets_at", broken)
        imported = book.run()

        assert imported.state is AcquisitionState.IMPORTED
        entry = book.runtime.imports.units.open_entry(book.acquisition)
        assert entry is not None
        assert (entry.phase, entry.message) == ("retiring", "[Errno 5] injected")
        refused = host.client.post(
            "/api/v1/file-organization/preview",
            headers=HEADERS,
            json={"target": {"owner": "movie", "key": book.library_target.key}},
        )
        assert "[Errno 5] injected" in refused.json()["detail"]

    book.runtime.acquisition_monitor.reconcile()
    _assert_imported(book, transfer)


def test_the_offline_refusal_names_the_running_app(unfinished: Book) -> None:
    removals: Any = unfinished.runtime.removals
    offline = TargetRemovalService(
        removals._profiles,
        removals._item_files,
        removals._details,
        removals._root_folders,
        removals._writes,
        importing=removals._importing,
    )

    with pytest.raises(ImportUnfinishedError, match="cleared through the running app$"):
        offline.remove(unfinished.library_target, lambda _target: None)

    (unfinished.folder / "40.mp3").write_bytes(b"someone else's")
    unfinished.run()
    with pytest.raises(ImportUnfinishedError, match="remove its queue entry in the running app$"):
        offline.remove(unfinished.library_target, lambda _target: None)


@pytest.mark.parametrize("action", ["remove", "update"])
def test_the_offline_cli_says_why_an_unfinished_import_refuses_it(
    unfinished: Book, tmp_path: Path, capsys: pytest.CaptureFixture[str], action: str
) -> None:
    target = unfinished.library_target
    record = unfinished.runtime.library.movie_record(target)
    database = unfinished.host.library.parent / "library.db"
    unfinished.host.client.__exit__(None, None, None)
    given = (
        []
        if action == "remove"
        else ["--title", "Another title", "--year", "1982", "--path", str(tmp_path / "moved")]
    )
    capsys.readouterr()

    status = cli.main(["--database", str(database), "movie", action, target.key, *given])

    assert status == 1
    assert capsys.readouterr().err.startswith("error: an import of this title is unfinished")
    # Refused as a whole: nothing of the update was saved.
    store = LibraryStore(engine=create_library_engine(database))
    try:
        assert store.movie_record(target) == record
    finally:
        store.close()


def test_the_cli_names_what_a_removal_left_behind_without_failing() -> None:
    removed = {"acquisition": "1", "detached": "", "left_behind": _TEMPORARY}
    outcomes = {"outcomes": [removed]}

    assert _detached(removed) is None
    assert _failed_outcomes(outcomes) is None
    assert _TEMPORARY in as_text(removed)
    assert _TEMPORARY in as_text(outcomes)


def test_pack_pre_stage_does_not_recopy_held_or_already_placed_files_across_three_polls(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from solarr.storage.import_journal import JournalPart

    from .test_pack_import import _KEYS, SHOW, _complete, _grab, _pipeline

    pipeline, _events = _pipeline(tmp_path)
    record = _grab(pipeline, _KEYS[:2])
    _complete(
        pipeline,
        monkeypatch,
        {
            "Pack.Show.S01E01.1080p.BluRay.x264-GRP.mkv": 4096,
            "Pack.Show.S01E02.1080p.BluRay.x264-GRP.mkv": 4096,
        },
    )
    engine = create_library_engine(tmp_path / "library.db")
    try:
        journal = ImportJournalStore(engine)
        # Hold E02's destination path under an unrelated target/item so the pack
        # passes the whole-acquisition refuse_held check and enters _import_each.
        module = pipeline.imports._module_for(SHOW.owner)
        assert module is not None
        expanded = {item.key: item for item in module.expand(SHOW)}
        e02_items = (expanded["s01e02"],)
        e02_facts = pipeline.imports.file_facts(SHOW, record.quality, record.release, 4096)
        e02_layout = module.import_layout(e02_items, e02_facts)
        e02_dest = pipeline.imports.import_destination(
            SHOW, e02_layout, ".mkv", item_keys=("s01e02",)
        )
        holding = journal.create(
            LibraryTarget("tv", "other-show"),
            ("s01e01",),
            "other-acq",
            str(pipeline.library_root),
            (
                JournalPart(
                    str(tmp_path / "other.mkv"),
                    str(e02_dest.with_name("other.solarr-import")),
                    str(e02_dest),
                    "primary",
                    0,
                ),
            ),
            (),
        )

        copied: list[str] = []
        original_copy = acquisition_import._copy_regular

        def cross_device(src: Path, dst: Path, *, follow_symlinks: bool = True) -> None:
            del src, dst, follow_symlinks
            raise OSError(errno.EXDEV, "Invalid cross-device link")

        def counting_copy(src: Path, staged: Path) -> None:
            copied.append(src.name)
            original_copy(src, staged)

        monkeypatch.setattr(acquisition_import.os, "link", cross_device)
        monkeypatch.setattr(acquisition_import, "_copy_regular", counting_copy)

        for _ in range(3):
            outcome = pipeline.imports.import_completed(record.id)
            assert outcome.state is AcquisitionState.GRABBED

        # E01 copied exactly once on poll 1 and never re-copied on polls 2 or 3;
        # held E02 was never copied across any of the three polls.
        assert copied == ["Pack.Show.S01E01.1080p.BluRay.x264-GRP.mkv"]

        # Positive control: once the holding entry is cleared, poll 4 copies E02 and finishes.
        journal.advance(holding.id, "rolled_back")
        finished = pipeline.imports.import_completed(record.id)
        assert finished.state is AcquisitionState.IMPORTED
        assert copied == [
            "Pack.Show.S01E01.1080p.BluRay.x264-GRP.mkv",
            "Pack.Show.S01E02.1080p.BluRay.x264-GRP.mkv",
        ]
    finally:
        engine.dispose()


def test_an_unfinished_manual_import_holds_the_title_until_a_restart_finishes_it(
    host: Host, transfer: Transfer, monkeypatch: pytest.MonkeyPatch
) -> None:
    book = _book(host, transfer)
    plan = UnitPlan(
        book.library_target,
        (book.item,),
        book.folder.parent,
        tuple(
            PlannedPart(Path(source), book.folder / Path(source).name, "primary", position)
            for position, source in enumerate(transfer.files)
        ),
    )
    inventory = ManualInventory("hdtv-720p", Revision(), "Book")
    real = import_publication._publish

    def refuse(root: Path, staged: Path, destination: Path, **kwargs: Any) -> bool:
        if destination.name == "17.mp3":
            raise PermissionError("Permission denied")
        return real(root, staged, destination, **kwargs)

    with monkeypatch.context() as patched:
        patched.setattr(import_publication, "_publish", refuse)
        published = book.runtime.imports.units.publish_manual(plan, inventory, lambda _entry: None)
    assert published.entry.phase == "publishing"

    key = book.target.split("/")[1]
    organize = host.client.post(
        "/api/v1/file-organization/preview",
        headers=HEADERS,
        json={"target": {"owner": "movie", "key": book.target.split("/")[1]}},
    )
    removal = host.client.delete(f"/api/v1/library/movie/{key}?delete_files=true", headers=HEADERS)
    for refused in (organize, removal):
        _refused(refused)
        assert "repeat the manual import" in refused.json()["detail"]
        assert "queue" not in refused.json()["detail"]
    held = book.run()
    assert held.state is AcquisitionState.GRABBED
    assert "repeat the manual import" in held.message

    with _restarted(book) as again:
        assert again.runtime.imports.units.open_entries() == ()
        assert again.recorded() == list(FORTY)
        assert again.listing() == {**_sources(transfer), **UNMANAGED}


def test_a_title_is_removed_without_its_files_while_a_manual_import_is_unfinished(
    host: Host, transfer: Transfer, monkeypatch: pytest.MonkeyPatch
) -> None:
    book = _book(host, transfer)
    plan = UnitPlan(
        book.library_target,
        (book.item,),
        book.folder.parent,
        tuple(
            PlannedPart(Path(source), book.folder / Path(source).name, "primary", position)
            for position, source in enumerate(transfer.files)
        ),
    )
    with _crash(monkeypatch, "publishing", 16), pytest.raises(Crash):
        book.runtime.imports.units.publish_manual(
            plan, ManualInventory("hdtv-720p", Revision(), "Book"), lambda _entry: None
        )
    before = book.listing()
    folder = book.folder
    key = book.target.split("/")[1]

    removed = host.client.delete(f"/api/v1/library/movie/{key}", headers=HEADERS)

    assert removed.status_code == 200, removed.text
    assert book.runtime.imports.units.open_entries() == ()
    assert {path.name: path.read_bytes() for path in folder.iterdir()} == before
