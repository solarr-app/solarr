"""Fill the host with a library nobody has, so a page of it can be measured.

Phase 3 slice 3.5. The claim under test is bounded work: the library read is
paged and sorted by the host, and the client renders one page, so a 10,000
target library must cost a reader what a 50 target library costs. That claim is
only worth anything against a host that really holds 10,000 targets.

Everything is written through the native API — the same rule the Phase 2 seeds
follow, because the running host owns its database.

Stdlib only. Concurrency is a handful of threads: this is one SQLite writer
behind a lease, so more would only queue.
"""

from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from typing import Any

SOLARR = os.environ.get("SOLARR_URL", "http://127.0.0.1:39989")
SOLARR_KEY = os.environ.get("SOLARR_API_KEY", "verify-key")
WORKERS = 8

# Deterministic and boring on purpose: the titles are only there to be sorted,
# paged and rendered, and a recognisable one would invite reading the numbers
# as though they said something about metadata.
WORDS = (
    "Aurora",
    "Basalt",
    "Cinder",
    "Delta",
    "Ember",
    "Fathom",
    "Granite",
    "Harbour",
    "Isotope",
    "Junction",
)


class SeedError(RuntimeError):
    """The synthetic library was not created, so no measurement means anything."""


def _post(path: str, body: dict[str, Any]) -> None:
    request = urllib.request.Request(
        f"{SOLARR}{path}",
        data=json.dumps(body).encode(),
        method="POST",
        headers={"X-Api-Key": SOLARR_KEY, "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=60) as answer:
            answer.read()
    except urllib.error.HTTPError as error:
        raise SeedError(f"POST {path} answered {error.code}: {error.read()!r}") from None
    except urllib.error.URLError as error:
        raise SeedError(f"POST {path} did not answer: {error.reason}") from None


def _movie(index: int) -> dict[str, Any]:
    title = f"{WORDS[index % len(WORDS)]} {index:05d}"
    return {
        "key": f"synthetic-{index:05d}",
        "title": title,
        "year": 1970 + index % 55,
        "editions": [{"key": "theatrical", "is_default": True}],
        "details": {"monitored": index % 3 != 0, "path": f"/library/movies/{title}"},
    }


def _series(index: int) -> dict[str, Any]:
    title = f"{WORDS[index % len(WORDS)]} Chronicles {index:05d}"
    return {
        "key": f"synthetic-show-{index:05d}",
        "title": title,
        "year": 1990 + index % 35,
        "episodes": [
            {"key": f"s01e{number:02d}", "season": 1, "number": number} for number in range(1, 4)
        ],
        "details": {"monitored": True, "path": f"/library/shows/{title}"},
    }


def main() -> int:
    if sys.argv[1:] == ["--large-target"]:
        target = _series(0)
        target["key"] = "bounded-series"
        target["title"] = "Bounded Series"
        target["episodes"] = [
            {"key": f"s{season:02d}e{number:02d}", "season": season, "number": number}
            for season in range(1, 5)
            for number in range(1, 41)
        ]
        target["details"] = {"monitored": True, "path": "/library/shows/Bounded Series"}
        _post("/api/v1/series", target)
        print("seeded Bounded Series: four seasons, 160 episodes")
        return 0
    total = int(sys.argv[1]) if len(sys.argv) > 1 else 10_000
    movies = total - total // 10
    work: list[tuple[str, dict[str, Any]]] = [
        ("/api/v1/movies", _movie(index)) for index in range(movies)
    ]
    work += [("/api/v1/series", _series(index)) for index in range(total - movies)]
    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        sent = pool.map(_post, (path for path, _ in work), (body for _, body in work))
        for done, _ in enumerate(sent, start=1):
            if done % 1000 == 0:
                print(f"seeded {done}/{len(work)}", flush=True)
    print(f"seeded {len(work)} targets ({movies} movies, {total - movies} series)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
