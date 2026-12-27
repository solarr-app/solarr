"""Validate the generated browser client without treating it as source code."""

from __future__ import annotations

import gzip
import re
from pathlib import Path

# Lingui opens every `en-XA` message with this; a minifier may escape it.
PSEUDO_TEXT = re.compile(r"⟦|\\u27e6", re.IGNORECASE)


def problem(client: Path) -> str | None:
    """What is wrong with the build in ``client``, or ``None`` when nothing is.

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
    return _pseudo_locale_problem(client)


def _pseudo_locale_problem(client: Path) -> str | None:
    """Whether ``en-XA`` is missing, or reaches readers who did not ask for it (ADR-0032)."""

    scripts = {
        script.name: script.read_text(encoding="utf-8")
        for script in sorted((client / "assets").glob("*.js"))
    }
    pseudo = [name for name, source in scripts.items() if PSEUDO_TEXT.search(source)]
    if not pseudo:
        return "frontend build holds no en-XA catalog; ?locale=en-XA would show English"
    # The document names what every visit loads: the main file and its preloads.
    document = (client / "index.html").read_text(encoding="utf-8")
    for name in pseudo:
        if name in document:
            return f"every visit downloads the en-XA test catalog, in {name}; import it dynamically"
        # A page that imports it statically brings it along for every reader.
        static = re.compile(rf"""(?:from|import)\s*["']\./{re.escape(name)}["']""")
        for page, source in scripts.items():
            if static.search(source):
                return f"{page} imports the en-XA test catalog {name}; import it dynamically"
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
