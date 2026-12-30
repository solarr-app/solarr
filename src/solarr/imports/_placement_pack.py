"""Multi-file pack matching, pre-staging, and per-video placement."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from solarr.acquisition.contract import AcquirableModule
from solarr.files.library_folders import make_folders
from solarr.imports.proof import ImportRefused
from solarr.imports.unit import UnitImports
from solarr.media import (
    ClaimCoordinator,
    ContentClassifier,
    ImportUnit,
    LibraryTarget,
    MediaItem,
    classifier_for,
)
from solarr.media.acquisition_content import NothingToImport, transfer_root
from solarr.media.info import MediaFacts
from solarr.queue import AcquisitionRecord, ImportFailure, ImportUnfinishedError
from solarr.storage.files import ItemFileStore

from ._placement_rules import (
    NeedsCopy,
    Placed,
    SourceReadings,
    already_placed_intact,
    file_items,
    grabbed_reading,
    import_refusal,
    os_reason,
)


@dataclass(frozen=True, slots=True)
class PackPlacementDeps:
    """Host callbacks used to place each video of a pack."""

    files: ItemFileStore
    units: UnitImports
    unit_destination: Callable[
        [
            AcquisitionRecord,
            ContentClassifier,
            tuple[MediaItem, ...],
            ImportUnit,
            MediaFacts | None,
        ],
        Path,
    ]
    refuse_foreign: Callable[[LibraryTarget, Path, tuple[str, ...] | None], None]
    item_labels: Callable[[LibraryTarget, Sequence[MediaItem]], str]
    stage_link: Callable[[Path, Path], Path | None]
    place_at: Callable[..., None]
    can_defer_copy: bool


def import_pack_each(
    deps: PackPlacementDeps,
    record: AcquisitionRecord,
    module: AcquirableModule,
    units: Sequence[ImportUnit],
    refused: Mapping[str, str],
    readings: SourceReadings,
    *,
    pre_staged: dict[tuple[Path, Path], Path] | None = None,
    pre_stage_errors: dict[tuple[Path, Path], Exception] | None = None,
    defer_copy: bool = False,
) -> tuple[list[Placed], list[str], list[ImportFailure]]:
    """Place each video of a pack as the file of the items it names."""

    target = record.target
    media = readings.media
    classifier = classifier_for(module)
    by_source = {unit.parts[0].source: unit for unit in units}
    sources = tuple(by_source)
    expanded = module.expand(target)
    position = {item.key: index for index, item in enumerate(expanded)}
    requested = set(record.item_keys)
    coordinator = ClaimCoordinator((module,))
    grabbed = grabbed_reading(coordinator, module, record)
    root = transfer_root(sources)
    rejections: list[str] = []
    matched: list[tuple[Path, tuple[MediaItem, ...]]] = []
    requested_items = tuple(item for item in expanded if item.key in requested)
    for source in sources:
        claim, from_folder = file_items(coordinator, module, target, root, source, grabbed)
        items = () if claim is None else claim.items
        if from_folder and requested.issubset(item.key for item in items):
            # A file whose own name says nothing, read through its folder as
            # the whole release, is the pack's folder speaking, not the file.
            items = ()
        if not items:
            rejections.append(f"{source.name}: unable to match the file to this release")
            continue
        refusal = import_refusal(module, requested_items, claim, from_folder, source)
        if refusal is not None:
            rejections.append(f"{source.name}: {refusal}")
            continue
        foreign = [item for item in items if item.key not in requested]
        if foreign:
            rejections.append(
                f"{source.name}: {deps.item_labels(target, foreign)} "
                "was not found in the grabbed release"
            )
            continue
        if source in readings.refused:
            rejections.append(f"{source.name}: {readings.refused[source]}")
            continue
        matched.append((source, items))

    def order(match: tuple[Path, tuple[MediaItem, ...]]) -> tuple[int, int]:
        return (
            min(position.get(item.key, len(position)) for item in match[1]),
            -match[0].stat().st_size,
        )

    matched.sort(key=order)
    if defer_copy and deps.can_defer_copy and pre_staged is not None:
        # Stage all pack files before replacing any destination so a later
        # cross-filesystem file never causes an earlier replaced file to be
        # re-copied on retry.
        planned_keys: set[str] = set()
        planned_destinations: set[Path] = set()
        needs_copy: list[tuple[Path, Path]] = []
        for source, items in matched:
            keys = tuple(item.key for item in items)
            if planned_keys.intersection(keys):
                continue
            if any(key in refused for key in keys):
                continue
            try:
                destination = deps.unit_destination(
                    record, classifier, items, by_source[source], media.get(source)
                )
                if destination in planned_destinations:
                    continue
                deps.units.refuse_held(target, keys, str(destination))
                deps.refuse_foreign(target, destination, keys)
                make_folders(destination.parent)
            except (OSError, ValueError, ImportUnfinishedError):
                continue
            planned_destinations.add(destination)
            planned_keys.update(keys)
            key = (source, destination)
            if (
                already_placed_intact(deps.files, record, source, destination, keys)
                or key in pre_staged
                or (pre_stage_errors is not None and key in pre_stage_errors)
            ):
                continue
            try:
                staged = deps.stage_link(source, destination)
            except ValueError as error:
                if pre_stage_errors is not None:
                    pre_stage_errors[key] = error
                continue
            if staged is None:
                needs_copy.append(key)
            else:
                pre_staged[key] = staged
        if needs_copy:
            raise NeedsCopy(tuple(needs_copy))

    placed: list[Placed] = []
    taken: set[str] = set()
    failures: list[ImportFailure] = []
    refusals = 0
    for source, items in matched:
        keys = tuple(item.key for item in items)
        if taken.intersection(keys):
            rejections.append(f"{source.name}: already imported from another file")
            continue
        reasons = [refused[key] for key in keys if key in refused]
        if reasons:
            refusals += 1
            rejections.append(f"{source.name}: {'; '.join(dict.fromkeys(reasons))}")
            continue
        try:
            destination = deps.unit_destination(
                record, classifier, items, by_source[source], media.get(source)
            )
            if destination in (entry.destination for entry in placed):
                raise ValueError(f"destination {destination} is already this import's file")
            deps.units.refuse_held(target, keys, str(destination))
            deps.refuse_foreign(target, destination, keys)
            if not already_placed_intact(deps.files, record, source, destination, keys):
                deps.place_at(
                    target,
                    destination,
                    source,
                    keys,
                    pre_staged=pre_staged,
                    pre_stage_errors=pre_stage_errors,
                    defer_copy=defer_copy,
                )
        except (OSError, ValueError, ImportUnfinishedError) as error:
            failures.append(ImportFailure(source.name, os_reason(error)))
            continue
        taken.update(keys)
        placed.append(Placed(destination, source, keys))
    if not placed and not failures:
        if refusals and refusals == len(rejections):
            raise ImportRefused("; ".join(rejections))
        raise NothingToImport(
            "completed transfer has no file this release's items could import from: "
            + "; ".join(rejections)
        )
    missing = [item for item in expanded if item.key in requested - taken]
    notes: list[str] = []
    if missing:
        notes.append(
            "one or more items expected in this release were not imported or missing "
            f"from the release: {deps.item_labels(target, missing)}"
        )
    notes.extend(rejections)
    return placed, notes, failures
