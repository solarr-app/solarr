"""Read budgets over a scrubbed production snapshot; opt-in.

Runs only when ``SOLARR_SNAPSHOT`` is set (``latest`` or a path), so CI and the
pre-push gate never depend on household data:

    SOLARR_SNAPSHOT=latest uv run pytest -n0 tests/test_snapshot_reads.py

Budgets are statement counts, which do not vary with the machine, plus a loose
time bound; ``tools/bench_reads.py`` reports the numbers and compares bodies
against a base revision.
"""

from __future__ import annotations

import os

import pytest
from tools import bench_reads, prod_snapshot

pytestmark = pytest.mark.skipif(
    not os.environ.get(prod_snapshot.SNAPSHOT_ENV) or prod_snapshot.latest() is None,
    reason="set SOLARR_SNAPSHOT to run against a production snapshot",
)

#: A title page reads a fixed set of tables; it never scales with the library.
TITLE_STATEMENTS = 60
#: Loose: statement counts are the gate, time only catches a gross regression.
TITLE_SECONDS = 2.0


def test_title_reads_stay_within_budget_on_the_production_library() -> None:
    snapshot = prod_snapshot.latest()
    assert snapshot is not None
    titles = bench_reads.titles(snapshot, 3)
    paths = [f"/api/v1/library/{owner}/{key}" for owner, key in titles]
    paths += [f"/api/v1/queue?target={owner}/{key}" for owner, key in titles]

    results = bench_reads.measure(snapshot, paths, repeat=3)

    over = {
        path: result
        for path, result in results.items()
        if result["status"] != 200
        or result["statements"] > TITLE_STATEMENTS
        or result["seconds"] > TITLE_SECONDS
    }
    assert not over, over


#: The Library list reads every host-owned fact once for the whole library: its count is fixed,
#: whatever the library holds or is sorted by.
LIBRARY_STATEMENTS = 40
#: Loose: a household library is read whole before paging, on purpose.
LIBRARY_SECONDS = 3.0


def test_library_reads_stay_within_budget_on_the_production_library() -> None:
    snapshot = prod_snapshot.latest()
    assert snapshot is not None
    paths = [
        f"/api/v1/library?page_size=50&sort={sort}"
        for sort in ("title", "size", "profile", "release", "aired", "rating", "missing")
    ]

    results = bench_reads.measure(snapshot, paths, repeat=3)

    over = {
        path: result
        for path, result in results.items()
        if result["status"] != 200
        or result["statements"] > LIBRARY_STATEMENTS
        or result["seconds"] > LIBRARY_SECONDS
    }
    assert not over, over


#: Lists decide over summaries and hydrate one page: each fell from
#: 600 ms or more, and compat history from 15,342 statements, on the first
#: snapshot measured. Rejections outnumber acquisitions by about 150 to 1 there.
ACTIVITY_STATEMENTS = 300
ACTIVITY_SECONDS = 0.5


def test_activity_lists_read_one_page_on_the_production_library() -> None:
    snapshot = prod_snapshot.latest()
    assert snapshot is not None
    paths = [
        "/api/v1/overview",
        "/api/v1/queue?page_size=50",
        "/api/v1/queue?page_size=50&current=true",
        "/api/v1/history?page_size=50",
        "/radarr/api/v3/history?pageSize=50",
    ]

    results = bench_reads.measure(snapshot, paths, repeat=3)

    over = {
        path: result
        for path, result in results.items()
        if result["status"] != 200
        or result["statements"] > ACTIVITY_STATEMENTS
        or result["seconds"] > ACTIVITY_SECONDS
    }
    assert not over, over
