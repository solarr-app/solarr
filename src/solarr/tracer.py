"""Runnable Phase 1B SQLite-backed media-claim tracer."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from solarr.media import (
    ClaimCoordinator,
    EpisodeRecord,
    LibraryTarget,
    MediaClaim,
    MediaItem,
    MovieEdition,
    MovieRecord,
    TvRecord,
)
from solarr.storage.database import LibraryStore, migrate


def _movie_fixture() -> MovieRecord:
    target = LibraryTarget("movie", "blade-runner")
    return MovieRecord(
        target,
        "Blade Runner",
        (),
        1982,
        (
            MovieEdition(MediaItem(target, "theatrical"), is_default=True),
            MovieEdition(MediaItem(target, "directors-cut"), ("Director's Cut",)),
            MovieEdition(MediaItem(target, "final-cut"), ("Final Cut",)),
        ),
    )


def _tv_fixture() -> TvRecord:
    target = LibraryTarget("tv", "show-name")
    return TvRecord(
        target,
        "Show Name",
        (),
        (
            EpisodeRecord(MediaItem(target, "s01e01"), 1, 1),
            EpisodeRecord(MediaItem(target, "s01e02"), 1, 2),
        ),
    )


def _claim_key(claim: MediaClaim) -> tuple[str, str, tuple[str, ...]]:
    return (claim.target.owner, claim.target.key, tuple(item.key for item in claim.items))


def _claim_json(release: str, claims: frozenset[MediaClaim]) -> str:
    payload = {
        "release": release,
        "claims": [
            {
                "target": f"{claim.target.owner}/{claim.target.key}",
                "items": [item.key for item in claim.items],
            }
            for claim in sorted(claims, key=_claim_key)
        ],
    }
    return json.dumps(payload, sort_keys=True)


def run(path: Path) -> tuple[str, ...]:
    migrate(path)
    store = LibraryStore(path)
    store.add_movie(_movie_fixture())
    store.add_tv(_tv_fixture())
    coordinator = ClaimCoordinator((store.movie_module("movie"), store.tv_module("tv")))
    releases = (
        "Blade.Runner.1982.Directors.Cut.1080p.BluRay-GROUP",
        "Show.Name.S01E02.1080p.WEB-DL-GROUP",
    )
    return tuple(_claim_json(release, coordinator.resolve(release)) for release in releases)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path, help="new SQLite database path")
    arguments = parser.parse_args(argv)
    for line in run(arguments.database):
        print(line)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
