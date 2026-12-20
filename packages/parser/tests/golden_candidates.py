"""Builds the language-neutral golden file of parser output.

``golden/candidates.jsonl`` records, for every release name the corpus and the
regression fixtures use as input, what the parser returns today. The corpus
checks compare only the few facts upstream asserts for a case; this file shows
every other field, and any output that moves. ``golden/README.md`` documents
the format.

Regenerate after an intended behavior change and review the diff::

    uv run python packages/parser/tests/golden_candidates.py
"""

from __future__ import annotations

import dataclasses
import json
from datetime import date
from enum import Enum
from pathlib import Path
from typing import Any

import yaml
from corpus_loader import load_corpus

import solarr_parser as sp

GOLDEN_PATH = Path(__file__).parent / "golden" / "candidates.jsonl"
_REGRESSIONS = Path(__file__).parent / "regressions"

# The case key holding the name a corpus group parses, in order of preference.
# ``title`` is the input of the quality, language and group fixtures but the
# *expected* title of the episode fixtures, which is why ``postTitle`` wins.
_INPUT_KEYS = (
    "postTitle",
    "title",
    "path",
    "releaseTitle",
    "releaseName",
    "fileName",
    "filename",
    "input",
)


def golden_inputs() -> list[str]:
    names: set[str] = set()
    for case in load_corpus():
        for key in _INPUT_KEYS:
            value = case.data.get(key)
            if isinstance(value, str):
                names.add(value)
                break
    for path in sorted(_REGRESSIONS.glob("*.yaml")):
        document: dict[str, Any] = yaml.safe_load(path.read_text(encoding="utf-8"))
        names.update(case["postTitle"] for case in document["cases"])
    return sorted(names)


def _plain(value: object) -> object:
    """A JSON value for ``value``, with fields at their default left out."""
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        plain: dict[str, object] = {}
        for field in dataclasses.fields(value):
            item = getattr(value, field.name)
            if field.default is not dataclasses.MISSING and item == field.default:
                continue
            plain[field.name] = _plain(item)
        return plain
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, tuple):
        return [_plain(item) for item in value]
    return value


def _candidates(name: str, releases: tuple[sp.ParsedRelease, ...]) -> list[object]:
    """Candidates as JSON, without a ``release_title`` that only repeats the
    input: most names have no extension to strip, and the repeat would be a
    third of the file."""
    rows: list[object] = []
    for release in releases:
        row = _plain(release)
        assert isinstance(row, dict)
        if row["release_title"] == name:
            del row["release_title"]
        rows.append(row)
    return rows


def build() -> str:
    """The golden file's content for the parser as it is now."""
    lines: list[str] = []
    for name in golden_inputs():
        row: dict[str, object] = {
            "input": name,
            "candidates": _candidates(name, sp.parse_candidates(name)),
        }
        if "/" in name or "\\" in name:
            row["path_candidates"] = _candidates(name, sp.parse_path_candidates(name))
        lines.append(json.dumps(row, ensure_ascii=False, sort_keys=True))
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    GOLDEN_PATH.write_text(build(), encoding="utf-8")
    print(f"wrote {GOLDEN_PATH}")
