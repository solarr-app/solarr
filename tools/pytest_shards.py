"""Divide the Python test files between CI's two runners by how long they take.

``pytest_durations.json`` holds the seconds each file took. Refresh it with
``uv run pytest -n 4 --solarr-record-durations`` when the runners drift apart. A
stale file only costs balance: each test file still runs on exactly one runner.
"""

from __future__ import annotations

import json
from collections.abc import Collection, Mapping
from math import fsum
from pathlib import Path
from statistics import fmean

DURATIONS = Path(__file__).with_name("pytest_durations.json")


def read_durations(path: Path = DURATIONS) -> dict[str, float]:
    return json.loads(path.read_text()) if path.exists() else {}


def record_durations(measured: Mapping[str, float], root: Path, path: Path = DURATIONS) -> None:
    """Replace the times of the files just run, and drop files that are gone."""

    merged = {**read_durations(path), **measured}
    kept = {name: round(merged[name], 1) for name in sorted(merged) if (root / name).is_file()}
    path.write_text(json.dumps(kept, indent=2) + "\n")


def primary_files(
    files: Collection[str], pinned: Collection[str], durations: Mapping[str, float]
) -> set[str]:
    """The files the primary runner takes; the secondary takes the rest.

    ``pinned`` files always go to the primary. The others go, longest first, to
    the runner with less to do. A file without a recorded time counts as average.
    """

    average = fmean(durations.values()) if durations else 1.0
    seconds = {name: durations.get(name, average) for name in files}
    primary = set(pinned)
    loads = [fsum(seconds[name] for name in primary), 0.0]
    for name in sorted(set(files) - primary, key=lambda name: (-seconds[name], name)):
        shard = 0 if loads[0] <= loads[1] else 1
        loads[shard] += seconds[name]
        if shard == 0:
            primary.add(name)
    return primary
