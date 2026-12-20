"""Scene-name recognition (docs/adr/0007-scene-predicates-public-api.md).

A *scene* name is a release named to the scene's own conventions: no spaces,
a title, a numbering marker (``S04E17`` for TV, the release year for a movie),
quality, and a signing group at the very end. That shape is what tells a
consumer the name can be trusted verbatim — it is not a user-renamed file.

Pure string helpers plus one call into :mod:`solarr_parser._quality`; the
public wrappers live in :mod:`solarr_parser.api`.
"""

from __future__ import annotations

import re

from ._quality import parse_quality
from ._tokens import (
    DOWNLOAD_JOB_EXTENSIONS,
    PLAYABLE_EXTENSIONS,
    YEAR_PATTERN,
)
from .types import Resolution, Source

_WHITESPACE_RE = re.compile(r"\s")

# Full-width brackets are a scene-name spelling of the ASCII pair, not content.
_FULLWIDTH_BRACKETS = {"【": "[", "】": "]"}

# A trailing ``.token`` that names a file the release was delivered *as* —
# containers plus the download-job extensions a delivery decorates a scene
# name with.
_EXTENSION_RE = re.compile(r"\.([a-z0-9]{2,6})$", re.IGNORECASE)
_KNOWN_EXTENSIONS = PLAYABLE_EXTENSIONS | DOWNLOAD_JOB_EXTENSIONS | {"magnet"}

# title . marker . <anything> - group
#
# Every part is mandatory and the order is fixed, which is the whole rule: the
# corpus's negatives are each this shape with exactly one part removed (no
# title, no marker, no group), never a different shape. Quality is checked
# separately — it has no fixed position and a vocabulary this module should not
# duplicate.
_SCENE_RE = re.compile(
    r"^(?P<title>.+?)[._]"
    rf"(?:S\d{{2,4}}(?:E\d{{2,4}})?|{YEAR_PATTERN})"
    r"[._].+-(?P<group>[^.\-]+)$",
    re.IGNORECASE,
)


def _normalize(title: str) -> str:
    """The scene name inside a decorated one: full-width brackets folded, the
    delivery extension and a trailing underscore removed."""
    cleaned = title.strip()
    for wide, ascii_ in _FULLWIDTH_BRACKETS.items():
        cleaned = cleaned.replace(wide, ascii_)
    match = _EXTENSION_RE.search(cleaned)
    extension: str = match.group(1).lower() if match is not None else ""
    if match is not None and extension in _KNOWN_EXTENSIONS:
        cleaned = cleaned[: match.start()]
    return cleaned.rstrip("_")


def _states_quality(title: str) -> bool:
    """A scene name always states quality. Deferring to ``parse_quality``
    keeps one source-and-resolution vocabulary in the package; a name it reads
    nothing out of (``Series.Title.S04E17-DIMENSION``) states none."""
    quality = parse_quality(title)
    return quality.source is not Source.UNKNOWN or quality.resolution is not Resolution.UNKNOWN


def scene_name(title: str) -> str | None:
    """The scene name inside ``title``, or ``None`` when it is not one."""
    if not title:
        return None
    cleaned = _normalize(title)
    if _WHITESPACE_RE.search(cleaned) is not None:
        return None
    if _SCENE_RE.match(cleaned) is None:
        return None
    if not _states_quality(cleaned):
        return None
    return cleaned
