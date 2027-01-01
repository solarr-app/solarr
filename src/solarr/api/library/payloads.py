"""Native JSON payload projections for library."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import asdict

from solarr.api.acquisitions.payloads import acquisition_payload
from solarr.api.item_files.payloads import item_file_payload
from solarr.api.manual_import.payloads import item_group_payload
from solarr.api.shared import _date_text
from solarr.files.records import ItemFile
from solarr.library.discovery import AddedTarget
from solarr.library.readmodel import ItemPresence, LibraryEntry, LibraryField, TargetPresence
from solarr.media import ItemPresentation
from solarr.media.info import MediaFacts
from solarr.storage.details import TargetDetails
from solarr.storage.media_info import MediaInfoReading
from solarr.storage.metadata import StoredTargetMetadata
from solarr.timestamps import format_instant


def target_details_payload(details: TargetDetails | None) -> dict[str, object] | None:
    """Where a target lives, or null when the host was never told.

    Null rather than a filled-in blank: an empty path and an unknown path are
    different facts, and flattening them here would make the difference
    unrecoverable for every reader downstream.
    """

    if details is None:
        return None
    return {
        "path": details.path,
        "monitored": details.monitored,
        "added": format_instant(details.added) if details.added is not None else None,
        "root_folder": details.root_folder,
    }


def item_media_payload(
    item_file: ItemFile, states: Mapping[str, tuple[str, MediaInfoReading | None]]
) -> dict[str, object]:
    """One item's files, where their analysis stands and their readings (ADR-0070).

    The header's file stands for the item, for a client that shows one.
    """

    return {
        "item": item_file.item_key,
        **_media_reading_payload(item_file.path, *states[item_file.path]),
        "parts": [_media_reading_payload(path, *states[path]) for path in item_file.all_paths],
    }


def _media_reading_payload(
    path: str, state: str, reading: MediaInfoReading | None
) -> dict[str, object]:
    facts = None if reading is None else MediaFacts.from_stored(reading.facts_json)
    media = None if facts is None else asdict(facts)
    if media is not None:
        del media["tags"]  # not part of the native document
    return {
        "path": path,
        "state": state,
        "analysed": format_instant(reading.analysed_at) if reading is not None else None,
        "media": media,
        "error": reading.error if reading is not None else None,
    }


def item_presentation_payload(item: ItemPresentation) -> dict[str, object]:
    return {
        "key": item.item.key,
        "label": item.label,
        "name": item.name,
        "ordering": list(item.ordering),
        "dated": _date_text(item.dated),
        # Null where the media type divides its targets into nothing: a movie's
        # editions are alternative cuts of one work, not a run split into parts.
        "group": item_group_payload(item.group) if item.group is not None else None,
    }


def library_entry_payload(entry: LibraryEntry) -> dict[str, object]:
    """One combined-library row: identity, kind, monitoring and its counts.

    ``kind`` is the media type's own presentation word, so a client facets on
    what the host said rather than on a list it hard-codes.
    """

    presentation = entry.presentation
    return {
        "target": f"{presentation.target.owner}/{presentation.target.key}",
        "owner": presentation.target.owner,
        "key": presentation.target.key,
        "kind": presentation.kind,
        "title": presentation.title,
        "sort_title": presentation.sort_title,
        "year": presentation.year,
        "monitored": entry.monitored,
        "item_count": entry.item_count,
        "file_count": entry.file_count,
        "missing_count": entry.missing_count,
        "tag_ids": list(entry.tag_ids),
        "poster": entry.poster,
        "details": target_details_payload(entry.details),
        "size_on_disk": entry.size,
        "quality_profile": entry.profile,
        "status": entry.status or None,
        "network": entry.origin or None,
        "release": _date_text(entry.release),
        "last_aired": _date_text(entry.aired),
        "rating": entry.rating,
        "author": entry.author or None,
        "narrator": entry.narrator or None,
        "runtime_minutes": entry.runtime_minutes,
    }


def library_field_payload(field: LibraryField) -> dict[str, object]:
    """One Library field's id and what the host can do with it."""

    return {
        "id": field.id,
        "format": field.format,
        "sortable": field.sortable,
        "filterable": field.filterable,
        "descending_first": field.descending_first,
        "media_kinds": None if field.media_kinds is None else list(field.media_kinds),
    }


def item_presence_payload(presence: ItemPresence) -> dict[str, object]:
    return {
        **item_presentation_payload(presence.presentation),
        "monitored": presence.monitored,
        "file": item_file_payload(presence.file) if presence.file is not None else None,
        "unreleased": presence.unreleased,
        "wanted_reason": presence.wanted_reason,
        "acquisition": (
            acquisition_payload(presence.acquisition) if presence.acquisition is not None else None
        ),
    }


def target_metadata_payload(stored: StoredTargetMetadata | None) -> dict[str, object] | None:
    """What a provider said about a target, or null where none was ever asked.

    Null rather than a document of blanks, exactly as
    :func:`target_details_payload` is null: a target nothing has fetched
    metadata for has no overview and no genres in the sense of "unknown", and
    emitting empty ones would state that a provider answered and had nothing to
    say (ADR-0026).

    Inside a document that does exist the blanks are kept, because there they
    are the provider's own. ``provider`` and ``refreshed`` travel with the
    values so a reader can see whose snapshot this is and how old.
    """

    if stored is None:
        return None
    result = stored.result
    return {
        "overview": result.overview,
        "genres": list(result.genres),
        "status": result.status,
        "network": result.network,
        "studio": result.studio,
        "certification": result.certification,
        "runtime_minutes": result.runtime_minutes,
        "ratings": [
            {"source": rating.source, "value": rating.value, "votes": rating.votes}
            for rating in result.ratings
        ],
        "original_title": result.original_title,
        "original_language": result.original_language,
        "alternate_titles": [
            {"title": title.title, "source": title.source} for title in result.alternate_titles
        ],
        "identifiers": [
            {"namespace": identifier.namespace, "value": identifier.value}
            for identifier in result.identifiers
        ],
        "provider": stored.provider_instance_key,
        "refreshed": format_instant(stored.refreshed),
    }


def target_presence_payload(presence: TargetPresence) -> dict[str, object]:
    """One target's detail page, joined: no second read to fill it in."""

    presentation = presence.presentation
    return {
        "target": f"{presentation.target.owner}/{presentation.target.key}",
        "owner": presentation.target.owner,
        "key": presentation.target.key,
        "kind": presentation.kind,
        "title": presentation.title,
        "sort_title": presentation.sort_title,
        "year": presentation.year,
        "monitored": presence.monitored,
        "details": target_details_payload(presence.details),
        "assigned_profile": presence.assigned_profile,
        "effective_profile": presence.effective_profile,
        "item_count": len(presence.items),
        "file_count": presence.file_count,
        "missing_count": presence.missing_count,
        "tag_ids": list(presence.tag_ids),
        "poster": presence.poster,
        "metadata": target_metadata_payload(presence.metadata),
        "release": None if presence.facts is None else _date_text(presence.facts.upcoming),
        "aired": None if presence.facts is None else _date_text(presence.facts.latest),
        "availability": (
            None
            if presence.availability is None
            else {
                "minimum": presence.availability.minimum,
                "available": presence.availability.available,
                "stages": list(presence.availability.stages),
                "dated": presence.availability.dated,
            }
        ),
        "numbering": (
            None
            if presence.numbering is None
            else {
                "current": presence.numbering.current,
                "choices": list(presence.numbering.choices),
                "suggested": presence.numbering.suggested,
            }
        ),
        "future_items": (None if presence.future_items is None else sorted(presence.future_items)),
        "items": [item_presence_payload(item) for item in presence.items],
    }


def added_target_payload(added: AddedTarget) -> dict[str, object]:
    """What an add addressed, and whether this request is what created it.

    ``created`` is the whole idempotency contract: a retried add of the same
    identifier answers with the same target and ``false``, so a client that
    never saw the first response can repeat the request safely.
    """

    return {
        "target": f"{added.target.owner}/{added.target.key}",
        "owner": added.target.owner,
        "key": added.target.key,
        "kind": added.kind,
        "created": added.created,
    }
