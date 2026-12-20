"""Path-shaped input: splitting a file path and reading the context its
folders carry (docs/adr/0006-parse-path-public-api.md).

Pure string helpers only — no dependency on :mod:`solarr_parser.api`, which
orchestrates them. A folder contributes exactly two things the file name
cannot state on its own: a season number (``…/Season 2/E05-06 - Title``) and
the release name a batch download was published under
(``Series Title 921-928 […]/921.mkv``).
"""

from __future__ import annotations

import re

from ._tokens import PLAYABLE_EXTENSIONS

_SEPARATOR_RE = re.compile(r"[\\/]+")

# A trailing ``.token`` is only a file extension if it names a container —
# same rule as ``_quality``; the path seam additionally strips subtitle
# extensions, since ``parse_path`` sees subtitle files during imports.
_EXTENSION_RE = re.compile(r"\.([a-z0-9]{2,4})$", re.IGNORECASE)
_KNOWN_EXTENSIONS = PLAYABLE_EXTENSIONS | {"ass", "srt", "sub"}


# A file whose name opens with a bare number inside a season folder: the number
# is the episode (``Season 01/01 Pilot (1080p HD).mkv``).
_LEADING_NUMBER_RE = re.compile(r"^(\d{1,3})(?=[\s._-]|$)")

# A file named nothing but its number, the shape a batch release unpacks to.
_BARE_NUMBER_RE = re.compile(r"^(\d{1,4})$")

# A file name separating season and episode by one space (``Title S02 01.mkv``)
# means ``S02E01``; a release name of that shape is a multi-season pack, so
# only the path seam rewrites it (upstream ``PathPreSubstitutionRegex``). Unlike
# upstream, ``S01 10bit`` is left alone: ``10bit`` is a bit depth, not E10.
_SPACED_SEASON_EPISODE_RE = re.compile(
    r"(?P<separator>^|[-_. ])S(?P<season>\d{1,2})(?!\d) (?P<episode>\d{1,2})(?![A-Za-z0-9])",
    re.IGNORECASE,
)


def split_path(path: str) -> tuple[str, str]:
    """``(folder, name)`` for a Windows or POSIX path.

    ``folder`` is the empty string when the path names no directory. A drive
    letter is not a folder — nothing useful is ever stated in ``z:``.
    """
    parts = [part for part in _SEPARATOR_RE.split(path.strip()) if part]
    if not parts:
        return "", ""
    name = parts[-1]
    folder = parts[-2] if len(parts) > 1 else ""
    if re.fullmatch(r"[A-Za-z]:", folder):
        folder = ""
    return folder, name


def remove_file_extension(name: str) -> str:
    """Strip a trailing container extension. Release names end in all sorts of
    things that fit the shape (``…S02E15.720p``), so the token must name a
    container to count."""
    match = _EXTENSION_RE.search(name)
    extension: str = match.group(1).lower() if match is not None else ""
    if match is not None and extension in _KNOWN_EXTENSIONS:
        return name[: match.start()]
    return name


def mark_spaced_episode(name: str) -> str:
    """Rewrite a file name's ``S02 01`` numbering as ``S02E01``."""
    return _SPACED_SEASON_EPISODE_RE.sub(r"\g<separator>S\g<season>E\g<episode>", name)


def leading_episode_number(name: str) -> int | None:
    match = _LEADING_NUMBER_RE.match(name.strip())
    return None if match is None else int(match.group(1))


def bare_number(name: str) -> int | None:
    match = _BARE_NUMBER_RE.match(name.strip())
    return None if match is None else int(match.group(1))
