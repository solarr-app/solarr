"""Public parsing functions.

All functions are pure: no IO, no globals, no clock. Signatures are the
package's stable contract (ADR-0001, amended by ADR-0010).

This module is the facade: it owns each function's signature and contract
documentation, and composes public functions out of one another. Parsing rules
and their patterns live in the private modules it delegates to.
"""

from __future__ import annotations

from ._ids import normalize_imdb_id as _normalize_imdb_id
from ._interpretations import is_possible_special as _is_possible_special
from ._interpretations import parse_candidates as _parse_candidates
from ._language import parse_basic_subtitle as _parse_basic_subtitle
from ._language import parse_languages as _parse_languages
from ._language import parse_subtitle_info as _parse_subtitle_info
from ._path_candidates import (
    parse_path_candidates as _parse_path_candidates,
)
from ._quality import parse_quality as _parse_quality
from ._release_group import parse_release_group as _parse_release_group
from ._scene import scene_name as _scene_name
from ._season_title import parse_season_title as _parse_season_title
from ._title import normalize_episode_title as _normalize_episode_title
from ._title import normalize_title as _normalize_title
from .types import (
    InterpretationShape,
    Language,
    ParsedRelease,
    Quality,
    SubtitleInfo,
    TitleContext,
)

__all__ = [
    "InterpretationShape",
    "TitleContext",
    "is_possible_special_episode",
    "is_scene_name",
    "normalize_episode_title",
    "normalize_imdb_id",
    "normalize_title",
    "parse",
    "parse_basic_subtitle",
    "parse_candidates",
    "parse_languages",
    "parse_path",
    "parse_path_candidates",
    "parse_quality",
    "parse_release_group",
    "parse_scene_name",
    "parse_season_title",
    "parse_series_name",
    "parse_subtitle_info",
    "parse_subtitle_language",
]


def parse_candidates(
    release_title: str, *, context: TitleContext | None = None
) -> tuple[ParsedRelease, ...]:
    """Parse a release name into every justified interpretation.

    Results are immutable, structurally deduplicated and ordered with the
    primary interpretation first. Only position zero carries ranking meaning;
    the tail is not a confidence scale. Returns ``()`` when the input is not a
    recognizable release name (garbage, bare hashes, sample files) and never
    raises on malformed string data.

    ``context`` describes **one** library target (ADR-0011). It may protect
    that target's title text, add a title-anchored interpretation, or reorder
    interpretations it claims, but it never removes an interpretation neutral
    parsing produces. Omitting it and passing ``None`` are identical, and a
    context whose title group the name does not state gives exactly the
    neutral result. A caller weighing several targets calls once per target
    and keeps the target association outside the parser.

    An unusable context (blank canonical title, unknown shape) is a
    programming error and raises; malformed *release names* never do.
    """
    return _parse_candidates(release_title, context)


def parse(release_title: str, *, context: TitleContext | None = None) -> ParsedRelease | None:
    """Parse a release name into its primary :class:`ParsedRelease`.

    Returns ``None`` when the input is not recognizable as a release name
    (garbage, bare hashes, sample files) — matching upstream null semantics.
    Never raises on malformed string data: every release shape the corpus
    states is implemented, so there is no deferral arm left.

    Reads films and episodes together. A caller that knows which it holds uses
    ``tv_parser``, ``movie_parser`` or ``audiobook_parser`` instead.

    This is the common-caller compatibility projection of
    :func:`parse_candidates`: it returns exactly that function's first value,
    or ``None`` for an empty candidate tuple. Whole-library intake should use
    the candidate function so it can resolve ambiguity against library facts.
    """
    candidates = parse_candidates(release_title, context=context)
    return candidates[0] if candidates else None


def parse_path_candidates(
    path: str, *, context: TitleContext | None = None
) -> tuple[ParsedRelease, ...]:
    """Parse a file path into every justified interpretation.

    The file name is read against its containing folder, so names that state
    only half the numbering (``…/Season 2/E05-06 - Episode Title``) resolve.
    Windows and POSIX separators are accepted. The path is only a string: this
    function performs no filesystem IO.

    Folder facts are composed through the named rules in ADR-0006 rather than
    by concatenating folder and filename. Results have the same deterministic,
    deduplicated, primary-first and monotonic-context contract as
    :func:`parse_candidates`. Unrecognizable input returns ``()``.
    """
    return _parse_path_candidates(path, context)


def parse_path(path: str, *, context: TitleContext | None = None) -> ParsedRelease | None:
    """Parse a file path, using the containing folder as context.

    Same null and totality contract as :func:`parse`, but the file name is read
    against the folder it sits in, so names that state only half the numbering
    resolve (ADR-0006). Accepts Windows and POSIX separators and performs no
    filesystem IO.

    This returns exactly the first value from :func:`parse_path_candidates`,
    or ``None`` for an empty candidate tuple.
    """
    candidates = parse_path_candidates(path, context=context)
    return candidates[0] if candidates else None


def parse_season_title(release_title: str) -> ParsedRelease | None:
    """Read a release named only by a season's own title, with no numbering
    (``[Group] Series Title Curse (BD 1080p)``), as upstream's
    ``ParseSeasonTitle`` does.

    The result is a whole-season pack whose ``episodes`` state
    ``is_full_season`` and ``is_season_title`` with no season or episode
    numbers; ``title`` is the name with every bracketed group removed. Which
    series and season the title names is the caller's to decide from its own
    season-scoped titles. Returns ``None`` for an extra (``OVA``, ``Special``,
    ``NCOP``, ``NCED``) and when removing the bracketed groups leaves a
    bracket or nothing.

    Not a candidate of :func:`parse_candidates`: almost any name reads this
    way, so a caller asks for it only when that function returns ``()`` for a
    release name, as upstream's download decisions do. Never raises on
    malformed string data.
    """
    return _parse_season_title(release_title)


def parse_quality(title: str) -> Quality:
    """Parse quality (source/resolution/modifier/revision) from a release name.

    Always returns a :class:`Quality`; unparsable input yields the unknown
    quality, never ``None``.
    """
    return _parse_quality(title)


def parse_languages(title: str) -> tuple[Language, ...]:
    """Parse audio languages from a release name.

    Returns ``(Language.UNKNOWN,)`` when nothing is detected.
    """
    return _parse_languages(title)


def parse_subtitle_info(file_name: str) -> SubtitleInfo | None:
    """Parse a subtitle file name into language, embedded title, and tags.

    Returns ``None`` when the name has no subtitle decorations at all.
    """
    return _parse_subtitle_info(file_name)


def parse_basic_subtitle(file_name: str) -> SubtitleInfo:
    """The language and tags a subtitle file name states, as upstream reads
    a subtitle it imports beside a video (``ParseBasicSubtitle``).

    Total, unlike :func:`parse_subtitle_info`: any file name and any
    extension; a name stating nothing is ``Language.UNKNOWN`` with no tags.
    ``title`` is always None.
    """
    return _parse_basic_subtitle(file_name)


def parse_subtitle_language(file_name: str) -> Language | None:
    """Convenience wrapper: just the language from :func:`parse_subtitle_info`."""
    info = parse_subtitle_info(file_name)
    return None if info is None else info.language


def parse_release_group(title: str) -> str | None:
    """Extract the release group, or ``None`` when the name has none."""
    return _parse_release_group(title)


def parse_series_name(name: str) -> str:
    """The series matching key for an arbitrary name.

    Total: every input yields a string. A name that :func:`parse` recognizes
    contributes its ``normalized_title``; anything else — a folder name, a
    search result, a user query — is cleaned as-is (ADR-0004).
    """
    release = parse(name)
    if release is None or not release.normalized_title:
        return _normalize_title(name)
    return release.normalized_title


def parse_scene_name(title: str) -> str | None:
    """The scene name inside ``title``, or ``None`` when it is not one.

    A scene name states a title, a numbering marker, quality and a signing
    group, separator-delimited with no spaces. Decorations a delivery added —
    a container/``.nzb`` extension, a trailing underscore, full-width brackets
    — are removed from the returned name (ADR-0007).
    """
    return _scene_name(title)


def is_scene_name(title: str) -> bool:
    """Whether ``title`` is named to scene conventions, so it can be trusted
    verbatim rather than as a user-renamed file."""
    return _scene_name(title) is not None


def is_possible_special_episode(title: str) -> bool:
    """Whether ``title`` may name a special rather than a numbered episode.

    Deliberately a *possibility*, not a verdict: a special has no reliable
    numbering, so a consumer answers it by searching episode titles. Two
    signals say so — the ``E00`` slot upstream reserves for specials, and the
    word "special" stated by the release but not part of the series title
    (``Big.Special.Show.S05…`` is a series called that, not a special).
    """
    release = parse(title)
    return release is not None and _is_possible_special(release)


def normalize_title(title: str) -> str:
    """Normalize a series/movie title into a matching key
    (lowercase, separators and common words removed).

    A common word (a/an/the/and/or/of) is only dropped when it sits strictly
    *inside* the title, bounded by separators on both sides — one at the start
    or end survives (``Parler à`` → ``parlera``), and one glued to a
    neighbouring word was never a standalone token (``theword`` stays
    ``theword``).
    """
    return _normalize_title(title)


def normalize_episode_title(title: str) -> str:
    """Normalize an episode title for comparison (lighter than
    :func:`normalize_title`; keeps word boundaries).

    A bare episode title is lowercased with punctuation folded to spaces. A
    full release name has its episode-title span (between the numbering marker
    and the quality tokens) extracted first.
    """
    return _normalize_episode_title(title)


def normalize_imdb_id(imdb_id: str) -> str | None:
    """Normalize an IMDb id to ``tt``-prefixed 7+ digit form
    (``123`` → ``tt0000123``); ``None`` if not an IMDb id."""
    return _normalize_imdb_id(imdb_id)
