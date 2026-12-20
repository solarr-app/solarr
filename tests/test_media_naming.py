from __future__ import annotations

from pathlib import PurePosixPath

import pytest

from solarr.media import (
    EpisodeRecord,
    LibraryTarget,
    MediaItem,
    MovieEdition,
    MovieModule,
    MovieRecord,
    TitleAlias,
    TvModule,
    TvRecord,
)
from solarr_plugin_api import SEARCH_KIND_MOVIE, IndexerQuery

_MOVIE = LibraryTarget("movie", "blade-runner")
_TV = LibraryTarget("tv", "show-name")


def _movie_module(year: int | None = 1982) -> MovieModule:
    return MovieModule(
        "movie",
        (
            MovieRecord(
                _MOVIE,
                "Blade Runner: Q?",
                (),
                year,
                (
                    MovieEdition(MediaItem(_MOVIE, "default"), is_default=True),
                    MovieEdition(MediaItem(_MOVIE, "final-cut"), ("Final Cut",)),
                ),
            ),
        ),
    )


def _tv_module() -> TvModule:
    return TvModule(
        "tv",
        (
            TvRecord(
                _TV,
                "Show Name",
                (),
                (
                    EpisodeRecord(MediaItem(_TV, "s01e01"), 1, 1),
                    EpisodeRecord(MediaItem(_TV, "s01e02"), 1, 2),
                    EpisodeRecord(MediaItem(_TV, "s02e01"), 2, 1),
                ),
            ),
        ),
    )


def test_movie_search_query_uses_title_and_year() -> None:
    module = _movie_module()
    assert module.search_query((MediaItem(_MOVIE, "default"),)) == "Blade Runner: Q? 1982"
    assert _movie_module(year=None).search_query((MediaItem(_MOVIE, "default"),)) == (
        "Blade Runner: Q?"
    )


def test_movie_import_layout_sanitizes_and_names_editions() -> None:
    module = _movie_module()
    default = module.import_layout((MediaItem(_MOVIE, "default"),))
    edition = module.import_layout((MediaItem(_MOVIE, "final-cut"),))

    assert default == PurePosixPath("Blade Runner Q (1982)") / "Blade Runner Q (1982)"
    assert edition == PurePosixPath("Blade Runner Q (1982)") / "Blade Runner Q (1982) - final-cut"

    with pytest.raises(ValueError, match="exactly one item"):
        module.import_layout((MediaItem(_MOVIE, "default"), MediaItem(_MOVIE, "final-cut")))
    with pytest.raises(LookupError, match="an item is not part of this movie"):
        module.import_layout((MediaItem(_MOVIE, "missing"),))


def test_tv_search_query_and_layout_cover_multi_episode_releases() -> None:
    module = _tv_module()
    single = (MediaItem(_TV, "s01e02"),)
    double = (MediaItem(_TV, "s01e02"), MediaItem(_TV, "s01e01"))

    assert module.search_query(single) == "Show Name S01E02"
    # Several episodes of one season are a season search, as upstream's
    # SeasonSearch; caller order cannot change it.
    assert module.search_query(double) == "Show Name S01"
    assert module.import_layout(single) == (
        PurePosixPath("Show Name") / "Season 01" / "Show Name - S01E02"
    )
    assert module.import_layout(double) == (
        PurePosixPath("Show Name") / "Season 01" / "Show Name - S01E01E02"
    )

    with pytest.raises(ValueError, match="exactly one season"):
        module.import_layout((MediaItem(_TV, "s01e01"), MediaItem(_TV, "s02e01")))
    with pytest.raises(LookupError, match="an episode is not part of this series"):
        module.import_layout((MediaItem(_TV, "s09e09"),))


def test_naming_rejects_cross_target_and_empty_item_sets() -> None:
    module = _tv_module()
    other = LibraryTarget("tv", "other")
    with pytest.raises(ValueError, match="at least one item"):
        module.search_query(())
    with pytest.raises(ValueError, match="more than one target"):
        module.search_query((MediaItem(_TV, "s01e01"), MediaItem(other, "s01e01")))


def test_tv_search_queries_include_only_applicable_aliases_and_bound_fanout() -> None:
    item = MediaItem(_TV, "s01e01")
    module = TvModule(
        "tv",
        (
            TvRecord(
                _TV,
                "My Bias, My Boss",
                (
                    TitleAlias("최애의 사원"),
                    TitleAlias("Season One", 1),
                    TitleAlias("Season Two", 2),
                    *(TitleAlias(f"Other Title {i}") for i in range(12)),
                ),
                (EpisodeRecord(item, 1, 1),),
            ),
        ),
    )
    queries = [query.query for query in module.search_queries((item,))]
    assert queries[:3] == ["My Bias, My Boss S01E01", "최애의 사원 S01E01", "Season One S01E01"]
    assert len(queries) == 8
    assert not any("Season Two" in query for query in queries)
    assert _movie_module().search_queries((MediaItem(_MOVIE, "default"),)) == (
        IndexerQuery("Blade Runner: Q? 1982", (2000,), kind=SEARCH_KIND_MOVIE),
    )
