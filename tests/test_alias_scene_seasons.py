"""A title alias whose releases number its season as another.

Upstream's scene mapping states both: ``Title Curse S01E05`` is S02E05 when the
name stands for TVDB season 2 and its releases count from scene season 1.
"""

from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from solarr.media import (
    ClaimCoordinator,
    EpisodeRecord,
    LibraryTarget,
    MediaItem,
    TitleAlias,
    TvModule,
    TvRecord,
)
from solarr.media.tv import SceneNumber
from solarr.storage.database import LibraryStore, create_library_engine, migrate

from .conftest import downgrade_to

SHOW = LibraryTarget("tv", "show")
CURSE = TitleAlias("Show Curse", season=2, scene_season=1)


def _record(*aliases: TitleAlias, scene: tuple[SceneNumber, ...] | None = None) -> TvRecord:
    episodes = tuple(
        EpisodeRecord(
            MediaItem(SHOW, f"s{season:02}e{number:02}"),
            season,
            number,
            absolute_numbers=() if season == 0 else ((season - 1) * 3 + number,),
        )
        for season in (0, 1, 2, 3)
        for number in (1, 2, 3)
    )
    return TvRecord(SHOW, "Show", aliases, episodes, scene_numbers=scene)


def _claimed(record: TvRecord, name: str) -> set[tuple[str, ...]]:
    claims = ClaimCoordinator((TvModule("tv", (record,)),)).resolve(name)
    return {tuple(item.key for item in claim.items) for claim in claims}


def _queries(record: TvRecord, *keys: str) -> list[str]:
    items = tuple(MediaItem(SHOW, key) for key in keys)
    return [query.query for query in TvModule("tv", (record,)).search_queries(items)]


@pytest.mark.parametrize(
    ("name", "items"),
    [
        ("Show.Curse.S01E02.1080p.WEB-DL-GRP", ("s02e02",)),
        ("Show.Curse.S01E02E03.1080p.WEB-DL-GRP", ("s02e02", "s02e03")),
        ("Show.Curse.S01.1080p.WEB-DL-GRP", ("s02e01", "s02e02", "s02e03")),
        # Upstream carries the offset on: the season after is the next one's.
        ("Show.Curse.S02E01.1080p.WEB-DL-GRP", ("s03e01",)),
        # Names that state no season are the alias' own.
        ("[Grp] Show Curse (BD 1280x720 x264 AAC)", ("s02e01", "s02e02", "s02e03")),
        ("[Grp] Show Curse - 02 (1080p) [ABCD1234].mkv", ("s02e02",)),
        # The series' own title is untouched.
        ("Show.S01E02.1080p.WEB-DL-GRP", ("s01e02",)),
    ],
)
def test_a_release_is_read_from_the_season_its_title_counts_from(
    name: str, items: tuple[str, ...]
) -> None:
    assert _claimed(_record(CURSE), name) == {items}


def test_a_season_below_the_titles_own_is_not_its_release() -> None:
    from_three = _record(TitleAlias("Show Curse", season=1, scene_season=3))

    assert _claimed(from_three, "Show.Curse.S03E02.1080p.WEB-DL-GRP") == {("s01e02",)}
    assert _claimed(from_three, "Show.Curse.S01E02.1080p.WEB-DL-GRP") == set()
    # Season 2 exists, but the name never counted from below its own season.
    later = _record(TitleAlias("Show Curse", season=3, scene_season=2))
    assert _claimed(later, "Show.Curse.S02E02.1080p.WEB-DL-GRP") == {("s03e02",)}
    assert _claimed(later, "Show.Curse.S01E02.1080p.WEB-DL-GRP") == set()
    # Season 4 of the series does not exist; nothing nearby is taken for it.
    assert _claimed(_record(CURSE), "Show.Curse.S03E01.1080p.WEB-DL-GRP") == set()


def test_scene_numbered_episodes_are_matched_inside_the_titles_season_only() -> None:
    inside = (SceneNumber("s02e03", 2, 1), SceneNumber("s02e01", 2, 3))
    outside = (SceneNumber("s01e03", 2, 1),)

    name = "Show.Curse.S01E01.1080p.WEB-DL-GRP"
    assert _claimed(_record(CURSE, scene=inside), name) == {("s02e03",)}
    assert _claimed(_record(CURSE, scene=outside), name) == {("s02e01",)}


def test_a_pack_under_a_season_title_is_the_tvdb_season_despite_scene_numbers() -> None:
    """The scene season of the same number may hold another season's episodes."""

    scene = (SceneNumber("s01e02", 2, 1), SceneNumber("s01e03", 2, 2))
    season_two = {("s02e01", "s02e02", "s02e03")}

    assert (
        _claimed(_record(TitleAlias("Show Curse", 2), scene=scene), "Show.Curse.S02.1080p.WEB-GRP")
        == season_two
    )
    assert _claimed(_record(CURSE, scene=scene), "Show.Curse.S01.1080p.WEB-GRP") == season_two


def test_a_search_asks_each_title_by_its_own_season() -> None:
    record = _record(CURSE, TitleAlias("Show Two", season=2), TitleAlias("Other"))

    assert _queries(record, "s02e01", "s02e02") == [
        "Show S02",
        "Show Curse S01",
        "Show Two S02",
        "Other S02",
    ]
    assert _queries(record, "s02e02")[:2] == ["Show S02E02", "Show Curse S01E02"]
    # The alias names one season, so another season's search leaves it out.
    assert _queries(record, "s03e01") == ["Show S03E01", "Other S03E01"]


def test_a_search_uses_the_episode_number_that_reads_back_as_the_episode() -> None:
    inside = _record(CURSE, scene=(SceneNumber("s02e03", 2, 1),))
    outside = _record(CURSE, scene=(SceneNumber("s02e03", 3, 1),))

    assert _queries(inside, "s02e03") == ["Show S02E01", "Show Curse S01E01"]
    assert _queries(outside, "s02e03") == ["Show S03E01", "Show Curse S01E03"]
    assert _claimed(outside, "Show.Curse.S01E03.1080p.WEB-GRP") == {("s02e03",)}


def test_specials_are_searched_one_by_one_whatever_season_releases_use() -> None:
    specials = _record(TitleAlias("Show Extras", season=0, scene_season=1))

    assert _queries(specials, "s00e01", "s00e02") == [
        "Show S00E01",
        "Show S00E02",
        "Show Extras S01E01",
        "Show Extras S01E02",
    ]


@pytest.mark.parametrize(
    ("alias", "message"),
    [
        (TitleAlias("Show Curse", 2, -1), "negative sentinel"),
        (TitleAlias("Show Curse", None, 1), "needs the season it stands for"),
    ],
)
def test_an_unusable_scene_season_is_refused(alias: TitleAlias, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        TvModule("tv", (_record(alias),))


def _triggers(database: Path) -> set[str]:
    with closing(sqlite3.connect(database)) as connection:
        rows = connection.execute("SELECT name FROM sqlite_master WHERE type = 'trigger'")
        return {str(name) for (name,) in rows}


def test_the_scene_season_is_stored_and_its_column_migrates_both_ways(tmp_path: Path) -> None:
    database = tmp_path / "library.db"
    migrate(database)
    aliases = (CURSE, TitleAlias("Show Two", 2))
    store = LibraryStore(engine=create_library_engine(database))
    store.add_tv(_record(*aliases))
    assert store.tv_record(SHOW).aliases == aliases
    store.close()
    triggers = _triggers(database)
    assert triggers

    downgrade_to(database, "0056_item_files_path_index")
    # Only those of a table a later revision created go with it.
    assert _triggers(database) == {
        name for name in triggers if "item_file_parts" not in name and "audiobook_" not in name
    }
    migrate(database)

    assert _triggers(database) == triggers
    # The older schema cannot hold it; the title and its season survive.
    reopened = LibraryStore(engine=create_library_engine(database))
    assert reopened.tv_record(SHOW).aliases == (TitleAlias("Show Curse", 2), aliases[1])
    reopened.close()


# One title for two seasons, unevenly: S01 is season 1, S03 is season 2.
_ARC = (TitleAlias("Show Curse", 1, 1), TitleAlias("Show Curse", 2, 3))


@pytest.mark.parametrize("aliases", [_ARC, _ARC[::-1]])
@pytest.mark.parametrize(
    ("name", "items"),
    [
        ("Show.Curse.S01E02.1080p.WEB-DL-GRP", {("s01e02",)}),
        ("Show.Curse.S03E02.1080p.WEB-DL-GRP", {("s02e02",)}),
        ("Show.Curse.S03.1080p.WEB-DL-GRP", {("s02e01", "s02e02", "s02e03")}),
        # Between two entries the lower one counts on; past the last, the last does.
        ("Show.Curse.S02E01.1080p.WEB-DL-GRP", {("s02e01",)}),
        ("Show.Curse.S04E01.1080p.WEB-DL-GRP", {("s03e01",)}),
        # No season stated: an absolute number is the series' own, a bare title no season.
        ("[Grp] Show Curse - 08 (1080p) [ABCD1234].mkv", {("s03e02",)}),
        ("[Grp] Show Curse (BD 1280x720 x264 AAC)", set[tuple[str, ...]]()),
    ],
)
def test_a_title_for_several_seasons_is_read_by_the_season_a_release_states(
    aliases: tuple[TitleAlias, ...], name: str, items: set[tuple[str, ...]]
) -> None:
    assert _claimed(_record(*aliases), name) == items


def test_a_season_below_every_entry_of_a_title_is_not_its_release() -> None:
    record = _record(TitleAlias("Show Curse", 1, 2), TitleAlias("Show Curse", 3, 3))

    assert _claimed(record, "Show.Curse.S01E01.1080p.WEB-DL-GRP") == set()
    assert _claimed(record, "Show.Curse.S02E01.1080p.WEB-DL-GRP") == {("s01e01",)}


def test_a_title_for_several_seasons_is_searched_by_the_requested_ones_entry() -> None:
    record = _record(*_ARC)

    assert _queries(record, "s01e01", "s01e02") == ["Show S01", "Show Curse S01"]
    assert _queries(record, "s02e02") == ["Show S02E02", "Show Curse S03E02"]
    assert _queries(record, "s03e01") == ["Show S03E01"]
    # Entries with no release season are told apart by the TVDB one, so it is
    # asked for even where the episode's scene season is another entry's.
    plain = _record(
        TitleAlias("Show Curse", 1),
        TitleAlias("Show Curse", 2),
        scene=(SceneNumber("s02e01", 1, 3),),
    )
    assert _queries(plain, "s02e01") == ["Show S01E03", "Show Curse S02E01"]
    assert _claimed(plain, "Show.Curse.S02E01.1080p.WEB-DL-GRP") == {("s02e01",)}


def test_repeated_titles_do_not_use_up_the_search_titles() -> None:
    repeated = tuple(TitleAlias("Show Curse", 2, season) for season in range(1, 9))
    record = _record(*repeated, TitleAlias("Other"))

    assert _queries(record, "s02e01")[-1] == "Other S02E01"


@pytest.mark.parametrize(
    "aliases",
    [
        (TitleAlias("Show Curse", 1), TitleAlias("show curse!")),
        (TitleAlias("Show Curse"), TitleAlias("Show Curse", 1)),
        (TitleAlias("Show Curse", 1, 3), TitleAlias("Show Curse", 2, 3)),
        (TitleAlias("Show Curse", 1, 2), TitleAlias("Show Curse", 2)),
    ],
)
def test_entries_a_release_could_not_tell_apart_are_refused(
    aliases: tuple[TitleAlias, ...],
) -> None:
    with pytest.raises(ValueError, match="ambiguous title binding"):
        TvModule("tv", (_record(*aliases),))


def test_every_entry_of_a_title_is_stored_in_order(tmp_path: Path) -> None:
    database = tmp_path / "library.db"
    migrate(database)
    store = LibraryStore(engine=create_library_engine(database))
    store.add_tv(_record(*_ARC, TitleAlias("Other")))
    held = store.tv_record(SHOW)
    store.close()

    assert held.aliases == (*_ARC, TitleAlias("Other"))
