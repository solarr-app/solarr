"""Configuration records that predate their compatibility projection (ADR-0025 Decision 4).

0010 backfilled the library resources and left ``qualityprofile`` out, so an
upgraded database had profiles no surface could address — and because every
series and movie row carries a ``qualityProfileId``, the whole library answered
upstream's "no such profile" sentinel for the life of that database. The
replay harness cannot see this: its seed always creates the profile fresh, on a
host that had the projection from the start.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from pathlib import Path
from typing import Any, cast

import pytest
from sqlalchemy import Engine
from starlette.testclient import TestClient

from solarr.api.app import create_app
from solarr.policy.formats import CustomFormat, ReleaseTitleSpecification
from solarr.quality.definitions import QualityGroup, QualityProfile
from solarr.storage.database import create_library_engine, migrate
from solarr.storage.formats import CustomFormatStore
from solarr.storage.projection import CompatResourceStore
from solarr.storage.quality import QualityProfileStore

from .conftest import downgrade_to

API_KEY = "0123456789abcdef0123456789abcdef"
AUTH = {"X-Api-Key": API_KEY}

# The revision an upgrading host comes from: everything of this slice except the
# profile backfill.
_BEFORE_THE_BACKFILL = "0011_library_identification"
# And the one a host upgrading into slice 2.5's custom-format projection comes
# from: 0014 is the twin of 0012 for the other record both surfaces address.
_BEFORE_THE_FORMAT_BACKFILL = "0013_quality_surface"

_SURFACES = ("radarr", "sonarr")
_FORMAT = "customformat"


def _format(key: str) -> CustomFormat:
    return CustomFormat(
        None, key, key.title(), (ReleaseTitleSpecification(key, label=key.title()),)
    )


def _profile(key: str) -> QualityProfile:
    return QualityProfile(
        None,
        key,
        key.replace("-", " ").title(),
        (QualityGroup(("hdtv-720p",)), QualityGroup(("bluray-1080p",))),
    )


def _keys(
    database: Path, surface: str, resource: str = "qualityprofile"
) -> list[tuple[object, ...]]:
    with sqlite3.connect(database) as connection:
        return connection.execute(
            "SELECT remote_id, native_key, retired FROM compat_resource_ids"
            " WHERE surface = ? AND resource = ? ORDER BY remote_id",
            (surface, resource),
        ).fetchall()


def _add_on_the_older_revision(database: Path, key: str, resource: str) -> None:
    """One record written by a host on an older revision, projection included.

    Only the columns that revision's table had, and only the projection rows the
    store of the day would have created — the point is to hand the backfill a
    pair it has to reconcile rather than one it can number from scratch.
    """

    with sqlite3.connect(database) as connection:
        if resource == "qualityprofile":
            connection.execute(
                "INSERT INTO quality_profiles (profile_key, name, min_format_score,"
                " cutoff_format_score, upgrade_allowed) VALUES (?, ?, 0, 0, 1)",
                (key, key.title()),
            )
        else:
            connection.execute(
                "INSERT INTO custom_formats (format_key, name, enabled) VALUES (?, ?, 1)",
                (key, key.title()),
            )
        for surface in _SURFACES:
            connection.execute(
                "INSERT INTO compat_resource_ids (surface, resource, remote_id, native_key,"
                " retired) VALUES (?, ?, 1, ?, 0)",
                (surface, resource, key),
            )


def _forget_the_projection(database: Path) -> None:
    """Leave the profiles with no ids at all, as a never-backfilled database has."""

    with sqlite3.connect(database) as connection:
        connection.execute(
            "DELETE FROM compat_resource_ids WHERE resource = 'qualityprofile'",
        )


@pytest.fixture
def database(tmp_path: Path) -> Path:
    return tmp_path / "library.db"


@pytest.fixture
def engine(database: Path) -> Iterator[Engine]:
    migrate(database)
    created = create_library_engine(database)
    yield created
    created.dispose()


def test_an_upgrade_numbers_profiles_the_way_a_fresh_host_would(
    database: Path, engine: Engine
) -> None:
    profiles = QualityProfileStore(engine)
    # Added in an order key order would not reproduce, because insertion order
    # is what `add` numbers by and what an upgraded host has to agree with.
    profiles.add(_profile("zeta"))
    profiles.add(_profile("alpha"))
    # An edit in the middle of the sequence: it must not move `zeta` behind the
    # profiles added after it, because `quality_profiles.id` order is the only
    # record of add order the backfill has to go on.
    profiles.replace(_profile("zeta"))
    profiles.add(_profile("middle"))
    fresh = {surface: _keys(database, surface) for surface in _SURFACES}
    engine.dispose()

    downgrade_to(database, _BEFORE_THE_BACKFILL)
    migrate(database)

    for surface in _SURFACES:
        assert _keys(database, surface) == [
            (1, "zeta", 0),
            (2, "alpha", 0),
            (3, "middle", 0),
        ]
        # A host that upgraded and a host that started fresh must not disagree
        # about which integer means which profile: a Recyclarr config writing
        # `qualityprofile/1` addresses one profile, not one per deployment.
        assert _keys(database, surface) == fresh[surface]


def test_an_upgrade_leaves_already_projected_profiles_where_they_are(
    database: Path, engine: Engine
) -> None:
    profiles = QualityProfileStore(engine)
    profiles.add(_profile("zeta"))
    engine.dispose()
    downgrade_to(database, _BEFORE_THE_BACKFILL)
    # A profile added while the host was still on the older revision: the store
    # projected it as it wrote it, so the backfill meets a pair that is already
    # partly numbered. Written with SQL rather than through the store, because
    # the store is always the current one and 0013 added a column the older
    # revision's table does not have — using it here would be testing today's
    # schema against yesterday's database.
    _add_on_the_older_revision(database, "alpha", "qualityprofile")

    migrate(database)

    # The projected key keeps its integer and numbering continues above the
    # highest the pair has handed out, so no profile is renumbered and no
    # integer is handed out twice.
    assert _keys(database, "sonarr") == [(1, "alpha", 0), (2, "zeta", 0)]


def test_replacing_a_profile_projects_one_that_has_no_ids(database: Path, engine: Engine) -> None:
    profiles = QualityProfileStore(engine)
    store = CompatResourceStore(engine)
    profiles.add(_profile("default"))
    _forget_the_projection(database)
    assert store.remote_id("sonarr", "qualityprofile", "default") is None

    profiles.replace(_profile("default"))

    # Editing a profile is the repair path for one that was never projected:
    # allocation happens in the transaction that wrote the edit, like every
    # other write path (ADR-0025 Decision 4).
    assert store.remote_id("sonarr", "qualityprofile", "default") == 1
    assert store.remote_id("radarr", "qualityprofile", "default") == 1


def test_replacing_a_projected_profile_keeps_its_ids(database: Path, engine: Engine) -> None:
    profiles = QualityProfileStore(engine)
    store = CompatResourceStore(engine)
    profiles.add(_profile("first"))
    profiles.add(_profile("second"))
    before = store.remote_id("sonarr", "qualityprofile", "second")

    profiles.replace(_profile("second"))

    # An edit is not a deletion: a tool that cached the id is still looking at
    # the same profile.
    assert before == 2
    assert store.remote_id("sonarr", "qualityprofile", "second") == before


def test_an_upgrade_numbers_formats_the_way_a_fresh_host_would(
    database: Path, engine: Engine
) -> None:
    """0014's backfill, held to the same standard as 0012's.

    A profile's ``formatItems`` names each format by its projected integer, so a
    format with no id does not merely go missing from the format collection — it
    makes every score in every profile unresolvable.
    """

    formats = CustomFormatStore(engine)
    formats.add(_format("zeta"))
    formats.add(_format("alpha"))
    formats.replace(_format("zeta"))
    formats.add(_format("middle"))
    fresh = {surface: _keys(database, surface, _FORMAT) for surface in _SURFACES}
    engine.dispose()

    downgrade_to(database, _BEFORE_THE_FORMAT_BACKFILL)
    migrate(database)

    for surface in _SURFACES:
        assert _keys(database, surface, _FORMAT) == [
            (1, "zeta", 0),
            (2, "alpha", 0),
            (3, "middle", 0),
        ]
        assert _keys(database, surface, _FORMAT) == fresh[surface]


def test_an_upgrade_leaves_already_projected_formats_where_they_are(
    database: Path, engine: Engine
) -> None:
    formats = CustomFormatStore(engine)
    formats.add(_format("zeta"))
    engine.dispose()
    downgrade_to(database, _BEFORE_THE_FORMAT_BACKFILL)
    _add_on_the_older_revision(database, "alpha", _FORMAT)

    migrate(database)

    assert _keys(database, "sonarr", _FORMAT) == [(1, "alpha", 0), (2, "zeta", 0)]


def _rows(client: TestClient, path: str) -> list[dict[str, Any]]:
    answer = client.get(path, headers=AUTH)
    assert answer.status_code == 200, answer.text
    return cast(list[dict[str, Any]], answer.json())


def test_an_upgraded_library_answers_a_real_quality_profile_id(database: Path) -> None:
    with TestClient(create_app(database, API_KEY)) as client:
        assert (
            client.post(
                "/api/v1/quality-profiles",
                headers=AUTH,
                json={
                    "key": "default",
                    "name": "Any",
                    "groups": [["hdtv-720p"], ["bluray-1080p"]],
                },
            ).status_code
            == 201
        )
        assert (
            client.post(
                "/api/v1/series",
                headers=AUTH,
                json={
                    "key": "breaking-bad",
                    "title": "Breaking Bad",
                    "episodes": [{"key": "s01e01", "season": 1, "number": 1}],
                },
            ).status_code
            == 200
        )
        assert (
            client.post(
                "/api/v1/movies",
                headers=AUTH,
                json={
                    "key": "blade-runner",
                    "title": "Blade Runner",
                    "year": 1982,
                    "editions": [{"key": "default", "is_default": True}],
                },
            ).status_code
            == 200
        )

    downgrade_to(database, _BEFORE_THE_BACKFILL)

    with TestClient(create_app(database, API_KEY)) as upgraded:
        (series,) = _rows(upgraded, "/sonarr/api/v3/series")
        (movie,) = _rows(upgraded, "/radarr/api/v3/movie")

    # The backfill numbered the profile as part of the upgrade, so the id is
    # already there when the read happens — which is what a compat read needs,
    # because it may not allocate one itself (ADR-0025 Decision 4). Without it
    # every row would answer 0, upstream's "no such profile", on both surfaces.
    assert series["qualityProfileId"] == 1
    assert movie["qualityProfileId"] == 1
