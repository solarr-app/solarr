"""The parser's output for every corpus and regression input is unchanged.

The corpus adapters check the facts upstream asserts, a few fields per case.
This compares every field of every candidate, so a change that moves output
the adapters do not look at still shows, and a refactor can be shown to move
none. The golden file is the contract here: an intended change regenerates it
(see ``golden_candidates.py``) and the diff is reviewed with the change.
"""

from __future__ import annotations

import json

from golden_candidates import GOLDEN_PATH, build


def test_parser_output_matches_golden_file() -> None:
    expected = GOLDEN_PATH.read_text(encoding="utf-8").splitlines()
    actual = build().splitlines()
    changed = [
        json.loads(now)["input"] for was, now in zip(expected, actual, strict=False) if was != now
    ]
    assert not changed, (
        f"{len(changed)} input(s) parse differently, first: {changed[:5]!r}; "
        "regenerate with golden_candidates.py if intended"
    )
    assert len(actual) == len(expected), "the set of golden inputs changed; regenerate"
