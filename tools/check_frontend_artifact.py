"""Validate the generated browser client without treating it as source code."""

from __future__ import annotations

import gzip
from pathlib import Path


def problem(client: Path) -> str | None:
    """What a build left out of ``client``, or ``None`` when it is complete.

    The host serves an asset without its compressed copies as before, only
    larger, so nothing else would notice that they are missing (ADR-0086).
    """

    if not (client / "index.html").is_file():
        return "frontend build did not produce src/solarr/web/client/index.html"
    assets = sorted(
        path
        for path in (client / "assets").rglob("*")
        if path.is_file() and path.suffix not in {".br", ".gz"}
    )
    if not assets:
        return "frontend build did not produce any client assets"
    for asset in assets:
        brotli, gzipped = (asset.with_name(asset.name + suffix) for suffix in (".br", ".gz"))
        for copy in (brotli, gzipped):
            if not copy.is_file():
                return f"frontend build did not produce {copy.name}"
        # The standard library cannot read Brotli; the same build step writes both.
        if gzip.decompress(gzipped.read_bytes()) != asset.read_bytes():
            return f"{gzipped.name} does not hold {asset.name}"
    return None


def main() -> int:
    repository = Path(__file__).resolve().parents[1]
    found = problem(repository / "src" / "solarr" / "web" / "client")
    if found is not None:
        print(found)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
