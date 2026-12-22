"""Workspace-level pytest options. pytest_addoption is only honored from the
rootdir conftest (or an installed plugin), so it lives here; the corpus
machinery that consumes it lives in packages/parser/tests/conftest.py."""

import os
import sys
from collections.abc import Generator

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
        "--corpus-strict",
        action="store_true",
        default=False,
        help=(
            "Historical no-op: corpus cases always run as hard assertions now "
            "that the parser is implemented. Kept because driver scripts and "
            "docs reference it as the Phase 0 exit-gate invocation."
        ),
    )
