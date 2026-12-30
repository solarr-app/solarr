"""External-identifier encoding, held-ID lookup, and add-time monitoring helpers."""

from __future__ import annotations

import base64
import json
from collections.abc import Collection, Iterator, Mapping, Sequence
from datetime import date
from typing import Any

from sqlalchemy import Select, select, tuple_
from sqlalchemy.orm import InstrumentedAttribute, Session

from solarr.media import (
    AudiobookEdition,
    AudiobookRecord,
    LibraryTarget,
    TitleAlias,
    distinct_aliases,
)
from solarr.media.audiobook import audible_identity, parse_audible_identifier
from solarr.media.tv import EpisodeChoice, chosen_episode
from solarr.storage.details import ItemMonitoring
from solarr.storage.schema import (
    AudiobookEditionRow,
    ItemRow,
    MovieTargetRow,
    TargetRow,
    TvTargetRow,
)
from solarr_plugin_api import MetadataIdentifier, MetadataResult

#: Stable item key for an audiobook target's primary edition slot.
DEFAULT_AUDIOBOOK_EDITION_KEY = "default"

#: Where a title's record states an external id. An owner holds one kind of
#: title, so its own rows are the only ones a column can answer for.
ID_COLUMNS = {
    "imdb": (MovieTargetRow.imdb_id, TvTargetRow.imdb_id),
    "tmdb": (MovieTargetRow.tmdb_id, TvTargetRow.tmdb_id),
    "tvdb": (TvTargetRow.tvdb_id,),
}


def external_key(prefix: str, identifiers: Sequence[MetadataIdentifier]) -> str:
    """Encode external ids reversibly, so distinct tuples cannot collide.

    Sorting makes provider ordering irrelevant. Canonical JSON preserves every
    namespace/value boundary, and URL-safe base64 is a one-to-one encoding of
    those bytes; unlike a truncated digest, the result has no collision case.
    """

    values = sorted((identifier.namespace, identifier.value) for identifier in identifiers)
    if not values or len(values) != len(set(values)):
        raise ValueError("external identifiers must be non-empty and unique")
    raw = json.dumps(values, ensure_ascii=False, separators=(",", ":")).encode()
    encoded = base64.urlsafe_b64encode(raw).decode().rstrip("=")
    return f"{prefix}:v1:{encoded}"


def external_ids_of(key: str) -> frozenset[tuple[str, str]]:
    """The ids ``external_key`` built a key from; none for a key of another origin."""

    _, marker, encoded = key.partition(":v1:")
    if not marker:
        return frozenset()
    try:
        raw = base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4))
        return frozenset((str(namespace), str(value)) for namespace, value in json.loads(raw))
    except (TypeError, ValueError):
        return frozenset()


def canonical_identifier(identifier: MetadataIdentifier) -> tuple[str, str]:
    """The one spelling of an external id, for comparing titles by their ids."""

    if identifier.namespace == "audible":
        region, asin = parse_audible_identifier(identifier.value)
        if asin is not None:
            return identifier.namespace, asin if region is None else f"{region}:{asin}"
    return identifier.namespace, identifier.value


def column_ids(owner: str, column: InstrumentedAttribute[Any]) -> Select[str, Any]:
    """Each of an owner's target keys and the id ``column`` states for it."""

    row = column.class_
    return (
        select(TargetRow.target_key, column)
        .join(row, row.target_id == TargetRow.id)
        .where(TargetRow.owner == owner)
        .order_by(TargetRow.id)
    )


def edition_ids(owner: str) -> Select[str, str | None, str | None]:
    """Each of an owner's editions' Audible ids, a title's default edition first."""

    return (
        select(
            TargetRow.target_key,
            AudiobookEditionRow.audible_region,
            AudiobookEditionRow.audible_asin,
        )
        .join(ItemRow, ItemRow.target_id == TargetRow.id)
        .join(AudiobookEditionRow, AudiobookEditionRow.item_id == ItemRow.id)
        .where(TargetRow.owner == owner)
        .order_by(TargetRow.id, AudiobookEditionRow.is_default.desc())
    )


def key_ids(session: Session, owner: str) -> Iterator[tuple[str, frozenset[tuple[str, str]]]]:
    """Each of an owner's target keys and the ids it was built from."""

    for key in session.scalars(
        select(TargetRow.target_key).where(TargetRow.owner == owner).order_by(TargetRow.id)
    ):
        yield key, external_ids_of(key)


def held_identifiers(session: Session, owner: str) -> dict[LibraryTarget, set[tuple[str, str]]]:
    """Every id each title of one owner states outside its stored metadata.

    Its columns, the ids its key was built from and each edition's Audible id,
    each as :func:`canonical_identifier` spells it. A title stating none is
    listed with none.
    """

    found: dict[str, set[tuple[str, str]]] = {
        key: {canonical_identifier(MetadataIdentifier(*one)) for one in ids}
        for key, ids in key_ids(session, owner)
    }
    for namespace, columns in ID_COLUMNS.items():
        for column in columns:
            stated = column_ids(owner, column).where(column.is_not(None))
            for key, value in session.execute(stated):
                found.setdefault(key, set()).add((namespace, str(value)))
    editions = edition_ids(owner).where(AudiobookEditionRow.audible_asin.is_not(None))
    for key, region, asin in session.execute(editions):
        value = f"{asin}" if region is None else f"{region}:{asin}"
        found.setdefault(key, set()).add(canonical_identifier(MetadataIdentifier("audible", value)))
    return {LibraryTarget(owner, key): ids for key, ids in found.items()}


def target_key_from_external_ids(result: MetadataResult) -> str:
    return external_key(result.kind.value, result.identifiers)


def item_key_from_external_ids(identifiers: Sequence[MetadataIdentifier]) -> str:
    return external_key("item", identifiers)


def namespace_ids(result: MetadataResult) -> dict[str, str]:
    values: dict[str, str] = {}
    for identifier in result.identifiers:
        existing = values.setdefault(identifier.namespace.casefold(), identifier.value)
        if existing != identifier.value:
            raise ValueError(f"metadata has conflicting {identifier.namespace!r} identifiers")
    return values


def numeric_id(values: Mapping[str, str], namespace: str) -> int | None:
    raw = values.get(namespace)
    if raw is None:
        return None
    try:
        value = int(raw)
    except ValueError as error:
        raise ValueError(f"metadata {namespace} identifier must be an integer") from error
    if value < 1 or str(value) != raw:
        raise ValueError(f"metadata {namespace} identifier must be a canonical positive integer")
    return value


def item_states(
    target: LibraryTarget,
    item_keys: tuple[str, ...],
    requested: bool | Mapping[str, bool],
) -> tuple[ItemMonitoring, ...]:
    if isinstance(requested, bool):
        return tuple(ItemMonitoring(target, key, requested) for key in item_keys)
    if set(requested) != set(item_keys):
        raise ValueError("item monitoring keys must exactly match the metadata item catalog")
    return tuple(ItemMonitoring(target, key, requested[key]) for key in item_keys)


def episode_monitoring(
    choice: EpisodeChoice, result: MetadataResult, today: date
) -> dict[str, bool]:
    """Each new episode's flag under an add-time choice, by item key."""

    seasons = {episode.season for episode in result.episodes}
    return {
        item_key_from_external_ids((episode.identifier,)): chosen_episode(
            choice,
            episode.season,
            episode.number,
            episode.air_date,
            seasons=seasons,
            today=today,
        )
        for episode in result.episodes
    }


def binding_aliases(result: MetadataResult) -> tuple[str, ...]:
    """Return only aliases that add a distinct, indexable binding."""

    return distinct_aliases(result.title, (title.title for title in result.alternate_titles))


def series_title_aliases(result: MetadataResult) -> tuple[TitleAlias, ...]:
    """Keep distinct provider titles, prioritizing the original-language name."""

    candidates = (result.original_title, *(title.title for title in result.alternate_titles))
    return tuple(TitleAlias(title) for title in distinct_aliases(result.title, candidates))


def extract_audible_identity(result: MetadataResult) -> tuple[str | None, str | None]:
    namespace_ids(result)
    return audible_identity(result)


def default_audiobook_edition(record: AudiobookRecord) -> AudiobookEdition:
    return next(edition for edition in record.editions if edition.is_default)


def audiobook_identity_refusal(record: AudiobookRecord, result: MetadataResult) -> str | None:
    default = default_audiobook_edition(record)
    expected_region = default.audible_region.strip().casefold() if default.audible_region else None
    raw_expected_asin = default.audible_asin if default.audible_asin is not None else record.asin
    expected_asin = raw_expected_asin.strip().upper() if raw_expected_asin else None
    if expected_region is None and expected_asin is None:
        return None
    got_region, got_asin = extract_audible_identity(result)
    if (got_region, got_asin) != (expected_region, expected_asin):
        return (
            f"returned audible identity {got_region}:{got_asin} "
            f"instead of {expected_region}:{expected_asin}"
        )
    return None


def audible_held(
    session: Session,
    owner: str,
    identifiers: Collection[MetadataIdentifier],
) -> dict[MetadataIdentifier, LibraryTarget]:
    found: dict[MetadataIdentifier, LibraryTarget] = {}
    asked: dict[tuple[str | None, str], list[MetadataIdentifier]] = {}
    for identifier in identifiers:
        if identifier.namespace != "audible":
            continue
        region, asin = parse_audible_identifier(identifier.value)
        if asin is not None:
            asked.setdefault((region, asin), []).append(identifier)
    if not asked:
        return found
    regional_pairs = [(region, asin) for region, asin in asked if region is not None]
    bare_asins = [asin for region, asin in asked if region is None]
    if regional_pairs:
        for key, region, asin in session.execute(
            edition_ids(owner).where(
                tuple_(
                    AudiobookEditionRow.audible_region,
                    AudiobookEditionRow.audible_asin,
                ).in_(regional_pairs)
            )
        ):
            for identifier in asked.get((region, asin), ()):
                found.setdefault(identifier, LibraryTarget(owner, key))
    if bare_asins:
        for key, _region, asin in session.execute(
            edition_ids(owner).where(
                AudiobookEditionRow.audible_region.is_(None),
                AudiobookEditionRow.audible_asin.in_(bare_asins),
            )
        ):
            for identifier in asked.get((None, asin), ()):
                found.setdefault(identifier, LibraryTarget(owner, key))
    return found
