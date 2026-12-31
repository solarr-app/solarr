"""Changed title folders reach the media servers that asked for them."""

from __future__ import annotations

import json
import logging
from collections.abc import Iterator, Mapping
from functools import partial
from http import HTTPStatus
from pathlib import Path
from threading import Event
from typing import ClassVar, override

import pytest

from solarr.builtins.audiobookshelf import definition as audiobookshelf
from solarr.builtins.jellyfin import definition as jellyfin
from solarr.events import EventBus, ItemFileChanged
from solarr.host import WriteCoordinator
from solarr.library.media_server_updates import MediaServerUpdates
from solarr.media import LibraryTarget
from solarr.plugins.channel import InProcessPluginChannel
from solarr.plugins.media_servers import MediaServerService
from solarr.plugins.registry import ActivationError, ConfigurationError, PluginRegistry
from solarr.storage.database import create_library_engine, migrate
from solarr.storage.plugins import PluginInstance, PluginInstanceStore
from solarr_plugin_api import (
    MEDIA_SERVER_KIND,
    LibraryUpdatingMediaServer,
    MediaServer,
    MediaServerDefinition,
)

from .conftest import QuietHandler, serve, wait_for
from .test_audiobook_import import (  # noqa: F401 -- the lower-case names are fixtures
    HEADERS,
    Book,
    _restarted,
    book,
    dispatched,
    edition_runtime,
    probe,
    transfer,
)

_KEY = "controlled-secret"
_fast = partial(MediaServerUpdates, quiet=0.05, longest=0.3, retry=0.05)


class _Server(QuietHandler):
    calls: ClassVar[list[tuple[str, str, object]]]
    credentials: ClassVar[set[str | None]]
    libraries: ClassVar[list[dict[str, object]]]
    tasks: ClassVar[list[dict[str, object]]]
    status: ClassVar[HTTPStatus]

    def do_GET(self) -> None:
        type(self).calls.append(("GET", self.path, None))
        answers: dict[str, object] = {
            "/api/libraries": {"libraries": type(self).libraries},
            "/api/tasks": {"tasks": type(self).tasks},
        }
        self._answer(HTTPStatus.OK, json.dumps(answers[self.path]).encode())

    def do_POST(self) -> None:
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        type(self).calls.append(("POST", self.path, json.loads(body) if body else None))
        type(self).credentials.add(self.headers.get("Authorization"))
        self._answer(type(self).status, b"" if type(self).status == 204 else b"OK")

    def _answer(self, status: HTTPStatus, body: bytes) -> None:
        self.send_response(status)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    @classmethod
    def posted(cls) -> list[tuple[str, object]]:
        return [(path, body) for method, path, body in cls.calls if method == "POST"]


@pytest.fixture
def url() -> Iterator[str]:
    _Server.calls = []
    _Server.credentials = set()
    _Server.tasks = []
    _Server.status = HTTPStatus.OK
    _Server.libraries = [
        {"id": "books", "mediaType": "book", "folders": [{"fullPath": "/data/books"}]},
        {"id": "more", "mediaType": "book", "folders": [{"fullPath": "/data/books-more"}]},
        {"id": "shows", "mediaType": "podcast", "folders": [{"fullPath": "/data/shows"}]},
    ]
    with serve(_Server) as address:
        yield address


def _adapter(
    definition: MediaServerDefinition, url: str, **configuration: str
) -> LibraryUpdatingMediaServer:
    registry: PluginRegistry[MediaServer] = PluginRegistry(
        {definition.manifest.plugin_id: definition}, ()
    )
    adapter, _ = registry.activate(
        definition.manifest.plugin_id, 1, {"base_url": url, "api_key": _KEY, **configuration}
    )
    assert isinstance(adapter, LibraryUpdatingMediaServer)
    return adapter


@pytest.mark.parametrize("definition", (jellyfin, audiobookshelf))
def test_a_connection_updates_nothing_until_asked_to(
    definition: MediaServerDefinition, url: str
) -> None:
    assert _adapter(definition, url).update_library(("/data/movies/Heat",)) == ()
    assert _adapter(definition, url, update_library="yes").update_library(()) == ()
    assert _Server.calls == []


def test_jellyfin_is_told_every_folder_at_once(url: str) -> None:
    _Server.status = HTTPStatus.NO_CONTENT

    assert (
        _adapter(jellyfin, url, update_library="yes").update_library(("/a/Heat", "/a/Dune")) == ()
    )

    assert _Server.posted() == [
        (
            "/Library/Media/Updated",
            {
                "Updates": [
                    {"Path": "/a/Heat", "UpdateType": "Modified"},
                    {"Path": "/a/Dune", "UpdateType": "Modified"},
                ]
            },
        )
    ]
    assert _Server.credentials == {f'MediaBrowser Token="{_KEY}"'}


@pytest.mark.parametrize(
    ("map_to", "expected"),
    (
        ("/media/", ["/media/tv/Dark", "/database/Heat"]),
        ("D:\\Media", ["D:\\Media\\tv\\Dark", "/database/Heat"]),
        ("D:\\", ["D:\\tv\\Dark", "/database/Heat"]),
        ("/", ["/tv/Dark", "/database/Heat"]),
    ),
)
def test_jellyfin_gets_folders_as_it_sees_them(url: str, map_to: str, expected: list[str]) -> None:
    adapter = _adapter(jellyfin, url, update_library="yes", map_from="/data/", map_to=map_to)

    adapter.update_library(("/data/tv/Dark", "/database/Heat"))

    [(_, body)] = _Server.posted()
    assert isinstance(body, dict)
    assert [update["Path"] for update in body["Updates"]] == expected


def test_half_a_folder_mapping_is_refused(url: str) -> None:
    with pytest.raises(ConfigurationError, match="folder in Solarr and in Jellyfin"):
        _adapter(jellyfin, url, map_from="/data")


def test_a_refused_update_is_an_error(url: str) -> None:
    _Server.status = HTTPStatus.UNAUTHORIZED

    with pytest.raises(OSError):
        _adapter(jellyfin, url, update_library="yes").update_library(("/a/Heat",))


@pytest.mark.parametrize(
    ("paths", "scanned"),
    (
        (("/data/books/Dune",), ["books"]),
        (("/elsewhere/Dune",), ["books", "more"]),
        (("/data/books/Dune", "/elsewhere/Dune"), ["books", "more"]),
    ),
)
def test_audiobookshelf_scans_the_library_holding_the_book(
    url: str, paths: tuple[str, ...], scanned: list[str]
) -> None:
    assert _adapter(audiobookshelf, url, update_library="yes").update_library(paths) == ()

    assert _Server.posted() == [(f"/api/libraries/{key}/scan", None) for key in scanned]
    assert _Server.credentials == {f"Bearer {_KEY}"}


@pytest.mark.parametrize("action", ("library-scan", "library-match-all"))
def test_audiobookshelf_returns_the_folders_of_a_library_it_is_scanning(
    url: str, action: str
) -> None:
    adapter = _adapter(audiobookshelf, url, update_library="yes")
    task: dict[str, object] = {
        "action": action,
        "isFinished": False,
        "data": {"libraryId": "books"},
    }
    _Server.tasks = [task]

    dune, other, unknown = "/data/books/Dune", "/data/books-more/Dune", "/elsewhere/Dune"
    assert adapter.update_library((dune,)) == (dune,)
    # Any library may hold it, so none is scanned while one is busy.
    assert adapter.update_library((unknown,)) == (unknown,)
    assert _Server.posted() == []

    # One library's scan does not hold up the others.
    assert adapter.update_library((dune, other)) == (dune,)
    task["isFinished"] = True
    assert adapter.update_library((dune,)) == ()
    assert [path for path, _ in _Server.posted()] == [
        "/api/libraries/more/scan",
        "/api/libraries/books/scan",
    ]


class _Servers:
    """Servers by the kinds they hold, answering from a script and then taking everything."""

    def __init__(
        self, kinds: Mapping[str, str], answers: list[tuple[str, ...] | Exception] | None = None
    ):
        self._kinds = kinds
        self._answers = answers or []
        self.calls: list[tuple[str, tuple[str, ...]]] = []

    def update_keys(self, kind: str) -> tuple[str, ...]:
        return tuple(key for key, held in self._kinds.items() if held == kind)

    def update_library(self, key: str, paths: tuple[str, ...]) -> tuple[str, ...]:
        self.calls.append((key, paths))
        answer = self._answers.pop(0) if self._answers else ()
        if isinstance(answer, Exception):
            raise answer
        return answer


def _folder(target: LibraryTarget) -> tuple[str, str] | None:
    return None if target.key == "gone" else (target.owner, f"/data/{target.key}")


def test_changes_close_together_are_one_update_for_the_servers_of_their_kind() -> None:
    servers = _Servers({"films": "movie", "books": "audiobook"})
    events = EventBus()
    updates = _fast(servers, _folder)
    updates.subscribe(events)
    for key in ("b", "a", "b", "gone"):
        events.publish(ItemFileChanged(LibraryTarget("movie", key), "item"))
    assert servers.calls == []

    wait_for(lambda: bool(servers.calls))
    updates.shutdown()
    events.publish(ItemFileChanged(LibraryTarget("movie", "late"), "item"))

    assert servers.calls == [("films", ("/data/a", "/data/b"))]


def test_a_steady_stream_of_changes_does_not_hold_an_update_back() -> None:
    servers = _Servers({"films": "movie"})
    updates = MediaServerUpdates(servers, _folder, quiet=30, longest=0.05)
    updates.submit(LibraryTarget("movie", "a"))

    wait_for(lambda: bool(servers.calls))
    updates.shutdown()


def test_a_busy_or_failing_server_is_asked_again(caplog: pytest.LogCaptureFixture) -> None:
    servers = _Servers({"films": "movie"}, [("/data/a",), ActivationError("films failed")])
    updates = _fast(servers, _folder)
    updates.submit(LibraryTarget("movie", "a"))

    wait_for(lambda: len(servers.calls) == 3)
    updates.shutdown()

    assert servers.calls == [("films", ("/data/a",))] * 3
    assert "was not updated" not in caplog.text


def test_only_the_folders_a_server_returned_are_asked_again() -> None:
    servers = _Servers({"films": "movie"}, [("/data/b", "/etc")])
    updates = _fast(servers, _folder)
    for key in ("a", "b"):
        updates.submit(LibraryTarget("movie", key))

    wait_for(lambda: len(servers.calls) == 2)
    updates.shutdown()

    assert servers.calls == [("films", ("/data/a", "/data/b")), ("films", ("/data/b",))]


def test_a_server_that_never_answers_is_given_up_on(caplog: pytest.LogCaptureFixture) -> None:
    servers = _Servers({"films": "movie"}, [ActivationError("films failed")] * 9)
    updates = _fast(servers, _folder, attempts=2)
    with caplog.at_level(logging.WARNING):
        updates.submit(LibraryTarget("movie", "a"))
        wait_for(lambda: "was not updated for 1 changed title" in caplog.text)
        updates.shutdown()

    assert len(servers.calls) == 2


def test_stopping_reports_what_was_still_gathered() -> None:
    servers = _Servers({"films": "movie"})
    updates = MediaServerUpdates(servers, _folder)
    updates.submit(LibraryTarget("movie", "a"))

    updates.shutdown()

    assert servers.calls == [("films", ("/data/a",))]


def test_stopping_asks_a_waiting_server_once_more() -> None:
    servers = _Servers({"films": "movie"}, [("/data/a",)])
    updates = _fast(servers, _folder, retry=60)
    updates.submit(LibraryTarget("movie", "a"))
    wait_for(lambda: bool(servers.calls))
    updates.submit(LibraryTarget("movie", "b"))

    updates.shutdown()

    assert servers.calls == [("films", ("/data/a",)), ("films", ("/data/a", "/data/b"))]


def test_a_title_that_cannot_be_read_does_not_lose_the_others() -> None:
    def folder(target: LibraryTarget) -> tuple[str, str] | None:
        if target.key == "bad":
            raise RuntimeError("database is locked")
        return _folder(target)

    servers = _Servers({"films": "movie"})
    updates = MediaServerUpdates(servers, folder)
    for key in ("a", "bad", "b"):
        updates.submit(LibraryTarget("movie", key))

    updates.shutdown()

    assert servers.calls == [("films", ("/data/a", "/data/b"))]


def test_a_slow_server_does_not_hold_up_the_change() -> None:
    entered, release = Event(), Event()

    class Slow(_Servers):
        @override
        def update_library(self, key: str, paths: tuple[str, ...]) -> tuple[str, ...]:
            entered.set()
            assert release.wait(5)
            return super().update_library(key, paths)

    servers = Slow({"films": "movie"})
    updates = _fast(servers, _folder)
    updates.submit(LibraryTarget("movie", "a"))
    assert entered.wait(5)

    updates.submit(LibraryTarget("movie", "b"))
    release.set()
    updates.shutdown()

    assert servers.calls == [("films", ("/data/a",)), ("films", ("/data/b",))]


def test_the_service_asks_only_running_servers_of_the_kind(tmp_path: Path, url: str) -> None:
    database = tmp_path / "library.db"
    migrate(database)
    engine = create_library_engine(database)
    service = MediaServerService(
        PluginRegistry({audiobookshelf.manifest.plugin_id: audiobookshelf}, ()),
        PluginInstanceStore(engine, kind=MEDIA_SERVER_KIND),
        WriteCoordinator(),
        channel=InProcessPluginChannel(),
    )
    service.add(
        PluginInstance(
            None,
            "shelf",
            "Shelf",
            audiobookshelf.manifest.plugin_id,
            1,
            {"base_url": url, "api_key": _KEY, "update_library": "yes"},
        )
    )

    assert service.update_keys("audiobook") == ("shelf",)
    assert service.update_keys("movie") == ()
    assert service.update_library("shelf", ("/data/books/Dune",)) == ()
    _Server.status = HTTPStatus.INTERNAL_SERVER_ERROR
    with pytest.raises(ActivationError) as caught:
        service.update_library("shelf", ("/data/books/Dune",))
    assert _KEY not in str(caught.value)
    # Removed while an update waited: nothing is left to tell.
    service.remove("shelf")
    assert service.update_library("shelf", ("/data/books/Dune",)) == ()
    engine.dispose()


@pytest.mark.parametrize("enabled", (True, False))
def test_an_import_reports_the_title_folder(
    book: Book,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
    enabled: bool,
) -> None:
    servers = _Servers({"shelf": "audiobook"})
    monkeypatch.setattr(
        MediaServerService, "update_keys", lambda _, kind: servers.update_keys(kind)
    )
    monkeypatch.setattr(
        MediaServerService,
        "update_library",
        lambda _, key, paths: servers.update_library(key, paths),
    )
    folder = str(book.folder)
    book.grab()
    if not enabled:
        book.client.put(
            "/api/v1/media-kinds/audiobook",
            headers=HEADERS,
            json={"enabled": False},
        )
    book.run()
    with _restarted(book):
        pass

    assert servers.calls == ([("shelf", (folder,))] if enabled else [])
