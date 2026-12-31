"""What each media type offers a request, and when it refuses one."""

from __future__ import annotations

from datetime import date

import pytest

from solarr.library.writes import item_key_from_external_ids
from solarr.media import (
    AudiobookEdition,
    AudiobookModule,
    AudiobookRecord,
    DescribingModule,
    EpisodeRecord,
    ItemDescription,
    LibraryTarget,
    MediaItem,
    MovieEdition,
    MovieModule,
    MovieRecord,
    RequestableModule,
    TvModule,
    TvRecord,
)
from solarr_plugin_api import (
    EpisodeMetadata,
    MetadataIdentifier,
    MetadataKind,
    MetadataResult,
)

SERIES = LibraryTarget("tv", "series")
MOVIE = LibraryTarget("movie", "film")
BOOK = LibraryTarget("audiobook", "book")


def _series_metadata(*episodes: EpisodeMetadata) -> MetadataResult:
    return MetadataResult(
        MetadataKind.SERIES, "A Series", (MetadataIdentifier("tvdb", "1"),), episodes=episodes
    )


def _listed(season: int, number: int, namespace: str = "tvdb") -> EpisodeMetadata:
    identifier = MetadataIdentifier(namespace, f"{season}{number:02d}")
    return EpisodeMetadata(identifier, season, number, "", date(2020, 1, number))


def _episode(season: int, number: int, key: str) -> EpisodeRecord:
    return EpisodeRecord(MediaItem(SERIES, key), season, number, air_date=date(2020, 1, number))


def _tv(*locators: tuple[int, int]) -> TvModule:
    episodes = tuple(_episode(s, n, f"s{s:02d}e{n:02d}") for s, n in locators)
    return TvModule("tv", (TvRecord(SERIES, "A Series", (), episodes),))


def _metadata(kind: MetadataKind, *identifiers: tuple[str, str]) -> MetadataResult:
    ids = identifiers or (("tmdb", "1"),)
    return MetadataResult(kind, "A Title", tuple(MetadataIdentifier(*one) for one in ids))


def _movie(*, default: bool = True) -> MovieModule:
    editions = (
        MovieEdition(MediaItem(MOVIE, "theatrical"), ("Theatrical",), is_default=default),
        MovieEdition(MediaItem(MOVIE, "directors-cut"), ("Director's Cut",)),
    )
    return MovieModule("movie", (MovieRecord(MOVIE, "A Film", (), 2000, editions),))


def _book() -> AudiobookModule:
    editions = (
        AudiobookEdition(
            MediaItem(BOOK, "default"),
            is_default=True,
            audible_asin="B000000001",
            audible_region="us",
        ),
        AudiobookEdition(
            MediaItem(BOOK, "second"),
            ("Second",),
            audible_asin="B000000002",
            audible_region="us",
        ),
    )
    record = AudiobookRecord(BOOK, "A Book", (), 2000, editions, asin="B000000001")
    return AudiobookModule("audiobook", (record,))


def test_every_media_type_can_be_requested() -> None:
    for module in (_tv((1, 1)), _movie(), _book()):
        assert isinstance(module, RequestableModule)


def test_tv_offers_seasons_with_episodes_and_no_specials() -> None:
    undated = EpisodeMetadata(MetadataIdentifier("tvdb", "301"), 3, 1, "")
    metadata = _series_metadata(_listed(2, 1), _listed(0, 1), _listed(1, 1), undated)
    module = _tv((0, 1), (1, 1), (2, 1), (3, 1))

    parts = module.request_parts(metadata)

    assert parts is not None
    assert [part.key for part in parts] == ["season-1", "season-2", "season-3"]
    shown = [entry.group for entry in module.presentation(SERIES).items]
    assert list(parts) == [group for group in shown if group and group.kind == "season"]


def test_a_series_with_only_specials_offers_nothing() -> None:
    module = _tv((0, 1))

    assert module.request_parts(_series_metadata(_listed(0, 1))) == ()
    assert module.request_parts(_series_metadata()) == ()


def test_movies_and_audiobooks_divide_nothing() -> None:
    assert _movie().request_parts(_metadata(MetadataKind.MOVIE)) is None
    assert _book().request_parts(_metadata(MetadataKind.AUDIOBOOK)) is None


def test_a_season_names_its_episodes() -> None:
    module = _tv((0, 1), (1, 1), (1, 2), (2, 1))

    assert module.requested_items(SERIES, "season-1") == ("s01e01", "s01e02")
    assert module.requested_items(SERIES, "season-9") == ()
    assert module.requested_items(SERIES, "specials") == ()
    assert module.requested_items(SERIES, None) == ()


def test_the_default_edition_is_what_is_requested() -> None:
    assert _movie().requested_items(MOVIE, None) == ("theatrical",)
    assert _book().requested_items(BOOK, None) == ("default",)
    # An undivided title has no parts to name.
    assert _movie().requested_items(MOVIE, "season-1") == ()
    assert _book().requested_items(BOOK, "season-1") == ()

    # An audiobook always has a default edition; a movie may not.
    undivided = _movie(default=False)
    assert undivided.requested_items(MOVIE, None) == ()
    refusal = undivided.request_refusal(MOVIE, _metadata(MetadataKind.MOVIE), ())
    assert refusal is not None and "default edition" in refusal
    assert _movie().request_refusal(MOVIE, _metadata(MetadataKind.MOVIE), ()) is None


@pytest.mark.parametrize(
    ("identifiers", "refused"),
    [
        ((("audible", "us:B000000002"),), True),
        ((("asin", "B000000002"),), True),
        ((("audible", "us:B000000001"),), False),
        ((("asin", "B000000001"),), False),
        # The default edition is among them.
        ((("audible", "us:B000000002"), ("asin", "B000000001")), False),
        # No edition's ids: not another edition.
        ((("audible", "us:B000000009"),), False),
        ((("audible", "uk:B000000002"),), False),
        ((("isbn", "9780000000000"),), False),
    ],
)
def test_ids_of_another_edition_are_refused(
    identifiers: tuple[tuple[str, str], ...], refused: bool
) -> None:
    metadata = _metadata(MetadataKind.AUDIOBOOK, *identifiers)

    assert (_book().request_refusal(BOOK, metadata, ()) is not None) is refused


def test_a_movie_is_not_refused_for_its_ids() -> None:
    metadata = _metadata(MetadataKind.MOVIE, ("tmdb", "999"), ("imdb", "tt0000999"))

    assert _movie().request_refusal(MOVIE, metadata, ()) is None


def test_other_numbering_or_unlisted_season_is_refused() -> None:
    module = _tv((1, 1), (1, 2))
    own = _series_metadata(_listed(1, 1), _listed(1, 2), _listed(2, 1))

    assert module.request_refusal(SERIES, own, ("season-1",)) is None
    unheld = module.request_refusal(SERIES, own, ("season-1", "season-2"))
    assert unheld is not None and "season-2" in unheld

    other = _series_metadata(_listed(1, 1, "tvmaze"))
    numbered = module.request_refusal(SERIES, other, ("season-1",))
    assert numbered is not None and "numbers episodes by tvmaze" in numbered


def test_a_catalog_of_mixed_numberings_is_refused() -> None:
    keys = tuple(
        item_key_from_external_ids((MetadataIdentifier(namespace, "1"),))
        for namespace in ("tvdb", "tvmaze")
    )
    episodes = tuple(_episode(1, number, key) for number, key in enumerate(keys, 1))
    module = TvModule("tv", (TvRecord(SERIES, "A Series", (), episodes),))

    refusal = module.request_refusal(SERIES, _series_metadata(_listed(1, 1)), ("season-1",))

    assert refusal is not None and "mixes numberings" in refusal


def test_a_movies_only_edition_is_its_default_though_not_flagged() -> None:
    edition = MovieEdition(MediaItem(MOVIE, "extended"), ("Extended",))
    module = MovieModule("movie", (MovieRecord(MOVIE, "A Film", (), 2000, (edition,)),))

    assert module.requested_items(MOVIE, None) == ("extended",)
    assert module.request_refusal(MOVIE, _metadata(MetadataKind.MOVIE), ()) is None


def test_a_default_edition_without_an_asin_has_the_records() -> None:
    editions = (
        AudiobookEdition(MediaItem(BOOK, "default"), is_default=True, audible_region="us"),
        AudiobookEdition(
            MediaItem(BOOK, "second"),
            ("Second",),
            audible_asin="B000000001",
            audible_region="us",
        ),
    )
    record = AudiobookRecord(BOOK, "A Book", (), 2000, editions, asin="B000000001")
    module = AudiobookModule("audiobook", (record,))
    metadata = _metadata(MetadataKind.AUDIOBOOK, ("audible", "us:B000000001"))

    assert module.request_refusal(BOOK, metadata, ()) is None


def test_a_series_describes_the_episodes_it_holds_by_their_number() -> None:
    held = tuple(
        EpisodeRecord(MediaItem(SERIES, key), season, number)
        for key, season, number in (("s01e01", 1, 1), ("other-id", 1, 2), ("untold", 1, 3))
    )
    module = TvModule("tv", (TvRecord(SERIES, "A Series", (), held),))
    metadata = _series_metadata(
        EpisodeMetadata(MetadataIdentifier("tvdb", "1"), 1, 1, "", overview="First."),
        # Listed twice: the first is the one the catalog took.
        EpisodeMetadata(MetadataIdentifier("tvdb", "9"), 1, 1, "", overview="Again."),
        EpisodeMetadata(MetadataIdentifier("tvdb", "2"), 1, 2, "", image_url="https://i.invalid/2"),
        EpisodeMetadata(MetadataIdentifier("tvdb", "3"), 1, 3, "Nothing told"),
        EpisodeMetadata(MetadataIdentifier("tvdb", "4"), 2, 1, "", overview="Not held."),
    )
    assert isinstance(module, DescribingModule)
    assert module.item_descriptions(SERIES, metadata) == (
        ItemDescription("s01e01", "First."),
        ItemDescription("other-id", image_url="https://i.invalid/2"),
    )
