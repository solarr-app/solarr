"""Merging a release pull request tags it and announces it once (docs/releasing.md)."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

TOOLS = Path(__file__).resolve().parents[1] / "tools"
SECTIONS = "# Changelog\n\n## [0.3.1] - 2027-01-02\n\n- New.\n\n## [0.3.0] - 2027-01-01\n\n- Old.\n"
#: Records each release it creates, and lists them back.
FAKE_GH = """#!/usr/bin/env bash
touch "$RELEASES"
case "$2" in
    list) cat "$RELEASES" ;;
    create) [[ -z "${GH_FAILS:-}" ]] || exit 1; echo "$3" >>"$RELEASES" ;;
esac
"""


class Checkout:
    """A clone with a bare origin and a stand-in for ``gh``."""

    def __init__(self, root: Path) -> None:
        self.work = root / "work"
        self.releases = root / "releases"
        binaries = root / "bin"
        binaries.mkdir()
        (binaries / "gh").write_text(FAKE_GH)
        (binaries / "gh").chmod(0o755)
        self.environment = {
            "PATH": f"{binaries}:/usr/bin:/bin",
            "HOME": str(root),
            "RELEASES": str(self.releases),
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_AUTHOR_NAME": "t",
            "GIT_AUTHOR_EMAIL": "t@example.invalid",
            "GIT_COMMITTER_NAME": "t",
            "GIT_COMMITTER_EMAIL": "t@example.invalid",
        }
        self.origin = root / "origin.git"
        subprocess.run(["git", "init", "-q", "--bare", str(self.origin)], check=True)
        subprocess.run(["git", "init", "-q", str(self.work)], check=True)
        self.git("remote", "add", "origin", str(self.origin))
        shutil.copytree(TOOLS, self.work / "tools", ignore=lambda _, names: _not_scripts(names))
        self.commit(SECTIONS)

    def git(self, *arguments: str) -> str:
        return subprocess.run(
            ["git", *arguments],
            cwd=self.work,
            env=self.environment,
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()

    def commit(self, changelog: str) -> str:
        (self.work / "CHANGELOG.md").write_text(changelog)
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "change")
        return self.git("rev-parse", "HEAD")

    def run(self, **extra: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["bash", "tools/tag_release.sh"],
            cwd=self.work,
            env={**self.environment, **extra},
            check=False,
            capture_output=True,
            text=True,
        )

    def tags(self) -> dict[str, str]:
        """Each tag on the origin, with the commit it names."""

        lines = self.git("ls-remote", "--tags", "origin").splitlines()
        pairs = [line.split("\t") for line in lines]
        # Only an annotated tag has a peeled entry, which holds the commit.
        return {
            ref.removeprefix("refs/tags/").removesuffix("^{}"): commit
            for commit, ref in pairs
            if ref.endswith("^{}")
        }

    def released(self) -> list[str]:
        return self.releases.read_text().split() if self.releases.exists() else []


def _not_scripts(names: list[str]) -> set[str]:
    return {name for name in names if name not in {"tag_release.sh", "github_release.sh"}}


@pytest.fixture
def checkout(tmp_path: Path) -> Checkout:
    return Checkout(tmp_path)


def test_the_newest_version_is_tagged_on_this_commit_and_released(checkout: Checkout) -> None:
    result = checkout.run()
    assert result.returncode == 0, result.stderr
    assert checkout.tags() == {"v0.3.1": checkout.git("rev-parse", "HEAD")}
    assert checkout.released() == ["v0.3.1"]


def test_a_later_changelog_correction_neither_moves_the_tag_nor_releases_again(
    checkout: Checkout,
) -> None:
    released = checkout.git("rev-parse", "HEAD")
    assert checkout.run().returncode == 0
    checkout.commit(SECTIONS.replace("New.", "Newer."))
    checkout.git("tag", "-d", "v0.3.1")  # the workflow's checkout has no tags
    assert checkout.run().returncode == 0
    assert checkout.tags() == {"v0.3.1": released}
    assert checkout.released() == ["v0.3.1"]


def test_a_run_that_failed_before_the_tag_still_tags_the_release_commit(
    checkout: Checkout,
) -> None:
    released = checkout.git("rev-parse", "HEAD")
    (checkout.work / "feature").write_text("merged later")
    checkout.commit(SECTIONS.replace("New.", "Newer."))
    assert checkout.run().returncode == 0
    assert checkout.tags() == {"v0.3.1": released}


def test_a_shallow_checkout_tags_nothing(checkout: Checkout) -> None:
    head = checkout.commit(SECTIONS.replace("New.", "Newer."))
    (checkout.work / ".git" / "shallow").write_text(f"{head}\n")
    assert "full history" in checkout.run().stderr
    assert checkout.tags() == {}


def test_a_section_without_notes_tags_nothing(checkout: Checkout) -> None:
    checkout.commit(SECTIONS.replace("- New.\n", ""))
    assert "no section for 0.3.1" in checkout.run().stderr
    assert checkout.tags() == {}


def test_a_release_commit_with_unreleased_entries_is_not_tagged(checkout: Checkout) -> None:
    entries = checkout.work / "docs" / "changelog"
    entries.mkdir(parents=True)
    (entries / "README.md").write_text("format")
    (entries / "late-feature.md").write_text("### Added\n\n- Late.\n")
    checkout.commit("## [0.4.0] - 2027-01-03\n\n- Next.\n")
    result = checkout.run()
    assert result.returncode == 1
    assert "late-feature.md" in result.stderr
    assert checkout.tags() == {}


@pytest.mark.parametrize(
    ("version", "previous", "accepted"),
    [
        ("0.10.0", "0.9.0", True),
        ("0.4.0", "0.4.0rc1", True),
        ("0.4.0rc2", "0.4.0rc1", True),
        ("0.4.0rc1", "0.4.0", False),
        ("0.3.9", "0.5.0", False),
        ("0.3.0", "0.3.0", False),
    ],
)
def test_the_newest_version_must_follow_the_one_below(
    checkout: Checkout, version: str, previous: str, accepted: bool
) -> None:
    checkout.commit(
        f"## [{version}] - 2027-01-02\n\n- New.\n\n## [{previous}] - 2027-01-01\n\n- Old.\n"
    )
    assert (checkout.run().returncode == 0) is accepted
    assert list(checkout.tags()) == ([f"v{version}"] if accepted else [])


@pytest.mark.reads_docs
def test_this_repositorys_changelog_can_be_released() -> None:
    result = subprocess.run(
        ["bash", str(TOOLS / "tag_release.sh"), "--version"],
        cwd=TOOLS.parent,
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr


def test_a_run_that_stopped_after_the_tag_is_finished_by_the_next(checkout: Checkout) -> None:
    assert checkout.run(GH_FAILS="1").returncode != 0
    assert list(checkout.tags()) == ["v0.3.1"]
    assert checkout.released() == []
    assert checkout.run().returncode == 0
    assert checkout.released() == ["v0.3.1"]


@pytest.mark.parametrize("heading", ["## [Unreleased]", "## [0.4] - 2027-01-03", "## [0.4.0]"])
def test_an_unexpected_newest_heading_tags_nothing(checkout: Checkout, heading: str) -> None:
    checkout.commit(SECTIONS.replace("## [0.3.1] - 2027-01-02", heading))
    result = checkout.run()
    assert result.returncode == 1
    assert heading in result.stderr
    assert checkout.tags() == {}
    assert checkout.released() == []
