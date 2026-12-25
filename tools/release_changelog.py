"""Move the entries in ``docs/changelog/`` into a new ``CHANGELOG.md`` section.

uv run python tools/release_changelog.py 0.3.0

Every change adds its own entry file, so pull requests do not conflict in the
changelog (``docs/changelog/README.md``). Edit the resulting section for readers.
"""

from __future__ import annotations

import argparse
import re
from datetime import UTC, date, datetime
from pathlib import Path

REPOSITORY = Path(__file__).resolve().parents[1]
HEADINGS = ("Added", "Changed", "Deprecated", "Removed", "Fixed", "Security")


def entry_files(repository: Path) -> list[Path]:
    """The unreleased entry files, by name."""

    folder = repository / "docs/changelog"
    return sorted(path for path in folder.glob("*.md") if path.name != "README.md")


def parse(path: Path) -> dict[str, str]:
    """The text under each heading of one entry file; raises ``ValueError`` if malformed."""

    before, *parts = re.split(r"^#+ +(.+?) *$", path.read_text(), flags=re.MULTILINE)
    if before.strip() or not parts:
        raise ValueError(f"{path.name}: must start with a heading such as '### Fixed'")
    sections: dict[str, str] = {}
    for heading, text in zip(parts[::2], parts[1::2], strict=True):
        if heading not in HEADINGS:
            raise ValueError(f"{path.name}: '{heading}' is not one of {', '.join(HEADINGS)}")
        if heading in sections:
            raise ValueError(f"{path.name}: '{heading}' appears twice")
        if not text.strip().startswith("- "):
            raise ValueError(f"{path.name}: '{heading}' must hold a '- ' list")
        sections[heading] = text.strip()
    return sections


def release(repository: Path, version: str, day: date) -> None:
    """Write the version's section above the previous one and delete the entry files."""

    if not re.fullmatch(r"\d+\.\d+\.\d+((a|b|rc)\d+)?", version):
        raise ValueError(f"'{version}' is not a version such as 0.3.0 or 0.3.0rc1")
    changelog = repository / "CHANGELOG.md"
    current = changelog.read_text()
    if f"\n## [{version}]" in current:
        raise ValueError(f"CHANGELOG.md already has a section for {version}")
    files = entry_files(repository)
    if not files:
        raise ValueError("docs/changelog/ has no entries")
    entries = [parse(path) for path in files]

    blocks = [f"## [{version}] - {day.isoformat()}"]
    for heading in HEADINGS:
        texts = [entry[heading] for entry in entries if heading in entry]
        if texts:
            blocks.append(f"### {heading}\n\n" + "\n".join(texts))
    header, marker, released = current.partition("\n## [")
    section = "\n\n".join(blocks)
    changelog.write_text(f"{header.rstrip()}\n\n{section}\n{marker}{released}")
    for path in files:
        path.unlink()


def main() -> None:
    parser = argparse.ArgumentParser(description="Move unreleased entries into CHANGELOG.md.")
    parser.add_argument("version", help="the version to release, without the leading v")
    try:
        release(REPOSITORY, parser.parse_args().version, datetime.now(UTC).date())
    except ValueError as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
