"""The GitHub Release notes come from the tag's changelog section (docs/releasing.md)."""

from __future__ import annotations

import subprocess
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "tools/github_release.sh"
CHANGELOG = """# Changelog

## [0.2.0rc1] - 2027-01-02

- Candidate.

## [0.2.0] - 2027-01-01

### Added

- A thing; see [the guide](docs/setup.md).

## [0.1.0] - 2026-12-20

- First.
"""


def _notes(tmp_path: Path, tag: str) -> subprocess.CompletedProcess[str]:
    (tmp_path / "CHANGELOG.md").write_text(CHANGELOG)
    return subprocess.run(
        ["bash", str(SCRIPT), "--notes", tag],
        cwd=tmp_path,
        env={"PATH": "/usr/bin:/bin", "GITHUB_REPOSITORY": "o/r"},
        capture_output=True,
        text=True,
        check=False,
    )


def test_notes_are_exactly_the_tags_section_with_absolute_links(tmp_path: Path) -> None:
    assert _notes(tmp_path, "v0.2.0").stdout.strip() == (
        "### Added\n\n- A thing; see [the guide](https://github.com/o/r/blob/v0.2.0/docs/setup.md)."
    )
    assert _notes(tmp_path, "v0.2.0rc1").stdout.strip() == "- Candidate."


def test_a_tag_without_a_section_is_refused(tmp_path: Path) -> None:
    result = _notes(tmp_path, "v0.3.0")
    assert result.returncode == 1
    assert "no section for 0.3.0" in result.stderr
