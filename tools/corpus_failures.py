#!/usr/bin/env python3
"""Report currently-failing corpus cases per fixture group.

The pytest run prints pass rates per *category*, which is too coarse to size a
checklist item: "release_group 36/364" says nothing about which of the sixteen
groups behind it are the work. This walks the same registry the harness walks
and runs each adapter directly, so the output is the split-the-checklist view.

    uv run tools/corpus_failures.py            # failing groups only
    uv run tools/corpus_failures.py --all      # every mapped group

Categories a group belongs to come from corpus_map.REGISTRY, so this stays
correct as groups are re-triaged. Adapters raise NotImplementedError while a
seam is unwritten, which counts as failing here exactly as it does in pytest.
"""

from __future__ import annotations

import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

TESTS = Path(__file__).resolve().parent.parent / "packages" / "parser" / "tests"
sys.path.insert(0, str(TESTS))

from corpus_loader import load_corpus
from corpus_map import REGISTRY, Mapped


def _passes(spec: Mapped, case_data: dict[str, Any]) -> bool:
    """Run one adapter the way the harness does: any exception is a failure.

    NotImplementedError from an unwritten seam and a genuine assertion failure
    are the same signal here - the case does not pass yet.
    """
    try:
        spec.adapter(case_data)
    except Exception:  # noqa: BLE001 - the exception type is not the question
        return False
    return True


def main() -> int:
    show_all = "--all" in sys.argv[1:]
    stats: dict[tuple[str, str, str, str], list[int]] = defaultdict(lambda: [0, 0])

    for case in load_corpus():
        spec = REGISTRY.get(case.key)
        if not isinstance(spec, Mapped):
            continue
        key = (spec.category, case.project, case.fixture, case.group)
        stats[key][1] += 1
        if _passes(spec, case.data):
            stats[key][0] += 1

    # Category first, then biggest chunk of work within it: that ordering is
    # what you read down when carving items out of a category.
    rows = sorted(stats, key=lambda k: (k[0], -(stats[k][1] - stats[k][0]), k))
    total = 0
    for key in rows:
        passed, seen = stats[key]
        failing = seen - passed
        if failing == 0 and not show_all:
            continue
        total += failing
        category, project, fixture, group = key
        print(f"{category:<14} {failing:>4} fail /{seen:>4}  {project}/{fixture}::{group}")
    print(f"{'total':<14} {total:>4} failing")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
