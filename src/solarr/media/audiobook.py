"""Pure in-memory audiobook work, edition, naming, and classifier module."""

from __future__ import annotations

import os
import re
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date
from pathlib import Path, PurePosixPath

from solarr.managed_paths import STAGED_SUFFIX_BYTES
from solarr.media.acquisition_content import TransferNotVisible
from solarr.media.info import VIDEO_SUFFIXES, MediaFacts
from solarr.quality.definitions import AUDIOBOOK_DOMAIN, grade_audio_facts
from solarr_parser import Language, Revision, normalize_title, parse_languages
from solarr_plugin_api import (
    SEARCH_KIND_AUDIOBOOK,
    IndexerQuery,
    MetadataIdentifier,
    MetadataResult,
    Release,
)

from ._audiobook_files import (
    BRACED_RE,
    BRACKETED_RE,
    CHAPTER_NUMBER_RE,
    DISC_FOLDER_RE,
    PART_FOLDER_RE,
    VOLUME_FOLDER_RE,
    YEAR_PAREN_RE,
    chapter_name,
    collapse_book_folder,
    disc_numbers,
    folder_disc,
    natural_key,
    normalize_asin,
    numbered_stem,
    path_order,
    tag_asin,
    tag_int,
    words,
)
from ._audiobook_matching import Book, BookIndex
from ._audiobook_names import (
    ASIN_RE,
    ISBN_TAG_RE,
    ReleaseName,
    Stated,
    extract_identifiers,
    normalize_isbn,
    read_release_name,
)
from ._audiobook_verification import settle, verify
from ._naming import (
    CLEANING_FIELDS,
    Cleaning,
    FileFacts,
    NamingExample,
    NamingField,
    TokenRule,
    Value,
    check_fields,
    cleaning_of,
    number_value,
    render_segment,
    resolve_values,
    safe_segment,
    text_value,
)
from .availability import Availability
from .claims import (
    LibraryTarget,
    MediaClaim,
    MediaItem,
    MonitoringChange,
    TargetEvaluation,
    TargetProvenance,
    UnitVerdict,
    WantedExclusions,
)
from .cleanup import CleanupDescriptor, CleanupItem
from .content import (
    ImportLayout,
    ImportUnit,
    TitleReading,
    UnitCompleteness,
    UnitPart,
    _relative_posix,
)
from .presentation import (
    ItemGroup,
    ItemPresentation,
    TargetFacts,
    TargetPresentation,
    credits_for_role,
    sort_key,
)
from .reader import ReleaseReader, ReleaseReading
from .requesting import RequestablePartItem

#: What a reader calls one of these targets. A presentation word, not identity.
PRESENTATION_KIND = "audiobook"
#: What a media server calls one, as cleanup matches it.
EXTERNAL_KIND = "audiobook"

#: Audio containers accepted for audiobook transfers and manual imports.
AUDIO_SUFFIXES = frozenset(
    {".m4b", ".m4a", ".mp3", ".flac", ".ogg", ".opus", ".aac", ".wma", ".wav", ".aiff", ".aif"}
)

AUTHOR_FOLDER = "author_folder"
SERIES_FOLDER = "series_folder"
BOOK_FOLDER = "book_folder"
SERIES_BOOK_FOLDER = "series_book_folder"
SINGLE_FILE = "single_file"
PART_FILE = "part_file"

#: Where a title's subtitle or series note starts.
_MAIN_TITLE_RE = re.compile(r"[:(\[]")
_NUMERIC_POSITION_RE = re.compile(r"^(\d+)(\.\d+)?$")
#: Folders that hold a film's or a series' music.
_SOUND_FOLDERS = frozenset({"theme-music", "soundtrack", "soundtracks", "ost"})
#: What may stand between a chapter's number and its title.
_CHAPTER_SEPARATOR_RE = re.compile(r"\s*(?:[-–._)\]:]|$)")
_GENERIC_TRACK_STEM_RE = re.compile(
    r"^(?:(?:track|chapter|ch|part|pt|disc|disk|cd)[ ._-]*)?\d+(?:[ ._-]*of[ ._-]*\d+)?$",
    re.IGNORECASE,
)
_LEADING_POS_RE = re.compile(r"^\s*\d+(?:\.\d+)?\s*[-–.]\s+")


def parse_audible_identifier(value: str) -> tuple[str | None, str | None]:
    """Split an Audible ``<region>:<asin>`` (or bare ``<asin>``) identifier."""

    if ":" in value:
        region, asin = value.split(":", 1)
        norm_region = region.strip().casefold() or None
        return norm_region, normalize_asin(asin)
    return None, normalize_asin(value)


def audible_identity(metadata: MetadataResult) -> tuple[str | None, str | None]:
    """Return the ``(region, asin)`` pair from Audible or fallback ASIN identifiers."""

    for identifier in metadata.identifiers:
        if identifier.namespace.casefold() == "audible":
            region, asin = parse_audible_identifier(identifier.value)
            if asin is not None:
                return region, asin
    for identifier in metadata.identifiers:
        if identifier.namespace.casefold() == "asin":
            region, asin = parse_audible_identifier(identifier.value)
            if asin is not None:
                return region, asin
    return None, None


def _audible_identities(metadata: MetadataResult) -> tuple[tuple[str | None, str], ...]:
    """Every ``(region, asin)`` the metadata states."""

    found: list[tuple[str | None, str]] = []
    for identifier in metadata.identifiers:
        if identifier.namespace.casefold() in ("audible", "asin"):
            region, asin = parse_audible_identifier(identifier.value)
            if asin is not None:
                found.append((region, asin))
    return tuple(found)


def _same_recording(identity: tuple[str | None, str], region: str | None, asin: str | None) -> bool:
    """Whether an edition's ids are the stated ones; an unstated region matches any."""

    stated_region, stated_asin = identity
    if asin is None or normalize_asin(asin) != stated_asin:
        return False
    return stated_region is None or not region or region.strip().casefold() == stated_region


def _before_number(path: Path) -> str:
    """What a name says before its first number; all of it when it has none."""

    stem = numbered_stem(path)
    found = CHAPTER_NUMBER_RE.search(stem)
    return words(stem if found is None else stem[: found.start()])


def _titled_chapters(paths: Sequence[Path]) -> bool:
    """Whether the names are numbered chapters, whatever each is called.

    All must say the same before their number, which differs, and set the
    number off from the title: by punctuation, or by a space where the numbers
    are zero-padded. ``Catch 22`` and ``12 Angry Men`` are titles.
    """

    before: set[str] = set()
    numbering: set[tuple[int, ...]] = set()
    bare = padded = False
    for path in paths:
        stem = numbered_stem(path)
        found = CHAPTER_NUMBER_RE.search(stem)
        if found is None:
            return False
        after = stem[found.end() :]
        if not _CHAPTER_SEPARATOR_RE.match(after):
            if not after[:1].isspace():
                return False
            bare = True
        padded = padded or found.group().startswith("0")
        before.add(_before_number(path))
        numbering.add(chapter_name(path)[1])
    return len(before) == 1 and len(numbering) == len(paths) and (padded or not bare)


def _manual_units(root: Path, files: Sequence[Path]) -> list[ImportUnit]:
    """The books below ``root``.

    A folder with disc folders is one book. Elsewhere only the names say which
    files of a folder belong together, and two books never become one unit a
    scan proposes. A volume folder is one of several, so none of it is proposed.
    """

    units: list[ImportUnit] = []
    m4b: dict[tuple[Path, str], list[ImportUnit]] = {}
    for parts in _group_audio_paths(root, files, split_m4b=True, divides=DISC_FOLDER_RE):
        first = parts[0].source
        folder = root / collapse_book_folder(_relative_posix(root, first), DISC_FOLDER_RE)
        if first.suffix.lower() == ".m4b":
            unit = ImportUnit(parts, representative=first, folder=folder)
            name, numbers = chapter_name(first)
            if numbers or first.parent != folder:
                m4b.setdefault((folder, name), []).append(unit)
            else:
                units.append(unit)
        elif any(part.source.parent != folder for part in parts):
            unit = ImportUnit(parts, representative=first, folder=folder)
            loose = [part.source for part in parts if part.source.parent == folder]
            if loose and not _chapters_of_one_book(folder, loose):
                unit = _unsure(unit, "files lie both here and in disc folders; name the book's")
            units.append(unit)
        else:
            units.extend(_folder_units(folder, [part.source for part in parts]))
    for alike in m4b.values():
        if len(alike) > 1:
            alike = [_unsure(unit, "this may be one part of the book") for unit in alike]
        units.extend(alike)
    units = [
        _unsure(unit, "this may be one volume of several")
        if unit.folder is not None
        and unit.folder != root
        and VOLUME_FOLDER_RE.fullmatch(unit.folder.name)
        else unit
        for unit in units
    ]
    return sorted(units, key=lambda unit: path_order(unit.parts[0].source))


def _unsure(unit: ImportUnit, reason: str) -> ImportUnit:
    return replace(unit, completeness=UnitCompleteness.AMBIGUOUS, reason=reason)


def _chapters_of_one_book(folder: Path, files: Sequence[Path]) -> bool:
    """Whether files beside disc folders are chapters too; a lone one without a
    number may be the whole book, or another."""

    units = _folder_units(folder, files)
    return (
        len(units) == 1
        and units[0].completeness is UnitCompleteness.COMPLETE
        and (len(files) > 1 or bool(chapter_name(files[0])[1]))
    )


def _folder_units(folder: Path, files: Sequence[Path]) -> list[ImportUnit]:
    """The books among one folder's own files.

    Files whose names differ in their numbering alone, or that are all numbered
    chapters, are one book. Chapters lying beside other files are one unit a
    person must confirm, and any other file stays apart.
    """

    def unit(members: Sequence[Path], reason: str = "") -> ImportUnit:
        parts = tuple(
            UnitPart(path, "primary", position=index)
            for index, path in enumerate(sorted(members, key=path_order), start=1)
        )
        made = ImportUnit(parts, representative=parts[0].source, folder=folder)
        return _unsure(made, reason) if reason else made

    if len(files) == 1 or _titled_chapters(files):
        return [unit(files)]
    books: dict[str, list[Path]] = {}
    for path in files:
        books.setdefault(chapter_name(path)[0], []).append(path)
    units: list[ImportUnit] = []
    rest: list[Path] = []
    for members in books.values():
        if len(members) > 1 and all(chapter_name(path)[1] for path in members):
            units.append(unit(members))
        else:
            rest.extend(members)
    chapters: dict[str, list[Path]] = {}
    for path in rest:
        chapters.setdefault(_before_number(path), []).append(path)
    for members in chapters.values():
        if len(members) > 1 and _titled_chapters(members):
            units.append(unit(members, "other names lie beside these; name the book's files"))
        else:
            units.extend(
                unit((path,), "other books may lie here; check that this is a whole one")
                for path in members
            )
    return units


def _clean_segment_title(segment: str) -> tuple[str, int | None, tuple[str, ...]]:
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
    cleaned, year, extras = _clean_segment_title(segment)
    found: list[str] = []
    if (
        cleaned
        and not _GENERIC_TRACK_STEM_RE.fullmatch(cleaned)
        and any(c.isalpha() for c in cleaned)
    ):
        found.append(cleaned)
        if " - " in cleaned:
            for piece in cleaned.split(" - "):
                trimmed = piece.strip()
                if (
                    trimmed
                    and not _GENERIC_TRACK_STEM_RE.fullmatch(trimmed)
                    and any(c.isalpha() for c in trimmed)
                ):
                    found.append(trimmed)
    found.extend(extras)
    return tuple(dict.fromkeys(found)), year


def _path_candidates(pure: PurePosixPath) -> tuple[tuple[str, ...], int | None]:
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
        stated = Stated(offered.author, offered.book_title, tuple(languages))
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
        unique, year = _path_candidates(PurePosixPath(normalized))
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


@dataclass(frozen=True, slots=True)
class AudiobookEdition:
    item: MediaItem
    aliases: tuple[str, ...] = ()
    is_default: bool = False
    language: str = ""
    abridged: bool | None = None
    runtime_minutes: int | None = None
    release_date: date | None = None
    audible_asin: str | None = None
    audible_region: str | None = None
    narrators: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class AudiobookRecord:
    """In-memory audiobook record."""

    target: LibraryTarget
    title: str
    aliases: tuple[str, ...]
    year: int | None
    editions: tuple[AudiobookEdition, ...]
    author: str = ""
    narrator: str = ""
    series: str = ""
    series_position: str = ""
    asin: str | None = None
    isbn: str | None = None
    abridged: bool | None = None
    release_date: date | None = None
    #: One entry per author: a name may hold a comma, so ``author`` is not split.
    authors: tuple[str, ...] = ()
    #: Stored on ``target_metadata`` alone, and read with the record.
    publisher: str = ""

    def __post_init__(self) -> None:
        if not self.authors and self.author.strip():
            object.__setattr__(self, "authors", (self.author,))
        if not self.title.strip():
            raise ValueError("audiobook title must be non-blank")
        if not self.editions:
            raise ValueError("audiobook target must expand to at least one item")
        item_keys: set[str] = set()
        default_count = 0
        for edition in self.editions:
            if edition.item.target != self.target:
                raise ValueError("audiobook edition item belongs to another target")
            if edition.item.key in item_keys:
                raise ValueError("duplicate audiobook item key")
            item_keys.add(edition.item.key)
            if edition.is_default:
                default_count += 1
        if default_count != 1:
            raise ValueError("audiobook target must have exactly one default edition")


@dataclass(frozen=True, slots=True)
class _AudiobookState:
    record: AudiobookRecord
    default: MediaItem
    editions: dict[str, MediaItem]
    title_bindings: frozenset[str]
    asin: str | None
    isbn: str | None


def _series_position_value(position: str) -> Value:
    text = position.strip()

    def render(custom: str | None) -> str:
        if not text:
            return ""
        match = _NUMERIC_POSITION_RE.fullmatch(text)
        if match is None:
            return text
        width = len(custom) if custom else 1
        whole = f"{int(match.group(1)):0{width}d}"
        fraction = match.group(2) or ""
        return f"{whole}{fraction}"

    return render


#: A file or folder name is one path segment, kept within 255 bytes.
_MAX_SEGMENT_BYTES = 255
#: Room in a folder name for the `` [asin] [region-asin]`` that tells two recordings apart.
_FOLDER_BYTES = _MAX_SEGMENT_BYTES - 40
#: Room in a file name for its extension and for the name an import stages it under.
_FILE_BYTES = _MAX_SEGMENT_BYTES - max(map(len, AUDIO_SUFFIXES)) - STAGED_SUFFIX_BYTES
#: A full cast is named in a folder only as far as this.
_NAMES_BYTES = 100
#: The tokens whose text gives way when a name is too long.
_SHRINKABLE = ("Book Title", "Series", "Narrator", "Author")


def _byte_length(text: str) -> int:
    return len(text.encode())


def _byte_cut(text: str, limit: int) -> str:
    """``text`` within ``limit`` bytes, cut at a character boundary."""

    return text.encode()[: max(0, limit)].decode(errors="ignore")


def _whole_names(names: Sequence[str]) -> str:
    """As many whole names as fit, or the first one cut to fit."""

    joined = names[0] if names else ""
    for name in names[1:]:
        longer = f"{joined}, {name}"
        if _byte_length(longer) > _NAMES_BYTES:
            break
        joined = longer
    if _byte_length(joined) <= _NAMES_BYTES:
        return joined
    return _byte_cut(joined, _NAMES_BYTES).rstrip(" ,.")


def _render_fitted(
    template: str, values: Mapping[str, Value], cleaning: Cleaning, limit: int
) -> str:
    """One path segment within ``limit`` bytes, its longest texts shortened first.

    The values give way rather than the finished name, so what a template puts
    after them, such as a part number, is kept.
    """

    fitted = dict(values)
    name = render_segment(template, fitted, cleaning)
    while (excess := _byte_length(name) - limit) > 0:
        texts = {token: fitted[token](None) for token in _SHRINKABLE}
        longest = max(texts, key=lambda token: _byte_length(texts[token]))
        text = texts[longest]
        if len(text) <= 1:
            # The template's own text is too long.
            return safe_segment(_byte_cut(name, limit))
        shorter = _byte_cut(text, _byte_length(text) - excess).rstrip(" ,.")
        fitted[longest] = text_value(shorter or text[0])
        name = render_segment(template, fitted, cleaning)
    return name


def _audiobook_values(
    *,
    title: str,
    year: int | None,
    authors: Sequence[str],
    narrators: Sequence[str],
    series: str,
    series_position: str,
    identifiers: Mapping[str, str],
) -> dict[str, Value]:
    return {
        "Author": text_value(_whole_names(authors)),
        "Series": text_value(series),
        "Series Position": _series_position_value(series_position),
        "Book Title": text_value(title),
        "Narrator": text_value(_whole_names(narrators)),
        "Year": text_value(None if year is None else str(year)),
        "Asin": text_value(identifiers.get("asin")),
        "Isbn": text_value(identifiers.get("isbn")),
    }


def _leaves_part_room(values: Mapping[str, str]) -> bool:
    """Whether a part's file name fits with every title cut to one letter.

    Past that the name is cut from its end, and a part may lose its number.
    """

    shortest = _audiobook_values(
        title="x",
        year=2000,
        authors=("x",),
        narrators=("x",),
        series="x",
        series_position="99",
        identifiers={"asin": "B000000000", "isbn": "9780000000000"},
    )
    shortest["Part"] = number_value(9999)
    name = render_segment(values[PART_FILE], shortest, cleaning_of(values))
    return _byte_length(name) <= _FILE_BYTES


def _default_edition(record: AudiobookRecord) -> AudiobookEdition:
    return next(edition for edition in record.editions if edition.is_default)


def _record_narrators(record: AudiobookRecord) -> tuple[str, ...]:
    """The default recording's narrators, one entry each."""

    default = _default_edition(record)
    if default.narrators:
        return default.narrators
    return (record.narrator,) if record.narrator.strip() else ()


def _narrated_title(record: AudiobookRecord) -> str:
    """The title with who reads it: what tells two recordings of a book apart."""

    narrators = _record_narrators(record)
    if not narrators:
        return record.title
    others = " and others" if len(narrators) > 1 else ""
    return f"{record.title} ({narrators[0]}{others})"


def _record_identifiers(record: AudiobookRecord) -> dict[str, str]:
    identifiers: dict[str, str] = {}
    if record.asin:
        identifiers["asin"] = record.asin
    if record.isbn:
        identifiers["isbn"] = record.isbn
    return identifiers


def _release_date(record: AudiobookRecord, edition: AudiobookEdition) -> date | None:
    return edition.release_date or (record.release_date if edition.is_default else None)


def _abridged(record: AudiobookRecord, edition: AudiobookEdition) -> bool | None:
    if edition.abridged is None and edition.is_default:
        return record.abridged
    return edition.abridged


def _matched_book(state: _AudiobookState) -> Book:
    record = state.record
    default = _default_edition(record)
    asins = (record.asin, *(edition.audible_asin for edition in record.editions))
    released = (record.release_date, _release_date(record, default))
    years = {found.year for found in released if found is not None}
    return Book(
        key=record.target.key,
        titles=(record.title, *record.aliases),
        authors=record.authors,
        narrators=_record_narrators(record),
        series=record.series,
        series_position=record.series_position,
        asins=frozenset(asin for value in asins if (asin := normalize_asin(value))),
        language=default.language,
        abridged=_abridged(record, default),
        years=frozenset(years if record.year is None else {*years, record.year}),
        publisher=record.publisher,
        runtime_minutes=default.runtime_minutes,
    )


def _release_name(reading: ReleaseReading) -> ReleaseName | None:
    detail = reading.detail
    return detail.name if isinstance(detail, AudiobookReading) else None


def _group_audio_paths(
    root: Path,
    paths: Sequence[Path],
    *,
    split_m4b: bool,
    divides: re.Pattern[str] = PART_FOLDER_RE,
) -> list[tuple[UnitPart, ...]]:
    groups: dict[tuple[PurePosixPath, str | None], list[Path]] = {}
    for path in paths:
        rel = _relative_posix(root, path)
        book_dir = collapse_book_folder(rel, divides)
        key = (
            book_dir,
            rel.as_posix().casefold() if split_m4b and path.suffix.lower() == ".m4b" else None,
        )
        groups.setdefault(key, []).append(path)
    ordered_groups = sorted(
        groups.items(),
        key=lambda item: (
            natural_key(item[0][0].as_posix()),
            "" if item[0][1] is None else item[0][1],
        ),
    )
    result: list[tuple[UnitPart, ...]] = []
    for _key, members in ordered_groups:
        sorted_members = sorted(
            members,
            key=lambda path: tuple(natural_key(part) for part in _relative_posix(root, path).parts),
        )
        result.append(
            tuple(
                UnitPart(member, "primary", position=index)
                for index, member in enumerate(sorted_members, start=1)
            )
        )
    return result


class AudiobookModule:
    """Resolve audiobook paths, ABS layouts, grouping, and presentations."""

    content_suffixes: frozenset[str] = AUDIO_SUFFIXES
    content_noun = "audio"
    #: Audio beside a video is its theme, soundtrack or extra.
    yields_to: frozenset[str] = VIDEO_SUFFIXES

    def ignored_beside(self, path: Path) -> tuple[Path, ...]:
        """A ``theme.*`` file's own folder, and the folder holding each theme or
        soundtrack folder above it. A book may be called either."""

        own = (path.parent,) if path.stem.casefold() == "theme" else ()
        return own + tuple(
            folder.parent for folder in path.parents if folder.name.casefold() in _SOUND_FOLDERS
        )

    def __init__(
        self,
        owner: str,
        records: tuple[AudiobookRecord, ...],
        naming: Mapping[str, str] | None = None,
        *,
        reader: ReleaseReader = DEFAULT_AUDIOBOOK_READER,
    ) -> None:
        if not owner.strip():
            raise ValueError("module owner must be non-blank")
        self._owner = owner
        self._reader = reader
        self._naming = resolve_values(NAMING.fields, naming)
        self._states: dict[str, _AudiobookState] = {}
        for record in records:
            self._states[record.target.key] = self._build_state(record)
        # Built when a release name is first matched.
        self._index: BookIndex | None = None

    def _books(self) -> BookIndex:
        if self._index is None:
            self._index = BookIndex(map(_matched_book, self._states.values()))
        return self._index

    @property
    def owner(self) -> str:
        return self._owner

    @property
    def reader(self) -> ReleaseReader:
        return self._reader

    @property
    def feed_categories(self) -> tuple[int, ...]:
        """Newznab Audio/Audiobook category."""

        return (3030,)

    @property
    def feed_kinds(self) -> tuple[str, ...]:
        return (SEARCH_KIND_AUDIOBOOK,)

    def targets(self) -> tuple[LibraryTarget, ...]:
        return tuple(state.record.target for state in self._states.values())

    def parser_context(self, target: LibraryTarget) -> object:
        return self._state(target).record.title

    def possible_targets(
        self, release_value: str, neutral: tuple[ReleaseReading, ...]
    ) -> tuple[LibraryTarget, ...]:
        normalized = release_value.replace("\\", "/")
        if PurePosixPath(normalized).suffix.lower() in VIDEO_SUFFIXES:
            return ()
        asin: str | None = None
        isbn: str | None = None
        candidate_keys: set[str] = set()
        for reading in neutral:
            if (name := _release_name(reading)) is not None:
                return tuple(
                    self._states[key].record.target for key in self._books().discover(name)
                )
        if neutral:
            for reading in neutral:
                detail = reading.detail
                if not isinstance(detail, AudiobookReading):
                    continue
                if asin is None and detail.asin is not None:
                    asin = detail.asin
                if isbn is None and detail.isbn is not None:
                    isbn = detail.isbn
                candidate_keys.update(detail.candidates)
        elif PurePosixPath(normalized).suffix.lower() in AUDIO_SUFFIXES:
            asin, isbn = extract_identifiers(normalized)
            found, _year = _path_candidates(PurePosixPath(normalized))
            candidate_keys.update(found)
        matched: list[LibraryTarget] = []
        for state in self._states.values():
            if (
                (asin is not None and state.asin == asin)
                or (isbn is not None and state.isbn == isbn)
                or bool(candidate_keys & state.title_bindings)
            ):
                matched.append(state.record.target)
        return tuple(matched)

    def expand(self, target: LibraryTarget) -> tuple[MediaItem, ...]:
        return tuple(edition.item for edition in self._state(target).record.editions)

    def claims(
        self,
        evaluation: TargetEvaluation,
        interpretations: tuple[ReleaseReading, ...],
    ) -> frozenset[MediaClaim]:
        state = self._state(evaluation.target)
        record = state.record
        claims: set[MediaClaim] = set()
        for reading in interpretations:
            detail = reading.detail
            if not isinstance(detail, AudiobookReading):
                continue
            if detail.name is not None:
                if self._books().names(record.target.key, detail.name):
                    claims.add(MediaClaim(record.target, reading, (state.default,)))
                continue
            asin_match = (
                detail.asin is not None and state.asin is not None and detail.asin == state.asin
            )
            isbn_match = (
                detail.isbn is not None and state.isbn is not None and detail.isbn == state.isbn
            )
            id_match = asin_match or isbn_match
            if detail.asin is not None and state.asin is not None and not asin_match:
                continue
            if detail.isbn is not None and state.isbn is not None and not isbn_match:
                continue
            if (
                not id_match
                and detail.year is not None
                and record.year is not None
                and detail.year != record.year
            ):
                continue
            candidate_set = frozenset(detail.candidates)
            title_match = bool(candidate_set & state.title_bindings)
            scoped_bare = evaluation.provenance is TargetProvenance.SCOPED and not detail.candidates
            if not id_match and not title_match and not scoped_bare:
                continue
            item = state.default
            for key in detail.candidates:
                matched_edition = state.editions.get(key)
                if matched_edition is not None:
                    item = matched_edition
                    break
            claims.add(MediaClaim(record.target, reading, (item,)))
        return frozenset(claims)

    def select(
        self, target: LibraryTarget, claims: frozenset[MediaClaim]
    ) -> tuple[MediaClaim, ...]:
        state = self._state(target)
        named = frozenset(state.editions.values())

        def rank(claim: MediaClaim) -> tuple[int, tuple[str, ...]]:
            return (
                0 if any(item in named for item in claim.items) else 1,
                tuple(sorted(item.key for item in claim.items)),
            )

        return tuple(sorted((claim for claim in claims if claim.target == target), key=rank))

    def claim_mismatch(self, claim: MediaClaim, requested: frozenset[MediaItem]) -> str | None:
        del requested
        name = _release_name(claim.reading)
        return None if name is None else self._books().mismatch(claim.target.key, name)

    def claim_refusal(
        self, claim: MediaClaim, requested: frozenset[MediaItem], today: date
    ) -> str | None:
        del requested, today
        name = _release_name(claim.reading)
        return None if name is None else self._books().refusal(claim.target.key, name)

    def claim_preference(self, claim: MediaClaim) -> tuple[int, ...]:
        name = _release_name(claim.reading)
        return () if name is None else self._books().preference(claim.target.key, name)

    def claim_pack(self, claim: MediaClaim) -> str | None:
        del claim
        return None

    def wanted_exclusions(self, target: LibraryTarget, today: date) -> WantedExclusions:
        record = self._state(target).record
        return WantedExclusions(
            unreleased=frozenset(
                edition.item.key
                for edition in record.editions
                if (released := _release_date(record, edition)) is not None and released > today
            )
        )

    def availability(
        self, target: LibraryTarget, metadata: MetadataResult | None, today: date
    ) -> Availability:
        """A book dated after ``today`` waits; there is no other stage to choose."""

        record = self._state(target).record
        released = _release_date(record, _default_edition(record)) or (
            None if metadata is None else metadata.release_date
        )
        return Availability(
            "released",
            released is None or released <= today,
            ("released",),
            released is not None,
            released,
        )

    def search_query(self, items: tuple[MediaItem, ...]) -> str:
        record = self._items_state(items).record
        title = _MAIN_TITLE_RE.split(record.title, maxsplit=1)[0].strip() or record.title
        return f"{record.authors[0]} {title}" if record.authors else title

    def search_queries(self, items: tuple[MediaItem, ...]) -> tuple[IndexerQuery, ...]:
        record = self._items_state(items).record
        return (
            IndexerQuery(
                self.search_query(items),
                self.feed_categories,
                title=record.title,
                author=record.authors[0] if record.authors else "",
                kind=SEARCH_KIND_AUDIOBOOK,
            ),
        )

    def import_layout(
        self, items: tuple[MediaItem, ...], file: FileFacts | None = None
    ) -> PurePosixPath:
        del file
        if len(items) != 1:
            raise ValueError("an audiobook import covers exactly one item")
        record = self._items_state(items).record
        folder, values, cleaning = self._layout_context(record)
        return PurePosixPath(folder) / _render_fitted(
            self._naming[SINGLE_FILE], values, cleaning, _FILE_BYTES
        )

    def unit_layout(
        self, items: tuple[MediaItem, ...], unit: ImportUnit, file: FileFacts | None = None
    ) -> ImportLayout:
        del file
        if len(items) != 1:
            raise ValueError("an audiobook import covers exactly one item")
        record = self._items_state(items).record
        folder, values, cleaning = self._layout_context(record)
        target_folder = PurePosixPath(folder)
        if not unit.parts:
            return ImportLayout(target_folder, ())
        if len(unit.parts) == 1:
            name = _render_fitted(self._naming[SINGLE_FILE], values, cleaning, _FILE_BYTES)
            return ImportLayout(target_folder, (PurePosixPath(name),))
        relative_files: list[PurePosixPath] = []
        for index, part in enumerate(unit.parts, start=1):
            number = part.position if part.position > 0 else index
            part_values = {**values, "Part": number_value(number)}
            relative_files.append(
                PurePosixPath(
                    _render_fitted(self._naming[PART_FILE], part_values, cleaning, _FILE_BYTES)
                )
            )
        return ImportLayout(target_folder, tuple(relative_files))

    def runtime_minutes(
        self, items: tuple[MediaItem, ...], metadata: MetadataResult | None
    ) -> int | None:
        self._items_state(items)
        if metadata is None or not metadata.runtime_minutes:
            return None
        return metadata.runtime_minutes

    def cleanup_descriptors(self) -> tuple[CleanupDescriptor, ...]:
        """One item per book: its default recording, identified by that ASIN.

        A file of any other recording is no item here, so what a server says of
        the default one never answers for it.
        """

        descriptors: list[CleanupDescriptor] = []
        for state in self._states.values():
            default = _default_edition(state.record)
            asin = normalize_asin(default.audible_asin)
            descriptors.append(
                CleanupDescriptor(
                    state.record.target,
                    _narrated_title(state.record),
                    "audiobooks",
                    EXTERNAL_KIND,
                    () if asin is None else (MetadataIdentifier("asin", asin),),
                    (CleanupItem(default.item.key, ()),),
                    history_noun="listening",
                )
            )
        return tuple(descriptors)

    def presentations(self) -> tuple[TargetPresentation, ...]:
        return tuple(self._presentation(state.record) for state in self._states.values())

    def presentation(self, target: LibraryTarget) -> TargetPresentation:
        return self._presentation(self._state(target).record)

    @staticmethod
    def _presentation(record: AudiobookRecord) -> TargetPresentation:
        return TargetPresentation(
            record.target,
            PRESENTATION_KIND,
            record.title,
            sort_key(record.title),
            record.year,
            tuple(
                ItemPresentation(
                    edition.item,
                    record.title
                    if edition.is_default
                    else (edition.aliases[0] if edition.aliases else edition.item.key),
                    (index,),
                )
                for index, edition in enumerate(record.editions)
            ),
        )

    def request_parts(self, metadata: MetadataResult) -> tuple[ItemGroup, ...] | None:
        return None

    def request_part_items(
        self, metadata: MetadataResult, part_key: str
    ) -> tuple[RequestablePartItem, ...]:
        return ()

    def request_variant(self, metadata: MetadataResult) -> str | None:
        return None

    def requested_items(self, target: LibraryTarget, part: str | None) -> tuple[str, ...]:
        state = self._state(target)
        return () if part is not None else (state.default.key,)

    def request_refusal(
        self, target: LibraryTarget, metadata: MetadataResult, parts: Collection[str]
    ) -> str | None:
        """Refused where the ids are another recording's, which would be fetched instead."""

        record = self._state(target).record
        wanted = _audible_identities(metadata)
        others: list[str] = []
        for edition in record.editions:
            asin = edition.audible_asin or (record.asin if edition.is_default else None)
            if not any(_same_recording(one, edition.audible_region, asin) for one in wanted):
                continue
            if edition.is_default:
                return None
            others.append(edition.item.key)
        if others:
            return f"the ids are those of edition {', '.join(others)}, not of the default one"
        return None

    def lost_file_monitoring(
        self, target: LibraryTarget, item_keys: frozenset[str]
    ) -> MonitoringChange:
        editions = self._state(target).record.editions
        default = {edition.item.key for edition in editions if edition.is_default}
        return MonitoringChange(
            False if item_keys & default else None,
            {key: False for key in sorted(item_keys - default)},
        )

    def library_facts(
        self,
        target: LibraryTarget,
        metadata: MetadataResult | None,
        unmonitored: frozenset[str],
        today: date,
    ) -> TargetFacts:
        del unmonitored
        record = self._state(target).record
        origin = "" if metadata is None else metadata.publisher
        released = record.release_date or (None if metadata is None else metadata.release_date)
        return TargetFacts(
            origin,
            released if released is not None and released >= today else None,
            released if released is not None and released < today else None,
        )

    def _content(self, files: Iterable[Path]) -> list[Path]:
        """A transfer's audio files. A link is never followed: it could name any
        file this host can read."""

        return [
            path
            for path in files
            if path.suffix.lower() in self.content_suffixes and not path.is_symlink()
        ]

    def classify_transfer(
        self, files: Sequence[str], *, requested_items: int
    ) -> tuple[ImportUnit, ...]:
        if not files:
            # The client has not listed them yet.
            raise TransferNotVisible([])
        paths = self._content(map(Path, files))
        if not paths:
            return ()
        try:
            root = Path(os.path.commonpath([path.parent for path in paths]))
        except ValueError:
            root = paths[0].parent
        grouped = _group_audio_paths(root, paths, split_m4b=requested_items > 1)
        if requested_items <= 1:
            m4b_files = [path for path in paths if path.suffix.lower() == ".m4b"]
            if len(m4b_files) > 1 or len(grouped) > 1:
                all_parts = tuple(
                    UnitPart(part.source, "primary", position=index)
                    for index, part in enumerate(
                        (part for group in grouped for part in group), start=1
                    )
                )
                reason = (
                    "transfer contains multiple .m4b audiobook files"
                    if len(m4b_files) > 1
                    else "transfer contains multiple audiobook folders"
                )
                return (
                    ImportUnit(
                        all_parts,
                        UnitCompleteness.AMBIGUOUS,
                        reason,
                        representative=all_parts[0].source,
                    ),
                )
        return tuple(
            ImportUnit(parts, UnitCompleteness.COMPLETE, representative=parts[0].source)
            for parts in grouped
        )

    def group_manual_files(self, root: Path, files: Sequence[Path]) -> tuple[ImportUnit, ...]:
        audio = [path for path in files if path.suffix.lower() in self.content_suffixes]
        return tuple(_manual_units(root, audio))

    def order_unit_parts(self, unit: ImportUnit, facts: Mapping[Path, MediaFacts]) -> ImportUnit:
        """By disc and track when every file's can be told and no two agree,
        else as given. Partial tags would interleave discs."""

        if len(unit.parts) <= 1:
            return unit
        ordered = list(unit.parts)
        tags = [
            {} if (media := facts.get(part.source)) is None else dict(media.tags)
            for part in ordered
        ]
        discs = disc_numbers(
            [tag_int(stated, "disc") for stated in tags],
            [folder_disc(part.source) for part in ordered],
        )
        tracks = [track for stated in tags if (track := tag_int(stated, "track")) is not None]
        if discs is not None and len(tracks) == len(ordered):
            keys = list(zip(discs, tracks, strict=True))
            if len(set(keys)) == len(keys):
                ranked = sorted(zip(keys, ordered, strict=True), key=lambda pair: pair[0])
                ordered = [part for _key, part in ranked]
        renumbered = tuple(
            replace(part, position=index) for index, part in enumerate(ordered, start=1)
        )
        return replace(unit, parts=renumbered, representative=renumbered[0].source)

    def unmatched_title_reading(self, root: Path, unit: ImportUnit) -> TitleReading | None:
        source = unit.representative or (unit.parts[0].source if unit.parts else None)
        if source is None:
            return None
        rel = _relative_posix(root, source)
        title: str | None = None
        year: int | None = None
        # A chapter's own name is no book's, where a folder names the book.
        stem = "" if len(unit.parts) > 1 and len(rel.parts) > 1 else rel.stem
        for segment in (stem, *reversed(rel.parts[:-1]), root.name):
            if not segment or PART_FOLDER_RE.fullmatch(segment):
                continue
            cleaned, seg_year, _extras = _clean_segment_title(segment)
            if year is None and seg_year is not None:
                year = seg_year
            if (
                title is None
                and cleaned
                and not _GENERIC_TRACK_STEM_RE.fullmatch(cleaned)
                and any(char.isalpha() for char in cleaned)
            ):
                title = cleaned
            if title is not None and year is not None:
                break
        return None if title is None else TitleReading(title, year)

    def grade_manual_unit(
        self,
        unit: ImportUnit,
        reading: ReleaseReading | None,
        facts: Mapping[Path, MediaFacts],
    ) -> tuple[str, Revision]:
        del reading
        path = unit.representative or (unit.parts[0].source if unit.parts else Path())
        media = facts.get(path)
        if media is None:
            for part in unit.parts:
                if part.source in facts:
                    path = part.source
                    media = facts[part.source]
                    break
        return grade_audio_facts(media, path), Revision()

    def settle_units(
        self, items: tuple[MediaItem, ...], files: Sequence[Path], facts: Mapping[Path, MediaFacts]
    ) -> ImportUnit | None:
        audio = self._content(files)
        if not audio:
            return None
        root = Path(os.path.commonpath([path.parent for path in audio]))
        groups = self.group_manual_files(root, audio)
        runtime = self._edition(items).runtime_minutes
        return settle(root, groups, facts, runtime, self._titles(items))

    def length_known(self, items: tuple[MediaItem, ...]) -> bool:
        return bool(self._edition(items).runtime_minutes)

    def verify_unit(
        self,
        items: tuple[MediaItem, ...],
        unit: ImportUnit,
        facts: Mapping[Path, MediaFacts],
        release_quality: str | None,
        present: Sequence[MediaFacts | None] = (),
    ) -> UnitVerdict:
        record = self._items_state(items).record
        edition = self._edition(items)
        return verify(
            unit,
            facts,
            release_quality,
            runtime_minutes=edition.runtime_minutes,
            language=edition.language,
            abridged=_abridged(record, edition),
            titles=self._titles(items),
            own_asins=self._own_asins(items),
            in_library=self._books().has_asin,
            present=present,
        )

    def _edition(self, items: tuple[MediaItem, ...]) -> AudiobookEdition:
        editions = self._items_state(items).record.editions
        return next(edition for edition in editions if edition.item == items[0])

    def _titles(self, items: tuple[MediaItem, ...]) -> tuple[str, ...]:
        record = self._items_state(items).record
        return (record.title, *record.aliases, *self._edition(items).aliases)

    def _own_asins(self, items: tuple[MediaItem, ...]) -> frozenset[str]:
        record = self._items_state(items).record
        stated = (
            record.asin,
            *(edition.audible_asin for edition in record.editions if edition.item in items),
        )
        return frozenset(asin for value in stated if (asin := normalize_asin(value)))

    def valid_probe(self, facts: MediaFacts | None) -> str | None:
        if facts is not None and not facts.audio:
            return "file contains no audio stream"
        return None

    def contradiction(self, items: tuple[MediaItem, ...], facts: MediaFacts) -> str | None:
        stated = tag_asin(dict(facts.tags))
        if stated is None:
            return None
        known = self._own_asins(items)
        if not known or stated in known:
            return None
        return f"it is tagged as another recording (ASIN {stated})"

    def _layout_context(self, record: AudiobookRecord) -> tuple[str, dict[str, Value], Cleaning]:
        cleaning = cleaning_of(self._naming)
        folder = NAMING.folder_name(
            self._naming,
            title=record.title,
            year=record.year,
            authors=record.authors,
            narrators=_record_narrators(record),
            series=record.series,
            series_position=record.series_position,
            identifiers=_record_identifiers(record),
        )
        values = _audiobook_values(
            title=record.title,
            year=record.year,
            authors=record.authors,
            narrators=_record_narrators(record),
            series=record.series,
            series_position=record.series_position,
            identifiers=_record_identifiers(record),
        )
        return folder, values, cleaning

    def _items_state(self, items: tuple[MediaItem, ...]) -> _AudiobookState:
        if not items:
            raise ValueError("at least one item is required")
        targets = {item.target for item in items}
        if len(targets) != 1:
            raise ValueError("items belong to more than one target")
        state = self._state(items[0].target)
        known = {edition.item for edition in state.record.editions}
        for item in items:
            if item not in known:
                raise LookupError("an item is not part of this audiobook")
        return state

    def _state(self, target: LibraryTarget) -> _AudiobookState:
        if target.owner != self.owner:
            raise ValueError("target belongs to another module")
        try:
            return self._states[target.key]
        except KeyError as error:
            raise LookupError("this title is not in the library") from error

    def _build_state(self, record: AudiobookRecord) -> _AudiobookState:
        if record.target.owner != self.owner:
            raise ValueError("audiobook record target belongs to another module")
        if record.target.key in self._states:
            raise ValueError(f"duplicate target key: {record.target.key!r}")
        default: MediaItem | None = None
        edition_index: dict[str, MediaItem] = {}
        bindings: set[str] = set()
        title_key = normalize_title(record.title)
        if title_key:
            bindings.add(title_key)
        for alias in record.aliases:
            key = normalize_title(alias)
            if not key:
                raise ValueError("audiobook alias must be non-blank")
            bindings.add(key)
        for edition in record.editions:
            if edition.is_default:
                default = edition.item
            for alias in edition.aliases:
                key = normalize_title(alias)
                if not key:
                    raise ValueError("edition alias must be non-blank")
                if key in edition_index:
                    raise ValueError(f"ambiguous edition binding: {alias!r}")
                edition_index[key] = edition.item
        assert default is not None
        return _AudiobookState(
            record=record,
            default=default,
            editions=edition_index,
            title_bindings=frozenset(bindings),
            asin=normalize_asin(record.asin),
            isbn=normalize_isbn(record.isbn),
        )


_FOLDER_TOKENS = (
    TokenRule("Author"),
    TokenRule("Series"),
    TokenRule("Series Position", numeric=True),
    TokenRule("Book Title"),
    TokenRule("Narrator"),
    TokenRule("Year"),
    TokenRule("Asin"),
    TokenRule("Isbn"),
)
_FILE_TOKENS = (
    *_FOLDER_TOKENS,
    TokenRule("Part", numeric=True),
)

_SAMPLE_TARGET = LibraryTarget("naming-sample", "audiobook")
_SAMPLE_STANDALONE = AudiobookRecord(
    _SAMPLE_TARGET,
    "Dune",
    (),
    1965,
    (AudiobookEdition(MediaItem(_SAMPLE_TARGET, "default"), is_default=True),),
    author="Frank Herbert",
    narrator="Scott Brick",
    asin="B002V1OF70",
)
_SAMPLE_SERIES_TARGET = LibraryTarget("naming-sample", "audiobook-series")
_SAMPLE_SERIES = AudiobookRecord(
    _SAMPLE_SERIES_TARGET,
    "Dune",
    (),
    1965,
    (AudiobookEdition(MediaItem(_SAMPLE_SERIES_TARGET, "default"), is_default=True),),
    author="Frank Herbert",
    narrator="Scott Brick",
    series="Dune Chronicles",
    series_position="1",
    asin="B002V1OF70",
)


class AudiobookNaming:
    """Audiobookshelf-compatible naming scheme for audiobooks.

    Audiobookshelf reads a book's ASIN from its folder where the name holds it as
    `` [ASIN]``, and its narrators from the braces once that is taken off, so the
    braces must close what remains (``getASIN`` and ``getNarrator`` in its
    ``server/utils/scandir.js``).
    """

    fields: tuple[NamingField, ...] = (
        NamingField(AUTHOR_FOLDER, "folder", "{Author}", _FOLDER_TOKENS),
        NamingField(SERIES_FOLDER, "folder", "{Series}", _FOLDER_TOKENS),
        NamingField(BOOK_FOLDER, "folder", "{Book Title} {{{Narrator}}}{ [Asin]}", _FOLDER_TOKENS),
        NamingField(
            SERIES_BOOK_FOLDER,
            "folder",
            "{Series Position:00} - {Book Title} {{{Narrator}}}{ [Asin]}",
            _FOLDER_TOKENS,
        ),
        NamingField(SINGLE_FILE, "file", "{Book Title}", _FILE_TOKENS),
        NamingField(PART_FILE, "file", "{Part:00} - {Book Title}", _FILE_TOKENS),
        *CLEANING_FIELDS,
    )

    def problems(self, values: Mapping[str, str]) -> dict[str, str]:
        used, problems = check_fields(self.fields, values)
        tokens = {key: frozenset(names) for key, names in used.items()}
        requirements = {
            AUTHOR_FOLDER: ("author", "must contain {Author}"),
            SERIES_FOLDER: ("series", "must contain {Series}"),
            BOOK_FOLDER: ("booktitle", "must contain {Book Title}"),
            SERIES_BOOK_FOLDER: ("booktitle", "must contain {Book Title}"),
            SINGLE_FILE: ("booktitle", "must contain {Book Title}"),
            PART_FILE: ("part", "must contain {Part}"),
        }
        for key, (required, message) in requirements.items():
            if key in tokens and required not in tokens[key]:
                problems[key] = message
        if problems:
            return problems
        try:
            if not _leaves_part_room(values):
                return {PART_FILE: "leaves no room for {Part} in a file name"}
            self.examples(values)
        except ValueError as error:
            problems[BOOK_FOLDER] = str(error)
        return problems

    def examples(self, values: Mapping[str, str]) -> tuple[NamingExample, ...]:
        module = AudiobookModule(_SAMPLE_TARGET.owner, (_SAMPLE_STANDALONE, _SAMPLE_SERIES), values)
        standalone_folder = self.folder_name(
            values,
            title=_SAMPLE_STANDALONE.title,
            year=_SAMPLE_STANDALONE.year,
            authors=_SAMPLE_STANDALONE.authors,
            narrators=_record_narrators(_SAMPLE_STANDALONE),
            series="",
            series_position="",
            identifiers=_record_identifiers(_SAMPLE_STANDALONE),
        )
        series_folder = self.folder_name(
            values,
            title=_SAMPLE_SERIES.title,
            year=_SAMPLE_SERIES.year,
            authors=_SAMPLE_SERIES.authors,
            narrators=_record_narrators(_SAMPLE_SERIES),
            series=_SAMPLE_SERIES.series,
            series_position=_SAMPLE_SERIES.series_position,
            identifiers=_record_identifiers(_SAMPLE_SERIES),
        )
        single = module.unit_layout(
            (_SAMPLE_STANDALONE.editions[0].item,),
            ImportUnit((UnitPart(Path("Dune.m4b"), "primary", position=1),)),
        )
        parts = module.unit_layout(
            (_SAMPLE_SERIES.editions[0].item,),
            ImportUnit(
                (
                    UnitPart(Path("01.mp3"), "primary", position=1),
                    UnitPart(Path("02.mp3"), "primary", position=2),
                )
            ),
        )
        return (
            NamingExample("book_folder", standalone_folder),
            NamingExample("series_book_folder", series_folder),
            NamingExample(
                "single_file",
                str(PurePosixPath(single.target_folder, f"{single.relative_files[0]}.m4b")),
            ),
            NamingExample(
                "part_file",
                str(PurePosixPath(parts.target_folder, f"{parts.relative_files[0]}.mp3")),
            ),
        )

    def metadata_folder(self, values: Mapping[str, str], metadata: MetadataResult) -> str:
        collection = metadata.collection
        _region, asin = audible_identity(metadata)
        return self.folder_name(
            values,
            title=metadata.title,
            year=metadata.year,
            authors=credits_for_role(metadata, "author"),
            narrators=credits_for_role(metadata, "narrator"),
            series="" if collection is None else collection.title,
            series_position="" if collection is None else collection.position,
            # What the stored record names its folder from, so both agree.
            identifiers={} if asin is None else {"asin": asin},
        )

    def disambiguated_folders(
        self, values: Mapping[str, str], metadata: MetadataResult
    ) -> tuple[str, ...]:
        """Folders to try in turn when another book has the one its naming gives.

        The ASIN tells two recordings apart, in the form Audiobookshelf reads. A
        folder that states it already is held by the same ASIN from another
        region, so the region follows, beside the ASIN again because a bare
        `` [it]`` would read as a title.
        """

        folder = PurePosixPath(self.metadata_folder(values, metadata))
        region, asin = audible_identity(metadata)
        if not asin:
            return ()
        stated = f" [{asin}]"
        folders: list[PurePosixPath] = []
        if f"{stated} " not in f"{folder.name} ":
            folder = folder.with_name(f"{folder.name}{stated}")
            folders.append(folder)
        copy = f"{region}-{asin}" if region else asin
        folders.append(folder.with_name(f"{folder.name} [{copy}]"))
        return tuple(entry.as_posix() for entry in folders)

    def folder_name(
        self,
        values: Mapping[str, str],
        *,
        title: str,
        year: int | None,
        authors: Sequence[str] = (),
        narrators: Sequence[str] = (),
        series: str = "",
        series_position: str = "",
        identifiers: Mapping[str, str] | None = None,
    ) -> str:
        cleaning = cleaning_of(values)
        tokens = _audiobook_values(
            title=title,
            year=year,
            authors=authors,
            narrators=narrators,
            series=series,
            series_position=series_position,
            identifiers={} if identifiers is None else identifiers,
        )
        fields: list[str] = [AUTHOR_FOLDER] if authors else []
        fields += [SERIES_FOLDER, SERIES_BOOK_FOLDER] if series.strip() else [BOOK_FOLDER]
        return PurePosixPath(
            *(_render_fitted(values[field], tokens, cleaning, _FOLDER_BYTES) for field in fields)
        ).as_posix()


NAMING = AudiobookNaming()
