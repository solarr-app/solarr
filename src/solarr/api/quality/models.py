"""Native API response and request models for quality."""

from __future__ import annotations

from pydantic import BaseModel


class SpecificationLossResponse(BaseModel):
    """One condition a translation could not carry, named and classified.

    ``reason`` is a stable token, never a sentence, and it is four values wide:
    ``unknown-implementation`` where upstream names a condition this host has
    no counterpart for at all, ``unmappable-value`` where it has one and the
    value is outside what this host can map, ``invalid-value`` where the value
    mapped and the native model refused what it produced, and
    ``unnumbered-value`` on the way back out, where a stored condition names
    something the chosen application has no id for.

    A token rather than prose because the reader's language is the client's
    business. A host that composed the sentence would be dictating English into
    every interface that ever displays this, and the four cases lead to
    different advice — a guide naming an implementation this host has never
    heard of is nothing the reader can fix, while a value outside a table might
    be.
    """

    implementation: str
    reason: str


class TranslatedFormatResponse(BaseModel):
    """What one document would become, decided without writing anything.

    ``specifications`` is in the native shape the ordinary per-format write
    accepts, so a caller can show this preview and then store exactly what it
    showed, rather than re-sending the document and trusting it to translate
    the same way twice.

    ``conflict`` is not a failure. It says a format is already stored under
    this key, which is the fact a preview has to surface: the caller decides
    whether that means replace, rename or skip, and nothing in the document
    itself can tell a re-imported guide apart from a name two applications
    happen to share.
    """

    name: str
    #: The key it would take; empty only where the document states no name.
    key: str
    conflict: bool
    #: What it would be stored as: false where a condition was lost.
    enabled: bool
    include_when_renaming: bool
    specifications: list[SpecificationResponse]
    losses: list[SpecificationLossResponse]


class CustomFormatTranslationResponse(BaseModel):
    """Every document's projected outcome. Nothing here has been written.

    The preview exists so a person can see what a guide costs before it costs
    them. A route that stored as it translated would have spent the decision by
    the time it reported, which is the one thing this answer is for.
    """

    formats: list[TranslatedFormatResponse]


class ImportedFormatResponse(BaseModel):
    """What became of one submitted format document.

    A row exists for every document, stored or not. ``losses`` names each
    condition that did not survive, in the document's own order, and it is
    filled on a stored format as readily as on a refused one: "stored, and here
    is what it lost" is the answer this route exists to make sayable, and it is
    the answer a whole-document refusal cannot give (ADR-0022 Decision 1).

    ``enabled`` is false exactly when ``losses`` is non-empty. What is left of a
    format that lost a condition is a weaker test than its author wrote — it
    matches releases the original refused — so it is stored switched off rather
    than quietly scoring a library with something nobody asked for. The
    document is kept; enabling it is the reader's decision once they have seen
    what it lost.

    ``refusal`` is empty where something was stored, and otherwise one of
    ``nameless``, ``nothing-expressible``, ``already-stored`` or ``refused`` —
    a token for the same reason ``SpecificationLossResponse.reason`` is one.
    """

    name: str
    #: The key it was stored under; empty where nothing was stored.
    key: str
    stored: bool
    #: Whether it overwrote a format already under that key.
    replaced: bool
    enabled: bool
    #: How many conditions were stored, which is not how many were sent.
    specifications: int
    losses: list[SpecificationLossResponse]
    refusal: str


class CustomFormatImportResponse(BaseModel):
    """Every document's outcome, and the three counts a reader wants first.

    ``disabled`` is called out beside ``stored`` because it is the number that
    needs a person: those formats are in the library and are not scoring
    anything, and a reader who sees only "38 stored" would never learn that two
    of them are switched off.
    """

    stored: int
    refused: int
    disabled: int
    formats: list[ImportedFormatResponse]


class ExportedFormatResponse(BaseModel):
    """One stored format as an upstream document, and what it could not carry.

    ``document`` is deliberately an open object rather than a declared model.
    It is upstream's own resource shape, key for key, and naming those keys
    here would move upstream's vocabulary into this host's core — the one thing
    the compatibility boundary exists to prevent. The native half of the answer
    — which format this is, and what the document had to leave out — is typed
    like every other native document.

    A condition this surface has no id for is left out of ``document`` and
    named in ``losses``, never written as a condition with no value: upstream
    reads that as "matches everything", which is the opposite of what the
    stored condition says.
    """

    key: str
    name: str
    document: dict[str, object]
    losses: list[SpecificationLossResponse]


class CustomFormatExportResponse(BaseModel):
    """Stored formats as upstream documents, with every omission named."""

    formats: list[ExportedFormatResponse]


class QualityProfileResponse(BaseModel):
    """One media-kind-blind selection policy over quality definitions."""

    id: int | None
    key: str
    name: str
    domain: str
    #: Quality definition ids, grouped worst to best.
    groups: list[list[str]]
    language: str | None
    format_scores: dict[str, int]
    min_format_score: int
    cutoff: str | None
    cutoff_format_score: int
    upgrade_allowed: bool
    min_upgrade_format_score: int


class QualityDefinitionResponse(BaseModel):
    """One quality the host knows how to rank, as the registry states it."""

    id: str
    name: str
    domain: str
    source: str
    #: Every resolution this definition covers, as pixel heights.
    resolutions: list[int]
    modifier: str


class QualitySizeResponse(BaseModel):
    """One media kind's effective size limit for one quality (ADR-0048).

    In MB (1024 × 1024 bytes) per minute of runtime. ``maximum`` null, or 0,
    is unlimited; a minimum of 0 with no maximum is a disabled limit.
    ``configured`` is false while the row still holds upstream's default:
    true means a stored row exists, even one equal to the default.
    ``default_minimum``/``default_maximum``/``default_preferred`` are that
    captured default, what a reset answers again. ``preferred`` is the size
    accepted releases are ranked towards; null prefers the largest.
    """

    kind: str
    definition: str
    minimum: float
    maximum: float | None
    preferred: float | None
    configured: bool
    default_minimum: float
    default_maximum: float | None
    default_preferred: float | None


class SpecificationResponse(BaseModel):
    """One test inside a custom format."""

    kind: str
    parameters: dict[str, str]
    negate: bool
    required: bool
    label: str


class CustomFormatResponse(BaseModel):
    """One named test over releases, scored per profile.

    ``media_kinds`` are the explicit media kinds whose releases it judges.
    """

    id: int | None
    key: str
    name: str
    enabled: bool
    include_when_renaming: bool
    media_kinds: list[str]
    specifications: list[SpecificationResponse]


class SpecificationVerdictResponse(SpecificationResponse):
    """One test inside a tested format, with what it said about the release."""

    matched: bool


class FormatVerdictResponse(BaseModel):
    """Whether one stored format claimed the tested release."""

    key: str
    name: str
    enabled: bool
    matched: bool
    #: This format's contribution under the named profile; null when none was.
    score: int | None
    specifications: list[SpecificationVerdictResponse]


class TestedReleaseResponse(BaseModel):
    """The tested title as the parser read it.

    Exactly the attributes a specification is allowed to test, so a reader can
    tell a format that disagrees from a title that parsed unexpectedly.
    """

    title: str
    year: int | None
    source: str
    resolution: int
    modifier: str
    languages: list[str]
    #: What a ``subtitle-language`` specification tests (ADR-0074).
    subtitle_languages: list[str]
    release_group: str | None
    edition: str | None


class AssumedLanguageResponse(BaseModel):
    """The language a name that states none was judged in, and whose it is."""

    language: str
    target: str
    title: str


class FormatTestResponse(BaseModel):
    """What every stored format said about one release. Nothing is stored."""

    title: str
    profile: str | None
    size: int | None
    release: TestedReleaseResponse
    #: Set when the name states no language and is one library title's, whose
    #: original language is known: that is what language conditions tested.
    assumed_language: AssumedLanguageResponse | None
    #: The profile's total for this release; null when no profile was named.
    score: int | None
    formats: list[FormatVerdictResponse]


class QualityAssignmentResponse(BaseModel):
    """What profile a target uses, and whether that was chosen or inherited."""

    target: str
    assigned: str | None
    effective: QualityProfileResponse
