"""TheTVDB names a series in its original language; Solarr shows the English titles (#42).

The fake answers as the live v4 API did on 2026-12-26: ``name`` is in the
original language, a missing series translation is a 404, and the translated
episode list comes in pages that name an untranslated episode null.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

from solarr.builtins._tvdb import TvdbMetadataProvider
from solarr.catalog_refresh import CatalogRefreshService, RefreshUnavailableError
from solarr.host import WriteCoordinator
from solarr.library_writes import LibraryWriteService
from solarr.media import LibraryTarget, TvRecord
from solarr.metadata import MetadataProviderService
from solarr.plugin_channel import InProcessPluginChannel
from solarr.plugins import discover_metadata_providers
from solarr.quality import DEFAULT_PROFILE
from solarr.storage import (
    LibraryStore,
    PluginInstance,
    PluginInstanceStore,
    QualityProfileStore,
    RootFolder,
    RootFolderStore,
    TargetMetadataStore,
    create_library_engine,
    migrate,
)
from solarr_plugin_api import (
    METADATA_PROVIDER_KIND,
    MetadataIdentifier,
    MetadataKind,
    MetadataLookup,
    MetadataQuery,
    MetadataResult,
)

from .conftest import QuietHandler, entry_point, serve

LOOKUP = MetadataLookup(MetadataKind.SERIES, MetadataIdentifier("tvdb", "900001"))


@dataclass
class Tvdb:
    """What the fake TheTVDB holds, and what it was asked."""

    language: str = "jpn"
    name: str = "星の航路"
    #: The English series title; None answers 404, as for a missing translation.
    english: str | None = "Star Route"
    #: Episode number to its original title and its English one, if it has one.
    episodes: dict[int, tuple[str, str | None]] = field(
        default_factory=lambda: {1: ("出航", "Departure"), 2: ("嵐", "The Storm")}
    )
    page_size: int = 500
    #: Whether a page says where the next one is.
    links: bool = True
    #: Paths starting with one of these answer 503.
    failing: tuple[str, ...] = ()
    asked: list[str] = field(default_factory=list[str])
    url: str = ""

    def provider(self) -> TvdbMetadataProvider:
        return TvdbMetadataProvider({"api_key": "k", "base_url": self.url})

    def lookup(self) -> MetadataResult:
        result = self.provider().lookup(LOOKUP)
        assert result is not None
        return result

    def answer(self, path: str) -> tuple[int, object]:
        parts = urlsplit(path)
        self.asked.append(path)
        if path.startswith(self.failing):
            return 503, {"status": "failure"}
        if parts.path == "/series/900001/extended":
            return 200, {
                "data": {
                    "id": 900001,
                    "name": self.name,
                    "originalLanguage": self.language,
                    "firstAired": "2020-01-05",
                    "episodes": [
                        {
                            "id": 7000 + number,
                            "seasonNumber": 1,
                            "number": number,
                            "name": original,
                            "aired": "2020-01-05",
                        }
                        for number, (original, _) in self.episodes.items()
                    ],
                }
            }
        if parts.path == "/series/900001/translations/eng" and self.english is not None:
            return 200, {"data": {"language": "eng", "name": self.english}}
        if parts.path == "/series/900001/episodes/default/eng":
            page = int(parse_qs(parts.query)["page"][0])
            # Newest first, so only the episode id says which one a title is for.
            rows = [
                {"id": 7000 + number, "name": english}
                for number, (_, english) in reversed(self.episodes.items())
            ]
            start = page * self.page_size
            more = start + self.page_size < len(rows)
            answer: dict[str, object] = {"data": {"episodes": rows[start : start + self.page_size]}}
            if self.links:
                answer["links"] = {
                    "next": f"https://elsewhere.invalid/{page + 1}" if more else None
                }
            return 200, answer
        if parts.path == "/search":
            found: dict[str, object] = {"tvdb_id": "900001", "name": self.name}
            if self.english is not None:
                found["translations"] = {"jpn": self.name, "eng": self.english}
            return 200, {"data": [found]}
        return 404, {"status": "failure"}


@pytest.fixture
def tvdb() -> Iterator[Tvdb]:
    state = Tvdb()

    class Handler(QuietHandler):
        def do_POST(self) -> None:
            self.rfile.read(int(self.headers.get("Content-Length") or "0"))
            self._send(200, {"data": {"token": "t"}})

        def do_GET(self) -> None:
            self._send(*state.answer(self.path))

        def _send(self, status: int, value: object) -> None:
            payload = json.dumps(value).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

    with serve(Handler) as url:
        state.url = url
        yield state


def _titles(result: MetadataResult) -> list[str]:
    return [episode.title for episode in result.episodes]


def test_a_lookup_gives_the_english_titles_and_keeps_the_original_one(tvdb: Tvdb) -> None:
    result = tvdb.lookup()

    assert result.title == "Star Route"
    assert result.original_title == "星の航路"
    assert _titles(result) == ["Departure", "The Storm"]


def test_what_has_no_english_title_keeps_its_original_one(tvdb: Tvdb) -> None:
    tvdb.episodes[2] = ("嵐", None)
    assert _titles(tvdb.lookup()) == ["Departure", "嵐"]

    tvdb.english = None
    result = tvdb.lookup()
    assert result.title == "星の航路"
    assert result.original_title == ""
    assert _titles(result) == ["Departure", "嵐"]


@pytest.mark.parametrize("links", [True, False])
@pytest.mark.parametrize("count", [7, 6])
def test_every_page_of_episodes_is_translated(tvdb: Tvdb, links: bool, count: int) -> None:
    tvdb.page_size = 3
    tvdb.links = links
    tvdb.episodes = {n: (f"第{n}話", f"Episode {n}") for n in range(1, count + 1)}

    assert _titles(tvdb.lookup()) == [f"Episode {n}" for n in range(1, count + 1)]


def test_a_series_made_in_english_costs_no_translation_request(tvdb: Tvdb) -> None:
    tvdb.language = "eng"
    tvdb.name = "Star Route"

    assert tvdb.lookup().title == "Star Route"
    assert len(tvdb.asked) == 1


def test_a_search_shows_the_english_title(tvdb: Tvdb) -> None:
    query = MetadataQuery(MetadataKind.SERIES, "star")

    (hit,) = tvdb.provider().search(query)
    assert (hit.title, hit.original_title) == ("Star Route", "星の航路")

    tvdb.english = None
    (hit,) = tvdb.provider().search(query)
    assert (hit.title, hit.original_title) == ("星の航路", "")


@dataclass
class Library:
    """A library whose one metadata source is the fake TheTVDB."""

    writes: LibraryWriteService
    store: LibraryStore
    refresher: CatalogRefreshService

    def add(self, result: MetadataResult) -> LibraryTarget:
        return self.writes.add_series(
            result,
            owner="tv",
            provider_instance_key="tvdb",
            refreshed=datetime(2026, 10, 11, tzinfo=UTC),
            root_folder_key="/media",
            profile_key=DEFAULT_PROFILE.key,
            path="/media/Star Route",
            item_monitoring=True,
        ).target

    def record(self, target: LibraryTarget) -> TvRecord:
        return self.store.tv_record(target)


@pytest.fixture
def library(tvdb: Tvdb, tmp_path: Path) -> Iterator[Library]:
    database = tmp_path / "library.db"
    migrate(database)
    engine = create_library_engine(database)
    RootFolderStore(engine).add(RootFolder(None, "/media"))
    QualityProfileStore(engine).add(DEFAULT_PROFILE)
    coordinator = WriteCoordinator()
    providers = MetadataProviderService(
        discover_metadata_providers(
            (entry_point("tvdb", "solarr.builtins.tvdb:definition", "solarr.metadata_providers"),)
        ),
        PluginInstanceStore(engine, kind=METADATA_PROVIDER_KIND),
        coordinator,
        channel=InProcessPluginChannel(),
    )
    providers.add(
        PluginInstance(
            None, "tvdb", "TheTVDB", "org.solarr.tvdb", 1, {"api_key": "k", "base_url": tvdb.url}
        )
    )
    writes = LibraryWriteService(engine, coordinator)
    yield Library(
        writes,
        LibraryStore(engine=engine),
        CatalogRefreshService(
            {"tv": writes.refresh_series}, tuple, providers, TargetMetadataStore(engine)
        ),
    )
    engine.dispose()


def _shown(record: TvRecord) -> tuple[str, list[str], list[str]]:
    return (
        record.title,
        [alias.title for alias in record.aliases],
        [episode.title for episode in record.episodes],
    )


def test_a_refresh_restores_english_titles_an_earlier_one_replaced(
    tvdb: Tvdb, library: Library
) -> None:
    english = (tvdb.english, tvdb.episodes)
    tvdb.english, tvdb.episodes = None, {1: ("出航", None), 2: ("嵐", None)}
    target = library.add(tvdb.lookup())
    assert _shown(library.record(target)) == ("星の航路", [], ["出航", "嵐"])

    tvdb.english, tvdb.episodes = english
    library.refresher.refresh(target)

    # The original title stays an alias, so releases named with it still match.
    expected = ("Star Route", ["星の航路"], ["Departure", "The Storm"])
    assert _shown(library.record(target)) == expected


@pytest.mark.parametrize(
    "failing",
    [
        "/series/900001/translations/eng",
        "/series/900001/episodes/default/eng",
        "/series/900001/episodes/default/eng?page=1",
    ],
)
def test_a_failed_translation_request_leaves_the_stored_titles(
    tvdb: Tvdb, library: Library, failing: str
) -> None:
    tvdb.page_size = 1
    target = library.add(tvdb.lookup())
    held = _shown(library.record(target))
    assert held == ("Star Route", ["星の航路"], ["Departure", "The Storm"])

    tvdb.failing = (failing,)
    with pytest.raises(RefreshUnavailableError):
        library.refresher.refresh(target)

    assert _shown(library.record(target)) == held
