"""Stable native JSON projections shared by CLI and HTTP transport adapters."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict
from datetime import UTC, date, datetime

from solarr.acquisition import ReleaseCandidate
from solarr.acquisition_removal import RemovedAcquisition
from solarr.blocklist import BlocklistEntry, BlockOutcome
from solarr.changefeed import ChangeEvent
from solarr.discovery import AddedTarget, SearchAnswer
from solarr.files import ItemFile
from solarr.formats import CustomFormat, FormatVerdict, ReleaseContext, Specification
from solarr.media import (
    ItemGroup,
    ItemPresentation,
    LibraryTarget,
    MediaClaim,
    MovieRecord,
    ReleaseReading,
    TargetPresentation,
    TvRecord,
    item_summary,
)
from solarr.media.movie import DEFAULT_MINIMUM_AVAILABILITY
from solarr.media_info import MediaFacts
from solarr.quality import QualityDefinition, QualityProfile
from solarr.queue import AcquisitionRecord, AcquisitionTransition
from solarr.readmodel import (
    CalendarEntry,
    HistoryEntry,
    ItemPresence,
    LibraryEntry,
    LibraryField,
    Overview,
    Page,
    QueueEntry,
    TargetPresence,
    WantedEntry,
    WantedTitle,
)
from solarr.search_operations import SearchOperation
from solarr.storage import MediaInfoReading, RootFolder, StoredTargetMetadata, TargetDetails
from solarr.upgrades import UpgradeCandidate
from solarr_parser import Detection, Modifier, ParsedRelease, Resolution, Source, normalize_title
from solarr_plugin_api import MetadataCandidate, PluginManifest


def format_instant(value: datetime) -> str:
    """One UTC instant as ``2026-08-22T13:13:10Z``.

    The trailing ``Z`` rather than ``+00:00``: it is what every consumer of
    these timestamps writes, and the two spellings of one instant would
    otherwise depend on which transport produced it. Second resolution, which
    is the resolution the ecosystem renders these at.
    """

    return value.astimezone(UTC).replace(microsecond=0, tzinfo=None).isoformat() + "Z"


def root_folder_payload(folder: RootFolder) -> dict[str, object]:
    return {"id": folder.id, "path": folder.path, "name": folder.name}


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


def movie_payload(record: MovieRecord, details: TargetDetails | None = None) -> dict[str, object]:
    return {
        "kind": "movie",
        "key": record.target.key,
        "title": record.title,
        "aliases": list(record.aliases),
        "year": record.year,
        "tmdb_id": record.tmdb_id,
        "imdb_id": record.imdb_id,
        "minimum_availability": (record.minimum_availability or DEFAULT_MINIMUM_AVAILABILITY).value,
        "details": target_details_payload(details),
        "editions": [
            {
                "key": edition.item.key,
                "aliases": list(edition.aliases),
                "is_default": edition.is_default,
            }
            for edition in record.editions
        ],
    }


def series_payload(
    record: TvRecord,
    details: TargetDetails | None = None,
    monitored: Mapping[str, bool] | None = None,
) -> dict[str, object]:
    """One series, with the host-owned facts that are not the module's to hold.

    Item monitoring arrives as a mapping rather than on the record because it
    is keyed on the opaque item key: the media-type module owns the episode,
    the host owns whether it wants a better file for it.
    """

    states = monitored or {}
    return {
        "kind": "series",
        "key": record.target.key,
        "title": record.title,
        "aliases": [
            {"title": alias.title, "season": alias.season, "scene_season": alias.scene_season}
            for alias in record.aliases
        ],
        "preferred_shape": (
            record.preferred_shape.value if record.preferred_shape is not None else None
        ),
        "tvdb_id": record.tvdb_id,
        "tmdb_id": record.tmdb_id,
        "imdb_id": record.imdb_id,
        "details": target_details_payload(details),
        "episodes": [
            {
                "key": episode.item.key,
                "season": episode.season,
                "number": episode.number,
                "air_date": episode.air_date.isoformat() if episode.air_date is not None else None,
                "absolute_numbers": list(episode.absolute_numbers),
                "special_absolute_numbers": list(episode.special_absolute_numbers),
                "daily_part": episode.daily_part,
                "monitored": states.get(episode.item.key),
            }
            for episode in record.episodes
        ],
    }


def interpretation_payload(release: ParsedRelease) -> dict[str, object]:
    episodes: dict[str, object] | None = None
    if release.episodes is not None:
        episodes = {
            "seasons": list(release.episodes.seasons),
            "numbers": list(release.episodes.numbers),
            "absolute_numbers": list(release.episodes.absolute_numbers),
            "special_absolute_numbers": list(release.episodes.special_absolute_numbers),
            "air_date": (
                release.episodes.air_date.isoformat()
                if release.episodes.air_date is not None
                else None
            ),
            "is_full_season": release.episodes.is_full_season,
            "season_part": release.episodes.season_part,
            "daily_part": release.episodes.daily_part,
            "is_special": release.episodes.is_special,
            "is_season_extra": release.episodes.is_season_extra,
            "is_split_episode": release.episodes.is_split_episode,
            "is_mini_series": release.episodes.is_mini_series,
            "is_season_title": release.episodes.is_season_title,
        }
    return {
        "release_title": release.release_title,
        "title": release.title,
        "title_without_year": release.title_without_year,
        "normalized_title": release.normalized_title,
        "all_titles": list(release.all_titles),
        "year": release.year,
        "quality": {
            "source": release.quality.source.value,
            "resolution": int(release.quality.resolution),
            "modifier": release.quality.modifier.value,
            "revision": {
                "version": release.quality.revision.version,
                "real": release.quality.revision.real,
                "is_repack": release.quality.revision.is_repack,
            },
            "source_detection": release.quality.source_detection.value,
            "resolution_detection": release.quality.resolution_detection.value,
        },
        "languages": [language.value for language in release.languages],
        "release_group": release.release_group,
        "release_hash": release.release_hash,
        "edition": release.edition,
        "episodes": episodes,
        "tmdb_id": release.tmdb_id,
        "imdb_id": release.imdb_id,
        "hardcoded_subs": release.hardcoded_subs,
        "subtitle_languages": [language.value for language in release.subtitle_languages],
    }


def _reading_interpretation_payload(
    reading: ReleaseReading, shown: TargetPresentation
) -> dict[str, object]:
    """Project a non-video ``ReleaseReading`` into the wire interpretation shape."""

    if isinstance(reading.detail, ParsedRelease):
        return interpretation_payload(reading.detail)
    return {
        "release_title": reading.release_title,
        "title": shown.title,
        "title_without_year": shown.title,
        "normalized_title": normalize_title(shown.title),
        "all_titles": [shown.title],
        "year": shown.year,
        "quality": {
            "source": Source.UNKNOWN.value,
            "resolution": int(Resolution.UNKNOWN),
            "modifier": Modifier.NONE.value,
            "revision": {
                "version": reading.revision.version,
                "real": reading.revision.real,
                "is_repack": reading.revision.is_repack,
            },
            "source_detection": Detection.UNKNOWN.value,
            "resolution_detection": Detection.UNKNOWN.value,
        },
        "languages": [language.value for language in reading.languages],
        "release_group": reading.release_group,
        "release_hash": None,
        "edition": reading.edition,
        "episodes": None,
        "tmdb_id": None,
        "imdb_id": None,
        "hardcoded_subs": None,
        "subtitle_languages": [],
    }


def resolution_payload(
    release_value: str,
    neutral: tuple[ParsedRelease, ...],
    claims: frozenset[MediaClaim],
    *,
    mode: str,
    presentation: Callable[[LibraryTarget], TargetPresentation],
) -> dict[str, object]:
    """The resolution, each claim named by its module's title and item labels.

    Keys stay beside the names: this answers which stored target a download
    matched, and the key is what the rest of the host records. The names are
    what a person reads first.
    """

    def named(claim: MediaClaim) -> dict[str, object]:
        shown = presentation(claim.target)
        labels = {item.item.key: item.label for item in shown.items}
        return {
            "target": f"{claim.target.owner}/{claim.target.key}",
            "title": shown.title,
            "items": [item.key for item in claim.items],
            "item_labels": [labels.get(item.key, item.key) for item in claim.items],
            "interpretation": _reading_interpretation_payload(claim.reading, shown),
        }

    def claim_order(claim: MediaClaim) -> tuple[str, str, tuple[str, ...], str]:
        return (
            claim.target.owner,
            claim.target.key,
            tuple(item.key for item in claim.items),
            claim.reading.release_title,
        )

    return {
        "input": release_value,
        "mode": mode,
        "neutral_interpretations": [interpretation_payload(item) for item in neutral],
        "claims": [named(claim) for claim in sorted(claims, key=claim_order)],
    }


def plugin_manifest_payload(manifest: PluginManifest) -> dict[str, object]:
    return {
        "plugin_id": manifest.plugin_id,
        "kind": manifest.kind,
        "contract_version": manifest.contract_version,
        "implementation_version": manifest.implementation_version,
        "config_schema_version": manifest.config_schema_version,
        "capabilities": sorted(manifest.capabilities),
        "display_name": manifest.display_name,
        "configuration_schema": plugin_configuration_schema(manifest),
    }


def plugin_configuration_schema(manifest: PluginManifest) -> dict[str, object]:
    """A plugin's configuration as a JSON Schema (2020-12) object (ADR-0065).

    The plugin declares typed ``ConfigField`` values; this is the one place
    they become the standard shape any client can render a form from. Every
    value is non-blank text, unknown fields are refused, and a secret is
    ``writeOnly`` because the host never sends it back. ``properties`` lists
    fields in manifest order, which is the order a form asks for them. The
    schema describes a complete configuration; an edit that keeps a stored
    secret omits it, and rules between fields stay the plugin factory's.
    """

    properties: dict[str, object] = {}
    for config_field in manifest.configuration:
        # Non-blank, as ``normalize_configuration`` requires: some character
        # that is not whitespace.
        prop: dict[str, object] = {"type": "string", "minLength": 1, "pattern": r"\S"}
        if config_field.label is not None:
            prop["title"] = config_field.label
        if config_field.help is not None:
            prop["description"] = config_field.help
        if config_field.example is not None:
            prop["examples"] = [config_field.example]
        if config_field.default is not None:
            prop["default"] = config_field.default
        if config_field.suggested is not None:
            # An annotation of our own: JSON Schema's ``default`` is what a
            # blank field means, and this is not.
            prop["suggested"] = config_field.suggested
        if config_field.media_kind:
            # An annotation of our own, as ``suggested`` is.
            prop["media_kind"] = config_field.media_kind
        if config_field.secret:
            prop["writeOnly"] = True
        if config_field.choices:
            prop["oneOf"] = [
                {"const": choice.value, "title": choice.label} for choice in config_field.choices
            ]
        properties[config_field.name] = prop
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "type": "object",
        "properties": properties,
        "required": [field.name for field in manifest.configuration if field.required],
        "additionalProperties": False,
    }


def quality_definition_payload(definition: QualityDefinition) -> dict[str, object]:
    return {
        "id": definition.id,
        "name": definition.name,
        "domain": definition.domain,
        "source": definition.source.value
        if definition.source is not None
        else Source.UNKNOWN.value,
        "resolutions": [int(resolution) for resolution in definition.resolutions],
        "modifier": definition.modifier.value,
    }


def quality_profile_payload(profile: QualityProfile) -> dict[str, object]:
    return {
        "id": profile.id,
        "key": profile.key,
        "name": profile.name,
        "domain": profile.domain,
        "groups": [list(group.definition_ids) for group in profile.groups],
        "language": profile.language.value if profile.language is not None else None,
        "format_scores": dict(sorted(profile.format_scores.items())),
        "min_format_score": profile.min_format_score,
        "cutoff": profile.cutoff,
        "cutoff_format_score": profile.cutoff_format_score,
        "upgrade_allowed": profile.upgrade_allowed,
        "min_upgrade_format_score": profile.min_upgrade_format_score,
    }


def item_file_payload(item_file: ItemFile) -> dict[str, object]:
    return {
        "target": f"{item_file.target.owner}/{item_file.target.key}",
        "item": item_file.item_key,
        "path": item_file.path,
        "quality": item_file.quality,
        "revision": {
            "version": item_file.revision.version,
            "real": item_file.revision.real,
            "is_repack": item_file.revision.is_repack,
        },
        "size": item_file.size,
        # The score this file was imported under, not a live measurement.
        "format_score": item_file.format_score,
        "release_title": item_file.release_title,
        "acquisition": item_file.acquisition_id,
        "parts": [asdict(part) for part in item_file.all_parts],
        "incomplete": item_file.incomplete,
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


def upgrade_candidate_payload(candidate: UpgradeCandidate) -> dict[str, object]:
    return {
        "target": f"{candidate.target.owner}/{candidate.target.key}",
        "item": candidate.item_key,
        "profile": candidate.profile,
        "reason": candidate.reason,
        "present": item_file_payload(candidate.present) if candidate.present is not None else None,
    }


def specification_payload(entry: Specification) -> dict[str, object]:
    return {
        "kind": entry.kind.value,
        "parameters": dict(entry.parameters()),
        "negate": entry.negate,
        "required": entry.required,
        # Carried, not interpreted: upstream names each specification and a
        # client's round trip has to get its own name back (ADR-0028 Decision 12).
        "label": entry.label,
    }


def custom_format_payload(item: CustomFormat) -> dict[str, object]:
    return {
        "id": item.id,
        "key": item.key,
        "name": item.name,
        "enabled": item.enabled,
        "include_when_renaming": item.include_when_renaming,
        "media_kinds": sorted(item.media_kinds),
        "specifications": [specification_payload(entry) for entry in item.specifications],
    }


def format_test_payload(
    context: ReleaseContext,
    verdicts: tuple[FormatVerdict, ...],
    scores: Mapping[str, int] | None,
    profile_key: str | None,
    assumed_for: TargetPresentation | None = None,
) -> dict[str, object]:
    """What every stored format said about one release, and what it scored.

    ``assumed_for`` is the title whose original language the context carries.

    A test is an explanation, not a decision: nothing here is stored, and the
    release is described by exactly the attributes a specification is allowed
    to test, so a reader can see whether a surprising verdict came from the
    format or from how the title parsed.

    ``score`` is the profile's arithmetic when a profile was named and ``None``
    when none was — a total of zero and "no profile scores these" are different
    answers, and a tester that printed ``0`` for both would be lying about one.
    """

    release = context.interpretation
    return {
        "title": release.release_title,
        "profile": profile_key,
        "size": context.size,
        "release": {
            "title": release.title,
            "year": release.year,
            "source": release.quality.source.value,
            "resolution": int(release.quality.resolution),
            "modifier": release.quality.modifier.value,
            "languages": [language.value for language in release.languages],
            "subtitle_languages": [language.value for language in release.subtitle_languages],
            "release_group": release.release_group,
            "edition": release.edition,
        },
        "assumed_language": (
            None
            if assumed_for is None or context.languages == release.languages
            else {
                "language": context.languages[0].value,
                "target": f"{assumed_for.target.owner}/{assumed_for.target.key}",
                "title": assumed_for.title,
            }
        ),
        "score": (
            None
            if scores is None
            else sum(
                scores.get(verdict.format.key, 0)
                for verdict in verdicts
                if verdict.format.enabled and verdict.matched
            )
        ),
        "formats": [format_verdict_payload(verdict, scores) for verdict in verdicts],
    }


def format_verdict_payload(
    verdict: FormatVerdict, scores: Mapping[str, int] | None
) -> dict[str, object]:
    """One format's outcome, with each of its own tests answered."""

    item = verdict.format
    return {
        "key": item.key,
        "name": item.name,
        "enabled": item.enabled,
        "matched": verdict.matched,
        # What this format contributes under the named profile. A matched
        # format the profile does not score reads 0; every format reads None
        # when no profile was named, because nothing scored it at all.
        "score": None if scores is None else scores.get(item.key, 0),
        "specifications": [
            {**specification_payload(outcome.specification), "matched": outcome.matched}
            for outcome in verdict.specifications
        ],
    }


def quality_assignment_payload(
    target: LibraryTarget, assigned: str | None, effective: QualityProfile
) -> dict[str, object]:
    """What profile a target uses, and whether that was chosen or inherited."""

    return {
        "target": f"{target.owner}/{target.key}",
        "assigned": assigned,
        "effective": quality_profile_payload(effective),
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


def _labels(named: TargetPresentation | None, keys: Sequence[str]) -> list[str]:
    labels = {} if named is None else {item.item.key: item.label for item in named.items}
    return [labels[key] for key in keys if key in labels]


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


def queue_entry_payload(entry: QueueEntry) -> dict[str, object]:
    """One queue record with module-owned names added for presentation."""

    return {
        **acquisition_payload(entry.acquisition),
        "title": entry.title,
        "item_labels": list(entry.item_labels),
        "item_summary": entry.item_summary,
    }


def change_event_payload(event: ChangeEvent) -> dict[str, object]:
    """One change-feed notice, as the stream writes it.

    The projection carries no row: see :class:`solarr.api_models.ChangeEventResponse`.
    """

    return {
        "seq": event.seq,
        "scope": event.scope.value,
        "owner": event.owner,
        "key": event.key,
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


def blocklist_entry_payload(
    entry: BlocklistEntry,
    named: TargetPresentation | None,
    indexer_name: Callable[[str], str],
) -> dict[str, object]:
    """One refused release, named by its module while the target exists."""

    release = entry.release
    return {
        "id": entry.id,
        "target": f"{entry.target.owner}/{entry.target.key}",
        "owner": entry.target.owner,
        "key": entry.target.key,
        "title": None if named is None else named.title,
        "items": list(entry.item_keys),
        "item_labels": _labels(named, entry.item_keys),
        "item_summary": "" if named is None else item_summary(named, entry.item_keys),
        "release_title": release.title,
        "protocol": release.protocol,
        "indexer": release.indexer,
        "indexer_name": None if release.indexer is None else indexer_name(release.indexer),
        "size": release.size,
        "info_hash": release.info_hash,
        "quality": entry.quality,
        "reason": entry.reason,
        "created": format_instant(entry.created),
        "acquisition": entry.acquisition_id,
    }


def block_outcome_payload(
    outcome: BlockOutcome,
    named: TargetPresentation | None,
    indexer_name: Callable[[str], str],
) -> dict[str, object]:
    """What blocking one acquisition did, including what it could not do."""

    removal = outcome.removal
    return {
        "acquisition": outcome.acquisition_id,
        "blocked": outcome.entry is not None,
        "created": outcome.created,
        "entry": (
            None
            if outcome.entry is None
            else blocklist_entry_payload(outcome.entry, named, indexer_name)
        ),
        "error": outcome.error or None,
        "removed": removal is not None,
        "deleted_data": removal is not None and removal.deleted_data,
        "detached": "" if removal is None else removal.detached,
        "left_behind": "" if removal is None else removal.left_behind,
        "removal_error": outcome.removal_error or None,
        "search_operation": (
            None if outcome.search is None else search_operation_payload(outcome.search, named)
        ),
        "search_error": outcome.search_error or None,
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


def _date_text(value: date | None) -> str | None:
    return value.isoformat() if value is not None else None


def item_group_payload(group: ItemGroup) -> dict[str, object]:
    """The section one item sits in, as its media type divides the target.

    ``label`` travels beside ``kind`` and ``number`` rather than instead of
    them: a client that knows the division renders the number in its reader's
    language, and one that has never seen this division shows the host's own
    heading rather than dropping the section.
    """

    return {
        "key": group.key,
        "kind": group.kind,
        "number": group.number,
        "label": group.label,
        "order": group.order,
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
    }


def library_field_payload(field: LibraryField) -> dict[str, object]:
    """One Library field's id and what the host can do with it."""

    return {
        "id": field.id,
        "format": field.format,
        "sortable": field.sortable,
        "filterable": field.filterable,
        "descending_first": field.descending_first,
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
        "future_items": (None if presence.future_items is None else sorted(presence.future_items)),
        "items": [item_presence_payload(item) for item in presence.items],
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


def page_payload[T](page: Page[T], items: list[dict[str, object]]) -> dict[str, object]:
    """The one paging envelope every paged native read answers with."""

    return {
        "items": items,
        "page": page.page,
        "page_size": page.page_size,
        "pages": page.pages,
        "total": page.total,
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


def metadata_candidate_payload(
    candidate: MetadataCandidate, held: LibraryTarget | None
) -> dict[str, object]:
    """One discovery hit as a client chooses from it.

    ``kind`` is the media kind the add must be told, and ``namespace``/``id``
    are the identifier it must repeat verbatim. ``held`` is the title the
    library already has under that identifier, so it is opened, not added again.
    """

    return {
        "kind": candidate.kind.value,
        "namespace": candidate.identifier.namespace,
        "id": candidate.identifier.value,
        "title": candidate.title,
        "original_title": candidate.original_title,
        "year": candidate.year,
        "overview": candidate.overview,
        # The flag, never the provider's own URL: the browser loads artwork
        # from this host's poster route and never from a provider CDN
        # (ADR-0038).
        "poster": bool(candidate.poster_url),
        "held": None if held is None else {"owner": held.owner, "key": held.key},
        "authors": list(candidate.authors),
        "narrators": list(candidate.narrators),
        "abridged": candidate.abridged,
    }


def search_answer_payload(answer: SearchAnswer) -> dict[str, object]:
    return {
        "term": answer.term,
        "candidates": [
            metadata_candidate_payload(item, answer.held.get(item)) for item in answer.candidates
        ],
        "unavailable": [
            {"kind": kind, "reason": reason, "no_source": kind in answer.without_source}
            for kind, reason in sorted(answer.unavailable.items())
        ],
        "searched": list(answer.searched),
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
