"""Durable review-only cleanup scans from media-server activity (ADR-0053)."""

from __future__ import annotations

import hashlib
import json
import logging
from collections import Counter
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from typing import Literal, Protocol

from solarr.files import ItemFile, sizes_by_path
from solarr.host import WriteCoordinator
from solarr.jobs import JobService
from solarr.media import CleanupDescriptor, CleanupModule, LibraryTarget
from solarr_plugin_api import ActivitySnapshot, ActivityTarget, MetadataIdentifier

ScanState = Literal["queued", "running", "completed", "failed", "interrupted"]
#: What a scan decided about one target, stored with the scan.
CandidateVerdict = Literal[
    "candidate", "protected", "watched", "young", "unknown", "unmatched", "ambiguous"
]
#: A candidate's standing as read: its verdict, unless the read finds the scan
#: no longer answers for it (``unavailable``, ``stale``) or a person excluded
#: the target (``excluded``). Computed on each read and never stored.
CandidateStatus = Literal[
    "candidate",
    "excluded",
    "protected",
    "watched",
    "young",
    "unknown",
    "unmatched",
    "ambiguous",
    "stale",
    "unavailable",
]
IdentityRelation = Literal["exact", "conflict", "none"]
CleanupPreset = Literal["movies", "series", "anime", "audiobooks"]
logger = logging.getLogger(__name__)

#: The most candidates one read answers: the host's list cap, so every rows-per-page
#: choice a reader is offered (10–200) is a page this read accepts.
MAX_CANDIDATE_PAGE = 200
#: Past this many changed candidates in one scan, fall back to full evaluation
#: instead of checking targets one by one and listing them in SQL.
INCREMENTAL_TARGET_LIMIT = 32

#: What a scan reviews when its server's manifest names no known kind.
DEFAULT_SCANNED_KINDS = frozenset({"movie", "series"})

UNAVAILABLE_CONNECTOR_REASON = "Media-server connector is unavailable"
STALE_EXPIRED_REASON = "Activity snapshot is older than 24 hours"
STALE_CONFIG_REASON = "Media-server configuration changed after this scan"
STALE_INVENTORY_REASON = "Local target or managed-file inventory changed after this scan"
EXCLUDED_REASON = "Manually excluded from cleanup review"


def apply_live_status(
    row: CleanupCandidate,
    *,
    excluded: bool,
    global_override: tuple[Literal["unavailable", "stale"], str] | None = None,
    stale: bool = False,
) -> CleanupCandidate:
    """Derive a candidate's live standing from its stored verdict and current state."""

    if global_override is not None:
        return replace(row, status=global_override[0], reason=global_override[1], excluded=excluded)
    if stale:
        return replace(row, status="stale", reason=STALE_INVENTORY_REASON, excluded=excluded)
    if excluded:
        return replace(row, status="excluded", reason=EXCLUDED_REASON, excluded=True)
    return replace(row, excluded=False)


@dataclass(frozen=True, slots=True)
class CleanupScan:
    id: str
    instance_key: str
    age_days: int
    state: ScanState
    job_id: int
    created: datetime
    completed: datetime | None
    expires_at: datetime | None
    user_count: int
    message: str
    row_count: int
    configuration_identity: str
    inventory_revision: int | None = None


@dataclass(frozen=True, slots=True)
class CleanupInventory:
    """Database-backed inventory change tracking and single-target lookups.

    Injected only when descriptors and files come from tables stamped in
    ``target_revisions`` (ADR-0079), so a scan records its starting revision and
    each candidate page re-hashes only targets stamped since then.
    """

    revision: Callable[[], int | None]
    changed_since: Callable[[int], tuple[int, frozenset[LibraryTarget] | None]]
    descriptor: Callable[[LibraryTarget], CleanupDescriptor | None]
    files: Callable[[LibraryTarget], Sequence[ItemFile]]


@dataclass(frozen=True, slots=True)
class CleanupCandidate:
    target: LibraryTarget
    title: str
    preset: CleanupPreset
    status: CandidateStatus
    reason: str
    match_reason: str
    external_id: str | None
    added_at: datetime | None
    age_days: int | None
    size_bytes: int
    file_count: int
    excluded: bool = False
    inventory_identity: str = ""
    #: The scan's own verdict and its reason, which a read never overwrites:
    #: ``status`` and ``reason`` say why the verdict does not stand now, when it
    #: does not.
    verdict: CandidateVerdict = field(kw_only=True)
    verdict_reason: str = field(kw_only=True)


@dataclass(frozen=True, slots=True)
class CleanupPage:
    scan: CleanupScan
    items: tuple[CleanupCandidate, ...]
    total: int
    offset: int
    limit: int


class CleanupConflictError(ValueError):
    pass


class CleanupPersistence(Protocol):
    def create(
        self, instance_key: str, age_days: int, identity: str
    ) -> tuple[CleanupScan, bool]: ...
    def get(self, scan_id: str) -> CleanupScan: ...
    def list(self, limit: int) -> tuple[CleanupScan, ...]: ...
    def mark_running(self, scan_id: str) -> None: ...
    def complete(
        self,
        scan_id: str,
        observed_at: datetime,
        user_count: int,
        rows: Sequence[CleanupCandidate],
        *,
        inventory_revision: int | None = None,
    ) -> None: ...
    def fail(self, scan_id: str, message: str) -> None: ...
    def interrupt_active(self) -> None: ...
    def rows(self, scan_id: str) -> tuple[CleanupCandidate, ...]: ...
    def candidate_identities(
        self, scan_id: str, targets: Collection[LibraryTarget]
    ) -> dict[LibraryTarget, str]: ...
    def page(
        self,
        scan_id: str,
        *,
        preset: str,
        status: str,
        sort: str,
        direction: str,
        offset: int,
        limit: int,
        global_override: tuple[Literal["unavailable", "stale"], str] | None = None,
        stale_targets: frozenset[LibraryTarget] = frozenset(),
        expected_revision: int | None = None,
        excluding: Collection[str] = (),
    ) -> tuple[tuple[CleanupCandidate, ...], int] | None: ...
    def excluded(self, target: LibraryTarget) -> bool: ...
    def excluded_targets(self) -> frozenset[LibraryTarget]: ...
    def set_excluded(self, target: LibraryTarget, excluded: bool) -> bool: ...


class CleanupService:
    def __init__(
        self,
        store: CleanupPersistence,
        jobs: JobService,
        writes: WriteCoordinator,
        snapshot: Callable[[str], ActivitySnapshot],
        connector_identity: Callable[[str], str],
        modules: Callable[[], tuple[CleanupModule, ...]],
        files: Callable[[], Sequence[ItemFile]],
        *,
        inventory: CleanupInventory | None = None,
        kinds_of: Callable[[str], frozenset[str]] | None = None,
        known_kinds: Callable[[], Collection[str]] = frozenset,
        hidden: Callable[[], Collection[str]] = frozenset,
        require_enabled: Callable[[str], None] = lambda _owner: None,
    ) -> None:
        self._store = store
        self._jobs = jobs
        self._writes = writes
        self._snapshot = snapshot
        self._connector_identity = connector_identity
        self._modules = modules
        #: Every managed file. Read once per scan or fallback rebuild and grouped by
        #: target, never once per row.
        self._files = files
        self._inventory = inventory
        #: What a server's manifest names, and every kind a module states, on
        #: or off: an off kind's server must not be read as one that names none.
        self._kinds_of = kinds_of
        self._known_kinds = known_kinds
        #: The owners that are off: their rows are stored and not read.
        self._hidden = hidden
        self._require_enabled = require_enabled
        self._writes.run(self._store.interrupt_active)

    def start(self, instance_key: str, age_days: int = 60) -> CleanupScan:
        if not 1 <= age_days <= 36500:
            raise ValueError("age_days must be between 1 and 36500")
        identity = self._connector_identity(instance_key)
        scan, scheduled = self._writes.run(
            lambda: self._store.create(instance_key, age_days, identity)
        )
        if scheduled:
            try:
                self._jobs.schedule_stored(scan.job_id, lambda: self._execute(scan.id))
            except Exception as error:
                self._writes.run(lambda: self._store.fail(scan.id, "cleanup scan could not start"))
                raise RuntimeError("cleanup scan could not start") from error
        return self._store.get(scan.id)

    def get(self, scan_id: str) -> CleanupScan:
        return self._store.get(scan_id)

    def list(self, limit: int = 20) -> tuple[CleanupScan, ...]:
        return self._store.list(limit)

    def candidates(
        self,
        scan_id: str,
        *,
        preset: str = "all",
        status: str = "candidate",
        sort: str = "title",
        direction: str = "asc",
        offset: int = 0,
        limit: int = 50,
    ) -> CleanupPage:
        if preset not in {"all", "movies", "series", "anime", "audiobooks"}:
            raise ValueError("unknown cleanup preset")
        if status not in {
            "all",
            "candidate",
            "excluded",
            "protected",
            "watched",
            "young",
            "unknown",
            "unmatched",
            "ambiguous",
            "stale",
            "unavailable",
        }:
            raise ValueError("unknown cleanup status")
        if sort not in {"title", "age", "size"}:
            raise ValueError("unknown cleanup sort")
        if direction not in {"asc", "desc"}:
            raise ValueError("unknown cleanup direction")
        if offset < 0 or not 1 <= limit <= MAX_CANDIDATE_PAGE:
            raise ValueError("invalid cleanup page")
        scan = self._store.get(scan_id)
        hidden = self._hidden()
        try:
            identity: str | None = self._connector_identity(scan.instance_key)
        except (LookupError, RuntimeError, ValueError):
            identity = None
        expired = scan.expires_at is None or datetime.now(UTC) >= scan.expires_at
        global_override = self._global_override(scan, identity, expired)
        if global_override is not None:
            paged = self._store.page(
                scan_id,
                preset=preset,
                status=status,
                sort=sort,
                direction=direction,
                offset=offset,
                limit=limit,
                global_override=global_override,
                excluding=hidden,
            )
            assert paged is not None
            items, total = paged
            return CleanupPage(scan, items, total, offset, limit)

        if self._inventory is not None and scan.inventory_revision is not None:
            for _ in range(2):
                stale_targets, revision = self._resolve_stale_targets(scan)
                if stale_targets is None:
                    break
                paged = self._store.page(
                    scan_id,
                    preset=preset,
                    status=status,
                    sort=sort,
                    direction=direction,
                    offset=offset,
                    limit=limit,
                    stale_targets=stale_targets,
                    expected_revision=revision,
                    excluding=hidden,
                )
                if paged is not None:
                    items, total = paged
                    return CleanupPage(scan, items, total, offset, limit)

        exclusions = self._store.excluded_targets()
        stored_rows = self._store.rows(scan_id)
        descriptors = {row.target: row for row in self._descriptors()}
        files = self._files_by_target()
        rows = tuple(
            self._current(
                scan,
                row,
                descriptors.get(row.target),
                files.get(row.target, ()),
                identity,
                row.target in exclusions,
                expired,
            )
            for row in stored_rows
            if (preset == "all" or row.preset == preset) and row.target.owner not in hidden
        )
        rows = tuple(row for row in rows if status == "all" or row.status == status)
        reverse = direction == "desc"
        if sort == "age":
            ordered = tuple(
                sorted(
                    rows,
                    key=lambda row: (
                        row.age_days is None,
                        row.age_days or 0,
                        row.title.casefold(),
                        row.target.owner,
                        row.target.key,
                    ),
                    reverse=reverse,
                )
            )
        elif sort == "size":
            ordered = tuple(
                sorted(
                    rows,
                    key=lambda row: (
                        row.size_bytes,
                        row.title.casefold(),
                        row.target.owner,
                        row.target.key,
                    ),
                    reverse=reverse,
                )
            )
        else:
            ordered = tuple(
                sorted(
                    rows,
                    key=lambda row: (row.title.casefold(), row.target.owner, row.target.key),
                    reverse=reverse,
                )
            )
        return CleanupPage(scan, ordered[offset : offset + limit], len(ordered), offset, limit)

    def set_exclusion(self, target: LibraryTarget, excluded: bool) -> bool:
        self._require_enabled(target.owner)
        if self._inventory is not None:
            if self._inventory.descriptor(target) is None:
                raise LookupError("this title is not in the library")
        elif not any(row.target == target for row in self._descriptors()):
            raise LookupError("this title is not in the library")
        return self._writes.run(lambda: self._store.set_excluded(target, excluded))

    @staticmethod
    def _global_override(
        scan: CleanupScan, current_identity: str | None, expired: bool
    ) -> tuple[Literal["unavailable", "stale"], str] | None:
        if scan.state != "completed":
            return "unavailable", f"Scan is {scan.state}"
        if current_identity is None:
            return "unavailable", UNAVAILABLE_CONNECTOR_REASON
        if expired:
            return "stale", STALE_EXPIRED_REASON
        if current_identity != scan.configuration_identity:
            return "stale", STALE_CONFIG_REASON
        return None

    def _resolve_stale_targets(
        self, scan: CleanupScan
    ) -> tuple[frozenset[LibraryTarget] | None, int | None]:
        assert self._inventory is not None and scan.inventory_revision is not None
        now, changed = self._inventory.changed_since(scan.inventory_revision)
        if changed is None:
            return None, None
        if not changed:
            return frozenset(), now
        stored_identities = self._store.candidate_identities(scan.id, changed)
        if len(stored_identities) > INCREMENTAL_TARGET_LIMIT:
            return None, None
        stale = frozenset(
            target
            for target, expected in stored_identities.items()
            if self._target_is_stale(target, expected)
        )
        return stale, now

    def _target_is_stale(self, target: LibraryTarget, expected: str) -> bool:
        assert self._inventory is not None
        descriptor = self._inventory.descriptor(target)
        if descriptor is None:
            return True
        return _inventory_identity(descriptor, self._inventory.files(target)) != expected

    def _execute(self, scan_id: str) -> Mapping[str, object]:
        try:
            self._writes.run(lambda: self._store.mark_running(scan_id))
            scan = self._store.get(scan_id)
            snapshot = self._snapshot(scan.instance_key)
            now = datetime.now(UTC)
            if snapshot.observed_at.utcoffset() != timedelta(0):
                raise ValueError("media-server snapshot observation time must be UTC")
            if snapshot.observed_at > now:
                raise ValueError("media-server snapshot observation time is in the future")
            if snapshot.observed_at <= now - timedelta(hours=24):
                raise ValueError("media-server snapshot is already stale")
            inventory_revision = self._inventory.revision() if self._inventory is not None else None
            rows = self._evaluate(snapshot, scan.age_days, self._scanned_kinds(scan.instance_key))

            def publish() -> None:
                if self._connector_identity(scan.instance_key) != scan.configuration_identity:
                    raise CleanupConflictError("media-server configuration changed during scan")
                self._store.complete(
                    scan_id,
                    snapshot.observed_at,
                    len(snapshot.user_ids),
                    rows,
                    inventory_revision=inventory_revision,
                )

            self._writes.run(publish)
            return {"scan_id": scan_id, "rows": len(rows)}
        except Exception as error:
            message = _safe_message(error)
            try:
                self._writes.run(lambda: self._store.fail(scan_id, message))
            except Exception:
                logger.exception("cleanup scan %s could not persist failure", scan_id)
            raise RuntimeError(message) from error

    def _scanned_kinds(self, instance_key: str) -> frozenset[str]:
        if self._kinds_of is None:
            return DEFAULT_SCANNED_KINDS
        named = self._kinds_of(instance_key).intersection(self._known_kinds())
        return named or DEFAULT_SCANNED_KINDS

    def _evaluate(
        self, snapshot: ActivitySnapshot, threshold: int, kinds: frozenset[str]
    ) -> tuple[CleanupCandidate, ...]:
        if not snapshot.user_ids or len(set(snapshot.user_ids)) != len(snapshot.user_ids):
            raise ValueError("media-server snapshot has invalid user scope")
        descriptors = tuple(row for row in self._descriptors() if row.external_kind in kinds)
        files = self._files_by_target()
        # A remote work can match or conflict with a title only if they share
        # a provider ID, so each title is compared with those works alone, in
        # snapshot order, not with every work the server holds.
        sharing: dict[tuple[str, str, str], list[int]] = {}
        for position, remote in enumerate(snapshot.targets):
            kind = remote.kind.casefold()
            for value in remote.identifiers:
                key = (kind, value.namespace.casefold(), value.value.casefold())
                sharing.setdefault(key, []).append(position)
        relations: dict[LibraryTarget, tuple[tuple[ActivityTarget, IdentityRelation], ...]] = {}
        for descriptor in descriptors:
            kind = descriptor.external_kind.casefold()
            positions = sorted(
                {
                    position
                    for value in descriptor.identifiers
                    for position in sharing.get(
                        (kind, value.namespace.casefold(), value.value.casefold()), ()
                    )
                }
            )
            relations[descriptor.target] = tuple(
                (
                    snapshot.targets[position],
                    _identity_relation(descriptor, snapshot.targets[position]),
                )
                for position in positions
            )
        remote_matches = {
            target: tuple(remote for remote, relation in pairs if relation == "exact")
            for target, pairs in relations.items()
        }
        remote_conflicts = {
            target: any(relation == "conflict" for _, relation in pairs)
            for target, pairs in relations.items()
        }
        remote_counts = Counter(
            remote.id for matches in remote_matches.values() for remote in matches
        )
        return tuple(
            self._evaluate_target(
                descriptor,
                files.get(descriptor.target, ()),
                remote_matches[descriptor.target],
                remote_conflicts[descriptor.target],
                remote_counts,
                snapshot.observed_at,
                threshold,
            )
            for descriptor in descriptors
        )

    def _evaluate_target(
        self,
        descriptor: CleanupDescriptor,
        files: Sequence[ItemFile],
        matches: tuple[ActivityTarget, ...],
        has_conflict: bool,
        remote_counts: Counter[str],
        observed_at: datetime,
        threshold: int,
    ) -> CleanupCandidate:
        identity = _inventory_identity(descriptor, files)
        sizes = sizes_by_path(files)
        size = sum(sizes.values())
        file_count = len(sizes)

        def result(
            status: CandidateVerdict,
            reason: str,
            *,
            match_reason: str = "No shared provider identifier",
            external_id: str | None = None,
            added_at: datetime | None = None,
            age_days: int | None = None,
        ) -> CleanupCandidate:
            return CleanupCandidate(
                descriptor.target,
                descriptor.title,
                descriptor.preset,
                status,
                reason,
                match_reason,
                external_id,
                added_at,
                age_days,
                size,
                file_count,
                inventory_identity=identity,
                verdict=status,
                verdict_reason=reason,
            )

        if has_conflict:
            return result(
                "ambiguous",
                "Shared provider identifiers disagree",
                match_reason="Conflicting provider identifiers",
            )
        if not matches:
            return result("unmatched", "No exact media-server identifier match")
        if len(matches) != 1 or any(remote_counts[row.id] != 1 for row in matches):
            return result(
                "ambiguous",
                "More than one target shares this external identity",
                match_reason="Identifier match is not unique",
            )
        remote = matches[0]
        match_reason = _match_reason(descriptor, remote)
        added_values = (remote.added, *(item.added for item in remote.items))
        missing_added = any(value is None for value in added_values)
        known_added = tuple(value for value in added_values if value is not None)
        future_added = any(value > observed_at for value in known_added)
        added = max(known_added) if known_added else None
        age = None if added is None else (observed_at - added).days

        def matched(status: CandidateVerdict, reason: str) -> CleanupCandidate:
            return result(
                status,
                reason,
                match_reason=match_reason,
                external_id=remote.id,
                added_at=added,
                age_days=age,
            )

        if not files:
            return matched("unknown", "No managed local files are recorded")
        local_by_key = {item.key: item.locator for item in descriptor.items}
        remote_locator_counts = Counter(item.locator for item in remote.items)
        managed_locators = [
            local_by_key[row.item_key] for row in files if row.item_key in local_by_key
        ]
        if any(
            key not in local_by_key or remote_locator_counts[local_by_key[key]] != 1
            for key in {row.item_key for row in files}
        ) or any(count != 1 for count in Counter(managed_locators).values()):
            return matched("unknown", "Managed item coverage is incomplete or ambiguous")
        if remote.keep or any(item.keep for item in remote.items):
            return matched("protected", "A media-server keep tag protects this title")
        noun = descriptor.history_noun
        watched_values = (remote.watched, *(item.watched for item in remote.items))
        if any(value is None for value in watched_values):
            return matched(
                "unknown", f"{noun.capitalize()} history is incomplete for one or more accounts"
            )
        if any(watched_values):
            return matched("watched", f"Recorded {noun} exists for this title")
        if missing_added or future_added or added is None or age is None or age < 0:
            return matched("unknown", "Date added is missing or in the future")
        if age < threshold:
            return matched("young", f"Added {age} days ago; threshold is {threshold} days")
        return matched("candidate", f"No recorded {noun} and added {age} days ago")

    def _current(
        self,
        scan: CleanupScan,
        row: CleanupCandidate,
        descriptor: CleanupDescriptor | None,
        files: Sequence[ItemFile],
        current_identity: str | None,
        excluded: bool,
        expired: bool,
    ) -> CleanupCandidate:
        global_override = self._global_override(scan, current_identity, expired)
        stale = global_override is None and (
            descriptor is None or _inventory_identity(descriptor, files) != row.inventory_identity
        )
        return apply_live_status(
            row, excluded=excluded, global_override=global_override, stale=stale
        )

    def _files_by_target(self) -> dict[LibraryTarget, tuple[ItemFile, ...]]:
        grouped: dict[LibraryTarget, list[ItemFile]] = {}
        for item_file in self._files():
            grouped.setdefault(item_file.target, []).append(item_file)
        return {target: tuple(files) for target, files in grouped.items()}

    def _descriptors(self) -> tuple[CleanupDescriptor, ...]:
        return tuple(row for module in self._modules() for row in module.cleanup_descriptors())


def _identity_relation(local: CleanupDescriptor, remote: ActivityTarget) -> IdentityRelation:
    if local.external_kind.casefold() != remote.kind.casefold():
        return "none"
    left = _identifier_map(local.identifiers)
    right = _identifier_map(remote.identifiers)
    if left is None or right is None:
        return "none"
    shared = left.keys() & right.keys()
    if not shared:
        return "none"
    agreeing = {key for key in shared if left[key] == right[key]}
    if not agreeing:
        return "none"
    if len(agreeing) != len(shared):
        return "conflict"
    return "exact"


def _identifier_map(identifiers: Sequence[MetadataIdentifier]) -> dict[str, str] | None:
    result: dict[str, str] = {}
    for value in identifiers:
        key = value.namespace.casefold()
        normalized = value.value.casefold()
        if key in result and result[key] != normalized:
            return None
        result[key] = normalized
    return result


def _match_reason(local: CleanupDescriptor, remote: ActivityTarget) -> str:
    left = {(item.namespace.casefold(), item.value.casefold()) for item in local.identifiers}
    right = {(item.namespace.casefold(), item.value.casefold()) for item in remote.identifiers}
    return "Exact provider ID: " + ", ".join(sorted(namespace for namespace, _ in left & right))


def _inventory_identity(descriptor: CleanupDescriptor, files: Sequence[ItemFile]) -> str:
    document = {
        "target": [descriptor.target.owner, descriptor.target.key],
        "title": descriptor.title,
        "preset": descriptor.preset,
        "kind": descriptor.external_kind,
        "identifiers": sorted(
            (row.namespace.casefold(), row.value.casefold()) for row in descriptor.identifiers
        ),
        "items": sorted((row.key, row.locator) for row in descriptor.items),
        "files": sorted((row.id, row.item_key, row.path, row.size) for row in files),
    }
    # Only where an item has several parts: a one-part item hashes as it did
    # before there were parts, so existing review state stays current (ADR-0091).
    parts = sorted(
        (row.id, part.path, part.size, part.missing)
        for row in files
        if len(row.parts) > 1
        for part in row.parts
    )
    if parts:
        document["parts"] = parts
    raw = json.dumps(document, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(raw).hexdigest()


def _safe_message(error: Exception) -> str:
    if isinstance(error, RuntimeError) and str(error) == "media server snapshot failed":
        return str(error)
    return "cleanup scan failed"
