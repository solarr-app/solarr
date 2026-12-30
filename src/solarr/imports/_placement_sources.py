"""Pre-lock ffprobe source analysis and settling checks for completed transfers."""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from pathlib import Path

from solarr.acquisition.contract import AcquirableModule
from solarr.imports.proof import Stamp
from solarr.media import ImportVerifyingModule, classifier_for
from solarr.media.info import MediaFacts, UnreadableVideo
from solarr.queue import AcquisitionRecord, ImportFailure

from ._placement_rules import SourceReader, SourceReadings, stamp

logger = logging.getLogger("solarr.acquisition")


def still_written(
    path: Path,
    taken: Stamp,
    *,
    clock: Callable[[], float],
    unreadable_settle: float,
    stamp_fn: Callable[[Path], Stamp] = stamp,
) -> bool:
    """Whether a file changed since ``taken``, or shortly before.

    A copy may restore the original's modification time when it is done, never
    its change time, and a file server's clock may run ahead.
    """

    try:
        if stamp_fn(path) != taken:
            return True
    except OSError:
        return True
    return abs(clock() - max(taken[1:]) / 1e9) < unreadable_settle


def read_sources(
    record: AcquisitionRecord,
    files: tuple[str, ...],
    *,
    module_for: Callable[[str], AcquirableModule | None],
    read_source: SourceReader,
    held_media: dict[str, dict[Path, tuple[Stamp, MediaFacts]]],
    budget: float,
    unreadable_settle: float,
    clock: Callable[[], float],
    now_monotonic: Callable[[], float],
    stamp_fn: Callable[[Path], Stamp] = stamp,
) -> SourceReadings:
    """What ffprobe reads of the files an import will place."""

    module = module_for(record.target.owner)
    classifier = classifier_for(module)
    proof_needed = isinstance(module, ImportVerifyingModule)
    noun = module.content_noun if isinstance(module, ImportVerifyingModule) else "video"

    def kept(
        media: Mapping[Path, MediaFacts], stamps: Mapping[Path, Stamp]
    ) -> dict[Path, tuple[Stamp, MediaFacts]]:
        return {
            path: (stamps[path], facts)
            for path, facts in media.items()
            if not proof_needed or facts.duration_seconds > 0
        }

    try:
        units = classifier.classify_transfer(files, requested_items=len(record.item_keys))
    except (OSError, ValueError):
        return SourceReadings()
    several = {part.source for unit in units if len(unit.parts) > 1 for part in unit.parts}
    unread: set[Path] = set()
    stamps: dict[Path, Stamp] = {}
    for unit in units:
        for part in unit.parts:
            try:
                stamps[part.source] = stamp_fn(part.source)
            except OSError:
                if not several:
                    return SourceReadings()
                unread.add(part.source)
    deadline = now_monotonic() + budget
    held = held_media.get(record.id, {})
    media: dict[Path, MediaFacts] = {}
    refused: dict[Path, str] = {}
    for source, taken in stamps.items():
        if source in held and held[source][0] == taken:
            media[source] = held[source][1]
            continue
        if now_monotonic() >= deadline:
            if source in several:
                unread.add(source)
            else:
                logger.warning("file analysis budget spent; %s is imported unread", source)
            continue
        read = None
        try:
            if source in several:
                read = read_source(source, timeout=deadline - now_monotonic())
            else:
                read = read_source(source)
        except UnreadableVideo as error:
            what = "a video" if noun == "video" else noun
            logger.warning("%s is not %s: %s", source, what, error)
            reason = f"ffprobe finds no {noun} in it, so the file is damaged or fake"
            waiting_msg = f"ffprobe finds no {noun} in it yet"
        else:
            if read is None and source in several and now_monotonic() >= deadline:
                unread.add(source)
                continue
            reason = classifier.valid_probe(read)
            waiting_msg = f"{reason}; it may still be being written"
        if reason is None:
            if read is not None:
                media[source] = read
            continue
        if still_written(
            source,
            taken,
            clock=clock,
            unreadable_settle=unreadable_settle,
            stamp_fn=stamp_fn,
        ):
            held_media[record.id] = held | kept(media, stamps)
            return SourceReadings(
                settling=ImportFailure(source.name, f"{source.name}: {waiting_msg}")
            )
        refused[source] = reason
    held_media[record.id] = kept(media, stamps)
    return SourceReadings(media, refused, unread=frozenset(unread), stamps=stamps)
