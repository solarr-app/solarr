"""What acquiring audiobooks must not do: fetch a mislabelled release twice,
or change what a film gets."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import cast

import pytest
from fastapi.testclient import TestClient

from solarr.api import create_app
from solarr.files import ItemFile
from solarr.media import LibraryTarget
from solarr.quality import QualityGroup, QualityProfile
from solarr.queue import AcquisitionRecord, AcquisitionState, RejectionCategory
from solarr.routes.kernel import Runtime
from solarr.storage import AcquisitionStore, RootFolder, create_library_engine
from solarr_plugin_api import MetadataIdentifier, MetadataKind, MetadataResult, Release

from . import test_audiobook_host as host
from . import test_audiobook_import as imports

probe = imports.probe
transfer = imports.transfer
dispatched = imports.dispatched
book = imports.book

MISLABELLED = "already imported, and it was MP3 Low (<96 kbps), not FLAC Lossless"
FILM_RELEASE = "Dune.2021.1080p.WEB-DL.x264-GRP"


def _refused(record: AcquisitionRecord) -> list[tuple[str, RejectionCategory]]:
    assert record.state is AcquisitionState.FAILED, record.message
    return [(found.reason, found.category) for found in record.rejections]


def _upgraded_after_a_mislabelled_import(
    book: imports.Book, transfer: imports.Transfer
) -> AcquisitionRecord:
    """A "FLAC" that was MP3 Low is imported, then an M4B replaces it."""

    book.runtime.profiles.replace(
        imports._profile("mp3-low", "mp3-standard", "m4b-standard", "m4b-high", "flac")
    )
    book.grab(imports.FLAC_A)
    transfer.hold(imports.CHAPTERS, imports._facts(bitrate=64_000))
    first = book.run()
    assert first.state is AcquisitionState.IMPORTED, first.message
    assert first.quality == "mp3-low"

    book.grab("Dune by Frank Herbert [M4B]")
    transfer.hold(("Dune.m4b",), imports._facts(seconds=imports.RUNTIME * 60, codec="aac"))
    upgrade = book.run()
    assert upgrade.state is AcquisitionState.IMPORTED, upgrade.message
    assert book.recorded() == ["Dune.m4b"]
    return first


def test_mislabelled_release_is_not_grabbed_again_after_an_upgrade(
    book: imports.Book, transfer: imports.Transfer, dispatched: list[str]
) -> None:
    first = _upgraded_after_a_mislabelled_import(book, transfer)
    fetched = list(dispatched)
    refused = [(MISLABELLED, RejectionCategory.NOT_UPGRADE)]

    assert _refused(book.grab(imports.FLAC_A)) == refused
    # Another name under the same link is the same release.
    renamed = Release(
        "Frank Herbert - Dune (Unabridged) [FLAC]",
        f"http://controlled.invalid/{imports.FLAC_A}",
        size=700,
        seeders=10,
        protocol="torrent",
    )
    again = book.runtime.acquisitions.run_automatic(
        book.target, (book.item,), candidates=((renamed, "indexer"),)
    )
    assert _refused(again.record) == refused
    assert dispatched == fetched

    # A cleared entry keeps its quality, and is judged by it.
    book.runtime.acquisition_removal.remove(first.id)

    assert _refused(book.grab(imports.FLAC_A)) == refused
    assert dispatched == fetched

    book.runtime.item_files.forget(book.target, book.item)

    assert book.grab(imports.FLAC_A).state is AcquisitionState.GRABBED
    assert dispatched == [*fetched, imports.FLAC_A]


def _imported(
    book: imports.Book, title: str, quality: str | None, *, cleared: bool = False
) -> None:
    """An earlier import of ``title`` for the book, as the queue or history keeps it."""

    release = Release(
        title, f"http://earlier.invalid/{title}", size=700, seeders=10, protocol="torrent"
    )
    engine = create_library_engine(book.base / "library.db")
    try:
        store = AcquisitionStore(engine)
        record = store.add(
            AcquisitionRecord(
                "",
                book.target,
                (book.item,),
                AcquisitionState.IMPORTED,
                "Dune",
                "imported",
                release=release,
                quality=quality,
            ),
            None,
        )
        if cleared:
            store.remove(record.id)
    finally:
        engine.dispose()


def test_a_cleared_import_without_a_quality_refuses_by_its_title(
    book: imports.Book, dispatched: list[str]
) -> None:
    book.present(("Dune.mp3",), "mp3-low")
    _imported(book, imports.FLAC_A, None, cleared=True)

    assert _refused(book.grab(imports.FLAC_A)) == [
        ("already imported once", RejectionCategory.NOT_UPGRADE)
    ]
    assert dispatched == []


@pytest.mark.parametrize("cleared", [False, True])
def test_an_import_that_was_what_its_name_said_is_not_refused(
    book: imports.Book, dispatched: list[str], cleared: bool
) -> None:
    book.present(("Dune.mp3",), "mp3-low")
    _imported(book, imports.FLAC_A, "flac", cleared=cleared)

    assert book.grab(imports.FLAC_A).state is AcquisitionState.GRABBED
    assert dispatched == [imports.FLAC_A]


@pytest.mark.parametrize("cleared", [False, True])
def test_a_name_that_states_no_quality_is_not_quoted(
    book: imports.Book, dispatched: list[str], cleared: bool
) -> None:
    book.runtime.profiles.replace(imports._profile("mp3-low", "unknown"))
    book.present(("Dune.mp3",), "mp3-low")
    unnamed = "Dune by Frank Herbert"
    _imported(book, unnamed, "mp3-standard", cleared=cleared)

    assert _refused(book.grab(unnamed)) == [
        (
            "already imported, and it was MP3 Standard (96-191 kbps)",
            RejectionCategory.NOT_UPGRADE,
        )
    ]
    assert dispatched == []


def _add_film(book: imports.Book) -> tuple[LibraryTarget, str]:
    runtime = book.runtime
    runtime.profiles.add(
        QualityProfile(
            None,
            "video",
            "Video",
            (
                QualityGroup(("webdl-720p",)),
                QualityGroup(("bluray-720p",)),
                QualityGroup(("webdl-1080p",)),
            ),
        )
    )
    library = book.base / "films"
    library.mkdir()
    runtime.root_folders.add(RootFolder(None, str(library)))
    film = runtime.library_writes.add_movie(
        MetadataResult(
            kind=MetadataKind.MOVIE,
            title="Dune",
            year=2021,
            identifiers=(MetadataIdentifier("tmdb", "438631"),),
            release_date=date(2021, 10, 22),
            digital_release=date(2021, 10, 22),
        ),
        owner="movie",
        provider_instance_key="tmdb",
        refreshed=imports.NOW,
        root_folder_key=str(library),
        profile_key="video",
        path=f"{library}/Dune (2021)",
    )
    return film.target, film.editions[0].item.key


def test_a_film_with_the_same_history_is_judged_as_before(
    book: imports.Book, dispatched: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    film, item = _add_film(book)
    release = Release(
        FILM_RELEASE,
        f"http://controlled.invalid/{FILM_RELEASE}",
        size=700,
        seeders=10,
        protocol="torrent",
    )
    engine = create_library_engine(book.base / "library.db")
    try:
        AcquisitionStore(engine).add(
            AcquisitionRecord(
                "",
                film,
                (item,),
                AcquisitionState.IMPORTED,
                "Dune 2021",
                "imported",
                release=release,
                quality="webdl-720p",
            ),
            None,
        )
    finally:
        engine.dispose()
    present = book.base / "films" / "Dune.mkv"
    present.write_bytes(b"present")
    book.runtime.item_files.record(ItemFile(None, film, item, str(present), "bluray-720p", size=7))

    def asked(*_args: object) -> object:
        pytest.fail("a film's history of cleared imports was read")

    monkeypatch.setattr(AcquisitionStore, "removed_imports", asked)

    result = book.runtime.acquisitions.run_automatic(
        film, (item,), candidates=((release, "indexer"),)
    )

    assert result.record.state is AcquisitionState.GRABBED, result.record.message
    assert dispatched == [FILM_RELEASE]


def _film_grabs(
    base: Path, release: Release, *, with_book: bool
) -> list[tuple[str, tuple[str, ...]]]:
    """What an RSS pass and a sweep grab for the film of one library."""

    host._reset_recordings()
    base.mkdir()
    database = base / "library.db"
    host._configure_providers(database)
    app = create_app(database, "api-secret", plugins=host._plugins())
    with TestClient(app):
        runtime = cast(Runtime, app.state.runtime)
        object.__setattr__(runtime.media_types.get("audiobook"), "acquisition_enabled", True)
        root = base / "library"
        if with_book:
            film, _ = host._seed_dune_pair(app, root)
        else:
            root.mkdir()
            video, _ = host._seed_profiles(runtime)
            runtime.root_folders.add(RootFolder(None, str(root)))
            film = runtime.library_writes.add_movie(
                host._dune_movie(),
                owner="movie",
                provider_instance_key="tmdb",
                refreshed=host.NOW,
                root_folder_key=str(root),
                profile_key=video,
                path=f"{root}/Dune (2021)",
            ).target
        other = Release(
            "Dune by Frank Herbert [M4B]", "http://feed.invalid/book", protocol="torrent"
        )
        feed = (release, other)
        host._FEED_RELEASES = host._SEARCH_RELEASES = feed

        runtime.rss_sync.run()
        grabbed = [
            (entry.release.title, entry.item_keys)
            for entry in runtime.acquisitions.list(film)
            if entry.release is not None
        ]
        runtime.search_sweep.run()
        return [
            *grabbed,
            *(
                (entry.release.title, entry.item_keys)
                for entry in runtime.acquisitions.list(film)
                if entry.release is not None
            ),
        ]


@pytest.mark.parametrize("categories", [(), (2000,), (3030,), (5070,)])
def test_video_grabs_are_unchanged_beside_audiobooks(
    tmp_path: Path, categories: tuple[int, ...]
) -> None:
    release = Release(
        "Dune.2021.1080p.BluRay.x264-GRP",
        "http://feed.invalid/film.torrent",
        protocol="torrent",
        categories=categories,
    )

    alone = _film_grabs(tmp_path / "alone", release, with_book=False)
    beside = _film_grabs(tmp_path / "beside", release, with_book=True)

    assert beside == alone
    assert alone != []
