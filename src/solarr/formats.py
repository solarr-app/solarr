"""Custom formats: typed specifications and score arithmetic (ADR-0022 D1).

The arithmetic is upstream's, because imported TRaSH-guide scores are only
meaningful if it is: a release's score is the sum of the profile's scores for
every matching format, negative scores are a veto by degree rather than a hard
block, and a profile's minimum score is a floor on the total.

The representation is not upstream's. A specification is a typed immutable
value that evaluates against a :class:`ReleaseContext`; the untyped
parameter mapping exists only at the two edges that need one, storage and
transport, and never in the decision path.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from enum import StrEnum
from functools import lru_cache
from typing import ClassVar, Protocol

from solarr.media.reader import (
    DEFAULT_VIDEO_READER,
    ReleaseReading,
    require_video_detail,
    video_detail,
)
from solarr_parser import Language, Modifier, ParsedRelease, Resolution, Source

__all__ = [
    "DEFAULT_VIDEO_KINDS",
    "CustomFormat",
    "EditionSpecification",
    "FormatVerdict",
    "LanguageSpecification",
    "QualityModifierSpecification",
    "ReleaseContext",
    "ReleaseGroupSpecification",
    "ReleaseTitleSpecification",
    "ResolutionSpecification",
    "SizeSpecification",
    "SourceSpecification",
    "Specification",
    "SpecificationKind",
    "SpecificationVerdict",
    "SubtitleLanguageSpecification",
    "evaluate",
    "format_score",
    "names_language",
    "original_language",
    "specification",
]


class SpecificationKind(StrEnum):
    """The attribute a specification tests.

    Also the OR grouping: several specifications of one kind on one format are
    alternatives, and the kinds are then required together.
    """

    RELEASE_TITLE = "release-title"
    RELEASE_GROUP = "release-group"
    EDITION = "edition"
    LANGUAGE = "language"
    SOURCE = "source"
    RESOLUTION = "resolution"
    QUALITY_MODIFIER = "quality-modifier"
    SIZE = "size"
    # Native only: upstream has no subtitle condition (ADR-0074).
    SUBTITLE_LANGUAGE = "subtitle-language"


@dataclass(frozen=True, slots=True, init=False)
class ReleaseContext:
    """What a specification may look at.

    An opaque :class:`~solarr.media.ReleaseReading` plus the facts the parse
    cannot carry. Not a :class:`~solarr_plugin_api.Release`: a stored file has
    the same attributes and no release behind it, which is what lets the
    upgrade loop grade what is already on disk with this same policy.
    """

    reading: ReleaseReading
    size: int | None = None
    #: The original language of the title the release is judged for; None when
    #: there is no such title or its language is not known.
    original_language: Language | None = None

    def __init__(
        self,
        reading: ReleaseReading | ParsedRelease,
        size: int | None = None,
        original_language: Language | None = None,
    ) -> None:
        resolved = (
            reading if isinstance(reading, ReleaseReading) else DEFAULT_VIDEO_READER.wrap(reading)
        )
        object.__setattr__(self, "reading", resolved)
        object.__setattr__(self, "size", size)
        object.__setattr__(self, "original_language", original_language)

    @property
    def interpretation(self) -> ParsedRelease:
        """Typed video-module accessor over ``reading.detail``."""

        return require_video_detail(self.reading)

    @property
    def languages(self) -> tuple[Language, ...]:
        """The audio languages the release is judged by (ADR-0084).

        Those its name states, or its title's original language when it states
        none, as upstream's ``AggregateLanguages``: a name says which language
        it is in only when that is not the obvious one.
        """

        if self.original_language is None or names_language(self.reading):
            return self.reading.languages
        return (self.original_language,)


def names_language(reading: ReleaseReading | ParsedRelease) -> bool:
    """Whether a release name states any audio language."""

    return any(language is not Language.UNKNOWN for language in reading.languages)


def original_language(stated: str) -> Language | None:
    """The language a metadata provider's ``original_language`` states.

    Providers state an ISO 639 code (TMDB, TVDB) or the English name (TVmaze).
    None when it is empty or a language the parser does not know.
    """

    name = stated.strip().casefold()
    if name in (Language.UNKNOWN, Language.ORIGINAL):
        return None
    try:
        return Language(name)
    except ValueError:
        return Language.from_iso639(name)


class Specification(Protocol):
    """One test over a release, optionally negated and optionally required."""

    kind: ClassVar[SpecificationKind]
    video_only: ClassVar[bool]

    @property
    def negate(self) -> bool:
        """Whether a match means the release fails this test."""
        ...

    @property
    def required(self) -> bool:
        """Whether this test must pass even when a sibling alternative did."""
        ...

    @property
    def label(self) -> str:
        """What this test is called, if anything named it.

        Nothing decides anything by it: a label is how a user — or the tool that
        wrote the format — refers to one test among several of the same kind
        ("AppleTor" and "Luvmichelle" are both release-group patterns). It is
        carried because a client that reads back what it wrote compares the
        labels, and a format whose labels came back empty would be rewritten on
        every sync (ADR-0028 Decision 12).
        """
        ...

    def parameters(self) -> Mapping[str, str]:
        """The values this specification tests, for storage and transport."""
        ...

    def satisfied_by(self, context: ReleaseContext) -> bool:
        """Whether the release matches, before negation is applied."""
        ...


def _matches(specification: Specification, context: ReleaseContext) -> bool:
    if specification.video_only and video_detail(context.reading) is None:
        return False
    return specification.satisfied_by(context) != specification.negate


def _pattern(value: str, label: str) -> re.Pattern[str]:
    if not value.strip():
        raise ValueError(f"{label} pattern must be non-blank")
    try:
        return _compiled(value)
    except re.error as error:
        raise ValueError(f"invalid {label} pattern: {error}") from None


@lru_cache(maxsize=4096)
def _compiled(value: str) -> re.Pattern[str]:
    """Compile a specification pattern once per process.

    ``re`` keeps only 512 compiled patterns. Imported format sets carry more,
    so scoring a library against them cycled through that cache and recompiled
    every pattern for every file. The patterns are configuration, so
    the bound is far above any format set a person defines; it only stops
    validation of arbitrary submitted patterns from growing it without limit.
    A failed compile raises and is not cached.
    """

    return re.compile(value, re.IGNORECASE)


@dataclass(frozen=True, slots=True)
class ReleaseTitleSpecification:
    pattern: str
    negate: bool = False
    required: bool = False
    label: str = ""

    kind: ClassVar[SpecificationKind] = SpecificationKind.RELEASE_TITLE
    video_only: ClassVar[bool] = False

    def __post_init__(self) -> None:
        _pattern(self.pattern, "release title")

    def parameters(self) -> Mapping[str, str]:
        return {"pattern": self.pattern}

    def satisfied_by(self, context: ReleaseContext) -> bool:
        return (
            _pattern(self.pattern, "release title").search(context.reading.release_title)
            is not None
        )


@dataclass(frozen=True, slots=True)
class ReleaseGroupSpecification:
    pattern: str
    negate: bool = False
    required: bool = False
    label: str = ""

    kind: ClassVar[SpecificationKind] = SpecificationKind.RELEASE_GROUP
    video_only: ClassVar[bool] = False

    def __post_init__(self) -> None:
        _pattern(self.pattern, "release group")

    def parameters(self) -> Mapping[str, str]:
        return {"pattern": self.pattern}

    def satisfied_by(self, context: ReleaseContext) -> bool:
        group = context.reading.release_group
        # An unattributed release does not match any group pattern, not even
        # one that would match the empty string.
        if group is None:
            return False
        return _pattern(self.pattern, "release group").search(group) is not None


@dataclass(frozen=True, slots=True)
class EditionSpecification:
    pattern: str
    negate: bool = False
    required: bool = False
    label: str = ""

    kind: ClassVar[SpecificationKind] = SpecificationKind.EDITION
    video_only: ClassVar[bool] = False

    def __post_init__(self) -> None:
        _pattern(self.pattern, "edition")

    def parameters(self) -> Mapping[str, str]:
        return {"pattern": self.pattern}

    def satisfied_by(self, context: ReleaseContext) -> bool:
        edition = context.reading.edition
        if edition is None:
            return False
        return _pattern(self.pattern, "edition").search(edition) is not None


@dataclass(frozen=True, slots=True)
class LanguageSpecification:
    language: Language
    negate: bool = False
    required: bool = False
    label: str = ""

    kind: ClassVar[SpecificationKind] = SpecificationKind.LANGUAGE
    video_only: ClassVar[bool] = False

    def parameters(self) -> Mapping[str, str]:
        return {"language": self.language.value}

    def satisfied_by(self, context: ReleaseContext) -> bool:
        return self.language in context.languages


_TRUE = "true"
_FALSE = "false"


@dataclass(frozen=True, slots=True)
class SubtitleLanguageSpecification:
    """Whether the release names subtitles in a language (ADR-0074).

    With ``others_only`` the test is the opposite question a profile wants to
    penalise: the release names subtitles, and none of them in this language.
    Subtitles named without a language (``MultiSub``) are not "only others" —
    they may well include it — and a release that names no subtitles at all
    matches neither form.
    """

    language: Language
    others_only: bool = False
    negate: bool = False
    required: bool = False
    label: str = ""

    kind: ClassVar[SpecificationKind] = SpecificationKind.SUBTITLE_LANGUAGE
    video_only: ClassVar[bool] = True

    def parameters(self) -> Mapping[str, str]:
        return {
            "language": self.language.value,
            "others_only": _TRUE if self.others_only else _FALSE,
        }

    def satisfied_by(self, context: ReleaseContext) -> bool:
        parsed = video_detail(context.reading)
        if parsed is None:
            return False
        named = parsed.subtitle_languages
        if not self.others_only:
            return self.language in named
        return bool(named) and self.language not in named and Language.UNKNOWN not in named


@dataclass(frozen=True, slots=True)
class SourceSpecification:
    source: Source
    negate: bool = False
    required: bool = False
    label: str = ""

    kind: ClassVar[SpecificationKind] = SpecificationKind.SOURCE
    video_only: ClassVar[bool] = True

    def parameters(self) -> Mapping[str, str]:
        return {"source": self.source.value}

    def satisfied_by(self, context: ReleaseContext) -> bool:
        parsed = video_detail(context.reading)
        return parsed is not None and parsed.quality.source is self.source


@dataclass(frozen=True, slots=True)
class ResolutionSpecification:
    resolution: Resolution
    negate: bool = False
    required: bool = False
    label: str = ""

    kind: ClassVar[SpecificationKind] = SpecificationKind.RESOLUTION
    video_only: ClassVar[bool] = True

    def parameters(self) -> Mapping[str, str]:
        return {"resolution": str(int(self.resolution))}

    def satisfied_by(self, context: ReleaseContext) -> bool:
        parsed = video_detail(context.reading)
        return parsed is not None and parsed.quality.resolution is self.resolution


@dataclass(frozen=True, slots=True)
class QualityModifierSpecification:
    modifier: Modifier
    negate: bool = False
    required: bool = False
    label: str = ""

    kind: ClassVar[SpecificationKind] = SpecificationKind.QUALITY_MODIFIER
    video_only: ClassVar[bool] = True

    def parameters(self) -> Mapping[str, str]:
        return {"modifier": self.modifier.value}

    def satisfied_by(self, context: ReleaseContext) -> bool:
        parsed = video_detail(context.reading)
        return parsed is not None and parsed.quality.modifier is self.modifier


@dataclass(frozen=True, slots=True)
class SizeSpecification:
    minimum: int
    maximum: int
    negate: bool = False
    required: bool = False
    label: str = ""

    kind: ClassVar[SpecificationKind] = SpecificationKind.SIZE
    video_only: ClassVar[bool] = False

    def __post_init__(self) -> None:
        if self.minimum < 0:
            raise ValueError("size minimum must not be negative")
        if self.maximum < self.minimum:
            raise ValueError("size maximum must not be below the minimum")

    def parameters(self) -> Mapping[str, str]:
        return {"minimum": str(self.minimum), "maximum": str(self.maximum)}

    def satisfied_by(self, context: ReleaseContext) -> bool:
        # An unknown size is not a size in range; a negated range must not turn
        # "we do not know" into "it qualifies".
        if context.size is None:
            return False
        return self.minimum <= context.size <= self.maximum


def _integer(parameters: Mapping[str, str], name: str) -> int:
    value = parameters.get(name)
    if value is None:
        raise ValueError(f"specification parameter is required: {name}")
    try:
        return int(value)
    except ValueError:
        raise ValueError(f"specification parameter must be an integer: {name}") from None


def _flag(parameters: Mapping[str, str], name: str) -> bool:
    value = parameters.get(name, _FALSE)
    if value not in (_TRUE, _FALSE):
        raise ValueError(f"specification parameter must be true or false: {name}")
    return value == _TRUE


def _text(parameters: Mapping[str, str], name: str) -> str:
    value = parameters.get(name)
    if value is None:
        raise ValueError(f"specification parameter is required: {name}")
    return value


def specification(
    kind: SpecificationKind,
    parameters: Mapping[str, str],
    *,
    negate: bool = False,
    required: bool = False,
    label: str = "",
) -> Specification:
    """Build a typed specification from stored or transported parameters."""

    unexpected = set(parameters) - _PARAMETERS[kind]
    if unexpected:
        raise ValueError(f"unexpected {kind.value} parameters: {', '.join(sorted(unexpected))}")
    match kind:
        case SpecificationKind.RELEASE_TITLE:
            return ReleaseTitleSpecification(_text(parameters, "pattern"), negate, required, label)
        case SpecificationKind.RELEASE_GROUP:
            return ReleaseGroupSpecification(_text(parameters, "pattern"), negate, required, label)
        case SpecificationKind.EDITION:
            return EditionSpecification(_text(parameters, "pattern"), negate, required, label)
        case SpecificationKind.LANGUAGE:
            return LanguageSpecification(
                Language(_text(parameters, "language")), negate, required, label
            )
        case SpecificationKind.SOURCE:
            return SourceSpecification(Source(_text(parameters, "source")), negate, required, label)
        case SpecificationKind.RESOLUTION:
            return ResolutionSpecification(
                Resolution(_integer(parameters, "resolution")), negate, required, label
            )
        case SpecificationKind.QUALITY_MODIFIER:
            return QualityModifierSpecification(
                Modifier(_text(parameters, "modifier")), negate, required, label
            )
        case SpecificationKind.SUBTITLE_LANGUAGE:
            return SubtitleLanguageSpecification(
                Language(_text(parameters, "language")),
                _flag(parameters, "others_only"),
                negate,
                required,
                label,
            )
        case SpecificationKind.SIZE:
            return SizeSpecification(
                _integer(parameters, "minimum"),
                _integer(parameters, "maximum"),
                negate,
                required,
                label,
            )


_PARAMETERS: Mapping[SpecificationKind, frozenset[str]] = {
    SpecificationKind.RELEASE_TITLE: frozenset({"pattern"}),
    SpecificationKind.RELEASE_GROUP: frozenset({"pattern"}),
    SpecificationKind.EDITION: frozenset({"pattern"}),
    SpecificationKind.LANGUAGE: frozenset({"language"}),
    SpecificationKind.SOURCE: frozenset({"source"}),
    SpecificationKind.RESOLUTION: frozenset({"resolution"}),
    SpecificationKind.QUALITY_MODIFIER: frozenset({"modifier"}),
    SpecificationKind.SIZE: frozenset({"minimum", "maximum"}),
    SpecificationKind.SUBTITLE_LANGUAGE: frozenset({"language", "others_only"}),
}


DEFAULT_VIDEO_KINDS: frozenset[str] = frozenset({"movie", "tv"})


@dataclass(frozen=True, slots=True)
class CustomFormat:
    """A named test over releases, scored per profile."""

    id: int | None
    key: str
    name: str
    specifications: tuple[Specification, ...]
    enabled: bool = True
    # Whether ``{Custom Formats}`` in a file name lists this format when it
    # matches the file's release (ADR-0050 Decision 9), as upstream's flag.
    include_when_renaming: bool = False
    #: The media kinds (target owners) whose releases the format judges.
    #: Must be explicit and non-empty so new media kinds (e.g. audiobooks)
    #: never silently inherit video rules.
    media_kinds: frozenset[str] = DEFAULT_VIDEO_KINDS

    def __post_init__(self) -> None:
        for value, label in ((self.key, "format key"), (self.name, "format name")):
            if not value.strip():
                raise ValueError(f"custom {label} must be non-blank")
        if not self.specifications:
            raise ValueError(f"custom format {self.key!r} has no specification")
        if not self.media_kinds:
            raise ValueError(f"custom format {self.key!r} must specify at least one media kind")
        if any(not kind.strip() or "," in kind for kind in self.media_kinds):
            raise ValueError(f"custom format {self.key!r} names a malformed media kind")

    def applies_to(self, kind: str) -> bool:
        """Whether releases for targets of ``kind`` are judged by this format."""

        return kind in self.media_kinds

    def overlaps(self, other: CustomFormat) -> bool:
        """Whether some media kind is judged by both formats."""

        return bool(self.media_kinds & other.media_kinds)

    def matches(self, context: ReleaseContext) -> bool:
        """Whether every kind is satisfied, alternatives within a kind OR'd.

        Several specifications of one kind are how a format says "any of these
        release-title patterns"; the kinds are then required together. A
        ``required`` specification must match even when a sibling alternative
        already did, which is what makes it a veto rather than a preference.
        """

        return _verdict(self, context).matched


@dataclass(frozen=True, slots=True)
class SpecificationVerdict:
    """What one test said about one release, negation already applied."""

    specification: Specification
    matched: bool


@dataclass(frozen=True, slots=True)
class FormatVerdict:
    """Whether a format claimed a release, and why.

    The per-specification outcomes are the point: a format that did not match
    is far more useful to a reader when it also says which of its tests was the
    one that refused, and the decision path already computes exactly that on
    its way to a yes or no.
    """

    format: CustomFormat
    matched: bool
    specifications: tuple[SpecificationVerdict, ...]


def _verdict(item: CustomFormat, context: ReleaseContext) -> FormatVerdict:
    outcomes = tuple(
        SpecificationVerdict(entry, _matches(entry, context)) for entry in item.specifications
    )
    matched = _claims((outcome.specification, outcome.matched) for outcome in outcomes)
    return FormatVerdict(item, matched, outcomes)


def _claims(outcomes: Iterable[tuple[Specification, bool]]) -> bool:
    """Whether a format matches: every kind has a match and no required test failed.

    Outcomes are consumed lazily and a failed required test stops early, so
    scoring, which needs only the answer, evaluates no more tests than it must.
    """

    kinds: dict[SpecificationKind, bool] = {}
    for specification, matched in outcomes:
        if specification.required and not matched:
            return False
        kinds[specification.kind] = kinds.get(specification.kind, False) or matched
    return all(kinds.values())


def evaluate(
    formats: tuple[CustomFormat, ...], context: ReleaseContext
) -> tuple[FormatVerdict, ...]:
    """Every format's outcome against one release, disabled formats included.

    Scoring skips a disabled format; explaining one does not. "This format
    matches but is switched off" is what a reader needs to see when a release
    they expected to score did not, so the verdict is computed either way and
    the caller reads :attr:`CustomFormat.enabled` to decide what it means.
    """

    return tuple(_verdict(item, context) for item in formats)


def format_score(
    formats: tuple[CustomFormat, ...],
    scores: Mapping[str, int],
    context: ReleaseContext,
) -> tuple[int, tuple[str, ...]]:
    """The release's total score and the format keys that produced it.

    A disabled format is not evaluated, and a matching format the profile does
    not score contributes nothing while still being reported: "matched but
    worth zero here" is a different fact from "did not match".
    """

    matched: list[str] = []
    total = 0
    for item in formats:
        # Only the answer is needed here, not the per-test explanation
        # ``evaluate`` builds; on a whole library that difference is most of
        # the cost of grading present files.
        if not item.enabled or not _claims(
            (entry, _matches(entry, context)) for entry in item.specifications
        ):
            continue
        matched.append(item.key)
        total += scores.get(item.key, 0)
    return total, tuple(matched)
