"""Recreate the captured library inside a running Solarr, natively.

Phase 2 slice 2.3, ADR-0026 Decision 5. The replay in
``tests/test_compat_replay.py`` diffs Solarr's library reads against what a real
Sonarr and Radarr answered; against an empty database every one of them answers
``[]``, the diff reports a single length delta, and every field mapping
underneath goes unverified.

Everything written here comes from ``tests/compat_library.py``, which extracts
it out of the recorded fixtures — a hand-copied seed would drift from the bodies
the replay diffs against, and the drift would look like a passing test. And
everything is written through the ordinary native HTTP API rather than into the
database behind the host, because that is the only path that allocates
compatibility ids (ADR-0025 Decision 4). The recorded integers — series ``1``,
episodes ``1``-``80``, movies ``1`` and ``2`` — are what allocation-in-write
order produces, which is why the order below is the recorded order — and why
the test asserts the ids rather than trusting that they line up.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from re import sub
from typing import Any

from fastapi.testclient import TestClient

from solarr.compat.qualities import native_definition
from solarr.quality.definitions import DEFAULT_PROFILE, QualityRegistry

from .compat_library import (
    CapturedEpisode,
    CapturedMovie,
    CapturedProfile,
    CapturedRootFolder,
    CapturedSeries,
    extract_episodes,
    extract_movies,
    extract_quality_profiles,
    extract_root_folders,
    extract_series,
)

__all__ = ["SeededLibrary", "seed"]


class SeedRefused(RuntimeError):
    """The native API refused a write, so nothing replayed after it means anything."""


@dataclass(frozen=True, slots=True)
class SeededLibrary:
    """What the seed created, and the compatibility ids the write path gave it.

    The ids are read back off the projection rather than assumed, so the test
    that asserts they are the recorded integers is asserting something.
    """

    profile_keys: tuple[str, ...]
    root_folder_keys: Mapping[str, str]
    series_key: str
    episode_keys: tuple[str, ...]
    movie_keys: tuple[str, ...]


def episode_key(episode: CapturedEpisode) -> str:
    """The native item key one recorded episode is stored under.

    Season and number are the pair Solarr's TV module addresses an episode by,
    so they are what the key spells; nothing downstream parses it back.
    """

    return f"s{episode.season_number:02d}e{episode.episode_number:02d}"


def _series_key(series: CapturedSeries) -> str:
    return series.title_slug


def _movie_key(movie: CapturedMovie) -> str:
    # Radarr's own `titleSlug` is the TMDB id, which would make an unreadable
    # native key; the key is Solarr's to choose and nothing projects it back.
    return f"{sub(r'[^a-z0-9]+', '-', movie.title.lower()).strip('-')}-{movie.year}"


def _post(client: TestClient, path: str, body: Mapping[str, Any], key: str) -> None:
    answer = client.post(path, json=dict(body), headers={"X-Api-Key": key})
    if answer.status_code >= 400:
        raise SeedRefused(f"POST {path} answered {answer.status_code}: {answer.text}")


def _folders(
    client: TestClient, api_key: str, folders: Sequence[CapturedRootFolder]
) -> dict[str, str]:
    """Create each recorded root folder once, keyed by the surface that read it.

    The capture recorded one folder per surface and both under id ``1``, which
    only holds if each is projected onto the surface whose content it holds.
    Creating them in the recorded surface order is what makes the projection
    hand out those integers.
    """

    created: dict[str, str] = {}
    for folder in folders:
        # A folder's path is its key.
        if folder.path not in created.values():
            _post(client, "/api/v1/root-folders", {"path": folder.path}, api_key)
        created[folder.surface] = folder.path
    return created


def _series(
    client: TestClient,
    api_key: str,
    series: CapturedSeries,
    episodes: Sequence[CapturedEpisode],
    root_folder_key: str,
) -> tuple[str, tuple[str, ...]]:
    key = _series_key(series)
    keys = tuple(episode_key(episode) for episode in episodes)
    _post(
        client,
        "/api/v1/series",
        {
            "key": key,
            "title": series.title,
            "tvdb_id": series.tvdb_id,
            "tmdb_id": series.tmdb_id,
            "imdb_id": series.imdb_id,
            "details": {
                "path": series.path,
                "root_folder": root_folder_key,
                "monitored": series.monitored,
                "added": series.added,
            },
            "episodes": [
                {
                    "key": item,
                    "season": episode.season_number,
                    "number": episode.episode_number,
                    "air_date": episode.air_date,
                    "absolute_numbers": (
                        []
                        if episode.absolute_episode_number is None
                        else [episode.absolute_episode_number]
                    ),
                    "monitored": episode.monitored,
                }
                for item, episode in zip(keys, episodes, strict=True)
            ],
        },
        api_key,
    )
    return key, keys


def _movies(
    client: TestClient,
    api_key: str,
    movies: Sequence[CapturedMovie],
    root_folder_key: str,
) -> tuple[str, ...]:
    keys: list[str] = []
    for movie in movies:
        key = _movie_key(movie)
        _post(
            client,
            "/api/v1/movies",
            {
                "key": key,
                "title": movie.title,
                "year": movie.year,
                "tmdb_id": movie.tmdb_id,
                "imdb_id": movie.imdb_id,
                "details": {
                    "path": movie.path,
                    "root_folder": root_folder_key,
                    "monitored": movie.monitored,
                    "added": movie.added,
                },
                # A work with no edition of its own is still one item on disk;
                # the captured library has no editions, so each movie expands
                # to the single default one.
                "editions": [{"key": "default", "is_default": True}],
            },
            api_key,
        )
        keys.append(key)
    return tuple(keys)


def _profile_key(profile: CapturedProfile, first: bool) -> str:
    """The native key one recorded profile is stored under.

    The first recorded profile — upstream's own shipped "Any" — takes the default
    key, because every recorded library row carries ``qualityProfileId: 1`` and an
    unassigned Solarr target resolves to the profile stored under that key
    (``QualityProfileService.effective``). Upstream's default and Solarr's are
    then the same record, which is what makes the library reads project ``1``.
    """

    if first:
        return DEFAULT_PROFILE.key
    return sub(r"[^a-z0-9]+", "-", profile.name.lower()).strip("-")


def _profiles(client: TestClient, api_key: str) -> tuple[str, ...]:
    """Store the recorded profiles in recorded order, so the ids line up.

    Both surfaces recorded six profiles under the same six names and the same six
    ids; only their contents disagree, and this seeds Sonarr's (ADR-0028 Decision
    10). Writing them in recorded order is what makes the projection hand out
    ``1``-``6``, the same argument the library seed makes for its own order.

    Quality names come out of the fixtures, and the native definition each one
    maps to is looked up with the very table the compatibility surface projects
    back through — so seeded content and answered content agree by construction
    rather than by a second hand-written mapping. A name that maps to nothing is
    refused: it would silently seed a profile that allows less than what was
    recorded, and the replay would report that as our answer being wrong.
    """

    registry = QualityRegistry()
    keys: list[str] = []
    for index, profile in enumerate(extract_quality_profiles()):
        groups: list[list[str]] = []
        for group in profile.groups:
            groups.append([_definition(registry, name) for name in group])
        key = _profile_key(profile, index == 0)
        _post(
            client,
            "/api/v1/quality-profiles",
            {
                "key": key,
                "name": profile.name,
                "groups": groups,
                "cutoff": _definition(registry, profile.cutoff_quality),
                "upgrade_allowed": profile.upgrade_allowed,
            },
            api_key,
        )
        keys.append(key)
    return tuple(keys)


def _definition(registry: QualityRegistry, name: str) -> str:
    definition = native_definition(registry, name)
    if definition is None:
        raise SeedRefused(f"no native quality definition answers to the recorded name {name!r}")
    return definition


def seed(client: TestClient, api_key: str) -> SeededLibrary:
    """Write the captured library through the native API, in recorded order."""

    profile_keys = _profiles(client, api_key)
    series = extract_series()
    if len(series) != 1:
        raise SeedRefused(f"the capture recorded {len(series)} series, not the one this seeds")
    episodes = extract_episodes(series)
    movies = extract_movies()
    folders = _folders(client, api_key, extract_root_folders())

    series_key, episode_keys = _series(client, api_key, series[0], episodes, folders["sonarr"])
    movie_keys = _movies(client, api_key, movies, folders["radarr"])
    return SeededLibrary(profile_keys, folders, series_key, episode_keys, movie_keys)
