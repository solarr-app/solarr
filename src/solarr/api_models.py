"""Typed wire shapes for the native ``/api/v1`` responses the web client reads.

The projections themselves live in :mod:`solarr.native`, which both the CLI and
this HTTP surface share. What lives here is the *schema* of those projections:
one Pydantic model per document, declared as each route's ``response_model`` so
FastAPI publishes a real component in OpenAPI instead of an open record.

That is what makes ADR-0030 Decision 3 structural rather than aspirational. The
generated TypeScript client gets named field types, so the browser reads a
checked shape rather than probing ``unknown``, and a field this host stops
emitting fails validation here — at the boundary that changed — instead of
turning into a silently defaulted blank three components deep in a page.

Field names are the wire names: snake_case, exactly as ``solarr.native`` emits
them, because the CLI, the importers and third-party clients already read them.
Nothing in this module reformats a value; it only states what the value is.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal, TypedDict

from pydantic import BaseModel, Field, FiniteFloat

from solarr.media import CleanupPreset
from solarr.policy.season_packs import PackUpgradeMode

__all__ = [
    "AcquisitionReleaseResponse",
    "AcquisitionTransitionResponse",
    "AddedTargetResponse",
    "BlockOutcomeResponse",
    "BlockReleasesResponse",
    "BlocklistEntryResponse",
    "BulkEditOutcomeResponse",
    "BulkEditResponse",
    "BulkRemovalResponse",
    "CalendarRowResponse",
    "CalendarWindowResponse",
    "ChangeEventResponse",
    "CleanupCandidatePageResponse",
    "CleanupCandidateResponse",
    "CleanupExclusionResponse",
    "CleanupScanResponse",
    "CleanupScansResponse",
    "CustomFormatExportResponse",
    "CustomFormatImportResponse",
    "CustomFormatResponse",
    "CustomFormatTranslationResponse",
    "CutoffUnmetResponse",
    "DiagnosticEntryPageResponse",
    "DiagnosticEntryResponse",
    "DirectoryEntryResponse",
    "DirectoryListingResponse",
    "DownloadStatusResponse",
    "DownloadTelemetryResponse",
    "DuplicateReconciliationResponse",
    "DuplicateTransferResponse",
    "ExportedFormatResponse",
    "FileOrganizationEntryResponse",
    "FileOrganizationOperationResponse",
    "FileOrganizationOperationsResponse",
    "FileRemovalOutcomeResponse",
    "FormatTestResponse",
    "FormatVerdictResponse",
    "HealthCheckResponse",
    "HealthReportResponse",
    "HealthRunResponse",
    "HistoryRowResponse",
    "ImportedFormatResponse",
    "InstanceTestResponse",
    "InterpretationResponse",
    "ItemFilePartResponse",
    "ItemFileResponse",
    "ItemGroupResponse",
    "ItemMediaPartResponse",
    "ItemRowResponse",
    "LibraryRowResponse",
    "ManualImportCandidateResponse",
    "ManualImportFileResponse",
    "ManualImportPartResponse",
    "ManualImportPreviewResponse",
    "ManualImportReadingResponse",
    "ManualImportResultResponse",
    "ManualImportRunResponse",
    "ManualImportScanResponse",
    "MetadataAlternateTitleResponse",
    "MetadataCandidateResponse",
    "MetadataIdentifierResponse",
    "MetadataRatingResponse",
    "MonitoringActionResponse",
    "MonitoringResponse",
    "MovieEditionResponse",
    "MovieResponse",
    "NamingExampleResponse",
    "NamingFieldResponse",
    "NamingPreviewResponse",
    "NamingSchemeResponse",
    "NamingSettingsResponse",
    "NamingTokenResponse",
    "OverviewResponse",
    "PageEnvelope",
    "ParsedEpisodesResponse",
    "ParsedQualityResponse",
    "PartRemovalOutcomeResponse",
    "PluginInstanceResponse",
    "PluginManifestResponse",
    "QualityAssignmentResponse",
    "QualityDefinitionResponse",
    "QualityProfileResponse",
    "QueueRowResponse",
    "RejectedReleaseResponse",
    "ReleaseCandidateResponse",
    "RemovedAcquisitionResponse",
    "RemovedItemFileResponse",
    "RemovedResponse",
    "RemovedTargetResponse",
    "ResolutionResponse",
    "ResolvedClaimResponse",
    "RevisionResponse",
    "RootFolderResponse",
    "SearchAnswerResponse",
    "SearchOperationResponse",
    "SeriesEpisodeResponse",
    "SeriesResponse",
    "SeriesTitleResponse",
    "SpecificationLossResponse",
    "SpecificationResponse",
    "SpecificationVerdictResponse",
    "TagAssignmentResponse",
    "TagRemovedResponse",
    "TagResponse",
    "TargetDetailsResponse",
    "TargetMetadataResponse",
    "TargetRemovalOutcomeResponse",
    "TargetRowResponse",
    "TestedReleaseResponse",
    "TitleRemovedResponse",
    "TranslatedFormatResponse",
    "UnavailableKindResponse",
    "UnblockReleasesResponse",
    "WantedRowResponse",
]


class PageEnvelope[TRow](BaseModel):
    """The one paging envelope every paged native read answers with.

    The totals are the host's own, so a client never has to infer how much it
    is paging through from the length of the page it happens to be holding.
    """

    items: list[TRow]
    page: int
    page_size: int
    pages: int
    total: int


class ChangeEventResponse(BaseModel):
    """One notice from the change feed: a scope of a reader's cache is stale.

    Deliberately not the changed row. A feed carrying payloads would be a
    second source of truth for a document the client pages, filters and sorts
    through a read model it does not own, and the two would disagree the first
    time either side changed. The client is told what to re-ask, and asks it.

    ``scope`` is the client's own cache vocabulary — ``queue``, ``history``,
    ``overview``, ``library``, ``calendar``, ``target``, ``activity``,
    ``media-kinds`` — so the browser
    invalidates what it was told rather than translating a host table name.

    ``owner`` and ``key`` are the opaque halves of the target a target-scoped
    notice happened to, and are null together on every other scope.
    """

    #: Per-connection-source monotonic counter. A diagnostic, not a cursor:
    #: the feed keeps no history, so there is nothing to resume from.
    seq: int
    scope: str
    owner: str | None
    key: str | None


class RevisionResponse(BaseModel):
    """PROPER/REPACK/REAL standing of one file or release."""

    version: int
    real: int
    is_repack: bool


class ParsedQualityResponse(BaseModel):
    """One release's quality as the parser read it, with how it read it.

    ``source_detection`` and ``resolution_detection`` say where each half came
    from — the name itself, or a fallback the parser applied. A person asking
    why a release was graded the way it was is asking that question, and a
    document that carried only the verdict could not answer it.
    """

    source: str
    #: The vertical line count as a number, so a client sorts rather than
    #: parses: ``1080``, not ``"1080p"``.
    resolution: int
    modifier: str
    revision: RevisionResponse
    source_detection: str
    resolution_detection: str


class ParsedEpisodesResponse(BaseModel):
    """The TV numbering a release name states, or nothing where it states none.

    The whole document is null on its parent when the name carries no TV
    structure at all, which is what makes a movie name distinguishable from a
    season pack whose numbers the parser failed to find. Inside it, an empty
    list means the name did not state that kind of number — the parser's own
    "not stated", not a zero.
    """

    seasons: list[int]
    numbers: list[int]
    absolute_numbers: list[int]
    #: Decimal special and recap numbers, which coexist with standard ones.
    special_absolute_numbers: list[float]
    air_date: str | None
    is_full_season: bool
    #: ``S02 Part 1`` answers 1; 0 means the release is not a partial pack.
    season_part: int
    #: ``2015.09.07.Part2`` answers 2; 0 means the episode is not multi-part.
    daily_part: int
    is_special: bool
    is_season_extra: bool
    is_split_episode: bool
    is_mini_series: bool
    #: The name states a whole season only by that season's own title, with no
    #: season number; always with ``is_full_season`` and empty ``seasons``. A
    #: claim answers the season the series' season-scoped alias binds.
    is_season_title: bool


class InterpretationResponse(BaseModel):
    """One way of reading a release name, stated in full.

    A name can be read more than one way — ``One Piece - 1174`` is an absolute
    number and also an S11E74 — so the host answers with readings rather than
    with a reading. Every field here is what this particular reading claims,
    not a merged best guess across all of them.
    """

    release_title: str
    title: str
    title_without_year: str
    normalized_title: str
    all_titles: list[str]
    year: int | None
    quality: ParsedQualityResponse
    languages: list[str]
    release_group: str | None
    release_hash: str | None
    edition: str | None
    #: Null where the name carries no TV structure at all.
    episodes: ParsedEpisodesResponse | None
    tmdb_id: int | None
    imdb_id: str | None
    #: The tag itself (``KORSUB``), not a flag, and null where there is none.
    hardcoded_subs: str | None
    #: Subtitle languages the name states; ``unknown`` is subtitles named
    #: without a language (``MultiSub``). Empty where it names none.
    subtitle_languages: list[str]


class ResolvedClaimResponse(BaseModel):
    """One target a release could belong to, and the reading that says so.

    The interpretation travels with the claim rather than beside it: two
    targets can claim one name under two different readings, and a client
    showing the claims without them would be showing a conclusion with its
    reasoning removed.
    """

    target: str
    #: The claimed target and items as their module names them.
    title: str
    items: list[str]
    item_labels: list[str]
    interpretation: InterpretationResponse


class ResolutionResponse(BaseModel):
    """What the host makes of one name: how it reads, and what it could be.

    Two answers in one document, because they answer different questions.
    ``neutral_interpretations`` is the parser alone, knowing nothing about this
    library — the readings of the name itself. ``claims`` is what the library's
    media modules did with those readings, and an empty list there beside a
    full list of interpretations is the informative case: the name parsed fine
    and nothing here matches it.

    ``mode`` echoes whether the input was read as a release name or as a path,
    so an answer is self-describing once it is away from the request.
    """

    input: str
    mode: str
    neutral_interpretations: list[InterpretationResponse]
    claims: list[ResolvedClaimResponse]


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


class TargetDetailsResponse(BaseModel):
    """Where a target lives and how the host treats it.

    The whole document is nullable on its parent: "the host was never told"
    and "the host was told nothing" are different facts, and a filled-in blank
    would make the difference unrecoverable for every reader downstream.
    """

    path: str | None
    monitored: bool
    added: str | None
    #: The path of the root folder the target sits under (a folder's key).
    root_folder: str | None


class MetadataIdentifierResponse(BaseModel):
    """One external id, namespaced by the catalogue that issued it.

    Namespace and value travel apart and unparsed. ``tmdb:1234`` is a string a
    client would have to split on a separator this host never promised, and the
    namespaces are open: a provider this host has never heard of contributes
    ids the same way the builtins do.
    """

    namespace: str
    value: str


class MetadataAlternateTitleResponse(BaseModel):
    """A title this work is also known by, and who says so."""

    title: str
    source: str


class MetadataRatingResponse(BaseModel):
    """One audience's score for this work, as that audience states it.

    ``value`` is on the source's own scale rather than normalised to a common
    one: a 7.4 out of 10 and a 74% are the same claim only until someone
    averages them, and the source is carried so nobody has to guess.
    """

    source: str
    value: float
    votes: int


class TargetAvailabilityResponse(BaseModel):
    """When automatic acquisition may grab a target's items (ADR-0060).

    Stages are the owning module's vocabulary: for a movie, ``announced``,
    ``in_cinemas`` and ``released``. ``available`` is today's verdict; a
    search a person starts is never held back by it. ``dated`` is false when
    the provider dates no release at all, so the title waits on no known date.
    """

    minimum: str
    available: bool
    stages: list[str]
    dated: bool


class TargetMetadataResponse(BaseModel):
    """What a metadata provider said about a target, as the host stored it.

    The whole document is nullable on its parent, and for the same reason
    :class:`TargetDetailsResponse` is: "the host was never told" and "the host
    was told nothing" are different facts (ADR-0026). A target nothing has
    fetched metadata for answers null here, not a document of empty strings and
    empty lists — that would be a provider's answer that this work has no
    overview and no genres, which is a claim nobody made.

    Inside the document the opposite rule holds. A provider that answered is
    answering for every field, so a blank overview here is the provider's own
    blank, kept as it came rather than turned back into an absence.

    ``provider`` and ``refreshed`` say whose answer this is and how old it is.
    Stored metadata is a snapshot, not a live read: a page that shows a rating
    without saying when it was fetched is showing a number whose age only the
    host knows.
    """

    overview: str
    genres: list[str]
    status: str
    network: str
    studio: str
    certification: str
    runtime_minutes: int | None
    ratings: list[MetadataRatingResponse]
    original_title: str
    original_language: str
    alternate_titles: list[MetadataAlternateTitleResponse]
    identifiers: list[MetadataIdentifierResponse]
    #: The instance key of the plugin that answered, not the plugin's kind:
    #: two configured instances of one provider are two different answers.
    provider: str
    #: When the answer was fetched, as ``2026-08-25T09:41:00Z``.
    refreshed: str


class ItemFilePartResponse(BaseModel):
    """One file of an item (ADR-0091)."""

    path: str
    #: A supplemental part is a companion of the item, not its content.
    role: Literal["primary", "supplemental"]
    size: int | None
    position: int
    #: Not at its path when last looked for.
    missing: bool


class ItemFileResponse(BaseModel):
    """The file recorded for one item, as the host filed it."""

    target: str
    item: str
    path: str
    quality: str
    revision: RevisionResponse
    size: int | None
    #: The score this file was imported under, not a live measurement.
    format_score: int
    release_title: str
    acquisition: str | None
    #: Every file of the item, in order; ``path`` is the first primary one and
    #: ``size`` their total.
    parts: list[ItemFilePartResponse]
    #: Some of the item's primary files are missing.
    incomplete: bool


class WantedRowResponse(BaseModel):
    """One item the host still wants a file for, and why.

    The reason is the point of the row: "no file is present" and "the present
    file is below the cutoff" are different work, and a list that only says an
    item is wanted leaves a person to open every target to find out which.
    """

    target: str
    owner: str
    key: str
    kind: str
    title: str
    item: str
    label: str
    #: What the item is called beside its label, when the host knows.
    name: str | None
    profile: str
    reason: str
    present: ItemFileResponse | None
    #: The date the item's module places it on, when it knows one.
    dated: str | None
    group: ItemGroupResponse | None


class WantedTitleResponse(BaseModel):
    """One title with everything it still wants counted."""

    target: str
    owner: str
    key: str
    kind: str
    title: str
    profile: str
    profile_name: str
    #: Items with no file at all.
    missing: int
    #: Items whose present file is below the profile's cutoff.
    cutoff_unmet: int
    #: The item itself, where the title wants just one.
    only: WantedRowResponse | None


RejectionCategoryCode = Literal[
    "mismatch",
    "quality",
    "language",
    "format_score",
    "not_upgrade",
    "size",
    "seeders",
    "blocklisted",
    "downloading",
    "other",
]


class RejectedReleaseResponse(BaseModel):
    """One release a search refused, and the host's own reason for refusing it."""

    title: str
    indexer: str
    reason: str
    #: Which gate refused it, a stable code to group and act on;
    #: ``other`` for a download link that failed, or a refusal recorded before
    #: categories existed. The values
    #: are ``solarr.queue.RejectionCategory``'s.
    category: RejectionCategoryCode


class AcquisitionReleaseResponse(BaseModel):
    """The release an acquisition is carrying, once it has one."""

    title: str
    size: int | None
    seeders: int | None
    protocol: str


class DownloadTelemetryResponse(BaseModel):
    """Optional live transfer measurements supplied by a download client."""

    name: str | None
    progress: Annotated[FiniteFloat | None, Field(ge=0, le=1)]
    total_bytes: Annotated[int | None, Field(ge=0)]
    remaining_bytes: Annotated[int | None, Field(ge=0)]
    download_speed: Annotated[int | None, Field(ge=0)]
    upload_speed: Annotated[int | None, Field(ge=0)]
    eta_seconds: Annotated[int | None, Field(ge=0)]
    seeds: Annotated[int | None, Field(ge=0)]
    peers: Annotated[int | None, Field(ge=0)]
    ratio: Annotated[FiniteFloat | None, Field(ge=0)]
    tracker_hosts: list[str]
    file_names: list[str]


class DownloadStatusResponse(BaseModel):
    """A live transfer observation without changing durable queue state.

    ``stalled`` is the client's word that the transfer cannot progress for
    lack of sources; it qualifies ``state`` rather than replacing it (ADR-0064).
    ``seed_goal_met`` is the client's word that it is finished with a completed
    transfer, such as a torrent stopped at its share limit; null when the client
    cannot tell (ADR-0071). An imported entry still bound to its transfer is
    readable too, so removing it with its data can warn while it seeds.
    """

    available: bool
    state: str | None
    message: str
    telemetry: DownloadTelemetryResponse | None
    stalled: bool
    seed_goal_met: bool | None = None


class ImportFailureResponse(BaseModel):
    """One file of a finished download the last import could not read or place."""

    file: str
    reason: str
    #: The download client names the file, but it is not there for this host.
    unseen: bool


class AcquisitionRowResponse(BaseModel):
    """One acquisition: the queue's row, and every write's answer.

    ``owner`` and ``key`` are the target's two halves, stated rather than left
    for a client to recover by splitting ``target`` on a separator. ``items``
    retains those items' opaque identities while ``item_labels`` carries the
    media module's words for the queue UI.

    ``items`` are the items the grabbed release covers, which may differ from
    the items requested: a season pack grabbed for two episodes covers the
    whole season (ADR-0061).
    """

    id: str
    target: str
    owner: str
    key: str
    items: list[str]
    state: str
    profile: str
    quality: str | None
    format_score: int
    matched_formats: list[str]
    query: str
    message: str
    release: AcquisitionReleaseResponse | None
    indexer: str | None
    download_client: str | None
    files: list[str]
    #: What the last import could not read or place, while ``grabbed``: the
    #: download is finished and its import is retried on every poll.
    import_failures: list[ImportFailureResponse]
    title: str | None = None
    item_labels: list[str] = Field(default_factory=list)
    #: The items as a row names them: one by label and name, several shortened
    #: to sections and ranges; empty when the title already says it.
    item_summary: str = ""
    superseded_by: str | None = None
    superseded_at: str | None = None
    superseded_reason: str | None = None


class QueueRowResponse(AcquisitionRowResponse):
    """An acquisition with its rejections.

    ``GET /api/v1/acquisitions`` lists acquisitions without them
    (``AcquisitionRowResponse``): about 150 rows each, they made the whole list
    an unbounded read.
    """

    #: The whole diagnosis of a failed acquisition, release by release. Kept
    #: for 30 days once the acquisition has imported or failed.
    rejections: list[RejectedReleaseResponse]


class SearchOperationResponse(BaseModel):
    """One search for one title's items.

    ``title`` and ``item_labels`` are the media module's names for the target
    and its items while the title is in the library; null and empty after.
    """

    id: str
    target: str
    owner: str
    key: str
    title: str | None
    items: list[str]
    item_labels: list[str]
    #: The items as a row names them: one by label and name, several shortened
    #: to sections and ranges; empty when the title already says it.
    item_summary: str
    category: str
    state: str
    #: ``solarr.search_operations.SearchPhase``'s values.
    phase: Literal[
        "queued",
        "searching",
        "dispatching",
        "finishing",
        "finished",
        "cancelled",
        "failed",
        "uncertain",
        "timed_out",
        "interrupted",
    ]
    created: str
    started: str | None
    ended: str | None
    deadline: str
    cancel_requested: bool
    message: str
    #: ``solarr.search_operations.SearchOutcome``'s values; ``pending`` until
    #: the search ends.
    outcome: Literal[
        "pending",
        "started",
        "reused",
        "no_result",
        "failed",
        "cancelled",
        "download_already_started",
        "uncertain",
        "timeout",
        "interrupted",
    ]
    acquisition: str | None
    reused: bool
    late_acquisition: str | None


class BlocklistEntryResponse(BaseModel):
    """One refused release for one target (ADR-0046).

    ``title`` and ``item_labels`` are the owning module's names, null and empty
    once the target is gone. ``release_title``, ``protocol``, ``indexer``,
    ``size`` and ``info_hash`` are the whole identity the host matches on; no
    download or info URL is ever kept.
    """

    id: str
    target: str
    owner: str
    key: str
    title: str | None
    items: list[str]
    item_labels: list[str]
    #: The items as a row names them: one by label and name, several shortened
    #: to sections and ranges; empty when the title already says it.
    item_summary: str
    release_title: str
    protocol: str
    indexer: str | None
    #: The indexer's configured name, to show; its key once it is removed.
    indexer_name: str | None
    size: int | None
    info_hash: str | None
    quality: str | None
    reason: str
    created: str
    acquisition: str | None


class BlockOutcomeResponse(BaseModel):
    """What blocking one acquisition's release did, step by step.

    ``error`` set means nothing was blocked and nothing else was tried.
    ``removal_error`` and ``search_error`` report the later steps on their own,
    because each is a separate external effect with its own recovery.
    """

    acquisition: str
    blocked: bool
    created: bool
    entry: BlocklistEntryResponse | None
    error: str | None
    removed: bool
    deleted_data: bool
    detached: str
    left_behind: str
    removal_error: str | None
    search_operation: SearchOperationResponse | None
    search_error: str | None


class BlockReleasesResponse(BaseModel):
    blocked: int
    failed: int
    outcomes: list[BlockOutcomeResponse]


class UnblockReleasesResponse(BaseModel):
    removed: list[BlocklistEntryResponse]
    #: Requested ids no entry answered to: already unblocked, or never were.
    missing: list[str]


class ItemGroupResponse(BaseModel):
    """The section one item sits in, as its media type divides the target.

    Null on the item where the media type states no division. ``kind`` and
    ``number`` are the machine-readable half and ``label`` is the host's own
    words for the same fact, so a client renders a division it knows in its
    reader's language and shows the host's heading for one it has never seen.
    """

    key: str
    kind: str
    number: int | None
    label: str
    order: int


class ItemRowResponse(BaseModel):
    """One item of one target, joined to its file and its acquisition."""

    key: str
    label: str
    #: What the item is called beside its label, when the host knows.
    name: str | None
    ordering: list[int]
    dated: str | None
    #: Null where this item's media type divides its targets into nothing.
    group: ItemGroupResponse | None
    #: Null where the host has recorded no preference for this item.
    monitored: bool | None
    file: ItemFileResponse | None
    #: Not out yet by the host's date, so without a file it is not missing.
    unreleased: bool
    wanted_reason: str | None
    acquisition: QueueRowResponse | None


class LibraryRowResponse(BaseModel):
    """One combined-library row: identity, kind, monitoring and its counts.

    ``kind`` is the media type's own presentation word, so a client facets on
    what the host said rather than on a list it hard-codes.
    """

    target: str
    owner: str
    key: str
    kind: str
    title: str
    sort_title: str
    year: int | None
    monitored: bool
    item_count: int
    file_count: int
    missing_count: int
    tag_ids: list[int]
    #: Whether ``GET /api/v1/library/{owner}/{key}/poster`` will answer with an
    #: image. A flag rather than the provider's own URL: the browser loads
    #: artwork from this host and never from a provider CDN (ADR-0038).
    poster: bool
    details: TargetDetailsResponse | None
    #: Bytes of every recorded file; files whose size was never stated count 0.
    size_on_disk: int
    #: The name of the quality profile the title selects releases with.
    quality_profile: str
    #: The provider's status word, or null where no provider said.
    status: str | None
    #: A series' network or a movie's studio, as its media type states it.
    network: str | None
    #: A series' next monitored airing, or a movie's release while it is
    #: today or later (ISO date).
    release: str | None
    #: A series' previous monitored airing, or a movie's release once passed.
    last_aired: str | None
    #: The provider's first rating (0–10); null when nobody rated the title.
    rating: float | None


class LibraryFieldResponse(BaseModel):
    """One Library field of the host's catalog.

    ``id`` names the field in ``sort`` and in saved view options; ``format``
    says how its value is written (``text``, ``year``, ``kind``, ``count``,
    ``flag``, ``bytes``, ``date``, ``instant``, ``rating``, ``path``). A field
    is offered as a sort only when ``sortable``: the host then orders the whole
    library by it before paging. ``descending_first`` is the direction a fresh
    sort on the field starts from.
    """

    id: str
    format: str
    sortable: bool
    filterable: bool
    descending_first: bool


class TargetRowResponse(BaseModel):
    """One target's detail document, joined: no second read to fill it in."""

    target: str
    owner: str
    key: str
    kind: str
    title: str
    sort_title: str
    year: int | None
    monitored: bool
    details: TargetDetailsResponse | None
    assigned_profile: str | None
    effective_profile: str
    item_count: int
    file_count: int
    missing_count: int
    tag_ids: list[int]
    #: Whether ``GET /api/v1/library/{owner}/{key}/poster`` answers an image.
    poster: bool
    #: Null where no provider has answered for this target. Carried on the
    #: single-target read only: the combined library pages thousands of rows
    #: and would pay a stored document per row to show none of it.
    metadata: TargetMetadataResponse | None
    #: The next date it airs or releases, today or later; the Library's ``release``.
    release: str | None
    #: The latest date it aired or released before today; the Library's ``aired``.
    aired: str | None
    #: Null where the owning media type holds nothing back (TV).
    availability: TargetAvailabilityResponse | None
    #: The items the ``future`` monitoring preset would monitor today; null
    #: where the owning media type has no such preset.
    future_items: list[str] | None
    items: list[ItemRowResponse]


class MonitoringActionResponse(BaseModel):
    """The target-wide catalog and state committed by a monitoring preset."""

    preset: Literal["all", "missing", "future", "none"]
    target_monitored: bool
    item_count: int
    monitored_item_count: int
    missing_item_count: int


class MonitoringResponse(TargetRowResponse):
    """The refreshed target plus the committed preset receipt, when one was applied."""

    monitoring: MonitoringActionResponse | None = None


class CalendarRowResponse(BaseModel):
    """One dated item, with the target it belongs to already resolved."""

    date: str
    target: str
    owner: str
    key: str
    kind: str
    title: str
    label: str
    #: What the item is called beside its label, when the host knows.
    name: str | None
    item: str | None
    monitored: bool
    has_file: bool
    #: Where it stands against the host's date, which the search sweep and
    #: Wanted decide on: a reader's own date may differ near midnight.
    state: Literal["not_monitored", "present", "upcoming", "awaiting", "missing"]


class CalendarWindowResponse(BaseModel):
    """An inclusive date window and everything dated inside it, earliest first."""

    start: str
    end: str
    entries: list[CalendarRowResponse]


class ActivityEventResponse(BaseModel):
    """One recent thing the host did, named for a reader.

    ``kind`` is ``grabbed``, ``imported``, ``failed`` (a download or import
    that failed; a search that found nothing is not one) or ``searching``.
    ``title`` is the title's name, or the release's once the title is gone, in
    which case ``owner`` and ``key`` are null: there is no page to link to.
    ``title`` is empty, and ``acquisition`` null, for a download removed from
    the queue since the event: nothing names it any more.
    ``items`` labels the items involved, and ``item_summary`` names them as one
    line; both are empty when it is the whole title.
    ``acquisition`` is the download the event belongs to, for a link to it;
    null for a search. ``message`` is a failure's reason, empty otherwise.
    """

    id: str
    kind: Literal["grabbed", "imported", "failed", "searching"]
    at: str
    owner: str | None
    key: str | None
    title: str
    items: list[str]
    item_summary: str
    acquisition: str | None
    message: str


class ActivityResponse(BaseModel):
    """The recent-activity read: events since a cursor.

    What is running now is not here: the queue and the search operations list
    answer that (``GET /api/v1/search-operations`` without ``target``).

    Pass ``cursor`` back as ``since`` to get only what happened after this
    answer, none missed and none twice. ``more`` says a source stopped at the
    limit (each source, grabs-and-imports and searches, answers at most
    ``limit`` events): ask again with the new cursor at once. Without ``since`` the
    answer is the latest events and the current cursor, so a reader starts
    from now and never mistakes earlier history for news.
    """

    cursor: str
    more: bool
    events: list[ActivityEventResponse]


class HistoryRowResponse(BaseModel):
    """One recorded transition, joined to the acquisition it happened to.

    ``removed`` says the acquisition is no longer in the queue, so it can be
    neither opened nor blocked. What it was about stays on the row; ``target``,
    ``owner`` and ``key`` are null together only for one removed before the
    host kept that, which is a fact rather than an error.

    ``recorded`` reasons the same way about time. It is the UTC instant the
    host wrote the step down, and it is null for a row written before the host
    recorded one — rows that predate the column, which no migration can date
    afterwards. A blank there says the time is unknown, which is a fact too;
    filling it in would say the step happened at a moment nobody measured.
    """

    position: int
    acquisition: str
    state: str
    message: str
    recorded: str | None
    target: str | None
    owner: str | None
    key: str | None
    title: str
    items: list[str]
    #: The items as a row names them: one by label and name, several shortened
    #: to sections and ranges; empty when the title already says it.
    item_summary: str
    quality: str | None
    release_title: str | None
    removed: bool


class OverviewResponse(BaseModel):
    """The operational home: what is true, and a sample of what needs a person."""

    targets: int
    monitored_targets: int
    items: int
    items_with_files: int
    missing: int
    upgradeable: int
    downloading: int
    failed: int
    active: list[QueueRowResponse]
    failures: list[QueueRowResponse]
    upcoming: list[CalendarRowResponse]


class ReleaseCandidateResponse(BaseModel):
    """One judged release, as the manual search lists it.

    ``accepted`` is the profile's verdict and ``grabbable`` is the claim's: a
    release the profile refused is still a person's to choose, while one that
    never claimed this target is not.
    """

    id: str
    title: str
    info_url: str | None
    size: int | None
    seeders: int | None
    protocol: str
    indexer: str
    #: The indexer's configured name, to show; its key once it is removed.
    indexer_name: str
    accepted: bool
    grabbable: bool
    reason: str
    quality: str | None
    format_score: int
    matched_formats: list[str]
    #: The audio languages its name states; empty when it states none.
    languages: list[str]
    #: When the indexer says it was posted; null when it does not say.
    published: str | None
    #: Which gate refused it, as ``RejectedReleaseResponse`` says; null when accepted.
    category: RejectionCategoryCode | None
    #: The blocklist entry that refused this release, when one did (ADR-0046).
    blocklist_id: str | None = None
    #: The queue entry already downloading this very release, when one is.
    acquisition: str | None = None


class RemovedAcquisitionResponse(BaseModel):
    """What clearing one queue entry did, including what it could not do."""

    acquisition: QueueRowResponse
    removed: bool
    deleted_data: bool
    #: The host's reason the download client was not told, when it was not.
    detached: str
    #: What an import given up on may have left in the title's folder.
    left_behind: str


class PartRemovalOutcomeResponse(BaseModel):
    """What happened to one file of an item."""

    path: str
    status: Literal["preserved", "deleted", "already_missing", "failed"]
    error: str | None


class FileRemovalOutcomeResponse(BaseModel):
    """What happened to one managed file and its durable record."""

    item: str
    path: str
    removed: bool
    record_removed: bool
    status: Literal["preserved", "deleted", "already_missing", "failed"]
    error: str | None = None
    #: Each of the item's files; ``status`` and ``error`` sum them up.
    parts: list[PartRemovalOutcomeResponse]


class RemovedItemFileResponse(FileRemovalOutcomeResponse):
    """One requested item-file removal outcome."""


class TargetRemovalOutcomeResponse(BaseModel):
    """One target removal and every managed-file outcome within it."""

    target: str
    owner: str
    key: str
    removed: bool
    files: list[FileRemovalOutcomeResponse]
    error: str | None = None


class RemovedTargetResponse(TargetRemovalOutcomeResponse):
    """One requested target removal outcome."""


class BulkRemovalResponse(BaseModel):
    """Every target's outcome from one Library removal decision."""

    removed: int
    failed: int
    outcomes: list[TargetRemovalOutcomeResponse]


class LibraryRemovalTitleResponse(BaseModel):
    """Where one title of a background removal stands.

    ``files_done`` of ``files_total`` were handled while its files are deleted.
    ``failed_files`` names only those that could not be: a removal is polled,
    and a series can have hundreds.
    """

    target: str
    owner: str
    key: str
    title: str
    #: ``solarr.library_removals.RemovalTitleState``'s values.
    state: Literal["pending", "removing", "removed", "failed"]
    files_done: int
    files_total: int
    failed_files: list[FileRemovalOutcomeResponse]
    error: str | None


class LibraryRemovalResponse(BaseModel):
    """One library removal running in the background, or finished (ADR-0088)."""

    id: str
    state: Literal["running", "finished"]
    created: str
    ended: str | None
    delete_files: bool
    total: int
    removed: int
    failed: int
    titles: list[LibraryRemovalTitleResponse]


class HeldTargetResponse(BaseModel):
    """The library title a discovery hit already is."""

    owner: str
    key: str


class MetadataCandidateResponse(BaseModel):
    """One discovery hit as a client chooses from it.

    ``held`` is null for a title to add; only an add turns a candidate into a
    library fact. ``namespace`` and ``id`` are repeated back to the
    host verbatim, which is what makes the add idempotent.
    """

    kind: str
    namespace: str
    id: str
    title: str
    original_title: str
    year: int | None
    overview: str
    #: Whether ``GET /api/v1/metadata/{namespace}/{id}/poster`` answers an
    #: image. The provider's own URL is deliberately not on this document: the
    #: browser must never be handed a CDN address to load (ADR-0038).
    poster: bool
    held: HeldTargetResponse | None
    authors: list[str]
    narrators: list[str]
    abridged: bool | None


class UnavailableKindResponse(BaseModel):
    """A kind this host cannot search right now, and its own reason why."""

    kind: str
    reason: str
    #: No enabled metadata source covers the kind at all, as opposed to one that failed.
    no_source: bool


class SearchAnswerResponse(BaseModel):
    """One search across every media kind this host can add."""

    term: str
    candidates: list[MetadataCandidateResponse]
    unavailable: list[UnavailableKindResponse]
    #: The kinds that answered.
    searched: list[str]


class AddedTargetResponse(BaseModel):
    """What an add addressed, and whether this request is what created it."""

    target: str
    owner: str
    key: str
    kind: str
    created: bool


class RootFolderResponse(BaseModel):
    """One directory library content sits under.

    The path is the folder's key; ``name`` is an optional label, null when the
    folder has none, so a client shows the path alone.
    """

    id: int | None
    path: str
    name: str | None


class DirectoryEntryResponse(BaseModel):
    """One server-visible directory immediately below the listed path."""

    name: str
    path: str


class DirectoryListingResponse(BaseModel):
    """A bounded read-only view used by the root-folder path chooser."""

    path: str
    parent: str | None
    directories: list[DirectoryEntryResponse]
    writable: bool
    truncated: bool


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


class MediaKindResponse(BaseModel):
    """One media kind the host runs: the owner its titles are filed under."""

    id: str
    presentation_kind: str
    quality_domain: str
    acquisition_enabled: bool
    #: Off, nothing of the kind is listed, searched or refreshed.
    enabled: bool
    #: Whether it can be switched off at all.
    optional: bool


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


class PluginManifestResponse(BaseModel):
    """One installed plugin, as its manifest declares itself."""

    plugin_id: str
    kind: str
    display_name: str | None
    contract_version: int
    implementation_version: str
    config_schema_version: int
    capabilities: list[str]
    configuration_schema: dict[str, Any] = Field(
        description=(
            "The plugin's configuration as a JSON Schema 2020-12 object: string "
            "properties in the order a form asks for them, with title, description, "
            "examples, default, writeOnly for secrets, oneOf/const for choices and "
            "media_kind for a field only one media kind uses."
        )
    )


class PluginInstanceResponse(BaseModel):
    """One configured instance of a plugin, and how the host is holding it.

    ``configuration`` is the host's normalized configuration with every
    manifest-declared secret field masked; the stored secret is never read
    back, so a client that redisplays this document cannot leak one.
    """

    id: int | None
    key: str
    name: str
    plugin_id: str
    plugin_display_name: str | None = Field(
        description="What the instance's plugin calls itself; null when it names nothing "
        "or is no longer installed."
    )
    config_schema_version: int
    configuration: dict[str, str]
    enabled: bool
    provenance: str | None
    notification_events: list[str] | None = None
    tag_ids: list[int] = Field(default_factory=list[int])
    status: str
    message: str


class IndexerStatusResponse(BaseModel):
    """One indexer's failure back-off (ADR-0059).

    ``disabled_until`` stays set after the period passes, until the indexer
    next answers; ``disabled`` is whether it is skipped now.
    """

    key: str
    name: str
    disabled: bool
    escalation_level: int
    initial_failure: str | None
    most_recent_failure: str | None
    disabled_until: str | None


class InstanceTestResponse(BaseModel):
    """Whether a candidate configuration reached what it configures."""

    ok: bool
    message: str


class RemovedResponse(BaseModel):
    """One configuration record this request removed."""

    key: str
    removed: bool


class TagResponse(BaseModel):
    id: int
    label: str


# Movie and series records. TypedDicts rather than models: a series
# list carries every episode of every series, and a TypedDict is validated as
# the dicts the route already built instead of becoming one object per episode
# (a fifth of the cost on a 100-series list). A missing key fails validation
# and an unstated one is dropped, as for every model here.


class MovieEditionResponse(TypedDict):
    """One edition of a movie: its item key, the titles naming it, and whether it is the default."""

    key: str
    aliases: list[str]
    is_default: bool


class MovieResponse(TypedDict):
    """A movie record, with where the host keeps it."""

    kind: Literal["movie"]
    key: str
    title: str
    aliases: list[str]
    year: int | None
    tmdb_id: int | None
    imdb_id: str | None
    minimum_availability: str
    details: TargetDetailsResponse | None
    editions: list[MovieEditionResponse]


class SeriesTitleResponse(TypedDict):
    """Another title a series goes by, optionally naming one of its seasons."""

    title: str
    season: int | None
    scene_season: int | None


class SeriesEpisodeResponse(TypedDict):
    """One episode of a series and whether the host wants a file for it.

    ``monitored`` is null for an episode the host holds no flag for.
    """

    key: str
    season: int
    number: int
    air_date: str | None
    absolute_numbers: list[int]
    special_absolute_numbers: list[float]
    daily_part: int
    monitored: bool | None


class SeriesResponse(TypedDict):
    """A series record, with where the host keeps it and its episodes."""

    kind: Literal["series"]
    key: str
    title: str
    aliases: list[SeriesTitleResponse]
    preferred_shape: str | None
    tvdb_id: int | None
    tmdb_id: int | None
    imdb_id: str | None
    details: TargetDetailsResponse | None
    episodes: list[SeriesEpisodeResponse]


class TitleRemovedResponse(BaseModel):
    """A movie or series record this request removed."""

    kind: Literal["movie", "series"]
    key: str
    removed: bool


class CutoffUnmetResponse(BaseModel):
    """One monitored item whose file does not meet its profile's cutoff, or is missing."""

    target: str
    item: str
    profile: str
    reason: str
    #: The file held now; null for a missing item.
    present: ItemFileResponse | None


class AcquisitionTransitionResponse(BaseModel):
    """One recorded step of an acquisition.

    ``recorded`` is null for a step written before the host kept the time.
    """

    position: int
    acquisition: str
    state: str
    message: str
    recorded: str | None


class DuplicateTransferResponse(BaseModel):
    """Acquisitions that hold the same client transfer, and the one that keeps it."""

    client: str
    handle: str
    canonical: str
    duplicates: list[str]


class DuplicateReconciliationResponse(BaseModel):
    """Transfers held by more than one acquisition: merged, or left because they differ."""

    applied: bool
    #: Duplicates that agree and are (or with ``apply`` would be) superseded.
    groups: list[DuplicateTransferResponse]
    #: Duplicates that disagree, left for a person to resolve.
    conflicts: list[DuplicateTransferResponse]


class SeriesTitleHolderResponse(BaseModel):
    """Another series that binds the same title."""

    key: str
    title: str
    #: Its year, which tells same-titled series apart; null when unknown.
    year: int | None


class SeriesAliasResponse(BaseModel):
    """Another title a series goes by, optionally naming one of its seasons."""

    title: str
    #: The season a release under this title belongs to; null for the whole series.
    season: int | None
    #: The season its releases number ``season`` as; null when they use it as is.
    scene_season: int | None
    #: Other series binding this season-scoped title. While any does, a season
    #: pack named only by the title is claimed by none of them. Always empty for
    #: a title scoped to no season.
    shared_with: list[SeriesTitleHolderResponse]


class RemovedSeriesAliasResponse(BaseModel):
    """A removed title with what it stood for; one entry for each season."""

    title: str
    season: int | None
    scene_season: int | None


class SeriesAliasesResponse(BaseModel):
    key: str
    aliases: list[SeriesAliasResponse]
    #: Titles a person removed in the alias editor, which a refresh does not
    #: add back from the provider. Listing one in ``aliases`` again
    #: restores it. Kept until then: a provider that does not list a
    #: title today may list it after a switch of provider.
    removed: list[RemovedSeriesAliasResponse]


class SceneNumberResponse(BaseModel):
    """How release names number one episode where they differ from TVDB."""

    #: The episode's key.
    episode: str
    #: The scene season and episode number, given together; null when only an
    #: absolute number is.
    season: int | None
    number: int | None
    #: The scene absolute number; null when none is entered.
    absolute: int | None
    #: Where this row came from: ``manual`` (entered by a person) or ``thexem``.
    source: Literal["manual", "thexem"] = "manual"
    #: True when TheXEM extrapolated the number beyond its last mapped episode.
    unverified: bool = False


class SeriesSceneNumbersResponse(BaseModel):
    key: str
    #: The episodes whose release names do not follow TVDB, in episode order.
    scene_numbers: list[SceneNumberResponse]


class TagAssignmentResponse(BaseModel):
    owner: str
    key: str
    tag_ids: list[int]


class TagRemovedResponse(BaseModel):
    id: int
    removed: bool


class BulkEditOutcomeResponse(BaseModel):
    """What one target in a bulk edit ended up doing."""

    target: str
    applied: bool
    #: The host's own reason this target was not edited; null when it was.
    error: str | None


class BulkEditResponse(BaseModel):
    """Every target's outcome from one bulk edit, applied or not."""

    applied: int
    failed: int
    outcomes: list[BulkEditOutcomeResponse]


class ManualImportCandidateResponse(BaseModel):
    """One library target's preferred reading of a scanned file (ADR-0047)."""

    target: str
    owner: str
    key: str
    kind: str
    title: str
    year: int | None
    item_keys: list[str]
    item_labels: list[str]
    #: The items as a row names them: one by label and name, several shortened
    #: to sections and ranges; empty when the title already says it.
    item_summary: str
    #: The section every one of the items sits in; null when there is not one.
    group: ItemGroupResponse | None


class ManualImportReadingResponse(BaseModel):
    """The title a file's name or folder states, in the library or not."""

    title: str
    year: int | None


class ManualImportPreviewResponse(BaseModel):
    """What importing one unit as the stated items would do; nothing is written.

    ``ready`` imports, ``already_imported`` is a no-op the host recognized, and
    ``blocked`` carries the reason the import would be refused. ``warning`` is
    non-empty when a download for these items is still in progress: it imports
    over this file later only if it is an upgrade of it.
    """

    path: str
    target: str | None
    item_keys: list[str]
    status: Literal["ready", "already_imported", "blocked"]
    destination: str | None
    quality: str | None
    reason: str
    warning: str = ""
    #: Every file's destination for an item of several; empty for one file.
    destinations: list[str]


class ManualImportPartResponse(BaseModel):
    """One file of an item of several, at the position it is imported at."""

    path: str
    size: int
    position: int


class ManualImportFileResponse(BaseModel):
    """One importable unit below the scanned folder, with its reading.

    A unit is one file, or the files of one item: ``path`` is then the first,
    ``size`` their total and ``parts`` lists them. ``reason`` says why a person
    must look, when the files say so.
    """

    path: str
    size: int
    match: Literal["matched", "ambiguous", "unmatched"]
    candidates: list[ManualImportCandidateResponse]
    #: The single match's preview; null when a person must choose.
    proposal: ManualImportPreviewResponse | None
    #: What an unmatched file says it is; null when it states no title.
    reading: ManualImportReadingResponse | None
    #: Empty for one file.
    parts: list[ManualImportPartResponse]
    reason: str


class ManualImportScanResponse(BaseModel):
    folder: str
    files: list[ManualImportFileResponse]
    #: More files or folders exist than the bounded scan reports.
    truncated: bool


class ManualImportResultResponse(BaseModel):
    """One reviewed file's import outcome."""

    path: str
    target: str
    item_keys: list[str]
    status: Literal["imported", "already_imported", "failed"]
    destination: str | None
    message: str
    #: As a preview's.
    destinations: list[str]


class ManualImportRunResponse(BaseModel):
    imported: int
    already_imported: int
    failed: int
    results: list[ManualImportResultResponse]


class FileOrganizationTargetResponse(BaseModel):
    owner: str
    key: str


class FileOrganizationEntryResponse(BaseModel):
    id: str
    item_keys: list[str]
    item_labels: list[str]
    source: str
    destination: str | None
    status: Literal["ready", "unchanged", "blocked", "moved", "failed"]
    message: str


class FileOrganizationOperationResponse(BaseModel):
    id: str
    target: FileOrganizationTargetResponse
    state: Literal["previewed", "queued", "running", "completed", "partial", "interrupted"]
    job_id: int | None
    created: str
    selected_entry_ids: list[str]
    entries: list[FileOrganizationEntryResponse]


class FileOrganizationOperationsResponse(BaseModel):
    operations: list[FileOrganizationOperationResponse]


class CleanupTargetResponse(BaseModel):
    owner: str
    key: str


class CleanupScanResponse(BaseModel):
    id: str
    instance_key: str
    age_days: int
    state: Literal["queued", "running", "completed", "failed", "interrupted"]
    job_id: int
    created: str
    completed: str | None
    expires_at: str | None
    user_count: int
    message: str
    row_count: int


class CleanupScansResponse(BaseModel):
    scans: list[CleanupScanResponse]


class CleanupCandidateResponse(BaseModel):
    target: CleanupTargetResponse
    title: str
    preset: CleanupPreset
    status: Literal[
        "candidate",
        "excluded",
        "protected",
        "watched",
        "young",
        "unknown",
        "unmatched",
        "ambiguous",
        "stale",
        "unavailable",
    ]
    reason: str
    #: What the scan decided and why, beside ``status``: a stale or unavailable
    #: read, or an excluded target, keeps the verdict it was given.
    verdict: Literal[
        "candidate", "protected", "watched", "young", "unknown", "unmatched", "ambiguous"
    ]
    verdict_reason: str
    match_reason: str
    external_id: str | None
    added_at: str | None
    age_days: int | None
    size_bytes: int
    file_count: int
    excluded: bool


class CleanupCandidatePageResponse(BaseModel):
    scan: CleanupScanResponse
    items: list[CleanupCandidateResponse]
    total: int
    offset: int
    limit: int


class CleanupExclusionResponse(BaseModel):
    target: CleanupTargetResponse
    excluded: bool


class HealthCheckResponse(BaseModel):
    """One host, storage or provider component's latest observed state (ADR-0049).

    ``stale`` means the observation is older than the report's
    ``stale_after_seconds``; ``unknown`` means it was never observed. Neither is
    healthy. ``guidance`` is a stable recovery code the client words itself.
    """

    id: str
    category: Literal["host", "storage", "provider"]
    component: str
    kind: str | None
    key: str | None
    status: Literal["ok", "warning", "error", "disabled", "unknown"]
    stale: bool
    message: str
    guidance: str | None
    checked_at: str | None
    duration_ms: int | None


class HealthRunResponse(BaseModel):
    """The latest health-check job, queued, running or finished."""

    id: str
    state: str
    created: str
    started: str | None
    ended: str | None
    message: str


class HealthReportResponse(BaseModel):
    checks: list[HealthCheckResponse]
    run: HealthRunResponse | None
    running: bool
    checked_at: str | None
    stale_after_seconds: int


class DiskLocationResponse(BaseModel):
    """A configured storage location: the data directory or a root folder."""

    kind: Literal["data-directory", "root-folder"]
    key: str | None
    path: str


class DiskSpaceResponse(BaseModel):
    """One filesystem with every configured location on it.

    ``free_bytes`` and ``total_bytes`` are null when the location could not be
    read within the local check deadline (missing, unreadable or hung).
    """

    locations: list[DiskLocationResponse]
    free_bytes: int | None
    total_bytes: int | None


class HostStatusResponse(BaseModel):
    """What this host is, since when it runs, and the space where it keeps files."""

    version: str
    started_at: str
    uptime_seconds: int
    data_directory: str
    python_version: str
    sqlite_version: str
    disks: list[DiskSpaceResponse]


class ReleaseResponse(BaseModel):
    """One published Solarr release; ``notes`` is Markdown."""

    version: str
    published_at: str | None
    url: str
    notes: str


class UpdateReportResponse(BaseModel):
    """The running version against the published releases (ADR-0087).

    ``releases`` holds every newer release, newest first. With none, it holds
    the release this version is or was built after. ``unknown`` is a version or
    a release list the host does not have, and ``failed`` a last request that
    did not work, so the rest is what an earlier one found.
    """

    current_version: str
    #: Built from a commit that is not a release.
    development: bool
    status: Literal["available", "current", "unknown", "off"]
    latest_version: str | None
    latest_published_at: str | None
    releases: list[ReleaseResponse]
    checked_at: str | None
    failed: bool


class DiagnosticEntryResponse(BaseModel):
    """One redacted host log record."""

    id: int
    time: str
    level: Literal["info", "warning", "error"]
    component: str
    message: str


class LogFileResponse(BaseModel):
    """One of the host's rotating log files (ADR-0049)."""

    name: str
    size: int
    modified: str


class LogSettingsResponse(BaseModel):
    """The saved log level and the log files present, current file first.

    ``files`` is empty on a host started without a log directory.
    """

    level: Literal["info", "debug"]
    files: list[LogFileResponse]


class RefreshResponse(BaseModel):
    """What one catalog refresh changed (ADR-0056)."""

    title: str
    #: Items the provider lists that the catalog did not have.
    added: int
    #: Items kept although the provider no longer lists them.
    retained: int


class SearchSweepResponse(BaseModel):
    """The periodic missing and cutoff search (ADR-0055).

    ``last_started`` is null before the first pass; ``last_finished`` is null
    while a pass runs. ``next_due`` is null while the sweep is off, and in the
    past when the next pass waits for the scheduler's next check.
    ``running`` is false on a host started without scheduled tasks, where no
    pass happens on its own.
    """

    enabled: bool
    interval_hours: int
    budget: int
    running: bool
    last_started: str | None
    last_finished: str | None
    last_summary: str
    next_due: str | None


class RssSyncResponse(BaseModel):
    """RSS sync of each indexer's recent releases (ADR-0057).

    ``last_started`` is null before the first pass; ``last_finished`` is null
    while a pass runs. ``next_due`` is null while RSS sync is off, and in the
    past when the next pass waits for the scheduler's next check.
    ``running`` is false on a host started without scheduled tasks.
    """

    enabled: bool
    interval_minutes: int
    running: bool
    last_started: str | None
    last_finished: str | None
    last_summary: str
    next_due: str | None


class StalledDownloadsResponse(BaseModel):
    """Stalled download handling (ADR-0064): off, a stall is only displayed."""

    enabled: bool
    timeout_minutes: int


class UnmonitorDeletedResponse(BaseModel):
    """Unmonitor deleted items (ADR-0078): off, as upstream's default.

    A refresh forgets the record of a file deleted outside Solarr either way;
    on, its item also stops being monitored, so it is not acquired again: the
    episode, as upstream's *Unmonitor Deleted Episodes*, or the movie, as
    *Unmonitor Deleted Movies*.
    """

    enabled: bool


class UpdateCheckSettingsResponse(BaseModel):
    """Whether the host may ask GitHub for newer releases (ADR-0087)."""

    enabled: bool


class SceneNumberingSettingsResponse(BaseModel):
    """Automatic per-episode scene numbering from TheXEM (ADR-0080): on by default."""

    enabled: bool


class CompletedDownloadsResponse(BaseModel):
    """Completed download handling (ADR-0071): off, imported transfers stay in the client.

    On, each imported transfer is removed with its data once its client is
    finished with it, as upstream's *Remove Completed*.
    """

    remove: bool


class UnusedTransferResponse(BaseModel):
    """One finished download no library file uses (ADR-0071).

    ``name``, ``size`` and ``ratio`` are what the client reported, null when it
    did not. ``acquisition`` is the newest queue entry bound to it, if any.
    """

    client: str
    client_name: str
    handle: str
    name: str | None
    size: int | None
    ratio: float | None
    seed_goal_met: bool | None
    acquisition: str | None


class UnlistedClientResponse(BaseModel):
    """A download client whose downloads are not in the list, and why."""

    client: str
    client_name: str
    reason: str


class UnusedTransfersResponse(BaseModel):
    transfers: list[UnusedTransferResponse]
    unlisted: list[UnlistedClientResponse]


class RemovedTransferResponse(BaseModel):
    """One chosen download's answer: removed with its data, or why it was left."""

    client: str
    handle: str
    removed: bool
    error: str | None


class RemovedTransfersResponse(BaseModel):
    removed: int
    failed: int
    outcomes: list[RemovedTransferResponse]


class ExtraFilesResponse(BaseModel):
    """Whether an import brings subtitle files along (ADR-0069); off by default."""

    import_extra_files: bool
    #: Comma separated, as saved: ``srt, ass``.
    extensions: str


class SeasonPacksResponse(BaseModel):
    """How much of a season pack must be new or better for an automatic grab (ADR-0085)."""

    #: ``all`` by default, ``threshold`` for a share of the episodes, or ``any``.
    upgrade: PackUpgradeMode
    #: Percent of the pack's episodes, read only by ``threshold``.
    threshold: int


class DiagnosticEntryPageResponse(BaseModel):
    """A page of the bounded diagnostic log, newest first.

    ``components`` lists every component present in the retained log, and
    ``capacity`` is how many entries the host retains at most.
    """

    items: list[DiagnosticEntryResponse]
    page: int
    page_size: int
    pages: int
    total: int
    components: list[str]
    capacity: int


class NamingTokenResponse(BaseModel):
    """One token a naming template accepts (ADR-0050)."""

    name: str
    #: Whether the token takes a zero-padding format, as in ``{season:00}``.
    numeric: bool


class NamingFieldResponse(BaseModel):
    """One naming setting a media module declares, with its saved value."""

    key: str
    role: Literal["folder", "file", "choice"]
    value: str
    default: str
    tokens: list[NamingTokenResponse]
    choices: list[str]


class NamingExampleResponse(BaseModel):
    """One sample destination, relative to the root folder it is filed under."""

    key: str
    path: str


class NamingSchemeResponse(BaseModel):
    """One library owner's naming settings and the destinations they produce."""

    owner: str
    fields: list[NamingFieldResponse]
    examples: list[NamingExampleResponse]


class NamingSettingsResponse(BaseModel):
    schemes: list[NamingSchemeResponse]


class NamingPreviewResponse(BaseModel):
    """What saving would do: refusals per setting, or the sample destinations.

    ``examples`` is empty whenever ``problems`` is not, because a sample from a
    template the host would refuse is a destination nothing will ever write.
    """

    owner: str
    values: dict[str, str]
    problems: dict[str, str]
    examples: list[NamingExampleResponse]


class MediaAnalysisResponse(BaseModel):
    """*Analyse video files* (ADR-0070); on by default, as upstream."""

    enabled: bool
    #: The ffprobe the host runs; null when none was found.
    ffprobe: str | None


class VideoTrackResponse(BaseModel):
    codec: str
    codec_tag: str
    profile: str
    width: int
    height: int
    bit_depth: int
    fps: float
    #: Bits per second; 0 where the file states none.
    bitrate: int
    #: ``Progressive`` or ``Interlaced``.
    scan_type: str
    #: ``none``, ``pq10``, ``hdr10``, ``hdr10-plus``, ``hlg10`` or a
    #: ``dolby-vision`` form.
    hdr: str


class AudioTrackResponse(BaseModel):
    codec: str
    codec_tag: str
    profile: str
    channels: int
    channel_layout: str
    bitrate: int
    #: ISO 639-2 as the file states it; empty where it states none.
    language: str
    title: str


class SubtitleTrackResponse(BaseModel):
    codec: str
    language: str
    title: str
    forced: bool
    hearing_impaired: bool


class MediaFactsResponse(BaseModel):
    """What ffprobe read from one file."""

    container: str
    duration_seconds: float
    video: VideoTrackResponse | None
    audio: list[AudioTrackResponse]
    subtitles: list[SubtitleTrackResponse]


class ItemMediaPartResponse(BaseModel):
    """One file of an item and what is known about its contents."""

    path: str
    state: Literal["pending", "analysed", "failed", "skipped", "missing", "off"]
    analysed: str | None
    media: MediaFactsResponse | None
    error: str | None


class ItemMediaResponse(BaseModel):
    """One item's file and what is known about its contents.

    The file is the item's first; ``parts`` answers the same for each of them.

    ``state`` says whether looking again can change the answer: only a
    ``pending`` file is waiting for a reading. ``analysed`` carries ``media``,
    ``failed`` carries ``error``; ``skipped`` is a disc image or stream stub
    upstream never probes, ``missing`` a file not on disk, and ``off`` a file
    no reading is coming for while analysis is off or no ffprobe is found.
    """

    item: str
    path: str
    state: Literal["pending", "analysed", "failed", "skipped", "missing", "off"]
    analysed: str | None
    media: MediaFactsResponse | None
    error: str | None
    parts: list[ItemMediaPartResponse]
