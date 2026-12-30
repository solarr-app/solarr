"""Audiobook file and folder naming schemes."""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from pathlib import Path, PurePosixPath

from solarr.managed_paths import STAGED_SUFFIX_BYTES
from solarr_plugin_api import MetadataResult

from ._audiobook_files import AUDIO_SUFFIXES
from ._audiobook_records import (
    AudiobookEdition,
    AudiobookRecord,
    audible_identity,
    record_identifiers,
    record_narrators,
)
from ._naming import (
    CLEANING_FIELDS,
    Cleaning,
    NamingExample,
    NamingField,
    TokenRule,
    Value,
    check_fields,
    cleaning_of,
    number_value,
    render_segment,
    safe_segment,
    text_value,
)
from .claims import LibraryTarget, MediaItem
from .content import ImportLayout, ImportUnit, UnitPart
from .presentation import credits_for_role

AUTHOR_FOLDER = "author_folder"
SERIES_FOLDER = "series_folder"
BOOK_FOLDER = "book_folder"
SERIES_BOOK_FOLDER = "series_book_folder"
SINGLE_FILE = "single_file"
PART_FILE = "part_file"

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

_NUMERIC_POSITION_RE = re.compile(r"^(\d+)(\.\d+)?$")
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


def _layout_context(
    naming: Mapping[str, str], record: AudiobookRecord
) -> tuple[str, dict[str, Value], Cleaning]:
    cleaning = cleaning_of(naming)
    folder = NAMING.folder_name(
        naming,
        title=record.title,
        year=record.year,
        authors=record.authors,
        narrators=record_narrators(record),
        series=record.series,
        series_position=record.series_position,
        identifiers=record_identifiers(record),
    )
    values = _audiobook_values(
        title=record.title,
        year=record.year,
        authors=record.authors,
        narrators=record_narrators(record),
        series=record.series,
        series_position=record.series_position,
        identifiers=record_identifiers(record),
    )
    return folder, values, cleaning


def render_layout(naming: Mapping[str, str], record: AudiobookRecord) -> PurePosixPath:
    """The path, without its extension, of a book that is one file."""

    folder, values, cleaning = _layout_context(naming, record)
    return PurePosixPath(folder) / _render_fitted(
        naming[SINGLE_FILE], values, cleaning, _FILE_BYTES
    )


def render_unit_layout(
    naming: Mapping[str, str], record: AudiobookRecord, unit: ImportUnit
) -> ImportLayout:
    """The folder of a book and the name of each of its files."""

    folder, values, cleaning = _layout_context(naming, record)
    target_folder = PurePosixPath(folder)
    if not unit.parts:
        return ImportLayout(target_folder, ())
    if len(unit.parts) == 1:
        name = _render_fitted(naming[SINGLE_FILE], values, cleaning, _FILE_BYTES)
        return ImportLayout(target_folder, (PurePosixPath(name),))
    relative_files: list[PurePosixPath] = []
    for index, part in enumerate(unit.parts, start=1):
        number = part.position if part.position > 0 else index
        part_values = {**values, "Part": number_value(number)}
        relative_files.append(
            PurePosixPath(_render_fitted(naming[PART_FILE], part_values, cleaning, _FILE_BYTES))
        )
    return ImportLayout(target_folder, tuple(relative_files))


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
        standalone_folder = self.folder_name(
            values,
            title=_SAMPLE_STANDALONE.title,
            year=_SAMPLE_STANDALONE.year,
            authors=_SAMPLE_STANDALONE.authors,
            narrators=record_narrators(_SAMPLE_STANDALONE),
            series="",
            series_position="",
            identifiers=record_identifiers(_SAMPLE_STANDALONE),
        )
        series_folder = self.folder_name(
            values,
            title=_SAMPLE_SERIES.title,
            year=_SAMPLE_SERIES.year,
            authors=_SAMPLE_SERIES.authors,
            narrators=record_narrators(_SAMPLE_SERIES),
            series=_SAMPLE_SERIES.series,
            series_position=_SAMPLE_SERIES.series_position,
            identifiers=record_identifiers(_SAMPLE_SERIES),
        )
        single = render_unit_layout(
            values,
            _SAMPLE_STANDALONE,
            ImportUnit((UnitPart(Path("Dune.m4b"), "primary", position=1),)),
        )
        parts = render_unit_layout(
            values,
            _SAMPLE_SERIES,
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
