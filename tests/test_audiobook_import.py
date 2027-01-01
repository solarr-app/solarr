"""An audiobook download replaces files only once its own were proven (ADR-0091).

One real host: real files, database, journal and download client. Automatic
grabs take supplied releases, and a stub stands in for ffprobe.
"""

from __future__ import annotations

import logging
import os
import shutil
import sys
from collections.abc import Generator, Mapping, Sequence
from contextlib import contextmanager, suppress
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from solarr.api.app import create_app
from solarr.api.kernel import Runtime
from solarr.builtins._sabnzbd import _contents
from solarr.files import publication as import_publication
from solarr.files.records import ItemFile, ItemFilePart, header_of
from solarr.imports import placement as acquisition_import
from solarr.imports.unit import UnitImports, UnitPlan
from solarr.library.media_analysis import MediaAnalysisService
from solarr.media import LibraryTarget, MediaItem
from solarr.media.audiobook import AudiobookModule
from solarr.media.info import FFPROBE_ENVIRONMENT, AudioTrack, MediaFacts, UnreadableVideo
from solarr.plugins.download_clients import DownloadClientService
from solarr.plugins.registry import HostPlugins, discover_indexers
from solarr.quality.definitions import QualityGroup, QualityProfile
from solarr.queue import AcquisitionRecord, AcquisitionState
from solarr.storage.folders import RootFolder
from solarr.storage.schema import AcquisitionItemRow
from solarr.transaction import store_session
from solarr_plugin_api import (
    DownloadState,
    MetadataCredit,
    MetadataIdentifier,
    MetadataKind,
    MetadataResult,
    Release,
)

from .conftest import enable_audiobooks, entry_point, pipeline_plugins
from .fake_pipeline_plugins import PipelineDownloadClient
from .test_multi_file_import import Crash

HEADERS = {"X-Api-Key": "api-secret"}
NOW = datetime(2026, 6, 1, tzinfo=UTC)
#: Forty chapters of half an hour: the recording runs twenty hours.
RUNTIME = 1200
CHAPTERS = tuple(f"{number:02}.mp3" for number in range(1, 41))
CHAPTER_SECONDS = 1800.0
ASIN = "B002V1OF70"
OTHER_ASIN = "B00OTHER00"
FLAC_A = "Dune by Frank Herbert [FLAC]"
FLAC_B = "Frank Herbert - Dune [FLAC]"
MP3 = "Dune by Frank Herbert [MP3]"
UNMANAGED = {"cover.jpg": b"cover"}
UNPROVEN = "could not be read; check that ffprobe works"
UNMEASURED = "nothing is replaced: the length of the files you have is not known"
OTHER_LENGTH = "nothing is replaced: it runs {}, the files you have {}"


def _facts(
    seconds: float = CHAPTER_SECONDS,
    bitrate: int = 128_000,
    tags: Mapping[str, str] | None = None,
    codec: str = "mp3",
) -> MediaFacts:
    return MediaFacts(
        codec,
        seconds,
        None,
        (AudioTrack(codec, bitrate=bitrate),),
        tags=tuple((tags or {}).items()),
    )


@dataclass
class Probe:
    """What the stub ffprobe says, by file name; a missing name is unread."""

    facts: dict[str, MediaFacts | UnreadableVideo] = field(
        default_factory=dict[str, "MediaFacts | UnreadableVideo"]
    )
    asked: list[str] = field(default_factory=list[str])
    #: The stored readings of library files, by path.
    stored: dict[str, MediaFacts] = field(default_factory=dict[str, MediaFacts])

    def read(self, path: Path) -> MediaFacts | None:
        self.asked.append(path.name)
        found = self.facts.get(path.name)
        if isinstance(found, UnreadableVideo):
            raise found
        return found


@dataclass
class Transfer:
    """What the download client holds of the one transfer."""

    folder: Path
    probe: Probe
    files: tuple[str, ...] = ()

    def hold(self, names: Sequence[str], facts: MediaFacts | None = None) -> None:
        if self.folder.exists():
            shutil.rmtree(self.folder)
        self.folder.mkdir(parents=True)
        self.probe.facts.clear()
        for name in names:
            path = self.folder / name
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(f"new {name} and longer".encode())
            if facts is not None:
                self.probe.facts[path.name] = facts
        self.files = tuple(str(self.folder / name) for name in names)

    def contents(self) -> dict[str, bytes]:
        return {Path(name).name: Path(name).read_bytes() for name in self.files}


@pytest.fixture
def probe(monkeypatch: pytest.MonkeyPatch) -> Probe:
    probe = Probe()

    def read_source(
        _service: MediaAnalysisService, path: Path, *, timeout: float | None = None
    ) -> MediaFacts | None:
        del timeout
        return probe.read(path)

    def stored_facts(_service: MediaAnalysisService, path: str) -> MediaFacts | None:
        return probe.stored.get(path)

    monkeypatch.setattr(MediaAnalysisService, "read_source", read_source)
    monkeypatch.setattr(MediaAnalysisService, "stored_facts", stored_facts)
    return probe


@pytest.fixture
def transfer(tmp_path: Path, probe: Probe, monkeypatch: pytest.MonkeyPatch) -> Transfer:
    transfer = Transfer(tmp_path / "downloads" / "Dune", probe)
    status = DownloadClientService.download_status_with_timeout

    def listed(service: DownloadClientService, key: str, handle: Any, **kwargs: Any) -> Any:
        found = status(service, key, handle, **kwargs)
        return replace(found, state=DownloadState.COMPLETED, files=transfer.files)

    monkeypatch.setattr(DownloadClientService, "download_status_with_timeout", listed)
    return transfer


@pytest.fixture
def dispatched(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Every release handed to the download client."""

    found: list[str] = []
    add = PipelineDownloadClient.add

    def capture(client: PipelineDownloadClient, request: Any) -> Any:
        found.append(request.release.title)
        return add(client, request)

    monkeypatch.setattr(PipelineDownloadClient, "add", capture)
    return found


def _metadata(asin: str, title: str, author: str, runtime: int | None = RUNTIME) -> MetadataResult:
    return MetadataResult(
        kind=MetadataKind.AUDIOBOOK,
        title=title,
        year=1965,
        identifiers=(MetadataIdentifier("audible", f"com:{asin}"),),
        credits=(MetadataCredit("author", author), MetadataCredit("narrator", "Scott Brick")),
        release_date=date(2007, 1, 2),
        abridged=False,
        runtime_minutes=runtime,
    )


def _profile(*qualities: str, upgrades: bool = True) -> QualityProfile:
    return QualityProfile(
        None,
        "books",
        "Books",
        tuple(QualityGroup((name,)) for name in qualities),
        upgrade_allowed=upgrades,
        domain="audiobook",
    )


@dataclass
class Book:
    """One audiobook in the library of one host."""

    base: Path
    client: TestClient
    target: LibraryTarget
    old: dict[str, bytes] = field(default_factory=dict[str, bytes])
    acquisition: str = ""
    item: str = "default"
    #: The probe's stored readings, shared with it.
    stored: dict[str, MediaFacts] = field(default_factory=dict[str, MediaFacts])

    @property
    def runtime(self) -> Runtime:
        return self.client.app.state.runtime  # ty: ignore[missing-attribute]

    @property
    def folder(self) -> Path:
        details = self.runtime.details.get(self.target)
        assert details is not None and details.path is not None
        return Path(details.path)

    def add(
        self, asin: str, title: str, author: str, runtime: int | None = RUNTIME
    ) -> LibraryTarget:
        library = self.base / "library"
        return self.runtime.library_writes.add_audiobook(
            _metadata(asin, title, author, runtime),
            owner="audiobook",
            provider_instance_key="audible",
            refreshed=NOW,
            root_folder_key=str(library),
            profile_key="books",
            path=f"{library}/{author}/{title}",
        ).target

    def present(
        self,
        names: Sequence[str],
        quality: str = "mp3-standard",
        *,
        seconds: float | None = None,
    ) -> None:
        """Record ``names`` as the book's file, ``seconds`` long each as stored."""

        self.folder.mkdir(parents=True, exist_ok=True)
        self.old = {name: f"old {name}".encode() for name in names}
        for name, content in {**self.old, **UNMANAGED}.items():
            (self.folder / name).write_bytes(content)
        if seconds is not None:
            self.stored.update({str(self.folder / name): _facts(seconds) for name in names})
        parts = tuple(
            ItemFilePart(str(self.folder / name), "primary", len(self.old[name]), position)
            for position, name in enumerate(names)
        )
        path, size = header_of(parts)
        self.runtime.item_files.record(
            ItemFile(
                None,
                self.target,
                self.item,
                path,
                quality,
                size=size,
                parts=parts,
                added=datetime.now(UTC),
            )
        )

    def grab(self, title: str = FLAC_A) -> AcquisitionRecord:
        """An automatic grab of the one release on offer."""

        release = Release(
            title, f"http://controlled.invalid/{title}", size=700, seeders=10, protocol="torrent"
        )
        result = self.runtime.acquisitions.run_automatic(
            self.target, (self.item,), candidates=((release, "indexer"),)
        )
        self.acquisition = result.record.id
        return result.record

    def manual(self, title: str = FLAC_A) -> AcquisitionRecord:
        release = Release(
            title, f"http://controlled.invalid/{title}", size=700, seeders=10, protocol="torrent"
        )
        record = self.runtime.acquisitions.grab(self.target, (self.item,), release, "indexer")
        self.acquisition = record.id
        return record

    def run(self) -> AcquisitionRecord:
        return self.runtime.imports.import_completed(self.acquisition)

    def record(self) -> AcquisitionRecord:
        return self.runtime.acquisitions.get(self.acquisition)

    def file(self) -> ItemFile | None:
        return self.runtime.item_files.get(self.target, self.item)

    def recorded(self) -> list[str]:
        found = self.file()
        return [] if found is None else [Path(path).name for path in found.all_paths]

    def listing(self) -> dict[str, bytes]:
        if not self.folder.exists():
            return {}
        return {path.name: path.read_bytes() for path in sorted(self.folder.iterdir())}

    def blocked(self) -> list[str]:
        return [entry.release.title for entry in self.runtime.blocklist.list()]


def _plugins() -> HostPlugins:
    """The controlled plugins, with the indexer that has a feed beside them."""

    found = (
        entry_point(name, f"tests.fake_pipeline_plugins:{name}", "solarr.indexers")
        for name in ("indexer_definition", "feed_indexer_definition")
    )
    return replace(pipeline_plugins(), indexers=discover_indexers(tuple(found)))


def _app(base: Path) -> TestClient:
    enable_audiobooks(base / "library.db")
    app = create_app(
        base / "library.db",
        "api-secret",
        library_root=base / "library",
        plugins=_plugins(),
    )
    return TestClient(app)


@pytest.fixture
def edition_runtime() -> int | None:
    return RUNTIME


@pytest.fixture
def book(
    tmp_path: Path, transfer: Transfer, dispatched: list[str], edition_runtime: int | None
) -> Generator[Book]:
    (tmp_path / "library").mkdir()
    with _app(tmp_path) as client:
        for path, body in (
            (
                "/api/v1/indexers",
                {
                    "key": "indexer",
                    "name": "Controlled indexer",
                    "plugin_id": "example.pipeline.indexer",
                    "configuration": {
                        "endpoint": "http://controlled.invalid",
                        "protocol": "torrent",
                    },
                },
            ),
            (
                "/api/v1/download-clients",
                {
                    "key": "client",
                    "name": "Client",
                    "plugin_id": "example.pipeline.client",
                    "configuration": {"directory": str(tmp_path / "client")},
                },
            ),
        ):
            answered = client.post(path, headers=HEADERS, json=body)
            assert answered.status_code in (200, 201), answered.text
        book = Book(tmp_path, client, LibraryTarget("audiobook", "unset"))
        book.stored = transfer.probe.stored
        book.runtime.root_folders.add(RootFolder(None, str(tmp_path / "library")))
        book.runtime.profiles.add(_profile("mp3-low", "mp3-standard", "flac"))
        book.target = book.add(ASIN, "Dune", "Frank Herbert", edition_runtime)
        transfer.hold(CHAPTERS, _facts())
        yield book


@contextmanager
def _restarted(book: Book) -> Generator[Book]:
    book.client.__exit__(None, None, None)
    with _app(book.base) as client:
        yield replace(book, client=client)


def _assert_untouched(book: Book) -> None:
    assert book.listing() == {**book.old, **UNMANAGED}
    assert book.recorded() == list(book.old)


def _assert_imported(book: Book, transfer: Transfer) -> None:
    assert book.record().state is AcquisitionState.IMPORTED, book.record().message
    found = book.file()
    assert found is not None and len(found.all_paths) == len(transfer.files)
    placed = sorted(Path(path).read_bytes() for path in found.all_paths)
    assert placed == sorted(transfer.contents().values())
    managed = {path for path in book.listing() if path not in UNMANAGED}
    assert managed == {Path(path).name for path in found.all_paths}


def _assert_held_as(book: Book, reason: str) -> None:
    """Held with exactly ``reason``, under the transfer's name."""

    _assert_held(book, reason)
    assert book.record().import_failures[0].reason == f"Frank Herbert Dune: {reason}"


def _assert_held(book: Book, reason: str) -> None:
    record = book.record()
    assert record.state is AcquisitionState.GRABBED, record.message
    assert [failure.reason for failure in record.import_failures] != []
    assert reason in record.import_failures[0].reason


# -- quality ------------------------------------------------------------------


def test_quality_is_what_the_files_are(book: Book, transfer: Transfer) -> None:
    assert book.grab().quality == "flac"
    transfer.hold(CHAPTERS, _facts(bitrate=64_000))

    book.run()

    _assert_imported(book, transfer)
    assert book.record().quality == "mp3-low"
    found = book.file()
    assert found is not None and found.quality == "mp3-low"


def test_disallowed_quality_is_refused_on_a_first_import(book: Book, transfer: Transfer) -> None:
    book.grab()
    transfer.hold(CHAPTERS, _facts(codec="aac"))

    record = book.run()

    assert record.state is AcquisitionState.FAILED
    assert "AAC/M4A Standard, which profile 'Books' does not allow" in record.message
    assert book.blocked() == [FLAC_A]
    assert book.listing() == {} and book.file() is None


@pytest.mark.parametrize("present", [None, "m4b-high"], ids=["nothing", "unlisted-m4b"])
def test_two_mislabelled_releases_do_not_alternate(
    book: Book, transfer: Transfer, dispatched: list[str], present: str | None
) -> None:
    if present is not None:
        book.present(("Dune.m4b",), present)
    low = _facts(bitrate=64_000)

    book.grab(FLAC_A)
    transfer.hold(CHAPTERS, low)
    first = book.run()
    book.grab(FLAC_B)
    transfer.hold(CHAPTERS, low)
    second = book.run()

    assert second.state is AcquisitionState.FAILED
    assert "not an upgrade for the existing file" in second.message
    if present is None:
        assert first.state is AcquisitionState.IMPORTED
        assert book.blocked() == [FLAC_B]
    else:
        assert first.state is AcquisitionState.FAILED
        assert sorted(book.blocked()) == sorted([FLAC_A, FLAC_B])
        _assert_untouched(book)
    held = book.listing()

    # A once more is not fetched: the book has it, or it is blocklisted.
    third = book.grab(FLAC_A)

    assert third.state is AcquisitionState.FAILED
    assert dispatched == [FLAC_A, FLAC_B]
    assert book.listing() == held


def test_restart_after_the_quality_is_stored_judges_it_the_same(
    book: Book, transfer: Transfer, monkeypatch: pytest.MonkeyPatch
) -> None:
    book.present(("Dune.mp3",), "mp3-low")
    book.grab()
    transfer.hold(CHAPTERS, _facts(bitrate=64_000))

    def stop(*_args: object, **_kwargs: object) -> None:
        raise Crash

    with monkeypatch.context() as patched:
        patched.setattr(UnitImports, "refuse_held", stop)
        with pytest.raises(Crash):
            book.run()
    assert book.record().quality == "mp3-low"

    with _restarted(book) as again:
        # The monitor may have imported it on start.
        with suppress(ValueError):
            again.run()
        record = again.record()

        assert record.state is AcquisitionState.FAILED
        assert "not an upgrade" in record.message
        _assert_untouched(again)


def test_a_strictly_better_quality_than_the_present_file_still_replaces_it(
    book: Book, transfer: Transfer
) -> None:
    book.present(("Dune.mp3",), "mp3-low")
    book.grab()

    book.run()

    _assert_imported(book, transfer)
    assert book.record().quality == "mp3-standard"


def test_a_started_download_is_imported_after_its_kind_was_switched_off(
    book: Book, transfer: Transfer
) -> None:
    book.grab()
    switched = book.client.put(
        "/api/v1/media-kinds/audiobook", headers=HEADERS, json={"enabled": False}
    )
    assert switched.status_code == 200, switched.text
    queued = book.client.get("/api/v1/queue", headers=HEADERS).json()
    assert [row["id"] for row in queued["items"]] == [book.acquisition]

    assert book.run().state is AcquisitionState.IMPORTED
    _assert_imported(book, transfer)


# -- refusals -----------------------------------------------------------------


def _one_long_file(transfer: Transfer) -> str:
    transfer.hold(("Dune.mp3",), _facts(seconds=5 * 3600))
    return "may be abridged or incomplete"


def _short_a_chapter(transfer: Transfer) -> str:
    transfer.hold(CHAPTERS[:39])
    for number, name in enumerate(CHAPTERS[:39], start=1):
        tags = {"track": f"{number}/40", "album": "Dune"}
        transfer.probe.facts[name] = _facts(tags=tags)
    return "it states 40 tracks"


def _two_books(transfer: Transfer) -> str:
    transfer.hold(CHAPTERS)
    for number, name in enumerate(CHAPTERS):
        album = "Dune" if number < 20 else "Dune Messiah"
        transfer.probe.facts[name] = _facts(tags={"album": album})
    return "it may hold more than one book"


@pytest.mark.parametrize("download", [_one_long_file, _short_a_chapter, _two_books])
def test_wrong_or_partial_download_never_touches_present_files(
    book: Book, transfer: Transfer, download: Any
) -> None:
    book.present(CHAPTERS)
    book.grab()
    reason = download(transfer)

    record = book.run()

    assert record.state is AcquisitionState.FAILED
    assert reason in record.message
    assert book.blocked() == [FLAC_A]
    _assert_untouched(book)
    assert book.runtime.imports.units.open_entry(book.acquisition) is None
    assert Path(transfer.files[0]).exists()


def test_another_books_asin_in_the_files_is_refused(book: Book, transfer: Transfer) -> None:
    book.add(OTHER_ASIN, "Dune Messiah", "Frank Herbert")
    book.present(("Dune.mp3",), "mp3-low")
    book.grab()
    transfer.hold(("Dune.mp3",), _facts(seconds=RUNTIME * 60, tags={"asin": OTHER_ASIN}))

    record = book.run()

    assert record.state is AcquisitionState.FAILED
    assert f"another recording (ASIN {OTHER_ASIN})" in record.message
    _assert_untouched(book)


def test_manual_grab_fails_without_a_block(book: Book, transfer: Transfer) -> None:
    book.present(CHAPTERS)
    book.manual()
    _two_books(transfer)

    record = book.run()

    assert record.state is AcquisitionState.FAILED
    assert record.message.endswith("it may hold more than one book; import it with manual import")
    assert book.blocked() == []
    _assert_untouched(book)


def test_manual_grab_keeps_todays_rule_and_stores_the_quality(
    book: Book, transfer: Transfer
) -> None:
    book.present(("Dune.mp3",), "mp3-low")
    book.manual()
    transfer.hold(CHAPTERS, _facts(bitrate=64_000))

    book.run()

    _assert_imported(book, transfer)
    assert book.record().quality == "mp3-low"


# -- unread -------------------------------------------------------------------


def _no_ffprobe(transfer: Transfer) -> None:
    transfer.hold(CHAPTERS)


def _one_part_of_forty(transfer: Transfer) -> None:
    transfer.hold(CHAPTERS, _facts())
    del transfer.probe.facts["07.mp3"]


def _a_single_file(transfer: Transfer) -> None:
    transfer.hold(("Dune.mp3",))


UNREAD = [_no_ffprobe, _one_part_of_forty, _a_single_file]
UNREAD_SAID = {
    _no_ffprobe: "40 of 40 files",
    _one_part_of_forty: "1 of 40 files",
    _a_single_file: "1 of 1 files",
}


@pytest.mark.parametrize("download", UNREAD)
def test_unread_files_never_replace_present_ones(
    book: Book,
    transfer: Transfer,
    dispatched: list[str],
    monkeypatch: pytest.MonkeyPatch,
    download: Any,
) -> None:
    monkeypatch.setattr(acquisition_import, "STUCK_IMPORT_AFTER", 0.0)
    book.present(("Dune.mp3",), "mp3-low")
    book.grab(MP3)
    download(transfer)

    book.run()

    _assert_held(book, f"nothing is replaced: {UNREAD_SAID[download]} {UNPROVEN}")
    # No one file is named for what another, or all of them, lack.
    assert ".mp3" not in book.record().import_failures[0].reason
    _assert_untouched(book)
    assert book.blocked() == []
    [(stuck, reason)] = book.runtime.imports.stuck_imports()
    assert stuck == book.acquisition and UNPROVEN in reason
    # It stays in the queue, so nothing else is fetched for the book.
    assert [record.id for record in book.runtime.acquisitions.live()] == [book.acquisition]
    assert dispatched == [MP3]
    removed = book.client.delete(f"/api/v1/acquisitions/{book.acquisition}", headers=HEADERS)
    assert removed.status_code == 200, removed.text
    assert not book.runtime.acquisitions.live()
    _assert_untouched(book)


@pytest.mark.parametrize("download", UNREAD)
def test_unread_files_are_imported_by_name_where_nothing_is_present(
    book: Book, transfer: Transfer, download: Any
) -> None:
    book.grab(MP3)
    download(transfer)

    book.run()

    _assert_imported(book, transfer)


def _long_settled(book: Book, transfer: Transfer) -> None:
    """Make the files old enough to be judged as they are."""

    for name in transfer.files:
        os.utime(name, (0, 0))
    book.runtime.imports._clock = lambda: 2**40


def test_a_file_that_is_no_audio_keeps_the_present_one(book: Book, transfer: Transfer) -> None:
    book.present(("Dune.mp3",), "mp3-low")
    book.grab()
    transfer.probe.facts["07.mp3"] = UnreadableVideo("no streams")
    _long_settled(book, transfer)

    record = book.run()

    assert record.state is AcquisitionState.FAILED, record.message
    _assert_untouched(book)


def test_a_file_still_being_written_waits(book: Book, transfer: Transfer) -> None:
    book.present(("Dune.mp3",), "mp3-low")
    book.grab()
    transfer.probe.facts["07.mp3"] = UnreadableVideo("no streams")

    book.run()

    _assert_held(book, "ffprobe finds no audio in it yet")
    _assert_untouched(book)


def test_unproven_import_yields_to_a_file_that_arrived_meanwhile(
    book: Book, transfer: Transfer, monkeypatch: pytest.MonkeyPatch
) -> None:
    book.grab(MP3)
    _no_ffprobe(transfer)
    stage = import_publication._stage

    def arrive(*args: Any) -> Any:
        if not book.old:
            book.present(("Other.mp3",), "mp3-high")
        return stage(*args)

    monkeypatch.setattr(import_publication, "_stage", arrive)

    book.run()

    _assert_held(book, UNPROVEN)
    assert book.blocked() == []
    _assert_untouched(book)


def test_repaired_ffprobe_ends_the_hold(book: Book, transfer: Transfer, probe: Probe) -> None:
    book.present(("Dune.mp3",), "mp3-low")
    book.grab(MP3)
    transfer.hold(("Dune.mp3",), _facts(seconds=0.0))
    book.run()
    _assert_held(book, UNPROVEN)
    _assert_untouched(book)

    probe.facts["Dune.mp3"] = _facts(seconds=RUNTIME * 60)
    book.run()

    _assert_imported(book, transfer)


# -- while it happens ---------------------------------------------------------


def _by_copy(source: Path, other: Path) -> None:
    os.replace(other, source)


def _by_link(source: Path, other: Path) -> None:
    source.unlink()
    os.link(other, source)


@pytest.mark.parametrize("swap", [_by_copy, _by_link])
@pytest.mark.parametrize("moment", ["before-the-journal", "before-staging"])
def test_file_changed_after_probing_is_read_again(
    book: Book,
    transfer: Transfer,
    probe: Probe,
    monkeypatch: pytest.MonkeyPatch,
    swap: Any,
    moment: str,
) -> None:
    book.present(("Dune.mp3",), "mp3-low")
    book.grab()
    source = Path(transfer.files[6])
    other = transfer.folder.parent / "other.mp3"
    other.write_bytes(b"another recording, not the one that was read")
    owner, name = (
        (UnitImports, "publish")
        if moment == "before-the-journal"
        else (import_publication, "_stage")
    )
    real = getattr(owner, name)
    done: list[bool] = []

    def changed(*args: Any) -> Any:
        if not done:
            done.append(True)
            swap(source, other)
        return real(*args)

    with monkeypatch.context() as patched:
        patched.setattr(owner, name, changed)
        book.run()

    _assert_held(book, "it changed while it was being imported")
    _assert_untouched(book)
    assert book.runtime.imports.units.open_entry(book.acquisition) is None
    asked = probe.asked.count(source.name)

    book.run()

    assert probe.asked.count(source.name) == asked + 1
    _assert_imported(book, transfer)


@pytest.mark.parametrize("names", [("Dune.mp3",), CHAPTERS], ids=["one", "several"])
def test_unknown_file_at_the_destination_is_kept(
    book: Book, transfer: Transfer, monkeypatch: pytest.MonkeyPatch, names: tuple[str, ...]
) -> None:
    book.grab()
    transfer.hold(names, _facts(seconds=RUNTIME * 60 / len(names)))
    plans: list[UnitPlan] = []

    def plan_only(_units: UnitImports, _record: object, plan: UnitPlan, _check: object) -> None:
        plans.append(plan)
        raise Crash

    with monkeypatch.context() as patched:
        patched.setattr(UnitImports, "publish", plan_only)
        with pytest.raises(Crash):
            book.run()
    taken = plans[0].parts[-1].destination
    taken.parent.mkdir(parents=True, exist_ok=True)
    taken.write_bytes(b"not Solarr's")

    book.run()

    _assert_held(book, "holds a file this import does not replace")
    assert book.listing() == {taken.name: b"not Solarr's"}
    assert book.file() is None


@pytest.mark.parametrize("boundary", ["stored", "staged", "replaced-one"])
def test_crash_points(
    book: Book, transfer: Transfer, monkeypatch: pytest.MonkeyPatch, boundary: str
) -> None:
    book.present(CHAPTERS, "mp3-low")
    book.grab()
    calls: list[object] = []
    owner, name, after = {
        "stored": (UnitImports, "publish", 0),
        "staged": (import_publication, "_publish", 0),
        "replaced-one": (import_publication, "_publish", 1),
    }[boundary]
    real = getattr(owner, name)

    def stop(*args: Any, **kwargs: Any) -> Any:
        calls.append(args)
        if len(calls) > after:
            raise Crash
        return real(*args, **kwargs)

    with monkeypatch.context() as patched:
        patched.setattr(owner, name, stop)
        with pytest.raises(Crash):
            book.run()
    assert book.record().quality == "mp3-standard"
    assert book.recorded() == list(book.old)

    with _restarted(book) as again:
        again.run()

        _assert_imported(again, transfer)
        assert again.runtime.imports.units.open_entry(again.acquisition) is None


@pytest.mark.parametrize("restart", [False, True])
def test_the_journal_commit_judges_a_regraded_grab_as_the_import_did(
    book: Book, transfer: Transfer, monkeypatch: pytest.MonkeyPatch, restart: bool
) -> None:
    # An audiobook has one item. The module here has a second, with the
    # present file, so the book's own is placed and the commit gives the
    # second's refusal again.
    expand = AudiobookModule.expand

    def two_items(module: AudiobookModule, target: LibraryTarget) -> tuple[MediaItem, ...]:
        (item,) = expand(module, target)
        return item, replace(item, key="spare")

    known = AudiobookModule._items_state

    def known_but_spare(module: AudiobookModule, items: tuple[MediaItem, ...]) -> Any:
        return known(module, tuple(item for item in items if item.key != "spare"))

    layout = AudiobookModule.unit_layout

    def one_item_layout(module: AudiobookModule, items: tuple[MediaItem, ...], *args: Any) -> Any:
        return layout(module, items[:1], *args)

    monkeypatch.setattr(AudiobookModule, "unit_layout", one_item_layout)
    monkeypatch.setattr(AudiobookModule, "expand", two_items)
    monkeypatch.setattr(AudiobookModule, "_items_state", known_but_spare)
    replace(book, item="spare").present(("Dune.mp3",), "mp3-low")
    book.grab()
    transfer.hold(CHAPTERS, _facts(bitrate=64_000))
    with store_session(book.runtime.imports._store._engine) as session, session.begin():
        session.add(
            AcquisitionItemRow(acquisition_id=int(book.acquisition), item_key="spare", position=1)
        )

    if restart:

        def stop(*_args: object) -> None:
            raise Crash

        with monkeypatch.context() as patched:
            patched.setattr(UnitImports, "_commit_download", stop)
            with pytest.raises(Crash):
                book.run()
        with _restarted(book) as again:
            again.run()
            done = again.record()
    else:
        done = book.run()

    assert done.state is AcquisitionState.IMPORTED, done.message
    assert "refused for 1 of 2 items" in done.message
    assert "the files are" in done.message


def test_a_damaged_download_of_a_removed_title_is_still_blocklisted(
    book: Book, transfer: Transfer
) -> None:
    book.grab()
    transfer.probe.facts["07.mp3"] = UnreadableVideo("no streams")
    _long_settled(book, transfer)
    removed = book.client.delete(f"/api/v1/library/audiobook/{book.target.key}", headers=HEADERS)
    assert removed.status_code == 200, removed.text

    record = book.run()

    assert record.state is AcquisitionState.FAILED, record.message
    assert book.blocked() == [FLAC_A]


@pytest.mark.parametrize("listed", ["none", "one-short"])
def test_empty_or_partly_visible_transfer_waits_and_is_imported(
    book: Book, transfer: Transfer, listed: str
) -> None:
    book.present(("Dune.mp3",), "mp3-low")
    book.grab()
    files = transfer.files
    late = Path(files[6])
    if listed == "none":
        transfer.files = ()
    else:
        late.rename(late.with_suffix(".part"))

    book.run()

    record = book.record()
    assert record.state is AcquisitionState.GRABBED, record.message
    assert [failure.unseen for failure in record.import_failures] == [True]
    _assert_untouched(book)

    transfer.files = files
    if listed == "one-short":
        late.with_suffix(".part").rename(late)
    book.run()

    _assert_imported(book, transfer)


# -- damaged and odd files ----------------------------------------------------


def test_a_damaged_file_is_refused_even_where_it_leaves_the_order_unknown(
    book: Book, transfer: Transfer
) -> None:
    book.present(("Dune.mp3",), "mp3-low")
    book.grab()
    transfer.hold(("Arrakis.mp3", "Muaddib.mp3"), _facts(seconds=RUNTIME * 30))
    transfer.probe.facts["Muaddib.mp3"] = UnreadableVideo("no streams")
    _long_settled(book, transfer)

    record = book.run()

    assert record.state is AcquisitionState.FAILED, record.message
    assert "Muaddib.mp3: ffprobe finds no audio in it, so the file is damaged" in record.message
    assert book.blocked() == [FLAC_A]
    _assert_untouched(book)


def _linked(book: Book, transfer: Transfer, *names: str) -> None:
    """Make these files of the download links to a file outside it."""

    secret = book.base / "secret.mp3"
    secret.write_bytes(b"not part of the download")
    for name in names:
        link = transfer.folder / name
        link.unlink(missing_ok=True)
        link.symlink_to(secret)


@pytest.mark.parametrize("present", [True, False])
def test_a_linked_chapter_holds_the_download(
    book: Book, transfer: Transfer, probe: Probe, present: bool
) -> None:
    if present:
        book.present(CHAPTERS)
    book.grab()
    chapters = [name.replace("mp3", "flac") for name in CHAPTERS]
    transfer.hold(chapters, _facts(codec="flac"))
    _linked(book, transfer, "40.flac")

    book.run()

    _assert_held(book, "1 of 40 files is a link, which is never followed")
    assert "40.flac" not in probe.asked
    assert book.blocked() == []
    if present:
        _assert_untouched(book)
    else:
        assert book.file() is None and book.listing() == {}

    # The hold ends once the file itself is there.
    link = transfer.folder / "40.flac"
    link.unlink()
    link.write_bytes(b"the fortieth chapter itself")
    probe.facts[link.name] = _facts(codec="flac")
    book.run()

    _assert_imported(book, transfer)


def test_a_download_of_nothing_but_links_is_held(book: Book, transfer: Transfer) -> None:
    book.present(("Dune.mp3",), "mp3-low")
    book.grab()
    transfer.hold(("01.mp3", "02.mp3"))
    _linked(book, transfer, "01.mp3", "02.mp3")

    book.run()

    _assert_held(book, "2 of 2 files are links, which are never followed")
    assert book.blocked() == []
    _assert_untouched(book)


def _as_sabnzbd_lists(transfer: Transfer) -> None:
    transfer.files = _contents(str(transfer.folder))


def test_a_broken_last_chapter_holds_a_sabnzbd_download(book: Book, transfer: Transfer) -> None:
    # 39 of 40 chapters pass the length check, so only the link tells.
    book.present(CHAPTERS)
    book.grab()
    chapters = [name.replace("mp3", "flac") for name in CHAPTERS]
    transfer.hold(chapters, _facts(codec="flac"))
    last = transfer.folder / "40.flac"
    last.unlink()
    last.symlink_to(book.base / "missing.flac")
    _as_sabnzbd_lists(transfer)

    book.run()

    _assert_held(book, "1 of 40 files is a link, which is never followed")
    assert book.blocked() == []
    _assert_untouched(book)


@pytest.mark.parametrize("missing", [True, False])
def test_a_link_that_may_be_a_folder_of_chapters_holds_the_download(
    book: Book, transfer: Transfer, missing: bool
) -> None:
    book.present(CHAPTERS)
    book.grab()
    transfer.hold(CHAPTERS[:39], _facts())
    target = book.base / "Disc 2"
    if not missing:
        target.mkdir()
    (transfer.folder / "Disc 2").symlink_to(target)
    _as_sabnzbd_lists(transfer)

    book.run()

    _assert_held(book, "1 of 40 files is a link, which is never followed")
    _assert_untouched(book)


@pytest.mark.parametrize("name", ["cover.jpg", "book.opf"])
def test_a_broken_link_to_a_companion_holds_nothing(
    book: Book, transfer: Transfer, name: str
) -> None:
    book.grab()
    transfer.hold(CHAPTERS, _facts())
    (transfer.folder / name).symlink_to(book.base / "missing")
    _as_sabnzbd_lists(transfer)

    assert book.run().state is AcquisitionState.IMPORTED


# -- no runtime on record -----------------------------------------------------


def _a_short_flac(transfer: Transfer) -> None:
    transfer.hold(("Dune.flac",), _facts(codec="flac"))


def _the_whole_book(transfer: Transfer) -> None:
    chapters = [name.replace("mp3", "flac") for name in CHAPTERS]
    transfer.hold(chapters, _facts(codec="flac"))


@pytest.mark.parametrize("edition_runtime", [None])
@pytest.mark.parametrize(
    ("present", "had"), [(CHAPTER_SECONDS, "20 h 0 min"), (1.0, "0 min")], ids=["short", "long"]
)
def test_a_length_unlike_the_present_files_holds_where_the_runtime_is_unknown(
    book: Book, transfer: Transfer, present: float, had: str
) -> None:
    # Either side may be the wrong one, so no release is refused for it.
    book.present(CHAPTERS, seconds=present)
    book.grab()
    _a_short_flac(transfer)

    book.run()

    _assert_held_as(book, OTHER_LENGTH.format("30 min", had))
    assert book.blocked() == []
    _assert_untouched(book)


@pytest.mark.parametrize("edition_runtime", [None])
@pytest.mark.parametrize("gap", ["no-reading", "one-unread", "no-duration", "part-missing"])
def test_present_files_of_unknown_length_are_kept(
    book: Book, transfer: Transfer, probe: Probe, gap: str
) -> None:
    book.present(CHAPTERS, seconds=None if gap == "no-reading" else CHAPTER_SECONDS)
    seventh = str(book.folder / "07.mp3")
    if gap == "one-unread":
        del probe.stored[seventh]
    if gap == "no-duration":
        probe.stored[seventh] = _facts(seconds=0.0)
    if gap == "part-missing":
        found = book.file()
        assert found is not None
        book.runtime.item_files.record(
            replace(
                found,
                parts=tuple(replace(part, missing=part.path == seventh) for part in found.parts),
            )
        )
    book.grab()
    _the_whole_book(transfer)

    book.run()

    _assert_held_as(book, UNMEASURED)
    assert book.blocked() == []
    _assert_untouched(book)


@pytest.mark.parametrize("edition_runtime", [None])
def test_an_upgrade_of_the_present_length_goes_through(book: Book, transfer: Transfer) -> None:
    book.present(CHAPTERS, seconds=CHAPTER_SECONDS)
    book.grab()
    _the_whole_book(transfer)

    book.run()

    _assert_imported(book, transfer)


@pytest.mark.parametrize("edition_runtime", [None])
def test_with_nothing_present_an_unknown_runtime_checks_no_length(
    book: Book, transfer: Transfer
) -> None:
    book.grab()
    _a_short_flac(transfer)

    book.run()

    _assert_imported(book, transfer)


@pytest.mark.parametrize("edition_runtime", [None])
@pytest.mark.parametrize("boundary", ["stored", "staged"])
def test_a_restart_before_the_commit_keeps_the_verdict_on_the_length(
    book: Book, transfer: Transfer, monkeypatch: pytest.MonkeyPatch, boundary: str
) -> None:
    book.present(CHAPTERS, seconds=CHAPTER_SECONDS)
    book.grab()
    _the_whole_book(transfer)
    owner, name = {
        "stored": (UnitImports, "publish"),
        "staged": (import_publication, "_publish"),
    }[boundary]

    def stop(*_args: Any, **_kwargs: Any) -> Any:
        raise Crash

    with monkeypatch.context() as patched:
        patched.setattr(owner, name, stop)
        with pytest.raises(Crash):
            book.run()

    with _restarted(book) as again:
        again.run()

        _assert_imported(again, transfer)


@pytest.mark.parametrize("edition_runtime", [None])
def test_files_that_arrive_before_publication_are_measured_too(
    book: Book, transfer: Transfer, monkeypatch: pytest.MonkeyPatch
) -> None:
    book.grab()
    _a_short_flac(transfer)
    transfer.hold(("01.flac", "02.flac"), _facts(codec="flac"))
    stage = import_publication._stage

    def arrive(*args: Any) -> Any:
        if not book.old:
            book.present(("Other.mp3",), "mp3-low", seconds=RUNTIME * 60)
        return stage(*args)

    monkeypatch.setattr(import_publication, "_stage", arrive)

    book.run()

    _assert_held_as(book, OTHER_LENGTH.format("1 h 0 min", "20 h 0 min"))
    assert book.blocked() == []
    _assert_untouched(book)


def test_a_file_never_stamped_is_not_called_changed(
    book: Book, transfer: Transfer, monkeypatch: pytest.MonkeyPatch
) -> None:
    book.grab()
    transfer.hold(("Dune.mp3",), _facts(seconds=RUNTIME * 60))

    def unreadable(_path: Path) -> None:
        raise OSError("stat failed")

    monkeypatch.setattr(acquisition_import, "_stamp", unreadable)

    book.run()

    _assert_held(book, "it was not read before it was imported")
    assert "changed" not in book.record().message


# -- judged again -------------------------------------------------------------


def test_a_guess_from_the_suffix_blocks_nothing(book: Book, transfer: Transfer) -> None:
    book.runtime.profiles.replace(_profile("unknown", "mp3-low", "flac"))
    name = "Dune by Frank Herbert"
    assert book.grab(name).quality == "unknown"
    transfer.hold(("Dune.mp3",))

    book.run()

    _assert_imported(book, transfer)
    assert book.blocked() == []


@pytest.mark.parametrize("codec", ["flac", "mp3"])
def test_with_upgrades_off_only_a_revision_of_the_present_quality_replaces_it(
    book: Book, transfer: Transfer, codec: str
) -> None:
    book.runtime.profiles.replace(_profile("mp3-low", "mp3-standard", "flac", upgrades=False))
    book.present(("Dune.mp3",), "mp3-standard")
    assert book.grab("Dune by Frank Herbert [MP3] [PROPER]").quality == "mp3-standard"
    transfer.hold(CHAPTERS, _facts(codec=codec))

    record = book.run()

    if codec == "mp3":
        _assert_imported(book, transfer)
        return
    assert record.state is AcquisitionState.FAILED, record.message
    assert "does not allow upgrading the present MP3 Standard" in record.message
    _assert_untouched(book)


def test_a_better_file_that_lands_before_publication_stays(
    book: Book, transfer: Transfer, monkeypatch: pytest.MonkeyPatch
) -> None:
    book.present(("Dune.mp3",), "mp3-low")
    book.grab()
    stage = import_publication._stage

    def arrive(*args: Any) -> Any:
        if list(book.old) != ["Other.flac"]:
            book.present(("Other.flac",), "flac")
        return stage(*args)

    monkeypatch.setattr(import_publication, "_stage", arrive)

    record = book.run()

    assert record.state is AcquisitionState.FAILED, record.message
    assert "not an upgrade" in record.message
    assert book.recorded() == ["Other.flac"]
    assert book.listing()["Other.flac"] == b"old Other.flac"
    assert not set(book.listing()) & {Path(name).name for name in transfer.files}


@pytest.mark.parametrize(
    ("bitrate", "present", "said"),
    [
        (128_000, "mp3-low", "files are mp3-standard: imported"),
        (64_000, "mp3-low", "files are mp3-low: not an upgrade"),
        (0, "mp3-low", "files are mp3-standard: imported"),
    ],
)
def test_a_judgement_is_logged_once(
    book: Book,
    transfer: Transfer,
    caplog: pytest.LogCaptureFixture,
    bitrate: int,
    present: str,
    said: str,
) -> None:
    book.present(("Dune.mp3",), present)
    book.grab()
    transfer.hold(CHAPTERS, _facts(bitrate=bitrate))
    caplog.set_level(logging.INFO, "solarr.acquisition")

    book.run()

    [line] = [text for text in caplog.messages if "name says flac" in text]
    assert said in line


def test_a_refused_recording_is_logged_with_its_qualities(
    book: Book, transfer: Transfer, caplog: pytest.LogCaptureFixture
) -> None:
    book.grab()
    transfer.hold(("Dune.mp3",), _facts(seconds=60))
    caplog.set_level(logging.INFO, "solarr.acquisition")

    book.run()

    [line] = [text for text in caplog.messages if "name says flac" in text]
    assert "files are mp3-standard: Dune.mp3: it runs" in line


# -- held ---------------------------------------------------------------------


@pytest.mark.parametrize("source", ["rss", "sweep"])
def test_a_held_book_is_not_fetched_again(
    book: Book, transfer: Transfer, dispatched: list[str], source: str
) -> None:
    offered = "Frank Herbert - Dune [FLAC]"
    plugin, extra = (
        ("example.pipeline.feed", {"feed": offered})
        if source == "rss"
        else ("example.pipeline.indexer", {"protocol": "torrent", "catalog": f"titles:{offered}"})
    )
    body = {
        "key": "offers",
        "name": "Offers",
        "plugin_id": plugin,
        "configuration": {"endpoint": "http://offers.invalid", **extra},
    }
    added = book.client.post("/api/v1/indexers", headers=HEADERS, json=body)
    assert added.status_code in (200, 201), added.text
    book.present(("Dune.mp3",), "mp3-low")
    book.grab(MP3)
    _no_ffprobe(transfer)
    book.run()
    _assert_held(book, UNPROVEN)
    search = book.runtime.rss_sync if source == "rss" else book.runtime.search_sweep

    search.run()

    assert dispatched == [MP3]
    # The same pass takes it once the held download is gone.
    removed = book.client.delete(f"/api/v1/acquisitions/{book.acquisition}", headers=HEADERS)
    assert removed.status_code == 200, removed.text
    search.run()
    assert dispatched == [MP3, offered]


def test_held_import_surfaces_warning_level_ffprobe_error_and_backs_off(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A silent ffprobe codec failure logs its warning reason once and holds without spamming."""

    calls_log = tmp_path / "ffprobe-calls.log"
    executable = tmp_path / "ffprobe"
    executable.write_text(
        f"#!{sys.executable}\n"
        "import pathlib, sys\n"
        f"log = pathlib.Path({str(calls_log)!r})\n"
        "verbosity = sys.argv[sys.argv.index('-v') + 1] if '-v' in sys.argv else ''\n"
        "with log.open('a', encoding='utf-8') as f:\n"
        "    f.write(verbosity + '\\n')\n"
        "if verbosity == 'warning':\n"
        "    sys.stderr.write(\n"
        "        '[aac @ 0x1] Audio object type 42 is not implemented.\\n'\n"
        "        '[mov,mp4,m4a @ 0x2] Failed to open codec in avformat_find_stream_info\\n'\n"
        "    )\n"
        "sys.exit(1)\n",
        encoding="utf-8",
    )
    executable.chmod(0o755)
    monkeypatch.setenv(FFPROBE_ENVIRONMENT, str(executable))

    download_dir = tmp_path / "downloads" / "Dune"
    download_dir.mkdir(parents=True)
    incoming = download_dir / "Dune.m4b"
    incoming.write_bytes(b"xhe-aac-m4b-payload")

    status = DownloadClientService.download_status_with_timeout

    def listed(service: DownloadClientService, key: str, handle: Any, **kwargs: Any) -> Any:
        found = status(service, key, handle, **kwargs)
        return replace(found, state=DownloadState.COMPLETED, files=(str(incoming),))

    monkeypatch.setattr(DownloadClientService, "download_status_with_timeout", listed)

    (tmp_path / "library").mkdir()
    with _app(tmp_path) as client:
        for path, body in (
            (
                "/api/v1/indexers",
                {
                    "key": "indexer",
                    "name": "Controlled indexer",
                    "plugin_id": "example.pipeline.indexer",
                    "configuration": {
                        "endpoint": "http://controlled.invalid",
                        "protocol": "torrent",
                    },
                },
            ),
            (
                "/api/v1/download-clients",
                {
                    "key": "client",
                    "name": "Client",
                    "plugin_id": "example.pipeline.client",
                    "configuration": {"directory": str(tmp_path / "client")},
                },
            ),
        ):
            answered = client.post(path, headers=HEADERS, json=body)
            assert answered.status_code in (200, 201), answered.text

        held = Book(tmp_path, client, LibraryTarget("audiobook", "unset"))
        held.runtime.root_folders.add(RootFolder(None, str(tmp_path / "library")))
        held.runtime.profiles.add(_profile("mp3-low", "mp3-standard", "m4b-standard", "flac"))
        held.target = held.add(ASIN, "Dune", "Frank Herbert", RUNTIME)
        held.present(("Dune.mp3",), "mp3-low")
        held.grab("Dune by Frank Herbert [M4B]")

        with caplog.at_level(logging.WARNING):
            for _poll in range(3):
                held.run()
                _assert_held(held, f"nothing is replaced: 1 of 1 files {UNPROVEN}")

        _assert_untouched(held)

    assert calls_log.read_text(encoding="utf-8").splitlines() == ["error", "warning"]
    probe_warnings = [
        record.getMessage()
        for record in caplog.records
        if record.levelno == logging.WARNING and "before its import:" in record.getMessage()
    ]
    assert len(probe_warnings) == 1
    assert "Audio object type 42 is not implemented" in probe_warnings[0]
    assert "Failed to open codec in avformat_find_stream_info" in probe_warnings[0]
