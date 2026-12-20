"""Every recognizer rule reads at least one name the suite knows.

A rule nothing exercises is either dead or untested, and either way a change
to it would pass unnoticed. Rule names are provenance with no public
observable, so this reaches the private ``trace`` and ``RULE_NAMES``: it is a
coverage bound on the rule tables, not a behavior test.
"""

from __future__ import annotations

from collections import Counter

from golden_candidates import golden_inputs

from solarr_parser import _absolute, _episodes, _movie
from solarr_parser._interpretations import trace

_DECLARED = _episodes.RULE_NAMES | _absolute.RULE_NAMES | _movie.RULE_NAMES


def _fired() -> Counter[str]:
    return Counter(rule for name in golden_inputs() for rule, _ in trace(name))


def test_every_declared_rule_reads_some_known_name() -> None:
    never = _DECLARED - _fired().keys()
    assert not never, f"rules no corpus or regression input exercises: {sorted(never)}"


def test_every_reading_names_a_declared_rule() -> None:
    undeclared = _fired().keys() - _DECLARED
    assert not undeclared, f"readings carry rule names no table declares: {sorted(undeclared)}"
