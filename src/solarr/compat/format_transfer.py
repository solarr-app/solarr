"""Custom formats in and out as the documents the rest of the ecosystem speaks.

A TRaSH guide, a Sonarr export and a Radarr export are all the same upstream
custom-format document, and a person who has one wants it in their library
without hand-entering forty formats. That is a native capability, so it lives
on the native surface: PLAN.md §Phase 3 requires a UI need the native surface
cannot express to be repaired in that surface rather than hidden in a
frontend-only translation or a compatibility-API call.

Why this is not the compat write path. ``POST /sonarr/api/v3/customformat``
refuses a document it cannot fully express, and it is right to: a client
posting one format is present and synchronous and is about to record the
``201`` as agreement with exactly what it sent. A person importing a forty
format guide is in the opposite situation. Refusing all forty because one of
them tests an indexer flag this host has no concept of is the behaviour
ADR-0022 Decision 1 rules out, so these routes translate into a *report*: what
was stored, and every condition that could not be, named.

The translation itself is not here. ``specifications.py`` owns the vocabulary
in both directions and now owns the report-shaped reading of it too, so the
database importer, the compat write surface and these routes are three callers
of one mapping rather than three copies of it.

This module lives under ``compat/`` for the reason
``test_only_the_compatibility_package_speaks_upstream_vocabulary`` enforces:
what it reads and writes is upstream's document, key for key, and those keys
must not spread into core. The native API in front of it passes the surface
name through opaquely and never spells one, and the report it answers with —
which is the native half — is typed in ``api_models.py`` like every other
native document.

ADR-0022 Decision 1 also decides what a partial translation means: a format
that lost a condition is stored **disabled**. What is left of it is a weaker
test than the one its author wrote — it matches releases the original refused —
and scoring a library with it while the report says a condition was dropped is
exactly the silent weakening the ADR forbids. The document is the user's to
re-enable once they have read what it lost.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from dataclasses import replace as with_fields
from typing import Any, cast

from solarr.formats import DEFAULT_VIDEO_KINDS, CustomFormat, Specification
from solarr.profiles import CustomFormatService, comparable_name, name_slug

from .kernel import SURFACES
from .specifications import (
    IMPLEMENTATIONS,
    field_values,
    read_specification,
    write_specification,
)

__all__ = [
    "ExportedFormat",
    "FormatExport",
    "FormatImport",
    "FormatTranslation",
    "ImportedFormat",
    "SpecificationLoss",
    "TranslatedFormat",
    "export_formats",
    "import_documents",
    "translate_documents",
]

# A surface is required of every caller rather than defaulted: the two
# applications number their sources differently, and a document translated
# against the wrong one is wrong in a way nothing downstream can detect.


@dataclass(frozen=True, slots=True)
class SpecificationLoss:
    """One condition that did not survive a translation, and which failure it was.

    ``reason`` is a stable token rather than a sentence. A client renders it in
    its own reader's language; a host that composed the prose would be
    dictating English into every interface that ever displays this.
    """

    implementation: str
    reason: str


@dataclass(frozen=True, slots=True)
class TranslatedFormat:
    """What one document would become, decided without writing anything.

    This is the whole point of translating separately from storing: a person
    can see what a guide will cost them before it costs them. ``losses`` is
    filled the same way whether or not the format would be stored, because
    "this will import, and here is the condition it will lose" is the answer
    that lets someone back out.
    """

    name: str
    #: The key it would take. Empty only where the document states no name.
    key: str = ""
    #: Whether a format is already stored under that key. Not a failure — the
    #: caller decides whether to replace — but the fact a preview must show.
    conflict: bool = False
    #: What it would be stored as, per ADR-0022 Decision 1: false where a
    #: condition was lost.
    enabled: bool = False
    specifications: tuple[Specification, ...] = ()
    losses: tuple[SpecificationLoss, ...] = ()
    include_when_renaming: bool = False

    @property
    def expressible(self) -> bool:
        """Whether anything at all survived, which is what makes it storable."""

        return bool(self.specifications)


@dataclass(frozen=True, slots=True)
class FormatTranslation:
    """Every document's projected outcome. Nothing here has been written."""

    formats: tuple[TranslatedFormat, ...] = ()


@dataclass(frozen=True, slots=True)
class ImportedFormat:
    """What became of one document, whether or not anything was stored.

    ``losses`` names every condition that did not survive, in the document's
    own order. It is filled on a stored format as readily as on a refused one:
    "stored, and here is what it lost" is the case this whole route exists to
    make sayable.
    """

    name: str
    #: The key it was stored under, or ``""`` where nothing was stored.
    key: str = ""
    stored: bool = False
    #: Whether it overwrote a format already under that key.
    replaced: bool = False
    #: False where a condition was lost (ADR-0022 Decision 1).
    enabled: bool = False
    #: How many conditions were stored, which is not how many were sent.
    specifications: int = 0
    losses: tuple[SpecificationLoss, ...] = ()
    #: Why nothing was stored, as a token; empty where something was.
    refusal: str = ""


@dataclass(frozen=True, slots=True)
class FormatImport:
    """Every document's outcome, and the three counts a reader wants first."""

    formats: tuple[ImportedFormat, ...] = ()

    @property
    def stored(self) -> int:
        return sum(1 for item in self.formats if item.stored)

    @property
    def refused(self) -> int:
        return sum(1 for item in self.formats if not item.stored)

    @property
    def disabled(self) -> int:
        """Stored, but not switched on, because a condition was lost."""

        return sum(1 for item in self.formats if item.stored and not item.enabled)


@dataclass(frozen=True, slots=True)
class ExportedFormat:
    """One stored format written back out, and anything it could not carry."""

    key: str
    name: str
    document: dict[str, Any]
    losses: tuple[SpecificationLoss, ...] = field(default_factory=tuple)


@dataclass(frozen=True, slots=True)
class FormatExport:
    formats: tuple[ExportedFormat, ...] = ()


def _document_name(document: Mapping[str, object]) -> str:
    name = document.get("name")
    return name.strip() if isinstance(name, str) else ""


def _specification_entries(document: Mapping[str, object]) -> Sequence[Mapping[str, object]]:
    raw = document.get("specifications")
    if not isinstance(raw, Sequence) or isinstance(raw, (str, bytes)):
        return ()
    return [
        cast("Mapping[str, object]", item)
        for item in cast("Sequence[object]", raw)
        if isinstance(item, Mapping)
    ]


#: Why a document was not stored, as a token. Distinct from a
#: :class:`SpecificationLoss`, which is about one condition inside a document
#: that was otherwise fine.
NAMELESS = "nameless"
NOTHING_EXPRESSIBLE = "nothing-expressible"
ALREADY_STORED = "already-stored"
REFUSED = "refused"


def translate_documents(
    formats: CustomFormatService,
    surface: str,
    documents: Sequence[Mapping[str, object]],
    media_kinds: frozenset[str] = DEFAULT_VIDEO_KINDS,
) -> FormatTranslation:
    """What these documents would become. Writes nothing.

    Separating this from storing is the point rather than a convenience. A
    person handed a forty-format guide wants to know what it will cost them
    *before* it costs them — which conditions this host cannot express, and
    therefore which formats will arrive switched off — and a route that stores
    as it translates has already spent the decision by the time it reports.

    The conditions come back as native values, so a caller can preview them and
    then write them through the ordinary per-format routes. That is why this
    can be the only translation: the storing path below is the same function
    with a write after it.

    Agreeing with that path takes one deliberate piece of bookkeeping, because
    a batch is not a set of independent documents. Each expressible document
    occupies the key it would take, so a later one sharing that key is
    previewed as the conflict it will be. Without it the preview would answer
    one question two ways — free here, refused at the write — for the ordinary
    case of a file that lists a name twice.

    ``media_kinds`` are the media kinds the formats will judge, every kind when
    empty. Only a stored format judging one of them can be landed on; a
    same-named format of another kind is left alone and the document takes a
    key of its own beside it.
    """

    if surface not in SURFACES:
        raise ValueError(f"unknown surface: {surface!r}")
    resolved_kinds = media_kinds or DEFAULT_VIDEO_KINDS
    stored = formats.list()
    taken = {item.key for item in stored}
    sharing = {item.key for item in stored if item.media_kinds & resolved_kinds}
    # A document names the format it describes, so a stored format of the same
    # name is the one it lands on, whatever key that format was given: one
    # renamed since, or keyed before accents were transliterated. Matching by
    # key alone would preview it as new, and the write would then be refused
    # for repeating a name the library already has.
    named: dict[str, str] = {}
    for item in stored:
        if item.key in sharing:
            named.setdefault(comparable_name(item.name), item.key)
    translated: list[TranslatedFormat] = []
    for document in documents:
        name = _document_name(document)
        if not name:
            translated.append(TranslatedFormat(""))
            continue
        specifications: list[Specification] = []
        losses: list[SpecificationLoss] = []
        for entry in _specification_entries(document):
            implementation = entry.get("implementation")
            label = entry.get("name")
            read = read_specification(
                surface,
                implementation if isinstance(implementation, str) else "",
                field_values(entry),
                negate=entry.get("negate") is True,
                required=entry.get("required") is True,
                label=label if isinstance(label, str) else "",
            )
            if read.specification is None:
                losses.append(SpecificationLoss(read.implementation, read.reason))
                continue
            specifications.append(read.specification)
        key = named.get(comparable_name(name)) or name_slug(name, "custom-format")
        if key in taken and key not in sharing:
            # Held by another kind's format only: a key beside it, not a clash.
            key = _beside(key, taken)
        conflict = key in taken
        # Grown as the storing path grows its own, so a file that collides with
        # itself is previewed the way it will be written: the second of two
        # documents sharing a key conflicts with the first, not with the
        # library as it stood before the batch began. Only an expressible
        # document reserves its key, because only an expressible one is ever
        # stored — reserving on behalf of a format that will be refused would
        # invent a conflict the write does not have.
        if specifications:
            taken.add(key)
            sharing.add(key)
            named.setdefault(comparable_name(name), key)
        translated.append(
            TranslatedFormat(
                name,
                key=key,
                conflict=conflict,
                # ADR-0022 Decision 1, decided here rather than by each caller:
                # a format that lost a condition is a weaker test than the one
                # its author wrote, so it arrives switched off.
                enabled=not losses,
                specifications=tuple(specifications),
                losses=tuple(losses),
                include_when_renaming=document.get("includeCustomFormatWhenRenaming") is True,
            )
        )
    return FormatTranslation(tuple(translated))


def import_documents(
    formats: CustomFormatService,
    surface: str,
    documents: Sequence[Mapping[str, object]],
    *,
    replace: bool = False,
    media_kinds: frozenset[str] = DEFAULT_VIDEO_KINDS,
) -> FormatImport:
    """Translate and store in one call, reporting on every document.

    The same translation as :func:`translate_documents` with a write after it,
    so a caller that previews and a caller that does not are reading one
    mapping. Offered because a script or a CLI has nobody to show a preview to;
    a browser should prefer translating first.

    One document's failure never ends the run. That is the whole difference
    between this and the compat write, and it is what makes a forty-format
    guide with one unexpressible condition import thirty-nine formats plus a
    report rather than nothing plus an error.

    ``replace`` decides what an existing name means. Left alone it is a
    conflict: the document is refused, named in the report, and the stored
    format is untouched. Two different things arrive at that collision — a
    guide re-imported over a format someone has since tuned by hand, and the
    same guide name shipped by both applications — and nothing in either
    document tells them apart. So neither is guessed at.

    A new format judges ``media_kinds`` (every kind when empty), so one
    application's guide can be imported for its own kind beside the other's;
    a replaced one keeps the kinds it had.
    """

    resolved_kinds = media_kinds or DEFAULT_VIDEO_KINDS
    projected = translate_documents(formats, surface, documents, resolved_kinds)
    held = {item.key: item for item in formats.list()}
    taken = set(held)
    outcomes: list[ImportedFormat] = []
    for candidate in projected.formats:
        if not candidate.name:
            outcomes.append(ImportedFormat("", refusal=NAMELESS))
            continue
        row = ImportedFormat(
            candidate.name,
            key=candidate.key,
            enabled=candidate.enabled,
            losses=candidate.losses,
        )
        if not candidate.expressible:
            outcomes.append(_refused(row, NOTHING_EXPRESSIBLE))
            continue
        # Recomputed against what this run has already written, not only
        # against what was stored when it started: a file listing one name
        # twice collides with itself, and the second copy is the same conflict
        # as a re-import.
        conflict = candidate.key in taken
        if conflict and not replace:
            outcomes.append(_refused(row, ALREADY_STORED))
            continue
        landed = held.get(candidate.key) if conflict else None
        item = CustomFormat(
            None,
            candidate.key,
            candidate.name,
            candidate.specifications,
            enabled=candidate.enabled,
            include_when_renaming=candidate.include_when_renaming,
            media_kinds=landed.media_kinds if landed is not None else resolved_kinds,
        )
        # Replacing a format that other kinds judge too would rewrite theirs:
        # the scoped kinds get their own copy instead, scores and all, and the
        # original keeps judging the rest.
        judged = formats.judged_kinds(landed) if landed is not None else frozenset()
        try:
            if landed is not None and judged - resolved_kinds:
                item = formats.fork(
                    landed.key,
                    judged & resolved_kinds,
                    with_fields(item, key=_beside(candidate.key, taken)),
                )
            elif conflict:
                formats.replace(item)
            else:
                formats.add(item)
        except (FileExistsError, LookupError, ValueError):
            outcomes.append(_refused(row, REFUSED))
            continue
        taken.add(item.key)
        outcomes.append(
            ImportedFormat(
                candidate.name,
                key=item.key,
                stored=True,
                replaced=conflict,
                enabled=candidate.enabled,
                specifications=len(candidate.specifications),
                losses=candidate.losses,
            )
        )
    return FormatImport(tuple(outcomes))


def _beside(key: str, taken: set[str]) -> str:
    suffix = 2
    while f"{key}-{suffix}" in taken:
        suffix += 1
    return f"{key}-{suffix}"


def _refused(row: ImportedFormat, refusal: str) -> ImportedFormat:
    """The same row, stated as stored-nothing. Enabled is meaningless then."""

    return ImportedFormat(row.name, key=row.key, losses=row.losses, refusal=refusal)


def export_formats(
    formats: CustomFormatService, surface: str, keys: Sequence[str] | None = None
) -> FormatExport:
    """Stored formats as upstream documents, reporting what will not fit.

    A condition this surface has no id for is left out of the document and
    named in the report. It is never written as a condition with no value:
    upstream reads that as "matches everything", which is the opposite of what
    the stored condition says, and a document that quietly means something else
    is worse than one that admits it is incomplete.
    """

    if surface not in SURFACES:
        raise ValueError(f"unknown surface: {surface!r}")
    wanted = None if keys is None else set(keys)
    if wanted is not None:
        stored = {item.key for item in formats.list()}
        unknown = sorted(wanted - stored)
        if unknown:
            raise LookupError(f"unknown custom format: {unknown[0]!r}")
    exported: list[ExportedFormat] = []
    for item in formats.list():
        if wanted is not None and item.key not in wanted:
            continue
        specifications: list[dict[str, Any]] = []
        losses: list[SpecificationLoss] = []
        for entry in item.specifications:
            written = write_specification(surface, entry)
            if written.fields is None:
                losses.append(SpecificationLoss(written.implementation, written.reason))
                continue
            specifications.append(
                {
                    "name": entry.label or IMPLEMENTATIONS[entry.kind],
                    "implementation": IMPLEMENTATIONS[entry.kind],
                    "negate": entry.negate,
                    "required": entry.required,
                    "fields": written.fields,
                }
            )
        exported.append(
            ExportedFormat(
                item.key,
                item.name,
                {
                    "name": item.name,
                    "includeCustomFormatWhenRenaming": item.include_when_renaming,
                    "specifications": specifications,
                },
                tuple(losses),
            )
        )
    return FormatExport(tuple(exported))
