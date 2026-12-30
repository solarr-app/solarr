"""How CI divides the test files between its two runners."""

from __future__ import annotations

import json
from pathlib import Path

from tools.pytest_shards import primary_files, read_durations, record_durations


def test_the_longest_files_are_spread_over_both_runners() -> None:
    durations = {"a": 50.0, "b": 40.0, "c": 30.0, "d": 20.0}
    assert primary_files(durations, (), durations) == {"a", "d"}


def test_pinned_files_stay_on_the_primary_and_count_towards_its_load() -> None:
    durations = {"docs": 60.0, "a": 30.0, "b": 25.0}
    assert primary_files(durations, {"docs"}, durations) == {"docs"}


def test_a_file_without_a_recorded_time_counts_as_average() -> None:
    durations = {"long": 30.0, "short": 10.0}
    assert primary_files(["new", "short", "long"], (), durations) == {"long"}


def test_the_division_ignores_collection_order_and_needs_no_recording() -> None:
    files = ["c", "a", "d", "b"]
    assert primary_files(files, (), {}) == primary_files(sorted(files), (), {}) == {"a", "c"}


def test_recording_keeps_files_not_run_and_drops_deleted_ones(tmp_path: Path) -> None:
    for name in ("run.py", "not_run.py"):
        (tmp_path / name).touch()
    path = tmp_path / "durations.json"
    path.write_text(json.dumps({"run.py": 9.0, "not_run.py": 2.0, "deleted.py": 3.0}))
    record_durations({"run.py": 1.26}, tmp_path, path)
    assert read_durations(path) == {"not_run.py": 2.0, "run.py": 1.3}
