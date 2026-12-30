"""Removing a target takes its files with it, whichever transport asked.

Item files are keyed on a target's owner and key rather than on its row, so
nothing in the schema takes them with the target. Leaving each transport to
call ``ItemFileStore.forget_target`` after ``LibraryStore.remove_*`` made the
omission easy: the CLI never made that call, so a removal there left live
``episodeFile``/``movieFile`` projections pointing at a deleted target — the
stale reference ADR-0025 Decision 5 exists to prevent — and orphaned rows a
later target reusing the key would inherit.

The cleanup now lives in ``LibraryStore.remove_movie``/``remove_tv``, in the
transaction that deletes the target, so no transport can skip it. These tests
drive every transport that can remove a target through the same assertions, so
a new one that reintroduces its own removal path fails here.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import cast

import pytest
from sqlalchemy import Engine
from starlette.testclient import TestClient

from solarr.acquisition.blocklist import BlocklistEntry, ReleaseIdentity
from solarr.api.app import create_app
from solarr.files.records import ItemFile
from solarr.media import (
    EpisodeRecord,
    LibraryTarget,
    MediaItem,
    MovieEdition,
    MovieRecord,
    TvRecord,
)
from solarr.quality.definitions import QualityGroup, QualityProfile
from solarr.storage.blocklist import BlocklistStore
from solarr.storage.cleanup import CleanupStore
from solarr.storage.database import LibraryStore, create_library_engine, migrate
from solarr.storage.files import ItemFileStore
from solarr.storage.metadata import StoredTargetMetadata, TargetMetadataStore
from solarr.storage.projection import CompatResourceStore
from solarr.storage.quality import QualityProfileStore
from solarr_parser import Revision
from solarr_plugin_api import MetadataKind

from .compat_metadata import captured_blade_runner
from .conftest import run_cli

API_KEY = "0123456789abcdef0123456789abcdef"
AUTH = {"X-Api-Key": API_KEY}

SERIES = LibraryTarget("tv", "show-name")
MOVIE = LibraryTarget("movie", "blade-runner")
Remove = Callable[[Path, LibraryTarget], None]


def _item_file(target: LibraryTarget, item_key: str) -> ItemFile:
    return ItemFile(
        None,
        target,
        item_key,
        f"/library/{target.key}/{item_key}.mkv",
        "hdtv-720p",
        Revision(1, 0, False),
        None,
        0,
        "Release.Title-GROUP",
    )


def _seed(engine: Engine) -> None:
    library = LibraryStore(engine=engine)
    files = ItemFileStore(engine)
    library.add_tv(
        TvRecord(
            SERIES,
            "Show Name",
            (),
            (EpisodeRecord(MediaItem(SERIES, "s01e01"), 1, 1),),
        )
    )
    library.add_movie(
        MovieRecord(
            MOVIE,
            "Blade Runner",
            (),
            1982,
            (MovieEdition(MediaItem(MOVIE, "default"), is_default=True),),
        )
    )
    files.record(_item_file(SERIES, "s01e01"))
    files.record(_item_file(MOVIE, "default"))
    metadata = TargetMetadataStore(engine)
    answer = captured_blade_runner()
    metadata.record(StoredTargetMetadata(MOVIE, answer, "metadata", datetime.now(UTC)))
    metadata.record(
        StoredTargetMetadata(
            SERIES,
            replace(answer, kind=MetadataKind.SERIES, title="Show Name"),
            "metadata",
            datetime.now(UTC),
        )
    )
    profiles = QualityProfileStore(engine)
    profiles.add(QualityProfile(None, "removal", "Removal", (QualityGroup(("webdl-1080p",)),)))
    profiles.assign(SERIES, "removal")
    profiles.assign(MOVIE, "removal")
    for target in (SERIES, MOVIE):
        CleanupStore(engine).set_excluded(target, True)
    blocklist = BlocklistStore(engine)
    for target, item in ((SERIES, "s01e01"), (MOVIE, "default")):
        blocklist.block(
            BlocklistEntry(
                "",
                target,
                (item,),
                ReleaseIdentity(f"{target.key}.1080p-GRP", "torrent", "indexer", 1),
                "fake",
                datetime.now(UTC),
            )
        )


def _remove_through_the_api(database: Path, target: LibraryTarget) -> None:
    collection = "series" if target.owner == "tv" else "movies"
    with TestClient(create_app(database, API_KEY)) as client:
        answer = client.delete(f"/api/v1/{collection}/{target.key}", headers=AUTH)
        assert answer.status_code == 200, answer.text


def _remove_through_the_store(database: Path, target: LibraryTarget) -> None:
    engine = create_library_engine(database)
    try:
        library = LibraryStore(engine=engine)
        if target.owner == "tv":
            library.remove_tv(target)
        else:
            library.remove_movie(target)
    finally:
        engine.dispose()


def _remove_through_the_cli(database: Path, target: LibraryTarget) -> None:
    kind = "series" if target.owner == "tv" else "movie"
    result = run_cli("--database", str(database), kind, "remove", target.key)
    assert result.returncode == 0, result.stderr
    answer = cast(dict[str, object], json.loads(result.stdout))
    assert answer["removed"] is True


# Each user transport reaches the same store transaction. The direct store row
# proves transaction ownership without the service's defensive cleanup masking it.
TRANSPORTS: dict[str, tuple[Remove, bool]] = {
    "store": (_remove_through_the_store, False),
    "api": (_remove_through_the_api, True),
    "cli": (_remove_through_the_cli, True),
}
_CASES = pytest.mark.parametrize(
    ("remove", "removes_profile"), TRANSPORTS.values(), ids=TRANSPORTS.keys()
)


@pytest.fixture
def database(tmp_path: Path) -> Path:
    created = tmp_path / "library.db"
    migrate(created)
    engine = create_library_engine(created)
    try:
        _seed(engine)
    finally:
        engine.dispose()
    return created


def _assert_forgotten(
    database: Path,
    target: LibraryTarget,
    surface: str,
    resource: str,
    survivor: LibraryTarget,
    survivor_surface: str,
    survivor_resource: str,
    *,
    removes_profile: bool,
) -> None:
    engine = create_library_engine(database)
    try:
        library = LibraryStore(engine=engine)
        records = (*library.movie_records(MOVIE.owner), *library.tv_records(SERIES.owner))
        assert {record.target for record in records} == {survivor}
        assert ItemFileStore(engine).list(target) == ()
        assert TargetMetadataStore(engine).get(target) is None
        assert BlocklistStore(engine).list(target) == ()
        # A re-added title takes the same key, so a kept exclusion
        # would hide it from cleanup.
        assert not CleanupStore(engine).excluded(target)
        if removes_profile:
            assert QualityProfileStore(engine).assignment(target) is None
        else:
            assert QualityProfileStore(engine).assignment(target) == "removal"
        # A live projection whose native key names a deleted target is the
        # failure this guards: the integer is still addressable, and it answers
        # for something that no longer exists.
        assert CompatResourceStore(engine).entries(surface, resource) == ()
        assert ItemFileStore(engine).list(survivor) != ()
        assert TargetMetadataStore(engine).get(survivor) is not None
        assert BlocklistStore(engine).list(survivor) != ()
        assert CleanupStore(engine).excluded(survivor)
        assert QualityProfileStore(engine).assignment(survivor) == "removal"
        assert CompatResourceStore(engine).entries(survivor_surface, survivor_resource) != ()
    finally:
        engine.dispose()


@_CASES
def test_removing_a_series_forgets_its_files(
    remove: Remove, removes_profile: bool, database: Path
) -> None:
    remove(database, SERIES)

    _assert_forgotten(
        database,
        SERIES,
        "sonarr",
        "episodeFile",
        MOVIE,
        "radarr",
        "movieFile",
        removes_profile=removes_profile,
    )


@_CASES
def test_removing_a_movie_forgets_its_files(
    remove: Remove, removes_profile: bool, database: Path
) -> None:
    remove(database, MOVIE)

    _assert_forgotten(
        database,
        MOVIE,
        "radarr",
        "movieFile",
        SERIES,
        "sonarr",
        "episodeFile",
        removes_profile=removes_profile,
    )
