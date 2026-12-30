"""Native JSON payload projections for views."""

from __future__ import annotations

from solarr.api.acquisitions.payloads import acquisition_payload, transition_payload
from solarr.api.item_files.payloads import item_file_payload
from solarr.api.manual_import.payloads import item_group_payload
from solarr.library.readmodel import (
    CalendarEntry,
    HistoryEntry,
    Overview,
    QueueEntry,
    WantedEntry,
    WantedTitle,
)
from solarr.queue import AcquisitionRecord


def queue_entry_payload(entry: QueueEntry) -> dict[str, object]:
    """One queue record with module-owned names added for presentation."""

    return {
        **acquisition_payload(entry.acquisition),
        "title": entry.title,
        "item_labels": list(entry.item_labels),
        "item_summary": entry.item_summary,
    }


def calendar_entry_payload(entry: CalendarEntry) -> dict[str, object]:
    return {
        "date": entry.on.isoformat(),
        "target": f"{entry.target.owner}/{entry.target.key}",
        "owner": entry.target.owner,
        "key": entry.target.key,
        "kind": entry.kind,
        "title": entry.title,
        "label": entry.label,
        "name": entry.name,
        "item": entry.item_key,
        "monitored": entry.monitored,
        "has_file": entry.has_file,
        "state": entry.state,
    }


def history_entry_payload(entry: HistoryEntry) -> dict[str, object]:
    """One history row with the target it happened to already resolved."""

    record = entry.acquisition
    if record is not None:
        release_title = None if record.release is None else record.release.title
    else:
        release_title = None if entry.removed is None else entry.removed.release_title
    subject = record or entry.removed
    target = None if subject is None else subject.target
    return {
        **transition_payload(entry.transition),
        # Null together for an entry removed before the host kept what it was
        # about: history outlives the queue, so a row with no target is a fact.
        "target": None if target is None else f"{target.owner}/{target.key}",
        "owner": None if target is None else target.owner,
        "key": None if target is None else target.key,
        "title": entry.title,
        "items": [] if subject is None else list(subject.item_keys),
        "item_summary": entry.item_summary,
        "quality": None if subject is None else subject.quality,
        "release_title": release_title,
        "removed": record is None,
    }


def wanted_entry_payload(entry: WantedEntry) -> dict[str, object]:
    """One wanted item: what it is, and the host's own reason for wanting it."""

    return {
        "target": f"{entry.target.owner}/{entry.target.key}",
        "owner": entry.target.owner,
        "key": entry.target.key,
        "kind": entry.kind,
        "title": entry.title,
        "item": entry.item_key,
        "label": entry.label,
        "name": entry.name,
        "profile": entry.profile,
        "reason": entry.reason,
        "present": item_file_payload(entry.present) if entry.present is not None else None,
        "dated": entry.dated.isoformat() if entry.dated is not None else None,
        "group": item_group_payload(entry.group) if entry.group is not None else None,
    }


def wanted_title_payload(entry: WantedTitle) -> dict[str, object]:
    """One title and how much it still wants."""

    return {
        "target": f"{entry.target.owner}/{entry.target.key}",
        "owner": entry.target.owner,
        "key": entry.target.key,
        "kind": entry.kind,
        "title": entry.title,
        "profile": entry.profile,
        "profile_name": entry.profile_name,
        "missing": entry.missing,
        "cutoff_unmet": entry.cutoff_unmet,
        "only": wanted_entry_payload(entry.only) if entry.only is not None else None,
    }


def overview_payload(overview: Overview) -> dict[str, object]:
    """The operational home: what is true, and a sample of what needs a person."""

    def titled(record: AcquisitionRecord) -> dict[str, object]:
        return {
            **acquisition_payload(record),
            "title": overview.titles.get(record.target, ""),
        }

    return {
        "targets": overview.targets,
        "monitored_targets": overview.monitored_targets,
        "items": overview.items,
        "items_with_files": overview.items_with_files,
        "missing": overview.missing,
        "upgradeable": overview.upgradeable,
        "downloading": overview.downloading,
        "failed": overview.failed,
        "active": [titled(record) for record in overview.active],
        "failures": [titled(record) for record in overview.failures],
        "upcoming": [calendar_entry_payload(entry) for entry in overview.upcoming],
    }
