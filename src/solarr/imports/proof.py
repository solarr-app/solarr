"""What a finished download must show before an import places it, and above all
before it replaces a file (ADR-0091).

``ImportPlacement`` asks, stores and publishes; what is asked of a download
whose module verifies, and how each answer refuses or holds it, is here.
"""

from __future__ import annotations

import logging
import os
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import Protocol

from solarr.files.records import ItemFile
from solarr.media import (
    ContentClassifier,
    ImportUnit,
    ImportVerifyingModule,
    MediaItem,
    UnitCompleteness,
    UnitVerdict,
)
from solarr.media.acquisition_content import (
    NothingToImport,
    TransferNotVisible,
    unfollowed_links,
    unseen_content,
)
from solarr.media.info import MediaFacts
from solarr.policy.decision import DecisionPolicy, revision_key
from solarr.queue import AcquisitionRecord, ImportFailure
from solarr.storage.import_journal import JournalEntry

# The pre-split name, which the diagnostic log shows as the component.
logger = logging.getLogger("solarr.acquisition")

#: A file's size and times, which differ once it is written to again.
type Stamp = tuple[int, int, int]


class Readings(Protocol):
    """What was read of a transfer's files before the host write."""

    @property
    def media(self) -> Mapping[Path, MediaFacts]: ...

    @property
    def refused(self) -> Mapping[Path, str]: ...

    @property
    def unread(self) -> frozenset[Path]: ...

    @property
    def stamps(self) -> Mapping[Path, Stamp]: ...


class ImportRefused(ValueError):
    """The finished download must not be imported: every item's present file is
    at least as good, or its module found it is not what was asked for.

    Upstream leaves such a download in its queue, import blocked, and its queue
    check keeps the next RSS sync from grabbing it again. Solarr fails the
    acquisition, which frees its items, so an automatic one's release is
    blocklisted as a release that can never import, or the next pass grabs it
    again. A manual grab only fails: no automatic pass repeats it.
    """

    def __init__(self, message: str, files: str | None = None) -> None:
        super().__init__(message)
        #: The quality the files are, where verifying them refused them.
        self.files = files


class UnitHeld(Exception):
    """A transfer with a unit the host cannot place yet: nothing of it is."""

    def __init__(self, name: str, reason: str, *, unseen: bool = False) -> None:
        self.failure = ImportFailure(name, f"{name}: {reason}", unseen=unseen)
        super().__init__(self.failure.reason)


def unit_name(unit: ImportUnit, transfer: str) -> str:
    """A unit as a failure names it: its representative file."""

    first = unit.representative or next((part.source for part in unit.parts), None)
    return transfer if first is None else first.name


def require_complete(
    units: Sequence[ImportUnit], transfer: str, unread: frozenset[Path], *, verified: bool = False
) -> None:
    """Refuse a transfer with a unit that is not complete, so none is half-imported.

    One still incomplete waits; one that is invalid never imports; one the
    classifier cannot make out is a person's to import.
    """

    for unit in units:
        incomplete = unit.completeness is UnitCompleteness.INCOMPLETE
        left = [part.source for part in unit.parts if part.source in unread]
        if incomplete or left:
            name = unit_name(unit, transfer)
            reason = (
                unit.reason or "the files are incomplete"
                if incomplete
                else f"{len(left)} of {len(unit.parts)} files are not yet read by ffprobe"
            )
            unseen = any(not os.path.lexists(part.source) for part in unit.parts)
            raise UnitHeld(name, reason, unseen=unseen)
    for unit in units:
        name = unit_name(unit, transfer)
        if unit.completeness is UnitCompleteness.INVALID:
            raise NothingToImport(f"{name}: {unit.reason or 'the files are invalid'}")
    for unit in units:
        name = unit_name(unit, transfer)
        if unit.completeness is UnitCompleteness.AMBIGUOUS:
            reason = f"{name}: {unit.reason or 'the files are ambiguous'}"
            if verified:
                # A verdict on the release, so another one is looked for.
                raise ImportRefused(f"{reason}; import it with manual import")
            raise ValueError(f"{reason}; import them with manual import")


@dataclass(frozen=True, slots=True)
class Proven:
    """A download its module has checked: what to place, and what that rests on."""

    unit: ImportUnit
    #: The module's verdict on the unit against the files the items have
    #: (``ImportVerifyingModule.verify_unit``), asked again before publishing.
    judge: Callable[[Sequence[MediaFacts | None]], UnitVerdict]
    #: No file could be read, so what their suffixes say is a guess.
    guessed: bool
    stamps: Mapping[Path, Stamp]


def require_visible(
    record: AcquisitionRecord, classifier: ContentClassifier, files: Sequence[str]
) -> None:
    """Refuse a transfer without content, and hold one not all there."""

    # A link is never followed, and what it stands for is a part all the same.
    suffixes = classifier.content_suffixes
    if linked := unfollowed_links(files, suffixes):
        links = len(linked)
        total = sum(path.suffix.lower() in suffixes or path in linked for path in map(Path, files))
        what = "the file" if total == 1 else f"{links} of {total} files"
        said = "is a link, which is" if links == 1 else "are links, which are"
        raise UnitHeld(record.query, f"{what} {said} never followed")
    # Both again: reading the sources keeps what these raise to itself.
    if not classifier.classify_transfer(files, requested_items=len(record.item_keys)):
        raise NothingToImport("completed transfer contains no file to import")
    if unseen := unseen_content(files, classifier.content_suffixes):
        raise TransferNotVisible(unseen)


def require_undamaged(readings: Readings) -> None:
    """Refuse a transfer with a file that is no good.

    Before anything is asked of the title, which may be gone, and before
    completeness: an unread file may leave the order unknown, which only holds.
    One still being written has not come this far.
    """

    for path, reason in readings.refused.items():
        raise NothingToImport(f"{path.name}: {reason}")


def check_download(
    record: AcquisitionRecord,
    module: ImportVerifyingModule,
    items: tuple[MediaItem, ...],
    files: Sequence[str],
    readings: Readings,
    named: str | None,
    present: Sequence[MediaFacts | None],
) -> tuple[Proven, str | None]:
    """Settle and verify a visible, undamaged download for ``items``: what was
    proven, and the quality the files are when they say. ``named`` is the
    release name's."""

    unit = module.settle_units(items, tuple(map(Path, files)), readings.media)
    if unit is None:
        raise NothingToImport("completed transfer contains no file to import")
    require_complete((unit,), record.query, readings.unread, verified=True)
    judge = partial(module.verify_unit, items, unit, readings.media, named)
    guessed = not any(part.source in readings.media for part in unit.parts)
    proven = Proven(unit, judge, guessed, readings.stamps)
    verdict = require_replaceable(record, proven, present)
    if verdict.unproven is not None:
        logger.info("import of acquisition %s: %s", record.id, verdict.unproven)
    return proven, verdict.quality


def require_replaceable(
    record: AcquisitionRecord, proven: Proven, present: Sequence[MediaFacts | None]
) -> UnitVerdict:
    """Refuse a download the module's verdict refuses, and hold one that cannot
    be shown to be fit to replace the files the items have."""

    verdict = proven.judge(present)
    if verdict.refusal is not None:
        name = unit_name(proven.unit, record.query)
        raise ImportRefused(f"{name}: {verdict.refusal}", verdict.quality)
    if present and verdict.unproven is not None:
        # Of the whole download, so no one file is named for it.
        raise UnitHeld(record.query, f"nothing is replaced: {verdict.unproven}")
    return verdict


def require_unchanged(entry: JournalEntry, proven: Proven) -> None:
    """Refuse to publish a file that changed since it was read."""

    for part in entry.parts:
        probed = proven.stamps.get(Path(part.source))
        if probed is None:
            raise UnitHeld(
                Path(part.source).name, "it was not read before it was imported; reading it again"
            )
        status = os.stat(part.source)
        # Not the change time: hard linking the file to stage it changes that.
        if (
            part.identity is None
            or (status.st_size, status.st_mtime_ns) != probed[:2]
            or part.identity.size != probed[0]
        ):
            raise UnitHeld(
                Path(part.source).name, "it changed while it was being imported; reading it again"
            )


def named_quality(record: AcquisitionRecord, policy: DecisionPolicy) -> str | None:
    """The quality the release's name gives, whatever its files turned out to be."""

    if record.release is None:
        return record.quality
    reading = policy.reader.parse_title(record.release.title)
    return None if reading is None else reading.quality_definition_id


def judged_again(record: AcquisitionRecord, guessed: bool, policy: DecisionPolicy) -> bool:
    """Whether an automatic grab's verified files are not what its name said,
    on more than a guess, so it is weighed again.

    The journal's commit does not know ``guessed`` and passes False. A guessed
    download has no file read, so it replaces nothing and is refused for no
    item the commit would ask about.
    """

    if record.manual:
        return False
    named = named_quality(record, policy)
    return record.quality != named and not (guessed and named in (None, "unknown"))


def no_strict_improvement(
    policy: DecisionPolicy, incoming: ItemFile, present: ItemFile
) -> str | None:
    """Why files that are not what their release name said must not replace ``present``.

    Equal is refused, or two such releases would take turns. With upgrades off
    only a revision of the present quality replaces it, as at the grab.
    """

    revision = incoming.quality == present.quality and revision_key(
        incoming.revision
    ) > revision_key(present.revision)
    if not policy.profile.upgrade_allowed and not revision:
        return (
            f"profile {policy.profile.name!r} does not allow upgrading the "
            f"present {policy.quality_name(present)} file"
        )
    current = policy.grade_present(present)
    new = policy.grade_present(incoming)
    if current is None:
        better = not policy.ranks_below_unlisted(incoming.quality, present.quality)
    else:
        better = new is not None and (
            new.group_rank,
            revision_key(new.revision),
            new.format_score,
        ) > (current.group_rank, revision_key(current.revision), current.format_score)
    if better:
        return None
    return (
        f"not an upgrade for the existing file: existing quality "
        f"{policy.quality_name(present)}, the files are {policy.quality_name(incoming)}"
    )
