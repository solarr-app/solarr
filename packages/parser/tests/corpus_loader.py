"""Loads the language-neutral YAML corpus fixtures of upstream for the harness.

``corpus/audiobook/`` holds Solarr's own; ``test_audiobook.py`` runs those.

Fixture layout (produced by tools/extract_corpus.py in the Solarr repo): one
file per upstream C# test fixture; ``groups`` = test methods; ``cases`` =
[TestCase] attributes mapped positionally onto the method's parameter names.
"""

from __future__ import annotations

import functools
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

CORPUS_DIR = Path(__file__).parent / "corpus"

_PROJECTS = ("radarr", "sonarr")

# NUnit metadata that is not part of the expectation.
_STRIPPED_KEYS = frozenset({"Description", "$test_name"})

GroupKey = tuple[str, str, str]  # (project, fixture stem, group name)


@dataclass(frozen=True)
class CorpusCase:
    project: str
    fixture: str
    group: str
    index: int
    data: dict[str, Any]

    @property
    def key(self) -> GroupKey:
        return (self.project, self.fixture, self.group)

    @property
    def id(self) -> str:
        return f"{self.project}-{self.fixture}-{self.group}-{self.index:03d}"


@functools.cache
def load_corpus() -> tuple[CorpusCase, ...]:
    cases: list[CorpusCase] = []
    for path in sorted(path for one in _PROJECTS for path in (CORPUS_DIR / one).glob("*.yaml")):
        doc = yaml.safe_load(path.read_text(encoding="utf-8"))
        for group, gdata in doc["groups"].items():
            for index, raw in enumerate(gdata["cases"]):
                data = {k: v for k, v in raw.items() if k not in _STRIPPED_KEYS}
                cases.append(CorpusCase(path.parent.name, path.stem, group, index, data))
    return tuple(cases)
