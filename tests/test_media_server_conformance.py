from __future__ import annotations

import json
import logging
import time
from collections.abc import Iterator, Mapping
from datetime import UTC, datetime
from http import HTTPStatus
from pathlib import Path
from typing import ClassVar
from urllib.parse import parse_qs, urlsplit

import pytest

from solarr.builtins import _jellyfin
from solarr.host import WriteCoordinator
from solarr.plugins.channel import InProcessPluginChannel
from solarr.plugins.media_servers import MediaServerService
from solarr.plugins.registry import ConfigurationError, PluginRegistry, discover_media_servers
from solarr.storage.database import create_library_engine, migrate
from solarr.storage.plugins import PluginInstance, PluginInstanceStore
from solarr_plugin_api import (
    MEDIA_SERVER_KIND,
    ActivitySnapshot,
    ConfigField,
    MediaServer,
    MediaServerDefinition,
    PluginManifest,
    ProbeResult,
)

from .conftest import QuietHandler, entry_point, serve

_SECRET = "controlled-secret"
_SERIES = "a" * 32
_SEASON = "b" * 32
_EPISODE = "c" * 32
_MOVIE = "d" * 32
_BOX_SET = "e" * 32


def _user_data(*, played: bool = False) -> dict[str, object]:
    # LastPlayedDate is intentionally omitted: Jellyfin's nullable wire value
    # may be omitted, while the other explicit zero values prove no activity.
    return {
        "Played": played,
        "PlayCount": 1 if played else 0,
        "PlaybackPositionTicks": 0,
    }


_GLOBAL: tuple[dict[str, object], ...] = (
    {
        "Id": _EPISODE,
        "Type": "Episode",
        "SeriesId": _SERIES,
        "ParentId": _SEASON,
        "ParentIndexNumber": 1,
        "IndexNumber": 1,
        "IndexNumberEnd": 2,
        "DateCreated": "2025-01-04T00:00:00Z",
        "LocationType": "FileSystem",
        "Tags": [],
    },
    {
        "Id": _MOVIE,
        "Type": "Movie",
        "DateCreated": "2025-01-03T00:00:00Z",
        "LocationType": "FileSystem",
        "ProviderIds": {"Imdb": "tt0133093", "Tmdb": "603"},
        "Tags": [],
    },
    {
        "Id": _SERIES,
        "Type": "Series",
        "DateCreated": "2025-01-01T00:00:00Z",
        "ProviderIds": {"Tvdb": "81189"},
        "Tags": [],
    },
    {
        "Id": _SEASON,
        "Type": "Season",
        "SeriesId": _SERIES,
        "ParentId": _SERIES,
        "DateCreated": "2025-01-02T00:00:00Z",
        "Tags": ["KEEP"],
    },
)


class _JellyfinHandler(QuietHandler):
    calls: ClassVar[list[tuple[str, str, str]]] = []
    mode = "ok"
    delay = 0.0

    def do_GET(self) -> None:
        time.sleep(type(self).delay)
        authorization = self.headers.get("Authorization") or ""
        type(self).calls.append(("GET", self.path, authorization))
        if self.path == "/System/Info":
            self._json({"Version": "12.1.0"})
            return
        if self.path == "/Users":
            self._json(
                [
                    {"Id": "user-one", "Policy": {"IsDisabled": False}},
                    {"Id": "user-disabled", "Policy": {"IsDisabled": True}},
                ]
            )
            return
        parsed = urlsplit(self.path)
        if parsed.path != "/Items":
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        query = parse_qs(parsed.query)
        start = int((query.get("StartIndex") or ["0"])[0])
        limit = int(query["Limit"][0])
        types = set(query["IncludeItemTypes"][0].split(","))
        items = [dict(value) for value in _GLOBAL if value["Type"] in types]
        if type(self).mode == "groups-box-sets" and query.get("CollapseBoxSetItems") != ["false"]:
            # Jellyfin 12.4 shows a box set in place of the movies it holds
            # unless the request says otherwise, whatever the server's
            # grouping options are.
            box_set: dict[str, object] = {
                "Id": _BOX_SET,
                "Type": "BoxSet",
                "LocationType": "FileSystem",
            }
            items = [box_set if item["Id"] == _MOVIE else item for item in items]
        user_id = (query.get("UserId") or [None])[0]
        if user_id is not None:
            for item in items:
                item["UserData"] = _user_data(
                    played=user_id == "user-disabled" and item["Id"] == _EPISODE
                )
        page = items[start : start + limit]
        total = len(items)
        if type(self).mode == "duplicate" and start:
            page[0] = items[0]
        if type(self).mode == "changing-total" and start:
            total += 1
        self._json({"Items": page, "TotalRecordCount": total})

    def do_POST(self) -> None:
        type(self).calls.append(("POST", self.path, self.headers.get("Authorization") or ""))
        self.send_error(HTTPStatus.METHOD_NOT_ALLOWED)

    def _json(self, value: object) -> None:
        payload = json.dumps(value).encode()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)


@pytest.fixture
def jellyfin_server() -> Iterator[str]:
    _JellyfinHandler.calls = []
    _JellyfinHandler.mode = "ok"
    _JellyfinHandler.delay = 0.0
    with serve(_JellyfinHandler) as url:
        yield url
    _JellyfinHandler.delay = 0.0


def _adapter(url: str) -> MediaServer:
    registry = _registry()
    adapter, normalized = registry.activate(
        "org.solarr.jellyfin", 1, {"base_url": url, "api_key": _SECRET}
    )
    assert normalized == {"base_url": url, "api_key": _SECRET}
    return adapter


def _registry() -> PluginRegistry[MediaServer]:
    return discover_media_servers(
        (entry_point("jellyfin", "solarr.builtins.jellyfin:definition", "solarr.media_servers"),)
    )


def test_jellyfin_snapshot_is_complete_read_only_paged_and_all_account(
    jellyfin_server: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(_jellyfin, "_PAGE_SIZE", 2)
    monkeypatch.setattr(_jellyfin, "_USER_PAGE_SIZE", 3)
    adapter = _adapter(jellyfin_server)

    assert adapter.probe() == ProbeResult(True, "Jellyfin responded")
    snapshot = adapter.snapshot()

    assert snapshot.user_ids == ("user-one", "user-disabled")
    assert {target.id for target in snapshot.targets} == {_SERIES, _MOVIE}
    series = next(target for target in snapshot.targets if target.kind == "series")
    movie = next(target for target in snapshot.targets if target.kind == "movie")
    assert [item.locator for item in series.items] == [(1, 1), (1, 2)]
    assert series.watched is True
    assert series.keep and all(item.keep for item in series.items)
    assert series.identifiers[0].namespace == "tvdb"
    assert movie.watched is False
    assert {identifier.namespace for identifier in movie.identifiers} == {"imdb", "tmdb"}
    assert all(method == "GET" for method, _path, _authorization in _JellyfinHandler.calls)
    assert all(
        authorization == 'MediaBrowser Token="controlled-secret"'
        for _method, _path, authorization in _JellyfinHandler.calls
    )
    item_calls = [
        parse_qs(urlsplit(path).query)
        for _, path, _ in _JellyfinHandler.calls
        if path.startswith("/Items?")
    ]
    count, *pages = item_calls
    assert count["Limit"] == ["0"] and "StartIndex" not in count
    global_pages = [query for query in pages if "UserId" not in query]
    user_pages = [query for query in pages if "UserId" in query]
    assert [(query["StartIndex"], query["Limit"]) for query in global_pages] == [
        (["0"], ["2"]),
        (["2"], ["2"]),
    ]
    # Seasons are left out of account sweeps, so three items fit one page.
    assert [(query["UserId"], query["StartIndex"], query["Limit"]) for query in user_pages] == [
        (["user-one"], ["0"], ["3"]),
        (["user-disabled"], ["0"], ["3"]),
    ]
    # Account sweeps need only ids and user data; the descriptive fields come
    # from the one overall sweep.
    assert all(
        query["Fields"] == ["Tags,ProviderIds,DateCreated,ParentId"] for query in global_pages
    )
    assert all("Fields" not in query for query in user_pages)
    assert all(query["EnableImages"] == ["false"] for query in pages)
    assert all(
        query["IncludeItemTypes"] == ["Movie,Series,Season,Episode"]
        for query in (count, *global_pages)
    )
    assert all(query["IncludeItemTypes"] == ["Movie,Series,Episode"] for query in user_pages)
    assert all(query["CollapseBoxSetItems"] == ["false"] for query in (count, *pages))


def test_jellyfin_reads_movies_inside_box_sets_not_the_box_sets(jellyfin_server: str) -> None:
    _JellyfinHandler.mode = "groups-box-sets"

    snapshot = _adapter(jellyfin_server).snapshot()

    assert {target.id for target in snapshot.targets} == {_SERIES, _MOVIE}
    movie = next(target for target in snapshot.targets if target.kind == "movie")
    assert movie.watched is False


def test_jellyfin_scan_budget_grows_with_accounts_and_inventory_up_to_a_ceiling() -> None:
    # A production library outran the old fixed 60 seconds: 7,705 items is 16
    # overall pages plus 8 per account; its 12 accounts reach the ceiling.
    floor = _jellyfin.scan_budget(0, 1)
    ceiling = _jellyfin.scan_budget(100_000, 100)

    assert floor == 60.0 and ceiling == 180.0
    assert floor < _jellyfin.scan_budget(7_705, 1) < _jellyfin.scan_budget(7_705, 3) < ceiling
    assert _jellyfin.scan_budget(7_705, 12) == ceiling


def test_jellyfin_slow_many_page_snapshot_completes_within_its_scaled_budget(
    jellyfin_server: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Twelve requests at 50 ms each outlast the 0.3 s base, which the old
    # fixed budget would have applied to the whole scan.
    monkeypatch.setattr(_jellyfin, "_PAGE_SIZE", 1)
    monkeypatch.setattr(_jellyfin, "_USER_PAGE_SIZE", 1)
    monkeypatch.setattr(_jellyfin, "_SCAN_BASE_TIMEOUT", 0.3)
    monkeypatch.setattr(_jellyfin, "_SCAN_PAGE_ALLOWANCE", 0.3)
    _JellyfinHandler.delay = 0.05

    snapshot = _adapter(jellyfin_server).snapshot()

    assert snapshot.user_ids == ("user-one", "user-disabled")
    assert len(_JellyfinHandler.calls) == 2 + 4 + 2 * 3


def test_jellyfin_snapshot_still_stops_at_the_budget_ceiling(
    jellyfin_server: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(_jellyfin, "_PAGE_SIZE", 1)
    monkeypatch.setattr(_jellyfin, "_USER_PAGE_SIZE", 1)
    monkeypatch.setattr(_jellyfin, "_SCAN_TIMEOUT_LIMIT", 0.3)
    _JellyfinHandler.delay = 0.05

    with pytest.raises(OSError):
        _adapter(jellyfin_server).snapshot()
    assert len(_JellyfinHandler.calls) < 2 + 4 + 2 * 3


@pytest.mark.parametrize("mode", ("duplicate", "changing-total"))
def test_jellyfin_refuses_inconsistent_pages(
    jellyfin_server: str, monkeypatch: pytest.MonkeyPatch, mode: str
) -> None:
    monkeypatch.setattr(_jellyfin, "_PAGE_SIZE", 2)
    _JellyfinHandler.mode = mode

    with pytest.raises(ValueError, match="duplicate|changed"):
        _adapter(jellyfin_server).snapshot()


def test_jellyfin_missing_user_data_is_unknown_but_omitted_null_date_is_unwatched() -> None:
    assert _jellyfin._user_activity(None) is None
    assert _jellyfin._user_activity({"UserData": _user_data()}) is False
    assert _jellyfin._user_activity({"UserData": {"Played": False}}) is None
    for invalid_date in ("not-a-date", "2025-01-01T00:00:00", ""):
        data = _user_data()
        data["LastPlayedDate"] = invalid_date
        assert _jellyfin._user_activity({"UserData": data}) is None


def test_jellyfin_virtual_members_are_unknown_without_forging_a_keep_tag() -> None:
    movie = dict(_GLOBAL[1])
    movie["LocationType"] = "Virtual"
    series = dict(_GLOBAL[2])
    series.pop("DateCreated")
    global_items = {
        str(value["Id"]): value for value in (dict(_GLOBAL[0]), movie, series, dict(_GLOBAL[3]))
    }
    per_user: dict[str, dict[str, dict[str, object]]] = {
        user_id: {item_id: {"Id": item_id, "UserData": _user_data()} for item_id in global_items}
        for user_id in ("user-one", "user-disabled")
    }

    snapshot = _jellyfin._snapshot(("user-one", "user-disabled"), global_items, per_user)

    movie_target = next(target for target in snapshot.targets if target.kind == "movie")
    series_target = next(target for target in snapshot.targets if target.kind == "series")
    assert movie_target.watched is None
    assert not movie_target.keep
    assert series_target.added is None


def test_jellyfin_refuses_conflicting_provider_ids_in_one_namespace() -> None:
    movie = dict(_GLOBAL[1])
    movie["ProviderIds"] = {"TMDB": "603", "tmdb": "604"}
    per_user: dict[str, dict[str, dict[str, object]]] = {
        "user-one": {
            _MOVIE: {"Id": _MOVIE, "UserData": _user_data()},
        }
    }

    with pytest.raises(ValueError, match="identifier namespaces must be unique"):
        _jellyfin._snapshot(("user-one",), {_MOVIE: movie}, per_user)


@pytest.mark.parametrize("api_key", ('bad"key', "bad\\key", "bad\nkey"))
def test_jellyfin_rejects_unsafe_authorization_values(api_key: str) -> None:
    registry = _registry()

    with pytest.raises(ConfigurationError, match="quoted-header control characters"):
        registry.activate(
            "org.solarr.jellyfin",
            1,
            {"base_url": "http://example.invalid", "api_key": api_key},
        )


class _RedirectHandler(QuietHandler):
    calls = 0

    def do_GET(self) -> None:
        type(self).calls += 1
        self.send_response(HTTPStatus.FOUND)
        self.send_header("Location", "/credential-target")
        self.end_headers()


def test_jellyfin_never_follows_a_credentialed_redirect() -> None:
    _RedirectHandler.calls = 0
    with serve(_RedirectHandler) as url:
        result = _adapter(url).probe()

    assert result == ProbeResult(False, "Jellyfin probe failed")
    assert _RedirectHandler.calls == 1


class _FailingMediaServer:
    def __init__(self, configuration: Mapping[str, str]) -> None:
        self._secret = configuration["api_key"]

    def probe(self) -> ProbeResult:
        return ProbeResult(True, "ok")

    def snapshot(self) -> ActivitySnapshot:
        raise TimeoutError(self._secret)


def _failing_factory(configuration: Mapping[str, str]) -> MediaServer:
    return _FailingMediaServer(configuration)


def test_media_server_service_sanitizes_failures_and_stamps_secret_configuration(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    definition = MediaServerDefinition(
        PluginManifest(
            "example.failing.media-server",
            1,
            "1.0.0",
            1,
            frozenset({"probe", "activity"}),
            (
                ConfigField("base_url"),
                ConfigField("api_key", secret=True, destination_fields=("base_url",)),
            ),
            kind=MEDIA_SERVER_KIND,
        ),
        _failing_factory,
    )
    database = tmp_path / "library.db"
    migrate(database)
    engine = create_library_engine(database)
    store = PluginInstanceStore(engine, kind=MEDIA_SERVER_KIND)
    service = MediaServerService(
        PluginRegistry({definition.manifest.plugin_id: definition}, ()),
        store,
        WriteCoordinator(),
        channel=InProcessPluginChannel(),
    )
    instance = PluginInstance(
        None,
        "jellyfin",
        "Jellyfin",
        definition.manifest.plugin_id,
        1,
        {"base_url": "http://example.invalid", "api_key": _SECRET},
    )
    service.add(instance)
    first = service.identity("jellyfin")

    with (
        caplog.at_level(logging.WARNING, logger="solarr.plugins.media_servers"),
        pytest.raises(RuntimeError, match="^media server snapshot failed$") as caught,
    ):
        service.snapshot("jellyfin")
    assert _SECRET not in str(caught.value)
    # The log keeps the cause the receipt hides, without the secret in it.
    assert [record.getMessage() for record in caplog.records] == [
        "media server 'Jellyfin' snapshot failed: TimeoutError: ********"
    ]
    service.replace(
        PluginInstance(
            store.get("jellyfin").id,
            "jellyfin",
            "Jellyfin",
            definition.manifest.plugin_id,
            1,
            {"base_url": "http://example.invalid", "api_key": "changed-secret"},
        )
    )
    assert service.identity("jellyfin") != first
    engine.dispose()


def test_jellyfin_merges_two_files_of_one_episode_into_one_member() -> None:
    # A household keeping two releases of an episode: Jellyfin lists each file
    # as an episode at the same locator. One copy also spans E01-E02.
    second = "0" * 32
    copy = dict(_GLOBAL[0])
    copy.update(
        {"Id": second, "IndexNumberEnd": None, "DateCreated": "2025-02-01T00:00:00Z"},
    )
    copy["Tags"] = ["keep"]
    global_items = {str(value["Id"]): dict(value) for value in (*_GLOBAL, copy)}
    global_items[_SEASON]["Tags"] = []
    played = {_EPISODE: False, second: True, _SERIES: False, _MOVIE: False, _SEASON: False}
    per_user: dict[str, dict[str, dict[str, object]]] = {
        "user-one": {
            item_id: {"Id": item_id, "UserData": _user_data(played=played[item_id])}
            for item_id in global_items
        }
    }

    snapshot = _jellyfin._snapshot(("user-one",), global_items, per_user)

    series = next(target for target in snapshot.targets if target.kind == "series")
    assert [(item.locator, item.id) for item in series.items] == [
        ((1, 1), second),
        ((1, 2), _EPISODE),
    ]
    first_member = series.items[0]
    assert first_member.watched is True
    assert first_member.keep
    assert first_member.added == datetime(2025, 2, 1, tzinfo=UTC)
    assert series.items[1].watched is False and not series.items[1].keep


def test_jellyfin_merged_copies_stay_unknown_when_any_copy_is() -> None:
    first = _jellyfin.ActivityItem("b", (1, 1), False, datetime(2025, 1, 1, tzinfo=UTC))
    unknown = _jellyfin.ActivityItem("a", (1, 1), None, None)

    merged = _jellyfin._merge_copies([first, unknown])

    assert merged == _jellyfin.ActivityItem("a", (1, 1), None, None)
