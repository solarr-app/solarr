"""Common values and the structural media-type module contract (ADR-0015)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from enum import StrEnum
from pathlib import Path
from typing import TYPE_CHECKING, Protocol, runtime_checkable

from solarr_parser import ParsedRelease

from .reader import ReleaseReader, ReleaseReading, require_video_detail

if TYPE_CHECKING:
    from solarr.media.info import MediaFacts
    from solarr_plugin_api import Release, ReleaseNfo

    from .content import ImportUnit


def _require_non_blank(value: str, field: str) -> None:
    if not value.strip():
        raise ValueError(f"{field} must be non-blank")


@dataclass(frozen=True, slots=True)
class LibraryTarget:
    """Opaque identity of one title-bearing scope owned by a media module."""

    owner: str
    key: str

    def __post_init__(self) -> None:
        _require_non_blank(self.owner, "LibraryTarget.owner")
        _require_non_blank(self.key, "LibraryTarget.key")


@dataclass(frozen=True, slots=True)
class MediaItem:
    """Smallest unit independently monitored, acquired, and upgraded."""

    target: LibraryTarget
    key: str

    def __post_init__(self) -> None:
        _require_non_blank(self.key, "MediaItem.key")


class TargetProvenance(StrEnum):
    DISCOVERED = "discovered"
    SCOPED = "scoped"


@dataclass(frozen=True, slots=True)
class TargetEvaluation:
    target: LibraryTarget
    provenance: TargetProvenance


@dataclass(frozen=True, slots=True)
class MediaClaim:
    """Ephemeral, target-local evidence that a release covers some items."""

    target: LibraryTarget
    reading: ReleaseReading
    items: tuple[MediaItem, ...]

    @property
    def interpretation(self) -> ParsedRelease:
        """Typed video-module accessor over ``reading.detail``."""

        return require_video_detail(self.reading)


class MediaTypeModule(Protocol):
    """Operations owned by a media type while core coordinates opaque values."""

    @property
    def owner(self) -> str: ...

    @property
    def reader(self) -> ReleaseReader: ...

    def possible_targets(
        self,
        release_value: str,
        neutral: tuple[ReleaseReading, ...],
    ) -> tuple[LibraryTarget, ...]: ...

    def targets(self) -> tuple[LibraryTarget, ...]:
        """Every target this module owns, so core can sweep without naming kinds."""
        ...

    def parser_context(self, target: LibraryTarget) -> object: ...

    def expand(self, target: LibraryTarget) -> tuple[MediaItem, ...]: ...

    def claims(
        self,
        evaluation: TargetEvaluation,
        interpretations: tuple[ReleaseReading, ...],
    ) -> frozenset[MediaClaim]: ...

    def select(
        self,
        target: LibraryTarget,
        claims: frozenset[MediaClaim],
    ) -> tuple[MediaClaim, ...]:
        """One target's claims ordered best-first, deterministically.

        The first element is the module's reading of the release (ADR-0023).
        Registration order and parser candidate order are forbidden inputs;
        the ordering comes from the module's own record data.
        """
        ...


@dataclass(frozen=True, slots=True)
class WantedExclusions:
    """Items of one target its media type's Wanted lists leave out.

    Item keys, opaque to core: only the module knows why its upstream leaves
    them out (for series: an episode not yet aired, a special).
    """

    #: Not listed as missing while they have no file: not released yet.
    unreleased: frozenset[str] = frozenset()
    #: Not listed as cutoff unmet while their file is below the cutoff.
    no_cutoff: frozenset[str] = frozenset()


@dataclass(frozen=True, slots=True)
class MonitoringChange:
    """What stops being monitored when files leave the disk.

    ``target`` is the target's own flag, ``None`` to leave it; ``items`` maps
    item keys to their flag.
    """

    target: bool | None
    items: dict[str, bool]


@runtime_checkable
class LostFileModule(Protocol):
    """A media type's answer to what a file deleted outside Solarr unmonitors.

    Upstream differs by media type: the episode is unmonitored for a series,
    the movie itself for a movie (ADR-0078). A module without it unmonitors the items themselves.
    """

    def lost_file_monitoring(
        self, target: LibraryTarget, item_keys: frozenset[str]
    ) -> MonitoringChange: ...


@runtime_checkable
class ClaimScopedModule(Protocol):
    """A media-type module with rules for a claim wider than a request.

    Core accepts a release whose preferred claim covers any requested item,
    as upstream's ``EpisodeRequestedSpecification``; what more a claim must
    satisfy, and which of two equal releases is better, is the media type's.
    A module that does not implement it adds no rule and no preference.
    """

    def claim_mismatch(self, claim: MediaClaim, requested: frozenset[MediaItem]) -> str | None:
        """Why this claim is never the release for the request, even by a person's choice."""
        ...

    def claim_refusal(
        self, claim: MediaClaim, requested: frozenset[MediaItem], today: date
    ) -> str | None:
        """Why automatic acquisition refuses the claim; a person may still grab it."""
        ...

    def claim_preference(self, claim: MediaClaim) -> tuple[int, ...]:
        """Higher is better, compared after the protocol and before peers or age."""
        ...

    def claim_pack(self, claim: MediaClaim) -> str | None:
        """What a refusal calls the claim's items when the release is a pack
        that brings a file for each of them, or None when it is not one.

        Only a pack may be taken for some of its items (ADR-0085): its files
        import one by one, so a present file can be kept.
        """
        ...


@runtime_checkable
class ImportScopedModule(Protocol):
    """A media-type module with rules for one video of a completed transfer.

    Core matches each video to the items its module reads from its path and
    refuses what the grab did not cover or would not upgrade; whether the
    reading itself can be trusted for this transfer is the media type's. A
    module that does not implement it adds no rule.
    """

    def import_refusal(
        self, requested: frozenset[MediaItem], own: MediaClaim | None, folder: str
    ) -> str | None:
        """Why a video of a transfer grabbed for ``requested`` is not imported
        automatically; a person may still import it by hand.

        ``own`` is the reading of the video's own file name, or None when the
        name says nothing about the target; ``folder`` is the name of the
        folder holding the video.
        """
        ...

    def restates_grab(self, own: MediaClaim, grabbed: ReleaseReading) -> bool:
        """Whether ``own``, the reading of a transfer's only video, is the
        ``grabbed`` release's numbering spelled another way, so the video is
        that release's file."""
        ...


@runtime_checkable
class WantedScopedModule(Protocol):
    """A media-type module whose Wanted lists leave some items out.

    A module that does not implement it lists every item, as upstream does for movies.
    """

    def wanted_exclusions(self, target: LibraryTarget, today: date) -> WantedExclusions: ...


@dataclass(frozen=True, slots=True)
class UnitVerdict:
    """What the probe of a finished download says of one unit."""

    quality: str | None = None  # what the files are; None keeps the release's
    refusal: str | None = None  # why they are not the requested item's
    unproven: str | None = None  # what is not known, so nothing may be replaced


@runtime_checkable
class ImportVerifyingModule(Protocol):
    """A module that checks a finished download before it replaces files."""

    @property
    def content_noun(self) -> str:
        """What a message calls what its files hold, such as ``audio``."""
        ...

    def length_known(self, items: tuple[MediaItem, ...]) -> bool:
        """Whether ``verify_unit`` can hold a download's length against one on
        record, so that it needs no reading of the present files."""
        ...

    def settle_units(
        self, items: tuple[MediaItem, ...], files: Sequence[Path], facts: Mapping[Path, MediaFacts]
    ) -> ImportUnit | None:
        """The download's one unit, from its probed files; None when it holds no content."""
        ...

    def verify_unit(
        self,
        items: tuple[MediaItem, ...],
        unit: ImportUnit,
        facts: Mapping[Path, MediaFacts],
        release_quality: str | None,
        present: Sequence[MediaFacts | None] = (),
    ) -> UnitVerdict:
        """``present`` holds the stored reading of each file the items have now,
        None where it is unknown or the file is missing; empty when they have none."""
        ...


@runtime_checkable
class FutureScopedModule(Protocol):
    """A media-type module whose titles can be monitored for future items only.

    A module that does not implement it has no ``future`` monitoring preset.
    """

    def future_items(self, target: LibraryTarget, today: date) -> frozenset[str]:
        """The keys of the items that preset monitors."""
        ...


@runtime_checkable
class ReleaseEnrichingModule(Protocol):
    """A media-type module that can ask for a release's NFO when facts are unclear."""

    def needs_release_nfo(
        self, claim: MediaClaim, requested: frozenset[MediaItem], refusal: str | None
    ) -> bool: ...

    def needs_discovery_nfo(self, claims: frozenset[MediaClaim]) -> bool: ...

    def apply_release_nfo(self, release: Release, nfo: ReleaseNfo) -> Release: ...
