"""Upstream's custom-format specification vocabulary, both directions.

The compatibility work reads these tables twice over: the importers translate an
upstream database *into* native typed specifications (ADR-0022 Decision 1), and
the slice 2.5 surfaces translate a submitted document in and a stored format back
out (ADR-0028 Decision 8). They are one vocabulary, so they live here rather than
once per direction — a second copy in the opposite direction is exactly how the
two would drift apart while both looked right.

Two asymmetries are deliberate:

- ``upstream_value`` is partial in the other direction only where the id space
  is: the parser has languages upstream does not number, so a format naming one
  cannot be answered as an upstream ``LanguageSpecification`` and the caller
  refuses rather than answering a wrong id.
- upstream numbers its sources differently per application, so every source
  conversion is per-surface. Nothing here is valid on the surface it was not
  asked about.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, cast

from solarr.policy.formats import Specification, SpecificationKind, specification
from solarr_parser import Language

__all__ = [
    "IMPLEMENTATIONS",
    "INVALID_VALUE",
    "KINDS",
    "LANGUAGE_IDS",
    "NATIVE_ONLY",
    "UNKNOWN_IMPLEMENTATION",
    "UNMAPPABLE_VALUE",
    "UNNUMBERED_VALUE",
    "ExportedSpecification",
    "ReadSpecification",
    "field_values",
    "native_parameters",
    "read_specification",
    "upstream_fields",
    "write_specification",
]

# Upstream specification implementations with an exact counterpart here.
# Anything absent is reported by an importer and refused by a surface rather
# than guessed at.
KINDS: Mapping[str, SpecificationKind] = {
    "ReleaseTitleSpecification": SpecificationKind.RELEASE_TITLE,
    "ReleaseGroupSpecification": SpecificationKind.RELEASE_GROUP,
    "EditionSpecification": SpecificationKind.EDITION,
    "LanguageSpecification": SpecificationKind.LANGUAGE,
    "ResolutionSpecification": SpecificationKind.RESOLUTION,
    "SourceSpecification": SpecificationKind.SOURCE,
    "QualityModifierSpecification": SpecificationKind.QUALITY_MODIFIER,
    "SizeSpecification": SpecificationKind.SIZE,
}
IMPLEMENTATIONS: Mapping[SpecificationKind, str] = {
    kind: implementation for implementation, kind in KINDS.items()
}

# Upstream language ids, as far as the parser has a language for them.
LANGUAGE_IDS: Mapping[int, Language] = {
    1: Language.ENGLISH,
    2: Language.FRENCH,
    3: Language.SPANISH,
    4: Language.GERMAN,
    5: Language.ITALIAN,
    6: Language.DANISH,
    7: Language.DUTCH,
    8: Language.JAPANESE,
    9: Language.ICELANDIC,
    10: Language.CHINESE,
    11: Language.RUSSIAN,
    12: Language.POLISH,
    13: Language.VIETNAMESE,
    14: Language.SWEDISH,
    15: Language.NORWEGIAN,
    16: Language.FINNISH,
    17: Language.TURKISH,
    18: Language.PORTUGUESE,
    19: Language.FLEMISH,
    20: Language.GREEK,
    21: Language.KOREAN,
    22: Language.HUNGARIAN,
    23: Language.HEBREW,
    24: Language.LITHUANIAN,
    25: Language.CZECH,
    26: Language.ARABIC,
    27: Language.HINDI,
    28: Language.BULGARIAN,
}

# Upstream resolution ids are the line counts themselves, except that 0 means
# "unknown" on both sides.
RESOLUTIONS = frozenset({0, 360, 480, 540, 576, 720, 1080, 2160})

# The two applications number their source enum differently, which is the
# clearest argument available for not letting either numbering into core.
SOURCE_IDS: Mapping[str, Mapping[int, str]] = {
    "radarr": {
        1: "cam",
        2: "telesync",
        3: "telecine",
        4: "workprint",
        5: "dvd",
        6: "tv",
        7: "webdl",
        8: "bluray",
        9: "webrip",
    },
    "sonarr": {
        1: "tv",
        2: "tv",
        3: "webdl",
        4: "webrip",
        5: "dvd",
        6: "bluray",
        7: "bluray",
    },
}

MODIFIER_IDS: Mapping[int, str] = {
    0: "none",
    1: "regional",
    2: "screener",
    3: "rawhd",
    4: "brdisk",
    5: "remux",
}

GIBIBYTE = 1024**3


def native_parameters(
    surface: str, kind: SpecificationKind, values: Mapping[str, object]
) -> Mapping[str, str] | None:
    """The native parameters an upstream specification's values state.

    ``None`` means the values carry something this host cannot map — an unknown
    language id, a resolution upstream has and the parser does not, a blank
    pattern. The caller decides what that means: an importer reports it and
    keeps going, a transport write refuses.
    """

    raw = values.get("value")
    identifier = _identifier(raw)
    match kind:
        case (
            SpecificationKind.RELEASE_TITLE
            | SpecificationKind.RELEASE_GROUP
            | SpecificationKind.EDITION
        ):
            pattern = raw if isinstance(raw, str) else ""
            return {"pattern": pattern} if pattern else None
        case SpecificationKind.LANGUAGE:
            language = LANGUAGE_IDS.get(identifier) if identifier is not None else None
            return {"language": language.value} if language is not None else None
        case SpecificationKind.RESOLUTION:
            if identifier is None or identifier not in RESOLUTIONS:
                return None
            return {"resolution": str(identifier)}
        case SpecificationKind.SOURCE:
            mapped = SOURCE_IDS[surface].get(identifier) if identifier is not None else None
            return {"source": mapped} if mapped is not None else None
        case SpecificationKind.QUALITY_MODIFIER:
            modifier = MODIFIER_IDS.get(identifier) if identifier is not None else None
            return {"modifier": modifier} if modifier is not None else None
        case SpecificationKind.SIZE:
            minimum = values.get("min")
            maximum = values.get("max")
            if not isinstance(minimum, (int, float)) or not isinstance(maximum, (int, float)):
                return None
            # Upstream states the range in gibibytes; the specification is in
            # bytes, because a release's size is.
            return {
                "minimum": str(int(minimum * GIBIBYTE)),
                "maximum": str(int(maximum * GIBIBYTE)),
            }
        case SpecificationKind.SUBTITLE_LANGUAGE:
            # Native only: no upstream implementation reads into it.
            return None


def upstream_fields(surface: str, item: Specification) -> list[dict[str, Any]] | None:
    """One specification's upstream ``fields``, or ``None`` if it has no id space.

    The inverse of :func:`native_parameters`, and partial in the same places: a
    language or a source upstream does not number on this surface cannot be
    answered as one, so the format that names it is not answerable here.
    """

    parameters = item.parameters()
    match item.kind:
        case (
            SpecificationKind.RELEASE_TITLE
            | SpecificationKind.RELEASE_GROUP
            | SpecificationKind.EDITION
        ):
            return [{"name": "value", "value": parameters["pattern"]}]
        case SpecificationKind.LANGUAGE:
            identifier = _first(LANGUAGE_IDS, Language(parameters["language"]))
            return None if identifier is None else [{"name": "value", "value": identifier}]
        case SpecificationKind.RESOLUTION:
            return [{"name": "value", "value": int(parameters["resolution"])}]
        case SpecificationKind.SOURCE:
            identifier = _first(SOURCE_IDS[surface], parameters["source"])
            return None if identifier is None else [{"name": "value", "value": identifier}]
        case SpecificationKind.QUALITY_MODIFIER:
            identifier = _first(MODIFIER_IDS, parameters["modifier"])
            return None if identifier is None else [{"name": "value", "value": identifier}]
        case SpecificationKind.SIZE:
            return [
                {"name": "min", "value": int(parameters["minimum"]) / GIBIBYTE},
                {"name": "max", "value": int(parameters["maximum"]) / GIBIBYTE},
            ]
        case SpecificationKind.SUBTITLE_LANGUAGE:
            return None


def _identifier(candidate: object) -> int | None:
    if isinstance(candidate, bool):
        return None
    if isinstance(candidate, int):
        return candidate
    if isinstance(candidate, float) and candidate.is_integer():
        return int(candidate)
    if isinstance(candidate, str):
        try:
            return int(candidate)
        except ValueError:
            return None
    return None


def _first[T](table: Mapping[int, T], wanted: T) -> int | None:
    """The lowest id that means ``wanted``.

    Sonarr maps two of its source ids onto one parser source (1 and 2 are both
    television), so the reverse is a choice rather than a bijection. The lowest
    is taken because it is the one upstream's own resource uses for the plain
    case; the other is its raw-capture variant, which the modifier already
    carries.
    """

    return next(
        (identifier for identifier, value in sorted(table.items()) if value == wanted), None
    )


#: Why one specification did not translate, as a token rather than a sentence.
#:
#: Four facts, kept apart because they lead to different advice. A reader whose
#: guide names an implementation this host has never heard of has nothing to
#: fix; one whose language id is simply outside the parser's table might. The
#: token is what a client renders in its own reader's language — a host that
#: composed the sentence would be dictating English into every UI that ever
#: reads this, which is precisely what a translated interface cannot accept.
UNKNOWN_IMPLEMENTATION = "unknown-implementation"
UNMAPPABLE_VALUE = "unmappable-value"
INVALID_VALUE = "invalid-value"
UNNUMBERED_VALUE = "unnumbered-value"
#: Export only: a native condition upstream has no implementation for at all
#: (the subtitle language, ADR-0074).
NATIVE_ONLY = "native-only"


@dataclass(frozen=True, slots=True)
class ReadSpecification:
    """One upstream specification read into a native one, or why it was not.

    Exactly one side is filled. A caller that must answer synchronously turns
    the failure into a refusal; a caller translating a document keeps going and
    puts it in a report. Both get the same verdict for the same input, which is
    the point of deciding it here instead of at each call site.

    Two spellings of the failure travel together on purpose. ``reason`` is the
    stable token a client renders in its own words. ``note`` is this host's own
    sentence, which the database importer's report has already written into
    logs people read, so it is kept rather than recomposed.
    """

    specification: Specification | None
    note: str
    #: One of the four tokens above; empty when the read succeeded.
    reason: str = ""
    #: The upstream implementation this concerns, echoed for a report that has
    #: to say which condition it lost.
    implementation: str = ""


@dataclass(frozen=True, slots=True)
class ExportedSpecification:
    """One stored specification written back out, or why it could not be."""

    fields: list[dict[str, Any]] | None
    note: str
    reason: str = ""
    implementation: str = ""


def field_values(entry: Mapping[str, object]) -> Mapping[str, object]:
    """One specification's ``fields``, flattened to the values they carry.

    Both serializations upstream produces are real inputs: a list of
    ``{name, value}`` objects, which is what its own API and database emit, and
    the bare value bag many published guide documents carry instead. Neither is
    more correct than the other and a document is not worth refusing over which
    one it chose.
    """

    raw = entry.get("fields")
    if not isinstance(raw, Sequence) or isinstance(raw, (str, bytes)):
        return cast("Mapping[str, object]", raw) if isinstance(raw, Mapping) else {}
    values: dict[str, object] = {}
    for item in cast("Sequence[object]", raw):
        if not isinstance(item, Mapping):
            continue
        field = cast("Mapping[str, object]", item)
        name = field.get("name")
        if isinstance(name, str) and name:
            values[name] = field.get("value")
    return values


def read_specification(
    surface: str,
    implementation: str,
    values: Mapping[str, object],
    *,
    negate: bool = False,
    required: bool = False,
    label: str = "",
) -> ReadSpecification:
    """Read one upstream specification, or say in words why it cannot be read.

    Three things can go wrong and they are different facts, so they read
    differently: the implementation has no counterpart here at all, it has one
    but names a value this host cannot map, or it maps and the native model
    refuses what it produced.
    """

    named = implementation or "an unnamed specification"
    # The name this surface gives a condition nobody labeled: reading
    # it back is no label, so a format read and written back is unchanged.
    if label == implementation:
        label = ""
    kind = KINDS.get(implementation)
    if kind is None:
        return ReadSpecification(
            None, f"{named} has no equivalent here", UNKNOWN_IMPLEMENTATION, named
        )
    parameters = native_parameters(surface, kind, values)
    if parameters is None:
        return ReadSpecification(
            None, f"{named} carries a value this host cannot map", UNMAPPABLE_VALUE, named
        )
    try:
        return ReadSpecification(
            specification(kind, parameters, negate=negate, required=required, label=label),
            "",
            implementation=named,
        )
    except ValueError as error:
        return ReadSpecification(None, f"{named}: {error}", INVALID_VALUE, named)


def write_specification(surface: str, item: Specification) -> ExportedSpecification:
    """Write one stored specification back out, or say why it cannot be.

    The id spaces are partial in this direction — a parser language upstream
    does not number, a source this surface has no id for — and a specification
    that cannot be written is never written as one with no fields. That would
    read as "matches everything", which is the opposite of what it says. A
    native-only kind has no upstream implementation to write at all.
    """

    implementation = IMPLEMENTATIONS.get(item.kind)
    if implementation is None:
        # Named by the native kind, the only name it has.
        return ExportedSpecification(
            None,
            f"{item.kind.value} has no upstream counterpart",
            NATIVE_ONLY,
            item.kind.value,
        )
    fields = upstream_fields(surface, item)
    if fields is None:
        return ExportedSpecification(
            None,
            f"{implementation} names a value this surface cannot express",
            UNNUMBERED_VALUE,
            implementation,
        )
    return ExportedSpecification(fields, "", implementation=implementation)
