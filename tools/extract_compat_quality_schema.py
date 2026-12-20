"""Derive the compatibility quality schema asset from the recorded capture.

Phase 2 slice 2.5 (ADR-0028 Decision 1). Everything upstream-shaped about the
quality surfaces is upstream's own static data, recorded once by the slice 2.0
capture (``docs/compat-scope-capture.md``) and never typed a second time:

- ``definitions`` — one row per quality the surface knows, in upstream's weight
  order, exactly as ``GET /api/v3/qualitydefinition`` answered it. The sizes
  keep the capture's *key set*: upstream omits ``maxSize`` and
  ``preferredSize`` for a row with no limit, and an omitted key is a different
  answer from a null one.
- ``layout`` — the item tree a profile is answered with: bare qualities and
  upstream's default groups, in order, with the ``allowed`` flags stripped
  because those belong to the profile rather than to the table.
- ``specifications`` — the presentational half of a custom-format
  specification resource (``implementationName``, ``infoLink``, per-field
  ``label``/``helpText``/``type``/``selectOptions``…), for the implementations
  the capture actually contains. Solarr can express more kinds than that; those
  are rendered from a documented rule in ``compat/custom_formats.py`` over the
  vocabulary in ``compat/specifications.py`` rather than from invented copy, and
  this asset is what says which are observed.

The layout comes from ``qualityprofile/schema`` where the capture has one and
from the first recorded profile otherwise; both carry the same tree.
``tests/test_compat_quality_surface.py`` regenerates this document and diffs it
against the checked-in file, and asserts that the layout and the definitions
describe the same set of qualities in both directions — a layout missing a row
would answer a shorter items tree than the table it belongs to.

Usage: ``python tools/extract_compat_quality_schema.py`` (``uv run`` where the
uv cache is writable)
"""

from __future__ import annotations

import json
from collections.abc import Iterator, Mapping, Sequence
from pathlib import Path
from typing import Any, cast

REPOSITORY = Path(__file__).resolve().parent.parent
FIXTURES = REPOSITORY / "tests" / "fixtures" / "compat_scope"
ASSET = REPOSITORY / "src" / "solarr" / "compat" / "quality_schema.json"

# Which recorded scenarios carry the quality surfaces. Recyclarr is the only
# tool that reads the definitions or writes a custom format; the profile tree is
# in every tool's connection scenario, and the two agree.
SCENARIOS = ("recyclarr_sync", "overseerr_connect", "bazarr_connect")

DEFINITIONS_PATH = "/api/v3/qualitydefinition"
SCHEMA_PATH = "/api/v3/qualityprofile/schema"
PROFILE_PATHS = ("/api/v3/qualityprofile", "/api/v3/qualityProfile")
CUSTOM_FORMAT_PATH = "/api/v3/customformat"

# The flags a profile owns rather than the table: stripped from the layout so
# nothing can read a captured profile's policy out of the shared tree.
PROFILE_OWNED_KEYS = frozenset({"allowed"})


def exchanges() -> Iterator[Mapping[str, Any]]:
    for scenario in SCENARIOS:
        document = cast("dict[str, Any]", json.loads((FIXTURES / f"{scenario}.json").read_text()))
        for entry in cast("list[dict[str, Any]]", document["exchanges"]):
            if "websocket" in entry or entry.get("blocked"):
                continue
            yield entry


def extract() -> dict[str, Any]:
    """The checked-in asset, derived from the capture."""

    definitions: dict[str, Any] = {}
    layouts: dict[str, Any] = {}
    schemas: dict[str, Any] = {}
    specifications: dict[str, dict[str, Any]] = {}
    for entry in exchanges():
        surface = cast(str, entry["surface"])
        request = cast("Mapping[str, Any]", entry["request"])
        response = cast("Mapping[str, Any]", entry["response"])
        path, method = cast(str, request["path"]), cast(str, request["method"])
        body = response["body"]
        if method == "GET" and path == DEFINITIONS_PATH:
            definitions.setdefault(surface, body)
        elif method == "GET" and path == SCHEMA_PATH:
            schemas.setdefault(surface, cast("Mapping[str, Any]", body)["items"])
        elif method == "GET" and path in PROFILE_PATHS and body:
            profiles = cast("Sequence[Mapping[str, Any]]", body)
            layouts.setdefault(surface, profiles[0]["items"])
        elif method == "POST" and path == CUSTOM_FORMAT_PATH:
            for entry_specification in cast(
                "Sequence[Mapping[str, Any]]", cast("Mapping[str, Any]", body)["specifications"]
            ):
                implementation = cast(str, entry_specification["implementation"])
                specifications.setdefault(surface, {}).setdefault(
                    implementation, _template(entry_specification)
                )
    return {
        surface: {
            "definitions": definitions[surface],
            "layout": _layout(schemas.get(surface) or layouts[surface]),
            "specifications": dict(sorted(specifications.get(surface, {}).items())),
        }
        for surface in sorted(definitions)
    }


def _layout(items: object) -> list[dict[str, Any]]:
    """One profile's item tree with the profile's own flags removed."""

    stripped: list[dict[str, Any]] = []
    for item in cast("Sequence[Mapping[str, Any]]", items):
        kept = {
            key: value for key, value in item.items() if key not in PROFILE_OWNED_KEYS | {"items"}
        }
        nested = _layout(item["items"]) if item.get("items") else []
        if nested:
            kept["items"] = nested
        stripped.append(kept)
    return stripped


def _template(specification: Mapping[str, Any]) -> dict[str, Any]:
    """One specification resource with this format's own values removed.

    What is left is upstream's presentation of the implementation: its label,
    its wiki link, and each field's metadata. The value a format sets is the
    caller's, so it is dropped here and filled in per format at render time.
    """

    kept = {
        key: value
        for key, value in specification.items()
        if key not in {"name", "negate", "required", "fields"}
    }
    kept["fields"] = [
        {key: value for key, value in field.items() if key != "value"}
        for field in cast("Sequence[Mapping[str, Any]]", specification["fields"])
    ]
    return kept


def main() -> None:
    ASSET.write_text(json.dumps(extract(), indent=2) + "\n")


if __name__ == "__main__":
    main()
