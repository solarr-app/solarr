"""Catalog refresh and monitoring of newly listed items (ADR-0056)."""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import cast

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from solarr.api.app import create_app
from solarr.api.kernel import Runtime
from solarr.events import EventBus, TargetRefreshed
from solarr.files.records import ItemFile
from solarr.host import WriteCoordinator
from solarr.library import writes as library_writes
from solarr.library.catalog_refresh import (
    CATALOG_REFRESH_TASK,
    PASS_BUDGET,
    CatalogRefreshService,
    RefreshRefusedError,
    RefreshUnavailableError,
)
from solarr.library.writes import LibraryWriteService, item_key_from_external_ids
from solarr.media import (
    EpisodeRecord,
    LibraryTarget,
    MediaItem,
    SceneNumber,
    TitleAlias,
    TvRecord,
    with_edited_aliases,
)
from solarr.media.presentation import TargetPresentation
from solarr.plugins.registry import ActivationError
from solarr.quality.definitions import DEFAULT_PROFILE
from solarr.storage.database import LibraryStore, create_library_engine, migrate
from solarr.storage.details import (
    ItemMonitoring,
    ItemMonitoringStore,
    TargetDetails,
    TargetDetailStore,
)
from solarr.storage.files import ItemFileStore
from solarr.storage.folders import RootFolder, RootFolderStore
from solarr.storage.metadata import StoredTargetMetadata, TargetMetadataStore
from solarr.storage.quality import QualityProfileStore
from solarr_parser import Revision
from solarr_plugin_api import (
    EpisodeMetadata,
    MetadataAlternateTitle,
    MetadataIdentifier,
    MetadataKind,
    MetadataLookup,
    MetadataResult,
)

NOW = datetime(2026, 10, 11, 12, tzinfo=UTC)


def _engine(tmp_path: Path) -> Engine:
    database = tmp_path / "library.db"
    migrate(database)
    engine = create_library_engine(database)
    RootFolderStore(engine).add(RootFolder(None, "/media"))
    QualityProfileStore(engine).add(DEFAULT_PROFILE)
    return engine


def _episode(tvdb: int, season: int, number: int, aired: date | None) -> EpisodeMetadata:
    return EpisodeMetadata(MetadataIdentifier("tvdb", str(tvdb)), season, number, "", aired)


def _series(*episodes: EpisodeMetadata, title: str = "Show Name") -> MetadataResult:
    return MetadataResult(
        MetadataKind.SERIES,
        title,
        (MetadataIdentifier("tvdb", "123"),),
        episodes=episodes,
    )


def _key(tvdb: int) -> str:
    return item_key_from_external_ids((MetadataIdentifier("tvdb", str(tvdb)),))


def _tvmaze_key(tvmaze: int) -> str:
    return item_key_from_external_ids((MetadataIdentifier("tvmaze", str(tvmaze)),))


@dataclass
class FakeProviders:
    """Provider instances (``tvdb`` alone by default) answering ``answer``."""

    answer: MetadataResult | None
    capable: tuple[str, ...] = ("tvdb",)
    failing: frozenset[str] = frozenset()
    asked: list[tuple[str, MetadataLookup]] = field(default_factory=list)
    #: Per-instance answers, overriding ``answer``.
    answers: dict[str, MetadataResult] = field(default_factory=dict[str, MetadataResult])

    def capable_keys(self, required: frozenset[str]) -> tuple[str, ...]:
        return self.capable if required & {"tvdb", "tmdb", "imdb"} else ()

    def lookup(self, key: str, request: MetadataLookup) -> MetadataResult | None:
        self.asked.append((key, request))
        if key in self.failing:
            raise ActivationError(f"metadata provider {key} lookup failed")
        return self.answers.get(key, self.answer)


@dataclass
class Host:
    engine: Engine
    writes: LibraryWriteService
    providers: FakeProviders
    service: CatalogRefreshService
    events: list[TargetRefreshed]
    clock: list[datetime]

    def record(self, target: LibraryTarget) -> TvRecord:
        return LibraryStore(engine=self.engine).tv_record(target)

    def flags(self, target: LibraryTarget) -> dict[str, bool]:
        return {
            state.item_key: state.monitored
            for state in ItemMonitoringStore(self.engine).list(target)
        }


def _host(
    tmp_path: Path,
    answer: MetadataResult | None = None,
    *,
    budget: timedelta = PASS_BUDGET,
    timer: Callable[[], float] = lambda: 0.0,
) -> Host:
    engine = _engine(tmp_path)
    bus = EventBus()
    seen: list[TargetRefreshed] = []
    bus.subscribe(TargetRefreshed, seen.append)
    writes = LibraryWriteService(engine, WriteCoordinator(), bus)
    providers = FakeProviders(answer)
    clock = [NOW]
    library = LibraryStore(engine=engine)

    def presentations() -> tuple[TargetPresentation, ...]:
        return (
            *library.tv_module("tv").presentations(),
            *library.movie_module("movie").presentations(),
        )

    service = CatalogRefreshService(
        {"movie": writes.refresh_movie, "tv": writes.refresh_series},
        presentations,
        providers,
        TargetMetadataStore(engine),
        clock=lambda: clock[0],
        budget=budget,
        timer=timer,
    )
    return Host(engine, writes, providers, service, seen, clock)


def _add(
    host: Host,
    result: MetadataResult,
    *,
    item_monitoring: bool | Mapping[str, bool] = True,
    monitor_new_items: bool = True,
) -> LibraryTarget:
    record = host.writes.add_series(
        result,
        owner="tv",
        provider_instance_key="tvdb",
        refreshed=NOW - timedelta(days=1),
        root_folder_key="/media",
        profile_key=DEFAULT_PROFILE.key,
        path="/media/Show Name",
        item_monitoring=item_monitoring,
        monitor_new_items=monitor_new_items,
    )
    return record.target


def test_new_episodes_and_seasons_follow_upstream_monitoring(tmp_path: Path) -> None:
    host = _host(tmp_path)
    target = _add(
        host,
        _series(_episode(1, 1, 1, date(2026, 1, 1)), _episode(2, 2, 1, date(2026, 2, 1))),
        item_monitoring={_key(1): True, _key(2): False},
    )
    host.providers.answer = _series(
        _episode(1, 1, 1, date(2026, 1, 1)),
        _episode(2, 2, 1, date(2026, 2, 1)),
        _episode(3, 1, 2, date(2026, 1, 8)),  # held season 1, monitored
        _episode(4, 2, 2, date(2026, 2, 8)),  # held season 2, unmonitored
        _episode(5, 3, 1, date(2026, 11, 1)),  # new season: monitorNewItems all
        _episode(6, 0, 1, date(2026, 3, 1)),  # new season 0: off
        _episode(7, 3, 0, None),  # episode 0 of a season other than 1: off
        _episode(8, 1, 0, None),  # episode 0 of season 1 follows its season
    )

    outcome = host.service.refresh(target)

    assert (outcome.added, outcome.retained) == (6, 0)
    flags = host.flags(target)
    assert {key: flags[_key(key)] for key in range(3, 9)} == {
        3: True,
        4: False,
        5: True,
        6: False,
        7: False,
        8: True,
    }
    # Held episodes keep the flags they had.
    assert (flags[_key(1)], flags[_key(2)]) == (True, False)
    assert host.events == [TargetRefreshed(target)]


def test_monitor_new_items_none_leaves_a_new_season_unmonitored(tmp_path: Path) -> None:
    host = _host(tmp_path)
    target = _add(host, _series(_episode(1, 1, 1, date(2026, 1, 1))), monitor_new_items=False)
    assert TargetDetailStore(host.engine).monitor_new_items(target) is False
    host.providers.answer = _series(
        _episode(1, 1, 1, date(2026, 1, 1)), _episode(2, 2, 1, date(2026, 11, 1))
    )

    host.service.refresh(target)

    assert host.flags(target)[_key(2)] is False


def test_add_monitor_future_then_refresh_keeps_new_episodes_of_held_seasons_monitored(
    tmp_path: Path,
) -> None:
    """``monitor: future`` leaves aired episodes off and the season on."""

    host = _host(tmp_path)
    target = _add(
        host,
        _series(_episode(1, 1, 1, date(2026, 1, 1)), _episode(2, 1, 2, date(2026, 12, 1))),
        item_monitoring={_key(1): False, _key(2): True},
    )
    host.providers.answer = _series(
        _episode(1, 1, 1, date(2026, 1, 1)),
        _episode(2, 1, 2, date(2026, 12, 1)),
        _episode(3, 1, 3, date(2026, 12, 8)),
    )

    host.service.refresh(target)

    assert host.flags(target)[_key(3)] is True


def test_add_monitor_none_then_refresh_leaves_new_episodes_unmonitored(tmp_path: Path) -> None:
    host = _host(tmp_path)
    target = _add(
        host,
        _series(_episode(1, 1, 1, date(2026, 1, 1))),
        item_monitoring=False,
        monitor_new_items=False,
    )
    host.providers.answer = _series(
        _episode(1, 1, 1, date(2026, 1, 1)),
        _episode(2, 1, 2, date(2026, 12, 8)),
        _episode(3, 2, 1, date(2027, 1, 8)),
    )

    host.service.refresh(target)

    assert host.flags(target) == {_key(1): False, _key(2): False, _key(3): False}


def test_air_dates_and_numbering_follow_the_provider_and_unlisted_items_are_kept(
    tmp_path: Path,
) -> None:
    host = _host(tmp_path)
    target = _add(
        host,
        _series(
            _episode(1, 1, 1, None),
            _episode(2, 1, 2, date(2026, 1, 8)),
            _episode(3, 1, 3, date(2026, 1, 15)),
        ),
    )
    ItemFileStore(host.engine).record(
        ItemFile(None, target, _key(2), "/media/Show Name/e2.mkv", "hdtv-720p", Revision())
    )
    host.providers.answer = _series(
        _episode(1, 1, 1, date(2026, 1, 1)),  # gets its air date
        _episode(3, 1, 2, date(2026, 1, 15)),  # renumbered into e2's place
        title="Show Name (2026)",
    )

    outcome = host.service.refresh(target)

    record = host.record(target)
    by_key = {episode.item.key: episode for episode in record.episodes}
    assert by_key[_key(1)].air_date == date(2026, 1, 1)
    # Matched by provider identity first, so the renumbered episode keeps its
    # key; the one whose place it took is no longer listed at its number.
    assert (by_key[_key(3)].season, by_key[_key(3)].number) == (1, 2)
    assert _key(2) not in by_key
    assert outcome.retained == 0
    assert record.title == "Show Name (2026)"
    # Releases already posted under the old title still match.
    assert "Show Name" in {alias.title for alias in record.aliases}
    # Its file row is untouched by the catalog change.
    assert ItemFileStore(host.engine).get(target, _key(2)) is not None


def test_an_episode_no_longer_listed_keeps_its_place_file_and_flag(tmp_path: Path) -> None:
    host = _host(tmp_path)
    target = _add(
        host, _series(_episode(1, 1, 1, date(2026, 1, 1)), _episode(2, 1, 2, date(2026, 1, 8)))
    )
    host.providers.answer = _series(_episode(1, 1, 1, date(2026, 1, 1)))

    outcome = host.service.refresh(target)

    assert outcome.retained == 1
    assert {episode.item.key for episode in host.record(target).episodes} == {_key(1), _key(2)}
    assert host.flags(target)[_key(2)] is True


def test_an_imported_series_matches_by_season_and_number(tmp_path: Path) -> None:
    """A series imported from Sonarr keys its episodes ``s01e01`` and has no metadata."""

    host = _host(tmp_path)
    target = LibraryTarget("tv", "show-name")
    library = LibraryStore(engine=host.engine)
    library.add_tv(
        TvRecord(
            target,
            "Show Name",
            (),
            (EpisodeRecord(MediaItem(target, "s01e01"), 1, 1, air_date=date(2026, 1, 1)),),
            tvdb_id=123,
        )
    )
    TargetDetailStore(host.engine).record(TargetDetails(target, "/media/Show Name"))
    ItemMonitoringStore(host.engine).record(ItemMonitoring(target, "s01e01", True))
    host.providers.answer = _series(
        _episode(1, 1, 1, date(2026, 1, 1)), _episode(2, 1, 2, date(2026, 1, 8))
    )

    outcome = host.service.refresh(target)

    keys = {episode.item.key for episode in host.record(target).episodes}
    assert keys == {"s01e01", _key(2)}
    assert outcome.added == 1
    assert host.providers.asked[0][1].identifier == MetadataIdentifier("tvdb", "123")
    assert TargetMetadataStore(host.engine).get(target) is not None


def _tvmaze(identifier: int, season: int, number: int, aired: date | None) -> EpisodeMetadata:
    return EpisodeMetadata(MetadataIdentifier("tvmaze", str(identifier)), season, number, "", aired)


def _tvmaze_series(*episodes: EpisodeMetadata) -> MetadataResult:
    return replace(
        _series(*episodes),
        identifiers=(MetadataIdentifier("tvmaze", "1505"), MetadataIdentifier("tvdb", "123")),
    )


def _imported(
    host: Host,
    key: str,
    locators: tuple[tuple[int, int], ...],
    *,
    dated: dict[tuple[int, int], date] | None = None,
    tvdb_id: int = 123,
) -> LibraryTarget:
    """A series as the Sonarr import leaves it: ``s01e02`` keys, absolute numbers, no dates."""

    target = LibraryTarget("tv", key)
    LibraryStore(engine=host.engine).add_tv(
        TvRecord(
            target,
            key.title(),
            (),
            tuple(
                EpisodeRecord(
                    MediaItem(target, f"s{season:02}e{number:02}"),
                    season,
                    number,
                    () if season == 0 else (position,),
                    air_date=(dated or {}).get((season, number)),
                )
                for position, (season, number) in enumerate(locators, start=1)
            ),
            tvdb_id=tvdb_id,
            imdb_id="tt0388629",
        )
    )
    TargetDetailStore(host.engine).record(TargetDetails(target, f"/media/{key}"))
    for season, number in locators:
        ItemMonitoringStore(host.engine).record(
            ItemMonitoring(target, f"s{season:02}e{number:02}", season != 0)
        )
    return target


def test_a_foreign_listing_that_places_held_episodes_elsewhere_is_refused(
    tmp_path: Path,
) -> None:
    """One Piece: TVmaze lists the TVDB seasons as one long season.

    Merged, its episodes matched nothing and were added again under TVmaze
    keys. Too few held episodes sit at their season and number in it, so it is
    refused, nothing is written and a TVDB provider is used once enabled.
    """

    host = _host(tmp_path)
    held = ((1, 1), (1, 2), (1, 3), (2, 1), (2, 2), (2, 3))
    target = _imported(host, "anime", held)
    before = host.record(target)
    host.providers.capable = ("tvmaze",)
    host.providers.answer = _tvmaze_series(
        *(_tvmaze(10 + n, 1, n, date(2020, 1, n)) for n in range(1, 8))
    )

    with pytest.raises(RefreshRefusedError, match="places 3 of its 6 episodes"):
        host.service.refresh(target)

    assert host.record(target) == before
    assert TargetMetadataStore(host.engine).get(target) is None
    # Refused once, it is not asked again by the series' other identifier.
    assert [key for key, _ in host.providers.asked] == ["tvmaze"]

    host.providers.capable = ("tvmaze", "tvdb")
    host.providers.answers = {
        "tvdb": _series(
            *(
                replace(_episode(s * 10 + n, s, n, date(2020, s, n)), absolute_number=i)
                for i, (s, n) in enumerate((*held, (2, 4)), start=1)
            )
        )
    }
    outcome = host.service.refresh(target)

    assert outcome.added == 1
    assert {e.item.key for e in host.record(target).episodes} == {
        *(f"s{s:02}e{n:02}" for s, n in held),
        _key(24),
    }
    stored = TargetMetadataStore(host.engine).get(target)
    assert stored is not None
    assert stored.provider_instance_key == "tvdb"


def test_a_foreign_listing_adding_episodes_behind_the_held_run_is_refused(
    tmp_path: Path,
) -> None:
    """Demon Slayer: every held locator exists, but an arc TVDB files as season 3
    is TVmaze's season 2; its extra season-2 episode sits before the held
    season 3, so it is one of the held episodes numbered another way. Only the
    last held season grows, and not with episodes that aired before it."""

    host = _host(tmp_path)
    target = _imported(host, "slayer", ((1, 1), (1, 2), (2, 1), (2, 2), (3, 1), (3, 2)))
    held = (
        _tvmaze(1, 1, 1, date(2019, 4, 6)),
        _tvmaze(2, 1, 2, date(2019, 4, 13)),
        _tvmaze(3, 2, 1, date(2021, 10, 10)),
        _tvmaze(4, 2, 2, date(2021, 10, 17)),
        _tvmaze(6, 3, 1, date(2023, 4, 9)),
        _tvmaze(7, 3, 2, date(2023, 4, 16)),
    )
    host.providers.answer = _tvmaze_series(*held, _tvmaze(5, 2, 3, None))

    with pytest.raises(
        RefreshRefusedError, match="lists 3 episodes in season 2, where the series holds 2"
    ):
        host.service.refresh(target)

    host.providers.answer = _tvmaze_series(*held, _tvmaze(5, 3, 3, date(2021, 12, 5)))
    with pytest.raises(RefreshRefusedError, match="S03E03 aired 2021-12-05, before"):
        host.service.refresh(target)


def test_a_foreign_listing_splitting_the_last_held_season_is_refused(tmp_path: Path) -> None:
    """TVDB's last season of 8 is TVmaze's 4 + 4: coverage passes, but held
    episodes of the last season go unplaced while it adds a season, so its
    "new" season is the held one numbered another way. Nothing is dated."""

    host = _host(tmp_path)
    held = (*((1, n) for n in range(1, 41)), *((2, n) for n in range(1, 9)))
    target = _imported(host, "split", held)
    host.providers.answer = _tvmaze_series(
        *(_tvmaze(n, 1, n, None) for n in range(1, 41)),
        *(_tvmaze(100 + n, 2, n, None) for n in range(1, 5)),
        *(_tvmaze(200 + n, 3, n, None) for n in range(1, 5)),
    )

    with pytest.raises(
        RefreshRefusedError, match="adds episodes but leaves out S02E05 of the last held season"
    ):
        host.service.refresh(target)


def test_a_foreign_listing_filling_a_gap_in_the_held_last_season_is_refused(
    tmp_path: Path,
) -> None:
    host = _host(tmp_path)
    target = _imported(host, "gap", (*((1, n) for n in range(1, 41)), (2, 1), (2, 2), (2, 4)))
    host.providers.answer = _tvmaze_series(
        *(_tvmaze(n, 1, n, None) for n in range(1, 41)),
        *(_tvmaze(100 + n, 2, n, None) for n in range(1, 5)),
    )

    with pytest.raises(RefreshRefusedError, match="lists S02E03 inside the held episodes"):
        host.service.refresh(target)


def test_a_foreign_listing_one_short_in_an_earlier_season_is_refused(tmp_path: Path) -> None:
    """A two-parter TVmaze lists once: every later number of season 1 is shifted,
    so its dates and titles would land on the wrong held episodes."""

    host = _host(tmp_path)
    target = _imported(host, "parts", (*((1, n) for n in range(1, 23)), (2, 1), (2, 2)))
    host.providers.answer = _tvmaze_series(
        *(_tvmaze(n, 1, n, None) for n in range(1, 22)),
        _tvmaze(101, 2, 1, None),
        _tvmaze(102, 2, 2, None),
    )

    with pytest.raises(
        RefreshRefusedError, match="lists 21 episodes in season 1, where the series holds 22"
    ):
        host.service.refresh(target)


def test_a_foreign_listing_dating_held_episodes_differently_is_refused(tmp_path: Path) -> None:
    host = _host(tmp_path)
    days = {(1, n): date(2020, 1, n) for n in range(1, 4)}
    target = _imported(host, "dated", tuple(days), dated=days)
    host.providers.answer = _tvmaze_series(
        *(_tvmaze(n, 1, n, date(2015, 1, n)) for n in range(1, 4))
    )

    with pytest.raises(RefreshRefusedError, match="dates 3 of its episodes differently"):
        host.service.refresh(target)


def test_an_airing_imported_series_takes_new_episodes_from_an_agreeing_foreign_listing(
    tmp_path: Path,
) -> None:
    """Black Clover: no TVDB provider, TVmaze numbers it as TVDB does.

    The new episode is added and monitored like its season; held absolute
    numbers survive a listing that gives none; TVmaze's specials are neither
    merged nor counted as dropping the held special.
    """

    host = _host(tmp_path)
    target = _imported(host, "clover", ((0, 1), (1, 1), (1, 2), (1, 3)))
    host.providers.capable = ("tvmaze",)
    host.providers.answer = _tvmaze_series(
        _tvmaze(90, 0, 1, date(2018, 1, 1)),
        _tvmaze(91, 0, 2, date(2018, 2, 1)),
        *(_tvmaze(n, 1, n, date(2026, 9, 7 * n)) for n in range(1, 5)),
    )

    outcome = host.service.refresh(target)

    assert (outcome.added, outcome.retained) == (1, 0)
    by_key = {episode.item.key: episode for episode in host.record(target).episodes}
    assert set(by_key) == {"s00e01", "s01e01", "s01e02", "s01e03", _tvmaze_key(4)}
    assert by_key["s01e02"].absolute_numbers == (3,)
    assert by_key["s01e02"].air_date == date(2026, 9, 14)
    assert host.flags(target)[_tvmaze_key(4)] is True
    stored = TargetMetadataStore(host.engine).get(target)
    assert stored is not None
    assert all(episode.season != 0 for episode in stored.result.episodes)

    # The next refresh matches the added episode by its key and adds the next;
    # an episode it lists undated keeps the date it had.
    host.providers.answer = _tvmaze_series(
        _tvmaze(1, 1, 1, None),
        *(_tvmaze(n, 1, n, date(2026, 9, 7 * n)) for n in range(2, 4)),
        _tvmaze(4, 1, 4, date(2026, 9, 28)),
        _tvmaze(5, 1, 5, date(2026, 10, 5)),
    )
    assert host.service.refresh(target).added == 1
    by_key = {episode.item.key: episode for episode in host.record(target).episodes}
    assert by_key["s01e01"].air_date == date(2026, 9, 7)
    assert by_key["s01e01"].absolute_numbers == (2,)


def test_a_native_provider_is_preferred_to_an_agreeing_foreign_one(tmp_path: Path) -> None:
    host = _host(tmp_path)
    target = _imported(host, "clover", ((1, 1), (1, 2)))
    host.providers.capable = ("tvmaze", "tvdb")
    host.providers.answers = {
        "tvmaze": _tvmaze_series(*(_tvmaze(n, 1, n, date(2026, 9, n)) for n in range(1, 4))),
        "tvdb": _series(*(_episode(n, 1, n, date(2026, 9, n)) for n in range(1, 4))),
    }

    host.service.refresh(target)

    assert [key for key, _ in host.providers.asked] == ["tvmaze", "tvdb"]
    stored = TargetMetadataStore(host.engine).get(target)
    assert stored is not None
    assert stored.provider_instance_key == "tvdb"
    assert _key(3) in {episode.item.key for episode in host.record(target).episodes}


def test_a_pass_reports_refused_titles_in_one_warning(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    host = _host(tmp_path)
    for key in ("anime", "bleach"):
        _imported(host, key, ((1, 1), (2, 1)))
    host.providers.answer = _tvmaze_series(
        _tvmaze(1, 1, 1, date(2020, 1, 1)), _tvmaze(2, 1, 2, date(2020, 1, 8))
    )

    with caplog.at_level(logging.INFO, logger="solarr"):
        result = host.service.refresh_many(scheduled=True)

    assert result["refused"] == ["Anime", "Bleach"]
    assert result["failed"] == []
    warnings = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert warnings == [
        (
            "2 titles not refreshed: no provider's listing agrees with the held catalog "
            "(Anime, Bleach)"
        )
    ]
    assert str(result["summary"]).endswith(", 2 refused")


def test_a_catalog_changed_under_the_refresh_into_disagreement_is_a_refusal(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The check repeated under the write lock refuses like the first one: the
    title joins the pass's one warning rather than logging its own."""

    host = _host(tmp_path)
    _imported(host, "anime", ((1, 1), (1, 2)))
    host.providers.answer = _tvmaze_series(
        _tvmaze(1, 1, 1, None), _tvmaze(2, 1, 2, None), _tvmaze(3, 1, 3, None)
    )
    verdicts = iter([None, "places 0 of its 2 episodes as it does"])

    def verdict(_record: TvRecord, _result: MetadataResult) -> str | None:
        return next(verdicts)

    monkeypatch.setattr(library_writes, "listing_refusal", verdict)

    with caplog.at_level(logging.INFO, logger="solarr"):
        result = host.service.refresh_many(scheduled=True)

    assert (result["refused"], result["failed"]) == (["Anime"], [])
    warnings = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warnings) == 1


def test_a_catalog_mixing_provider_numberings_is_not_refreshed(tmp_path: Path) -> None:
    host = _host(tmp_path)
    target = _add(host, _series(_episode(1, 1, 1, date(2026, 1, 1))))
    record = host.record(target)
    stray = item_key_from_external_ids((MetadataIdentifier("tvmaze", "9"),))
    LibraryStore(engine=host.engine).replace_tv(
        replace(record, episodes=(*record.episodes, EpisodeRecord(MediaItem(target, stray), 5, 1)))
    )
    host.providers.answer = _series(_episode(1, 1, 1, date(2026, 1, 1)))

    with pytest.raises(ValueError, match="mixes numberings"):
        host.service.refresh(target)
    assert host.providers.asked == []


def test_a_title_no_provider_lists_is_left_untouched(tmp_path: Path) -> None:
    host = _host(tmp_path)
    target = _add(host, _series(_episode(1, 1, 1, date(2026, 1, 1))))
    before = host.record(target)

    with pytest.raises(RefreshUnavailableError, match="lists this series"):
        host.service.refresh(target)
    host.providers.capable = ()
    with pytest.raises(RefreshUnavailableError, match="can look up this series by tvdb"):
        host.service.refresh(target)

    assert host.record(target) == before
    assert host.events == []


def test_a_scheduled_pass_skips_what_upstream_skips_and_isolates_failures(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    host = _host(tmp_path)
    ended = _add(host, _series(_episode(1, 1, 1, date(2020, 1, 1))))
    # A second, ongoing series under another key.
    ongoing = host.writes.add_series(
        replace(
            _series(_episode(11, 1, 1, date(2026, 10, 1))),
            identifiers=(MetadataIdentifier("tvdb", "456"),),
        ),
        owner="tv",
        provider_instance_key="tvdb",
        refreshed=NOW - timedelta(days=1),
        root_folder_key="/media",
        profile_key=DEFAULT_PROFILE.key,
        path="/media/Ongoing",
    ).target
    host.providers.answer = None  # every lookup fails

    with caplog.at_level(logging.INFO, logger="solarr"):
        result = host.service.refresh_many(scheduled=True)

    # The ended series was refreshed a day ago and its last episode aired
    # years ago: not due. The ongoing one is due, and its failure is
    # contained and reported.
    assert result["skipped"] == 1
    assert result["failed"] == [f"tv/{ongoing.key}"]
    assert [key for key, _ in host.providers.asked] == ["tvdb"]
    lines = [r.getMessage() for r in caplog.records if r.name == "solarr.library.catalog_refresh"]
    assert lines[-1] == "catalog refresh refreshed 0 titles, 0 new items, 1 failed, 1 not due"
    assert any(line.startswith("could not refresh") for line in lines)

    # Past 30 days everything is due again, and a manual refresh ignores age.
    host.clock[0] = NOW + timedelta(days=31)
    assert host.service.refresh_many(scheduled=True)["skipped"] == 0
    host.clock[0] = NOW
    assert host.service.refresh_many([ended])["skipped"] == 0


def test_a_movie_refresh_keeps_its_keys_and_takes_the_new_title(tmp_path: Path) -> None:
    host = _host(tmp_path)
    movie = MetadataResult(
        MetadataKind.MOVIE, "Film", (MetadataIdentifier("tmdb", "78"),), year=2001
    )
    record = host.writes.add_movie(
        movie,
        owner="movie",
        provider_instance_key="tvdb",
        refreshed=NOW,
        root_folder_key="/media",
        profile_key=DEFAULT_PROFILE.key,
        path="/media/Film",
    )
    host.providers.answer = replace(movie, title="Film: Director's Cut", year=2002)

    outcome = host.service.refresh(record.target)

    stored = LibraryStore(engine=host.engine).movie_record(record.target)
    assert (stored.title, stored.year) == ("Film: Director's Cut", 2002)
    assert stored.editions == record.editions
    assert "Film" in stored.aliases
    metadata = TargetMetadataStore(host.engine).get(record.target)
    assert isinstance(metadata, StoredTargetMetadata)
    assert metadata.result.title == "Film: Director's Cut"
    assert (outcome.added, outcome.retained) == (0, 0)


def test_the_native_refresh_route_reports_why_a_title_cannot_be_refreshed(
    tmp_path: Path,
) -> None:
    headers = {"X-Api-Key": "api-secret"}
    app = create_app(tmp_path / "library.db", "api-secret")
    with TestClient(app) as client:
        added = client.post(
            "/api/v1/series",
            headers=headers,
            json={
                "key": "show",
                "title": "Show",
                "episodes": [{"key": "s01e01", "season": 1, "number": 1}],
            },
        )
        assert added.status_code == 200
        no_ids = client.post("/api/v1/library/tv/show/refresh", headers=headers)
        unknown = client.post("/api/v1/library/tv/nothing/refresh", headers=headers)
        runtime = cast(Runtime, app.state.runtime)
        runtime.scheduler.run_due()
        last = runtime.scheduler.last_run(CATALOG_REFRESH_TASK)

        def unavailable(target: LibraryTarget) -> object:
            raise RefreshUnavailableError("metadata provider tvdb lookup failed")

        setattr(runtime.catalog_refresh, "refresh", unavailable)  # noqa: B010
        outage = client.post("/api/v1/library/tv/show/refresh", headers=headers)

    # A series added with no external id has nothing to look it up by.
    assert no_ids.status_code == 422
    assert "no external identifier" in no_ids.json()["detail"]
    assert unknown.status_code == 404
    # A provider outage is the provider's failure, not the request's.
    assert outage.status_code == 502
    assert outage.json()["detail"] == "metadata provider tvdb lookup failed"
    # The refresh is registered on the host scheduler beside the sweep.
    assert last is not None
    assert last.summary == "refreshed 0 titles, 0 new items, 1 failed, 0 not due"


def test_a_title_refreshed_within_eleven_hours_is_not_due_even_while_airing(
    tmp_path: Path,
) -> None:
    host = _host(tmp_path)
    airing = _series(_episode(1, 1, 1, date(2026, 10, 4)), _episode(2, 1, 2, date(2026, 10, 11)))
    _add(host, airing)
    host.providers.answer = airing

    assert host.service.refresh_many(scheduled=True)["refreshed"] == 1
    host.clock[0] = NOW + timedelta(hours=10)
    assert host.service.refresh_many(scheduled=True)["skipped"] == 1
    host.clock[0] = NOW + timedelta(hours=12)
    assert host.service.refresh_many(scheduled=True)["refreshed"] == 1


def test_an_undated_item_is_due_only_beside_dated_ones_in_its_group(tmp_path: Path) -> None:
    """Sonarr's "TBA": an aired season with an undated episode; a lone undated special is not."""

    host = _host(tmp_path)
    tba = _add(
        host,
        _series(_episode(1, 1, 1, date(2020, 1, 1)), _episode(2, 1, 2, None)),
    )
    special = host.writes.add_series(
        replace(
            _series(_episode(11, 1, 1, date(2020, 1, 1)), _episode(12, 0, 1, None)),
            identifiers=(MetadataIdentifier("tvdb", "456"),),
        ),
        owner="tv",
        provider_instance_key="tvdb",
        refreshed=NOW - timedelta(days=1),
        root_folder_key="/media",
        profile_key=DEFAULT_PROFILE.key,
        path="/media/Other",
    ).target
    host.providers.answer = None

    result = host.service.refresh_many(scheduled=True)

    assert result["failed"] == [f"tv/{tba.key}"]
    assert result["skipped"] == 1
    assert f"tv/{special.key}" not in cast("list[str]", result["failed"])


def _add_movie(host: Host, result: MetadataResult, refreshed: datetime) -> LibraryTarget:
    return host.writes.add_movie(
        result,
        owner="movie",
        provider_instance_key="tvdb",
        refreshed=refreshed,
        root_folder_key="/media",
        profile_key=DEFAULT_PROFILE.key,
        path=f"/media/{result.title}",
    ).target


def test_a_movie_is_due_while_a_release_is_unknown_upcoming_or_recent(tmp_path: Path) -> None:
    """Radarr's ``ShouldRefreshMovie`` over the stored release dates."""

    host = _host(tmp_path)
    day_ago = NOW - timedelta(days=1)

    def movie(
        tmdb: str,
        *,
        theatrical_release: date | None = None,
        physical_release: date | None = None,
        digital_release: date | None = None,
    ) -> MetadataResult:
        return MetadataResult(
            MetadataKind.MOVIE,
            f"Film {tmdb}",
            (MetadataIdentifier("tmdb", tmdb),),
            year=2001,
            theatrical_release=theatrical_release,
            physical_release=physical_release,
            digital_release=digital_release,
        )

    released = _add_movie(
        host,
        movie("1", theatrical_release=date(2001, 1, 1), physical_release=date(2001, 6, 1)),
        day_ago,
    )
    unknown = _add_movie(host, movie("2"), day_ago)
    upcoming = _add_movie(host, movie("3", digital_release=date(2026, 12, 1)), day_ago)
    recent = _add_movie(host, movie("4", physical_release=date(2026, 9, 20)), day_ago)
    host.providers.answer = None

    result = host.service.refresh_many(scheduled=True)

    assert sorted(cast("list[str]", result["failed"])) == sorted(
        f"movie/{target.key}" for target in (unknown, upcoming, recent)
    )
    assert result["skipped"] == 1
    # A released movie is refreshed once its metadata is 150 days old, a month
    # before TMDB's six-month limit on keeping it (ADR-0083).
    host.clock[0] = NOW + timedelta(days=148)
    assert f"movie/{released.key}" not in cast(
        "list[str]", host.service.refresh_many(scheduled=True)["failed"]
    )
    host.clock[0] = NOW + timedelta(days=150)
    assert f"movie/{released.key}" in cast(
        "list[str]", host.service.refresh_many(scheduled=True)["failed"]
    )


def test_a_pass_over_its_budget_leaves_the_rest_for_the_next_starting_with_the_oldest(
    tmp_path: Path,
) -> None:
    ticks: Iterator[float] = iter((0.0, 0.0, 61.0, 61.0, 61.0))
    host = _host(tmp_path, budget=timedelta(minutes=1), timer=lambda: next(ticks))
    newer = _add(host, _series(_episode(1, 1, 1, date(2026, 10, 4))))
    older = host.writes.add_series(
        replace(
            _series(_episode(11, 1, 1, date(2026, 10, 4))),
            identifiers=(MetadataIdentifier("tvdb", "456"),),
        ),
        owner="tv",
        provider_instance_key="tvdb",
        refreshed=NOW - timedelta(days=2),
        root_folder_key="/media",
        profile_key=DEFAULT_PROFILE.key,
        path="/media/Older",
    ).target
    host.providers.answer = None

    result = host.service.refresh_many(scheduled=True)

    # The older title went first; the budget then ran out.
    assert result["failed"] == [f"tv/{older.key}"]
    assert str(result["summary"]).endswith(", 1 left for the next pass")
    assert f"tv/{newer.key}" not in cast("list[str]", result["failed"])


def test_a_failing_provider_instance_is_passed_over_for_the_next(tmp_path: Path) -> None:
    host = _host(tmp_path)
    target = _add(host, _series(_episode(1, 1, 1, date(2026, 1, 1))))
    host.providers.capable = ("tvdb", "backup")
    host.providers.failing = frozenset({"tvdb"})
    host.providers.answer = _series(
        _episode(1, 1, 1, date(2026, 1, 1)), _episode(2, 1, 2, date(2026, 1, 8))
    )

    assert host.service.refresh(target).added == 1
    assert [key for key, _ in host.providers.asked] == ["tvdb", "backup"]
    stored = TargetMetadataStore(host.engine).get(target)
    assert stored is not None
    assert stored.provider_instance_key == "backup"

    host.providers.failing = frozenset({"tvdb", "backup"})
    with pytest.raises(RefreshUnavailableError, match="lookup failed"):
        host.service.refresh(target)


def test_a_new_episode_listed_before_a_renumbered_one_does_not_take_its_key(
    tmp_path: Path,
) -> None:
    """Identity is matched across the whole listing before season and number."""

    host = _host(tmp_path)
    target = _add(
        host, _series(_episode(1, 1, 1, date(2026, 1, 1)), _episode(2, 1, 2, date(2026, 1, 8)))
    )
    host.providers.answer = _series(
        _episode(9, 1, 2, date(2026, 1, 8)),  # new, at e2's old place
        _episode(1, 1, 1, date(2026, 1, 1)),
        _episode(2, 1, 3, date(2026, 1, 15)),  # e2 moved on
    )

    outcome = host.service.refresh(target)

    by_key = {episode.item.key: episode for episode in host.record(target).episodes}
    assert (by_key[_key(2)].season, by_key[_key(2)].number) == (1, 3)
    assert (by_key[_key(9)].season, by_key[_key(9)].number) == (1, 2)
    assert (outcome.added, outcome.retained) == (1, 0)


def test_a_retitle_that_only_drops_punctuation_keeps_one_alias(tmp_path: Path) -> None:
    host = _host(tmp_path)
    target = _add(host, _series(_episode(1, 1, 1, date(2026, 1, 1)), title="Show Name!"))
    host.providers.answer = _series(_episode(1, 1, 1, date(2026, 1, 1)), title="Show Name")

    host.service.refresh(target)

    record = host.record(target)
    assert record.title == "Show Name"
    assert all(alias.title != "Show Name!" for alias in record.aliases)


def test_a_refresh_keeps_aliases_a_person_entered_and_their_seasons(tmp_path: Path) -> None:
    """Provider titles carry no season: one the provider also lists keeps the held season."""

    host = _host(tmp_path)
    target = _add(host, _series(_episode(1, 1, 1, date(2026, 1, 1)), title="Anime Title"))
    entered = (
        TitleAlias("Anime Title Second Arc", 2),
        TitleAlias("Anime Title Final Arc", 3),
        TitleAlias("Anime Title (2024)"),
    )
    LibraryStore(engine=host.engine).replace_tv(replace(host.record(target), aliases=entered))
    host.providers.answer = replace(
        _series(_episode(1, 1, 1, date(2026, 1, 1)), title="Anime Title"),
        alternate_titles=(
            MetadataAlternateTitle("Anime Title: Second Arc", "tvdb"),
            MetadataAlternateTitle("Anime Title Movie Arc", "tvdb"),
        ),
    )

    host.service.refresh(target)

    seasons = {alias.title: alias.season for alias in host.record(target).aliases}
    assert seasons == {
        "Anime Title Second Arc": 2,
        "Anime Title Movie Arc": None,
        "Anime Title Final Arc": 3,
        "Anime Title (2024)": None,
    }


def test_a_title_held_for_several_seasons_keeps_them_all_across_refreshes(tmp_path: Path) -> None:
    """Whether or not the provider lists the title, every entry stays."""

    listed = replace(
        _series(_episode(1, 1, 1, date(2026, 1, 1)), title="Anime Title"),
        alternate_titles=(MetadataAlternateTitle("Anime Title TV", "tvdb"),),
    )
    host = _host(tmp_path, listed)
    target = _add(host, listed)
    entries = (
        TitleAlias("Anime Title TV", 2, 1),
        TitleAlias("Anime Title TV", 5, 2),
        TitleAlias("Anime Title Arc", 3, 1),
        TitleAlias("Anime Title Arc", 4, 2),
    )
    LibraryStore(engine=host.engine).replace_tv(with_edited_aliases(host.record(target), entries))

    host.service.refresh(target)

    assert host.record(target).aliases == entries


def test_a_provider_alias_a_person_removed_stays_removed_across_refreshes(
    tmp_path: Path,
) -> None:
    """The alias editor's removal outlasts a refresh until the title is added again."""

    listed = replace(
        _series(_episode(1, 1, 1, date(2026, 1, 1)), title="Anime Title"),
        alternate_titles=(
            MetadataAlternateTitle("Anime Title TV", "tvdb"),
            MetadataAlternateTitle("Anime Title: Wrong Show", "tvdb"),
        ),
    )
    host = _host(tmp_path, listed)
    target = _add(host, listed)
    store = LibraryStore(engine=host.engine)

    def titles() -> list[str]:
        return [alias.title for alias in host.record(target).aliases]

    assert titles() == ["Anime Title TV", "Anime Title: Wrong Show"]

    # A person removes the provider's title and keeps a season-scoped one.
    store.replace_tv(
        with_edited_aliases(
            host.record(target),
            (TitleAlias("Anime Title TV"), TitleAlias("Anime Title Second Arc", 2)),
        )
    )
    host.service.refresh(target)
    assert titles() == ["Anime Title TV", "Anime Title Second Arc"]

    # A replacement that does not state the removed titles (an API edit of the
    # series, a compat re-import) keeps them.
    store.replace_tv(replace(host.record(target), year=2024, removed_aliases=None))
    host.service.refresh(target)
    assert titles() == ["Anime Title TV", "Anime Title Second Arc"]

    # Naming it again, spelled another way, forgets the removal; the refresh
    # then lists it under the provider's spelling, as any provider title.
    store.replace_tv(
        with_edited_aliases(
            host.record(target),
            (*host.record(target).aliases, TitleAlias("anime title wrong show")),
        )
    )
    assert host.record(target).removed_aliases == ()
    host.service.refresh(target)
    assert titles() == ["Anime Title TV", "Anime Title: Wrong Show", "Anime Title Second Arc"]


def test_a_series_write_naming_a_removed_title_again_forgets_the_removal(
    tmp_path: Path,
) -> None:
    """A write that does not state removed titles keeps them, less any it names again."""

    host = _host(tmp_path)
    target = _add(host, _series(_episode(1, 1, 1, date(2026, 1, 1)), title="Anime Title"))
    store = LibraryStore(engine=host.engine)
    store.replace_tv(
        replace(
            host.record(target),
            removed_aliases=(TitleAlias("Anime Title TV"), TitleAlias("Anime Title OVA", 2, 1)),
        )
    )

    store.replace_tv(
        replace(host.record(target), aliases=(TitleAlias("anime title tv!"),), removed_aliases=None)
    )

    assert host.record(target).removed_aliases == (TitleAlias("Anime Title OVA", 2, 1),)


def test_spellings_that_bind_alike_are_removed_as_one_title() -> None:
    """Restoring one spelling would otherwise forget the other's season."""

    arcs = (TitleAlias("Show Arc", 1), TitleAlias("Show: Arc", 2, 2))
    record = TvRecord(LibraryTarget("tv", "show"), "Show", arcs, ())

    assert with_edited_aliases(record, ()).removed_aliases == (
        TitleAlias("Show Arc", 1),
        TitleAlias("Show Arc", 2, 2),
    )


def test_changing_only_an_aliases_season_is_not_a_removal() -> None:
    target = LibraryTarget("tv", "show")
    record = TvRecord(target, "Show", (TitleAlias("Show Arc"),), ())

    edited = with_edited_aliases(record, (TitleAlias("Show: Arc", 2),))

    assert edited.aliases == (TitleAlias("Show: Arc", 2),)
    assert edited.removed_aliases == ()


def test_a_refresh_gives_an_existing_series_its_origin_country(tmp_path: Path) -> None:
    """A series added before the country was carried learns it on its
    next refresh, and a provider that does not state one leaves it held."""

    host = _host(tmp_path)
    target = _add(host, _series(_episode(1, 1, 1, date(2026, 1, 1)), title="The Office"))
    assert host.record(target).original_country == ""

    host.providers.answer = replace(
        _series(_episode(1, 1, 1, date(2026, 1, 1)), title="The Office"), original_country="US"
    )
    host.service.refresh(target)
    assert host.record(target).original_country == "US"
    assert len(host.events) == 1

    host.providers.answer = _series(_episode(1, 1, 1, date(2026, 1, 1)), title="The Office")
    host.service.refresh(target)
    assert host.record(target).original_country == "US"
    # Nothing changed: the held country is not a change to write or announce.
    assert len(host.events) == 1
    # Derived at bind time, never stored as an alias the user would see.
    assert host.record(target).aliases == ()


def test_a_refresh_that_states_no_original_language_keeps_the_held_one(tmp_path: Path) -> None:
    host = _host(tmp_path)
    series = _series(_episode(1, 1, 1, date(2026, 1, 1)))
    target = _add(host, series)

    for stated, held in (("ja", "ja"), ("", "ja"), ("ko", "ko")):
        host.providers.answer = replace(series, original_language=stated)
        host.service.refresh(target)
        assert TargetMetadataStore(host.engine).original_language(target) == held


def test_absolute_numbers_that_move_or_repeat_do_not_break_the_refresh(tmp_path: Path) -> None:
    host = _host(tmp_path)

    def numbered(tvdb: int, number: int, absolute: int) -> EpisodeMetadata:
        return replace(_episode(tvdb, 1, number, date(2026, 1, number)), absolute_number=absolute)

    target = _add(host, _series(numbered(1, 1, 1), numbered(2, 2, 2)))
    # The two swap absolute numbers, then a new one repeats one of them.
    host.providers.answer = _series(numbered(1, 1, 2), numbered(2, 2, 1), numbered(3, 3, 1))

    host.service.refresh(target)

    by_key = {episode.item.key: episode for episode in host.record(target).episodes}
    assert by_key[_key(1)].absolute_numbers == (2,)
    assert by_key[_key(2)].absolute_numbers == (1,)
    assert by_key[_key(3)].absolute_numbers == ()


def test_a_held_episode_listed_at_a_number_another_listing_took_keeps_its_place(
    tmp_path: Path,
) -> None:
    host = _host(tmp_path)
    target = _add(
        host, _series(_episode(1, 1, 1, date(2026, 1, 1)), _episode(2, 1, 6, date(2026, 1, 8)))
    )
    # Mid-renumbering, the provider lists a new episode and e2 at one locator.
    host.providers.answer = _series(
        _episode(1, 1, 1, date(2026, 1, 1)),
        _episode(9, 1, 5, date(2026, 1, 8)),
        _episode(2, 1, 5, date(2026, 1, 8)),
    )

    outcome = host.service.refresh(target)

    by_key = {episode.item.key: episode for episode in host.record(target).episodes}
    assert (by_key[_key(2)].season, by_key[_key(2)].number) == (1, 6)
    assert (by_key[_key(9)].season, by_key[_key(9)].number) == (1, 5)
    assert (outcome.added, outcome.retained) == (1, 1)


def test_a_title_that_failed_waits_before_a_scheduled_pass_tries_it_again(
    tmp_path: Path,
) -> None:
    """A failure leaves the refresh time alone; it must not take every pass's budget."""

    host = _host(tmp_path)
    target = _add(host, _series(_episode(1, 1, 1, date(2026, 10, 4))))
    host.providers.answer = None

    assert host.service.refresh_many(scheduled=True)["failed"] == [f"tv/{target.key}"]
    host.clock[0] = NOW + timedelta(hours=1)
    assert host.service.refresh_many(scheduled=True)["skipped"] == 1
    host.clock[0] = NOW + timedelta(hours=12)
    assert host.service.refresh_many(scheduled=True)["failed"] == [f"tv/{target.key}"]


def test_a_refresh_dropping_a_scene_numbered_episode_keeps_the_others(tmp_path: Path) -> None:
    """The scene numbers of an episode a refresh drops go with it; the
    rest stay. The record a refresh rebuilds carries them, so they must not
    name the dropped episode."""

    host = _host(tmp_path)
    target = _add(
        host,
        _series(
            _episode(1, 1, 1, date(2026, 1, 1)),
            _episode(2, 1, 2, date(2026, 1, 8)),
            _episode(3, 1, 3, date(2026, 1, 15)),
        ),
    )
    store = LibraryStore(engine=host.engine)
    entered = (SceneNumber(_key(2), 2, 1), SceneNumber(_key(3), 2, 2))
    store.replace_tv(replace(host.record(target), scene_numbers=entered))
    # The provider stops listing episode 2 and moves episode 3 into its slot.
    host.providers.answer = _series(
        _episode(1, 1, 1, date(2026, 1, 1)), _episode(3, 1, 2, date(2026, 1, 15))
    )

    host.service.refresh(target)

    assert [episode.item.key for episode in host.record(target).episodes] == [_key(1), _key(3)]
    assert host.record(target).scene_numbers == (SceneNumber(_key(3), 2, 2),)
