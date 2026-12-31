from __future__ import annotations

import json
import sqlite3
from datetime import UTC, date, datetime
from pathlib import Path

from solarr.media import LibraryTarget
from solarr.storage.database import create_library_engine, migrate
from solarr.storage.metadata import StoredTargetMetadata, TargetMetadataStore
from solarr_plugin_api import (
    EpisodeMetadata,
    MetadataCollection,
    MetadataCredit,
    MetadataIdentifier,
    MetadataKind,
    MetadataResult,
)


def test_target_metadata_round_trips_audiobook_fields_and_reads_legacy_rows(
    tmp_path: Path,
) -> None:
    database = tmp_path / "library.db"
    migrate(database)
    engine = create_library_engine(database)
    try:
        store = TargetMetadataStore(engine)

        refreshed = datetime(2026, 12, 28, 12, 0, tzinfo=UTC)
        book_target = LibraryTarget("audiobook", "B08G9PRS1K")
        audiobook = MetadataResult(
            kind=MetadataKind.AUDIOBOOK,
            title="The Fellowship of the Ring",
            identifiers=(MetadataIdentifier("audible", "B08G9PRS1K"),),
            year=2021,
            overview="First volume of The Lord of the Rings.",
            runtime_minutes=1358,
            collection=MetadataCollection(
                "The Lord of the Rings",
                MetadataIdentifier("audible", "B07H2D1W3F"),
                position="1",
            ),
            credits=(
                MetadataCredit("author", "J. R. R. Tolkien"),
                MetadataCredit("narrator", "Andy Serkis"),
            ),
            publisher="HarperAudio",
            release_date=date(2021, 9, 16),
            abridged=False,
        )
        store.record(StoredTargetMetadata(book_target, audiobook, "audible", refreshed))

        stored = store.get(book_target)
        assert stored is not None
        assert stored.result == audiobook
        assert store.summary(book_target) == audiobook
        assert store.summaries()[book_target] == audiobook
        assert store.for_owner("audiobook")[book_target].result == audiobook

        # Raw pre-Plan-3 row lacking credits, publisher, release_date, abridged,
        # original_country, and collection.position.
        legacy_target = LibraryTarget("movie", "tmdb:120")
        legacy_payload = {
            "kind": "movie",
            "title": "The Fellowship of the Ring",
            "identifiers": [{"namespace": "tmdb", "value": "120"}],
            "original_title": "The Lord of the Rings: The Fellowship of the Ring",
            "original_language": "en",
            "year": 2001,
            "overview": "A meek Hobbit from the Shire.",
            "runtime_minutes": 178,
            "genres": ["Fantasy"],
            "alternate_titles": [],
            "status": "released",
            "network": "",
            "theatrical_release": "2001-12-19",
            "physical_release": None,
            "digital_release": None,
            "images": [],
            "website": "",
            "trailer_id": "",
            "studio": "New Line Cinema",
            "certification": "PG-13",
            "keywords": [],
            "ratings": [],
            "collection": {
                "title": "The Lord of the Rings Collection",
                "identifier": {"namespace": "tmdb", "value": "119"},
            },
            "popularity": 100.0,
            "episodes": [],
        }
        with sqlite3.connect(database) as connection:
            connection.execute(
                "INSERT INTO target_metadata "
                "(owner, target_key, provider_instance_key, refreshed, result_json) "
                "VALUES (?, ?, ?, ?, ?)",
                (
                    legacy_target.owner,
                    legacy_target.key,
                    "tmdb",
                    "2026-01-01 00:00:00",
                    json.dumps(legacy_payload),
                ),
            )

        legacy = store.get(legacy_target)
        assert legacy is not None
        assert legacy.result.original_country == ""
        assert legacy.result.credits == ()
        assert legacy.result.publisher == ""
        assert legacy.result.release_date is None
        assert legacy.result.abridged is None
        assert legacy.result.collection == MetadataCollection(
            "The Lord of the Rings Collection",
            MetadataIdentifier("tmdb", "119"),
            position="",
        )
        assert store.summary(legacy_target) == legacy.result
        assert store.summaries()[legacy_target] == legacy.result
        assert store.for_owner("movie")[legacy_target].result == legacy.result
    finally:
        engine.dispose()


def test_target_metadata_keeps_episode_images_and_reads_episodes_recorded_without(
    tmp_path: Path,
) -> None:
    database = tmp_path / "library.db"
    migrate(database)
    engine = create_library_engine(database)
    try:
        store = TargetMetadataStore(engine)
        target = LibraryTarget("tv", "tvdb:1")
        pilot = EpisodeMetadata(
            MetadataIdentifier("tvdb", "11"), 1, 1, "Pilot", image_url="https://img.invalid/1.jpg"
        )
        series = MetadataResult(
            MetadataKind.SERIES, "A Series", (MetadataIdentifier("tvdb", "1"),), episodes=(pilot,)
        )
        store.record(
            StoredTargetMetadata(target, series, "tvdb", datetime(2026, 12, 28, tzinfo=UTC))
        )
        stored = store.get(target)
        assert stored is not None
        assert stored.result == series

        with sqlite3.connect(database) as connection:
            ((raw,),) = connection.execute("SELECT result_json FROM target_metadata").fetchall()
            document = json.loads(raw)
            del document["episodes"][0]["image_url"]
            connection.execute(
                "UPDATE target_metadata SET result_json = ?", (json.dumps(document),)
            )
    finally:
        engine.dispose()

    engine = create_library_engine(database)
    try:
        legacy = TargetMetadataStore(engine).get(target)
        assert legacy is not None
        (episode,) = legacy.result.episodes
        assert (episode.title, episode.image_url) == ("Pilot", "")
    finally:
        engine.dispose()
