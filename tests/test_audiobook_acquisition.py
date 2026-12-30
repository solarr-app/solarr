"""What acquiring audiobooks must not do: fetch a mislabelled release twice,
let an *arr client remove its downloads, change what a film gets, or search for
a book nobody wants."""

from __future__ import annotations

from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import cast

import pytest
from fastapi.testclient import TestClient

from solarr.api.app import create_app
from solarr.api.kernel import Runtime
from solarr.files.records import ItemFile
from solarr.media import LibraryTarget
from solarr.plugins.indexers import IndexerService
from solarr.quality.definitions import QualityGroup, QualityProfile
from solarr.queue import AcquisitionRecord, AcquisitionState, RejectionCategory
from solarr.storage.acquisitions import AcquisitionStore
from solarr.storage.database import create_library_engine
from solarr.storage.folders import RootFolder
from solarr_plugin_api import MetadataIdentifier, MetadataKind, MetadataResult, Release

from . import test_audiobook_host as host
from . import test_audiobook_import as imports
from . import test_compat_queue as queue
from .fake_pipeline_plugins import PipelineDownloadClient

probe = imports.probe
transfer = imports.transfer
dispatched = imports.dispatched
edition_runtime = imports.edition_runtime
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


@pytest.mark.parametrize("blocklist", ["false", "true"])
def test_compat_queue_cannot_remove_an_audiobook_download(
    book: imports.Book, monkeypatch: pytest.MonkeyPatch, blocklist: str
) -> None:
    called: list[str] = []
    monkeypatch.setattr(
        PipelineDownloadClient, "remove", lambda *_args, **_kwargs: called.append("client")
    )

    def search(*_args: object, **_kwargs: object) -> tuple[Release, ...]:
        called.append("search")
        return ()

    monkeypatch.setattr(IndexerService, "search_with_timeout", search)
    grabbed = book.grab()
    assert grabbed.state is AcquisitionState.GRABBED, grabbed.message
    params = {"blocklist": blocklist}

    for surface in ("sonarr", "radarr"):
        queue_url = f"/{surface}/api/v3/queue"
        one = book.client.delete(
            f"{queue_url}/{grabbed.id}", headers=imports.HEADERS, params=params
        )
        assert one.status_code == 404, (surface, one.text)
        bulk = book.client.request(
            "DELETE",
            f"{queue_url}/bulk",
            headers=imports.HEADERS,
            params=params,
            json={"ids": [int(grabbed.id)]},
        )
        assert (bulk.status_code, bulk.json()) == (200, {}), surface

    assert book.record().state is AcquisitionState.GRABBED
    assert book.blocked() == []
    assert called == []


@pytest.mark.parametrize("bulk", [False, True])
def test_compat_queue_removes_a_film_only_on_its_own_surface(
    book: imports.Book, bulk: bool
) -> None:
    film, item = _add_film(book)
    release = Release(
        FILM_RELEASE,
        f"http://controlled.invalid/{FILM_RELEASE}",
        size=700,
        seeders=10,
        protocol="torrent",
    )
    grabbed = book.runtime.acquisitions.run_automatic(
        film, (item,), candidates=((release, "indexer"),)
    ).record
    assert grabbed.state is AcquisitionState.GRABBED, grabbed.message

    def delete(surface: str) -> int:
        queue_url = f"/{surface}/api/v3/queue"
        if not bulk:
            return book.client.delete(
                f"{queue_url}/{grabbed.id}", headers=imports.HEADERS
            ).status_code
        return book.client.request(
            "DELETE", f"{queue_url}/bulk", headers=imports.HEADERS, json={"ids": [int(grabbed.id)]}
        ).status_code

    assert delete("sonarr") == (200 if bulk else 404)
    assert book.runtime.acquisitions.get(grabbed.id).state is AcquisitionState.GRABBED
    assert delete("radarr") == 200
    with pytest.raises(LookupError):
        book.runtime.acquisitions.get(grabbed.id)


@contextmanager
def _compat_host(base: Path, catalog: str) -> Generator[TestClient]:
    yield from queue._start(base, catalog)


@pytest.mark.parametrize(
    ("case", "rows"),
    [
        ("film", (0, 1)),
        ("series", (1, 0)),
        ("pack", (2, 0)),
        ("superseded", (0, 1)),
        ("title removed", (0, 0)),
    ],
)
def test_compat_queue_removes_exactly_what_it_lists(
    tmp_path: Path, case: str, rows: tuple[int, int]
) -> None:
    catalog = "packsizes:2000" if case == "pack" else ""
    with _compat_host(tmp_path, catalog) as client:
        series = case in ("series", "pack")
        target, items = queue._add(
            client, *(("series", "tvdb", "81189") if series else ("movie", "tmdb", "78"))
        )
        grabbed = queue._grab(client, target, items if case != "series" else items[:1])
        acquisitions = [int(grabbed["id"])]
        runtime = cast(Runtime, client.app.state.runtime)  # ty: ignore[missing-attribute]
        if case == "superseded":
            engine = create_library_engine(tmp_path / "library.db")
            try:
                store = AcquisitionStore(engine)
                record, layout = store.get(grabbed["id"])
                acquisitions.append(int(store.add(replace(record, id=""), layout).id))
            finally:
                engine.dispose()
            assert runtime.acquisitions.reconcile_duplicates(apply=True)["groups"]
        if case == "title removed":
            removed = client.delete(f"/api/v1/library/{target}", headers=queue.HEADERS)
            assert removed.status_code == 200, removed.text
            assert runtime.acquisitions.get(grabbed["id"]).state is AcquisitionState.GRABBED

        listed = {
            surface: [row["id"] for row in queue._queue(client, surface)["records"]]
            for surface in ("sonarr", "radarr")
        }

        def delete(surface: str, queue_id: int) -> int:
            return client.delete(
                f"/{surface}/api/v3/queue/{queue_id}",
                headers=queue.HEADERS,
                params={"removeFromClient": "false"},
            ).status_code

        assert (len(listed["sonarr"]), len(listed["radarr"])) == rows
        every = {*acquisitions, *listed["sonarr"], *listed["radarr"]}
        # What a surface does not list first: a removal there must leave it.
        for surface, ids in listed.items():
            # A pack's rows have ids of their own; the download's id stays good.
            own = {acquisitions[0]} if ids else set[int]()
            for queue_id in every.difference(ids, own):
                assert delete(surface, queue_id) == 404, (surface, queue_id)
        for surface, ids in listed.items():
            if ids:
                assert delete(surface, ids[-1]) == 200, surface
                assert queue._queue(client, surface)["records"] == []


def _film_grabs(
    base: Path, release: Release, *, with_book: bool, sweep: bool
) -> tuple[list[tuple[str, tuple[str, ...]]], list[str]]:
    """What one pass, the sweep or RSS, grabs in a new library: the film's
    grabs, and the titles grabbed for the book beside it."""

    host._reset_recordings()
    base.mkdir()
    database = base / "library.db"
    host._configure_providers(database)
    app = create_app(database, "api-secret", plugins=host._plugins())
    with TestClient(app):
        runtime = cast(Runtime, app.state.runtime)
        root = base / "library"
        book = None
        if with_book:
            film, book = host._seed_dune_pair(app, root)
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
        host._FEED_RELEASES = host._SEARCH_RELEASES = (release, other)

        if sweep:
            runtime.search_sweep.run()
        else:
            runtime.rss_sync.run()
        grabbed = [
            (entry.release.title, entry.item_keys)
            for entry in runtime.acquisitions.list(film)
            if entry.release is not None
        ]
        books = () if book is None else runtime.acquisitions.list(book)
        return grabbed, [entry.release.title for entry in books if entry.release is not None]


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

    for sweep in (False, True):
        kind = "sweep" if sweep else "rss"
        alone, _ = _film_grabs(tmp_path / f"alone-{kind}", release, with_book=False, sweep=sweep)
        beside, book = _film_grabs(
            tmp_path / f"beside-{kind}", release, with_book=True, sweep=sweep
        )

        assert book == ["Dune by Frank Herbert [M4B]"], kind
        assert beside == alone, kind
        # The feed is read for the video categories alone; a search takes the release.
        assert alone != [] or (not sweep and categories == (3030,)), kind


def _add_book(
    runtime: Runtime, root: Path, asin: str, title: str, released: date, *, monitored: bool = True
) -> tuple[LibraryTarget, str]:
    added = runtime.library_writes.add_audiobook(
        replace(host._dune_audiobook(asin=asin, title=title), release_date=released),
        owner="audiobook",
        provider_instance_key="audible-test",
        refreshed=host.NOW,
        root_folder_key=str(root),
        profile_key="audio-std",
        path=f"{root}/Frank Herbert/{title}",
        monitored=monitored,
    )
    return added.target, added.editions[0].item.key


@pytest.mark.parametrize("pass_", ["sweep", "rss"])
def test_unmonitored_unreleased_and_complete_books_are_not_searched(
    tmp_path: Path, pass_: str
) -> None:
    host._reset_recordings()
    database = tmp_path / "library.db"
    host._configure_providers(database)
    app = create_app(database, "api-secret", plugins=host._plugins())
    with TestClient(app):
        runtime = cast(Runtime, app.state.runtime)
        root = tmp_path / "library"
        root.mkdir()
        host._seed_profiles(runtime)
        runtime.root_folders.add(RootFolder(None, str(root)))
        released = date(2007, 1, 2)
        coming = datetime.now(UTC).date() + timedelta(days=365)
        wanted, _ = _add_book(runtime, root, "B000000001", "Dune", released)
        _add_book(runtime, root, "B000000002", "Soul Catcher", released, monitored=False)
        _add_book(runtime, root, "B000000003", "Whipping Star", coming)
        complete, item = _add_book(runtime, root, "B000000004", "The Santaroga Barrier", released)
        runtime.item_files.record(
            ItemFile(None, complete, item, f"{root}/book.m4b", "m4b-high", size=1)
        )
        offered = tuple(
            Release(
                f"{title} by Frank Herbert [M4B]",
                f"http://feed.invalid/book/{number}",
                protocol="torrent",
                categories=(3030,),
            )
            for number, title in enumerate(
                ("Dune", "Soul Catcher", "Whipping Star", "The Santaroga Barrier")
            )
        )
        host._FEED_RELEASES = host._SEARCH_RELEASES = offered

        if pass_ == "sweep":
            assert "1 of 1 due item" in runtime.search_sweep.run()
            asked = {query.query for query in host._SEARCH_QUERIES}
            assert asked and all("Dune" in query for query in asked), asked
        else:
            assert "1 grabbed" in runtime.rss_sync.run()
            assert host._SEARCH_QUERIES == []
        assert [request.release.title for request in host._GRABBED] == [offered[0].title]
        assert [record.target for record in runtime.acquisitions.list()] == [wanted]
