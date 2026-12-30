"""Scene numbering a person enters per episode.

Upstream matches a release by an episode's scene numbers before its TVDB
numbers (``ParsingService.GetStandardEpisodes``, ``GetAnimeEpisodes`` and the
full-season ``GetEpisodesBySceneSeason``). The series here is one long TVDB
season whose second half the scene names season 2, the common anime case.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from solarr.api.app import create_app
from solarr.media import ClaimCoordinator, EpisodeRecord, LibraryTarget, MediaItem
from solarr.media.tv import SceneNumber, TitleAlias, TvModule, TvRecord
from solarr.storage.database import LibraryStore, migrate

SERIES = LibraryTarget("tv", "show")


def _episodes(count: int = 26) -> tuple[EpisodeRecord, ...]:
    return tuple(
        EpisodeRecord(MediaItem(SERIES, f"s01e{number:02}"), 1, number, absolute_numbers=(number,))
        for number in range(1, count + 1)
    )


def _second_half() -> tuple[SceneNumber, ...]:
    """TVDB S01E14-S01E26 are scene S02E01-S02E13."""

    return tuple(
        SceneNumber(f"s01e{number:02}", season=2, number=number - 13) for number in range(14, 27)
    )


def _module(scene: tuple[SceneNumber, ...] | None) -> TvModule:
    record = TvRecord(SERIES, "Show", (TitleAlias("Show Alias"),), _episodes(), scene_numbers=scene)
    return TvModule("tv", (record,))


def _claimed(module: TvModule, name: str) -> set[tuple[str, ...]]:
    claims = ClaimCoordinator((module,)).resolve(name)
    return {tuple(item.key for item in claim.items) for claim in claims}


def test_a_release_named_by_scene_numbers_is_the_episode_entered_for_them() -> None:
    module = _module(_second_half())

    assert _claimed(module, "Show.S02E01.1080p.WEB-DL-GRP") == {("s01e14",)}
    assert _claimed(module, "Show.S02E02E03.1080p.WEB-DL-GRP") == {("s01e15", "s01e16")}
    # A number no scene entry has is TVDB's, as upstream falls back.
    assert _claimed(module, "Show.S01E05.1080p.WEB-DL-GRP") == {("s01e05",)}


def test_without_scene_numbers_a_release_is_read_by_tvdb_numbering() -> None:
    module = _module(None)

    assert _claimed(module, "Show.S02E01.1080p.WEB-DL-GRP") == set()
    assert _claimed(module, "Show.S01E14.1080p.WEB-DL-GRP") == {("s01e14",)}


def test_a_scene_season_pack_is_the_episodes_numbered_into_that_season() -> None:
    module = _module(_second_half())

    assert _claimed(module, "Show.S02.1080p.BluRay.x264-GRP") == {
        tuple(f"s01e{number:02}" for number in range(14, 27))
    }
    # The first half has no entries but shares a TVDB season with entries, so
    # it is scene season 1, as TheXEM would map it: the pack is not all 26.
    assert _claimed(module, "Show.S01.1080p.BluRay.x264-GRP") == {
        tuple(f"s01e{number:02}" for number in range(1, 14))
    }
    # A TVDB season with no entries is read as TVDB's.
    two = _two_season_module_with_plain_second_season()
    assert _claimed(two, "Show.S03.1080p.BluRay.x264-GRP") == set()
    assert _claimed(two, "Show.S02.1080p.BluRay.x264-GRP") == {
        tuple(f"s01e{number:02}" for number in range(14, 27))
    }


def test_a_special_entered_as_a_seasons_last_episode_joins_its_pack() -> None:
    """A TVDB special the scene numbers S01E13 is in the S01 pack with the
    twelve episodes that keep their TVDB numbers."""

    episodes = (*_episodes(12), EpisodeRecord(MediaItem(SERIES, "s00e01"), 0, 1))
    record = TvRecord(SERIES, "Show", (), episodes, scene_numbers=(SceneNumber("s00e01", 1, 13),))
    module = TvModule("tv", (record,))

    [claimed] = _claimed(module, "Show.S01.1080p.BluRay.x264-GRP")
    assert sorted(claimed) == sorted(("s00e01", *(f"s01e{number:02}" for number in range(1, 13))))
    assert _claimed(module, "Show.S01E13.1080p.WEB-DL-GRP") == {("s00e01",)}


def test_one_scene_number_given_to_two_episodes_is_both() -> None:
    """A scene double episode TVDB splits in two."""

    module = _module((SceneNumber("s01e01", 1, 1), SceneNumber("s01e02", 1, 1)))

    assert _claimed(module, "Show.S01E01.1080p.WEB-DL-GRP") == {("s01e01", "s01e02")}


def test_an_anime_number_in_a_scene_season_is_its_scene_episode() -> None:
    """``GetAnimeEpisodes``: a season above 1 with no episode numbers reads the
    number as that season's scene episode, then its TVDB episode."""

    module = _module(_second_half())

    assert ("s01e14",) in _claimed(module, "[SubsPlease] Show Season 2 - 01 (1080p) [ABCD1234].mkv")


def test_an_anime_number_is_an_entered_scene_absolute_number_first() -> None:
    module = _module((SceneNumber("s01e20", absolute=5),))

    assert _claimed(module, "[SubsPlease] Show - 05 (1080p) [ABCD1234].mkv") == {("s01e20",)}
    # Another number is TVDB's absolute number.
    assert _claimed(module, "[SubsPlease] Show - 06 (1080p) [ABCD1234].mkv") == {("s01e06",)}


def test_a_scene_absolute_number_two_episodes_share_is_read_by_tvdb() -> None:
    """Upstream allows several results only behind a scene name mapping."""

    module = _module((SceneNumber("s01e20", absolute=5), SceneNumber("s01e21", absolute=5)))

    assert _claimed(module, "[SubsPlease] Show - 05 (1080p) [ABCD1234].mkv") == {("s01e05",)}


def _two_season_module_with_plain_second_season() -> TvModule:
    """The second half of TVDB season 1 is scene season 2; TVDB season 2 has
    no entries."""

    episodes = (
        *_episodes(),
        *(
            EpisodeRecord(MediaItem(SERIES, f"s02e{number:02}"), 2, number)
            for number in range(1, 13)
        ),
    )
    return TvModule("tv", (TvRecord(SERIES, "Show", (), episodes, scene_numbers=_second_half()),))


def _two_season_module() -> TvModule:
    """TVDB season 1 has 26 episodes and season 2 twelve. The scene names
    S01E14-S01E26 season 2 and TVDB season 2 season 3; a title is scoped to
    TVDB season 2."""

    episodes = (
        *_episodes(),
        *(
            EpisodeRecord(MediaItem(SERIES, f"s02e{number:02}"), 2, number)
            for number in range(1, 13)
        ),
    )
    scene = (
        *_second_half(),
        *(SceneNumber(f"s02e{number:02}", season=3, number=number) for number in range(1, 13)),
    )
    record = TvRecord(
        SERIES,
        "Show",
        (TitleAlias("Show Kanketsu-hen", season=2),),
        episodes,
        scene_numbers=scene,
    )
    return TvModule("tv", (record,))


def test_a_scene_number_outside_a_titles_season_falls_back_to_tvdb() -> None:
    """A title's season is a TVDB season (ADR-0075). A scene number that lands
    outside it is a miss, and the TVDB number of that season is read."""

    module = _two_season_module()

    assert _claimed(module, "[Grp] Show Kanketsu-hen - 01 (1080p) [ABCD1234].mkv") == {("s02e01",)}
    assert _claimed(module, "Show.Kanketsu-hen.S02E01.1080p.WEB-DL-GRP") == {("s02e01",)}
    # The series title has no season, so its scene number stands.
    assert _claimed(module, "Show.S02E01.1080p.WEB-DL-GRP") == {("s01e14",)}


@pytest.mark.parametrize(
    ("entries", "message"),
    [
        ((SceneNumber("s09e09", 1, 1),), "names no episode"),
        ((SceneNumber("s01e01", 1, 1), SceneNumber("s01e01", 2, 1)), "two scene numbers"),
        ((SceneNumber("s01e01", season=1),), "given together"),
        ((SceneNumber("s01e01"),), "season and episode or an absolute"),
        ((SceneNumber("s01e01", absolute=-1),), "negative"),
    ],
)
def test_an_invalid_scene_number_is_refused(entries: tuple[SceneNumber, ...], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        _module(entries)


def test_scene_numbers_are_kept_by_a_write_that_does_not_state_them(tmp_path: Path) -> None:
    """A refresh or a series edit states no scene numbering, so the held entries
    of the episodes it still has stay; only the editor's list replaces them."""

    database = tmp_path / "library.db"
    migrate(database)
    store = LibraryStore(database)
    entered = (SceneNumber("s01e14", 2, 1), SceneNumber("s01e20", absolute=5))
    store.add_tv(TvRecord(SERIES, "Show", (), _episodes(), scene_numbers=entered))
    assert store.tv_record(SERIES).scene_numbers == entered

    # A refresh that no longer lists episode 20 keeps episode 14's entry only.
    store.replace_tv(TvRecord(SERIES, "Show", (), _episodes(19)))
    assert store.tv_record(SERIES).scene_numbers == (SceneNumber("s01e14", 2, 1),)

    store.replace_tv(replace(store.tv_record(SERIES), scene_numbers=()))
    assert store.tv_record(SERIES).scene_numbers == ()


HEADERS = {"X-Api-Key": "api-secret"}


def test_scene_numbers_entered_through_the_api_match_releases_and_reach_compat(
    tmp_path: Path,
) -> None:
    with TestClient(create_app(tmp_path / "library.db", "api-secret")) as client:
        added = client.post(
            "/api/v1/series",
            headers=HEADERS,
            json={
                "key": "show",
                "title": "Show",
                "episodes": [
                    {"key": f"s01e{number:02}", "season": 1, "number": number}
                    for number in range(1, 27)
                ],
            },
        )
        assert added.status_code == 200, added.text

        saved = client.put(
            "/api/v1/series/show/scene-numbers",
            headers=HEADERS,
            json={
                "scene_numbers": [
                    {"episode": "s01e15", "season": 2, "number": 2},
                    {"episode": "s01e14", "season": 2, "number": 1, "absolute": 14},
                ]
            },
        )
        refused = client.put(
            "/api/v1/series/show/scene-numbers",
            headers=HEADERS,
            json={"scene_numbers": [{"episode": "s01e14", "season": 2}]},
        )
        resolved = client.post(
            "/api/v1/resolve", headers=HEADERS, json={"input": "Show.S02E01.1080p.WEB-DL-GRP"}
        )
        series = client.get("/sonarr/api/v3/series", headers=HEADERS).json()[0]
        episodes = client.get(
            "/sonarr/api/v3/episode", headers=HEADERS, params={"seriesId": series["id"]}
        ).json()

    assert saved.status_code == 200, saved.text
    # Answered in episode order, whatever order they were sent in.
    assert saved.json()["scene_numbers"] == [
        {
            "episode": "s01e14",
            "season": 2,
            "number": 1,
            "absolute": 14,
            "source": "manual",
            "unverified": False,
        },
        {
            "episode": "s01e15",
            "season": 2,
            "number": 2,
            "absolute": None,
            "source": "manual",
            "unverified": False,
        },
    ]
    assert refused.status_code in {400, 422}, refused.text
    assert [claim["items"] for claim in resolved.json()["claims"]] == [["s01e14"]]
    assert series["useSceneNumbering"] is True
    by_number = {row["episodeNumber"]: row for row in episodes}
    fourteenth = list(by_number[14])
    # Upstream's key order, a null scene number omitted.
    assert fourteenth[fourteenth.index("sceneAbsoluteEpisodeNumber") :][:4] == [
        "sceneAbsoluteEpisodeNumber",
        "sceneEpisodeNumber",
        "sceneSeasonNumber",
        "unverifiedSceneNumbering",
    ]
    assert (by_number[14]["sceneSeasonNumber"], by_number[14]["sceneEpisodeNumber"]) == (2, 1)
    assert "sceneAbsoluteEpisodeNumber" not in by_number[15]
    assert "sceneSeasonNumber" not in by_number[1]


def _items(*numbers: int) -> tuple[MediaItem, ...]:
    return tuple(MediaItem(SERIES, f"s01e{number:02}") for number in numbers)


def test_an_episode_with_scene_numbers_is_searched_by_them() -> None:
    """Upstream asks for ``SceneSeasonNumber ?? SeasonNumber`` and
    ``SceneEpisodeNumber ?? EpisodeNumber``."""

    module = _module(_second_half())

    [query, *_] = module.search_queries(_items(14))
    assert (query.query, query.season, query.episode) == ("Show S02E01", 2, 1)
    [query, *_] = module.search_queries(_items(5))
    assert (query.query, query.season, query.episode) == ("Show S01E05", 1, 5)


def test_a_season_search_asks_for_the_scene_season_its_episodes_are_numbered_into() -> None:
    module = _module(_second_half())

    scoped = {(query.season, query.episode) for query in module.search_queries(_items(14, 15, 16))}
    assert scoped == {(2, None)}
    # A request spanning both halves asks each season once.
    spanning = module.search_queries(_items(12, 13, 14, 15))
    assert [query.query for query in spanning if query.title == "Show"] == ["Show S01", "Show S02"]


def test_episodes_sharing_a_scene_number_are_one_query() -> None:
    module = _module((SceneNumber("s01e01", 1, 1), SceneNumber("s01e02", 1, 1)))

    queries = module.search_queries(_items(1, 2))
    assert [query.query for query in queries if query.title == "Show"] == ["Show S01E01"]
