"""How audiobook file names, folders and tags number a book's files.

Shared by manual grouping and the check of a finished download.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from pathlib import Path, PurePosixPath

#: Audio containers accepted for audiobook transfers and manual imports.
AUDIO_SUFFIXES = frozenset(
    {".m4b", ".m4a", ".mp3", ".flac", ".ogg", ".opus", ".aac", ".wma", ".wav", ".aiff", ".aif"}
)

NATURAL_TOKEN_RE = re.compile(r"(\d+)")
LEADING_INT_RE = re.compile(r"^\s*(\d+)")
PART_FOLDER_RE = re.compile(
    r"^(?:disc|disk|cd|part|pt|vol(?:ume)?)[ ._-]*\d+$",
    re.IGNORECASE,
)
#: A manual import keeps volumes apart; only these divide one book.
DISC_FOLDER_RE = re.compile(r"^(?:disc|disk|cd|part|pt)[ ._-]*\d+$", re.IGNORECASE)
VOLUME_FOLDER_RE = re.compile(r"^vol(?:ume)?[ ._-]*\d+$", re.IGNORECASE)
BRACED_RE = re.compile(r"\{([^}]*)\}")
BRACKETED_RE = re.compile(r"\[([^\]]*)\]")
YEAR_PAREN_RE = re.compile(r"\((\d{4})\)")
ASIN_TAG_RE = re.compile(r"[A-Z0-9]{10}")
OF_RE = re.compile(r"(?<=\d)[ ._-]*of[ ._-]*(?=\d)")
#: A chapter's or disc's number: up to three digits, or four padded with a zero.
#: Other four digits, and more, are a title or a year.
CHAPTER_NUMBER_RE = re.compile(r"(?<!\d)(?:\d{1,3}|0\d{3})(?!\d)")
CHAPTER_WORD_RE = re.compile(r"(?<![^\W\d_])(?:track|chapter|ch|part|pt|disc|disk|cd)(?![^\W\d_])")


def natural_key(text: str) -> tuple[tuple[int, int | str], ...]:
    parts: list[tuple[int, int | str]] = []
    for chunk in NATURAL_TOKEN_RE.split(text.casefold()):
        if not chunk:
            continue
        if chunk.isdigit():
            parts.append((0, int(chunk)))
        else:
            parts.append((1, chunk))
    return tuple(parts)


def normalize_asin(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip().upper()
    return cleaned if cleaned else None


def tag_asin(tags: Mapping[str, str]) -> str | None:
    """The ASIN a file's tags state; None when they state none."""

    asin = normalize_asin(tags.get("asin"))
    return asin if asin is not None and ASIN_TAG_RE.fullmatch(asin) else None


def leading_int(text: str) -> int | None:
    match = LEADING_INT_RE.match(text)
    return int(match.group(1)) if match is not None else None


def tag_int(tags: Mapping[str, str], key: str) -> int | None:
    return leading_int(tags.get(key, ""))


def collapse_book_folder(
    rel: PurePosixPath, divides: re.Pattern[str] = PART_FOLDER_RE
) -> PurePosixPath:
    parts = list(rel.parts[:-1])
    while parts and divides.fullmatch(parts[-1]):
        parts.pop()
    return PurePosixPath(*parts) if parts else PurePosixPath(".")


def numbered_stem(path: Path) -> str:
    stem = YEAR_PAREN_RE.sub(" ", BRACKETED_RE.sub(" ", BRACED_RE.sub(" ", path.stem)))
    return OF_RE.sub(" ", stem.casefold())


def words(text: str) -> str:
    """What a name says beside its chapter words and punctuation."""

    return " ".join(re.split(r"[\W_]+", CHAPTER_WORD_RE.sub(" ", text))).strip()


def chapter_name(path: Path) -> tuple[str, tuple[int, ...]]:
    """A file's name without its numbering, and the numbers it was numbered with."""

    stem = numbered_stem(path)
    numbers = tuple(int(number) for number in CHAPTER_NUMBER_RE.findall(stem))
    return words(CHAPTER_NUMBER_RE.sub(" ", stem)), numbers


def folder_disc(path: Path) -> int | None:
    """The disc its nearest disc folder (``CD 1``, ``Disc 2``) names."""

    for name in reversed(path.parent.parts):
        if PART_FOLDER_RE.fullmatch(name):
            return int(re.findall(r"\d+", name)[-1])
    return None


def path_order(path: Path) -> tuple[tuple[tuple[int, int | str], ...], ...]:
    return tuple(natural_key(part) for part in path.parts)


def disc_numbers(tagged: Sequence[int | None], folders: Sequence[int | None]) -> list[int] | None:
    """One disc for every file, or None when they cannot all be told.

    A tag says it, unless the folders tell discs apart that the tags do not.
    """

    from_tags = [disc for disc in tagged if disc is not None]
    from_folders = [disc for disc in folders if disc is not None]
    if len(from_tags) == len(tagged) and (len(set(from_tags)) > 1 or len(set(folders)) <= 1):
        return from_tags
    if len(from_folders) == len(folders):
        return from_folders
    if not from_tags and not from_folders:
        return [0] * len(tagged)
    return None
