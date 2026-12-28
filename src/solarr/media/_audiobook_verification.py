"""Whether a finished download is the requested audiobook, whole (ADR-0091).

A wrong "complete" can replace a good copy with 39 of 40 chapters, or with two
books, so every doubt is an answer of its own.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping, Sequence
from itertools import groupby, pairwise
from pathlib import Path

from solarr.media_info import MediaFacts
from solarr.quality import AUDIOBOOK_DEFINITIONS, grade_audio_facts
from solarr_parser import Language

from ._audiobook_files import (
    ASIN_TAG_RE,
    DISC_FOLDER_RE,
    VOLUME_FOLDER_RE,
    chapter_name,
    collapse_book_folder,
    disc_numbers,
    folder_disc,
    normalize_asin,
    path_order,
    tag_int,
)
from ._audiobook_names import name_words
from .claims import UnitVerdict
from .content import ImportUnit, UnitCompleteness, UnitPart, _relative_posix

_SEVERAL_BOOKS = "it may hold more than one book"
_NO_ORDER = "the files do not say what order they go in"
#: "1 of 2", unless it counts books of a series.
_OF_RE = re.compile(
    r"(?<!book )(?<!volume )(?<!vol )(?<!vol\. )(?<!\d)(\d{1,3})[ ._-]*of[ ._-]*(\d{1,3})(?!\d)",
    re.IGNORECASE,
)
#: What tells one part of a book's album from another.
_PART_NUMBER_RE = re.compile(
    r"[(\[]\s*\d+\s*(?:of|/)\s*\d+\s*[)\]]"
    r"|(?<![^\W_])(?:disc|disk|cd|part|pt|vol(?:ume)?)[ ._#-]*\d+(?:\s*(?:of|/)\s*\d+)?(?![^\W_])",
    re.IGNORECASE,
)
_UNABRIDGED_RE = re.compile(r"un[ ._-]?abridged", re.IGNORECASE)

type Tags = Mapping[Path, Mapping[str, str]]
#: ``(disc, track)`` of each file; disc 0 where nothing states one.
type Numbering = dict[Path, tuple[int, int]]


def settle(
    root: Path,
    groups: Sequence[ImportUnit],
    facts: Mapping[Path, MediaFacts],
    runtime_minutes: int | None,
) -> ImportUnit:
    """The one unit a download's audio is, in order, or why it cannot be told.

    ``groups`` is how a manual import would divide the same files.
    """

    files = sorted((part.source for group in groups for part in group.parts), key=path_order)
    tags = {path: dict(facts[path].tags) if path in facts else {} for path in files}
    unread = sum(path not in facts for path in files)

    def unit(order: Sequence[Path], reason: str = "", *, undecided: bool = False) -> ImportUnit:
        completeness = UnitCompleteness.COMPLETE
        if reason:
            completeness = UnitCompleteness.AMBIGUOUS
        if undecided and unread:
            completeness = UnitCompleteness.INCOMPLETE
            reason = _unread(unread, len(files))
        parts = tuple(
            UnitPart(path, "primary", position=index) for index, path in enumerate(order, start=1)
        )
        return ImportUnit(parts, completeness, reason, representative=order[0])

    if reason := _other_books(root, files, tags):
        return unit(files, reason)

    names = {chapter_name(path)[0] for path in files}
    alike = len(names) == 1
    numbering: Numbering = {path: (0, 0) for path in files}
    tagged = False
    if len(files) > 1:
        found, tagged = _numbering(files, tags)
        # Files a manual import keeps apart, and named apart, need their tags
        # to say they are chapters.
        if len(groups) > 1 and not alike and not tagged:
            return unit(files, _SEVERAL_BOOKS, undecided=True)
        if isinstance(found, str):
            return unit(files, found, undecided=True)
        numbering = found
        if reason := _gap(numbering):
            return unit(files, reason, undecided=not tagged)
    order = sorted(files, key=numbering.__getitem__)

    if reason := _unmet_total(root, order, tags, numbering):
        return unit(order, reason)
    if len(files) > 1 and not _runtime_agrees(files, facts, runtime_minutes):
        # Numbered files of one name, kept apart, may be the books of a series.
        doubtful = len(groups) > 1 if alike else not _shared_album(files, tags)
        if doubtful:
            return unit(order, _SEVERAL_BOOKS, undecided=True)
    return unit(order)


def verify(
    unit: ImportUnit,
    facts: Mapping[Path, MediaFacts],
    release_quality: str | None,
    *,
    runtime_minutes: int | None,
    language: str,
    abridged: bool | None,
    own_asins: frozenset[str],
    in_library: Callable[[str], bool],
) -> UnitVerdict:
    """What the files of ``unit`` say against the edition that was asked for."""

    paths = [part.source for part in unit.parts]
    probed = [facts[path] for path in paths if path in facts]
    unread = len(paths) - sum(one.duration_seconds > 0 for one in probed)
    quality = None
    if len(probed) == len(paths) or release_quality in (None, "unknown"):
        ranks = [definition.id for definition in AUDIOBOOK_DEFINITIONS]
        quality = min((grade_audio_facts(facts.get(path), path) for path in paths), key=ranks.index)
    seconds = None if unread else sum(one.duration_seconds for one in probed)
    refusal = (
        _other_recording(probed, seconds, runtime_minutes, own_asins, in_library)
        or _other_language(probed, language)
        or (abridged is False and _says_abridged(probed) and "it is tagged abridged")
        or (seconds is not None and _runtime_refusal(seconds, runtime_minutes))
        or None
    )
    return UnitVerdict(quality, refusal, _unread(unread, len(paths)) if unread else None)


def _unread(count: int, total: int) -> str:
    return f"{count} of {total} files could not be read"


def _other_books(root: Path, files: Sequence[Path], tags: Tags) -> str | None:
    """Why these files are not all one book's, as their folders and tags have it."""

    for path in files:
        folder = path.parent
        while DISC_FOLDER_RE.fullmatch(folder.name):
            folder = folder.parent
        if VOLUME_FOLDER_RE.fullmatch(folder.name):
            return "it may be one volume of several"
    folders = {collapse_book_folder(_relative_posix(root, path), DISC_FOLDER_RE) for path in files}
    asins = {
        asin
        for stated in tags.values()
        if (asin := normalize_asin(stated.get("asin"))) and ASIN_TAG_RE.fullmatch(asin)
    }
    albums = {words for path in files if (words := _album(tags[path]))}
    return _SEVERAL_BOOKS if max(len(folders), len(asins), len(albums)) > 1 else None


def _album(tags: Mapping[str, str]) -> tuple[str, ...]:
    return name_words(_PART_NUMBER_RE.sub(" ", tags.get("album", "")))


def _shared_album(files: Sequence[Path], tags: Tags) -> bool:
    albums = {_album(tags[path]) for path in files}
    return len(albums) == 1 and () not in albums


def _numbering(files: Sequence[Path], tags: Tags) -> tuple[Numbering | str, bool]:
    """Each file's place by its tags, else by folders and names, and whether
    the tags gave it; a string says why there is none."""

    folders = [folder_disc(path) for path in files]
    discs = disc_numbers([tag_int(tags[path], "disc") for path in files], folders)
    if discs is None:
        return "it is not clear which disc each file is on", False
    tracks = [track for path in files if (track := tag_int(tags[path], "track")) is not None]
    if len(tracks) == len(files):
        keys = list(zip(discs, tracks, strict=True))
        # One track number on every file says nothing.
        if len(set(tracks)) > 1 or len(set(keys)) == len(keys):
            return dict(zip(files, keys, strict=True)), True
    named = _name_numbering(files, discs, in_folders=None not in folders)
    return (_NO_ORDER if named is None else named), False


def _name_numbering(
    files: Sequence[Path], discs: list[int], *, in_folders: bool
) -> Numbering | None:
    names, numbers = zip(*map(chapter_name, files), strict=True)
    if not any(numbers) and len(set(discs)) == len(files):
        return {path: (disc, 1) for path, disc in zip(files, discs, strict=True)}
    if not all(numbers):
        return None
    # Where names differ in words or in how many numbers they hold, those
    # after the first belong to titles.
    plain = len(set(names)) == 1 and len({len(found) for found in numbers}) == 1
    width = len(numbers[0]) if plain else 1
    varying = [
        column
        for column in range(width)
        if len({found[column] for found in numbers}) > 1
        and not (in_folders and [found[column] for found in numbers] == discs)
    ]
    if len(varying) > 2 or (len(varying) == 2 and in_folders):
        return None
    if len(varying) == 2:
        discs = [found[varying[0]] for found in numbers]
    column = varying[-1] if varying else width - 1
    return {
        path: (disc, found[column]) for path, disc, found in zip(files, discs, numbers, strict=True)
    }


def _missing(numbers: Sequence[int]) -> int | None:
    """The first number a run starting at 0 or 1 lacks."""

    expected = 0 if numbers[0] == 0 else 1
    for number in numbers:
        if number != expected:
            return expected
        expected += 1
    return None


def _gap(numbering: Numbering) -> str | None:
    """Why the numbers are not one whole run, on each disc or across them."""

    keys = sorted(numbering.values())
    several = len({disc for disc, _ in keys}) > 1

    def on(disc: int) -> str:
        return f" of disc {disc}" if several else ""

    for first, second in pairwise(keys):
        if first == second:
            return f"chapter {first[1]}{on(first[0])} appears twice"
    discs = {disc: [track for _, track in group] for disc, group in groupby(keys, lambda k: k[0])}
    if (disc := _missing(list(discs))) is not None:
        return f"disc {disc} is missing"
    running = _missing([track for _, track in keys])
    if running is None or all(_missing(tracks) is None for tracks in discs.values()):
        return None
    # A disc that starts over means each is numbered anew.
    if any(after[0] <= before[-1] for before, after in pairwise(discs.values())):
        disc, missing = next(
            (disc, missing)
            for disc, tracks in discs.items()
            if (missing := _missing(tracks)) is not None
        )
        return f"chapter {missing}{on(disc)} is missing"
    return f"chapter {running} is missing"


def _total(tags: Mapping[str, str], number: str) -> int | None:
    """The ``40`` of ``3/40``, or of the total's own tag."""

    _, _, stated = tags.get(number, "").partition("/")
    return tag_int({"stated": stated}, "stated") or tag_int(tags, f"{number}_total")


def _unmet_total(root: Path, files: Sequence[Path], tags: Tags, numbering: Numbering) -> str | None:
    """The first count of tracks, discs or parts the download states and lacks."""

    discs = len({disc for disc, _ in numbering.values()})
    for path in files:
        stated = tags[path]
        if (total := _total(stated, "disc")) and discs < total:
            return f"it states {total} discs, but has {discs}"
        if total := _total(stated, "track"):
            disc = [key for key in numbering.values() if key[0] == numbering[path][0]]
            # The total is of the disc or of the book, and may leave out a track 0.
            held = {
                count
                for keys in (disc, list(numbering.values()))
                for count in (len(keys), sum(track != 0 for _, track in keys))
            }
            if total not in held:
                tracks = "track" if total == 1 else "tracks"
                return f"it states {total} {tracks}, but has {len(files)}"
    named: dict[int, set[int]] = {}
    for path in files:
        relative = _relative_posix(root, path)
        for text in (*relative.parts[:-1], root.name, relative.stem, tags[path].get("album", "")):
            for number, total in _OF_RE.findall(text):
                if 0 < int(number) <= int(total):
                    named.setdefault(int(total), set()).add(int(number))
    for total, numbers in named.items():
        if missing := next((n for n in range(1, total + 1) if n not in numbers), None):
            return f"part {missing} of {total} is missing"
    return None


def _runtime_refusal(seconds: float, runtime_minutes: int | None) -> str | None:
    """Why the files' length is not the edition's; None too when that is unknown."""

    if not runtime_minutes:
        return None
    expected = runtime_minutes * 60
    if seconds * 10 < expected * 9:
        doubt = "it may be abridged or incomplete"
    elif seconds * 10 > expected * 11:
        doubt = "it may be another recording or hold more than this book"
    else:
        return None
    return f"it runs {_duration(seconds)}, the book {_duration(expected)}; {doubt}"


def _duration(seconds: float) -> str:
    hours, minutes = divmod(int(seconds // 60), 60)
    return f"{hours} h {minutes} min" if hours else f"{minutes} min"


def _runtime_agrees(
    files: Sequence[Path], facts: Mapping[Path, MediaFacts], runtime_minutes: int | None
) -> bool:
    durations = [facts[path].duration_seconds for path in files if path in facts]
    if not runtime_minutes or len(durations) != len(files) or min(durations) <= 0:
        return False
    return _runtime_refusal(sum(durations), runtime_minutes) is None


def _other_recording(
    probed: Sequence[MediaFacts],
    seconds: float | None,
    runtime_minutes: int | None,
    own: frozenset[str],
    in_library: Callable[[str], bool],
) -> str | None:
    for facts in probed:
        asin = normalize_asin(dict(facts.tags).get("asin"))
        if asin is None or not ASIN_TAG_RE.fullmatch(asin) or asin in own:
            continue
        if not in_library(asin):
            # One recording has another ASIN in each marketplace; only its
            # length can show that, and an unread part leaves it unknown.
            if not own or seconds is None:
                continue
            if (
                runtime_minutes
                and abs(seconds - runtime_minutes * 60) * 100 <= runtime_minutes * 60
            ):
                continue
        return f"it is tagged as another recording (ASIN {asin})"
    return None


def _language(stated: str) -> Language | None:
    """A code or name as custom formats read one; None when it states none."""

    name = stated.strip().casefold()
    if name in ("", "und", Language.UNKNOWN, Language.ORIGINAL):
        return None
    try:
        return Language(name)
    except ValueError:
        return Language.from_iso639(name)


def _other_language(probed: Sequence[MediaFacts], edition: str) -> str | None:
    stated = {
        language
        for facts in probed
        for track in facts.audio
        if (language := _language(track.language)) is not None
    }
    wanted = _language(edition)
    if len(stated) != 1 or wanted is None or wanted in stated:
        return None
    return f"it is in {stated.pop()}"


def _says_abridged(probed: Sequence[MediaFacts]) -> bool:
    return any(
        "abridged" in name_words(_UNABRIDGED_RE.sub(" ", value))
        for facts in probed
        for name, value in facts.tags
        if name in ("album", "title")
    )
