"""Unreleased changes live in one file each until a release (docs/changelog/README.md)."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest
from tools import release_changelog

CHANGELOG = "# Changelog\n\nIntro.\n\n## [0.1.0] - 2026-12-20\n\n- First.\n"
DAY = date(2027, 1, 2)


@pytest.fixture
def repository(tmp_path: Path) -> Path:
    (tmp_path / "docs/changelog").mkdir(parents=True)
    (tmp_path / "docs/changelog/README.md").write_text("# How to\n")
    (tmp_path / "CHANGELOG.md").write_text(CHANGELOG)
    return tmp_path


def add(repository: Path, name: str, text: str) -> Path:
    path = repository / "docs/changelog" / name
    path.write_text(text)
    return path


def test_a_release_groups_the_entries_and_removes_their_files(repository: Path) -> None:
    add(repository, "a.md", "### Fixed\n\n- Fix a,\n  in two lines.\n")
    add(repository, "b.md", "### Fixed\n\n- Fix b.\n\n### Added\n\n- Add b.\n")

    release_changelog.release(repository, "0.2.0", DAY)

    assert (repository / "CHANGELOG.md").read_text() == (
        "# Changelog\n\nIntro.\n\n"
        "## [0.2.0] - 2027-01-02\n\n"
        "### Added\n\n- Add b.\n\n"
        "### Fixed\n\n- Fix a,\n  in two lines.\n- Fix b.\n\n"
        "## [0.1.0] - 2026-12-20\n\n- First.\n"
    )
    assert [path.name for path in (repository / "docs/changelog").iterdir()] == ["README.md"]


@pytest.mark.parametrize(
    "text", ["- No heading.\n", "### Fixes\n\n- Unknown.\n", "### Fixed\n\nNo list.\n", ""]
)
def test_a_malformed_entry_stops_the_release_unchanged(repository: Path, text: str) -> None:
    good = add(repository, "a.md", "### Fixed\n\n- Fix a.\n")
    add(repository, "b.md", text)

    with pytest.raises(ValueError, match=r"b\.md"):
        release_changelog.release(repository, "0.2.0", DAY)

    assert good.exists()
    assert (repository / "CHANGELOG.md").read_text() == CHANGELOG


@pytest.mark.parametrize("version", ["v0.2.0", "0.1.0"])
def test_a_bad_or_released_version_is_refused(repository: Path, version: str) -> None:
    entry = add(repository, "a.md", "### Fixed\n\n- Fix a.\n")
    with pytest.raises(ValueError, match=version):
        release_changelog.release(repository, version, DAY)
    assert entry.exists()


def test_a_release_without_entries_is_refused(repository: Path) -> None:
    with pytest.raises(ValueError, match="no entries"):
        release_changelog.release(repository, "0.2.0", DAY)


@pytest.mark.reads_docs
def test_unreleased_changes_are_valid_entry_files() -> None:
    for path in release_changelog.entry_files(release_changelog.REPOSITORY):
        release_changelog.parse(path)
    assert "[Unreleased]" not in (release_changelog.REPOSITORY / "CHANGELOG.md").read_text(), (
        "add a file to docs/changelog/ instead of editing CHANGELOG.md"
    )
