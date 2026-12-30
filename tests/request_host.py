"""The composed host and the stubbed source the request tests share."""

from __future__ import annotations

from collections.abc import Callable, Generator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime
from pathlib import Path
from threading import Event
from typing import Any, cast

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from solarr.accounts.service import RequestAllowance
from solarr.api.app import create_app
from solarr.api.kernel import Runtime
from solarr.files.records import ItemFile, ItemFilePart
from solarr.library.artwork import Fetch, urlopen_artwork
from solarr.media import (
    LibraryTarget,
)
from solarr.media.presentation import presented_items
from solarr.plugins.channel import InProcessPluginChannel
from solarr.plugins.registry import (
    HostPlugins,
    discover_download_clients,
    discover_indexers,
    discover_metadata_providers,
)
from solarr.requests.service import RequestRefused
from solarr.storage.database import create_library_engine
from solarr.storage.requests import RequestStore, TitleRequest
from solarr_plugin_api import (
    METADATA_PROVIDER_KIND,
    EpisodeMetadata,
    MetadataCandidate,
    MetadataIdentifier,
    MetadataImage,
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
PASSWORD = "correct horse battery"
OLD = date(2001, 1, 1)
FUTURE = date(2999, 1, 1)


@dataclass
class Source:
    """What the stub provider answers, and how it misbehaves."""

    titles: dict[MetadataIdentifier, MetadataResult] = field(
        default_factory=dict[MetadataIdentifier, MetadataResult]
    )
    failure: Exception | None = None
    lookups: list[MetadataIdentifier] = field(default_factory=list[MetadataIdentifier])
    #: Set while a lookup waits for ``release``.
    waiting: Event = field(default_factory=Event)
    release: Event | None = None
    #: What a search for a word of their title answers, in the source's order.
    candidates: list[MetadataCandidate] = field(default_factory=list[MetadataCandidate])
    searches: list[str] = field(default_factory=list[str])

    def reset(self) -> None:
        vars(self).update(vars(Source()))


SOURCE = Source()


class _Provider:
    def __init__(self, configuration: Mapping[str, str]) -> None:
        del configuration

    def probe(self) -> ProbeResult:
        return ProbeResult(True, "stub provider")

    def search(self, request: MetadataQuery) -> tuple[MetadataCandidate, ...]:
        SOURCE.searches.append(request.term)
        if SOURCE.failure is not None:
            raise SOURCE.failure
        return tuple(
            candidate
            for candidate in SOURCE.candidates
            if candidate.kind is request.kind
            and request.term.casefold() in candidate.title.casefold()
        )[: request.limit]

    def lookup(self, request: MetadataLookup) -> MetadataResult | None:
        SOURCE.lookups.append(request.identifier)
        if SOURCE.release is not None:
            SOURCE.waiting.set()
            assert SOURCE.release.wait(30)
        if SOURCE.failure is not None:
            raise SOURCE.failure
        found = SOURCE.titles.get(request.identifier)
        return found if found is not None and found.kind is request.kind else None


definition = MetadataProviderDefinition(
    PluginManifest(
        "test.request-metadata",
        1,
        "1.0.0",
        1,
        frozenset(
            {
                "probe",
                "lookup",
                "search",
                "movie",
                "series",
                "audiobook",
                "tmdb",
                "imdb",
                "tvdb",
                "audible",
            }
        ),
        (),
        kind=METADATA_PROVIDER_KIND,
    ),
    _Provider,
)


def known(result: MetadataResult) -> MetadataIdentifier:
    SOURCE.titles[result.identifiers[0]] = result
    return result.identifiers[0]


def a_film(number: int = 78, **changes: Any) -> MetadataResult:
    return replace(
        MetadataResult(
            MetadataKind.MOVIE,
            f"Film {number}",
            (MetadataIdentifier("tmdb", str(number)),),
            year=2001,
            digital_release=OLD,
        ),
        **changes,
    )


def a_show(seasons: Mapping[int, tuple[date, ...]] | None = None) -> MetadataResult:
    """A series; by default a special, two aired seasons and one to come."""

    catalog = seasons or {0: (OLD,), 1: (OLD, OLD), 2: (OLD, OLD), 3: (FUTURE,)}
    return MetadataResult(
        MetadataKind.SERIES,
        "The Show",
        (MetadataIdentifier("tvdb", "900"),),
        year=2001,
        episodes=tuple(
            EpisodeMetadata(
                MetadataIdentifier("tvdb", str(season * 100 + number)),
                season,
                number,
                f"Episode {number}",
                aired,
            )
            for season, dates in catalog.items()
            for number, aired in enumerate(dates, 1)
        ),
    )


def a_book(asin: str = "us:B000000001", **changes: Any) -> MetadataResult:
    return replace(
        MetadataResult(
            MetadataKind.AUDIOBOOK,
            "The Book",
            (MetadataIdentifier("audible", asin),),
            year=2001,
            release_date=OLD,
        ),
        **changes,
    )


@dataclass
class Host:
    client: TestClient
    runtime: Runtime
    engine: Engine
    searches: list[tuple[LibraryTarget, tuple[str, ...]]]
    base: Path
    #: The coordinator's own submit, which ``searches`` otherwise stands in for.
    submit: Callable[..., Any]

    @property
    def store(self) -> RequestStore:
        return RequestStore(self.engine)

    def person(self, name: str = "sam", **limits: int | None) -> tuple[int, str]:
        """A requester allowed movies, series and audiobooks without a limit
        unless one is named; its account id and a session token."""

        accounts = self.runtime.accounts
        account = accounts.create(
            name,
            PASSWORD,
            "requester",
            requests=[
                RequestAllowance(kind, True, limits.get(kind))
                for kind in ("movie", "series", "audiobook")
            ],
        )
        return account.id, accounts.open_session(account.id)

    def request(self, token: str, result: MetadataResult, *parts: str) -> tuple[TitleRequest, ...]:
        return self.runtime.title_requests.request(token, result.kind.value, known(result), parts)

    def refused(self, token: str, result: MetadataResult, *parts: str) -> RequestRefused:
        with pytest.raises(RequestRefused) as refusal:
            self.request(token, result, *parts)
        return refusal.value

    def seasons(self, result: MetadataResult) -> dict[int, str]:
        module = self.runtime.media_types.module_for("tv", "")
        assert module is not None
        groups = cast(Any, module).request_parts(result)
        return {group.number: group.key for group in groups}

    def items(self, target: LibraryTarget) -> dict[str, str]:
        """The title's item keys by their labels."""

        module = self.runtime.media_types.module_for(target.owner, target.key)
        return {entry.label: entry.item.key for entry in presented_items(module, target)}

    def monitored(self, target: LibraryTarget) -> set[str]:
        flags = self.runtime.details.monitored_items(target)
        return {label for label, key in self.items(target).items() if flags.get(key) is not False}

    def watched(self, target: LibraryTarget) -> bool:
        details = self.runtime.details.get(target)
        return details is None or details.monitored

    def searched(self) -> list[tuple[str, list[str]]]:
        """Each submitted search, its items named by their labels."""

        answer: list[tuple[str, list[str]]] = []
        for target, keys in self.searches:
            labels = {key: label for label, key in self.items(target).items()}
            answer.append((target.owner, sorted(labels[key] for key in keys)))
        return answer

    def add(
        self, result: MetadataResult, *, monitored: bool = True, **changes: Any
    ) -> LibraryTarget:
        """The title as the admin adds it."""

        identifier = known(result)
        return self.runtime.discovery.add(
            result.kind.value,
            identifier,
            root_folder_key="/library",
            profile_key=self.profile(result.kind),
            monitored=monitored,
            **changes,
        ).target

    def profile(self, kind: MetadataKind) -> str:
        if kind is not MetadataKind.AUDIOBOOK:
            return "web"
        return next(
            profile.key for profile in self.runtime.profiles.list() if profile.domain == "audiobook"
        )

    def has_file(
        self,
        target: LibraryTarget,
        label: str,
        *,
        quality: str = "webdl-1080p",
        incomplete: bool = False,
    ) -> None:
        key = self.items(target)[label]
        path = f"/library/{target.key}/{key}.mkv"
        parts = (
            (
                ItemFilePart(path, "primary", 1),
                ItemFilePart(f"{path}.2", "primary", 1, 1, True, datetime.now(UTC)),
            )
            if incomplete
            else ()
        )
        self.runtime.item_files.record(
            ItemFile(None, target, key, path, quality, size=2 if parts else 1, parts=parts)
        )

    def held_titles(self) -> list[LibraryTarget]:
        return sorted(self.runtime.details.all_details(), key=lambda target: target.key)

    def library_state(self) -> object:
        return (
            self.runtime.details.all_details(),
            self.runtime.details.all_monitored_items(),
            self.store.everyone(),
        )


@contextmanager
def running_host(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, artwork_fetch: Fetch = urlopen_artwork
) -> Generator[Host]:
    SOURCE.reset()
    enable_audiobooks(tmp_path / "library.db")
    enable_requests(tmp_path / "library.db")
    plugins = HostPlugins(
        metadata_providers=discover_metadata_providers(
            (
                entry_point(
                    "request-metadata",
                    f"{__name__}:definition",
                    "solarr.metadata_providers",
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
    engine = create_library_engine(tmp_path / "library.db")
    try:
        app = create_app(
            tmp_path / "library.db", "api-secret", plugins=plugins, artwork_fetch=artwork_fetch
        )
        with TestClient(app) as client:
            runtime = cast(Runtime, cast(Any, client.app).state.runtime)

            def post(path: str, body: object) -> None:
                answer = client.post(path, headers=HEADERS, json=body)
                assert answer.status_code in (200, 201), answer.text

            post(
                "/api/v1/quality-profiles",
                {"key": "web", "name": "Web", "groups": [["webdl-1080p"]]},
            )
            post("/api/v1/root-folders", {"path": "/library"})
            post(
                "/api/v1/metadata-providers",
                {
                    "key": "stub",
                    "name": "Stub",
                    "plugin_id": "test.request-metadata",
                    "configuration": {},
                },
            )
            runtime.accounts.create("admin", PASSWORD, "admin")
            searches: list[tuple[LibraryTarget, tuple[str, ...]]] = []
            original = runtime.search_operations.submit

            def submit(target: LibraryTarget, keys: tuple[str, ...]) -> None:
                searches.append((target, keys))

            monkeypatch.setattr(runtime.search_operations, "submit", submit)
            host = Host(client, runtime, engine, searches, tmp_path, original)
            for kind in (MetadataKind.MOVIE, MetadataKind.SERIES, MetadataKind.AUDIOBOOK):
                runtime.title_requests.defaults.set(
                    kind.value, root_folder_key="/library", profile_key=host.profile(kind)
                )
            yield host
    finally:
        engine.dispose()


IMAGE = b"\xff\xd8\xff-poster"
POSTER = MetadataImage("poster", "https://images.invalid/78.jpg")


def _fetch(url: str) -> tuple[str, bytes]:
    del url
    return "image/jpeg", IMAGE


@contextmanager
def browsing(path: Path, monkeypatch: pytest.MonkeyPatch) -> Generator[Host]:
    """A host whose posters come from the stub, in its own directory."""

    path.mkdir(exist_ok=True)
    with running_host(path, monkeypatch, artwork_fetch=_fetch) as host:
        yield host
