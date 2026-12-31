"""An audiobook that lost some of its files is fetched again whole (ADR-0091),
once they have been gone for a day and are still gone."""

from __future__ import annotations

import os
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import text

import solarr.library.target_removal
from solarr.acquisition.repairs import REPAIR_AFTER
from solarr.media import LibraryTarget
from solarr.plugins.indexers import IndexerService
from solarr.queue import AcquisitionState, RejectionCategory
from solarr.storage.database import create_library_engine
from solarr_plugin_api import Release

from . import test_audiobook_import as imports

probe = imports.probe
transfer = imports.transfer
dispatched = imports.dispatched
edition_runtime = imports.edition_runtime
book = imports.book

THREE = ("1.mp3", "2.mp3", "3.mp3")
LONG_AGO = REPAIR_AFTER + timedelta(minutes=1)


def _lose(book: imports.Book, *names: str, ago: timedelta = LONG_AGO) -> None:
    """Delete some of the book's files, found missing by a scan ``ago``."""

    for name in names:
        (book.folder / name).unlink()
    # A refresh scans even where no provider answers it.
    book.runtime.catalog_refresh.refresh_many([book.target])
    found = book.file()
    assert found is not None and found.incomplete
    engine = create_library_engine(book.base / "library.db")
    try:
        with engine.begin() as connection:
            connection.execute(
                text("UPDATE item_file_parts SET missing_since = :at WHERE missing"),
                {"at": (datetime.now(UTC) - ago).replace(tzinfo=None).isoformat(" ")},
            )
    finally:
        engine.dispose()


def _offer(monkeypatch: pytest.MonkeyPatch, *titles: str) -> list[str]:
    """What every search finds; returns the searches made."""

    asked: list[str] = []

    def search(_service: IndexerService, _key: str, query: object, _timeout: float) -> object:
        asked.append(str(query))
        return tuple(
            Release(
                title,
                f"http://controlled.invalid/{title}",
                size=700,
                seeders=10,
                protocol="torrent",
                categories=(3030,),
            )
            for title in titles
        )

    monkeypatch.setattr(IndexerService, "search_with_timeout", search)
    monkeypatch.setattr(IndexerService, "searches", lambda *_args: True)
    return asked


def _at_the_cutoff(book: imports.Book, *better: str, upgrades: bool = True) -> None:
    """A whole book of this quality is searched for only with a ``better`` one."""

    book.runtime.profiles.replace(
        imports._profile("unknown", "mp3-low", "mp3-standard", *better, upgrades=upgrades)
    )
    book.present(THREE)


@pytest.mark.parametrize("upgrades", [True, False])
def test_the_sweep_replaces_a_book_that_lost_a_file(
    book: imports.Book,
    transfer: imports.Transfer,
    dispatched: list[str],
    monkeypatch: pytest.MonkeyPatch,
    upgrades: bool,
) -> None:
    _at_the_cutoff(book, upgrades=upgrades)
    asked = _offer(monkeypatch, imports.MP3)
    book.runtime.search_sweep.run()
    assert asked == []

    _lose(book, "2.mp3")
    assert "1 grabbed" in book.runtime.search_sweep.run()

    assert dispatched == [imports.MP3]
    [grabbed] = book.runtime.acquisitions.live()
    book.acquisition = grabbed.id
    book.run()
    imports._assert_imported(book, transfer)
    found = book.file()
    assert found is not None and not found.incomplete and found.incomplete_since is None
    # Whole again: the same offer is left alone.
    book.runtime.search_sweep.run()
    assert dispatched == [imports.MP3]


def test_a_failed_repair_download_gets_a_replacement(
    book: imports.Book, transfer: imports.Transfer, dispatched: list[str]
) -> None:
    first = imports.MP3
    alternative = "Frank Herbert - Dune [MP3]"
    added = book.client.post(
        "/api/v1/indexers",
        headers=imports.HEADERS,
        json={
            "key": "offers",
            "name": "Offers",
            "plugin_id": "example.pipeline.indexer",
            "configuration": {
                "endpoint": "http://offers.invalid",
                "protocol": "torrent",
                "catalog": f"titles:{first}|{alternative}",
            },
        },
    )
    assert added.status_code in (200, 201), added.text
    _at_the_cutoff(book)
    _lose(book, "2.mp3")
    assert "1 grabbed" in book.runtime.search_sweep.run()
    [grabbed] = book.runtime.acquisitions.live()
    assert grabbed.release is not None
    book.acquisition = grabbed.id
    transfer.hold(("archive.zip",))

    assert book.run().state is AcquisitionState.FAILED

    operations = book.runtime.search_operations.list_target(book.target)
    assert len(operations) == 2, "the failed repair should start a replacement search"
    assert book.runtime.jobs.poll(operations[0].job_id, timeout=5).state == "completed"
    [replacement] = book.runtime.acquisitions.live()
    assert replacement.release is not None and replacement.release.title != grabbed.release.title
    assert dispatched == [grabbed.release.title, replacement.release.title]


def test_the_feed_repairs_too(book: imports.Book, dispatched: list[str]) -> None:
    added = book.client.post(
        "/api/v1/indexers",
        headers=imports.HEADERS,
        json={
            "key": "offers",
            "name": "Offers",
            "plugin_id": "example.pipeline.feed",
            "configuration": {"endpoint": "http://offers.invalid", "feed": imports.MP3},
        },
    )
    assert added.status_code in (200, 201), added.text
    _at_the_cutoff(book)
    book.runtime.rss_sync.run()
    assert dispatched == []

    _lose(book, "2.mp3")
    book.runtime.rss_sync.run()

    assert dispatched == [imports.MP3]


def _just_now(book: imports.Book) -> None:
    _lose(book, "2.mp3", ago=REPAIR_AFTER - timedelta(minutes=5))


def _restored(book: imports.Book) -> None:
    _lose(book, "2.mp3")
    (book.folder / "2.mp3").write_bytes(book.old["2.mp3"])


def _unmounted(book: imports.Book) -> None:
    _lose(book, "2.mp3")
    library = book.base / "library"
    library.rename(book.base / "elsewhere")
    library.mkdir()


def _all_gone_and_no_longer_monitored(book: imports.Book) -> None:
    book.client.put(
        "/api/v1/settings/unmonitor-deleted", headers=imports.HEADERS, json={"enabled": True}
    ).raise_for_status()
    _lose(book, "2.mp3")
    for name in ("1.mp3", "3.mp3"):
        (book.folder / name).unlink()


def _another_file_lost_since(book: imports.Book) -> None:
    _lose(book, "2.mp3")
    (book.folder / "3.mp3").unlink()


def _unmonitored(book: imports.Book) -> None:
    _lose(book, "2.mp3")
    book.runtime.details.set_monitoring(book.target, monitored=False)


@pytest.mark.parametrize("better", [(), ("flac",)], ids=["at-cutoff", "below-cutoff"])
@pytest.mark.parametrize(
    "state",
    [
        _just_now,
        _restored,
        _unmounted,
        _all_gone_and_no_longer_monitored,
        _another_file_lost_since,
        _unmonitored,
    ],
)
def test_nothing_is_downloaded_while_it_may_come_back_or_is_not_wanted(
    book: imports.Book,
    dispatched: list[str],
    monkeypatch: pytest.MonkeyPatch,
    state: Callable[[imports.Book], None],
    better: tuple[str, ...],
) -> None:
    _at_the_cutoff(book, *better)
    asked = _offer(monkeypatch, imports.MP3)
    state(book)

    book.runtime.search_sweep.run()

    assert dispatched == []
    # Below its cutoff a book is searched for a better one all the same.
    assert asked == [] or better


@pytest.mark.parametrize("edition_runtime", [None])
def test_a_replacement_that_could_not_be_checked_is_not_fetched(
    book: imports.Book, dispatched: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    _at_the_cutoff(book)
    asked = _offer(monkeypatch, imports.MP3)
    _lose(book, "2.mp3")

    book.runtime.search_sweep.run()
    refused = book.grab(imports.MP3)

    assert (asked, dispatched) == ([], [])
    assert [found.category for found in refused.rejections] == [RejectionCategory.NOT_UPGRADE]


def test_a_worse_release_does_not_replace_what_is_left(
    book: imports.Book, dispatched: list[str]
) -> None:
    book.runtime.profiles.replace(imports._profile("mp3-low", "mp3-standard", "flac"))
    book.present(THREE, "flac")
    _lose(book, "2.mp3")

    refused = book.grab(imports.MP3)

    assert refused.state is AcquisitionState.FAILED
    [found] = refused.rejections
    assert found.category is RejectionCategory.NOT_UPGRADE
    assert "is worse than the incomplete" in found.reason
    assert dispatched == []


@pytest.mark.parametrize("name", ["Dune by Frank Herbert", imports.FLAC_A])
def test_the_release_that_brought_the_files_brings_them_again(
    book: imports.Book, transfer: imports.Transfer, dispatched: list[str], name: str
) -> None:
    """Whatever its name says of its files: none, or another quality."""

    book.runtime.profiles.replace(imports._profile("unknown", "mp3-low", "mp3-standard", "flac"))
    book.grab(name)
    book.run()
    imports._assert_imported(book, transfer)
    assert book.grab(name).state is AcquisitionState.FAILED

    lost = sorted(path for path in book.listing() if path.endswith(".mp3"))[1]
    _lose(book, lost)
    assert book.grab(name).state is AcquisitionState.GRABBED
    book.run()

    imports._assert_imported(book, transfer)
    assert dispatched == [name, name]
    assert book.blocked() == []


def test_what_a_failed_removal_deleted_is_not_fetched_again(
    book: imports.Book, dispatched: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    _at_the_cutoff(book)
    asked = _offer(monkeypatch, imports.MP3)
    unlink = os.unlink

    def refuse(path: str, *, dir_fd: int | None = None) -> None:
        if path == "3.mp3":
            raise PermissionError("permission denied")
        unlink(path, dir_fd=dir_fd)

    with monkeypatch.context() as patched:
        patched.setattr(solarr.library.target_removal.os, "unlink", refuse)
        outcome = book.runtime.removals.remove_item_file(book.target, book.item, delete_file=True)

    assert not outcome.record_removed
    book.runtime.catalog_refresh.refresh_many([book.target])
    found = book.file()
    assert found is not None and found.incomplete
    assert found.incomplete_since is None
    book.runtime.search_sweep.run()
    assert (asked, dispatched) == ([], [])


def test_a_repair_is_no_entry_of_the_wanted_lists(book: imports.Book) -> None:
    _at_the_cutoff(book)
    _lose(book, "2.mp3")

    [due] = book.runtime.upgrades.searchable()

    assert (due.target, due.reason) == (book.target, "1 of 3 files are missing")
    assert book.runtime.upgrades.searchable(LibraryTarget("audiobook", "other")) == ()
    assert book.runtime.upgrades.monitored_cutoff_unmet() == ()
