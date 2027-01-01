"""Native API response and request models for library."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from solarr.api.acquisitions.models import QueueRowResponse
from solarr.api.item_files.models import FileRemovalOutcomeResponse, ItemFileResponse
from solarr.api.manual_import.models import ItemGroupResponse
from solarr.library.media_types import CoverAspect
from solarr.requests.resolve import UnavailableReason
from solarr.requests.status import OperatorTargetStatus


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


class TargetNumberingResponse(BaseModel):
    """How a target's items are numbered in release and file names (ADR-0098).

    ``current`` is one of ``choices``, the owning module's vocabulary: for a
    series, ``standard``, ``daily`` and ``anime``. ``suggested`` is the choice
    its metadata speaks for where that is another one, else null.
    """

    current: str
    choices: list[str]
    suggested: str | None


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


class ItemDescriptionResponse(BaseModel):
    """What the stored metadata tells of one item beyond its name and date."""

    item: str
    overview: str
    #: The item's image route serves it; a source's address is not sent (ADR-0038).
    has_image: bool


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
    #: An audiobook's author, or null where none is stated.
    author: str | None
    #: An audiobook's narrator, or null where none is stated.
    narrator: str | None
    #: Total duration in minutes; null when unknown.
    runtime_minutes: int | None


class LibraryFieldResponse(BaseModel):
    """One Library field of the host's catalog.

    ``id`` names the field in ``sort`` and in saved view options; ``format``
    says how its value is written (``text``, ``year``, ``kind``, ``count``,
    ``flag``, ``bytes``, ``date``, ``instant``, ``rating``, ``path``,
    ``duration``). A field is offered as a sort only when ``sortable``: the
    host then orders the whole library by it before paging.
    ``descending_first`` is the direction a fresh sort on the field starts
    from. ``media_kinds`` lists the presentation kinds the field applies to, or
    null when it applies to all kinds.
    """

    id: str
    format: str
    sortable: bool
    filterable: bool
    descending_first: bool
    media_kinds: list[str] | None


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
    #: Null where the owning media type has no choice of numbering (a movie).
    numbering: TargetNumberingResponse | None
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


class AddedTargetResponse(BaseModel):
    """What an add addressed, and whether this request is what created it."""

    target: str
    owner: str
    key: str
    kind: str
    created: bool


class DefaultLibraryViewsResponse(BaseModel):
    """Default Library layout fields for one media kind."""

    table_columns: list[str]
    list_facts: list[str]
    poster_facts: list[str]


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
    #: How cover art for this kind should be framed in the UI.
    cover_aspect: CoverAspect
    #: Default Library layout fields when browsing this kind.
    default_library_views: DefaultLibraryViewsResponse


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


class RefreshResponse(BaseModel):
    """What one catalog refresh changed (ADR-0056)."""

    title: str
    #: Items the provider lists that the catalog did not have.
    added: int
    #: Items kept although the provider no longer lists them.
    retained: int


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


class BulkRemovalBody(BaseModel):
    """Titles selected for one removal decision; physical deletion is opt-in."""

    targets: list[str]
    delete_files: bool = False


class LibraryResolveResponse(BaseModel):
    """Operator identity resolution for one external identifier."""

    target: str | None
    native: MetadataIdentifierResponse | None
    addable: bool
    unavailable_reason: UnavailableReason | None
    refused_parts: list[str]


class LibraryResolveBatchItem(BaseModel):
    """One external identifier to match locally against the library."""

    model_config = ConfigDict(extra="forbid")

    kind: str = Field(max_length=32)
    namespace: str = Field(max_length=64)
    value: str = Field(max_length=256)


class LibraryResolveBatchBody(BaseModel):
    """Bounded local-only batch lookup of external identifiers."""

    model_config = ConfigDict(extra="forbid")

    items: list[LibraryResolveBatchItem] = Field(max_length=50)


class LibraryResolveBatchMatchResponse(BaseModel):
    """One unambiguous local library match and its operator status."""

    kind: str
    namespace: str
    value: str
    target: str
    status: OperatorTargetStatus
    so_far: bool
    files: int
    items: int


class LibraryResolveBatchResponse(BaseModel):
    """Matches found locally with zero outbound provider calls."""

    matches: list[LibraryResolveBatchMatchResponse]
