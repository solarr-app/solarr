"""Journaled unit publication and non-journaled import settlement for placement."""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from functools import partial
from pathlib import Path, PurePosixPath

from solarr.acquisition.contract import AcquirableModule
from solarr.files.publication import PlannedPart
from solarr.files.records import VIDEO_SUFFIXES, ItemFile
from solarr.files.subtitle_files import ExtraFileConfiguration
from solarr.host import WriteCoordinator
from solarr.imports.proof import (
    ImportRefused,
    Proven,
    UnitHeld,
    judged_again,
    require_replaceable,
    require_unchanged,
)
from solarr.imports.unit import UnitImports, UnitPlan, refusal_message
from solarr.media import ClaimCoordinator, ImportUnit, LibraryTarget
from solarr.media.acquisition_content import visible_videos
from solarr.media.info import MediaFacts
from solarr.policy.decision import DecisionPolicy
from solarr.queue import AcquisitionRecord, AcquisitionState, ImportFailure
from solarr.storage.acquisitions import AcquisitionStore
from solarr.storage.files import ItemFileStore
from solarr.storage.import_journal import JournalEntry
from solarr_parser import Revision

from ._placement_rules import (
    ImportOutcome,
    Placed,
    SourceReadings,
    current_layout,
    failure_text,
    file_items,
    grabbed_reading,
    import_refusal,
    remove_superseded,
    replace_subtitles,
    resolve_destination,
    restates_grab,
    same_entry,
)

logger = logging.getLogger("solarr.acquisition")


@dataclass(frozen=True, slots=True)
class SettlementDeps:
    """Host collaborators needed to record and settle a placed import."""

    store: AcquisitionStore
    files: ItemFileStore
    module_for: Callable[[str], AcquirableModule | None]
    revision_of: Callable[[AcquisitionRecord], Revision]
    note_incomplete: Callable[[str, Sequence[ImportFailure]], None]
    remove_file: Callable[[LibraryTarget, str], object] | None
    remove_subtitles: Callable[[LibraryTarget, str], Sequence[str]] | None
    extra_files: Callable[[], ExtraFileConfiguration] | None
    place_file: Callable[[Path, Path], None]


@dataclass(frozen=True, slots=True)
class UnitPublishDeps:
    """Host collaborators needed to plan, verify, and publish a journaled unit."""

    store: AcquisitionStore
    files: ItemFileStore
    writes: WriteCoordinator
    units: UnitImports
    module_for: Callable[[str], AcquirableModule | None]
    policy_for: Callable[[LibraryTarget], DecisionPolicy]
    path_for: Callable[[LibraryTarget], str | None]
    library_root: Path | None
    publication_root: Callable[[LibraryTarget, Sequence[PlannedPart]], Path]
    refuse_foreign: Callable[[LibraryTarget, Path, tuple[str, ...] | None], None]
    require_same_transfer: Callable[[AcquisitionRecord], None]
    present_facts: Callable[[AcquisitionRecord], tuple[MediaFacts | None, ...]]
    import_refusals: Callable[[AcquisitionRecord, Proven | None], dict[str, str]]
    unfinished: Callable[[str, JournalEntry], AcquisitionRecord]
    note_incomplete: Callable[[str, Sequence[ImportFailure]], None]
    log_judgement: Callable[[AcquisitionRecord, str | None, str], None]
    add_subtitles: Callable[[AcquisitionRecord, Sequence[Placed], Sequence[str]], None]
    extra_files: Callable[[], ExtraFileConfiguration] | None
    remove_subtitles: Callable[[LibraryTarget, str], Sequence[str]] | None
    place_file: Callable[[Path, Path], None]


def single_file_names_its_own(
    module: AcquirableModule,
    record: AcquisitionRecord,
    source: Path,
    videos: Sequence[Path],
) -> bool:
    """Verify a single-file transfer's item claim and return whether it names items
    other than the exact grabbed set."""

    coordinator = ClaimCoordinator((module,))
    grabbed = grabbed_reading(coordinator, module, record)
    claim, from_folder = file_items(coordinator, module, record.target, None, source, grabbed)
    requested_items = tuple(
        item for item in module.expand(record.target) if item.key in record.item_keys
    )
    refusal = import_refusal(module, requested_items, claim, from_folder, source)
    if refusal is not None:
        raise ImportRefused(f"{source.name}: {refusal}")
    return (
        claim is not None
        and {item.key for item in claim.items} != set(record.item_keys)
        and not (len(videos) == 1 and restates_grab(module, claim, grabbed))
    )


def record_item_files(
    files: ItemFileStore,
    revision_of: Callable[[AcquisitionRecord], Revision],
    record: AcquisitionRecord,
    path: Path,
    item_keys: tuple[str, ...],
) -> None:
    """Record a placed file for each of its item keys in the item-file store."""

    release = record.release
    if record.quality is None or release is None:
        return
    revision = revision_of(record)
    size = path.stat().st_size if path.is_file() else release.size
    for item_key in item_keys:
        files.record(
            ItemFile(
                None,
                record.target,
                item_key,
                str(path),
                record.quality,
                revision,
                size,
                record.format_score,
                release.title,
                record.id,
                datetime.now(UTC),
            )
        )


def settle_placed_import(
    deps: SettlementDeps,
    record: AcquisitionRecord,
    placed: Sequence[Placed],
    failures: Sequence[ImportFailure],
    notes: Sequence[str],
    files: Sequence[str],
    videos: Sequence[Path],
) -> tuple[AcquisitionRecord, tuple[ImportOutcome, ...]]:
    """Record placed files, settle the acquisition, remove superseded files, and sync subtitles."""

    destinations = [entry.destination for entry in placed]
    previous: set[str] = set()
    replaced_in_place: list[Path] = []
    outcomes: list[ImportOutcome] = []
    for entry in placed:
        existing = [deps.files.get(record.target, key) for key in entry.item_keys]
        if any(
            item_file is not None
            and item_file.acquisition_id != record.id
            and (
                item_file.path == str(entry.destination)
                or same_entry(Path(item_file.path), entry.destination)
            )
            for item_file in existing
        ):
            replaced_in_place.append(entry.destination)
        if any(
            item_file is None
            or item_file.acquisition_id != record.id
            or item_file.path != str(entry.destination)
            for item_file in existing
        ):
            outcomes.append(
                ImportOutcome(
                    entry.item_keys,
                    str(entry.source),
                    any(item_file is not None for item_file in existing),
                )
            )
        previous.update(
            path
            for item_file in existing
            if item_file is not None
            for path in item_file.all_paths
            if Path(path) not in destinations
        )
    for entry in placed:
        record_item_files(deps.files, deps.revision_of, record, entry.destination, entry.item_keys)
    deps.note_incomplete(record.id, failures)
    imported = deps.store.update(
        replace(
            record,
            state=AcquisitionState.GRABBED if failures else AcquisitionState.IMPORTED,
            import_failures=tuple(failures),
            message="; ".join(
                ("import incomplete, retrying: " + failure_text(failures), *notes)
                if failures
                else ("import complete", *notes)
            ),
            files=tuple(str(destination) for destination in destinations),
        )
    )
    problems = remove_superseded(
        deps.files,
        deps.remove_file,
        deps.remove_subtitles,
        record.target,
        previous,
        destinations,
    )
    problems.extend(
        replace_subtitles(
            extra_files=deps.extra_files,
            remove_subtitles=deps.remove_subtitles,
            module_for=deps.module_for,
            place_file=deps.place_file,
            record=record,
            placed=placed,
            replaced_in_place=replaced_in_place,
            files=files,
            sources=videos,
        )
    )
    if problems:
        imported = deps.store.update(
            replace(imported, message="; ".join((imported.message, *problems)))
        )
    return imported, tuple(outcomes)


def needs_journal(
    files: ItemFileStore,
    target: LibraryTarget,
    units: Sequence[ImportUnit],
    item_keys: Sequence[str],
) -> bool:
    """Whether placing ``units`` touches any multi-part item (incoming or already recorded)."""

    if any(len(unit.parts) > 1 for unit in units):
        return True
    present = (files.get(target, key) for key in item_keys)
    return any(record is not None and len(record.all_paths) > 1 for record in present)


def plan_unit(
    deps: UnitPublishDeps,
    record: AcquisitionRecord,
    stored: PurePosixPath,
    unit: ImportUnit,
    accepted: tuple[str, ...],
    readings: SourceReadings,
) -> UnitPlan:
    """Resolve and validate every part destination for a journaled unit publication."""

    representative = unit.representative or unit.parts[0].source
    layout = current_layout(
        deps.module_for,
        deps.policy_for,
        record,
        stored,
        unit,
        readings.media.get(representative),
    )
    if len(layout.relative_files) != len(unit.parts):
        name = representative.name
        raise UnitHeld(name, "the title's files can no longer be named")
    parts: list[PlannedPart] = []
    for part, relative in zip(unit.parts, layout.relative_files, strict=True):
        destination = resolve_destination(
            deps.path_for,
            deps.library_root,
            record.target,
            layout.target_folder / relative,
            part.source.suffix.lower(),
            len(layout.target_folder.parts),
        )
        deps.refuse_foreign(record.target, destination, accepted)
        parts.append(PlannedPart(part.source, destination, part.role, part.position))
    return UnitPlan(
        record.target, accepted, deps.publication_root(record.target, parts), tuple(parts)
    )


def check_unit(
    deps: UnitPublishDeps,
    record: AcquisitionRecord,
    proven: Proven | None,
    entry: JournalEntry,
) -> None:
    """Pre-commit verification hook executed inside the unit journal's write lock."""

    deps.require_same_transfer(record)
    if proven is not None:
        require_unchanged(entry, proven)
        require_replaceable(record, proven, deps.present_facts(record))
    refused = deps.import_refusals(record, proven)
    if any(key in refused for key in entry.item_keys):
        if all(key in refused for key in record.item_keys):
            raise ImportRefused(refusal_message(refused))
        name = Path(entry.parts[0].source).name
        raise UnitHeld(name, refusal_message(refused))
    for part in entry.parts:
        deps.refuse_foreign(entry.target, Path(part.destination), entry.item_keys)


def add_unit_subtitles(
    deps: UnitPublishDeps,
    record: AcquisitionRecord,
    placed: Sequence[Placed],
    files: Sequence[str],
) -> None:
    """Import matching subtitles after a journaled unit finishes publishing."""

    problems = replace_subtitles(
        extra_files=deps.extra_files,
        remove_subtitles=deps.remove_subtitles,
        module_for=deps.module_for,
        place_file=deps.place_file,
        record=record,
        placed=placed,
        replaced_in_place=(),
        files=files,
        sources=visible_videos([Path(name) for name in files]),
    )
    if problems:
        deps.units.note(record.id, problems)


def publish_unit(
    deps: UnitPublishDeps,
    record: AcquisitionRecord,
    plan: UnitPlan,
    files: Sequence[str],
    proven: Proven | None,
) -> AcquisitionRecord:
    """Run a journaled unit publication and attach any video subtitles afterwards."""

    try:
        entry = deps.units.publish(record, plan, partial(check_unit, deps, record, proven))
    except Exception as error:
        left = deps.units.open_entry(record.id)
        current, _layout = deps.store.get(record.id)
        if left is None and current.state is not AcquisitionState.IMPORTED:
            raise
        logger.exception("the import of acquisition %s did not finish cleanly", record.id)
        if left is None:
            return current
        return deps.unfinished(record.id, replace(left, message=left.message or str(error)))
    if entry.phase == "unresolved":
        return deps.unfinished(record.id, entry)
    deps.note_incomplete(record.id, ())
    if proven is not None and judged_again(record, proven.guessed, deps.policy_for(record.target)):
        deps.log_judgement(record, record.quality, "imported")
    videos = [
        Placed(Path(part.destination), Path(part.source), plan.item_keys)
        for part in entry.parts
        if Path(part.destination).suffix.lower() in VIDEO_SUFFIXES
    ]
    if videos:
        try:
            deps.writes.run(lambda: deps.add_subtitles(record, videos, files))
        except Exception:
            logger.exception("the subtitles of acquisition %s were not imported", record.id)
    current, _layout = deps.store.get(record.id)
    return current
