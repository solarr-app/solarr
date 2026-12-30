"""What a finished import says to notifiers, for a kind no compat surface knows."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from solarr.acquisition.service import AcquisitionState
from solarr.compat.import_events import CompatImportEvents
from solarr.events import ImportCompleted
from solarr.plugins.notifications import NotifierService
from solarr_plugin_api import (
    ImportNotificationPayload,
    NotificationEvent,
    NotificationSubjectKind,
)

from .test_audiobook_import import (  # noqa: F401 -- the lower-case names are fixtures
    CHAPTERS,
    FLAC_A,
    HEADERS,
    Book,
    Transfer,
    _facts,
    book,
    dispatched,
    edition_runtime,
    probe,
    transfer,
)
from .test_compat_import_events import _imported
from .test_daily_actions import channel, client  # noqa: F401 -- fixtures


@pytest.fixture
def sent(monkeypatch: pytest.MonkeyPatch) -> list[NotificationEvent]:
    """Every event the host hands to its notifiers."""

    events: list[NotificationEvent] = []

    def capture(_service: NotifierService, event: NotificationEvent) -> None:
        events.append(event)

    monkeypatch.setattr(NotifierService, "dispatch", capture)
    return events


def test_audiobook_import_builds_a_native_notification(
    book: Book,  # noqa: F811
    transfer: Transfer,  # noqa: F811
    sent: list[NotificationEvent],
) -> None:
    book.grab()
    book.run()

    [event] = sent
    assert event.event_type == "download.imported"
    payload = event.payload
    assert isinstance(payload, ImportNotificationPayload)
    subject = payload.subject
    assert subject.kind is NotificationSubjectKind.AUDIOBOOK
    assert (subject.id, subject.key, subject.title, subject.year) == (
        0,
        book.target.key,
        "Dune",
        1965,
    )
    assert subject.authors == ("Frank Herbert",)
    assert subject.narrators == ("Scott Brick",)
    assert subject.identifiers == {"audible": "com:B002V1OF70"}
    assert subject.release_date == "2007-01-02"
    assert subject.path == str(book.folder)
    assert payload.items == ()
    found = book.file()
    assert found is not None and len(found.all_paths) == len(CHAPTERS)
    file = payload.file
    assert file.id == found.id
    assert file.path == str(book.folder)
    assert file.relative_path == "Frank Herbert/Dune"
    assert file.files == found.all_paths
    assert file.size == sum(len(content) for content in transfer.contents().values())
    assert file.quality == "MP3 Standard (96-191 kbps)"
    assert file.source_path == transfer.files[0]
    assert (payload.release.title, payload.release.indexer) == (FLAC_A, "Controlled indexer")
    assert payload.download.client == "Client"
    assert payload.is_upgrade is False


def test_a_book_imported_while_audiobooks_are_off_is_not_announced(
    book: Book,  # noqa: F811
    transfer: Transfer,  # noqa: F811
    sent: list[NotificationEvent],
) -> None:
    book.grab()
    switched = book.client.put(
        "/api/v1/media-kinds/audiobook", headers=HEADERS, json={"enabled": False}
    )
    assert switched.status_code == 200, switched.text

    assert book.run().state is AcquisitionState.IMPORTED
    assert sent == []


def test_a_one_file_audiobook_names_the_file(
    book: Book,  # noqa: F811
    transfer: Transfer,  # noqa: F811
    sent: list[NotificationEvent],
) -> None:
    transfer.hold(("Dune.mp3",), _facts(72_000))
    book.grab()
    book.run()

    [event] = sent
    payload = event.payload
    assert isinstance(payload, ImportNotificationPayload)
    found = book.file()
    assert found is not None and found.all_paths == (found.path,)
    assert payload.file.path == found.path
    assert payload.file.files == found.all_paths
    assert payload.file.relative_path == f"Frank Herbert/Dune/{found.path.rsplit('/', 1)[1]}"
    assert payload.subject.path == str(book.folder)


def test_a_better_release_is_announced_as_an_upgrade(
    book: Book,  # noqa: F811
    transfer: Transfer,  # noqa: F811
    sent: list[NotificationEvent],
) -> None:
    book.present(("Dune.mp3",), "mp3-low")
    book.grab()
    book.run()

    [event] = sent
    payload = event.payload
    assert isinstance(payload, ImportNotificationPayload)
    found = book.file()
    assert found is not None
    assert payload.is_upgrade is True
    assert [Path(path).name for path in payload.file.files] == book.recorded()
    assert len(payload.file.files) == len(CHAPTERS)
    assert payload.file.size == sum(len(content) for content in transfer.contents().values())


@pytest.mark.parametrize("missing", ("release", "indexer", "download_client", "handle"))
def test_an_audiobook_without_its_provenance_sends_nothing(
    book: Book,  # noqa: F811
    transfer: Transfer,  # noqa: F811
    sent: list[NotificationEvent],
    missing: str,
) -> None:
    book.grab()
    book.run()
    record = book.record()
    sent.clear()

    book.runtime.events.publish(ImportCompleted(replace(record, **{missing: None})))
    assert sent == []
    book.runtime.events.publish(ImportCompleted(record))
    assert len(sent) == 1


def test_a_film_without_a_projection_sends_nothing(
    client: TestClient,  # noqa: F811
    sent: list[NotificationEvent],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def no_row(*_args: Any) -> None:
        return None

    monkeypatch.setattr(CompatImportEvents, "_movie", no_row)

    _imported(client, "movie", "tmdb", "78")

    assert sent == []
