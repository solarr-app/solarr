"""Review and import files that already exist on the host (ADR-0047).

Transport-independent and media-kind-blind: a file's reading comes from the
claim coordinator and each target's own ``select``, its destination from the
owning module's ``import_layout`` through the acquisition's destination rules,
and its labels from the module's presentation. Nothing here names a kind.

The host never changes a source file and never replaces anything already at a
destination. Every decision is made from the filesystem and the item file
records, which is what makes a repeated request complete an interrupted one
instead of duplicating it. An item of several files is published through the
import journal (ADR-0091), whose open entry a repeat takes up first.
"""

from __future__ import annotations

import filecmp
import logging
import os
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime
from functools import cache, partial
from pathlib import Path, PurePosixPath
from threading import Lock

from solarr.acquisition.service import AcquisitionService
from solarr.acquisition.upgrades import ItemFileService
from solarr.files.library_folders import make_folders
from solarr.files.publication import PlannedPart
from solarr.files.records import VIDEO_SUFFIXES, ItemFile, ItemFilePart
from solarr.files.subtitle_files import (
    ExtraFileConfiguration,
    is_regular_file,
    matching_subtitles,
    place_subtitles,
)
from solarr.host import WriteCoordinator
from solarr.imports.placement import SOURCE_READ_BUDGET, ImportPlacement, SourceReader
from solarr.imports.unit import UnitPlan, manual_item_files, waiting
from solarr.managed_paths import copy_regular, staged_name
from solarr.media import (
    ClaimCoordinator,
    ImportUnit,
    LibraryTarget,
    TitleReading,
    UnitCompleteness,
    classifier_for,
)
from solarr.media.acquisition_content import non_sample_videos
from solarr.policy.decision import DecisionPolicy
from solarr.queue import AcquisitionRecord
from solarr.storage.import_journal import JournalEntry, ManualInventory
from solarr.transaction import commit_pending

from ._manual_models import (
    ImportableModule,
    ImportRequest,
    ImportResult,
    InvalidImportFolder,
    Kind,
    MatchCandidate,
    MatchState,
    Plan,
    PreviewStatus,
    Refused,
    ResultStatus,
    ScannedFile,
    ScannedPart,
    ScanResult,
    SelectionPreview,
    Tree,
    folder_suffixes,
    kinds_of,
    live_warning,
    owned_modules,
    refuse_taken,
    regular_identity,
    remove_empty,
    resolved_unit,
    same_content,
    same_file,
    still_published,
    validate_folder,
)
from ._manual_plan import (
    UNKNOWN_QUALITY,
    PlannerDeps,
    build_plan,
    parse_reading,
    present_paths,
    refuse_unrecordable,
    resolve_items,
    unit_destinations,
)
from ._manual_scan import (
    find_candidates,
    refuse_overlaps,
    regular_files,
    resolve_request,
    walk_folder,
)
from ._manual_scan import folder_claims as _folder_claims

__all__ = [
    "MAX_DEPTH",
    "MAX_FILES",
    "SOURCE_READ_BUDGET",
    "UNKNOWN_QUALITY",
    "ImportRequest",
    "ImportResult",
    "ImportableModule",
    "InvalidImportFolder",
    "ManualImportService",
    "MatchCandidate",
    "MatchState",
    "PreviewStatus",
    "ResultStatus",
    "ScanResult",
    "ScannedFile",
    "ScannedPart",
    "SelectionPreview",
    "TitleReading",
    "_folder_claims",
]

logger = logging.getLogger(__name__)

MAX_DEPTH = 8
MAX_FILES = 2_000


def _stage(source: Path, destination: Path) -> Path:
    """Create one attempt-owned staging file beside the destination."""
    # Stored state that precedes this effect is durable before it.
    commit_pending()

    staged = staged_name(destination)
    try:
        # Never follow a link: a source swapped since validation must not
        # import the link target.
        os.link(source, staged, follow_symlinks=False)
    except OSError:
        try:
            try:
                copy_regular(source, staged)
            except ValueError:
                raise Refused("source is not a regular file") from None
        except BaseException:
            staged.unlink(missing_ok=True)
            raise
    return staged


def _publish(staged: Path, destination: Path) -> None:
    """Publish an attempt-owned stage without replacing another writer."""
    # Stored state that precedes this effect is durable before it.
    commit_pending()

    try:
        os.link(staged, destination)
    except FileExistsError:
        raise Refused("destination already exists; refusing to overwrite it") from None
    except OSError:
        if os.path.lexists(destination):
            raise Refused("destination already exists; refusing to overwrite it") from None
        os.rename(staged, destination)
        staged.unlink(missing_ok=True)


class ManualImportService:
    def __init__(
        self,
        modules: Callable[[], Sequence[ImportableModule]],
        acquisitions: AcquisitionService,
        imports: ImportPlacement,
        policy_for: Callable[[LibraryTarget], DecisionPolicy],
        files: ItemFileService,
        writes: WriteCoordinator,
        roots: Callable[[], tuple[Path, ...]],
        *,
        extra_files: Callable[[], ExtraFileConfiguration] | None = None,
        read_source: SourceReader = lambda _path, /, *, timeout=None: None,
        all_modules: Callable[[], Sequence[ImportableModule]] | None = None,
        require_enabled: Callable[[str], None] = lambda _owner: None,
    ) -> None:
        self._all_modules = all_modules or modules
        self._require_enabled = require_enabled
        self._read_source = read_source
        self._modules = modules
        self._acquisitions = acquisitions
        self._imports = imports
        self._policy_for = policy_for
        self._files = files
        self._writes = writes
        self._roots = roots
        self._extra_files = extra_files
        self._serial = Lock()

    _candidates = staticmethod(find_candidates)
    _reading = staticmethod(parse_reading)

    def _planner_deps(self) -> PlannerDeps:
        return PlannerDeps(
            imports=self._imports,
            policy_for=self._policy_for,
            files=self._files,
            roots=self._roots,
            read_source=self._read_source,
            compare_files=filecmp.cmp,
            source_read_budget=SOURCE_READ_BUDGET,
        )

    def _by_owner(self) -> dict[str, ImportableModule]:
        return owned_modules(self._modules())

    def _every_owner(self) -> dict[str, ImportableModule]:
        return owned_modules(self._all_modules())

    def _tree(self, root: Path, modules: Mapping[str, ImportableModule]) -> Tree:
        suffixes_in = cache(folder_suffixes)
        walk = partial(
            walk_folder,
            root,
            kinds_of(modules),
            suffixes_in,
            max_depth=MAX_DEPTH,
            max_files=MAX_FILES,
        )
        return Tree(root, walk, suffixes_in)

    # -- scan --------------------------------------------------------------

    def scan(self, folder: str) -> ScanResult:
        root = validate_folder(folder)
        modules = self._by_owner()
        tree = self._tree(root, modules)
        live = self._acquisitions.live()
        units: list[tuple[ImportUnit, Kind, ClaimCoordinator]] = []
        for kind in kinds_of(modules):
            coordinator = ClaimCoordinator(tuple(kind.modules.values()))
            units.extend((unit, kind, coordinator) for unit in tree.units(kind.classifier))
        scanned: list[ScannedFile] = []
        for unit, kind, coordinator in sorted(units, key=lambda found: found[0].parts[0].source):
            file = self._scanned(root, unit, kind, coordinator, modules, tree, live)
            if file is not None:
                scanned.append(file)
        return ScanResult(str(root), tuple(scanned), tree.walk().truncated)

    def _scanned(
        self,
        root: Path,
        unit: ImportUnit,
        kind: Kind,
        coordinator: ClaimCoordinator,
        modules: dict[str, ImportableModule],
        tree: Tree,
        live: Sequence[AcquisitionRecord],
    ) -> ScannedFile | None:
        classifier = kind.classifier
        walk = tree.walk()
        paths = tuple(part.source.relative_to(root).as_posix() for part in unit.parts)
        sizes = [part.source.stat(follow_symlinks=False).st_size for part in unit.parts]
        several = len(paths) > 1
        parts = (
            tuple(
                ScannedPart(path, size, part.position)
                for path, size, part in zip(paths, sizes, unit.parts, strict=True)
            )
            if several
            else ()
        )
        candidates = find_candidates(coordinator, kind.modules, root, paths[0], several=several)
        companion = any(tree.companion(classifier, part.source) for part in unit.parts)
        if companion and not candidates:
            return None
        reading = None if candidates else classifier.unmatched_title_reading(root, unit)
        missing = (
            None if unit.folder is None else walk.missing(unit.folder, classifier.content_suffixes)
        )
        reason = unit.reason
        proposable = unit.completeness is UnitCompleteness.COMPLETE
        if companion or (
            classifier.yields_to & walk.beside
            and any(part.source.parent == root for part in unit.parts)
        ):
            proposable = False
            reason = "this lies beside a video; choose it only if it is a title of its own"
        reason = missing or reason
        match: MatchState = "unmatched"
        proposal = None
        if candidates:
            match = "ambiguous"
            if len(candidates) == 1 and proposable:
                match = "matched"
                chosen = candidates[0]
                request = ImportRequest(
                    paths[0], chosen.target, chosen.item_keys, paths if several else ()
                )
                known = unit if missing is None else Refused(missing)
                proposal = self._preview(root, request, modules, live, known, compare=False)
        return ScannedFile(
            paths[0], sum(sizes), match, candidates, proposal, reading, parts, reason
        )

    # -- preview -----------------------------------------------------------

    def preview(
        self, folder: str, requests: Sequence[ImportRequest]
    ) -> tuple[SelectionPreview, ...]:
        root = validate_folder(folder)
        modules = self._by_owner()
        live = self._acquisitions.live()
        units = self._resolve_all(root, requests, modules)
        if any(
            request.paths or (isinstance(unit, ImportUnit) and len(unit.parts) > 1)
            for request, unit in zip(requests, units, strict=True)
        ):
            refuse_overlaps(root, requests, units)
        return tuple(
            self._preview(root, request, modules, live, unit)
            for request, unit in zip(requests, units, strict=True)
        )

    def _preview(
        self,
        root: Path,
        request: ImportRequest,
        modules: dict[str, ImportableModule],
        live: Sequence[AcquisitionRecord],
        unit: ImportUnit | Refused,
        *,
        compare: bool = True,
    ) -> SelectionPreview:
        try:
            plan = build_plan(
                self._planner_deps(),
                root,
                request,
                modules,
                resolved_unit(unit),
                compare=compare,
            )
        except Refused as refusal:
            return SelectionPreview(
                request.path, request.target, request.item_keys, "blocked", None, None, str(refusal)
            )
        return SelectionPreview(
            request.path,
            request.target,
            tuple(item.key for item in plan.items),
            "already_imported" if plan.already_imported else "ready",
            str(plan.destination),
            plan.quality,
            "already imported at this destination"
            if plan.already_imported
            else "a file already exists at the destination; it is adopted only if identical"
            if plan.unverified_destination
            else "",
            "" if plan.already_imported else live_warning(plan, live),
            plan.several,
        )

    def _resolve_all(
        self, root: Path, requests: Sequence[ImportRequest], modules: dict[str, ImportableModule]
    ) -> tuple[ImportUnit | Refused, ...]:
        tree = self._tree(root, modules)
        units: list[ImportUnit | Refused] = []
        for request in requests:
            try:
                units.append(resolve_request(root, request, modules, tree, self._require_enabled))
            except Refused as refusal:
                units.append(refusal)
        return tuple(units)

    # -- import ------------------------------------------------------------

    def run(self, folder: str, requests: Sequence[ImportRequest]) -> tuple[ImportResult, ...]:
        """Import each reviewed unit independently and report every one."""

        root = validate_folder(folder)
        sources = [PurePosixPath(request.path).as_posix() for request in requests]
        if len(set(sources)) != len(sources):
            raise ValueError("a file may be imported only once per request")
        with self._serial:
            modules = self._by_owner()
            units = self._resolve_all(root, requests, modules)
            refuse_overlaps(root, requests, units)
            return tuple(
                self._import(root, request, modules, unit)
                for request, unit in zip(requests, units, strict=True)
            )

    def _import(
        self,
        root: Path,
        request: ImportRequest,
        modules: dict[str, ImportableModule],
        unit: ImportUnit | Refused,
    ) -> ImportResult:
        def result(status: ResultStatus, message: str, plan: Plan | None = None) -> ImportResult:
            return ImportResult(
                request.path,
                request.target,
                request.item_keys,
                status,
                None if plan is None else str(plan.destination),
                message,
                () if plan is None else plan.several,
            )

        left = self._imports.units.reconcile_manual(request.target, request.item_keys)
        if left is not None:
            return result(
                "failed", f"an earlier import of these files is unfinished ({waiting(left)})"
            )
        try:
            plan = build_plan(self._planner_deps(), root, request, modules, resolved_unit(unit))
        except Refused as refusal:
            return result("failed", str(refusal))
        video = plan.unit.folder is None
        if plan.already_imported:
            notes = (
                self._writes.run(
                    lambda: self._import_subtitles(root, plan, modules.get(plan.target.owner))
                )
                if video
                else []
            )
            return result(
                "already_imported",
                "; ".join(("already imported at this destination", *notes)),
                plan,
            )
        if plan.in_place:
            try:
                identities = [regular_identity(path) for path in plan.destinations]
                self._writes.run(lambda: self._record_in_place(request, plan, identities))
            except Refused as refusal:
                return result("failed", str(refusal), plan)
            except OSError as error:
                return result("failed", f"import failed: {error.strerror or error}", plan)
            stay = "files stay where they are" if plan.several else "file stays where it is"
            return result("imported", f"imported; the {stay}", plan)
        if len(plan.destinations) > 1:
            try:
                entry, left_behind = self._publish_unit(plan)
            except (Refused, LookupError, ValueError) as error:
                return result("failed", str(error), plan)
            except OSError as error:
                return result("failed", f"import failed: {error.strerror or error}", plan)
            if entry.phase not in ("done", "retiring"):
                return result("failed", waiting(entry), plan)
            return result("imported", "; ".join(("imported", *left_behind)), plan)
        try:
            created = make_folders(plan.destination.parent)
            staged: Path | None = None
            try:
                try:
                    source_identity = regular_identity(plan.source)
                    staged = _stage(plan.source, plan.destination)
                    if regular_identity(plan.source) != source_identity:
                        raise Refused("source changed while the file was staged; retry")
                    staged_identity = regular_identity(staged)
                    stage_path = staged
                    self._writes.run(
                        lambda: self._publish_and_record(
                            root,
                            request,
                            plan,
                            stage_path,
                            source_identity,
                            staged_identity,
                        )
                    )
                finally:
                    if staged is not None:
                        staged.unlink(missing_ok=True)
            except BaseException:
                remove_empty(created)
                raise
        except Refused as refusal:
            return result("failed", str(refusal), plan)
        except OSError as error:
            return result("failed", f"import failed: {error.strerror or error}", plan)
        notes = self._writes.run(
            lambda: (
                self._import_subtitles(root, plan, modules.get(plan.target.owner))
                if video and still_published(plan.destination, staged_identity)
                else []
            )
        )
        return result("imported", "; ".join(("imported", *notes)), plan)

    def _record_in_place(
        self,
        request: ImportRequest,
        plan: Plan,
        identities: Sequence[tuple[int, int, int, int]],
    ) -> None:
        module = self._every_owner()[plan.target.owner]
        resolve_items(module, request)
        if reason := self._imports.units.busy(plan.target):
            raise Refused(reason)
        current = unit_destinations(
            self._imports, classifier_for(module), plan.target, plan.items, plan.unit
        )
        if present_paths(self._roots, plan.unit, current) != plan.destinations:
            raise Refused("the import target changed while the files were checked; retry")
        refuse_unrecordable(self._imports, plan.target, plan.items, plan.destinations)
        if [regular_identity(path) for path in plan.destinations] != list(identities):
            raise Refused("a file changed while it was checked; retry")
        refuse_taken(
            module,
            plan.target,
            (self._files.get(plan.target, item.key) for item in plan.items),
            set(map(str, plan.destinations)),
            plan.source,
        )
        parts = tuple(
            ItemFilePart(str(path), part.role, identity[2], part.position)
            for part, path, identity in zip(
                plan.unit.parts, plan.destinations, identities, strict=True
            )
        )
        for file in manual_item_files(
            plan.target,
            tuple(item.key for item in plan.items),
            parts,
            ManualInventory(plan.quality, plan.revision, plan.release_title),
        ):
            self._files.record(file)

    def _publish_unit(self, plan: Plan) -> tuple[JournalEntry, tuple[str, ...]]:
        identities = [regular_identity(part.source) for part in plan.unit.parts]
        adopted = [
            os.path.lexists(destination) and not same_file(part.source, destination)
            for part, destination in zip(plan.unit.parts, plan.destinations, strict=True)
        ]
        parts = tuple(
            PlannedPart(destination if copy else part.source, destination, part.role, part.position)
            for part, destination, copy in zip(
                plan.unit.parts, plan.destinations, adopted, strict=True
            )
        )

        def check(entry: JournalEntry) -> None:
            for old in entry.superseded:
                if os.path.lexists(old.path):
                    raise Refused(
                        f"this title already has a file at {old.path}; "
                        "remove it before importing another"
                    )
            if [regular_identity(part.source) for part in plan.unit.parts] != identities:
                raise Refused("a source changed while the files were staged; retry")
            for part, destination, copy in zip(
                plan.unit.parts, plan.destinations, adopted, strict=True
            ):
                if copy and not same_content(part.source, destination, compare_files=filecmp.cmp):
                    raise Refused(f"the file at {destination} changed; retry")
            module = self._every_owner()[plan.target.owner]
            current = unit_destinations(
                self._imports,
                classifier_for(module),
                plan.target,
                plan.items,
                plan.unit,
                held=False,
            )
            if current != plan.destinations:
                raise Refused("the import target changed while the files were staged; retry")

        publication = self._imports.units.publish_manual(
            UnitPlan(
                plan.target,
                tuple(item.key for item in plan.items),
                self._imports.publication_root(plan.target, parts),
                parts,
            ),
            ManualInventory(plan.quality, plan.revision, plan.release_title),
            check,
        )
        return publication.entry, publication.notes

    def _import_subtitles(
        self, root: Path, plan: Plan, module: ImportableModule | None
    ) -> list[str]:
        configuration = self._extra_files() if self._extra_files is not None else None
        if configuration is None or not configuration.import_files:
            return []
        try:
            return self._place_subtitles(root, plan, module, configuration.suffixes)
        except (LookupError, OSError, ValueError) as error:
            logger.warning("subtitle files of %s were not imported: %s", plan.source, error)
            return [f"subtitle files were not imported: {error}"]

    def _place_subtitles(
        self, root: Path, plan: Plan, module: ImportableModule | None, wanted: frozenset[str]
    ) -> list[str]:
        folder = plan.source.parent
        files = regular_files(
            folder, recursive=folder != root, max_depth=MAX_DEPTH, max_files=MAX_FILES
        )
        candidates = [path for path in files if path.suffix.lower() in wanted]
        if not candidates:
            return []
        videos = [path for path in files if path.suffix.lower() in VIDEO_SUFFIXES]
        only_video = len(videos) <= 2 and len(non_sample_videos(files)) == 1
        keys = {item.key for item in plan.items}

        def names_same_items(candidate: Path) -> bool:
            if module is None:
                return False
            claims = ClaimCoordinator((module,)).resolve_path(candidate.name, scope=(plan.target,))
            if not claims:
                return False
            narrowest = min(len(claim.items) for claim in claims)
            selected = module.select(
                plan.target,
                frozenset(claim for claim in claims if len(claim.items) == narrowest),
            )
            return bool(selected) and {item.key for item in selected[0].items} == keys

        def place(source: Path, destination: Path) -> None:
            if os.path.lexists(destination):
                if is_regular_file(destination) and filecmp.cmp(source, destination, shallow=False):
                    return
                raise ValueError(f"a file already exists at {destination}")
            staged = _stage(source, destination)
            try:
                _publish(staged, destination)
            except Refused as refusal:
                raise ValueError(str(refusal)) from None
            finally:
                staged.unlink(missing_ok=True)

        matched = matching_subtitles(
            plan.source, candidates, names_same_items=names_same_items, only_video=only_video
        )
        _placed, notes = place_subtitles(plan.destination, matched, place)
        return notes

    def _publish_and_record(
        self,
        root: Path,
        request: ImportRequest,
        frozen: Plan,
        staged: Path,
        source_identity: tuple[int, int, int, int],
        staged_identity: tuple[int, int, int, int],
    ) -> None:
        modules = self._every_owner()
        current = build_plan(
            self._planner_deps(),
            root,
            request,
            modules,
            frozen.unit,
            media=frozen.media,
            facts=frozen.facts,
            read_media=False,
        )
        if current.destination != frozen.destination or current.source != frozen.source:
            raise Refused("the import target changed while the file was staged; retry")
        if regular_identity(current.source) != source_identity:
            raise Refused("source changed while the file was staged; retry")
        if regular_identity(staged) != staged_identity:
            raise Refused("staged file changed before publication; retry")
        if not os.path.lexists(current.destination):
            _publish(staged, current.destination)
        elif not same_content(staged, current.destination, compare_files=filecmp.cmp):
            raise Refused(
                "destination appeared while the file was staged; refusing to overwrite it"
            )
        self._record(current, modules.get(current.target.owner), request.path)

    def _record(self, plan: Plan, module: ImportableModule | None, relative: str) -> None:
        refuse_taken(
            module,
            plan.target,
            (self._files.get(plan.target, item.key) for item in plan.items),
            {str(plan.destination)},
            plan.source,
        )
        size = plan.destination.stat().st_size
        for item in plan.items:
            self._files.record(
                ItemFile(
                    None,
                    plan.target,
                    item.key,
                    str(plan.destination),
                    plan.quality,
                    plan.revision,
                    size,
                    0,
                    PurePosixPath(relative).name,
                    None,
                    datetime.now(UTC),
                )
            )
