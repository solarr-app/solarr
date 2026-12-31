"""Importing a finished transfer into the library (ADR-0021, ADR-0047).

Each video is read as the items it names, placed at the target's layout
by hardlink or copy, recorded, and announced; refusals fail and block the
release, while disk and permission failures leave it to retry.
"""

from __future__ import annotations

import logging
import os
import shutil
import stat
from collections.abc import Callable, Mapping, Sequence
from dataclasses import replace
from pathlib import Path, PurePosixPath
from time import monotonic, time

from solarr.acquisition.blocklist import IMPORT_FAILURE_PREFIX, BlocklistEntry, entry_for
from solarr.acquisition.contract import AcquirableModule, TransferLifecycle
from solarr.events import AcquisitionUpdated, EventBus, ImportCompleted
from solarr.files.library_folders import make_folders
from solarr.files.publication import PlannedPart, PublicationRefusedError
from solarr.files.records import ItemFile
from solarr.files.subtitle_files import ExtraFileConfiguration
from solarr.host import WriteCoordinator
from solarr.imports.proof import (
    ImportRefused,
    Proven,
    Stamp,
    UnitHeld,
    check_download,
    named_quality,
    require_complete,
    require_replaceable,
    require_undamaged,
    require_visible,
    unit_name,
)
from solarr.imports.unit import UnitImports, UnitPlan, refusal_message, refusal_note, waiting
from solarr.managed_paths import copy_regular as _copy_regular
from solarr.managed_paths import staged_name
from solarr.media import (
    ContentClassifier,
    FileFacts,
    ImportLayout,
    ImportUnit,
    ImportVerifyingModule,
    LibraryTarget,
    MediaItem,
    classifier_for,
    describe_items,
    presented_items,
)
from solarr.media.acquisition_content import (
    NothingToImport,
    TransferLinked,
    TransferNotVisible,
    unfollowed_links,
    unseen_content,
    visible_videos,
)
from solarr.media.info import MediaFacts
from solarr.plugins.download_clients import DownloadClientService
from solarr.plugins.registry import ActivationError
from solarr.policy.decision import DecisionPolicy
from solarr.queue import (
    AcquisitionRecord,
    AcquisitionState,
    ImportFailure,
    ImportUnfinishedError,
)
from solarr.storage.acquisitions import AcquisitionStore
from solarr.storage.files import ItemFileStore
from solarr.storage.import_journal import (
    ImportJournalConflictError,
    ImportJournalStore,
    JournalEntry,
)
from solarr.transaction import commit_pending
from solarr_parser import Revision
from solarr_plugin_api import DownloadHandle, DownloadState, DownloadStatus, MetadataResult, Release

from ._placement_pack import PackPlacementDeps, import_pack_each
from ._placement_publish import (
    SettlementDeps,
    UnitPublishDeps,
    add_unit_subtitles,
    needs_journal,
    plan_unit,
    publish_unit,
    settle_placed_import,
    single_file_names_its_own,
)
from ._placement_rules import (
    NEVER_PLACED,
    ImportOutcome,
    NeedsCopy,
    NeedsJournal,
    Placed,
    SettledElsewhere,
    SourceReader,
    SourceReadings,
    build_file_facts,
    build_stored_file_facts,
    compute_import_refusals,
    current_layout,
    failure_text,
    no_reading,
    os_reason,
    refuse_foreign_destinations,
    resolve_destination,
    same_entry,
    title_of,
    unit_path,
)
from ._placement_rules import stamp as _stamp
from ._placement_sources import read_sources

# The pre-split name, which the diagnostic log shows as the component.
logger = logging.getLogger("solarr.acquisition")

#: Seconds after which one import starts reading no further file with ffprobe.
SOURCE_READ_BUDGET = 300.0
#: Seconds since its last change before a file ffprobe finds no video in is judged by that.
UNREADABLE_SETTLE = 5 * 60.0
#: How long a transfer its client does not list stays grabbed.
MISSING_TRANSFER_GRACE = 15 * 60.0
#: How long an import may keep failing to place a file before health names it.
STUCK_IMPORT_AFTER = 60 * 60.0


def _stage_copy_regular(source: Path, destination: Path) -> Path:
    """Stage a copy of ``source`` beside ``destination`` outside the write lock."""

    staged = staged_name(destination)
    try:
        _copy_regular(source, staged)
    except BaseException:
        staged.unlink(missing_ok=True)
        raise
    return staged


def _stage_link_regular(source: Path, destination: Path) -> Path | None:
    """Stage a hardlink of regular ``source`` beside ``destination`` without following symlinks."""

    staged = staged_name(destination)
    try:
        os.link(source, staged, follow_symlinks=False)
    except OSError:
        staged.unlink(missing_ok=True)
        return None
    try:
        if not stat.S_ISREG(os.lstat(staged).st_mode):
            raise ValueError("not a regular file")
    except BaseException:
        staged.unlink(missing_ok=True)
        raise
    return staged


def _place_regular(source: Path, destination: Path, *, defer_copy: bool = False) -> None:
    """Put ``source`` at ``destination``, replacing whatever was there."""
    # Stored state that precedes this effect is durable before it.
    commit_pending()

    staged = staged_name(destination)
    try:
        try:
            os.link(source, staged, follow_symlinks=False)
        except OSError:
            if defer_copy:
                raise NeedsCopy(((source, destination),)) from None
            _copy_regular(source, staged)
        if not stat.S_ISREG(os.lstat(staged).st_mode):
            raise ValueError("not a regular file")
        os.replace(staged, destination)
    except BaseException:
        staged.unlink(missing_ok=True)
        raise


def _place(source: Path, destination: Path) -> None:
    """Place a regular video file at ``destination`` without following symlinks."""

    _place_regular(source, destination)


_default_place = _place


def _no_path(target: LibraryTarget) -> str | None:
    del target
    return None


def _always_exists(target: LibraryTarget) -> bool:
    del target
    return True


class ImportPlacement:
    """Import a finished transfer: place its videos and subtitles, record them, settle the acquisition."""

    def __init__(
        self,
        *,
        module_for: Callable[[str], AcquirableModule | None],
        policy_for: Callable[[LibraryTarget], DecisionPolicy],
        download_clients: DownloadClientService,
        store: AcquisitionStore,
        writes: WriteCoordinator,
        files: ItemFileStore,
        events: EventBus | None,
        transfer_lifecycle: TransferLifecycle,
        library_root: Path | None,
        path_for: Callable[[LibraryTarget], str | None] = _no_path,
        target_exists: Callable[[LibraryTarget], bool] = _always_exists,
        metadata_for: Callable[[LibraryTarget], MetadataResult | None] | None = None,
        block_release: Callable[[BlocklistEntry], tuple[BlocklistEntry, bool] | None] | None = None,
        replace_blocked: Callable[[BlocklistEntry], None] | None = None,
        remove_file: Callable[[LibraryTarget, str], object] | None = None,
        observe_status: Callable[[str, Exception | None], None] | None = None,
        observe_transfer: Callable[[AcquisitionRecord, DownloadStatus | Exception], None]
        | None = None,
        extra_files: Callable[[], ExtraFileConfiguration] | None = None,
        remove_subtitles: Callable[[LibraryTarget, str], Sequence[str]] | None = None,
        journal: ImportJournalStore,
        root_for: Callable[[LibraryTarget], str | None] = _no_path,
        busy: Callable[[LibraryTarget], str | None] = lambda _target: None,
        read_source: SourceReader = no_reading,
        stored_media: Callable[[str], MediaFacts | None] = lambda _path: None,
        clock: Callable[[], float] = time,
    ) -> None:
        self._block_release = block_release
        self._replace_blocked = replace_blocked
        self._clock = clock
        self._download_clients = download_clients
        self._events = events
        self._extra_files = extra_files
        self._files = files
        self._library_root = library_root
        self._metadata_for = metadata_for
        self._module_for = module_for
        self._observe_status = observe_status
        self._observe_transfer = observe_transfer
        self._path_for = path_for
        self._policy_for = policy_for
        self._read_source = read_source
        self._remove_file = remove_file
        self._remove_subtitles = remove_subtitles
        self._store = store
        self._stored_media = stored_media
        self._target_exists = target_exists
        self._transfer_lifecycle = transfer_lifecycle
        self._writes = writes
        self._missing_since: dict[str, float] = {}
        self._incomplete: dict[str, tuple[str, float]] = {}
        self._held_media: dict[str, dict[Path, tuple[Stamp, MediaFacts]]] = {}
        self._root_for = root_for
        self.units = UnitImports(
            journal=journal,
            files=files,
            store=store,
            writes=writes,
            transfer_lifecycle=transfer_lifecycle,
            events=events,
            target_exists=target_exists,
            busy=busy,
            revision_of=self._revision,
            refusals=self._import_refusals,
            remove_subtitles=remove_subtitles,
        )

    def stuck_imports(self) -> tuple[tuple[str, str], ...]:
        """Each grabbed acquisition whose import has failed to place a file for
        longer than ``STUCK_IMPORT_AFTER``, with the latest reason."""

        now = monotonic()
        stuck: list[tuple[str, str]] = []
        for acquisition_id, (reason, since) in tuple(self._incomplete.items()):
            if now - since < STUCK_IMPORT_AFTER:
                continue
            try:
                record, _layout = self._store.get(acquisition_id)
            except LookupError:
                record = None
            if record is None or record.state is not AcquisitionState.GRABBED:
                self._incomplete.pop(acquisition_id, None)
                self._held_media.pop(acquisition_id, None)
                continue
            stuck.append((acquisition_id, reason))
        return tuple(sorted(stuck, key=lambda entry: int(entry[0])))

    def _note_incomplete(self, acquisition_id: str, failures: Sequence[ImportFailure]) -> None:
        if not failures:
            self._incomplete.pop(acquisition_id, None)
            return
        reason = failure_text(failures)
        held = self._incomplete.get(acquisition_id)
        if held is None or held[0] != reason:
            logger.warning(
                "import of acquisition %s did not place every file and will retry: %s",
                acquisition_id,
                reason,
            )
        self._incomplete[acquisition_id] = (reason, monotonic() if held is None else held[1])

    def import_completed(self, acquisition_id: str) -> AcquisitionRecord:
        initial, _ = self._store.get(acquisition_id)
        self._store.require_canonical(acquisition_id)
        status = self._import_status(initial)
        readings = SourceReadings()
        if (
            initial.state is AcquisitionState.GRABBED
            and isinstance(status, DownloadStatus)
            and status.state is DownloadState.COMPLETED
        ):
            readings = read_sources(
                initial,
                status.files,
                module_for=self._module_for,
                read_source=self._read_source,
                held_media=self._held_media,
                budget=SOURCE_READ_BUDGET,
                unreadable_settle=UNREADABLE_SETTLE,
                clock=self._clock,
                now_monotonic=monotonic,
                stamp_fn=_stamp,
            )
        lock = self._transfer_lifecycle.for_record(initial)
        with lock:
            self._store.require_canonical(acquisition_id)
            current, _ = self._store.get(acquisition_id)
            if (current.download_client, current.handle) != (
                initial.download_client,
                initial.handle,
            ):
                raise LookupError("this download's transfer changed")
            if self.units.open_entry(acquisition_id) is None:
                settled = self._import_completed(acquisition_id, status, readings)
            else:
                settled = self._resume(acquisition_id, status, readings)
        if settled.state is not AcquisitionState.GRABBED:
            self._held_media.pop(acquisition_id, None)
        return settled

    def _resume(
        self,
        acquisition_id: str,
        status: DownloadStatus | Exception | None,
        readings: SourceReadings,
    ) -> AcquisitionRecord:
        entry = self.units.finish(acquisition_id)
        if entry is not None:
            return self._unfinished(acquisition_id, entry)
        record, _layout = self._store.get(acquisition_id)
        if record.state is not AcquisitionState.GRABBED:
            self._note_incomplete(acquisition_id, ())
            return record
        return self._import_completed(acquisition_id, status, readings)

    def _unfinished(self, acquisition_id: str, entry: JournalEntry) -> AcquisitionRecord:
        record, _layout = self._store.get(acquisition_id)
        if record.state is not AcquisitionState.GRABBED:
            return record
        reason = f"an earlier import of it is unfinished: {waiting(entry)}"
        return self._hold(record, ImportFailure(record.query, reason))

    def _import_status(self, record: AcquisitionRecord) -> DownloadStatus | Exception | None:
        if (
            record.state is not AcquisitionState.GRABBED
            or record.download_client is None
            or record.handle is None
        ):
            return None
        try:
            status = self._download_clients.download_status_with_timeout(
                record.download_client, DownloadHandle(record.handle), timeout=30.0
            )
        except LookupError as error:
            self._observe(record, None, error)
            return error
        except (ActivationError, TimeoutError) as error:
            self._observe(record, record.download_client, error)
            return error
        self._observe(record, record.download_client, status)
        return status

    def _observe(
        self,
        record: AcquisitionRecord,
        client: str | None,
        observed: DownloadStatus | Exception,
    ) -> None:
        error = observed if isinstance(observed, Exception) else None
        if self._observe_status is not None and client is not None:
            try:
                self._observe_status(client, error)
            except Exception:
                logger.exception("could not record a status poll for client %s", client)
        if self._observe_transfer is not None:
            try:
                self._observe_transfer(record, observed)
            except Exception:
                logger.exception("could not record a status poll for %s", record.id)

    def _import_completed(
        self,
        acquisition_id: str,
        status_result: DownloadStatus | Exception | None,
        readings: SourceReadings,
    ) -> AcquisitionRecord:
        record, layout = self._store.get(acquisition_id)
        if record.state is AcquisitionState.IMPORTED:
            return record
        if (
            record.state is not AcquisitionState.GRABBED
            or record.download_client is None
            or record.handle is None
            or layout is None
        ):
            raise ValueError("this download has no active transfer")

        if isinstance(status_result, Exception):
            return self._update(replace(record, message=str(status_result), import_failures=()))
        if status_result is None:
            raise ValueError("this download has no active transfer")
        status = status_result
        if status.missing and status.state is DownloadState.FAILED:
            since = self._missing_since.setdefault(record.id, monotonic())
            if monotonic() - since < MISSING_TRANSFER_GRACE:
                return self._update(
                    replace(
                        record,
                        message=f"{status.message}; failing it if still unlisted in "
                        f"{MISSING_TRANSFER_GRACE / 60:.0f} minutes",
                    )
                )
        self._missing_since.pop(record.id, None)
        if status.state is DownloadState.FAILED:
            return self._update(
                replace(record, state=AcquisitionState.FAILED, message=status.message)
            )
        if status.state is not DownloadState.COMPLETED:
            self._note_incomplete(record.id, ())
            return self._update(
                replace(record, message=f"transfer is {status.state.value}", import_failures=())
            )
        if readings.settling is not None:
            return self._hold(record, readings.settling)
        pre_staged: dict[tuple[Path, Path], Path] = {}
        pre_stage_errors: dict[tuple[Path, Path], Exception] = {}
        proven = None
        try:
            record, proven = self._prove(record, status.files, readings)
            while True:
                try:
                    imported, outcomes = self._writes.run(
                        lambda: self._place_and_persist_import(
                            record,
                            layout,
                            status.files,
                            readings,
                            pre_staged=pre_staged,
                            pre_stage_errors=pre_stage_errors,
                            defer_copy=True,
                            proven=proven,
                        )
                    )
                    break
                except NeedsJournal as needed:
                    return self._publish_unit(record, needed.plan, status.files, proven)
                except NeedsCopy as needed:
                    pending = [
                        pair
                        for pair in needed.pairs
                        if pair not in pre_staged and pair not in pre_stage_errors
                    ]
                    if not pending:
                        raise RuntimeError("import staging made no progress") from None
                    for src, dst in pending:
                        try:
                            pre_staged[(src, dst)] = _stage_copy_regular(src, dst)
                        except (OSError, ValueError) as error:
                            pre_stage_errors[(src, dst)] = error
        except SettledElsewhere as settled:
            return settled.record
        except UnitHeld as held:
            return self._hold(record, held.failure)
        except ImportRefused as error:
            judged = error.files if proven is None else record.quality
            self._log_judgement(record, judged, str(error))
            if record.manual:
                return self._update(
                    replace(record, state=AcquisitionState.FAILED, message=str(error))
                )
            return self._fail_and_block(record, str(error))
        except NothingToImport as error:
            classifier = classifier_for(self._module_for(record.target.owner))
            unseen = unseen_content(status.files, classifier.content_suffixes)
            if unseen:
                missing = TransferNotVisible(unseen)
                return self._hold(record, ImportFailure(missing.file, str(missing), unseen=True))
            linked = unfollowed_links(status.files, classifier.content_suffixes)
            if linked and not readings.refused:
                links = TransferLinked(linked)
                return self._hold(record, ImportFailure(links.file, str(links)))
            self._log_judgement(record, None if proven is None else record.quality, str(error))
            return self._fail_and_block(record, str(error))
        except TransferNotVisible as error:
            return self._hold(record, ImportFailure(error.file, str(error), unseen=error.unseen))
        except (
            PublicationRefusedError,
            ImportJournalConflictError,
            ImportUnfinishedError,
        ) as error:
            return self._hold(record, ImportFailure(record.query, str(error)))
        except OSError as error:
            if error.errno in NEVER_PLACED or isinstance(error, shutil.SpecialFileError):
                return self._update(
                    replace(record, state=AcquisitionState.FAILED, message=os_reason(error))
                )
            return self._hold(record, ImportFailure(record.query, os_reason(error)))
        except (ActivationError, LookupError, ValueError) as error:
            return self._update(replace(record, state=AcquisitionState.FAILED, message=str(error)))
        finally:
            for staged in pre_staged.values():
                staged.unlink(missing_ok=True)
        if self._events is not None:
            for outcome in outcomes:
                self._events.publish(
                    ImportCompleted(
                        replace(imported, item_keys=outcome.item_keys),
                        outcome.is_upgrade,
                        outcome.source_path,
                    )
                )
        return imported

    def _prove(
        self, record: AcquisitionRecord, files: tuple[str, ...], readings: SourceReadings
    ) -> tuple[AcquisitionRecord, Proven | None]:
        module = self._module_for(record.target.owner)
        if not isinstance(module, ImportVerifyingModule):
            return record, None
        require_visible(record, classifier_for(module), files)
        require_undamaged(readings)
        items = tuple(item for item in module.expand(record.target) if item.key in record.item_keys)
        named = self._named_quality(record)
        present = self._present_facts(record)
        proven, quality = check_download(record, module, items, files, readings, named, present)
        if quality is not None:
            record = self._update(replace(record, quality=quality))
        return record, proven

    def _present_facts(self, record: AcquisitionRecord) -> tuple[MediaFacts | None, ...]:
        found = (self._files.get(record.target, key) for key in record.item_keys)
        parts = {part.path: part for file in found if file for part in file.primary_parts}
        return tuple(
            None if part.missing else self._stored_media(path) for path, part in parts.items()
        )

    def _named_quality(self, record: AcquisitionRecord) -> str | None:
        if record.release is None:
            return record.quality
        return named_quality(record, self._policy_for(record.target))

    def _log_judgement(self, record: AcquisitionRecord, files: str | None, outcome: str) -> None:
        if isinstance(self._module_for(record.target.owner), ImportVerifyingModule):
            logger.info(
                "import of acquisition %s: its name says %s, the files are %s: %s",
                record.id,
                self._named_quality(record),
                files or "not judged",
                outcome,
            )

    def _place_and_persist_import(
        self,
        record: AcquisitionRecord,
        layout: PurePosixPath,
        files: tuple[str, ...],
        readings: SourceReadings,
        *,
        pre_staged: dict[tuple[Path, Path], Path] | None = None,
        pre_stage_errors: dict[tuple[Path, Path], Exception] | None = None,
        defer_copy: bool = False,
        proven: Proven | None = None,
    ) -> tuple[AcquisitionRecord, tuple[ImportOutcome, ...]]:
        self._require_same_transfer(record)
        media = readings.media
        self.units.refuse_held(record.target, record.item_keys)
        if proven is not None:
            require_replaceable(record, proven, self._present_facts(record))
        refused = self._import_refusals(record, proven)
        accepted = tuple(key for key in record.item_keys if key not in refused)
        if not accepted:
            raise ImportRefused(refusal_message(refused))
        if proven is not None:
            raise NeedsJournal(self._plan_unit(record, layout, proven.unit, accepted, readings))
        module = self._module_for(record.target.owner)
        classifier = classifier_for(module)
        units = classifier.classify_transfer(files, requested_items=len(record.item_keys))
        if not units:
            raise NothingToImport("completed transfer contains no file to import")
        require_complete(units, record.query, readings.unread)
        pack = len(units) > 1
        source = units[0].parts[0].source
        if not pack:
            for part in units[0].parts:
                if part.source in readings.refused:
                    raise NothingToImport(f"{part.source.name}: {readings.refused[part.source]}")
        journaled = needs_journal(self._files, record.target, units, accepted)
        videos = visible_videos([Path(name) for name in files])
        names_its_own = (
            single_file_names_its_own(module, record, source, videos)
            if module is not None and not pack and len(units[0].parts) == 1
            else False
        )
        if journaled:
            if pack or names_its_own:
                name = unit_name(units[0], record.query)
                raise UnitHeld(
                    name,
                    "a release of several titles or items with files in parts cannot be imported",
                )
            raise NeedsJournal(self._plan_unit(record, layout, units[0], accepted, readings))
        if module is not None and (pack or names_its_own):
            placed, notes, failures = import_pack_each(
                PackPlacementDeps(
                    files=self._files,
                    units=self.units,
                    unit_destination=self._unit_destination,
                    refuse_foreign=self.refuse_foreign,
                    item_labels=self._item_labels,
                    stage_link=_stage_link_regular,
                    place_at=self._place_at,
                    can_defer_copy=_place is _default_place,
                ),
                record,
                module,
                units,
                refused,
                readings,
                pre_staged=pre_staged,
                pre_stage_errors=pre_stage_errors,
                defer_copy=defer_copy,
            )
        else:
            failures: list[ImportFailure] = []
            single = next(iter(media.values())) if len(media) == 1 else None
            destination = self._import_file(
                record.target,
                current_layout(
                    self._module_for, self._policy_for, record, layout, units[0], single
                ),
                source,
                item_keys=accepted,
                pre_staged=pre_staged,
                pre_stage_errors=pre_stage_errors,
                defer_copy=defer_copy,
            )
            placed = [Placed(destination, source, accepted)]
            notes: list[str] = []
            if refused:
                notes.append(refusal_note(len(refused), len(record.item_keys), refused))
        if linked := unfollowed_links(files, classifier.content_suffixes):
            names = ", ".join(path.name for path in linked)
            notes.append(f"links are never followed, so not imported: {names}")
        return settle_placed_import(
            SettlementDeps(
                store=self._store,
                files=self._files,
                module_for=self._module_for,
                revision_of=self._revision,
                note_incomplete=self._note_incomplete,
                remove_file=self._remove_file,
                remove_subtitles=self._remove_subtitles,
                extra_files=self._extra_files,
                place_file=_place_regular,
            ),
            record,
            placed,
            failures,
            notes,
            files,
            videos,
        )

    def _unit_publish_deps(self) -> UnitPublishDeps:
        return UnitPublishDeps(
            store=self._store,
            files=self._files,
            writes=self._writes,
            units=self.units,
            module_for=self._module_for,
            policy_for=self._policy_for,
            path_for=self._path_for,
            library_root=self._library_root,
            publication_root=self.publication_root,
            refuse_foreign=self.refuse_foreign,
            require_same_transfer=self._require_same_transfer,
            present_facts=self._present_facts,
            import_refusals=self._import_refusals,
            unfinished=self._unfinished,
            note_incomplete=self._note_incomplete,
            log_judgement=self._log_judgement,
            add_subtitles=self._add_subtitles,
            extra_files=self._extra_files,
            remove_subtitles=self._remove_subtitles,
            place_file=_place_regular,
        )

    def _plan_unit(
        self,
        record: AcquisitionRecord,
        stored: PurePosixPath,
        unit: ImportUnit,
        accepted: tuple[str, ...],
        readings: SourceReadings,
    ) -> UnitPlan:
        return plan_unit(self._unit_publish_deps(), record, stored, unit, accepted, readings)

    def publication_root(self, target: LibraryTarget, parts: Sequence[PlannedPart]) -> Path:
        """The folder whose presence says the drive the unit goes to is there."""

        recorded = self._path_for(target)
        root_folder = self._root_for(target)
        for root in (None if root_folder is None else Path(root_folder), self._library_root):
            if root is not None and all(part.destination.is_relative_to(root) for part in parts):
                if recorded is None:
                    make_folders(root)
                return root
        if recorded is None:
            raise ValueError("library root is not configured")
        return Path(recorded).parent

    def _publish_unit(
        self,
        record: AcquisitionRecord,
        plan: UnitPlan,
        files: Sequence[str],
        proven: Proven | None,
    ) -> AcquisitionRecord:
        return publish_unit(self._unit_publish_deps(), record, plan, files, proven)

    def _add_subtitles(
        self, record: AcquisitionRecord, placed: Sequence[Placed], files: Sequence[str]
    ) -> None:
        add_unit_subtitles(self._unit_publish_deps(), record, placed, files)

    def _require_same_transfer(self, record: AcquisitionRecord) -> None:
        self._store.require_canonical(record.id)
        current, _layout = self._store.get(record.id)
        if current.state is not AcquisitionState.GRABBED or (
            current.download_client,
            current.handle,
        ) != (record.download_client, record.handle):
            raise SettledElsewhere(current)
        if not self._target_exists(record.target):
            raise LookupError("the title this download was for is no longer in the library")

    def _revision(
        self, record: AcquisitionRecord, policy: DecisionPolicy | None = None
    ) -> Revision:
        release = record.release
        if release is None:
            return Revision()
        reading = (policy or self._policy_for(record.target)).reader.parse_title(release.title)
        return reading.revision if reading is not None else Revision()

    def _unit_destination(
        self,
        record: AcquisitionRecord,
        classifier: ContentClassifier,
        items: tuple[MediaItem, ...],
        unit: ImportUnit,
        media: MediaFacts | None,
    ) -> Path:
        source = unit.parts[0].source
        facts = self.file_facts(
            record.target, record.quality, record.release, source.stat().st_size, media
        )
        path, folder_depth = unit_path(classifier.unit_layout(items, unit, facts))
        return resolve_destination(
            self._path_for,
            self._library_root,
            record.target,
            path,
            source.suffix.lower(),
            folder_depth,
        )

    def _item_labels(self, target: LibraryTarget, items: Sequence[MediaItem]) -> str:
        return describe_items(
            presented_items(self._module_for(target.owner), target),
            {item.key for item in items},
            names=False,
        )

    def _import_refusals(
        self, record: AcquisitionRecord, proven: Proven | None = None
    ) -> dict[str, str]:
        return compute_import_refusals(
            record,
            files=self._files,
            policy_for=self._policy_for,
            module_for=self._module_for,
            revision_of=self._revision,
            proven=proven,
        )

    def stored_file_facts(self, item_file: ItemFile) -> FileFacts | None:
        """The facts a recorded file's name may state (organize, ADR-0050 Decision 9)."""

        return build_stored_file_facts(self._policy_for, self._stored_media, item_file)

    def file_facts(
        self,
        target: LibraryTarget,
        quality: str | None,
        release: Release | None,
        size: int | None = None,
        media: MediaFacts | None = None,
    ) -> FileFacts | None:
        """The facts a file name may state about this release (ADR-0050 Decision 9)."""

        return build_file_facts(self._policy_for, target, quality, release, size, media)

    def import_destination(
        self,
        target: LibraryTarget,
        layout: PurePosixPath,
        suffix: str,
        *,
        item_keys: tuple[str, ...] | None = None,
        folder_depth: int = 1,
        held: bool = True,
    ) -> Path:
        """Where an import with this module layout would be filed, under this host's rules."""

        [destination] = self.import_destinations(
            target,
            ((layout, suffix),),
            item_keys=item_keys,
            folder_depth=folder_depth,
            held=held,
        )
        return destination

    def import_destinations(
        self,
        target: LibraryTarget,
        files: Sequence[tuple[PurePosixPath, str]],
        *,
        item_keys: tuple[str, ...] | None = None,
        folder_depth: int = 1,
        held: bool = True,
    ) -> tuple[Path, ...]:
        """:meth:`import_destination` for each (layout, suffix) of one title's files."""

        destinations = tuple(
            resolve_destination(
                self._path_for, self._library_root, target, layout, suffix, folder_depth
            )
            for layout, suffix in files
        )

        def refuse_held(destination: Path) -> None:
            self.units.refuse_held(target, item_keys or (), str(destination))

        self.refuse_foreign_each(
            target,
            destinations,
            item_keys,
            first=refuse_held if held and self.units.any_open() else None,
        )
        return destinations

    def unfinished_manual_imports(self) -> tuple[str, ...]:
        """The titles whose manual import stopped."""

        return tuple(
            title_of(self._module_for, self._metadata_for, target, "a removed title")
            for target in self.units.waiting_manual()
        )

    def _import_file(
        self,
        target: LibraryTarget,
        layout: ImportLayout,
        source: Path,
        *,
        item_keys: tuple[str, ...] | None = None,
        pre_staged: dict[tuple[Path, Path], Path] | None = None,
        pre_stage_errors: Mapping[tuple[Path, Path], Exception] | None = None,
        defer_copy: bool = False,
    ) -> Path:
        path, folder_depth = unit_path(layout)
        destination = resolve_destination(
            self._path_for, self._library_root, target, path, source.suffix.lower(), folder_depth
        )
        self._place_at(
            target,
            destination,
            source,
            item_keys,
            pre_staged=pre_staged,
            pre_stage_errors=pre_stage_errors,
            defer_copy=defer_copy,
        )
        return destination

    def _place_at(
        self,
        target: LibraryTarget,
        destination: Path,
        source: Path,
        item_keys: tuple[str, ...] | None,
        *,
        pre_staged: dict[tuple[Path, Path], Path] | None = None,
        pre_stage_errors: Mapping[tuple[Path, Path], Exception] | None = None,
        defer_copy: bool = False,
    ) -> None:
        self.units.refuse_held(target, path=str(destination))
        self.refuse_foreign(target, destination, item_keys)
        make_folders(destination.parent)
        if same_entry(destination, source):
            return
        key = (source, destination)
        if pre_stage_errors is not None and key in pre_stage_errors:
            raise pre_stage_errors[key]
        if pre_staged is not None and key in pre_staged:
            staged = pre_staged.pop(key)
            commit_pending()
            try:
                os.replace(staged, destination)
            except BaseException:
                staged.unlink(missing_ok=True)
                raise
            return
        if defer_copy and _place is _default_place:
            _place_regular(source, destination, defer_copy=True)
        else:
            _place(source, destination)

    def refuse_foreign(
        self,
        target: LibraryTarget,
        destination: Path,
        item_keys: tuple[str, ...] | None = None,
    ) -> None:
        """Refuse an import that would replace another target's recorded file."""

        self.refuse_foreign_each(target, (destination,), item_keys)

    def refuse_foreign_each(
        self,
        target: LibraryTarget,
        destinations: Sequence[Path],
        item_keys: tuple[str, ...] | None = None,
        *,
        first: Callable[[Path], None] | None = None,
    ) -> None:
        """:meth:`refuse_foreign` for each destination in turn, after ``first``."""

        refuse_foreign_destinations(
            files=self._files,
            module_for=self._module_for,
            metadata_for=self._metadata_for,
            target=target,
            destinations=destinations,
            item_keys=item_keys,
            first=first,
        )

    def _hold(self, record: AcquisitionRecord, failure: ImportFailure) -> AcquisitionRecord:
        self._note_incomplete(record.id, (failure,))
        return self._update(
            replace(
                record,
                message=f"not imported yet, retrying: {failure.reason}",
                import_failures=(failure,),
            )
        )

    def _fail_and_block(self, record: AcquisitionRecord, message: str) -> AcquisitionRecord:
        block = self._block_release
        entry = None
        if block is not None and record.release is not None:
            entry = entry_for(record, f"{IMPORT_FAILURE_PREFIX}{message}")
            message = f"{message}; release blocklisted"
        failed = replace(record, state=AcquisitionState.FAILED, message=message, import_failures=())

        def settle() -> tuple[AcquisitionRecord, BlocklistEntry | None]:
            self._store.require_canonical(record.id)
            current, _layout = self._store.get(record.id)
            if current.state is not AcquisitionState.GRABBED or (
                current.download_client,
                current.handle,
            ) != (record.download_client, record.handle):
                raise SettledElsewhere(current)
            blocked = block(entry) if block is not None and entry is not None else None
            new_block = blocked[0] if blocked is not None and blocked[1] else None
            return self._store.update(failed), new_block

        try:
            updated, new_block = self._writes.run(settle)
        except SettledElsewhere as settled:
            return settled.record
        if self._events is not None:
            self._events.publish(AcquisitionUpdated(updated))
        if new_block is not None and not updated.manual and self._replace_blocked is not None:
            try:
                self._replace_blocked(new_block)
            except Exception:
                logger.exception("could not search for a replacement for download %s", updated.id)
        return updated

    def _update(self, record: AcquisitionRecord) -> AcquisitionRecord:
        if record.state is not AcquisitionState.GRABBED and record.import_failures:
            record = replace(record, import_failures=())
        current, _layout = self._store.get(record.id)
        if current == record:
            return current
        updated = self._writes.run(lambda: self._store.update(record))
        if self._events is not None:
            self._events.publish(AcquisitionUpdated(updated))
        return updated
