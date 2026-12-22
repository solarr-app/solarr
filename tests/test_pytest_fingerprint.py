"""The CI cache may skip the suite only for changes no skipped test can see."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from tools import pytest_fingerprint


@pytest.fixture
def repository(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    # A hook exports the pushing worktree's paths; this repository is its own.
    names = subprocess.run(
        ["git", "rev-parse", "--local-env-vars"], check=True, capture_output=True, text=True
    )
    for name in names.stdout.splitlines():
        monkeypatch.delenv(name, raising=False)
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    for path in ("README.md", "docs/cli.md", "src/app.py", "uv.lock", "tests/notes.md"):
        write(tmp_path, path, "first")
    return tmp_path


def write(repository: Path, path: str, text: str) -> None:
    file = repository / path
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(text)
    subprocess.run(["git", "add", path], cwd=repository, check=True)


@pytest.mark.parametrize("path", ["README.md", "docs/cli.md", "docs/images/new.webp"])
def test_prose_keeps_the_fingerprint(repository: Path, path: str) -> None:
    before = pytest_fingerprint.fingerprint(repository)
    write(repository, path, "second")
    assert pytest_fingerprint.fingerprint(repository) == before


@pytest.mark.parametrize("path", ["src/app.py", "uv.lock", "tests/notes.md", "src/README.md"])
def test_anything_else_changes_the_fingerprint(repository: Path, path: str) -> None:
    before = pytest_fingerprint.fingerprint(repository)
    write(repository, path, "second")
    assert pytest_fingerprint.fingerprint(repository) != before


def test_a_rename_and_a_mode_change_the_fingerprint(repository: Path) -> None:
    before = pytest_fingerprint.fingerprint(repository)
    subprocess.run(["git", "mv", "src/app.py", "src/main.py"], cwd=repository, check=True)
    renamed = pytest_fingerprint.fingerprint(repository)
    subprocess.run(["git", "update-index", "--chmod=+x", "src/main.py"], cwd=repository, check=True)
    assert len({before, renamed, pytest_fingerprint.fingerprint(repository)}) == 3


def test_an_unmarked_test_cannot_read_prose() -> None:
    with pytest.raises(RuntimeError, match="reads_docs"):
        (pytest_fingerprint.REPOSITORY / "README.md").read_text()


@pytest.mark.reads_docs
def test_a_marked_test_reads_prose() -> None:
    assert (pytest_fingerprint.REPOSITORY / "README.md").read_text()
