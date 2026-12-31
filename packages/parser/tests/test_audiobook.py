"""Runs the audiobook fixtures in ``corpus/audiobook/``.

They are language-neutral; ``README.md`` documents their keys. A new case or
group is picked up here without new test code.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
import yaml
from corpus_loader import CORPUS_DIR

from solarr_parser import audiobook_parser

Case = dict[str, Any]
_FIXTURES = CORPUS_DIR / "audiobook"


def _facts(name: audiobook_parser.AudiobookRelease) -> dict[str, object]:
    return {
        "reads": True,
        "formats": list(name.formats),
        "bitrates": list(name.bitrates),
        "languages": [language.value for language in name.languages],
        "revision": name.revision.version,
        "abridged": name.abridged,
        "narrators": list(name.narrators),
        "year": name.year,
        "group": name.group,
        "asin": name.asin,
        "isbn": name.isbn,
        "runtimeMinutes": None if name.runtime is None else name.runtime.minutes,
        "runtimeRounding": None if name.runtime is None else name.runtime.rounding,
        "unexplained": " ".join(word.text for word in name.words if not word.explained),
    }


def _release_name(case: Case) -> dict[str, object]:
    reading = audiobook_parser.parse(case["name"])
    return {"name": case["name"], **({"reads": False} if reading is None else _facts(reading))}


def _words(case: Case) -> dict[str, object]:
    text = case["text"]
    words, initials = audiobook_parser.name_parts(text)
    assert audiobook_parser.name_words(text) == words
    written = audiobook_parser.written_words(text)
    assert tuple(word.text for word in written) == words
    return {
        "text": text,
        "words": list(words),
        "initials": list(initials),
        "written": [word.raw for word in written],
        "gaps": [word.gap for word in written],
    }


def _identifiers(case: Case) -> dict[str, object]:
    asin, isbn = audiobook_parser.extract_identifiers(case["text"])
    return {"text": case["text"], "asin": asin, "isbn": isbn}


_CHECKS: dict[str, Callable[[Case], dict[str, object]]] = {
    "release_name": _release_name,
    "words": _words,
    "identifiers": _identifiers,
}


def _params() -> list[Any]:
    return [
        pytest.param(document["check"], case, id=f"{path.stem}-{group}-{index:03d}")
        for path in sorted(_FIXTURES.glob("*.yaml"))
        for document in (yaml.safe_load(path.read_text(encoding="utf-8")),)
        for group, content in document["groups"].items()
        for index, case in enumerate(content["cases"])
    ]


@pytest.mark.parametrize(("check", "case"), _params())
def test_audiobook_case(check: str, case: Case) -> None:
    found = _CHECKS[check](case)
    # A key a case leaves out states nothing.
    assert {key: found.get(key, "no reading") for key in case} == case


def test_all_names_resolve() -> None:
    for name in audiobook_parser.__all__:
        assert getattr(audiobook_parser, name) is not None


def test_normalize_isbn() -> None:
    assert audiobook_parser.normalize_isbn("978-0-441-01359-3") == "9780441013593"
    assert audiobook_parser.normalize_isbn("0-8044-2957-x") == "080442957X"
    assert audiobook_parser.normalize_isbn("12345") is None
    assert audiobook_parser.normalize_isbn(None) is None


def test_parse_description_extracts_labeled_facts_and_ignores_prose() -> None:
    parsed = audiobook_parser.parse_description(
        "[b]Quality:[/b] 96kbps; Unabridged.<br />"
        "[b]Runtime:[/b] 21:02:04<br />"
        "[b]Read by:[/b] Simon Vance, Scott Brick<br />"
        "ASIN: b002v1of70"
    )
    assert parsed == audiobook_parser.AudiobookDescription(
        lead_narrator="Simon Vance",
        runtime_minutes=1262,
        abridged=False,
        asin="B002V1OF70",
    )

    prose = audiobook_parser.parse_description(
        "<p>An abridged history of the desert that every reader of Dune will read by the sea.</p>"
        "<p>An abridged history of art.</p>"
        "<p>Not abridged.</p>"
        "<p>Length: 5 hours</p>"
    )
    assert prose == audiobook_parser.AudiobookDescription()


def test_parse_description_handles_abridged_labels_initials_links_and_conflicts() -> None:
    assert audiobook_parser.parse_description("Abridged: No").abridged is False
    assert audiobook_parser.parse_description("Abridged: FALSE").abridged is False
    assert audiobook_parser.parse_description("Abridged: Yes").abridged is True
    assert audiobook_parser.parse_description("Unabridged: No").abridged is True
    assert audiobook_parser.parse_description("Unabridged: Yes").abridged is False
    assert audiobook_parser.parse_description("Abridged: Unknown").abridged is None
    assert audiobook_parser.parse_description("Unabridged").abridged is False
    assert audiobook_parser.parse_description("Quality: Not abridged").abridged is False

    assert audiobook_parser.parse_description("Reader: Michael J. Sullivan").lead_narrator == (
        "Michael J. Sullivan"
    )
    assert audiobook_parser.parse_description("Reader: R. C. Bray").lead_narrator == "R. C. Bray"

    assert (
        audiobook_parser.parse_description(
            '<a href="https://www.audible.com/pd/Dune/B002V1OF70">Audible</a>'
        ).asin
        == "B002V1OF70"
    )
    assert (
        audiobook_parser.parse_description(
            "[url=https://audible.com/pd/B002V1OF70]Listen[/url]"
        ).asin
        == "B002V1OF70"
    )

    # Conflicting fields in multi-book packs yield no evidence.
    assert (
        audiobook_parser.parse_description("Reader: Simon Vance\nReader: Scott Brick").lead_narrator
        == ""
    )
    assert (
        audiobook_parser.parse_description("Runtime: 5 hours\nRuntime: 12:12:00").runtime_minutes
        is None
    )
    assert audiobook_parser.parse_description("Runtime: 5:00 / 12:12").runtime_minutes is None
    assert audiobook_parser.parse_description("ASIN: B002V1OF70 / B0000547CO").asin == ""
