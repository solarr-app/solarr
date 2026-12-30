"""Folder walking, candidate matching, and request unit resolution for manual import."""

from __future__ import annotations

import os
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import replace
from pathlib import Path, PurePosixPath

from solarr.media import (
    ClaimCoordinator,
    ContentClassifier,
    FolderReader,
    ImportUnit,
    LibraryTarget,
    MediaClaim,
    ReleaseReading,
    UnitCompleteness,
    UnitPart,
    classifier_for,
)
from solarr.media_kinds import MediaKindDisabled
from solarr.storage.import_journal import path_key

from ._manual_models import (
    Folder,
    ImportableModule,
    ImportRequest,
    Kind,
    MatchCandidate,
    Refused,
    Suffixes,
    Tree,
    build_candidate,
    ignored_file,
    same_file,
    suffixes_of,
    validate_source,
)


def walk_folder(
    root: Path,
    kinds: tuple[Kind, ...],
    suffixes_in: Suffixes,
    *,
    max_depth: int,
    max_files: int,
) -> Folder:
    """The files of each kind below ``root``, up to ``max_files`` of each.

    Companions of other files are capped apart, so they never cost the others
    a place: one left out marks its folder unread and does not truncate the
    scan. Once a kind is at its cap, only ``max_files`` more folders are read
    for the others.
    """

    taken = {
        suffix: kind.classifier for kind in kinds for suffix in kind.classifier.content_suffixes
    }
    found: list[Path] = []
    listed_of: Counter[tuple[frozenset[str], bool]] = Counter()
    capped: set[frozenset[str]] = set()
    unread: dict[Path, str] = {}
    beside: frozenset[str] = frozenset()
    truncated = False
    pending: list[tuple[Path, int, frozenset[str]]] = [(root, 0, frozenset())]
    further = 0
    while pending and len(capped) < len(kinds):
        if capped:
            if further == max_files:
                for directory, _, _ in pending:
                    unread[directory] = "more folders than a scan reads"
                break
            further += 1
        directory, depth, above = pending.pop()
        try:
            with os.scandir(directory) as entries:
                listed = sorted(entries, key=lambda entry: entry.name)
        except OSError:
            truncated = True
            unread[directory if directory == root else directory.parent] = (
                "a folder that cannot be read"
            )
            continue
        if directory == root:
            beside, held = suffixes_of(listed), frozenset[str]()
        else:
            held = above | suffixes_of(listed)
        subfolders: list[Path] = []
        for entry in listed:
            classifier = taken.get(Path(entry.name).suffix.lower())
            try:
                folder = entry.is_dir(follow_symlinks=False)
                if not folder:
                    if classifier is None:
                        if entry.is_symlink() and entry.is_dir():
                            unread[directory] = "a symbolic link, which is not imported"
                        continue
                    if ignored_file(classifier, root, Path(entry.path), suffixes_in):
                        continue
                    if entry.is_symlink():
                        unread[directory] = "a symbolic link, which is not imported"
                        continue
                    if not entry.is_file(follow_symlinks=False):
                        unread[directory] = "something that is not a regular file"
                        continue
            except OSError:
                unread[directory] = "a file that cannot be read"
                continue
            companion = not folder and classifier is not None and bool(classifier.yields_to & held)
            try:
                entry.name.encode("utf-8")
            except UnicodeEncodeError:
                truncated = truncated or not companion
                unread[directory] = "a name that cannot be read"
                continue
            if folder:
                if depth + 1 <= max_depth:
                    subfolders.append(Path(entry.path))
                else:
                    truncated = True
                    unread[directory] = "folders nested too deep to read"
                continue
            assert classifier is not None
            kind = classifier.content_suffixes
            if listed_of[kind, companion] == max_files:
                if companion:
                    unread[directory] = "more files beside videos than a scan reads"
                else:
                    capped.add(kind)
                    truncated = True
                continue
            listed_of[kind, companion] += 1
            found.append(Path(entry.path))
        pending.extend((folder, depth + 1, held) for folder in reversed(subfolders))
    holes: dict[Path, str] = {}
    for where, why in unread.items():
        for folder in (where, *where.parents):
            if folder in holes:
                break
            holes[folder] = why
            if folder == root:
                break
    return Folder(tuple(sorted(found)), truncated, holes, frozenset(capped), beside, max_files)


def regular_files(folder: Path, *, recursive: bool, max_depth: int, max_files: int) -> list[Path]:
    """The regular files in ``folder`` (and below it), links never followed."""

    found: list[Path] = []
    pending = [(folder, 0)]
    while pending and len(found) < max_files:
        directory, depth = pending.pop()
        try:
            with os.scandir(directory) as entries:
                listed = sorted(entries, key=lambda entry: entry.name)
        except OSError:
            continue
        for entry in listed:
            try:
                if entry.is_symlink():
                    continue
                if entry.is_dir(follow_symlinks=False):
                    if recursive and depth + 1 <= max_depth:
                        pending.append((Path(entry.path), depth + 1))
                    continue
                if entry.is_file(follow_symlinks=False):
                    found.append(Path(entry.path))
            except OSError:
                continue
    return found[:max_files]


def folder_view(root: Path, relative: str) -> str:
    """The path of ``relative``'s folder, under a file name that says nothing."""

    path = PurePosixPath(relative)
    return (PurePosixPath(root.name) / path.parent / f"1{path.suffix}").as_posix()


def path_views(root: Path, relative: str) -> tuple[str, ...]:
    """The file's own name first, then the path with its folders as evidence."""

    return (PurePosixPath(relative).name, f"{root.name}/{relative}")


def folder_claims(
    coordinator: ClaimCoordinator,
    modules: dict[str, ImportableModule],
    root: Path,
    relative: str,
) -> frozenset[MediaClaim]:
    """Use the first library title named by an ancestor as path scope."""

    path = PurePosixPath(relative)
    folders = (root.name, *path.parts[:-1])
    for index, folder in enumerate(folders):
        neutral_by_domain: dict[str, tuple[ReleaseReading, ...]] = {}
        for module in modules.values():
            domain = module.reader.domain
            if domain not in neutral_by_domain:
                reader = module.reader
                neutral_by_domain[domain] = (
                    reader.parse_folder_candidates(folder)
                    if isinstance(reader, FolderReader)
                    else reader.parse_candidates(folder)
                )
        scope = tuple(
            target
            for module in modules.values()
            for target in module.possible_targets(folder, neutral_by_domain[module.reader.domain])
        )
        if not scope:
            continue
        scoped_path = PurePosixPath(*path.parts[max(0, index - 1) :]).as_posix()
        claims = coordinator.resolve_path(scoped_path, scope=scope)
        scoped_targets = set(scope)
        claimed_targets = {claim.target for claim in claims}
        if len(claimed_targets) == 1:
            (claimed_target,) = claimed_targets
            claimed_domain = modules[claimed_target.owner].reader.domain
            same_domain_scoped = {
                target
                for target in scoped_targets
                if modules[target.owner].reader.domain == claimed_domain
            }
            if len(same_domain_scoped) > 1:
                return frozenset()
        widths = {
            target: min(len(claim.items) for claim in claims if claim.target == target)
            for target in {claim.target for claim in claims}
        }
        return frozenset(claim for claim in claims if len(claim.items) == widths[claim.target])
    return frozenset()


def find_candidates(
    coordinator: ClaimCoordinator,
    modules: dict[str, ImportableModule],
    root: Path,
    relative: str,
    *,
    several: bool = False,
) -> tuple[MatchCandidate, ...]:
    views = path_views(root, relative)
    if several:
        # A chapter's own name may be another title's, so the folder of several
        # files speaks first.
        views = (folder_view(root, relative), *views)
    claims: frozenset[MediaClaim] = frozenset()
    for view in views:
        claims = coordinator.resolve_path(view)
        if claims:
            break
    if not claims:
        claims = folder_claims(coordinator, modules, root, relative)
    targets: dict[LibraryTarget, set[MediaClaim]] = {}
    for claim in claims:
        targets.setdefault(claim.target, set()).add(claim)
    candidates: list[MatchCandidate] = []
    for target, owned in targets.items():
        module = modules[target.owner]
        preferred = module.select(target, frozenset(owned))
        if not preferred:
            continue
        presentation = module.presentation(target)
        keys = tuple(item.key for item in preferred[0].items)
        candidates.append(build_candidate(presentation, keys))
    candidates.sort(
        key=lambda candidate: (
            candidate.title,
            candidate.target.owner,
            candidate.target.key,
        )
    )
    return tuple(candidates)


def resolve_request(
    root: Path,
    request: ImportRequest,
    modules: dict[str, ImportableModule],
    tree: Tree,
    require_enabled: Callable[[str], None],
) -> ImportUnit:
    """The files a request stands for, checked, and grouped as a scan would."""

    try:
        require_enabled(request.target.owner)
    except MediaKindDisabled as error:
        raise Refused(str(error)) from None
    members = request.paths or (request.path,)
    if PurePosixPath(request.path) not in map(PurePosixPath, members):
        raise Refused("path must be one of paths")
    suffixes = frozenset[str]().union(
        *(classifier_for(one).content_suffixes for one in modules.values())
    )
    sources = [validate_source(root, member, suffixes) for member in members]
    module = modules.get(request.target.owner)
    if module is None:
        raise Refused(f"no media module owns targets of kind {request.target.owner!r}")
    classifier = classifier_for(module)
    for source in sources:
        if source.suffix.lower() not in classifier.content_suffixes:
            raise Refused(f"this title does not take {source.suffix.lower()} files")
        if tree.ignored(classifier, source):
            raise Refused("this is a companion of a video, so it is not imported")
    alone = classifier.group_manual_files(root, sources)
    if len(sources) > 1:
        return _grouped_sources(sources, alone, classifier, tree)
    [unit] = alone
    if unit.folder is None:
        return unit
    holding = tree.holding(classifier, sources[0])
    if holding is None:
        raise Refused("the scan did not reach this file; scan a folder nearer to it")
    unsure = holding.completeness is not UnitCompleteness.COMPLETE
    if len(holding.parts) == 1:
        unit = holding
    elif request.paths and unsure:
        unit = replace(
            unit, completeness=UnitCompleteness.COMPLETE, reason="", folder=holding.folder
        )
    elif holding.parts[0].source != sources[0]:
        raise Refused("this is one of several files; import them together")
    elif unsure:
        raise Refused(holding.reason)
    else:
        unit = holding
    assert unit.folder is not None
    if (why := tree.walk().missing(unit.folder, classifier.content_suffixes)) is not None:
        raise Refused(why)
    return unit


def _grouped_sources(
    sources: Sequence[Path],
    units: Sequence[ImportUnit],
    classifier: ContentClassifier,
    tree: Tree,
) -> ImportUnit:
    """The one unit a person made of several files, in the order they gave."""

    folders = [unit.folder for unit in units if unit.folder is not None]
    if len(folders) != len(units):
        raise Refused("this title takes one file at a time")
    for folder in folders:
        if (why := tree.walk().missing(folder, classifier.content_suffixes)) is not None:
            raise Refused(why)
    parts = tuple(
        UnitPart(source, "primary", position=index) for index, source in enumerate(sources, start=1)
    )
    return ImportUnit(
        parts,
        representative=sources[0],
        folder=Path(os.path.commonpath(folders)),
    )


def refuse_overlaps(
    root: Path, requests: Sequence[ImportRequest], units: Sequence[ImportUnit | Refused]
) -> None:
    """Refuse a request list that names one file twice, however it spells it."""

    taken: dict[str, list[str]] = {}
    for request, unit in zip(requests, units, strict=True):
        named = list(request.paths) or (
            [part.source.relative_to(root).as_posix() for part in unit.parts]
            if isinstance(unit, ImportUnit)
            else [request.path]
        )
        for one in named:
            path = PurePosixPath(one).as_posix()
            alike = taken.setdefault(path_key(path), [])
            if any(path == other or same_file(root / path, root / other) for other in alike):
                raise ValueError("a file may be imported only once per request")
            alike.append(path)
