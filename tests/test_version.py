"""The packages report the version their build derived from git tags (docs/releasing.md)."""

from __future__ import annotations

from importlib.metadata import version

import pytest

import solarr
import solarr_parser
import solarr_plugin_api


@pytest.mark.parametrize(
    ("distribution", "reported"),
    [
        ("solarr", solarr.__version__),
        ("solarr-parser", solarr_parser.__version__),
        ("solarr-plugin-api", solarr_plugin_api.__version__),
    ],
)
def test_each_package_reports_a_version_derived_from_git(distribution: str, reported: str) -> None:
    # Not compared to each other: a wheel build rewrites the version file, so
    # in an editable install it can be newer than the installed metadata.
    assert reported != "0.0.0"
    assert version(distribution) != "0.0.0"
