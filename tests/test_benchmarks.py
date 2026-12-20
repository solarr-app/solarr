"""The benchmark suite still walks every flow against the current host.

The timings are not checked: what rots silently is a flow whose request the
host no longer answers, which would leave the benchmark measuring nothing.
"""

from __future__ import annotations

import gc
from pathlib import Path

import pytest
from benchmarks.__main__ import measure
from benchmarks.flows import FLOWS, StatementCounter, started

from solarr.cli import SERVE_GC_THRESHOLDS

from .conftest import leave_out_of_collections


@pytest.fixture(autouse=True)
def _small_heap() -> None:
    """Each flow ends with a full collection, which would walk all the worker holds."""

    leave_out_of_collections()


def test_every_flow_completes_on_a_small_library() -> None:
    results = measure(titles=30, repeat=1, selected=list(FLOWS))

    assert results["errors"] == {}
    timed = {name.split("/", 1)[0] for name in results["steps"]}
    assert timed == {*FLOWS, "cold_start"}
    # The automatic search reached a grab and an import, not just a request.
    assert (results["steps"]["automatic_search/import"]["statements"][0] or 0) > 0


def test_flows_also_run_against_a_uvicorn_server() -> None:
    """``--server`` serves the host over a loopback socket; the requests,
    statement counts and restart work as they do in-process."""

    results = measure(
        titles=30, repeat=1, selected=["open_app", "browse_library", "add_movie"], server=True
    )

    assert results["errors"] == {}
    assert results["meta"]["transport"] == "uvicorn"
    assert (results["steps"]["add_movie/add"]["statements"][0] or 0) > 0
    assert "cold_start/first library page" in results["steps"]


def test_a_step_pays_only_its_own_flows_writes() -> None:
    """A flow that ends on a write left its next flow's first read to
    pay for it; ``edit_monitoring`` ends by monitoring a title again."""

    alone = measure(titles=30, repeat=1, selected=["browse_library"])
    after = measure(titles=30, repeat=1, selected=["edit_monitoring", "browse_library"])

    assert alone["errors"] == after["errors"] == {}
    step = "browse_library/first page"
    assert after["steps"][step]["statements"] == alone["steps"][step]["statements"]


def test_the_host_collects_garbage_as_serve_does(tmp_path: Path) -> None:
    """Under CPython's defaults the benchmark ran collections a served
    host does not; the process's own thresholds come back afterwards."""

    before = gc.get_threshold()
    assert before != SERVE_GC_THRESHOLDS

    with StatementCounter() as counter, started(tmp_path / "s.db", tmp_path / "lib", counter):
        assert gc.get_threshold() == SERVE_GC_THRESHOLDS

    assert gc.get_threshold() == before
