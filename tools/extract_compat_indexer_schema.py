"""Derive the compatibility indexer schema asset from the recorded capture.

The Sonarr, Radarr and Readarr indexer schema responses in the captures'
``applications_test.json`` describe every implementation those applications ship. Prowlarr only ever builds ``Torznab``
and ``Newznab`` definitions from them, and it reduces each field to
``name``/``value``/``type``/``advanced`` before sending it back, so the asset
keeps those two entries and drops the two purely presentational bulk keys:

- ``presets``, which offers UI shortcuts for indexers we do not host, and
- per-field ``selectOptions``, the enumerated dropdown contents.

Everything else survives verbatim, and ``tests/test_prowlarr_sync.py`` asserts
that the checked-in asset still equals this trim of the capture.

Usage: ``uv run python tools/extract_compat_indexer_schema.py``
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from pathlib import Path
from typing import Any, cast

REPOSITORY = Path(__file__).resolve().parent.parent
FIXTURES = REPOSITORY / "tests" / "fixtures"
CAPTURES = tuple(
    FIXTURES / capture / "applications_test.json"
    for capture in ("prowlarr_sync", "prowlarr_sync_readarr")
)
ASSET = REPOSITORY / "src" / "solarr" / "compat" / "indexer_schema.json"

IMPLEMENTATIONS = ("Newznab", "Torznab")
DROPPED_ENTRY_KEYS = frozenset({"presets"})
DROPPED_FIELD_KEYS = frozenset({"selectOptions"})


def trim(captured: Iterable[object]) -> dict[str, object]:
    """Reduce the recorded capture documents to the checked-in asset."""

    exchanges = [
        exchange
        for document in captured
        for exchange in cast(list[dict[str, Any]], cast(dict[str, Any], document)["exchanges"])
    ]
    surfaces: dict[str, object] = {}
    for exchange in exchanges:
        if not cast(str, exchange["request"]["path"]).endswith("/indexer/schema"):
            continue
        entries = cast(list[dict[str, Any]], exchange["response"]["body"])
        surfaces[cast(str, exchange["surface"])] = [
            _entry(entry) for entry in entries if entry.get("implementation") in IMPLEMENTATIONS
        ]
    return dict(sorted(surfaces.items()))


def _entry(entry: dict[str, Any]) -> dict[str, object]:
    trimmed = {key: value for key, value in entry.items() if key not in DROPPED_ENTRY_KEYS}
    trimmed["fields"] = [
        {key: value for key, value in field.items() if key not in DROPPED_FIELD_KEYS}
        for field in cast(list[dict[str, Any]], entry["fields"])
    ]
    return trimmed


def main() -> None:
    asset = trim(cast(object, json.loads(capture.read_text())) for capture in CAPTURES)
    ASSET.write_text(json.dumps(asset, indent=2, sort_keys=False) + "\n")


if __name__ == "__main__":
    main()
