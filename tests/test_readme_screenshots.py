"""Contracts for the README screenshot command."""

from __future__ import annotations

import json
import re
import shutil
import tempfile
from pathlib import Path

import pytest
from tools import readme_screenshots

import solarr_parser


@pytest.mark.parametrize(("key", "sent"), [("", {}), ("own-key", {"api_key": "own-key"})])
def test_tmdb_uses_the_shared_token_unless_a_key_is_given(
    key: str, sent: dict[str, str], monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    configured: list[object] = []

    class StopAfterTmdb:
        def __init__(self, *arguments: object) -> None:
            pass

        def __call__(self, *arguments: str, stdin: str | None = None) -> object:
            if arguments[:3] == ("metadata-provider", "add", "tmdb"):
                assert stdin is not None
                configured.append(json.loads(stdin))
                raise readme_screenshots.ScreenshotError("stop")
            return []

    monkeypatch.setattr(readme_screenshots, "_Cli", StopAfterTmdb)
    with pytest.raises(readme_screenshots.ScreenshotError, match="stop"):
        readme_screenshots.seed("http://127.0.0.1:9", "key", tmp_path, key)
    assert configured == [sent]


@pytest.mark.parametrize("title", readme_screenshots.DEMO_TITLES, ids=lambda title: title.title)
def test_placeholder_names_parse_to_their_title(title: readme_screenshots.DemoTitle) -> None:
    files = readme_screenshots.placeholder_files(title, [(1, 1), (1, 2), (2, 1)])
    if title.release is not None:
        assert files
    for name, size in files:
        parsed = solarr_parser.parse(name)
        assert parsed is not None, name
        assert solarr_parser.normalize_title(parsed.title) == solarr_parser.normalize_title(
            title.title
        )
        assert parsed.quality is not None
        assert size > 1024**3
        if title.kind == "movie":
            assert parsed.year == title.year
        else:
            assert parsed.episodes is not None
            assert max(parsed.episodes.seasons) <= title.seasons_with_files


def test_a_title_without_release_has_no_files() -> None:
    title = readme_screenshots.DemoTitle("movie", "Arrival", 2016, None)
    assert readme_screenshots.placeholder_files(title, []) == []


def test_the_demo_mixes_complete_partial_and_missing() -> None:
    titles = readme_screenshots.DEMO_TITLES
    assert sum(title.kind == "movie" for title in titles) >= 12
    assert sum(title.kind == "series" for title in titles) >= 8
    assert any(title.release is None for title in titles)
    assert any(title.kind == "series" and title.seasons_with_files == 1 for title in titles)


def test_a_leftover_demo_folder_with_the_marker_is_replaced(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    old = tmp_path / "solarr-demo"
    old.mkdir()
    (old / ".solarr-readme-screenshots").touch()
    (old / "stale").touch()
    fresh = readme_screenshots.demo_directory()
    assert fresh == old
    assert not (fresh / "stale").exists()
    assert (fresh / ".solarr-readme-screenshots").exists()


def test_a_foreign_demo_folder_is_refused(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    (tmp_path / "solarr-demo").mkdir()
    (tmp_path / "solarr-demo" / "mine").touch()
    with pytest.raises(readme_screenshots.ScreenshotError, match="solarr-demo"):
        readme_screenshots.demo_directory()
    assert (tmp_path / "solarr-demo" / "mine").exists()


def test_missing_imagemagick_is_reported_before_anything_starts(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    monkeypatch.setattr(shutil, "which", lambda name: None if name == "magick" else f"/bin/{name}")
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    assert readme_screenshots.main(["--out", str(tmp_path / "out")]) == 1
    assert "ImageMagick" in capsys.readouterr().err
    assert not (tmp_path / "out").exists()
    assert not (tmp_path / "solarr-demo").exists()


@pytest.mark.reads_docs
def test_the_readme_shows_every_picture_in_both_themes_within_budget() -> None:
    readme = (readme_screenshots.REPOSITORY / "README.md").read_text()
    shown = set(re.findall(r"docs/images/readme/([a-z]+)-(light|dark)\.webp", readme))
    names = {name for name, _ in shown}
    assert names == set(readme_screenshots.SHOT_NAMES)
    assert shown == {(name, scheme) for name in names for scheme in readme_screenshots.SCHEMES}
    files = [readme_screenshots.DEFAULT_OUTPUT / f"{name}-{scheme}.webp" for name, scheme in shown]
    assert all(path.is_file() for path in files)
    assert sum(path.stat().st_size for path in files) <= 1_200_000


def test_a_failure_after_the_search_names_its_title(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    class FailingCli:
        def __init__(self, *arguments: object) -> None:
            pass

        def __call__(self, *arguments: str, stdin: str | None = None) -> object:
            if arguments[:2] == ("metadata", "search"):
                title = next(t for t in readme_screenshots.DEMO_TITLES if t.title == arguments[2])
                candidate = {"kind": title.kind, "title": title.title, "year": title.year}
                return {"candidates": [{**candidate, "namespace": "tmdb", "id": "1"}]}
            if arguments[:2] == ("library", "add"):
                raise readme_screenshots.ScreenshotError(
                    "solarr library add failed: server did not answer within 10 seconds"
                )
            return {}

    monkeypatch.setattr(readme_screenshots, "_Cli", FailingCli)
    first = readme_screenshots.DEMO_TITLES[0]
    with pytest.raises(readme_screenshots.ScreenshotError) as raised:
        readme_screenshots.seed("http://127.0.0.1:9", "key", tmp_path, "tmdb-key")
    assert f"{first.kind} {first.title} ({first.year})" in str(raised.value)
    assert "server did not answer" in str(raised.value)
    assert "tmdb-key" not in str(raised.value)
