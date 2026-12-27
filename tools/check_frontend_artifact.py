"""Validate the generated browser client without treating it as source code."""

from __future__ import annotations

import re
from pathlib import Path

# Lingui opens every `en-XA` message with this; a minifier may escape it.
PSEUDO_TEXT = re.compile(r"⟦|\\u27e6", re.IGNORECASE)


def problem(client: Path) -> str | None:
    """What is wrong with a built client, or nothing."""

    index = client / "index.html"
    if not index.is_file():
        return "frontend build did not produce src/solarr/web/client/index.html"
    assets = client / "assets"
    if not any(assets.glob("*")):
        return "frontend build did not produce any client assets"
    scripts = {
        script.name: script.read_text(encoding="utf-8") for script in sorted(assets.glob("*.js"))
    }
    pseudo = [name for name, source in scripts.items() if PSEUDO_TEXT.search(source)]
    if not pseudo:
        return "frontend build holds no en-XA catalog; ?locale=en-XA would show English"
    # The document names what every visit loads: the main file and its preloads.
    document = index.read_text(encoding="utf-8")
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
