"""Photograph a demo library for the README.

    SOLARR_SCREENSHOTS_TMDB_API_KEY=… uv run python -m tools.readme_screenshots

Starts a fresh host in a throwaway folder, fills it with well-known movies and
series from TMDB and TVmaze, imports sparse placeholder files for some of them,
photographs the library, a title, the calendar and the phone view in light and
dark, and writes them to ``docs/images/readme/`` as WebP. It never reads a real
host or database. The TMDB key goes to the host on standard input only.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any, Literal
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import Request, urlopen

from tools import ui_verify

REPOSITORY = Path(__file__).resolve().parents[1]
TMDB_KEY_VARIABLE = "SOLARR_SCREENSHOTS_TMDB_API_KEY"
DEFAULT_OUTPUT = REPOSITORY / "docs" / "images" / "readme"
GIB = 1024**3
DEMO_NAME = "solarr-demo"
MARKER = ".solarr-readme-screenshots"
PROFILE = "hd"
#: The calendar needs a month this busy to be worth a picture.
MINIMUM_CALENDAR_EPISODES = 8
DEMO_USERNAME = "demo"
#: The discard port: an address where nothing answers.
NOWHERE = "http://127.0.0.1:9"


class ScreenshotError(Exception):
    """A step failed; the message says which, and never holds the TMDB key."""


@dataclass(frozen=True)
class SeededLibrary:
    """What the photographs need from the seeded host."""

    title_route: str
    calendar_month: date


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


#: Every season has files.
ALL = 99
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
    _series("Severance", 2022, WEB, ALL),
    _series("The Bear", 2022, WEB, ALL),
    _series("The Last of Us", 2023, WEB, 1),
    _series("Andor", 2022, WEB, ALL),
    _series("The White Lotus", 2021, WEB, 1),
    _series("Slow Horses", 2022, WEB, ALL),
    _series("Arcane: League of Legends", 2021, WEB, ALL),
    _series("Fallout", 2024, WEB, ALL),
    _series("Only Murders in the Building", 2021, None),
    _series("Abbott Elementary", 2021, WEB, ALL),
    _series("Silo", 2023, None),
    _series("Shrinking", 2023, WEB, ALL),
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


def demo_directory() -> Path:
    """The throwaway folder, empty but for its marker; a leftover of ours is replaced."""

    demo = Path(tempfile.gettempdir()) / DEMO_NAME
    if demo.exists():
        if not (demo / MARKER).is_file():
            raise ScreenshotError(f"{demo} exists and is not a demo library of ours; remove it")
        shutil.rmtree(demo)
    demo.mkdir(mode=0o700)
    (demo / MARKER).touch()
    return demo


class _Cli:
    """The `solarr` command against the demo host; the key travels on standard input."""

    def __init__(self, url: str, api_key: str, environment: Mapping[str, str]) -> None:
        self._command = Path(sys.executable).with_name("solarr")
        self._environment = {**environment, "SOLARR_URL": url, "SOLARR_API_KEY": api_key}

    def __call__(self, *arguments: str, stdin: str | None = None) -> Any:
        result = subprocess.run(
            (str(self._command), *arguments),
            input=stdin,
            capture_output=True,
            text=True,
            env=self._environment,
            timeout=300,
            check=False,
        )
        if result.returncode != 0:
            detail = (result.stderr or result.stdout).strip().splitlines()[-1:] or [""]
            raise ScreenshotError(f"solarr {' '.join(arguments[:2])} failed: {detail[0]}")
        return json.loads(result.stdout) if result.stdout.strip() else None


def _find(cli: _Cli, title: DemoTitle) -> dict[str, Any]:
    answer = cli("metadata", "search", title.title)
    for candidate in answer["candidates"]:
        if (
            candidate["kind"] == title.kind
            and candidate["title"] == title.title
            and candidate["year"] == title.year
        ):
            return candidate
    unavailable = (
        ", ".join(
            f"{entry['kind']}: {entry['reason']}" for entry in answer.get("unavailable") or []
        )
        or "none"
    )
    raise ScreenshotError(
        f"no {title.kind} {title.title} ({title.year}) in the search results"
        f" (providers unavailable: {unavailable})"
    )


def _episodes(shown: Mapping[str, Any]) -> list[tuple[int, int]]:
    """The aired episodes of a `library show` answer, as (season, number)."""

    episodes: list[tuple[int, int]] = []
    for item in shown["items"]:
        group = item.get("group") or {}
        ordering = item.get("ordering") or []
        if group.get("kind") != "season" or item.get("unreleased") or len(ordering) != 2:
            continue
        season, number = ordering
        if season > 0:
            episodes.append((season, number))
    return episodes


def _import_placeholders(cli: _Cli, downloads: Path) -> None:
    scanned = cli("manual-import", "scan", str(downloads))
    unmatched = [entry["path"] for entry in scanned["files"] if entry["match"] != "matched"]
    if unmatched:
        raise ScreenshotError(f"placeholder files did not match a title: {', '.join(unmatched)}")
    selection = {
        "folder": str(downloads),
        "files": [
            {
                "path": entry["path"],
                "target": entry["proposal"]["target"],
                "item_keys": entry["proposal"]["item_keys"],
            }
            for entry in scanned["files"]
        ],
    }
    result = cli("manual-import", "run", "--file", "-", stdin=json.dumps(selection))
    failed = [entry["path"] for entry in result["results"] if entry["status"] != "imported"]
    if failed:
        raise ScreenshotError(f"placeholder files were not imported: {', '.join(failed)}")


def _fetch_posters(url: str, api_key: str, targets: Sequence[Mapping[str, Any]]) -> None:
    """Have the host fetch and keep every poster, so the pictures find them at once."""

    for target in targets:
        request = Request(
            f"{url}/api/v1/library/{target['owner']}/{quote(target['key'], safe='')}/poster",
            headers={"X-Api-Key": api_key},
        )
        try:
            with urlopen(request, timeout=60) as response:
                response.read()
        except HTTPError as error:
            raise ScreenshotError(f"no poster for {target['target']} (HTTP {error.code})") from None
        except OSError as error:
            raise ScreenshotError(f"no poster for {target['target']}: {error}") from None


def _busiest_month(cli: _Cli, today: date) -> date:
    start = date(today.year - 2, today.month, 1)
    entries = cli("calendar", "--start", start.isoformat(), "--end", today.isoformat())
    months = Counter(
        date.fromisoformat(entry["date"]).replace(day=1) for entry in entries["entries"]
    )
    if not months:
        raise ScreenshotError("the calendar holds no episodes")
    month, count = months.most_common(1)[0]
    if count < MINIMUM_CALENDAR_EPISODES:
        raise ScreenshotError(f"the busiest calendar month holds only {count} episodes")
    return month


def seed(url: str, api_key: str, demo: Path, tmdb_key: str) -> SeededLibrary:
    """Fill the demo host with providers, a profile, the demo titles and their files."""

    cli = _Cli(url, api_key, ui_verify._safe_environment(os.environ))
    # A new host starts with TMDB and TVmaze (ADR-0083); this one uses the given key.
    for source in cli("metadata-provider", "list"):
        cli("metadata-provider", "remove", source["key"])
    cli(
        "metadata-provider",
        "add",
        "tvmaze",
        "--plugin",
        "org.solarr.tvmaze",
        "--config-file",
        "-",
        stdin="{}",
    )
    cli(
        "metadata-provider",
        "add",
        "tmdb",
        "--plugin",
        "org.solarr.tmdb",
        "--config-file",
        "-",
        stdin=json.dumps({"api_key": tmdb_key}),
    )
    roots = {"movie": demo / "media" / "movies", "series": demo / "media" / "tv"}
    for root in roots.values():
        root.mkdir(parents=True)
        cli("root-folder", "add", str(root))
    cli(
        "quality-profile",
        "add",
        PROFILE,
        "--name",
        "HD-1080p",
        "--group",
        "webdl-1080p,bluray-1080p",
        "--group",
        "webdl-2160p,bluray-2160p",
        "--cutoff",
        "bluray-1080p",
    )
    # Nothing answers at these addresses; they stand in so the library shows no setup checklist.
    cli(
        "indexer",
        "add",
        "demo-indexer",
        "--plugin",
        "org.solarr.torznab",
        "--config-file",
        "-",
        stdin=json.dumps({"url": NOWHERE, "api_key": "demo"}),
    )
    cli(
        "download-client",
        "add",
        "demo-client",
        "--plugin",
        "org.solarr.qbittorrent",
        "--config-file",
        "-",
        stdin=json.dumps({"url": NOWHERE, "username": "demo", "password": "demo"}),
    )
    downloads = demo / "downloads"
    downloads.mkdir()
    title_route = ""
    targets: list[dict[str, Any]] = []
    for title in DEMO_TITLES:
        try:
            found = _find(cli, title)
            added = cli(
                "library",
                "add",
                "--media-kind",
                title.kind,
                "--namespace",
                found["namespace"],
                "--id",
                str(found["id"]),
                "--root-folder",
                str(roots[title.kind]),
                "--profile",
                PROFILE,
            )
            episodes = (
                _episodes(cli("library", "show", added["target"])) if title.kind == "series" else []
            )
            if (
                not title_route
                and episodes
                and title.seasons_with_files >= max(season for season, _ in episodes)
            ):
                title_route = f"/library/{added['owner']}/{quote(added['key'], safe='')}"
            for name, size in placeholder_files(title, episodes):
                with (downloads / name).open("wb") as placeholder:
                    placeholder.truncate(size)
            targets.append(added)
        except ScreenshotError as error:
            raise ScreenshotError(f"{title.kind} {title.title} ({title.year}): {error}") from None
    if not title_route:
        raise ScreenshotError("no demo series has every season filed for the title page")
    _import_placeholders(cli, downloads)
    _fetch_posters(url, api_key, targets)
    return SeededLibrary(title_route, _busiest_month(cli, datetime.now(UTC).date()))


def _create_account(url: str, api_key: str) -> tuple[str, str]:
    password = os.urandom(18).hex()
    created, _ = ui_verify._json_request(
        f"{url}/api/v1/users",
        {"username": DEMO_USERNAME, "password": password, "role": "admin"},
        {"X-Api-Key": api_key},
    )
    if created != 201:
        raise ScreenshotError(f"could not create the demo account (HTTP {created})")
    return DEMO_USERNAME, password


def _build_frontend(environment: Mapping[str, str]) -> Path:
    vp = REPOSITORY / "node_modules" / ".bin" / "vp"
    subprocess.run(
        (str(vp), "-C", "frontend", "run", "build"),
        cwd=REPOSITORY,
        env=dict(environment),
        check=True,
        capture_output=True,
        timeout=600,
    )
    return REPOSITORY / "src" / "solarr" / "web" / "client"


SHOT_NAMES = ("library", "title", "calendar", "phone")
SCHEMES = ("light", "dark")


def capture(url: str, username: str, password: str, seeded: SeededLibrary, out: Path) -> list[Path]:
    """Photograph the seeded host and replace ``out``'s pictures only once all are taken."""

    with tempfile.TemporaryDirectory(prefix="solarr-shots-") as temporary:
        shots = Path(temporary)
        environment = {
            **ui_verify._safe_environment(os.environ),
            "SOLARR_URL": url,
            "SOLARR_USERNAME": username,
            "SOLARR_PASSWORD": password,
            "SHOTS_DIR": str(shots),
            "TITLE_ROUTE": seeded.title_route,
            "CALENDAR_ANCHOR": seeded.calendar_month.isoformat(),
        }
        result = subprocess.run(
            ("node", str(REPOSITORY / "tools" / "readme_screenshots.mjs")),
            cwd=REPOSITORY,
            env=environment,
            capture_output=True,
            text=True,
            timeout=600,
            check=False,
        )
        if result.returncode != 0:
            lines = (result.stderr or result.stdout).strip().splitlines()
            detail = next((line for line in lines if "Error" in line), lines[-1] if lines else "")
            raise ScreenshotError(f"taking the pictures failed: {detail.strip()}")
        names = [f"{name}-{scheme}" for name in SHOT_NAMES for scheme in SCHEMES]
        for name in names:
            subprocess.run(
                (
                    "magick",
                    str(shots / f"{name}.png"),
                    "-quality",
                    "80",
                    "-define",
                    "webp:method=6",
                    str(shots / f"{name}.webp"),
                ),
                check=True,
                capture_output=True,
                timeout=120,
            )
        out.mkdir(parents=True, exist_ok=True)
        written = []
        for name in names:
            target = out / f"{name}.webp"
            shutil.move(shots / f"{name}.webp", target)
            written.append(target)
        return written


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--out", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument(
        "--seed-only",
        action="store_true",
        help="fill the host, print its address and keep it until Enter; take no pictures",
    )
    return parser


def _run(arguments: argparse.Namespace, tmdb_key: str) -> None:
    environment = ui_verify._safe_environment(os.environ)
    frontend = _build_frontend(environment)
    demo = demo_directory()
    process = None
    try:
        api_key = os.urandom(16).hex()
        port = ui_verify._free_port()
        url = f"http://127.0.0.1:{port}"
        logs = demo / "logs"
        logs.mkdir()
        process, stdout, stderr = ui_verify._start_host(
            demo / "solarr.db",
            frontend,
            demo / "media",
            api_key,
            port,
            environment,
            logs,
            signal.pthread_sigmask(signal.SIG_BLOCK, []),
        )
        stdout.close()
        stderr.close()
        try:
            ui_verify._wait_for_health(url, api_key, process)
        except ui_verify.VerifyError as error:
            raise ScreenshotError(str(error)) from None
        seeded = seed(url, api_key, demo, tmdb_key)
        username, password = _create_account(url, api_key)
        if arguments.seed_only:
            print(f"{url} {username} {password} {seeded}")
            input("Enter stops the host. ")
            return
        for path in capture(url, username, password, seeded, arguments.out):
            print(
                f"{path.relative_to(REPOSITORY) if path.is_relative_to(REPOSITORY) else path}"
                f"  {path.stat().st_size:,} bytes"
            )
    finally:
        if process is not None:
            ui_verify._terminate(process)
        shutil.rmtree(demo, ignore_errors=True)


def main(argv: Sequence[str] | None = None) -> int:
    arguments = _parser().parse_args(argv)
    tmdb_key = os.environ.get(TMDB_KEY_VARIABLE, "").strip()
    if not tmdb_key:
        print(
            f"readme screenshots: set {TMDB_KEY_VARIABLE} to a TMDB API key",
            file=sys.stderr,
        )
        return 2
    if shutil.which("magick") is None:
        print("readme screenshots: ImageMagick's `magick` is needed to write WebP", file=sys.stderr)
        return 1
    try:
        _run(arguments, tmdb_key)
    except (OSError, subprocess.SubprocessError, ScreenshotError) as error:
        print(f"readme screenshots: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
