"""Validate the generated browser client without treating it as source code."""

from __future__ import annotations

from pathlib import Path


def main() -> int:
    repository = Path(__file__).resolve().parents[1]
    client = repository / "src" / "solarr" / "web" / "client"
    index = client / "index.html"
    if not index.is_file():
        print("frontend build did not produce src/solarr/web/client/index.html")
        return 1
    if not any((client / "assets").glob("*")):
        print("frontend build did not produce any client assets")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
