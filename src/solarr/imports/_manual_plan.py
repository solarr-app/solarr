"""Manual import planning: probing, destination layout, and conflict checks."""

from __future__ import annotations

import logging
import os
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from time import monotonic

from solarr.acquisition.upgrades import ItemFileService
from solarr.imports.placement import ImportPlacement, SourceReader
from solarr.imports.unit import waiting
from solarr.media import (
    ClaimCoordinator,
    ContentClassifier,
    ImportUnit,
    LibraryTarget,
    MediaItem,
    ReleaseReading,
    classifier_for,
    states_media,
)
from solarr.media.info import MediaFacts, UnreadableVideo
from solarr.policy.decision import DecisionPolicy
from solarr.policy.formats import ReleaseContext
from solarr.queue import ImportUnfinishedError
from solarr_parser import Revision

from ._manual_models import (
    CompareFiles,
    ImportableModule,
    ImportRequest,
    Plan,
    Refused,
    refuse_taken,
    same_content,
    same_file,
    same_folder,
)
from ._manual_scan import path_views

logger = logging.getLogger("solarr.imports.manual")

UNKNOWN_QUALITY = "unknown"


@dataclass(frozen=True, slots=True)
class PlannerDeps:
    """Host seams required to validate and plan a manual import selection."""

    imports: ImportPlacement
    policy_for: Callable[[LibraryTarget], DecisionPolicy]
    files: ItemFileService
    roots: Callable[[], tuple[Path, ...]]
    read_source: SourceReader
    compare_files: CompareFiles
    source_read_budget: float


def resolve_items(module: ImportableModule, request: ImportRequest) -> tuple[MediaItem, ...]:
    if not request.item_keys:
        raise Refused("choose at least one item")
    if len(set(request.item_keys)) != len(request.item_keys):
        raise Refused("items must be unique")
    try:
        expanded = {item.key: item for item in module.expand(request.target)}
    except LookupError:
        raise Refused("this title is not in the library") from None
    missing = sorted(key for key in request.item_keys if key not in expanded)
    if missing:
        logger.debug("manual import chose unknown items of %s: %s", request.target, missing)
        raise Refused(
            "a chosen item is not part of this title"
            if len(missing) == 1
            else f"{len(missing)} chosen items are not part of this title"
        )
    return tuple(expanded[key] for key in request.item_keys)


def parse_reading(
    module: ImportableModule, root: Path, request: ImportRequest
) -> ReleaseReading | None:
    """The target's own reading of the path when it has one, else the neutral one."""

    coordinator = ClaimCoordinator((module,))
    views = path_views(root, request.path)
    for view in views:
        selected = module.select(
            request.target, coordinator.resolve_path(view, scope=(request.target,))
        )
        if selected:
            return selected[0].reading
    for view in views:
        neutral = module.reader.parse_path_candidates(view)
        if neutral:
            return neutral[0]
    return None


def _probe_unit(
    deps: PlannerDeps,
    unit: ImportUnit,
    classifier: ContentClassifier,
    items: tuple[MediaItem, ...],
) -> dict[Path, MediaFacts]:
    facts: dict[Path, MediaFacts] = {}
    deadline = monotonic() + deps.source_read_budget
    for part in unit.parts:
        left = deadline - monotonic()
        if left <= 0:
            logger.warning("file analysis budget spent; %s is imported unread", part.source)
            continue
        name = part.source.name
        try:
            read = deps.read_source(part.source, timeout=left)
        except UnreadableVideo:
            raise Refused(f"{name}: ffprobe finds no media in it") from None
        except InterruptedError:
            raise Refused("the host is shutting down; retry after it restarts") from None
        if (why := classifier.valid_probe(read)) is not None:
            raise Refused(f"{name}: {why}")
        if read is None:
            continue
        if (why := classifier.contradiction(items, read)) is not None:
            raise Refused(f"{name}: {why}")
        facts[part.source] = read
    return facts


def _identify_quality(
    deps: PlannerDeps,
    target: LibraryTarget,
    reading: ReleaseReading | None,
    source: Path,
) -> str:
    if reading is None:
        return UNKNOWN_QUALITY
    size = source.stat(follow_symlinks=False).st_size
    definition = deps.policy_for(target).identify(ReleaseContext(reading, size))
    return UNKNOWN_QUALITY if definition is None else definition.id


def _is_covered(roots: Callable[[], tuple[Path, ...]], destination: Path) -> bool:
    for root in roots():
        try:
            destination.relative_to(root)
        except ValueError:
            continue
        return ".." not in destination.parts
    return False


def present_paths(
    roots: Callable[[], tuple[Path, ...]],
    unit: ImportUnit,
    destinations: tuple[Path, ...],
) -> tuple[Path, ...] | None:
    """Each file's path in the title's folder, when all of them lie there
    already under names the layout would not give them; else None."""

    folder = destinations[0].parent
    if any(folder == root for root in roots()):
        return None
    present: list[Path | None] = []
    for part in unit.parts:
        above = next((one for one in part.source.parents if same_folder(one, folder)), None)
        present.append(None if above is None else folder / part.source.relative_to(above))
    inside = tuple(path for path in present if path is not None)
    if inside == destinations:
        return None
    if len(inside) == len(present):
        return inside
    if any(
        path is not None and path != destination
        for path, destination in zip(present, destinations, strict=True)
    ):
        raise Refused(
            "some of these files are already in the title's folder under other names; "
            "put all the files in one place first"
        )
    return None


def refuse_unrecordable(
    imports: ImportPlacement,
    target: LibraryTarget,
    items: tuple[MediaItem, ...],
    paths: Sequence[Path],
) -> None:
    """Refuse to record files where they are while another import or another
    item speaks for them."""

    for entry in imports.units.open_entries():
        if entry.target == target:
            raise Refused(f"an earlier import of this title is unfinished ({waiting(entry)})")
    keys = tuple(item.key for item in items)
    try:
        imports.refuse_foreign_each(target, paths, keys)
    except ValueError as error:
        raise Refused(str(error)) from None


def unit_destinations(
    imports: ImportPlacement,
    classifier: ContentClassifier,
    target: LibraryTarget,
    items: tuple[MediaItem, ...],
    unit: ImportUnit,
    *,
    held: bool = True,
) -> tuple[Path, ...]:
    """Where each file of a several-file unit goes."""

    try:
        layout = classifier.unit_layout(items, unit)
        return imports.import_destinations(
            target,
            tuple(
                (layout.target_folder / name, part.source.suffix.lower())
                for part, name in zip(unit.parts, layout.relative_files, strict=True)
            ),
            item_keys=tuple(item.key for item in items),
            folder_depth=len(layout.target_folder.parts),
            held=held,
        )
    except (LookupError, ValueError, ImportUnfinishedError) as error:
        raise Refused(str(error)) from None


def _file_destination(
    deps: PlannerDeps,
    module: ImportableModule,
    target: LibraryTarget,
    items: tuple[MediaItem, ...],
    source: Path,
    quality: str,
    revision: Revision,
    *,
    compare: bool,
    media: MediaFacts | None,
    read_media: bool,
) -> tuple[Path, MediaFacts | None, bool]:
    classifier = classifier_for(module)
    facts = deps.policy_for(target).naming_facts(
        quality, revision, source.name, source.stat(follow_symlinks=False).st_size
    )
    if (
        media is None
        and read_media
        and compare
        and facts is not None
        and states_media(lambda file: module.import_layout(items, file), facts)
    ):
        try:
            media = deps.read_source(source)
        except UnreadableVideo as error:
            logger.warning("importing %s by hand though it is no video: %s", source, error)
        except InterruptedError:
            raise Refused("the host is shutting down; retry after it restarts") from None
    if facts is not None:
        facts = replace(facts, media=media)
    try:
        folder = classifier.unit_layout(items, ImportUnit(()), facts).target_folder
        destination = deps.imports.import_destination(
            target,
            module.import_layout(items, facts),
            source.suffix.lower(),
            item_keys=tuple(item.key for item in items),
            folder_depth=len(folder.parts),
        )
    except (LookupError, ValueError, ImportUnfinishedError) as error:
        raise Refused(str(error)) from None
    unread = (
        not compare
        and facts is not None
        and states_media(lambda file: module.import_layout(items, file), facts)
    )
    return destination, media, unread


def build_plan(
    deps: PlannerDeps,
    root: Path,
    request: ImportRequest,
    modules: dict[str, ImportableModule],
    unit: ImportUnit,
    *,
    compare: bool = True,
    media: MediaFacts | None = None,
    facts: Mapping[Path, MediaFacts] | None = None,
    read_media: bool = True,
) -> Plan:
    """Validate and freeze a manual import selection into a :class:`Plan`."""

    module = modules[request.target.owner]
    classifier = classifier_for(module)
    items = resolve_items(module, request)
    grouped = unit.folder is not None
    if grouped:
        if facts is None:
            facts = _probe_unit(deps, unit, classifier, items) if compare else {}
        unit = classifier.order_unit_parts(unit, facts)
    source = unit.parts[0].source
    reading = parse_reading(module, root, request)
    if grouped:
        quality, revision = classifier.grade_manual_unit(unit, reading, facts or {})
    else:
        quality = _identify_quality(deps, request.target, reading, source)
        revision = reading.revision if reading is not None else Revision()
    if len(unit.parts) == 1:
        destination, media, unread = _file_destination(
            deps,
            module,
            request.target,
            items,
            source,
            quality,
            revision,
            compare=compare,
            media=media,
            read_media=read_media,
        )
        destinations = (destination,)
    else:
        destinations = unit_destinations(deps.imports, classifier, request.target, items, unit)
        unread = False
    recorded = [deps.files.get(request.target, item.key) for item in items]
    in_place = False
    present = present_paths(deps.roots, unit, destinations) if grouped else None
    if (
        present is not None
        and len(present) == 1
        and os.path.lexists(destinations[0])
        and any(one is None or one.all_paths != (str(present[0]),) for one in recorded)
    ):
        present = None
    if present is not None:
        destinations, in_place, unread = present, True, False
        refuse_unrecordable(deps.imports, request.target, items, destinations)
    for destination in destinations:
        if not _is_covered(deps.roots, destination):
            raise Refused(f"destination {destination} is outside every root folder")

    names = set(map(str, destinations))
    occupied = [os.path.lexists(destination) for destination in destinations]
    all_recorded = all(
        existing is not None and set(existing.all_paths) == names for existing in recorded
    )
    sources = [part.source for part in unit.parts]
    if compare:
        same = [
            there and same_content(one, destination, compare_files=deps.compare_files)
            for there, one, destination in zip(occupied, sources, destinations, strict=True)
        ]
    else:
        same = [
            there and (same_file(one, destination) or (all_recorded and destination.is_file()))
            for there, one, destination in zip(occupied, sources, destinations, strict=True)
        ]
    complete = all(same)
    already = complete and all_recorded
    if not already and not unread:
        refuse_taken(module, request.target, recorded, names if complete else set(), source)
    deferred = False
    for there, matches, destination in zip(occupied, same, destinations, strict=True):
        if not there or already or matches:
            continue
        if not compare:
            deferred = True
            continue
        raise Refused(f"a different file already exists at {destination}; refusing to overwrite it")
    return Plan(
        unit,
        destinations,
        request.target,
        items,
        quality,
        revision,
        already,
        deferred,
        media,
        facts,
        in_place,
    )
