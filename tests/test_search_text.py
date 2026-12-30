"""How each media kind spells a title for an indexer (ADR-0099)."""

from __future__ import annotations

import re
import unicodedata

import pytest

from solarr.media import LibraryTarget, MediaItem
from solarr.media.audiobook import AudiobookEdition, AudiobookModule, AudiobookRecord
from solarr.media.movie import MovieEdition, MovieModule, MovieRecord
from solarr.media.tv import EpisodeRecord, TitleAlias, TvModule, TvRecord
from solarr_plugin_api import IndexerQuery


def _movie(title: str) -> tuple[IndexerQuery, ...]:
    target = LibraryTarget("movie", "m")
    module = MovieModule(
        "movie",
        (
            MovieRecord(
                target,
                title,
                (),
                2001,
                (MovieEdition(MediaItem(target, "default"), is_default=True),),
            ),
        ),
    )
    return module.search_queries((MediaItem(target, "default"),))


def _series(title: str, *aliases: str) -> tuple[IndexerQuery, ...]:
    target = LibraryTarget("tv", "s")
    item = MediaItem(target, "s01e02")
    record = TvRecord(target, title, tuple(map(TitleAlias, aliases)), (EpisodeRecord(item, 1, 2),))
    return TvModule("tv", (record,)).search_queries((item,))


def _book(title: str, author: str = "Dan Brown") -> tuple[IndexerQuery, ...]:
    target = LibraryTarget("audiobook", "b")
    module = AudiobookModule(
        "audiobook",
        (
            AudiobookRecord(
                target,
                title,
                (),
                None,
                (AudiobookEdition(MediaItem(target, "default"), is_default=True),),
                authors=(author,) if author else (),
            ),
        ),
    )
    return module.search_queries((MediaItem(target, "default"),))


@pytest.mark.parametrize(
    ("title", "cleaned"),
    [
        ("Ocean's Eleven", "Oceans Eleven"),
        ("Ocean’s Eleven", "Oceans Eleven"),
        ("Fast & Furious", "Fast and Furious"),
        ("Q&A", "Q and A"),
        ("Amélie", "Amelie"),
        ("S.W.A.T.", "SWAT"),
        ("The Matrix", "Matrix"),
        ("Theodore", "Theodore"),
        ("Spider-Man: No Way Home", "Spider Man No Way Home"),
        # Marks that are part of the word stay, in one piece with it.
        ("ガンダム", "ガンダム"),
        ("हिन्दी मीडियम", "हिन्दी मीडियम"),
        ("기생충", "기생충"),
        ("進撃の巨人", "進撃の巨人"),
        ("Ёлки", "Елки"),
        # The same title typed with separate accents.
        ("Ame\u0301lie", "Amelie"),
    ],
)
def test_a_title_is_cleaned_for_a_search_engine(title: str, cleaned: str) -> None:
    assert _series(title)[0].search_title == cleaned


@pytest.mark.parametrize("title", ["...", "$", "The !", "❤\ufe0f"])
def test_a_title_with_nothing_left_after_cleaning_is_searched_as_written(title: str) -> None:
    assert [query.query for query in _book(title, author="")] == [title]
    # Even when the author triggers a second spelling, the symbol-only title stays intact.
    assert [query.query for query in _book(title, author="O'Reilly")] == [
        f"O'Reilly {title}",
        f"OReilly {title}",
    ]


@pytest.mark.parametrize(
    "title",
    [
        "Heat",
        "The Matrix",
        "Mr. Robot",
        "Spider-Man: No Way Home",
        "Star Wars: Episode IV - A New Hope",
        "ガンダム",
        "हिन्दी मीडियम",
        "기생충",
    ],
)
def test_a_title_with_the_same_words_is_not_spelled_twice(title: str) -> None:
    for queries in (_movie(title), _series(title), _book(title)):
        assert len(queries) == 1
        assert queries[0].respelled is False


def _tokens(text: str) -> set[str]:
    """What an indexer that splits on punctuation and wants every word compares."""

    return set(re.findall(r"\w+", unicodedata.normalize("NFC", text).casefold()))


@pytest.mark.parametrize(
    ("title", "names"),
    [
        ("Ocean's Eleven", ("Oceans.Eleven", "Ocean's Eleven")),
        ("Fast & Furious", ("Fast.and.Furious", "Fast & Furious")),
        ("Q&A", ("Q.and.A", "Q&A")),
        ("Amélie", ("Amelie", "Amélie")),
        ("S.W.A.T.", ("SWAT", "S.W.A.T")),
        ("The Matrix", ("The.Matrix",)),
        ("Mr. Robot", ("Mr.Robot",)),
    ],
)
def test_each_kind_finds_every_spelling_of_a_release(title: str, names: tuple[str, ...]) -> None:
    for name in names:
        for queries, release in (
            (_movie(title), f"{name}.2001.1080p.BluRay-GRP"),
            (_series(title), f"{name}.S01E02.1080p.WEB-GRP"),
            (_book(title), f"Dan Brown - {name} (M4B)"),
        ):
            found = [query for query in queries if _tokens(query.query) <= _tokens(release)]
            assert found, release
    for queries in (_movie(title), _series(title), _book(title)):
        # The text sent before stays first, and nothing is asked for twice.
        assert [query.respelled for query in queries] == [False, True][: len(names)]
        assert title in queries[0].query


def test_a_leading_search_operator_triggers_a_cleaned_spelling() -> None:
    title = "Re:ZERO -Starting Life in Another World-"
    assert [query.query for query in _series(title)] == [
        "Re:ZERO -Starting Life in Another World- S01E02",
        "Re ZERO Starting Life in Another World S01E02",
    ]
    assert [query.query for query in _movie(title)] == [
        "Re:ZERO -Starting Life in Another World- 2001",
        "Re ZERO Starting Life in Another World 2001",
    ]
    assert [query.query for query in _book("ReZERO -Starting Life in Another World-")] == [
        "Dan Brown ReZERO -Starting Life in Another World-",
        "Dan Brown ReZERO Starting Life in Another World",
    ]


def test_a_respelled_query_keeps_everything_but_the_text() -> None:
    written, respelling = _series("Grey's Anatomy")
    assert (written.query, respelling.query) == ("Grey's Anatomy S01E02", "Greys Anatomy S01E02")
    assert (written.title, written.search_title) == ("Grey's Anatomy", "Greys Anatomy")
    assert (respelling.title, respelling.season, respelling.episode) == ("Grey's Anatomy", 1, 2)
    assert (respelling.kind, respelling.categories) == (written.kind, written.categories)


def test_second_spellings_follow_every_title_and_skip_known_ones() -> None:
    queries = _series("Grey's Anatomy", "Anatomía de Grey")
    assert [query.query for query in queries] == [
        "Grey's Anatomy S01E02",
        "Anatomía de Grey S01E02",
        "Greys Anatomy S01E02",
        "Anatomia de Grey S01E02",
    ]
    already_listed = _series("The Handmaid's Tale", "Handmaids Tale", "Anatomía de Grey")
    assert [query.query for query in already_listed] == [
        "The Handmaid's Tale S01E02",
        "Handmaids Tale S01E02",
        "Anatomía de Grey S01E02",
        "Anatomia de Grey S01E02",
    ]


def test_second_spellings_sit_outside_the_query_limit() -> None:
    target = LibraryTarget("tv", "s")
    episodes = tuple(EpisodeRecord(MediaItem(target, f"s{s:02d}e01"), s, 1) for s in range(1, 5))
    aliases = tuple(TitleAlias(f"Alias's {i}") for i in range(1, 6))
    record = TvRecord(target, "Grey's Anatomy", aliases, episodes)
    queries = TvModule("tv", (record,)).search_queries(tuple(ep.item for ep in episodes))
    primary = [query for query in queries if not query.respelled]
    extra = [query for query in queries if query.respelled]
    assert len(primary) == 16
    assert len(extra) == 16
    assert [query.respelled for query in queries] == [False] * 16 + [True] * 16


@pytest.mark.parametrize(
    ("author", "title", "texts"),
    [
        # Cleaned first, the possessive would have hidden the name (#150).
        ("George Orwell", "George Orwell's 1984", ["George Orwell 1984"]),
        (
            "Gabriel García Márquez",
            "Gabriel García Márquez's Chronicle",
            ["Gabriel García Márquez Chronicle", "Gabriel Garcia Marquez Chronicle"],
        ),
        ("George R.R. Martin", "A Game of Thrones", ["George R.R. Martin A Game of Thrones"]),
        ("Stephen King", "The Stand", ["Stephen King The Stand"]),
        (
            "J. K. Rowling",
            "The Tales of Beedle & Bard",
            [
                "J. K. Rowling The Tales of Beedle & Bard",
                "J K Rowling Tales of Beedle and Bard",
            ],
        ),
    ],
)
def test_the_author_is_settled_before_the_cleaning(
    author: str, title: str, texts: list[str]
) -> None:
    assert [query.query for query in _book(title, author)] == texts


def test_the_name_a_download_is_shown_by_stays_as_written() -> None:
    movie_target = LibraryTarget("movie", "m")
    movie = MovieModule(
        "movie",
        (
            MovieRecord(
                movie_target,
                "Ocean's Eleven",
                (),
                2001,
                (MovieEdition(MediaItem(movie_target, "default"), is_default=True),),
            ),
        ),
    )
    assert movie.search_query((MediaItem(movie_target, "default"),)) == "Ocean's Eleven 2001"

    tv_target = LibraryTarget("tv", "s")
    episode = MediaItem(tv_target, "s01e02")
    tv = TvModule(
        "tv", (TvRecord(tv_target, "Grey's Anatomy", (), (EpisodeRecord(episode, 1, 2),)),)
    )
    assert tv.search_query((episode,)) == "Grey's Anatomy S01E02"

    book_target = LibraryTarget("audiobook", "b")
    book = AudiobookModule(
        "audiobook",
        (
            AudiobookRecord(
                book_target,
                "Angels & Demons",
                (),
                None,
                (AudiobookEdition(MediaItem(book_target, "default"), is_default=True),),
                authors=("Dan Brown",),
            ),
        ),
    )
    assert book.search_query((MediaItem(book_target, "default"),)) == "Dan Brown Angels & Demons"
