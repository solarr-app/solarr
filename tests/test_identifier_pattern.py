"""The UI's identifier tripwire recognises keys as the host really builds them.

The frontend suite and ``ui_verify`` fail on text that shows an internal key.
Their pattern lives in TypeScript and JavaScript; this test compiles the same
source and runs it over keys from the host's own builders, so a new metadata
kind or a change in the key format cannot slip past a pattern that only knew
the prefixes of the day.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from solarr.library_writes import item_key_from_external_ids, target_key_from_external_ids
from solarr_plugin_api import MetadataIdentifier, MetadataKind, MetadataResult

REPOSITORY = Path(__file__).resolve().parents[1]
SOURCES = (
    REPOSITORY / "frontend" / "src" / "test" / "identifier-tripwire.ts",
    REPOSITORY / "docker" / "web-verify" / "specs" / "identifiers.mjs",
)
DECLARATION = re.compile(r"export const INTERNAL_IDENTIFIER = /(?P<source>.+)/i$", re.MULTILINE)


def _pattern(path: Path) -> re.Pattern[str]:
    match = DECLARATION.search(path.read_text())
    assert match is not None, f"{path} declares no INTERNAL_IDENTIFIER"
    return re.compile(match.group("source"), re.IGNORECASE)


def _keys() -> list[str]:
    identifiers = (MetadataIdentifier("tvdb", "70726"), MetadataIdentifier("imdb", "tt0105946"))
    return [
        *(
            target_key_from_external_ids(MetadataResult(kind, "Babylon 5", identifiers))
            for kind in MetadataKind
        ),
        item_key_from_external_ids((MetadataIdentifier("tvdb", "127396"),)),
    ]


@pytest.mark.parametrize("path", SOURCES, ids=lambda path: path.name)
def test_the_tripwire_pattern_matches_every_key_the_host_builds(path: Path) -> None:
    pattern = _pattern(path)
    keys = _keys()
    assert {key.split(":", 1)[0] for key in keys} == {"audiobook", "series", "movie", "item"}
    for key in keys:
        # As shown bare, and as a native target reference `owner/key`.
        assert pattern.search(key) is not None, key
        assert pattern.search(f"tv/{key}: refused") is not None, key


@pytest.mark.parametrize("path", SOURCES, ids=lambda path: path.name)
def test_the_tripwire_pattern_leaves_titles_and_slugs_alone(path: Path) -> None:
    pattern = _pattern(path)
    for text in ("Babylon 5 — S01E01", "jellyfin-2", "tv/bounded-series", "webdl-1080p"):
        assert pattern.search(text) is None, text
