"""Durable acquisition state: the queue's values and its history (ADR-0022 D4).

These are values, not rows and not transport shapes, so the storage adapter and
the acquisition service can share them without either importing the other. The
target and its items are opaque owner/key strings here exactly as they are in
core: rehydrating an acquisition re-expands the target through its owning
module rather than reading any media-kind field back out of a core table.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from solarr.media import LibraryTarget
from solarr_plugin_api import Release

# The message an automatic search returns when it adopted a transfer already
# active for the same release rather than starting another. Display text only:
# whether a search reused a transfer is ``AutomaticResult.reused``.
REUSED_TRANSFER = "reused active transfer"

__all__ = [
    "REUSED_TRANSFER",
    "AcquisitionRecord",
    "AcquisitionState",
    "AcquisitionSummary",
    "AcquisitionTransition",
    "AutomaticResult",
    "DispatchStatusUnknown",
    "ImportUnfinishedError",
    "QueueEntryNotDropped",
    "RejectedRelease",
    "RejectionCategory",
    "RemovedEntry",
    "SearchFailure",
]


class DispatchStatusUnknown(RuntimeError):
    """A download client add outlived its deadline: it may or may not have started.

    Its own type, so the search operation records the outcome as uncertain
    without comparing the message.
    """

    def __init__(self) -> None:
        super().__init__("download dispatch status is unknown")


class QueueEntryNotDropped(Exception):
    """The download client was dealt with, but the queue entry could not be dropped.

    Carries what the client was asked and did, because by now that has
    happened: a caller must not report the transfer and its data as untouched.
    The storage error is the cause.
    """

    def __init__(self, acquisition_id: str, *, client_told: bool, deleted_data: bool) -> None:
        super().__init__(f"queue entry {acquisition_id} could not be dropped")
        self.acquisition_id = acquisition_id
        self.client_told = client_told
        self.deleted_data = deleted_data


class ImportUnfinishedError(RuntimeError):
    """A change refused while an import of the title or download is unfinished (ADR-0091)."""


@dataclass(frozen=True, slots=True)
class UnfinishedImport:
    """Why a title's import is still open, as a person reads it."""

    reason: str
    #: It will not finish on its own, so removing the title without its files
    #: is a way out worth naming.
    stuck: bool = False
    #: Only a person can end it, and ``reason`` says how.
    needs_person: bool = False

    def refusal(self, then: str) -> str:
        """The refusal of a change, ``then`` saying when it can be made."""

        if self.needs_person:
            return f"an import of this title is unfinished and {self.reason}"
        return f"an import of this title is unfinished ({self.reason}); {then}"


class RejectionCategory(StrEnum):
    """Which gate refused a release, as a stable code beside its reason.

    The reason is English for a person; the category is what a client groups
    refusals by and picks a next step from, so it never parses the reason.
    """

    #: The release is not this title, not the requested items, or the wrong pack.
    MISMATCH = "mismatch"
    #: Its quality is unknown or not in the profile.
    QUALITY = "quality"
    #: It lacks the profile's language.
    LANGUAGE = "language"
    #: Its custom-format score is below the profile's minimum.
    FORMAT_SCORE = "format_score"
    #: It does not improve on the file already present.
    NOT_UPGRADE = "not_upgrade"
    #: It is outside the quality's size limits.
    SIZE = "size"
    #: It has fewer seeders than its indexer's minimum.
    SEEDERS = "seeders"
    #: A person blocked it.
    BLOCKLISTED = "blocklisted"
    #: What it covers is already downloading.
    DOWNLOADING = "downloading"
    #: Its download link failed, or it was recorded before categories existed.
    OTHER = "other"


@dataclass(frozen=True, slots=True)
class RejectedRelease:
    title: str
    indexer: str
    reason: str
    category: RejectionCategory = RejectionCategory.OTHER


class AcquisitionState(StrEnum):
    """The acquisition machine of ADR-0021 Decision 4, minus the transient search."""

    GRABBED = "grabbed"
    IMPORTED = "imported"
    FAILED = "failed"


#: The states an update may write over each stored state. A retry is a
#: new acquisition, so a settled one is only ever rewritten in place (its
#: message, its transfer unbound); a grabbed one settles or stays grabbed.
ACQUISITION_TRANSITIONS: Mapping[AcquisitionState, frozenset[AcquisitionState]] = {
    AcquisitionState.GRABBED: frozenset(
        {AcquisitionState.GRABBED, AcquisitionState.IMPORTED, AcquisitionState.FAILED}
    ),
    AcquisitionState.IMPORTED: frozenset({AcquisitionState.IMPORTED}),
    AcquisitionState.FAILED: frozenset({AcquisitionState.FAILED}),
}


class SearchFailure(StrEnum):
    """Why a search led to no transfer, as a stable code beside its message.

    Decided once, with the search, like the rejections. The message is English
    for a person; a caller deciding what to do next reads this and never parses
    the message. A record whose release the client refused has none: the
    search did not fail, the client did.
    """

    #: No indexer carries the target's tags.
    NO_ELIGIBLE_INDEXERS = "no_eligible_indexers"
    #: Every eligible indexer was backed off or failed: nobody could be asked.
    INDEXERS_UNAVAILABLE = "indexers_unavailable"
    #: Indexers answered and every release was refused.
    NOTHING_ACCEPTED = "nothing_accepted"
    #: No indexer returned a release at all.
    NO_CANDIDATES = "no_candidates"
    #: The download link of every release tried failed; the client is not at fault.
    RELEASE_NOT_FETCHED = "release_not_fetched"


@dataclass(frozen=True, slots=True)
class ImportFailure:
    """One file an import could not place, by its name in the transfer.

    ``unseen`` is a file the download client names that is not there for this
    host, which its settings or the mounts fix.
    """

    file: str
    reason: str
    unseen: bool = False


@dataclass(frozen=True, slots=True)
class AcquisitionRecord:
    id: str
    target: LibraryTarget
    item_keys: tuple[str, ...]
    state: AcquisitionState
    query: str
    message: str
    profile: str = ""
    quality: str | None = None
    format_score: int = 0
    matched_formats: tuple[str, ...] = ()
    release: Release | None = None
    indexer: str | None = None
    download_client: str | None = None
    handle: str | None = None
    rejections: tuple[RejectedRelease, ...] = ()
    files: tuple[str, ...] = ()
    superseded_by: str | None = None
    superseded_at: datetime | None = None
    superseded_reason: str | None = None
    #: A person chose this release (an interactive grab), not a search, RSS
    #: sync or the sweep. An import failure can block it without automatically
    #: searching for a replacement.
    manual: bool = False
    #: Why its search chose no release; None when it chose one, and for
    #: records written before this was stored.
    search_failure: SearchFailure | None = None
    #: The files its last import could not place. A grabbed record
    #: with any is partially imported and retrying: what was placed stays
    #: placed, and its items stay live. Empty once an import places them all.
    import_failures: tuple[ImportFailure, ...] = ()
    #: How many leading segments of its stored layout are the title's folder.
    folder_depth: int = 1


@dataclass(frozen=True, slots=True)
class AutomaticResult:
    """What one automatic search produced, with how it got there.

    ``reused`` is true when the chosen release was already transferring under
    an acquisition of the same items, so that acquisition is returned rather
    than a new one. It is a fact about this search, not about the record, so it
    is not stored with it.
    """

    record: AcquisitionRecord
    reused: bool = False


@dataclass(frozen=True, slots=True)
class AcquisitionSummary:
    """What a list filters and orders an acquisition by, and nothing else.

    A record carries every release its search turned down, which is most of
    what the store holds. A list decides over all of its acquisitions and shows
    a page of them, so it reads these and hydrates only the page.
    """

    id: str
    target: LibraryTarget
    item_keys: tuple[str, ...]
    state: AcquisitionState
    #: Whether a release is recorded: ``AcquisitionRecord.release is not None``.
    released: bool


@dataclass(frozen=True, slots=True)
class RemovedEntry:
    """What one acquisition was about, kept for its history once it is removed."""

    target: LibraryTarget
    item_keys: tuple[str, ...]
    query: str
    quality: str | None
    format_score: int
    release_title: str | None


@dataclass(frozen=True, slots=True)
class AcquisitionTransition:
    """One recorded step of one acquisition.

    History is append-only and separate from the queue: the queue answers what
    is happening, history answers what happened, and the two are not the same
    question once a file has been replaced.

    ``recorded`` is the UTC instant the host wrote the step down, and is null
    only for a step written before the host recorded one at all. An unknown
    time is carried as unknown rather than filled in, because a row whose time
    was never measured and a row that happened at the epoch are different
    facts, and history outlives every reader that could tell them apart later.
    """

    position: int
    acquisition_id: str
    state: AcquisitionState
    message: str
    recorded: datetime | None = None
