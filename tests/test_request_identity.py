"""Which held title a request means."""

from __future__ import annotations

import sqlite3
from collections.abc import Generator
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import pytest
from sqlalchemy import Engine

from solarr.host import WriteCoordinator
from solarr.library.writes import LibraryWriteService
from solarr.media import AudiobookEdition, LibraryTarget, MediaItem, MovieEdition, MovieRecord
from solarr.quality.definitions import DEFAULT_AUDIOBOOK_PROFILE, DEFAULT_PROFILE
from solarr.requests.identity import CannotTell, HeldTitleFinder
from solarr.storage.database import LibraryStore
from solarr.storage.metadata import TargetMetadataStore
from solarr.storage.quality import QualityProfileStore
from solarr_plugin_api import MetadataIdentifier, MetadataKind, MetadataResult
from tests.test_library_writes import _audiobook_result, _engine, _series

NOW = datetime(2026, 12, 29, tzinfo=UTC)


@pytest.fixture
def engine(tmp_path: Path) -> Generator[Engine]:
    engine = _engine(tmp_path)
    QualityProfileStore(engine).add(DEFAULT_AUDIOBOOK_PROFILE)
    yield engine
    engine.dispose()


def _finder(engine: Engine) -> HeldTitleFinder:
    return HeldTitleFinder(engine, TargetMetadataStore(engine))


def _film(
    *identifiers: tuple[str, str], title: str = "Solaris", year: int | None = 1972
) -> MetadataResult:
    return MetadataResult(
        MetadataKind.MOVIE,
        title,
        tuple(MetadataIdentifier(*one) for one in identifiers),
        year=year,
    )


def _add_film(engine: Engine, result: MetadataResult) -> LibraryTarget:
    name = result.identifiers[0].value
    return (
        LibraryWriteService(engine, WriteCoordinator())
        .add_movie(
            result,
            owner="movie",
            provider_instance_key="tmdb",
            refreshed=NOW,
            root_folder_key="/media",
            profile_key=DEFAULT_PROFILE.key,
            path=f"/media/{name}",
        )
        .target
    )


def _add_book(engine: Engine, result: MetadataResult) -> LibraryTarget:
    name = result.identifiers[0].value
    return (
        LibraryWriteService(engine, WriteCoordinator())
        .add_audiobook(
            result,
            owner="audiobook",
            provider_instance_key="audible",
            refreshed=NOW,
            root_folder_key="/media",
            profile_key=DEFAULT_AUDIOBOOK_PROFILE.key,
            path=f"/media/{name}",
        )
        .target
    )


def _import_film(engine: Engine, key: str, **ids: int | str) -> LibraryTarget:
    """A title as an import leaves it: its own key and no stored metadata."""

    target = LibraryTarget("movie", key)
    edition = MovieEdition(MediaItem(target, "default"), is_default=True)
    record = MovieRecord(target, "Solaris", (), 1972, (edition,))
    tmdb = ids.get("tmdb")
    imdb = ids.get("imdb")
    LibraryStore(engine=engine).add_movie(
        replace(
            record,
            tmdb_id=tmdb if isinstance(tmdb, int) else None,
            imdb_id=imdb if isinstance(imdb, str) else None,
        )
    )
    return target


def test_a_title_is_found_by_any_id(engine: Engine) -> None:
    finder = _finder(engine)
    metadata = TargetMetadataStore(engine)

    column = _import_film(engine, "imported", tmdb=593, imdb="tt0069293")
    for identifier in (("tmdb", "593"), ("imdb", "tt0069293")):
        assert finder.find("movie", _film(identifier, title="Other", year=1)) == column
    # Ids are exact: neither another spelling nor another source's same number.
    assert finder.find("movie", _film(("tmdb", "0593"), title="Other")) is None
    assert finder.find("movie", _film(("tvmaze", "593"), title="Other")) is None
    assert finder.find("tv", _film(("tmdb", "593"), title="Other")) is None

    series = replace(_series(), identifiers=(MetadataIdentifier("tvmaze", "82"),))
    keyed = (
        LibraryWriteService(engine, WriteCoordinator())
        .add_series(
            series,
            owner="tv",
            provider_instance_key="tvmaze",
            refreshed=NOW,
            root_folder_key="/media",
            profile_key=DEFAULT_PROFILE.key,
            path="/media/Show Name",
        )
        .target
    )
    metadata.forget(keyed)
    assert finder.find("tv", series) == keyed

    stored = _add_film(engine, _film(("tmdb", "700"), title="Stalker"))
    kept = metadata.get(stored)
    assert kept is not None
    metadata.record(
        replace(
            kept,
            result=replace(
                kept.result,
                identifiers=(*kept.result.identifiers, MetadataIdentifier("wikidata", "Q1")),
            ),
        )
    )
    assert finder.find("movie", _film(("wikidata", "Q1"), title="Other")) == stored

    book = _add_book(engine, _audiobook_result("us", "B000000001"))
    library = LibraryStore(engine=engine)
    record = library.audiobook_record(book)
    second = AudiobookEdition(
        MediaItem(book, "second"),
        ("Second",),
        audible_asin="B000000002",
        audible_region="us",
    )
    library.replace_audiobook(replace(record, editions=(*record.editions, second)))
    assert finder.find("audiobook", _audiobook_result("US", "b000000002", title="Other")) == book


def test_stored_metadata_that_cannot_be_read_states_no_ids(engine: Engine, tmp_path: Path) -> None:
    _add_film(engine, _film(("tmdb", "593")))
    with sqlite3.connect(tmp_path / "library.db") as connection:
        connection.execute("UPDATE target_metadata SET result_json = 'not json'")

    assert _finder(engine).find("movie", _film(("tmdb", "1"), title="Other")) is None


def test_ids_naming_two_titles_are_refused(engine: Engine) -> None:
    _add_film(engine, _film(("tmdb", "593"), title="Solaris"))
    _add_film(engine, _film(("imdb", "tt0307479"), title="Solyaris", year=2002))

    with pytest.raises(CannotTell, match=r"Solaris.*Solyaris"):
        _finder(engine).find("movie", _film(("tmdb", "593"), ("imdb", "tt0307479")))


def test_namesakes_with_comparable_ids_are_different_titles(engine: Engine) -> None:
    _add_film(engine, _film(("tmdb", "593")))
    _add_book(engine, _audiobook_result("us", "B000000001"))
    finder = _finder(engine)

    assert finder.find("movie", _film(("tmdb", "2103"))) is None
    assert finder.find("movie", _film(("tmdb", "2103"), title="  SOLARIS ")) is None
    assert finder.find("audiobook", _audiobook_result("us", "B000000002")) is None


@pytest.mark.parametrize(
    ("title", "year"), [("Solaris", 1972), ("  SOLARIS ", 1972), ("Solaris", None)]
)
def test_a_namesake_under_another_source_is_refused(
    engine: Engine, title: str, year: int | None
) -> None:
    _add_film(engine, _film(("tmdb", "593")))

    with pytest.raises(CannotTell, match=r"Solaris.*tmdb:593"):
        _finder(engine).find("movie", _film(("other", "1"), title=title, year=year))


def test_a_held_namesake_without_ids_is_refused(engine: Engine) -> None:
    _import_film(engine, "bare")

    with pytest.raises(CannotTell, match="bare"):
        _finder(engine).find("movie", _film(("tmdb", "593")))


def test_another_name_or_year_is_no_namesake(engine: Engine) -> None:
    _import_film(engine, "bare")
    finder = _finder(engine)

    assert finder.find("movie", _film(("tmdb", "1"), title="Stalker")) is None
    assert finder.find("movie", _film(("tmdb", "1"), year=2002)) is None


def test_a_title_is_found_inside_an_open_write(engine: Engine) -> None:
    writes = WriteCoordinator()

    def run() -> None:
        added = _add_film(engine, _film(("tmdb", "593")))
        assert _finder(engine).find("movie", _film(("tmdb", "593"))) == added

    writes.run(run)


def _asin(namespace: str, value: str, title: str) -> MetadataResult:
    return replace(
        _audiobook_result("us", "B000000001", title=title),
        identifiers=(MetadataIdentifier(namespace, value),),
    )


@pytest.mark.parametrize("title", ["Dune", "Another Name"])
@pytest.mark.parametrize(
    ("namespace", "value"), [("audible", "uk:B000000001"), ("audible", "B000000001")]
)
def test_an_asin_held_under_another_region_is_refused(
    engine: Engine, namespace: str, value: str, title: str
) -> None:
    _add_book(engine, _audiobook_result("us", "B000000001"))

    with pytest.raises(CannotTell, match=r"us:B000000001"):
        _finder(engine).find("audiobook", _asin(namespace, value, title))


@pytest.mark.parametrize("title", ["Dune", "Another Name"])
def test_an_asin_held_without_a_region_is_refused(engine: Engine, title: str) -> None:
    book = _add_book(engine, _asin("audible", "B000000001", "Dune"))
    finder = _finder(engine)

    assert finder.find("audiobook", _asin("audible", "B000000001", title)) == book
    with pytest.raises(CannotTell, match=r"B000000001"):
        finder.find("audiobook", _asin("audible", "us:B000000001", title))


def test_the_decoded_documents_are_not_read_again(
    engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    stored = _add_film(engine, _film(("tmdb", "700"), ("wikidata", "Q1")))
    metadata = TargetMetadataStore(engine)
    metadata.summaries()

    def decode(*_args: object, **_kwargs: object) -> MetadataResult:
        raise AssertionError("a document was decoded again")

    monkeypatch.setattr("solarr.storage.metadata._deserialize", decode)

    finder = HeldTitleFinder(engine, metadata)
    assert finder.find("movie", _film(("wikidata", "Q1"), title="Other")) == stored


def test_ids_an_open_write_changed_are_seen_and_not_kept(engine: Engine) -> None:
    stored = _add_film(engine, _film(("tmdb", "700"), title="Stalker"))
    metadata = TargetMetadataStore(engine)
    finder = HeldTitleFinder(engine, metadata)
    asked = _film(("wikidata", "Q1"), title="Other")
    assert finder.find("movie", asked) is None

    def run() -> None:
        kept = metadata.get(stored)
        assert kept is not None
        identifiers = (*kept.result.identifiers, MetadataIdentifier("wikidata", "Q1"))
        metadata.record(replace(kept, result=replace(kept.result, identifiers=identifiers)))
        assert finder.find("movie", asked) == stored
        raise RuntimeError("roll back")

    with pytest.raises(RuntimeError, match="roll back"):
        WriteCoordinator().run(run)

    assert finder.find("movie", asked) is None
