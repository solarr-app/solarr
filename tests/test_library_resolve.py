"""Operator library resolution endpoints and bulk operator status snapshot."""

from __future__ import annotations

from collections.abc import Generator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from datetime import date
from pathlib import Path
from typing import Any, cast

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from solarr.accounts.service import RequestAllowance
from solarr.api.app import create_app
from solarr.api.kernel import Runtime
from solarr.files.records import ItemFile
from solarr.media import LibraryTarget
from solarr.media.presentation import presented_items
from solarr.plugins.channel import InProcessPluginChannel
from solarr.plugins.registry import (
    HostPlugins,
    discover_download_clients,
    discover_indexers,
    discover_metadata_providers,
)
from solarr.queue import AcquisitionRecord, AcquisitionState
from solarr.requests.status import OperatorTargetState
from solarr_plugin_api import (
    METADATA_PROVIDER_KIND,
    EpisodeMetadata,
    MetadataBridgeResult,
    MetadataCandidate,
    MetadataIdentifier,
    MetadataKind,
    MetadataLookup,
    MetadataProviderDefinition,
    MetadataQuery,
    MetadataResult,
    PluginManifest,
    ProbeResult,
)

from .conftest import enable_audiobooks, enable_requests, entry_point

HEADERS = {"X-Api-Key": "api-secret"}
ORIGIN = {"Origin": "http://testserver"}
PASSWORD = "correct horse battery"
OLD = date(2001, 1, 1)
FUTURE = date(2999, 1, 1)


@dataclass
class _StubState:
    tmdb_movies: dict[MetadataIdentifier, MetadataResult] = field(default_factory=dict)
    tmdb_bridges: dict[MetadataIdentifier, MetadataBridgeResult] = field(default_factory=dict)
    tvdb_series: dict[MetadataIdentifier, MetadataResult] = field(default_factory=dict)
    audible_books: dict[MetadataIdentifier, MetadataResult] = field(default_factory=dict)
    tmdb_failure: Exception | None = None
    tmdb_bridge_failure: Exception | None = None
    tvdb_failure: Exception | None = None
    tmdb_lookups: list[MetadataIdentifier] = field(default_factory=list)
    tmdb_bridge_calls: list[MetadataIdentifier] = field(default_factory=list)
    tvdb_lookups: list[MetadataIdentifier] = field(default_factory=list)
    audible_lookups: list[MetadataIdentifier] = field(default_factory=list)

    def reset(self) -> None:
        vars(self).update(vars(_StubState()))

    def clear_calls(self) -> None:
        self.tmdb_lookups.clear()
        self.tmdb_bridge_calls.clear()
        self.tvdb_lookups.clear()
        self.audible_lookups.clear()


STUB = _StubState()


class _TmdbStub:
    def __init__(self, configuration: Mapping[str, str]) -> None:
        del configuration

    def probe(self) -> ProbeResult:
        return ProbeResult(True, "tmdb stub")

    def search(self, request: MetadataQuery) -> tuple[MetadataCandidate, ...]:
        del request
        return ()

    def lookup(self, request: MetadataLookup) -> MetadataResult | None:
        STUB.tmdb_lookups.append(request.identifier)
        if STUB.tmdb_failure is not None:
            raise STUB.tmdb_failure
        if request.kind is not MetadataKind.MOVIE:
            return None
        return STUB.tmdb_movies.get(request.identifier)

    def bridge_identifier(self, request: MetadataLookup) -> MetadataBridgeResult | None:
        STUB.tmdb_bridge_calls.append(request.identifier)
        if STUB.tmdb_bridge_failure is not None:
            raise STUB.tmdb_bridge_failure
        if request.kind is not MetadataKind.SERIES or request.identifier.namespace != "tmdb":
            return None
        return STUB.tmdb_bridges.get(request.identifier)


class _TvdbStub:
    def __init__(self, configuration: Mapping[str, str]) -> None:
        del configuration

    def probe(self) -> ProbeResult:
        return ProbeResult(True, "tvdb stub")

    def search(self, request: MetadataQuery) -> tuple[MetadataCandidate, ...]:
        del request
        return ()

    def lookup(self, request: MetadataLookup) -> MetadataResult | None:
        STUB.tvdb_lookups.append(request.identifier)
        if STUB.tvdb_failure is not None:
            raise STUB.tvdb_failure
        if request.kind is not MetadataKind.SERIES:
            return None
        return STUB.tvdb_series.get(request.identifier)


class _AudibleStub:
    def __init__(self, configuration: Mapping[str, str]) -> None:
        del configuration

    def probe(self) -> ProbeResult:
        return ProbeResult(True, "audible stub")

    def search(self, request: MetadataQuery) -> tuple[MetadataCandidate, ...]:
        del request
        return ()

    def lookup(self, request: MetadataLookup) -> MetadataResult | None:
        STUB.audible_lookups.append(request.identifier)
        if request.kind is not MetadataKind.AUDIOBOOK:
            return None
        return STUB.audible_books.get(request.identifier)


tmdb_definition = MetadataProviderDefinition(
    PluginManifest(
        "test.resolve-tmdb",
        1,
        "1.0.0",
        1,
        frozenset({"probe", "search", "lookup", "movie", "tmdb", "bridge:series"}),
        (),
        kind=METADATA_PROVIDER_KIND,
    ),
    _TmdbStub,
)

tvdb_definition = MetadataProviderDefinition(
    PluginManifest(
        "test.resolve-tvdb",
        1,
        "1.0.0",
        1,
        frozenset({"probe", "search", "lookup", "series", "tvdb"}),
        (),
        kind=METADATA_PROVIDER_KIND,
    ),
    _TvdbStub,
)

audible_definition = MetadataProviderDefinition(
    PluginManifest(
        "test.resolve-audible",
        1,
        "1.0.0",
        1,
        frozenset({"probe", "search", "lookup", "audiobook", "audible"}),
        (),
        kind=METADATA_PROVIDER_KIND,
    ),
    _AudibleStub,
)


def _movie(
    tmdb_id: str, title: str = "Movie", *, year: int = 2020, release: date = OLD
) -> MetadataResult:
    return MetadataResult(
        MetadataKind.MOVIE,
        title,
        (MetadataIdentifier("tmdb", tmdb_id),),
        year=year,
        digital_release=release,
    )


def _series(
    tvdb_id: str,
    title: str = "Show",
    seasons: Mapping[int, tuple[date, ...]] | None = None,
    *,
    year: int = 2020,
) -> MetadataResult:
    catalog = seasons or {1: (OLD, OLD)}
    return MetadataResult(
        MetadataKind.SERIES,
        title,
        (MetadataIdentifier("tvdb", tvdb_id),),
        year=year,
        episodes=tuple(
            EpisodeMetadata(
                MetadataIdentifier("tvdb", str(int(tvdb_id) * 1000 + season * 100 + number)),
                season,
                number,
                f"Episode {number}",
                aired,
            )
            for season, dates in catalog.items()
            for number, aired in enumerate(dates, 1)
        ),
    )


def _book(asin: str = "us:B000000001", title: str = "Book") -> MetadataResult:
    return MetadataResult(
        MetadataKind.AUDIOBOOK,
        title,
        (MetadataIdentifier("audible", asin),),
        year=2020,
        release_date=OLD,
    )


def _as(token: str) -> dict[str, str]:
    return {**ORIGIN, "Cookie": f"solarr_session={token}"}


@dataclass
class _Host:
    client: TestClient
    runtime: Runtime
    admin_token: str
    editor_token: str
    viewer_token: str
    requester_token: str

    def add(self, result: MetadataResult, *, monitored: bool = True) -> LibraryTarget:
        identifier = result.identifiers[0]
        if result.kind is MetadataKind.MOVIE:
            STUB.tmdb_movies[identifier] = result
            profile = "web"
        elif result.kind is MetadataKind.SERIES:
            STUB.tvdb_series[identifier] = result
            profile = "web"
        else:
            STUB.audible_books[identifier] = result
            profile = next(p.key for p in self.runtime.profiles.list() if p.domain == "audiobook")
        return self.runtime.discovery.add(
            result.kind.value,
            identifier,
            root_folder_key="/library",
            profile_key=profile,
            monitored=monitored,
        ).target

    def items(self, target: LibraryTarget) -> dict[str, str]:
        module = self.runtime.media_types.module_for(target.owner, target.key)
        return {entry.label: entry.item.key for entry in presented_items(module, target)}

    def has_file(self, target: LibraryTarget, label: str) -> None:
        key = self.items(target)[label]
        self.runtime.item_files.record(
            ItemFile(None, target, key, f"/library/{target.key}/{key}.mkv", "webdl-1080p", size=1)
        )


@contextmanager
def _running(tmp_path: Path) -> Generator[_Host]:
    STUB.reset()
    enable_audiobooks(tmp_path / "library.db")
    enable_requests(tmp_path / "library.db")
    plugins = HostPlugins(
        metadata_providers=discover_metadata_providers(
            (
                entry_point(
                    "resolve-tmdb", f"{__name__}:tmdb_definition", "solarr.metadata_providers"
                ),
                entry_point(
                    "resolve-tvdb", f"{__name__}:tvdb_definition", "solarr.metadata_providers"
                ),
                entry_point(
                    "resolve-audible", f"{__name__}:audible_definition", "solarr.metadata_providers"
                ),
            )
        ),
        indexers=discover_indexers(
            (
                entry_point(
                    "pipeline-indexer",
                    "tests.fake_pipeline_plugins:indexer_definition",
                    "solarr.indexers",
                ),
            )
        ),
        download_clients=discover_download_clients(
            (
                entry_point(
                    "pipeline-client",
                    "tests.fake_pipeline_plugins:download_client_definition",
                    "solarr.download_clients",
                ),
            )
        ),
        channel=InProcessPluginChannel(),
    )
    app = create_app(tmp_path / "library.db", "api-secret", plugins=plugins)
    with TestClient(app) as client:
        runtime = cast(Runtime, cast(Any, client.app).state.runtime)
        for path, body in (
            (
                "/api/v1/quality-profiles",
                {"key": "web", "name": "Web", "groups": [["webdl-1080p"]]},
            ),
            ("/api/v1/root-folders", {"path": "/library"}),
            (
                "/api/v1/metadata-providers",
                {
                    "key": "tmdb",
                    "name": "TMDB",
                    "plugin_id": "test.resolve-tmdb",
                    "configuration": {},
                },
            ),
            (
                "/api/v1/metadata-providers",
                {
                    "key": "tvdb",
                    "name": "TVDB",
                    "plugin_id": "test.resolve-tvdb",
                    "configuration": {},
                },
            ),
            (
                "/api/v1/metadata-providers",
                {
                    "key": "audible",
                    "name": "Audible",
                    "plugin_id": "test.resolve-audible",
                    "configuration": {},
                },
            ),
        ):
            answer = client.post(path, headers=HEADERS, json=body)
            assert answer.status_code in (200, 201), answer.text

        admin = runtime.accounts.create("admin", PASSWORD, "admin")
        editor = runtime.accounts.create("editor", PASSWORD, "editor")
        viewer = runtime.accounts.create("viewer", PASSWORD, "viewer")
        requester = runtime.accounts.create(
            "requester",
            PASSWORD,
            "requester",
            requests=[
                RequestAllowance("movie", True, None),
                RequestAllowance("series", True, None),
            ],
        )
        yield _Host(
            client=client,
            runtime=runtime,
            admin_token=runtime.accounts.open_session(admin.id),
            editor_token=runtime.accounts.open_session(editor.id),
            viewer_token=runtime.accounts.open_session(viewer.id),
            requester_token=runtime.accounts.open_session(requester.id),
        )


@pytest.fixture
def host(tmp_path: Path, any_root_folder: None) -> Generator[_Host]:
    with _running(tmp_path) as started:
        yield started


def _live_download(target: LibraryTarget, item_keys: tuple[str, ...]) -> AcquisitionRecord:
    return AcquisitionRecord(
        id="acq-1",
        target=target,
        item_keys=item_keys,
        state=AcquisitionState.GRABBED,
        query="test",
        message="downloading",
    )


@dataclass(frozen=True)
class _FakeSearch:
    target: LibraryTarget
    item_keys: tuple[str, ...]


def test_operator_states_precedence_missing_details_zero_files_and_single_reading(
    host: _Host, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert host.runtime.request_status.operator_states(()) == {}

    monitored_empty = host.add(_movie("1", "Monitored Empty"), monitored=True)
    unmonitored_empty = host.add(_movie("2", "Unmonitored Empty"), monitored=False)
    missing_details = host.add(_movie("3", "Missing Details"), monitored=True)
    partly = host.add(_series("10", "Partly", {1: (OLD, OLD)}))
    host.has_file(partly, "S01E01")
    so_far = host.add(_series("11", "So Far", {1: (OLD,), 2: (FUTURE,)}))
    host.has_file(so_far, "S01E01")
    searching = host.add(_series("12", "Searching", {1: (OLD, OLD)}))
    host.has_file(searching, "S01E01")
    downloading = host.add(_series("13", "Downloading", {1: (OLD, OLD)}))
    host.has_file(downloading, "S01E01")
    removing = host.add(_movie("4", "Removing"), monitored=True)
    host.has_file(removing, "Removing")
    complete_unmonitored = host.add(_movie("5", "Complete Unmonitored"), monitored=False)
    host.has_file(complete_unmonitored, "Complete Unmonitored")

    searching_key = host.items(searching)["S01E02"]
    downloading_key = host.items(downloading)["S01E02"]
    live = [_live_download(downloading, (downloading_key,)), _live_download(removing, ("x",))]
    active_searches = [
        _FakeSearch(searching, (searching_key,)),
        _FakeSearch(downloading, (downloading_key,)),
    ]

    orig_all_details = host.runtime.details.all_details
    reads = 0

    def counting_all_details() -> Mapping[LibraryTarget, Any]:
        nonlocal reads
        reads += 1
        data = dict(orig_all_details())
        data.pop(missing_details, None)
        return data

    monkeypatch.setattr(host.runtime.details, "all_details", counting_all_details)
    monkeypatch.setattr(host.runtime.request_status, "_live", lambda: live)
    monkeypatch.setattr(host.runtime.request_status, "_searches", lambda: active_searches)

    states = host.runtime.request_status.operator_states(
        (
            monitored_empty,
            unmonitored_empty,
            missing_details,
            partly,
            so_far,
            searching,
            downloading,
            removing,
            complete_unmonitored,
        ),
        removing=(removing,),
    )

    assert reads == 1
    assert states[monitored_empty] == OperatorTargetState("monitored", False, 0, 1)
    assert states[unmonitored_empty] == OperatorTargetState("unmonitored", False, 0, 1)
    assert states[missing_details] == OperatorTargetState("monitored", False, 0, 1)
    assert states[partly] == OperatorTargetState("partly_available", False, 1, 2)
    assert states[so_far] == OperatorTargetState("available", True, 1, 2)
    assert states[searching] == OperatorTargetState("searching", False, 1, 2)
    assert states[downloading] == OperatorTargetState("downloading", False, 1, 2)
    assert states[removing].status == "removing"
    assert states[complete_unmonitored] == OperatorTargetState("available", False, 1, 1)


def test_resolve_bridged_series_and_per_part_refusals(host: _Host) -> None:
    tmdb_id = MetadataIdentifier("tmdb", "1396")
    tvdb_id = MetadataIdentifier("tvdb", "81189")
    held_show = _series("81189", "Breaking Bad", {1: (OLD, OLD)})
    target = host.add(held_show)
    # Provider now also lists season 99 which is absent from the held catalog.
    STUB.tvdb_series[tvdb_id] = _series("81189", "Breaking Bad", {1: (OLD, OLD), 99: (OLD,)})
    STUB.tmdb_bridges[tmdb_id] = MetadataBridgeResult("Breaking Bad", (tmdb_id, tvdb_id), year=2008)

    answer = host.client.get(
        "/api/v1/library/resolve?kind=series&namespace=tmdb&value=1396",
        headers=_as(host.admin_token),
    )
    assert answer.status_code == 200, answer.text
    assert answer.json() == {
        "target": f"{target.owner}/{target.key}",
        "native": {"namespace": "tvdb", "value": "81189"},
        "addable": True,
        "unavailable_reason": None,
        "refused_parts": ["season-99"],
    }


def test_resolve_unheld_bridged_series_returns_native_and_addable(host: _Host) -> None:
    tmdb_id = MetadataIdentifier("tmdb", "1399")
    tvdb_id = MetadataIdentifier("tvdb", "121361")
    STUB.tvdb_series[tvdb_id] = _series("121361", "Thrones", {1: (OLD,)})
    STUB.tmdb_bridges[tmdb_id] = MetadataBridgeResult("Thrones", (tmdb_id, tvdb_id), year=2011)

    answer = host.client.get(
        "/api/v1/library/resolve?kind=series&namespace=tmdb&value=1399",
        headers=_as(host.editor_token),
    )
    assert answer.status_code == 200, answer.text
    assert answer.json() == {
        "target": None,
        "native": {"namespace": "tvdb", "value": "121361"},
        "addable": True,
        "unavailable_reason": None,
        "refused_parts": [],
    }


def test_resolve_unavailable_reasons_and_source_unavailable(
    host: _Host, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Unbridged: no bridge returned
    unbridged = host.client.get(
        "/api/v1/library/resolve?kind=series&namespace=tmdb&value=404",
        headers=HEADERS,
    )
    assert unbridged.status_code == 200
    assert unbridged.json() == {
        "target": None,
        "native": None,
        "addable": False,
        "unavailable_reason": "unbridged",
        "refused_parts": [],
    }

    # Ambiguous: two held movies sharing tmdb id
    _ = host.add(_movie("10", "First", year=2020))
    _ = host.add(_movie("11", "Second", year=2020))
    STUB.tmdb_movies[MetadataIdentifier("tmdb", "10")] = MetadataResult(
        MetadataKind.MOVIE,
        "Both",
        (MetadataIdentifier("tmdb", "10"), MetadataIdentifier("tmdb", "11")),
        year=2020,
        digital_release=OLD,
    )
    ambiguous = host.client.get(
        "/api/v1/library/resolve?kind=movie&namespace=tmdb&value=10",
        headers=HEADERS,
    )
    assert ambiguous.status_code == 200
    assert ambiguous.json() == {
        "target": None,
        "native": {"namespace": "tmdb", "value": "10"},
        "addable": False,
        "unavailable_reason": "ambiguous",
        "refused_parts": [],
    }

    # Removing: target present in removal set (distinct id so answer cache stays warm)
    removing_target = host.add(_movie("12", "Removing", year=2020))
    monkeypatch.setattr(host.runtime.library_removals, "waiting", lambda: (removing_target,))
    removing = host.client.get(
        "/api/v1/library/resolve?kind=movie&namespace=tmdb&value=12",
        headers=HEADERS,
    )
    assert removing.status_code == 200
    assert removing.json() == {
        "target": f"{removing_target.owner}/{removing_target.key}",
        "native": {"namespace": "tmdb", "value": "12"},
        "addable": False,
        "unavailable_reason": "removing",
        "refused_parts": [],
    }
    monkeypatch.setattr(host.runtime.library_removals, "waiting", lambda: ())

    # Whole-title refusal: movie with refused module
    held_show = _series("500", "Held Show", {1: (OLD,)})
    held_target = host.add(held_show)
    STUB.tvdb_series[MetadataIdentifier("tvdb", "500")] = _series("500", "Held Show", {1: (OLD,)})
    orig_module_for = host.runtime.media_types.module_for

    def refusing_module_for(owner: str, key: str | None = None) -> Any:
        mod = orig_module_for(owner, key)
        if owner == "tv" and key == held_target.key:
            monkeypatch.setattr(mod, "request_refusal", lambda *args, **kwargs: "cannot request")
        return mod

    monkeypatch.setattr(host.runtime.media_types, "module_for", refusing_module_for)
    refused = host.client.get(
        "/api/v1/library/resolve?kind=series&namespace=tvdb&value=500",
        headers=HEADERS,
    )
    assert refused.status_code == 200
    assert refused.json() == {
        "target": f"{held_target.owner}/{held_target.key}",
        "native": {"namespace": "tvdb", "value": "500"},
        "addable": False,
        "unavailable_reason": "refused",
        "refused_parts": [],
    }
    monkeypatch.setattr(host.runtime.media_types, "module_for", orig_module_for)

    # Disabled kind -> kind_off (before calling any provider)
    STUB.clear_calls()
    host.runtime.media_kinds.set_enabled("audiobook", False)
    kind_off = host.client.get(
        "/api/v1/library/resolve?kind=audiobook&namespace=audible&value=us:B000000001",
        headers=HEADERS,
    )
    assert kind_off.status_code == 200
    assert kind_off.json() == {
        "target": None,
        "native": None,
        "addable": False,
        "unavailable_reason": "kind_off",
        "refused_parts": [],
    }
    assert STUB.audible_lookups == []

    # Provider failure -> 503 source_unavailable (NEVER 200 unbridged)
    STUB.tmdb_bridge_failure = OSError("network timeout")
    unavailable = host.client.get(
        "/api/v1/library/resolve?kind=series&namespace=tmdb&value=999",
        headers=HEADERS,
    )
    assert unavailable.status_code == 503, unavailable.text
    assert unavailable.json()["detail"]["code"] == "source_unavailable"


def test_resolve_permissions(host: _Host) -> None:
    STUB.tmdb_movies[MetadataIdentifier("tmdb", "77")] = _movie("77", "Perm Film")
    url = "/api/v1/library/resolve?kind=movie&namespace=tmdb&value=77"
    batch_url = "/api/v1/library/resolve/batch"
    batch_body = {"items": [{"kind": "movie", "namespace": "tmdb", "value": "77"}]}

    assert host.client.get(url).status_code == 401
    assert host.client.get(url, headers=_as(host.requester_token)).status_code == 403
    assert host.client.post(batch_url, json=batch_body).status_code == 401
    assert (
        host.client.post(batch_url, headers=_as(host.requester_token), json=batch_body).status_code
        == 403
    )
    for headers in (
        HEADERS,
        _as(host.admin_token),
        _as(host.editor_token),
        _as(host.viewer_token),
    ):
        answer = host.client.get(url, headers=headers)
        assert answer.status_code == 200, answer.text
        batch_answer = host.client.post(batch_url, headers=headers, json=batch_body)
        assert batch_answer.status_code == 200, batch_answer.text


def test_resolve_batch_local_only_status_bridge_cache_ambiguity_and_bounds(
    host: _Host, monkeypatch: pytest.MonkeyPatch
) -> None:
    empty = host.add(_movie("1", "Zero File"), monitored=True)
    avail = host.add(_movie("2", "Available"))
    host.has_file(avail, "Available")
    removing = host.add(_movie("3", "Removing"))
    searching = host.add(_series("20", "Searching", {1: (OLD, OLD)}))
    downloading = host.add(_series("21", "Downloading", {1: (OLD, OLD)}))
    book = host.add(_book("us:B000000009", "Audio"))

    # Ambiguous: second movie shares tmdb:99 via stored metadata
    amb_one = host.add(_movie("98", "Amb One"))
    _ = host.add(_movie("99", "Amb Two"))
    stored_one = host.runtime.target_metadata.get(amb_one)
    assert stored_one is not None
    host.runtime.target_metadata.record(
        replace(
            stored_one,
            result=MetadataResult(
                MetadataKind.MOVIE,
                "Amb One",
                (MetadataIdentifier("tmdb", "98"), MetadataIdentifier("tmdb", "99")),
                year=2020,
                digital_release=OLD,
            ),
        )
    )

    # Bridged series: cold bridge_cache misses; warm bridge_cache hits
    tmdb_id = MetadataIdentifier("tmdb", "5555")
    tvdb_id = MetadataIdentifier("tvdb", "7777")
    bridged_target = host.add(_series("7777", "Bridged Show"))
    STUB.tmdb_bridges[tmdb_id] = MetadataBridgeResult("Bridged Show", (tmdb_id, tvdb_id), year=2020)

    # Disable audiobooks to verify disabled-kind omission
    host.runtime.media_kinds.set_enabled("audiobook", False)

    live = [_live_download(downloading, (host.items(downloading)["S01E01"],))]
    searches = [_FakeSearch(searching, (host.items(searching)["S01E01"],))]
    monkeypatch.setattr(host.runtime.request_status, "_live", lambda: live)
    monkeypatch.setattr(host.runtime.request_status, "_searches", lambda: searches)
    monkeypatch.setattr(host.runtime.library_removals, "waiting", lambda: (removing,))

    batch_body = {
        "items": [
            {"kind": "movie", "namespace": "tmdb", "value": "1"},
            {"kind": "movie", "namespace": "tmdb", "value": "2"},
            {"kind": "movie", "namespace": "tmdb", "value": "3"},
            {"kind": "series", "namespace": "tvdb", "value": "20"},
            {"kind": "series", "namespace": "tvdb", "value": "21"},
            {"kind": "series", "namespace": "tmdb", "value": "5555"},
            {"kind": "movie", "namespace": "tmdb", "value": "99"},
            {"kind": "audiobook", "namespace": "audible", "value": "us:B000000009"},
            {"kind": "movie", "namespace": "tmdb", "value": "123456"},
        ]
    }
    del book

    # Cold bridge_cache: ZERO provider calls, tmdb:5555 absent
    STUB.clear_calls()
    cold = host.client.post(
        "/api/v1/library/resolve/batch", headers=_as(host.viewer_token), json=batch_body
    )
    assert cold.status_code == 200, cold.text
    assert STUB.tmdb_lookups == []
    assert STUB.tmdb_bridge_calls == []
    assert STUB.tvdb_lookups == []
    assert STUB.audible_lookups == []

    by_id = {(row["kind"], row["namespace"], row["value"]): row for row in cold.json()["matches"]}
    assert set(by_id) == {
        ("movie", "tmdb", "1"),
        ("movie", "tmdb", "2"),
        ("movie", "tmdb", "3"),
        ("series", "tvdb", "20"),
        ("series", "tvdb", "21"),
    }
    assert by_id[("movie", "tmdb", "1")]["target"] == f"{empty.owner}/{empty.key}"
    assert by_id[("movie", "tmdb", "1")]["status"] == "monitored"
    assert by_id[("movie", "tmdb", "2")]["status"] == "available"
    assert by_id[("movie", "tmdb", "3")]["status"] == "removing"
    assert by_id[("series", "tvdb", "20")]["status"] == "searching"
    assert by_id[("series", "tvdb", "21")]["status"] == "downloading"

    # Warm bridge_cache via GET /api/v1/library/resolve, then batch hits with zero calls
    warm_res = host.client.get(
        "/api/v1/library/resolve?kind=series&namespace=tmdb&value=5555", headers=HEADERS
    )
    assert warm_res.status_code == 200
    STUB.clear_calls()
    warm = host.client.post(
        "/api/v1/library/resolve/batch", headers=_as(host.admin_token), json=batch_body
    )
    assert warm.status_code == 200, warm.text
    assert STUB.tmdb_lookups == []
    assert STUB.tmdb_bridge_calls == []
    assert STUB.tvdb_lookups == []
    warm_by_id = {
        (row["kind"], row["namespace"], row["value"]): row for row in warm.json()["matches"]
    }
    assert warm_by_id[("series", "tmdb", "5555")]["target"] == (
        f"{bridged_target.owner}/{bridged_target.key}"
    )

    # >50 items rejected with 422
    too_many = {
        "items": [{"kind": "movie", "namespace": "tmdb", "value": str(i)} for i in range(51)]
    }
    assert (
        host.client.post(
            "/api/v1/library/resolve/batch", headers=HEADERS, json=too_many
        ).status_code
        == 422
    )

    # Permissions & CSRF Origin check on cookie POST
    assert host.client.post("/api/v1/library/resolve/batch", json={"items": []}).status_code == 401
    assert (
        host.client.post(
            "/api/v1/library/resolve/batch",
            headers=_as(host.requester_token),
            json={"items": []},
        ).status_code
        == 403
    )
    assert (
        host.client.post(
            "/api/v1/library/resolve/batch",
            headers={"Cookie": f"solarr_session={host.admin_token}"},
            json={"items": []},
        ).status_code
        == 403
    )
    assert (
        host.client.post(
            "/api/v1/library/resolve/batch",
            headers={
                "Cookie": f"solarr_session={host.admin_token}",
                "Origin": "http://evil.invalid",
            },
            json={"items": []},
        ).status_code
        == 403
    )
    assert isinstance(host.client.app, FastAPI)
