"""Alternate titles from TVmaze, from its answer to the matching they enable (#35)."""

from __future__ import annotations

import json
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import ClassVar
from urllib.error import HTTPError

import pytest

from solarr.builtins._tvmaze import TvmazeMetadataProvider
from solarr.host import WriteCoordinator
from solarr.library.writes import LibraryWriteService, NativeCheck, ResultCheck
from solarr.media import (
    ClaimCoordinator,
    LibraryTarget,
    MediaItem,
    TitleAlias,
    TvModule,
    TvRecord,
    with_edited_aliases,
)
from solarr.media.tv_anime import looks_like_anime
from solarr.policy.profiles import DEFAULT_PROFILE
from solarr.storage.database import LibraryStore, create_library_engine, migrate
from solarr.storage.folders import RootFolder, RootFolderStore
from solarr.storage.quality import QualityProfileStore
from solarr_plugin_api import MetadataIdentifier, MetadataKind, MetadataLookup, MetadataResult

from .conftest import QuietHandler, serve

NOW = datetime(2026, 12, 26, 12, tzinfo=UTC)
_JAPAN = {"name": "Japan", "code": "JP", "timezone": "Asia/Tokyo"}
_LOOKUP = MetadataLookup(MetadataKind.SERIES, MetadataIdentifier("tvmaze", "919"))

# Recorded 2026-12-26 from api.tvmaze.com/shows/919, less fields the adapter does
# not read, all but one episode, and one of two Russian titles.
_SHOW: dict[str, object] = {
    "id": 919,
    "name": "Attack on Titan",
    "language": "Japanese",
    "premiered": "2013-04-07",
    "network": {"id": 281, "name": "NHK", "country": _JAPAN},
    "webChannel": None,
    "externals": {"tvrage": 35298, "thetvdb": 267440, "imdb": "tt2560140"},
}
_EPISODES = [{"id": 86778, "season": 1, "number": 1, "name": "Pilot", "airdate": "2013-04-07"}]
_AKAS: list[dict[str, object]] = [
    {"name": "Shingeki no Kyojin", "country": _JAPAN},
    {"name": "進撃の巨人", "country": _JAPAN},
    {"name": "进击的巨人", "country": {"name": "China", "code": "CN"}},
    {"name": "L'attaque des Titans", "country": {"name": "France", "code": "FR"}},
    {"name": "Атака титанов", "country": {"name": "Russian Federation", "code": "RU"}},
]


class _Handler(QuietHandler):
    show: ClassVar[dict[str, object] | None] = None
    paths: ClassVar[list[str]] = []

    def do_GET(self) -> None:
        type(self).paths.append(self.path)
        payload = json.dumps(self.show).encode()
        self.send_response(200 if self.show is not None else 503)
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)


@pytest.fixture
def provider() -> Iterator[TvmazeMetadataProvider]:
    _Handler.paths = []
    _answer(akas=_AKAS)
    with serve(_Handler) as url:
        yield TvmazeMetadataProvider({"base_url": url})


def _answer(**embedded: object) -> None:
    _Handler.show = {**_SHOW, "_embedded": {"episodes": _EPISODES, **embedded}}


def _titles(provider: TvmazeMetadataProvider) -> list[str]:
    result = provider.lookup(_LOOKUP)
    assert result is not None
    assert len(result.episodes) == 1
    assert all(title.source == "tvmaze" for title in result.alternate_titles)
    return [title.title for title in result.alternate_titles]


def test_a_lookup_keeps_the_original_countrys_titles_in_one_request(
    provider: TvmazeMetadataProvider,
) -> None:
    assert _titles(provider) == ["Shingeki no Kyojin", "進撃の巨人"]
    assert _Handler.paths == ["/shows/919?embed%5B%5D=episodes&embed%5B%5D=akas"]


def test_a_title_with_no_country_is_kept(provider: TvmazeMetadataProvider) -> None:
    _answer(akas=[*_AKAS, {"name": "AoT", "country": None}, {"name": " ", "country": None}])

    assert _titles(provider) == ["Shingeki no Kyojin", "進撃の巨人", "AoT"]


def test_an_unknown_original_country_matches_no_stated_one(
    provider: TvmazeMetadataProvider,
) -> None:
    """A global streamer's series names no country of its own."""

    _answer(akas=[*_AKAS, {"name": "Unread", "country": {}}, {"name": "AoT", "country": None}])
    assert _Handler.show is not None
    _Handler.show |= {"network": None, "webChannel": {"name": "Netflix", "country": None}}

    assert _titles(provider) == ["AoT"]


@pytest.mark.parametrize(
    "embedded",
    ({"akas": []}, {}, {"akas": None}, {"akas": {"status": 500}}, {"akas": ["x", {"name": 1}]}),
)
def test_missing_or_unreadable_titles_do_not_fail_the_lookup(
    provider: TvmazeMetadataProvider, embedded: dict[str, object]
) -> None:
    _answer(**embedded)

    assert _titles(provider) == []


class _Library:
    """One stored series, added and refreshed from the provider."""

    def __init__(self, database: Path, provider: TvmazeMetadataProvider) -> None:
        migrate(database)
        self.engine = create_library_engine(database)
        RootFolderStore(self.engine).add(RootFolder(None, "/media"))
        QualityProfileStore(self.engine).add(DEFAULT_PROFILE)
        self.writes = LibraryWriteService(self.engine, WriteCoordinator())
        self.store = LibraryStore(engine=self.engine)
        self.provider = provider
        self.target: LibraryTarget = self.writes.add_series(
            self._lookup(),
            owner="tv",
            provider_instance_key="tvmaze",
            refreshed=NOW,
            root_folder_key="/media",
            profile_key=DEFAULT_PROFILE.key,
            path="/media/Attack on Titan",
        ).target

    def _lookup(self) -> MetadataResult:
        result = self.provider.lookup(_LOOKUP)
        assert result is not None
        return result

    def refresh(self) -> None:
        def fetch(
            kind: MetadataKind,
            identifiers: object,
            preferred: str | None,
            check: ResultCheck,
            native: NativeCheck,
        ) -> tuple[str, MetadataResult]:
            del kind, identifiers, preferred, check, native
            return "tvmaze", self._lookup()

        self.writes.refresh_series(self.target, fetch, NOW)

    @property
    def record(self) -> TvRecord:
        return self.store.tv_record(self.target)

    @property
    def aliases(self) -> list[str]:
        return [alias.title for alias in self.record.aliases]

    def matched(self, release: str) -> bool:
        return bool(ClaimCoordinator((TvModule("tv", (self.record,)),)).resolve(release))

    def searched(self) -> list[str]:
        record = self.record
        items: tuple[MediaItem, ...] = (record.episodes[0].item,)
        return [query.query for query in TvModule("tv", (record,)).search_queries(items)]


_RELEASE = "Shingeki.no.Kyojin.S01E01.1080p.WEB-DL.H.264-GRP"


def test_a_new_series_is_matched_and_searched_by_its_romanised_title(
    tmp_path: Path, provider: TvmazeMetadataProvider
) -> None:
    library = _Library(tmp_path / "library.db", provider)

    assert library.aliases == ["Shingeki no Kyojin", "進撃の巨人"]
    assert library.matched(_RELEASE)
    assert "Shingeki no Kyojin S01E01" in library.searched()


def test_a_refresh_gives_a_held_series_its_titles_and_keeps_what_a_person_entered(
    tmp_path: Path, provider: TvmazeMetadataProvider
) -> None:
    _answer()  # as every release before this one stored it
    library = _Library(tmp_path / "library.db", provider)
    entered = TitleAlias("AoT Final Season", 4)
    library.store.replace_tv(with_edited_aliases(library.record, (entered,)))
    assert not library.matched(_RELEASE)

    _answer(akas=_AKAS)
    library.refresh()

    assert library.aliases == ["Shingeki no Kyojin", "進撃の巨人", "AoT Final Season"]
    assert entered in library.record.aliases
    assert library.matched(_RELEASE)
    assert "Shingeki no Kyojin S01E01" in library.searched()


def test_a_refresh_without_titles_or_that_fails_keeps_the_stored_ones(
    tmp_path: Path, provider: TvmazeMetadataProvider
) -> None:
    library = _Library(tmp_path / "library.db", provider)
    held = library.record.aliases
    assert held

    _answer()
    library.refresh()
    assert library.record.aliases == held

    _Handler.show = None
    with pytest.raises(HTTPError):
        library.refresh()
    assert library.record.aliases == held


@pytest.mark.parametrize(
    ("show_type", "genres", "expected"),
    [
        ("Animation", ["Action"], ("Action", "Animation")),
        ("Animation", ["animation"], ("animation",)),
        ("Scripted", ["Action"], ("Action",)),
    ],
)
def test_a_show_of_type_animation_has_that_genre(
    provider: TvmazeMetadataProvider,
    show_type: str,
    genres: list[str],
    expected: tuple[str, ...],
) -> None:
    _Handler.show = {**(_Handler.show or {}), "type": show_type, "genres": genres}

    result = provider.lookup(_LOOKUP)

    assert result is not None and result.genres == expected
    assert looks_like_anime(result) is (show_type == "Animation")
