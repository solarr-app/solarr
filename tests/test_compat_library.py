"""Fail-closed checks for malformed captured-library fixtures.

The valid fixtures are exercised end to end by the compatibility replay. These
negative controls keep extraction strict when required structure is absent.
"""

from __future__ import annotations

from pathlib import PurePosixPath

import pytest

from solarr.compat.library import relative_to
from solarr.compat.metadata import _url_suffix

from .compat_library import MalformedFixture


def test_extract_series_raises_on_a_malformed_fixture(monkeypatch: pytest.MonkeyPatch) -> None:
    from . import compat_library
    from .compat_replay import Exchange

    # "title" is missing from this row, which is the failure this test exists
    # to pin: extraction must raise, not silently default.
    broken = Exchange(
        scenario="overseerr_library",
        surface="sonarr",
        method="GET",
        path="/api/v3/series",
        query="",
        body=None,
        request_headers={},
        status=200,
        headers={},
        response_body=[{"sortTitle": "breaking bad"}],
    )

    def fake_load(scenarios: list[str]) -> list[Exchange]:
        del scenarios
        return [broken]

    monkeypatch.setattr(compat_library, "load", fake_load)

    with pytest.raises(MalformedFixture, match="missing key"):
        compat_library.extract_series()


def test_extract_series_raises_when_the_body_is_not_an_array(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from . import compat_library
    from .compat_replay import Exchange

    broken = Exchange(
        scenario="overseerr_library",
        surface="sonarr",
        method="GET",
        path="/api/v3/series",
        query="",
        body=None,
        request_headers={},
        status=200,
        headers={},
        response_body={"not": "an array"},
    )

    def fake_load(scenarios: list[str]) -> list[Exchange]:
        del scenarios
        return [broken]

    monkeypatch.setattr(compat_library, "load", fake_load)

    with pytest.raises(MalformedFixture):
        compat_library.extract_series()


@pytest.mark.parametrize(
    ("path", "root"),
    [
        ("/movies/Film (2020)/Film (2020).mkv", "/movies/Film (2020)"),
        ("/movies/Film (2020)/Sub/Film (2020).mkv", "/movies/Film (2020)/"),
        ("/movies/Other/Film.mkv", "/movies/Film (2020)"),
        ("/movies/Film (2020)", "/movies/Film (2020)"),
        ("/a/b/", "/"),
        ("relative/file.mkv", "/"),
        ("/a/.hidden", "/a"),
        ("/a/./b.mkv", "/a"),
        ("/a//b.mkv", "/a"),
        ("/", "/"),
        ("/", ""),
        ("", "/a"),
        ("", ""),
    ],
)
def test_relative_to_matches_pure_posix_path(path: str, root: str) -> None:
    try:
        expected = (
            str(PurePosixPath(path).relative_to(PurePosixPath(root)))
            if root
            else PurePosixPath(path).name
        )
    except ValueError:
        expected = PurePosixPath(path).name
    assert relative_to(path, root) == expected


@pytest.mark.parametrize(
    "url",
    [
        "",
        "/",
        "https://img.example/poster.jpg",
        "https://img.example/poster.jpg/",
        "https://img.example/noext",
        "https://img.example/.hidden",
        "https://img.example/..hidden",
        "https://img.example/.hidden.png",
        "https://img.example/foo.",
        "https://img.example/.",
        "https://img.example/..",
        "https://img.example/...",
        "https://img.example/a.jpg/.",
        "https://img.example/a/./b.png",
    ],
)
def test_url_suffix_matches_pure_posix_path(url: str) -> None:
    assert _url_suffix(url) == PurePosixPath(url).suffix
