"""Native JSON payload projections for acquisitions."""

from __future__ import annotations

from collections.abc import Callable

from solarr.acquisition.search_operations import SearchOperation
from solarr.acquisition.service import ReleaseCandidate
from solarr.acquisition.upgrades import UpgradeCandidate
from solarr.api.item_files.payloads import item_file_payload
from solarr.api.shared import _labels
from solarr.imports.removal import RemovedAcquisition
from solarr.media import TargetPresentation, item_summary
from solarr.queue import AcquisitionRecord, AcquisitionTransition
from solarr.timestamps import format_instant


def upgrade_candidate_payload(candidate: UpgradeCandidate) -> dict[str, object]:
    return {
        "target": f"{candidate.target.owner}/{candidate.target.key}",
        "item": candidate.item_key,
        "profile": candidate.profile,
        "reason": candidate.reason,
        "present": item_file_payload(candidate.present) if candidate.present is not None else None,
    }


def acquisition_payload(record: AcquisitionRecord, *, rejections: bool = True) -> dict[str, object]:
    release: dict[str, object] | None = None
    if record.release is not None:
        release = {
            "title": record.release.title,
            "size": record.release.size,
            "seeders": record.release.seeders,
            "protocol": record.release.protocol,
        }
    payload: dict[str, object] = {
        "id": record.id,
        "target": f"{record.target.owner}/{record.target.key}",
        # The two halves stated as well as joined: a client that links to the
        # target must not have to recover them by splitting on a separator that
        # an owner or a key could itself contain.
        "owner": record.target.owner,
        "key": record.target.key,
        "items": list(record.item_keys),
        "state": record.state.value,
        "profile": record.profile,
        "quality": record.quality,
        "format_score": record.format_score,
        "matched_formats": list(record.matched_formats),
        "query": record.query,
        "message": record.message,
        "release": release,
        "indexer": record.indexer,
        "download_client": record.download_client,
        "files": list(record.files),
        "import_failures": [
            {"file": failure.file, "reason": failure.reason, "unseen": failure.unseen}
            for failure in record.import_failures
        ],
        "superseded_by": record.superseded_by,
        "superseded_at": (
            None if record.superseded_at is None else format_instant(record.superseded_at)
        ),
        "superseded_reason": record.superseded_reason,
    }
    if rejections:
        payload["rejections"] = [
            {
                "title": item.title,
                "indexer": item.indexer,
                "reason": item.reason,
                "category": item.category.value,
            }
            for item in record.rejections
        ]
    return payload


def search_operation_payload(
    operation: SearchOperation, named: TargetPresentation | None
) -> dict[str, object]:
    """One search, named by its module while the target exists."""

    return {
        "id": operation.id,
        "target": f"{operation.target.owner}/{operation.target.key}",
        "owner": operation.target.owner,
        "key": operation.target.key,
        "title": None if named is None else named.title,
        "items": list(operation.item_keys),
        "item_labels": _labels(named, operation.item_keys),
        "item_summary": "" if named is None else item_summary(named, operation.item_keys),
        "category": operation.category,
        "state": operation.state.value,
        "phase": operation.phase.value,
        "created": format_instant(operation.created),
        "started": None if operation.started is None else format_instant(operation.started),
        "ended": None if operation.ended is None else format_instant(operation.ended),
        "deadline": format_instant(operation.deadline),
        "cancel_requested": operation.cancel_requested,
        "message": operation.message,
        "outcome": operation.outcome.value,
        "acquisition": operation.acquisition_id,
        "reused": operation.reused,
        "late_acquisition": operation.late_acquisition_id,
    }


def release_candidate_payload(
    candidate: ReleaseCandidate, indexer_name: Callable[[str], str]
) -> dict[str, object]:
    """One judged release, as a manual search lists it.

    Carries an opaque server-held ``id`` instead of ``download_url`` so a manual
    grab never passes a client-supplied URL or leaks indexer credentials.
    """

    release = candidate.release
    return {
        "id": candidate.id,
        "title": release.title,
        "info_url": release.info_url,
        "size": release.size,
        "seeders": release.seeders,
        "protocol": release.protocol,
        "indexer": candidate.indexer,
        "indexer_name": indexer_name(candidate.indexer),
        "accepted": candidate.accepted,
        "grabbable": candidate.grabbable,
        "reason": candidate.reason,
        "quality": candidate.quality,
        "format_score": candidate.format_score,
        "matched_formats": list(candidate.matched_formats),
        "languages": list(candidate.languages),
        "published": None if release.published is None else release.published.isoformat(),
        "category": None if candidate.category is None else candidate.category.value,
        "blocklist_id": candidate.blocklist_id,
        "acquisition": candidate.acquisition_id,
    }


def removed_acquisition_payload(removed: RemovedAcquisition) -> dict[str, object]:
    """What clearing a queue entry did, including what it could not do."""

    return {
        "acquisition": acquisition_payload(removed.record),
        "removed": True,
        "deleted_data": removed.deleted_data,
        "detached": removed.detached,
        "left_behind": removed.left_behind,
    }


def transition_payload(transition: AcquisitionTransition) -> dict[str, object]:
    """One recorded step, and when the host wrote it down.

    ``recorded`` is null for a step written before this host recorded a time at
    all. Null rather than a stand-in: "we never wrote the time down" is what a
    reader needs to be told, and any substitute would read as a measurement.
    """

    return {
        "position": transition.position,
        "acquisition": transition.acquisition_id,
        "state": transition.state.value,
        "message": transition.message,
        "recorded": (
            format_instant(transition.recorded) if transition.recorded is not None else None
        ),
    }
