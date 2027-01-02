"""Whether a finished download is the requested audiobook, whole (ADR-0091).

A wrong "complete" can replace a good copy with 39 of 40 chapters, or with two
books, so every doubt is an answer of its own.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator, Mapping, Sequence
from itertools import groupby, pairwise
from pathlib import Path

from solarr.media.info import MediaFacts
from solarr.quality.definitions import AUDIOBOOK_DEFINITIONS, grade_audio_facts
from solarr.quality.languages import original_language
from solarr_parser import Language

from ._audiobook_files import (
    DISC_FOLDER_RE,
    VOLUME_FOLDER_RE,
    chapter_name,
    collapse_book_folder,
    disc_numbers,
    folder_disc,
    leading_int,
    path_order,
    tag_asin,
    tag_int,
    words,
)
from ._audiobook_names import ASIN_RE, name_words
from .claims import UnitVerdict
from .content import ImportUnit, UnitCompleteness, UnitPart, _relative_posix

_SEVERAL_BOOKS = "it may hold more than one book"
_ONE_PART = "this may be one part of the book"
_NO_ORDER = "the files do not say what order they go in"
#: What may say a count is of a series' books, not of this book's parts. An
#: "audio book" is this one.
_SERIES = r"(?<![^\W_])(?<!audio[ ._-])(?:books?|bk|vol(?:ume)?)"
#: "1 of 2", with the word before it when that says what is counted.
_OF_RE = re.compile(
    rf"(?:({_SERIES}|(?<![^\W_])(?:disc|disk|cd|part|pt))[ ._#(\[-]*)?"
    r"(?<!\d)(\d{1,3})[ ._-]*of[ ._-]*(\d{1,3})(?!\d)",
    re.IGNORECASE,
)
#: ", Book 1" or "Vol. 2", as a subtitle places a book in its series.
_SERIES_LABEL_RE = re.compile(rf"{_SERIES}[ ._#-]*\d+", re.IGNORECASE)
#: "Part 2" or "CD2", as a name calls one piece of a book.
_PIECE_RE = re.compile(r"(?<![^\W_])(?:disc|disk|cd|part|pt)[ ._#-]*(\d{1,3})(?!\d)", re.IGNORECASE)
#: What tells one part of a book's album from another.
_PART_NUMBER_RE = re.compile(
    # A series' count is matched first, to be kept: its books are not parts.
    rf"((?:{_SERIES})[ ._#(\[-]*\d+(?:\s*(?:of|/)\s*\d+)?)|"
    r"[(\[]\s*\d+\s*(?:of|/)\s*\d+\s*[)\]]"
    r"|(?<![^\W_])(?:disc|disk|cd|part|pt)[ ._#-]*\d+(?:\s*(?:of|/)\s*\d+)?(?![^\W_])",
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
    titles: Sequence[str],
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
    # A book file named unlike the files beside it is a book of its own.
    # Where no name is numbered, brackets may hold the only title.
    apart = names
    if not any(chapter_name(path)[1] for path in files):
        apart = {words(path.stem.casefold()) for path in files}
    if len(apart) > 1 and any(path.suffix.lower() == ".m4b" for path in files):
        return unit(files, _SEVERAL_BOOKS)
    if len(files) == 1 and _one_piece(root, files[0], tags[files[0]], titles):
        return unit(files, _ONE_PART)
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

    if reason := _unmet_total(root, order, tags, numbering, titles, alike=alike):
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
    titles: Sequence[str],
    own_asins: frozenset[str],
    in_library: Callable[[str], bool],
    present: Sequence[MediaFacts | None],
) -> UnitVerdict:
    """What the files of ``unit`` say against the edition that was asked for."""

    paths = [part.source for part in unit.parts]
    probed = [facts[path] for path in paths if path in facts]
    unread = len(paths) - sum(one.duration_seconds > 0 for one in probed)
    # What was read outranks the name; with nothing read the suffix is a guess,
    # taken only where the name states no quality.
    graded = [path for path in paths if path in facts]
    if not graded and release_quality in (None, "unknown"):
        graded = paths
    ranks = [definition.id for definition in AUDIOBOOK_DEFINITIONS]
    quality = min(
        (grade_audio_facts(facts.get(path), path) for path in graded),
        key=ranks.index,
        default=None,
    )
    seconds = _total_seconds(paths, facts)
    # With no runtime on record the files are held against the ones they would
    # replace. Those may be the wrong ones, so a difference refuses no release.
    unproven = None
    if not runtime_minutes and present:
        lengths = [one.duration_seconds for one in present if one and one.duration_seconds > 0]
        if len(lengths) < len(present):
            unproven = "the length of the files you have is not known"
        elif seconds is not None and _length_doubt(seconds, sum(lengths)):
            had = _duration(sum(lengths))
            unproven = f"it runs {_duration(seconds)}, the files you have {had}"
    refusal = (
        _other_recording(probed, seconds, runtime_minutes, own_asins, in_library)
        or _other_language(probed, language)
        or (abridged is False and _says_abridged(probed, titles) and "it is tagged abridged")
        or (seconds is not None and _runtime_refusal(seconds, runtime_minutes))
        or None
    )
    if unread:
        unproven = f"{_unread(unread, len(paths))}; check that ffprobe works"
    return UnitVerdict(quality, refusal, unproven)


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
    asins = {asin for stated in tags.values() if (asin := tag_asin(stated))}
    albums = {words for path in files if (words := _album(tags[path]))}
    return _SEVERAL_BOOKS if max(len(folders), len(asins), len(albums)) > 1 else None


def _folder_names(root: Path) -> list[str]:
    """The release's own folder names: ``root``, and what holds it while it is
    only a disc folder."""

    names = [root.name]
    while DISC_FOLDER_RE.fullmatch(root.name):
        root = root.parent
        names.append(root.name)
    return names


def _called(
    root: Path, path: Path, tags: Mapping[str, str], *, lone: bool
) -> Iterator[tuple[str, str]]:
    """What the download calls ``path``'s book, each with where it says it; the
    title tag only of a lone file, since a chapter's names the chapter."""

    for folder in _relative_posix(root, path).parts[:-1]:
        yield "folder", folder
    for name in _folder_names(root):
        yield "release", name
    yield "album", tags.get("album", "")
    yield "file", path.stem
    if lone:
        yield "title", tags.get("title", "")


def _one_piece(root: Path, path: Path, tags: Mapping[str, str], titles: Sequence[str]) -> bool:
    """Whether a lone file calls itself part 2 or later, which its title does not."""

    own = {int(number) for title in titles for number in _PIECE_RE.findall(title)}
    numbers = [
        int(number)
        for _, text in _called(root, path, tags, lone=True)
        for number in _PIECE_RE.findall(text)
    ]
    numbers.append(tag_int(tags, "disc") or 0)
    return any(number >= 2 and number not in own for number in numbers)


def _album(tags: Mapping[str, str]) -> tuple[str, ...]:
    return name_words(_PART_NUMBER_RE.sub(lambda found: found[1] or " ", tags.get("album", "")))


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
    keys = [(disc, found[column]) for disc, found in zip(discs, numbers, strict=True)]
    # A first number that repeats may be the disc, or the book's own, before
    # the chapter's.
    if not plain and len(set(keys)) < len(keys) and all(len(found) > 1 for found in numbers):
        first = [found[0] for found in numbers]
        if len(set(first)) == 1 or (in_folders and first == discs):
            second = [(disc, found[1]) for disc, found in zip(discs, numbers, strict=True)]
        else:
            second = [] if in_folders else [(found[0], found[1]) for found in numbers]
        if len(set(second)) == len(files):
            keys = second
    return dict(zip(files, keys, strict=True))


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


def _totals(tags: Mapping[str, str], number: str) -> set[int]:
    """Every ``40`` of ``3/40`` and of the total's own tag."""

    _, _, after = tags.get(number, "").partition("/")
    return {total for total in (leading_int(after), tag_int(tags, f"{number}_total")) if total}


def _unmet_total(
    root: Path,
    files: Sequence[Path],
    tags: Tags,
    numbering: Numbering,
    titles: Sequence[str],
    *,
    alike: bool,
) -> str | None:
    """The first count of tracks, discs or parts the download states and lacks."""

    keys = list(numbering.values())
    discs = len({disc for disc, _ in keys if disc}) or 1
    runs_on = len({track for _, track in keys}) == len(keys)
    for path in files:
        stated = tags[path]
        if short := [total for total in _totals(stated, "disc") if discs < total]:
            return f"it states {max(short)} discs, but has {discs}"
        scopes = [[key for key in keys if key[0] == numbering[path][0]]]
        # The total is of the disc, or of the book where the numbers run on.
        if runs_on:
            scopes.append(keys)
        held = {sum(track != 0 for _, track in scope) for scope in scopes}
        # A track 0 named apart, such as opening credits, fills no chapter's place.
        if alike:
            held |= {len(scope) for scope in scopes}
        for total in sorted(_totals(stated, "track")):
            if total not in held:
                unit = "track" if total == 1 else "tracks"
                return f"it states {total} {unit}, but has {len(files)}"
    return _missing_part(root, files, tags, numbering, titles)


def _missing_part(
    root: Path, files: Sequence[Path], tags: Tags, numbering: Numbering, titles: Sequence[str]
) -> str | None:
    """The first ``n of N`` one source (see :func:`_called`) states and does
    not have whole."""

    #: ``(path, (source, which count in it), word, number, total, disc)``.
    stated: list[tuple[Path, tuple[str, int], str, int, int, int]] = []

    def read(path: Path, source: str, text: str, disc: int = 0) -> None:
        # An identifier's letters and digits are no count.
        for place, (word, number, total) in enumerate(_OF_RE.findall(ASIN_RE.sub(" ", text))):
            counted = word.casefold()
            counted = {"disk": "disc", "cd": "disc", "pt": "part"}.get(counted, counted)
            stated.append((path, (source, place), counted, int(number), int(total), disc))

    for path in files:
        for source, text in _called(root, path, tags[path], lone=len(files) == 1):
            read(path, source, text, numbering[path][0] if source == "file" else 0)

    # A count after "book" or "volume" is the series' where every file states
    # the same one; where it differs from file to file it numbers the parts.
    # A word of the edition's own title, as in ``The Jungle Book``, says neither;
    # one in a subtitle's series label is no word of the title.
    own = (name_words(_SERIES_LABEL_RE.sub(" ", title)) for title in titles)
    series = {"book", "books", "bk", "vol", "volume"}.difference(*own)
    told: dict[tuple[str, int], dict[Path, set[tuple[str, int, int]]]] = {}
    for path, where, counted, number, total, _ in stated:
        if counted in series:
            told.setdefault(where, {}).setdefault(path, set()).add((counted, number, total))
    constant = {
        where
        for where, by_path in told.items()
        if len(by_path) == len(files) and len(set(map(frozenset, by_path.values()))) == 1
    }

    #: ``(source, which count in it, what is counted, N)`` to each disc's numbers.
    found: dict[tuple[tuple[str, int], str, int], dict[int, set[int]]] = {}
    for _, where, counted, number, total, disc in stated:
        if (counted in series and where in constant) or not 0 < number <= total:
            continue
        found.setdefault((where, counted, total), {}).setdefault(disc, set()).add(number)
    for (*_, total), discs in found.items():
        # Discs that share a number each count from 1; else they run on.
        every = set().union(*discs.values())
        runs_on = sum(map(len, discs.values())) == len(every)
        for numbers in [every] if runs_on else discs.values():
            if missing := next((n for n in range(1, total + 1) if n not in numbers), None):
                return f"part {missing} of {total} is missing"
    return None


def _length_doubt(seconds: float, expected: float) -> str | None:
    """What a length outside 90 to 110 % of ``expected`` may mean."""

    if seconds * 10 < expected * 9:
        return "it may be abridged or incomplete"
    if seconds * 10 > expected * 11:
        return "it may be another recording or hold more than this book"
    return None


def _runtime_refusal(seconds: float, runtime_minutes: int | None) -> str | None:
    """Why the files' length is not the edition's; None too when that is unknown."""

    if not runtime_minutes:
        return None
    expected = runtime_minutes * 60
    doubt = _length_doubt(seconds, expected)
    if doubt is None:
        return None
    return f"it runs {_duration(seconds)}, the book {_duration(expected)}; {doubt}"


def _duration(seconds: float) -> str:
    hours, minutes = divmod(int(seconds // 60), 60)
    return f"{hours} h {minutes} min" if hours else f"{minutes} min"


def _total_seconds(files: Sequence[Path], facts: Mapping[Path, MediaFacts]) -> float | None:
    """How long the files run together; None unless each one's length is read."""

    durations = [facts[path].duration_seconds for path in files if path in facts]
    if len(durations) != len(files) or any(duration <= 0 for duration in durations):
        return None
    return sum(durations)


def _runtime_agrees(
    files: Sequence[Path], facts: Mapping[Path, MediaFacts], runtime_minutes: int | None
) -> bool:
    seconds = _total_seconds(files, facts)
    if not runtime_minutes or seconds is None:
        return False
    return _runtime_refusal(seconds, runtime_minutes) is None


def _other_recording(
    probed: Sequence[MediaFacts],
    seconds: float | None,
    runtime_minutes: int | None,
    own: frozenset[str],
    in_library: Callable[[str], bool],
) -> str | None:
    for facts in probed:
        asin = tag_asin(dict(facts.tags))
        if asin is None or asin in own:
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


def _other_language(probed: Sequence[MediaFacts], edition: str) -> str | None:
    stated: set[Language] = set()
    for facts in probed:
        tracks = {
            language
            for track in facts.audio
            if (language := original_language(track.language)) is not None
        }
        if tracks:
            stated |= tracks
        elif (tag := original_language(dict(facts.tags).get("language", ""))) is not None:
            stated.add(tag)
    wanted = original_language(edition)
    if len(stated) != 1 or wanted is None or wanted in stated:
        return None
    return f"it is in {stated.pop()}"


def _without(words: tuple[str, ...], title: tuple[str, ...]) -> tuple[str, ...]:
    for start in range(len(words) - len(title) + 1):
        if title and words[start : start + len(title)] == title:
            return words[:start] + words[start + len(title) :]
    return words


def _says_abridged(probed: Sequence[MediaFacts], titles: Sequence[str]) -> bool:
    """Whether a tag says abridged in words that are not the edition's title."""

    own = sorted(map(name_words, titles), key=len, reverse=True)
    for facts in probed:
        for name, value in facts.tags:
            if name not in ("album", "title"):
                continue
            words = name_words(_UNABRIDGED_RE.sub(" ", value))
            for title in own:
                words = _without(words, title)
            if "abridged" in words:
                return True
    return False
