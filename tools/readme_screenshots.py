"""Photograph a demo library for the README.

    SOLARR_SCREENSHOTS_TMDB_API_KEY=… uv run python tools/readme_screenshots.py

Starts a fresh host in a throwaway folder, fills it with well-known movies and
series from TMDB and TVmaze, imports sparse placeholder files for some of them,
photographs the library, a title, the calendar and the phone view in light and
dark, and writes them to ``docs/images/readme/`` as WebP. It never reads a real
host or database. The TMDB key goes to the host on standard input only.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

REPOSITORY = Path(__file__).resolve().parents[1]
TMDB_KEY_VARIABLE = "SOLARR_SCREENSHOTS_TMDB_API_KEY"
DEFAULT_OUTPUT = REPOSITORY / "docs" / "images" / "readme"
GIB = 1024**3


@dataclass(frozen=True)
class DemoTitle:
    """A title the demo library holds; ``release`` names its files' source and quality."""

    kind: Literal["movie", "series"]
    title: str
    year: int
    release: str | None
    seasons_with_files: int = 0


def _movie(title: str, year: int, release: str | None) -> DemoTitle:
    return DemoTitle("movie", title, year, release)


def _series(title: str, year: int, release: str | None, seasons: int = 0) -> DemoTitle:
    return DemoTitle("series", title, year, release, seasons)


UHD = "2160p.UHD.BluRay.x265-DEMO"
BLURAY = "1080p.BluRay.x264-DEMO"
WEB = "1080p.WEB-DL.DDP5.1.H.264-DEMO"

#: Movies and series from the last decade; some complete, some partial, some missing.
#: Several series aired in 2025, so one calendar month is busy.
DEMO_TITLES: tuple[DemoTitle, ...] = (
    _movie("Dune: Part Two", 2024, UHD),
    _movie("Oppenheimer", 2023, UHD),
    _movie("Everything Everywhere All at Once", 2022, BLURAY),
    _movie("Spider-Man: Across the Spider-Verse", 2023, UHD),
    _movie("Past Lives", 2023, BLURAY),
    _movie("Poor Things", 2023, None),
    _movie("Barbie", 2023, BLURAY),
    _movie("The Batman", 2022, UHD),
    _movie("Top Gun: Maverick", 2022, UHD),
    _movie("Arrival", 2016, BLURAY),
    _movie("Blade Runner 2049", 2017, UHD),
    _movie("Mad Max: Fury Road", 2015, BLURAY),
    _movie("Parasite", 2019, BLURAY),
    _movie("The Grand Budapest Hotel", 2014, None),
    _movie("Godzilla Minus One", 2023, BLURAY),
    _movie("Anatomy of a Fall", 2023, None),
    _series("Severance", 2022, WEB, 2),
    _series("The Bear", 2022, WEB, 2),
    _series("The Last of Us", 2023, WEB, 1),
    _series("Andor", 2022, WEB, 2),
    _series("The White Lotus", 2021, WEB, 1),
    _series("Slow Horses", 2022, WEB, 3),
    _series("Arcane", 2021, WEB, 2),
    _series("Fallout", 2024, WEB, 1),
    _series("Only Murders in the Building", 2021, None),
    _series("Abbott Elementary", 2021, WEB, 1),
    _series("Silo", 2023, None),
    _series("Shrinking", 2023, WEB, 1),
)


def _dotted(title: str) -> str:
    words = re.sub(r"[^\w\s'-]", " ", title).split()
    return ".".join(word.replace("'", "") for word in words)


def _movie_size(title: DemoTitle) -> int:
    base = 14 if title.release is not None and "2160p" in title.release else 9
    # A little spread, the same on every run.
    return base * GIB + (sum(map(ord, title.title)) % 7) * GIB // 3


def placeholder_files(
    title: DemoTitle, episodes: Sequence[tuple[int, int]]
) -> list[tuple[str, int]]:
    """Names and sizes of the placeholder files ``title`` imports, given its episodes."""

    if title.release is None:
        return []
    if title.kind == "movie":
        return [(f"{_dotted(title.title)}.{title.year}.{title.release}.mkv", _movie_size(title))]
    return [
        (f"{_dotted(title.title)}.S{season:02d}E{number:02d}.{title.release}.mkv", 2 * GIB)
        for season, number in episodes
        if 1 <= season <= title.seasons_with_files
    ]


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--out", type=Path, default=DEFAULT_OUTPUT)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    _parser().parse_args(argv)
    if not os.environ.get(TMDB_KEY_VARIABLE, "").strip():
        print(
            f"readme screenshots: set {TMDB_KEY_VARIABLE} to a TMDB API key",
            file=sys.stderr,
        )
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
