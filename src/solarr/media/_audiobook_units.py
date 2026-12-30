"""Which audio files belong to one book, by their folders and names."""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path, PurePosixPath

from ._audiobook_files import (
    CHAPTER_NUMBER_RE,
    DISC_FOLDER_RE,
    PART_FOLDER_RE,
    VOLUME_FOLDER_RE,
    chapter_name,
    collapse_book_folder,
    natural_key,
    numbered_stem,
    path_order,
    words,
)
from .content import ImportUnit, UnitCompleteness, UnitPart, _relative_posix

#: What may stand between a chapter's number and its title.
_CHAPTER_SEPARATOR_RE = re.compile(r"\s*(?:[-–._)\]:]|$)")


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


def manual_units(root: Path, files: Sequence[Path]) -> list[ImportUnit]:
    """The books below ``root``.

    A folder with disc folders is one book. Elsewhere only the names say which
    files of a folder belong together, and two books never become one unit a
    scan proposes. A volume folder is one of several, so none of it is proposed.
    """

    units: list[ImportUnit] = []
    m4b: dict[tuple[Path, str], list[ImportUnit]] = {}
    for parts in group_audio_paths(root, files, split_m4b=True, divides=DISC_FOLDER_RE):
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


def group_audio_paths(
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
