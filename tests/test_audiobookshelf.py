from __future__ import annotations

import copy
import json
import logging
import time
from collections.abc import Iterator
from contextlib import suppress
from dataclasses import dataclass, field
from datetime import UTC, datetime
from http import HTTPStatus
from pathlib import Path
from typing import Any, ClassVar
from urllib.parse import parse_qs, urlsplit

import pytest

from solarr.builtins import _audiobookshelf
from solarr.host import WriteCoordinator
from solarr.plugins.channel import InProcessPluginChannel
from solarr.plugins.media_servers import MediaServerService
from solarr.plugins.registry import ConfigurationError, PluginRegistry, discover_media_servers
from solarr.storage.database import create_library_engine, migrate
from solarr.storage.plugins import PluginInstance, PluginInstanceStore
from solarr_plugin_api import (
    ActivityTarget,
    MediaServer,
    MetadataIdentifier,
    ProbeResult,
)

from .conftest import QuietHandler, entry_point, serve
from .test_cleanup import _shelves

_SECRET = "controlled-secret"
_ADDED = 1_735_689_600_000  # 2025-01-01T00:00:00Z

Row = dict[str, Any]


def _item(number: int, **overrides: object) -> Row:
    row: Row = {
        "id": f"item-{number}",
        "addedAt": _ADDED,
        "isMissing": False,
        "isInvalid": False,
        "media": {
            "id": f"media-{number}",
            "tags": [],
            "numAudioFiles": 1,
            "metadata": {"title": f"Book {number}", "asin": f"B00000000{number}"},
        },
    }
    row.update(overrides)
    return row


def _progress(number: int, **overrides: object) -> Row:
    """One account's row for book ``number``, saying nothing was heard."""

    row: Row = {
        "libraryItemId": f"item-{number}",
        "mediaItemId": f"media-{number}",
        "mediaItemType": "book",
        "isFinished": False,
        "finishedAt": None,
        "currentTime": 0,
        "progress": 0,
        "ebookProgress": None,
    }
    row.update(overrides)
    return row


def _session(number: int, row: str = "1", **overrides: object) -> Row:
    """A listening session of book ``number`` that played something."""

    session: Row = {
        "id": f"session-{row}",
        "libraryItemId": f"item-{number}",
        "bookId": f"media-{number}",
        "mediaType": "book",
        "mediaMetadata": {"title": f"Book {number}", "asin": f"B00000000{number}"},
        "timeListening": 30,
        "currentTime": 30,
    }
    session.update(overrides)
    return session


@dataclass
class _World:
    libraries: list[Row] = field(
        default_factory=lambda: [
            {"id": "books", "mediaType": "book"},
            {"id": "shows", "mediaType": "podcast"},
        ]
    )
    items: dict[str, list[Row]] = field(default_factory=lambda: {"books": [_item(1), _item(2)]})
    progress: dict[str, list[Row]] = field(default_factory=lambda: {"root": [], "disabled": []})
    sessions: list[Row] = field(default_factory=list)
    account_type: str = "admin"
    #: Path prefixes answered with a server error.
    failing: tuple[str, ...] = ()
    #: What a listing's total gains on every page after the first.
    drift: dict[str, int] = field(default_factory=dict)
    #: What a listing says its total is, whatever it serves.
    reported: dict[str, int] = field(default_factory=dict)
    delay: float = 0.0
    repeated_user: bool = False


class _Handler(QuietHandler):
    world: ClassVar[_World]
    calls: ClassVar[list[tuple[str, str, str]]]

    def do_GET(self) -> None:
        world = type(self).world
        time.sleep(world.delay)
        type(self).calls.append(("GET", self.path, self.headers.get("Authorization") or ""))
        parsed = urlsplit(self.path)
        path = parsed.path
        query = {key: values[0] for key, values in parse_qs(parsed.query).items()}
        if any(path.startswith(prefix) for prefix in world.failing):
            self.send_error(HTTPStatus.INTERNAL_SERVER_ERROR)
        elif path == "/api/me":
            self._json({"id": "root", "type": world.account_type})
        elif path == "/api/libraries":
            self._json({"libraries": world.libraries})
        elif path.startswith("/api/libraries/") and path.endswith("/items"):
            library = path.split("/")[3]
            self._page("results", "items", world.items.get(library, []), query, "limit")
        elif path == "/api/users":
            users = [*world.progress, *(["root"] if world.repeated_user else [])]
            self._json({"users": [{"id": user} for user in users]})
        elif path.startswith("/api/users/"):
            user = path.rsplit("/", 1)[1]
            self._json({"id": user, "mediaProgress": world.progress[user]})
        elif path == "/api/sessions":
            self._page("sessions", "sessions", world.sessions, query, "itemsPerPage")
        else:
            self.send_error(HTTPStatus.NOT_FOUND)

    def do_POST(self) -> None:
        type(self).calls.append(("POST", self.path, ""))
        self.send_error(HTTPStatus.METHOD_NOT_ALLOWED)

    def _page(
        self, key: str, name: str, rows: list[Row], query: dict[str, str], size_name: str
    ) -> None:
        world = type(self).world
        size, page = int(query[size_name]), int(query["page"])
        total = len(rows) + (world.drift.get(name, 0) if page else 0)
        total = world.reported.get(name, total)
        self._json({key: rows[page * size : (page + 1) * size], "total": total})

    def _json(self, value: object) -> None:
        payload = json.dumps(value).encode()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        # A scan that ran out of time has already hung up.
        with suppress(ConnectionError):
            self.wfile.write(payload)


@pytest.fixture
def world() -> _World:
    _Handler.world = _World()
    _Handler.calls = []
    return _Handler.world


@pytest.fixture
def url(world: _World) -> Iterator[str]:
    with serve(_Handler) as address:
        yield address


def _registry() -> PluginRegistry[MediaServer]:
    return discover_media_servers(
        (
            entry_point(
                "audiobookshelf",
                "solarr.builtins.audiobookshelf:definition",
                "solarr.media_servers",
            ),
        )
    )


def _adapter(url: str, api_key: str = _SECRET) -> MediaServer:
    adapter, _ = _registry().activate(
        "org.solarr.audiobookshelf", 1, {"base_url": url, "api_key": api_key}
    )
    return adapter


def _targets(url: str) -> dict[str, ActivityTarget]:
    return {target.id: target for target in _adapter(url).snapshot().targets}


def _watched(url: str) -> dict[str, bool | None]:
    return {key: target.watched for key, target in _targets(url).items()}


def _paths(prefix: str) -> list[str]:
    return [path for _, path, _ in _Handler.calls if path.startswith(prefix)]


def test_manifest_names_the_audiobook_kind() -> None:
    manifest = _registry().manifest("org.solarr.audiobookshelf")

    assert manifest.capabilities == {
        "probe",
        "activity",
        "library-update",
        "audiobook",
        "audiobookshelf",
    }
    assert [(field.name, field.secret) for field in manifest.configuration] == [
        ("base_url", False),
        ("api_key", True),
        ("update_library", False),
    ]


def test_snapshot_reads_only_book_libraries_with_audio(world: _World, url: str) -> None:
    ebook = _item(3)
    ebook["media"]["numAudioFiles"] = 0
    kept = _item(4)
    kept["media"]["tags"] = ["Keep"]
    kept["media"]["metadata"] = {"title": "Book 4", "asin": None}
    world.libraries.append({"id": "more", "mediaType": "book"})
    world.items = {"books": [_item(1), ebook], "more": [kept]}

    snapshot = _adapter(url).snapshot()

    assert snapshot.user_ids == ("root", "disabled")
    targets = {target.id: target for target in snapshot.targets}
    assert set(targets) == {"item-1", "item-4"}
    first = targets["item-1"]
    assert first.kind == "audiobook"
    assert first.identifiers == (MetadataIdentifier("asin", "B000000001"),)
    assert first.added == datetime(2025, 1, 1, tzinfo=UTC)
    assert first.watched is False and not first.keep
    assert [(item.id, item.locator, item.watched) for item in first.items] == [
        ("item-1", (), False)
    ]
    assert targets["item-4"].identifiers == ()
    assert targets["item-4"].keep and targets["item-4"].items[0].keep
    assert _paths("/api/libraries/shows") == []


def test_reset_disabled_and_readded_history_still_counts(world: _World, url: str) -> None:
    # Each book's only evidence is one that survives a different way of losing
    # history: reset progress, a disabled account, a deleted account, and an
    # item removed and added again under new ids.
    world.items = {"books": [_item(number) for number in range(1, 7)]}
    world.progress["disabled"] = [_progress(2, isFinished=True)]
    gone = {"libraryItemId": "old-item", "bookId": "old-media"}
    world.sessions = [
        _session(1, "reset"),
        _session(3, "deleted-account", userId="nobody"),
        _session(9, "asin", mediaMetadata={"title": "Renamed", "asin": "b000000004"}, **gone),
        _session(9, "title", mediaMetadata={"title": "book 5 ", "asin": None}, **gone),
    ]

    assert _watched(url) == {
        "item-1": True,
        "item-2": True,
        "item-3": True,
        "item-4": True,
        "item-5": True,
        "item-6": False,
    }


def test_a_heard_copy_without_an_asin_counts_for_every_copy_of_its_title(
    world: _World, url: str
) -> None:
    def copy(number: int, title: str, asin: str | None) -> Row:
        item = _item(number)
        item["media"]["metadata"] = {"title": title, "asin": asin}
        return item

    world.items = {
        "books": [
            copy(1, "Dune", None),
            copy(2, "DUNE ", "B000000002"),
            copy(3, "Emma", "B000000003"),
            copy(4, "Emma", "B000000004"),
            copy(5, "Ulysses", None),
            copy(6, "Ulysses", "B000000006"),
        ]
    }
    world.progress["root"] = [_progress(1, isFinished=True), _progress(3, isFinished=True)]

    assert _watched(url) == {
        "item-1": True,
        "item-2": True,
        # Two recordings that each say which they are stay apart.
        "item-3": True,
        "item-4": False,
        # An unheard copy without an ASIN says nothing of the other.
        "item-5": False,
        "item-6": False,
    }


def _copy(number: int, title: str, asin: str | None, *, audio: int = 1) -> Row:
    item = _item(number)
    item["media"]["metadata"] = {"title": title, "asin": asin}
    item["media"]["numAudioFiles"] = audio
    return item


def _moved_audio() -> list[Row]:
    """The audio moved to a new item; the old one kept its ebook and history."""

    return [_copy(1, "Dune", "B000000001", audio=0), _copy(2, "Dune", "b000000001")]


@pytest.mark.parametrize("source", ("progress", "session"))
def test_history_left_on_an_item_without_audio_reaches_its_recording(
    world: _World, url: str, tmp_path: Path, source: str
) -> None:
    world.items = {"books": _moved_audio()}
    if source == "progress":
        world.progress["root"] = [_progress(1, isFinished=True)]
    else:
        world.sessions = [_session(1)]

    snapshot = _adapter(url).snapshot()

    assert {target.id: target.watched for target in snapshot.targets} == {"item-2": True}
    with _shelves(tmp_path) as shelves:
        shelves.book("B000000001", "Dune")
        rows = shelves.rows(shelves.scan("audiobookshelf", *snapshot.targets))
    assert rows["Dune"]["status"] == "watched"


def test_a_session_counts_for_the_asin_it_names_even_when_its_item_moved_on(
    world: _World, url: str
) -> None:
    # The item was matched to another recording after it was listened to.
    world.sessions = [_session(1, mediaMetadata={"title": "Book 1", "asin": "B000000002"})]

    assert _watched(url) == {"item-1": True, "item-2": True}


_HEARD: Row = {"isFinished": True}
_NULL_POSITIONS: tuple[tuple[str, Row], ...] = (
    ("progress", {"currentTime": None}),
    ("progress", {"progress": None}),
    ("session", {"currentTime": None, "timeListening": None}),
)


@pytest.mark.parametrize(("source", "nulls"), _NULL_POSITIONS)
def test_a_null_position_leaves_the_recording_unknown(
    world: _World, url: str, source: str, nulls: Row
) -> None:
    world.items = {"books": [*_moved_audio(), _copy(3, "Emma", "B000000003")]}
    if source == "progress":
        world.progress["root"] = [_progress(1, **nulls)]
    else:
        world.sessions = [_session(1, **nulls)]

    assert _watched(url) == {"item-2": None, "item-3": False}


@pytest.mark.parametrize(("source", "nulls"), _NULL_POSITIONS)
def test_a_null_position_on_a_copy_without_an_asin_covers_its_title(
    world: _World, url: str, source: str, nulls: Row
) -> None:
    world.items = {"books": [_copy(1, "Dune", None), _copy(2, "DUNE", "B000000002")]}
    if source == "progress":
        world.progress["root"] = [_progress(1, **nulls)]
    else:
        world.sessions = [_session(1, mediaMetadata={"title": "Dune"}, **nulls)]

    assert _watched(url) == {"item-1": None, "item-2": None}


@pytest.mark.parametrize(
    ("source", "row"),
    (
        ("progress", _progress(9, currentTime=None, displayTitle="book 1 ")),
        ("session", _session(9, currentTime=None, timeListening=None)),
    ),
)
def test_a_null_position_of_a_removed_item_is_matched_as_a_removed_one(
    world: _World, url: str, source: str, row: Row
) -> None:
    if source == "progress":
        world.progress["root"] = [row]
    else:
        row = {**row, "mediaMetadata": {"title": "Book 1"}}
        world.sessions = [row]

    assert _watched(url) == {"item-1": None, "item-2": False}


@pytest.mark.parametrize(
    ("source", "evidence"),
    (
        ("progress", {"currentTime": None, "isFinished": True}),
        ("progress", {"currentTime": None, "progress": 0.5}),
        ("progress", {"progress": None, "currentTime": 4}),
        ("session", {"currentTime": None}),
    ),
)
def test_other_evidence_outweighs_a_null_position(
    world: _World, url: str, source: str, evidence: Row
) -> None:
    if source == "progress":
        world.progress["root"] = [_progress(1, **evidence)]
        world.progress["disabled"] = [_progress(1, currentTime=None)]
    else:
        world.sessions = [_session(1, **evidence)]

    assert _watched(url) == {"item-1": True, "item-2": False}


def test_a_null_position_that_is_about_nothing(world: _World, url: str) -> None:
    world.progress["root"] = [_progress(9, currentTime=None)]

    assert _watched(url) == {"item-1": False, "item-2": False}

    # A session names no book at all: it could be of any.
    world.sessions = [
        _session(
            9,
            libraryItemId=None,
            bookId=None,
            mediaMetadata=None,
            currentTime=None,
            timeListening=None,
        )
    ]

    assert _watched(url) == {"item-1": None, "item-2": None}


def test_heard_progress_on_an_unseen_item_counts_for_its_title(world: _World, url: str) -> None:
    # A key limited by library, tag or explicit content does not see every
    # item, but each progress row still carries its book's title.
    world.progress["root"] = [_progress(9, isFinished=True, displayTitle="book 2 ")]

    assert _watched(url) == {"item-1": False, "item-2": True}


def test_every_session_page_is_read_before_the_accounts(
    world: _World, url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(_audiobookshelf, "_SESSION_PAGE_SIZE", 1)
    world.sessions = [_session(1, str(row)) for row in range(3)]

    assert _watched(url)["item-1"] is True

    paths = [path for _, path, _ in _Handler.calls]
    sessions = [index for index, path in enumerate(paths) if path.startswith("/api/sessions")]
    assert sessions == list(range(sessions[0], sessions[0] + 3))
    assert sessions[-1] < min(
        index for index, path in enumerate(paths) if path.startswith("/api/users/")
    )


def test_progress_and_sessions_join_by_item_then_media(world: _World, url: str) -> None:
    world.progress["root"] = [_progress(1, libraryItemId=None, currentTime=4)]
    world.sessions = [_session(2, libraryItemId=None, mediaMetadata=None)]

    assert _watched(url) == {"item-1": True, "item-2": True}


@pytest.mark.parametrize(
    "evidence",
    (
        {"finishedAt": _ADDED},
        {"finishedAt": 0},
        {"currentTime": 1},
        {"progress": 0.01},
        {"ebookProgress": 0.5},
    ),
)
def test_any_progress_evidence_counts(world: _World, url: str, evidence: Row) -> None:
    world.progress["root"] = [_progress(1, **evidence)]

    assert _watched(url)["item-1"] is True


def test_opened_but_unplayed_is_not_listened_to(world: _World, url: str) -> None:
    # Audiobookshelf writes a session that played nothing with a null time.
    world.progress["root"] = [_progress(1)]
    world.sessions = [_session(1, timeListening=None, currentTime=0)]

    assert _watched(url) == {"item-1": False, "item-2": False}


@pytest.mark.parametrize(
    "overrides",
    (
        {"libraryItemId": None, "bookId": None, "mediaMetadata": None},
        {"libraryItemId": "gone", "bookId": "gone", "mediaMetadata": {}},
    ),
)
def test_session_without_an_item_makes_unheard_books_unknown(
    world: _World, url: str, overrides: Row
) -> None:
    world.progress["root"] = [_progress(1, isFinished=True)]
    world.sessions = [_session(2, **overrides)]

    assert _watched(url) == {"item-1": True, "item-2": None}


def test_session_of_a_removed_book_touches_nothing(world: _World, url: str) -> None:
    world.sessions = [_session(9)]

    assert _watched(url) == {"item-1": False, "item-2": False}


def test_incomplete_session_paging_fails_the_snapshot(
    world: _World, url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(_audiobookshelf, "_SESSION_PAGE_SIZE", 2)
    world.sessions = [_session(1, str(row)) for row in range(3)]
    world.reported = {"sessions": 4}

    with pytest.raises(ValueError, match="ended before"):
        _adapter(url).snapshot()


def test_too_many_sessions_fail_the_snapshot(
    world: _World, url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(_audiobookshelf, "_MAX_SESSIONS", 1)
    world.sessions = [_session(1, "1"), _session(1, "2")]

    with pytest.raises(ValueError, match="limit"):
        _adapter(url).snapshot()


def test_sessions_are_read_250_to_a_page_past_200_pages(world: _World, url: str) -> None:
    # One row more than the 200 pages the other listings stop at. Podcast
    # sessions with nothing but what is read keep this quick.
    world.sessions = [{"id": str(row), "mediaType": "podcast"} for row in range(50_000)]
    world.sessions.append(_session(2, "last"))

    assert _watched(url)["item-2"] is True
    assert _paths("/api/sessions") == [
        f"/api/sessions?sort=createdAt&itemsPerPage=250&page={page}" for page in range(201)
    ]


@pytest.mark.parametrize(("total", "message"), ((200_000, "ended before"), (200_001, "limit")))
def test_up_to_200_000_sessions_are_accepted(
    world: _World, url: str, total: int, message: str
) -> None:
    world.reported = {"sessions": total}

    with pytest.raises(ValueError, match=message):
        _adapter(url).snapshot()


def test_one_accounts_progress_may_pass_the_usual_response_limit(world: _World, url: str) -> None:
    world.progress["root"] = [_progress(1, currentTime=5, displayTitle="x" * 5_000_000)]

    assert _watched(url)["item-1"] is True

    world.sessions = [_session(1, displayTitle="x" * 5_000_000)]

    with pytest.raises(ValueError, match="exceeded"):
        _adapter(url).snapshot()


def test_a_progress_row_that_joins_no_item_is_ignored(world: _World, url: str) -> None:
    world.progress["root"] = [
        _progress(9, isFinished=True, currentTime=60),
        _progress(8, isFinished=True, displayTitle="Another book"),
        _progress(7, isFinished=True, displayTitle=None),
    ]

    assert _watched(url) == {"item-1": False, "item-2": False}


def test_an_unplayed_session_that_names_nothing_leaves_books_unheard(
    world: _World, url: str
) -> None:
    world.sessions = [
        _session(
            9,
            libraryItemId="gone",
            bookId="gone",
            mediaMetadata=None,
            timeListening=None,
            currentTime=0,
        )
    ]

    assert _watched(url) == {"item-1": False, "item-2": False}


@pytest.mark.parametrize(
    ("place", "name", "where"),
    (
        ("progress", "currentTime", "progress progress-1"),
        ("unnamed", "progress", "progress for item item-1"),
        ("session", "timeListening", "session session-1"),
        ("item", "addedAt", "item item-1"),
        ("media", "numAudioFiles", "item item-1"),
    ),
)
def test_a_refused_number_is_logged_with_its_field_and_row(
    world: _World,
    url: str,
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
    place: str,
    name: str,
    where: str,
) -> None:
    named = _progress(1, id="progress-1")
    unnamed = _progress(1)
    session = _session(1)
    item = world.items["books"][0]
    rows = {
        "progress": named,
        "unnamed": unnamed,
        "session": session,
        "item": item,
        "media": item["media"],
    }
    rows[place][name] = -12345
    world.progress["root"] = [unnamed if place == "unnamed" else named]
    world.sessions = [session]

    with caplog.at_level(logging.INFO, logger="solarr.plugins.media_servers"):
        _snapshot_through_the_host(tmp_path, url)

    assert f"invalid number: {name} of {where}" in caplog.text
    assert "-12345" not in caplog.text
    assert _SECRET not in caplog.text
    assert "Book 1" not in caplog.text


def test_an_added_date_beyond_the_calendar_names_its_item(world: _World, url: str) -> None:
    world.items["books"][0]["addedAt"] = 10**20

    with pytest.raises(ValueError, match="addedAt of item item-1"):
        _adapter(url).snapshot()


def test_fractional_progress_and_time_count(world: _World, url: str) -> None:
    world.items = {"books": [_item(1), _item(2), _item(3)]}
    world.progress["root"] = [_progress(1, currentTime=0.25)]
    world.sessions = [_session(2, timeListening=0.5, currentTime=0.0)]

    assert _watched(url) == {"item-1": True, "item-2": True, "item-3": False}


_BAD_NUMBERS: tuple[object, ...] = (-1, "1", True, float("nan"), float("inf"), [1])


@pytest.mark.parametrize("value", _BAD_NUMBERS)
@pytest.mark.parametrize(
    ("place", "name"),
    (
        ("progress", "currentTime"),
        ("progress", "progress"),
        ("progress", "ebookProgress"),
        ("progress", "finishedAt"),
        ("session", "timeListening"),
        ("session", "currentTime"),
        ("item", "addedAt"),
        ("media", "numAudioFiles"),
    ),
)
def test_malformed_numbers_fail_the_snapshot(
    world: _World, url: str, place: str, name: str, value: object
) -> None:
    # The row also proves listening, so a bad number is not merely skipped.
    world.progress["root"] = [_progress(1, isFinished=True)]
    world.sessions = [_session(1)]
    rows = {
        "progress": world.progress["root"][0],
        "session": world.sessions[0],
        "item": world.items["books"][0],
        "media": world.items["books"][0]["media"],
    }
    rows[place][name] = value

    with pytest.raises(ValueError, match="invalid number"):
        _adapter(url).snapshot()


@pytest.mark.parametrize(
    ("place", "name"),
    (
        ("progress", "currentTime"),
        ("progress", "progress"),
        ("session", "timeListening"),
        ("session", "currentTime"),
        ("item", "addedAt"),
    ),
)
def test_an_absent_number_fails_the_snapshot(
    world: _World, url: str, place: str, name: str
) -> None:
    world.progress["root"] = [_progress(1)]
    world.sessions = [_session(1)]
    rows = {
        "progress": world.progress["root"][0],
        "session": world.sessions[0],
        "item": world.items["books"][0],
    }
    del rows[place][name]

    with pytest.raises(ValueError, match="invalid number"):
        _adapter(url).snapshot()


@pytest.mark.parametrize(
    ("place", "name", "value"),
    (
        ("item", "id", ""),
        ("item", "isMissing", "no"),
        ("item", "media", None),
        ("media", "id", None),
        ("media", "tags", "keep"),
        ("media", "metadata", None),
        ("progress", "isFinished", "yes"),
        ("progress", "libraryItemId", 7),
        ("progress", "displayTitle", 7),
        ("session", "bookId", 7),
        ("session", "mediaMetadata", "Book 1"),
    ),
)
def test_malformed_values_fail_the_snapshot(
    world: _World, url: str, place: str, name: str, value: object
) -> None:
    world.progress["root"] = [_progress(1)]
    world.sessions = [_session(1)]
    rows = {
        "progress": world.progress["root"][0],
        "session": world.sessions[0],
        "item": world.items["books"][0],
        "media": world.items["books"][0]["media"],
    }
    rows[place][name] = value

    with pytest.raises((TypeError, ValueError), match="invalid"):
        _adapter(url).snapshot()


def test_podcast_progress_is_ignored(world: _World, url: str) -> None:
    # Podcast rows are not read at all, so one that would otherwise join a
    # book or fail the snapshot does neither.
    world.progress["root"] = [
        _progress(1, mediaItemType="podcastEpisode", currentTime=-1, isFinished=True)
    ]
    world.sessions = [
        _session(2, mediaType="podcast", libraryItemId=None, bookId=None, mediaMetadata=None)
    ]

    assert _watched(url) == {"item-1": False, "item-2": False}


def test_first_page_is_read(world: _World, url: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(_audiobookshelf, "_ITEM_PAGE_SIZE", 2)
    monkeypatch.setattr(_audiobookshelf, "_SESSION_PAGE_SIZE", 2)
    world.items = {"books": [_item(number) for number in range(1, 6)]}
    world.sessions = [_session(number, str(number)) for number in (1, 3, 5)]

    assert _watched(url) == {
        "item-1": True,
        "item-2": False,
        "item-3": True,
        "item-4": False,
        "item-5": True,
    }
    assert _paths("/api/libraries/books/items") == [
        f"/api/libraries/books/items?limit=2&page={page}" for page in range(3)
    ]
    assert _paths("/api/sessions") == [
        f"/api/sessions?sort=createdAt&itemsPerPage=2&page={page}" for page in range(2)
    ]


@pytest.mark.parametrize("flag", ("isMissing", "isInvalid"))
def test_missing_items_are_unknown(world: _World, url: str, flag: str) -> None:
    world.items = {"books": [_item(1, **{flag: True}), _item(2, **{flag: True})]}
    world.sessions = [_session(2)]

    targets = _targets(url)

    assert [target.watched for target in targets.values()] == [None, None]
    assert [target.items[0].watched for target in targets.values()] == [None, None]


@pytest.mark.parametrize(
    "path", ("/api/libraries", "/api/users/disabled", "/api/users", "/api/sessions")
)
def test_an_unreadable_account_fails_the_snapshot(world: _World, url: str, path: str) -> None:
    world.failing = (path,)

    with pytest.raises(OSError):
        _adapter(url).snapshot()


@pytest.mark.parametrize("name", ("items", "sessions"))
def test_paging_changes_and_duplicates_fail(
    world: _World, url: str, monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    monkeypatch.setattr(_audiobookshelf, "_ITEM_PAGE_SIZE", 1)
    monkeypatch.setattr(_audiobookshelf, "_SESSION_PAGE_SIZE", 1)
    world.sessions = [_session(1, "1"), _session(1, "2")]
    world.drift = {name: 1}

    with pytest.raises(ValueError, match="changed"):
        _adapter(url).snapshot()

    world.drift = {}
    rows = world.items["books"] if name == "items" else world.sessions
    rows[1] = copy.deepcopy(rows[0])

    with pytest.raises(ValueError, match="duplicate"):
        _adapter(url).snapshot()


@pytest.mark.parametrize("repeated", ("library", "media", "user"))
def test_a_duplicate_id_fails_the_snapshot(world: _World, url: str, repeated: str) -> None:
    if repeated == "library":
        world.libraries.append(world.libraries[0])
    elif repeated == "media":
        world.items["books"][1]["media"]["id"] = "media-1"
    else:
        world.repeated_user = True

    with pytest.raises(ValueError, match="duplicate"):
        _adapter(url).snapshot()


def test_probe_names_a_non_admin_key(world: _World, url: str) -> None:
    assert _adapter(url).probe() == ProbeResult(True, "Audiobookshelf responded")
    world.account_type = "root"
    assert _adapter(url).probe().ok
    world.account_type = "user"
    assert _adapter(url).probe() == ProbeResult(
        False, "the API key must belong to an administrator"
    )


def test_only_get_requests_are_sent(world: _World, url: str) -> None:
    adapter = _adapter(url)
    adapter.probe()
    adapter.snapshot()

    assert {method for method, _, _ in _Handler.calls} == {"GET"}
    assert {authorization for _, _, authorization in _Handler.calls} == {"Bearer controlled-secret"}


class _RedirectHandler(QuietHandler):
    calls = 0

    def do_GET(self) -> None:
        type(self).calls += 1
        self.send_response(HTTPStatus.FOUND)
        self.send_header("Location", "/credential-target")
        self.end_headers()


def _snapshot_through_the_host(tmp_path: Path, address: str) -> None:
    """Expect the host to fail the snapshot of a server at ``address``."""

    database = tmp_path / "library.db"
    migrate(database)
    engine = create_library_engine(database)
    service = MediaServerService(
        _registry(),
        PluginInstanceStore(engine, kind="media-server"),
        WriteCoordinator(),
        channel=InProcessPluginChannel(),
    )
    service.add(
        PluginInstance(
            None,
            "shelf",
            "Shelf",
            "org.solarr.audiobookshelf",
            1,
            {"base_url": address, "api_key": _SECRET},
        )
    )
    with pytest.raises(RuntimeError, match="^media server snapshot failed$"):
        service.snapshot("shelf")
    engine.dispose()


def test_key_is_redacted_and_never_follows_a_redirect(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    _RedirectHandler.calls = 0
    with serve(_RedirectHandler) as address:
        assert _adapter(address).probe() == ProbeResult(False, "Audiobookshelf probe failed")
        assert _RedirectHandler.calls == 1
        with caplog.at_level(logging.DEBUG):
            _snapshot_through_the_host(tmp_path, address)

    assert _RedirectHandler.calls == 2
    assert "Shelf" in caplog.text and _SECRET not in caplog.text


@pytest.mark.parametrize("api_key", ("bad\nkey", "bad\x7fkey", "kéy"))
def test_a_key_that_cannot_be_sent_is_refused_without_repeating_it(api_key: str) -> None:
    with pytest.raises(ConfigurationError) as caught:
        _adapter("http://example.invalid", api_key)

    assert str(caught.value) == "Audiobookshelf API key contains characters that cannot be sent"


def test_time_limit_counts_session_pages_and_accounts(
    world: _World, url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Fourteen session pages at 50 ms each outlast the 0.5 s base.
    monkeypatch.setattr(_audiobookshelf, "_SESSION_PAGE_SIZE", 1)
    monkeypatch.setattr(_audiobookshelf, "_SCAN_BASE_TIMEOUT", 0.5)
    monkeypatch.setattr(_audiobookshelf, "_SCAN_PAGE_ALLOWANCE", 0.3)
    world.sessions = [_session(1, str(row)) for row in range(14)]
    world.delay = 0.05

    assert _adapter(url).snapshot().user_ids == ("root", "disabled")

    monkeypatch.setattr(_audiobookshelf, "_SCAN_TIMEOUT_LIMIT", 0.5)
    with pytest.raises(OSError):
        _adapter(url).snapshot()
