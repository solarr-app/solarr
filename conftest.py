"""Workspace-level pytest options. pytest_addoption is only honored from the
rootdir conftest (or an installed plugin), so it lives here; the corpus
machinery that consumes it lives in packages/parser/tests/conftest.py."""

import hashlib
import os
import sys
from collections.abc import Generator
from pathlib import Path

import pytest
from tools.pytest_fingerprint import REPOSITORY, is_prose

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


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption(
        "--solarr-shard",
        type=int,
        choices=(0, 1),
        help="Run one of the two CI partitions, keeping each test file together.",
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
    docs_files = {item.path for item in items if item.get_closest_marker("reads_docs")}
    selected: list[pytest.Item] = []
    deselected: list[pytest.Item] = []
    for item in items:
        path = item.nodeid.partition("::")[0]
        group = 0 if item.path in docs_files else hashlib.sha256(path.encode()).digest()[-1] & 1
        (selected if group == shard else deselected).append(item)
    items[:] = selected
    config.hook.pytest_deselected(items=deselected)
