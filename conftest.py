"""Workspace-level pytest options. pytest_addoption is only honored from the
rootdir conftest (or an installed plugin), so it lives here; the corpus
machinery that consumes it lives in packages/parser/tests/conftest.py."""

import pytest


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
