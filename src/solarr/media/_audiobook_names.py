"""What Solarr adds to an audiobook release name: a quality, and the indexer's own statements.

``audiobook_parser`` reads the name itself (ADR-0095). The other audiobook modules
take what they need of it from here.
"""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass, fields

from solarr.quality.definitions import AUDIOBOOK_DEFINITIONS, grade_audio_bitrate
from solarr_parser import Language, audiobook_parser

ASIN_RE = audiobook_parser.ASIN_RE
ISBN_TAG_RE = audiobook_parser.ISBN_TAG_RE
CREDIT_PHRASES = audiobook_parser.CREDIT_PHRASES
NameWord = audiobook_parser.NameWord
extract_identifiers = audiobook_parser.extract_identifiers
name_parts = audiobook_parser.name_parts
name_words = audiobook_parser.name_words
normalize_isbn = audiobook_parser.normalize_isbn
written_words = audiobook_parser.written_words

#: The definition of a stated format whose bitrate does not matter.
_GRADES = {
    "flac": "flac",
    "m4a": "aac-standard",
    "aac": "aac-standard",
    "opus": "aac-standard",
    "ogg": "aac-standard",
}


@dataclass(frozen=True, slots=True)
class Stated:
    """What the indexer says of a release beside its name; blank when it does not."""

    author: str = ""
    title: str = ""
    languages: tuple[Language, ...] = ()
    lead_narrator: str = ""
    runtime_minutes: int | None = None
    abridged: bool | None = None
    asin: str = ""


@dataclass(frozen=True, slots=True)
class ReleaseName(audiobook_parser.AudiobookRelease):
    """What a release's name states, with what the indexer says beside it."""

    stated: Stated = Stated()

    @property
    def quality(self) -> str:
        """An ``AUDIOBOOK_DEFINITIONS`` id, "unknown" when the name states none."""

        return _quality(self.formats, min(self.bitrates, default=0) * 1000)


def read_release_name(name: str) -> ReleaseName | None:
    """What ``name`` states, or ``None`` for a film's, an episode's or an e-book's."""

    parsed = audiobook_parser.parse(name)
    if parsed is None:
        return None
    return ReleaseName(**{field.name: getattr(parsed, field.name) for field in fields(parsed)})


def _quality(formats: Collection[str], bitrate: int) -> str:
    """The lowest definition among the formats stated, so none is over-claimed."""

    graded = {
        grade_audio_bitrate(stated, bitrate)
        if stated in {"m4b", "mp3"}
        else _GRADES.get(stated, "unknown")
        for stated in formats
    }
    return next(
        (definition.id for definition in AUDIOBOOK_DEFINITIONS if definition.id in graded),
        "unknown",
    )
