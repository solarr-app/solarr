"""Native API response and request models for acquisitions."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, Field, FiniteFloat

from solarr.api.item_files.models import ItemFileResponse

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
