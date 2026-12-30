"""Export the deterministic native OpenAPI contract consumed by the web client."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from solarr.api.app import create_app


def _document() -> str:
    app = create_app(Path("solarr-openapi-only.db"), "openapi-only")
    return json.dumps(app.openapi(), indent=2, sort_keys=True) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("src/solarr/openapi.json"),
        help="checked-in OpenAPI document",
    )
    parser.add_argument(
        "--check", action="store_true", help="fail instead of updating stale output"
    )
    arguments = parser.parse_args()
    expected = _document()
    if arguments.check:
        actual = arguments.output.read_text() if arguments.output.is_file() else ""
        if actual != expected:
            print(f"{arguments.output} is stale; regenerate the native API client")
            return 1
        return 0
    arguments.output.parent.mkdir(parents=True, exist_ok=True)
    arguments.output.write_text(expected)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
