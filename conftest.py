"""Workspace-level pytest options. pytest_addoption is only honored from the
rootdir conftest (or an installed plugin), so it lives here; the corpus
machinery that consumes it lives in packages/parser/tests/conftest.py."""

import hashlib
import os
import sys
from collections import defaultdict
from collections.abc import Generator
from pathlib import Path

import pytest
from tools.pytest_fingerprint import REPOSITORY, is_prose
from tools.pytest_shards import primary_files, read_durations, record_durations

_ROOT = f"{REPOSITORY}{os.sep}"
_may_read_docs = False


def _refuse_unmarked_prose(event: str, arguments: tuple[object, ...]) -> None:
    if event != "open" or _may_read_docs or not isinstance(arguments[0], str):
        return
    path = os.path.abspath(arguments[0])
    if path.startswith(_ROOT) and is_prose(path.removeprefix(_ROOT)):
        raise RuntimeError(
            f"{path} is documentation, which CI's test cache ignores: "
            "mark this test with pytest.mark.reads_docs"
        )


# An audit hook stays for the life of the process, so it is installed once, here.
sys.addaudithook(_refuse_unmarked_prose)


@pytest.hookimpl(wrapper=True)
def pytest_runtest_protocol(item: pytest.Item) -> Generator[None, object, object]:
    global _may_read_docs
    _may_read_docs = item.get_closest_marker("reads_docs") is not None
    try:
        return (yield)
    finally:
        _may_read_docs = False


def _file_of(nodeid: str) -> str:
    return nodeid.partition("::")[0]


class _DurationRecorder:
    def __init__(self) -> None:
        self.seconds: defaultdict[str, float] = defaultdict(float)

    def pytest_runtest_logreport(self, report: pytest.TestReport) -> None:
        # A subtest reports a subclass, and its test already counts that time.
        if type(report) is pytest.TestReport:
            self.seconds[_file_of(report.nodeid)] += report.duration

    def pytest_sessionfinish(self, session: pytest.Session, exitstatus: int) -> None:
        # A run that failed or stopped early may have timed only part of a file.
        if exitstatus == pytest.ExitCode.OK:
            record_durations(self.seconds, session.config.rootpath)


def pytest_configure(config: pytest.Config) -> None:
    # Workers report to the controller, which alone sees every test.
    if config.getoption("--solarr-record-durations") and "PYTEST_XDIST_WORKER" not in os.environ:
        if any(config.getoption(name) for name in ("keyword", "markexpr", "lf", "deselect")) or any(
            "::" in argument for argument in config.args
        ):
            raise pytest.UsageError("--solarr-record-durations needs whole test files")
        config.pluginmanager.register(_DurationRecorder())


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption(
        "--solarr-shard",
        type=int,
        choices=(0, 1),
        help="Run one of the two CI partitions, keeping each test file together.",
    )
    parser.addoption(
        "--solarr-record-durations",
        action="store_true",
        help="Save how long each test file took, which divides the files between CI's runners.",
    )
    parser.addoption(
        "--corpus-strict",
        action="store_true",
        default=False,
        help=(
            "Historical no-op: corpus cases always run as hard assertions now "
            "that the parser is implemented. Kept because driver scripts and "
            "docs reference it as the Phase 0 exit-gate invocation."
        ),
    )


@pytest.hookimpl(trylast=True)
def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    shard = config.getoption("--solarr-shard")
    if shard is None:
        return

    # xdist compares the selected IDs within a job. Compare the entire
    # collection across jobs too, before filtering it by repository path.
    ids = [item.nodeid for item in items]
    if len(set(ids)) != len(ids):
        raise pytest.UsageError("duplicate test IDs in the CI collection")
    manifest = os.environ.get("SOLARR_PYTEST_COLLECTION")
    if manifest and os.environ.get("PYTEST_XDIST_WORKER", "gw0") == "gw0":
        digest = hashlib.sha256("\0".join(ids).encode()).hexdigest()
        Path(manifest).write_text(f"{shard}:{digest}\n")

    # The secondary may see a cache hit after the primary missed. Keep all
    # documentation readers on the primary even on a full run.
    docs_files = {_file_of(item.nodeid) for item in items if item.get_closest_marker("reads_docs")}
    primary = primary_files({_file_of(name) for name in ids}, docs_files, read_durations())
    selected: list[pytest.Item] = []
    deselected: list[pytest.Item] = []
    for item in items:
        group = 0 if _file_of(item.nodeid) in primary else 1
        (selected if group == shard else deselected).append(item)
    items[:] = selected
    config.hook.pytest_deselected(items=deselected)
