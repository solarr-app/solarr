"""Print a fingerprint of every tracked file the Python tests may depend on.

CI skips the suite when this fingerprint already passed (``.github/workflows/ci.yml``).
Prose is left out, so a test that opens it is marked ``reads_docs`` and always
runs; the root ``conftest.py`` fails an unmarked test that opens prose. That check
sees this process only: a subprocess that reads prose needs the marker by hand.
"""

from __future__ import annotations

import hashlib
import subprocess
from pathlib import Path

REPOSITORY = Path(__file__).resolve().parents[1]
PROSE_FOLDERS = ("docs/", ".agents/", ".github/ISSUE_TEMPLATE/")


def is_prose(path: str) -> bool:
    """Whether a repository-relative path is documentation: those folders, or a root ``*.md``."""

    return path.startswith(PROSE_FOLDERS) or ("/" not in path and path.endswith(".md"))


def fingerprint(repository: Path) -> str:
    """Hash the mode, content and path of every tracked file but prose, as staged in Git."""

    listed = subprocess.run(
        ["git", "ls-files", "--stage", "-z"], cwd=repository, check=True, capture_output=True
    ).stdout
    digest = hashlib.sha256()
    for entry in listed.split(b"\0"):
        # Each entry is "<mode> <blob> <stage>\t<path>".
        if entry and not is_prose(entry.split(b"\t", 1)[1].decode(errors="surrogateescape")):
            digest.update(entry + b"\0")
    return digest.hexdigest()


if __name__ == "__main__":
    print(fingerprint(REPOSITORY))
