"""Give the verification stack the single pre-request library movie.

Phase 2 slice 2.3. The 2.2 stack started an empty Solarr, which was enough when
the acceptance was "each tool's connection test passes". It is not enough now:
Overseerr showing the library and Bazarr enumerating it are statements about
content, and an empty library would let both pass by answering nothing.

The content comes from the recorded fixtures rather than from a literal table.
Only Blade Runner 2049 is seeded: tmdb:78 must be absent until stock Overseerr
requests it, otherwise the Phase 2.4 add assertion would be circular.

Everything is written through the native HTTP API, never into the database
behind the running host (ADR-0026 Decision 5, and the ownership lease in
PLAN §4.6 would refuse it anyway).

Stdlib only; no Solarr import, matching verify.py.
"""

from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

SOLARR = os.environ.get("SOLARR_URL", "http://127.0.0.1:38989")
SOLARR_KEY = os.environ.get("SOLARR_API_KEY", "verify-key")

FIXTURES = Path("tests/fixtures/compat_scope")

# Where the stack really keeps content: compose mounts ./runtime/media at
# /library in both the Solarr and the Bazarr container. The capture's own /tv
# and /movies were that Sonarr's paths, not ours to reuse — Bazarr has to be
# able to walk what we name, so we name what exists here.
ROOTS = {"tv": "/library/tv", "movies": "/library/movies"}


class SeedError(RuntimeError):
    """The library could not be created, so no later assertion means anything."""


def _fixture(name: str) -> dict[str, Any]:
    document: Any = json.loads((FIXTURES / f"{name}.json").read_text())
    if not isinstance(document, dict):
        raise SeedError(f"{name}.json is not a fixture document")
    return document


def _recorded(name: str, surface: str, path: str) -> list[dict[str, Any]]:
    """The recorded answer to one captured GET, as a list of resources."""

    for entry in _fixture(name).get("exchanges", []):
        request = entry.get("request")
        if not isinstance(request, dict) or entry.get("surface") != surface:
            continue
        if request.get("path") != path:
            continue
        body: Any = (entry.get("response") or {}).get("body")
        if not isinstance(body, list):
            raise SeedError(f"{name}: {surface} {path} recorded no collection")
        return [row for row in body if isinstance(row, dict)]
    raise SeedError(f"{name}: no recorded {surface} {path}")


def _call(method: str, path: str, body: dict[str, Any] | None = None) -> Any:
    payload = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(
        f"{SOLARR}{path}",
        data=payload,
        method=method,
        headers={"X-Api-Key": SOLARR_KEY, "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as answer:
            return json.loads(answer.read() or b"null")
    except urllib.error.HTTPError as error:
        raise SeedError(f"{method} {path} answered {error.code}: {error.read()!r}") from None
    except urllib.error.URLError as error:
        raise SeedError(f"{method} {path} did not answer: {error.reason}") from None


def _slug(value: str) -> str:
    return "".join(character if character.isalnum() else "-" for character in value.lower()).strip(
        "-"
    )


def seed_quality_profiles() -> None:
    """Store the six profiles the capture recorded, in recorded order.

    Both captured surfaces answered ``qualityProfileId: 1`` for every record —
    their shipped "Any" profile. A profile only gets a compatibility id when it
    is stored, and a fresh Solarr stores none, so without this the whole
    library would answer upstream's no-such-profile sentinel and Bazarr would
    be reading rows that point at nothing.

    Slice 2.5 needs more than one profile here: Recyclarr reads the collection
    and updates one of them by id, which a single profile would let pass while
    saying nothing about whether the ids mean anything. The six come from the
    recorded Sonarr collection, because the two applications ship six profiles
    under the same names and ids and disagree about the contents (ADR-0028
    Decision 10), and the first one takes the default key so an unassigned
    library row resolves to the profile projected as ``1``.

    Each recorded quality name is matched against the host's own definitions
    rather than against a table written here. A name that matches nothing is
    refused: seeding a profile that allows less than what was recorded would
    make Recyclarr's sync assert against content Solarr never had.
    """

    definitions: Any = _call("GET", "/api/v1/quality-definitions")
    if not isinstance(definitions, list) or not definitions:
        raise SeedError("the host reported no quality definitions to build a profile from")
    native = {
        str(definition["name"]).lower(): str(definition["id"])
        for definition in definitions
        if isinstance(definition, dict)
    }

    recorded = _recorded("recyclarr_sync", "sonarr", "/api/v3/qualityprofile")
    for index, profile in enumerate(recorded):
        items = profile.get("items") or []
        groups = [names for names in (_allowed_names(item) for item in items) if names]
        name = str(profile["name"])
        _call(
            "POST",
            "/api/v1/quality-profiles",
            {
                "key": "default" if index == 0 else _slug(name),
                "name": name,
                "groups": [[_definition(native, quality) for quality in group] for group in groups],
                "cutoff": _definition(native, _cutoff_name(items, int(profile["cutoff"]))),
                "upgrade_allowed": bool(profile["upgradeAllowed"]),
            },
        )


def _allowed_names(item: Any) -> list[str]:
    """The names of the allowed qualities one recorded profile item holds."""

    if not isinstance(item, dict):
        raise SeedError("a recorded profile item is not an object")
    if "quality" in item:
        return [str(item["quality"]["name"])] if item.get("allowed") else []
    return [name for child in item.get("items") or [] for name in _allowed_names(child)]


def _cutoff_name(items: Any, cutoff: int) -> str:
    """The quality the recorded ``cutoff`` id names; a group means its first."""

    for item in items:
        if not isinstance(item, dict):
            continue
        if "quality" in item:
            if int(item["quality"]["id"]) == cutoff:
                return str(item["quality"]["name"])
            continue
        children = item.get("items") or []
        if item.get("id") == cutoff and children:
            return str(children[0]["quality"]["name"])
        for child in children:
            if int(child["quality"]["id"]) == cutoff:
                return str(child["quality"]["name"])
    raise SeedError(f"recorded cutoff {cutoff} names no recorded quality")


def _definition(native: dict[str, str], quality: str) -> str:
    definition = native.get(quality.lower())
    if definition is None:
        raise SeedError(f"the host has no quality definition named {quality!r}")
    return definition


def seed_root_folders() -> None:
    for name, path in ROOTS.items():
        _call("POST", "/api/v1/root-folders", {"path": path, "name": name})


def seed_series() -> str:
    """Create the captured series with every episode the capture recorded."""

    recorded = _recorded("overseerr_library", "sonarr", "/api/v3/series")[0]
    episodes = _recorded("bazarr_connect", "sonarr", "/api/v3/episode")
    title = str(recorded["title"])
    key = _slug(title)
    _call(
        "POST",
        "/api/v1/series",
        {
            "key": key,
            "title": title,
            "tvdb_id": recorded.get("tvdbId"),
            "tmdb_id": recorded.get("tmdbId"),
            "imdb_id": recorded.get("imdbId"),
            "details": {
                "path": f"{ROOTS['tv']}/{title}",
                "root_folder": ROOTS["tv"],
                "monitored": bool(recorded.get("monitored")),
            },
            "episodes": [
                {
                    "key": f"s{episode['seasonNumber']:02d}e{episode['episodeNumber']:02d}",
                    "season": int(episode["seasonNumber"]),
                    "number": int(episode["episodeNumber"]),
                    "air_date": episode.get("airDate"),
                    "absolute_numbers": (
                        [int(episode["absoluteEpisodeNumber"])]
                        if "absoluteEpisodeNumber" in episode
                        else []
                    ),
                    "monitored": bool(episode.get("monitored")),
                }
                for episode in episodes
            ],
        },
    )
    return key


def seed_movies() -> list[str]:
    keys: list[str] = []
    for recorded in _recorded("bazarr_connect", "radarr", "/api/v3/movie"):
        # tmdb:78 is deliberately absent before the live Overseerr request.
        # Keeping exactly the other captured movie makes the later add
        # observable without letting an empty-library implementation pass.
        if recorded.get("tmdbId") == 78:
            continue
        title = str(recorded["title"])
        year = recorded.get("year")
        key = _slug(f"{title} {year}" if year else title)
        _call(
            "POST",
            "/api/v1/movies",
            {
                "key": key,
                "title": title,
                "year": year,
                "tmdb_id": recorded.get("tmdbId"),
                "imdb_id": recorded.get("imdbId"),
                "details": {
                    "path": f"{ROOTS['movies']}/{title} ({year})" if year else ROOTS["movies"],
                    "root_folder": ROOTS["movies"],
                    "monitored": bool(recorded.get("monitored")),
                },
                "editions": [{"key": "default", "is_default": True}],
            },
        )
        keys.append(key)
    return keys


def main() -> int:
    try:
        seed_quality_profiles()
        seed_root_folders()
        movies = seed_movies()
    except SeedError as error:
        print(f"seeding failed: {error}", file=sys.stderr)
        return 1
    if len(movies) != 1:
        print(
            f"seeding failed: expected exactly one pre-request movie, got {movies}", file=sys.stderr
        )
        return 1
    print(f"seeded the one pre-request movie {movies[0]!r}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
