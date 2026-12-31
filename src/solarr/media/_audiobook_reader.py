"""Read audiobook release names, and the paths of audiobook files."""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from pathlib import PurePosixPath

from solarr.quality.definitions import AUDIOBOOK_DOMAIN
from solarr_parser import Language, Revision, normalize_title, parse_languages
from solarr_plugin_api import Release

from ._audiobook_files import (
    AUDIO_SUFFIXES,
    BRACED_RE,
    BRACKETED_RE,
    PART_FOLDER_RE,
    YEAR_PAREN_RE,
)
from ._audiobook_names import (
    ASIN_RE,
    ISBN_TAG_RE,
    ReleaseName,
    Stated,
    extract_identifiers,
    read_release_name,
)
from .reader import ReleaseReading

GENERIC_TRACK_STEM_RE = re.compile(
    r"^(?:(?:track|chapter|ch|part|pt|disc|disk|cd)[ ._-]*)?\d+(?:[ ._-]*of[ ._-]*\d+)?$",
    re.IGNORECASE,
)
_LEADING_POS_RE = re.compile(r"^\s*\d+(?:\.\d+)?\s*[-–.]\s+")


def clean_segment_title(segment: str) -> tuple[str, int | None, tuple[str, ...]]:
    """Strip narrator braces, bracket tags, years, and leading numbering from one segment."""

    extras: list[str] = []
    for bracket in BRACKETED_RE.findall(segment):
        item = bracket.strip()
        if item and not ASIN_RE.fullmatch(item) and not ISBN_TAG_RE.fullmatch(item):
            extras.append(item)
    year_match = YEAR_PAREN_RE.search(segment)
    year = int(year_match.group(1)) if year_match is not None else None
    cleaned = BRACED_RE.sub(" ", segment)
    cleaned = BRACKETED_RE.sub(" ", cleaned)
    cleaned = YEAR_PAREN_RE.sub(" ", cleaned)
    cleaned = _LEADING_POS_RE.sub("", cleaned)
    cleaned = " ".join(cleaned.replace("_", " ").split()).strip(" -–.")
    return cleaned, year, tuple(extras)


def _segment_candidates(segment: str) -> tuple[tuple[str, ...], int | None]:
    if PART_FOLDER_RE.fullmatch(segment.strip()):
        return (), None
    cleaned, year, extras = clean_segment_title(segment)
    found: list[str] = []
    if (
        cleaned
        and not GENERIC_TRACK_STEM_RE.fullmatch(cleaned)
        and any(c.isalpha() for c in cleaned)
    ):
        found.append(cleaned)
        if " - " in cleaned:
            for piece in cleaned.split(" - "):
                trimmed = piece.strip()
                if (
                    trimmed
                    and not GENERIC_TRACK_STEM_RE.fullmatch(trimmed)
                    and any(c.isalpha() for c in trimmed)
                ):
                    found.append(trimmed)
    found.extend(extras)
    return tuple(dict.fromkeys(found)), year


def path_candidates(pure: PurePosixPath) -> tuple[tuple[str, ...], int | None]:
    candidates: list[str] = []
    year: int | None = None
    for segment in (pure.stem, *reversed(pure.parts[:-1])):
        found, seg_year = _segment_candidates(segment)
        if year is None and seg_year is not None:
            year = seg_year
        for item in found:
            key = normalize_title(item)
            if key:
                candidates.append(key)
    return tuple(dict.fromkeys(candidates)), year


@dataclass(frozen=True, slots=True)
class AudiobookReading:
    """Opaque audiobook payload carried on ``ReleaseReading.detail``.

    A release name's reading carries ``name`` and no path candidates.
    """

    path: str
    candidates: tuple[str, ...]
    year: int | None = None
    asin: str | None = None
    isbn: str | None = None
    name: ReleaseName | None = None


def release_name(reading: ReleaseReading) -> ReleaseName | None:
    detail = reading.detail
    return detail.name if isinstance(detail, AudiobookReading) else None


class AudiobookReleaseReader:
    """``ReleaseReader`` for audiobooks: audio paths and release names, never video ones."""

    @property
    def domain(self) -> str:
        return AUDIOBOOK_DOMAIN

    def parse_title(self, title: str) -> ReleaseReading | None:
        name = read_release_name(title)
        if name is None:
            return None
        detail = AudiobookReading(
            title, (), year=name.year, asin=name.asin, isbn=name.isbn, name=name
        )
        return ReleaseReading(
            release_title=title,
            quality_definition_id=name.quality,
            revision=name.revision,
            languages=name.languages,
            release_group=name.group,
            edition=None,
            detail=detail,
        )

    def parse_candidates(self, release_value: str) -> tuple[ReleaseReading, ...]:
        reading = self.parse_title(release_value)
        return () if reading is None else (reading,)

    def with_offer(
        self, readings: tuple[ReleaseReading, ...], offered: Release
    ) -> tuple[ReleaseReading, ...]:
        # Capitals, as a two-letter code counts in no other spelling.
        found = (
            language for text in offered.languages for language in parse_languages(text.upper())
        )
        languages = dict.fromkeys(
            language for language in found if language not in (Language.UNKNOWN, Language.ORIGINAL)
        )
        stated = Stated(
            offered.author,
            offered.book_title,
            tuple(languages),
            offered.lead_narrator,
            offered.runtime_minutes,
            offered.abridged,
            offered.asin,
        )
        return tuple(
            replace(reading, detail=replace(detail, name=replace(detail.name, stated=stated)))
            if isinstance(detail := reading.detail, AudiobookReading) and detail.name is not None
            else reading
            for reading in readings
        )

    def parse_path_candidates(self, path: str) -> tuple[ReleaseReading, ...]:
        normalized = path.replace("\\", "/")
        pure = PurePosixPath(normalized)
        if pure.suffix.lower() not in AUDIO_SUFFIXES:
            return ()
        return (self._path_reading(normalized),)

    def parse_folder_candidates(self, folder: str) -> tuple[ReleaseReading, ...]:
        """A folder names a book as a path does: its title needs no author beside it."""

        return (self._path_reading(folder.replace("\\", "/")),)

    @staticmethod
    def _path_reading(normalized: str) -> ReleaseReading:
        asin, isbn = extract_identifiers(normalized)
        unique, year = path_candidates(PurePosixPath(normalized))
        detail = AudiobookReading(normalized, unique, year=year, asin=asin, isbn=isbn)
        return ReleaseReading(
            release_title=normalized,
            quality_definition_id=None,
            revision=Revision(),
            languages=(),
            release_group=None,
            edition=None,
            detail=detail,
        )

    def fallback_candidates(self, release_value: str) -> tuple[ReleaseReading, ...]:
        del release_value
        return ()

    def parse_with_context(self, release_value: str, context: object) -> tuple[ReleaseReading, ...]:
        del context
        return self.parse_candidates(release_value)

    def parse_path_with_context(self, path: str, context: object) -> tuple[ReleaseReading, ...]:
        del context
        return self.parse_path_candidates(path)

    def release_group(self, title: str) -> str | None:
        name = read_release_name(title)
        return None if name is None else name.group


#: Shared default audiobook reader.
DEFAULT_AUDIOBOOK_READER = AudiobookReleaseReader()
